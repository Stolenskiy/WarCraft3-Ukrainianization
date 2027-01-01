/* Стан сторінки, опитування сервера і єдиний шлях для дій користувача (act). */
import { get, post } from "./api.js";
import { toast } from "./toast.js";

export const S = {
  st: null,            // State із /api/state
  skins: null,         // Skins із /api/skins
  voices: null,        // /api/voices
  screen: "home",
  busy: null,          // ключ дії, що зараз виконується (кнопки вимкнено)
  gone: false,         // сервер не відповідає
  draft: { text: true, campaigns: true, voice: true, path: "", skinPath: "", skins: null },
};

let render = () => {}, patchJob = () => {};
export function onChange(renderFn, patchFn) { render = renderFn; patchJob = patchFn; }
export const redraw = () => render();

/* ---- робота (job) ---- */
const SEEN = "launcher.closedJob";

/** Робота, яку треба показувати: та, що триває, або завершена, яку гравець ще не закрив. */
export function activeJob() {
  const j = S.st?.job;
  if (!j) return null;
  return j.state !== "running" && sessionStorage.getItem(SEEN) === `${j.id}:${j.state}` ? null : j;
}

export const isRunning = () => S.st?.job?.state === "running";

export function closeJob() {
  const j = S.st?.job;
  if (j) sessionStorage.setItem(SEEN, `${j.id}:${j.state}`);
  render();
}

/** Вид роботи → що зробити на сторінці, коли вона вдалася (реєструють екрани). */
export const onDone = {};

const sameJob = (a, b) => a && b && a.id === b.id && a.state === b.state;

export function setJob(job) {
  const old = S.st.job;
  S.st.job = job;
  if (sameJob(old, job) && job.state === "running") patchJob(job); else render();
  if (!sameJob(old, job) && job.state === "running") poke();
}

/* ---- опитування ---- */
let timer = null, seq = 0, fails = 0;
const FAST = 500, IDLE = 12000, RETRY = 2000;

export function setState(st) {
  seq++;
  const old = S.st;
  S.st = st;
  const calm = (x) => JSON.stringify({ ...x, job: x?.job && [x.job.id, x.job.state] });
  if (!old || calm(old) !== calm(st)) render(); else if (st.job?.state === "running") patchJob(st.job);
}

export async function loadState() {
  const mine = ++seq;
  const st = await get("/api/state");
  if (mine === seq) setState(st);                     // тим часом відповіла дія — її стан новіший
}

async function tick() {
  try {
    if (isRunning()) {
      const { id } = S.st.job, j = await get(`/api/job?id=${encodeURIComponent(id)}`);
      if (S.st.job?.id === j.id) {
        setJob(j);
        if (j.state !== "running") { await loadState(); if (j.state === "done") await onDone[j.kind]?.(j); if (j.kind === "skins") { if (j.state === "done") S.draft.skins = null; await loadSkins(); } }
      }
    } else await loadState();
    fails = 0;
    if (S.gone) { S.gone = false; render(); }
  } catch (e) {
    if (!e.gone) { await loadState().catch(() => {}); } else if (++fails >= 2 && !S.gone) { S.gone = true; render(); }
  }
  schedule();
}

function schedule() {
  clearTimeout(timer);
  if (document.hidden && !isRunning()) return;        // сховане вікно не опитує сервер без потреби
  timer = setTimeout(tick, fails ? RETRY : isRunning() ? FAST : IDLE);
}

/** Опитати зараз, не чекаючи паузи. */
export function poke() { clearTimeout(timer); timer = setTimeout(tick, FAST); }
export function startPolling() {
  tick();
  document.addEventListener("visibilitychange", () => { if (!document.hidden) { clearTimeout(timer); tick(); } });
}

/* ---- дані екранів ---- */
export async function loadSkins() { S.skins = await get("/api/skins"); render(); }
export async function loadVoices() { S.voices = await get("/api/voices"); render(); }

/* ---- дії ---- */
export async function act(key, fn) {
  if (S.busy) return;
  S.busy = key; render();
  try { await fn(); } catch (e) {
    if (e.gone) { S.gone = true; fails = 2; poke(); } else {
      toast(e.message, true);
      if (e.status === 409) { const j = e.body?.job; if (j?.id) setJob(j); else await loadState().catch(() => {}); poke(); }
    }
  } finally { S.busy = null; render(); }
}

export const actState = (key, path, body) => act(key, async () => setState(await post(path, body)));
export const actJob = (key, path, body) => act(key, async () => { setJob(await post(path, body)); });

/** Завершити обірвану роботу: скіни — на їхньому екрані, решту — новим планом. */
export const unfinished = () => S.st.unfinished || [];

export const playGame = () => act("play", async () => { setState(await post("/api/play")); toast("Запускаємо гру…"); });

/** Зібрати план: що зміниться у грі. Нічого не записує. */
export function startPlan({ text, campaigns, voice }) {
  return actJob("plan", "/api/plan", { parts: [text && "text", voice && "voice"].filter(Boolean), campaigns: !!(text && campaigns) });
}
