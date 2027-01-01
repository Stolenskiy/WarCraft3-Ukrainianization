/* DOM без HTML-рядків: усе, що прийшло з сервера, потрапляє на сторінку лише як текст. */

export const $ = (s, el = document) => el.querySelector(s);

/** h("button", {class, onclick, "data-k": …}, …діти): null / false серед дітей пропускаються. */
export function h(tag, props, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className = v;
    else if (k === "value" || k === "checked" || k === "disabled" || k === "open") el[k] = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  el.append(...kids.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return el;
}

/** Кнопка. `k` — сталий ключ: за ним фокус повертається після перемальовування. */
export const btn = (k, label, onclick, { kind = "", ...props } = {}) =>
  h("button", { type: "button", class: `btn ${kind}`, "data-k": k, onclick, ...props }, label);

/** Розкривний блок, що пам'ятає свій стан між перемальовуваннями. */
const opened = new Set();
export function details(k, summary, ...kids) {
  return h("details", {
    class: "more", open: opened.has(k),
    ontoggle: (e) => { if (e.target.open) opened.add(k); else opened.delete(k); },
  }, h("summary", { "data-k": k }, summary), ...kids);
}
