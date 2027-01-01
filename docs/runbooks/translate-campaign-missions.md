# Runbook: Ukrainian text in campaign missions (Classic 1.31)

Goal: every RoC and TFT mission opens in Ukrainian from the campaign menu and after a victory, and LAN play is untouched.
State on 2027-01-01: 93 maps (42 RoC, 51 TFT) are done. Use this to fix a line, move to a newer upstream commit or support another game build.

## How it works
`make install-text FULL=1 REF=<tested_ref>` (`tested_ref` — `data/targets/classic-1.31.json`) → `tools/textpack.py` builds each mission from two maps (never edit map files by hand):
1. Container = the game's **own English 1.31 map**: the repack's fixed one in `<game>/Campaign/` if it exists, else CASC.
2. Text = the upstream (Reforged) map's `war3map.wts`, paired by `tools/campaign131.py` (order of methods — its docstring).
3. Output = `classic/roc/<map>` or `classic/tft/<map>`, lower-case.
4. Links = `MissionN` in `UI/campaignstrings(_exp).txt` (`ui_strings.build_campaign`) and the next-mission paths in `war3map.j` (`campaign131.retarget`) → `classic\…`.

## Mistakes already made: do not repeat
| Tried | What the player saw (1.31.1) | Do instead |
|---|---|---|
| Upstream map installed as is | empty error dialog, then a dark screen; likely cause ❓ Reforged format (w3i v31, doo v8), not separated from the archive bug below | English 1.31 container + Ukrainian text |
| Archive repacked with new hash slots, `(listfile)`/`(attributes)` not re-encrypted | the same empty dialog, although our own reader opened the map | `wc3map.rebuild_map` only; `wc3map.find_block` looks files up like the game, StormLib is an independent check |
| Maps in `<game>/Campaign/`, menu paths left as `Campaign\…` | the mission opened in English | maps in `classic/`, menu paths → `classic\…` |
| Menu path changed, script path not | not tried in game: scripts hard-code `Campaign\…`, so the next mission would be the English one | `campaign131.retarget` for all built maps |
| Strings paired by `STRING` id alone | caught before the game: upstream renumbers strings, so an id may hold another line | positional pairs first; id only with the guards in `pair_strings` |
| «Files are in place» reported as «missions work» | the owner found English text himself | say what was checked; only an owner test in the game proves it |

## Fix or add a line
1. Own text → `tools/campaign_translations.py`: `STRINGS[map][text_key(text)]`, where the text is the English line or the wrong Ukrainian one. It wins over upstream.
   One wrong word → `WORD_FIXES`. Names → `docs/character-names.md`. Keep `|c…|r`, `|n`, `%s`, line count and hotkey letters.
2. Right upstream text under another id → numeric pair in `data/campaign-131/pairs.json`. It is used only when the line has no positional (w3i/script) pair; a wrong positional pair is corrected in `STRINGS`. Never put upstream or Blizzard text into git (ADR 0005, 0006).
3. See ids, `text_key` and texts of a map file:
   `.venv/bin/python -I -c "import sys;sys.path.insert(0,'tools');import campaign131 as c,campaign_translations as t;[print(i,t.text_key(x),x) for i,(x,_) in sorted(c.read_map(sys.argv[1]).wts.items())]" <map file>`
   Under `data/local/cache/`: English `own-en/war3.w3mod/campaign/[frozenthrone/]`, upstream `textpack/<commit>/full/files/classic/(roc|tft)/`, built `build/classic-1.31/classic/(roc|tft)/`.
   Take a `STRINGS` key from the English or upstream map: the built one already has our fixes and hotkey marks.
4. One map: `.venv/bin/python -I tools/campaign131.py <map>` — a text check only (upstream commit from `HEAD-full.json`, CASC container, old next-mission paths); never install its output. A build error about visible English strings means a missing pair or translation: add it, do not weaken the check.

## Check, install, test
1. `make verify`, then the dry run `make install-text FULL=1 REF=<tested_ref>`: expect «карт 93», no «УВАГА», no «ПРОПУСК». Without `FULL=1` there are no missions.
   Without `REF` it takes the newest upstream, where pairs may be missing.
   In a worktree the caches are in the main checkout: `WC3UA_ROOT=<main checkout>` for the dry run, install and `campaign131.py`;
   `WC3UA_CONTRACTS_ROOT=<main checkout>` for `make contracts`. Run `make verify` without them.
2. `make contracts` (both `HEAD-*.json` must hold `tested_ref`; on a fresh cache create them as in «Newer upstream commit»): no English left, missions linked to each other (`test_missions_are_linked_to_our_maps`), LAN rules (ADR 0008).
3. Install: the same command plus `APPLY=1`, through the `game-change` skill (owner's permission). Never touch `Maps/`, balance or any script line except the next-mission path.
4. Ask the owner to restart the game (it may keep the old menu paths), then test: a mission from the menu; **a victory → the next mission**;
   one TFT mission; one repack map (orc05, nightelf02/03/06). Subtitles: Options → Sound. Repeat after any change of paths or archive code.

## Newer upstream commit
1. Dry runs in this order (a light run deletes the built missions): `make install-text REF=<new>`, then `make install-text FULL=1 REF=<new>`.
2. Add missing pairs/translations until 93 maps.
3. Write `{"commit": "<new>"}` into `HEAD-light.json` and `HEAD-full.json` in `data/local/cache/textpack/`: a run with `REF` does not, `make contracts` reads both.
4. Contracts → install → owner test → change `tested_ref`.

## Do not chase
Credits maps stay English (owner's decision). The TFT undead finale is a `.mdl` cinematic, not a map. Voices in missions are original. ❓ Old saves on new maps: untested.
