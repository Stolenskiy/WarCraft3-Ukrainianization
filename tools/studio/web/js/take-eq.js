/* EQ окремого дубля: діалог із повним редактором (eq-editor.js); профіль дубля ЗАМІНЮЄ груповий
   і на експорті (svc/eq_svc.py), і під час прослуховування (eq-live.playProf). Незбережена правка
   чута одразу: TEQ.prof підмінює профіль, поки діалог відкритий. */
import { post } from "./api.js";
import { stopPlay } from "./audio.js";
import { eqDraw, eqEditorSetup, eqSvg, eqTable } from "./eq-editor.js";
import { EQ, TEQ, eqClone, eqPlain } from "./eq-live.js";
import { putPhrase } from "./phrase.js";
import { cur, ids } from "./state.js";
import { toast } from "./toast.js";
import { esc } from "./util.js";

const TE = { prof: null, sel: 0 };     // стан редактора дубля (як EQ, але локальний)
let take = null, where = null, prev = null, box = null;

const groupProf = () => {              // груповий профіль — база для нового профілю дубля
  const p = EQ.data && EQ.data.profiles.find((x) => x.id === EQ.data.selected);
  return p ? eqClone(eqPlain(p)) : { name: "Груповий", enabled: true, gain_db: 0, amount: 1, bands: [] };
};

const draw = () => eqDraw(TE, "teqCurve", "#takeEq");
const live = () => { TEQ.prof = TE.prof; };   // правку чути одразу на ▶ цього дубля

function render() {
  const P = TE.prof, amt = Math.round((P.amount ?? 1) * 100);
  box.querySelector(".takeeq-body").innerHTML = `
    <p class="eq-hint">Свій EQ цього дубля — діє замість групового «${esc(EQ.data?.profiles.find((x) => x.id === EQ.data?.selected)?.name || "профілю")}».
      Слухайте ▶ дубля — звучить із правками; у файл гри потрапляє після «Зберегти».</p>
    ${eqSvg(TE, "teqCurve")}
    <label class="eq-sl">Сила <output>${amt} %</output>
      <input type="range" data-teq="amount" aria-label="Сила профілю" min="0" max="200" step="5" value="${amt}"></label>
    <label class="eq-sl">Загальний рівень <output>${P.gain_db} дБ</output>
      <input type="range" data-teq="gain" aria-label="Загальний рівень" min="-12" max="12" step="0.5" value="${P.gain_db}"></label>
    <label class="switch"><input type="checkbox" data-teq="enabled" ${P.enabled ? "checked" : ""}><span></span>Увімкнено</label>
    ${eqTable(TE)}`;
  const rb = box.querySelector("[data-teq-reset]");   // після першого збереження скидання вже можливе
  if (rb) rb.disabled = !prev;
  draw();
}

const savedTake = (res) => res.takes.find((x) => x.file === take.file);

async function save(profile) {
  try {
    const res = await post("/api/take/eq", { ...where, file: take.file, profile });
    putPhrase(where, res);
    return res;
  } catch (e) { toast(e.message, true); return null; }
}

async function onSave() {
  const file = take.file, where0 = where, wasPrev = prev;   // тост-undo живе після close(): take вже null
  const res = await save(TE.prof);
  if (!res) return;
  const t = savedTake(res);
  prev = t.eq;
  TE.prof = eqClone(eqPlain(t.eq));
  TEQ.prof = TE.prof;
  render();
  toast(`EQ дубля ${t.n} збережено: «${t.eq.name}»`, false, 5000, async () => {
    const r = await post("/api/take/eq", { ...where0, file, profile: wasPrev });
    putPhrase(where0, r);
    if (TEQ.file === file) {
      prev = r.takes.find((x) => x.file === file).eq || null;
      TE.prof = eqClone(eqPlain(prev || groupProf()));
      TEQ.prof = TE.prof;
      render();
    }
  });
}

async function onReset() {
  const file = take.file, where0 = where, wasPrev = prev;
  const res = await save(null);
  if (!res) return;
  prev = null;
  TE.prof = groupProf();
  TEQ.prof = TE.prof;
  render();
  toast("EQ дубля скинуто — діє груповий профіль", false, 5000, async () => {
    const r = await post("/api/take/eq", { ...where0, file, profile: wasPrev });
    putPhrase(where0, r);
    if (TEQ.file === file) {
      prev = r.takes.find((x) => x.file === file).eq || null;
      TE.prof = eqClone(eqPlain(prev || groupProf()));
      TEQ.prof = TE.prof;
      render();
    }
  });
}

function close() {
  TEQ.file = null; TEQ.prof = null; take = null;
  box.close();
}

export function openTakeEq(p, file) {
  const t = p.takes.find((x) => x.file === file);
  if (!t) return;
  stopPlay();
  take = t;
  where = ids(p);
  prev = t.eq || null;
  TE.prof = eqClone(eqPlain(t.eq || groupProf()));
  TE.sel = 0;
  TEQ.file = file;
  TEQ.prof = TE.prof;
  box.innerHTML = `
    <div class="modal-head"><h3>EQ дубля ${t.n || "?"}</h3><button class="btn icon" data-teq-close title="Закрити (Esc)">✕</button></div>
    <div class="modal-body takeeq-body"></div>
    <div class="takeeq-foot">
      <button class="btn primary" data-teq-save>Зберегти</button>
      <button class="btn quiet" data-teq-reset${t.eq ? "" : " disabled"}>Скинути до групового</button>
      <button class="btn quiet" data-teq-close>Закрити</button>
    </div>`;
  render();
  box.showModal();
}

/** Один <dialog> на сторінку; слухачі (редактор, input, click) — один раз, перемальовується лише вміст. */
export function takeEqSetup() {
  box = document.createElement("dialog");
  box.id = "takeEq";
  document.body.appendChild(box);
  eqEditorSetup(box, () => {}, TE, live, draw);
  box.addEventListener("close", close);
  box.addEventListener("cancel", close);
  box.addEventListener("input", (e) => {          // слайдери, чекбокс і таблиця смуг — живе оновлення
    const el = e.target, d = el.dataset;
    if (d.eq !== undefined && d.i !== undefined) {   // числові поля таблиці (freq/gain/q)
      const b = TE.prof.bands[+d.i];
      if (!b) return;
      const v = +el.value;
      if (d.eq === "freq") b.freq_hz = Math.max(20, Math.min(20000, v));
      else if (d.eq === "gain") b.gain_db = Math.max(-12, Math.min(12, v));
      else if (d.eq === "q") b.q = Math.max(0.1, Math.min(18, v));
      live(); draw();
    } else if (d.teq === "amount") {
      TE.prof.amount = +el.value / 100;
      live(); draw();
      const a = box.querySelector(".takeeq-body output");
      if (a) a.textContent = `${Math.round((TE.prof.amount ?? 1) * 100)} %`;
    } else if (d.teq === "gain") {
      TE.prof.gain_db = +el.value;
      live(); draw();
      const g = box.querySelectorAll(".takeeq-body output")[1];
      if (g) g.textContent = `${TE.prof.gain_db} дБ`;
    } else if (d.teq === "enabled") {
      TE.prof.enabled = el.checked;
      live(); draw();
    }
  });
  box.addEventListener("click", (e) => {
    if (e.target === box) return close();           // клік по backdrop (поза .modal-вмістом)
    const el = e.target.closest("button, tr[data-row]");
    if (!el) return;
    const d = el.dataset;
    if (d.row !== undefined) return;                // виділення рядка — в eqEditorSetup
    if (d.teqClose !== undefined) return close();
    if (d.teqSave !== undefined) return onSave();
    if (d.teqReset !== undefined && !el.disabled) return onReset();
  });
}
