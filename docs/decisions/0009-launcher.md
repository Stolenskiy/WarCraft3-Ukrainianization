# 0009. Player launcher: a packaged desktop app over the existing tools

Status: accepted (2027-01-01, owner's request: an artifact a friend can run anywhere, not code)

## Context
Installing needs Python 3.11, git, ffmpeg and a terminal. Players do not have them. Windows users are the most likely audience.

## Decision
- PyInstaller (folder build, no one-file unpacking) packs the interpreter and the git-tracked sources. `tools/launcher/` wraps the existing installers, `tools/skins.py` is new.
- `pywebview` gives a native window and folder dialogs. It is a build dependency in `packaging/launcher/requirements.txt`; running from the repo needs no
  new packages and falls back to the browser. This is the reasoned exception ADR 0001 asks for.
- `ffmpeg` is shipped as a separate binary with its licence notice: voice packs are FLAC and the studio needs it.
- The artifact contains only git-tracked files. Upstream text has no licence (ADR 0006), so the app downloads it on the player's computer.
- Every write into the game keeps the existing guarantees: plan, explicit click, backup, manifest, undo. The player's click in their own launcher is the permission;
  agents still need the owner's permission for the owner's game folder (ADR 0004).
- Skins: textures and models only (`.blp .dds .tga .mdx .mdl`), off by default, enabled after the player confirms a network-play warning.
  ADR 0008 paths stay forbidden. ❓ Skins are not tested in a LAN game of two clients; the warning stays until they are.
- Artifacts are not signed: macOS and Windows show a warning on first start; the install guide explains it.

## Consequences
- Windows artifacts are built and smoke-tested only in CI (`.github/workflows/launcher.yml`).
- New data files read through `WC3UA_ROOT` must be added to the seeding list in `packaging/launcher/entry.py`.
