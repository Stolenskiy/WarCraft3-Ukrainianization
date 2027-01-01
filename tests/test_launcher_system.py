"""tools/launcher: версія гри, проба запису, один запущений лаунчер, режими старту, Windows-гілки (підмінені), студія й оригінали."""
import json
import os
import subprocess
import sys
import threading
import time
import types
from pathlib import Path

import launcher_fakes as lf
import pytest
from launcher import app, jobs, studio_ctl, system, window
from launcher import game as gm
from launcher.errors import LauncherError, explain
from launcher.instance import Instance

REPO = Path(__file__).resolve().parent.parent
HEAD = "Branch!STRING:0|Active!DEC:1|Version!STRING:0\n"


# ---------------------------------------------------------------- гра
@pytest.mark.parametrize("info,dirs,want", [
    ("1.31.1.12164", ["Data"], "classic-1.31"), ("1.", ["Data", "x86_64"], "classic-1.31"), ("1.", ["Data"], "unknown"),
    ("1.32.10.1", ["Data", "x86_64"], "reforged"), ("2.0.1.2", ["Data"], "reforged"), ("1.30.4.1", ["Data", "x86_64"], "legacy"),
    (None, ["Data", "_retail_"], "reforged"), (None, [], "unknown")])
def test_flavor(tmp_path, info, dirs, want):
    for d in dirs:
        (tmp_path / d).mkdir()
    if info:
        (tmp_path / ".build.info").write_text(HEAD + f"eu|0|1.20.0.0\nus|1|{info}\n")
    assert gm.flavor(tmp_path) == want


def test_flavor_old_mpq(tmp_path):
    (tmp_path / "war3.mpq").write_bytes(b"")
    assert gm.flavor(tmp_path) == "legacy"


def test_writable_probe_leaves_nothing(tmp_path, monkeypatch):
    g = lf.make_game(tmp_path / "г")
    before = lf.tree(g, backups=True)
    assert gm.writable(g) and lf.tree(g, backups=True) == before
    monkeypatch.setattr("builtins.open", lambda *a, **k: (_ for _ in ()).throw(PermissionError()))
    assert not gm.writable(g)


def test_running_per_platform(tmp_path, monkeypatch):
    out = {}
    monkeypatch.setattr(gm, "_out", lambda *cmd: out[cmd[0]])
    monkeypatch.setattr(sys, "platform", "darwin")
    out["ps"] = f"/bin/zsh\n{tmp_path}/x86_64/Warcraft III.app/Contents/MacOS/Warcraft III\n"
    assert gm.running(tmp_path) and not gm.running(tmp_path / "інша")
    monkeypatch.setattr(sys, "platform", "win32")
    out["tasklist"] = "INFO: No tasks are running"
    assert not gm.running(tmp_path)
    out["tasklist"] = "Warcraft III.exe   1234 Console"
    assert gm.running(tmp_path)
    assert gm.executable(lf.make_game(tmp_path / "g")).name == "Warcraft III.exe"


# ---------------------------------------------------------------- Windows
class Shell:
    def __init__(self, admin=0, code=42):
        self.admin, self.code, self.calls = admin, code, []

    def IsUserAnAdmin(self):
        return self.admin

    def ShellExecuteW(self, *a):
        self.calls.append(a)
        return self.code


def test_elevate(monkeypatch):
    import ctypes
    monkeypatch.setattr(system, "is_windows", lambda: False)
    with pytest.raises(LauncherError, match="лише у Windows"):
        system.elevate()
    monkeypatch.setattr(system, "is_windows", lambda: True)
    sh = Shell()
    monkeypatch.setattr(ctypes, "windll", types.SimpleNamespace(shell32=sh), raising=False)
    system.elevate()
    assert sh.calls[0][1] == "runas" and "app.py" in sh.calls[0][3] and system.AFTER_ELEVATE in sh.calls[0][3]
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    system.elevate()
    assert sh.calls[1][3] == system.AFTER_ELEVATE
    sh.code = 5
    with pytest.raises(LauncherError, match="не надано"):
        system.elevate()
    sh.admin = 1
    with pytest.raises(LauncherError, match="антивірус"):
        system.elevate()


def test_windows_refusal_offers_administrator(tmp_path, monkeypatch):
    w = lf.World(tmp_path, monkeypatch)
    monkeypatch.setattr(system, "is_windows", lambda: True)
    monkeypatch.setattr(gm, "writable", lambda g: False)
    with pytest.raises(LauncherError, match="адміністратора"):
        w.svc.plan({"parts": ["text"]})


def test_windows_without_webview2_uses_browser(monkeypatch):
    monkeypatch.setitem(sys.modules, "webview", types.ModuleType("webview"))
    monkeypatch.setattr(sys, "platform", "win32")
    keys = {}

    class Key:
        def __init__(self, v):
            self.v = v

        def __enter__(self):
            return self.v

        def __exit__(self, *a):
            return False

    def open_key(hive, path):
        if hive not in keys:
            raise FileNotFoundError(path)
        return Key(keys[hive])
    monkeypatch.setitem(sys.modules, "winreg", types.SimpleNamespace(HKEY_LOCAL_MACHINE=1, HKEY_CURRENT_USER=2, OpenKey=open_key,
                                                                     QueryValueEx=lambda k, n: (k, 1)))
    assert window.load() is None
    keys[2] = "0.0.0.0"
    assert window.load() is None
    keys[1] = "120.0.2210.91"
    assert window.load() is sys.modules["webview"]
    monkeypatch.setitem(sys.modules, "webview", None)
    assert window.load() is None


# ---------------------------------------------------------------- вікно
class FakeWebview:
    FileDialog = types.SimpleNamespace(FOLDER=1, OPEN=2)

    def __init__(self, answer=True, on_start=lambda: None):
        outer = self

        class Event(list):
            def __iadd__(self, f):
                self.append(f)
                return self

        class Win:
            events = types.SimpleNamespace(closing=Event(), shown=Event())
            destroyed, asked = 0, []

            def create_confirmation_dialog(self, title, text):
                self.asked.append(text)
                return outer.answer

            def destroy(self):
                self.destroyed += 1

            def create_file_dialog(self, kind, file_types):
                return ("/a/b",) if kind == 1 else None
        self.answer, self.win, self.start = answer, Win(), on_start

    def create_window(self, *a, **k):
        return self.win


def test_window_asks_before_closing_while_busy():
    busy = ["Студія ще працює. Закрити?"]
    wv = FakeWebview(answer=False)
    w = window.Window(wv, "http://x/", types.SimpleNamespace(busy=lambda: busy[0]))
    closing = wv.win.events.closing[0]

    def settle():
        for _ in range(200):
            if not w._asking:
                return
            time.sleep(0.005)
    assert closing() is False
    settle()
    assert wv.win.asked == busy and wv.win.destroyed == 0
    wv.answer = True
    assert closing() is False
    settle()
    assert wv.win.destroyed == 1 and closing() is None                    # після згоди більше не питає
    w._closing, busy[0] = False, None
    assert closing() is None and w.folder("") == "/a/b" and w.zip("") is None


def test_only_site_links_leave_the_window(monkeypatch):
    opened = []
    monkeypatch.setattr("webbrowser.open", lambda u: opened.append(u) or True)
    backend = types.ModuleType("webview.platforms.fake")
    backend.webbrowser = None
    monkeypatch.setitem(sys.modules, "webview.platforms.fake", backend)
    wv = FakeWebview()
    window.Window(wv, "http://x/", types.SimpleNamespace())
    wv.win.events.shown[0]()
    for url in ("https://a.example/", "file:///etc/hosts", "steam://run/1", "javascript:1"):
        backend.webbrowser.open(url, 2, True)                              # так кличе pywebview
    assert opened == ["https://a.example/"]


# ---------------------------------------------------------------- старт і завершення
@pytest.fixture
def world(tmp_path, monkeypatch):
    w = lf.World(tmp_path, monkeypatch)
    monkeypatch.setattr(system, "prepare", lambda: None)
    monkeypatch.setattr(window, "load", lambda: None)
    return w


def test_smoke(world, capsys):
    assert app.main(["--smoke"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] and out["game"]["path"] == str(world.game)


def test_smoke_failure(world, capsys, monkeypatch):
    monkeypatch.setattr(app.Service, "state", lambda s: 1 / 0)
    assert app.main(["--smoke"]) == 1 and json.loads(capsys.readouterr().out)["ok"] is False


def test_second_start_shows_running_one(world, monkeypatch):
    monkeypatch.setattr(app, "wait_browser", lambda srv, stop: stop.wait(20))
    t = threading.Thread(target=app.main, args=([],))
    t.start()
    url = world.root / "data/local/launcher.url"
    for _ in range(300):
        if url.is_file() and world.opened:
            break
        time.sleep(0.01)
    address = json.loads(url.read_text(encoding="utf-8"))["url"]
    assert world.opened == [address] and app.main([]) == 0
    assert world.opened == [address, address]                              # перший показав себе, другого сервера немає
    monkeypatch.setattr(system, "elevate", lambda: None)
    c = lf.Client(types.SimpleNamespace(url=address))
    assert c("/api/elevate", {})[0] == 200                                 # просить завершитися
    t.join(10)
    assert not t.is_alive() and not url.exists() and Instance(world.root).acquire()


def test_locked_but_silent(world, monkeypatch):
    told = []
    monkeypatch.setattr("launcher.dialogs.alert", told.append)
    monkeypatch.setattr("launcher.instance.time.sleep", lambda s: None)
    other = Instance(world.root)
    assert other.acquire() and not Instance(world.root).acquire()
    assert app.main([]) == 1 and "уже запущено" in told[0]
    other.release()


def test_busy_port_is_reported(world, monkeypatch, capsys):
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        port = s.getsockname()[1]
        assert app.main(["--no-window", "--port", str(port)]) == 1
    assert f"порт {port}" in capsys.readouterr().out


def test_window_failure_falls_back_to_browser(world, monkeypatch):
    def broken():
        raise RuntimeError("no engine")
    monkeypatch.setattr(window, "load", lambda: FakeWebview(on_start=broken))
    monkeypatch.setattr(app, "wait_browser", lambda srv, stop: None)
    assert app.main([]) == 0 and len(world.opened) == 1


def test_browser_mode_ends_when_nobody_uses_it(world, monkeypatch):
    monkeypatch.setattr(app, "GRACE", 0.05)
    svc = world.svc
    srv = types.SimpleNamespace(svc=svc, pages=1, seen_page=True)
    assert not app.idle(srv)
    srv.pages = 0
    svc.studio.start(open_browser=False)
    assert not app.idle(srv)
    svc.studio.used -= app.STUDIO_IDLE + 1
    assert app.idle(srv)
    gate = threading.Event()
    job = svc.jobs.start("plan", lambda j: gate.wait(5) and {}, writes=False)
    assert not app.idle(srv)
    gate.set()
    job.thread.join(5)
    t0 = time.monotonic()
    app.wait_browser(srv, threading.Event(), poll=0.01)
    assert time.monotonic() - t0 < 2


def test_close_waits_for_game_writes(world):
    order = []
    world.svc.jobs.start("apply", lambda j: time.sleep(0.2) or order.append("записано") or {}, writes=True)
    world.svc.close()
    assert order == ["записано"]


@pytest.mark.parametrize("ex", [SystemExit("unknown command"), KeyboardInterrupt(), RuntimeError("x")])
def test_job_always_reaches_final_state(ex):
    """Сторінка показує «Скасовуємо…», доки стан не стане кінцевим."""
    def work(job):
        raise ex
    job = jobs.Jobs().start("plan", work, writes=False)
    job.thread.join(5)
    assert job.state == "error" and job.error


def test_cancel_is_not_swallowed_by_wrapped_tools():
    def work(job):
        while True:
            try:
                job.check()
            except Exception:  # noqa: BLE001 — так роблять інструменти з офлайн-кешем
                return {}
            time.sleep(0.005)
    js = jobs.Jobs()
    job = js.start("plan", work, writes=False)
    js.cancel(job.id)
    job.thread.join(5)
    assert job.state == "cancelled"


# ---------------------------------------------------------------- помилки словами гравця
@pytest.mark.parametrize("ex,part", [(PermissionError(13, "x", "C:/a.txt"), "a.txt"), (TimeoutError(), "інтернет"), (ValueError("q"), "launcher.log")])
def test_explain(ex, part):
    assert part in explain(ex)


# ---------------------------------------------------------------- студія та оригінали
def test_real_studio_starts_and_stops(tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr("webbrowser.open", opened.append)
    monkeypatch.setattr(studio_ctl, "_free", lambda p: False)               # 8765 може бути зайнятий студією власника
    st = studio_ctl.Studio()
    st.start()
    try:
        url = st.url
        assert opened == [url] and app.local_open(url, 10).status == 200
        st.start()
        assert st.url == url and opened == [url, url]
        st.reload()
        assert st.url == url
    finally:
        st.stop()
    assert st.url is None


FAKE_REFS = """import os, sys, time, pathlib
d = pathlib.Path(os.environ["WC3UA_ROOT"])
print("ok a.wav 1", flush=True)
if os.environ.get("SLOW"): time.sleep(60)
(d / "reference-en/units").mkdir(parents=True); (d / "reference-en-raw").mkdir()
(d / "reference-en/units/a.wav").write_bytes(b"x")
print("Гра:", os.environ["WC3_GAME_ROOT"])
sys.exit(int(os.environ.get("CODE", 0)))
"""


@pytest.fixture
def refs(tmp_path, monkeypatch):
    s = tmp_path / "fake refs.py"
    s.write_text(FAKE_REFS, encoding="utf-8")
    monkeypatch.setattr(studio_ctl, "BUILD_REFS", s)
    return lambda job: studio_ctl.originals(job, tmp_path, tmp_path / "Гра", lf.FakeStudio())


def test_originals(refs, tmp_path):
    job = jobs.Job("originals", False)
    assert refs(job) == {"files": 1} and job.done == 1 and "Гра:" in job.lines[0] and not (tmp_path / "reference-en-raw").exists()


def test_originals_failure(refs, monkeypatch):
    monkeypatch.setenv("CODE", "1")
    with pytest.raises(LauncherError, match="прочитати голоси"):
        refs(jobs.Job("originals", False))


def test_originals_cancel_kills_child(refs, monkeypatch):
    monkeypatch.setenv("SLOW", "1")
    js = jobs.Jobs()
    job = js.start("originals", refs, writes=False)
    for _ in range(500):
        if job.done:
            break
        time.sleep(0.01)
    js.cancel(job.id)
    job.thread.join(10)
    assert job.state == "cancelled"


def test_build_refs_uses_data_home(tmp_path):
    """Дані — у WC3UA_ROOT, а casc_read.py — поруч зі скриптом (у зібраній програмі це різні місця)."""
    code = (f"import sys; sys.path.insert(0, {str(REPO / 'tools')!r}); import build_refs as b, subprocess\n"
            "b.subprocess.run = lambda cmd, **k: print(cmd[1]) or sys.exit(7)\nprint(b.ROOT)\nsys.argv = ['x']\nb.main()")
    env = {**os.environ, "WC3UA_ROOT": str(tmp_path), "WC3_GAME_ROOT": str(lf.make_game(tmp_path / "g")), "PYTHONUTF8": "1"}
    (tmp_path / "data").mkdir()
    (tmp_path / "data/inventory-units.csv").write_bytes((REPO / "data/inventory-units.csv").read_bytes())
    r = subprocess.run([sys.executable, "-I", "-c", code], env=env, capture_output=True, text=True, encoding="utf-8")
    assert r.stdout.splitlines()[:1] == [str(tmp_path)] and str(REPO / "tools/casc_read.py") in r.stdout, r.stdout + r.stderr
