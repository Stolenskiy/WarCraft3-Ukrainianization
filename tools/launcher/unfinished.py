"""Позначка «запис у гру почався, але не закінчився»: вимкнули світло, убили процес, збій посеред файлів. Маніфести інсталяторів уже
знають про частину файлів, тож без позначки така гра виглядала б як повністю встановлена. Файл: data/local/launcher-unfinished.json."""
from __future__ import annotations

import json
import os
from pathlib import Path

PARTS = ("text", "campaigns", "voice", "skins")


def _file(root: Path) -> Path:
    return root / "data/local/launcher-unfinished.json"


def _load(root: Path) -> dict[str, list[str]]:
    try:
        d = json.loads(_file(root).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {g: [p for p in PARTS if p in v] for g, v in d.items() if isinstance(v, list)} if isinstance(d, dict) else {}


def _save(root: Path, d: dict[str, list[str]]) -> None:
    f = _file(root)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps({g: v for g, v in d.items() if v}, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, f)


def get(root: Path, game: Path | None) -> list[str]:
    return _load(root).get(str(game), []) if game else []


def begin(root: Path, game: Path, parts: list[str]) -> None:
    d = _load(root)
    d[str(game)] = [p for p in PARTS if p in parts or p in d.get(str(game), [])]
    _save(root, d)


def end(root: Path, game: Path, parts: list[str]) -> None:
    """Ці частини знову цілі: дописані до кінця або прибрані."""
    d = _load(root)
    d[str(game)] = [p for p in d.get(str(game), []) if p not in parts]
    _save(root, d)
