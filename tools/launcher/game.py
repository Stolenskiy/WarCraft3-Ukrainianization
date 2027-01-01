"""Що це за гра: версія, права на запис, чи запущена, чим запускати. Лише читання (крім проби запису, яка прибирає за собою)."""
from __future__ import annotations

import os
import re
import secrets
import subprocess
import sys
from pathlib import Path

INNER = {"x86_64", "x86", "data", "_retail_"}         # гравець часто вибирає теку всередині гри
WRITE_DIRS = ("", "Units", "UI", "fonts", "Campaign", "classic", "Backups")
APPS = ("x86_64/Warcraft III.app", "Warcraft III.app")
EXES = ("x86_64/Warcraft III.exe", "Warcraft III.exe")


def normalize(path: str) -> Path:
    """Тека гри з того, що вибрав гравець: саму гру (.app/.exe) чи її внутрішню теку піднімаємо до кореня."""
    p = Path(os.path.expanduser(path.strip().strip('"')))
    while p.parent != p and (p.name.lower() in INNER or p.suffix.lower() in (".app", ".exe")):
        p = p.parent
    return p


def _build_minor(game: Path) -> int | None:
    """N із «1.N…» у .build.info активної збірки; 2.x → 99. Репак пише там «1.» — тоді None."""
    try:
        rows = [ln.split("|") for ln in (game / ".build.info").read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()]
        cols = [c.split("!")[0] for c in rows[0]]
        recs = [dict(zip(cols, r, strict=False)) for r in rows[1:]]
    except (OSError, IndexError):
        return None
    rec = next((r for r in recs if r.get("Active") == "1"), recs[0] if recs else {})
    m = re.match(r"(\d+)\.(\d+)", rec.get("Version", ""))
    return None if not m else int(m[2]) if m[1] == "1" else 99


def flavor(game: Path) -> str:
    """classic-1.31 | reforged (1.32+) | legacy (до 1.31) | unknown."""
    minor = _build_minor(game)
    if (game / "_retail_").is_dir() or (minor or 0) >= 32:
        return "reforged"
    if minor is not None:
        return "classic-1.31" if minor == 31 else "legacy"
    if (game / "Data").is_dir():
        return "classic-1.31" if (game / "x86_64").is_dir() else "unknown"
    return "legacy" if any(p.suffix.lower() == ".mpq" for p in game.iterdir()) else "unknown"


def writable(game: Path) -> bool:
    """Справжня проба: створити й прибрати порожній файл у теках, куди ставимо. Симлінки (Mods/ репаку) оминаємо."""
    for sub in WRITE_DIRS:
        d = game / sub
        if sub and (d.is_symlink() or not d.is_dir()):
            continue
        probe = d / f".ua-probe-{secrets.token_hex(4)}"
        try:
            with open(probe, "xb"):
                pass
            probe.unlink()
        except OSError:
            return False
    return True


def _out(*cmd: str) -> str:
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=10)
        return r.stdout.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return ""


def running(game: Path) -> bool:
    """Чи запущена гра. macOS — саме ця копія (повний шлях процесу), Windows і Wine — будь-яка: шляху в списку немає."""
    if sys.platform.startswith("win"):
        return "warcraft iii.exe" in _out("tasklist", "/FI", "IMAGENAME eq Warcraft III.exe", "/NH").lower()
    if sys.platform == "darwin":
        roots = {str(game), os.path.realpath(game)}
        return any(ln.endswith("/Warcraft III") and any(ln.startswith(r + "/") for r in roots)
                   for ln in _out("ps", "-axo", "comm=").splitlines())
    return "Warcraft III.exe" in _out("ps", "-axo", "args=")


def executable(game: Path) -> Path | None:
    names = APPS if sys.platform == "darwin" else EXES
    return next((game / n for n in names if (game / n).exists()), None)
