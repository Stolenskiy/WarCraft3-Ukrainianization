/* Гра й довідка: тека гри, налаштування, корисні теки, подяки. */
import { btn, details, h } from "./dom.js";
import { S, actState } from "./state.js";
import { findGame, fixedRoot, gamePathForm, openFolder, pickGame } from "./blocks.js";
import { frame } from "./frame.js";
import { size } from "./words.js";

const NAMES = { "classic-1.31": "Warcraft III Classic 1.31", reforged: "Warcraft III: Reforged, не підтримується", legacy: "Warcraft III до 1.31, не підтримується" };
const link = (href, text) => h("a", { href, target: "_blank", rel: "noopener noreferrer" }, text);

function game() {
  const g = S.st.game;
  return h("section", {}, h("h2", {}, "Тека гри"),
    h("p", {}, g.valid ? NAMES[g.flavor] || "Версію не впізнано" : "Гру не знайдено"),
    g.path ? h("p", { class: "pathline" }, h("code", {}, g.path)) : null,
    g.env_overrides ? fixedRoot() : [h("div", { class: "row" }, pickGame("", "Вказати іншу теку"), findGame()), details("typed-path", "Ввести шлях уручну", gamePathForm())]);
}

function localFiles() {
  const v = S.st.local_files;
  return h("section", {}, h("h2", {}, "Українські файли у грі"),
    h("p", {}, v ? "Гра читає додаткові файли. Усе гаразд." : v === false ? "У грі вимкнено читання додаткових файлів, тож українського не буде видно."
      : "Не вдалося дізнатися, чи гра читає додаткові файли. Якщо у грі все англійською, натисніть кнопку."),
    v ? null : h("div", { class: "row" }, btn("local-files", "Увімкнути", () => actState("local-files", "/api/local-files"), { kind: v === false ? "main" : "", disabled: !!S.busy })),
    h("p", { class: "hint" }, "У самій грі це налаштування зветься Allow Local Files."));
}

const folders = () => h("section", {}, h("h2", {}, "Теки"),
  h("p", {}, S.st.cache_mb ? `Завантажене займає ${size(S.st.cache_mb)}. Не видаляйте: з ним оновлення швидші.` : "Ще нічого не завантажено."),
  h("div", { class: "row" }, S.st.game.valid ? [openFolder("game", "Тека гри"), openFolder("backups", "Копії оригіналів")] : null, openFolder("skins", "Мої скіни"), openFolder("data", "Дані лаунчера")));

const credits = () => h("section", { class: "linen sheet" }, h("h2", {}, "Хто це зробив"),
  h("p", {}, "Переклад текстів: спільнота ", link("https://github.com/warcraft-in-ua/WarCraft3-Reforged-Ukrainian", "warcraft-in-ua"), "."),
  h("p", {}, "Голоси: автори пакетів, ліцензія ", link("https://creativecommons.org/licenses/by/4.0/deed.uk", "CC BY 4.0"), "."),
  h("p", {}, "Це неофіційний фанатський проєкт. Він некомерційний і не пов'язаний із Blizzard Entertainment. Warcraft III — торговельна марка Blizzard, файлів гри тут немає."),
  h("p", { class: "ver" }, `Версія лаунчера: ${S.st.version}`));

export const helpScreen = () => frame({
  screen: "help", motif: "help", title: "Гра й довідка", intro: [],
  body: h("div", { class: "help" }, h("div", { class: "slab" }, game(), localFiles(), folders()), credits()),
});
