/* Слова для гравця: відмінки, розміри, назви частин. */

export function plural(n, one, few, many) {
  const d = n % 10, h = n % 100;
  return d === 1 && h !== 11 ? one : d >= 2 && d <= 4 && (h < 12 || h > 14) ? few : many;
}

const num = (n) => Number(n || 0).toLocaleString("uk-UA");
const count = (...f) => (n) => `${num(n)} ${plural(n, ...f)}`;

export const files = count("файл", "файли", "файлів");
export const lines = count("репліка", "репліки", "реплік");
export const missions = count("карта", "карти", "карт");
export const units = count("юніт", "юніти", "юнітів");

export const size = (mb) => mb >= 1000 ? `${(mb / 1000).toLocaleString("uk-UA", { maximumFractionDigits: 1 })} ГБ`
  : mb > 0 && mb < 1 ? "менше 1 МБ" : `${num(Math.round(mb || 0))} МБ`;

/** Чужі назви бувають дуже довгі: у реченнях показуємо початок. */
export const short = (s, max = 48) => { const t = [...String(s)]; return t.length > max ? `${t.slice(0, max - 1).join("").trimEnd()}…` : t.join(""); };

/** «тексти, кампанії та озвучка» */
export const join = (a) => a.length < 2 ? a.join("") : `${a.slice(0, -1).join(", ")} та ${a[a.length - 1]}`;

export const RACES = { human: "Альянс", orc: "Орда", undead: "Нежить", nightelf: "Нічні ельфи", neutral: "Нейтральні", creeps: "Нейтральні", critters: "Тварини", naga: "Наґи", demon: "Демони" };

/** coverage {раса: {юніт: кількість}} → «Орда: 14 юнітів, Альянс: 3 юніти» */
export function coverageText(cov) {
  if (!cov || typeof cov !== "object") return "";
  return Object.entries(cov).map(([race, u]) => `${RACES[race] || race}: ${units(typeof u === "object" ? Object.keys(u).length : Number(u))}`).join(" · ");
}

export const PARTS = { text: "Тексти й меню", campaigns: "Кампанії", voice: "Озвучка", skins: "Скіни" };
