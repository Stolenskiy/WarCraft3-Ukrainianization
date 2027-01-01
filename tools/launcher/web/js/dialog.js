/* Запитання перед незворотною або важливою дією. Повертає true, якщо гравець погодився. */
import { btn, h } from "./dom.js";

export function confirm({ title, text, yes, no = "Ні, залишити" }) {
  return new Promise((done) => {
    const back = document.activeElement;
    const box = h("dialog", { class: "ask", "aria-labelledby": "askTitle" },
      h("h2", { id: "askTitle" }, title),
      ...[].concat(text).map((t) => h("p", {}, t)),
      h("div", { class: "row end" },
        btn("ask-no", no, () => box.close("no")),
        btn("ask-yes", yes, () => box.close("yes"), { kind: "main" })));
    box.addEventListener("close", () => { box.remove(); back?.focus?.(); done(box.returnValue === "yes"); });
    document.body.append(box);
    box.showModal();
  });
}
