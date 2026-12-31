# Plan: full Ukrainian translation, RoC + TFT (2026-12-30)

Owner's goal: everything a player sees in Reign of Chaos and The Frozen Throne is Ukrainian, story included.
Voice-over is paused. Hard limit: client-side files only, never the game's `Maps/` (ADR 0008).
Evidence: research reports in gitignored `data/local/translation-research/{ui-text,story}.md`.

## Findings that shape the plan
- `tools/check_text_coverage.py` reported 100%, but for campaign maps it is unreliable ❓ (reported: `wc3map.parse_wts`
  skips STRING blocks with `//` comments; EN↔UA paired by STRING id although upstream renumbered) and it never
  counts `UI/*.txt`, campaign screen, credits maps or `_balance/` layers.
- Installed `classic/` maps are raw upstream: our `campaign_translations` fixes are built but not installed.
- ❓ Whether 1.31.1 loads campaign maps from `classic/` (Reforged layout) or `Campaign/` (4 English maps there) —
  needs an in-game check by the owner; upstream maps are Reforged-saved (w3i v31, Reforged-only natives).

## Work units (one owner each)
| # | Unit | RoC / TFT | Size | Depends on |
|---|---|---|---|---|
| U0 | DONE 2026-12-31 (owner test, RoC prologue): campaign screen, briefing and dialogue are English although `classic/roc/prologue01.w3m` in the game folder is the Ukrainian upstream map. Cause: 1.31.1 reads the mission list from `UI/campaignstrings.txt` (CASC enUS: literal titles + map path `Campaign\Prologue01.w3m` → CASC `war3.w3mod/campaign/prologue01.w3m`, English); loose `UI/campaigninfoclassic.txt` is not used (contradicts `docs/ukrainian-ui-131.md`). | both | S | — |
| U1 | DONE 2026-12-31: Fix coverage measurement for maps (parse comments, pair by EN fingerprint) | both | S | — |
| U2 | DONE 2026-12-31 (34 strings; 19 Latin remnants kept on purpose, see `docs/contracts.md`): Campaign map strings: 34 missing (3 / 31) incl. fully English `nightelfx04interlude`, `nightelfx06interlude`; typo «своэму», `|r|r`; English remnants review | 5 / 76 | M | U1 |
| U3 | DONE 2026-12-31 (`tools/ui_strings.py`, `data/ui-translations/ui131.json`): Campaign screen `UI/campaignstrings.txt` + `campaignstrings_exp.txt` (our own translations table, built into the pack) | 108 / 88 | M | — |
| U3b | OFF 2026-12-31 — owner test failed: 1.31.1 shows an empty error dialog, then a dark screen, on RoC Prologue «Погоня за видінням». Upstream map vs 1.31 EN: w3i v31/v28, editor 6109/6072, doo v8/v7, 60/0 `Blz*` calls in `war3map.j` (which difference the game rejects ❓). `campaign_map_redirect: false` → missions load the CASC EN maps, campaign screens stay UA. Next: U3c. Original scope (switch `campaign_map_redirect` in `data/targets/classic-1.31.json`): Make the game load our campaign maps: our `campaignstrings(_exp).txt` point mission paths at `classic\roc\…` / `classic\tft\…` (no new files in `Campaign/`, stays inside ADR 0008). ❓ 1.31.1 may refuse upstream maps saved by Reforged (w3i v31, editor 6109; 1.31 EN maps are v28) — test one mission first; fallback: build maps from 1.31 EN originals with Ukrainian `.wts` (`campaign_translations`). | both | M | U3, owner test |
| U3c | PROPOSED: 1.31 maps = CASC EN map container + UA `war3map.wts` (`wc3map.rebuild_map`), then redirect on again. Pairing probe on Prologue01: key = `war3map.j` function name + order inside it (46 of 47 common functions match); left: `w3i` fields (pair by field), cinematic lines/speakers in functions renamed or rebuilt by Reforged (9 EN-only functions). | both | L | owner approval |
| U4 | DONE 2026-12-31: macOS help: ship `UI/MacHelpStrings.txt` | both | S | — |
| U5 | DONE 2026-12-31 (hotkeys 0, quality only kept Latin remnants): Units/FDF quality — `make contracts` lists them (baseline IDs must disappear): «Gather (G)», «здоровёя», stray `|r`, `ANbf` %d; FDF `UNRANKED` colour code, `ERROR_ID_CDKEY_LANGUAGE` lost `%d`; 9 changed Hotkey values (Ainf, tbar, ANfb, Ambb, ACfb, extra nw2w) restored to EN; broken `[Rhfs]` `Hotkey=SUbertip…` line | both | S | — |
| U6 | `_balance/*.w3mod` string layers (~262 keys) — override path ❓, verify in game first | 250 / 75 | M | owner test |
| U7 | Credits maps — owner decision 2026-12-31: not translated, stay original (contracts baseline keeps them as known gaps) | both | — | — |
| U8 | World Editor strings (`triggerstrings` 1889, `worldeditgamestrings` 68) — deferred to ROADMAP | — | L | — |
| U9 | Install (dry run → owner's `APPLY=1`) and owner's in-game check | both | S | U2–U5 |

## Verification
- Contract suite (`docs/contracts.md`, in progress): completeness ratchet split RoC/TFT, quality, hotkeys, ADR 0008.
- Final: two fresh verification agents (RoC, TFT) get the criteria and the built pack, not our conclusions.
- Not verifiable by files: binary-embedded engine messages, `/` commands, key names, Battle.net messages.

## Translation rules for translator agents
Own Ukrainian text only (upstream has no licence — ADR 0006; Blizzard EN text never in git — ADR 0005; tables keyed by
EN fingerprint/IDs). Reuse existing upstream/our names for heroes, units, places (consistency over novelty);
keep `|c…|r`, `%s`, `|n`, hotkey markers; voice bible `docs/voice-bible/` for character tone.
