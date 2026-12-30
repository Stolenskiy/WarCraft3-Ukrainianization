# Runbook: studio UI test (Chrome, fake microphone)

File: `tests/test_studio_e2e.py` (playwright + real Chrome, `--use-fake-device-for-media-stream`). Runs in `make test` / `make check`
(not in `make verify`). Needs: Google Chrome and playwright (`make setup-dev`; `make doctor`).

1. The `page` fixture starts the studio server on a free port over a temporary `WC3UA_ROOT` with synthetic data (`tests/conftest.py`).
2. A new scenario is a function `test_*(page)`: click by selectors from `index.html` and `web/js/*.js`; JS state only through `window.__studio` (`web/js/main.js`: `S`, `EQ`, `Rec`, `waves`, `cur()`, `playing`, `takeRow`, `clipCheck`…); console errors, `pageerror` and HTTP ≥ 400
   are collected in `page.errors` — check that it is empty.
3. One test: `.venv/bin/python -I -m pytest -q -s tests/test_studio_e2e.py -k <name>`. With `-s` it prints the JS coverage (sum over `/static/js/*`) and the screenshot path;
   `STUDIO_SCREENSHOT=/path/studio.png` — where to save it. The agent cannot run `screencapture` — view the screenshot through this test.
4. Without Chrome, local runs skip; in CI (`CI=1`) they fail.
5. No game audio: recording comes from the fake microphone, originals are sine waves.
6. A UI change → both an e2e test and, if an API was added, a test in `tests/test_studio_core.py`.
