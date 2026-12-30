---
name: release-voice-pack
description: Use when publishing your own voice pack to voices/<nick>/ or reviewing someone else's voice-pack PR — covers consent, CC BY 4.0, FLAC format, no Blizzard audio, AI labelling, check-voices and guard.
---

# release-voice-pack

Procedure: **`docs/runbooks/release-voice-pack.md`**; licence — `voices/LICENSE.md`; for people — `docs/CONTRIBUTING.md`.

In short: `make publish-voice AUTHOR=<nick> CONSENT=1` (own voice only) → `make verify` → a PR with changes only in `voices/<nick>/`.
