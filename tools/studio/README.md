# Recording studio (`tools/studio/`)

Local web app for recording Ukrainian takes over the Russian original: pick a line → hear the original → record
takes → choose one for the game. Run: `make studio` (opens http://127.0.0.1:8765). Check: `make check` (same as CI).

Contents: [Architecture](#architecture) · [Data on disk](#data-on-disk) · [Manual trim](#manual-trim) ·
[Per-take EQ](#per-take-eq) · [Keep original](#keep-original) · [Processing for the game](#processing-for-the-game) ·
[Microphone overload](#microphone-overload) · [Install into the game](#install-into-the-game) ·
[Community voices](#community-voices) · [AI variants](#ai-variants) · [AI cleanup](#ai-cleanup-enhance) ·
[Modules (Модулі)](#modules-модулі) · [Equalizer](#equalizer) · [Character preset](#character-preset) ·
[Extensions (Розширення)](#extensions-розширення) · [API (routes)](#api-routes) · [Pitfalls](#pitfalls) · [Tests](#tests)

## Architecture

```text
web/ (index.html, js/*.js, css/*.css) UI: native ES modules, no build, no dependencies (map — "Modules")
        │  HTTP JSON + wav (127.0.0.1 only; POST requires X-Studio: 1)
server.py + routes/*.py               HTTP wrapper + route registry (`@route`) → Service methods; API — server.py docstring
core.py → svc/*.py   Service + Store  state, takes, approval, log; invariants — core.py docstring
proc.py                               processing for the game: settings, filters, loudness, «Як у грі» cache
aifit.py                              AI: tempo to the original's length, variant score and ranking (auto-pick)
catalog.py  Catalog → Group → Line    where lines come from: references, transcripts, voice bible
paths.py                              all paths; WC3UA_ROOT overrides the root (tests)
```

Layer rule: `catalog` knows nothing about state, `core` nothing about HTTP, `server` holds no logic, `web` talks only
through the API. Recording is in the browser (AudioWorklet, mic open + 0.25 s pre-roll); the server converts with ffmpeg.

## Data on disk

| What | Where |
|---|---|
| Catalog state (texts, takes, choice, log, `characters` presets) | `data/studio/<catalog>.json` + `.bak` (previous version; gitignored) |
| Takes (trash `_deleted/` restorable) | `audio/self-recorded/<catalog>/<group>/<line-stem>.takeN.wav` |
| Processing settings (`auto_trim`, `denoise`, `loudness`) | `data/studio/settings.json` (gitignored) |
| «Як у грі» cache (≤ 200 files, oldest evicted) | `data/studio/preview-cache/<hash>.wav` |
| Chosen take / kept original for the game | `game-files/<Line.game_rel>`, e.g. `game-files/Units/orc/peon/peonyes1.wav` (+ `game-files/.originals.json` list) |

Game format: WAV PCM s16, 22050 Hz, mono. By default the game copy has no edge silence.

## Manual trim

Waveform start/end handles: take state `"trim": {"start": s, "end": s}` (no key = none; 0 ≤ start < end ≤ duration,
end−start ≥ `MIN_TAKE_SEC`). The take file never changes — `Service._export_filters` applies `atrim=…,asetpts=PTS-STARTPTS`
first on export, then auto-trim (if on), then the rest; changing `trim` on an approved take rewrites its `game-files`
copy at once. API `POST /api/trim {cid,gid,lid,file,start,end[,auto_trim]}` (`null,null` resets); UI `mountTrim` in
`web/js/trim.js`; playback honours the trim.

## Per-take EQ

The 🎚 button on a take card (or the «EQ · name» chip) opens the full editor (`web/js/take-eq.js`; take key `"eq"`,
profile `{name, enabled, gain_db, amount, bands}`, `eq.validate`). The take profile replaces the group EQ in
`_export_filters` and in playback (`playProf`, `eq-live.js`; an unsaved edit is heard on ▶) and rewrites the game file on
an approved take. API `POST /api/take/eq {cid,gid,lid,file,profile|null}` (`null` resets).

## Keep original

For lines that need no re-recording (угу, laughs, screams, attack/death sounds): «Залишити оригінал (RU|EN)» on the
card (language from the original switch; key <kbd>O</kbd>). State `"original": {"lang": "ru"|"en", "ts"}`, exclusive
with `approved` (`⌘Z` restores); counts as «готово» («ориг. RU/EN» chip, banner «Скасувати»). Hint «Можна залишити
оригінал» (`catalog.looks_nonverbal`): `no_speech`, or ≤ 3 interjection words (угу, ага, хм, ха-ха…).
The `game-files/` file is unprocessed: a 22050 Hz mono s16 WAV is copied byte for byte; another format is only
converted by ffmpeg; `install_voices` installs it as usual. `game-files/.originals.json` = `{rel: {lang, sha256}}` —
publishing a pack must skip every such rel (Blizzard audio). API: `POST /api/original {cid,gid,lid,lang}` (400 — bad
language / missing), `POST /api/original/clear {cid,gid,lid}`; `line_json` has `original`, `orig_hint`.

## Processing for the game (single chain)

`Service._export_filters` (`svc/export.py`) builds one ffmpeg chain for approval, `set_trim`/`set_tempo`, `reexport_group`
and «Як у грі» (`Service.preview`) — preview equals the game file byte for byte. Fixed order (add a step:
`docs/runbooks/add-processing-step.md`):

| # | Step | Filter | When |
|---|---|---|---|
| 1 | manual trim | `atrim=start:end,asetpts=PTS-STARTPTS` | take has `trim` |
| 2 | auto-trim of silence | `AUTO_TRIM` (silenceremove −45 dB, padding 0.08/0.12 s) | `auto_trim` |
| 3 | denoise | `afftdn=nf=-45:nr=10,adeclick` | `denoise` (off by default) |
| 4 | tempo | `atempo=<tempo>` (pitch unchanged) | take `tempo` ≠ 1 (0.8–1.3) |
| 5 | character voice | pitch: `asetrate`+`atempo`; formants: `afftfilt` (envelope shift) | character preset enabled |
| 6 | characters EQ | `eq.to_ffmpeg` (a per-take profile replaces the group one) | group profile |
| 7 | character effects | growl: `asoftclip`+`tremolo`; space: 2×`aecho` | character preset enabled |
| 8 | loudness | `volume=±XdB` (≤ ±18 dB) + `alimiter=limit=0.97:level=0` | `loudness` (on by default) |

- `loudnorm` is not used: clips are short, so a measured `volume` gain toward the original plus a limiter is used instead.
- **Settings** — `data/studio/settings.json` `{auto_trim: true, denoise: false, loudness: true}`; `GET/POST /api/settings`;
  switches in «Обробка» → «Файл для гри» («Слухати після запису» is `localStorage`); `trim`/`auto_trim` are legacy
  overrides. A change never rewrites chosen files — «Оновити файли гри (N)» does.
- **Tempo** — `tempo` on the take, `POST /api/tempo`; «Під довжину оригіналу» sets voice/refVoice (1.0–1.3); UI
  «голос … с» = voice / tempo. An approved take is rewritten at once.
- **Loudness** — mean volume (`volumedetect`) of the voiced original (`Line.ref_path`, no edge silence; cached by
  path+mtime) minus the take after steps 1–7; limiter caps peaks at 0.97 (≈ −0.26 dBFS). No `loudnorm`.
- **«Як у грі»** — `GET /api/preview?cid=&gid=&lid=&file=`: any known take; cache key = chain + mtimes; no live EQ.

Original language: RU or EN (header switch, `localStorage`); English files in `reference-en/units/<race>/<unit>/`
(`make refs`), `Line.ref_en`, `/audio/ref-en/...`; without the Russian pack only English works (`has_ru = False`).

## Microphone overload

While recording, |x| ≥ 0.98 (`clipCheck`, `web/js/clip.js`) reddens the meter and shows «перевантаження» (once per
take). `add_take` stores `peak_db` and `clipped` (≥ 3 samples |x| ≥ 0.98, `svc/util.wav_peak`) on the take
(`line_json.takes[]`; old takes → `null`/`false`); the take row shows a red badge with advice, and a toast.

## Install into the game

«Встановити в гру» (header) opens a tree Race → Unit → files (checkboxes per level, partial group state, «нове» /
«оновиться» / «вже в грі» / «потребує перетворення теки», skipped separately). `GET /api/install/plan` (dry run) →
`POST /api/install {files:[game_rel]}` (`install_voices.apply` for chosen files; unknown path → 400). «Прибрати з
гри»: `GET /api/uninstall/plan` → `POST /api/uninstall {files}` (a folder symlink is restored when none of our files
remain). `make install-voices` / `uninstall-voices` do everything. POST needs `X-Studio` and a matching Host/Origin.
Game folder from `tools/gameconf.py` (`WC3_GAME_ROOT` > `data/local/settings.json` > per-OS autodetect); source
`game-files/`. Unit folder symlinks are materialized; manifest, rollback and manual procedure —
`tools/install_voices.py` docstring, `.claude/skills/game-change/SKILL.md`, `docs/install-local.md`.

## Community voices

Code: `tools/voices.py` (publish, choice, decoding, no studio dependency), `tools/check_voices.py` (`make check-voices`), `Service.voices_json/set_voice_choice/publish_voice/voice_audio`, `install_voices` `plan/apply(..., sources={rel: Path})`. Pack `voices/<nick>/` (FLAC 22050/mono/s16; live CC BY 4.0, AI licence = the engine's `output_license` (CC BY-NC 4.0 if unknown) with `engine`; `consent: true`); only these are in git. Runbook: `docs/runbooks/release-voice-pack.md`.

| What | Where |
|---|---|
| Choice `{default:[author…], race:{orc:a}, unit:{"orc/peon":a}, line:{"Units/…wav":a}}` | `data/studio/voice-choice.json` (gitignored) |
| This computer's nickname (remembered on publish) | `data/studio/settings-local.json` (gitignored) |
| FLAC→wav cache by sha (install and ▶) | `data/studio/voice-cache/<sha>.wav` |

Author `local` = own `game-files/`. Priority: line > unit > race > `default` order; the first author that has the file
wins; a chosen author lacking it → next in `default` order plus `fallback`; no saved choice → `default = ["local"]`.
API: `GET /api/voices`, `POST /api/voices/choice`, `POST /api/voices/publish`, `GET /audio/voice/<author>/<Units/…wav>`
(only manifest files with the same sha; others 404). UI: «Голоси спільноти» modal and an author `<select>` per race /
unit / line in the install modal. Publishing skips `.originals.json` entries (`check_voices` rejects a matching FLAC);
`source: "ai"` takes get `"ai": true` and «ШІ»; git is never run — commands are returned.

## AI variants

Separate source next to own takes: AI voice cloned from the user's own takes (Fish Speech S2-Pro, local; `make ai-voice UNIT=peon [VARIANTS=3]`, `tools/ai_voice.py` → `aigen.py`; new engines: `docs/runbooks/add-ai-engine.md`); `reference*/` (actors) are never a voice reference. Engine and metrics run in `.venv-fish` (`tools/ai_engines/`; `WC3_FISH_PY/_REPO/_MODEL`). Files: `audio/ai/<catalog>/<group>/<line-stem>.ai<k>.wav` + `.json` sidecar (`ai.py` docstring) — game format, trimmed, loudness-matched (no EQ); `ai<k>` is its own sequence, never mixed with `takeN`. Metrics: WavLM x-vector cosine to own takes, CER via Whisper (mlx, `language=uk`); only reads studio state.

API: `line.ai` entries (fields in `ai.py` docstring, plus `fit`, `score`, `score_parts`, `rank`, `best`); `GET
/audio/ai/<cid>/<gid>/<file>` (only the line's list); `POST /api/ai/adopt {cid,gid,lid,file}` copies the variant into
takes (new `takeN`, `source: "ai"`, `engine`, `ai_file`); `POST /api/ai/discard` hides it. UI — `web/js/ai.js` +
`web/css/ai.css` (hooks `AI.mount`, `AI.cueMark`, «ШІ» badge) and the generation panel (`ai-gen.js`, `ai-engine.js`,
`ai-queue.js`, `ai-state.js`, `web/css/ai-gen.css`): consent on first use, cloud upload consent and key only in
`data/local/settings.json`, header queue polling `/api/ai/events`. **Auto-length / auto-pick** (`aifit.py`, UI
`web/js/ai-rank.js`): `fit` (tempo to the voice length of the original, ×0.8–×1.25, ±4 % unchanged), `score` 0–100,
`rank`, `best`; «Взяти в дублі» with «Автотривалість» sets the new take's `tempo`; auto-pick works only without a live
take or «Залишити оригінал». **AI draft of a unit / race** (`tools/aistudio/draft.py`, UI `web/js/ai-draft.js` +
`web/css/ai-draft.css`): one job per line (n = 1) with neither own take nor AI variant; references — chosen own takes
of the unit, else of the race; `approve` adopts and chooses only if nothing is chosen, no original is kept and there is no own recording; progress «живі / ШІ / оригінал»
(`studio.ai.voice_kind`, `mix` in `/api/catalogs`). Tests: `tests/test_ai_draft.py`, e2e.

## AI cleanup (enhance)

Local AI cleanup (Sidon, MIT): «✨ Очистити» on a take, bulk cleanup in «Обробка», progress and ETA (`web/js/enhance.js`
+ `web/css/enhance.css`; `/api/enhance/*` → `routes/enhance.py` → `svc/enhance_svc.py` →
`tools/aistudio/enhance_jobs.py`; model installed into `.venv-enhance` by `/api/enhance/setup`, ≈ 290 MB). Result — a
new take: `source: "enhanced"`, `enhanced_from`, `trim`/`tempo` copied, loudness normalised; `approve` swaps the
approved take if the source was approved. Only own takes (`source: "ai"` rejected); card shows «очищено ← N».
Tests: `tests/test_enhance.py`, e2e.

## Modules (Модулі)

One feature = one module per layer. UI entry is `web/js/main.js`; e2e debug surface `window.__studio`. No file > 300
lines; every studio file has a row here (`tests/test_docs_sync.py` enforces both).

| File | Role |
|---|---|
| `server.py` | HTTP server (stdlib), host and `X-Studio` checks, dispatches `@route` handlers; full API spec in its docstring |
| `core.py` | Re-exports the public core API (`studio.core.*`: `Service`, `Store`, helpers); state model and invariants — its docstring |
| `proc.py` | Settings store, ffmpeg filter constants (`AUTO_TRIM`, `DENOISE`, limiter), loudness matching, preview-cache eviction |
| `catalog.py` | `Catalog → Group → Line`: where lines come from (references, transcripts, voice bible); `all_catalogs()`, `UNIT_RACES` |
| `paths.py` | Project paths; `WC3UA_ROOT` overrides the root (tests); `SR`, `MIN_TAKE_SEC` |
| `ai.py` | AI variants on disk (`audio/ai/…` + sidecar json): list, hide, `voice_kind` (live / ai / orig) |
| `aifit.py` | AI auto-length (tempo fit to the original) and variant scoring/ranking |
| `aigen.py` | Generation pipeline (own-voice clone, Fish S2-Pro in `.venv-fish`, metrics); reads studio state only |
| `character.py` | Character preset: limits, ffmpeg filters (pitch, formants, growl, space), voice-bible suggestion |
| `eq.py` | EQ presets and user profiles, validation, `to_ffmpeg`, default profile per group |
| `transcript_clean.py` | Strips Whisper hallucinations from displayed original transcripts; flags `no_speech` / `unreliable` (never edits `data/local/`) |
| `routes/__init__.py` | Imports feature route modules to register them (voice audio before the generic `/audio/…`) |
| `routes/registry.py` | Route registry: `@route("POST", "/api/trim")` in the feature module; server.py only dispatches; first match wins |
| `routes/static.py` | Studio page and static files: `/` and `/static/{js,css}/<file>` (only `.js`/`.css` from `web/js`, `web/css`) |
| `routes/catalogs.py` | Catalogs, groups, audio, and line actions (takes, original, text) |
| `routes/process.py` | Processing for the game: manual trim, tempo, settings, «Як у грі» |
| `routes/eq.py` | Character EQ: profiles, group assignment, per-take EQ, re-export chosen takes |
| `routes/character.py` | Character preset per unit: state and voice-bible suggestion, save, «голос персонажа» take audio for A/B |
| `routes/install.py` | Install into the game (install_voices): plans, apply/uninstall, open game-files folder |
| `routes/gameroot.py` | Game folder (`tools/gameconf.py`): current path and source, save, autodetect. Never writes to the game |
| `routes/voices.py` | Community voices: authors, choice, publish own voice, line preview |
| `routes/aistudio.py` | AI studio: `/api/ai/*` → `AiStudio` facade (`tools/aistudio/api.py`); adopt/discard stay in `catalogs.py` |
| `routes/enhance.py` | AI cleanup: `/api/enhance/*` → `EnhanceQueue` (`tools/aistudio/enhance_jobs.py`); one queue per Service |
| `routes/textinstall.py` | Text pack in the install modal: targets, background dry run, apply, uninstall (`tools/install_pack.py`) |
| `svc/__init__.py` | Package for the core split by topic (state model in `core.py` docstring) |
| `svc/service.py` | `Service` facade: all studio actions (implemented as mixins) |
| `svc/base.py` | `Base` mixin: catalogs/lines access, state serialization for UI (`line_json`, `group_json`), audio paths |
| `svc/store.py` | One catalog's state on disk (`data/studio/<catalog>.json` + `.bak`) |
| `svc/takes.py` | Takes: add, choose for the game, trash, restore, text |
| `svc/export.py` | Export to the game: the single ffmpeg chain, trim, tempo, settings, stale `game_hash`, «Як у грі» |
| `svc/eq_svc.py` | EQ: group profiles, per-take EQ, re-export chosen takes |
| `svc/character_svc.py` | Character preset per unit: state (`characters` in catalog state), voice-bible suggestion, A/B audio |
| `svc/originals.py` | «Залишити оригінал»: raw original copy in `game-files/` and `game-files/.originals.json` |
| `svc/ai_svc.py` | AI variants: adopt into takes (with auto-length), auto-pick, hide |
| `svc/enhance_svc.py` | AI cleanup: result becomes a new take (`source: "enhanced"`) next to the original |
| `svc/voices_svc.py` | Community voices (`tools/voices.py`): author packs, local choice, publish |
| `svc/util.py` | Core helpers: `StudioError`, time, take numbers, `wav_peak`, ffmpeg export, preview dir |
| `web/index.html` | Single page shell: markup, links every CSS file, loads `js/main.js` as a module |
| `web/js/ai.js` | AI variants of lines (AI voice cloned from the user's own takes); hooks `AI.mount`, `AI.cueMark` |
| `web/js/ai-engine.js` | AI engine: choice, license/type/readiness badges, what to fix, cloud key and upload consent, first-consent dialog |
| `web/js/ai-draft.js` | AI draft of a unit / race: dialog, «одразу обрати», progress «живі / ШІ / оригінал» (header, side panel, unit menu) |
| `web/js/ai-gen.js` | «✨ Згенерувати» panel: text, style chips, references, variability, n; «Ще варіант» / «На основі цього» |
| `web/js/ai-queue.js` | AI queue indicator in the header, cancel (incl. the whole draft), toasts, event polling |
| `web/js/ai-rank.js` | Auto-length and auto-pick: tempo/score/«найкращий» badges, «★ Обрати найкращий для гри», auto checkboxes |
| `web/js/ai-state.js` | Front-end AI state: status, engines, per-line generation form drafts |
| `web/js/api.js` | HTTP client: getJSON / post (`X-Studio`) |
| `web/js/audio.js` | Web Audio: context, decoding, playback queue (character voice as a second source), «Як у грі» |
| `web/js/card.js` | Line card: markup, take row, click handlers (hooks AI, enhance, EQ) |
| `web/js/catalog.js` | Catalogs (races), units: header, choice popover, opening a unit |
| `web/js/character.js` | Character preset: pitch, formants, growl, space; voice-bible suggestion; side «A» for A/B |
| `web/js/clip.js` | Microphone overload (clipping) |
| `web/js/cues.js` | Cue list and navigation (filter, ↑/↓, next unapproved) |
| `web/js/enhance.js` | AI cleanup (Sidon): «✨ Очистити» on a take, bulk cleanup in «Обробка», progress, «Було → стало» |
| `web/js/eq-editor.js` | EQ editor: SVG curve 20 Hz…11 kHz with nodes (Pointer Events, wheel = Q, arrows) and band table |
| `web/js/eq-live.js` | EQ: live Web Audio graph (dry/wet; wet — take or character voice), A/B loudness matching, take chip |
| `web/js/eq-macros.js` | Simple-mode macros: a small change on top of the profile (shown on the curve) |
| `web/js/eq-panel.js` | «Обробка» tab: profile choice, simple/advanced mode, saving via API, re-export game files |
| `web/js/gameroot.js` | «Тека гри» field: path, source (env / settings / autodetect), badge, «Знайти автоматично», «Зберегти» |
| `web/js/header.js` | Header: split button «Встановити в гру ▾» menu and the drawer sidebar (< 1000 px) |
| `web/js/install-text.js` | «Текст» checkbox in the install modal: target, dry run, summary, uninstall |
| `web/js/install.js` | «Встановити в гру / Прибрати з гри» modal |
| `web/js/keys.js` | Global hotkeys |
| `web/js/main.js` | Entry point: imports modules, start, `window.__studio` debug surface |
| `web/js/phrase.js` | Server response → state (`putPhrase`), act, saving text |
| `web/js/rec.js` | Microphone recording (AudioWorklet, pre-roll, meter, WAV encoding) |
| `web/js/settings.js` | Processing toggles (server), original language, «Слухати після запису» |
| `web/js/state.js` | Shared state `S` and derived helpers (current line, audio URLs, original language) |
| `web/js/tabs.js` | Sidebar tabs «Репліки | Обробка»: each has its own scroll, the inactive one stays in the DOM (`scrollTop` kept) |
| `web/js/takes.js` | Take and original actions: choose, unapprove, trash, restore, undo |
| `web/js/take-eq.js` | «EQ дубля» dialog: full editor (`eq-editor.js`) for one take; an unsaved edit is audible on ▶ |
| `web/js/tempo.js` | Take tempo (atempo) and fit to the original's length |
| `web/js/toast.js` | Toast and ⌘Z (undo) |
| `web/js/trim.js` | Manual take trim (handles on the waveform) |
| `web/js/util.js` | Stateless helpers: DOM selector, escaping, formats |
| `web/js/voice-card.js` | Voice card above a line: timbre / tempo / manner chips from the voice bible, ▶ reference, full-text popover |
| `web/js/voices.js` | «Голоси спільноти» modal: author order, publishing own voice |
| `web/js/wave.js` | Take waves: voice bounds, drawing, loading card waves |
| `web/css/base.css` | Variables, reset, `[hidden]` state, popover/toast transitions, a11y |
| `web/css/layout.css` | Page grid, main area, hotkey bar, responsive layout (< 1000 px drawer) |
| `web/css/topbar.css` | Top bar, unit button, race progress, unit choice popover |
| `web/css/side.css` | Left column: tabs, segments, cue list panes (inactive pane keeps `scrollTop`) |
| `web/css/legend.css` | «Як читати» legend |
| `web/css/record.css`, `card.css` | Record zone, meter, timer, mic picker, overload; cue card (original, UA text, «Залишити оригінал») |
| `web/css/takes.css`, `toast.css` | Take row, waveform, trim handles, trash, «У грі» banner; toast with undo |
| `web/css/process.css`, `eq.css`, `take-eq.css` | Processing controls and tempo panel; EQ panel, curve, bands, take chip; per-take EQ dialog |
| `web/css/character.css`, `enhance.css` | Character preset panel; AI cleanup badge, «Обробка» section, progress |
| `web/css/voices.css`, `install.css` | Community voices; «Встановити в гру» modal (shared modal styles) |
| `web/css/ai.css`, `ai-gen.css`, `ai-rank.css`, `ai-draft.css` | AI accent; generate panel and header queue; auto-length/auto-pick badges; draft strip, menu, dialog |

CSS files are linked in `web/index.html` (`/static/css/<file>`). Hot spots for parallel work: `web/js/card.js`,
`web/js/main.js`, `svc/export.py`.

## Equalizer

The «Обробка» tab: a profile per character (group) with a «Чому так» explanation (voice bible), SVG curve 20 Hz –
11 kHz (±12 dB) with nodes — drag, wheel = Q, arrows on a focused node (`eq-editor.js`). Simple mode: «Сила» 0–200 %
(`amount` multiplies band gains) and macros (`eq-macros.js`); «Смуги» mode: band table and overall gain. Sticky A/B
bar; deleting an own profile is a toast with «Скасувати»/⌘Z. Below — «Файл для гри» and «Тека гри» (`gameroot.js` ↔
`GET/POST /api/game-root`). Playback uses Web Audio (`BiquadFilterNode`), heard at once; game files change only when a
take is chosen and via «Оновити файли гри (N)» (`/api/eq/reexport`).

- Stale files: on export the take remembers `game_hash` (fingerprint of steps 1–7 plus the `loudness` toggle; the volume gain itself is not hashed); `line.stale` and
  the `stale` count of `GET /api/eq` flag files made with other EQ/processing. Records without a fingerprint are never stale.
- Code: `eq.py` (validation, `to_ffmpeg`), export hook `Service._export_filters` (EQ after tempo/character voice, before character effects; loudness always last). Presets (read-only, in git): `eq_presets.json`; limits (`test_eq.py`): bands ≤ ±5 dB, boosted "air" highshelf not above 7 kHz, everything ≤ 11 kHz.
- User data (gitignored): `data/studio/eq.json` — `{profiles: {id: profile}, assign: {cid: {gid: profile_id}}}`.
- Default group profile — `<race>-<gid>` (e.g. `orc-peon`), else `orc-base` for orcs and `neutral` otherwise.
- **New race:** add presets `<race>-<unit-folder>` to `eq_presets.json` (from `docs/voice-bible/<race>.md`; each a
  highpass 70–90 Hz, gains within ±6 dB) and `<race>-base` if needed.

Voice card (`voice-card.js`): timbre / tempo / manner chips from the voice-bible sheet, ▶ reference, popover.
Header: one row (≤ 58 px), split button «Встановити в гру ▾», drawer sidebar below 1000 px (`header.js`).

## Character preset

The «Персонаж» panel in «Обробка» (above EQ, `web/js/character.js`): pitch (±6 st), formants (±20 %), growl, space
and tail; limits and filters in `character.py`. Character EQ is the same group profile below.

- **Voice-bible suggestion** (`RACE_BASE` per race + the unit sheet's «**Обробка:**» / «**Тембр:**» lines): `pitch
  0.95` → −0.9 st, `formant −10%`, хрип/рик → growl, shown with explanation chips.
- **State**: `data/studio/<catalog>.json` → `"characters": {gid: preset}`. No key (old files) → suggestion, disabled:
  game files change only once enabled. «Скинути до voice bible» removes the entry. Changing the preset marks chosen
  files stale (`game_hash`); write with «Оновити файли гри».
- **Chain** (steps 5 and 7 above) — built-in ffmpeg filters only; applies to any take: live, cleaned or AI.
- **A/B**: with the preset enabled, ▶ loads `/api/character/audio` (whole take, no trim/EQ; cache
  `preview-cache/char-*.wav`) in sync with the raw take: A = character + live EQ, B = raw (RMS matched); changes save
  after 0.5 s and are heard on the next ▶.

## Extensions (Розширення)

**New unit race** (human/undead/nightelf wired): references in `reference/units/<race>/<unit>/`, durations in
`data/transcripts-<race>-<unit>.json` (in git), original texts in `data/local/transcripts-<race>-<unit>.json`
(gitignored, `make transcribe` / `make transcripts-local`; ADR 0005), sheets in `docs/voice-bible/<race>.md`; if not in
`UNIT_RACES` (`catalog.py`), add one line. Runbook: `docs/runbooks/add-catalog.md`.

**New line source** (campaign missions, buildings, neutral units): in `catalog.py` add a class with `id`, `title`,
`available()`, `groups() -> list[Group]`, `lines(gid) -> list[Line]` (see `UnitCatalog`), register it in `all_catalogs()`.
Critical: a correct `Line.game_rel` and a unique `Line.id` within a group. Limitations: shared take format (`paths.py`);
`/api/open-dir` opens the folder of the group's first line. Test in `tests/test_studio_core.py`.

**New action** (e.g. "phase inversion"): mixin method in `svc/<topic>.py` (under `self.lock`, history log, `line_json`),
`@route` in `routes/<feature>.py`, button in `web/js/<feature>.js`, invariant test.

## API (routes)

Full bodies and responses — `server.py` docstring; `tests/test_docs_sync.py` checks every route is in both.

| Route | Purpose |
|---|---|
| `GET /api/catalogs`, `GET /api/group/<cid>/<gid>` | catalogs with progress and `mix`; group lines |
| `GET /audio/<ref\|ref-en\|take\|game\|ai>/…`, `GET /audio/voice/<author>/…` | audio (known files only) |
| `POST /api/take`, `/api/approve`, `/api/unapprove`, `/api/delete`, `/api/restore`, `/api/text`, `/api/original`, `/api/original/clear` | new take (wav), choose, trash, restore, line text, «Залишити оригінал» keep / drop |
| `POST /api/ai/adopt` (`fit`), `/api/ai/discard`, `/api/ai/auto-pick` | AI variant → take (with auto-length), hide, auto-pick best → game (`svc/ai_svc.py`, `aifit.py`) |
| `GET/POST /api/settings`, `POST /api/trim`, `/api/tempo`, `GET /api/preview`, `POST /api/take/eq` | settings, trim, tempo, «Як у грі», per-take EQ (`null` resets; `svc/eq_svc.py`) |
| `GET /api/eq`, `POST /api/eq/profile`, `/api/eq/delete`, `/api/eq/assign`, `/api/eq/reexport` | equalizer |
| `GET /api/character`, `POST /api/character`, `GET /api/character/audio` | character preset per unit (`routes/character.py` → `svc/character_svc.py`) |
| `GET /api/install/plan`, `POST /api/install`, `GET /api/uninstall/plan`, `POST /api/uninstall`, `POST /api/open-dir` | install into the game; `GET/POST /api/game-root` — game folder (`routes/gameroot.py` → `tools/gameconf.py`) |
| `GET /api/voices`, `POST /api/voices/choice`, `POST /api/voices/publish` | community voices |
| `GET /api/enhance/status`, `/api/enhance/jobs`; `POST /api/enhance`, `/api/enhance/setup`, `/api/enhance/cancel` | AI cleanup: echo and noise → new take `source: "enhanced"` (`routes/enhance.py` → `tools/aistudio/enhance_jobs.py`) |
| `GET /api/ai/status`, `/api/ai/engines`, `/api/ai/refs`, `/api/ai/jobs`, `/api/ai/job`, `/api/ai/events`; `POST /api/ai/consent`, `/api/ai/engine`, `/api/ai/generate`, `/api/ai/again`, `/api/ai/based-on`, `/api/ai/cancel` | AI studio (`routes/aistudio.py` → `tools/aistudio/api.py`; plan `docs/plans/ai-studio-ui.md`) |
| `GET /api/ai/draft`, `POST /api/ai/draft`, `POST /api/ai/draft/cancel` | AI draft of a unit / race: plan, queue, cancel (`tools/aistudio/draft.py`) |
| `GET /api/text/targets`, `/api/text/job`; `POST /api/text/plan`, `/api/text/apply`, `/api/text/uninstall` | «Текст» checkbox in the install modal (`routes/textinstall.py` → `tools/install_pack.py`) |

Line actions (take, approve, trim, tempo, original, AI adopt/auto-pick, enhanced take) return the updated line (same
shape as `/api/group`); EQ, settings, character, voices, AI jobs, enhance, text and game-root routes return their own
shapes (see the `server.py` docstring). `/` and `/static/<kind>/<name>`
are in `routes/static.py`.

## Pitfalls (already hit)

- `AudioContext.resume()` after `await` (mic permission dialog) hangs — resume synchronously in `pointerdown`/`keydown`;
  decode in `OfflineAudioContext`.
- `hidden` is overridden by `display:flex` — `base.css` has `[hidden]{display:none!important}`.
- `screencapture` does not work from an agent; visual check — `make test` (prints the screenshot path;
  `STUDIO_SCREENSHOT=path`; see `docs/runbooks/studio-e2e-test.md`).

## Tests

Tests live in `tests/`. `conftest.py` builds a temporary `WC3UA_ROOT` with synthetic references (real names, sine
waves) — game audio is never needed. Browser e2e tests need Chrome and a fake mic (`docs/runbooks/studio-e2e-test.md`).
New behaviour → a test next to it; coverage ≥ `fail_under` (`pyproject.toml`). Where to look: core/API `test_studio_core.py`,
processing chain `test_studio_proc.py`, EQ `test_eq.py`, character `test_character.py`, AI `test_ai*.py`, enhance `test_enhance.py`,
install `test_install_voices.py`, voices `test_voices.py`, UI `test_studio_e2e*.py` / `test_studio_ui.py`, drift `test_docs_sync.py`.
