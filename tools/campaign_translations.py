"""Власні українські переклади рядків усередині кампанійних карт (war3map.wts).

Upstream-пак (warcraft-in-ua, ADR 0006) перекладає кампанії майже повністю, але частина
рядків лишається англійською: імена мовників, цілі завдань, підказки, заголовки інтерлюдій.
Тут — НАШІ переклади цих рядків (у git можна: це власна робота, не текст upstream/Blizzard).

Ключі STRINGS — відбитки EN-тексту (перші 16 hex sha1 від нормалізованого тексту, text_key()):
upstream перенумеровує STRING-id, пересохраняючи карти, але неперекладений рядок лишається
з дослівним EN-текстом, тож відбиток переживає перенумерацію, а сам EN-текст у git не потрапляє.

Застосування: tools/textpack.py (build) патчить карти з повного upstream-кешу перед
встановленням; облік — tools/check_text_coverage.py.

  STRINGS      — «ім'я файлу карти» → {відбиток EN-тексту: український текст}
  KEEP_EN      — значення, що свідомо лишаються англійськими в усіх мовах
  PLACEHOLDERS — службові значення рушія, гравцю не показуються (поза підрахунком)
  CREDITS_MAPS — титри-карти (перелік співробітників Blizzard): перекладу немає
"""
from __future__ import annotations

import hashlib
import os

KEEP_EN = {"Blizzard Entertainment"}              # торговельна марка: однакова в усіх локалізаціях
PLACEHOLDERS = {"(null)"}                        # артефакт редактора, не ігровий рядок
FDF_KEEP_EN = {"BLIZZARD", "KEY_BATTLE_NET"}     # id у UI/framedef: торговельні марки Blizzard/Battle.net
CREDITS_MAPS = {"bonuscredits.w3m", "warcraftiiicredits.w3m",
                "war3xbonuscredits.w3x", "war3xregularcreditsice.w3x"}


def text_key(v: str) -> str:
    """Відбиток рядка wts: нормалізуємо пробіли, знімаємо закривачі кольору |r."""
    return hashlib.sha1(" ".join(v.replace("|r", "").split()).strip().encode("utf-8")).hexdigest()[:16]


STRINGS: dict[str, dict[str, str]] = {
    'human01.w3m': {
        'a50e23e31b207d92': 'Бенедикт',
    },
    'human02.w3m': {
        '5f1a552d1640a224': '|cff32CD32ПІДКАЗКА|r - Натисніть кнопку призову до зброї на вашій ратуші, щоб перетворити Ваших селян на ополчення.',
    },
    'human02interlude.w3m': {
        '52585195d10337dd': 'Джайна Праудмур',
    },
    'human03.w3m': {
        '217e96bd0c20188a': '|cffffcc00ГОЛОВНЕ ЗАВДАННЯ|r\r\nДослідіть села\r\n  - Розвідайте околиці\r\n  - Артас мусить вижити\r\n  - Джайна мусить вижити',
        '5d6d2122e7bcf380': 'Стейсі',
        '85dae5795205b0ee': 'Ахіллес',
        '07e68a503e21a94d': '|cffffcc00ГОЛОВНЕ ЗАВДАННЯ ВИКОНАНО|r\r\nЗерновий склад',
        '3c7ef0ff1ddc48bb': "|cff87CEEBОТРИМАНИЙ НОВИЙ ЮНІТ|r\r\nЖрець - заклинач підтримки. Спочатку може накладати заклинання зцілення, яке лікує зранені війська. Також може вивчити закляття розсіяти магію та внутрішнє полум'я.",
        '1ea9ce905999b178': '|cffffcc00ГОЛОВНЕ ЗАВДАННЯ ВИКОНАНО|r\r\nДослідіть села',
        'd6676ec5fbadc5ed': '|cffffcc00ГОЛОВНЕ ЗАВДАННЯ|r\r\nЗерновий склад\r\n  - Знищте зерновий склад',
        '8f8ad6b17ab1a2e0': '|cff32CD32ПІДКАЗКА|r - Використовуйте закляття Джайни викликати елементаля води, щоб викликати елементаля води.',
    },
    'human04.w3m': {
        'a96613c011979228': 'Артас',
    },
    'human07.w3m': {
        'a96613c011979228': 'Артас',
        '396204f195bab07f': 'Експедиція гномів',
    },
    'humanx01.w3x': {
        '6ca1e6d13342da2b': "Принц Кель'тас",
        '20c0faf180cde733': 'Ми знайшли ще заховані припаси.',
    },
    'humanx02.w3x': {
        '6ca1e6d13342da2b': "Принц Кель'тас",
        'e1a3f14752586219': 'Леді Вайші',
        'd4b943de6dff93f5': 'Скверни тобі не буде, йо!',
        '1ba7489a4577f52f': 'Близзі тусить у нашій хаті.',
    },
    'humanx03interlude.w3x': {
        '256ec00669e8e80b': 'Гравець 1',
        'c5eb5f9e2cee3ef3': 'Гравець 2',
        'e3e91fffaab2e2ff': 'Гравець 3',
        '65a3c10185434730': 'Пилюки Позамежжя',
    },
    'humanx04.w3x': {
        '6ca1e6d13342da2b': "Принц Кель'тас",
        '8f81fbc6883d5780': 'Чекаю.',
        'e1a3f14752586219': 'Леді Вайші',
        'c5a0bb2d721c1252': 'Я готова.',
    },
    'nightelf02.w3m': {
        'f75aedc160fd8a84': 'Лучниця',
    },
    'nightelf03.w3m': {
        '42c69a6b908d508e': 'Дріада',
    },
    'nightelf05.w3m': {
        '7ed1295fb7a2ad3d': 'Друїд пазура',
        'd27b2c4ba9617327': 'Фуріон Лютошторм',
    },
    'nightelf07.w3m': {
        'c3f78e36ff1edb99': 'Архімонд',
        'd27b2c4ba9617327': 'Фуріон Лютошторм',
    },
    'nightelfx01.w3x': {
        'f75aedc160fd8a84': 'Лучниця',
        '0d8b82133a1f9077': "Он там, пані! Ті самі створіння, за якими ми полюємо.",
        '5cd1c0a50e593053': 'Наїша',
        '0c0a7324621a2f1a': 'Але ці уламки... Навіщо вони потопили кораблі?',
        '4543ee110d61bf91': 'Погляньте он туди, на узбережжя.',
        'd51eb7b40577c72d': 'Маєв Тіньова Пісня',
        '5ce310d680327d5b': 'Рухаймося!',
        '49df1b5ad00bb488': 'Ліс занадто тихий. Нічого не ворушиться. Створіння, на яке ми полюємо, має бути '
                            'справді жахливим, якщо здатне зупинити саме дихання природи.',
        'c75e8d8b5f0c565b': "Сліди ведуть у море, а потім знову з'являються на суходолі. Що це за створіння?",
        'feb29ddb19a482ab': 'Скоро ми дізнаємось. Ходімо.',
    },
    'nightelfx04.w3x': {
        'd51eb7b40577c72d': 'Маєв Тіньова Пісня',
    },
    'nightelfx04interlude.w3x': {
        '5afe778d5934b34d': 'Інтерлюдія нічних ельфів X04',
        '26ad7b8388c58ffa': 'Інтерлюдія: Незавершена справа',
        '4730912cd3f30f4f': 'Інтерлюдія',
        'a057e42f4b6a19c2': 'Альянс Лордерону',
        '489ef749927bcc11': 'Скара невмерлих',
        'b8cb0908ae39fe2b': 'Малфуріон Лютошторм',
        '256ec00669e8e80b': 'Гравець 1',
        'c5eb5f9e2cee3ef3': 'Гравець 2',
        'e3e91fffaab2e2ff': 'Гравець 3',
        'b80c64b947bef0d4': 'Незавершена справа',
        '071cc1fe7de03fe3': 'Тіранда Шепітвітру',
        '7ed1295fb7a2ad3d': 'Друїд пазура',
        'ae2e3ae79ba6ce08': 'Гонець',
        '8be7f69e41a3a616': 'Гравець 5',
        '09c84dc39feef161': 'Того вечора в затишній Місяцегалаві Малфуріон Лютошторм і Тіранда Шепітвітру обговорюють наслідки вторгнення Легіону.',
    },
    'nightelfx06.w3x': {
        '6ca1e6d13342da2b': "Принц Кель'тас",
        'fa108c7d93a316fa': 'Село атакують! Не можемо ризикувати й рухати караван, доки невмерлих не відігнали.',
        '264ae47b77d25d47': 'Залишки Альянсу',
        'd51eb7b40577c72d': 'Маєв Тіньова Пісня',
        '071cc1fe7de03fe3': 'Тіранда Шепітвітру',
    },
    'nightelfx06interlude.w3x': {
        '84456624a97cc5d3': 'Інтерлюдія нічних ельфів X06',
        '6397ee912fc10803': 'Інтерлюдія: Видіння Малфуріона',
        '256ec00669e8e80b': 'Гравець 1',
        '31d1ad05cbe0ce7f': 'Сила 1',
        'b8cb0908ae39fe2b': 'Малфуріон Лютошторм',
        '4730912cd3f30f4f': 'Інтерлюдія',
        'c1086b189e152700': 'Видіння Малфуріона',
        'cb69e531f4ff11e4': 'Іллідан Лютошторм',
        '2933a83f666e3733': 'Гравець 4',
        '7b7b8ee66ed06223': 'У ту мить глибоко в Срібнохвойному пралісі Малфуріон намагався зговоритися з духами дикої природи.',
        'e3e91fffaab2e2ff': 'Гравець 3',
    },
    'nightelfx07.w3x': {
        '1ac85b7c33b933d2': 'Паладин',
    },
    'orc01.w3m': {
        'fbae93cd89b0dd14': 'Тралл',
    },
    'orc02.w3m': {
        '5a4300d930778987': 'Керн Криваве Копито',
        'fbae93cd89b0dd14': 'Тралл',
    },
    'orc03.w3m': {
        'eb59bd595b4594c8': 'Архімаг',
    },
    'orc05.w3m': {
        '86152615dadb1bb7': 'Сатир',
        '1a60d62aa6820852': 'Огидні орки! Палаючі володарі доручили нам стерегти цей колодязь. Ви недостойні пити з цих темних вод.',
    },
    'orc06.w3m': {
        'cff129d2683ed187': 'Орк-розвідник',
    },
    'orc08.w3m': {
        'c8ea610ef4d2c724': 'Ґром Пеклокрик',
    },
    'orcx01_02.w3x': {
        '2eb977e1f8997a2a': 'Рекксар',
    },
    'orcx02_02.w3x': {
        '19897cc8f623ed19': 'Піхотинець',
    },
    'orcx02_10.w3x': {
        '2eb977e1f8997a2a': 'Рекксар',
    },
    'orcx03a.w3x': {
        '2eb977e1f8997a2a': 'Рекксар',
        '59d4dfb633f43260': "Воїни Джайни нападають! Пам'ятайте нашу клятву їй: бороніться від них, але щадіть їхні споруди!",
    },
    'prologue01.w3m': {
        '7de19cb6ad0e1a27': 'Оповідач',
    },
    'prologue02.w3m': {
        '7de19cb6ad0e1a27': 'Оповідач',
    },
    'undead02.w3m': {
        'a96613c011979228': 'Артас',
    },
    'undead02interlude.w3m': {
        '31d1ad05cbe0ce7f': 'Сила 1',
    },
    'undead03.w3m': {
        '86a6cd1d6598c5e1': 'Некромант',
        '86fd16b51292911c': 'Високий ельф-мешканець',
    },
    'undead04.w3m': {
        'a96613c011979228': 'Артас',
        '5e3433ea7af9768f': 'Другий місяцекристал — наш!',
        'b6f1ab4531a58c85': "Кел'Тузад",
        '67ca00f69ddcf1fd': 'Цей місяцекристал — частина Ключа Трьох Місяців. Треба знайти ще два кристали... інакше ельфійські врата не відчинити.',
        '7165f361fa6a06e0': 'Ну нарешті... третій місяцекристал! Ключ Трьох Місяців зібрано!',
    },
    'undead05.w3m': {
        '86a6cd1d6598c5e1': 'Некромант',
    },
    'undead06.w3m': {
        'a96613c011979228': 'Артас',
        'c0c8b17eded30464': 'Громили повбивані. Брама демонів тепер твоя, ліче.',
    },
    'undead08.w3m': {
        'b6f1ab4531a58c85': "Кел'Тузад",
    },
    'undeadx01interlude.w3x': {
        '49bfb4c3df35f6f1': 'Бальназзар',
    },
    'undeadx04.w3x': {
        '2feee983ac128eaa': 'Король Артас',
        'e160cca09aa7af06': 'Земля здригається від поштовхів. Що мучить цей край?',
    },
    'undeadx08.w3x': {
        '2feee983ac128eaa': 'Король Артас',
        '6ca1e6d13342da2b': "Принц Кель'тас",
    },
}


def applies(rel: str) -> bool:
    """Чи є для цього upstream-файлу (classic/roc|tft/<карта>) власні переклади."""
    p = rel.replace("\\", "/").lower()
    return p.startswith(("classic/roc/", "classic/tft/")) and os.path.basename(p) in STRINGS


def _patch_wts_bytes(data: bytes, repl: dict[int, str]) -> tuple[bytes | None, int | None]:
    """Замінити STRING-блоки в сирому wts (той самий прийом, що й у build_uk_maps)."""
    import re
    for sid, text in repl.items():
        pat = re.compile(rb"STRING %d\s*\r?\n\{\r?\n.*?\r?\n\}" % sid, re.S)
        new = f"STRING {sid}\r\n{{\r\n{text}\r\n}}".encode()
        data, n = pat.subn(new, data, count=1)
        if n != 1:
            return None, sid
    return data, None


def patch_map(src, dst) -> dict:
    """Патчить карту src (усі варіанти war3map.wts) нашими перекладами, пише dst.

    Рядок упізнається за відбитком поточного тексту (неперекладений рядок upstream-карти
    дослівно збігається з EN), тож патч не залежить від нумерації STRING конкретної карти.
    Відбитки, яких у карті немає (upstream викинув зайві рядки), мовчки пропускаються:
    карта їх уже не показує, а в новішому upstream вони підхопилися б автоматично.
    Повертає {applied, blocks}."""
    import wc3map  # stdlib-only; імпорт тут, щоб не ускладнювати імпорт модуля
    src, dst = os.fspath(src), os.fspath(dst)
    name = os.path.basename(src)
    table = STRINGS.get(name, {})
    if not table:
        raise ValueError(f"немає перекладів для {name}")
    m = wc3map.MapArchive(src)
    h1 = wc3map.mpq_hash("war3map.wts", wc3map.MPQ_HASH_NAME_A)
    h2 = wc3map.mpq_hash("war3map.wts", wc3map.MPQ_HASH_NAME_B)
    blocks = sorted({h[3] for h in m.hash_table if h[0] == h1 and h[1] == h2})
    if not blocks:
        raise ValueError(f"{name}: в карті немає war3map.wts")
    overrides: dict = {}
    applied: set[str] = set()
    for bi in blocks:
        try:
            data = m.read_block(bi, "war3map.wts")
        except Exception:                        # варіант у стисненні, яке wc3map не читає
            continue
        strings = wc3map.parse_wts(data)
        repl = {}
        for sid, text in strings.items():
            ua = table.get(text_key(text))
            if ua is not None and text != ua:
                repl[sid] = ua
        if not repl:
            continue
        new_data, failed = _patch_wts_bytes(data, repl)
        if new_data is None:
            raise ValueError(f"{name}: не вдалося підставити STRING {failed} (блок {bi})")
        check = wc3map.parse_wts(new_data)
        for sid, text in repl.items():
            assert check.get(sid) == text, f"{name}: STRING {sid} не збігся після патчу"
        overrides[bi] = new_data
        applied |= {text_key(t) for t in repl.values()}
    for maintenance in ("(attributes)", "(signature)"):   # застарілі після перебудови
        mh1 = wc3map.mpq_hash(maintenance, wc3map.MPQ_HASH_NAME_A)
        mh2 = wc3map.mpq_hash(maintenance, wc3map.MPQ_HASH_NAME_B)
        bi = m.entries.get((mh1, mh2))
        if bi is not None:
            overrides[bi] = None
    out, _kept = wc3map.rebuild_map(src, overrides)
    os.makedirs(os.path.dirname(os.fspath(dst)) or '.', exist_ok=True)
    with open(dst, "wb") as f:
        f.write(out)
    return {"applied": len(applied), "blocks": len(overrides)}
