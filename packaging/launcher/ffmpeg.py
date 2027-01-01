#!/usr/bin/env python3
"""Мінімальний ffmpeg для лаунчера: власна збірка з офіційного вихідного коду, ліцензія LGPL 2.1+.

Чому не готовий бінарник: у imageio-ffmpeg (і більшості готових збірок) ffmpeg зібрано з --enable-gpl і десятками статичних
бібліотек (x264, x265 …): для передачі далі потрібен вихідний код кожної. Тут — жодної сторонньої бібліотеки, один закріплений
архів із ffmpeg.org, 2–4 МБ замість 50–100, і лише звук: усі вбудовані аудіофільтри, WAV/FLAC (і читання mp3/ogg).

  python packaging/launcher/ffmpeg.py --target macos-arm64|macos-x86_64|windows-x64 --out ТЕКА

macOS: потрібні Command Line Tools. windows-x64: крос-компіляція на macOS або Linux x86_64 закріпленим llvm-mingw (завантажується
сам, ~100 МБ, у кеш); на самій Windows не збирається — готовий файл дають build.py через --ffmpeg (так робить launcher.yml).
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

VERSION = "9.0.3"
URL = f"https://ffmpeg.org/releases/ffmpeg-{VERSION}.tar.xz"
SHA256 = "ca9648b3add91f598ae8fecdddc18d8e58adc210efff22fd14a3ed39664aa7da"
LICENCE_FILE = "COPYING.LGPLv2.1"
MINGW_LICENCE = "llvm-mingw-LICENSE.txt"      # статично вкомпільовані runtime-бібліотеки Windows-збірки
MACOS_MIN = "11.0"
MINGW = "https://github.com/mstorsjo/llvm-mingw/releases/download/20261215/llvm-mingw-20261215-ucrt-"
MINGW_HOSTS = {      # платформа збирача → (архів, sha256)
    "darwin": ("macos-universal.tar.xz", "b4351e7d29b9b0a706802a29e9006b0c617e06608d8d781d521d463c783bf46c"),
    "linux": ("ubuntu-22.04-x86_64.tar.xz", "7f4e94c4c3a22644d55d161c15c3c0cb4aae2373a83af87e460bb8c0af7058be"),
}

# Фільтри, якими користується студія й голосові пакети; решту вбудованих аудіофільтрів вмикаємо теж (коштує ~1 МБ).
REQUIRED_FILTERS = ("aecho", "adeclick", "afftdn", "afftfilt", "alimiter", "areverse", "aresample", "asetpts", "asetrate",
                    "asoftclip", "atempo", "atrim", "bass", "ebur128", "equalizer", "highpass", "lowpass", "silenceremove",
                    "treble", "tremolo", "volume", "volumedetect")
DECODERS = ("flac,pcm_s16le,pcm_s16be,pcm_s24le,pcm_s32le,pcm_u8,pcm_f32le,pcm_f64le,pcm_alaw,pcm_mulaw,adpcm_ms,adpcm_ima_wav,"
            "mp3float,vorbis")
CONFIGURE = ["--disable-everything", "--disable-autodetect", "--disable-doc", "--disable-network", "--disable-debug",
             "--disable-x86asm", "--disable-ffplay", "--disable-ffprobe", "--disable-avdevice", "--enable-protocol=file,pipe",
             "--enable-demuxer=wav,flac,mp3,ogg", "--enable-muxer=wav,flac,null", "--enable-parser=flac,mpegaudio,vorbis",
             f"--enable-decoder={DECODERS}", "--enable-encoder=flac,pcm_s16le,pcm_s24le,pcm_f32le,wrapped_avframe"]
TARGETS = {
    "macos-arm64": ["--arch=arm64", "--cc=clang -arch arm64", f"--extra-cflags=-mmacosx-version-min={MACOS_MIN}",
                    f"--extra-ldflags=-mmacosx-version-min={MACOS_MIN}"],
    "macos-x86_64": ["--enable-cross-compile", "--target-os=darwin", "--arch=x86_64", "--cc=clang -arch x86_64",
                     f"--extra-cflags=-mmacosx-version-min={MACOS_MIN}", f"--extra-ldflags=-mmacosx-version-min={MACOS_MIN}"],
    "windows-x64": ["--enable-cross-compile", "--target-os=mingw32", "--arch=x86_64", "--cross-prefix=x86_64-w64-mingw32-",
                    "--extra-ldflags=-static"],
}


def fetch(url: str, sha256: str, cache: Path) -> Path:
    """Закріплений файл у кеші; sha256 перевіряється щоразу — і для кешу, і для щойно завантаженого."""
    p = cache / url.rsplit("/", 1)[1]
    if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest() != sha256:
        cache.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(url, timeout=120) as r:
            data = r.read()
        if hashlib.sha256(data).hexdigest() != sha256:
            raise SystemExit(f"sha256 не збігається з закріпленим: {url}")
        p.write_bytes(data)
    return p


def unpack(archive: Path, into: Path) -> Path:
    """Розпакувати tar у порожню теку; повертає єдину теку верхнього рівня."""
    with tarfile.open(archive) as t:
        t.extractall(into, filter="data")
    return next(into.iterdir())


def exe_name(target: str) -> str:
    return "ffmpeg.exe" if target.startswith("windows") else "ffmpeg"


def configure_args(target: str, src: Path) -> list[str]:
    names = re.findall(r"\bff_af_(\w+)", (src / "libavfilter/allfilters.c").read_text(encoding="utf-8"))
    missing = sorted(set(REQUIRED_FILTERS) - set(names))
    if missing:
        raise SystemExit(f"ffmpeg {VERSION}: немає потрібних фільтрів: {', '.join(missing)}")
    return [*CONFIGURE, *TARGETS[target], "--enable-filter=" + ",".join(sorted({*names, "anull"}))]


def build(target: str, out: Path, cache: Path) -> Path:
    """Зібрати ffmpeg для `target` у `out` (бінарник, ліцензія, ffmpeg-build.txt із рядком configure)."""
    archive = fetch(URL, SHA256, cache)
    out.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    with tempfile.TemporaryDirectory(prefix="wc3ua-ffmpeg-") as tmp:      # configure не терпить пробілів у шляху
        for d in ("src", "mingw"):
            (Path(tmp) / d).mkdir()
        src = unpack(archive, Path(tmp) / "src")
        if target.startswith("windows"):
            if sys.platform not in MINGW_HOSTS:
                raise SystemExit("ffmpeg для Windows збирається на macOS або Linux; на Windows передайте готовий файл через --ffmpeg")
            name, sha = MINGW_HOSTS[sys.platform]
            mingw = unpack(fetch(MINGW + name, sha, cache), Path(tmp) / "mingw")
            env["PATH"] = f"{mingw / 'bin'}{os.pathsep}{env['PATH']}"
            texts = [mingw / "LICENSE.TXT", *sorted((mingw / "x86_64-w64-mingw32/share/mingw32").glob("COPYING*"))]
            (out / MINGW_LICENCE).write_text("\n\n".join(f"===== {p.name} =====\n{p.read_text(encoding='utf-8', errors='replace')}"
                                                        for p in texts), encoding="utf-8")
        args = configure_args(target, src)
        for cmd in (["sh", "./configure", *args], ["make", f"-j{os.cpu_count() or 2}", exe_name(target)]):
            r = subprocess.run(cmd, cwd=src, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
            if r.returncode:
                raise SystemExit(f"ffmpeg: {cmd[:2]} → {r.returncode}\n{r.stdout[-3000:]}\n{r.stderr[-3000:]}")
        config = (src / "config.h").read_text(encoding="utf-8")
        if "#define CONFIG_GPL 0" not in config or "#define CONFIG_NONFREE 0" not in config:
            raise SystemExit("ffmpeg: збірка вийшла не LGPL")
        components = (src / "config_components.h").read_text(encoding="utf-8")
        off = [f for f in REQUIRED_FILTERS if f"#define CONFIG_{f.upper()}_FILTER 1" not in components]
        if off:
            raise SystemExit(f"ffmpeg: configure вимкнув потрібні фільтри: {', '.join(off)}")
        shutil.copy2(src / exe_name(target), out / exe_name(target))
        shutil.copy2(src / LICENCE_FILE, out / LICENCE_FILE)
    (out / "ffmpeg-build.txt").write_text(
        f"ffmpeg {VERSION}\nsource: {URL}\nsha256: {SHA256}\ntarget: {target}\nconfigure: {' '.join(args)}\n", encoding="utf-8")
    return out / exe_name(target)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--target", required=True, choices=sorted(TARGETS))
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--cache", type=Path, default=Path(__file__).resolve().parents[2] / "build-launcher/cache")
    a = ap.parse_args(argv)
    p = build(a.target, a.out.resolve(), a.cache)
    print(f"{p} ({p.stat().st_size / 1e6:.1f} МБ)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
