/* Українізація: що ставити, чиїм голосом, і як повернути оригінал. */
import { btn, h } from "./dom.js";
import { S, actJob, redraw, startPlan } from "./state.js";
import { blockNote, canWrite } from "./blocks.js";
import { confirm } from "./dialog.js";
import { frame } from "./frame.js";
import { voiceList, hasVoice } from "./voices.js";
import { files, lines } from "./words.js";

const UNDO = {
  text: ["Повернути оригінальні тексти?", "Приберемо українські тексти й кампанії та повернемо файли, які були у грі."],
  voice: ["Повернути оригінальну озвучку?", "Приберемо українські репліки. Юніти знову говоритимуть так, як раніше."],
};

async function undo(part) {
  const [title, text] = UNDO[part];
  if (await confirm({ title, text, yes: "Повернути оригінал" })) actJob("undo", "/api/uninstall", { parts: [part] });
}

function option(id, { name, text, state, locked, on, part, extra }) {
  return h("li", { class: `option ${on ? "on" : ""}` },
    h("label", {},
      h("input", { type: "checkbox", "data-k": `opt-${id}`, checked: on, disabled: !!locked, onchange: (e) => toggle(id, e.target.checked) }),
      h("span", {}, h("b", {}, name), h("span", { class: "about" }, text))),
    h("div", { class: "state" }, h("span", { class: state ? "yes" : "no" }, state || "не встановлено"),
      part && state ? btn(`undo-${part}`, "Повернути оригінал", () => undo(part), { kind: "quiet", disabled: !canWrite() }) : null),
    extra);
}

function toggle(id, on) {
  const d = S.draft;
  d[id] = on;
  if (id === "text" && !on) d.campaigns = false;       // місії спираються на тексти
  if (id === "campaigns" && on) d.text = true;
  redraw();
}

export function locScreen() {
  const p = S.st.parts, d = S.draft, kept = p.text.installed && p.text.campaigns;
  const campaigns = d.text && (d.campaigns || kept), voiceReady = !d.voice || hasVoice();
  const any = d.text || d.voice;
  const fresh = (!d.text || p.text.installed) && (!campaigns || kept) && (!d.voice || p.voice.installed);
  return frame({
    screen: "loc", motif: "text", on: p.text.installed, title: "Українізація",
    intro: "Оберіть, що має бути українською. Спершу покажемо зміни, і лише потім запишемо їх у гру.",
    body: [blockNote(), h("ul", { class: "options slab" },
      option("text", { name: "Тексти й меню", text: "Інтерфейс, описи юнітів, здібностей і предметів, підказки з гарячими клавішами.", on: d.text, part: "text", state: p.text.installed && files(p.text.files) }),
      option("campaigns", { name: "Кампанії", text: kept ? "Місії обох кампаній. Оновлюються й прибираються разом із текстами."
        : "Місії обох кампаній. Завантаження близько 35 МБ, ще кілька хвилин на збирання.", on: campaigns, locked: kept && d.text, state: kept && "встановлено" }),
      option("voice", { name: "Озвучка", text: "Юніти говорять голосами людей зі спільноти.", on: d.voice, part: "voice", state: p.voice.installed && lines(p.voice.files), extra: d.voice ? voiceList() : null }))],
    foot: [h("p", { class: "hint" }, !any ? "Оберіть хоча б одну частину." : !voiceReady ? "Оберіть голос, у якому є репліки, або вимкніть озвучку." : "Поки що у грі нічого не змінюємо."),
      btn("plan", S.busy === "plan" ? "Починаємо…" : fresh && any ? "Перевірити оновлення" : "Показати, що зміниться",
        () => startPlan({ text: d.text, campaigns, voice: d.voice }), { kind: "main", disabled: !canWrite() || !any || !voiceReady })],
  });
}
