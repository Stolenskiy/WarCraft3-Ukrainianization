# Runbook: a new source of lines (catalog)

Examples: campaign missions, buildings, neutral units. A new **unit race** needs no new class: data plus one line in `UNIT_RACES` (below).

## New unit race
1. References: `reference/units/<race>/<unit>/*.wav` (`make refs`; local, not in git).
2. Texts: durations in the tracked `data/transcripts-<race>-<unit>.json`, transcripts in gitignored `data/local/` (`make transcribe` / `tools/transcribe.py`; ADR 0005); voice bible sheets — `docs/voice-bible/<race>.md`.
3. If the race is not in `UNIT_RACES` (`tools/studio/catalog.py`) — add one line. EQ presets — `tools/studio/eq_presets.json`
   (`<race>-<unit>`; `tests/test_eq.py` checks them).

## New source (catalog class)
1. In `tools/studio/catalog.py` — a class like `UnitCatalog`: `id`, `title`, `available()`, `groups() -> list[Group]`,
   `lines(gid) -> list[Line]`. Be exact with `Line.game_rel` (the path in the game root) and `Line.id` (unique within the group).
2. Add it to `all_catalogs()`.
3. Constraints: the take format is shared (`paths.py`: WAV 22050 mono); `/api/open-dir` uses the folder of the group's first line.
4. Test in `tests/test_studio_core.py` (the catalog appears, lines load); fixtures — `tests/conftest.py` (synthetic, no game audio).
5. `make verify`; terms — `docs/GLOSSARY.md`; description — the «Розширення» section in `tools/studio/README.md`.
