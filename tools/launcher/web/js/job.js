/* Панель роботи: прогрес рушниковою смугою, підсумок плану, успіх, скасування, помилка. */
import { btn, details, h } from "./dom.js";
import { post } from "./api.js";
import { S, act, actJob, closeJob, isRunning, playGame, setJob, startPlan } from "./state.js";
import { announce, toast } from "./toast.js";
import { planSheet, resultText } from "./plan.js";
import { files, size } from "./words.js";

const DOING = { plan: "Готуємо українізацію", apply: "Встановлюємо в гру", uninstall: "Повертаємо оригінал", skins: "Міняємо скіни", import: "Додаємо пакунок скінів", originals: "Готуємо оригінали для студії" };
const FAILED = { plan: "Не вдалося підготувати файли", apply: "Не вдалося встановити", uninstall: "Не вдалося повернути оригінал", skins: "Не вдалося змінити скіни", import: "Не вдалося додати пакунок", originals: "Не вдалося підготувати оригінали" };
const WRITES = new Set(["apply", "uninstall", "skins"]);

export const fraction = (j) => j && j.total > 0 ? Math.min(1, Math.max(0, (j.done || 0) / j.total)) : null;

function counter(j) {
  const f = fraction(j);
  if (f === null) return j.done > 0 && j.unit === "MB" ? size(j.done) : j.done > 0 ? files(j.done) : "";
  const pc = `${Math.floor(f * 100)}%`;
  return j.unit === "MB" ? `${pc} · ${size(j.done)} із ${size(j.total)}` : `${pc} · ${j.done} із ${files(j.total)}`;
}

function paintBand(band, j) {
  const f = fraction(j);
  band.classList.toggle("unknown", f === null);
  band.firstChild.style.width = f === null ? "" : `${f * 100}%`;
  if (f === null) band.removeAttribute("aria-valuenow"); else band.setAttribute("aria-valuenow", Math.floor(f * 100));
  band.setAttribute("aria-valuetext", [j.phase, counter(j)].filter(Boolean).join(", "));
}

let cancelling = null;                                 // сервер зупиняє роботу не миттєво

const cancel = (id) => act("job-cancel", async () => {
  cancelling = id;
  try { setJob(await post("/api/job/cancel", { id })); } catch (e) { cancelling = null; throw e; }
});

const logText = (j) => (j.log || []).join("\n");

function logBlock(j) {
  return details("job-log", "Докладніше",
    h("pre", { class: "log", tabindex: "0", "aria-label": "Технічний журнал" }, logText(j) || "Журнал порожній."),
    btn("copy-log", "Скопіювати журнал", () => copy(logText(j)), { kind: "quiet" }));
}

async function copy(text) {
  try { await navigator.clipboard.writeText(text); toast("Журнал скопійовано."); } catch { toast("Не вдалося скопіювати. Виділіть текст журналу вручну.", true); }
}

function running(j) {
  const band = h("div", { class: "band", role: "progressbar", "aria-label": DOING[j.kind], "aria-valuemin": "0", "aria-valuemax": "100" }, h("i"));
  paintBand(band, j);
  announce(j.phase || "");
  return [
    h("h1", { tabindex: "-1" }, DOING[j.kind] || "Працюємо"),
    h("p", { class: "phase" }, j.phase || "Починаємо…"),
    band,
    h("p", { class: "counter" }, counter(j)),
    h("div", { class: "row" },
      WRITES.has(j.kind) ? h("p", { class: "hint" }, "Записуємо файли гри. Не закривайте лаунчер і не запускайте гру.")
        : btn("job-cancel", cancelling === j.id ? "Скасовуємо…" : "Скасувати", () => cancel(j.id), { disabled: !!S.busy || cancelling === j.id })),
    logBlock(j),
  ];
}

/** Оновити прогрес на місці, без перемальовування екрана. */
export function patchJob(j) {
  const box = document.querySelector("[data-job]");
  if (!box) return;
  const phase = box.querySelector(".phase"), band = box.querySelector(".band"), log = box.querySelector(".log");
  if (!band) return;
  if (phase.textContent !== j.phase) { phase.textContent = j.phase; announce(j.phase); }
  box.querySelector(".counter").textContent = counter(j);
  paintBand(band, j);
  if (log && log.textContent !== logText(j)) { log.textContent = logText(j); log.scrollTop = log.scrollHeight; }
}

function failed(j) {
  const retry = j.kind === "plan" || j.kind === "apply" ? ["Спробувати ще раз", () => startPlan(S.draft)]
    : j.kind === "originals" ? ["Спробувати ще раз", () => actJob("originals", "/api/studio/originals")] : ["Зрозуміло", closeJob];
  return [
    h("h1", { tabindex: "-1" }, FAILED[j.kind] || "Не вдалося"),
    h("p", { class: "lead", role: "alert" }, j.error || "Сталася невідома помилка."),
    h("p", {}, j.kind === "plan" || j.kind === "import" ? "У грі нічого не змінилося."
      : "Якщо помилка повторюється, розгорніть «Докладніше», скопіюйте журнал і надішліть тому, хто дав вам лаунчер."),
    h("div", { class: "row" }, btn("job-retry", retry[0], retry[1], { kind: "main", disabled: !!S.busy }),
      retry[1] !== closeJob && btn("job-close", "Закрити", closeJob)),
    (j.log || []).length ? logBlock(j) : null,
  ];
}

function cancelled(j) {
  const again = j.kind === "plan" ? () => startPlan(S.draft) : j.kind === "originals" ? () => actJob("originals", "/api/studio/originals") : null;
  return [
    h("h1", { tabindex: "-1" }, "Скасовано"),
    h("p", { class: "lead" }, j.kind === "plan" ? "У грі нічого не змінилося." : j.kind === "import" ? "Пакунок не додано." : "Роботу зупинено."),
    h("div", { class: "row" }, again && btn("job-retry", "Почати знову", again, { kind: "main", disabled: !!S.busy }), btn("job-close", "Закрити", closeJob)),
  ];
}

function done(j) {
  const r = resultText(j);
  return [
    h("h1", { tabindex: "-1" }, r.title),
    ...r.text.map((t, i) => h("p", { class: i ? "" : "lead" }, t)),
    h("div", { class: "row" }, r.play && !S.st.game.running
      ? btn("play", "Грати", playGame, { kind: "main", disabled: !!S.busy }) : null,
      btn("job-close", r.play ? "Закрити" : "Добре", closeJob, { kind: r.play ? "" : "main" })),
    (j.log || []).length ? logBlock(j) : null,
  ];
}

export function jobPanel(j) {
  const body = j.state === "running" ? running(j) : j.state === "ready" ? planSheet(j)
    : j.state === "error" ? failed(j) : j.state === "cancelled" ? cancelled(j) : done(j);
  return h("section", { class: `job is-${j.state}`, "data-job": j.id, "aria-busy": isRunning() }, body);
}
