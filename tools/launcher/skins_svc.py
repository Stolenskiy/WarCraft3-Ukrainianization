"""Скіни в Service: перелік, імпорт, вибір і застосування (механіка — tools/skins.py, інтерфейс — у контракті)."""
from __future__ import annotations

import json
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

import gameconf

from . import unfinished
from .errors import LauncherError, explain
from .jobs import Cancelled, Job

NETWORK_WARNING = ("Скіни змінюють вигляд гри лише у вас. Гру в мережі з увімкненими скінами ще не перевірено: "
                   "якщо з'являться збої, вимкніть скіни.")


MB = 1_000_000
IMAGES = (".png", ".jpg", ".jpeg")
log = logging.getLogger("launcher")


class SkinsMixin:
    def _skins(self):
        """tools/skins.py — окремий модуль; без нього решта лаунчера працює."""
        try:
            import skins
            return skins
        except ImportError:
            return None

    def _need_skins(self):
        mod = self._skins()
        if mod is None:
            raise LauncherError("У цій збірці лаунчера немає скінів.")
        return mod

    def clean_skins(self) -> None:
        mod = self._skins()
        if mod:
            mod.clean(self.root)

    def _installed_skins(self, game: Path | None) -> dict:
        mod, got = self._skins(), {}
        if mod and game:
            try:
                got = mod.installed(game)
            except (mod.SkinError, OSError, ValueError):
                log.exception("маніфест скінів")
        return {"installed": list(got.get("packs", [])), "files": got.get("files", 0)}

    @property
    def _enabled_file(self) -> Path:
        return self.root / "data/local/launcher-skins.json"

    def _enabled(self) -> list[str]:
        try:
            got = json.loads(self._enabled_file.read_text(encoding="utf-8"))
            return [i for i in got if isinstance(i, str)] if isinstance(got, list) else []
        except (OSError, ValueError):
            return []

    def _save_enabled(self, ids: list[str]) -> None:
        self._enabled_file.parent.mkdir(parents=True, exist_ok=True)
        self._enabled_file.write_text(json.dumps(ids), encoding="utf-8")

    def skins(self) -> dict:
        mod = self._need_skins()
        d = gameconf.describe(self.root)
        on = self._installed_skins(Path(d["path"]) if d["valid"] else None)["installed"]
        enabled, packs = self._enabled(), {p["id"]: p for p in mod.packs(self.root)}
        order = [i for i in enabled if i in packs] + [i for i in packs if i not in enabled]    # щойно ввімкнений — останній, тобто головніший
        clash = mod.conflicts(self.root, order)
        return {"packs": [{**packs[i], "enabled": i in enabled, "installed": i in on, "conflicts": clash.get(i, [])} for i in order],
                "installed": on, "folder": str(mod.skins_dir(self.root)), "warning": NETWORK_WARNING}

    def skin_preview(self, sid: str) -> Path | None:
        """Картинка пакета для GET /skins/<id>/preview. Пакети роблять незнайомці: id — лише з переліку, ім'я — лише картинка
        в самій теці пакета. Перелік обходить усі файли пакетів, тож кілька картинок підряд беруть його з пам'яті."""
        mod = self._need_skins()
        packs = self.memo.get(("packs",), 10, lambda: mod.packs(self.root))
        name = next((p.get("preview") for p in packs if p["id"] == sid), None)
        if not isinstance(name, str) or Path(name).name != name or Path(name).suffix.lower() not in IMAGES:
            return None
        p = mod.skins_dir(self.root) / sid / name
        return None if p.is_symlink() or p.parent.is_symlink() else p

    def _skin_edit(self, change: Callable[[], Any]) -> dict:
        with self.jobs.exclusive():
            try:
                change()
            except (self._need_skins().SkinError, OSError) as ex:
                raise LauncherError(explain(ex)) from ex
            finally:
                self.memo.clear()
        return self.skins()

    def import_skin(self, data: dict) -> dict:
        mod, kind = self._need_skins(), data.get("pick")
        if kind in ("zip", "folder"):
            path = self._pick(getattr(self.dialogs, kind), "Виберіть архів зі скінами" if kind == "zip" else "Виберіть теку зі скінами")
        else:
            path = data.get("path")
            if not isinstance(path, str) or not path.strip():
                raise LauncherError("Виберіть архів або теку зі скінами.")
        if not path:
            return {"job": None}
        src = Path(path.strip()).expanduser()

        def work(job: Job) -> dict:
            job.step("Перевіряю пакунок")

            def progress(done: int, total: int) -> None:
                if not job.total:
                    job.step("Копіюю пакунок", total=max(1, round(total / MB)), unit="MB")
                job.check()
                job.done = done // MB
            try:
                sid = mod.import_pack(self.root, src, progress)["id"]
                try:
                    job.check()
                except Cancelled:                       # скасували, коли пакунок уже став на місце
                    mod.remove_pack(self.root, sid)
                    raise
            finally:
                self.memo.clear()
            return {"id": sid}
        return {"job": self.jobs.start("import", work, writes=False).public()}

    def remove_skin(self, data: dict) -> dict:
        mod, sid = self._need_skins(), str(data["id"])
        d = gameconf.describe(self.root)
        if d["valid"] and sid in self._installed_skins(Path(d["path"]))["installed"]:
            raise LauncherError("Цей набір скінів зараз у грі. Спочатку вимкніть його і натисніть «Застосувати».")

        def change() -> None:
            mod.remove_pack(self.root, sid)
            self._save_enabled([i for i in self._enabled() if i != sid])
        return self._skin_edit(change)

    def apply_skins(self, data: dict) -> dict:
        mod, ids = self._need_skins(), data.get("enabled")
        known = {p["id"] for p in mod.packs(self.root)}
        if not isinstance(ids, list) or len(set(map(str, ids))) != len(ids) or any(i not in known for i in ids):
            raise LauncherError("Перелік скінів застарів. Оновіть сторінку і виберіть ще раз.")
        if ids and data.get("ack_network") is not True:
            raise LauncherError("Підтвердьте, що прочитали попередження про гру в мережі.")
        game = self._idle_game()

        def work(job: Job) -> dict:
            job.step("Застосовую скіни" if ids else "Повертаю звичайні скіни", unit="files")

            def progress(done: int, total: int | None = None, *_) -> None:
                job.done, job.total = done, total
            unfinished.begin(self.root, game, ["skins"])
            try:
                out = mod.apply(self.root, game, ids, on_progress=progress)
            except Exception:
                if not mod.interrupted(game):               # збій відкочено повністю: гра така, як до запуску
                    unfinished.end(self.root, game, ["skins"])
                raise
            unfinished.end(self.root, game, ["skins"])
            self._save_enabled(ids)
            for s in out["skipped"]:
                job.log(f"{s['rel']}: {s['reason']}")
            return out
        return self.jobs.start("skins", work, writes=True).public()
