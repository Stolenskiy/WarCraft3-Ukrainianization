/* Підсумок плану людською мовою та тексти успішного завершення. */
import { btn, details, h } from "./dom.js";
import { S, actJob, closeJob } from "./state.js";
import { files, lines, missions, join } from "./words.js";

/** Скільки реплік справді запишемо: `files` може рахувати й ті, що вже на місці. */
const voiceWrites = (v) => !v ? 0 : v.files >= (v.same || 0) ? v.files - (v.same || 0) : v.files;

const fact = (title, text) => h("li", {}, h("b", {}, title), h("span", {}, text));

function textFact(t) {
  const write = (t.new || 0) + (t.update || 0);
  if (!write) return "уже найновіші, змін немає";
  return [t.new && `нових файлів: ${t.new}`, t.update && `оновлених: ${t.update}`, t.same && `без змін: ${t.same}`].filter(Boolean).join(", ");
}

const SHOW = 200;                                       // у великому пакунку пропущених буває тисячі
const skippedList = (items) => h("ul", { class: "skipped" }, items.slice(0, SHOW).map((s) => h("li", {}, h("code", {}, s.rel), " ", s.reason)),
  items.length > SHOW ? h("li", {}, `…і ще ${files(items.length - SHOW)}`) : null);

export function planSheet(j) {
  const r = j.result || {}, { text: t, voice: v } = r;
  const write = (t ? (t.new || 0) + (t.update || 0) : 0) + voiceWrites(v);
  const skipped = [...(t?.skipped || []), ...(v?.skipped || [])], g = S.st.game;
  const stop = g.running ? "Спершу вийдіть із гри: поки вона відкрита, файли змінювати не можна."
    : !g.writable ? "Немає дозволу змінювати файли гри." : null;
  const facts = h("ul", { class: "facts" },
    t && fact(t.campaigns ? "Тексти, меню й кампанії" : "Тексти й меню", textFact(t)),
    t && (t.campaigns ? fact("З них кампанії", `${missions(t.campaigns)} з українськими текстами`) : fact("Кампанії", "не обрано, місії лишаться як є")),
    v && fact("Озвучка", voiceWrites(v) ? `запишемо ${lines(voiceWrites(v))}${v.same ? `, ще ${lines(v.same)} вже на місці` : ""}` : "уже найновіша, змін немає"),
    r.local_files === false && fact("Налаштування", "дозволимо грі українські файли"));
  if (!write && r.local_files !== false) return [
    h("h1", { tabindex: "-1" }, "Оновлювати нічого"), h("p", { class: "lead" }, "У грі вже найновіша українізація."),
    h("div", { class: "row" }, btn("job-close", "Добре", closeJob, { kind: "main" }))];
  return [
    h("h1", { tabindex: "-1" }, "Ось що зміниться у грі"),
    h("div", { class: "linen sheet" }, facts,
      (r.warnings || []).map((w) => h("p", { class: "warn" }, w)),
      skipped.length ? details("plan-skipped", `Не чіпатимемо: ${files(skipped.length)}`, skippedList(skipped)) : null),
    h("p", { class: stop ? "stop" : "hint", role: stop ? "alert" : null }, stop || "Оригінальні файли збережемо. Повернути їх можна будь-коли однією кнопкою."),
    h("div", { class: "row" },
      btn("apply", "Встановити", () => actJob("apply", "/api/apply", { id: j.id }), { kind: "main", disabled: !!S.busy || !!stop }),
      btn("job-close", "Не зараз", closeJob, { disabled: !!S.busy })),
  ];
}

export { skippedList };

export function resultText(j) {
  const r = j.result || {};
  if (j.kind === "apply") {
    const p = S.st.parts, got = [r.text && "тексти", r.text && p.text.campaigns && "кампанії", r.voice && "озвучка"].filter(Boolean);
    return { title: "Готово, гра українською", play: true, text: [
      got.length ? `Встановлено: ${join(got)}.` : "Усе на своїх місцях.",
      S.st.local_files === false ? "У грі ще вимкнено читання українських файлів. Увімкніть його на головній." : "Можна запускати гру.",
    ] };
  }
  if (j.kind === "uninstall") {
    const kept = ((r.text || {}).kept || 0) + ((r.voice || {}).kept || 0) + ((r.skins || {}).kept || []).length;
    return { title: "Оригінал повернуто", text: [kept ? `Деякі файли (${kept}) ми не чіпали: після встановлення їх змінили або прибрали не ми. Решта така, як була.` : "Гра знову така, якою була.", "Українське можна поставити ще раз будь-коли."] };
  }
  if (j.kind === "skins") {
    const n = S.st.parts.skins.installed.length;
    return { title: n ? "Скіни застосовано" : "Оригінальний вигляд повернуто", play: n > 0, text: [n ? "Нові моделі й текстури побачите після запуску гри." : "Усі скіни прибрано з гри."] };
  }
  if (j.kind === "import") return { title: "Пакунок додано", text: ["Увімкніть його в переліку скінів і застосуйте."] };
  if (j.kind === "originals") return { title: "Оригінали готові", text: ["Тепер у студії можна слухати оригінальну репліку перед записом своєї."] };
  return { title: "Готово", text: [] };
}
