/* Схеми вишивки: один знак — один хрестик (r — червона нитка, k — чорна, . — порожнє полотно).
   Усе намальовано для цього проєкту; колір і розмір задає stitch.js. */

const LETTERS = {
  У: ["", "", "r...r", "r...r", "r...r", ".rrrr", "....r", "....r", "rrrr."],
  К: ["", "", "r...r", "r..r.", "r.r..", "rr...", "r.r..", "r..r.", "r...r"],
  Р: ["", "", "rrrr.", "r...r", "r...r", "rrrr.", "r....", "r....", "r...."],
  А: ["", "", "..r..", ".r.r.", "r...r", "r...r", "rrrrr", "r...r", "r...r"],
  Ї: ["k.k", "", "rrr", ".r.", ".r.", ".r.", ".r.", ".r.", "rrr"],
  Н: ["", "", "r...r", "r...r", "r...r", "rrrrr", "r...r", "r...r", "r...r"],
  С: ["", "", ".rrr.", "r...r", "r....", "r....", "r....", "r...r", ".rrr."],
  Ь: ["", "", "r....", "r....", "r....", "rrrr.", "r...r", "r...r", "rrrr."],
  О: ["", "", ".rrr.", "r...r", "r...r", "r...r", "r...r", "r...r", ".rrr."],
  Ю: ["", "", "r..rrr.", "r.r...r", "r.r...r", "rrr...r", "r.r...r", "r.r...r", "r..rrr."],
};

/** Слово → схема: літери в рядок з проміжком в одну клітинку. */
export function word(text) {
  const rows = Array.from({ length: 9 }, () => "");
  for (const [i, ch] of [...text].entries()) {
    const g = LETTERS[ch], w = Math.max(...g.map((r) => r.length));
    g.forEach((r, y) => { rows[y] += (i ? "." : "") + r.padEnd(w, "."); });
  }
  return rows;
}

/** Мотив кожної частини: літера «Ї» в ромбі, фортеця, співочий птах, щит. */
export const MOTIFS = {
  text: [
    ".......r.......",
    "......rkr......",
    ".....r...r.....",
    "....r.r.r.r....",
    "...r.......r...",
    "..r...rrr...r..",
    ".r.....r.....r.",
    "rk.....r.....kr",
    ".r.....r.....r.",
    "..r....r....r..",
    "...r..rrr..r...",
    "....r.....r....",
    ".....r...r.....",
    "......rkr......",
    ".......r.......",
  ],
  campaigns: [
    ".......rrrr....",
    ".......rrr.....",
    ".......k.......",
    "...kk.kkk.kk...",
    "...kkkkkkkkk...",
    "....kkkkkkk....",
    "....kk.k.kk....",
    "....kkkkkkk....",
    "....kkkkkkk....",
    "k.k.kk.k.kk.k.k",
    "kkkkkkkkkkkkkkk",
    "kk.kkkkkkkkk.kk",
    "kkkkkkrrrkkkkkk",
    "kkkkkrrrrrkkkkk",
    "kkkkkrrrrrkkkkk",
  ],
  voice: [
    "...............",
    ".........rrr...",
    "........rrrrr..",
    "........rrkrrkk",
    "k.......rrrrrk.",
    "rk......rrrr...",
    "rrk....rrrrr...",
    ".rrk..rrrrrrr..",
    ".rrrrrrkkkrrr..",
    "..rrrrrrkkkrr..",
    "...rrrrrrkrrr..",
    "....rrrrrrrr...",
    ".....rrrrrr....",
    ".......k.k.....",
    "......kk.kk....",
  ],
  skins: [
    ".kkkkkkkkkkkkk.",
    ".krrrrrkrrrrrk.",
    ".krrrrrkrrrrrk.",
    ".krr.rrkrr.rrk.",
    ".kr...rkr...rk.",
    ".krr.rrkrr.rrk.",
    ".krrrrrkrrrrrk.",
    ".kkkkkkkkkkkkk.",
    ".krrrrrkrrrrrk.",
    ".krrrrrkrrrrrk.",
    "..krr.rkr.rrk..",
    "..kr...k...rk..",
    "...krrrkrrrk...",
    "....krrkrrk....",
    "......kkk......",
  ],
  help: [
    "k......r......k",
    ".k....rkr....k.",
    "..k..r.r.r..k..",
    "...kr..r..rk...",
    "...rk..r..kr...",
    "..r..k.r.k..r..",
    ".r....krk....r.",
    "rkrrrrrkrrrrrkr",
    ".r....krk....r.",
    "..r..k.r.k..r..",
    "...rk..r..kr...",
    "...kr..r..rk...",
    "..k..r.r.r..k..",
    ".k....rkr....k.",
    "k......r......k",
  ],
};

/** Рушникова смуга: повторюваний раппорт 16×11, вишивається зліва направо під час роботи. */
export const BAND = [
  "r.......r.......",
  ".r.....r.r.....r",
  "..r...r...r...r.",
  "...r.r..r..r.r..",
  "k...r..rkr..r...",
  "kk.r..rkkkr..r.k",
  "k...r..rkr..r...",
  "...r.r..r..r.r..",
  "..r...r...r...r.",
  ".r.....r.r.....r",
  "r.......r.......",
];

/** Власний візерунок для пакунка без зображення: стала симетрична схема, виведена з його id. */
export function crest(id) {
  let h = 2166136261;
  for (const c of String(id)) h = Math.imul(h ^ c.codePointAt(0), 16777619) >>> 0;
  const next = () => { h ^= h << 13; h >>>= 0; h ^= h >>> 17; h ^= h << 5; h >>>= 0; return h / 4294967296; };
  const q = Array.from({ length: 7 }, (_, y) => Array.from({ length: 7 }, (_, x) => {
    const d = x + y, n = next();
    return d < 4 || d > 11 ? "." : n < 0.34 ? "r" : n < 0.52 ? "k" : ".";
  }));
  for (let i = 0; i < 7; i++) q[i][6 - i] = "r";                   // ромб тримає форму за будь-якого id
  const row = (r) => r.join("") + r.slice(0, 6).reverse().join("");
  const top = q.map(row);
  return [...top, ...top.slice(0, 6).reverse()];
}
