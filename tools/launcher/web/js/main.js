/* Вхід: балка з навігацією, вибір екрана, перемальовування зі збереженням фокуса й прокрутки. */
import { $, btn, h } from "./dom.js";
import { S, activeJob, loadSkins, loadVoices, onChange, poke, startPolling } from "./state.js";
import { installBand } from "./stitch.js";
import { fraction, patchJob } from "./job.js";
import { homeScreen, patchWord } from "./home.js";
import { locScreen } from "./loc.js";
import { skinsScreen } from "./skins.js";
import { studioScreen } from "./studio.js";
import { helpScreen } from "./help.js";
import { showsJob } from "./frame.js";
import { toast } from "./toast.js";

const SCREENS = {
  home: ["Головна", homeScreen],
  loc: ["Українізація", locScreen],
  skins: ["Скіни", skinsScreen],
  studio: ["Своя озвучка", studioScreen],
  help: ["Гра й довідка", helpScreen],
};

const jobChip = (j) => { const f = fraction(j); return f === null ? "Працюємо…" : `Працюємо · ${Math.floor(f * 100)}%`; };

function beam() {
  const j = activeJob();
  return [
    h("nav", { "aria-label": "Розділи" }, Object.entries(SCREENS).map(([id, [name]]) =>
      h("button", { type: "button", class: "tab", "data-k": `tab-${id}`, "aria-current": S.screen === id ? "page" : null, onclick: () => go(id) }, name))),
    j?.state === "running" && S.screen !== "home" && !showsJob(S.screen) ? h("button", { type: "button", class: "chip", "data-k": "chip", onclick: () => go("home") }, jobChip(j)) : null,
  ];
}

function goneScreen() {
  return h("div", { class: "fullstop" }, h("section", { class: "linen sheet", role: "alert" },
    h("h1", { tabindex: "-1" }, "Лаунчер зупинився"),
    h("p", {}, "Закрийте це вікно й відкрийте програму ще раз. Якщо вона просто задумалась, сторінка оживе сама."),
    btn("retry", "Спробувати зараз", poke, { kind: "dark" })));
}

let shown = null;

function render() {
  const view = $("#view"), key = document.activeElement?.dataset?.k, top = view.scrollTop;
  const screen = S.gone ? "gone" : S.st ? S.screen : "wait";
  $("#beam").replaceChildren(...(S.st && !S.gone ? beam().filter(Boolean) : []));
  view.className = `screen-${screen}`;
  view.replaceChildren(screen === "gone" ? goneScreen() : screen === "wait" ? h("p", { class: "wait" }, "Розпалюємо смолоскипи…") : SCREENS[screen][1]());
  const jobKey = S.st?.job && `${S.st.job.id}:${S.st.job.state}`, moved = shown && shown.screen !== screen;
  view.scrollTop = moved || shown?.jobKey !== jobKey ? 0 : top;
  const same = key && [...document.querySelectorAll("[data-k]")].find((e) => e.dataset.k === key && !e.disabled);
  if (same) same.focus({ preventScroll: true }); else if (key || moved) $("h1", view)?.focus({ preventScroll: true });
  shown = { screen, jobKey };
}

function onJob(j) {
  patchJob(j);
  const chip = $(".chip");
  if (chip) chip.textContent = jobChip(j);
  if (S.screen === "home" && j.kind === "apply") patchWord();
}

const LOAD = { skins: loadSkins, loc: loadVoices };

function go(screen) {
  S.screen = screen;
  sessionStorage.setItem("launcher.screen", screen);
  render();
  LOAD[screen]?.().catch((e) => { if (!e.gone) toast(e.message, true); });
}

installBand();
onChange(render, onJob);
document.addEventListener("go", (e) => go(e.detail));
render();
startPolling();
const saved = sessionStorage.getItem("launcher.screen");
if (saved && SCREENS[saved] && saved !== "home") go(saved);
