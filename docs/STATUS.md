# Поточний стан проєкту

> Ліміт — 40 рядків. Нотатки гілки — у `docs/status/<гілка>.md`; їх зводять сюди під час злиття
> (і видаляють нотатку). Історія — в git log; рішення з наслідками — `docs/decisions/`.

_Оновлено: 2026-12-31_
## Готово
- Текстова українізація гри (меню 1.31, тексти, кампанійні карти) — встановлена; melee-карти — архів, у `Maps/` не ставимо (ADR 0008) (`docs/install-local.md`).
- Кампанії: власні переклади останніх неперекладених рядків карт (tools/campaign_translations.py —
  таблиця «відбиток EN-тексту → UA», накладається на upstream-карти під час збірки textpack.build);
  покриття тексту 100% (титри-карти й «Blizzard Entertainment»/Battle.net — окремо у звіті,
  `tools/check_text_coverage.py`; pkware-декомпресія карт — у `tools/wc3map.py`).
- feat/text-pack: єдиний `install --target classic-1.31|reforged|legacy --parts text,voice` (текст з найновішого upstream у gitignored кеш, клавіші, FDF 1.31; ADR 0006, `docs/install/`). Reforged/legacy НЕ перевірені.
- ADR 0005: тексти оригіналів — лише `data/local/` (`make transcripts-local`). Voice bible для 4 рас (`docs/voice-bible/`), тексти peon звірені.
- Студія запису v3 (`tools/studio/`): усі раси, дублі/кошик/undo, вибір для гри, оригінал RU/EN.
- Оригінали (`make refs`): EN 2384 з CASC (без пари 17), RU 2401 — з рос. пакета репаку.
- CI на GitHub (`.github/workflows/ci.yml`) = `make check`: ruff, guard, check-voices, тести з Chrome, покриття ≥ 95% (храповик).
- Голоси спільноти: `voices/<нік>/` (FLAC, CC BY 4.0), `make publish-voice`, `make check-voices`, вибір автора у вікні встановлення.
- Агентна готовність: `AGENTS.md`, `make verify|doctor|hooks|guard`, скіли (з evals) й `docs/runbooks/` англійською, ADR, глосарій; карти модулів
  `tools/README.md`, `tools/aistudio/README.md`, `tools/studio/README.md` та індекс `docs/README.md` — повноту стережуть тести (feat/agent-docs).
## Зараз
- Кросплатформа (feat/windows-docker): `tools/gameconf.py` (шлях гри: env > `data/local/settings.json` > автопошук), `tools/run.py` (CLI без make), Windows-джоб у CI,
  `docker compose up` (Dockerfile перевірено на macOS; Windows НЕ перевірено на реальній машині). Поле «Тека гри» в UI зроблено (вкладка «Обробка» + вікно встановлення, feat/modular-redesign).
- Встановлення в гру: кнопка «Встановити в гру» в студії або `make install-voices` (симлінки юнітів матеріалізуються з відкатом, `tools/install_voices.py`). Попередження про перевантаження мікрофона (бейдж у дублі).
- Користувач сам озвучує Орду в студії (`make studio`; «Залишити оригінал» — `game-files/.originals.json`; EQ — груповий або свій на дублі).
- ШІ-варіанти власним голосом: `make ai-voice UNIT=peon` (Fish S2-Pro, референс — власні дублі) → розділ «ШІ-варіанти»
  на картці (A/B, «Взяти в дублі» → дубль «ШІ»). Пілот Орчатник: 54 варіанти, 16 «чистих»; вигуки слабкі. Деталі — README студії.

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
