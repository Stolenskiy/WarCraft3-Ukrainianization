# Runbook: verify a change

**Before every commit: `make verify`** (≤ 20 s, no Chrome): ruff over all `tools/*.py` and `tests/`, `node --check` for every
`web/js/*.js`, `make guard`, `make check-voices`, fast tests (core, API, processing, voices, guard, doc drift).
Before a push / for studio changes: `make check` — exactly what CI runs (+ e2e in Chrome, coverage ≥ `fail_under`).

Text contracts: `make contracts` (≡ `python tools/run.py contracts`) — RoC/TFT summary and ratchet tests on the real local
caches (fails, does not skip, without them); the synthetic tier is part of `make verify`. Agreements and how to extend: `docs/contracts.md`.

## Missing environment
`make doctor` shows what is missing, with hints (python 3.11/uv, ffmpeg, node, Chrome). `make setup-dev` is enough for verify;
`make setup-refs` (PyCASC) only for `make refs`. `make hooks` — pre-commit (guard + ruff).

## Failure triage
| Fails | What to do |
|---|---|
| `ruff` | `.venv/bin/ruff check . --fix`, fix the rest by hand (file:line in the output) |
| `node --check` | syntax of the `tools/studio/web/js/*.js` modules (`node --input-type=module --check`) |
| `guard` | audio/secret/game folder got into git: `git rm --cached <file>`; only FLAC in `voices/<nick>/` is allowed |
| `check-voices` | the error names the file and the rule (format, manifest, game original, extra file) |
| `tests/test_docs_sync.py` | drift: a route (`@route` in `routes/*.py`) missing from the `server.py` docstring / `tools/studio/README.md`; make targets and paths in `AGENTS.md`; a studio file > 300 lines; a studio file missing from the README module map |
| `tests/test_module_maps.py`, `tests/test_docs_index.py` | a `tools/*.py` / `tools/aistudio/**` module missing from `tools/README.md` / `tools/aistudio/README.md`; a `docs/**/*.md` missing from `docs/README.md`; a path in those maps that does not exist |
| coverage below the threshold | add a test; `fail_under` in `pyproject.toml` only goes up |
| e2e skip | normal locally without Chrome; an error in CI |
| `make contracts` | new ID in the summary → fix the text or deliberately add it to `tests/contracts_baseline.json` (`.venv/bin/python -I tools/contracts.py baseline`); fixed ID → remove it from the baseline with the same `baseline`; details in `data/local/contracts-report.md` |

One test: `.venv/bin/python -I -m pytest -q tests/test_studio_proc.py -k tempo`.
