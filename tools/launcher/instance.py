"""Один запущений лаунчер на теку даних: замок ОС на data/local/launcher.lock (знімається й після аварії) і адреса
запущеного в launcher.url. Другий запуск просить перший показати вікно (POST /api/show) і завершується."""
from __future__ import annotations

import json
import sys
import time
import urllib.request
from pathlib import Path


def local_open(req: urllib.request.Request | str, timeout: float):
    """Запит до цього ж комп'ютера повз системний проксі."""
    return urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=timeout)


class Instance:
    def __init__(self, root: Path) -> None:
        self.dir = root / "data/local"
        self._file = None

    def _try_lock(self) -> bool:
        self.dir.mkdir(parents=True, exist_ok=True)
        f = open(self.dir / "launcher.lock", "a+b")      # noqa: SIM115 — відкритий, доки живе процес
        try:
            if sys.platform.startswith("win"):
                import msvcrt
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            f.close()
            return False
        self._file = f
        return True

    def acquire(self, wait: float = 0) -> bool:
        """wait — після перезапуску з правами адміністратора попередня копія ще закривається."""
        end = time.monotonic() + wait
        while not self._try_lock():
            if time.monotonic() >= end:
                return False
            time.sleep(0.2)
        return True

    def publish(self, url: str) -> None:
        (self.dir / "launcher.url").write_text(json.dumps({"url": url}), encoding="utf-8")

    def show_running(self) -> str | None:
        """Показати вже запущений лаунчер. Повертає його адресу або None, якщо він не відповідає."""
        for _ in range(10):                # замок узято раніше, ніж сервер відповідає
            try:
                url = json.loads((self.dir / "launcher.url").read_text(encoding="utf-8"))["url"]
                req = urllib.request.Request(url + "api/show", data=b"{}", headers={"X-Launcher": "1"}, method="POST")
                with local_open(req, 3) as r:
                    if r.status == 200:
                        return url
            except (OSError, ValueError, KeyError):
                pass
            time.sleep(0.3)
        return None

    def release(self) -> None:
        if self._file:
            (self.dir / "launcher.url").unlink(missing_ok=True)
            self._file.close()
            self._file = None
