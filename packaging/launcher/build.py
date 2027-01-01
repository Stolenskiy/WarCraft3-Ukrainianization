#!/usr/bin/env python3
"""Зібрати лаунчер для поточної ОС: packaging/launcher → dist-launcher/WC3UA-<версія>-<ціль>.zip.

  python packaging/launcher/build.py [--ffmpeg ТЕКА]        (або make launcher-app / python tools/run.py launcher-app — ще й smoke)

Потрібен uv (сам дістає Python 3.11); усе інше ставиться в .venv-launcher/ із закріплених requirements.txt. macOS: ще Command Line
Tools (ffmpeg збирається з вихідного коду, ffmpeg.py). Windows: --ffmpeg ТЕКА з готовим результатом `ffmpeg.py --target windows-x64`.

У пакет (app/) іде лише дозволене з `git ls-files` (app_files): локальні аудіо гри й тексти Blizzard туди потрапити не можуть.
Новий незрозумілий файл у tools/, імпорт відсутнього модуля чи бібліотека без тексту ліцензії — зупинка збірки, а не тихий пропуск.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import importlib.metadata
import importlib.util
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import sysconfig
import zipfile
from pathlib import Path, PurePosixPath

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))      # `python -I` не додає теку скрипта
sys.path.insert(0, str(ROOT / "tools"))

NAME = "WC3UA"
BUNDLE_ID = "ua.wc3ua.launcher"
WORK, DIST, VENV = ROOT / "build-launcher", ROOT / "dist-launcher", ROOT / ".venv-launcher"
TAG_PREFIX = "launcher-v"
MACOS_MIN = "11.0"

# ---- що потрапляє в app/ (завжди ∩ git ls-files)
CODE_DIRS = ("tools/launcher/", "tools/studio/", "tools/aistudio/", "tools/ai_engines/")
CODE_SUFFIXES = {".py", ".json", ".html", ".css", ".js", ".mjs", ".svg", ".png", ".ico", ".woff2", ".txt"}
NOT_SHIPPED = {".md"}                                            # документація для розробників
DEV_ONLY = {f"tools/{n}" for n in (                              # інструменти розробки: у застосунку їм нічого робити
    "build_inventory.py", "build_uk_maps.py", "check_glyphs.py", "check_text_coverage.py", "contracts.py", "gen_poc.py",
    "guard_no_audio.py", "jscheck.mjs", "poc_texts.json", "run.py", "transcribe.py")}
DATA_DEV_ONLY = {"data/map-build-report.json"}
EXTERNAL = {"mlx_whisper"}      # сторонні модулі під захистом try: у пакеті їх свідомо немає
ALWAYS = ("PyCASC", "webview", "certifi", *{"darwin": ("webview.platforms.cocoa",),      # без них застосунок неповний
                                           "win32": ("webview.platforms.winforms",)}.get(sys.platform, ()))


class BuildError(Exception):
    pass


# ---------------------------------------------------------------- список файлів
def app_files(tracked: list[str]) -> list[str]:
    """Дозволені файли з відстежуваних git; незрозумілий файл у теках коду чи даних → BuildError (вирішити явно)."""
    out, unknown = [], []
    for f in sorted(set(tracked)):
        suffix = PurePosixPath(f).suffix.lower()
        if f in DEV_ONLY or f in DATA_DEV_ONLY or f.startswith("tools/fish-speech/"):
            continue
        if f.startswith("voices/") or (f.startswith("docs/voice-bible/") and suffix == ".md") or f == "LICENSE":
            out.append(f)
        elif f.startswith(CODE_DIRS) or re.fullmatch(r"tools/[^/]+", f):
            if suffix in CODE_SUFFIXES:
                out.append(f)
            elif suffix not in NOT_SHIPPED:
                unknown.append(f)
        elif f.startswith("data/"):
            (out if suffix in (".json", ".csv") else unknown).append(f)
        elif f.startswith("tools/"):
            unknown.append(f)
    import guard_no_audio
    unknown += guard_no_audio.violations(out)
    if unknown:
        raise BuildError("невідомо, чи можна це в пакет (packaging/launcher/build.py, app_files): " + ", ".join(sorted(unknown)))
    return out


def git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, check=True, text=True, encoding="utf-8").stdout


def version(describe: str | None, commit: str, date: str, dirty: bool) -> str:
    """Тег launcher-v1.2 → «1.2» (далі від тега — «1.2-3-gabc»); без тегів — дата коміту й короткий хеш."""
    v = describe.removeprefix(TAG_PREFIX) if describe else f"{date.replace('-', '.')}-{commit}"
    return v + ("-dirty" if dirty else "")


def git_version() -> str:
    r = subprocess.run(["git", "-C", str(ROOT), "describe", "--tags", "--match", f"{TAG_PREFIX}*"], capture_output=True, text=True)
    return version(r.stdout.strip() if r.returncode == 0 else None, git("rev-parse", "--short=7", "HEAD").strip(),
                   git("log", "-1", "--format=%cs").strip(), bool(git("status", "--porcelain", "--untracked-files=no").strip()))


def numeric_version(v: str) -> str:
    """Три числа для Info.plist і ресурсів Windows."""
    return ".".join([str(int(n)) for n in re.findall(r"\d+", v.split("-")[0])[:3]] or ["0"])


# ---------------------------------------------------------------- модулі, які імпортує код у app/
def imports(source: str) -> set[str]:
    """Усі абсолютні імпорти файлу (і всередині функцій): «a.b» та «a.b.c» для `from a.b import c` (c може бути підмодулем)."""
    out = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            out |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            out |= {node.module, *(f"{node.module}.{a.name}" for a in node.names if a.name != "*")}
    return out


def _exists(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, AttributeError, ValueError):
        return False


def required_modules(files: dict[str, str], exists=_exists) -> list[str]:
    """Модулі stdlib і сторонні, потрібні файлам {шлях: текст}; невідомий або не взятий у пакет → BuildError."""
    shipped = {PurePosixPath(f).parts[1].removesuffix(".py") for f in files}
    dev_only = {PurePosixPath(f).stem for f in DEV_ONLY}
    found, problems = set(ALWAYS), []
    for path, text in files.items():
        if path.startswith("tools/ai_engines/"):             # виконуються Python-ом окремих venv, не пакетом
            continue
        names = imports(text)
        for name in sorted(names):
            top = name.split(".")[0]
            if top in shipped or top in EXTERNAL:
                continue
            if top in dev_only:
                problems.append(f"{path}: {name} (лише для розробки, у пакет не входить)")
            elif exists(name):
                found.add(name)
            elif top in sys.stdlib_module_names or any(name.startswith(n + ".") and exists(n) for n in names):
                continue                                     # модуль іншої ОС (winreg) або ім'я, а не підмодуль
            else:
                problems.append(f"{path}: {name}")
    if problems:
        raise BuildError("немає модуля для пакета — додайте залежність у packaging/launcher/requirements.in, файл у app_files або "
                         "назву в EXTERNAL (build.py):\n  " + "\n  ".join(problems))
    return sorted(found)


# ---------------------------------------------------------------- ліцензії
def distribution_texts(name: str, dist) -> str:
    """Тексти ліцензій дистрибутива з wheel, інакше з packaging/launcher/licenses/<назва>.txt."""
    texts = [p.read_text(encoding="utf-8", errors="replace") for f in dist.files or []
             if re.search(r"dist-info/.*(licen[cs]e|copying|notice)", str(f), re.I) and (p := Path(str(dist.locate_file(f)))).is_file()]
    if not texts:
        own = HERE / "licenses" / ("pyobjc.txt" if name.startswith("pyobjc") else f"{name}.txt")
        if not own.is_file():
            raise BuildError(f"немає тексту ліцензії для {name}: додайте {own.relative_to(ROOT)}")
        texts = [own.read_text(encoding="utf-8")]
    return "\n\n".join(t.strip() for t in texts)


def python_licence() -> str:
    for p in (Path(os.__file__).parent / "LICENSE.txt", Path(sys.base_prefix) / "LICENSE.txt"):
        if p.is_file():
            return p.read_text(encoding="utf-8", errors="replace")
    raise BuildError("не знайдено LICENSE.txt інтерпретатора Python")


def notices(sources: list[str], ffmpeg: Path) -> str:
    """Текст THIRD-PARTY-NOTICES.txt: усе стороннє, що справді потрапило в пакет (`sources` — файли з аналізу PyInstaller)."""
    owner = {}
    for d in importlib.metadata.distributions():
        for f in d.files or []:
            owner[os.path.normcase(os.path.realpath(d.locate_file(f)))] = d
    used = {re.sub(r"[-_.]+", "-", d.metadata["Name"]).lower(): d
            for s in sources if (d := owner.get(os.path.normcase(os.path.realpath(s))))}
    used["pyinstaller"] = importlib.metadata.distribution("pyinstaller")
    build = (ffmpeg / "ffmpeg-build.txt").read_text(encoding="utf-8")
    parts = [("ffmpeg (окрема програма bin/ffmpeg, LGPL 2.1+)",
              "Незмінений вихідний код ffmpeg за посиланням нижче, зібраний із цими параметрами; сторонніх бібліотек немає.\n"
              f"{build}\n{(ffmpeg / 'COPYING.LGPLv2.1').read_text(encoding='utf-8')}"),
             (f"Python {platform.python_version()}", python_licence()),
             ("Бібліотеки всередині Python", (HERE / "licenses/python-runtime-libs.txt").read_text(encoding="utf-8"))]
    for extra, file in (("Runtime-бібліотеки mingw-w64 / LLVM у ffmpeg.exe", ffmpeg / "llvm-mingw-LICENSE.txt"),
                        ("Microsoft WebView2 SDK (бібліотеки у pywebview)", HERE / "licenses/webview2.txt")):
        if sys.platform.startswith("win"):
            parts.append((extra, file.read_text(encoding="utf-8")))
    for name, d in sorted(used.items()):
        parts.append((f"{d.metadata['Name']} {d.version} — https://pypi.org/project/{name}/{d.version}/", distribution_texts(name, d)))
    head = ("Сторонні компоненти лаунчера WC3UA та їхні ліцензії.\nКод проєкту — app/LICENSE, голоси — app/voices/LICENSE.md.\n\n"
            + "\n".join(f"  * {t}" for t, _ in parts))
    return head + "".join(f"\n\n\n{'=' * 100}\n{t}\n{'=' * 100}\n\n{body.strip()}" for t, body in parts) + "\n"


# ---------------------------------------------------------------- збірка
def target() -> str:
    machine = platform.machine().lower()
    t = {("darwin", "arm64"): "macos-arm64", ("darwin", "x86_64"): "macos-x86_64", ("win32", "amd64"): "windows-x64"}.get((sys.platform, machine))
    if not t:
        raise BuildError(f"ця платформа не підтримується: {sys.platform} {machine}")
    return t


def in_venv() -> bool:
    return Path(sys.prefix).resolve() == VENV.resolve()


def enter_venv(argv: list[str], python: str) -> int:
    """Створити/оновити .venv-launcher (лише закріплені версії з sha256) і перезапустити себе в ньому."""
    uv = shutil.which("uv")
    if not uv:
        raise BuildError("потрібен uv: macOS — brew install uv; Windows — winget install astral-sh.uv")
    py = VENV / ("Scripts/python.exe" if sys.platform.startswith("win") else "bin/python")
    req = str(HERE / "requirements.txt")
    subprocess.run([uv, "venv", "-q", "--allow-existing", "-p", python, str(VENV)], check=True)
    subprocess.run([uv, "pip", "sync", "-q", "--python", str(py), "--require-hashes", "--build-constraints", req, req], check=True)
    return subprocess.run([str(py), "-I", "-X", "utf8", str(Path(__file__).resolve()), *argv], cwd=ROOT).returncode


def prepared_ffmpeg(t: str, given: Path | None) -> Path:
    """Тека з bin/ffmpeg, ліцензією та ffmpeg-build.txt: передана готова або власна збірка (кеш за вмістом ffmpeg.py)."""
    import ffmpeg
    folder, recipe = given or WORK / "ffmpeg" / t, hashlib.sha256((HERE / "ffmpeg.py").read_bytes()).hexdigest()
    stamp = folder / "recipe"
    if not given and not (stamp.is_file() and stamp.read_text() == recipe):
        ffmpeg.build(t, folder, WORK / "cache")
        stamp.write_text(recipe)
    text = (folder / "ffmpeg-build.txt").read_text(encoding="utf-8")
    if f"target: {t}\n" not in text or not (folder / ffmpeg.exe_name(t)).is_file():
        raise BuildError(f"{folder}: це не збірка ffmpeg для {t}")
    return folder


def stage(files: list[str], into: Path) -> None:
    shutil.rmtree(into, ignore_errors=True)
    for f in files:
        src, dst = ROOT / f, into / f
        if src.is_symlink() or not src.is_file():
            raise BuildError(f"{f}: відстежується git, але це не звичайний файл на диску")
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)


def macos_minimum(folder: Path) -> str:
    """Найвища мінімальна версія macOS серед усіх Mach-O пакета."""
    best = (0,)
    for p in folder.rglob("*"):
        if p.is_file() and not p.is_symlink() and p.open("rb").read(4) in (b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe"):
            out = subprocess.run(["otool", "-l", str(p)], capture_output=True, text=True, check=True).stdout
            for v in re.findall(r"cmd LC_VERSION_MIN_MACOSX\s+cmdsize \d+\s+version ([\d.]+)|minos ([\d.]+)", out):
                best = max(best, tuple(int(x) for x in (v[0] or v[1]).split(".")))
    return ".".join(map(str, best))


def pack(folder: Path, out: Path) -> None:
    """Zip із текою/застосунком на верхньому рівні; на macOS — ditto (симлінки й права), без xattr збирача."""
    out.unlink(missing_ok=True)
    if sys.platform == "darwin":
        subprocess.run(["ditto", "-c", "-k", "--norsrc", "--noextattr", "--noqtn", "--keepParent", str(folder), str(out)], check=True)
        return
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p in sorted(folder.rglob("*")):
            if p.is_file():
                z.write(p, p.relative_to(folder.parent).as_posix())


def neutral_sysconfig(into: Path) -> None:
    """Копія _sysconfigdata без шляху інтерпретатора: uv вписує туди домашню теку збирача, а PyInstaller пакує модуль стисненим."""
    shutil.rmtree(into, ignore_errors=True)
    into.mkdir(parents=True)
    spec = None if sys.platform.startswith("win") else importlib.util.find_spec(sysconfig._get_sysconfigdata_name())
    if spec:
        text = Path(spec.origin).read_text(encoding="utf-8")
        for prefix in {sys.base_prefix, os.path.realpath(sys.base_prefix)}:
            text = text.replace(prefix, "/python")
        (into / Path(spec.origin).name).write_text(text, encoding="utf-8")


def build(ffmpeg_dir: Path | None) -> Path:
    t, ver = target(), git_version()
    files = app_files([f for f in git("ls-files", "-z").split("\0") if f])
    if "tools/launcher/app.py" not in files:
        raise BuildError("tools/launcher/app.py немає в git: лаунчера ще немає в цій гілці (нові файли спершу `git add`)")
    sources = {f: (ROOT / f).read_text(encoding="utf-8") for f in files if f.startswith("tools/") and f.endswith(".py")}
    modules = required_modules(sources)
    print(f"{NAME} {ver} {t}: {len(files)} файлів, {len(modules)} модулів", flush=True)
    ff = prepared_ffmpeg(t, ffmpeg_dir)
    work = WORK / t
    stage(files, work / "stage/app")
    (work / "stage/build-info.json").write_text(json.dumps({"version": ver, "target": t, "modules": modules}, indent=1), encoding="utf-8")
    neutral_sysconfig(work / "neutral")
    config = {"name": NAME, "neutral": str(work / "neutral"), "bundle_id": BUNDLE_ID, "version": ver, "numeric": numeric_version(ver), "macos_min": MACOS_MIN,
              "stage": str(work / "stage"), "ffmpeg": str(ff), "modules": modules, "notices": str(work / "THIRD-PARTY-NOTICES.txt")}
    (work / "config.json").write_text(json.dumps(config), encoding="utf-8")
    shutil.rmtree(work / "dist", ignore_errors=True)
    r = subprocess.run([sys.executable, "-I", "-X", "utf8", "-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN",
                        "--distpath", str(work / "dist"), "--workpath", str(work / "pyinstaller"), str(HERE / "launcher.spec")],
                       cwd=ROOT, env={**os.environ, "WC3UA_BUILD_CONFIG": str(work / "config.json")})
    if r.returncode:
        raise BuildError("PyInstaller завершився з помилкою")
    product = work / "dist" / (f"{NAME}.app" if sys.platform == "darwin" else NAME)
    if sys.platform == "darwin" and (need := macos_minimum(product)) and tuple(map(int, need.split("."))) > tuple(map(int, MACOS_MIN.split("."))):
        raise BuildError(f"пакет містить код для macOS {need}+, а Info.plist обіцяє {MACOS_MIN}")
    import smoke
    bad = smoke.content_problems(product)
    if bad:
        raise BuildError("у пакеті є зайве:\n  " + "\n  ".join(bad))
    DIST.mkdir(exist_ok=True)
    out = DIST / f"{NAME}-{ver}-{t}.zip"
    pack(product, out)
    print(f"{out}\n  {out.stat().st_size / 1e6:.1f} МБ  sha256 {hashlib.sha256(out.read_bytes()).hexdigest()}")
    return out


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ffmpeg", type=Path, help="готовий результат ffmpeg.py (обов'язково на Windows)")
    ap.add_argument("--python", default="3.11", help="інтерпретатор для .venv-launcher у синтаксисі uv (типово 3.11)")
    a = ap.parse_args(argv)
    try:
        if not in_venv():
            return enter_venv(argv, a.python)
        build(a.ffmpeg.resolve() if a.ffmpeg else None)
    except (BuildError, subprocess.CalledProcessError) as ex:
        print(f"ЗБІРКА НЕ ВДАЛАСЯ: {ex}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
