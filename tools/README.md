# Tools map (`tools/`)

Start at `AGENTS.md` (task map). This file maps the top-level scripts in `tools/`: what each is for, how to run
it, and which tests cover it. Module docstrings hold the detail; this map only adds grouping, data flow, entry
points and pitfalls. Packages have their own maps:
- `tools/studio/README.md` — recording studio (stdlib server + vanilla JS UI, data on disk, modules, traps).
- `tools/aistudio/README.md` — AI studio backend (engines, queues, enhancement).
- `tools/launcher/README.md` — desktop launcher for players (threads, lifetime, how to add an endpoint).

Rules (ADRs, hard boundaries) live in `docs/decisions/` and `docs/contracts.md`; they are linked here, not repeated.
Current text work: `docs/plans/full-translation.md`.

## Contents
- Text pack pipeline
- Installers and game path
- Game originals and transcripts
- Launcher
- Repo checks
- AI CLI and workers
- Archive, legacy, PoC
- Text pack data flow
- Pitfalls

## Text pack pipeline

| File | Purpose | Run | Tests |
|---|---|---|---|
| `tools/textpack.py` | Fetch upstream text (warcraft-in-ua) into the gitignored cache; hotkey markers (`add_hotkey_markers`); FDF 1.31 from the user's own game files; `build()` into the build cache. Library. | via `make install-text` (dry run builds) | `tests/test_textpack.py`, `tests/test_install_pack.py` |
| `tools/text_overrides.py` | Our edits over upstream `Units/*.txt` (`replace`/`append`/`set`/`remove`/`split_at`/`unique`, applied per level), tables in `data/text-overrides/`. Library. | via textpack `build` | `tests/test_text_overrides.py` |
| `tools/campaign_translations.py` | Our UA strings for campaign maps, keyed by EN-text sha1 fingerprint; patches `war3map.wts` through `wc3map`. Library. | via `build`, coverage, contracts | `tests/test_campaign_translations.py` |
| `tools/ui_strings.py` | Our UA `UI/campaignstrings(_exp).txt` and `UI/machelpstrings.txt` built from the game's EN template (table `data/ui-translations/ui131.json`); paths of the missions we built → `classic\roc|tft\…`. Library. | via textpack `build` | `tests/test_ui_strings.py`, `tests/test_campaign131.py` |
| `tools/campaign131.py` | Rebuild a Classic 1.31 campaign map: EN game original (container, terrain, objects untouched; in the script only the next-mission path, `retarget`) + Ukrainian `war3map.wts` paired from the upstream map (w3i by position; `war3map.j` function name + order; numeric table `data/campaign-131/pairs.json`; same STRING id; own `campaign_translations.STRINGS`; twin text; literal w3i fields via `patch_w3i`); refuses visible EN left. Library + CLI. | `.venv/bin/python -I tools/campaign131.py prologue01.w3m [--en … --ua … --out …]` (no make target) | `tests/test_campaign131.py` |
| `tools/repack_merge.py` | Merge balance-patch (`WC3Patcher`) Units strings at build; glossary in `data/text-overrides/repack-glossary.json`. Library. | via `build` | `tests/test_repack_merge.py` |
| `tools/fdf_strings.py` | Extract/patch `id → value` entries in `.fdf` string files. CLI + library. | `.venv/bin/python -I tools/fdf_strings.py extract FILE OUT.json` (no make target) | `tests/test_textpack.py` |
| `tools/wc3map.py` | MPQ v1 reader/writer for `.w3m`/`.w3x`, plus `w3i`/`wts` parsing helpers. Library. | imported by campaign_translations, coverage, contracts | `tests/test_wc3map.py`, `tests/test_pkware.py`, `tests/test_campaign_translations.py` |
| `tools/check_text_coverage.py` | Coverage of UA vs EN originals (strings, campaigns, captions); writes `data/local/coverage-report.md`. CLI only. | `.venv/bin/python -I tools/check_text_coverage.py [--target classic-1.31]` | `tests/test_campaign_translations.py` (`compare_map`) |
| `tools/contracts.py` | Contract parsers, `SURFACES`, quality/hotkey/LAN checks, ratchet against `tests/contracts_baseline.json`; see `docs/contracts.md`. | `make contracts` (data tier); `.venv/bin/python -I tools/contracts.py baseline` rewrites the baseline | `tests/test_contracts_synthetic.py`, `tests/test_contracts_data.py` |
| `tools/install_pack.py` | Installer of text+voice into a target root: plan by default, backup/manifest/rollback; drops `LAN_FORBIDDEN` paths (ADR 0008). | `make install-text`, `make install`; `.venv/bin/python -I tools/run.py install` / `uninstall` | `tests/test_install_pack.py`, `tests/test_ai_routes.py` |
| `tools/install_all.py` | One command for players: prepare `.venv`, find the game, plan, one question, install text + campaigns + all voice packs, enable «Allow Local Files». Upstream pinned to the target's `tested_ref`: re-test the campaign maps before moving it. | `.venv/bin/python -I tools/run.py install-all [--game PATH] [--yes]`; `make install-all` | `tests/test_install_all.py` |

## Installers and game path

| File | Purpose | Run | Tests |
|---|---|---|---|
| `tools/install_voices.py` | Plan/apply/uninstall selected takes from `game-files/` into the game root; unit-symlink materialization, backup, manifest. | `make install-voices [APPLY=1]`, `make uninstall-voices` | `tests/test_install_voices.py`, `tests/test_game_root_api.py` |
| `tools/skins.py` | Skin packs in the game: reconcile to an ordered list of packs (last wins), restore originals. Symlinked files and nested symlinked folders, backup + intent manifest in `Backups/ua-skins/`, rollback, recovery after a killed process, folders shared with the text/voice installers (`_tidy` hands over their `materialized` record). Library for the launcher. | `skins.plan/apply/uninstall` | `tests/test_skins.py` |
| `tools/skinpack.py` | Skin packs in the data home (`skins/<id>/`): import of an untrusted folder or `.zip` (allow-list of extensions and game folders, safe names, size limits), list, conflicts, removal. Library, re-exported by `tools/skins.py`. | `skins.import_pack` | `tests/test_skins.py` |
| `tools/voices.py` | Community packs in `voices/<author>/`: publish own `game-files/`, voice choice, FLAC→wav decode; no studio import. | `make publish-voice AUTHOR=<nick> CONSENT=1` | `tests/test_voices.py` |
| `tools/gameconf.py` | Single source for the game root (env › `data/local/settings.json` › autodetect). Library, imported by doctor, installers, casc_read, build_refs, studio. | `make game-root [GAME=…]` | `tests/test_gameconf.py`, `tests/test_game_root_api.py` |
| `tools/opener.py` | Open a folder in the OS file manager (studio `/api/open-dir`). Library. | — | `tests/test_windows.py` |
| `tools/record_studio.py` | Launches the recording studio server (`tools/studio/`). | `make studio` | `tests/test_run.py` (dispatch only) |

## Game originals and transcripts

| File | Purpose | Run | Tests |
|---|---|---|---|
| `tools/casc_read.py` | Minimal read-only CASC reader (needs PyCASC, `make setup-refs`): `list`, `extract`. | CLI; also called by build_refs, textpack (FDF/fonts sources), check_text_coverage | no direct test |
| `tools/build_refs.py` | Own game EN from CASC → `reference-en/units/`; RU from `RU_PACK` → `reference/units/`. | `make refs` | `tests/test_studio_core.py`, `tests/test_run.py` |
| `tools/transcribe.py` | Whisper (mlx-whisper) transcription of RU references → `data/local/transcripts-*.json`. | `make transcribe` | no test (needs mlx-whisper) |
| `tools/split_transcripts.py` | Split originals: texts to gitignored `data/local/`, durations only in tracked `data/transcripts-*.json` (ADR 0005). | `make transcripts-local` | `tests/test_split_transcripts.py` |
| `tools/check_glyphs.py` | Check that TTF fonts cover every character in `fdf_strings.py` extract JSON (needs fonttools). | `.venv/bin/python -I tools/check_glyphs.py FONT… STRINGS.json…` | no test |

## Launcher

Package `tools/launcher/`; HTTP contract in `docs/plans/launcher.md`. Tests share `tests/launcher_fakes.py` (fake game, upstream, skins).

| File | Purpose | Run | Tests |
|---|---|---|---|
| `tools/launcher/app.py` | `main(argv)`: modes (window, browser, `--no-window`, `--smoke`), single instance, lifetime. | `make launcher`; `.venv/bin/python -I tools/run.py launcher [--no-window] [--port N] [--smoke]` | `tests/test_launcher_system.py` |
| `tools/launcher/server.py`, `tools/launcher/api.py` | Loopback HTTP server (Host/Origin/`X-Launcher` checks, static files, `/api/alive`) and the route table. | via app | `tests/test_launcher_api.py` |
| `tools/launcher/service.py`, `tools/launcher/skins_svc.py` | State, refusals and actions behind the routes; the skins part. | via api | `tests/test_launcher_api.py` |
| `tools/launcher/unfinished.py` | Marker of a game write that was cut off (power loss, crash): the page offers to finish or undo it. | via service | `tests/test_launcher_install.py` |
| `tools/launcher/jobs.py` | One background job at a time: progress, cancel, `ready` plans. | via service | `tests/test_launcher_api.py`, `tests/test_launcher_install.py` |
| `tools/launcher/install.py`, `tools/launcher/downloads.py` | Plan/apply/uninstall over `install_pack`, `install_voices`, `skins`; MB progress and cancel of the text download. | via service | `tests/test_launcher_install.py` |
| `tools/launcher/game.py`, `tools/launcher/system.py` | Game flavor, write probe, running process; OS actions («Allow Local Files», launch, administrator rights). | via service | `tests/test_launcher_system.py` |
| `tools/launcher/window.py`, `tools/launcher/dialogs.py` | pywebview window with its close question; file dialogs without pywebview. | via app | `tests/test_launcher_system.py` |
| `tools/launcher/studio_ctl.py`, `tools/launcher/instance.py`, `tools/launcher/errors.py` | Studio in the same process and the originals job; lock file of the running launcher; exceptions → Ukrainian text for the player. | via service, app | `tests/test_launcher_system.py` |

## Repo checks

| File | Purpose | Run | Tests |
|---|---|---|---|
| `tools/guard_no_audio.py` | Fails if tracked/indexed files contain audio, game resources, upstream/Blizzard text or secrets. | `make guard`, `.githooks/pre-commit` | `tests/test_guard_no_audio.py` |
| `tools/check_voices.py` | Validate `voices/<author>/` packs: manifest, license, FLAC format, no original audio. | `make check-voices` | `tests/test_voices.py`, `tests/test_guard_no_audio.py` |
| `tools/doctor.py` | Environment report (python 3.11/uv, ffmpeg, node, Chrome) with install hints; runs on system python before setup. | `make doctor` | `tests/test_doctor.py`, `tests/test_windows.py` |
| `tools/jscheck.mjs` | Syntax-check every ES module in `tools/studio/web/js/` and `tools/launcher/web/js/` with `node --check`. | lint step of `.venv/bin/python -I tools/run.py verify` / `check`; `make lint` uses its own node loop | `tests/test_run.py` |

## AI CLI and workers

| File | Purpose | Run | Tests |
|---|---|---|---|
| `tools/ai_cli.py` | Thin wrapper over `tools/aistudio/cli.py`. | `.venv/bin/python -I tools/run.py ai-generate`, `ai-setup`, `ai-status`, `ai-consent`; `make ai-setup`, `make ai-status` | `tests/test_aistudio.py` |
| `tools/ai_voice.py` | Per-unit AI variants through `studio/aigen.py` (separate CLI path, not `tools/aistudio/`); writes `audio/ai/`. | `make ai-voice UNIT=peon [VARIANTS=3]` | `tests/test_ai.py` (pipeline) |
| `tools/ai_engines/fish_worker.py` | Fish S2-Pro worker process in `.venv-fish`: one raw wav per job; spawned by `tools/aistudio/engines/fish.py` and `studio/aigen.py`. | spawned by engines | `tests/test_aistudio.py`, `tests/test_ai.py` |
| `tools/ai_engines/metrics_worker.py` | WavLM x-vector similarity worker in `.venv-fish`; spawned by `studio/aigen.py` and `aistudio/engines/fish.py`. | spawned by aigen | no direct test |
| `tools/ai_engines/sidon_worker.py` | Sidon ONNX denoise worker in `.venv-enhance`; spawned by `tools/aistudio/enhance.py`. | spawned by enhance | `tests/test_enhance.py` |

## Archive, legacy, PoC

| File | Purpose | Run | Tests |
|---|---|---|---|
| `tools/build_uk_maps.py` | Archived (ADR 0008): builds patched melee maps into an output dir only; `--install` is disabled. See `docs/ukrainian-maps.md`. | CLI, no make target | no test |
| `tools/map_translations.py` | Data tables (`NAMES`, `DESCS`, `PLAYERS`) for the archived melee-map build. | — | no test |
| `tools/build_inventory.py` | One-off: builds an inventory CSV (like `data/inventory-units.csv`) from a localization sound tree. | CLI, no make target | no test |
| `tools/gen_poc.py` + `tools/poc_texts.json` | PoC: Ukrainian voice variants (Piper/XTTS) for comparison; texts and transliterations in the JSON. | CLI, no make target | no test |

## Text pack data flow

```text
upstream warcraft-in-ua (gitignored)          data/local/cache/textpack/<commit>/<light|full>/
  └─ textpack.fetch / get_upstream ──────────────────────────────┘
data/targets/<id>.json  +  own game files (casc_read → data/local/cache/own/ FDF template, fonts)
  └─ textpack.build:
       Units/*.txt        hotkey markers → text_overrides.apply → repack_merge.merge (if WC3Patcher in game)
       UI/framedef/*.fdf  build_fdf131 (values upstream, ids/order own FDF; fdf_strings.patch, fdf131 overrides)
       classic/{roc,tft}  target key `campaign_map_rebuild` (1.31): campaign131.build_map, then retarget (menu + script paths)
                          (repack's map or EN original from own-en/CASC + UA wts from upstream; credits skipped);
                          other targets: campaign_translations.patch_map → wc3map
  → data/local/cache/build/<id>/            (build writes only here, never into the game)
check_text_coverage.py  reads build + textpack light/full cache + own-en (CASC)  → data/local/coverage-report.md
contracts.py            reads build, own-en, full cache + textpack/campaign_translations/fdf_strings/wc3map parsers
install_pack.py         load_target → get_upstream → build → lan_forbidden filter → plan/apply (backup in the game)
```

## Pitfalls

- Upstream/Blizzard text never enters git (ADR 0005, ADR 0006); caches live under `data/local/` (gitignored); `make guard` enforces it.
- `textpack.build` writes nothing to the game; `install_pack` is a dry run unless `APPLY=1` (owner's explicit permission, AGENTS.md).
- Coverage and contracts need local caches (built pack, own-en from CASC via PyCASC); contracts fail instead of skipping (`docs/contracts.md`).
- `make install-text` builds the pack and is how `data/local/cache/build/<id>/` gets populated.
- `textpack.py` reads upstream through the GitHub API without a token: GitHub allows 60 unauthenticated requests per hour.
- Classic 1.31 campaign maps are rebuilt from the game's own map; a map that cannot be rebuilt completely (no EN map, any visible
  English string left) is not installed, so the game opens its original. EN containers: the repack's fixed maps in the game's
  `Campaign/` win over CASC (`textpack.en_map_for`). Maps install into `classic/`, not `Campaign/` (`docs/gotchas.md`).
- `make verify` runs only the explicit test groups `CORE_TESTS_A..D` (Makefile, mirrored in `tools/run.py`, checked by `tests/test_run.py`);
  any other `tests/test_*.py` file runs only in `make test` / `make check`.
