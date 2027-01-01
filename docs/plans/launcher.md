# Launcher: one app a player downloads and clicks

Status: active (branch `feat/launcher`, started 2027-01-01). Decision record: `docs/decisions/0009-launcher.md`.

## Goal
The owner sends a friend one file. The friend has no Python, git, ffmpeg or terminal. They open the app and with buttons:
install the Ukrainian text, campaigns and voice; enable skin packs; open the recording studio and re-voice units; start
the game; undo everything. Target client: Warcraft III Classic 1.31 (`classic-1.31`). Everything else is detected and refused
with an explanation. Artifacts: `macOS .app in a .zip` (arm64, x86_64) and `Windows x64 folder in a .zip` with an `.exe`.

## Shape
```text
packaging/launcher/     build.py, entry.py, spec, requirements, smoke test     (unit BUILD)
.github/workflows/launcher.yml   builds + smoke-tests on real Windows and macOS (unit BUILD)
tools/launcher/         Python backend: app.py (window), server.py, service.py, jobs.py, dialogs.py … (unit CORE)
tools/launcher/web/     index.html, css/*.css, js/*.js, art/*.svg               (unit UI)
tools/skins.py          skin pack engine, no UI, no HTTP                         (unit SKINS)
```
- `tools/launcher/app.py::main(argv) -> int` is the only entry point. Works from the repo too: `python tools/run.py launcher`.
- HTTP on `127.0.0.1:<free port>` in a thread, window on the main thread: `pywebview` (packaged builds only; native window, folder
  and file dialogs). No `pywebview` or no usable web engine → default browser. Repo runtime stays stdlib-only.
- The launcher wraps existing functions (`install_pack`, `install_voices`, `voices`, `textpack`, `gameconf`, `doctor`,
  `install_all`, `studio.server`) in-process. No copied installer logic.
- The studio runs in the same process on its own port and opens in the user's default browser (microphone works there).

## Packaged layout
- Bundle holds the git-tracked sources unpacked with the repo layout: `<bundle>/app/{tools,data,docs/voice-bible,voices,…}`. The frozen binary supplies
  the interpreter, stdlib, PyCASC, pywebview; `ffmpeg` is in `<bundle>/bin`. `__file__`-relative lookups in `tools/` keep working.
- Only files from `git ls-files` go into `app/`. Local gitignored data (game audio, Blizzard text, `data/local`, `data/studio`) must never leak into an artifact.
- Writable data home = `WC3UA_ROOT`, set by `entry.py` before any project import: macOS `~/Library/Application Support/WC3UA`,
  Windows `%LOCALAPPDATA%\WC3UA`. On first start and on version change, `entry.py` copies app-owned resources read through `WC3UA_ROOT`
  (`data/*.csv`, `data/transcripts-*.json`, `docs/voice-bible`, `voices/` …) into it; user data (`data/local`, `data/studio`, `audio`, `game-files`, `skins`) is never touched.
- Child scripts: existing code runs `[sys.executable, "-I", ".../casc_read.py", …]`. In the bundle `sys.executable` is the app, so `entry.py` recognises
  `[-I] [-X utf8] <app>/tools/<script>.py args…` and runs that script with `runpy`. Only scripts inside the bundled `app/tools`.
- Env set by `entry.py`: `WC3UA_ROOT`, `WC3UA_VERSION`, `PATH` with `<bundle>/bin` first.

## HTTP API
Same protection as the studio: Host check, POST needs `X-Launcher: 1` and a same-host Origin. JSON; errors `{"error": "<Ukrainian text for the player>"}` with 4xx/5xx.
```text
GET  /                      web/index.html; GET /web/<path> static
GET  /api/state             State
GET  /api/job?id=           Job
POST /api/job/cancel {id}   best effort; a job that is writing into the game is not cancellable (400)
POST /api/game-root {path} | {autodetect:true} | {pick:true}      → State   (pick = native folder dialog; cancelled dialog → State unchanged)
POST /api/plan {parts:["text","voice"], campaigns:bool}           → Job     (kind "plan"; downloads and builds, writes nothing into the game)
POST /api/apply {id}                                              → Job     (kind "apply"; id of a plan job in state "ready")
POST /api/uninstall {parts:["text","voice","skins"]}              → Job     (kind "uninstall")
POST /api/local-files                                             → State   (turn on «Allow Local Files»)
GET  /api/voices            {authors:[{id,name,local,license,files,coverage}], choice:{default:[id…]}}
POST /api/voices/choice {default:[id…]}                           → same as GET
GET  /api/skins             Skins
GET  /skins/<id>/preview    preview image of a pack (only the file named in `preview`; 404 otherwise)
POST /api/skins/import {pick:"zip"|"folder"} | {path}             → {job: Job|null}  (kind "import": copies into the data home, cancellable; null = the dialog was cancelled)
POST /api/skins/remove {id}                                       → Skins   (deletes our copy; 400 while the pack is installed)
POST /api/skins/apply {enabled:[id…], ack_network:true}           → Job     (kind "skins"; list order = priority, last wins; [] = restore originals)
POST /api/studio/start                                            → State   (starts if needed, opens the browser)
POST /api/studio/stop                                             → State
POST /api/studio/originals                                        → Job     (kind "originals"; EN voice lines from the player's own game for listening)
POST /api/play                                                    → State
POST /api/open {what:"game"|"data"|"skins"|"backups"}             → {ok:true}
POST /api/elevate                                                 → {ok:true}  (Windows only: restart as administrator when the game folder is not writable)
```
```text
State  {version, platform:"macos"|"windows"|"linux",
        game:{path, source, valid, flavor:"classic-1.31"|"reforged"|"legacy"|"unknown"|null, supported:bool, writable:bool, running:bool,
              candidates:[path], env_overrides:bool},
        local_files: true|false|null,
        parts:{text:{installed:bool, files:int, commit:str|null, campaigns:bool}, voice:{installed:bool, files:int},
               skins:{installed:[id…], files:int}},
        studio:{running:bool, url:str|null, originals:int},
        unfinished:["text"|"campaigns"|"voice"|"skins"],   # a write into this game folder was interrupted: finish or undo
        cache_mb:int, job: Job|null}                       # the running job, else the last one
Job    {id, kind, state:"running"|"ready"|"done"|"error"|"cancelled", phase:str, done:int|null, total:int|null, unit:"MB"|"files"|null,
        log:[str], result:obj|null, error:str|null}        # "ready" only for kind "plan": waiting for apply
plan.result   {text:{new,update,same,skipped:[{rel,reason}],commit,campaigns:int}|null, voice:{files,same,skipped:[…]}|null, warnings:[str], local_files:bool|null}
apply.result  {text:{installed,unchanged}|null, voice:{installed,unchanged}|null, local_files:bool}
import.result {id}                                         # the new pack
Skins  {packs:[{id,title,author,description,files,size_mb,preview:str|null (file name in the pack),enabled:bool,installed:bool,skipped:[{rel,reason}],conflicts:[{with:id,files:int}],has_models:bool}],
        installed:[id…], folder:str, warning:str}          # enabled = last applied selection; array order of packs = priority
```
One job at a time (409 with the running job otherwise). `phase` is a short Ukrainian phrase for the player.

## `tools/skins.py` interface
```python
class SkinError(Exception)
skins_dir(root: Path) -> Path                                   # <root>/skins
packs(root) -> list[dict]                                       # the packs[] of Skins without enabled/installed/conflicts
import_pack(root, src: Path, on_progress=…) -> dict              # folder or .zip → skins/<id>/; safe extraction; on_progress(bytes, total) may raise to cancel
remove_pack(root, id) -> None                                   # deletes our copy
conflicts(root, ids) -> dict[str, list[dict]]
plan(root, game, ids) -> dict                                   # {files:[{rel,pack,status}], skipped, same, materialize, remove}
apply(root, game, ids, on_progress=None) -> dict                # reconcile the game to exactly `ids`; {installed, removed, unchanged, skipped}
installed(game) -> dict                                         # {"packs":[id…], "files":int}
uninstall(game) -> dict                                         # {removed, restored, kept}
```
Backups and manifest: `<game>/Backups/ua-skins/`. Text and voice installers keep theirs; skins never overwrite a file owned by them.

## Out of scope for v1
Reforged and pre-1.31 clients; AI voice setup inside the packaged app; auto-update; code signing (needs paid certificates).

## Order
SKINS, CORE, UI and BUILD run in parallel against this contract → integration on `feat/launcher` → real `.app` built and tried against a copy of a fake game →
independent review → docs, status. Windows is built and smoke-tested by CI after the owner allows a push.
