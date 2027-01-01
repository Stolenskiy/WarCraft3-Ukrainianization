# 0008. Client-side-only localization: LAN play never breaks

Status: accepted (2026-12-30, owner's requirement); amended 2026-12-31: campaign maps in `Campaign/` allowed (owner's decision);
amended 2027-01-01: one cosmetic cliff table allowed for skins (owner's decision)

## Context
- 203 melee maps with Ukrainian names (`tools/build_uk_maps.py`) used to go into the game's `Maps/`: patched on one PC,
  original on another, and LAN games stopped working (owner's observation; mechanism ❓ — likely a map file mismatch).
- On 2026-12-30 the game's `Maps/` holds only the launcher's `FrozenThrone/Community`. Players of any localization (EN, RU, UA…) play together.

## Decision
Change only what the player sees and hears locally, never anything synchronized between players.

| Allowed (client only) | Forbidden (breaks shared play) |
|---|---|
| strings: `Units/*strings.txt`, `UI/*strings.txt`, `doodads/*strings.txt`, `UI/campaigninfo*.txt` | anything in `Maps/`; any map outside the single-player campaign folders below |
| FDF menu strings, fonts, captions `movies/captions/*.srt`, voice lines | `*.slk`, `*func.txt`, `UI/MiscData.txt`, `UI/MiscGame.txt` |
| single-player campaign maps `Campaign/[FrozenThrone/]` (1.31) and `classic/{roc,tft}` (Reforged layout) — text fields only | scripts `*.j`, `*.ai`, `Scripts/`; engine keys (`Requires`, `Order*`, `Hotkey` codes); balance numbers |

- Melee map names and descriptions stay original; `build_uk_maps.py`/`map_translations.py` are an archive (`--install` exits).
  Bringing them back needs an owner decision and a method that does not change the map file.
- Why `Campaign/`: map scripts open the next mission by the hard-coded path `Campaign\…`; maps elsewhere turn English after a victory.
- Exception: `TerrainArt/CliffTypes.slk` of the Reforged model set, only the exact file pinned by sha256 in `tools/skinpack.py`
  (`CLIFFS`). Compared cell by cell with the 1.31.1 original: only the `texFile` column (texture name) differs. Installed only
  as part of a skin pack, which is off by default and needs the network-play acknowledgement; ❓ not tested in a LAN game yet.
- New folder or file type → check this table; doubt = forbidden until tested in a LAN game of two clients (UA + non-UA).

## Consequences
- `tools/install_pack.py` (`lan_forbidden`) skips forbidden paths with reason "ADR 0008"; tested in `test_install_pack.py`. Melee maps are not needed for the story.
