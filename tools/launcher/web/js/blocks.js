/* Ситуації, у яких спершу треба щось виправити: що сталося і що натиснути. null — перешкод немає. */
import { btn, details, h } from "./dom.js";
import { post } from "./api.js";
import { S, act, actState, loadState } from "./state.js";

const off = () => ({ disabled: !!S.busy });

export const pickGame = (kind = "main", label = "Вказати теку гри") =>
  btn("pick-game", S.busy === "pick-game" ? "Оберіть теку у вікні, що відкрилося" : label,
    () => actState("pick-game", "/api/game-root", { pick: true }), { kind, ...off() });

export const findGame = (kind = "") =>
  btn("find-game", S.busy === "find-game" ? "Шукаємо…" : "Пошукати автоматично", () => actState("find-game", "/api/game-root", { autodetect: true }), { kind, ...off() });

export const openFolder = (what, label) =>
  btn(`open-${what}`, label, () => act(`open-${what}`, () => post("/api/open", { what })), off());

/** Ввести шлях руками: потрібно, коли немає рідного вікна вибору (лаунчер у браузері). */
export function typedPath(k, label, draftKey, submit, hint, label2 = "Застосувати") {
  const input = h("input", { type: "text", id: k, "data-k": k, value: S.draft[draftKey], spellcheck: "false", autocomplete: "off", oninput: (e) => { S.draft[draftKey] = e.target.value; } });
  return h("form", { class: "path", onsubmit: (e) => { e.preventDefault(); if (input.value.trim()) submit(input.value.trim()); else input.focus(); } },
    h("label", { for: k }, label), h("div", { class: "row" }, input, h("button", { type: "submit", class: "btn", "data-k": `${k}-go`, disabled: !!S.busy }, label2)),
    hint && h("p", { class: "hint" }, hint));
}

export const gamePathForm = () => typedPath("game-path", "Шлях до теки гри", "path", (path) => actState("game-path", "/api/game-root", { path }),
  S.st.platform === "windows" ? "Наприклад: C:\\Games\\Warcraft III" : "Наприклад: /Applications/Warcraft III Classic");

const folderName = (p) => p.split(/[\\/]/).filter(Boolean).pop() || p;

function candidates() {
  const list = (S.st.game.candidates || []).filter((p) => p !== S.st.game.path);
  return list.length ? h("div", { class: "cands" }, h("p", {}, "Можливо, це одна з цих тек:"), h("ul", {}, list.map((p) => h("li", {},
    h("button", { type: "button", class: "cand", "data-k": `cand-${p}`, onclick: () => actState("cand", "/api/game-root", { path: p }), disabled: !!S.busy },
      h("b", {}, folderName(p)), h("small", {}, p)))))) : null;
}

const manual = () => details("typed-path", "Ввести шлях уручну", gamePathForm());

export const fixedRoot = () => h("p", { class: "hint" }, "Теку гри задано під час запуску лаунчера, тому змінити її тут не можна.");

function noGame(g) {
  const wrong = g.path && !g.valid;
  return {
    id: "no-game", title: wrong ? "У цій теці немає гри" : "Де у вас Warcraft III?",
    text: [wrong ? "Вкажіть теку, у якій встановлено Warcraft III Classic 1.31." : "Ми пошукали у звичних місцях і не знайшли. Вкажіть теку, у якій встановлено Warcraft III Classic 1.31."],
    body: g.env_overrides ? [fixedRoot()] : [h("div", { class: "row" }, pickGame(), findGame()), candidates(), manual()],
  };
}

const VERSIONS = {
  reforged: ["Це Reforged, а не Classic", "У Reforged інша будова файлів, тож українізація там не запрацює."],
  legacy: ["Ця версія гри застара", "Українізація зроблена для версії 1.31, а ця гра старіша."],
};

function unsupported(g) {
  const [title, text] = VERSIONS[g.flavor] || ["Не впізнаємо версію гри", "Ми ставимо українізацію лише туди, де певні, що нічого не зламаємо."];
  return {
    id: "unsupported", title, text: [text, "Потрібна Warcraft III Classic 1.31. Якщо вона є на цьому комп'ютері, вкажіть її теку."],
    body: g.env_overrides ? [fixedRoot()] : [h("div", { class: "row" }, pickGame("main", "Вказати іншу теку"), findGame()), candidates(), manual()],
  };
}

const recheck = (kind = "") => btn("recheck", "Перевірити ще раз", () => act("recheck", loadState), { kind, ...off() });

function readOnly() {
  const win = S.st.platform === "windows";
  return {
    id: "read-only", title: "Немає дозволу змінювати файли гри", play: true,
    text: win ? ["Гра лежить у захищеній теці. Перезапустіть лаунчер з правами адміністратора, Windows попросить підтвердити.",
      "Якщо він запропонує інший обліковий запис, скіни й вибір голосів у ньому будуть окремі. Краще перенести гру в теку поза Program Files."]
      : ["Відкрийте теку гри, натисніть ⌘I і дозвольте собі читання й запис. Потім поверніться сюди."],
    body: [h("div", { class: "row" }, win
      ? btn("elevate", "Перезапустити від імені адміністратора", () => act("elevate", () => post("/api/elevate")), { kind: "main", ...off() })
      : btn("open-game", "Показати теку гри", () => act("open-game", () => post("/api/open", { what: "game" })), { kind: "main", ...off() }), recheck())],
  };
}

const playing = () => ({
  id: "playing", title: "Гра запущена",
  text: ["Поки вона відкрита, лаунчер не змінює її файлів. Вийдіть із гри, щоб щось встановити чи прибрати."],
  body: [h("div", { class: "row" }, recheck())],
});

function localFiles() {
  return {
    id: "local-files", title: "Лишився один крок", play: true,
    text: ["У грі вимкнено читання додаткових файлів, тому українського ви поки не побачите."],
    body: [h("div", { class: "row" }, btn("local-files", "Увімкнути українські файли", () => actState("local-files", "/api/local-files"), { kind: "main", ...off() }))],
  };
}

export function blocker() {
  const { game: g, parts: p, local_files: lf } = S.st;
  if (!g.valid) return noGame(g);
  if (!g.supported) return unsupported(g);
  if (g.running) return playing();
  if (!g.writable) return readOnly();
  if (lf === false && (p.text.installed || p.voice.installed || p.skins.installed.length)) return localFiles();
  return null;
}

/** Коротка плашка для внутрішніх екранів: чому кнопки вимкнено. */
export function blockNote() {
  const b = blocker();
  return b && b.id !== "local-files" ? h("div", { class: "note", role: "status" }, h("p", {}, h("b", {}, b.title), b.text[0]),
    b.id === "playing" ? null : btn("to-home", "Що робити", () => { document.dispatchEvent(new CustomEvent("go", { detail: "home" })); })) : null;
}

/** Чи можна зараз змінювати файли гри. */
export const canWrite = () => { const g = S.st.game; return g.valid && g.supported && g.writable && !g.running && !S.busy; };
