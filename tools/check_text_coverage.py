"""Покриття перекладу: які англійські рядки гри ще не мають українського в збудованому текст-паку. Лише stdlib.

  python tools/check_text_coverage.py [--target classic-1.31] [--out data/local/coverage-report.md]

Джерела (усе в gitignored кеші, в git не потрапляє нічого):
  * UA — збудований пак `data/local/cache/build/<ціль>/` (Units/*.txt, UI/framedef/*.fdf);
    файлу, якого немає в збудованому дереві, узято з upstream-кешу `data/local/cache/textpack/<sha>/light/files/`
    (у звіті позначено). Якщо є повний кеш (`HEAD-full.json` + `textpack/<sha>/full/files/`), додатково звіряються
    кампанії (карти `classic/{roc,tft}/*.w3m|x` — рядки `war3map.wts` всередині карти, EN-оригінали з CASC гри) і
    фільми (субтитри `movies/captions/*.srt` vs EN-субтитри CASC). Немає повного кешу → примітка в звіті.
    Рядок карти, наявний у власній таблиці tools/campaign_translations.py, рахується перекладеним
    (власні переклади накладаються на upstream-карту під час збірки, tools/textpack.py build).
  * EN — власні файли гри: Units/*.txt читаються з CASC (tools/casc_read.py, PyCASC) у кеш
    `data/local/cache/own-en/`; UI framedef — з раніше витягнутого шаблону `data/local/cache/own/own-fdf/`.
    Немає гри/PyCASC → режим без EN-бази: рахуємо лише порожні значення UA (покриття не вираховується).
Рядок = пара (id секції, ключ) у *.txt, id у *.fdf, запис `STRING n` у war3map.wts або субтитр у *.srt.
Не перекладені: значення відсутнє або збігається з EN.
Ключі гарячих клавіш (hotkey/researchhotkey/unhotkey) не перекладаються — з підрахунку виключені.
Титри-карти Blizzard, згадки «Blizzard Entertainment» та службові «(null)» — окремим розділом
«Поза підрахунком».
Звіт пишеться в data/local/ (gitignored), у консоль — коротке зведення.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))   # `python -I` не додає теку скрипта
import campaign_translations  # noqa: E402
import fdf_strings  # noqa: E402

ROOT = Path(os.environ.get("WC3UA_CONTRACTS_ROOT") or Path(__file__).resolve().parent.parent)   # корінь із data/local
BUILD_RE = re.compile(r"^\[([^\]]+)\]")
KEY_RE = re.compile(r"^([A-Za-z0-9_]+)(?::[^=]*)?=(.*)$", re.S)
# Ідентифікатори рушія та клавіші: значення — коди замовлень/залежностей, переклад зламав би гру.
NON_TRANSLATABLE = {"hotkey", "researchhotkey", "unhotkey",
                    "order", "orderon", "orderoff", "requires", "dependencyor"}
FMT_RE = re.compile(r"%(?:\d+\$)?[-+ #0]*\d*(?:\.\d+)?[sdifxXc%]")
MARKUP_RE = re.compile(r"\|[cC][0-9a-fA-F]{8}|\|[rR]")
ROMAN_RE = re.compile(r"[IVXLC]+")
TRUNC = 90


def translatable(v: str) -> bool:
    """Не перекладається: один символ («?», «--»), лише цифри/знаки й %-специфікатори («(+3)», «100%», «%s%s»)
    або суто римські цифри («(II)») — однакові в усіх мовах."""
    body = FMT_RE.sub("", MARKUP_RE.sub("", v).strip()).strip()
    if len(body) <= 1 or not re.search(r"[A-Za-zА-Яа-яЇїІіЄєҐґ]", body):
        return False
    return not ROMAN_RE.fullmatch(re.sub(r"[^A-Za-zА-Яа-яЇїІіЄєҐґ]", "", body))


class CoverageError(Exception):
    pass


# ------------------------------------------------------------------ парсинг
def _unq(v: str) -> str:
    v = v.strip()
    return v[1:-1] if len(v) >= 2 and v[0] == v[-1] == '"' else v


def parse_txt(path: Path) -> dict[str, dict[str, str]]:
    """Секції `[id]` → {ключ (нижній регістр, без :варіанта) -> значення без лапок}. Перший дубль ключа виграє."""
    out: dict[str, dict[str, str]] = {}
    cur: dict[str, str] | None = None
    for ln in path.read_text(encoding="utf-8-sig").splitlines():
        if BUILD_RE.match(ln):
            cur = out.setdefault(BUILD_RE.match(ln).group(1), {})  # noqa: B909 — дублікат секції зливаємо
        elif cur is not None and not ln.lstrip().startswith("//"):
            m = KEY_RE.match(ln)
            if m:
                cur.setdefault(m.group(1).lower(), _unq(m.group(2)))
    return out


def entries_of(parse: dict[str, dict[str, str]]) -> dict[tuple[str, str], str]:
    return {(sid, k): v for sid, ks in parse.items() for k, v in ks.items()}


def category(rel: str) -> str:
    name = rel.rsplit("/", 1)[-1].lower()
    if rel.startswith("UI/"):
        return "UI (framedef)"
    if "skinstrings" in name:
        return "Скіни (додані паком, EN-бази немає)"
    kind = ("unitstrings" in name and "Юніти" or "abilitystrings" in name and "Здібності"
            or "upgradestrings" in name and "Вдосконалення" or "itemstrings" in name and "Предмети"
            or "commandstrings" in name and "Команди" or "unitglobalstrings" in name and "Глобальні (юніти)"
            or "Інше")
    if name.startswith("campaign"):
        return f"Кампанія: {kind}"
    if name.startswith("item") or name.startswith("command"):
        return kind
    return kind


# ------------------------------------------------------------------ EN-база
def en_txt_dir() -> Path | None:
    """Витягнути EN Units/*.txt з CACS гри в gitignored кеш (один раз); None = EN-база недоступна."""
    out = ROOT / "data/local/cache/own-en/war3.w3mod/_locales/enus.w3mod/units"
    if out.is_dir() and list(out.glob("*.txt")):
        return out
    try:
        import casc_read  # потребує PyCASC і теки гри
        casc = casc_read.CASC()
        paths = casc.load_tree()
        out.mkdir(parents=True, exist_ok=True)
        prefix = "war3.w3mod\\_locales\\enus.w3mod\\units\\"
        got = 0
        for p, ek in paths.items():
            if not p.lower().startswith(prefix.lower()) or not p.lower().endswith(".txt"):
                continue
            (out / p[len(prefix):]).write_bytes(casc.read_tree_file(ek))
            got += 1
        return out if got else None
    except Exception:                                       # немає гри/PyCASC — працюємо без EN
        return None


def en_fdf_dir() -> Path | None:
    d = ROOT / "data/local/cache/own/own-fdf/war3.w3mod/_locales/enus.w3mod/ui/framedef"
    return d if d.is_dir() and list(d.glob("*.fdf")) else None


def casc_extract_dir(prefix: str, out: Path, exts: tuple[str, ...]) -> Path | None:
    """Витягнути з CASC файли `war3.w3mod\\<prefix>\\*.<exts>` у gitignored кеш out (один раз).
    Шляхи CASC зі зворотними слешами; None = немає гри/PyCASC."""
    if out.is_dir() and any(out.rglob(f"*{exts[0]}")):
        return out
    try:
        import casc_read  # потребує PyCASC і теки гри
        casc = casc_read.CASC()
        paths = casc.load_tree()
        out.mkdir(parents=True, exist_ok=True)
        low = f"{prefix.lower()}\\"
        got = 0
        for p, ek in paths.items():
            pl = p.lower()
            if not pl.startswith(low) or not pl.endswith(exts):
                continue
            dst = out / p[len(prefix) + 1:].replace("\\", "/")
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(casc.read_tree_file(ek))
            got += 1
        return out if got else None
    except Exception:                                       # немає гри/PyCASC — пропускаємо
        return None


# ------------------------------------------- кампанії (карти) і фільми (субтитри), повний кеш
def _norm(v: str) -> str:
    return " ".join(v.replace("|r", "").replace("|c", "|c").split()).strip()


def parse_srt(path: Path) -> list[str]:
    """Субтитри SRT → список текстів блоків у порядку (блок = номер, таймкод, текст)."""
    blocks = re.split(r"\r?\n\r?\n", path.read_text(encoding="utf-8-sig", errors="replace").strip())
    out = []
    for b in blocks:
        lines = [ln for ln in b.strip().splitlines()]
        if len(lines) >= 3:
            out.append("\n".join(lines[2:]).strip())
        elif len(lines) == 2:
            out.append(lines[1].strip())
    return out


def _read_wts_text(path: Path) -> str:
    import wc3map
    return wc3map.MapArchive(str(path)).read_file("war3map.wts").decode("utf-8-sig", "replace")


def compare_map(name: str, en_p: Path, ua_p: Path) -> dict | None:
    """Рядки war3map.wts всередині карти: перекладено / лишилось EN. None = карту не вдалося прочитати.

    Використовує парсер і правила видимості з tools/contracts.py: блоки з `//`-коментарем між `STRING n` і `{`
    теж читаються, а рядки зіставляються за відбитком EN-тексту (upstream перенумеровує STRING-id).
    Рядок вважається перекладеним, якщо upstream переклав його АБО якщо його є у власній таблиці
    campaign_translations.STRINGS (ключ — відбиток наявного тексту, як у patch_map).
    «Blizzard Entertainment» — торговельна марка, «(null)» — артефакт редактора: обидва поза підрахунком."""
    import contracts
    try:
        en = contracts.parse_wts(_read_wts_text(en_p))
        ua = contracts.parse_wts(_read_wts_text(ua_p))
    except Exception as ex:
        return {"error": str(ex)}
    own = campaign_translations.STRINGS.get(name, {})
    skip = sum(1 for text, _label in en.values() if text.strip() in campaign_translations.KEEP_EN)
    placeholder = sum(1 for text, _label in en.values() if text.strip() in campaign_translations.PLACEHOLDERS)
    en_by_key = {campaign_translations.text_key(text): (sid, text)
                 for sid, (text, label) in en.items() if contracts._wts_visible(text, label)}
    misses, ok, own_used = [], 0, 0
    for sid, (text, label) in ua.items():
        if not contracts._wts_visible(text, label):
            continue
        key = campaign_translations.text_key(text)
        final = own.get(key, text)
        if key in own:
            own_used += 1
        if contracts._is_english_left(final):
            esid, etext = en_by_key.get(key, (sid, text))
            misses.append((f"STRING {esid}", "", "лишилось англійським", etext))
        else:
            ok += 1
    return {"misses": misses, "ok": ok, "en": ok + len(misses), "skip": skip, "placeholder": placeholder,
            "own": own_used, "ua_only": sorted(set(ua) - set(en))}


def count_map_strings(name: str, en_p: Path) -> int | str:
    """Кількість ігрових EN-рядків у карті (для рядка звіту «поза підрахунком»), за правилами contracts."""
    import contracts
    try:
        en = contracts.parse_wts(_read_wts_text(en_p))
    except Exception:
        return "—"
    return sum(1 for text, label in en.values() if contracts._wts_visible(text, label))


def compare_srt(en_p: Path, ua_p: Path) -> dict:
    """Субтитри: блоки зіставляються за порядком; перекладено = текст змінився."""
    en, ua = parse_srt(en_p), parse_srt(ua_p)
    misses, ok = [], 0
    for i, ev in enumerate(en):
        if not translatable(ev):
            continue
        uv = ua[i] if i < len(ua) else ""
        if not uv.strip() or _norm(uv) == _norm(ev):
            misses.append((f"#{i + 1}", "", "лишилось англійським", ev))
        else:
            ok += 1
    return {"misses": misses, "ok": ok, "en": ok + len(misses)}


def full_parts(files: list, en_missing: list[str], excluded: list, log=print) -> bool:
    """Кампанії та фільми з повного upstream-кешу vs EN-оригінали гри (CASC). True = повний кеш є.
    Титри-карти та карти, які не читає wc3map.py, йдуть в excluded (окремо від підрахунку покриття)."""
    head = ROOT / "data/local/cache/textpack/HEAD-full.json"
    try:
        commit = json.loads(head.read_text(encoding="utf-8"))["commit"]
    except (OSError, ValueError, KeyError):
        return False
    up = ROOT / "data/local/cache/textpack" / commit / "full/files"
    if not up.is_dir():
        return False
    tally = {"skip": 0, "placeholder": 0}

    def add(rel: str, cat: str, res: dict | None) -> None:
        if res is None:
            return
        if "error" in res:
            excluded.append({"rel": rel, "en": "—", "why": f"не читається wc3map.py: {res['error']}"})
            return
        tally["skip"] += res.get("skip", 0)
        tally["placeholder"] += res.get("placeholder", 0)
        src = "upstream full + CASC" + (" + власні" if res.get("own") else "")
        files.append({"rel": rel, "category": cat, "en": res["en"], "ok": res["ok"],
                      "miss": len(res["misses"]), "source": src, "misses": res["misses"]})

    if (up / "movies/captions").is_dir():
        en_srt = casc_extract_dir("war3.w3mod\\_locales\\enus.w3mod\\movies\\captions",
                                  ROOT / "data/local/cache/own-en/war3.w3mod/_locales/enus.w3mod/movies/captions",
                                  (".srt",))
        if en_srt is None:
            log("УВАГА: EN-субтитри недоступні (PyCASC/гра) — фільми не перевірено")
        for p in sorted((up / "movies/captions").glob("*.srt")):
            en_p = en_srt / p.name if en_srt else None
            if en_p is None or not en_p.is_file():
                en_missing.append(f"movies/captions/{p.name}")
                continue
            add(f"movies/captions/{p.name}", "Фільми (субтитри)", compare_srt(en_p, p))

    if (up / "classic").is_dir():
        en_maps = casc_extract_dir("war3.w3mod\\campaign",
                                   ROOT / "data/local/cache/own-en/war3.w3mod/campaign",
                                   (".w3m", ".w3x"))
        if en_maps is None:
            log("УВАГА: EN-карти кампаній недоступні (PyCASC/гра) — кампанії не перевірено")
        for sub, cat in (("roc", "Кампанії RoC (карти)"), ("tft", "Кампанії TFT (карти)")):
            d = up / "classic" / sub
            if not d.is_dir():
                continue
            for p in sorted(d.iterdir()):
                if p.suffix.lower() not in (".w3m", ".w3x"):
                    continue
                rel = f"classic/{sub}/{p.name}"
                en_p = en_maps / ("frozenthrone/" + p.name if sub == "tft" else p.name) if en_maps else None
                if en_p is None or not en_p.is_file():
                    en_missing.append(rel)
                    continue
                if p.name in campaign_translations.CREDITS_MAPS:
                    excluded.append({"rel": rel, "en": count_map_strings(p.name, en_p),
                                     "why": "титри: перелік співробітників Blizzard — свідомо не перекладається"})
                    continue
                add(rel, cat, compare_map(p.name, en_p, p))
    if tally["skip"]:
        excluded.append({"rel": "«Blizzard Entertainment» (рядок у картах)", "en": tally["skip"],
                         "why": "торговельна марка — однакова в усіх локалізаціях"})
    if tally["placeholder"]:
        excluded.append({"rel": "«(null)» (рядок у картах)", "en": tally["placeholder"],
                         "why": "артефакт редактора, гравцю не показується"})
    return True


# ------------------------------------------------------------------ порівняння
def compare_txt(rel: str, en: dict[str, dict[str, str]], ua: dict[str, dict[str, str]]) -> dict:
    """Статус кожного EN-рядка: translated | same | missing_id | missing_key; плюс UA-only та порожні UA."""
    rows, misses = [], []
    for sid, eks in sorted(en.items()):
        uks = ua.get(sid)
        if uks is None:
            for k, v in eks.items():
                if k not in NON_TRANSLATABLE and translatable(v):
                    rows.append((sid, k, "missing_id", v))
                    misses.append((sid, k, "секції немає в UA", v))
            continue
        for k, v in eks.items():
            if k in NON_TRANSLATABLE or not translatable(v):
                continue
            uv = uks.get(k, "")
            if not uv.strip():
                rows.append((sid, k, "missing_key", v))
                misses.append((sid, k, "ключа/значення немає в UA", v))
            elif uv == v:
                rows.append((sid, k, "same", v))
                misses.append((sid, k, "дорівнює англійському", v))
            else:
                rows.append((sid, k, "translated", v))
    ua_only = sorted((sid, k) for sid, ks in ua.items() if sid not in en for k in ks)
    return {"rel": rel, "rows": rows, "misses": misses, "ua_only": ua_only}


def compare_fdf(name: str, en_p: Path, ua_p: Path, up_p: Path | None) -> dict:
    """id у FDF: перекладено (значення змінилося) / лишилось EN. Причина EN-значення: немає в upstream,
    інші %-специфікатори або upstream лишив англійським."""
    en = {e["id"]: e["value"] for e in fdf_strings.extract(en_p)["entries"]}
    ua = {e["id"]: e["value"] for e in fdf_strings.extract(ua_p)["entries"]}
    up = {e["id"]: e["value"] for e in fdf_strings.extract(up_p)["entries"]} if up_p else {}
    miss, why, brand = [], {}, 0
    for ident, ev in en.items():
        uv = ua.get(ident, "")
        if ev == ident:                      # значення-заглушка дорівнює id («CLAN_RESULT_NOTENOUGH») — не текст
            continue
        if ident in campaign_translations.FDF_KEEP_EN:   # торговельна марка — поза підрахунком
            brand += 1
            continue
        if translatable(ev) and (not uv.strip() or uv == ev):
            miss.append((ident, "", "лишилось англійським", ev))
            why[ident] = ("немає в upstream" if ident not in up
                          else sorted(FMT_RE.findall(up[ident])) != sorted(FMT_RE.findall(ev))
                          and "інші %-специфікатори" or "upstream дорівнює EN")
    return {"rel": f"UI/framedef/{name}", "misses": miss, "why": why, "brand": brand,
            "ids": len(en), "ua_only": sorted(set(ua) - set(en))}


# ------------------------------------------------------------------ звіт
def _render_misses(misses: list, limit: int) -> list[str]:
    out = ["| id | ключ | причина | EN |", "|---|---|---|---|"]
    for sid, k, why, v in misses[:limit]:
        val = v.replace("|", "\\|").replace("\n", " ")
        val = val[:TRUNC] + "…" if len(val) > TRUNC else val
        out.append(f"| {sid} | {k or '—'} | {why} | {val} |")
    if len(misses) > limit:
        out.append(f"\n…і ще {len(misses) - limit} — див. повні дані в цьому файлі вище за таблицями." )
    return out


def report(target_id: str, files: list, en_missing: list[str], excluded: list, full_note: bool,
           out_path: Path, upstream: str, limit: int) -> dict:
    by_cat: dict[str, dict[str, int]] = {}
    for f in files:
        c = by_cat.setdefault(f["category"], {"en": 0, "ok": 0, "miss": 0})
        c["en"] += f["en"]
        c["ok"] += f["ok"]
        c["miss"] += f["miss"]
    tot = {"en": sum(c["en"] for c in by_cat.values()), "ok": sum(c["ok"] for c in by_cat.values()),
           "miss": sum(c["miss"] for c in by_cat.values())}
    pct = f"{100.0 * tot['ok'] / tot['en']:.1f}" if tot["en"] else "—"

    L = [f"# Покриття українського перекладу — {target_id}",
         "",
         f"Дата: {dt.date.today().isoformat()}; upstream: {upstream or 'невідомо'}",
         "",
         f"**Разом EN-рядків: {tot['en']}, перекладено: {tot['ok']} ({pct}%), не перекладено: {tot['miss']}.**",
         ""]
    if en_missing:
        L += ["Файли UA-паку без EN-бази (не рахуються в покритті): " + ", ".join(en_missing), ""]
    if excluded:
        L += ["## Поза підрахунком", "",
              "Свідомо не перекладається (титри Blizzard, торгова марка, плейсхолдери):", "",
              "| файл / значення | EN-рядків | причина |", "|---|---|---|"]
        for e in excluded:
            L.append(f"| {e['rel']} | {e['en']} | {e['why']} |")
        L += [""]
    if full_note:
        L += ["> Кампанії та фільми НЕ перевірені: у light-кеші upstream немає тек classic/movies. "
              "Для повного покриття виконайте `make install-text FULL=1` (без APPLY — лише план/збірка) "
              "і запустіть цей скрипт ще раз.", ""]
    L += ["## Зведення за категоріями", "", "| категорія | EN | перекладено | не перекладено | % |", "|---|---|---|---|---|"]
    for cat in sorted(by_cat):
        c = by_cat[cat]
        p = f"{100.0 * c['ok'] / c['en']:.1f}" if c["en"] else "—"
        L.append(f"| {cat} | {c['en']} | {c['ok']} | {c['miss']} | {p} |")
    L.append(f"| **разом** | **{tot['en']}** | **{tot['ok']}** | **{tot['miss']}** | **{pct}** |")
    L += ["", "## За файлами", "", "| файл | категорія | EN | перекладено | не перекладено | джерело |", "|---|---|---|---|---|---|"]
    for f in files:
        L.append(f"| {f['rel']} | {f['category']} | {f['en']} | {f['ok']} | {f['miss']} | {f['source']} |")
    for f in files:
        if not f["misses"]:
            continue
        L += ["", f"## Не перекладені: {f['rel']}", ""]
        if f.get("why"):
            L += ["Причини: " + "; ".join(f"`{k}` — {v}" for k, v in sorted(f["why"].items())[:10])
                  + ("…" if len(f["why"]) > 10 else ""), ""]
        L += _render_misses(f["misses"], limit)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(L) + "\n", encoding="utf-8")
    return tot


# ------------------------------------------------------------------ головне
def run(target_id: str, out_path: Path, limit: int, log=print) -> int:
    build = ROOT / "data/local/cache/build" / target_id
    if not build.is_dir():
        raise CoverageError(f"немає збудованого пака: {build}. Спершу `make install-text TARGET={target_id}` (без APPLY)")
    head = ROOT / "data/local/cache/textpack/HEAD-light.json"
    commit = json.loads(head.read_text(encoding="utf-8"))["commit"] if head.is_file() else ""
    up_files = ROOT / "data/local/cache/textpack" / commit / "light/files"

    en_dir = en_txt_dir()
    en_fdfs = en_fdf_dir()
    if en_dir is None:
        log("УВАГА: EN-база недоступна (PyCASC/гра) — Units рахуються лише за порожніми значеннями UA")

    files, en_missing = [], []
    ua_units = sorted(build.glob("Units/*.txt"))
    upstream_units = sorted((up_files / "Units").glob("*.txt")) if (up_files / "Units").is_dir() else []
    for p in sorted({*(q.name for q in ua_units), *(q.name for q in upstream_units)}):
        rel = f"Units/{p}"
        cat = category(rel)
        if "Скіни" in cat:                                   # файли пака, в грі EN-версії немає
            en_missing.append(rel)
            continue
        ua_p = build / rel if (build / rel).is_file() else (up_files / rel if (up_files / rel).is_file() else None)
        if ua_p is None:
            continue
        src = "build" if ua_p.parent == build / "Units" else "upstream-кеш"
        en_p = en_dir / p if en_dir else None
        if en_p is None or not en_p.is_file():
            ua = parse_txt(ua_p)
            # EN немає: порожні значення в UA як нижня оцінка неперекладеного
            empty = sum(1 for v in (x for ks in ua.values() for x in ks.values()) if not v.strip())
            files.append({"rel": rel, "category": cat, "en": 0, "ok": 0, "miss": empty, "source": src,
                          "misses": [(sid, k, "порожнє значення в UA (EN-база недоступна)", "") for sid, ks in ua.items()
                                     for k, v in ks.items() if not v.strip()]})
            continue
        res = compare_txt(rel, parse_txt(en_p), parse_txt(ua_p))
        ok = sum(1 for r in res["rows"] if r[2] == "translated")
        files.append({"rel": rel, "category": cat, "en": len(res["rows"]), "ok": ok, "miss": len(res["misses"]),
                      "source": src, "misses": res["misses"]})
    if (up_files / "doodads").is_dir():
        # doodadskinstrings — редакторський файл, у CASC гри його EN-версії немає (перевірено): лише згадка
        for p in sorted((up_files / "doodads").glob("*.txt")):
            en_missing.append(f"doodads/{p.name} (EN-версії в грі немає)")

    excluded: list = []
    if en_fdfs and (build / "UI/framedef").is_dir():
        for p in sorted((build / "UI/framedef").glob("*.fdf")):
            en_p = next(en_fdfs.glob(p.name), None)
            up_p = next((up_files / "UI/framedef").glob(p.name), None) if (up_files / "UI/framedef").is_dir() else None
            if en_p is None:
                en_missing.append(f"UI/framedef/{p.name}")
                continue
            r = compare_fdf(p.name, en_p, p, up_p)
            brand = r.pop("brand", 0)
            if brand:
                excluded.append({"rel": r["rel"], "en": brand,
                                 "why": "торговельні марки Blizzard/Battle.net — однакова в усіх локалізаціях"})
            files.append({"rel": r["rel"], "category": "UI (framedef)", "en": r["ids"] - brand,
                          "ok": r["ids"] - brand - len(r["misses"]),
                          "miss": len(r["misses"]), "source": "build", "misses": r["misses"], "why": r["why"]})
    elif en_fdfs is None:
        log("УВАГА: немає EN-шаблону framedef (data/local/cache/own/own-fdf) — UI не перевірено")

    has_full = full_parts(files, en_missing, excluded, log=log)

    tot = report(target_id, files, en_missing, excluded, full_note=not has_full,
                 out_path=out_path, upstream=commit[:10], limit=limit)
    log(f"EN-рядків {tot['en']}, перекладено {tot['ok']}, не перекладено {tot['miss']}"
        + (f" ({100.0 * tot['ok'] / tot['en']:.1f}%)" if tot["en"] else ""))
    log(f"звіт: {out_path}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--target", default="classic-1.31")
    ap.add_argument("--out", type=Path, default=ROOT / "data/local/coverage-report.md")
    ap.add_argument("--limit", type=int, default=400, help="максимум рядків у таблиці «не перекладені» на файл")
    a = ap.parse_args(argv)
    try:
        return run(a.target, a.out, a.limit)
    except CoverageError as ex:
        print(f"ПОМИЛКА: {ex}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
