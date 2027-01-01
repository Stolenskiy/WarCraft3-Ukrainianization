"""Наші українські переклади UI-таблиць Classic 1.31: UI/campaignstrings.txt, campaignstrings_exp.txt, machelpstrings.txt.

Джерела (ADR 0006): у git лише наш текст — `data/ui-translations/ui131.json`, ключований секцією + ключем
(+ позицією поля) або номером рядка `L<n>`; англійські шаблони лишаються в gitignored кеші
(data/local/cache/own-en/... з CASC гри, як FDF 1.31, tools/textpack.py own_source/ui_source).

Будова файлу: шаблон — власний файл гри 1.31. Замінюються лише наші поля значення (лапки, коми, кількість
полів і решта полів — без змін); решта рядків (коментарі, порожні, BOM, CRLF/LF, останній рядок без
переводу рядка) — байт у байт із шаблону.

Шляхи місій (третє поле MissionN): зібрана українська карта (`maps`) — `classic\\roc|tft\\<файл>`, решта — як у шаблоні
(`Campaign\\…`: за цим шляхом 1.31.1 відкриває EN-карту з CASC, а не файл у теці гри).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TABLE_PATH = ROOT / "data/ui-translations/ui131.json"

SECTION_RE = re.compile(r"^\[([^\]]+)\]")
KEY_RE = re.compile(r"^(\s*)([A-Za-z0-9_]+)=(.*)$")
MISSION_RE = re.compile(r"^Mission\d+$")


def load() -> dict:
    return json.loads(TABLE_PATH.read_text(encoding="utf-8"))


def split_fields(v: str) -> list[str]:
    """Значення Warcraft: поля через кому; поле в лапках може містити коми. Збірка назад — ','.join."""
    out, i, n = [], 0, len(v)
    while i <= n:
        if i < n and v[i] == '"':
            j = v.find('"', i + 1)
            while j != -1 and j + 1 < n and v[j + 1] != ",":
                j = v.find('"', j + 1)
            j = n - 1 if j == -1 else j
            out.append(v[i:j + 1])
            i = j + 2
        else:
            j = v.find(",", i)
            j = n if j == -1 else j
            out.append(v[i:j])
            i = j + 1
    return out


def _lines(text: str) -> list[str]:
    """Рядки з кінцями (лише \\n; \\r лишається в кінці рядка) — байти шаблону не змінюються."""
    return re.findall(r"[^\n]*\n|[^\n]+$", text)


def _read(path: Path) -> tuple[str, bool]:
    raw = path.read_bytes()
    bom = raw.startswith(b"\xef\xbb\xbf")
    return (raw[3:] if bom else raw).decode("utf-8"), bom


def _write(path: Path, text: str, bom: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((b"\xef\xbb\xbf" if bom else b"") + text.encode("utf-8"))


def build_campaign(template: Path, table: dict[str, dict[str, list[str]]], out: Path, maps: dict[str, str] | None = None) -> dict:
    """campaignstrings(_exp).txt: шаблон EN + таблиця {секція: {ключ: [поле, …]}}; maps — {файл: `classic/<roc|tft>/<файл>`}."""
    text, bom = _read(template)
    st = {"values": 0, "fields": 0, "unused": [], "mismatch": [], "missions": 0, "redirected": 0}
    used, sec, lines = set(), None, []
    for line in _lines(text):
        body = line.rstrip("\r\n")
        end = line[len(body):]
        sm = SECTION_RE.match(body)
        if sm:
            sec = sm.group(1)
        km = None if sec is None or body.lstrip().startswith("//") else KEY_RE.match(body)
        if km:
            key, fields = km.group(2), split_fields(km.group(3))
            row = table.get(sec, {}).get(key)
            if row is not None:
                used.add((sec, key))
                if len(row) > len(fields):
                    st["mismatch"].append(f"[{sec}] {key}")
                else:
                    fields[:len(row)] = ['"' + f + '"' for f in row]
                    st["values"] += 1
                    st["fields"] += len(row)
            if MISSION_RE.match(key) and len(fields) >= 3:
                st["missions"] += 1
                rel = (maps or {}).get(fields[2].strip().strip('"').replace("\\", "/").rsplit("/", 1)[-1].lower())
                if rel:
                    fields[2] = '"' + rel.replace("/", "\\") + '"'
                    st["redirected"] += 1
            body = f"{body[:km.start(3)]}{','.join(fields)}"
        lines.append(body + end)
    st["unused"] = [f"[{s}] {k}" for s, ks in table.items() for k in ks if (s, k) not in used]
    _write(out, "".join(lines), bom)
    return st


def build_plain(template: Path, table: dict[str, str], out: Path) -> dict:
    """machelpstrings.txt: шаблон EN + {`L<номер рядка>`: наш рядок}; інші рядки — байт у байт."""
    text, bom = _read(template)
    st = {"lines": 0, "unused": [], "mismatch": []}
    used, lines, n = set(), [], 0
    for line in _lines(text):
        n += 1
        body = line.rstrip("\r\n")
        end = line[len(body):]
        key = f"L{n}"
        if key in table:
            used.add(key)
            if not body.strip():
                st["mismatch"].append(key)
            else:
                body = table[key]
                st["lines"] += 1
        lines.append(body + end)
    st["unused"] = [k for k in table if k not in used]
    _write(out, "".join(lines), bom)
    return st
