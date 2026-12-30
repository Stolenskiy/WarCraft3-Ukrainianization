---
name: add-processing-step
description: Use when adding or changing an audio processing step applied to takes before they go into the game (ffmpeg filter chain in svc/export.py _export_filters, proc.py, settings toggle, Як у грі preview parity).
---

# add-processing-step

Procedure: **`docs/runbooks/add-processing-step.md`**; chain table — `tools/studio/README.md`.

In short: one chain, `_export_filters` in `tools/studio/svc/export.py` (loudness last); route — `tools/studio/routes/process.py`; test in `tests/test_studio_proc.py`; a row in the README table; API in the `server.py` docstring. Then `make verify`.
