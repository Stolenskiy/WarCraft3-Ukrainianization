"""Пакети скінів у теці даних (`<дані>/skins/<id>/`): імпорт теки чи .zip, перелік, вилучення. У гру не пише (tools/skins.py).

Пакети приходять від незнайомців, тому тут діє лише дозвільний список: файл проходить, коли це текстура або модель у відомій
теці гри й має безпечний шлях. Архів ніколи не розпаковується цілком: кожен прийнятий файл копіюється потоком у тимчасову теку
під іменем, яке склали ми, і лише готова тека стає пакетом. Невдалий імпорт нічого не лишає.
"""
from __future__ import annotations

import errno
import hashlib
import json
import os
import re
import secrets
import shutil
import stat
import sys
import threading
import time
import unicodedata
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))   # `python -I` не додає теку скрипта
import install_voices as iv  # noqa: E402
from install_pack import lan_forbidden  # noqa: E402

MODELS = (".mdx", ".mdl")
EXTS = (".blp", ".dds", ".tga", *MODELS)
# Теки гри з графікою (перелік — із CASC 1.31). PathTextures тут немає навмисно: ці .tga задають прохідність, тобто ігрові дані.
TOPS = frozenset(("abilities", "buildings", "doodads", "environment", "objects", "replaceabletextures", "sharedmodels",
                  "terrainart", "textures", "ui", "units"))
MAX_FILES, MAX_BYTES, MAX_REL = 40_000, 6 * 1024**3, 200   # повний набір моделей Reforged для 1.31 — 11 тис. файлів, 3,4 ГБ
# Єдиний дозволений .slk: таблиця скель із набору моделей Reforged. Звірено з оригіналом 1.31.1: різниться лише стовпець texFile
# (назва текстури), ігрові значення ті самі (ADR 0008). Будь-який інший вміст під цією назвою — заборонений, як усі .slk.
CLIFFS = {"terrainart/clifftypes.slk": (7414, 0x734a37d2, "3c7c75d486254d1f00babec0070ae9c18529b78484d90b22ab8d22105fe88078")}
MAX_SKIPPED = 200                                          # стільки пропущених показуємо; решта — одним рядком
MPQ, ARCHIVES, IMAGES = (".mpq", ".w3x", ".w3m"), (".zip", ".rar", ".7z"), (".png", ".jpg", ".jpeg", ".bmp", ".psd", ".gif")
PREVIEWS = {"preview.png": b"\x89PNG\r\n\x1a\n", "preview.jpg": b"\xff\xd8\xff", "preview.jpeg": b"\xff\xd8\xff"}
JUNK = re.compile(r"(^|/)(__MACOSX|\.DS_Store|\._[^/]*|Thumbs\.db|desktop\.ini)(/|$)", re.I)
RESERVED = re.compile(r"(con|prn|aux|nul|conin\$|conout\$|com[0-9¹²³]|lpt[0-9¹²³])\s*(\.|$)", re.I)
MPQ_HELP = ("це карта або архів гри (MPQ), лаунчер таких не розпаковує. Відкрийте його програмою на кшталт MPQ Editor, "
            "збережіть файли в теку й додайте цю теку")
LOCK = threading.Lock()


class SkinError(Exception):
    """Текст — українською, для гравця."""


def key(rel: str) -> str:
    """Ключ порівняння шляхів: macOS і Windows не розрізняють регістр, macOS — ще й форму Unicode."""
    return unicodedata.normalize("NFC", unicodedata.normalize("NFC", rel).casefold())


def skins_dir(root: Path) -> Path:
    return Path(root) / "skins"


# ---------------------------------------------------------------- відбір файлів
def _unsafe(name: str, parts: list[str]) -> bool:
    return name.startswith(("/", "\\")) or bool(re.match(r"[A-Za-z]:", name)) or ".." in parts or any(ord(c) < 32 for c in name)


def _bad_part(p: str) -> bool:
    """Ім'я, яке Windows не створить або створить інакшим."""
    return bool(re.search(r'[<>:"|?*\\/]', p)) or p[-1] in ". " or bool(RESERVED.match(p))


def cosmetic(rel: str, src: object) -> bool:
    """Чи це дозволена таблиця скель. В архіві видно лише розмір і CRC; після розпакування вміст звіряється за sha256."""
    size, crc, sha = CLIFFS.get(key(rel), (0, 0, ""))
    if isinstance(src, zipfile.ZipInfo):
        return bool(sha) and (src.file_size, src.CRC) == (size, crc)
    return bool(sha) and isinstance(src, Path) and src.stat().st_size == size and hashlib.sha256(src.read_bytes()).hexdigest() == sha


def _why_not(name: str, parts: list[str], src: object, top: int | None) -> str | None:
    ext = os.path.splitext(parts[-1])[1].lower()
    if _unsafe(name, parts):
        return "небезпечний шлях"
    if src is None:
        return "це посилання, а не файл"
    if top is not None and cosmetic("/".join(parts[top:]), src):
        return None
    if ext in MPQ + ARCHIVES:
        return "архів усередині пакета — розпакуйте його окремо"
    if ext in IMAGES:
        return "гра не читає цей формат — збережіть як .blp, .dds або .tga"
    if ext not in EXTS:
        return "не текстура й не модель"
    if top is None:
        return "лежить поза теками гри (Units, Textures, UI тощо), тож невідомо, куди його класти"
    rel = "/".join(parts[top:])
    mode = next((p for p in parts[:top] if p.lower().endswith(".w3mod") and p.lower() != "war3.w3mod"), None)
    if mode:
        return f"файл для окремого режиму гри ({mode})"
    if len(rel) > MAX_REL or any(_bad_part(p) for p in parts[top:]):
        return "назва не підходить для Windows"
    if any("." in p for p in parts[top:-1]):                # тека «UnitData.slk» заступила б файл гри; у самій грі таких тек немає
        return "тека з крапкою в назві"
    return lan_forbidden(rel)


def _place(rel: str, files: dict[str, str], dirs: dict[str, str]) -> str | None:
    """Шлях із єдиним написанням тек; None — така назва (без огляду на регістр) уже зайнята."""
    *parents, name = rel.split("/")
    cur = ""
    for p in parents:
        k = key(cur + p)
        if k in files:
            return None
        cur = dirs.setdefault(k, cur + p) + "/"
    k = key(cur + name)
    if k in files or k in dirs:
        return None
    files[k] = cur + name
    return files[k]


def select(entries: list[tuple[str, object]], title: str) -> tuple[dict[str, object], list[dict], list[tuple[str, ...]]]:
    """[(ім'я, джерело | None для посилань)] → ({шлях у грі: джерело}, пропущені, корені пакета).

    Корінь — тека, у якій лежить відома тека гри. Коренів може бути кілька («Моделі/Units…» і «Текстури/Textures…»);
    корінь, що повторює вже взяті файли, — інший варіант того самого скіна, і він пропускається цілком."""
    split = [(n, [p for p in n.replace("\\", "/").split("/") if p not in ("", ".")], s) for n, s in entries]
    split = [(n, [unicodedata.normalize("NFC", p) for p in ps], s) for n, ps, s in split if ps and not JUNK.search("/".join(ps))]

    def top_of(parts: list[str]) -> int | None:
        """Перша відома тека гри. У модульних пакетах («Modules/Buildings/Payload/Units/…») назва модуля схожа на теку гри,
        а справжні шляхи починаються після Payload."""
        low = [p.lower() for p in parts[:-1]]
        start = low.index("payload") + 1 if "payload" in low else 0
        return next((i for i, p in enumerate(low) if i >= start and p in TOPS), None)
    if title.lower() in TOPS and not any(top_of(ps) is not None for _, ps, _ in split):   # обрали саму теку Units
        split = [(n, [title, *ps], s) for n, ps, s in split]
    skipped, groups = [], {}
    for name, parts, src in split:
        if parts[-1].lower() == "skin.json" or parts[-1].lower() in PREVIEWS:
            continue
        top = top_of(parts)
        why = _why_not(name, parts, src, top)
        if why:
            skipped.append({"rel": "/".join(parts)[:300], "reason": why})
        else:
            groups.setdefault(tuple(parts[:top]), []).append(("/".join(parts[top:]), src))
    out: dict[str, object] = {}
    files: dict[str, str] = {}
    dirs: dict[str, str] = {}
    roots: list[tuple[str, ...]] = []
    for g in sorted(groups, key=lambda g: (-len(groups[g]), g)):
        twin = any(key(rel) in files for rel, _ in groups[g])
        for rel, src in sorted(groups[g], key=lambda x: x[0]):
            spot = None if twin else _place(rel, files, dirs)
            if spot:
                out[spot] = src
            else:
                skipped.append({"rel": "/".join((*g, rel)), "reason": "інший варіант тих самих файлів — щоб узяти його, додайте "
                                "його теку окремо" if twin else "така назва вже є (різниться хіба що регістром літер)"})
        if not twin:
            roots.append(g)
    return out, skipped, roots


# ---------------------------------------------------------------- джерела: тека і zip
def _walk(folder: Path) -> list[tuple[str, Path | None]]:
    out: list[tuple[str, Path | None]] = []
    for d, dirs, names in os.walk(folder):
        base = Path(d)
        for n in (*(x for x in dirs if (base / x).is_symlink()), *names):
            p = base / n
            out.append((p.relative_to(folder).as_posix(), None if p.is_symlink() or not p.is_file() else p))
        _count(len(out))
    return out


def _count(n: int) -> None:
    if n > MAX_FILES:
        raise SkinError(f"забагато файлів (понад {MAX_FILES}) — це не схоже на пакет скінів; оберіть саму теку пакета")


def _zip_name(info: zipfile.ZipInfo) -> str:
    """Ім'я в архіві: UTF-8, а в старих архівах без позначки — cp866 (DOS, 7-Zip) або cp1251."""
    if info.flag_bits & 0x800:
        return info.orig_filename
    raw = info.orig_filename.encode("cp437")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return max((raw.decode(e, "replace") for e in ("cp866", "cp1251")), key=lambda s: sum(c in "оаеиінтрсвлк" for c in s.lower()))


def _zip_entries(zf: zipfile.ZipFile) -> list[tuple[str, zipfile.ZipInfo | None]]:
    infos = zf.infolist()
    _count(len(infos))
    if any(i.flag_bits & 1 for i in infos):
        raise SkinError("архів захищено паролем — розпакуйте його самі й додайте теку")
    out = []
    for i in infos:
        name = _zip_name(i)
        if not name.endswith(("/", "\\")):
            kind = stat.S_IFMT(i.external_attr >> 16)
            out.append((name, i if kind in (0, stat.S_IFREG) else None))
    return out


def _refuse_other_archives(src: Path) -> None:
    with src.open("rb") as f:
        head = f.read(8)
    ext = src.suffix.lower()
    if ext in MPQ or head.startswith((b"MPQ", b"HM3W")):
        raise SkinError(f"{src.name}: {MPQ_HELP}")
    if ext in (".rar", ".7z") or head.startswith((b"Rar!", b"7z\xbc\xaf")):
        raise SkinError(f"{src.name}: архіви RAR і 7z лаунчер не відкриває. Розпакуйте його й додайте теку, що вийшла")
    if not zipfile.is_zipfile(src):
        raise SkinError(f"{src.name}: потрібна тека або справний архів .zip")


def _nothing(skipped: list[dict]) -> str:
    def first(*exts):
        return next((s["rel"] for s in skipped if s["rel"].lower().endswith(exts)), None)
    if first(*MPQ):
        return f"усередині лежить {first(*MPQ)}: {MPQ_HELP}"
    if first(*ARCHIVES):
        return f"усередині лежить ще один архів ({first(*ARCHIVES)}) — розпакуйте його й додайте теку, що вийшла"
    if first(*EXTS):
        return ("у пакеті є текстури або моделі, але жодну не можна поставити: "
                f"{first(*EXTS)} — {next(s['reason'] for s in skipped if s['rel'] == first(*EXTS))}")
    if first(*IMAGES):
        return "тут лише звичайні картинки, а гра читає текстури .blp, .dds або .tga"
    return "тут немає текстур (.blp, .dds, .tga) чи моделей (.mdx, .mdl) для гри"


# ---------------------------------------------------------------- метадані
def _text(v: object, limit: int) -> str:
    return " ".join("".join(c if c.isprintable() else " " for c in v).split())[:limit].strip() if isinstance(v, str) else ""


def _meta(raw: bytes) -> dict:
    try:
        d = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        d = None
    return d if isinstance(d, dict) else {}


def _find_extra(entries: list, roots: list[tuple[str, ...]], names: tuple[str, ...]) -> list[object]:
    """Файли з такими іменами поруч із коренем пакета або вище; найближчі до початку архіву — перші."""
    found = []
    for name, src in entries:
        *d, last = [p for p in name.replace("\\", "/").split("/") if p not in ("", ".")] or [""]
        if src is not None and last.lower() in names and any(list(r[:len(d)]) == d for r in roots):
            found.append((len(d), name, src))
    return [s for _, _, s in sorted(found, key=lambda x: x[:2])]


# ---------------------------------------------------------------- імпорт
def _fill(tmp: Path, entries: list, title: str, opener, on_progress) -> str:
    """Копіює прийняті файли в tmp і пише skin.json; повертає назву пакета."""
    files, skipped, roots = select(entries, title)
    if not files:
        raise SkinError(_nothing(skipped))
    total = sum(s.file_size if isinstance(s, zipfile.ZipInfo) else s.stat().st_size for s in files.values())
    full = iv.shortage(tmp.parent, min(total, MAX_BYTES))
    if full:
        raise SkinError(full)
    tmp.mkdir(parents=True)
    left = MAX_BYTES
    on_progress(0, total)
    for rel, src in files.items():
        dst = tmp / rel
        if not dst.resolve().is_relative_to(tmp.resolve()):        # друга лінія захисту: шлях уже перевірено в select
            raise SkinError(f"небезпечний шлях у пакеті: {rel}")
        dst.parent.mkdir(parents=True, exist_ok=True)
        with opener(src) as i, dst.open("xb") as o:
            while chunk := i.read(1 << 20):                        # рахуємо справжні байти, а не заявлені в архіві
                left -= len(chunk)
                if left < 0:
                    raise SkinError(f"пакет завеликий: понад {MAX_BYTES // 1024**3} ГБ після розпакування")
                o.write(chunk)
                on_progress(MAX_BYTES - left, total)
    meta = {}
    for src in _find_extra(entries, roots, ("skin.json",))[:1]:
        with opener(src) as f:
            meta = _meta(f.read(1 << 16))
    for src in _find_extra(entries, roots, tuple(PREVIEWS))[:1]:
        with opener(src) as f:
            data = f.read((10 << 20) + 1)
        name = next((n for n, magic in PREVIEWS.items() if data.startswith(magic)), None)
        if name and len(data) <= 10 << 20:
            (tmp / name).write_bytes(data)
    title = _text(meta.get("title"), 80) or _text(title, 80) or "Скін"
    if len(skipped) > MAX_SKIPPED:
        skipped = [*skipped[:MAX_SKIPPED], {"rel": "…", "reason": f"і ще {len(skipped) - MAX_SKIPPED} файлів"}]
    (tmp / "skin.json").write_text(json.dumps({"title": title, "author": _text(meta.get("author"), 80),
                                               "description": _text(meta.get("description"), 500), "skipped": skipped},
                                              ensure_ascii=False, indent=1), encoding="utf-8")
    return title


def _move_dir(src: Path, dst: Path) -> None:
    for wait in (0.2, 0.2, 0.2, 0.2, 0.2, *iv.LOCK_WAITS, None):
        try:
            return os.rename(src, dst)
        except PermissionError:                   # Windows: антивірус ще тримає щойно записані файли
            if wait is None:
                raise
            time.sleep(wait)


def clean(root: Path) -> None:
    """Недокопійовані пакети вбитого процесу."""
    for old in skins_dir(root).glob(".tmp-*"):
        shutil.rmtree(old, ignore_errors=True)


def import_pack(root: Path, src: Path, on_progress=lambda done, total: None) -> dict:
    """Тека або .zip → skins/<id>/. Повертає пакет, як у packs(). on_progress(байтів, усього); виняток із нього скасовує імпорт."""
    src, base = Path(src), skins_dir(root)
    with LOCK:
        tmp = base / f".tmp-{secrets.token_hex(4)}"
        try:
            clean(root)
            if src.is_dir():
                title = _fill(tmp, _walk(src), src.resolve().name, lambda p: p.open("rb"), on_progress)
            elif src.is_file():
                _refuse_other_archives(src)
                with zipfile.ZipFile(src) as zf:
                    title = _fill(tmp, _zip_entries(zf), src.stem, zf.open, on_progress)
            else:
                raise SkinError(f"не знайдено: {src}")
            slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40].strip("-") or "skin"
            slug = f"skin-{slug}" if RESERVED.match(slug) else slug
            ids = (slug if n == 1 else f"{slug}-{n}" for n in range(1, 10**6))
            pack = next(p for p in (base / i for i in ids) if not os.path.lexists(p))
            _move_dir(tmp, pack)
        except SkinError:
            raise
        except OSError as ex:
            if ex.errno == errno.ENOSPC or getattr(ex, "winerror", None) == 112:
                raise SkinError("на диску закінчилося місце. Звільніть його і спробуйте ще раз") from ex
            raise SkinError(f"не вдалося скопіювати пакет {src.name} ({ex}). Спробуйте ще раз") from ex
        except Exception as ex:                   # чужий архів може зламати розбір будь-чим: BadZipFile, zlib.error, MemoryError, struct.error…
            raise SkinError(f"не вдалося прочитати пакет {src.name} ({ex}). Спробуйте розпакувати його самі й додати теку") from ex
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    return _info(pack)


# ---------------------------------------------------------------- перелік
def _info(d: Path) -> dict:
    meta = _meta((d / "skin.json").read_bytes()) if (d / "skin.json").is_file() else {}
    was = [{"rel": s["rel"], "reason": s["reason"]} for s in meta.get("skipped") or [] if isinstance(s, dict)
           and isinstance(s.get("rel"), str) and isinstance(s.get("reason"), str)] if isinstance(meta.get("skipped"), list) else []
    try:
        files, skipped, _ = select(_walk(d), d.name)
    except SkinError as ex:
        files, skipped = {}, [{"rel": d.name, "reason": str(ex)}]
    return {"id": d.name, "title": _text(meta.get("title"), 80) or d.name, "author": _text(meta.get("author"), 80),
            "description": _text(meta.get("description"), 500), "files": len(files),
            "size_mb": round(sum(p.stat().st_size for p in files.values()) / 1024**2, 1),
            "preview": next((n for n in PREVIEWS if (d / n).is_file() and not (d / n).is_symlink()), None),
            "skipped": was + skipped, "has_models": any(r.lower().endswith(MODELS) for r in files)}


def _dirs(root: Path) -> dict[str, Path]:
    base = skins_dir(root)
    if not base.is_dir():
        return {}
    return {d.name: d for d in sorted(base.iterdir()) if d.is_dir() and not d.is_symlink() and not d.name.startswith(".")}


def _dir(root: Path, id: str) -> Path:
    d = _dirs(root).get(id)                       # лише справжня тека з переліку: «../щось» сюди не пройде
    if d is None:
        raise SkinError(f"немає такого пакета скінів: {id}")
    return d


def packs(root: Path) -> list[dict]:
    return [_info(d) for d in _dirs(root).values()]


def pack_files(root: Path, id: str) -> dict[str, Path]:
    """Шлях у грі → файл пакета. Відбір той самий, що при імпорті: теку могли змінити руками."""
    d = _dir(root, id)
    return select(_walk(d), d.name)[0]


def remove_pack(root: Path, id: str) -> None:
    """Видаляє нашу копію пакета (чи не встановлений він у грі, перевіряє той, хто викликає). Спершу перейменування: пакет зникає
    з переліку одразу й цілком; якщо файл тримає інша програма, решту прибере наступний імпорт."""
    with LOCK:
        d, tmp = _dir(root, id), skins_dir(root) / f".tmp-{secrets.token_hex(4)}"
        try:
            _move_dir(d, tmp)
        except OSError as ex:
            raise SkinError(f"не вдалося прибрати пакет {id} ({ex}) — закрийте програми, що його відкрили, і спробуйте ще раз") from ex
        shutil.rmtree(tmp, ignore_errors=True)


def conflicts(root: Path, ids: list[str]) -> dict[str, list[dict]]:
    """Для кожного пакета — з якими іншими з ids він ділить файли і скільки їх."""
    have = {i: {key(r) for r in pack_files(root, i)} for i in dict.fromkeys(ids)}
    return {a: [{"with": b, "files": len(have[a] & have[b])} for b in have if b != a and have[a] & have[b]] for a in have}
