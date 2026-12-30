# Runbook: add an AI voice engine

An engine is one file `tools/aistudio/engines/<name>.py` (the registry finds it automatically, `engines.list_engines()`).
Contract — `tools/aistudio/engines/base.py` (`EngineInfo`, `Engine`); reference implementation — `fish.py`; the contract is
proven by tests with fake engines (`tests/test_aistudio.py`: `FakeEngine`, `FakeCloud`).

1. **Metadata** `info = EngineInfo(name, title, kind="local"|"cloud", license, license_url, commercial, languages, supports, cost_note,
   requirements, output_license)`. `supports` is a subset of `text_override, style, ref_takes, variability, seed`; anything else the UI
   disables with the tooltip «двигун не підтримує цей параметр» (`map_params` returns the unsupported ones; they are not dropped silently).
   `output_license` — the licence of AI lines in packs: only `CC BY-NC 4.0` or `CC BY 4.0`; if unsure, leave NC (ADR 0007).
2. **`status()`** — fast, without network or heavy imports: `ready | missing_model | missing_key | missing_env` + `detail`.
3. **`generate(jobs, raws, log)`** — `jobs` are `studio.aigen.Job` (text, seed, temperature, top_p, refs[{audio,text}], max_new);
   write the raw wav to `raws[i]` (the pipeline normalizes the game format and loudness), call `log({"out": …})` after each file.
   `cancel()` must really stop the work (for a subprocess — `engines/procrun.WorkerRunner`, for HTTP — aborting the request) and `generate` raises `Cancelled`.
4. **Cloud engine** (`kind="cloud"`): the key only via `config.api_key(name, "ENV_VAR")` (env or `data/local/settings.json`, never in git;
   `make guard` catches keys in committed files); `check_ready()` already requires explicit consent
   `config.upload_consent(name)` (own takes go to a third party); `warnings()` — cost, limits, privacy.
   References are own takes only (`refs.py` guarantees this before the engine is called). The result has the same format and metadata (`engine`, `license`).
5. **Test**: a dummy engine behaves to the contract (`list_engines`, `map_params`, `status`, consent, licence); no real models or network in tests.
6. Docs: the UI reads everything from `list_engines()`, so no UI docs change. A licence freer than NC needs a new ADR.

Forbidden: engines with actor voices, cloning someone else's voice, `reference*/` as a reference, publishing without the «ШІ» label.
