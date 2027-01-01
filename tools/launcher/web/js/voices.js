/* Голоси: чиї пакети ставити і хто головний, коли ту саму репліку записали кілька людей. */
import { btn, h } from "./dom.js";
import { post } from "./api.js";
import { S, act } from "./state.js";
import { coverageText, lines } from "./words.js";

/** Чи є в увімкнених голосах хоч одна репліка (порожній «Мій голос» не рахується). */
export const hasVoice = () => !S.voices || S.voices.authors.some((a) => a.files > 0 && chosen().includes(a.id));

/** Увімкнені автори в порядку пріоритету (перший — головний). */
export function chosen() {
  if (!S.voices) return [];
  const known = new Set(S.voices.authors.map((a) => a.id));
  return (S.voices.choice?.default || []).filter((id) => known.has(id));
}

const save = (order) => act("voices", async () => { S.voices = await post("/api/voices/choice", { default: order }); });

/** Кнопки «вище / нижче» — спільні зі списком скінів. */
export function movers(k, name, i, last, move) {
  const b = (dir, label, sign, off) => h("button", { type: "button", class: "move", "data-k": `${k}-${dir}`, "aria-label": `${label}: ${name}`, title: label, disabled: off || !!S.busy, onclick: () => move(i + sign) }, h("i", { class: dir }));
  return h("span", { class: "movers" }, b("up", "Вище", -1, i === 0), b("down", "Нижче", 1, i === last));
}

export function moved(list, from, to) {
  const out = [...list], [x] = out.splice(from, 1);
  out.splice(to, 0, x);
  return out;
}

export function voiceList() {
  const v = S.voices;
  if (!v) return h("p", { class: "hint inset" }, "Переглядаємо голоси…");
  const on = chosen(), byId = Object.fromEntries(v.authors.map((a) => [a.id, a]));
  const row = (a, i) => h("li", { class: i < 0 ? "off" : "" },
    h("label", {},
      h("input", { type: "checkbox", "data-k": `voice-${a.id}`, checked: i >= 0, disabled: !!S.busy || (i < 0 && !a.files), onchange: (e) => save(e.target.checked ? [...on, a.id] : on.filter((x) => x !== a.id)) }),
      h("span", {}, h("b", {}, a.local ? "Мій голос" : a.name), h("small", {}, a.files ? `${lines(a.files)}. ${coverageText(a.coverage)}` : a.local ? "Ще немає записів. Запишіть їх у розділі «Своя озвучка»." : "Порожній пакет"))),
    h("span", { class: "lic" }, a.local ? "" : a.license || ""),
    i >= 0 && on.length > 1 ? movers(`voice-${a.id}`, a.name, i, on.length - 1, (to) => save(moved(on, i, to))) : h("span", { class: "movers" }));
  return h("div", { class: "inset" },
    h("p", { class: "hint" }, on.length > 1 ? "Хто вище, той головний. Інші доповнюють репліки, яких у нього немає." : "Якщо ввімкнути кілька голосів, вони доповнять один одного."),
    h("ol", { class: "voices" }, on.map((id, i) => row(byId[id], i)), v.authors.filter((a) => !on.includes(a.id)).map((a) => row(a, -1))));
}
