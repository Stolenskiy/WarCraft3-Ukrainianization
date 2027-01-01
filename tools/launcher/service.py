"""Стан і дії лаунчера (контракт — docs/plans/launcher.md). HTTP — у server.py/api.py, самі роботи — у install.py."""
from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import gameconf
import install_all
import install_pack
import install_voices
import opener
import textpack

import voices

from . import game as gm
from . import install, studio_ctl, system, unfinished
from .dialogs import SystemDialogs
from .errors import LauncherError
from .jobs import Job, Jobs
from .skins_svc import SkinsMixin

FLAVORS = {"reforged": "Це Warcraft III: Reforged. Лаунчер працює лише з Warcraft III Classic 1.31. Виберіть іншу теку гри.",
           "legacy": "Це старіша версія Warcraft III (до 1.31). Лаунчер працює лише з версією Classic 1.31.",
           "unknown": "Не вдалося визначити версію гри в цій теці. Виберіть теку, де встановлено Warcraft III Classic 1.31."}
NO_GAME = "Гру не знайдено. Виберіть теку, де встановлено Warcraft III Classic 1.31."


class Memo:
    """Дорогі факти для частого /api/state (процеси, обхід тек) зі строком придатності."""

    def __init__(self) -> None:
        self._d: dict[tuple, tuple[float, Any]] = {}

    def get(self, key: tuple, ttl: float, fn: Callable[[], Any]) -> Any:
        hit = self._d.get(key)
        if hit and time.monotonic() - hit[0] < ttl:
            return hit[1]
        value = fn()
        self._d[key] = (time.monotonic(), value)
        return value

    def clear(self) -> None:
        self._d = {}


def _mb(folder: Path) -> int:
    total = 0
    for d, _, names in os.walk(folder):
        for n in names:
            try:
                total += os.stat(os.path.join(d, n)).st_size
            except OSError:
                pass                                 # завдання саме переносить файли
    return total // 1_000_000


class Service(SkinsMixin):
    def __init__(self, root: Path | None = None, dialogs=None, studio: studio_ctl.Studio | None = None) -> None:
        self.root = Path(root or gameconf._repo_root())
        self.dialogs = dialogs or SystemDialogs()
        self.studio = studio or studio_ctl.Studio()
        self.memo = Memo()
        self.jobs = Jobs(on_finish=self.memo.clear)
        self.quit: Callable[[], None] = lambda: None     # задає app.py
        self.show: Callable[[], None] = lambda: None
        self._dialog = threading.Lock()

    # ---------------------------------------------------------------- стан
    def state(self) -> dict:
        d = gameconf.describe(self.root)
        game = Path(d["path"]) if d["valid"] else None
        key, memo = d["path"], self.memo
        fl = memo.get(("flavor", key), 10, lambda: self._flavor(game)) if game else None
        parts = install.installed(game)
        job = self.jobs.last
        return {
            "version": os.environ.get("WC3UA_VERSION") or "dev", "platform": system.platform(),
            "game": {"path": d["path"], "source": d["source"], "valid": d["valid"], "flavor": fl, "supported": fl == install.TARGET,
                     "writable": bool(game) and memo.get(("writable", key), 5, lambda: gm.writable(game)),
                     "running": bool(game) and memo.get(("running", key), 3, lambda: gm.running(game)),
                     "candidates": gameconf.detect(), "env_overrides": d["env_overrides"]},
            "local_files": memo.get(("local_files",), 10, system.local_files),
            "parts": {**parts, "skins": self._installed_skins(game)},
            "unfinished": [] if job and job.state == "running" else unfinished.get(self.root, game),
            "studio": {"running": self.studio.url is not None, "url": self.studio.url,
                       "originals": memo.get(("originals",), 15, lambda: studio_ctl.originals_count(self.root))},
            "cache_mb": memo.get(("cache",), 30, lambda: _mb(textpack.cache_root())),
            "job": job.public() if job else None}

    @staticmethod
    def _flavor(game: Path) -> str:
        try:
            return gm.flavor(game)
        except OSError:
            return "unknown"

    # ---------------------------------------------------------------- перевірки перед дією
    def _game(self) -> Path:
        d = gameconf.describe(self.root)
        if not d["valid"]:
            raise LauncherError(NO_GAME)
        return Path(d["path"])

    def _supported(self) -> Path:
        game = self._game()
        fl = self._flavor(game)
        if fl != install.TARGET:
            raise LauncherError(FLAVORS[fl])
        return game

    def _installable(self) -> Path:
        game = self._supported()
        if not gm.writable(game):
            raise LauncherError("Windows не дозволяє змінювати теку гри. Натисніть «Запустити від імені адміністратора» і повторіть."
                                if system.is_windows() else
                                f"Немає прав на запис у теку гри ({game}). Змініть права на теку або перенесіть гру у свою домашню теку.")
        return game

    def _idle_game(self) -> Path:
        """Для дій, що змінюють файли гри."""
        game = self._installable()
        if gm.running(game):
            raise LauncherError("Гра зараз запущена. Повністю закрийте Warcraft III і спробуйте ще раз.")
        return game

    @staticmethod
    def _parts(value: object, allowed: tuple[str, ...]) -> list[str]:
        if not isinstance(value, list) or not value or any(p not in allowed for p in value):
            raise LauncherError("Виберіть, що саме встановити або прибрати.")
        return value

    # ---------------------------------------------------------------- тека гри
    def _pick(self, show: Callable[[str], str | None], prompt: str) -> str | None:
        if not self._dialog.acquire(blocking=False):
            raise LauncherError("Вікно вибору вже відкрите. Подивіться за вікном лаунчера.", 409)
        try:
            return show(prompt)
        finally:
            self._dialog.release()

    def set_game_root(self, data: dict) -> dict:
        if gameconf.describe(self.root)["env_overrides"]:
            raise LauncherError(f"Теку гри задано змінною середовища {gameconf.ENV}. Приберіть її, щоб вибрати теку тут.")
        if data.get("autodetect"):
            found = gameconf.detect()
            if not found:
                raise LauncherError("Не вдалося знайти гру автоматично. Виберіть теку гри самі.")
            path: str | None = next((p for p in found if self._flavor(Path(p)) == install.TARGET), found[0])
        elif data.get("pick"):
            path = self._pick(self.dialogs.folder, "Виберіть теку Warcraft III")
        else:
            path = data.get("path")
            if not isinstance(path, str) or not path.strip():
                raise LauncherError("Вкажіть теку гри.")
        if path:
            with self.jobs.exclusive():
                try:
                    gameconf.set_game_root(gm.normalize(path), self.root)
                except ValueError as ex:
                    raise LauncherError("У цій теці немає Warcraft III. Виберіть теку, в якій лежить гра (у ній є тека Data).") from ex
                install_voices.GAME = gameconf.get_game_root(self.root)     # студія в цьому ж процесі
                self.memo.clear()
        return self.state()

    # ---------------------------------------------------------------- встановлення
    def plan(self, data: dict) -> dict:
        parts = self._parts(data.get("parts"), install.PARTS)
        game, campaigns = self._installable(), bool(data.get("campaigns"))
        return self.jobs.start("plan", lambda j: install.plan(j, self.root, game, parts, campaigns), writes=False).public()

    def apply(self, data: dict) -> dict:
        ready = self.jobs.get(data.get("id"))
        payload = ready.payload
        if ready.kind != "plan" or ready.state != "ready" or not payload:
            raise LauncherError("Спочатку підготуйте встановлення.")
        game = self._idle_game()
        if game != payload["game"]:
            raise LauncherError("Теку гри змінено після підготовки. Підготуйте встановлення ще раз.")

        parts = [p for p in install.PARTS if payload[p]] + (["campaigns"] if payload["campaigns"] else [])

        def work(job: Job) -> dict:
            before = unfinished.get(self.root, game)
            unfinished.begin(self.root, game, parts)
            try:
                out = install.apply(job, self.root, payload, lambda p: unfinished.end(self.root, game, p))
            except install_pack.PackError:            # текст відкочено повністю, до озвучки не дійшло: гра така, як до запуску
                unfinished.end(self.root, game, [p for p in parts if p not in before])
                raise
            unfinished.end(self.root, game, parts)
            ready.state, ready.payload = "done", None      # після збою той самий план можна застосувати ще раз
            return out
        return self.jobs.start("apply", work, writes=True).public()

    def uninstall(self, data: dict) -> dict:
        parts = self._parts(data.get("parts"), (*install.PARTS, "skins"))
        game = self._idle_game()

        def work(job: Job) -> dict:
            unfinished.begin(self.root, game, parts)
            out = install.uninstall(job, game, parts, self._skins())
            unfinished.end(self.root, game, [*parts, "campaigns"] if "text" in parts else parts)
            if "skins" in parts:
                self._save_enabled([])
            return out
        return self.jobs.start("uninstall", work, writes=True).public()

    def local_files(self) -> dict:
        if not system.enable_local_files():
            raise LauncherError("Не вдалося ввімкнути «Allow Local Files»." + (
                " На Linux увімкніть цей параметр у Wine: розділ реєстру HKCU\\Software\\Blizzard Entertainment\\Warcraft III."
                if system.platform() == "linux" else " Спробуйте ще раз або перезапустіть комп'ютер."))
        self.memo.clear()
        return self.state()

    # ---------------------------------------------------------------- голоси
    def voices(self) -> dict:
        install_all.choose_voices(self.root)
        keys = ("id", "name", "local", "license", "files", "coverage")
        infos = [voices.author_info(self.root, a) for a in (voices.LOCAL, *voices.authors(self.root))]
        return {"authors": [{k: i[k] for k in keys} for i in infos],
                "choice": {"default": voices.load_choice(self.root)["default"]}}

    def choose_voices(self, data: dict) -> dict:
        with self.jobs.exclusive():
            try:
                voices.save_choice(self.root, {"default": data["default"]})
            except voices.VoiceError as ex:
                raise LauncherError(f"Не вдалося зберегти вибір голосів: {ex}") from ex
        return self.voices()

    # ---------------------------------------------------------------- студія, гра, теки
    def start_studio(self) -> dict:
        self.studio.start()
        return self.state()

    def stop_studio(self) -> dict:
        self.studio.stop()
        return self.state()

    def originals(self) -> dict:
        game = self._supported()
        return self.jobs.start("originals", lambda j: studio_ctl.originals(j, self.root, game, self.studio), writes=False).public()

    def play(self) -> dict:
        game = self._game()
        if gm.running(game):
            raise LauncherError("Гра вже запущена.")
        exe = gm.executable(game)
        if exe is None:
            raise LauncherError("У теці гри немає файлу запуску Warcraft III. Запустіть гру так, як робите це зазвичай.")
        with self.jobs.exclusive():
            system.launch(exe)
        self.memo.clear()
        return self.state()

    def open(self, what: object) -> dict:
        if what == "skins":
            p = self._need_skins().skins_dir(self.root)
            p.mkdir(parents=True, exist_ok=True)
        elif what == "data":
            p = self.root
        elif what in ("game", "backups"):
            p = self._game() / ("Backups" if what == "backups" else "")
        else:
            raise LauncherError("Невідома тека.")
        if not p.is_dir():
            raise LauncherError("Резервних копій ще немає: вони з'являться після встановлення.")
        if not opener.open_dir(p):
            raise LauncherError(f"Не вдалося відкрити теку. Вона тут: {p}")
        return {"ok": True}

    def elevate(self) -> dict:
        with self.jobs.exclusive():
            system.elevate()
        threading.Timer(0.5, self.quit).start()     # спершу віддати відповідь; нова копія чекає на замок
        return {"ok": True}

    def busy(self) -> str | None:
        """Чому не варто закривати просто зараз (питання гравцеві) або None."""
        job = self.jobs.running
        if job and job.writes:
            return "Зараз змінюються файли гри. Якщо закрити вікно, лаунчер спершу завершить запис у фоні. Закрити?"
        if self.jobs.held or (job and job.kind == "import"):
            return "Ще копіюються або видаляються файли скінів. Якщо закрити зараз, цю дію доведеться почати спочатку. Закрити?"
        if self.studio.url:
            return "Студія запису ще працює. Якщо закрити лаунчер, вона теж закриється. Закрити?"
        return None

    def close(self) -> None:
        self.jobs.shutdown()
        self.studio.stop()
