/* Каркас внутрішнього екрана: вимпел із мотивом розділу ліворуч, зміст праворуч. */
import { h } from "./dom.js";
import { activeJob } from "./state.js";
import { jobPanel } from "./job.js";
import { MOTIFS } from "./motifs.js";
import { stitch } from "./stitch.js";

const HOME = { plan: "loc", apply: "loc", uninstall: "loc", skins: "skins", import: "skins", originals: "studio" };

/** Робота цього розділу замінює зміст екрана, поки гравець її не закриє. */
export const showsJob = (screen) => { const j = activeJob(); return !!j && HOME[j.kind] === screen; };

export function frame({ screen, motif, on = true, title, intro, body, foot }) {
  const job = showsJob(screen) ? jobPanel(activeJob()) : null;
  return h("div", { class: "frame" },
    h("div", { class: "pennant", "aria-hidden": "true" }, h("div", { class: "cloth linen" }, stitch(MOTIFS[motif], { part: on ? 1 : 0 }))),
    h("div", { class: "content" }, job || [
      h("header", {}, h("h1", { tabindex: "-1" }, title), [].concat(intro).map((t) => h("p", {}, t))), body]),
    !job && foot ? h("div", { class: "foot" }, foot) : null);
}
