/* Скіни: стос пакунків, де верхній накриває нижні. В API порядок зворотний: останній у списку перемагає. */
import { btn, details, h } from "./dom.js";
import { post } from "./api.js";
import { S, act, actJob, redraw, unfinished } from "./state.js";
import { blockNote, canWrite, typedPath } from "./blocks.js";
import { confirm } from "./dialog.js";
import { frame } from "./frame.js";
import { skinCard } from "./skin-card.js";
import { moved } from "./voices.js";
import { short } from "./words.js";

const same = (a, b) => a.length === b.length && a.every((x, i) => x === b[i]);
const inGame = () => [...(S.skins.installed || [])].reverse();

/** Увімкнені пакунки згори вниз: чернетка гравця або те, що застосовано. */
function stack() {
  if (S.draft.skins) return S.draft.skins;
  const applied = S.skins.packs.filter((p) => p.enabled).map((p) => p.id).reverse();
  return applied.length ? applied : inGame();
}

const edit = (ids) => { S.draft.skins = ids; redraw(); };

async function importPack(body, key) {
  await act(key, async () => {
    const before = new Set(S.skins.packs.map((p) => p.id)), draft = S.draft.skins;
    S.skins = await post("/api/skins/import", body);
    S.draft.skins = draft;
    const fresh = S.skins.packs.filter((p) => !before.has(p.id)).map((p) => p.id);
    if (fresh.length) S.draft.skins = [...fresh, ...stack().filter((id) => !fresh.includes(id))];
    S.draft.skinPath = "";
  });
}

async function apply(ids) {
  const first = !S.st.parts.skins.installed.length && !S.netOk;
  if (ids.length && first) {
    const ok = await confirm({ title: "Перш ніж змінювати скіни", text: [S.skins.warning || "Гра в мережі зі скінами не перевірена.", "Якщо щось піде не так, поверніть оригінал на цьому ж екрані."], yes: "Зрозуміло, застосувати", no: "Не зараз" });
    if (!ok) return;
    S.netOk = true;
  }
  await actJob("skins", "/api/skins/apply", { enabled: [...ids].reverse(), ack_network: true });
}

async function restore() {
  if (await confirm({ title: "Повернути оригінальний вигляд?", text: "Приберемо всі скіни з гри. Самі пакунки лишаться тут, їх можна ввімкнути знову.", yes: "Повернути оригінал" })) apply([]);
}

async function remove(p) {
  if (!await confirm({ title: `Видалити «${short(p.title)}»?`, text: "Видалимо копію пакунка, яку зберігає лаунчер, і звільнимо місце на диску. Гра від цього не зміниться.", yes: "Видалити пакунок" })) return;
  await act("skin-remove", async () => {
    const draft = S.draft.skins?.filter((id) => id !== p.id) ?? null;
    S.skins = await post("/api/skins/remove", { id: p.id });
    S.draft.skins = draft;
  });
}

function adding() {
  const off = !!S.busy, b = (k, label, pick) => btn(k, S.busy === k ? "Додаємо…" : label, () => importPack({ pick }, k), { disabled: off });
  const copying = S.busy === "skin-path", picking = S.busy === "skin-zip" || S.busy === "skin-folder";
  return h("div", { class: "adding", "aria-busy": copying || picking }, h("div", { class: "row" }, b("skin-zip", "Додати архів .zip", "zip"), b("skin-folder", "Додати теку", "folder")),
    details("skin-typed", "Ввести шлях уручну", typedPath("skin-path", "Шлях до архіву або теки", "skinPath", (path) => importPack({ path }, "skin-path"), "", "Додати")),
    copying || picking ? h("div", { class: "copying", role: "status" }, h("div", { class: "band unknown", "aria-hidden": "true" }, h("i")),
      h("p", {}, picking ? "Оберіть пакунок у вікні, що відкрилося. Далі ми перевіримо його й скопіюємо: великий потребує часу." : "Перевіряємо й копіюємо пакунок. Великий потребує часу.")) : null);
}

export function skinsScreen() {
  const sk = S.skins, base = { screen: "skins", motif: "skins", on: S.st.parts.skins.installed.length > 0, title: "Скіни", intro: "Інший вигляд юнітів, будівель та інтерфейсу. Додайте пакунок, увімкніть його й застосуйте." };
  if (!sk) return frame({ ...base, body: h("p", { class: "hint" }, "Розкладаємо пакунки…") });
  const ids = stack().filter((id) => sk.packs.some((p) => p.id === id)), byId = Object.fromEntries(sk.packs.map((p) => [p.id, p]));
  const rest = sk.packs.filter((p) => !ids.includes(p.id)), cut = unfinished().includes("skins"), dirty = cut || !same(ids, inGame());
  const ctx = { ids, byId, remove, set: edit, move: (i, to) => edit(moved(ids, i, to)) };
  const group = (title, hint, list) => list.length ? h("section", { class: "stack" }, h("h2", {}, title), hint && h("p", { class: "hint" }, hint), h("ol", {}, list.map((p) => skinCard(p, ctx)))) : null;
  return frame({
    ...base,
    body: [blockNote(), adding(),
      !sk.packs.length ? h("div", { class: "linen sheet empty" }, h("h2", {}, "Тут поки порожньо"), h("p", {}, "Пакунки скінів для Warcraft III роблять гравці, наприклад на сайті Hive Workshop. Завантажте архів і додайте його кнопкою вище.")) : null,
      group("Увімкнені", ids.length > 1 ? "Пакунки лежать стосом: якщо два змінюють те саме, видно верхній." : "", ids.map((id) => byId[id])),
      group("Вимкнені", "", rest)],
    foot: sk.packs.length ? [
      h("p", { class: "hint" }, cut ? "Минулого разу скіни записалися не повністю: застосуйте їх ще раз або поверніть оригінал." : dirty ? "Є зміни, яких ще немає у грі." : ids.length ? "У грі зараз саме такі скіни." : "У грі оригінальний вигляд."),
      inGame().length ? btn("skins-restore", "Повернути оригінал", restore, { disabled: !canWrite() }) : null,
      btn("skins-apply", "Застосувати", () => apply(ids), { kind: "main", disabled: !dirty || !canWrite() })] : null,
  });
}
