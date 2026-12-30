# Runbook: publishing / reviewing a voice pack

Pack: `voices/<nick>/{voice.json, manifest.json, [LICENSE.md], units/<race>/<unit>/<file>.flac}` (live recordings CC BY 4.0; AI lines take their engine's licence, CC BY-NC 4.0 if unknown; `voices/LICENSE.md`, ADR 0007).

## Author
1. Approve takes in the studio → «Голоси спільноти» → «Опублікувати», or `make publish-voice AUTHOR=<nick> CONSENT=1`
   (own voice only; the publisher does not run git and does not take the game originals).
2. `make verify` (guard + `check-voices` + tests); the publisher prints the git commands: branch `voices/<nick>`, `git add voices/<nick>`, PR.
3. AI lines are marked `"ai": true` and carry `"engine"` and `"license"` = that engine's licence (CC BY-NC 4.0 for an unknown engine); the publisher sets them and `check-voices` requires them to match; no emails/contacts (nickname only).

## Reviewing someone else's PR
- Only `voices/<nick>/` of the PR author changed; `make check-voices` and `make guard` are green (CI does the same).
- `voice.json`: `license` = CC BY 4.0, `consent: true` (+ `ai_license` if there are `ai` entries), `id` = folder name. FLAC 22050 Hz mono 16 bit, ≤ 1 MB, listed in `manifest.json` (sha256).
- The line exists in `data/inventory-units.csv`; the FLAC does not match the original (`check_voices` rejects it if `.originals.json` is present locally).
- Spot-check by ear: the voice is the same author throughout; no other people's voices and no Blizzard originals.
- Size ≈ 60 MB per author in plain git (ADR 0002); many packs → Git LFS/Releases — the owner's decision.
