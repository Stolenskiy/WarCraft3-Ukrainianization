/* Головна: вишитий стяг показує, що вже українське; поруч — один наступний крок. */
import { btn, h } from "./dom.js";
import { S, activeJob, actJob, playGame, startPlan, unfinished } from "./state.js";
import { blocker, pickGame } from "./blocks.js";
import { fraction, jobPanel } from "./job.js";
import { MOTIFS, word } from "./motifs.js";
import { stitch } from "./stitch.js";
import { PARTS, lines, join } from "./words.js";

const go = (screen) => () => document.dispatchEvent(new CustomEvent("go", { detail: screen }));
const TITLE = word("УКРАЇНСЬКОЮ");

function rows() {
  const cut = unfinished();
  return allRows().map(([id, on, text, open]) => cut.includes(id) ? [id, false, "не завершено", open] : [id, on, on ? text : id === "skins" ? "оригінальні" : "ще не встановлено", open]);
}

function allRows() {
  const p = S.st.parts, n = p.skins.installed.length;
  return [
    ["text", p.text.installed, "меню, описи, підказки", go("loc")],
    ["campaigns", p.text.installed && p.text.campaigns, "усі місії обох кампаній", go("loc")],
    ["voice", p.voice.installed, p.voice.installed ? lines(p.voice.files) : "голоси юнітів", go("loc")],
    ["skins", n > 0, n ? `увімкнено: ${n}` : "за бажанням", go("skins")],
  ];
}

/** Частка вишитого слова: скільки з трьох частин локалізації стоїть; під час встановлення росте з прогресом. */
function wordPart(list) {
  const have = list.slice(0, 3).filter((r) => r[1]).length / 3, j = S.st.job;
  return j?.state === "running" && j.kind === "apply" ? Math.max(have, fraction(j) ?? 0) : have;
}

/** Під час встановлення слово на стязі довишивається разом із прогресом. */
export function patchWord() {
  const now = document.querySelector(".word");
  if (now) now.replaceWith(stitch(TITLE, { part: wordPart(rows()), cls: "word" }));
}

function banner() {
  const list = rows();
  return h("section", { class: "banner", "aria-label": "Що встановлено" },
    h("div", { class: "cloth linen" },
      h("p", { class: "game" }, "Warcraft III"),
      stitch(TITLE, { part: wordPart(list), cls: "word" }),
      h("ul", {}, list.map(([id, on, text, open]) => h("li", {},
        h("button", { type: "button", class: `part ${on ? "on" : ""}`, "data-k": `part-${id}`, onclick: open },
          stitch(MOTIFS[id], { part: on ? 1 : 0 }),
          h("span", {}, h("b", {}, PARTS[id]), h("small", {}, text)))))),
    ));
}

function ready() {
  const p = S.st.parts, have = [p.text.installed && "тексти", p.text.installed && p.text.campaigns && "кампанії", p.voice.installed && "озвучка"].filter(Boolean);
  const off = { disabled: !!S.busy }, all = have.length === 3;
  if (!p.text.installed) return {
    title: "Час грати українською",
    text: ["Встановимо тексти, кампанії та озвучку. Оригінальні файли збережемо, тож усе можна повернути."],
    body: [
      h("div", { class: "row" }, btn("install", S.busy === "plan" ? "Починаємо…" : "Встановити українську", () => startPlan({ text: true, campaigns: true, voice: true }), { kind: "main big", ...off })),
      h("p", { class: "hint" }, "Завантажимо близько 35 МБ і зберемо місії, це кілька хвилин. Перед записом у гру покажемо, що саме зміниться."),
      h("div", { class: "row quietly" }, btn("choose", "Обрати, що ставити", go("loc"), { kind: "quiet" }), btn("play", "Грати без змін", playGame, { kind: "quiet", ...off }))],
  };
  const missing = [!p.text.campaigns && "кампанії", !p.voice.installed && "озвучку"].filter(Boolean);
  return {
    title: all ? "Усе готово до бою" : "Можна грати українською",
    text: [all ? "Тексти, кампанії та озвучка на своїх місцях." : `Уже є: ${join(have)}. Можна додати ще ${join(missing)}.`],
    body: [
      h("div", { class: "row" }, btn("play", S.busy === "play" ? "Запускаємо…" : "Грати", playGame, { kind: "main big", ...off })),
      h("div", { class: "row quietly" },
        all ? btn("update", "Перевірити оновлення", () => startPlan({ text: true, campaigns: true, voice: true }), { kind: "quiet", ...off })
          : btn("add", `Додати ${join(missing)}`, go("loc"), { kind: "", ...off }))],
  };
}

/** Запис у гру обірвався (вимкнення, збій): частина файлів нова, частина стара. */
function broken() {
  const cut = unfinished(), has = (p) => cut.includes(p), off = { disabled: !!S.busy }, loc = has("text") || has("voice");
  if (!cut.length) return null;
  const finish = loc ? () => startPlan({ text: has("text"), campaigns: has("campaigns"), voice: has("voice") }) : go("skins");
  return {
    id: "unfinished", title: "Минулого разу не завершили",
    text: ["Роботу перервали посеред запису, тож у грі лише частина файлів. Завершіть її або поверніть оригінал."],
    body: [h("div", { class: "row" }, btn("finish", loc ? "Завершити встановлення" : "Перейти до скінів", finish, { kind: "main", ...off }),
      btn("undo-unfinished", "Повернути оригінал", () => actJob("undo", "/api/uninstall", { parts: cut.filter((p) => p !== "campaigns") }), off))],
  };
}

function step() {
  const j = activeJob();
  if (j) return jobPanel(j);
  const b = blocker() || broken() || ready(), p = S.st.parts;
  return h("section", { class: `step is-${b.id || "ready"}`, "aria-live": "off" },
    h("h1", { tabindex: "-1" }, b.title), b.text.map((t, i) => h("p", { class: i ? "" : "lead" }, t)), b.body,
    b.play && p.text.installed ? h("div", { class: "row quietly" }, btn("play", "Грати", playGame, { kind: "quiet", disabled: !!S.busy })) : null);
}

function where() {
  const g = S.st.game;
  if (!g.valid || !g.supported || activeJob()) return null;
  return h("div", { class: "where" }, h("span", {}, h("b", {}, "Гра знайдена"), ` · Warcraft III Classic 1.31`),
    g.env_overrides ? null : pickGame("quiet", "Інша тека"));
}

export const homeScreen = () => h("div", { class: "home" }, banner(), h("div", { class: "side" }, step(), where()));
