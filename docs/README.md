# docs/ — index

Agents start at `AGENTS.md`; then `docs/STATUS.md` (state now) and `docs/ROADMAP.md` (backlog).
This index covers every `.md` under `docs/`; `tests/test_docs_index.py` fails if one is missing here or a path here does not exist.
Status: **reference** (current), **runbook**, **ADR**, **plan — active / done**, **historical** (dated report; facts may be stale),
**player-facing (uk)** (Ukrainian). A `(uk)` / `uk` mark on any other row means the file itself is in Ukrainian.

## Reference (current)

| Doc | Status | What it is |
|---|---|---|
| [STATUS.md](STATUS.md) | reference (uk) | Project state now (≤ 40 lines); its decisions section is the owner's |
| [ROADMAP.md](ROADMAP.md) | reference (uk) | Backlog: in progress, planned (P1–P3), ideas, recently done |
| [contracts.md](contracts.md) | reference | ADR → agreement → test map, tiers S/D/M, how to extend, known gaps |
| [gotchas.md](gotchas.md) | reference | Expensive-to-rediscover facts (CASC, symlinks, Whisper, macOS, Docker, text) |
| [GLOSSARY.md](GLOSSARY.md) | reference (uk) | Ukrainian terms ↔ code names (дубль = take, репліка = line …) |
| [character-names.md](character-names.md) | reference (uk) | Ukrainian character names and epithets RoC+TFT: current forms, sources, owner's decisions |
| [maintainers.md](maintainers.md) | reference (uk) | One-time GitHub settings, branch protection, merge process — owner only |
| [status/README.md](status/README.md) | reference (uk) | Convention for per-branch notes in `docs/status/`; no open notes right now |
| [voice-bible/README.md](voice-bible/README.md) | reference (uk) | Voice bible methodology: how each character sounds (single source of truth) |
| [voice-bible/human.md](voice-bible/human.md) | reference (uk) | Alliance characters: palette, manner, lines |
| [voice-bible/nightelf.md](voice-bible/nightelf.md) | reference (uk) | Night elf characters |
| [voice-bible/orc.md](voice-bible/orc.md) | reference (uk) | Horde characters |
| [voice-bible/undead.md](voice-bible/undead.md) | reference (uk) | Undead characters |

## Runbooks

| Doc | Status | What it is |
|---|---|---|
| [runbooks/verify.md](runbooks/verify.md) | runbook | `make verify` / `make check` / `make contracts`, missing environment |
| [runbooks/add-ai-engine.md](runbooks/add-ai-engine.md) | runbook | Add an AI voice engine (one module in `tools/aistudio/engines/`) |
| [runbooks/add-catalog.md](runbooks/add-catalog.md) | runbook | Add a line source / catalog (race, mission, building) |
| [runbooks/add-processing-step.md](runbooks/add-processing-step.md) | runbook | Add an ffmpeg step to the export chain |
| [runbooks/release-voice-pack.md](runbooks/release-voice-pack.md) | runbook | Publish or review a community voice pack |
| [runbooks/translate-campaign-missions.md](runbooks/translate-campaign-missions.md) | runbook | Ukrainian text in RoC/TFT missions: how it works, mistakes already made, checks |
| [runbooks/studio-e2e-test.md](runbooks/studio-e2e-test.md) | runbook | Write/debug a Chrome UI test of the studio |

## ADRs (`docs/decisions/`)

| Doc | Status | Title |
|---|---|---|
| [0001-local-studio-stdlib-vanilla-js.md](decisions/0001-local-studio-stdlib-vanilla-js.md) | ADR — accepted | Local studio: Python stdlib + vanilla JS |
| [0002-voice-packs-flac-plain-git-cc-by.md](decisions/0002-voice-packs-flac-plain-git-cc-by.md) | ADR — accepted | Voice packs: FLAC in plain git, CC BY 4.0 |
| [0003-own-voice-only-no-actor-cloning.md](decisions/0003-own-voice-only-no-actor-cloning.md) | ADR — accepted | Clone only your own voice; no actor voices |
| [0004-game-folder-only-via-install-voices.md](decisions/0004-game-folder-only-via-install-voices.md) | ADR — accepted | Game folder changes only via installers, with backup |
| [0005-transcripts-in-git-proposal.md](decisions/0005-transcripts-in-git-proposal.md) | ADR — accepted (option 3) | Original-line transcripts in git: durations only |
| [0006-text-pack-sourcing.md](decisions/0006-text-pack-sourcing.md) | ADR — accepted | Ukrainian text: source, licence, newest upstream |
| [0007-ai-lines-license.md](decisions/0007-ai-lines-license.md) | ADR — accepted | AI lines CC BY-NC 4.0, live recordings CC BY 4.0 |
| [0008-lan-compatibility-client-side-only.md](decisions/0008-lan-compatibility-client-side-only.md) | ADR — accepted | Client-side-only localization: LAN play never breaks |
| [0009-launcher.md](decisions/0009-launcher.md) | ADR — accepted | Player launcher: packaged desktop app over the existing tools |

## Plans (`docs/plans/`)

| Doc | Status | What it is |
|---|---|---|
| [plans/launcher.md](plans/launcher.md) | plan — active (`feat/launcher`) | Player launcher: layout, HTTP contract, skins interface |
| [plans/full-translation.md](plans/full-translation.md) | plan — active (`feat/full-translation`) | Full RoC + TFT translation, units U0–U9 |
| [plans/ai-studio-ui.md](plans/ai-studio-ui.md) | plan — done, uk (UI done; follow-ups in ROADMAP) | AI generation UI, `/api/ai/*` routes, adopt/auto-pick |
| [plans/game-path-ui.md](plans/game-path-ui.md) | plan — done, uk (`routes/gameroot.py`, `web/js/gameroot.js`) | Game folder field in the studio |
| [plans/modularize-studio.md](plans/modularize-studio.md) | plan — done, uk (history; module map is `tools/studio/README.md`) | Splitting the studio into modules |
| [plans/text-install-ui.md](plans/text-install-ui.md) | plan — done, uk (`routes/textinstall.py`, `web/js/install-text.js`) | Text checkbox in the Install into game dialog |

Known issue with [ukrainian-ui-131.md](ukrainian-ui-131.md): its note on the campaign screen (1.31.1 reads
`UI/campaigninfoclassic.txt`) is contradicted by plan `full-translation.md` unit U0 (owner's in-game test, 2026-12-31):
the campaign screen reads `UI/campaignstrings.txt` from CASC (English), loose `campaigninfoclassic.txt` is not used.

## Historical reports (dated; facts may be stale)

| Doc | Status | What it is / what replaced it |
|---|---|---|
| [integration.md](integration.md) | historical (Nov 2026) | Repack launcher research; install is now `tools/install_pack.py` with guides in `docs/install/`, game path is `tools/gameconf.py` |
| [fix-blank-ui.md](fix-blank-ui.md) | historical (2026-11-21) | Blank 1.31 buttons from Reforged 2.x FDF; fixed by `ukrainian-ui-131.md`, rule now in ADR 0006 and the FDF check in `docs/contracts.md` |
| [improve-and-elevenlabs.md](improve-and-elevenlabs.md) | historical (Nov 2026) | Local TTS evaluation and ElevenLabs outline; now ADR 0007, plan `ai-studio-ui.md`, `runbooks/add-ai-engine.md`; ElevenLabs engine is P1 in `docs/ROADMAP.md` |
| [ukrainian-ui-131.md](ukrainian-ui-131.md) | historical (2026-11-21) | How the 1.31 fdf/fonts pack was built; FDF is now built by `tools/textpack.py` and checked by `docs/contracts.md`; see the known issue above |
| [ukrainian-maps.md](ukrainian-maps.md) | historical, archived (2026-12-30) | Ukrainian melee map names; not installed — maps break LAN (ADR 0008) |

## Player-facing (Ukrainian)

| Doc | Status | What it is |
|---|---|---|
| [CONTRIBUTING.md](CONTRIBUTING.md) | player-facing (uk) | How to contribute, voice packs, «Для AI-агентів» section |
| [install/launcher.md](install/launcher.md) | player-facing (uk) | Launcher app for players: download, first start past Gatekeeper/SmartScreen, data folders, undo and removal |
| [install/classic-1.31.md](install/classic-1.31.md) | player-facing (uk) | Install on Classic 1.31 — supported, tested on the macOS repack |
| [install/reforged.md](install/reforged.md) | player-facing (uk) | Install on Reforged 1.32+ — experimental, untested on a real client |
| [install/legacy.md](install/legacy.md) | player-facing (uk) | Install on classic MPQ clients 1.26–1.29 — experimental, untested |
| [install-local.md](install-local.md) | reference (uk) | Manual install and internals for debugging; current guides are the `docs/install/` files above |

## Images

- [img/studio.png](img/studio.png) — studio screenshot.
