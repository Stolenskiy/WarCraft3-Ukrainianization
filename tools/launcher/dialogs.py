"""Системні вікна без pywebview: вибір теки чи файлу й повідомлення (macOS — osascript, Windows — PowerShell,
Linux — zenity). Вікно лаунчера має власні діалоги (window.py) з тими самими методами."""
from __future__ import annotations

import base64
import shutil
import subprocess
import sys

from .errors import LauncherError

TITLE = "Warcraft III українською"
MANUAL = "Не вдалося відкрити вікно вибору. Вставте шлях до теки в поле вручну."


def _run(*cmd: str) -> tuple[int, str]:
    try:
        r = subprocess.run(cmd, capture_output=True)
        return r.returncode, r.stdout.decode("utf-8", "replace").strip()
    except OSError as ex:
        raise LauncherError(MANUAL) from ex


def _applescript(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _powershell(script: str) -> tuple[int, str]:
    full = ("$ProgressPreference='SilentlyContinue'; [Console]::OutputEncoding=[Text.Encoding]::UTF8; "
            "Add-Type -AssemblyName System.Windows.Forms; $o=New-Object Windows.Forms.Form -Property @{TopMost=$true}; " + script)
    return _run("powershell", "-NoProfile", "-STA", "-EncodedCommand", base64.b64encode(full.encode("utf-16-le")).decode())


class SystemDialogs:
    """Скасований вибір → None; вікно недоступне → LauncherError з порадою."""

    def folder(self, prompt: str) -> str | None:
        return self._pick(f"choose folder with prompt {_applescript(prompt)}",
                          f"$d=New-Object Windows.Forms.FolderBrowserDialog -Property @{{Description='{prompt}'}}; "
                          "if($d.ShowDialog($o) -eq 'OK'){$d.SelectedPath}",
                          ["--directory", f"--title={prompt}"])

    def zip(self, prompt: str) -> str | None:
        return self._pick(f'choose file with prompt {_applescript(prompt)} of type {{"zip"}}',
                          f"$d=New-Object Windows.Forms.OpenFileDialog -Property @{{Title='{prompt}';Filter='ZIP|*.zip'}}; "
                          "if($d.ShowDialog($o) -eq 'OK'){$d.FileName}",
                          ["--file-filter=*.zip", f"--title={prompt}"])

    def _pick(self, apple: str, power: str, zenity: list[str]) -> str | None:
        if sys.platform == "darwin":
            code, out = _run("osascript", "-e", "tell current application to activate", "-e", f"POSIX path of ({apple})")
        elif sys.platform.startswith("win"):
            code, out = _powershell(power)
            if code:
                raise LauncherError(MANUAL)
        else:
            if not shutil.which("zenity"):
                raise LauncherError(MANUAL)
            code, out = _run("zenity", "--file-selection", *zenity)
        return out if code == 0 and out else None


def alert(text: str) -> None:
    """Повідомлення, коли сторінки ще (чи вже) немає: у зібраній програмі консолі гравець не бачить."""
    print(text, file=sys.stderr)
    try:
        if sys.platform == "darwin":
            _run("osascript", "-e", f'display dialog {_applescript(text)} with title {_applescript(TITLE)} buttons {{"OK"}} default button 1')
        elif sys.platform.startswith("win"):
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, text, TITLE, 0x40)
    except (LauncherError, OSError, AttributeError):
        pass
