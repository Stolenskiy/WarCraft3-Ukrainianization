"""Точка входу зібраного лаунчера (те, що запускає WC3UA.app / WC3UA.exe). Контракт: docs/plans/launcher.md, «Packaged layout».

Порядок: тека даних і середовище → ресурси застосунку в теку даних (seed) → `launcher.app.main(argv)`.
Той самий бінарник замінює Python для дочірніх скриптів: код у tools/ запускає `[sys.executable, "-I", ".../casc_read.py", …]`,
тож виклик `[-I] [-X utf8] <app>/tools/<скрипт>.py …` виконує скрипт, а не відкриває вікно. Інші скрипти, -c і -m — відмова (код 2).

Змінні: WC3UA_HOME — інша тека даних (тести, ручна перевірка); WC3UA_NO_DIALOG=1 — без системного вікна про помилку.
Прапорець --self-check: чи імпортуються всі потрібні модулі (smoke.py). Журнал: <тека даних>/logs/launcher.log.
Новий ресурс, який код читає через WC3UA_ROOT, треба додати в SEED.
"""
from __future__ import annotations

import fnmatch
import hashlib
import importlib
import io
import json
import logging
import os
import runpy
import shutil
import subprocess
import sys
import tempfile
import traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path

NAME = "WC3UA"
SEED = ("data/*.csv", "data/transcripts-*.json", "docs/voice-bible/*", "voices/*")     # fnmatch: * охоплює й «/»
SEED_STATE = ".seeded.json"
TMP_SUFFIX = ".wc3ua-tmp"
OS_JUNK = ("Thumbs.db", "desktop.ini")


class Refused(Exception):
    """Виклик, схожий на `python …`, але не дозволений скрипт застосунку."""


# ---------------------------------------------------------------- де що лежить
def data_home(platform: str = sys.platform, env=os.environ, home: Path | None = None) -> Path:
    """Тека даних гравця. Чужий WC3UA_ROOT навмисно ігноруємо: він може вказувати на робочу копію репозиторію."""
    if env.get("WC3UA_HOME"):
        return Path(os.path.abspath(os.path.expanduser(env["WC3UA_HOME"])))
    home = home or Path.home()
    if platform == "darwin":
        return home / "Library/Application Support" / NAME
    if platform.startswith("win"):
        return Path(env.get("LOCALAPPDATA") or home / "AppData/Local") / NAME
    return Path(env.get("XDG_DATA_HOME") or home / ".local/share") / NAME


def child_script(argv: list[str], tools: Path) -> tuple[Path, list[str]] | None:
    """(скрипт, його аргументи) для виклику «як python»; None — звичайний запуск лаунчера; Refused — усе інше."""
    rest, as_python = list(argv), False
    while rest and rest[0] in ("-I", "-X"):
        del rest[:2 if rest[0] == "-X" else 1]
        as_python = True
    if not rest and not as_python:
        return None
    first = rest[0] if rest else ""
    if first.endswith(".py"):
        script = Path(first).resolve()
        if script.is_file() and script.is_relative_to(tools.resolve()):
            return script, rest[1:]
        raise Refused(f"скрипт не з пакета застосунку: {first}")
    if as_python or first in ("-c", "-m", "-"):
        raise Refused(f"застосунок не виконує довільний Python: {' '.join(argv)[:200]}")
    return None


# ---------------------------------------------------------------- ресурси застосунку → тека даних
def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def seed_files(app: Path) -> dict[str, str]:
    """{відносний шлях: sha256} файлів пакета, які код читає через WC3UA_ROOT."""
    out = {}
    for p in sorted(app.rglob("*")):
        rel = p.relative_to(app).as_posix()
        if p.is_file() and any(fnmatch.fnmatchcase(rel, pat) for pat in SEED):
            out[rel] = _sha(p)
    return out


def _voice_pack(rel: str) -> str | None:
    """voices/<автор>/… → voices/<автор> (пакет оновлюється лише цілим), інакше None."""
    parts = rel.split("/")
    return "/".join(parts[:2]) if parts[0] == "voices" and len(parts) > 2 else None


def _write_state(home: Path, state: dict) -> None:
    tmp = home / (SEED_STATE + TMP_SUFFIX)
    tmp.write_text(json.dumps(state, indent=1, sort_keys=True), encoding="utf-8")
    os.replace(tmp, home / SEED_STATE)


def _read_state(home: Path) -> dict:
    try:
        st = json.loads((home / SEED_STATE).read_text(encoding="utf-8"))
        return {"version": st["version"], "files": dict(st["files"]), "pending": dict(st["pending"])}
    except (OSError, ValueError, KeyError, TypeError):
        return {"version": None, "files": {}, "pending": {}}


def seed(app: Path, home: Path, version: str) -> list[str]:
    """Скопіювати ресурси пакета в теку даних (перший запуск, нова версія, зник файл); повертає змінені шляхи.

    Переживає обрив: перед копіюванням у стан пишеться `pending` (що саме кладемо), кожен файл замінюється атомарно, `version` —
    наприкінці; наступний запуск доробить. Чуже не чіпаємо: поза SEED нічого не читаємо й не пишемо, а пакет голосу, у якому є
    хоч один не наш файл (гравець опублікував свій запис під тим самим ніком), лишаємо як є. Видаляємо лише власні застарілі."""
    st = _read_state(home)
    if st["version"] == version and not st["pending"] and all((home / r).is_file() for r in st["files"]):
        return []
    new = seed_files(app)

    def ours(rel: str) -> bool:
        p = home / rel
        return not p.exists() or (p.is_file() and _sha(p) in (st["files"].get(rel), st["pending"].get(rel), new.get(rel)))

    foreign = set()
    for pack in {p for p in map(_voice_pack, [*new, *st["files"]]) if p}:
        mine = [p.relative_to(home).as_posix() for p in (home / pack).rglob("*")
                if p.is_file() and not p.name.startswith(".") and p.name not in OS_JUNK and not p.name.endswith(TMP_SUFFIX)]
        if not all(ours(r) for r in mine):
            foreign.add(pack)
    todo = {r: h for r, h in new.items() if _voice_pack(r) not in foreign}
    stale = [r for r in {**st["files"], **st["pending"]} if r not in new and _voice_pack(r) not in foreign
             and (home / r).is_file() and ours(r)]
    home.mkdir(parents=True, exist_ok=True)
    _write_state(home, {**st, "pending": {**st["pending"], **todo}})
    changed = []
    for rel, sha in todo.items():
        dst = home / rel
        if dst.is_file() and _sha(dst) == sha:
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_name(dst.name + TMP_SUFFIX)
        shutil.copyfile(app / rel, tmp)
        os.replace(tmp, dst)
        changed.append(rel)
    for rel in stale:
        (home / rel).unlink()
        changed.append(rel)
    _write_state(home, {"version": version, "files": todo, "pending": {}})
    return changed


# ---------------------------------------------------------------- журнал і середовище
class LogStream(io.TextIOBase):
    """Заміна stdout/stderr: рядки з часом у файл з ротацією (у віконного застосунку на Windows обидва потоки — None)."""

    encoding = "utf-8"

    def __init__(self, path: Path) -> None:
        self.handler = RotatingFileHandler(path, maxBytes=1_000_000, backupCount=3, encoding="utf-8", errors="replace")
        self.handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
        self.handler.handleError = lambda record: None      # збій журналу не має валити застосунок (stderr — це ми самі)
        self.tail = ""

    def writable(self) -> bool:
        return True

    def write(self, s: str) -> int:
        *lines, self.tail = (self.tail + s).split("\n")
        for line in lines:
            self.handler.handle(logging.makeLogRecord({"msg": line}))
        return len(s)


def open_log(home: Path, name: str, keep_streams: bool) -> Path:
    """Спрямувати вивід у журнал. keep_streams: справжні потоки лишаємо (їх читає той, хто запустив), замінюємо лише відсутні."""
    folder = home / "logs"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        stream = LogStream(folder / name)
    except OSError:                                         # тека даних недоступна: журнал усе одно потрібен
        folder = Path(tempfile.mkdtemp(prefix=f"{NAME}-logs-"))
        stream = LogStream(folder / name)
    for attr in ("stdout", "stderr"):
        cur = getattr(sys, attr)
        if cur is None or not (keep_streams or cur.isatty()):
            setattr(sys, attr, stream)
    return folder / name


def set_environment(bundle: Path, home: Path, version: str) -> None:
    os.environ["WC3UA_ROOT"], os.environ["WC3UA_VERSION"] = str(home), version
    bin_dir, path = str(bundle / "bin"), os.environ.get("PATH", "")
    if path.split(os.pathsep)[0] != bin_dir:
        os.environ["PATH"] = bin_dir + (os.pathsep + path if path else "")
    if "SSL_CERT_FILE" not in os.environ:                   # кореневі сертифікати: Python із пакета може не знати системних
        import ssl
        if ssl.get_default_verify_paths().cafile is None:
            import certifi
            os.environ["SSL_CERT_FILE"] = certifi.where()


def skip_reverse_dns() -> None:
    """HTTPServer.server_bind питає ім'я хоста для 127.0.0.1 (getfqdn), а для .app macOS тримає цей запит ≈35 с. Ім'я нікому не потрібне."""
    import http.server
    import socketserver

    def server_bind(self) -> None:
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    http.server.HTTPServer.server_bind = server_bind


def windows_setup(bundle: Path) -> None:
    """Windows: дочірні програми без миготіння консолі й без нашої теки DLL (PyInstaller додає її, а гра успадкувала б);
    зняти «файл з інтернету» з власних DLL (інакше .NET не завантажить їх і вікна не буде)."""
    import ctypes
    init, set_dll_directory = subprocess.Popen.__init__, ctypes.windll.kernel32.SetDllDirectoryW

    def quiet_init(self, *args, creationflags: int = 0, **kwargs):
        set_dll_directory(None)
        try:
            init(self, *args, creationflags=creationflags or subprocess.CREATE_NO_WINDOW, **kwargs)
        finally:
            set_dll_directory(str(bundle))

    subprocess.Popen.__init__ = quiet_init
    for dll in bundle.rglob("*.dll"):
        try:
            os.remove(f"{dll}:Zone.Identifier")
        except OSError:
            pass


def show_error(text: str) -> None:
    """Системне вікно з помилкою запуску (до вікна лаунчера справа ще не дійшла)."""
    if os.environ.get("WC3UA_NO_DIALOG"):
        return
    try:
        if sys.platform == "darwin":
            subprocess.run(["/usr/bin/osascript", "-e", "on run a", "-e", f'display dialog (item 1 of a) with title "{NAME}" '
                            'buttons {"OK"} default button 1 with icon stop', "-e", "end run", text], capture_output=True)
        elif sys.platform.startswith("win"):
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, text, NAME, 0x10)
    except Exception:
        traceback.print_exc()


def self_check(info: dict) -> int:
    """Друкує JSON: які модулі зі списку збірки не імпортуються, чи є кореневі сертифікати."""
    import ssl
    failed = {}
    for name in info["modules"]:
        try:
            importlib.import_module(name)
        except Exception as ex:
            failed[name] = repr(ex)
    ca = ssl.create_default_context().cert_store_stats()["x509_ca"]
    print(json.dumps({"ok": not failed and ca > 0, "modules": len(info["modules"]), "failed": failed, "ca": ca}), flush=True)
    return int(bool(failed) or not ca)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    bundle = Path(getattr(sys, "_MEIPASS", None) or Path(__file__).resolve().parent)
    app, home = bundle / "app", data_home()
    sys.dont_write_bytecode = True                          # запис у пакет зламав би підпис .app
    log = None
    try:
        request = child_script(argv, app / "tools")
    except Refused as ex:
        open_log(home, "child.log", keep_streams=True)
        print(ex, file=sys.stderr)
        return 2
    try:
        log = open_log(home, "child.log" if request else "launcher.log",
                       keep_streams=bool(request) or "--smoke" in argv or "--self-check" in argv)
        info = json.loads((bundle / "build-info.json").read_text(encoding="utf-8"))
        set_environment(bundle, home, info["version"])
        skip_reverse_dns()
        if sys.platform.startswith("win"):
            windows_setup(bundle)
        if request:
            script, args = request
            sys.argv = [str(script), *args]
            runpy.run_path(str(script), run_name="__main__")
            return 0
        if "--self-check" in argv:
            return self_check(info)
        print(f"{NAME} {info['version']} {info['target']}", file=sys.stderr)      # stdout у --smoke — лише JSON
        changed = seed(app, home, info["version"])
        if changed:
            print(f"ресурси оновлено: {len(changed)}", file=sys.stderr)
        sys.path.insert(0, str(app / "tools"))
        from launcher.app import main as launch
        return int(launch(argv) or 0)
    except Exception as ex:
        traceback.print_exc()
        if not request:
            show_error(f"Лаунчер не зміг запуститися.\n\n{type(ex).__name__}: {ex}\n\nЖурнал для розробника:\n{log}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
