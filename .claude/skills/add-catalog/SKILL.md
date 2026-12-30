---
name: add-catalog
description: Use when adding a new source of voice lines to the studio — a new race, campaign missions, buildings or neutral units (a new catalog class in catalog.py, all_catalogs(), fixtures and tests).
---

# add-catalog

Procedure: **`docs/runbooks/add-catalog.md`**; architecture — `tools/studio/README.md` («Розширення»); terms — `docs/GLOSSARY.md`.

In short: a new race is data only plus one line in `UNIT_RACES`; a new source is a class like `UnitCatalog` + `all_catalogs()` + a test. Then `make verify`.
