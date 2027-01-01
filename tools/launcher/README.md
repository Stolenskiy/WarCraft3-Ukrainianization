# Launcher backend (`tools/launcher/`)

Desktop launcher for players without Python, git or a terminal. Contract (routes, JSON shapes): `docs/plans/launcher.md`.
Why it is built this way: `docs/decisions/0009-launcher.md`. The UI lives in `web/` and only talks to the HTTP API.

Run from source: `make launcher`. Without `pywebview` in the venv it opens in the default browser.
Try it safely: `WC3UA_ROOT=<temp dir> WC3_GAME_ROOT=<fake game> .venv/bin/python -I tools/run.py launcher --no-window`.

## Modules
| Module | Role |
|---|---|
| `app.py` | `main(argv)`: flags, single instance, window or browser, when the process ends (see its docstring) |
| `server.py` | HTTP on 127.0.0.1, protection, static files, skin previews, `/api/alive` (open-page counter in browser mode) |
| `api.py` | `@route` table: path → `Service` method |
| `service.py`, `skins_svc.py` | state, checks with a message for the player, actions |
| `unfinished.py` | `data/local/launcher-unfinished.json`: game writes that started and did not end |
| `jobs.py` | one job at a time, progress, cancel; `exclusive()` for short synchronous changes |
| `install.py` | plan / apply / uninstall on top of `install_pack`, `install_voices`, `skins` |
| `downloads.py` | MB progress and cancel: replaces three `textpack`/`campaign131` functions for the job thread only |
| `game.py`, `system.py` | reading the game folder; OS actions |
| `window.py`, `dialogs.py` | pywebview window; dialogs without it |
| `studio_ctl.py` | recording studio in this process, `build_refs.py` as a child process |
| `instance.py` | `data/local/launcher.lock` and `launcher.url` |
| `errors.py` | `LauncherError` (text is shown as is), `explain(ex)` for everything else |

## Threads
- Main thread: the pywebview window (macOS requires it) or a wait loop.
- One thread per HTTP request. Handlers must return fast; anything long is a job. Native dialogs block only their own request.
- One job thread. It writes `Job` fields, requests only read them; `state` is set last, so a finished state implies a result.
- On exit a job that writes into the game is waited for; any other job is cancelled.

## Add an endpoint
1. Add it to the contract, then a `@route` function in `api.py` that calls a `Service` method.
2. Refuse with `LauncherError("what happened, what to do")` in Ukrainian. Before a write into the game call `_idle_game()`.
3. Long work: `self.jobs.start(kind, work, writes=...)`; call `job.step()` and `job.tick()`, they also notice a cancel.
4. Add a success and a refusal test in `tests/test_launcher_api.py`. `tests/test_launcher_e2e.py` runs the real page in Chrome against this backend.

## Traps
- Never write into the game outside the installers' own functions: backups, manifests and the LAN filter live there.
- A plan is built into `build/launcher`; a newer plan makes the older one unusable, `Jobs.start` cancels it.
- The page's CSP forbids `eval`. pywebview's `evaluate_js` and `js_api` need it: use the HTTP API, or `run_js` if there is no other way.
- Links open in the system browser only through `target="_blank"`, http/https only (`window.py`).
- Logs: `logs/launcher.log` in the data home.
