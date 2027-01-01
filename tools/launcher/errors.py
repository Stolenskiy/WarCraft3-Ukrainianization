"""Помилки лаунчера словами гравця: що сталося і що зробити. Технічні подробиці йдуть у logs/launcher.log."""
from __future__ import annotations

import errno
import http.client
import urllib.error
import zipfile

import install_pack
import install_voices
import textpack

import voices

TRY_AGAIN = "Перевірте інтернет і спробуйте ще раз."


class LauncherError(Exception):
    """Текст показується гравцеві як є; status — код HTTP, extra — додаткові поля відповіді."""

    def __init__(self, text: str, status: int = 400, **extra) -> None:
        super().__init__(text)
        self.status, self.extra = status, extra


def _network(ex: BaseException) -> str | None:
    if isinstance(ex, urllib.error.HTTPError):
        if ex.code in (403, 429):
            return "GitHub тимчасово обмежив завантаження з вашої мережі. Спробуйте ще раз за годину."
        return f"GitHub відповів помилкою {ex.code}. Спробуйте ще раз трохи пізніше."
    if "CERTIFICATE_VERIFY" in str(ex):
        return ("Не вдалося перевірити захищене з'єднання з GitHub. Перевірте дату й час на комп'ютері "
                "та налаштування антивірусу і спробуйте ще раз.")
    if isinstance(ex, (urllib.error.URLError, TimeoutError, ConnectionError)):
        return f"Немає зв'язку з GitHub, звідки завантажується переклад. {TRY_AGAIN}"
    if isinstance(ex, (http.client.HTTPException, zipfile.BadZipFile)):
        return f"Завантаження обірвалося. {TRY_AGAIN}"
    return None


def explain(ex: BaseException) -> str:
    """Причина для гравця. Обгортки інсталяторів (`raise … from ex`) розкриваємо: причина корисніша за них."""
    if isinstance(ex, LauncherError) or type(ex).__name__ == "SkinError":      # skins.py уже пише для гравця; може бути відсутній
        s = str(ex)
        return s if "." in s.split(" ", 1)[0] else s[:1].upper() + s[1:]           # «skin.zip: …» — назва файлу лишається як є
    cause: BaseException | None = ex
    while cause is not None:
        net = _network(cause)
        if net:
            return net
        if isinstance(cause, OSError) and (cause.errno == errno.ENOSPC or getattr(cause, "winerror", None) == 112):
            return "На диску закінчилося місце. Для кампаній потрібно приблизно 3 ГБ вільного місця: звільніть його і спробуйте ще раз."
        if isinstance(cause, PermissionError):
            where = f": {cause.filename}" if cause.filename else ""
            return (f"Немає доступу до файлу{where}. Закрийте гру та програми, що можуть тримати цей файл, і спробуйте ще раз. "
                    "Якщо гра лежить у Program Files, запустіть лаунчер від імені адміністратора.")
        cause = cause.__cause__
    if isinstance(ex, (install_pack.PackError, install_voices.InstallError, voices.VoiceError, textpack.TextPackError)):
        return f"Не вдалося: {ex}"
    return f"Несподівана помилка ({type(ex).__name__}: {ex}). Спробуйте ще раз; подробиці — у файлі logs/launcher.log у теці даних."
