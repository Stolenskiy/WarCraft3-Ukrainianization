#!/usr/bin/env python3
"""Перебудова кампанійної карти Classic 1.31: EN-оригінал гри + український war3map.wts (лише stdlib).

Upstream-карти (warcraft-in-ua) перезбережені Reforged (w3i v31, editor 6109, у war3map.j нативи, яких у 1.31 немає;
чи відкриє їх 1.31.1 без змін, не з'ясовано). Тут беремо власну 1.31 EN-карту гри
(контейнер, рельєф, об'єкти — без змін: LAN-сумісність, ADR 0008) і міняємо лише тексти:
war3map.wts та, де поле w3i літеральне (не TRIGSTR), war3map.w3i через wc3map.patch_w3i. У скрипті retarget міняє
тільки шлях наступної карти `Campaign\\…` → `classic\\roc|tft\\…`: за шляхом `Campaign\\…` 1.31.1 відкриває EN-карту з CASC,
а не файл у теці гри (тест власника 2027-01-01).

Звідки українські тексти (порядок зіставлення):
  1. w3i — поля за позицією: TRIGSTR-посилання war3map.w3i у порядку байтів, EN[i] → UA[i];
  2. war3map.j — ключ «function <ім'я>» + порядок: у спільній функції з однаковою кількістю TRIGSTR
     i-те посилання EN → i-те UA;
  3. таблиця значень `data/campaign-131/pairs.json` {карта: {EN wts id: UA wts id}} — числові id, обрані
     читанням обох текстів (у git лише id, ADR 0005/0006);
  4. той самий STRING id: редактор не перенумеровує рядків, які не чіпали. Запобіжник: якщо в карті хоч одна
     пара з кроків 1–2 суперечить цьому (інший id І інший текст), крок для карти вимикається з попередженням;
     окрему пару відкидаємо, якщо різняться файл озвучки в мітці, кількість рядків або числа;
  5. власний переклад `campaign_translations.STRINGS[карта][text_key(EN-текст)]` — головніший за upstream;
     виправити вже український рядок можна й за відбитком того тексту (плюс точкові `WORD_FIXES`);
  6. двійник: той самий EN-текст уже перекладено в цій карті під іншим id.
Клавіша: EN виділяє літеру в назві (|cffffcc00B|r…), upstream її губить — дописуємо ` (|cffffcc00B|r)`.

Поза показом гравцю (лишаються як є): KEEP_EN, PLACEHOLDERS, не-текст (цифри/знаки, одна літера-клавіша) і рядки з мітками
редактора (EditorSuffix, Hotkey). Якщо видимий рядок лишився англійським, build_map падає: карта не
перебудовується й не ставиться (краще EN-карта гри, ніж напівперекладена).

CLI:  python -I tools/campaign131.py MAP [--en EN.w3m] [--ua UA.w3m] [--out OUT.w3m]
      MAP — ім'я файлу карти (prologue01.w3m); без --en/--ua бере з gitignored кешів (own-en, upstream full).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import struct
import sys
import zlib
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))   # `python -I` не додає теку скрипта
import campaign_translations as ct  # noqa: E402
import wc3map  # noqa: E402

REPO = Path(os.environ.get("WC3UA_ROOT") or Path(__file__).resolve().parent.parent)
PAIRS_PATH = Path(__file__).resolve().parent.parent / "data/campaign-131/pairs.json"
OBJECT_FILES = ("war3map.w3u", "war3map.w3t", "war3map.w3a", "war3map.w3b", "war3map.w3d", "war3map.w3h", "war3map.w3q")
SKIP_LABELS = {"EditorSuffix", "Hotkey"}           # мітки редактора: гравцю не показуються
W3I_KEYS = ("name", "author", "description", "players")
FUNC_RE = re.compile(r"^function\s+([A-Za-z0-9_]+)\s+takes", re.M)
TS_RE = re.compile(r"TRIGSTR_(\d+)")
WTS_HDR = re.compile(r"^[ \t]*STRING[ \t]+(\d+)[ \t]*(?:\r?\n)?", re.M)
CYR = re.compile(r"[А-Яа-яЇїІіЄєҐґ]")
LAT = re.compile(r"[A-Za-z]")
METHODS = ("w3i", "jfn", "meaning", "id", "own", "dup")
HOTKEY_MARK = re.compile(r"\|cffffcc00([A-Za-z])[A-Za-z]?\|r", re.I)


class Campaign131Error(Exception):
    pass


BAD_MAP = (KeyError, ValueError, IndexError, OSError, struct.error, zlib.error)      # чим падає розбір нечитної карти


def is_english(path) -> bool:
    """Карта читається, і в її war3map.wts немає кирилиці (тобто це оригінал, а не вже перекладена карта)."""
    try:
        return not CYR.search(wc3map.MapArchive(str(path)).read_file("war3map.wts").decode("utf-8-sig", "replace"))
    except BAD_MAP:
        return False


# ------------------------------------------------------------------ war3map.wts
def parse_wts(data: bytes) -> dict[int, tuple[str, str]]:
    """{STRING id: (текст, мітка з коментаря `// …`)} — коментар між `STRING n` і `{` не ламає розбір
    (wc3map.parse_wts його пропускає; upstream так переносить близько третини рядків)."""
    text = data.decode("utf-8-sig", "replace")
    out: dict[int, tuple[str, str]] = {}
    ms = list(WTS_HDR.finditer(text))
    for i, m in enumerate(ms):
        seg = text[m.end():(ms[i + 1].start() if i + 1 < len(ms) else len(text))]
        b, e = seg.find("{"), seg.rfind("}")
        if b < 0 or e < b:
            continue
        label = ""
        for line in seg[:b].splitlines():
            line = line.strip()
            if line.startswith("//"):
                part = line[2:].strip().split(",")[-1].strip()
                part = re.sub(r"\s*\(.*\)\s*$", "", part).strip()
                if part:
                    label = part
        out[int(m.group(1))] = (seg[b + 1:e].strip("\r\n"), label)
    return out


def write_wts(strings: dict[int, str], labels: dict[int, str] | None = None) -> bytes:
    """Канонічний wts (BOM, CRLF) у порядку id; мітка — коментарем (не текст для гравця)."""
    parts = ["\ufeff"]
    for sid in sorted(strings):
        label = (labels or {}).get(sid) or ""
        comment = f"// {label}\r\n" if label else ""
        parts.append(f"STRING {sid}\r\n{comment}{{\r\n{strings[sid]}\r\n}}\r\n\r\n")
    return "".join(parts).encode("utf-8")


def load_pairs() -> dict[str, dict[int, int]]:
    """Таблиця значень із git: {ім'я карти: {EN wts id: UA wts id}} (лише числа)."""
    raw = json.loads(PAIRS_PATH.read_text(encoding="utf-8"))
    return {k: {int(a): int(b) for a, b in v.items()} for k, v in raw.items() if not k.startswith("_")}


# ------------------------------------------------------------------ що в карті
@dataclass
class MapData:
    wts: dict[int, tuple[str, str]] = field(default_factory=dict)   # wts id -> (текст, мітка)
    j_refs: dict[str, list[int]] = field(default_factory=dict)      # function -> TRIGSTR id у порядку
    w3i_refs: list[int] = field(default_factory=list)               # TRIGSTR у war3map.w3i за порядком байтів
    w3i_raw: bytes = b""
    w3i_fields: dict[str, str] = field(default_factory=dict)        # провідні 4 поля (можуть бути літералами)
    object_refs: list[int] = field(default_factory=list)

    @property
    def refs(self) -> set[int]:
        return set(self.w3i_refs) | set(self.object_refs) | {i for ids in self.j_refs.values() for i in ids}


def read_map(path) -> MapData:
    m = wc3map.MapArchive(str(path))
    data = MapData()
    data.wts = parse_wts(m.read_file("war3map.wts"))
    j = m.read_file("war3map.j").decode("utf-8-sig", "replace")
    fns = [(mm.group(1), mm.start()) for mm in FUNC_RE.finditer(j)]
    for i, (name, start) in enumerate(fns):
        end = fns[i + 1][1] if i + 1 < len(fns) else len(j)
        ids = [int(x) for x in TS_RE.findall(j[start:end])]
        if ids:
            data.j_refs[name] = ids
    data.w3i_raw = m.read_file("war3map.w3i")
    data.w3i_refs = [int(x) for x in TS_RE.findall(data.w3i_raw.decode("latin-1"))]
    data.w3i_fields = {k: v for k, v in wc3map.parse_w3i(data.w3i_raw).items() if k in W3I_KEYS}
    for name in OBJECT_FILES:
        try:
            raw = m.read_file(name)
        except KeyError:
            continue
        data.object_refs += [int(x) for x in TS_RE.findall(raw.decode("latin-1"))]
    return data


# ------------------------------------------------------------------ зіставлення
def _is_trigstr(v: str) -> bool:
    return v.strip().upper().startswith("TRIGSTR_")


def _has_letters(v: str) -> bool:
    return bool(CYR.search(v) or LAT.search(v))


def _english_left(v: str) -> bool:
    return not CYR.search(v) and bool(LAT.search(v))


def _positional(en: MapData, ua: MapData) -> tuple[dict[int, tuple[int, str]], list[str]]:
    """Методи 1–2: w3i за позицією і war3map.j за ключем функції. Повертає ({EN id: (UA id, метод)}, попередження)."""
    out: dict[int, tuple[int, str]] = {}
    warn: list[str] = []
    if len(en.w3i_refs) != len(ua.w3i_refs):
        warn.append(f"w3i: кількість TRIGSTR EN {len(en.w3i_refs)} ≠ UA {len(ua.w3i_refs)} — позиційне зіставлення пропущено")
    else:
        for e, u in zip(en.w3i_refs, ua.w3i_refs, strict=True):
            out.setdefault(e, (u, "w3i"))
    for fn, eids in en.j_refs.items():
        uids = ua.j_refs.get(fn)
        if uids is not None and len(uids) == len(eids):
            for e, u in zip(eids, uids, strict=True):
                out.setdefault(e, (u, "jfn"))
    return out, warn


def _same_id_safe(en: MapData, ua: MapData, pos: dict[int, tuple[int, str]]) -> list[int]:
    """EN id, чия позиційна пара має інший id І інший текст, ніж рядок UA з тим самим id (порожньо = id можна вірити)."""
    return [e for e, (u, _m) in pos.items() if e != u and e in en.wts and e in ua.wts and u in ua.wts
            and ct.text_key(ua.wts[e][0]) != ct.text_key(ua.wts[u][0])]


def _sound(label: str) -> str:
    m = re.search(r"([^\\/]+)\.(?:mp3|wav|flac|ogg)$", label.strip(), re.I)
    return m.group(1).lower() if m else ""


def _same_string(en: tuple[str, str], ua: tuple[str, str]) -> bool:
    """Чи схожі рядки з однаковим id на той самий: файл озвучки, кількість рядків, числа."""
    a, b = _sound(en[1]), _sound(ua[1])
    if a and b and a != b:
        return False
    if _english_left(ua[0]):
        return True                              # текст усе одно не візьмемо
    def shape(v: str):
        return len(v.strip().splitlines()), sorted(re.findall(r"\d+", re.sub(r"\|c[0-9a-f]{8}", "", v, flags=re.I)))
    return shape(en[0]) == shape(ua[0])


def _with_hotkey(en_text: str, text: str) -> str:
    """Повертає літеру клавіші, яку EN-підказка виділяє рівно раз, а переклад не показує."""
    marks = HOTKEY_MARK.findall(en_text)
    if len(marks) != 1 or "|cffffcc00" in text.lower():
        return text
    return f"{text.rstrip()} (|cffffcc00{marks[0].upper()}|r)"


def pair_strings(name: str, en: MapData, ua: MapData, table: dict[int, int] | None = None) -> dict:
    """Зіставляє кожен EN-рядок wts з українським текстом. Повертає тексти, мітки, методи й звіт."""
    table = load_pairs().get(name, {}) if table is None else table
    in_script = {i for ids in en.j_refs.values() for i in ids}
    own_table = ct.STRINGS.get(name, {})
    pos, warn = _positional(en, ua)
    pairs: dict[int, tuple[int, str]] = dict(pos)
    for e, u in table.items():
        pairs.setdefault(e, (u, "meaning"))
    clash = _same_id_safe(en, ua, pos)
    if clash:
        warn.append(f"id: зіставлення за однаковим id вимкнено — суперечать позиційні пари {clash[:10]}")
    else:
        for e in en.wts:
            if e in ua.wts and (_same_string(en.wts[e], ua.wts[e]) or ct.text_key(ua.wts[e][0]) in own_table):
                pairs.setdefault(e, (e, "id"))
    word_fixes = ct.WORD_FIXES.get(name, [])

    texts: dict[int, str] = {}
    labels: dict[int, str] = {}
    methods: dict[int, str] = {}
    excluded = {"keep_en": [], "placeholder": [], "non_text": [], "editor": []}
    left_en: list[dict] = []
    for sid in sorted(en.wts):
        raw, label = en.wts[sid]
        labels[sid] = label
        text, method = raw, None
        if raw.strip() in ct.KEEP_EN:
            excluded["keep_en"].append(sid)
        elif raw.strip() in ct.PLACEHOLDERS:
            excluded["placeholder"].append(sid)
        elif not _has_letters(raw) or len(raw.strip()) == 1:
            excluded["non_text"].append(sid)
        elif label in SKIP_LABELS and sid not in in_script:      # «Hotkey» буває й на репліці зі скрипта
            excluded["editor"].append(sid)
            if sid in pairs and pairs[sid][0] in ua.wts:
                text = ua.wts[pairs[sid][0]][0]
        else:
            cand = None
            if sid in pairs:
                ua_id, method = pairs[sid]
                if ua_id in ua.wts:
                    cand = ua.wts[ua_id][0]
            fix = own_table.get(ct.text_key(cand)) if cand is not None else None   # якісна правка upstream-рядка
            if fix is not None and fix != cand:
                cand, method = fix, "own"
            for a, b in word_fixes if cand is not None else ():
                cand = cand.replace(a, b)
            own = own_table.get(ct.text_key(raw))                                  # наш переклад головніший за upstream
            if own is not None and own != cand:
                cand, method = own, "own"
            if cand is not None and not _english_left(cand):
                text, methods[sid] = _with_hotkey(raw, cand), method
            else:
                if cand is None:
                    why = "немає пари в upstream і власного перекладу"
                else:
                    text = cand if _english_left(cand) else raw
                    why = "upstream лишив англійською, власного перекладу немає"
                left_en.append({"id": sid, "reason": why, "text": text})
        texts[sid] = text

    done = {ct.text_key(en.wts[s][0]): texts[s] for s in reversed(list(methods))}   # перший перекладений двійник
    for x in list(left_en):
        twin = done.get(ct.text_key(en.wts[x["id"]][0]))
        if twin is not None:
            texts[x["id"]], methods[x["id"]] = twin, "dup"
            left_en.remove(x)

    w3i_changes, w3i_left = _w3i_literals(name, en.w3i_fields, ua.w3i_fields)
    left_en += w3i_left
    by_method = {m: sum(1 for v in methods.values() if v == m) for m in METHODS}
    missing = sorted(en.refs - set(en.wts))
    return {
        "map": name, "texts": texts, "labels": labels, "methods": methods, "w3i_changes": w3i_changes,
        "en_total": len(en.wts), "visible": sum(1 for s in en.wts if s not in
                                                 {i for v in excluded.values() for i in v}),
        "translated": len(methods), "by_method": by_method, "left_en": left_en,
        "excluded": {k: len(v) for k, v in excluded.items()}, "excluded_ids": excluded,
        "missing_refs": missing, "warnings": warn,
    }


def _w3i_literals(name: str, en_fields: dict[str, str], ua_fields: dict[str, str]):
    """Літеральні (не TRIGSTR) провідні поля w3i: пара за позицією → наш переклад; решта — EN-залишки."""
    changes, left = {}, []
    own_table = ct.STRINGS.get(name, {})
    for key in W3I_KEYS:
        ev = en_fields.get(key, "")
        if not ev or _is_trigstr(ev) or ev.strip() in ct.KEEP_EN or ev.strip() in ct.PLACEHOLDERS or not _has_letters(ev):
            continue
        uv = ua_fields.get(key, "")
        if uv and not _is_trigstr(uv) and uv != ev and not _english_left(uv):
            changes[key] = uv
            continue
        own = own_table.get(ct.text_key(ev))
        if own is not None:
            changes[key] = own
        else:
            left.append({"id": f"w3i.{key}", "reason": "літеральне поле w3i без пари й власного перекладу", "text": ev})
    return changes, left


# ------------------------------------------------------------------ перебудова
def build_map(en_path, ua_path, out_path) -> dict:
    """Пише перебудовану карту в out_path (контейнер EN-карти, замінені лише war3map.wts ± w3i).
    Кидає Campaign131Error, якщо лишився видимий EN-рядок або не знайдено EN-посилання в wts."""
    en_path, ua_path, out_path = Path(en_path), Path(ua_path), Path(out_path)
    name = en_path.name.lower()
    try:
        en, ua = read_map(en_path), read_map(ua_path)
    except BAD_MAP as ex:
        raise Campaign131Error(f"{name}: карта не читається ({type(ex).__name__}: {ex})") from ex
    rep = pair_strings(name, en, ua)
    if rep["missing_refs"]:
        raise Campaign131Error(f"{name}: у wts немає EN-рядків для посилань {rep['missing_refs'][:20]}")
    if rep["left_en"]:
        ids = ", ".join(str(x["id"]) for x in rep["left_en"][:20])
        raise Campaign131Error(
            f"{name}: лишилось EN видимих рядків {len(rep['left_en'])} (id: {ids}) — додайте пару в "
            f"{PAIRS_PATH.name} або власний переклад у campaign_translations.STRINGS")
    overrides: dict[str, bytes] = {"war3map.wts": write_wts(rep["texts"], rep["labels"])}
    if rep["w3i_changes"]:
        overrides["war3map.w3i"] = wc3map.patch_w3i(en.w3i_raw, **rep["w3i_changes"])
    try:
        data, _kept = wc3map.rebuild_map(str(en_path), overrides)
    except BAD_MAP as ex:
        raise Campaign131Error(f"{name}: архів не перепаковується ({type(ex).__name__}: {ex})") from ex
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(data)
    summary = {k: rep[k] for k in ("map", "en_total", "visible", "translated", "by_method", "left_en", "excluded",
                                   "missing_refs", "warnings")}
    summary.update({"overrides": sorted(overrides), "w3i_version": wc3map.parse_w3i(en.w3i_raw)["version"],
                    "out": str(out_path)})
    return summary


# ------------------------------------------------------------------ перехід між місіями
NEXT_RE = re.compile(rb'"Campaign\\\\(FrozenThrone\\\\)?([^"\\]*)"', re.I)
LITERAL_RE = re.compile(rb'"([A-Za-z0-9_]+)"')


def retarget_script(j: bytes, built: dict[str, str], known: set[str]) -> tuple[bytes, int]:
    """Шляхи наступних місій у war3map.j → наші карти. built: {файл: `classic/<roc|tft>/<файл>`} — зібрані; known — усі
    місії кампаній. Незібрана місія й титри лишаються на `Campaign\\…`. Голий префікс теки (TFT, кампанія Рексара: шлях
    складається з префікса, імені й розширення) міняємо, лише коли зібрано всі місії, названі в цьому скрипті."""
    named = {m.decode("ascii").lower() + ext for m in LITERAL_RE.findall(j) for ext in (".w3m", ".w3x")} & known
    n = 0

    def repl(m: re.Match) -> bytes:
        nonlocal n
        name = m.group(2).decode("latin-1").lower()
        if name:
            rel = built.get(name)
        else:
            rel = f"classic/{'tft' if m.group(1) else 'roc'}/" if named and named <= built.keys() else None
        if rel is None:
            return m.group(0)
        n += 1
        return b'"' + rel.replace("/", "\\\\").encode("latin-1") + b'"'

    return NEXT_RE.sub(repl, j), n


def retarget(path, built: dict[str, str], known: set[str]) -> int:
    """Переписує шляхи наступних місій у вже зібраній карті; повертає кількість замін."""
    path = Path(path)
    j, n = retarget_script(wc3map.MapArchive(str(path)).read_file("war3map.j"), built, known)
    if n:
        path.write_bytes(wc3map.rebuild_map(str(path), {"war3map.j": j})[0])
    return n


# ------------------------------------------------------------------ CLI
def _cache() -> Path:
    return Path(os.environ.get("WC3UA_ROOT") or Path(__file__).resolve().parent.parent) / "data/local/cache"


def _auto_paths(name: str) -> tuple[Path, Path]:
    """Типові місця в gitignored кешах: EN-карта з CASC (own-en) і upstream-карта повного кешу."""
    cache = _cache()
    en_dir = cache / "own-en/war3.w3mod/campaign"
    en = next((p for p in (en_dir / name, en_dir / "frozenthrone" / name) if p.is_file()), None)
    full = cache / "textpack" / "HEAD-full.json"
    sha = json.loads(full.read_text(encoding="utf-8"))["commit"] if full.is_file() else ""
    ua_dir = cache / "textpack" / sha / "full/files/classic"
    ua = next((p for p in (ua_dir / "roc" / name, ua_dir / "tft" / name) if p.is_file()), None)
    if en is None or ua is None:
        raise Campaign131Error(f"немає {'EN-карти' if en is None else 'upstream-карти'} {name} у кеші "
                               f"({cache}); вкажіть --en/--ua")
    return en, ua


def format_report(rep: dict) -> str:
    bm = rep["by_method"]
    ex = rep["excluded"]
    lines = [f"{rep['map']}: EN-рядків {rep['en_total']}, видимих {rep['visible']}, перекладено {rep['translated']}",
             f"  зіставлено: w3i {bm['w3i']}, функція j {bm['jfn']}, таблиця значень {bm['meaning']}, "
             f"однаковий id {bm['id']}, власний переклад {bm['own']}, двійник {bm['dup']}",
             f"  поза показом: KEEP_EN {ex['keep_en']}, плейсхолдери {ex['placeholder']}, не-текст {ex['non_text']}, "
             f"мітки редактора {ex['editor']}",
             f"  перебудовано: {', '.join(rep['overrides'])}; w3i v{rep['w3i_version']}; видимих EN лишилось {len(rep['left_en'])}",
             f"  записано: {rep['out']}"]
    for x in rep["left_en"]:
        lines.append(f"  EN лишився id {x['id']}: {x['reason']} — {x['text']}")
    for w in rep.get("warnings", []):
        lines.append(f"  УВАГА: {w}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("map", help="ім'я файлу карти (prologue01.w3m)")
    ap.add_argument("--en", type=Path, help="EN-карта 1.31 (типово з кешу own-en)")
    ap.add_argument("--ua", type=Path, help="карта upstream (типово з повного кешу textpack)")
    ap.add_argument("--out", type=Path, help="куди записати (типово data/local/cache/campaign131/<карта>)")
    a = ap.parse_args(argv)
    name = Path(a.map).name.lower()
    try:
        en, ua = (a.en, a.ua) if a.en and a.ua else _auto_paths(name)
        out = a.out or _cache() / "campaign131" / name
        print(format_report(build_map(en, ua, out)))
        return 0
    except Campaign131Error as ex:
        print(f"ПОМИЛКА: {ex}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
