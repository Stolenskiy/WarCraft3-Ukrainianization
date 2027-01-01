# Contracts

A **contract** is an agreement this project makes (an ADR or an `AGENTS.md` hard boundary). Each row says where it is
written and which test fails when it breaks. Tiers: **S** = synthetic fixtures, runs in `make verify` (≤ 20 s, no Chrome,
no game data); **D** = real data — local built pack + CASC-extracted EN originals, runs in `make contracts`
(`python tools/run.py contracts`, fails — not skips — on missing caches); **M** = manual check, cannot be automated offline.

- Known gaps are **IDs only** (file + section/key + rule, never text) in `tests/contracts_baseline.json`: a new ID fails,
  a fixed ID still in the baseline fails too (shrink it with `.venv/bin/python -I tools/contracts.py baseline`).
- Details for humans (may quote EN/UA): `data/local/contracts-report.md`, gitignored, written by `.venv/bin/python -I tools/contracts.py report`.
- Helpers and the surface registry: `tools/contracts.py`; tests: `tests/test_contracts_synthetic.py` (S) and
  `tests/test_contracts_data.py` (D, skipped by `make verify`/CI when caches are absent).

## Agreements (ADR → contract)

| ADR | Agreement | Test(s) | Tier |
|---|---|---|---|
| 0001 | Studio = Python stdlib + vanilla JS, localhost only, `X-Studio: 1`, files ≤ 300 lines | `test_api_security`, `test_api_rejects_foreign_host_origin_and_bad_length`, `test_studio_files_stay_small`; studio works in Chrome | S + M |
| 0002 | Voice packs: FLAC only, CC BY 4.0, manifest | `check-voices` step of `make verify`, `test_publish_creates_valid_flac_and_manifest`, `test_check_voices_catches_problems` | S |
| 0003 | Own voice only — no actor audio, no cloning | `test_refs_accept_any_own_take_but_never_reference`, `test_publish_skips_originals_and_check_catches_them` | S |
| 0004 | Game folder changes only via installers, with backup; `Mods/` and `Data/` untouched | `test_apply_backup_case_changelog_idempotent_and_rollback`, `test_plan_never_writes_lan_breaking_files`, `test_never_writes_into_mods_or_data`; `game-change` skill for manual writes | S + M |
| 0005 | Original EN/RU transcripts never in git — durations only | `test_blocks_local_dir_and_original_texts_in_tracked_transcripts` | S |
| 0006 | Upstream/Blizzard text never in git (cache only); text pack complete | `test_blocks_upstream_and_blizzard_text`, `test_blocks_renamed_game_text_by_content`, `test_textpack.py`; completeness contract below | S + D |
| 0007 | AI lines CC BY-NC 4.0 and labelled «ШІ»; live lines CC BY 4.0 | `test_publish_marks_ai_lines_with_engine_license`, `test_unknown_engine_defaults_to_nc_and_live_lines_have_no_license`, `test_ai_takes_marked_in_manifest` | S |
| 0008 | LAN play with any localization keeps working — client-side files only | `test_lan_forbidden_paths_adr_0008`, `test_plan_never_writes_lan_breaking_files`, `test_lan_install_is_client_side_only`; 2 clients with different localizations in a LAN game | S + D + M |
| 0009 | Launcher artifact holds only git-tracked files; writes only after the player's click, with backup and undo; skins are textures/models only | `test_launcher_build.py` (allowlist, leaks), `test_launcher_install.py` (plan → apply → uninstall is identical), `test_launcher_api.py` (request protection), `test_skins.py` (filter, rollback, the pinned cliff table); ❓ skins in a LAN game of 2 clients | S + M |

## Text-pack contracts

| Contract | Checked by | Tier |
|---|---|---|
| Completeness per enumerated surface, RoC/TFT split, ratchet vs baseline (incl. campaignstrings, `_balance`, credits maps) | `test_completeness_ratchet`, `test_surfaces_lock_roc_tft_split` | D + S |
| Quality: no `ё ы э ъ` / Russian words; `|c…|r` balanced; `%s`/`%d` identical to EN; not unexpectedly empty; Latin remnants in UA map strings tracked | `test_quality_ratchet`, `test_quality_rules` | D + S |
| Hotkeys: `Hotkey`/`Researchhotkey`/`Unhotkey` equal EN; every Tip piece shows its key's `|cffffcc00K|r` marker; Tip level count equals EN (`test_tip_level_count_must_match_en`); `Requires`/`Order*`/`DependencyOr`/`Globalsound` and numeric fields unchanged | `test_hotkeys_ratchet`, `test_hotkey_value_changed_is_flagged`, `test_engine_fields_unchanged`, `test_engine_keys_and_numbers_unchanged_pass` | D + S |
| FDF menus keep the 1.31 EN template ids/order (Reforged FDF breaks 1.31 menus) | `test_fdf_structure_keeps_131_template`, `test_fdf_structure_matches_template` | D + S |
| Campaign maps use our own WTS parser (comments between `STRING n` and `{`; credits maps counted separately) | `test_parse_wts_keeps_blocks_with_comments_between_id_and_brace` | S + D |
| Docs drift: every ADR has a row here; every test named here exists | `test_every_adr_has_contract_entry`, `test_contracts_doc_exists_and_lists_run_commands` | S |

Known gaps today (baseline = 3583 completeness IDs, 19 quality, 0 hotkeys): `UI/triggerstrings.txt`, `UI/worldeditgamestrings.txt`
and `_balance` mods are largely untranslated; credits maps stay original by policy; `UI/campaignstrings*.txt` keep only engine ids
(`Background`, `AmbientSound`) and `UI/machelpstrings.txt` only key-cap labels; Latin remnants kept on purpose in 19 map strings
(a designer's name, the TAB key, Battle.net/URL, 16 internal `COP` labels not referenced by `war3map.j`).

## How to extend

| Want to | Do |
|---|---|
| Add an agreement | Write/extend the ADR in `docs/decisions/`, add a row above (its number must appear), add a test (`test_contracts_synthetic.py` if a fixture can express it) |
| Add a translated surface | Add one `Surface(...)` row to `SURFACES` in `tools/contracts.py` (+ loader kind in `_surface_completeness` for a new format); run `.venv/bin/python -I tools/contracts.py baseline` |
| Add a quality rule | Add the check in `quality_rules()` (or `latin_remnants()`), a row in `test_quality_rules`; rerun the baseline |
| Add a hotkey pair / engine key | `textpack.PAIRS` / `HOTKEY_KEYS` / `ENGINE_KEYS` in `tools/contracts.py`; fixtures in the synthetic tests |
| Add a LAN rule | ADR 0008 + `install_pack.LAN_FORBIDDEN` (single source) and `LAN_ALLOWED_PREFIXES`; both ADR tests and the data test pick it up |
| Fix a known gap | Run `make contracts`: it names fixed IDs; run `.venv/bin/python -I tools/contracts.py baseline`; commit the baseline diff with the fix |
