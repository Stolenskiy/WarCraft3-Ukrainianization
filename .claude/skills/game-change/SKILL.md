---
name: game-change
description: Use before any write to the installed game folder (resolved by tools/gameconf.py, e.g. /Applications/Warcraft III Classic) — installing approved voice files from game-files/, UI fdf/fonts, campaign maps (classic/), txt, copying, replacing or symlinking. Safe procedure covering backup, change log, symlink pitfalls, verification and rollback.
---

# Changing files in the game folder

Game root `$G` = the path on the `Тека гри:` line of `make game-root` (`tools/gameconf.py`; never hardcode it). Before any write, ask
the user (external, hard-to-reverse action) unless they explicitly allowed it in this session. Prefer the
automated paths — `make install-text` / `make install` (campaign maps only with `FULL=1 REF=<tested_ref from data/targets/classic-1.31.json>`) / `make install-voices` (dry run first, backup, rollback).

## Forbidden
- Writing into `$G/Data/` (CASC), `$G/Mods/**` (also **through symlinks**), `$G/Maps/`, any other map except single-player campaign ones in `classic/(roc|tft)/`, where only text fields and the next-mission path may differ from the game's own map (`write_check` tests only the path, not the content, so install maps through `make`; why not `Campaign/` — `docs/runbooks/translate-campaign-missions.md`); changing gameplay data/scripts (ADR 0008: LAN play).
- Deleting files we did not create (except the step-2 symlink materialization: link backed up, restored on
  uninstall). Rollback only from our own backup.

## Manual procedure (only when no make target covers the change)
1. **Change name:** `<short-description>-<YYYYMMDD>` → folder `$G/Backups/<name>/`.
2. **Plan:** relative paths to create/replace; check each (realpath through symlinks such as `Units/orc/<unit>`,
   not in `Mods/`/`Data/`, ADR 0008 via `lan_forbidden`) — OK or STOP with the reason:
   `.venv/bin/python -I -c "import sys;sys.path.insert(0,'tools');import install_pack as p;print(p.write_check(sys.argv[1]))" "<rel>"` (Windows: `<venv>/Scripts/python.exe -I`)
   `STOP` on unit voices: `$G/Units/orc/<unit>` is usually a symlink into `Mods/Reforged Models/...`.
   `tools/install_voices.py` handles this (`make install-voices APPLY=1` or the studio's «Встановити в гру»):
   materialization = `unlink` the symlink → real folder with absolute symlinks to every entry of the target
   (as in `Units/orc/peon`) → our wav as a regular file; `manifest.json` stores the link path and `readlink`;
   `--uninstall` removes the folder (if it holds only our symlinks) and restores the same `readlink`.
   By hand: back up the link **as a link** (`cp -P`, log its relative `readlink`), remove it, create a real
   folder with symlinks to the original target's entries plus our files. Rollback: remove the folder,
   `ln -s <readlink value>` back.
3. **Backup:** copy every file to be overwritten into `$G/Backups/<name>/<rel>` (macOS `ditto` keeps attributes); new files — list.
4. **Apply** (`ditto` / `cp -p`). Check voice format (macOS `afinfo`): `1 ch, 22050 Hz, Int16`.
5. **CHANGE-LOG.txt** in `$G/Backups/<name>/` (log lines in the style of `_changelog` in `tools/install_voices.py`): what the change does,
   BACKED UP (sha256 + path), INSTALLED FILES (sha256), SOURCES, ROLLBACK (exact commands).
   sha256: `shasum -a 256 <file>` (Windows: `certutil -hashfile <file> SHA256`).
6. **Verify:** "Allow Local Files" = 1 (macOS: `defaults read com.blizzard.WarcraftIII "Allow Local Files"`;
   `make doctor` checks it on macOS and Windows); files in place; ask the user to check in game (the agent does not launch the game and cannot see it).
7. **Docs:** state note per `AGENTS.md` «Workflow» (feature branch: `docs/status/`; main: `docs/STATUS.md`); a new pitfall → one line in `docs/gotchas.md`.

## Rollback
Run ROLLBACK from CHANGE-LOG.txt; manual change: check sha256 of restored files against BACKED UP; `make` installs log no original hashes: compare with `originals/` next to the log and report `SKIP` lines. Before the logged `rm -r` fallback, list the folder's files that are not ours, copy them to the backup and get the user's approval.
