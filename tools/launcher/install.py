"""Робота завдань plan / apply / uninstall над install_pack, install_voices і skins. Перевірки гри — у service.py.

План нічого не пише в гру; apply ставить рівно те, що було в плані (дерево перекладу й озвучку зібрано заздалегідь,
тож помилки мережі чи ffmpeg трапляються до першого запису). Бекапи, маніфести й відкат — інсталяторів.
"""
from __future__ import annotations

import shutil
from pathlib import Path

import install_all
import install_pack
import install_voices as iv
import textpack

import voices

from . import downloads, system
from .errors import LauncherError, explain
from .jobs import Job

TARGET = install_all.TARGET
PARTS = ("text", "voice")
NO_FFMPEG = "Озвучку пропущено: немає програми ffmpeg, яка готує звук для гри."


def _quiet(load, root: Path | None) -> dict:
    try:
        return load(root) if root else {"files": {}}
    except (OSError, ValueError, AttributeError):
        return {"files": {}}


def installed(game: Path | None) -> dict:
    """State.parts без скінів: що вже встановлено нами (за маніфестами в грі)."""
    t, v = _quiet(install_pack._load, game), _quiet(iv._load, game)
    return {"text": {"installed": bool(t["files"]), "files": len(t["files"]), "commit": (t.get("source") or {}).get("commit"),
                     "campaigns": any(r.lower().startswith("campaign/") for r in t["files"])},
            "voice": {"installed": bool(v["files"]), "files": len(v["files"])}}


# ---------------------------------------------------------------- план
def _count(files: list[dict], status: str) -> int:
    return sum(f["status"] == status for f in files)


def _reasons(skipped: list[dict]) -> list[dict]:
    return [{"rel": s["rel"], "reason": s["reason"].replace("ADR 0008: ", "не ставимо, щоб працювала гра в мережі: ")} for s in skipped]


def _text_warnings(res: textpack.BuildResult, campaigns: bool, had_campaigns: bool) -> list[str]:
    """Технічні пропуски збірки → що гравець побачить у грі. Самі рядки — у журналі завдання."""
    out = []
    if any(s.startswith(("FDF 1.31", "globalstrings.fdf")) for s in res.skipped):
        out.append("Меню гри лишиться англійським: не вдалося прочитати файли меню з вашої гри.")
    if any(s.startswith("UI 1.31") for s in res.skipped):
        out.append("Екран кампаній і довідка лишаться англійськими: не вдалося прочитати їх з вашої гри.")
    if any(s.startswith("шрифти") for s in res.skipped):
        out.append("У вашій грі не знайдено шрифту з кирилицею: частина українських літер може не показуватися.")
    total, done = res.stats.get("campaign131_total", 0), len(res.stats.get("campaign131", {}))
    if campaigns and done < total:
        out.append(f"Українською буде {done} із {total} місій кампаній, решта лишиться англійською.")
    if had_campaigns and not campaigns:
        out.append("Українські кампанії вже встановлено раніше, вони залишаться. Щоб прибрати їх, видаліть українізацію.")
    return out


def _plan_text(job: Job, game: Path, campaigns: bool) -> tuple[dict, dict, list[str]]:
    target = textpack.load_target(TARGET)
    root, ref = install_pack.target_root(target, game), target["tested_ref"]
    job.step("Шукаю переклад")
    try:
        with downloads.hooked(job):
            up = textpack.get_upstream(target, campaigns, ref, job.log)
            job.step("Збираю переклад")
            # власна тека збірки: студія в цьому ж процесі перебудовує build/<ціль>, і готовий план не має від цього ламатися
            res = textpack.build(target, up, game=game, out=textpack.cache_root() / "build/launcher")
    finally:
        downloads.drop_partial(ref, campaigns)
    job.step("Порівнюю з файлами гри")
    pl = install_pack.plan_text(root, res.files)
    for s in res.skipped:
        job.log(s)
    info = {"new": _count(pl["files"], "new"), "update": _count(pl["files"], "update"), "same": pl["same"],
            "skipped": _reasons(pl["skipped"]), "commit": res.source["commit"], "campaigns": len(res.stats.get("campaign131", {}))}
    meta = {**res.source, "repo": textpack.REPO, "target": TARGET}
    had = installed(game)["text"]["campaigns"]
    return info, {"root": root, "files": res.files, "meta": meta}, _text_warnings(res, campaigns, had)


def _plan_voice(job: Job, root: Path, game: Path) -> tuple[dict, dict]:
    job.step("Перевіряю озвучку")
    install_all.choose_voices(root)
    sources = voices.build_sources(root)
    if not sources:
        raise LauncherError("Озвучку пропущено: не вибрано жодного голосу або у вибраних голосах немає записів.")
    if any(p.suffix == ".flac" for p in sources.values()) and not shutil.which("ffmpeg"):
        raise LauncherError(NO_FFMPEG)
    job.step("Готую озвучку", total=len(sources), unit="files")
    ready = {}
    for rel, src in sources.items():
        ready[rel] = iv._wav(src, root)
        job.tick()
    pl = iv.plan(game, root, ready)
    return {"files": len(pl["files"]), "same": pl["same"], "skipped": _reasons(pl["skipped"])}, ready


def plan(job: Job, root: Path, game: Path, parts: list[str], campaigns: bool) -> dict:
    out: dict = {"text": None, "voice": None, "warnings": [], "local_files": system.local_files()}
    payload: dict = {"game": game, "text": None, "voice": None, "campaigns": campaigns and "text" in parts}
    if "voice" in parts:                     # швидше за текст: про проблему гравець дізнається до завантаження
        try:
            out["voice"], payload["voice"] = _plan_voice(job, root, game)
        except (LauncherError, iv.InstallError) as ex:
            if "text" not in parts:
                raise
            out["warnings"].append(str(ex))
    if "text" in parts:
        out["text"], payload["text"], warn = _plan_text(job, game, campaigns)
        out["warnings"] += warn
    job.payload = payload
    return out


# ---------------------------------------------------------------- запис
def _apply_voice(job: Job, root: Path, game: Path, ready: dict[str, Path]) -> dict:
    """По одному файлу: install_voices.apply записує маніфест наприкінці виклику, тож збій посеред великого пакета
    лишив би в грі файли, про які відкат не знає. Обірваний файл повертаємо до того, що було."""
    lost = [p for p in ready.values() if not p.is_file()]
    if lost:
        raise LauncherError("Підготовлена озвучка зникла з диска. Підготуйте встановлення ще раз.")
    job.step("Записую озвучку", total=len(ready), unit="files")
    done = {"installed": 0, "unchanged": 0}
    for rel, wav in ready.items():
        t = game / rel
        before = iv.sha(t) if t.is_file() else None
        try:
            r = iv.apply(game, root, sources={rel: wav})
        except (OSError, iv.InstallError):
            if t.is_file() and not t.is_symlink() and iv.sha(t) != before:
                t.unlink()
                if before is not None and rel not in iv._load(game)["files"]:
                    shutil.copy2(game / "Backups/ua-voices/originals" / rel, t)
            raise
        done["installed"] += r["installed"]
        done["unchanged"] += 1 - r["installed"] - len(r["skipped"])
        job.tick()
    return done


def apply(job: Job, root: Path, payload: dict) -> dict:
    game, out = payload["game"], {"text": None, "voice": None, "local_files": False}
    text, voice = payload["text"], payload["voice"]
    if text:
        job.step("Записую переклад у гру")
        r = install_pack.apply_text(text["root"], text["files"], text["meta"])
        out["text"] = {"installed": r["installed"], "unchanged": r["unchanged"]}
    if voice:
        try:
            out["voice"] = _apply_voice(job, root, game, voice)
        except (OSError, iv.InstallError, LauncherError) as ex:
            if text:
                raise LauncherError(f"Переклад встановлено, а озвучку — не повністю. {explain(ex)}") from ex
            raise
    job.step("Вмикаю українські файли в грі")
    out["local_files"] = system.enable_local_files()
    return out


# ---------------------------------------------------------------- відкат
def uninstall(job: Job, game: Path, parts: list[str], skins) -> dict:
    """Скіни → голос → текст (у зворотному порядку встановлення). Чого не ставили — не чіпаємо й Backups/ не створюємо."""
    out: dict = {"text": None, "voice": None, "skins": None}
    if "skins" in parts and skins is not None:
        job.step("Повертаю звичайні скіни")
        out["skins"] = skins.uninstall(game)
        for s in out["skins"]["kept"]:
            job.log(f"{s['rel']}: {s['reason']}")
    for part, load, undo, phase in (("voice", iv._load, iv.uninstall, "Прибираю озвучку"),
                                    ("text", install_pack._load, install_pack.uninstall_text, "Прибираю переклад")):
        if part not in parts:
            continue
        job.step(phase)
        m = load(game)
        if not m["files"] and not m["materialized"]:
            out[part] = {"removed": 0, "kept": 0}
            continue
        r = undo(game)
        for line in r["log"]:
            if line.startswith("SKIP"):
                job.log(line)
        out[part] = {"removed": r["removed"], "kept": len(m["files"]) - r["removed"]}
    return out
