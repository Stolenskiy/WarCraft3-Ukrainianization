# worktree-agent-a62b38959a3e5d740

Done (plan U1, U2, U5):
- U1: `tools/check_text_coverage.py` campaign maps now use `contracts.parse_wts` (comment blocks) and EN-fingerprint pairing; coverage reports 3 RoC + 31 TFT misses instead of 100%.
- U2: `tools/campaign_translations.py`: 34 missing map strings translated (incl. full `nightelfx04interlude`, `nightelfx06interlude`); fixed double `|r`, «своэму», `WARNING`/`OMG`, dropped broken `type=tt` tag.
- U5: `data/text-overrides/units.json` + `fdf131.json`: 10 hotkey IDs, `Rhfs` glued `Hotkey=SUbertip…` line (new `split_at`/`unique`/`remove` ops in `text_overrides.py`), `Rhla` colour, `ANbf` `%d`, `Aabr` «здоров'я», FDF `UNRANKED`, `ERROR_ID_CDKEY_LANGUAGE`.
- Baseline: completeness 3792→3757 (credits unchanged), quality 29→19, hotkeys 10→0; no new IDs.
Next: install dry run → owner `APPLY=1` (U9); no changes in `UI/campaignstrings*` (other agent).
Kept Latin remnants (19 IDs): `orc06.w3m` Deltree (proper name), `prologue02.w3m` TAB (key label),
`orcx01.w3x` Battle.net + URL (trademark/link), `undeadx08.w3x` 16 `COP` labels (not in war3map.j TRIGSTR — internal).
Risks: `type=tt` tag in `human09.w3m` removed (EN 1.31 has none; Reforged emote markup unverified in 1.31);
new `split_at`/`unique`/`remove` ops need review; `Ubertip:custom,V1` (Rhfs) kept unquoted as upstream had it.
