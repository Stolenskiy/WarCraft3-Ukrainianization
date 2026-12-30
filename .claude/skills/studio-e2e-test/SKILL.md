---
name: studio-e2e-test
description: Use when writing or debugging a browser (UI) test for the recording studio — playwright with real Chrome and a fake microphone, screenshot path, console-error checks, skip rules.
---

# studio-e2e-test

Procedure: **`docs/runbooks/studio-e2e-test.md`**; file — `tests/test_studio_e2e.py`.

In short: `.venv/bin/python -I -m pytest -q -s tests/test_studio_e2e.py -k <name>`; `make doctor` checks Chrome; without Chrome local runs skip, CI fails.
