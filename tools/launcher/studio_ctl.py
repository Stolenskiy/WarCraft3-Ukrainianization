"""Студія запису в цьому ж процесі на своєму порту, та «оригінали» — репліки з гри гравця для прослуховування."""
from __future__ import annotations

import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

from . import system
from .errors import LauncherError
from .jobs import Job

PORT = 8765            # той самий порт щоразу: браузер пам'ятає дозвіл на мікрофон для адреси з портом
BUILD_REFS = Path(__file__).resolve().parent.parent / "build_refs.py"


def _free(port: int) -> bool:
    """Чи ніхто не слухає: у Windows другий сервер на зайнятому порту відкривається без помилки."""
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) != 0


class Studio:
    def __init__(self, port: int = PORT) -> None:
        self._lock = threading.RLock()
        self._port = port
        self._httpd = None
        self.used = 0.0                 # час останнього запиту до студії (monotonic)

    @property
    def url(self) -> str | None:
        h = self._httpd
        return f"http://127.0.0.1:{h.server_address[1]}/" if h else None

    def start(self, open_browser: bool = True) -> None:
        with self._lock:
            if self._httpd is None:
                self._start(self._port if _free(self._port) else 0)
            if open_browser:
                webbrowser.open(self.url)

    def _start(self, port: int) -> None:
        from studio import server  # важкий імпорт: лише коли студія справді потрібна
        try:
            httpd = server.serve(port, open_browser=False)
        except OSError:
            httpd = server.serve(0, open_browser=False)
        real = httpd.process_request

        def touch(request, addr) -> None:
            self.used = time.monotonic()
            real(request, addr)
        httpd.process_request = touch
        self.used = time.monotonic()
        threading.Thread(target=httpd.serve_forever, name="studio", daemon=True).start()
        self._httpd = httpd

    def stop(self) -> None:
        with self._lock:
            h, self._httpd = self._httpd, None
            if h:
                h.shutdown()
                h.server_close()

    def reload(self) -> None:
        """Студія читає перелік реплік на старті: після нових оригіналів перезапускаємо на тому ж порту, сторінка лишається."""
        with self._lock:
            if self._httpd:
                port = self._httpd.server_address[1]
                self.stop()
                self._start(port)


def originals_count(root: Path) -> int:
    return sum(1 for _ in (root / "reference-en/units").rglob("*.wav"))


def _kill_tree(p: subprocess.Popen) -> None:
    """build_refs запускає casc_read окремим процесом: зупиняємо обидва."""
    if p.poll() is not None:
        return
    if system.is_windows():
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True)
    else:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            p.kill()


def originals(job: Job, root: Path, game: Path, studio: Studio) -> dict:
    job.step("Читаю голоси з вашої гри", unit="files")
    env = {**os.environ, "WC3UA_ROOT": str(root), "WC3_GAME_ROOT": str(game), "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    p = subprocess.Popen([sys.executable, "-I", "-X", "utf8", str(BUILD_REFS)], env=env, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                         start_new_session=not system.is_windows())
    job.on_cancel = lambda: _kill_tree(p)
    try:
        job.check()                               # скасували до того, як з'явився on_cancel
        for line in p.stdout:
            if line.startswith("ok "):            # casc_read: «ok <шлях> <розмір>» на кожен файл
                job.tick()
            elif line.strip():
                job.log(line.rstrip())
        code = p.wait()
        job.check()
    finally:
        _kill_tree(p)
        p.stdout.close()
        p.wait()
        job.on_cancel = None
        shutil.rmtree(root / "reference-en-raw", ignore_errors=True)     # потрібне вже розкладено
    n = originals_count(root)
    if code or not n:
        raise LauncherError("Не вдалося прочитати голоси з гри. Перевірте, чи вибрано теку з цілою грою (у ній є тека Data).")
    studio.reload()
    return {"files": n}
