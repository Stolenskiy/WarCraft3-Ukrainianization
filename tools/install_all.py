#!/usr/bin/env python3
"""Уся українська локалізація однією командою, для гравця: `python tools/run.py install-all [--game ШЛЯХ] [--yes]`.

Сама готує .venv, знаходить гру Classic 1.31, показує план, питає один раз і ставить усе: меню, підказки,
кампанії RoC і TFT (карти в classic/), субтитри та голоси з voices/. Текст — на перевіреному коміті upstream
(`tested_ref` цілі), щоб новіша версія перекладу не лишила місій без пари. Вмикає «Allow Local Files»: без нього
гра наших файлів не бачить. Відкат: `python tools/run.py uninstall`. Лише stdlib, працює й до setup.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from argparse import Namespace
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))   # `python -I` не додає теку скрипта
import doctor  # noqa: E402
import gameconf  # noqa: E402

import voices  # noqa: E402

ROOT = HERE.parent
TARGET = "classic-1.31"


def find_game(path: str | None) -> Path | None:
    if path:
        try:
            return gameconf.set_game_root(path)
        except ValueError as ex:
            print(ex)
            return None
    d = gameconf.describe()
    if not d["valid"]:
        print(f"Гру не знайдено ({d['path']}). Додайте шлях: python tools/run.py install-all --game \"<тека гри>\"")
        return None
    return Path(d["path"])


def choose_voices(root: Path) -> list[str]:
    """Чиста копія репозиторію не має вибору голосів (типово — лише власні записи): вмикаємо всі пакети з voices/."""
    if not (root / voices.CHOICE_REL).exists():
        packs = voices.authors(root)
        if packs:
            voices.save_choice(root, {"default": [voices.LOCAL, *packs]})
    return voices.load_choice(root)["default"]


def allow_local_files() -> bool:
    if sys.platform.startswith("win"):
        cmd = ["reg", "add", doctor.REG_PATH, "/v", doctor.REG_VALUE, "/t", "REG_DWORD", "/d", "1", "/f"]
    elif sys.platform == "darwin":
        cmd = ["defaults", "write", "com.blizzard.WarcraftIII", doctor.REG_VALUE, "-int", "1"]
    else:
        print(f"Увімкніть «Allow Local Files» у префіксі Wine: wine {doctor.REG_ADD}")
        return True
    return subprocess.run(cmd, capture_output=True).returncode == 0


def confirm() -> bool:
    try:
        return input("\nВстановити все це в гру? [т/Н] ").strip().lower() in ("т", "так", "y", "yes")
    except EOFError:
        return False


def main(a, setup, install) -> int:
    """setup(Namespace), install(Namespace) — команди tools/run.py (параметри, щоб не було циклічного імпорту)."""
    game = find_game(a.game)
    if game is None:
        return 1
    if (game / "_retail_").is_dir():
        print(f"{game} — це Reforged, а не Classic 1.31. Для Reforged: docs/install/reforged.md")
        return 1
    print(f"Гра: {game}\n\n1/3 Готую інструменти…")
    if setup(Namespace(dev_only=False, runtime=True)):
        print("Не вдалося підготувати інструменти: див. повідомлення вище (потрібні git та інтернет).")
        return 1
    parts = ["text"]
    if not shutil.which("ffmpeg"):
        print("Голос пропускаю: немає ffmpeg (macOS: brew install ffmpeg; Windows: winget install Gyan.FFmpeg). Текст ставиться без нього.")
    elif choose_voices(ROOT):
        parts.append("voice")
    ref = json.loads((ROOT / f"data/targets/{TARGET}.json").read_text(encoding="utf-8"))["tested_ref"]
    args = {"target": TARGET, "parts": ",".join(parts), "full": True, "ref": ref, "fdf_template": None, "fonts_from": None}
    print("\n2/3 Завантажую переклад і збираю місії (уперше ~35 МБ і кілька хвилин)…", flush=True)
    if install(Namespace(**args, apply=False)):
        return 1
    if not a.yes and not confirm():
        print("Нічого не встановлено.")
        return 1
    print("\n3/3 Встановлюю…", flush=True)
    if install(Namespace(**args, apply=True)):
        return 1
    if doctor.allow_local_files() is not True and not allow_local_files():
        print(f"УВАГА: увімкніть «Allow Local Files» самі, інакше гра лишиться англійською:\n  "
              f"{doctor.REG_ADD if doctor.is_windows() else doctor.MAC_DEFAULTS}")
    print("\nГотово. Повністю закрийте гру й запустіть знову. Прибрати все: python tools/run.py uninstall")
    return 0
