/* Своя озвучка: студія запису відкривається в браузері, бо там працює мікрофон. */
import { btn, h } from "./dom.js";
import { S, actJob, actState, closeJob, onDone } from "./state.js";
import { frame } from "./frame.js";
import { lines } from "./words.js";

const go = (screen) => document.dispatchEvent(new CustomEvent("go", { detail: screen }));

const open = () => actState("studio-start", "/api/studio/start");

/** Без реплік студія порожня, тож перше відкриття спершу дістає їх із гри. */
let openAfter = false;
const prepare = (thenOpen) => { openAfter = thenOpen; return actJob("originals", "/api/studio/originals"); };
onDone.originals = async () => { if (openAfter) { openAfter = false; closeJob(); await open(); } };

export function studioScreen() {
  const { studio: st, game: g } = S.st, off = !!S.busy, ready = g.valid && g.supported;
  const step = (title, text, ...actions) => h("li", {}, h("div", {}, h("h2", {}, title), h("p", {}, text)), h("div", { class: "row" }, actions));
  return frame({
    screen: "studio", motif: "voice", on: st.running, title: "Своя озвучка",
    intro: "Студія — це сторінка у вашому браузері, де ви озвучуєте юнітів власним голосом. Обираєте репліку, слухаєте оригінал, записуєте свій варіант.",
    body: h("ol", { class: "steps slab" },
      step("Репліки з вашої гри", st.originals ? `Готово: ${lines(st.originals)} є в студії.`
        : ready ? "Перед першим відкриттям дістанемо з гри англійські репліки: за ними студія складає перелік, і їх можна слухати. Самі файли гри не зміняться."
          : "Спершу вкажіть теку гри на головній: репліки беремо з неї.",
      st.originals ? btn("originals", "Підготувати знову", () => prepare(false), { disabled: off || !ready }) : null),
      step(st.running ? "Студія працює" : "Відкрийте студію", st.running ? "Вона відкрита у вашому браузері. Записуйте, скільки заманеться."
        : "Браузер попросить дозвіл на мікрофон. Потрібен лише він і тиха кімната.",
      btn("studio-start", S.busy === "studio-start" ? "Відкриваємо…" : !st.originals ? "Підготувати й відкрити студію" : st.running ? "Показати в браузері" : "Відкрити студію", st.originals ? open : () => prepare(true), { kind: "main", disabled: off || !(st.originals || ready) }),
      st.running ? btn("studio-stop", "Зупинити", () => actState("studio-stop", "/api/studio/stop"), { disabled: off }) : null),
      step("Почуйте себе у грі", "Обрані у студії репліки стають пакетом «Мій голос». Увімкніть його в українізації і встановіть.",
        btn("to-loc", "До вибору голосів", () => go("loc"), { disabled: off }))),
  });
}
