/* Хрестик: малює схему з motifs.js як SVG. Не вишите — лише проколи в полотні, вишите — нитка. */
import { BAND } from "./motifs.js";

const NS = "http://www.w3.org/2000/svg";
const THREAD = { r: "var(--red-thread)", k: "var(--black-thread)" };
const HEX = { r: "#9c2420", k: "#26262c" };

/** Шлях одного кольору: два короткі штрихи на клітинку. */
function crosses(rows, color) {
  let d = "";
  rows.forEach((row, y) => [...row].forEach((c, x) => {
    if (c === color) d += `M${x + .16} ${y + .16}l.68 .68M${x + .84} ${y + .16}l-.68 .68`;
  }));
  return d;
}

function holes(rows) {
  let d = "";
  rows.forEach((row, y) => [...row].forEach((c, x) => { if (c !== "." && c) d += `M${x + .5} ${y + .5}h.01`; }));
  return d;
}

function path(d, stroke, width) {
  const p = document.createElementNS(NS, "path");
  p.setAttribute("d", d); p.setAttribute("stroke-width", width); p.setAttribute("stroke-linecap", "round");
  p.style.stroke = stroke; p.style.fill = "none";
  return p;
}

/** Мотив або слово. `part` від 0 до 1 — яка частина вже вишита (зліва направо, цілими стовпчиками). */
export function stitch(rows, { part = 1, label = "", cls = "" } = {}) {
  const w = Math.max(...rows.map((r) => r.length)), h = rows.length;
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("viewBox", `0 0 ${w} ${h}`);
  svg.setAttribute("class", `stitch ${cls}`);
  if (label) { svg.setAttribute("role", "img"); svg.setAttribute("aria-label", label); } else svg.setAttribute("aria-hidden", "true");
  if (part < 1) svg.append(path(holes(rows), "var(--hole)", .42));
  const g = document.createElementNS(NS, "g");
  const upto = Math.round(w * part), done = rows.map((r) => r.slice(0, upto));
  for (const c of ["r", "k"]) g.append(path(crosses(done, c), THREAD[c], .27));
  svg.append(g);
  return svg;
}

function tile(draw) {
  const w = BAND[0].length, h = BAND.length;
  return `url("data:image/svg+xml,${encodeURIComponent(
    `<svg xmlns="${NS}" viewBox="0 0 ${w} ${h}" width="${w * 4}" height="${h * 4}" fill="none" stroke-linecap="round">${draw}</svg>`)}")`;
}

/** Смуга прогресу — тло CSS: `--band` (нитка) і `--band-holes` (проколи). Викликається один раз при старті. */
export function installBand() {
  const root = document.documentElement.style;
  root.setProperty("--band", tile(["r", "k"].map((c) => `<path d="${crosses(BAND, c)}" stroke="${HEX[c]}" stroke-width=".27"/>`).join("")));
  root.setProperty("--band-holes", tile(`<path d="${holes(BAND)}" stroke="#8d8164" stroke-width=".42"/>`));
}
