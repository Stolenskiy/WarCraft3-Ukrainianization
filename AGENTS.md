# AGENTS.md — wc3-ua-voice

Fan-made, non-commercial Ukrainian localization of Warcraft III, mainly Classic 1.31 (developed on macOS; Windows/Linux/Docker supported,
Reforged/legacy text targets experimental): text UI plus a voice-over
studio (`tools/studio/`, stdlib + vanilla JS) where people record lines with their OWN voice. Quality target: «дубляж, що захоплює дух».
Talk to the owner in the language they write in (Ukrainian). Agent-facing files (this file, skills, runbooks, ADRs, briefs) are written
in English when created or edited; player-facing docs (README, install guides, voice bible) stay Ukrainian. Code comments, docstrings, CLI texts and commit messages keep their current language. First read `docs/STATUS.md`.

## Setup and verify (Python is always the venv one with `-I`: `.venv/bin/python -I`; Windows `.venv/Scripts/python.exe -I`)
- `make doctor` — what is missing (python 3.11/uv, ffmpeg, node, Chrome). `make setup-dev` — venv + dev deps (enough for verify).
- `make setup-refs` — PyCASC for `make refs` (game originals). `make setup` — both, plus `make hooks` (git pre-commit: guard + ruff).
- `make verify` — lint + guard + check-voices + core tests, ≤ 20 s, no Chrome: run before every commit.
- `make check` — exactly what CI runs (verify + e2e in Chrome + coverage ratchet). `make studio` — studio on :8765.
- `make contracts` — text-pack contracts on real local caches (RoC/TFT gaps, quality, hotkeys, LAN); fails if caches are missing.
- Tests never need the game: synthetic fixtures in `tests/conftest.py`.

## Task map (read only what the task needs, do not scan the repo)
| Task | Where |
|---|---|
| Studio architecture, data, extension points, pitfalls | `tools/studio/README.md` |
| New processing step (ffmpeg chain) | `docs/runbooks/add-processing-step.md` → `tools/studio/svc/export.py` |
| New UI button / panel / feature | `tools/studio/web/js/<feature>.js` (entry `main.js`), `web/css/<feature>.css`; README «Modules». Header/split menu `header.js`, EQ editor `eq-editor.js`, voice card `voice-card.js`, game folder field `gameroot.js` |
| New API route / Service action | `tools/studio/routes/<feature>.py` (`@route`) → `svc/<theme>.py` |
| New line source / catalog (campaign, races) | `docs/runbooks/add-catalog.md` |
| Studio UI test (Chrome, fake mic) | `docs/runbooks/studio-e2e-test.md` |
| Publish / review a community voice pack | `docs/runbooks/release-voice-pack.md`, `docs/CONTRIBUTING.md` |
| Campaign missions (RoC/TFT map text, paths, map archives) | `docs/runbooks/translate-campaign-missions.md` — read before changing anything there |
| ANY write into the game folder | `.claude/skills/game-change/SKILL.md` |
| AI voice studio backend (queue, engines, cleanup) / add an AI engine | `tools/aistudio/README.md`, `docs/runbooks/add-ai-engine.md` |
| Terms UA ↔ code (дубль=take, репліка=line…) | `docs/GLOSSARY.md` |
| Expensive-to-rediscover facts (CASC, symlinks, Whisper, macOS) | `docs/gotchas.md` |
| Character, texts, voice bible | `docs/voice-bible/README.md` |
| Why things are the way they are | `docs/decisions/` (ADRs) |
| Feature backlog: in progress / planned / ideas | `docs/ROADMAP.md` |
| Every doc with its status (current, plan done/active, historical report) | `docs/README.md` |
| Local install, install guides; history of the 1.31 menus pack and melee maps | `docs/install-local.md`, `docs/install/`; history — `docs/README.md` |
| Any script in `tools/*.py` (text pack pipeline, campaign/map translations, coverage, installers, originals, checks) and its test | `tools/README.md` |
| Text pack (upstream cache, hotkeys, FDF 1.31), targets, `run.py install` | `tools/README.md` (data flow), `docs/decisions/0006-text-pack-sourcing.md`, `data/targets/`, `docs/install/` |
| Contracts: agreement → test map, how to extend, known gaps | `docs/contracts.md`, `tools/contracts.py`, `tests/test_contracts_*.py` |
| Why/how the studio was split into modules | `docs/plans/modularize-studio.md` (done) |
| Game path (`tools/gameconf.py`), cross-platform CLI (`tools/run.py`), Docker, UI hook | `docs/plans/game-path-ui.md` (UI done: `routes/gameroot.py`, `web/js/gameroot.js`), `docs/install-local.md` |

## Hard boundaries
- Game folder (resolved by `tools/gameconf.py`: `WC3_GAME_ROOT` > `data/local/settings.json` > autodetect): only via `make install-voices` / `make install-text` / `make install` (dry run by default; `APPLY=1` only with the
  owner's explicit permission this session) and the `game-change` procedure. Never touch `Data/` or `Mods/`; delete nothing we did not create (symlink materialization in `game-change` is restored on uninstall).
- LAN play with players of any localization must keep working: localize client-side only (strings, FDF, fonts, captions, voice,
  single-player campaign maps: text fields and the next-mission path only). Never write to the game's `Maps/` or change its gameplay data/scripts (e.g. `*.slk`, `*func.txt`, `*.j`, `*.ai`) — ADR 0008.
- Never commit game or proprietary audio, `reference*/`, `audio/`, `models/`, `game-files/`, `backups/`, `data/studio/`, `.env*`,
  `.venv`. No `git add -f`, no blind `git add -A`. Only FLAC voice packs in `voices/<author>/` are allowed (`make guard` enforces it).
- Upstream text (warcraft-in-ua, no licence) and Blizzard text/fonts/FDF never go into git: cache is `data/local/cache/` (ADR 0006; `make guard`).
- Original Blizzard line texts (RU/EN transcripts) never go into git: they live in gitignored `data/local/` (ADR 0005); tracked `data/transcripts-*.json` hold durations only (`make guard`).
- Commit author = the repo-local git config (personal email). Never write an email address or real name into files, commits or PRs.
  No attribution lines (no «Co-Authored-By», no «Generated with»). Push only with `git push origin`; never force-push main.
- Never edit `.claude/settings.json` and never propose changes to it (owner's rule). Automation goes through git hooks, CI, make targets.
- Clone only your own voice. No actor voices, no local TTS «for a try» (see `docs/decisions/0003-*`).
- AI voice (`tools/aistudio/`): references are only the user's own takes under `audio/self-recorded/<catalog>/` (any own take, user's choice; default = approved) —
  never `reference*/` or actor audio (`refs.py`, tested); generation needs `ai_consent` («це мій власний голос»); every AI output is labelled «ШІ».
  Cloud engines: API keys only in `data/local/settings.json`/env (`make guard` blocks keys), explicit per-engine upload consent.
- Licences: live recordings in voice packs CC BY 4.0; AI lines CC BY-NC 4.0 (`"ai": true, "license", "engine"` in manifest; engine metadata decides, unknown = NC) — ADR 0007.
- No new dependencies without need: studio = stdlib + ffmpeg, UI = vanilla JS, no build step.

## Workflow
- Cross-platform (macOS/Windows/Linux/Docker): never hardcode a game path (use `gameconf`), no `/tmp`, `open`, `os.symlink` or `.venv/bin` assumptions
  outside `tools/run.py`/`opener.py`; open text files with `encoding="utf-8"`; every `make` target has a `python tools/run.py` equivalent.
- New behaviour → test next to it (`tests/`). `fail_under` in `pyproject.toml` only goes up (CI ratchet; current value in `pyproject.toml`).
- Deferred or promised-for-later feature → add it to `docs/ROADMAP.md`; started → «У роботі»; merged → «Нещодавно зроблено».
- End of a session that changes state: on main update `docs/STATUS.md` (≤ 40 lines; decisions section is not revisited without the owner);
  on a feature branch update its `docs/status/<branch>.md` note instead, folded into `STATUS.md` by the merge (see «Parallel work»).
- Doc drift is tested (`tests/test_docs_sync.py`): new API route → server docstring + `tools/studio/README.md`; new make target → keep it real.
- Cheap and fast: read by the map, review inline, use sub-agents only for fully specified weaker tasks.

## Parallel work
- One git worktree + branch per feature (`git worktree add ../wc3-wt-<name> -b feat/<name>`); never edit another worktree's files.
- Keep a per-branch note in `docs/status/<branch>.md` (what is done / next / risks); it is folded into `docs/STATUS.md` at merge time.
- Studio is modular (no file > 300 lines, guarded by `tests/test_docs_sync.py`): one feature = one module in `web/js/`, `web/css/`, `routes/`, `svc/` —
  parallel agents rarely touch the same file; hot spots are `web/js/card.js`, `web/js/main.js`, `svc/export.py`. Rebase on main before merging.
- PR checklist: `.github/pull_request_template.md`. Agent-authored PRs: `docs/CONTRIBUTING.md` → «Для AI-агентів».
