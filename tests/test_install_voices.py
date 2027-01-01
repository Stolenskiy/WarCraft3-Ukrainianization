"""tools/install_voices.py на тимчасовій «грі»: план, встановлення, бекап чужого, симлінк у Mods, відкат."""
import importlib
import os

from conftest import synth
from studio import server as _studio_server  # noqa: F401  (імпорт до того, як фікстури змінять WC3UA_ROOT)


def _dlink(target, link):
    """Симлінк на теку, як у репаку; на Windows — з \\ і прапорцем теки, інакше він «файловий» і битий."""
    os.symlink(os.path.join(*str(target).split("/")) if not os.path.isabs(target) else target, link, target_is_directory=True)


def test_install_and_uninstall(tmp_path, monkeypatch):
    root, game = tmp_path / "repo", tmp_path / "game"
    synth(root / "game-files/Units/orc/peon/peonyes1.wav")
    synth(root / "game-files/Units/orc/peon/peonwhat1.wav", freq=300)
    synth(root / "game-files/Units/orc/grunt/gruntyes1.wav")
    (game / "Units/orc/peon").mkdir(parents=True)
    (game / "Units/orc/peon/peonwhat1.wav").write_bytes(b"ORIGINAL")         # чужий файл
    (game / "Mods/grunt").mkdir(parents=True)
    _dlink(game / "Mods/grunt", game / "Units/orc/grunt")                      # як у репаку
    monkeypatch.setenv("WC3UA_ROOT", str(root))
    monkeypatch.setenv("WC3_GAME_ROOT", str(game))
    import install_voices as iv
    iv = importlib.reload(iv)

    assert iv.main([]) == 0 and not (game / "Units/orc/peon/peonyes1.wav").exists()   # план
    assert iv.main(["--apply"]) == 0
    assert (game / "Units/orc/peon/peonyes1.wav").read_bytes()[:4] == b"RIFF"
    assert (game / "Backups/ua-voices/originals/Units/orc/peon/peonwhat1.wav").read_bytes() == b"ORIGINAL"
    assert not list((game / "Mods/grunt").iterdir())                            # крізь симлінк — ні
    assert iv.main(["--apply"]) == 0                                            # повторно — без змін

    assert iv.main(["--uninstall"]) == 0
    assert not (game / "Units/orc/peon/peonyes1.wav").exists()
    assert (game / "Units/orc/peon/peonwhat1.wav").read_bytes() == b"ORIGINAL"
    assert "ROLLBACK" in (game / "Backups/ua-voices/CHANGE-LOG.txt").read_text()


# ---------------------------------------------------------------- матеріалізація симлінків юнітів
import hashlib  # noqa: E402
import json  # noqa: E402
import threading  # noqa: E402
import urllib.error  # noqa: E402
import urllib.request  # noqa: E402

import pytest  # noqa: E402


def _tree(d):
    """Знімок теки: відносний шлях → (тип, sha256 або readlink)."""
    out = {}
    for p in sorted(d.rglob("*")):
        rel = p.relative_to(d).as_posix()
        out[rel] = ("link", os.readlink(p)) if p.is_symlink() else (
            ("dir", "") if p.is_dir() else ("file", hashlib.sha256(p.read_bytes()).hexdigest()))
    return out


@pytest.fixture
def world(tmp_path, monkeypatch):
    root, game = tmp_path / "repo", tmp_path / "game"
    synth(root / "game-files/Units/orc/grunt/gruntyes1.wav")
    synth(root / "game-files/Units/orc/grunt/gruntwhat1.wav", freq=300)
    synth(root / "game-files/Units/orc/peon/peonyes1.wav")
    mods = game / "Mods/Reforged Models/units/orc/grunt"
    mods.mkdir(parents=True)
    (mods / "grunt.mdx").write_bytes(b"MODEL")
    (mods / "grunt_diffuse.blp").write_bytes(b"TEX")
    (game / "Units/orc/peon").mkdir(parents=True)
    _dlink("../../Mods/Reforged Models/units/orc/grunt", game / "Units/orc/grunt")   # відносний, як у репаку
    monkeypatch.setenv("WC3UA_ROOT", str(root))
    monkeypatch.setenv("WC3_GAME_ROOT", str(game))
    import install_voices as iv
    return importlib.reload(iv), root, game


def test_plan_lists_materialization_and_changes_nothing(world):
    iv, root, game = world
    before = _tree(game)
    pl = iv.plan(game, root)
    assert [m["rel"] for m in pl["materialize"]] == ["Units/orc/grunt"]
    assert pl["materialize"][0]["entries"] == 2 and pl["materialize"][0]["link"].replace("\\", "/").startswith("../../Mods/")
    assert {c["rel"] for c in pl["files"]} == {"Units/orc/grunt/gruntyes1.wav", "Units/orc/grunt/gruntwhat1.wav",
                                              "Units/orc/peon/peonyes1.wav"}
    assert pl["skipped"] == [] and _tree(game) == before
    assert {f["rel"]: (f["status"], f["materialize"]) for f in pl["files"]}["Units/orc/grunt/gruntyes1.wav"] == ("new", "Units/orc/grunt")


def test_materialize_install_uninstall_roundtrip(world):
    iv, root, game = world
    mods_before = _tree(game / "Mods")
    link_before = os.readlink(game / "Units/orc/grunt")
    res = iv.apply(game, root)
    g = game / "Units/orc/grunt"
    assert res["materialized"] == ["Units/orc/grunt"] and res["installed"] == 3
    assert g.is_dir() and not g.is_symlink()
    orig = game / "Mods/Reforged Models/units/orc/grunt"
    for n in ("grunt.mdx", "grunt_diffuse.blp"):
        assert (g / n).is_symlink() and os.path.isabs(os.readlink(g / n))
        assert iv._norm_link(os.readlink(g / n)) == iv._norm_link(str(orig / n)) and (g / n).read_bytes() == (orig / n).read_bytes()
    w = g / "gruntyes1.wav"
    assert w.is_file() and not w.is_symlink() and w.read_bytes()[:4] == b"RIFF"
    assert os.path.realpath(w).startswith(os.path.realpath(g))
    assert _tree(game / "Mods") == mods_before                          # Mods: байт у байт
    man = json.loads((game / "Backups/ua-voices/manifest.json").read_text())
    assert man["materialized"]["Units/orc/grunt"]["link_target"] == link_before
    log = (game / "Backups/ua-voices/CHANGE-LOG.txt").read_text()
    assert "ROLLBACK" in log and "MATERIALIZED Units/orc/grunt" in log and link_before in log

    snap = _tree(game)
    res2 = iv.apply(game, root)                                          # ідемпотентно
    assert res2["installed"] == 0 and res2["materialized"] == [] and res2["unchanged"] == 3
    assert {k: v for k, v in _tree(game).items() if not k.startswith("Backups/")} == \
           {k: v for k, v in snap.items() if not k.startswith("Backups/")}
    assert len(list(g.iterdir())) == 4

    un = iv.uninstall(game)
    assert un["restored_links"] == ["Units/orc/grunt"]
    assert (game / "Units/orc/grunt").is_symlink() and os.readlink(game / "Units/orc/grunt") == link_before
    assert not (game / "Units/orc/peon/peonyes1.wav").exists()
    assert _tree(game / "Mods") == mods_before
    assert json.loads((game / "Backups/ua-voices/manifest.json").read_text()) == {"files": {}, "materialized": {}}


def test_uninstall_keeps_dir_with_foreign_files(world):
    iv, root, game = world
    iv.apply(game, root)
    (game / "Units/orc/grunt/mine.txt").write_text("x")
    un = iv.uninstall(game)
    g = game / "Units/orc/grunt"
    assert un["restored_links"] == [] and g.is_dir() and not g.is_symlink() and (g / "mine.txt").exists()
    assert not (g / "gruntyes1.wav").exists() and (g / "grunt.mdx").is_symlink()
    assert "Units/orc/grunt" in json.loads((game / "Backups/ua-voices/manifest.json").read_text())["materialized"]


def test_never_writes_into_mods_or_data(world):
    iv, root, game = world
    (game / "Data").mkdir()
    synth(root / "game-files/Units/orc/shaman/shamanyes1.wav")
    _dlink("../../Data", game / "Units/orc/shaman")                        # веде в Data/ — у ній нічого не пишемо
    synth(root / "game-files/Units/orc/deep/sub/x.wav")
    _dlink("../../Mods", game / "Units/orc/deep")                          # симлінк-предок не безпосередній
    pl = iv.plan(game, root)
    assert {s["rel"] for s in pl["skipped"]} == {"Units/orc/deep/sub/x.wav"}
    snap = _tree(game / "Data"), _tree(game / "Mods")
    iv.apply(game, root)
    assert (_tree(game / "Data"), _tree(game / "Mods")) == snap            # жодного байта в Data/ і Mods/
    assert (game / "Units/orc/shaman/shamanyes1.wav").is_file()
    assert not (game / "Data/shamanyes1.wav").exists() and not list((game / "Data").iterdir())
    assert not (game / "Mods/sub").exists()


def test_install_replacing_entry_in_materialized_dir_restores_link(world):
    iv, root, game = world
    (game / "Mods/Reforged Models/units/orc/grunt/gruntyes1.wav").write_bytes(b"MODS-WAV")   # елемент-симлінк із тим же ім'ям
    mods_before = _tree(game / "Mods")
    iv.apply(game, root)
    assert (game / "Units/orc/grunt/gruntyes1.wav").read_bytes()[:4] == b"RIFF"
    iv.uninstall(game)
    assert os.readlink(game / "Units/orc/grunt").replace("\\", "/").startswith("../../Mods") and _tree(game / "Mods") == mods_before


REL = "Units/orc/peon/peonyes1.wav"


@pytest.mark.parametrize("moment", ["до заміни", "після заміни"])
@pytest.mark.parametrize("original", [b"GAME", None])
@pytest.mark.parametrize("again", [True, False])
def test_killed_install_never_loses_the_original(world, tmp_path, monkeypatch, moment, original, again):
    """Знімок гри в мить запису файлу = те, що лишає вбитий процес. Повторне встановлення чи відкат повертають оригінал."""
    import shutil
    iv, root, game = world
    dead, real = tmp_path / "dead", iv._put
    if original:
        (game / REL).write_bytes(original)

    def put(src, t):
        if moment == "після заміни":
            real(src, t)
        if t == game / REL:
            shutil.copytree(game, dead, symlinks=True)
        real(src, t)
    src = {REL: root / "game-files" / REL}
    monkeypatch.setattr(iv, "_put", put)
    iv.apply(game, root, sources=src)
    monkeypatch.setattr(iv, "_put", real)
    if again:
        iv.apply(dead, root, sources=src)
        assert (dead / REL).read_bytes()[:4] == b"RIFF"
    iv.uninstall(dead)
    assert ((dead / REL).read_bytes() if (dead / REL).exists() else None) == original
    assert iv._load(dead)["files"] == {}


def test_update_keeps_a_file_the_player_put_over_ours(world):
    iv, root, game = world
    src = {REL: root / "game-files" / REL}
    iv.apply(game, root, sources=src)
    (game / REL).write_bytes(b"PLAYER")
    iv.apply(game, root, sources=src)
    assert (game / REL).read_bytes()[:4] == b"RIFF"
    iv.uninstall(game)
    assert (game / REL).read_bytes() == b"PLAYER"


def test_failed_write_and_failed_restore_can_be_repeated(world, monkeypatch):
    iv, root, game = world
    src, real = {REL: root / "game-files" / REL}, iv._put
    (game / REL).write_bytes(b"GAME")

    def locked(s, t):
        if t == game / REL:
            raise PermissionError("зайнято")
        real(s, t)
    monkeypatch.setattr(iv, "_put", locked)
    with pytest.raises(PermissionError):
        iv.apply(game, root, sources=src)
    assert (game / REL).read_bytes() == b"GAME" and iv._load(game)["files"] == {}
    monkeypatch.setattr(iv, "_put", real)
    iv.apply(game, root, sources=src)
    monkeypatch.setattr(iv, "_put", locked)
    with pytest.raises(PermissionError):
        iv.uninstall(game)
    assert (game / REL).read_bytes()[:4] == b"RIFF"
    monkeypatch.setattr(iv, "_put", real)
    assert iv.uninstall(game)["removed"] == 1 and (game / REL).read_bytes() == b"GAME"


def test_short_file_lock_is_waited_out(world, monkeypatch):
    iv, root, game = world
    real, calls = os.replace, []

    def busy(a, b):
        calls.append(b)
        if len(calls) < 3:
            raise PermissionError("антивірус")
        real(a, b)
    monkeypatch.setattr(iv, "LOCK_WAITS", (0, 0, 0))
    monkeypatch.setattr(iv.os, "replace", busy)
    iv._save(game, {"files": {}, "materialized": {}})
    assert len(calls) == 3 and (game / "Backups/ua-voices/manifest.json").is_file()


def test_cli_plan_apply_uninstall(world, capsys):
    iv, root, game = world
    assert iv.main([]) == 0 and "МАТЕРІАЛІЗУЮ Units/orc/grunt" in capsys.readouterr().out
    assert iv.main(["--apply"]) == 0 and (game / "Units/orc/grunt").is_dir()
    assert iv.main(["--uninstall"]) == 0 and (game / "Units/orc/grunt").is_symlink()


def test_empty_game_files_and_missing_game(world, tmp_path):
    iv, root, game = world
    with pytest.raises(iv.InstallError):
        iv.plan(tmp_path / "nope", root)
    with pytest.raises(iv.InstallError):
        iv.plan(game, tmp_path / "emptyroot")


def test_old_flat_manifest_still_uninstalls(world):
    iv, root, game = world
    iv.apply(game, root)
    mp = game / "Backups/ua-voices/manifest.json"
    man = json.loads(mp.read_text())
    mp.write_text(json.dumps(man["files"]))                                # формат до матеріалізації
    iv.uninstall(game)
    assert not (game / "Units/orc/peon/peonyes1.wav").exists()


# ---------------------------------------------------------------- вибіркове встановлення / відкат
GRUNT = ["Units/orc/grunt/gruntyes1.wav", "Units/orc/grunt/gruntwhat1.wav"]


def test_partial_install_only_selected(world):
    iv, root, game = world
    res = iv.apply(game, root, files=["Units/orc/peon/peonyes1.wav"])
    assert res["installed"] == 1 and res["materialized"] == []
    assert (game / "Units/orc/peon/peonyes1.wav").is_file()
    assert (game / "Units/orc/grunt").is_symlink()                          # жоден файл grunt не обрано → не чіпаємо
    res = iv.apply(game, root, files=[GRUNT[0]])
    assert res["materialized"] == ["Units/orc/grunt"]
    assert (game / GRUNT[0]).is_file() and not (game / GRUNT[1]).exists()
    with pytest.raises(iv.InstallError):                                    # чужий / невідомий шлях
        iv.apply(game, root, files=["Units/orc/peon/../../../etc/passwd"])
    with pytest.raises(iv.InstallError):
        iv.apply(game, root, files=["Units/orc/peon/nope.wav"])


def test_partial_uninstall_restores_link_only_after_last_file(world):
    iv, root, game = world
    link = os.readlink(game / "Units/orc/grunt")
    iv.apply(game, root)
    up = iv.uninstall_plan(game)
    assert {f["rel"] for f in up["files"]} == set(GRUNT) | {"Units/orc/peon/peonyes1.wav"}
    r = iv.uninstall(game, files=[GRUNT[0], "Units/orc/peon/peonyes1.wav"])
    assert r["removed"] == 2 and r["restored_links"] == []
    g = game / "Units/orc/grunt"
    assert g.is_dir() and not g.is_symlink() and (g / "gruntwhat1.wav").is_file() and not (g / "gruntyes1.wav").exists()
    assert not (game / "Units/orc/peon/peonyes1.wav").exists()
    with pytest.raises(iv.InstallError):
        iv.uninstall(game, files=["Units/orc/peon/peonyes1.wav"])           # уже не наш
    r = iv.uninstall(game, files=[GRUNT[1]])
    assert r["restored_links"] == ["Units/orc/grunt"] and os.readlink(g) == link
    assert json.loads((game / "Backups/ua-voices/manifest.json").read_text()) == {"files": {}, "materialized": {}}


# ---------------------------------------------------------------- API студії
def test_studio_install_api(world, monkeypatch, clean_root):
    iv, root, game = world
    import studio.server as srv
    from studio import core
    from studio.server import serve
    monkeypatch.setattr(srv.install_voices, "GAME", game)
    monkeypatch.setattr(srv.install_voices, "ROOT", root)
    httpd = serve(0, open_browser=False, svc=core.Service())
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"

    def call(path, post=False, headers=None, body=None):
        h = {"X-Studio": "1", **(headers or {})} if post else {}
        req = urllib.request.Request(base + path, data=json.dumps(body or {}).encode() if post else None, headers=h, method="POST" if post else "GET")
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())
    try:
        mods_before = _tree(game / "Mods")
        code, pl = call("/api/install/plan")
        assert code == 200 and pl["materialize"][0]["rel"] == "Units/orc/grunt" and (game / "Units/orc/grunt").is_symlink()
        orc = pl["races"][0]
        assert orc["id"] == "orc" and orc["title"] == "Орда"
        assert {u["id"]: len(u["files"]) for u in orc["units"]} == {"grunt": 2, "peon": 1}
        assert next(u for u in orc["units"] if u["id"] == "peon")["title"].startswith("Орчатник")
        pr = lambda files: call("/api/install", post=True, body={"files": files})  # noqa: E731
        assert pr(["Units/orc/nope/x.wav"])[0] == 400 and pr("x")[0] == 400
        assert pr(["Units/orc/peon/peonyes1.wav"])[1]["installed"] == 1
        assert (game / "Units/orc/grunt").is_symlink() and not (game / "Units/orc/grunt/gruntyes1.wav").exists()
        code, up = call("/api/uninstall/plan")
        assert code == 200 and [f["rel"] for u in up["races"][0]["units"] for f in u["files"]] == ["Units/orc/peon/peonyes1.wav"]
        assert call("/api/uninstall", post=True, body={"files": ["Units/orc/grunt/gruntyes1.wav"]})[0] == 400
        assert call("/api/uninstall", post=True, body={"files": ["Units/orc/peon/peonyes1.wav"]})[1]["removed"] == 1
        assert call("/api/install", post=True, headers={"X-Studio": "0"})[0] == 403          # захист POST
        assert call("/api/install", post=True, headers={"Origin": "http://evil.example"})[0] == 403
        assert (game / "Units/orc/grunt").is_symlink()
        code, res = call("/api/install", post=True)
        assert code == 200 and res["installed"] == 3 and res["materialized"] == ["Units/orc/grunt"]
        assert (game / "Units/orc/grunt").is_dir() and not (game / "Units/orc/grunt").is_symlink()
        code, res = call("/api/uninstall", post=True)
        assert code == 200 and res["restored_links"] == ["Units/orc/grunt"] and (game / "Units/orc/grunt").is_symlink()
        assert _tree(game / "Mods") == mods_before
        monkeypatch.setattr(srv.install_voices, "GAME", game / "nope")
        assert call("/api/install/plan")[0] == 400
    finally:
        httpd.shutdown()
