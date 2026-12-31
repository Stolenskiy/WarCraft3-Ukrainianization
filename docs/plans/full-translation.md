# Plan: full Ukrainian translation, RoC + TFT (2026-12-30)

Owner's goal: everything a player sees in Reign of Chaos and The Frozen Throne is Ukrainian, story included.
Voice-over is paused. Hard limit: client-side files only, never the game's `Maps/` (ADR 0008).
Evidence: research reports in gitignored `data/local/translation-research/{ui-text,story}.md`.

## Findings that shape the plan
- `tools/check_text_coverage.py` reported 100%, but for campaign maps it is unreliable ❓ (reported: `wc3map.parse_wts`
  skips STRING blocks with `//` comments; EN↔UA paired by STRING id although upstream renumbered) and it never
  counts `UI/*.txt`, campaign screen, credits maps or `_balance/` layers.
- Installed `classic/` maps are raw upstream: our `campaign_translations` fixes are built but not installed.
- ❓ Whether 1.31.1 loads campaign maps from `classic/` — needs an in-game check by the owner. Known to work: loose maps in
  `Campaign/` (the repack ships 4 there: orc05, nightelf02/03/06). Both failed tests of 2026-12-31 used archives broken by
  `wc3map.rebuild_map` (15 of 16 checked files unreachable by the game's lookup), so they say nothing about the `classic/` path or about
  Reforged-saved maps (w3i v31, Reforged-only natives).

## Work units (one owner each)
| # | Unit | RoC / TFT | Size | Depends on |
|---|---|---|---|---|
| U0 | DONE 2026-12-31 (owner test, RoC prologue): campaign screen, briefing and dialogue are English although `classic/roc/prologue01.w3m` in the game folder is the Ukrainian upstream map. Cause: 1.31.1 reads the mission list from `UI/campaignstrings.txt` (CASC enUS: literal titles + map path `Campaign\Prologue01.w3m` → CASC `war3.w3mod/campaign/prologue01.w3m`, English); loose `UI/campaigninfoclassic.txt` is not used (contradicts `docs/ukrainian-ui-131.md`). | both | S | — |
| U1 | DONE 2026-12-31: Fix coverage measurement for maps (parse comments, pair by EN fingerprint) | both | S | — |
| U2 | DONE 2026-12-31 (34 strings; 19 Latin remnants kept on purpose, see `docs/contracts.md`): Campaign map strings: 34 missing (3 / 31) incl. fully English `nightelfx04interlude`, `nightelfx06interlude`; typo «своэму», `|r|r`; English remnants review | 5 / 76 | M | U1 |
| U3 | DONE 2026-12-31 (`tools/ui_strings.py`, `data/ui-translations/ui131.json`): Campaign screen `UI/campaignstrings.txt` + `campaignstrings_exp.txt` (our own translations table, built into the pack) | 108 / 88 | M | — |
| U3b | DONE 2026-12-31 (`tools/ui_strings.py`, `data/ui-translations/ui131.json`): Campaign screen mission paths: our `campaignstrings(_exp).txt` point `classic\roc\…` / `classic\tft\…` ONLY at maps rebuilt for 1.31 (`BuildResult.rebuilt`); every other mission keeps the game's `Campaign\…` path. The boolean `campaign_map_redirect` (redirected all missions → upstream maps; in-game test 2026-12-31: mission did not start — the map had been re-packed by the broken `rebuild_map`; the upstream maps are also Reforged-saved, w3i v31 vs 28) is replaced by the list `campaign_map_rebuild` in `data/targets/classic-1.31.json`. No new files in `Campaign/`, inside ADR 0008. | both | M | U3, owner test |
| U3c | BUILT 2026-12-31, awaiting owner in-game test (`tools/campaign131.py`, `data/campaign-131/pairs.json`, hook in `tools/textpack.py`, target key `campaign_map_rebuild: ["prologue01.w3m"]`): rebuild a Classic 1.31 campaign map from the game's own EN 1.31 container (terrain, objects, `war3map.j` untouched) + Ukrainian `war3map.wts`; the rebuilt map replaces the upstream one at `classic/roc/prologue01.w3m`. Texts paired from the upstream UA map: `war3map.w3i` fields by position, `war3map.j` by function name + order, meaning table `{EN id: UA id}` in git for the rest, own `campaign_translations.STRINGS[map]` fallback; literal w3i fields patched via `wc3map.patch_w3i`; refuses visible EN left (then the map is skipped and its path stays `Campaign\…`). Pilot Prologue01: 138 EN strings, 135 visible, 135 translated (w3i 8, j-function 77, table 50, own 0); only `war3map.wts` overridden, w3i stays v28. First in-game test failed (empty error dialog): `wc3map.rebuild_map` misplaced hash-table entries and moved encrypted `(listfile)`/`(attributes)` without re-encrypting; fixed, checked with StormLib (Prologue01 + a re-pack of all 97 EN campaign maps). ❓ Repeat in-game check pending (owner). | 1 / 0 | M | U3b, owner test |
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
