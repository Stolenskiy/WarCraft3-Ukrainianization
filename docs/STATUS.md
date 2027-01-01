# Поточний стан проєкту

> Ліміт — 40 рядків. Нотатки гілки — у `docs/status/<гілка>.md`; їх зводять сюди під час злиття
> (і видаляють нотатку). Історія — в git log; рішення з наслідками — `docs/decisions/`.

_Оновлено: 2026-12-31_
## Готово
- Текстова українізація гри (меню 1.31, тексти, кампанійні карти) — встановлена; melee-карти — архів, у `Maps/` не ставимо (ADR 0008) (`docs/install-local.md`).
- Кампанії: власні переклади рядків карт (`tools/campaign_translations.py`, відбиток EN → UA, патч у збірці);
  покриття без титрів 100% за `tools/check_text_coverage.py` (парсер і відбитки з `tools/contracts.py`), титри — в оригіналі.
- Повний переклад RoC+TFT (план `docs/plans/full-translation.md`): контракти `make contracts` (baseline лише ID);
  наші `UI/campaignstrings(_exp).txt` і `machelpstrings.txt` (`tools/ui_strings.py`, `data/ui-translations/ui131.json`),
  гарячі клавіші = EN (0 відхилень). Місії: 93 карти в `classic/` = карта гри + UA тексти (`tools/campaign131.py`, 12166 рядків).
- `run.py install-all` — уся локалізація однією командою для гравця. feat/text-pack: `install --target classic-1.31|reforged|legacy --parts text,voice` (текст з найновішого upstream у gitignored кеш, клавіші, FDF 1.31; ADR 0006, `docs/install/`). Reforged/legacy НЕ перевірені.
- ADR 0005: оригінали — лише `data/local/`; `make refs` (EN з CASC, RU з пакета репаку). Voice bible 4 рас (`docs/voice-bible/`).
- Студія запису v3 (`tools/studio/`): усі раси, дублі/кошик/undo, вибір для гри, оригінал RU/EN, EQ.
- Голоси спільноти: `voices/<нік>/` (FLAC, CC BY 4.0), `make publish-voice|check-voices`.
- Агентна готовність: `AGENTS.md`, скіли (з evals) і `docs/runbooks/` англійською, ADR; карти модулів `tools/README.md`,
  `tools/aistudio/README.md`, `tools/studio/README.md`, індекс `docs/README.md` (тести); CI = `make check` (покриття ≥ 95%).
## Зараз
- Кросплатформа (feat/windows-docker): `tools/gameconf.py` (шлях гри: env > `data/local/settings.json` > автопошук), `tools/run.py` (CLI без make), Windows-джоб у CI,
  `docker compose up` (Dockerfile перевірено на macOS; Windows НЕ перевірено на реальній машині). Поле «Тека гри» в UI зроблено (вкладка «Обробка» + вікно встановлення, feat/modular-redesign).
- Озвучка на паузі (спершу переклад). Встановлення голосу: «Встановити в гру» в студії або `make install-voices` (симлінки з відкатом).
- ШІ-варіанти власним голосом: `make ai-voice UNIT=peon` (Fish S2-Pro, референс — власні дублі) → розділ «ШІ-варіанти»
  на картці (A/B, «Взяти в дублі» → дубль «ШІ»). Пілот Орчатник: 54 варіанти, 16 «чистих»; вигуки слабкі. Деталі — README студії.

- Текст у грі (бекап `<гра>/Backups/ua-text`). 2027-01-01: місії перенесено з `Campaign/` (гра показувала EN) у `classic/`; тест власника пройшов вибірково (❓ карти репаку
  orc05, nightelf02/03/06, старі збереження). Як перекладати місії: `docs/runbooks/translate-campaign-missions.md`. Далі U6 `_balance`. Субтитри: Options → Sound (`Sound/subtitles`).
## Далі
Беклог з пріоритетами — `docs/ROADMAP.md` (далі: UI ШІ-генерації та вибір моделей, зокрема ElevenLabs; чекбокс «Текст» у вікні встановлення).

## Відомі обмеження
- Python 3.11 (PyCASC тягне requests 2.21). Формат дублів зашитий (`paths.py`: WAV 22050 mono) — для місій, можливо, знадобиться формат на рівні каталогу й мастер 48 кГц.
- Історія git до 2026-11-21 переписана (прибрано корпоративну пошту) — старі клони несумісні.

## Рішення (не переглядати без користувача; деталі — docs/decisions/)
- Generic-TTS відхилено; дозволено лише клон ВЛАСНОГО голосу з дублів (`make ai-voice`, позначка «ШІ»).
- Аудіо гри не публікуємо ніколи. Власні записи (без ШІ-позначки — окремо) — лише як `voices/<нік>/` (CC BY 4.0, згода); решту ловить `make guard`. Код — MIT.
- «Вотермарки» в рос. оригіналах — галюцинації Whisper; чищення скасовано 2026-11-21 (`backups/reference-trimmed-by-whisper-*.tgz`).
- Автор комітів у цьому репо — лише особиста пошта (`git config user.email` локально).
