"""Скіни (текстури й моделі) у грі: увімкнути кілька пакетів у заданому порядку, вимкнути, повернути оригінал.

Гру завжди зводимо до точного списку пакетів (apply), пізніший пакет перемагає. Бекапи, маніфест і журнал — у
`<гра>/Backups/ua-skins/`. Пакети (імпорт, перелік) — tools/skinpack.py.

Як тримаємо обіцянку «оригінал завжди повернеться»:
  * спершу копії оригіналів, потім маніфест із наміром (що ставимо, що прибираємо, як було), і лише тоді зміни в грі. Тож і після
    вбитого процесу кожен файл упізнається за sha256: наш, попередній наш або оригінал — наступний запуск доведе справу до кінця;
  * помилка посеред запису відкочує весь запуск;
  * файл, який гравець змінив після нас, не чіпаємо; файли тексту й озвучки — теж;
  * симлінки репаку: крізь них не пишемо. Симлінк-файл замінюємо й пам'ятаємо його ціль; симлінк-теку розгортаємо в справжню
    (install_voices._materialize), зокрема вкладені. Повернути таку теку можна, коли в ній не лишилось чужих файлів, а туди ж
    ставлять текст і озвучка. Тому, йдучи першими, передаємо запис про теку в їхній маніфест, а йдучи останніми — згортаємо й
    те, що лишили вони (_tidy). Порядок видалення будь-який.
"""
from __future__ import annotations

import contextlib
import copy
import datetime as dt
import json
import os
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))   # `python -I` не додає теку скрипта
import install_pack as ip  # noqa: E402
import install_voices as iv  # noqa: E402
from skinpack import SkinError, clean, conflicts, cosmetic, import_pack, key, pack_files, packs, remove_pack, skins_dir  # noqa: E402

__all__ = ["SkinError", "apply", "clean", "conflicts", "import_pack", "installed", "interrupted", "packs", "plan", "remove_pack", "skins_dir", "uninstall"]
NS = "Backups/ua-skins"
EMPTY = {"packs": [], "files": {}, "materialized": {}, "dirs": []}
CHANGED = "файл змінено після встановлення — лишаємо вашу версію"


@dataclass
class Job:
    """Одна зміна в грі: поставити src або (src=None) повернути те, що було до нас."""
    rel: str
    state: str                                    # missing | ours | original | foreign (див. _state)
    rec: dict                                     # запис маніфесту: {sha256, pack, link, backup, orig[, was]}
    src: Path | None = None
    status: str = ""


@dataclass
class Plan:
    put: list[Job] = field(default_factory=list)
    take: list[Job] = field(default_factory=list)
    drop: list[str] = field(default_factory=list)            # записи, які просто забуваємо: у грі вже не наше
    links: dict[str, dict] = field(default_factory=dict)     # теки-симлінки, які розгортаємо: {rel: {link_target, entries}}
    dirs: set[str] = field(default_factory=set)              # теки, яких у грі ще не було
    same: list[tuple[str, str, str]] = field(default_factory=list)   # (шлях, пакет, sha256)
    skipped: list[dict] = field(default_factory=list)


@contextlib.contextmanager
def _errors():
    try:
        yield
    except (OSError, iv.InstallError, ip.PackError) as ex:
        raise SkinError(f"не вдалося: {ex}. Файли гри цілі; закрийте гру, якщо вона відкрита, і спробуйте ще раз") from ex
    except ValueError as ex:
        raise SkinError(f"пошкоджений файл manifest.json у теці Backups гри ({ex})") from ex


# ---------------------------------------------------------------- маніфест
def _load(game: Path) -> dict:
    if not game.is_dir():
        raise SkinError(f"тека гри не знайдена: {game}")
    p = game / NS / "manifest.json"
    return {**copy.deepcopy(EMPTY), **(json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {})}


def _save(game: Path, man: dict) -> None:
    p = game / NS / "manifest.json"
    if man == EMPTY:
        p.unlink(missing_ok=True)
        return
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(man, indent=1, ensure_ascii=False), encoding="utf-8")
    iv.replace(tmp, p)


def _folders(rels) -> dict[str, str]:
    """{ключ: написання} усіх тек, у яких (на будь-якій глибині) лежать ці файли."""
    return {key(d.as_posix()): d.as_posix() for r in rels for d in Path(r).parents}


# ---------------------------------------------------------------- що зараз у грі
def _direct(game: Path, rel: str) -> bool:
    """Шлях веде просто в цю теку гри, без жодного посилання (симлінка чи junction) дорогою."""
    return key(os.path.realpath(game / rel)) == key(os.path.normpath(os.path.join(os.path.realpath(game), rel)))


def _state(t: Path, rec: dict | None) -> tuple[str, str]:
    """(стан, sha256). missing — немає; ours — наш файл; original — те, що було до нас; foreign — чужий, запису про нього
    немає; changed — змінений після нас."""
    if t.is_symlink():
        back = rec and rec["link"] and iv._norm_link(os.readlink(t)) == iv._norm_link(rec["link"])
        return "original" if back else "changed" if rec else "foreign", iv.sha(t) if t.is_file() else ""
    if not t.is_file():
        return "changed" if os.path.lexists(t) else "missing", ""
    sha = iv.sha(t)
    if not rec:
        return "foreign", sha
    return "ours" if sha in (rec["sha256"], rec.get("was")) else "original" if sha == rec["orig"] else "changed", sha


def _parents(game: Path, rel: str) -> tuple[str | None, dict[str, dict]]:
    """Дорога до файлу: (чому туди не можна, які теки-симлінки доведеться розгорнути — від верхньої до нижньої)."""
    links: dict[str, dict] = {}
    real, parts = "", rel.split("/")[:-1]
    for i in range(len(parts)):
        lrel = "/".join(parts[: i + 1])
        cur = os.path.join(real, parts[i]) if real else str(game / lrel)
        if not os.path.lexists(cur):
            break
        if not os.path.isdir(cur):
            return f"{lrel} у грі — не тека", {}
        if real:                                  # коли розгорнемо верхню теку, ця стане симлінком на cur
            raw, real, names = cur, cur, os.listdir(cur)
        elif os.path.islink(cur):
            raw, real, names = iv._link_info(game, lrel)
        else:
            continue
        links[lrel] = {"link_target": raw, "entries": {n: os.path.join(real, n) for n in names}}
    if not _direct(game, Path(next(iter(links), rel)).parent.as_posix()):
        return "тека у грі веде в інше місце", {}
    return None, links


def _actual(game: Path, rel: str, seen: dict[Path, dict[str, str]]) -> str:
    """Той самий шлях із написанням, яке вже є в грі (або яке ми щойно запланували): Units/Human, а не units/human."""
    cur, out = game, []
    for part in rel.split("/"):
        if cur not in seen:
            names = os.listdir(cur) if cur.is_dir() else []
            seen[cur] = {**{key(n): n for n in names}, **{n: n for n in names}}
        out.append(seen[cur].get(part) or seen[cur].setdefault(key(part), part))
        cur = cur / out[-1]
    return "/".join(out)


# ---------------------------------------------------------------- план
def _wanted(root: Path, ids: list[str]) -> dict[str, tuple[str, Path, str]]:
    """{ключ: (шлях, файл пакета, id пакета)}; пізніший пакет перемагає."""
    return {key(rel): (rel, src, i) for i in ids for rel, src in pack_files(root, i).items()}


def _owned(game: Path) -> set[str]:
    return {key(r) for m in (ip._load(game), iv._load(game)) for r in m["files"]}


def _compute(game: Path, man: dict, wanted: dict[str, tuple[str, Path, str]]) -> Plan:
    pl, seen, memo = Plan(), {}, {}
    owned, known, handled = _owned(game), {key(r): r for r in man["files"]}, set()

    def parents(rel: str):
        d = Path(rel).parent
        if d not in memo:
            memo[d] = _parents(game, rel)
        return memo[d]
    for k, (rel0, src, pack) in sorted(wanted.items()):
        rel = known.get(k) or _actual(game, rel0, seen)
        t, (why, links) = game / rel, parents(rel)
        old = None if links else man["files"].get(rel)       # теку знову зробили посиланням — нашого файлу там немає
        lan = None if cosmetic(rel, src) else ip.lan_forbidden(rel)
        why = ("цей файл ставить український текст або озвучка" if k in owned else lan or why
               or ("у грі це тека" if t.is_dir() else None))
        if why:
            pl.skipped.append({"rel": rel, "pack": pack, "reason": why})
            continue
        handled.add(rel)
        (state, now), sha = _state(t, old), iv.sha(src)
        if state == "changed":
            pl.skipped.append({"rel": rel, "pack": pack, "reason": CHANGED})
            continue
        if now == sha and state in ("ours", "foreign"):
            pl.same.append((rel, pack, sha))
            continue
        rec = {"sha256": sha, "pack": pack, "link": None, "backup": False, "orig": None}
        if old:
            rec |= {f: old[f] for f in ("link", "backup", "orig")} | ({"was": now} if state == "ours" else {})
        elif links:
            rec["link"] = links.get(Path(rel).parent.as_posix(), {"entries": {}})["entries"].get(t.name)
        elif t.is_symlink():
            rec["link"] = os.readlink(t)
        elif state == "foreign":
            rec |= {"backup": True, "orig": now}
        pl.put.append(Job(rel, state, rec, src, "update" if os.path.lexists(t) else "new"))
        pl.links |= links
        pl.dirs |= {d for d in _folders([rel]).values() if not os.path.lexists(game / d)}
    for rel, rec in sorted(man["files"].items()):
        if rel in handled:
            continue
        why, links = parents(rel)
        state = "original" if why or links else _state(game / rel, rec)[0]
        orig = game / NS / "originals" / rel
        if state == "changed":
            pl.skipped.append({"rel": rel, "pack": rec["pack"], "reason": CHANGED})
            pl.drop.append(rel)
        elif state == "original" or (state == "missing" and not rec["backup"] and rec["link"] is None):
            pl.drop.append(rel)
        elif rec["backup"] and not (orig.is_file() and iv.sha(orig) == rec["orig"]):
            pl.skipped.append({"rel": rel, "pack": rec["pack"], "reason": f"резервна копія в {NS}/originals зникла або пошкоджена — "
                               "лишаємо скін"})
        else:
            pl.take.append(Job(rel, state, rec))
    return pl


# ---------------------------------------------------------------- запис
def _swap(game: Path, j: Job, undo: list) -> None:
    """Одна заміна. Запис у undo додається до зміни, щоб відкат бачив і обірвану."""
    t, orig, prev = game / j.rel, game / NS / "originals" / j.rel, game / NS / "prev" / j.rel
    if not _direct(game, Path(j.rel).parent.as_posix()):
        raise SkinError(f"{j.rel}: тека у грі веде в інше місце — зупинено, нічого не змінено")
    t.parent.mkdir(parents=True, exist_ok=True)
    if j.state == "ours":
        prev.parent.mkdir(parents=True, exist_ok=True)
        undo.append((t, prev))
        iv.replace(t, prev)
    elif t.is_symlink():
        undo.append((t, os.readlink(t)))
        t.unlink()
    elif os.path.lexists(t):
        if not orig.is_file():
            raise SkinError(f"{j.rel}: файл з'явився в грі під час роботи — зупинено, нічого не змінено")
        undo.append((t, orig))
    else:
        undo.append((t, None))
    if j.src:
        ip._put(j.src, t)
    elif j.rec["link"] is not None:
        os.symlink(j.rec["link"], t)
    elif j.rec["backup"]:
        ip._put(orig, t)


def _undo(game: Path, undo: list) -> int:
    """Відкат цього запуску; повертає, скільки файлів не вдалося повернути (напр. зайняті грою у Windows)."""
    bad = 0
    for t, was in reversed(undo):
        try:
            if was is None:
                t.unlink(missing_ok=True)
            elif isinstance(was, str):
                if not t.is_symlink():
                    t.unlink(missing_ok=True)
                    os.symlink(was, t)
            elif was.is_relative_to(game / NS / "prev"):
                if was.exists():                  # інакше заміна обірвалась іще до перенесення
                    os.replace(was, t)
            else:
                ip._put(was, t)
        except OSError:
            bad += 1
    return bad


def _write(game: Path, pl: Plan, man: dict, ids: list[str], log: list[str], on_progress) -> None:
    """Усе або нічого. man змінюється на місці; виняток означає, що гра як до запуску."""
    old, undo, work = copy.deepcopy(man), [], [*pl.take, *pl.put]
    bdir = game / NS
    try:
        shutil.rmtree(bdir / "prev", ignore_errors=True)
        for j in pl.put:                          # 1. копії оригіналів — гра ще не змінена
            if j.rec["backup"] and j.state == "foreign":
                ip._keep_original(bdir, j.rel, game / j.rel)
        man["files"] |= {j.rel: j.rec for j in pl.put}
        man["materialized"] |= pl.links
        man["dirs"] = sorted({*man["dirs"], *pl.dirs})
        man["packs"] = [*ids, *(p for p in man["packs"] if p not in ids)]
        man["pending"] = True
        _save(game, man)                          # 2. намір
        for lrel in sorted(pl.links):             # 3. гра: верхня тека завжди раніше за вкладену
            iv._materialize(game, lrel, man, log)
        for n, j in enumerate(work, 1):
            _swap(game, j, undo)
            log.append(f"INSTALLED {j.rel} sha256={j.rec['sha256']} pack={j.rec['pack']}" if j.src else f"RESTORED {j.rel}"
                       if j.rec["backup"] or j.rec["link"] is not None else f"REMOVED {j.rel}")
            if on_progress:
                on_progress(n, len(work))
        for j in pl.take:
            del man["files"][j.rel]
        for rec in man["files"].values():
            rec.pop("was", None)
        man["packs"] = ids
        del man["pending"]
        _save(game, man)                          # 4. зроблено; далі лише прибирання, яке можна повторити
    except BaseException as ex:                   # і KeyboardInterrupt
        bad = _undo(game, undo)
        if bad:                                   # маніфест із наміром лишається: за ним наступний запуск усе впізнає
            raise SkinError(f"запис перервано ({ex}), і {bad} файлів не вдалося повернути. Закрийте гру й поверніть оригінали "
                            "ще раз — копії цілі") from ex
        back = old | {"materialized": old["materialized"] | man["materialized"], "dirs": sorted({*old["dirs"], *man["dirs"]})}
        with contextlib.suppress(OSError, ValueError):
            _tidy(game, back, [])
            _save(game, back)
        raise
    shutil.rmtree(bdir / "prev", ignore_errors=True)


def _link_back(game: Path, lrel: str, info: dict, log: list[str]) -> bool:
    """Розгорнута тека → знову симлінк. True — запис про неї більше не потрібен."""
    d = game / lrel
    if not _direct(game, Path(lrel).parent.as_posix()):      # верхня тека вже посилання: тут нашого немає
        return True
    shutil.rmtree(d.with_name(d.name + ".ua-tmp"), ignore_errors=True)      # лишок iv._materialize від убитого процесу
    if d.is_symlink():
        return True
    if not os.path.lexists(d):                    # процес убито між видаленням і створенням
        os.symlink(info["link_target"], d, target_is_directory=True)
        return True
    return iv._unmaterialize(game, lrel, info, log)


def _tidy(game: Path, man: dict, log: list[str]) -> None:
    """Прибирає порожні теки, які ми створили, і згортає розгорнуті теки, де вже нема нічиїх файлів. Спільні з текстом чи
    озвучкою передає їм. Повторний виклик безпечний: що не вдалося, лишається в маніфесті до наступного разу."""
    mine = _folders(man["files"])
    others = [(ip._load(game), ip._save), (iv._load(game), iv._save)]
    theirs = [_folders(m["files"]) for m, _ in others]
    for d in sorted(man["dirs"], key=len, reverse=True):
        if key(d) in mine:
            continue
        if _direct(game, d):
            try:
                (game / d).rmdir()
            except FileNotFoundError:
                pass
            except OSError:                       # там уже чиїсь файли
                continue
        man["dirs"].remove(d)
    everyone = [*(m["materialized"] for m, _ in others), man["materialized"]]
    records = {key(r): (r, info) for mat in everyone for r, info in mat.items()}
    touched = set()
    for k, (lrel, info) in sorted(records.items(), reverse=True):
        owners = [n for n, t in enumerate(theirs) if k in t]
        if k in mine:
            continue
        if owners:                                # згорне той, хто піде останнім, тож запис потрібен кожному з них
            for n in owners:
                if k not in map(key, everyone[n]):
                    everyone[n][theirs[n][k]] = info      # написання теки — як у їхніх файлах
                    touched.add(n)
            man["materialized"].pop(lrel, None)
            continue
        try:
            if not _link_back(game, lrel, info, log):
                continue
        except OSError as ex:
            log.append(f"SKIP {lrel}: {ex}")
            continue
        for n, mat in enumerate(everyone):
            for r in [r for r in mat if key(r) == k]:
                del mat[r]
                touched.add(n)
    for n, (m, save) in enumerate(others):
        if n in touched:
            save(game, m)


def _reconcile(game: Path, wanted: dict, ids: list[str], on_progress=None) -> Plan:
    with iv.LOCK:                                 # студія може ставити озвучку в ту саму гру з іншого потоку
        man = _load(game)
        old, log = copy.deepcopy(man), []
        if man.pop("pending", None):              # минулий запуск убито: прибираємо недописані копії ip._put
            for rel in man["files"]:
                if _direct(game, Path(rel).parent.as_posix()):
                    (game / f"{rel}.ua-part").unlink(missing_ok=True)
            for lrel, info in sorted(man["materialized"].items()):
                if not os.path.lexists(game / lrel):      # убито посеред розгортання: спершу повертаємо саме посилання
                    _link_back(game, lrel, info, log)
        pl = _compute(game, man, wanted)
        full = pl.put and iv.shortage(game, sum(j.src.stat().st_size for j in pl.put))      # попередні файли лежать поруч до кінця
        if full:
            raise SkinError(full)
        if pl.put or pl.take:
            _write(game, pl, man, ids, log, on_progress)
        for rel in pl.drop:
            del man["files"][rel]
        for rel, pack, sha in pl.same:
            if rel in man["files"]:               # файл, що й до нас був таким самим, не записуємо
                man["files"][rel] |= {"pack": pack, "sha256": sha}
                man["files"][rel].pop("was", None)
        man["packs"] = ids
        _tidy(game, man, log)
        if man != old or any(not x.startswith("SKIP") for x in log):
            _save(game, man)
            (game / NS).mkdir(parents=True, exist_ok=True)
            with open(game / NS / "CHANGE-LOG.txt", "a", encoding="utf-8") as f:
                f.write(f"\n== {dt.datetime.now().isoformat(timespec='seconds')} packs={ids} (tools/skins.py)\n"
                        "ROLLBACK: лаунчер → Скіни → повернути оригінали\n")
                f.write("".join(x + "\n" for x in [*log, *(f"SKIP {s['rel']}: {s['reason']}" for s in pl.skipped)]))
    return pl


# ---------------------------------------------------------------- для лаунчера
def plan(root: Path, game: Path, ids: list[str]) -> dict:
    """Що зробить apply; нічого не пише. remove — файли вимкнених пакетів, замість яких повернеться оригінал."""
    with _errors():
        pl = _compute(Path(game), _load(Path(game)), _wanted(root, ids))
    return {"files": sorted([{"rel": j.rel, "pack": j.rec["pack"], "status": j.status} for j in pl.put]
                            + [{"rel": r, "pack": p, "status": "same"} for r, p, _ in pl.same], key=lambda f: f["rel"]),
            "skipped": pl.skipped, "same": len(pl.same), "remove": [j.rel for j in pl.take],
            "materialize": [{"rel": r, "link": i["link_target"], "entries": len(i["entries"])} for r, i in sorted(pl.links.items())]}


def apply(root: Path, game: Path, ids: list[str], on_progress=None) -> dict:
    """Гра = рівно ці пакети в цьому порядку (останній перемагає); [] — повернути оригінали. on_progress(зроблено, всього)."""
    ids = list(dict.fromkeys(ids))
    with _errors():
        pl = _reconcile(Path(game), _wanted(root, ids), ids, on_progress)
    return {"installed": len(pl.put), "removed": len(pl.take), "unchanged": len(pl.same), "skipped": pl.skipped}


def installed(game: Path) -> dict:
    with _errors():
        man = _load(Path(game))
    return {"packs": man["packs"], "files": len(man["files"])}


def interrupted(game: Path) -> bool:
    """Чи лишився в маніфесті намір незавершеного запуску."""
    return bool(_load(Path(game)).get("pending"))


def uninstall(game: Path) -> dict:
    """Повернути все, як було. kept — чого не чіпали й чому. Пакети в теці даних для цього не потрібні."""
    with _errors():
        pl = _reconcile(Path(game), {}, [])
    back = sum(j.rec["backup"] or j.rec["link"] is not None for j in pl.take)
    return {"removed": len(pl.take) - back, "restored": back, "kept": pl.skipped}
