"""tools/launcher: план → встановлення → відкат на фейковій грі; відмови, скасування, обірване завантаження, збої запису."""
import errno
import http.server
import shutil
import threading

import install_pack
import install_voices
import launcher_fakes as lf
import pytest
import textpack
from launcher import downloads, jobs, system, unfinished

ALL = {"parts": ["text", "voice"], "campaigns": False}


@pytest.fixture
def w(tmp_path, monkeypatch):
    return lf.World(tmp_path, monkeypatch)


@pytest.fixture
def c(w):
    with lf.serving(w.svc) as client:
        yield client


def test_plan_apply_uninstall_leaves_game_identical(c, w):
    before = lf.tree(w.game, backups=True)
    plan = c.run("/api/plan", ALL)
    assert plan["state"] == "ready" and plan["error"] is None, plan
    r = plan["result"]
    assert set(r) == {"text", "voice", "warnings", "local_files"} and r["local_files"] is False
    assert set(r["text"]) == {"new", "update", "same", "skipped", "commit", "campaigns"} and r["text"]["update"] == 1 and r["text"]["new"] > 0
    assert r["text"]["commit"] == w.net.head and w.net.calls["commit"] == 0          # перевірена версія, не остання
    assert r["voice"] == {"files": 1, "same": 0, "skipped": []}
    assert any("Меню гри лишиться англійським" in x for x in r["warnings"])
    assert lf.tree(w.game, backups=True) == before, "план не має писати в гру"

    done = c.run("/api/apply", {"id": plan["id"]})
    assert done["state"] == "done" and done["result"]["voice"] == {"installed": 1, "unchanged": 0}, done
    assert done["result"]["text"]["installed"] == r["text"]["new"] + r["text"]["update"] and done["result"]["local_files"] is True
    assert (w.game / lf.VOICE_REL).read_bytes() == b"RIFF-voice"
    parts = c("/api/state")[1]["parts"]
    assert parts["text"]["installed"] and parts["text"]["commit"] == w.net.head and parts["voice"] == {"installed": True, "files": 1}
    code, body = c("/api/apply", {"id": plan["id"]})                                  # той самий план удруге
    assert code == 400 and "підготуйте" in body["error"]

    again = c.run("/api/plan", ALL)["result"]
    assert again["text"]["new"] == again["text"]["update"] == 0 and again["voice"]["same"] == 1
    gone = c.run("/api/uninstall", {"parts": ["text", "voice", "skins"]})
    assert gone["state"] == "done" and gone["result"]["voice"] == {"removed": 1, "kept": 0} and gone["result"]["text"]["kept"] == 0
    assert lf.tree(w.game) == {k: v for k, v in before.items() if not k.startswith("Backups")}
    assert not any(p["installed"] for p in c("/api/state")[1]["parts"].values())


def test_interrupted_write_is_remembered_until_finished_or_undone(c, w, monkeypatch):
    def cut(*a, **k):
        raise OSError(errno.EIO, "обірвалося")
    def left():
        return c("/api/state")[1]["unfinished"]
    plan = c.run("/api/plan", ALL)
    with monkeypatch.context() as m:
        m.setattr(install_voices, "apply", cut)
        assert c.run("/api/apply", {"id": plan["id"]})["state"] == "error"
    assert left() == ["voice"]                                       # позначка на диску, тож переживе й перезапуск
    assert unfinished.get(w.svc.root, w.game) == ["voice"] and unfinished.get(w.svc.root, w.game / "інша") == []
    assert c.run("/api/apply", {"id": plan["id"]})["state"] == "done" and left() == []
    unfinished.begin(w.svc.root, w.game, ["text", "campaigns", "voice"])
    c.run("/api/uninstall", {"parts": ["text", "voice"]})
    assert left() == []


def test_rolled_back_text_is_not_called_unfinished(c, w, monkeypatch):
    def fail(*a, **k):
        raise install_pack.PackError("запис перервано; зроблене відкочено")
    plan = c.run("/api/plan", ALL)
    monkeypatch.setattr(install_pack, "apply_text", fail)
    assert c.run("/api/apply", {"id": plan["id"]})["state"] == "error" and c("/api/state")[1]["unfinished"] == []
    unfinished.begin(w.svc.root, w.game, ["text"])                            # обірване раніше лишається обірваним
    assert c.run("/api/apply", {"id": plan["id"]})["state"] == "error" and c("/api/state")[1]["unfinished"] == ["text"]


def test_skin_copying_counts_as_work(w):
    assert w.svc.busy() is None
    with w.svc.jobs.exclusive():
        assert "скінів" in w.svc.busy()


def test_uninstall_when_nothing_installed_creates_nothing(c, w):
    before = lf.tree(w.game, backups=True)
    assert c.run("/api/uninstall", {"parts": ["text", "voice"]})["result"]["text"] == {"removed": 0, "kept": 0}
    assert lf.tree(w.game, backups=True) == before


def test_campaigns_use_full_variant(c, w, monkeypatch):
    seen = []
    monkeypatch.setattr(textpack, "get_upstream", lambda t, full, ref, log: seen.append((full, ref)) or (_ for _ in ()).throw(OSError("x")))
    assert c.run("/api/plan", {"parts": ["text"], "campaigns": True})["state"] == "error"
    assert seen == [(True, w.net.head)]


@pytest.mark.parametrize("order", [["text", "voice", "skins"], ["skins", "text", "voice"]])
def test_text_voice_and_skins_together(c, w, tmp_path, order):
    """Усе разом із справжнім рушієм скінів: прибирання окремими кроками в різному порядку повертає гру."""
    lf.skin_pack(tmp_path / "pack", {"Units/Orc/Peon/peon.blp": b"SKIN"})
    before = lf.tree(w.game)
    sid = c.import_skin({"path": str(tmp_path / "pack")})
    assert c.run("/api/skins/apply", {"enabled": [sid], "ack_network": True})["state"] == "done"
    assert c.run("/api/apply", {"id": c.run("/api/plan", ALL)["id"]})["state"] == "done"
    assert all(p["installed"] for p in c("/api/state")[1]["parts"].values())
    for part in order:
        assert c.run("/api/uninstall", {"parts": [part]})["state"] == "done"
    assert lf.tree(w.game) == before


# ---------------------------------------------------------------- відмови
@pytest.mark.parametrize("spoil,part", [
    (lambda w, mp: (w.game / "_retail_").mkdir(), "Reforged"),
    (lambda w, mp: shutil.rmtree(w.game / "x86_64"), "визначити версію"),
    (lambda w, mp: shutil.rmtree(w.game), "Гру не знайдено"),
    (lambda w, mp: mp.setattr("launcher.game.writable", lambda g: False), "Немає прав на запис"),
])
def test_refusals_before_plan_and_uninstall(c, w, monkeypatch, spoil, part):
    monkeypatch.setattr(system, "is_windows", lambda: False)
    monkeypatch.setattr("gameconf.detect", lambda *a, **k: [])
    spoil(w, monkeypatch)
    for path, body in (("/api/plan", ALL), ("/api/uninstall", {"parts": ["text"]}), ("/api/skins/apply", {"enabled": []})):
        code, r = c(path, body)
        assert code == 400 and part in r["error"], (path, r)


def test_running_game_blocks_apply_but_not_plan(c, w):
    w.running = True
    plan = c.run("/api/plan", ALL)
    assert plan["state"] == "ready"
    for path, body in (("/api/apply", {"id": plan["id"]}), ("/api/uninstall", {"parts": ["text"]})):
        code, r = c(path, body)
        assert code == 400 and "закрийте Warcraft III" in r["error"]
    w.running = False
    assert c.run("/api/apply", {"id": plan["id"]})["state"] == "done"                # план не згорів


def test_changed_folder_and_newer_plan_invalidate_old(c, w, tmp_path):
    old = c.run("/api/plan", ALL)
    new = c.run("/api/plan", ALL)
    assert c("/api/apply", {"id": old["id"]})[0] == 400 and c(f"/api/job?id={old['id']}")[1]["state"] == "cancelled"
    other = lf.make_game(tmp_path / "інша")
    c("/api/game-root", {"path": str(other)})
    code, r = c("/api/apply", {"id": new["id"]})
    assert code == 400 and "змінено" in r["error"] and not (other / "Backups").exists()


# ---------------------------------------------------------------- голос
def test_no_ffmpeg_keeps_text_and_warns(c, w, monkeypatch):
    flac = w.root / "a.flac"
    flac.write_bytes(b"fLaC")
    monkeypatch.setattr(lf.voices, "build_sources", lambda root: {lf.VOICE_REL: flac})
    r = c.run("/api/plan", ALL)
    assert r["state"] == "ready" and r["result"]["voice"] is None and any("ffmpeg" in x for x in r["result"]["warnings"])
    only = c.run("/api/plan", {"parts": ["voice"], "campaigns": False})
    assert only["state"] == "error" and "ffmpeg" in only["error"]


def test_voice_failure_midway_is_undoable(c, w, monkeypatch):
    rels = [f"Units/Orc/Peon/PeonYes{i}.wav" for i in (1, 2)]
    wav = w.root / "voice.wav"
    (w.game / "Units/Orc/Peon").mkdir(parents=True)
    (w.game / rels[1]).write_bytes(b"GAME")
    monkeypatch.setattr(lf.voices, "build_sources", lambda root: dict.fromkeys(rels, wav))
    before = lf.tree(w.game)
    plan = c.run("/api/plan", ALL)
    real = install_voices.shutil.copy2

    def full_disk(src, dst, **k):
        if lf.Path(dst).name == "PeonYes2.wav.ua-part" and lf.Path(src) == wav:
            lf.Path(dst).write_bytes(b"RI")
            raise OSError(errno.ENOSPC, "No space left on device")
        return real(src, dst, **k)
    monkeypatch.setattr(install_voices.shutil, "copy2", full_disk)
    bad = c.run("/api/apply", {"id": plan["id"]})
    assert bad["state"] == "error" and "Переклад встановлено" in bad["error"] and "місце" in bad["error"]
    monkeypatch.setattr(install_voices.shutil, "copy2", real)
    assert (w.game / rels[1]).read_bytes() == b"GAME"
    c.run("/api/uninstall", {"parts": ["text", "voice"]})
    assert lf.tree(w.game) == before


@pytest.mark.parametrize("where", ["кеш", "гра"])
def test_no_room_on_disk_is_said_before_any_write(c, w, monkeypatch, where):
    real, before = install_voices.shortage, lf.tree(w.game)
    monkeypatch.setattr(install_voices, "shortage", lambda p, need: real(p, 10**18) if (lf.Path(p) == w.game) == (where == "гра") else None)
    job = c.run("/api/plan", {"parts": ["text"]})
    assert job["state"] == "error" and job["error"].startswith("На диску бракує місця: потрібно") and lf.tree(w.game) == before
    assert (w.net.calls["raw"] == 0) == (where == "кеш")


# ---------------------------------------------------------------- завантаження
@pytest.fixture
def slow_site():
    """Справжній HTTP на 127.0.0.1: частина тіла, далі пауза до release."""
    release = threading.Event()

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            self.send_response(200)
            if "length" in self.path:
                self.send_header("Content-Length", "5000000")
            self.end_headers()
            try:
                for _ in range(3):
                    self.wfile.write(b"x" * 1_000_000)
                if "slow" in self.path:
                    while not release.wait(0.01):
                        self.wfile.write(b"x")
            except OSError:
                pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, args=(0.02,), daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}/"
    release.set()
    srv.shutdown()
    srv.server_close()


def test_cancel_stops_download_and_leaves_no_cache(c, w, slow_site, monkeypatch):
    monkeypatch.setattr(downloads, "_downloader", lambda job: lambda url, dest: lf.real_downloader(job)(slow_site + "slow", dest))
    job = c("/api/plan", {"parts": ["text"], "campaigns": False})[1]
    for _ in range(500):
        job = c(f"/api/job?id={job['id']}")[1]
        if (job["done"] or 0) >= 3:
            break
        threading.Event().wait(0.01)
    assert job["unit"] == "MB" and job["total"] >= 1 and job["phase"] == "Завантажую переклад", job
    c("/api/job/cancel", {"id": job["id"]})
    assert c.wait(job)["state"] == "cancelled"
    cache = textpack.cache_root()
    assert not [p for p in cache.rglob("*") if p.is_file()] and textpack.http_download == w.net.download


def test_truncated_download_is_an_error(slow_site, tmp_path):
    job = jobs.Job("plan", False)
    with pytest.raises(ConnectionError):
        lf.real_downloader(job)(slow_site + "length", tmp_path / "a")
    assert lf.real_downloader(job)(slow_site + "plain", tmp_path / "b")[1] == 3_000_000
    assert job.done == 3                                      # обірваний файл у лічильник не пішов


def test_interrupted_game_read_leaves_no_partial_cache(tmp_path):
    job, out = jobs.Job("plan", False), tmp_path / "own"

    def half(game, filt, d):
        d.mkdir(parents=True)
        (d / "a.txt").write_text("a")
        raise OSError("обірвано")
    with pytest.raises(OSError):
        downloads._extractor(job, half)(tmp_path, "x", out)
    assert not out.exists() and not list(tmp_path.iterdir())


def test_network_error_is_human(c, w, monkeypatch):
    import urllib.error
    monkeypatch.setattr(downloads, "_downloader", lambda job: lambda *a: (_ for _ in ()).throw(urllib.error.URLError("dns")))
    r = c.run("/api/plan", ALL)
    assert r["state"] == "error" and "Перевірте інтернет" in r["error"] and not (w.game / "Backups").exists()
