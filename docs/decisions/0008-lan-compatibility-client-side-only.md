# 0008. Client-side-only localization: LAN play never breaks

Status: accepted (2026-12-30, owner's requirement)

## Context
- 203 melee maps with Ukrainian names (`tools/build_uk_maps.py`) used to go into the game's `Maps/`: patched on one PC,
  original on another, and LAN games stopped working (owner's observation; mechanism ❓ — likely a map file mismatch).
- On 2026-12-30 the game's `Maps/` holds only the launcher's `FrozenThrone/Community`. Players of any localization (EN, RU, UA…) play together.

## Decision
Change only what the player sees and hears locally, never anything synchronized between players.

| Allowed (client only) | Forbidden (breaks shared play) |
|---|---|
| strings: `Units/*strings.txt`, `UI/*strings.txt`, `doodads/*strings.txt`, `UI/campaigninfo*.txt` | anything in `Maps/`; maps outside `classic/{roc,tft}` |
| FDF menu strings, fonts, captions `movies/captions/*.srt`, voice lines | `*.slk`, `*func.txt`, `UI/MiscData.txt`, `UI/MiscGame.txt` |
| campaign maps `classic/{roc,tft}` — text fields only (single player) | scripts `*.j`, `*.ai`, `Scripts/`; engine keys (`Requires`, `Order*`, `Hotkey` codes); balance numbers |

- Melee map names and descriptions stay original; `build_uk_maps.py`/`map_translations.py` are an archive (`--install` exits).
  Bringing them back needs an owner decision and a method that does not change the map file.
- New folder or file type → check this table; doubt = forbidden until tested in a LAN game of two clients (UA + non-UA).

## Consequences
- `tools/install_pack.py` (`lan_forbidden`) skips forbidden paths with reason "ADR 0008"; tested in `test_install_pack.py`.
- Story is translated through campaign maps, captions and string files — melee maps are not needed.
