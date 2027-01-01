#!/usr/bin/env python3
"""Перевірка готового артефакту ззовні, як у гравця: без репозиторію, Python, git і ffmpeg у PATH, з кирилицею й пробілами в шляху.

  python packaging/launcher/smoke.py [dist-launcher/WC3UA-….zip]      (без аргументу — найновіший zip)

Нічого не пише поза власною тимчасовою текою; гра — підробна. Потрібен git-репозиторій проєкту поруч: із ним звіряється вміст app/.
"""
from __future__ import annotations

import getpass
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NAME = "WC3UA"
WIN, MAC = sys.platform.startswith("win"), sys.platform == "darwin"
MEDIA = set("wav mp3 flac ogg opus m4a aac aif aiff webm w3x w3m mpq blp mdx mdl dds tga ttf otf fdf srt slk".split())
MAGIC = (b"OggS", b"ID3", b"fLaC", b"MPQ\x1a", b"HM3W", b"BLP1", b"BLP2", b"MDLX")
PRIVATE = re.compile(r"(^|/)(reference[^/]*|data/local|data/studio|audio|game-files|backups|models|\.git|\.venv[^/]*|\.env[^/]*|\.claude)(/|$)", re.I)
VOICE = re.compile(r"voices/[^/]+/units/.+\.flac")


def bundle_dir(product: Path) -> Path:
    """Те, що в застосунку зветься <bundle> (sys._MEIPASS)."""
    return product / ("Contents/Frameworks" if product.suffix == ".app" else "_internal")


def executable(product: Path) -> Path:
    return product / f"Contents/MacOS/{NAME}" if product.suffix == ".app" else product / f"{NAME}.exe"


def personal_strings() -> list[bytes]:
    """Що не має потрапити в артефакт: домашня тека, тека репозиторію, пошта git; ім'я користувача — якщо воно не службове."""
    mail = subprocess.run(["git", "-C", str(ROOT), "config", "user.email"], capture_output=True, text=True).stdout.strip()
    user = getpass.getuser()
    words = {str(Path.home()), str(ROOT), mail, user if len(user) > 5 and not user.startswith("runner") else ""} - {""}
    return [w.encode(enc) for w in words for enc in ("utf-8", "utf-16-le")]


def inflated(path: Path, data: bytes) -> bytes:
    """Вміст разом зі стисненим: код Python у бінарнику PyInstaller (кожен модуль — потік zlib) і в .zip інакше не видно."""
    parts = [data]
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            parts += [z.read(n) for n in z.namelist()]
    for m in re.finditer(rb"\x78[\x01\x5e\x9c\xda]", data):
        try:
            parts.append(zlib.decompressobj().decompress(data[m.start():], 1 << 24))
        except zlib.error:
            pass
    return b"\0".join(parts)


def content_problems(product: Path) -> list[str]:
    """Заборонене у вмісті: не з git у app/, аудіо й ресурси гри, приватні теки, особисті дані, посилання назовні."""
    tracked = set(subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z"], capture_output=True, check=True).stdout.decode("utf-8").split("\0"))
    app = (bundle_dir(product) / "app").resolve()
    bad, private = [], personal_strings()
    for p in sorted(product.rglob("*")):
        rel = p.relative_to(product).as_posix()
        if p.is_symlink():
            if not p.resolve().is_relative_to(product.resolve()) or os.path.isabs(os.readlink(p)):
                bad.append(f"посилання назовні: {rel}")
            continue
        if not p.is_file():
            continue
        data = p.read_bytes()
        mine = p.resolve().relative_to(app).as_posix() if p.resolve().is_relative_to(app) else None
        if mine is not None and mine not in tracked:
            bad.append(f"немає в git: app/{mine}")
        elif mine is not None and data != (ROOT / mine).read_bytes():
            bad.append(f"відрізняється від репозиторію: app/{mine}")
        if PRIVATE.search(mine if mine is not None else rel):
            bad.append(f"приватна тека: {rel}")
        media = p.suffix.lower().lstrip(".") in MEDIA or data.startswith(MAGIC) or (data[:4] == b"RIFF" and data[8:12] == b"WAVE")
        if media and not (mine and VOICE.fullmatch(mine)):
            bad.append(f"аудіо або ресурс гри: {rel}")
        if p == executable(product) or p.suffix in (".zip", ".pkg"):
            data = inflated(p, data)
        bad += [f"особисті дані збирача ({w.decode('utf-8', 'ignore')[:3]}…): {rel}" for w in private if w in data]
    return bad


def unpack(archive: Path, into: Path) -> Path:
    if MAC:
        subprocess.run(["ditto", "-x", "-k", str(archive), str(into)], check=True)
    else:
        with zipfile.ZipFile(archive) as z:
            z.extractall(into)
    top = [p.name for p in into.iterdir()]
    product = into / (f"{NAME}.app" if MAC else NAME)
    if top != [product.name]:
        raise SystemExit(f"у zip очікується лише {product.name}, є: {top}")
    return product


def clean_env(tmp: Path) -> dict[str, str]:
    """Середовище гравця: домашня тека порожня, у PATH лише система без Python, git і ffmpeg."""
    home = tmp / "Домівка гравця"
    home.mkdir()
    env = {"WC3UA_HOME": str(tmp / "Дані лаунчера"), "WC3UA_NO_DIALOG": "1", "WC3_GAME_ROOT": str(tmp / "Гра Warcraft III")}
    if WIN:
        keep = ("SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "PATHEXT", "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMDATA", "USERNAME")
        env |= {k: os.environ[k] for k in keep if k in os.environ}
        s32 = Path(os.environ["SYSTEMROOT"]) / "System32"
        for d in ("Local", "Roaming", "Temp"):
            (home / d).mkdir()
        return env | {"PATH": f"{s32};{s32 / 'Wbem'};{s32 / 'WindowsPowerShell/v1.0'}", "USERPROFILE": str(home),
                      "LOCALAPPDATA": str(home / "Local"), "APPDATA": str(home / "Roaming"), "TEMP": str(home / "Temp"), "TMP": str(home / "Temp")}
    links = tmp / "bin"
    links.mkdir()
    for d in ("/usr/bin", "/bin", "/usr/sbin", "/sbin"):
        for p in Path(d).iterdir():
            if not re.match(r"(python|pip|git|ffmpeg|ffprobe|uv)", p.name) and not (links / p.name).exists():
                (links / p.name).symlink_to(p)
    return env | {"HOME": str(home), "PATH": str(links), "TMPDIR": str(tmp), "LANG": "uk_UA.UTF-8"}


class Checks:
    def __init__(self) -> None:
        self.failed = 0

    def __call__(self, what: str, ok: bool, detail: str = "") -> None:
        self.failed += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {what}" + (f"\n     {detail}" if detail and not ok else ""), flush=True)


def run_checks(archive: Path, tmp: Path) -> int:
    check = Checks()
    product = unpack(archive, tmp / "Мій лаунчер")
    bundle, exe, env = bundle_dir(product), executable(product), clean_env(tmp)
    home, game = Path(env["WC3UA_HOME"]), Path(env["WC3_GAME_ROOT"])
    (game / "Data").mkdir(parents=True)
    (game / "Warcraft III.exe").write_bytes(b"")
    problems = content_problems(product)
    check("вміст: лише дозволене", not problems, "\n     ".join(problems[:30]))
    notices = (bundle / "THIRD-PARTY-NOTICES.txt").read_text(encoding="utf-8")
    check("ліцензії сторонніх компонентів", all(w in notices for w in ("ffmpeg.org/releases", "PyCASC", "pywebview", "pyinstaller", "openssl")))
    if WIN:       # так Explorer позначає файли, розпаковані з завантаженого zip
        for p in product.rglob("*"):
            if p.is_file():
                Path(f"{p}:Zone.Identifier").write_text("[ZoneTransfer]\nZoneId=3\n")
    files = sorted(p.relative_to(product).as_posix() for p in product.rglob("*"))

    def run(*args: str, cwd: Path = tmp, **extra: str) -> subprocess.CompletedProcess:
        try:
            return subprocess.run([str(exe), *args], cwd=cwd, env={**env, **extra}, capture_output=True, text=True, encoding="utf-8",
                                  errors="replace", timeout=180)
        except subprocess.TimeoutExpired as ex:
            return subprocess.CompletedProcess(args, -1, str(ex.stdout), f"зависло: {ex.stderr}")

    def signature(when: str) -> None:
        if MAC:
            r = subprocess.run(["codesign", "--verify", "--deep", "--strict", str(product)], capture_output=True, text=True)
            check(f"підпис .app цілий ({when})", r.returncode == 0, r.stderr)

    def tail(r: subprocess.CompletedProcess) -> str:
        return f"код {r.returncode}\n{r.stdout[-1500:]}\n{r.stderr[-3000:]}"

    signature("після розпакування")
    r = run("--self-check")
    check("усі модулі збірки імпортуються, сертифікати є (PyCASC, вікно)", r.returncode == 0 and '"ok": true' in r.stdout, tail(r))

    started = time.monotonic()
    r = run("--smoke")
    took = time.monotonic() - started
    lines = r.stdout.strip().splitlines()
    try:
        state = json.loads(lines[0]) if len(lines) == 1 else None
    except ValueError:
        state = None
    check("--smoke: сервер відповідає, один рядок JSON", r.returncode == 0 and isinstance(state, dict), tail(r))
    check("старт сервера не зависає (до 20 с)", took < 20, f"{took:.0f} с")
    seeded = [f for f in ("data/inventory-units.csv", "docs/voice-bible/orc.md", "voices/LICENSE.md") if not (home / f).is_file()]
    flacs = sorted((bundle / "app/voices").rglob("*.flac"))
    here = list((home / "voices").rglob("*.flac"))
    check("ресурси скопійовано в теку даних", not seeded and len(here) == len(flacs) > 0, f"бракує {seeded}; FLAC {len(here)}/{len(flacs)}")

    tools = bundle / "app/tools"
    r = run("-I", "-X", "utf8", str(tools / "check_voices.py"))
    check("дочірній скрипт через бінарник (check_voices.py, з ffmpeg пакета)", r.returncode == 0 and bool(r.stdout.strip()), tail(r))
    r = run("-I", str(tools / "casc_read.py"), "list")
    check("casc_read.py завантажує PyCASC (на підробній грі далі — помилка даних)", "ModuleNotFoundError" not in r.stderr and "ImportError" not in r.stderr
          and "casc_read.py" in r.stderr, tail(r))
    evil = tmp / "evil.py"
    evil.write_text(f"open({str(tmp / 'pwned')!r}, 'w').close()", encoding="utf-8")
    codes = [run("-I", str(evil)).returncode, run("-c", "print(1)").returncode, run("-I", "-m", "venv", "x").returncode]
    check("чужий скрипт, -c і -m відхилено", codes == [2, 2, 2] and not (tmp / "pwned").exists(), str(codes))

    ffmpeg, wav = bundle / "bin" / ("ffmpeg.exe" if WIN else "ffmpeg"), tmp / "проба.wav"
    chain = ("atrim=start=0:end=5,asetpts=PTS-STARTPTS,silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.08,areverse,"
             "afftdn=nf=-45:nr=10,adeclick,atempo=1.1,aresample=22050,asetrate=23000,afftfilt=real='re*1':imag='im*1':win_size=1024:overlap=0.75,"
             "highpass=f=80:t=q:w=0.7,lowpass=f=9000:t=q:w=0.7,equalizer=f=1000:t=q:w=1:g=2,bass=g=2:f=200:t=q:w=0.71,treble=g=2:f=4000:t=q:w=0.71,"
             "asoftclip=type=tanh,tremolo=f=30:d=0.2,aecho=0.9:0.9:13|19:0.3|0.2,volume=-1dB,alimiter=limit=0.97:level=0,ebur128=framelog=quiet,volumedetect")
    r = subprocess.run([str(ffmpeg), "-hide_banner", "-y", "-i", str(flacs[0]), "-af", chain, "-ar", "22050", "-ac", "1", "-sample_fmt", "s16", str(wav)],
                       env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    check("ffmpeg пакета: FLAC із voices/ → усі фільтри студії → WAV", r.returncode == 0 and wav.stat().st_size > 2000, r.stderr[-1500:])

    settings, own = home / "data/local/settings.json", home / "voices/мій-нік/voice.json"
    for p in (settings, own):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("{}", encoding="utf-8")
    (home / "data/inventory-units.csv").unlink()
    r = run("--smoke")
    check("другий запуск: зниклий ресурс повернуто, дані гравця цілі", r.returncode == 0 and (home / "data/inventory-units.csv").is_file()
          and settings.read_text() == own.read_text() == "{}", tail(r))

    blocker = tmp / "не тека"
    blocker.write_text("")
    r = run("--smoke", WC3UA_HOME=str(blocker))
    check("недоступна тека даних: код помилки й пояснення, без зависання", r.returncode == 1 and bool(r.stderr.strip()), tail(r))
    check("застосунок нічого не пише у власний пакет", files == sorted(p.relative_to(product).as_posix() for p in product.rglob("*")))
    signature("після роботи")
    return check.failed


def newest() -> Path:
    zips = sorted((ROOT / "dist-launcher").glob(f"{NAME}-*.zip"), key=lambda p: p.stat().st_mtime)
    if not zips:
        raise SystemExit("немає dist-launcher/*.zip — спершу build.py")
    return zips[-1]


def main(argv: list[str]) -> int:
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="replace")
    archive = Path(argv[0]).resolve() if argv else newest()
    print(f"{archive.name}: {archive.stat().st_size / 1e6:.1f} МБ")
    tmp = Path(tempfile.mkdtemp(prefix="wc3ua smoke ґанок-")).resolve()
    try:
        failed = run_checks(archive, tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("артефакт придатний" if not failed else f"перевірок не пройдено: {failed}")
    return int(failed > 0)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
