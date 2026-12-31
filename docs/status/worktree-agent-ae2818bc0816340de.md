# worktree-agent-ae2818bc0816340de — Prologue01 rebuilt for Classic 1.31 (U3c)

## Done
- `tools/campaign131.py` (library + CLI, no make target): rebuilds a Classic 1.31 campaign map from the game's own
  EN 1.31 container (all files except `war3map.wts`, and `war3map.w3i` when its leading fields are literal) +
  UA texts paired from the upstream map: w3i by position, `war3map.j` by function name + order, numeric id table
  `data/campaign-131/pairs.json` (only ids; git-safe), own `campaign_translations.STRINGS[map]` fallback.
  Refuses to build if any visible EN string is left (or an EN ref has no wts block).
- `tools/wc3map.py::patch_w3i`: keeps the v27+ 16-byte block (it used to be dropped when patching; not triggered
  by Prologue01 because its w3i is TRIGSTR-only, but literal-field maps need it).
- `tools/textpack.py`: target key `campaign_map_rebuild: ["prologue01.w3m"]` replaces the boolean
  `campaign_map_redirect`; rebuilt map replaces the upstream file at `classic/<roc|tft>/<name>`; UI redirect
  maps only `BuildResult.rebuilt`; every other mission keeps `Campaign\…`. Missing EN map or `Campaign131Error`
  → map skipped (upstream file kept, path unchanged, recorded in `res.skipped`). EN maps source: explicit →
  `cache/own-en/war3.w3mod/campaign` → CASC extract.
- `tools/ui_strings.py`, `tools/install_pack.py`: new stats/reason texts; `data/targets/classic-1.31.json`,
  `tools/README.md`, tests (`tests/test_campaign131.py`, updated `tests/test_ui_strings.py`), verify list
  (`Makefile` + `tools/run.py`).
- Pilot Prologue01 (real caches): 138 EN wts blocks, 135 visible, 135 translated (w3i 8, j-function 77,
  table 50, own 0); excluded: KEEP_EN 1 (`Blizzard Entertainment`), non-text 1 (`1`), editor label 1
  (EditorSuffix). Only `war3map.wts` differs from the EN container; w3i stays v28; 138 refs all resolve.
- `make install-text FULL=1` dry run (2026-12-31): exactly one redirect, `[Tutorial] Mission0 →
  classic\roc\prologue01.w3m`; 41 RoC missions keep their path; 0 TFT redirects.

## Subtitles (owner's question)
- Root cause = game option, not our files: macOS prefs `com.blizzard.Warcraft III Public Test` have
  `"Sound/subtitles" = 0` (the repack's real domain; `com.blizzard.WarcraftIII` only holds "Allow Local Files").
  Toggle Options → Sound → Subtitles. Nothing in the text pack touches this setting; campaign scripts never
  call `ForceCinematicSubtitlesBJ` (0 of 93 EN maps).

## Next
- Owner: `APPLY=1` install of the full text pack, then test Prologue01 in 1.31.1 (mission start, text, subtitles).
- If OK: add the next maps to `campaign_map_rebuild` one by one (each needs its pairs in `pairs.json` or own
  translations, otherwise the build skips it).

## Risks
- First in-game test failed: `wc3map.rebuild_map` produced archives the game cannot read (hash slots, unre-encrypted
  `(listfile)`/`(attributes)`); fixed + `tests/test_wc3map.py`. ❓ In-game acceptance still needs the owner's repeat test.
- Upstream UA texts are used as-is (upstream typos remain, e.g. «Оґр!…», «сершу»); quality fixes go to
  `campaign_translations.STRINGS` keyed by the UA fingerprint.
- `war3map.j` function keys differ between EN and upstream: 9 functions exist only in EN (`Trig_Intro_Cinematic_Actions`,
  `Trig_End_Cinematic_Actions`, `Trig_R1_Rescue_Q_Actions`, `Trig_M1_FoundMurlocs_Q_Actions`, `Trig_O1_SleepingOgre_Q_Actions`,
  `Trig_G1_Golem_Q_Actions`, `Trig_T1_Trolls_Q_Actions`, `Trig_A1_SingleGnoll_OptLine_Actions`, `Trig_A2_MoreGnolls_OptLine_Actions`)
  and `Trig_N1_Nightfall_Q_Actions` has a different ref count (EN 4, UA 2); those strings are paired only where the
  meaning table or own translation covers them (all 126 EN refs are covered in Prologue01). Any new EN-only string
  blocks the build by design.
