"""tools/launcher: HTTP — захист, кожен маршрут (успіх і відмова), одне завдання за раз. Без мережі, Chrome і гри (launcher_fakes)."""
import json
import mimetypes
import sys
import threading
from urllib.parse import quote

import launcher_fakes as lf
import pytest
from launcher import api, server, system
from launcher.errors import LauncherError


@pytest.fixture
def w(tmp_path, monkeypatch):
    return lf.World(tmp_path, monkeypatch)


@pytest.fixture
def c(w):
    with lf.serving(w.svc) as client:
        yield client


@pytest.fixture
def hold(w):
    """Завдання, що триває, доки тест не відпустить."""
    gate = threading.Event()

    def start(kind="apply", writes=True):
        def work(job):
            while not gate.wait(0.01):
                job.check()
            return {}
        return w.svc.jobs.start(kind, work, writes=writes)
    yield start
    gate.set()


def err(res, code, part=""):
    got, body = res
    assert got == code and part.lower() in body["error"].lower(), (got, body)
    return body


# ---------------------------------------------------------------- захист і статика
@pytest.mark.parametrize("headers", [{}, {"X-Launcher": "0"}, {"X-Launcher": "1", "Origin": "http://evil.example"},
                                     {"X-Launcher": "1", "Origin": "null"}, {"X-Launcher": "1", "Host": "evil.example"}])
def test_post_protection(c, w, headers):
    err(c("/api/play", {}, headers=headers), 403)
    assert not w.launched


def test_get_host_check_and_same_origin_post(c):
    for path in ("/", "/api/state", "/web/index.html", "/skins/a/preview"):
        assert c.raw(path, headers={"Host": "evil.example"})[0] == 403
    assert c("/api/state", headers={"Host": c.base[7:-1].replace("127.0.0.1", "localhost")})[0] == 200
    assert c("/api/play", {}, headers={"X-Launcher": "1", "Origin": c.base[:-1]})[0] == 200


@pytest.mark.parametrize("body", [b"[1]", b"{", b"\xff", b'"x"'])
def test_bad_body(c, body):
    err(c("/api/plan", body), 400)


def test_size_limit_unknown_route_and_method(c):
    err(c("/api/plan", b"", headers={"X-Launcher": "1", "Content-Length": str(server.MAX_BODY + 1)}), 413)
    err(c("/api/nope"), 404)
    err(c("/api/play"), 404)                 # дія — лише POST
    err(c("/api/state", {}), 404)


def test_static_and_traversal(c, tmp_path, monkeypatch):
    mimetypes.init()
    monkeypatch.setitem(mimetypes.types_map, ".js", "text/plain")       # так буває в реєстрі Windows
    system.web_types()
    web = tmp_path / "web"
    (web / "js").mkdir(parents=True)
    monkeypatch.setattr(server, "WEB", web)
    code, h, body = c.raw("/")
    assert code == 200 and h["Cache-Control"] == "no-store" and "<html" in body.decode() and "alive.js" not in body.decode()
    (web / "index.html").write_text("<html>ЮЇ</html>", encoding="utf-8")
    (web / "js/a.js").write_text("1")
    (tmp_path / "secret.txt").write_text("x")
    assert "ЮЇ" in c.raw("/")[2].decode()
    code, h, _ = c.raw("/web/js/a.js")
    assert code == 200 and h["Content-Type"] == "text/javascript; charset=utf-8" and h["X-Content-Type-Options"] == "nosniff"
    for bad in ("/web/../secret.txt", "/web/%2e%2e/secret.txt", "/web/..%2fsecret.txt", "/web//etc/hosts", "/web/js", "/web/%00", "/web/%5C%5Cserver%5Cshare", "/web/C:%5Ca"):
        assert c.raw(bad)[0] == 404, bad


def test_browser_mode_counts_open_pages(w, monkeypatch):
    monkeypatch.setattr(server, "PING", 0.02)
    with lf.serving(w.svc, watch_page=True) as c:
        assert '<script src="/alive.js" defer></script></body>' in c.raw("/")[2].decode() and b"EventSource" in c.raw("/alive.js")[2]
        import urllib.request
        page = urllib.request.urlopen(c.base + "api/alive", timeout=5)
        page.read(3)
        assert c.srv.pages == 1 and c.srv.seen_page
        page.close()
        for _ in range(200):
            if not c.srv.pages:
                break
            threading.Event().wait(0.02)
        assert c.srv.pages == 0


def test_internal_error_is_readable(c, w, monkeypatch):
    monkeypatch.setattr(w.svc, "state", lambda: 1 / 0)
    err(c("/api/state"), 500, "спробуйте")


# ---------------------------------------------------------------- стан і тека гри
def test_state_shape(c, w):
    code, s = c("/api/state")
    assert code == 200 and set(s) == {"version", "platform", "game", "local_files", "parts", "studio", "cache_mb", "job", "unfinished"}
    assert s["game"] == {"path": str(w.game), "source": "settings", "valid": True, "flavor": "classic-1.31", "supported": True,
                         "writable": True, "running": False, "candidates": [str(w.game)], "env_overrides": False}
    assert s["parts"] == {"text": {"installed": False, "files": 0, "commit": None, "campaigns": False},
                          "voice": {"installed": False, "files": 0}, "skins": {"installed": [], "files": 0}}
    assert s["studio"] == {"running": False, "url": None, "originals": 0} and s["job"] is None and s["local_files"] is False


def test_state_survives_broken_manifests(c, w):
    for ns in ("ua-text", "ua-voices", "ua-skins"):
        (w.game / "Backups" / ns).mkdir(parents=True)
        (w.game / "Backups" / ns / "manifest.json").write_text("{", encoding="utf-8")
    assert c("/api/state")[0] == 200


def test_game_root(c, w, tmp_path):
    other = lf.make_game(tmp_path / "Інша гра")
    assert c("/api/game-root", {"path": str(other / "x86_64/Warcraft III.app")})[1]["game"]["path"] == str(other)
    err(c("/api/game-root", {"path": str(tmp_path)}), 400, "немає Warcraft III")
    err(c("/api/game-root", {}), 400)
    assert c("/api/game-root", {"autodetect": True})[1]["game"]["path"] == str(w.game)
    assert c("/api/game-root", {"pick": True})[1]["game"]["path"] == str(w.game)        # діалог скасовано
    w.dialogs.answer = str(other)
    assert c("/api/game-root", {"pick": True})[1]["game"]["path"] == str(other)


def test_game_root_refusals(c, w, monkeypatch, hold):
    monkeypatch.setattr("gameconf.detect", lambda *a, **k: [])
    err(c("/api/game-root", {"autodetect": True}), 400, "автоматично")
    hold()
    err(c("/api/game-root", {"path": str(w.game)}), 409)
    monkeypatch.setenv("WC3_GAME_ROOT", str(w.game))
    err(c("/api/game-root", {"path": str(w.game)}), 400, "WC3_GAME_ROOT")


# ---------------------------------------------------------------- завдання
def test_one_job_at_a_time(c, w, hold):
    job = hold()
    for path, body in (("/api/plan", {"parts": ["text"], "campaigns": False}), ("/api/uninstall", {"parts": ["text"]}),
                       ("/api/studio/originals", {}), ("/api/skins/apply", {"enabled": []}),
                       ("/api/voices/choice", {"default": []}), ("/api/play", {})):
        assert err(c(path, body), 409, "триває")["job"]["id"] == job.id, path
    err(c("/api/job/cancel", {"id": job.id}), 400, "зупиняти не можна")
    assert c("/api/state")[1]["job"]["id"] == job.id and w.svc.busy()


def test_cancel_and_unknown_job(c, hold):
    job = hold("plan", writes=False)
    assert c("/api/job/cancel", {"id": job.id})[0] == 200
    done = c.wait(c(f"/api/job?id={job.id}")[1])
    assert done["state"] == "cancelled" and done["error"] is None and done["result"] is None
    err(c("/api/job?id=zzz"), 404)
    err(c("/api/job/cancel", {}), 404)


@pytest.mark.parametrize("path,body", [("/api/plan", {"campaigns": True}), ("/api/plan", {"parts": []}), ("/api/plan", {"parts": ["skins"]}),
                                       ("/api/plan", {"parts": "text"}), ("/api/uninstall", {"parts": [["text"]]}),
                                       ("/api/apply", {"id": "nope"}), ("/api/apply", {}), ("/api/open", {"what": "../"}),
                                       ("/api/voices/choice", {}), ("/api/skins/remove", {}), ("/api/skins/import", {"path": 5})])
def test_bad_arguments(c, path, body):
    assert c(path, body)[0] in (400, 404)


# ---------------------------------------------------------------- голоси, скіни
def test_voices(c, w, monkeypatch):
    saved = []
    monkeypatch.setattr(lf.voices, "save_choice", lambda root, d: saved.append(d))
    code, v = c("/api/voices")
    assert code == 200 and set(v["authors"][0]) == {"id", "name", "local", "license", "files", "coverage"} and "default" in v["choice"]
    assert c("/api/voices/choice", {"default": ["local"]})[0] == 200 and saved == [{"default": ["local"]}]
    monkeypatch.setattr(lf.voices, "save_choice", lambda *a: (_ for _ in ()).throw(lf.voices.VoiceError("немає автора")))
    err(c("/api/voices/choice", {"default": ["x"]}), 400, "немає автора")


@pytest.fixture
def packs(c, w, tmp_path):
    """Два імпортовані пакети, що ділять один файл; → їхні id."""
    foot = "Units/Human/Footman/Footman.blp"
    lf.skin_pack(tmp_path / "Ельфи й тіні", {foot: b"ELF", "Textures/a.blp": b"A"})
    lf.skin_pack(tmp_path / "b", {foot: b"B"})
    w.dialogs.answer = str(tmp_path / "Ельфи й тіні")
    first, second = (c.import_skin(d) for d in ({"pick": "folder"}, {"path": str(tmp_path / "b")}))
    s = c("/api/skins")[1]
    assert {p["id"] for p in s["packs"]} == {first, second} and not any(p["enabled"] or p["installed"] for p in s["packs"])
    return first, second


def test_skins_round_trip(c, w, packs):
    first, second = packs
    before, foot = lf.tree(w.game), w.game / "Units/Human/Footman/Footman.blp"
    err(c("/api/skins/apply", {"enabled": [second]}), 400, "мережі")
    err(c("/api/skins/apply", {"enabled": ["nope"], "ack_network": True}), 400, "застарів")
    for order, top in (([second, first], b"ELF"), ([first, second], b"B")):                 # останній перемагає
        job = c.run("/api/skins/apply", {"enabled": order, "ack_network": True})
        assert job["state"] == "done" and job["kind"] == "skins" and foot.read_bytes() == top, job
        s = c("/api/skins")[1]
        assert [p["id"] for p in s["packs"] if p["enabled"] and p["installed"]] == order == s["installed"]
        assert s["packs"][0]["conflicts"] == [{"with": order[1], "files": 1}]
    assert c("/api/state")[1]["parts"]["skins"] == {"installed": [first, second], "files": 2}
    err(c("/api/skins/remove", {"id": second}), 400, "зараз у грі")
    job = c.run("/api/uninstall", {"parts": ["skins"]})
    assert job["result"]["skins"] == {"removed": 2, "restored": 0, "kept": []} and lf.tree(w.game) == before
    assert not any(p["enabled"] for p in c("/api/skins")[1]["packs"])
    assert len(c("/api/skins/remove", {"id": second})[1]["packs"]) == 1
    err(c("/api/skins/remove", {"id": second}), 400, "немає такого пакета")


def test_skins_off_restores_original_and_reports_foreign_edit(c, w, packs):
    foot = w.game / "Units/Human/Footman/Footman.blp"
    foot.parent.mkdir(parents=True)
    foot.write_bytes(b"ORIG")
    on, off = ({"enabled": ids, "ack_network": True} for ids in ([packs[0]], []))
    c.run("/api/skins/apply", on)
    assert c.run("/api/skins/apply", off)["state"] == "done" and foot.read_bytes() == b"ORIG"
    c.run("/api/skins/apply", on)
    foot.write_bytes(b"PLAYER")
    job = c.run("/api/uninstall", {"parts": ["skins"]})
    assert foot.read_bytes() == b"PLAYER" and "Footman.blp" in job["log"][0]


def test_skin_preview(c, w, packs, monkeypatch, tmp_path):
    import skins
    url, folder = f"/skins/{quote(packs[0])}/preview", w.root / "skins" / packs[0]
    assert c("/api/skins")[1]["packs"][0]["preview"] == "preview.png"                       # контракт: ім'я файлу, не адреса
    code, h, body = c.raw(url)
    assert code == 200 and h["Content-Type"] == "image/png" and body.startswith(b"\x89PNG")
    for bad in ("nope", "..", "..%2f" + quote(packs[0]), ".trash", "%00", ""):
        assert c.raw(f"/skins/{bad}/preview")[0] == 404, bad
    (tmp_path / "secret.png").write_bytes(b"x")
    for name in ("../secret.png", str(tmp_path / "secret.png"), "skin.json", "", None, 5):
        w.svc.memo.clear()
        monkeypatch.setattr(skins, "packs", lambda root, n=name: [{"id": packs[0], "preview": n}])
        assert c.raw(url)[0] == 404, name
    (folder / "preview.png").unlink()
    (folder / "preview.png").symlink_to(tmp_path / "secret.png")
    monkeypatch.setattr(skins, "packs", lambda root: [{"id": packs[0], "preview": "preview.png"}])
    w.svc.memo.clear()
    assert c.raw(url)[0] == 404


def test_import_reports_progress_and_can_be_cancelled(c, w, monkeypatch, tmp_path):
    import skinpack
    lf.skin_pack(tmp_path / "big", {f"Textures/{i}.blp": b"x" * 3_000_000 for i in range(4)})
    inside, gate, real = threading.Event(), threading.Event(), skinpack._fill

    def slow(tmp, entries, title, opener, on_progress):
        def step(done, total):
            on_progress(done, total)
            if done:
                inside.set()
                gate.wait(10)
        return real(tmp, entries, title, opener, step)
    monkeypatch.setattr(skinpack, "_fill", slow)
    job = c("/api/skins/import", {"path": str(tmp_path / "big")})[1]["job"]
    try:
        assert inside.wait(5) and c("/api/skins")[1]["packs"] == [] and "скінів" in w.svc.busy()
        now = c("/api/state")[1]["job"]
        assert (now["kind"], now["done"], now["total"], now["unit"]) == ("import", 1, 12, "MB")
        err(c("/api/uninstall", {"parts": ["skins"]}), 409, "триває")
        assert c("/api/job/cancel", {"id": job["id"]})[0] == 200
    finally:
        gate.set()
    assert c.wait(job)["state"] == "cancelled" and list((w.root / "skins").iterdir()) == []
    assert c("/api/skins")[1]["packs"] == [] and w.svc.busy() is None


def test_import_cancelled_at_the_last_moment_leaves_no_pack(c, w, monkeypatch, tmp_path):
    import skins
    lf.skin_pack(tmp_path / "a", {"Textures/a.blp": b"A"})
    real = skins.import_pack

    def done_then_cancel(*args):
        out = real(*args)
        w.svc.jobs.running.cancel()
        return out
    monkeypatch.setattr(skins, "import_pack", done_then_cancel)
    assert c.wait(c("/api/skins/import", {"path": str(tmp_path / "a")})[1]["job"])["state"] == "cancelled"
    assert c("/api/skins")[1]["packs"] == []


def test_skins_errors(c, w, monkeypatch, tmp_path):
    bad = c.wait(c("/api/skins/import", {"path": str(tmp_path / "немає")})[1]["job"])
    assert bad["state"] == "error" and "Не знайдено" in bad["error"]
    assert c("/api/skins/import", {"pick": "zip"}) == (200, {"job": None})                                # діалог скасовано
    monkeypatch.setitem(sys.modules, "skins", None)
    err(c("/api/skins"), 400, "немає скінів")
    assert c("/api/state")[0] == 200


# ---------------------------------------------------------------- студія, гра, теки
def test_studio(c, w):
    s = c("/api/studio/start", {})[1]["studio"]
    assert s["running"] and w.opened == [s["url"]] and "Студія" in w.svc.busy()
    assert c("/api/studio/stop", {})[1]["studio"]["running"] is False and w.svc.busy() is None


def test_play_open_local_files(c, w):
    assert c("/api/play", {})[0] == 200 and w.launched[0].name.startswith("Warcraft III")
    w.running = True
    err(c("/api/play", {}), 400, "вже запущена")
    for what in ("game", "data", "skins"):
        assert c("/api/open", {"what": what}) == (200, {"ok": True})
    assert w.opened == [w.game, w.root, w.root / "skins"]
    err(c("/api/open", {"what": "backups"}), 400, "ще немає")
    assert c("/api/local-files", {})[1]["local_files"] is True


def test_elevate_quits_after_answer(c, w, monkeypatch):
    done = threading.Event()
    w.svc.quit = done.set
    monkeypatch.setattr("launcher.system.elevate", lambda: None)
    assert c("/api/elevate", {}) == (200, {"ok": True}) and done.wait(3)


def test_elevate_refused_keeps_running(c, w, monkeypatch):
    def no():
        raise LauncherError("Права не надано.")
    w.svc.quit = lambda: pytest.fail("не мав закритися")
    monkeypatch.setattr("launcher.system.elevate", no)
    err(c("/api/elevate", {}), 400, "не надано")


def test_show_and_contract_routes(c, w):
    seen = []
    w.svc.show = lambda: seen.append(1)
    assert c("/api/show", {})[0] == 200 and seen
    plan = (lf.Path(server.__file__).resolve().parents[2] / "docs/plans/launcher.md").read_text(encoding="utf-8")
    import re
    contract = {(m[1], m[2]) for m in re.finditer(r"^(GET|POST)\s+(/api/[a-z/-]+)", plan, re.M)}
    assert contract and contract <= set(api.ROUTES)
    assert json.dumps(c("/api/state")[1])
