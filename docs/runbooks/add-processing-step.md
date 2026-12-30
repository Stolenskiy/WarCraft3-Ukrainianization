# Runbook: a new audio processing step for the game

Every export (approval, `set_trim`/`set_tempo`, `reexport_group`, «Як у грі») goes through a single chain — a step is added once.

1. **Chain:** `ExportMixin._export_filters` (`tools/studio/svc/export.py`) collects the ffmpeg filters in a strict order
   (manual trim → auto silence trim → denoise → tempo → character voice (pitch/formants) → EQ → character effects (growl/space) → loudness; loudness with a limiter always comes last). Helpers — `tools/studio/proc.py`.
2. **Setting** (if the step can be switched on): a key in `DEFAULT_SETTINGS` (`proc.py`), `Service.set_settings`, a toggle in the «Обробка» tab (`tools/studio/web/js/settings.js`, markup in `tools/studio/web/index.html`).
3. **Take parameter** (if it is per-take, like `tempo`): a field in the take state, a `Service` method (under `self.lock`, a journal entry,
   returns `line_json`), a `@route` in `tools/studio/routes/process.py`, a line in the `server.py` docstring and `tools/studio/README.md`.
4. **«Як у грі» cache:** `Service.preview` (`tools/studio/svc/export.py`) hashes the chain from `_base_filters` plus the loudness toggle, source paths and mtimes; a new filter added there enters the key automatically — confirm with a test.
5. **Tests** in `tests/test_studio_proc.py`: the step's order, that «Як у грі» is byte-for-byte the game file, the API.
6. **Docs:** a row in the step table under «Processing for the game (single chain)» in `tools/studio/README.md`; docstring in `proc.py`.
7. `make verify`; UI button — `docs/runbooks/studio-e2e-test.md`.
