"""Фонові завдання: одне за раз. Робоча функція отримує Job і повідомляє про хід (step/tick/log), а скасування
помічає через check(). Завдання, що пише в гру (`writes`), не скасовується."""
from __future__ import annotations

import logging
import secrets
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

from .errors import LauncherError, explain

log = logging.getLogger("launcher")
KEEP, LOG_LINES = 10, 200


class Cancelled(BaseException):
    """BaseException: `except Exception` в інструментах (офлайн-кеш, пропуск карти) не має з'їдати скасування."""


class Job:
    def __init__(self, kind: str, writes: bool) -> None:
        self.id, self.kind, self.writes = secrets.token_hex(4), kind, writes
        self.state, self.phase = "running", "Починаю"
        self.done: int | None = None
        self.total: int | None = None
        self.unit: str | None = None
        self.lines: list[str] = []
        self.result: dict | None = None
        self.error: str | None = None
        self.payload: Any = None                    # підготовлений план: для apply, назовні не віддається
        self.on_cancel: Callable[[], None] | None = None   # розбудити робочий потік (убити дочірній процес)
        self._cancel = threading.Event()
        self.thread: threading.Thread | None = None

    def step(self, phase: str, total: int | None = None, unit: str | None = None) -> None:
        """Новий етап. Без unit лічильник не показується."""
        self.check()
        self.phase, self.done, self.total, self.unit = phase, 0 if unit else None, total, unit

    def tick(self, n: int = 1) -> None:
        self.check()
        self.done = (self.done or 0) + n

    def log(self, line: object) -> None:
        self.lines = [*self.lines[1 - LOG_LINES:], str(line)]     # новий список: читачі бачать цілий стан

    def check(self) -> None:
        if self._cancel.is_set():
            raise Cancelled

    def cancel(self) -> None:
        self._cancel.set()
        if self.on_cancel:
            self.on_cancel()

    def public(self) -> dict:
        return {"id": self.id, "kind": self.kind, "state": self.state, "phase": self.phase, "done": self.done,
                "total": self.total, "unit": self.unit, "log": self.lines, "result": self.result, "error": self.error}


class Jobs:
    def __init__(self, on_finish: Callable[[], None] = lambda: None) -> None:
        self._lock = threading.Lock()
        self._jobs: dict[str, Job] = {}
        self._held = False
        self._on_finish = on_finish

    @property
    def last(self) -> Job | None:
        return next(reversed(list(self._jobs.values())), None)

    @property
    def running(self) -> Job | None:
        j = self.last
        return j if j and j.state == "running" else None

    @property
    def held(self) -> bool:
        """Триває exclusive(): видалення великого пакета скінів може йти довго."""
        return self._held

    def get(self, jid: object) -> Job:
        j = self._jobs.get(jid) if isinstance(jid, str) else None
        if j is None:
            raise LauncherError("Це завдання вже не існує. Почніть спочатку.", 404)
        return j

    def _ensure_free(self) -> None:
        j = self.running
        if j:
            raise LauncherError("Зачекайте: ще триває попередня дія.", 409, job=j.public())
        if self._held:
            raise LauncherError("Зачекайте: ще триває попередня дія.", 409)

    def start(self, kind: str, work: Callable[[Job], dict], *, writes: bool) -> Job:
        job = Job(kind, writes)
        with self._lock:
            self._ensure_free()
            for old in self._jobs.values():
                if kind == "plan" and old.state == "ready":      # новий план перезбирає ту саму теку — старий застосувати вже не можна
                    old.state, old.payload, old.phase = "cancelled", None, "Скасовано"
            self._jobs[job.id] = job
            for oldest in list(self._jobs)[:-KEEP]:
                del self._jobs[oldest]
        job.thread = threading.Thread(target=self._run, args=(job, work), name=f"launcher-{kind}", daemon=True)
        job.thread.start()
        return job

    @contextmanager
    def exclusive(self) -> Iterator[None]:
        """Коротка синхронна дія, яка не сумісна із завданням (зміна теки гри, видалення скінів)."""
        with self._lock:
            self._ensure_free()
            self._held = True
        try:
            yield
        finally:
            self._held = False

    def _run(self, job: Job, work: Callable[[Job], dict]) -> None:
        state = "ready" if job.kind == "plan" else "done"
        try:
            result = work(job)
            job.check()                            # скасували в останню мить — план уже не потрібен
            job.result = result
        except Cancelled:
            state, job.phase = "cancelled", "Скасовано"
        except BaseException as ex:      # noqa: BLE001 — і SystemExit: сторінка чекає на кінцевий стан, завдання не має зависнути
            log.exception("завдання %s", job.kind)
            state, job.error, job.phase = "error", explain(ex), "Не вдалося"
        else:
            job.phase = "Готово"
            job.done = job.total = job.unit = None
        try:
            self._on_finish()
        finally:
            job.state = state       # останнім: хто бачить кінцевий стан, бачить і результат

    def cancel(self, jid: object) -> Job:
        job = self.get(jid)
        if job.state == "running":
            if job.writes:
                raise LauncherError("Зараз змінюються файли гри, зупиняти не можна. Зачекайте, це недовго.")
            job.phase = "Скасовую"
            job.cancel()
        elif job.state == "ready":
            job.state, job.payload, job.phase = "cancelled", None, "Скасовано"
        return job

    def shutdown(self) -> None:
        """Вихід: підготовку скасовуємо, запис у гру дочікуємо до кінця."""
        job = self.running
        if not job or not job.thread:
            return
        if not job.writes:
            job.cancel()
        job.thread.join(None if job.writes else 5)
