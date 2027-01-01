# Facts that are expensive to rediscover

Moved from CLAUDE.md. Add a new pitfall here as one bullet (with a pointer to the code).

- Game (macOS): `/Applications/Warcraft III Classic`; loose files in the root override CASC ("Allow Local Files"=1, enabled).
- Voices: `Units/<race>/<unit>/<file>.wav` (lowercase), WAV s16 22050 Hz mono. `casc_read` "glues" the folder with a
  name prefix (`heheadhunteryes1.wav`) — the real path includes the folder (`tools/build_refs.py::find`).
- `Units/orc/<unit>` in the game is a symlink into `Mods/Reforged Models/...`; do not write through it; `install_voices`
  materializes such folders itself with rollback (the `game-change` skill).
- Menus: Reforged 2.x fdf break 1.31 — only fdf from the 1.31 RU pack + UA values.
- Original texts (Whisper) — only in `data/local/` (gitignored, ADR 0005); git holds durations only. Without them the studio shows a placeholder (`catalog.py::NO_TEXT`); restore: `make transcripts-local` / `make transcribe`.
- Whisper "hallucinates" on non-speech sounds («Продолжение следует…», «Субтитры … DimaTorzok») — these are not
  watermarks; do not cut the audio (`tools/studio/transcript_clean.py::HALLUCINATION_RE`).
- macOS: `sudo` without a TTY → `osascript … with administrator privileges`; a zip with Cyrillic names → `ditto -x -k`;
  `screencapture` does not work from the agent → check the UI with an e2e test (`make test` prints the screenshot path).
- CASC: `.venv/bin/python -I tools/casc_read.py list "UNITS\\ORC\\"` (the filter is positional; `extract --filter … --out …`).
- PyCASC pulls `requests 2.21` → Python 3.11 only (that is why `make setup-refs` is separate from `setup-dev`).
- Python in this repo is always `.venv/bin/python -I` (`-I` does not add the script folder to `sys.path`: see `sys.path.insert` in tools/).
- Windows/Docker (not verified on a real Windows machine; tests use a mock platform): registry `HKCU\Software\Blizzard Entertainment\Warcraft III` → `Allow Local Files`
  DWORD 1 (sources — `docs/install-local.md`); `os.symlink` needs developer mode/admin (the installer gives a clear error, and folders without symlinks
  work); cp1251/cp1252 console → `run.py` sets `PYTHONUTF8=1`, open files with `encoding="utf-8"`; manifest keys are always `/` (`as_posix`).
- Docker: the studio listens on `STUDIO_BIND=0.0.0.0` only in the container, the port is published outward only as `127.0.0.1:8765:8765`; the Host check requires the host port
  to equal the server port (8765), any other port gives 403. Game symlinks through Docker Desktop bind mounts are unreliable → run `install-voices` on the host.
- Text (ADR 0006): upstream has no licence — only the `data/local/cache/` cache + our conversions. `Hotkey=` in Reforged text has no markup: Classic shows the key only via
  `(|cffffcc00A|r)` in Tip; levels `[|cffffcc00рівень 1|r]` do not count as "already with a key". The 1.31 FDF template and Cyrillic fonts come from the game's own CASC (`_locales/enus|ruru.w3mod`).
- macOS "Allow Local Files" domains: the 1.31 repack — `com.blizzard.WarcraftIII`, Reforged — `com.blizzard.Warcraft III` (with a space); on CI/other file systems the case of names (`OrcUnitStrings.txt`) is kept as in the existing file.
- Upstream catalog: `LIGHT[Interface only]/_retail_/` — brackets break `glob`; use `os.listdir`.
- Cinematic subtitles (1.31): the game shows transmission text only when Options → Sound → Subtitles is on; the 1.31 macOS repack stores prefs in `com.blizzard.Warcraft III Public Test` (`defaults read …` → `"Sound/subtitles" = 0` by default; `com.blizzard.WarcraftIII` holds only "Allow Local Files"). Campaign `war3map.j` never call `ForceCinematicSubtitlesBJ` (0 of 93 EN maps), so the option is the only switch; no file in our text pack affects it.
- Map archives (`tools/wc3map.py::rebuild_map`): an archive our own reader opens may still be unreadable for the game. The hash-table slot comes from
  `mpq_hash(name, TABLE_INDEX)`, not from the stored name hashes (keep the original table); `(listfile)`/`(attributes)` are encrypted with an
  offset-dependent key (moving = re-encrypting). Symptom in 1.31.1: an empty error dialog, then a dark screen. Check with `wc3map.find_block`
  (looks up like the game); independent check — StormLib.
- Loose campaign maps (1.31.1 repack): `Campaign\Prologue01.w3m` opened in English with our map lying in `<game>/Campaign/`, while the rebuilt map under
  `classic\roc\prologue01.w3m` opened in Ukrainian (owner tests 2026-12-31, 2027-01-01). CASC holds `campaign\…` maps and no `classic\…`; that CASC wins for
  maps, unlike for `Units/*.txt`, is the likely reason ❓. Map scripts hard-code `Campaign\…` for the next mission → `campaign131.retarget`.
