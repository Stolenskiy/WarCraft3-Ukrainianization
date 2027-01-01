"""Вікно лаунчера через pywebview (є лише в зібраній програмі). Немає бібліотеки чи рушія — app.py відкриє браузер."""
from __future__ import annotations

import logging
import sys
import threading
import webbrowser
from types import SimpleNamespace

from .dialogs import TITLE
from .service import Service

log = logging.getLogger("launcher")
WEBVIEW2 = r"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"


def _has_webview2() -> bool:
    """Чи встановлено Edge WebView2 (перевірка з документації Microsoft). Без нього pywebview мовчки бере MSHTML
    (Internet Explorer), у якому сторінка не працює."""
    try:
        import winreg
    except ImportError:
        return False
    for hive, base in ((winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\WOW6432Node\\"), (winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\"),
                       (winreg.HKEY_CURRENT_USER, "Software\\")):
        try:
            with winreg.OpenKey(hive, base + WEBVIEW2) as k:
                if winreg.QueryValueEx(k, "pv")[0] not in ("", "0.0.0.0"):
                    return True
        except OSError:
            continue
    return False


def load():
    """Модуль webview, якщо вікно справді можна показати, інакше None."""
    try:
        import webview
    except Exception:      # noqa: BLE001 — неповна збірка чи бракує системних бібліотек: це не причина падати
        return None
    return None if sys.platform.startswith("win") and not _has_webview2() else webview


def _open_link(url: str, *_) -> bool:
    return url.lower().startswith(("https://", "http://")) and webbrowser.open(url)


class Window:
    """Вікно + діалоги (методи як у dialogs.SystemDialogs)."""

    def __init__(self, webview, url: str, svc: Service) -> None:
        self._webview, self._svc = webview, svc
        self._closing, self._asking, self.shown = False, False, False
        self._w = webview.create_window(TITLE, url, width=1120, height=780, min_size=(860, 600))
        self._w.events.closing += self._on_closing
        self._w.events.shown += self._on_shown

    def run(self) -> None:
        """Блокує головний потік до закриття вікна."""
        self._webview.start()

    def _on_shown(self) -> None:
        """Посилання target="_blank" pywebview відкриває в браузері, але з будь-якою схемою (file:, steam:…): лишаємо тільки сайти."""
        for name, mod in list(sys.modules.items()):
            if name.startswith("webview.platforms.") and hasattr(mod, "webbrowser"):
                mod.webbrowser = SimpleNamespace(open=_open_link)
        self.shown = True

    def _on_closing(self) -> bool | None:
        """False не дає закрити. Питаємо з іншого потоку: обробник тримає потік вікна, і діалог із нього завис би."""
        question = None if self._closing else self._svc.busy()
        if question is None:
            return None
        if not self._asking:
            self._asking = True
            threading.Thread(target=self._ask, args=(question,), daemon=True).start()
        return False

    def _ask(self, question: str) -> None:
        try:
            if self._w.create_confirmation_dialog(TITLE, question):
                self.close()
        finally:
            self._asking = False

    def close(self) -> None:
        self._closing = True
        self._w.destroy()

    def show(self) -> None:
        self._w.restore()
        self._w.show()

    def _pick(self, kind: str, types: tuple[str, ...]) -> str | None:
        got = self._w.create_file_dialog(getattr(self._webview.FileDialog, kind), file_types=types)
        return (got if isinstance(got, str) else got[0]) if got else None

    def folder(self, prompt: str) -> str | None:
        return self._pick("FOLDER", ())

    def zip(self, prompt: str) -> str | None:
        return self._pick("OPEN", ("ZIP (*.zip)",))
