# feat/launcher — лаунчер для гравця

**Зроблено:** ядро й локальний сервер (`tools/launcher/`), інтерфейс (`tools/launcher/web/`), скіни (`tools/skins.py`, `tools/skinpack.py`),
збірка (`packaging/launcher/`, `.github/workflows/launcher.yml`), інструкція (`docs/install/launcher.md`). Контракт — `docs/plans/launcher.md`, ADR 0009.
`make launcher-app` збирає й перевіряє zip для macOS.

**Далі:** виправлення після ручного тесту й рев'ю; збірка Windows у CI (потрібен PR); перша перевірка вікна на справжній Windows; скіни в мережевій грі двох клієнтів.

**Ризики й відкладене**
- Windows: вікно WebView2, UAC, антивірус ще ніхто не бачив наживо. Артефакти не підписані — SmartScreen і Gatekeeper попереджають.
- Кампанії качають архів ~1 ГБ заради ~32 МБ: поштучне завантаження — зміна в `tools/textpack.py`.
- Текст і озвучка в спільній теці-посиланні: якщо першим видалити встановлене першим, тека не згортається назад у посилання (файли доступні).
- Пакет скінів вмикається цілком, без вибору категорій.

**Гарячі файли:** `Makefile`, `tools/run.py` (CORE_TESTS), `tools/README.md`, `docs/contracts.md`.
