/* Картка пакунка скінів. Назва, автор і опис приходять від сторонніх людей — лише текстом. */
import { btn, details, h } from "./dom.js";
import { S } from "./state.js";
import { crest } from "./motifs.js";
import { stitch } from "./stitch.js";
import { movers } from "./voices.js";
import { skippedList } from "./plan.js";
import { files, short, size } from "./words.js";

/** Одна картинка на пакунок, поки список не оновився: перемальовування її не перезавантажує й не блимає. */
const pictures = new WeakMap();

function picture(p) {
  if (pictures.has(p)) return pictures.get(p);
  const box = h("div", { class: "pic linen" }), own = () => box.replaceChildren(stitch(crest(p.id)));
  // preview — лише назва файлу в пакунку, саму картинку віддає сервер
  if (p.preview) box.append(h("img", { src: `/skins/${encodeURIComponent(p.id)}/preview`, alt: "", onerror: own })); else own();
  pictures.set(p, box);
  return box;
}

/** Перетини лише з увімкненими: хто вище, того й видно. */
function overlaps(p, { ids, byId }) {
  const at = ids.indexOf(p.id);
  if (at < 0) return [];
  return (p.conflicts || []).filter((c) => ids.includes(c.with)).map((c) => {
    const name = `«${short(byId[c.with]?.title || c.with)}»`;
    return ids.indexOf(c.with) > at ? `Перекриває пакунок ${name}: ${files(c.files)}.` : `Під пакунком ${name}: ${files(c.files)} звідси не видно.`;
  });
}

export function skinCard(p, ctx) {
  const at = ctx.ids.indexOf(p.id), on = at >= 0, off = !!S.busy;
  const notes = overlaps(p, ctx), skipped = p.skipped || [];
  return h("li", { class: `skin slab ${on ? "on" : ""}` },
    picture(p),
    h("div", { class: "what" },
      h("h3", { title: p.title }, p.title || "Без назви"),
      h("p", { class: "by" }, [p.author && `Автор: ${short(p.author)}`, files(p.files), size(p.size_mb), p.has_models && "змінює моделі"].filter(Boolean).join(" · ")),
      p.description ? h("p", { class: "about", title: p.description }, p.description) : null,
      notes.map((t) => h("p", { class: "overlap" }, t)),
      skipped.length ? details(`skip-${p.id}`, `Не ставимо: ${files(skipped.length)}`, skippedList(skipped)) : null),
    h("div", { class: "side-actions" },
      on && ctx.ids.length > 1 ? movers(`skin-${p.id}`, p.title, at, ctx.ids.length - 1, (to) => ctx.move(at, to)) : null,
      h("label", { class: "switch" }, h("input", { type: "checkbox", "data-k": `skin-on-${p.id}`, checked: on, disabled: off, "aria-label": `Увімкнути «${p.title}»`, onchange: (e) => ctx.set(e.target.checked ? [p.id, ...ctx.ids] : ctx.ids.filter((x) => x !== p.id)) }), h("span", {}, on ? "Увімкнено" : "Вимкнено")),
      p.installed ? h("small", { class: "ingame" }, "зараз у грі") : btn(`skin-del-${p.id}`, "Видалити", () => ctx.remove(p), { kind: "quiet", disabled: off, "aria-label": `Видалити «${p.title}»` })));
}
