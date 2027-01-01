"""Єдиний інсталятор: текст + голос для цілі (classic-1.31 | reforged | legacy). Сухий прогін за замовчуванням.

  python tools/run.py install --target classic-1.31 --parts text,voice [--full] [--ref SHA] [--apply]
  python tools/run.py uninstall --target classic-1.31 --parts text,voice
Текст: tools/textpack.py будує дерево (upstream з gitignored кешу + наші перетворення), тут — безпечний запис:
бекап чужого в <корінь>/Backups/ua-text/originals/, manifest.json, CHANGE-LOG.txt (з комітом upstream і sha256),
відкат однією командою; збій посеред запису → автоматичний відкат цього запуску (часткового встановлення не лишаємо).
Голос: tools/install_voices.py (той самий бекап, матеріалізація симлінків) із коренем цілі.
Корінь цілі = <гра з tools/gameconf.py>/<game_subdir> (Reforged: _retail_). Mods/ і Data/ не чіпаємо, нічого не видаляємо.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))   # `python -I` не додає теку скрипта
import campaign131  # noqa: E402
import gameconf  # noqa: E402
import install_voices as iv  # noqa: E402
import textpack  # noqa: E402

PARTS = ("text", "voice")
NS = "Backups/ua-text"
# ADR 0008: гра в локальній мережі з гравцями будь-якої локалізації не має ламатися — лише клієнтські файли.
# Карти поза одиночними кампаніями (classic/roc|tft, Campaign/[FrozenThrone/]), ігрові дані та скрипти синхронізуються між гравцями.
LAN_FORBIDDEN = (
    (re.compile(r"^(maps|_retail_/maps)/", re.I), "карти в Maps/ хостяться в мережі"),
    (re.compile(r"\.w3[mxn]$", re.I), "карта поза одиночними кампаніями"),
    (re.compile(r"\.slk$|func\.txt$|(^|/)ui/misc(data|game)\.txt$", re.I), "ігрові дані"),
    (re.compile(r"\.(j|ai)$|(^|/)scripts/", re.I), "ігрові скрипти"),
)
CAMPAIGN_MAP = re.compile(r"^(classic/(roc|tft)|campaign(/frozenthrone)?)/[^/]+\.w3[mx]$", re.I)


def lan_forbidden(rel: str) -> str | None:
    """Причина, чому файл ламає мережеву гру (ADR 0008), або None."""
    if CAMPAIGN_MAP.match(rel):
        return None
    return next((f"ADR 0008: {why}" for rx, why in LAN_FORBIDDEN if rx.search(rel)), None)


def write_check(rel: str, game: Path | None = None) -> str:
    """«OK» або «STOP: причина» для ручного запису `rel` у теку гри (скіл game-change):
    реальний шлях (крізь симлінки) має лишатися в грі, поза Mods/ і Data/, і не порушувати ADR 0008.
    Campaign/ для LAN безпечна, але 1.31.1 звідти наших карт не читає (показує EN): місія туди — помилка."""
    g = Path(os.path.realpath(game or gameconf.get_game_root()))
    real = Path(os.path.realpath(g / rel))
    if real == g or not real.is_relative_to(g):
        return "STOP: шлях поза текою гри"
    top = real.relative_to(g).parts[0].lower()
    if top in ("mods", "data"):
        return f"STOP: реальний шлях веде в {real.relative_to(g).parts[0]}/ (симлінк?) — {real}"
    if top == "campaign":
        return "STOP: карти з Campaign/ гра показує англійською; місії ставить make install-text FULL=1 REF=<tested_ref> у classic/"
    lan = lan_forbidden(real.relative_to(g).as_posix()) or lan_forbidden(Path(rel).as_posix())
    return f"STOP: {lan}" if lan else "OK"


class PackError(Exception):
    pass


def target_root(target: dict, game: Path) -> Path:
    root = Path(game) / target.get("game_subdir", "")
    if not root.is_dir():
        hint = " (для Reforged це тека _retail_ у теці гри)" if target.get("game_subdir") else ""
        raise PackError(f"тека цілі не знайдена: {root}{hint}")
    return root


def _load(root: Path) -> dict:
    p = root / NS / "manifest.json"
    m = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
    m.setdefault("files", {})
    m.setdefault("materialized", {})
    return m


def _put(src: Path, t: Path) -> None:
    """Копія через сусідній тимчасовий файл + os.replace: обірваний запис не лишає в грі обрізаного файлу."""
    part = t.with_name(t.name + ".ua-part")
    try:
        shutil.copy2(src, part)
        os.replace(part, t)
    finally:
        part.unlink(missing_ok=True)


def _save(root: Path, m: dict) -> None:
    (root / NS).mkdir(parents=True, exist_ok=True)
    p = root / NS / "manifest.json"
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(m, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, p)


def _is_ours(info: dict | None, sha: str) -> bool:
    """Файл у грі — наш: такий, як у маніфесті, або попередня наша версія (`was` — запис, обірваний до заміни файлу)."""
    return bool(info) and sha in (info["sha256"], info.get("was"))


def _keep_original(bdir: Path, rel: str, t: Path) -> None:
    """Чужий файл → originals/<rel>. Інший оригінал, що вже там лежить, не губимо: originals-old/<rel>.<sha8>."""
    o = bdir / "originals" / rel
    if o.is_file():
        if iv.sha(o) == iv.sha(t):
            return
        old = bdir / "originals-old" / f"{rel}.{iv.sha(o)[:8]}"
        old.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(o, old)
    o.parent.mkdir(parents=True, exist_ok=True)
    _put(t, o)


def _roll_back(root: Path, undo: list, man: dict, old: dict) -> None:
    for t, prev in reversed(undo):
        if isinstance(prev, str):                 # був симлінк
            t.unlink(missing_ok=True)
            os.symlink(prev, t)
        elif prev is not None:
            _put(prev, t)
        else:
            t.unlink(missing_ok=True)
    for lrel, i in man["materialized"].items():
        if lrel not in old["materialized"]:
            iv._unmaterialize(root, lrel, i, [])
    if old["files"] or old["materialized"]:
        _save(root, old)
    else:
        (root / NS / "manifest.json").unlink(missing_ok=True)


def _case_fix(root: Path, rel: str) -> str:
    """Якщо в цілі вже є файл із тим самим іменем в іншому регістрі (CASC-імена: OrcUnitStrings.txt) — зберегти його регістр."""
    d, name = root / Path(rel).parent, Path(rel).name
    if d.is_dir():
        names = os.listdir(d)                    # не exists(): на macOS/Windows регістр не розрізняється
        if name not in names:
            for n in names:
                if n.lower() == name.lower():
                    return (Path(rel).parent / n).as_posix()
    return rel


def plan_text(root: Path, tree: dict[str, Path]) -> dict:
    man = _load(root)
    out = {"files": [], "skipped": [], "materialize": [], "same": 0}
    seen = set()
    for rel0, src in sorted(tree.items()):
        rel = _case_fix(root, rel0)
        lan = lan_forbidden(rel)
        if lan:
            out["skipped"].append({"rel": rel, "reason": lan})
            continue
        kind, lrel, why = iv.classify(root, rel, man["materialized"])
        if kind == "skip":
            out["skipped"].append({"rel": rel, "reason": why})
            continue
        if kind == "materialize" and lrel not in seen:
            seen.add(lrel)
            raw, _, names = iv._link_info(root, lrel)
            out["materialize"].append({"rel": lrel, "link": raw, "entries": len(names)})
        t = root / rel
        if kind == "materialize":
            status = "new"
        elif t.is_file() and not t.is_symlink() and iv.sha(t) == iv.sha(src):
            status = "same"
        else:
            status = "update" if os.path.lexists(t) else "new"
        out["same"] += status == "same"
        out["files"].append({"rel": rel, "src": src, "status": status, "materialize": lrel})
    return out


def _changelog(root: Path, what: str, log: list[str], head: list[str]) -> None:
    (root / NS).mkdir(parents=True, exist_ok=True)
    with open(root / NS / "CHANGE-LOG.txt", "a", encoding="utf-8") as f:
        f.write(f"\n== {dt.datetime.now().isoformat(timespec='seconds')} {what} (tools/install_pack.py)\n")
        f.write("".join(h + "\n" for h in head))
        f.write("".join(x + "\n" for x in log))


def apply_text(root: Path, tree: dict[str, Path], meta: dict) -> dict:
    """Все або нічого: помилка чи Ctrl-C посеред запису відкочує зроблене цим запуском. Маніфест пишеться ДО кожного
    файлу, тож навіть після вбитого процесу наступний запуск відрізняє наші файли від чужих і не губить оригіналів."""
    pl = plan_text(root, tree)
    man = _load(root)
    old = json.loads(json.dumps(man))
    bdir = root / NS
    log: list[str] = []
    undo: list = []
    installed = 0
    try:
        for m in pl["materialize"]:
            iv._materialize(root, m["rel"], man, log)
            _save(root, man)
        for f in pl["files"]:
            rel, src, t = f["rel"], f["src"], root / f["rel"]
            info = man["files"].get(rel)
            if f["status"] == "same" and info:
                continue
            backup, was, kept = bool(info and info.get("backup")), None, False
            if t.is_symlink():
                undo.append((t, os.readlink(t)))
                t.unlink()
            elif t.exists():
                was = iv.sha(t)
                if _is_ours(info, was):
                    keep = bdir / "prev" / rel
                    keep.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(t, keep)
                else:                             # чужий файл, зокрема новіший, який поклали поверх нашого
                    _keep_original(bdir, rel, t)
                    keep, was, backup, kept = bdir / "originals" / rel, None, True, True
                undo.append((t, keep))
            else:
                undo.append((t, None))
            t.parent.mkdir(parents=True, exist_ok=True)
            sha = iv.sha(src)
            man["files"][rel] = {"sha256": sha, "backup": backup, **({"was": was} if was else {})}
            _save(root, man)
            _put(src, t)
            installed += 1
            log.append(f"INSTALLED {rel} sha256={sha}" + (" (original backed up)" if kept else ""))
    except BaseException as ex:                   # і KeyboardInterrupt
        _roll_back(root, undo, man, old)
        if isinstance(ex, (OSError, iv.InstallError)):
            raise PackError(f"запис перервано ({ex}); зроблене цим запуском відкочено, гра як була") from ex
        raise
    for i in man["files"].values():
        i.pop("was", None)
    man["source"] = meta
    _save(root, man)
    _retire(root, man, tree, log)
    head = [f"SOURCE upstream {meta.get('repo', textpack.REPO)} commit={meta.get('commit')} variant={meta.get('variant')} "
            f"archive_sha256={meta.get('archive_sha256')} target={meta.get('target')}",
            f"ROLLBACK: python tools/run.py uninstall --target {meta.get('target')} --parts text"]
    _changelog(root, "install text", log, head)
    return {"installed": installed, "unchanged": pl["same"], "skipped": pl["skipped"], "log": log}


def _remove(root: Path, rel: str, info: dict, log: list[str]) -> None:
    """Прибирає наш файл і повертає оригінал із бекапу; змінений не нами — не чіпає."""
    t, orig = root / rel, root / NS / "originals" / rel
    if t.is_file() and not t.is_symlink() and _is_ours(info, iv.sha(t)):
        if info.get("backup") and orig.is_file():
            _put(orig, t)
        else:
            t.unlink()
        log.append(f"REMOVED {rel}" + (" (original restored)" if info.get("backup") else ""))
    else:
        log.append(f"SKIP {rel}: змінений не нами або вже відсутній — не чіпаю")


def _retire(root: Path, man: dict, tree: dict[str, Path], log: list[str]) -> None:
    """31.12.2026 місії 1.31 лягали в Campaign/, звідки гра їх не читає. Коли збірка ставить їх у classic/, повертаємо
    Campaign/ як було: наші карти прибираємо, оригінали репаку — з бекапу."""
    if not any(r.startswith("classic/") for r in tree):
        return
    for rel in [r for r in man["files"] if r.startswith("Campaign/") and r not in tree]:
        _remove(root, rel, man["files"].pop(rel), log)
        _save(root, man)


def uninstall_text(root: Path) -> dict:
    man = _load(root)
    log: list[str] = []
    for rel, info in sorted(man["files"].items()):
        _remove(root, rel, info, log)
    left = {}
    for lrel, i in sorted(man["materialized"].items(), reverse=True):
        if not iv._unmaterialize(root, lrel, i, log):
            left[lrel] = i
    _save(root, {"files": {}, "materialized": left})
    _changelog(root, "uninstall text", log, [])
    return {"removed": sum(x.startswith("REMOVED") for x in log), "log": log}


# ---------------------------------------------------------------- оркестрація
def prepare(target_id: str, full: bool = False, ref: str | None = None, game: Path | None = None,
            fdf_template: Path | None = None, fonts_from: Path | None = None, log=print):
    target = textpack.load_target(target_id)
    game = Path(game or gameconf.get_game_root())
    root = target_root(target, game)
    up = textpack.get_upstream(target, full, ref, log)
    res = textpack.build(target, up, game=game, fdf_template=fdf_template, fonts_from=fonts_from)
    return target, game, root, res


def run(target_id: str, parts: list[str], *, apply: bool = False, full: bool = False, ref: str | None = None,
        game: Path | None = None, fdf_template: Path | None = None, fonts_from: Path | None = None, out=print) -> int:
    bad = [p for p in parts if p not in PARTS]
    if bad:
        out(f"невідома частина: {bad}; є: {', '.join(PARTS)}")
        return 2
    try:
        target = textpack.load_target(target_id)
        game = Path(game or gameconf.get_game_root())
        root = target_root(target, game)
        out(f"ціль: {target['title']} [{target['status'].upper()}]\nкорінь: {root}\n")
        meta = {}
        if "text" in parts:
            _, _, _, res = prepare(target_id, full, ref, game, fdf_template, fonts_from, out)
            meta = {**res.source, "repo": textpack.REPO, "target": target_id}
            pl = plan_text(root, res.files)
            hk = res.stats.get("hotkeys", {})
            new = sum(f["status"] == "new" for f in pl["files"])
            upd = sum(f["status"] == "update" for f in pl["files"])
            out(f"ТЕКСТ: коміт upstream {meta['commit'][:10]} ({meta['variant']}), sha256 {meta['archive_sha256'][:16]}…\n"
                f"  нових {new}, змінюється {upd}, без змін {pl['same']}, пропущено {len(pl['skipped'])}")
            if hk:
                out(f"  гарячі клавіші: маркерів додано {hk.get('markers_added', 0)} у {hk.get('tips_changed', 0)} підказках "
                    f"({hk.get('sections_changed', 0)} секцій; без |c було {hk.get('sections_without_markup', 0)} з "
                    f"{hk.get('sections_with_hotkey', 0)}); пропущено вже з розміткою {hk.get('skipped_already', 0)}, "
                    f"неприйнятна клавіша {hk.get('skipped_badkey', 0)}")
            rp = res.stats.get("repack")
            if rp:
                out(f"  патч балансу репаку: додано ключів {rp['keys']}, секцій {rp['sections']}, характеристик в описах "
                    f"{rp['stats']} (англійською лишилось {rp['english']})")
            cm = res.stats.get("campaign")
            if cm:
                out(f"  кампанійні карти: власні переклади рядків — {cm['maps']} карт, {cm['strings']} рядків")
            c131, total = res.stats.get("campaign131", {}), res.stats.get("campaign131_total", 0)
            if len(c131) < total:
                out(f"  УВАГА: українських місій зібрано {len(c131)} із {total}; решта лишиться англійською (причини нижче)")
            elif target.get("campaign_map_rebuild") and not full:
                out("  кампанії не входять у легкий варіант — додайте --full (або run.py install-all)")
            if c131:
                by = {k: sum(r["by_method"][k] for r in c131.values()) for k in campaign131.METHODS}
                out(f"  місії 1.31 у classic/: карт {len(c131)}, шляхів між місіями {sum(r.get('next', 0) for r in c131.values())}, рядків перекладено {sum(r['translated'] for r in c131.values())} "
                    f"({', '.join(f'{k} {v}' for k, v in by.items())})")
                for rel, r in sorted(c131.items()):
                    for w in r["warnings"]:
                        out(f"    УВАГА {rel}: {w}")
            for name, r in res.stats.get("fdf", {}).items():
                out(f"  FDF 1.31 {name}: id {r['ids']}, перекладено {r['translated']}, лишились англійськими: "
                    f"немає в upstream {len(r['missing_in_upstream'])}, інші %-специфікатори {len(r['format_mismatch'])}")
            for name, r in res.stats.get("ui", {}).items():
                if "missions" in r:
                    out(f"  UI 1.31 {name}: значень {r['values']} ({r['fields']} полів), зайвих у таблиці {len(r['unused'])}, "
                        f"не збіглись поля {len(r['mismatch'])}; місій {r['missions']}, на українські карти {r.get('redirected', 0)}")
                else:
                    out(f"  UI 1.31 {name}: рядків перекладено {r['lines']}, зайвих у таблиці {len(r['unused'])}, "
                        f"не збіглись {len(r['mismatch'])}")
            if "fonts" in res.stats:
                out(f"  шрифти з вашої гри: {', '.join(res.stats['fonts']) or 'немає'}")
            for s in res.skipped + [f"{x['rel']}: {x['reason']}" for x in pl["skipped"]]:
                out(f"  ПРОПУСК {s}")
            if apply:
                r = apply_text(root, res.files, meta)
                out(f"  встановлено {r['installed']}, без змін {r['unchanged']}. Відкат: python tools/run.py uninstall "
                    f"--target {target_id} --parts text")
        if "voice" in parts:
            if target.get("voice") == "experimental":
                out("ГОЛОС: ЕКСПЕРИМЕНТАЛЬНО для цієї цілі (не перевірено на справжній грі)")
            try:
                vp = iv.plan(root)
                out(f"ГОЛОС: файлів {len(vp['files'])} (без змін {vp['same']}), симлінків до матеріалізації "
                    f"{len(vp['materialize'])}, пропущено {len(vp['skipped'])}")
                if apply:
                    r = iv.apply(root)
                    out(f"  встановлено {r['installed']}, без змін {r['unchanged']}")
            except iv.InstallError as ex:
                out(f"ГОЛОС: пропущено — {ex}")
        if not apply:
            out("\nЦе план, у гру нічого не записано. Додайте --apply (лише за вашим рішенням).")
        return 0
    except (PackError, textpack.TextPackError, iv.InstallError) as ex:
        out(f"ПОМИЛКА: {ex}")
        return 1


def run_uninstall(target_id: str, parts: list[str], game: Path | None = None, out=print) -> int:
    try:
        target = textpack.load_target(target_id)
        root = target_root(target, Path(game or gameconf.get_game_root()))
        if "text" in parts:
            out(f"текст: прибрано {uninstall_text(root)['removed']} файлів")
        if "voice" in parts:
            out(f"голос: прибрано {iv.uninstall(root)['removed']} файлів")
        return 0
    except (PackError, textpack.TextPackError, iv.InstallError) as ex:
        out(f"ПОМИЛКА: {ex}")
        return 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("action", choices=("install", "uninstall"))
    ap.add_argument("--target", default="classic-1.31", choices=sorted(t["id"] for t in textpack.all_targets()))
    ap.add_argument("--parts", default="text,voice")
    ap.add_argument("--full", action="store_true", help="з кампаніями (~1 ГБ)")
    ap.add_argument("--ref", help="зафіксувати коміт/тег upstream (типово — найновіший main)")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--fdf-template", type=Path)
    ap.add_argument("--fonts-from", type=Path)
    a = ap.parse_args(argv)
    parts = [p.strip() for p in a.parts.split(",") if p.strip()]
    if a.action == "uninstall":
        return run_uninstall(a.target, parts)
    return run(a.target, parts, apply=a.apply, full=a.full, ref=a.ref, fdf_template=a.fdf_template, fonts_from=a.fonts_from)


if __name__ == "__main__":
    sys.exit(main())
