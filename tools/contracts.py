"""Contract checks for the Ukrainian text pack: completeness, quality, hotkeys, LAN safety. Stdlib only.

A "contract" is an agreement listed in docs/contracts.md (ADRs, AGENTS.md hard boundaries, rules).
This module holds the shared parsers for the data tier (tests/test_contracts_data.py, `make contracts`)
and the ratchet helpers used by the synthetic tier (tests/test_contracts_synthetic.py, `make verify`).

Data comes from gitignored local caches only — nothing Blizzard/upstream is ever written to tracked files:
  * built pack     data/local/cache/build/classic-1.31/ (transformed Units, FDF) + upstream light cache
  * EN originals   data/local/cache/own-en/ (extracted from the game's CASC on demand)
  * full cache     data/local/cache/textpack/<sha>/full/files (campaign maps, movie captions)
  * baseline       tests/contracts_baseline.json = IDs only (file + section/key + rule), ratchet-shrinkable
  * report         data/local/contracts-report.md (gitignored; may quote values for humans)

Adding a translated surface = one row in SURFACES (+ loader kind if it is a new format).
Adding a quality rule = one check in quality_rules(). Adding an agreement = a row in docs/contracts.md.

  python tools/contracts.py report    # print summary, write data/local/contracts-report.md (`make contracts`)
  python tools/contracts.py baseline  # rewrite tests/contracts_baseline.json from current data
  WC3UA_CONTRACTS_ROOT=<dir>          # optional: read caches from a copied tree (tests/mutation checks)
  WC3UA_CONTRACTS_STRICT=1            # tests fail instead of skipping when caches are missing
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import campaign_translations as ct  # noqa: E402
import check_text_coverage as cov  # noqa: E402
import fdf_strings  # noqa: E402
import install_pack  # noqa: E402
import textpack  # noqa: E402
import wc3map  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
TARGET = "classic-1.31"
BASELINE_PATH = REPO / "tests/contracts_baseline.json"
STRICT_ENV = "WC3UA_CONTRACTS_STRICT"
ROOT_ENV = "WC3UA_CONTRACTS_ROOT"          # tests/mutation checks point at a copied cache tree


def root() -> Path:
    return Path(os.environ.get(ROOT_ENV) or REPO)


def report_path() -> Path:
    return root() / "data/local/contracts-report.md"

CYR = re.compile(r"[А-Яа-яЇїІіЄєҐґ]")
LATIN = re.compile(r"[A-Za-z]")
RU_LETTERS = re.compile(r"[ЁёЫыЭэЪъ]")
# Russian function words that are not Ukrainian (no "уже"/"також"/"все" — they are valid Ukrainian).
RU_WORDS = re.compile(
    r"(?<![А-Яа-яЇїІіЄєҐґ])(?:что|это|этот|эта|эти|который|которые|которая|которое|которого|будет|можно|нужно"
    r"|если|только|его|её|очень|после|когда|где|кто|чем|всех|всем|свой|своих|своей|должен|быть|был|была|были"
    r"|они|она|оно|ещё|еще|сейчас|здесь|теперь|или|нет)(?![А-Яа-яЇїІіЄєҐґ])",
    re.I,
)
# %-placeholders: `%s %d %2$d %%`; `(?!...)` keeps `% chance` (a literal percent + word) out.
FMT_RE = re.compile(r"%(?:\d+\$)?\d*[sdifxXc%]")
COLOR_OPEN = re.compile(r"\|c[0-9a-fA-F]{8}", re.I)
COLOR_ANY_C = re.compile(r"\|c", re.I)
COLOR_TOKEN = re.compile(r"\|c[0-9a-fA-F]{8}|\|r", re.I)
NUMERIC = re.compile(r"^-?\d+(?:\.\d+)?$")
# Latin words left inside a Ukrainian string (proper names, labels): markup/tags/args stripped first.
LATIN_STRIP = re.compile(r"<[^>]+>|\|c[0-9a-fA-F]{8}|\|r|\|[nN]|%[sd]|\$\w+|\|[A-Za-z]|\|\d+")
LATIN_WORD = re.compile(r"[A-Za-z]{2,}")

NON_TRANSLATABLE = cov.NON_TRANSLATABLE
HOTKEY_KEYS = ("hotkey", "researchhotkey", "unhotkey")
# Engine keys whose values are codes/paths, never text: must stay identical to the EN original.
ENGINE_KEYS = (frozenset(NON_TRANSLATABLE) - set(HOTKEY_KEYS)) | {"globalsound"}
# ADR 0008: only client-side surfaces may be installed (plus install_pack.lan_forbidden()).
LAN_ALLOWED_PREFIXES = ("Units/", "UI/", "doodads/", "fonts/", "movies/captions/", "classic/roc/", "classic/tft/", "Campaign/")
# Movie captions: TFT has its intro/outro; the rest belong to RoC.
TFT_CAPTIONS = {"introx.srt", "outrox.srt"}


class DataMissing(Exception):
    """Local cache the contract needs is absent (tests skip; `make contracts` fails)."""


def _need(cond, what: str, hint: str) -> None:
    if not cond:
        raise DataMissing(f"{what} — {hint}")


# ------------------------------------------------------------------ data paths (all gitignored)
def cache_dir() -> Path:
    return root() / "data/local/cache"


def check_data_available() -> None:
    """Raise DataMissing unless every local cache the data-tier contracts read is present."""
    build_dir(), full_dir(), en_units_dir(), en_fdf_dir(), en_ui_dir(), en_balance_dir(), en_maps_dir(), en_captions_dir()
    _need(light_dir().is_dir(), "upstream light cache", "run `make install-text` (dry run)")


@cache
def _upstream(variant: str) -> Path | None:
    head = cache_dir() / "textpack" / f"HEAD-{variant}.json"
    try:
        commit = json.loads(head.read_text(encoding="utf-8"))["commit"]
    except (OSError, ValueError, KeyError):
        return None
    d = cache_dir() / "textpack" / commit / variant / "files"
    return d if d.is_dir() else None


def light_dir() -> Path:
    d = _upstream("light")
    _need(d, "upstream light cache", "run `make install-text` (dry run, no APPLY) once to populate data/local/cache/textpack/")
    return d


def full_dir() -> Path:
    d = _upstream("full")
    _need(d, "upstream full cache (campaign maps + captions)", "run `make install-text FULL=1` (dry run, no APPLY) once")
    return d


def build_dir() -> Path:
    d = cache_dir() / "build" / TARGET
    _need(d.is_dir(), f"built pack {TARGET}", "run `make install-text` (dry run, no APPLY) to build it")
    return d


def _maybe_build() -> Path | None:
    d = cache_dir() / "build" / TARGET
    return d if d.is_dir() else None


_EN = "war3.w3mod/_locales/enus.w3mod"


def en_units_dir() -> Path:
    d = cache_dir() / "own-en" / _EN / "units"
    if d.is_dir() and any(d.glob("*.txt")):
        return d
    d = cov.en_txt_dir()
    _need(d, "EN Units originals from CASC", "need the game + PyCASC (`make setup-refs`) once; cached in data/local/cache/own-en/")
    return d


def en_fdf_dir() -> Path:
    d = cov.en_fdf_dir()
    _need(d, "EN FDF 1.31 template (data/local/cache/own/own-fdf/)", "run `make refs` / `make install-text` once with the game")
    return d


def _extract(prefix: str, rel: str, exts: tuple[str, ...]) -> Path | None:
    out = cache_dir() / "own-en" / rel
    if out.is_dir() and any(out.rglob(f"*{exts[0]}")):
        return out
    return cov.casc_extract_dir(prefix, out, exts)


def en_ui_dir() -> Path:
    d = _extract("war3.w3mod\\_locales\\enus.w3mod\\ui", _EN + "/ui", (".txt",))
    _need(d, "EN UI originals from CASC", "need the game + PyCASC (`make setup-refs`); first extraction is cached in data/local/cache/own-en/")
    return d


def en_balance_dir() -> Path:
    d = _extract("war3.w3mod\\_locales\\enus.w3mod\\_balance", _EN + "/_balance", (".txt", ".fdf"))
    _need(d, "EN _balance originals from CASC", "need the game + PyCASC (`make setup-refs`); first extraction is cached in data/local/cache/own-en/")
    return d


def en_maps_dir() -> Path:
    d = _extract("war3.w3mod\\campaign", "war3.w3mod/campaign", (".w3m", ".w3x"))
    _need(d, "EN campaign map originals from CASC", "need the game + PyCASC (`make setup-refs`)")
    return d


def en_captions_dir() -> Path:
    d = _extract("war3.w3mod\\_locales\\enus.w3mod\\movies\\captions", _EN + "/movies/captions", (".srt",))
    _need(d, "EN movie caption originals from CASC", "need the game + PyCASC (`make setup-refs`)")
    return d


def ua_path(rel: str, *, allow_light: bool = True) -> Path | None:
    """UA file for a pack-relative path: transformed build output first, then upstream light cache."""
    b = _maybe_build()
    if b is not None and (b / rel).is_file():
        return b / rel
    light = _upstream("light") if allow_light else None
    p = light / rel if light is not None else None
    return p if p is not None and p.is_file() else None


def _campaign_ua(rel: str) -> Path | None:
    b = _maybe_build()
    for r in (rel, textpack.campaign_rel(rel)) if rel.startswith("classic/") else (rel,):   # 1.31: maps are built into Campaign/
        if b is not None and (b / r).is_file():
            return b / r
    if (b is not None and rel.startswith("classic/") and (b / "Campaign").is_dir()
            and Path(rel).name.lower() not in ct.CREDITS_MAPS):
        return None                                # 1.31: the mission was not built, so the game shows English
    p = full_dir() / rel
    return p if p.is_file() else None


# ------------------------------------------------------------------ findings, registry, baseline
@dataclass(frozen=True)
class Finding:
    file: str
    ident: str = ""
    game: str = "both"
    rule: str = ""
    detail: str = ""
    en: str = ""
    ua: str = ""

    @property
    def key(self) -> str:
        base = f"{self.file} {self.ident}".strip()
        return f"{base} [{self.rule}]" if self.rule else base


@dataclass(frozen=True)
class Surface:
    path: str
    game: str           # "roc" | "tft" | "both" (maps/srt loaders may refine per finding)
    kind: str           # loader: units | fdf | ui_kv | ui_plain | balance | maps | srt
    opts: dict = field(default_factory=dict)


# Enumerated translated surfaces. New surface = one row here (+ `python tools/contracts.py baseline`).
SURFACES: tuple[Surface, ...] = (
    # Base Units/*.txt (shared by RoC and TFT; skin strings have no EN original and are quality-only).
    Surface("Units/*.txt", "both", "units"),
    Surface("UI/framedef/*.fdf", "both", "fdf"),
    Surface("UI/tipstrings.txt", "both", "ui_kv"),
    Surface("UI/helpstrings.txt", "both", "ui_plain"),
    Surface("UI/chathelp-war3-enus.txt", "both", "ui_plain"),
    Surface("UI/newaccount-enus.txt", "both", "ui_plain"),
    Surface("UI/triggerstrings.txt", "both", "ui_kv"),
    Surface("UI/worldeditgamestrings.txt", "both", "ui_kv"),
    Surface("UI/campaignstrings.txt", "roc", "ui_kv", {"skip_sections": ("Index",)}),
    Surface("UI/campaignstrings_exp.txt", "tft", "ui_kv", {"skip_sections": ("Index",)}),
    Surface("UI/machelpstrings.txt", "both", "ui_plain"),
    # _balance/*.w3mod strings: RoC custom/melee and TFT custom; equal-to-base strings inherit base UA.
    Surface("_balance/custom_v0.w3mod", "roc", "balance"),
    Surface("_balance/melee_v0.w3mod", "roc", "balance"),
    Surface("_balance/custom_v1.w3mod", "tft", "balance"),
    # Campaign maps (war3map.wts inside): single-player, text only; split RoC vs TFT.
    Surface("classic/roc/*.w3m|x", "roc", "maps"),
    Surface("classic/tft/*.w3m|x", "tft", "maps"),
    Surface("movies/captions/*.srt", "both", "srt"),
)


@dataclass
class SurfaceResult:
    surface: str
    game: str
    checked: int
    findings: list[Finding]


def ratchet_diff(current: set[str], baseline: set[str]) -> tuple[list[str], list[str]]:
    """(new gaps not in baseline, baseline ids that no longer occur = fixed, must be removed)."""
    return sorted(current - baseline), sorted(baseline - current)


def load_baseline(path: Path = BASELINE_PATH) -> dict[str, list[str]]:
    if not path.is_file():
        return {"completeness": [], "quality": [], "hotkeys": []}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {k: sorted(data.get(k, [])) for k in ("completeness", "quality", "hotkeys")}


# ------------------------------------------------------------------ completeness loaders
def _txt_completeness(rel: str, en_p: Path, ua_p: Path | None, opts: dict) -> tuple[list[Finding], int]:
    en = cov.parse_txt(en_p)
    ua = cov.parse_txt(ua_p) if ua_p is not None else {}
    skip = set(opts.get("skip_sections", ()))
    findings, checked = [], 0
    for sid, keys in sorted(en.items()):
        if sid in skip:
            continue
        for key, ev in keys.items():
            if key in NON_TRANSLATABLE or not cov.translatable(ev):
                continue
            checked += 1
            uks = ua.get(sid)
            uv = uks.get(key) if uks is not None else None
            ident = f"[{sid}] {key}"
            if uks is None:
                findings.append(Finding(rel, ident, detail="section missing in UA", en=ev))
            elif uv is None or not uv.strip():
                findings.append(Finding(rel, ident, detail="value missing/empty in UA", en=ev))
            elif not CYR.search(uv):
                findings.append(Finding(rel, ident, detail="still English (no Cyrillic)", en=ev, ua=uv))
    return findings, checked


def _fdf_entries(path: Path) -> dict[str, str]:
    return {e["id"]: e["value"] for e in fdf_strings.extract(path)["entries"]}


def _fdf_completeness(rel: str, en_p: Path, ua_p: Path | None, opts: dict) -> tuple[list[Finding], int]:
    en = _fdf_entries(en_p)
    ua = _fdf_entries(ua_p) if ua_p is not None else {}
    findings, checked = [], 0
    for ident, ev in sorted(en.items()):
        if ev == ident or ident in ct.FDF_KEEP_EN or not cov.translatable(ev):
            continue
        checked += 1
        uv = ua.get(ident)
        if not uv or not uv.strip():
            findings.append(Finding(rel, ident, detail="value missing/empty in UA", en=ev))
        elif not CYR.search(uv):
            findings.append(Finding(rel, ident, detail="still English (no Cyrillic)", en=ev, ua=uv))
    return findings, checked


KEY_WORDS = {"alt", "ctrl", "crtl", "cmd", "shift", "esc", "enter", "tab", "backspace", "delete", "insert", "print", "scrn"}
LABEL_TOKEN = re.compile(r"^(?:<#>|~|[a-z]|\d+|f\d+)$")


def _label_like(line: str) -> bool:
    """Key labels that stay as-is (`|Cfffed312F9|r`, `Alt - F4`, `CTRL+C`, `/whoami`)."""
    body = cov.MARKUP_RE.sub("", line).strip()
    if not body or body.startswith("/"):
        return True
    toks = [t for t in re.split(r"[\s+\-/,]+", body) if t]
    return all(LABEL_TOKEN.match(t.lower()) or t.lower() in KEY_WORDS for t in toks)


def _nonempty_lines(path: Path) -> list[tuple[int, str]]:
    return [(i, ln) for i, ln in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1) if ln.strip()]


def _plain_completeness(rel: str, en_p: Path, ua_p: Path | None, opts: dict) -> tuple[list[Finding], int]:
    """Plain help/chat text: non-empty lines pair 1:1 in order (UA may append extra lines at the end)."""
    en = _nonempty_lines(en_p)
    ua = _nonempty_lines(ua_p) if ua_p is not None else []
    findings, checked = [], 0
    for idx, (lineno, eline) in enumerate(en):
        if not cov.translatable(eline) or _label_like(eline):
            continue
        checked += 1
        ident = f"L{lineno}"
        if idx >= len(ua):
            findings.append(Finding(rel, ident, detail="line missing in UA", en=eline))
            continue
        uline = ua[idx][1]
        if _label_like(uline):
            continue
        if not CYR.search(cov.MARKUP_RE.sub("", uline)):
            findings.append(Finding(rel, ident, detail="line still English", en=eline, ua=uline))
    return findings, checked


def _inherit_ok(uv: str | None, base_ua: str | None) -> bool:
    return bool(uv and uv.strip() and CYR.search(uv)) or bool(base_ua and base_ua.strip() and CYR.search(base_ua))


def _balance_completeness(rel: str, opts: dict) -> tuple[list[Finding], int]:
    mod = rel.rsplit("/", 1)[-1]                    # _balance/custom_v0.w3mod
    mod_dir = en_balance_dir() / mod
    _need(mod_dir.is_dir(), f"EN balance mod {mod}", "extract from CASC (game + PyCASC) or check the upstream layout")
    en_base_dir = en_units_dir()
    findings, checked = [], 0
    for p in sorted((mod_dir / "units").glob("*.txt")):
        dst = f"_balance/{mod}/units/{p.name}"
        ua_p = ua_path(dst)
        ex = cov.parse_txt(ua_p) if ua_p is not None else None
        en_mod = cov.parse_txt(p)
        base_en_p = en_base_dir / p.name
        base_en = cov.parse_txt(base_en_p) if base_en_p.is_file() else {}
        base_ua_p = ua_path(f"Units/{p.name}")
        base_ua = cov.parse_txt(base_ua_p) if base_ua_p is not None else {}
        for sid, keys in sorted(en_mod.items()):
            for key, ev in keys.items():
                if key in NON_TRANSLATABLE or not cov.translatable(ev):
                    continue
                checked += 1
                ident = f"[{sid}] {key}"
                uv = ex.get(sid, {}).get(key) if ex is not None else None
                if uv is not None and uv.strip():
                    if not CYR.search(uv):
                        findings.append(Finding(dst, ident, detail="still English (no Cyrillic)", en=ev, ua=uv))
                    continue
                # No own _balance file: a string identical to the base EN inherits the base UA translation.
                inherited = base_en.get(sid, {}).get(key) == ev and base_ua.get(sid, {}).get(key, "")
                if inherited and CYR.search(inherited):
                    continue
                findings.append(Finding(dst, ident, detail="balance string has no UA value", en=ev))
    fdf_p = mod_dir / "uinfopanelstrings.fdf"
    if fdf_p.is_file():
        dst = f"_balance/{mod}/uinfopanelstrings.fdf"
        ua_fdf_p = ua_path(dst)
        ex = _fdf_entries(ua_fdf_p) if ua_fdf_p is not None else {}
        base_en = _fdf_entries(en_fdf_dir() / "infopanelstrings.fdf")
        base_ua_p = ua_path("UI/framedef/infopanelstrings.fdf", allow_light=False)
        base_ua = _fdf_entries(base_ua_p) if base_ua_p is not None else {}
        for ident, ev in sorted(_fdf_entries(fdf_p).items()):
            if ev == ident or ident in ct.FDF_KEEP_EN or not cov.translatable(ev):
                continue
            checked += 1
            uv = ex.get(ident, "")
            if uv.strip():
                if not CYR.search(uv):
                    findings.append(Finding(dst, ident, detail="still English (no Cyrillic)", en=ev, ua=uv))
                continue
            if base_en.get(ident) == ev and CYR.search(base_ua.get(ident, "")):
                continue
            findings.append(Finding(dst, ident, detail="balance FDF string has no UA value", en=ev))
    return findings, checked


# war3map.wts: wc3map.parse_wts skips blocks that carry a `// ...` comment between `STRING n` and `{`
# (about a third of map strings) — the contract parser below handles them.
WTS_HDR = re.compile(r"^[ \t]*STRING[ \t]+(\d+)[ \t]*(?:\r?\n)?", re.M)
WTS_SKIP_FIELDS = {"Hotkey", "EditorSuffix"}


def parse_wts(text: str) -> dict[int, tuple[str, str]]:
    """{STRING id: (text, field label from the // comment)} — handles comments between id and `{`."""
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


def _wts_visible(text: str, label: str) -> bool:
    s = text.strip()
    if s in ct.PLACEHOLDERS or s in ct.KEEP_EN or label in WTS_SKIP_FIELDS:
        return False
    if len(s) <= 2 and not CYR.search(s):
        return False
    return bool(CYR.search(s) or LATIN.search(s))


def _read_wts(path: Path) -> dict[int, tuple[str, str]]:
    raw = wc3map.MapArchive(str(path)).read_file("war3map.wts")
    return parse_wts(raw.decode("utf-8-sig", "replace"))


def _is_english_left(s: str) -> bool:
    return not CYR.search(s) and bool(LATIN.search(s))


def _maps_completeness(rel: str, opts: dict, sub: str) -> tuple[list[Finding], int]:
    en_root = en_maps_dir()
    en_dir = en_root / ("frozenthrone" if sub == "tft" else "")
    ua_dir = full_dir() / "classic" / sub
    _need(en_dir.is_dir(), f"EN campaign maps for {sub}", "re-extract EN maps from CASC")
    _need(ua_dir.is_dir(), f"upstream full cache classic/{sub}", "run `make install-text FULL=1` (dry run)")
    names = sorted({p.name for p in ua_dir.iterdir() if p.suffix.lower() in (".w3m", ".w3x")}
                   | {p.name for p in en_dir.iterdir() if p.suffix.lower() in (".w3m", ".w3x")})
    findings: list[Finding] = []
    checked = 0
    for name in names:
        rel_file = f"classic/{sub}/{name}"
        en_p = en_dir / name
        _need(en_p.is_file(), f"EN campaign map {rel_file}", "EN map cache is incomplete; re-extract from CASC")
        table = ct.STRINGS.get(name, {})
        ua_here = _campaign_ua(rel_file)
        try:
            if ua_here is None:
                en_wts = _read_wts(en_p)
                seen: set[str] = set()
                for _sid, (text, label) in en_wts.items():
                    if not _wts_visible(text, label):
                        continue
                    checked += 1
                    key = ct.text_key(text)
                    if key not in seen:
                        seen.add(key)
                        findings.append(Finding(rel_file, key, game=sub, detail="UA map missing", en=text))
                continue
            ua_wts = _read_wts(ua_here)
        except Exception as ex:                          # unreadable map must not pass silently
            findings.append(Finding(rel_file, "unreadable", game=sub, detail=f"{type(ex).__name__}: {ex}"))
            continue
        seen = set()
        for _sid, (text, label) in ua_wts.items():
            if not _wts_visible(text, label):
                continue
            checked += 1
            key = ct.text_key(text)
            final = table.get(key, text)
            if _is_english_left(final) and key not in seen:
                seen.add(key)
                if name in ct.CREDITS_MAPS:
                    findings.append(Finding(rel_file, key, game=sub, rule="credits",
                                            detail="credits map: untranslated by policy", ua=final))
                else:
                    findings.append(Finding(rel_file, key, game=sub, detail="visible string still English", ua=final))
    return findings, checked


def _norm_text(s: str) -> str:
    return " ".join(cov.MARKUP_RE.sub("", s).split()).strip().lower()


def _srt_completeness(rel: str, opts: dict) -> tuple[list[Finding], int]:
    en_dir = en_captions_dir()
    files = sorted(en_dir.glob("*.srt"))
    _need(files, "EN movie captions", "re-extract captions from CASC")
    findings, checked = [], 0
    for en_p in files:
        game = "tft" if en_p.name in TFT_CAPTIONS else "roc"
        rel_file = f"movies/captions/{en_p.name}"
        en_blocks = cov.parse_srt(en_p)
        ua_p = _campaign_ua(rel_file)
        if ua_p is None:
            for b in en_blocks:
                if not cov.translatable(b):
                    continue
                checked += 1
                key = ct.text_key(b)
                findings.append(Finding(rel_file, key, game=game, detail="captions missing", en=b))
            continue
        ua_norm = {_norm_text(b) for b in cov.parse_srt(ua_p)}
        for b in en_blocks:
            if not cov.translatable(b):
                continue
            checked += 1
            if _norm_text(b) in ua_norm:
                findings.append(Finding(rel_file, ct.text_key(b), game=game, detail="caption still English", en=b))
    return findings, checked


def _surface_completeness(s: Surface) -> SurfaceResult:
    kind = s.kind
    if kind == "units":
        en_dir = en_units_dir()
        findings, checked = [], 0
        for p in sorted(en_dir.glob("*.txt")):
            rel = f"Units/{p.name}"
            f, n = _txt_completeness(rel, p, ua_path(rel), s.opts)
            findings += f
            checked += n
        return SurfaceResult(s.path, s.game, checked, findings)
    if kind == "fdf":
        en_dir = en_fdf_dir()
        findings, checked = [], 0
        for p in sorted(en_dir.glob("*.fdf")):
            rel = f"UI/framedef/{p.name}"
            ua = ua_path(rel, allow_light=False)       # only the 1.31-rebuilt FDF is installed
            if ua is None:
                checked += 1
                findings.append(Finding(rel, "*", detail="FDF missing from built pack (menus would stay/break)"))
                continue
            f, n = _fdf_completeness(rel, p, ua, s.opts)
            findings += f
            checked += n
        return SurfaceResult(s.path, s.game, checked, findings)
    if kind == "ui_kv":
        en_p = en_ui_dir() / Path(s.path).name.lower()
        _need(en_p.is_file(), f"EN original for {s.path}", "re-extract UI text from CASC")
        findings, checked = _txt_completeness(s.path, en_p, ua_path(s.path), s.opts)
        return SurfaceResult(s.path, s.game, checked, findings)
    if kind == "ui_plain":
        en_p = en_ui_dir() / Path(s.path).name.lower()
        _need(en_p.is_file(), f"EN original for {s.path}", "re-extract UI text from CASC")
        findings, checked = _plain_completeness(s.path, en_p, ua_path(s.path), s.opts)
        return SurfaceResult(s.path, s.game, checked, findings)
    if kind == "balance":
        findings, checked = _balance_completeness(s.path, s.opts)
        return SurfaceResult(s.path, s.game, checked, findings)
    if kind == "maps":
        sub = s.game
        findings, checked = _maps_completeness(s.path, s.opts, sub)
        return SurfaceResult(s.path, s.game, checked, findings)
    if kind == "srt":
        findings, checked = _srt_completeness(s.path, s.opts)
        return SurfaceResult(s.path, s.game, checked, findings)
    raise ValueError(f"unknown surface kind: {kind}")


@cache
def completeness_results() -> list[SurfaceResult]:
    return [_surface_completeness(s) for s in SURFACES]


@cache
def completeness_findings() -> list[Finding]:
    return [f for r in completeness_results() for f in r.findings]


# ------------------------------------------------------------------ quality
def color_depth(text: str) -> int:
    return sum(1 if m.group(0)[1].lower() == "c" else -1 for m in COLOR_TOKEN.finditer(text))


def _color_defect(text: str) -> bool:
    if len(COLOR_ANY_C.findall(text)) != len(COLOR_OPEN.findall(text)):
        return True
    depth = low = 0
    for m in COLOR_TOKEN.finditer(text):
        depth += 1 if m.group(0)[1].lower() == "c" else -1
        low = min(low, depth)
    return low < 0


def color_broken(ua: str, en: str | None = None) -> bool:
    """Malformed |c, stray |r, an unclosed colour EN closes — unless EN has the same defect."""
    if _color_defect(ua):
        return not (en is not None and _color_defect(en))
    return color_depth(ua) > 0 and en is not None and color_depth(en) <= 0


def latin_remnants(ua: str) -> list[str]:
    """Latin words in a string that also has Cyrillic (map strings only; proper names live in the baseline)."""
    if not CYR.search(ua):
        return []
    return LATIN_WORD.findall(LATIN_STRIP.sub(" ", ua))


def quality_rules(ua: str, en: str | None = None) -> list[str]:
    """Rule ids violated by one UA value (EN optional: placeholders/empty need it)."""
    rules = []
    if RU_LETTERS.search(ua):
        rules.append("russian-letter")
    if RU_WORDS.search(ua):
        rules.append("russian-word")
    if color_broken(ua, en):
        rules.append("color")
    if en is not None:
        if en.strip() and not ua.strip():
            rules.append("empty")
        if sorted(FMT_RE.findall(ua)) != sorted(FMT_RE.findall(en)):
            rules.append("placeholder")
    return rules


@cache
def _raw_sections_text(text: str) -> dict[str, list[tuple[str, str]]]:
    return parse_sections(text)


def _raw_last(items: list[tuple[str, str]]) -> dict[str, str]:
    out: dict[str, str] = {}
    for k, v in items:
        out[k] = v
    return out


def _kv_quality(rel: str, ua_text: str, en_text: str | None, game: str = "both") -> list[Finding]:
    ua, en = _raw_sections_text(ua_text), _raw_sections_text(en_text) if en_text is not None else {}
    out: list[Finding] = []
    for sid, items in ua.items():
        en_last = _raw_last(en.get(sid, []))
        for key, uv in items:
            ev = en_last.get(key)
            if ev is None and ":" in key:
                ev = en_last.get(key.split(":", 1)[0])
            for rule in quality_rules(uv, ev):
                out.append(Finding(rel, f"[{sid}] {key}", game=game, rule=rule, en=ev or "", ua=uv))
    return out


def _plain_quality(rel: str, ua_p: Path, game: str = "both") -> list[Finding]:
    out: list[Finding] = []
    for lineno, line in _nonempty_lines(ua_p):
        for rule in quality_rules(line):
            out.append(Finding(rel, f"L{lineno}", game=game, rule=rule, ua=line))
    return out


@cache
def quality_findings() -> list[Finding]:
    out: list[Finding] = []
    # Units: every built text file (incl. skin strings without EN original); EN lookup by section/key.
    b = build_dir()
    en_units = en_units_dir()
    for p in sorted((b / "Units").glob("*.txt")):
        rel = f"Units/{p.name}"
        en_p = en_units / p.name
        out += _kv_quality(rel, p.read_text(encoding="utf-8-sig"), en_p.read_text(encoding="utf-8-sig") if en_p.is_file() else None)
    # Other UA-only text shipped from upstream (doodad skin strings; no EN base in the game).
    light = light_dir()
    for rel in ("doodads/doodadskinstrings.txt",):
        p = ua_path(rel) or (light / rel if (light / rel).is_file() else None)
        if p is not None:
            out += _kv_quality(rel, p.read_text(encoding="utf-8-sig"), None)
    # FDF (1.31 rebuilt): EN template gives placeholder reference per id.
    en_fdf = en_fdf_dir()
    for p in sorted((b / "UI/framedef").glob("*.fdf")):
        rel = f"UI/framedef/{p.name}"
        en_p = en_fdf / p.name
        en = _fdf_entries(en_p) if en_p.is_file() else {}
        for ident, uv in _fdf_entries(p).items():
            for rule in quality_rules(uv, en.get(ident)):
                out.append(Finding(rel, ident, rule=rule, en=en.get(ident, ""), ua=uv))
    # UI key/value + plain files that ship today (missing UA files have no values to check yet).
    for s in SURFACES:
        if s.kind == "ui_kv":
            ua_p = ua_path(s.path)
            en_p = en_ui_dir() / Path(s.path).name.lower()
            if ua_p is not None and en_p.is_file():
                out += _kv_quality(s.path, ua_p.read_text(encoding="utf-8-sig"), en_p.read_text(encoding="utf-8-sig"), s.game)
        elif s.kind == "ui_plain":
            ua_p = ua_path(s.path)
            if ua_p is not None:
                out += _plain_quality(s.path, ua_p, s.game)
        elif s.kind == "balance":
            mod = s.path.rsplit("/", 1)[-1]
            en_mod = en_balance_dir() / mod
            for p in sorted(en_mod.glob("units/*.txt")):
                rel = f"_balance/{mod}/{p.relative_to(en_mod).as_posix()}"
                ua_p = ua_path(rel)
                if ua_p is not None:
                    out += _kv_quality(rel, ua_p.read_text(encoding="utf-8-sig"), p.read_text(encoding="utf-8-sig"), s.game)
    # Campaign maps: visible UA strings after our campaign_translations overlay.
    for sub in ("roc", "tft"):
        ua_dir = full_dir() / "classic" / sub
        if not ua_dir.is_dir():
            continue
        for p in sorted(ua_dir.iterdir()):
            if p.suffix.lower() not in (".w3m", ".w3x"):
                continue
            rel = f"classic/{sub}/{p.name}"
            table = ct.STRINGS.get(p.name, {})
            try:
                ua_wts = _read_wts(_campaign_ua(rel) or p)
            except Exception:
                continue
            for _sid, (text, label) in ua_wts.items():
                if not _wts_visible(text, label):
                    continue
                key = ct.text_key(text)
                final = table.get(key, text)
                for rule in quality_rules(final):
                    out.append(Finding(rel, key, game=sub, rule=rule, ua=final))
                if latin_remnants(final):
                    out.append(Finding(rel, key, game=sub, rule="latin-remnant", ua=final))
    # Movie captions: UA blocks.
    full = full_dir()
    for p in sorted((full / "movies/captions").glob("*.srt")):
        game = "tft" if p.name in TFT_CAPTIONS else "roc"
        rel = f"movies/captions/{p.name}"
        for i, block in enumerate(cov.parse_srt(p), 1):
            for rule in quality_rules(block):
                out.append(Finding(rel, f"#{i}", game=game, rule=rule, ua=block))
    return out


# ------------------------------------------------------------------ hotkeys / engine fields
_KEYVAL_RE = re.compile(r"^([^=\s]+)\s*=(.*)$")


def parse_sections(text: str) -> dict[str, list[tuple[str, str]]]:
    """Section id -> ordered raw (lowercased key, value) pairs; duplicates preserved (raw key incl. :variant)."""
    out: dict[str, list[tuple[str, str]]] = {}
    sec = None
    for ln in text.splitlines():
        m = textpack.SECTION_RE.match(ln)
        if m:
            sec = m.group(1)
            out.setdefault(sec, [])
            continue
        if sec is None or ln.lstrip().startswith("//"):
            continue
        m = _KEYVAL_RE.match(ln)
        if m:
            out[sec].append((m.group(1).lower(), m.group(2).rstrip()))
    return out


def _norm_hotkeys(v: str) -> list[str]:
    return [textpack._unq(x).strip().lower() for x in textpack.split_values(v.strip()) if textpack._unq(x).strip()]


def hotkey_problems(en_text: str, ua_text: str, rel: str = "fixture") -> list[Finding]:
    """Hotkey values must equal EN; every Tip/Untip/... with a hotkey must show that key's marker."""
    en, ua = parse_sections(en_text), parse_sections(ua_text)
    out: list[Finding] = []
    for sid, eitems in en.items():
        uitems = ua.get(sid)
        if uitems is None:
            continue
        for key in HOTKEY_KEYS:
            ev = [v for k, v in eitems if k == key]
            uv = [v for k, v in uitems if k == key]
            if not ev and not uv:
                continue
            if [_norm_hotkeys(x) for x in ev] != [_norm_hotkeys(x) for x in uv]:
                out.append(Finding(rel, f"[{sid}] {key}", rule="hotkey-changed", detail=f"EN={ev} UA={uv}"))
        last, elast = _raw_last(uitems), _raw_last(eitems)
        for tip_key in textpack.PAIRS:              # one tooltip per level: quoting the whole list merges levels
            if tip_key in last and tip_key in elast:
                ne, nu = (len(textpack.split_values(x[tip_key].rstrip())) for x in (elast, last))
                if ne != nu:
                    out.append(Finding(rel, f"[{sid}] {tip_key}", rule="levels-changed", detail=f"EN={ne} UA={nu}"))
        for tip_key, hk_key in textpack.PAIRS.items():
            if tip_key not in last or hk_key not in last:
                continue
            keys = [textpack._unq(x).strip() for x in textpack.split_values(last[hk_key])]
            if not keys:
                continue
            for n, piece in enumerate(textpack.split_values(last[tip_key].rstrip())):
                key = keys[n] if n < len(keys) else keys[-1]
                if len(key) != 1 or not key.isalnum():
                    continue                                  # key like ESC: engine cannot show a marker
                body = textpack._unq(piece)
                if "|cffc3dbff" in body.lower():             # grey hint text is skipped by design
                    continue
                marker = f"{textpack.MARK}{key.upper()}|r"
                if marker.lower() not in body.lower():
                    out.append(Finding(rel, f"[{sid}] {tip_key} -> {key.upper()}", rule="marker-missing", detail=body[:80]))
    return out


def engine_problems(en_text: str, ua_text: str, rel: str = "fixture") -> list[Finding]:
    """Engine keys (Requires, Order*, DependencyOr, globalsound) and numeric values must equal EN."""
    en, ua = parse_sections(en_text), parse_sections(ua_text)
    out: list[Finding] = []
    for sid, eitems in en.items():
        uitems = ua.get(sid)
        if uitems is None:
            continue
        e_last, u_last = _raw_last(eitems), _raw_last(uitems)
        for key, ev in e_last.items():
            if key in HOTKEY_KEYS or key in NON_TRANSLATABLE and key not in ENGINE_KEYS:
                continue
            uv = u_last.get(key)
            if key in ENGINE_KEYS:
                if uv is None or uv.strip() != ev.strip():
                    out.append(Finding(rel, f"[{sid}] {key}", rule="engine-key-changed", detail=f"EN={ev!r} UA={uv!r}"))
            elif NUMERIC.match(ev.strip()):
                if uv is None or uv.strip() != ev.strip():
                    out.append(Finding(rel, f"[{sid}] {key}", rule="numeric-changed", detail=f"EN={ev!r} UA={uv!r}"))
    return out


@cache
def hotkey_findings() -> list[Finding]:
    b, en_units = build_dir(), en_units_dir()
    out: list[Finding] = []
    for p in sorted((b / "Units").glob("*.txt")):
        en_p = en_units / p.name
        if not en_p.is_file():
            continue
        out += hotkey_problems(en_p.read_text(encoding="utf-8-sig"), p.read_text(encoding="utf-8-sig"), f"Units/{p.name}")
    return out


@cache
def engine_findings() -> list[Finding]:
    b, en_units = build_dir(), en_units_dir()
    out: list[Finding] = []
    for p in sorted((b / "Units").glob("*.txt")):
        en_p = en_units / p.name
        if not en_p.is_file():
            continue
        out += engine_problems(en_p.read_text(encoding="utf-8-sig"), p.read_text(encoding="utf-8-sig"), f"Units/{p.name}")
    return out


# ------------------------------------------------------------------ LAN safety (ADR 0008) and FDF structure
@cache
def installed_paths() -> list[str]:
    """Relative paths the classic-1.31 text install writes: build output + upstream pass-through + own fonts."""
    b = build_dir()
    target = textpack.load_target(TARGET)
    up = _upstream("full") or _upstream("light")
    _need(up, "upstream text cache", "run `make install-text` (dry run, no APPLY) once")
    rels = {p.relative_to(b).as_posix() for p in b.rglob("*") if p.is_file()}
    for p in up.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(up).as_posix()
        top = rel.split("/")[0]
        if top not in ("Units", "UI", "doodads", "fonts", *target.get("full_dirs", [])):
            continue
        if rel.startswith("UI/framedef/") or (top == "fonts" and target.get("fonts") != "upstream"):
            continue
        if any(re.search(pat, rel, re.I) for pat in target.get("exclude", [])):
            continue
        if top == "classic" and target.get("campaign_map_rebuild"):     # only the rebuilt Campaign/ maps are installed
            continue
        rels.add(rel)
    if target.get("fonts") == "own":
        rels.update(f"fonts/{name}" for name in target.get("font_files", []))
    return sorted(rels)


def lan_findings(paths: list[str]) -> list[Finding]:
    """Paths that ADR 0008 forbids (or that fall outside its client-only allowlist)."""
    out: list[Finding] = []
    for rel in paths:
        why = install_pack.lan_forbidden(rel)
        if why:
            out.append(Finding(rel, rule="lan-forbidden", detail=why))
        elif not rel.startswith(LAN_ALLOWED_PREFIXES):
            out.append(Finding(rel, rule="lan-outside-allowlist", detail="not in ADR 0008 allowed table"))
    return out


def fdf_structure_findings(build: Path | None = None, en: Path | None = None) -> list[Finding]:
    """Built FDF must keep the 1.31 EN template's ids and order (Reforged FDF breaks 1.31 menus)."""
    b, en_fdf = build or build_dir(), en or en_fdf_dir()
    out: list[Finding] = []
    for en_p in sorted(en_fdf.glob("*.fdf")):
        rel = f"UI/framedef/{en_p.name}"
        ua_p = b / rel
        if not ua_p.is_file():
            out.append(Finding(rel, rule="fdf-missing", detail="not in built pack — 1.31 menus stay English"))
            continue
        en_ids = [e["id"] for e in fdf_strings.extract(en_p)["entries"]]
        ua_ids = [e["id"] for e in fdf_strings.extract(ua_p)["entries"]]
        if ua_ids != en_ids:
            out.append(Finding(rel, rule="fdf-structure-changed", detail="ids/order differ from the 1.31 EN template"))
    return out


# ------------------------------------------------------------------ summary / report / baseline
def current_ids() -> dict[str, list[str]]:
    return {
        "completeness": sorted({f.key for f in completeness_findings()}),
        "quality": sorted({f.key for f in quality_findings()}),
        "hotkeys": sorted({f.key for f in hotkey_findings()}),
    }


def _game_counts(findings: list[Finding]) -> dict[str, int]:
    return {g: sum(1 for f in findings if f.game in (g, "both")) for g in ("roc", "tft")}


def render_summary() -> str:
    lines = ["Contracts: translated surfaces (RoC / TFT gap counts include shared 'both' surfaces)"]
    lines.append(f"{'surface':38} {'game':4} {'checked':>7} {'gaps':>5}")
    all_f: list[Finding] = []
    for r in completeness_results():
        lines.append(f"{r.surface:38} {r.game:4} {r.checked:7} {len(r.findings):5}")
        all_f += r.findings
    gc = _game_counts(all_f)
    real = _game_counts([f for f in all_f if f.rule != "credits"])
    cred = _game_counts([f for f in all_f if f.rule == "credits"])
    lines.append(f"{'TOTAL completeness':38} {'':4} {sum(r.checked for r in completeness_results()):7} {len(all_f):5}  "
                 f"RoC={gc['roc']} TFT={gc['tft']} (non-credits RoC={real['roc']} TFT={real['tft']}; "
                 f"credits RoC={cred['roc']} TFT={cred['tft']})")
    q = quality_findings()
    qc = Counter(f.rule for f in q)
    lines.append(f"quality findings: {len(q)} " + " ".join(f"{k}={v}" for k, v in sorted(qc.items())))
    h = hotkey_findings()
    hc = Counter(f.rule for f in h)
    lines.append(f"hotkey findings: {len(h)} " + " ".join(f"{k}={v}" for k, v in sorted(hc.items())))
    lines.append(f"engine-field findings: {len(engine_findings())}; FDF structure: {len(fdf_structure_findings())}; "
                 f"LAN paths: {len(installed_paths())} installed, {len(lan_findings(installed_paths()))} forbidden")
    return "\n".join(lines)


def _snip(v: str, n: int = 70) -> str:
    v = " ".join(v.split()).replace("|", "\\|")
    return v[:n] + "…" if len(v) > n else v


def write_report(path: Path | None = None) -> Path:
    path = path or report_path()
    lines = ["# Contracts report (local, gitignored)", "", "```", render_summary(), "```", ""]
    for section, findings in (("Completeness gaps", completeness_findings()), ("Quality issues", quality_findings()),
                              ("Hotkey issues", hotkey_findings())):
        lines += [f"## {section} ({len(findings)})", ""]
        if section == "Completeness gaps":
            for r in completeness_results():
                if r.findings:
                    lines += [f"### {r.surface} ({len(r.findings)} / {r.checked})", "",
                              "| id | why | EN (truncated) | UA (truncated) |", "|---|---|---|---|"]
                    for f in r.findings:
                        lines.append(f"| {f.key} | {f.detail} | {_snip(f.en)} | {_snip(f.ua)} |")
                    lines.append("")
        else:
            lines += ["| id | why | EN | UA |", "|---|---|---|---|"]
            for f in findings:
                lines.append(f"| {f.key} | {f.detail} | {_snip(f.en)} | {_snip(f.ua)} |")
            lines.append("")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_baseline(path: Path = BASELINE_PATH) -> dict[str, list[str]]:
    ids = current_ids()
    data = {
        "_comment": "Known contract gaps/issues as IDs only (no game/upstream text). Ratchet: new ids fail; "
                    "fixed ids must be removed — run `python tools/contracts.py baseline`.",
        **ids,
    }
    path.write_text(json.dumps(data, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
    return ids


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=("report", "baseline"))
    a = ap.parse_args(argv)
    try:
        if a.cmd == "report":
            print(render_summary())
            print(f"report: {write_report()}")
        else:
            ids = write_baseline()
            print(f"baseline written to {BASELINE_PATH}: " + ", ".join(f"{k}={len(v)}" for k, v in ids.items()))
    except DataMissing as ex:
        print(f"MISSING DATA: {ex}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
