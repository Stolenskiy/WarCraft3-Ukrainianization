"""Дії, що залежать від ОС: «Allow Local Files», запуск гри, права адміністратора, сертифікати, тихі дочірні процеси."""
from __future__ import annotations

import mimetypes
import os
import ssl
import subprocess
import sys
from pathlib import Path

import doctor
import install_all

from .errors import LauncherError

APP_SCRIPT = Path(__file__).resolve().parent / "app.py"
AFTER_ELEVATE = "--after-elevate"


def is_windows() -> bool:
    return sys.platform.startswith("win")


def platform() -> str:
    return "windows" if is_windows() else "macos" if sys.platform == "darwin" else "linux"


def frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def web_types() -> None:
    """Типи файлів сторінки — наші, а не з реєстру Windows: там для .js буває text/plain, і скрипти не запускаються."""
    for ext, kind in ((".js", "text/javascript"), (".css", "text/css"), (".svg", "image/svg+xml")):
        mimetypes.add_type(kind, ext)


def prepare() -> None:
    """Один раз на старті. Без цього на чужому комп'ютері: сторінка без скриптів (у реєстрі Windows для .js буває
    text/plain), «CERTIFICATE_VERIFY_FAILED» (вбудований Python шукає сертифікати там, де його збирали) і чорні
    вікна консолі на кожен виклик ffmpeg."""
    for out in (sys.stdout, sys.stderr):                   # у віконній програмі їх немає; консоль Windows — не завжди UTF-8
        if hasattr(out, "reconfigure"):
            out.reconfigure(encoding="utf-8", errors="replace")
    web_types()
    if not ssl.get_default_verify_paths().cafile:
        ca = Path("/etc/ssl/cert.pem")
        try:
            import certifi
            ca = Path(certifi.where())
        except ImportError:
            pass
        if ca.is_file():
            os.environ["SSL_CERT_FILE"] = str(ca)
    if is_windows() and not getattr(subprocess.Popen, "_ua_quiet", False):
        real, flag = subprocess.Popen.__init__, getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

        def quiet(self, *a, **k):
            k["creationflags"] = k.get("creationflags", 0) | flag
            real(self, *a, **k)
        subprocess.Popen.__init__ = quiet
        subprocess.Popen._ua_quiet = True


# ---------------------------------------------------------------- «Allow Local Files»
def local_files() -> bool | None:
    return doctor.allow_local_files()


def enable_local_files() -> bool:
    """Ввімкнути й перевірити. Linux/Wine — лише вручну (False)."""
    if platform() == "linux":
        return False
    return local_files() is True or (install_all.allow_local_files() and local_files() is not False)


# ---------------------------------------------------------------- запуск гри
def launch(exe: Path) -> None:
    """Як подвійний клік: робоча тека — поруч із грою."""
    if sys.platform == "darwin":
        r = subprocess.run(["open", str(exe)], capture_output=True, text=True)
        if r.returncode:
            raise LauncherError("macOS не запустила гру. Відкрийте її самі: " + str(exe))
    elif is_windows():
        import ctypes
        dll_dir = getattr(ctypes.windll.kernel32, "SetDllDirectoryW", None) if frozen() else None
        if dll_dir:
            dll_dir(None)                  # гра не має шукати свої бібліотеки в теці лаунчера (документація PyInstaller)
        try:
            os.startfile(str(exe), cwd=str(exe.parent))  # type: ignore[attr-defined]
        finally:
            if dll_dir:
                dll_dir(getattr(sys, "_MEIPASS", None))
    else:
        raise LauncherError("На Linux запустіть гру через Wine, як зазвичай.")


# ---------------------------------------------------------------- права адміністратора
def elevate() -> None:
    """Нова копія лаунчера з правами адміністратора (вікно UAC). Поточна після цього має закритися."""
    if not is_windows():
        raise LauncherError("Запуск від імені адміністратора потрібен лише у Windows.")
    import ctypes
    shell = ctypes.windll.shell32
    if shell.IsUserAnAdmin():
        raise LauncherError("Лаунчер уже працює від імені адміністратора, але записати в теку гри не вдається. "
                            "Перевірте, чи не блокує її антивірус.")
    args = [AFTER_ELEVATE] if frozen() else ["-I", "-X", "utf8", str(APP_SCRIPT), AFTER_ELEVATE]
    code = shell.ShellExecuteW(None, "runas", sys.executable, subprocess.list2cmdline(args), None, 1)
    if code <= 32:
        raise LauncherError("Права адміністратора не надано. Натисніть ще раз і виберіть «Так» у вікні Windows.")
