"""Маршрути API: адреса → дія Service. Новий маршрут — рядок із @route; відповідь — dict (JSON).
Контракт із формами State, Job і Skins — docs/plans/launcher.md. Помилки кидаємо як LauncherError: їх перетворює server.py."""
from __future__ import annotations

from collections.abc import Callable

from .service import Service

Handler = Callable[[Service, dict], dict]             # dict — параметри запиту (GET) або тіло JSON (POST)
ROUTES: dict[tuple[str, str], Handler] = {}


def route(method: str, path: str) -> Callable[[Handler], Handler]:
    def deco(fn: Handler) -> Handler:
        ROUTES[method, path] = fn
        return fn
    return deco


@route("GET", "/api/state")
def state(s: Service, d: dict) -> dict:
    return s.state()


@route("GET", "/api/job")
def job(s: Service, d: dict) -> dict:
    return s.jobs.get(d.get("id")).public()


@route("POST", "/api/job/cancel")
def job_cancel(s: Service, d: dict) -> dict:
    return s.jobs.cancel(d.get("id")).public()


@route("POST", "/api/game-root")
def game_root(s: Service, d: dict) -> dict:
    return s.set_game_root(d)


@route("POST", "/api/plan")
def plan(s: Service, d: dict) -> dict:
    return s.plan(d)


@route("POST", "/api/apply")
def apply(s: Service, d: dict) -> dict:
    return s.apply(d)


@route("POST", "/api/uninstall")
def uninstall(s: Service, d: dict) -> dict:
    return s.uninstall(d)


@route("POST", "/api/local-files")
def local_files(s: Service, d: dict) -> dict:
    return s.local_files()


@route("GET", "/api/voices")
def voices(s: Service, d: dict) -> dict:
    return s.voices()


@route("POST", "/api/voices/choice")
def voices_choice(s: Service, d: dict) -> dict:
    return s.choose_voices(d)


@route("GET", "/api/skins")
def skins(s: Service, d: dict) -> dict:
    return s.skins()


@route("POST", "/api/skins/import")
def skins_import(s: Service, d: dict) -> dict:
    return s.import_skin(d)


@route("POST", "/api/skins/remove")
def skins_remove(s: Service, d: dict) -> dict:
    return s.remove_skin(d)


@route("POST", "/api/skins/apply")
def skins_apply(s: Service, d: dict) -> dict:
    return s.apply_skins(d)


@route("POST", "/api/studio/start")
def studio_start(s: Service, d: dict) -> dict:
    return s.start_studio()


@route("POST", "/api/studio/stop")
def studio_stop(s: Service, d: dict) -> dict:
    return s.stop_studio()


@route("POST", "/api/studio/originals")
def studio_originals(s: Service, d: dict) -> dict:
    return s.originals()


@route("POST", "/api/play")
def play(s: Service, d: dict) -> dict:
    return s.play()


@route("POST", "/api/open")
def open_folder(s: Service, d: dict) -> dict:
    return s.open(d.get("what"))


@route("POST", "/api/elevate")
def elevate(s: Service, d: dict) -> dict:
    return s.elevate()


@route("POST", "/api/show")
def show(s: Service, d: dict) -> dict:
    """Поза контрактом UI: друга копія лаунчера просить показати вже запущену (instance.py)."""
    s.show()
    return {"ok": True}
