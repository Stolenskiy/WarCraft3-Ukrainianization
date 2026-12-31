"""tools/campaign_translations.py: цілісність власної таблиці + патч кампанійних карт (синтетичні карти)."""
import re

import campaign_translations as ct
import pytest
import wc3map

HEX16 = re.compile(r"^[0-9a-f]{16}$")


# ---------------------------------------------------------------- таблиця
def test_table_structure():
    assert ct.STRINGS, "таблиця перекладів порожня"
    for name, entries in ct.STRINGS.items():
        assert re.fullmatch(r"[a-z0-9_']+\.(w3m|w3x)", name), name
        assert name not in ct.CREDITS_MAPS, "титри-карти не перекладаються"
        assert entries, name
        for hk, ua in entries.items():
            assert HEX16.fullmatch(hk), (name, hk)
            assert isinstance(ua, str) and ua.strip(), (name, hk)
            assert "|c" in ua or any(ch.isalpha() for ch in ua)
            assert ua.count("|c") == ua.count("|r"), (name, hk, ua)  # розмітка кольору збалансована
            assert "|r|r" not in ua, (name, hk, ua)                  # зайвий закривач кольору
            assert not re.search(r"[ЁёЫыЭэЪъ]", ua), (name, hk, ua)  # без російських літер
            assert "\n" not in ua or "\r\n" in ua, (name, hk)        # рядки wts — з CRLF


def test_table_values_pass_quality_rules():
    """Наші рядки в таблиці: без російських літер/слів, зламаної розмітки кольору й латинських залишків."""
    import contracts
    for name, entries in ct.STRINGS.items():
        for hk, ua in entries.items():
            assert contracts.quality_rules(ua) == [], (name, hk, ua)
            assert contracts.latin_remnants(ua) == [], (name, hk, ua)


def test_constants():
    assert ct.KEEP_EN == {"Blizzard Entertainment"}
    assert ct.PLACEHOLDERS == {"(null)"}
    assert ct.CREDITS_MAPS == {"bonuscredits.w3m", "warcraftiiicredits.w3m",
                               "war3xbonuscredits.w3x", "war3xregularcreditsice.w3x"}
    for name in ct.CREDITS_MAPS:
        assert name not in ct.STRINGS


def test_applies():
    assert ct.applies(r"classic\roc\human01.w3m")
    assert not ct.applies("classic/roc/human05.w3m")       # для цієї карти перекладів немає
    assert not ct.applies("classic/roc/bonuscredits.w3m")  # титри не патчимо
    assert not ct.applies("Units/humanunitstrings.txt")


def make_map(tmp_path, wts: str, name="map.w3m"):
    """Синтетична карта з одним файлом war3map.wts (wc3map.build_map).

    Кампанійні карти гри — «голий» MPQ без 512-байтового W3X-заголовка, тож фікстура така сама."""
    data = wc3map.build_map(b"", [("war3map.wts", wts.encode("utf-8"))])
    p = tmp_path / name
    p.write_bytes(data)
    return p


WTS = "STRING 1\r\n{\r\nTest string\r\n}\r\n\r\nSTRING 2\r\n{\r\nUntranslated\r\n}\r\n"


# ---------------------------------------------------------------- patch_map
def test_patch_map_replaces_by_content(tmp_path, monkeypatch):
    src = make_map(tmp_path, WTS)
    monkeypatch.setattr(ct, "STRINGS", {"map.w3m": {ct.text_key("Test string"): "Тестовий рядок"}})
    dst = tmp_path / "out" / "map.w3m"
    st = ct.patch_map(src, dst)
    assert st["applied"] == 1 and st["blocks"] == 1
    out = wc3map.parse_wts(wc3map.MapArchive(dst).read_file("war3map.wts"))
    assert out[1] == "Тестовий рядок"
    assert out[2] == "Untranslated"          # рядок без перекладу не чіпають


def test_patch_map_id_independent(tmp_path, monkeypatch):
    """Upstream перенумеровує STRING-id: відбиток тексту знаходить рядок під новим id."""
    src = make_map(tmp_path, "STRING 77\r\n{\r\nTest string\r\n}\r\n")
    monkeypatch.setattr(ct, "STRINGS", {"map.w3m": {ct.text_key("Test string"): "Тестовий рядок"}})
    dst = tmp_path / "out" / "map.w3m"
    ct.patch_map(src, dst)
    out = wc3map.parse_wts(wc3map.MapArchive(dst).read_file("war3map.wts"))
    assert out[77] == "Тестовий рядок"


def test_patch_map_skips_absent_and_localized(tmp_path, monkeypatch):
    """Відбитка немає в карті (upstream викинув рядок) або рядок вже українською — без помилок."""
    src = make_map(tmp_path, "STRING 5\r\n{\r\nІнший текст\r\n}\r\n")
    monkeypatch.setattr(ct, "STRINGS", {"map.w3m": {ct.text_key("Test string"): "Тестовий рядок"}})
    dst = tmp_path / "out" / "map.w3m"
    st = ct.patch_map(src, dst)
    assert st["applied"] == 0
    assert wc3map.parse_wts(wc3map.MapArchive(dst).read_file("war3map.wts"))[5] == "Інший текст"


def test_patch_map_requires_table(tmp_path):
    src = make_map(tmp_path, WTS)
    with pytest.raises(ValueError):
        ct.patch_map(src, tmp_path / "out.w3m")


# ---------------------------------------------------------------- coverage compare_map
def test_compare_map_counts_own_table(tmp_path, monkeypatch):
    import check_text_coverage as cov
    en_p = make_map(tmp_path, WTS, "en.w3m")
    ua_p = make_map(tmp_path, "STRING 1\r\n{\r\nПерекладено upstream\r\n}\r\n"
                              "STRING 2\r\n{\r\nUntranslated\r\n}\r\n", "ua.w3m")
    monkeypatch.setattr(ct, "STRINGS", {"ua.w3m": {ct.text_key("Untranslated"): "Наше"}})
    r = cov.compare_map("ua.w3m", en_p, ua_p)
    assert r["en"] == 2 and r["ok"] == 2 and r["misses"] == []
    assert r["own"] == 1                                     # рядок 2 перекритий нашою таблицею
    # без таблиці рядок 2 лишається неперекладеним
    monkeypatch.setattr(ct, "STRINGS", {})
    r = cov.compare_map("ua.w3m", en_p, ua_p)
    assert r["ok"] == 1 and len(r["misses"]) == 1


def test_compare_map_parses_comments_and_pairs_by_en_fingerprint(tmp_path):
    """Блоки з `//`-коментарем між STRING n і `{` читаються; upstream перенумеровує id — зіставляємо за EN-текстом."""
    import check_text_coverage as cov
    en = ("STRING 1\r\n// Предмети: IC01 (Книга борід), Name (Назва)\r\n{\r\nBook of Beards\r\n}\r\n\r\n"
          "STRING 2\r\n{\r\nStill English\r\n}\r\n")
    ua = ("STRING 50\r\n// Предмети: IC01 (Книга борід), Name (Назва)\r\n{\r\nКнига борід\r\n}\r\n\r\n"
          "STRING 51\r\n{\r\nStill English\r\n}\r\n")
    r = cov.compare_map("ua.w3m", make_map(tmp_path, en, "en.w3m"), make_map(tmp_path, ua, "ua.w3m"))
    assert r["en"] == 2 and r["ok"] == 1
    assert [m[3] for m in r["misses"]] == ["Still English"]
    assert r["misses"][0][0] == "STRING 2"          # id з EN-карти, а не з перенумерованої UA
    assert cov.count_map_strings("ua.w3m", make_map(tmp_path, en, "en2.w3m")) == 2


# ---------------------------------------------------------------- інтеграція зі зборкою
def test_textpack_build_patches_campaign_map(tmp_path, monkeypatch):
    import textpack as tp
    src = tmp_path / "up"
    (src / "Units").mkdir(parents=True)
    (src / "Units" / "humanunitstrings.txt").write_text("[hpea]\nTip=Селянин\nHotkey=P\n", encoding="utf-8")
    (src / "classic" / "roc").mkdir(parents=True)
    map_src = src / "classic" / "roc" / "human01.w3m"
    map_src.write_bytes(wc3map.build_map(b"\x00" * 0x200, [("war3map.wts", WTS.encode("utf-8"))]))
    monkeypatch.setattr(ct, "STRINGS",
                        {"human01.w3m": {ct.text_key("Test string"): "Тестовий рядок"}})
    target = tp.load_target("reforged")      # 1.31 перебудовує карти (test_campaign131)
    up = {"commit": "a" * 40, "variant": "full", "archive_sha256": "0" * 64, "files_dir": str(src)}
    res = tp.build(target, up, out=tmp_path / "build")
    built = res.files["classic/roc/human01.w3m"]
    assert built == tmp_path / "build" / "classic" / "roc" / "human01.w3m"   # у дерево збірки, не upstream
    out = wc3map.parse_wts(wc3map.MapArchive(built).read_file("war3map.wts"))
    assert out[1] == "Тестовий рядок"
    assert res.stats["campaign"] == {"maps": 1, "strings": 1}


def test_patch_map_word_fixes_without_table_entry(tmp_path, monkeypatch):
    """Точкова заміна слова в рядку upstream: рядок цілком у таблицю не потрапляє."""
    src = make_map(tmp_path, "STRING 1\r\n{\r\nСлово Ілліданна тут\r\n}\r\n\r\nSTRING 2\r\n{\r\nІнше\r\n}\r\n")
    monkeypatch.setattr(ct, "STRINGS", {})
    monkeypatch.setattr(ct, "WORD_FIXES", {"map.w3m": [("Ілліданна", "Іллідана")]})
    assert ct.applies("classic/roc/map.w3m")
    ct.patch_map(src, tmp_path / "out.w3m")
    out = wc3map.parse_wts(wc3map.MapArchive(tmp_path / "out.w3m").read_file("war3map.wts"))
    assert out[1] == "Слово Іллідана тут" and out[2] == "Інше"
