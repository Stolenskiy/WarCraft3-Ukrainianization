"""packaging/launcher: що потрапляє в артефакт, засівання теки даних, дочірні скрипти, тека даних за ОС (без самої збірки)."""
import hashlib
import io
import json
import subprocess
import sys
import zipfile
import zlib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "packaging/launcher"))
import build  # noqa: E402
import entry  # noqa: E402
import ffmpeg  # noqa: E402
import smoke  # noqa: E402


def write(root: Path, files: dict[str, str]) -> Path:
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return root


def read(root: Path) -> dict[str, str]:
    return {p.relative_to(root).as_posix(): p.read_text(encoding="utf-8") for p in root.rglob("*") if p.is_file() and p.name != entry.SEED_STATE}


# ---------------------------------------------------------------- дозволені файли
def test_app_files_keeps_only_what_the_app_needs():
    keep = ["LICENSE", "data/inventory-units.csv", "data/targets/classic-1.31.json", "docs/voice-bible/orc.md", "tools/gameconf.py",
            "tools/launcher/web/js/main.js", "tools/studio/eq_presets.json", "voices/LICENSE.md", "voices/a/units/orc/peon/x.flac"]
    drop = ["AGENTS.md", ".claude/settings.json", "docs/STATUS.md", "tests/conftest.py", "tools/README.md", "tools/fish-speech/a.bin",
            "tools/guard_no_audio.py", "data/map-build-report.json", "packaging/launcher/build.py", "Makefile"]
    assert build.app_files(keep + drop) == sorted(keep)


@pytest.mark.parametrize("bad", ["tools/launcher/web/art/hero.blp", "tools/studio/web/intro.mp3", "data/peon.wav", "tools/new/thing.py",
                                 "data/local/settings.json", "voices/a/units/orc/peon/x.wav", "tools/launcher/web/font.ttf"])
def test_app_files_stops_on_anything_unclear(bad):
    with pytest.raises(build.BuildError, match=bad.rsplit("/", 1)[1]):
        build.app_files(["LICENSE", bad])


def test_repo_files_and_imports_are_accepted_today():
    tracked = subprocess.run(["git", "ls-files", "-z"], cwd=REPO, capture_output=True, check=True).stdout.decode().split("\0")
    files = build.app_files([f for f in tracked if f])
    assert {"tools/casc_read.py", "tools/studio/server.py", "data/inventory-units.csv"} <= set(files)
    code = {f: (REPO / f).read_text(encoding="utf-8") for f in files if f.startswith("tools/") and f.endswith(".py")}
    bundled = {"PyCASC", "webview", "certifi", "objc", "AppKit", "Foundation", "clr"}       # є лише в .venv-launcher
    found = build.required_modules(code, exists=lambda n: n.split(".")[0] in bundled or build._exists(n))
    assert {"PyCASC.utils.CASCUtils", "http.server", "urllib.request"} <= set(found)


def test_required_modules_sees_imports_inside_functions_and_fails_on_unknown():
    code = {"tools/a.py": "import b\nimport winreg\ndef f():\n    from xml.etree import ElementTree\n    from json import loads\n", "tools/b.py": ""}
    found = build.required_modules(code)
    assert "xml.etree.ElementTree" in found and "json" in found and "json.loads" not in found and "b" not in found
    with pytest.raises(build.BuildError, match="tools/a.py: nosuchlib"):
        build.required_modules({"tools/a.py": "def f():\n    import nosuchlib\n"})
    with pytest.raises(build.BuildError, match="contracts"):         # модуль репозиторію, якого не взяли в пакет
        build.required_modules({"tools/a.py": "import contracts\n"})


@pytest.mark.parametrize(("describe", "dirty", "text", "numbers"), [
    ("launcher-v1.2.0", False, "1.2.0", "1.2.0"), ("launcher-v1.2-3-gabc1234", True, "1.2-3-gabc1234-dirty", "1.2"),
    (None, False, "2027.01.02-abc1234", "2027.1.2")])
def test_version(describe, dirty, text, numbers):
    v = build.version(describe, "abc1234", "2027-01-02", dirty)
    assert v == text and build.numeric_version(v) == numbers


def test_ffmpeg_filters_cover_the_repo_chains():
    """Фільтр, доданий у ланцюжки студії, має бути в REQUIRED_FILTERS (ffmpeg.py), щоб збірка гарантувала його наявність."""
    from studio import character, eq, proc
    from studio.svc import util
    voice, fx = character.to_ffmpeg({"enabled": True, "pitch_st": 2, "formant_pct": 5, "drive": 30, "reverb": 30, "tail_s": 0.5})
    bands = [{"type": t, "freq_hz": 500, "gain_db": 3, "q": 1} for t in eq.BAND_TYPES]
    chain = [*voice, *fx, *eq.to_ffmpeg({"bands": bands, "gain_db": 2}), *proc.DENOISE, *proc.tempo_filter(1.1), proc.LIMITER, util.AUTO_TRIM]
    names = {part.split("=")[0] for item in chain for part in (item.split(",") if "afftfilt" not in item else [item])}
    assert len(names) > 12 and names <= set(ffmpeg.REQUIRED_FILTERS)


# ---------------------------------------------------------------- засівання теки даних
APP = {"data/inventory-units.csv": "csv1", "data/transcripts-peon.json": "{}", "data/targets/t.json": "не сіється", "docs/voice-bible/orc.md": "орк",
       "voices/LICENSE.md": "cc", "voices/nick/manifest.json": "m1", "voices/nick/units/orc/peon/a.flac": "a1", "tools/x.py": "не сіється"}
SEEDED = {k: v for k, v in APP.items() if v != "не сіється"}


def test_seed_first_start_new_version_and_idempotence(tmp_path):
    app, home = write(tmp_path / "app", APP), tmp_path / "дані гравця"
    assert sorted(entry.seed(app, home, "1")) == sorted(SEEDED) and read(home) == SEEDED
    assert entry.seed(app, home, "1") == []
    (home / "docs/voice-bible/orc.md").unlink()
    assert entry.seed(app, home, "1") == ["docs/voice-bible/orc.md"]
    write(app, {"voices/nick/manifest.json": "m2", "voices/nick/units/orc/peon/b.flac": "b2"})
    (app / "voices/nick/units/orc/peon/a.flac").unlink()
    entry.seed(app, home, "2")
    want = {**SEEDED, "voices/nick/manifest.json": "m2", "voices/nick/units/orc/peon/b.flac": "b2"}
    del want["voices/nick/units/orc/peon/a.flac"]                          # застарілий наш файл прибрано
    assert read(home) == want


def test_seed_never_touches_user_data(tmp_path):
    user = {"data/local/settings.json": "мої", "data/studio/units-orc.json": "стан", "audio/self-recorded/x.wav": "дубль", "game-files/u.wav": "g",
            "skins/pack/a.blp": "s", "voices/мій/units/orc/peon/a.flac": "мій", "data/my.json": "моє"}
    app, home = write(tmp_path / "app", APP), write(tmp_path / "home", user)
    entry.seed(app, home, "1")
    write(app, {"data/inventory-units.csv": "csv2"})
    entry.seed(app, home, "2")
    got = read(home)
    assert {k: got[k] for k in user} == user and got["data/inventory-units.csv"] == "csv2"


@pytest.mark.parametrize("edit", [{"voices/nick/manifest.json": "власний"}, {"voices/nick/units/orc/grunt/own.flac": "власний"}])
def test_seed_leaves_a_voice_pack_the_user_published_over(tmp_path, edit):
    """Гравець опублікував свій запис під ніком пакета: ні змішування, ні втрати — навіть через кілька версій."""
    app, home = write(tmp_path / "app", APP), tmp_path / "home"
    entry.seed(app, home, "1")
    write(home, edit)
    before = {k: v for k, v in read(home).items() if k.startswith("voices/nick/")}
    write(app, {"voices/nick/manifest.json": "m2", "voices/nick/units/orc/peon/a.flac": "a2", "data/inventory-units.csv": "csv2"})
    for v in ("2", "3"):
        entry.seed(app, home, v)
        got = read(home)
        assert {k: t for k, t in got.items() if k.startswith("voices/nick/")} == before and got["data/inventory-units.csv"] == "csv2"


@pytest.mark.parametrize("stop_at", range(6))
def test_seed_interrupted_is_finished_next_time(tmp_path, monkeypatch, stop_at):
    app, home = write(tmp_path / "app", APP), tmp_path / "home"
    entry.seed(app, home, "1")
    new = {k: v + "-нове" for k, v in SEEDED.items()}
    write(app, new)
    real, calls = entry.os.replace, iter(range(100))

    def replace(src, dst):
        if next(calls) == stop_at:
            raise KeyboardInterrupt
        real(src, dst)

    monkeypatch.setattr(entry.os, "replace", replace)
    with pytest.raises(KeyboardInterrupt):
        entry.seed(app, home, "2")
    monkeypatch.undo()
    entry.seed(app, home, "2")
    assert {k: v for k, v in read(home).items() if not k.endswith(entry.TMP_SUFFIX)} == new
    assert json.loads((home / entry.SEED_STATE).read_text())["pending"] == {}


def test_seed_survives_a_broken_state_file(tmp_path):
    app, home = write(tmp_path / "app", APP), tmp_path / "home"
    entry.seed(app, home, "1")
    (home / entry.SEED_STATE).write_text("{обірвано", encoding="utf-8")
    entry.seed(app, home, "1")
    assert read(home) == SEEDED


# ---------------------------------------------------------------- дочірні скрипти
def test_child_script_detection(tmp_path, monkeypatch):
    tools = write(tmp_path / "app/tools", {"casc_read.py": "", "studio/x.py": ""})
    script = tools / "casc_read.py"
    for flags in ([], ["-I"], ["-I", "-X", "utf8"]):
        assert entry.child_script([*flags, str(script), "extract", "--out", "-I"], tools) == (script.resolve(), ["extract", "--out", "-I"])
    monkeypatch.chdir(tools.parent)
    assert entry.child_script(["-I", "tools/studio/x.py"], tools) == ((tools / "studio/x.py").resolve(), [])
    assert entry.child_script([], tools) is None and entry.child_script(["--smoke"], tools) is None


def test_child_script_refuses_everything_outside_the_bundle(tmp_path):
    tools = write(tmp_path / "app/tools", {"ok.py": ""})
    write(tmp_path, {"evil.py": "", "app/evil.py": ""})
    for argv in (["-I", str(tmp_path / "evil.py")], [str(tmp_path / "evil.py")], ["-I", str(tools / "../evil.py")], ["-I", str(tools / "нема.py")],
                 ["-c", "print(1)"], ["-I", "-c", "print(1)"], ["-m", "venv", "x"], ["-I", "-X", "utf8", "-m", "pip"], ["-I"]):
        with pytest.raises(entry.Refused):
            entry.child_script(argv, tools)


def test_child_script_refuses_a_link_out_of_the_bundle(tmp_path):
    tools = write(tmp_path / "app/tools", {"ok.py": ""})
    write(tmp_path, {"evil.py": ""})
    try:
        (tools / "link.py").symlink_to(tmp_path / "evil.py")
    except OSError:
        pytest.skip("немає права створювати симлінки")
    with pytest.raises(entry.Refused):
        entry.child_script(["-I", str(tools / "link.py")], tools)


# ---------------------------------------------------------------- тека даних, середовище, журнал
def test_data_home_per_os(tmp_path):
    home = Path("/h")
    assert entry.data_home("darwin", {}, home) == home / "Library/Application Support/WC3UA"
    assert entry.data_home("win32", {"LOCALAPPDATA": "/h/L"}, home) == Path("/h/L/WC3UA")
    assert entry.data_home("win32", {}, home) == home / "AppData/Local/WC3UA"
    assert entry.data_home("linux", {}, home) == home / ".local/share/WC3UA"
    assert entry.data_home("darwin", {"WC3UA_HOME": str(tmp_path), "WC3UA_ROOT": "/repo"}, home) == tmp_path
    assert entry.data_home("darwin", {"WC3UA_ROOT": "/repo"}, home) == home / "Library/Application Support/WC3UA"      # не робоча копія


def test_environment_is_idempotent(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", "/usr/bin")
    monkeypatch.setenv("WC3UA_ROOT", "/repo")
    monkeypatch.setenv("WC3UA_VERSION", "0")
    monkeypatch.setenv("SSL_CERT_FILE", "x")
    for _ in range(2):
        entry.set_environment(tmp_path, tmp_path / "h", "7")
    assert entry.os.environ["PATH"] == f"{tmp_path / 'bin'}{entry.os.pathsep}/usr/bin"
    assert entry.os.environ["WC3UA_ROOT"] == str(tmp_path / "h") and entry.os.environ["WC3UA_VERSION"] == "7"


def test_log_replaces_missing_streams_and_falls_back(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "stdout", None)
    keep = io.StringIO()
    monkeypatch.setattr(sys, "stderr", keep)
    log = entry.open_log(tmp_path / "дані", "child.log", keep_streams=True)
    print("100% рядок")
    assert sys.stderr is keep and log.read_text(encoding="utf-8").rstrip().endswith("100% рядок")
    monkeypatch.setattr(sys, "stdout", None)
    (tmp_path / "файл").write_text("")
    other = entry.open_log(tmp_path / "файл", "launcher.log", keep_streams=False)
    assert sys.stdout is sys.stderr and other.is_file() and tmp_path not in other.parents


def test_server_bind_does_not_resolve_names(monkeypatch):
    import http.server
    import socket
    monkeypatch.setattr(http.server.HTTPServer, "server_bind", http.server.HTTPServer.server_bind)
    monkeypatch.setattr(socket, "getfqdn", lambda *a: pytest.fail("зворотний DNS-запит"))
    entry.skip_reverse_dns()
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), http.server.BaseHTTPRequestHandler) as srv:
        assert srv.server_name == "127.0.0.1" and srv.server_port == srv.server_address[1] > 0


def test_startup_failure_is_logged_and_shown(tmp_path, monkeypatch):
    shown = []
    monkeypatch.setenv("WC3UA_HOME", str(tmp_path / "h"))
    monkeypatch.setattr(entry, "show_error", shown.append)
    monkeypatch.setattr(sys, "stdout", sys.stdout)
    monkeypatch.setattr(sys, "stderr", sys.stderr)
    monkeypatch.setattr(sys, "dont_write_bytecode", sys.dont_write_bytecode)
    monkeypatch.setattr(entry, "skip_reverse_dns", lambda: None)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path / "немає пакета"), raising=False)
    assert entry.main([]) == 1
    log = tmp_path / "h/logs/launcher.log"
    assert len(shown) == 1 and str(log) in shown[0] and "FileNotFoundError" in log.read_text(encoding="utf-8")


# ---------------------------------------------------------------- smoke бачить витік
def test_content_problems_finds_leaks(tmp_path, monkeypatch):
    inside = "LICENSE"
    product = tmp_path / "WC3UA"
    app = product / "_internal/app"
    app.mkdir(parents=True)
    (app / inside).write_bytes((REPO / inside).read_bytes())
    assert smoke.content_problems(product) == []
    monkeypatch.setattr(smoke, "personal_strings", lambda: [b"/Users/someone"])
    write(app, {"data/local/settings.json": "{}", "tools/gameconf.py": "змінено"})
    (product / "_internal/note.bin").write_bytes(b"xx/Users/someone/xx")
    (product / "_internal/hidden.dat").write_bytes(b"RIFF\0\0\0\0WAVEfmt ")
    bad = "\n".join(smoke.content_problems(product))
    for part in ("немає в git: app/data/local/settings.json", "відрізняється від репозиторію: app/tools/gameconf.py", "приватна тека",
                 "аудіо або ресурс гри: _internal/hidden.dat", "note.bin"):
        assert part in bad


def test_content_problems_looks_inside_compressed_code(tmp_path, monkeypatch):
    """PyInstaller стискає модулі: шлях збирача в них не видно простим пошуком по файлу."""
    product = tmp_path / "WC3UA"
    (product / "_internal/app").mkdir(parents=True)
    monkeypatch.setattr(smoke, "personal_strings", lambda: [b"/Users/someone"])
    exe = smoke.executable(product)
    exe.write_bytes(b"\x78\x9cMZ" + zlib.compress(b"ok") + b"..")
    assert smoke.content_problems(product) == []
    exe.write_bytes(b"MZ" + zlib.compress(b"import /Users/someone/lib") + b"..")
    with zipfile.ZipFile(product / "_internal/base_library.zip", "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("m.pyc", b"/Users/someone/lib" * 9)
    assert len(smoke.content_problems(product)) == 2


def test_ffmpeg_download_is_verified(tmp_path, monkeypatch):
    monkeypatch.setattr(ffmpeg.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(b"data"))
    good = hashlib.sha256(b"data").hexdigest()
    assert ffmpeg.fetch("https://x/a.tar", good, tmp_path).read_bytes() == b"data"
    with pytest.raises(SystemExit):
        ffmpeg.fetch("https://x/b.tar", "0" * 64, tmp_path)
    assert not (tmp_path / "b.tar").exists()
