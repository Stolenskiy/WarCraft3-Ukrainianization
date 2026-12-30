# гілка worktree-agent-a2e6d7768f91fa3a0 (U3, U3b, U4: UI-таблиці 1.31)

Зроблено: `tools/ui_strings.py` + `data/ui-translations/ui131.json` (наш переклад `UI/campaignstrings.txt` (RoC), `campaignstrings_exp.txt` (TFT), `machelpstrings.txt`), хук `textpack.build` (`"ui_strings": "131"` у `data/targets/classic-1.31.json`), шаблони EN з CASC (`own-en`, як FDF 1.31).
Шляхи місій: `MissionN` → `classic\roc|tft\<файл>` лише коли карта є в зібраній теці; перемикач `"campaign_map_redirect": true|false`. Переспрямовано 42/42 RoC і 37/38 TFT (TFT Undead Mission13 — `.mdl` кінцевої сцени, не карта).
Контракти: `UI/campaignstrings.txt` 69→10, `campaignstrings_exp.txt` 56→8, `machelpstrings.txt` 77→10 (базлайн 3792→3618); лишились лише id рушія (`Background`/`AmbientSound`) і підписи клавіш (`Command - Q`, `Option - …`, `Help`, `Del`, `Ctrl - C / Option - C`).
Тести: `tests/test_ui_strings.py` (у `make verify`, CORE_TESTS_C).
Далі: dry run `make install-text FULL=1` → `APPLY=1` (власник); тест у грі: RoC Пролог → «Розділ перший / Погоня за видінням».
Ризики: ❓ чи 1.31.1 запускає карти upstream, збережені Reforged (w3i v31), з `classic/`; якщо ні — `campaign_map_redirect: false` (лишаться англійські карти) або rebuild карт із EN 1.31.
Гарячі файли: `tools/textpack.py`, `tools/install_pack.py`, `data/targets/classic-1.31.json`, `tests/contracts_baseline.json` (перегенерувати після злиття).
