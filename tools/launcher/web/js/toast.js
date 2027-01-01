/* Коротке повідомлення внизу вікна; помилки читач екрана озвучує одразу. */
import { $, h } from "./dom.js";

let timer = null;

export function toast(message, error = false) {
  const box = $("#toast"), hide = () => box.replaceChildren();
  box.replaceChildren(h("div", { class: `toast ${error ? "bad" : ""}`, role: error ? "alert" : "status" },
    h("span", {}, message), h("button", { type: "button", class: "x", "aria-label": "Закрити повідомлення", onclick: hide }, "×")));
  clearTimeout(timer);
  timer = setTimeout(hide, error ? 12000 : 5000);
}

/** Тихе повідомлення для читача екрана (фаза роботи). */
export function announce(text) { const el = $("#live"); if (el.textContent !== text) el.textContent = text; }
