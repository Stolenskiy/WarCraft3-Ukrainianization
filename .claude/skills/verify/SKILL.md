---
name: verify
description: Use when you are about to commit, open a PR or claim a change works — runs make verify (lint, guard, check-voices, core tests, under 20 s) and triages failures; falls back to make doctor if the environment is incomplete.
---

# verify

Procedure: **`docs/runbooks/verify.md`** (single source; not duplicated here).

1. `make verify` before every commit; `make check` before a push or for studio changes (same as CI).
2. Missing tools → `make doctor`, then `make setup-dev`.
3. Failures — by the triage table in the runbook. `fail_under` only goes up.
