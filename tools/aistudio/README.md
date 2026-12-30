# AI studio backend (`tools/aistudio/`)

Pure-Python backend behind the studio's AI features: generation parameters, own-take references, job queues, settings,
pluggable engines, audio enhancement. No HTTP here: `tools/studio/routes/` call the `AiStudio` facade. Studio map:
`tools/studio/README.md`. Original wiring plan: `docs/plans/ai-studio-ui.md`.

## Modules

| File | Role |
|---|---|
| `tools/aistudio/api.py` | Facade `AiStudio(svc)`: status/engines/consent/refs/submit/again/based_on/jobs/cancel/events and draft calls; returns JSON-ready dicts. Holds one `JobQueue` and one `Drafts`. |
| `tools/aistudio/config.py` | Settings in `data/local/settings.json`: `ai_consent`, `ai_license_accepted`, `ai_engines.<name>.{upload_consent, api_key}`, `ai.fish_*`; env overrides for Fish paths; consent and API-key helpers. |
| `tools/aistudio/params.py` | `GenParams` (text_override, style, ref_takes, variability, seed, n, engine): validation, `schema()` for the UI, sampling, seeds. |
| `tools/aistudio/refs.py` | Chooses and validates voice references (own takes only, enforced in code), resolves them into temp wavs, lists candidates for the UI. |
| `tools/aistudio/jobs.py` | `JobQueue`: FIFO, one worker at a time, job files under `audio/ai/.jobs/`, `gpu.lock`, events, retries, cancel, restart recovery, ETA hookup. |
| `tools/aistudio/draft.py` | `Drafts`: "AI draft" for a unit/race — submits one queue job per missing line with `draft = {batch, approve}`; optional auto-adopt/approve. |
| `tools/aistudio/eta.py` | `Timing`: moving averages of load/per-variant/metrics seconds learned from worker messages; `annotate()` adds ETA to job dicts. |
| `tools/aistudio/setup.py` | Fish S2-Pro install/status: `.venv-fish`, fish-speech clone under tools/ (gitignored), weights in `models/fish-s2-pro`, license acceptance, weight verification. |
| `tools/aistudio/enhance.py` | Sidon ONNX cleanup: `status()`, `setup()`, `finish()` (loudness + game format via ffmpeg), calls `sidon_worker.py` through `WorkerRunner`. |
| `tools/aistudio/enhance_jobs.py` | `EnhanceQueue`: in-memory queue and background thread, jobs `clean` and `setup`, progress, ETA, cancel. |
| `tools/aistudio/cli.py` | CLI `ai-generate` / `ai-setup` / `ai-status` / `ai-consent` (entered through `tools/ai_cli.py`). |
| `tools/aistudio/engines/__init__.py` | Engine registry: discovers `Engine` subclasses in `engines/*.py`; `list_engines`, `get_engine`, `output_license`, `load_errors`. |
| `tools/aistudio/engines/base.py` | `Engine` / `EngineInfo` contract, `EngineError`, `Cancelled`, `check_ready()` (consent, key, cloud upload consent). |
| `tools/aistudio/engines/fish.py` | Fish S2-Pro local engine; runs `fish_worker.py` in `.venv-fish` via `WorkerRunner`. |
| `tools/aistudio/engines/procrun.py` | `WorkerRunner`: JSON-spec subprocess, JSONL stdout to a callback; `cancel()` kills the process. |
| `tools/aistudio/requirements-fish.txt`, `tools/aistudio/requirements-enhance.txt` | Pinned dependencies installed into `.venv-fish` and `.venv-enhance` by `ai-setup` / `enhance-setup`. |

## Request flow

```text
tools/studio/routes/aistudio.py  (/api/ai/*)          studio(svc): one AiStudio per Service, created lazily;
        │                                             resumes a persisted non-terminal queue; start() after submit/generate/again/draft
        ▼
api.py AiStudio ─ params.py / refs.py ─► jobs.py JobQueue.submit (persisted) ─► background thread _loop
        │                                                                              ▼ _execute
        │                        require_consent → engine.check_ready → map_params → refs.resolve
        │                        → engine.generate (fish.py → WorkerRunner → fish_worker.py in .venv-fish)
        │                        → studio/aigen.postprocess → audio/ai/<cid>/<gid>/<stem>.ai<k>.wav + sidecar .json
        │                        → studio/aigen.fill_metrics (CER/similarity) → studio/aifit.rank → job done
        ▼
tools/studio/routes/enhance.py (/api/enhance/*) → EnhanceQueue (created lazily in the route, thread starts on submit)
        → enhance.paths() + WorkerRunner → sidon_worker.py in .venv-enhance → enhance.finish
        → svc.add_enhanced_take: new take, source "enhanced", original untouched
```

Studio side (outside this package): `tools/studio/routes/aistudio.py` (`studio()`: creates `AiStudio` lazily and resumes a persisted queue), `tools/studio/svc/ai_svc.py` (adopt/auto-pick/discard only), `tools/studio/svc/enhance_svc.py` (cleaned take), `tools/studio/aigen.py` (workers, post-processing for the separate `tools/ai_voice.py` path).

## Data on disk

| What | Where |
|---|---|
| Settings (consent, license dates, engine keys/upload consent, Fish paths) | `data/local/settings.json` (gitignored) |
| Generation jobs (survive restart), GPU lock, timing history | `audio/ai/.jobs/<id>.json`, `audio/ai/.jobs/gpu.lock`, `audio/ai/.jobs/timing.json` |
| Generated variants + sidecars | `audio/ai/<catalog>/<group>/<line-stem>.ai<k>.wav` and `.json` (read via `tools/studio/ai.py`) |
| Fish runtime, repo, weights | `.venv-fish`, fish-speech clone under tools/, `models/fish-s2-pro` (env `WC3_FISH_*` overrides) |
| Sidon runtime and weights | `.venv-enhance`, `models/sidon-onnx` (env `WC3_ENHANCE_*` overrides) |
| Enhancement timing history | `data/studio/enhance-timing.json`; enhance jobs are in memory only |

## Cancellation

Cancel is accepted for queued and running jobs. A queued job becomes `cancelled` immediately. A running job is added to the queue's
cancel set and the engine's `cancel()` is called, which goes through `WorkerRunner.cancel()` to `kill()` the worker subprocess;
`_execute` raises `Cancelled` at the next check. `EnhanceQueue` mirrors this (`runner.cancel()` on the running job), and `Drafts.cancel()`
cancels all active jobs of a draft batch. Routes: `POST /api/ai/cancel`, `POST /api/enhance/cancel`, `POST /api/ai/draft/cancel`.

Performance reference (smoke test 2026-11-22: Fish, MPS, one short line, n=1): ≈ 4 min including model load and metrics;
CER 0.167, voice similarity 0.80. One GPU job at a time across processes: `run_next` does nothing while another live process holds `.jobs/gpu.lock` (`jobs.py::_acquire`), so CLI `ai-generate` waits for the studio.

## Ethics and licensing invariants

Not repeated here: `tools/aistudio/refs.py` (own-take-only references, enforced in code), "Hard boundaries" in `AGENTS.md`,
ADR 0003 (`docs/decisions/0003-own-voice-only-no-actor-cloning.md`), ADR 0007 (`docs/decisions/0007-ai-lines-license.md`).

## Extending

- New engine: follow `docs/runbooks/add-ai-engine.md`; contract is `tools/aistudio/engines/base.py`, reference `engines/fish.py`;
  the registry picks up `engines/<name>.py` automatically.
- `docs/plans/ai-studio-ui.md` is the original wiring plan: still useful for the route → `AiStudio` method table, parameter
  semantics and UI behaviour; it predates drafts and is not the route source of truth (that is `tools/studio/server.py`
  docstring + `tools/studio/README.md`, checked by `tests/test_docs_sync.py`).
- Tests by area: `tests/test_aistudio.py` (params, refs, engines, cli, queue, lock, persistence), `tests/test_ai_routes.py` (HTTP),
  `tests/test_ai_draft.py`, `tests/test_ai_eta.py`, `tests/test_ai_autofit.py` (auto-pick), `tests/test_enhance.py`,
  and Chrome tests `tests/test_studio_e2e_ai.py`, `tests/test_studio_e2e_draft.py`, `tests/test_studio_e2e_enhance.py`.
