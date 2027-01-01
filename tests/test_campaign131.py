"""tools/campaign131.py: зіставлення рядків (w3i за позицією, функція j, таблиця значень, власний переклад),
перебудова карти на синтетичних фікстурах, хук textpack.build: карти 1.31 лягають у classic/, меню й скрипти ведуть на них."""
import struct
from pathlib import Path

import campaign131 as c131
import campaign_translations as ct
import pytest
import textpack as tp
import wc3map

CYR = "А-Яа-яЇїІіЄєҐґ"


def raw_wts(entries: dict[int, tuple[str, str]]) -> bytes:
    """Сирий war3map.wts у форматі гри (BOM, CRLF, коментар-мітка між STRING і `{`)."""
    out = ["\ufeff"]
    for sid in sorted(entries):
        text, label = entries[sid]
        comment = f"// {label}\r\n" if label else ""
        out.append(f"STRING {sid}\r\n{comment}{{\r\n{text}\r\n}}\r\n\r\n")
    return "".join(out).encode("utf-8")


def w3i(version: int, fields: list[str], tail: bytes = b"\x00" * 32) -> bytes:
    """Мінімальний w3i: version/saves/editor (+16 байт для v27+), 4 провідні рядки, хвіст."""
    b = struct.pack("<III", version, 1, 6072)
    if version >= 27:
        b += b"\x00" * 16
    for s in fields:
        b += s.encode("utf-8") + b"\x00"
    return b + tail


EN_WTS = {
    1: ("First line", ""), 2: ("Second line", "Sound\\x.mp3"),
    10: ("Solo line", ""), 11: ("Another solo", ""), 12: ("Diff one", ""), 13: ("Diff two", ""),
    20: ("Own text", "Sound\\own.mp3"),
    30: ("Map name", ""), 31: ("Author", ""), 32: ("Desc", ""), 33: ("Players", ""),
    45: ("Unit name", "Name"),
    60: ("Blizzard Entertainment", ""), 70: (" (Suffix)", "EditorSuffix"), 71: ("1", ""), 72: ("(null)", ""),
}
UA_WTS = {
    101: ("Перший рядок", ""), 102: ("Другий рядок", ""),
    110: ("Соло", ""), 111: ("Ще соло", ""), 112: ("Різниця один", ""), 113: ("Різниця два", ""),
    130: ("Назва карти", ""), 131: ("Автор", ""), 132: ("Опис", ""), 133: ("Гравці", ""),
    145: ("Назва юніта", "Name"),
    60: ("Blizzard Entertainment", ""), 170: (" (Суфікс)", "EditorSuffix"), 171: ("1", ""), 172: ("(null)", ""),
}
EN_J = """function Trig_A_Actions takes nothing returns nothing
    call Do("TRIGSTR_001")
    call Do("TRIGSTR_002")
endfunction

function Trig_B_Actions takes nothing returns nothing
    call Do("TRIGSTR_010")
endfunction

function Trig_C_Actions takes nothing returns nothing
    call Do("TRIGSTR_011")
endfunction

function Trig_D_Actions takes nothing returns nothing
    call Do("TRIGSTR_020")
endfunction

function Trig_Mismatch_Actions takes nothing returns nothing
    call Do("TRIGSTR_012")
    call Do("TRIGSTR_013")
endfunction
"""
UA_J = """function Trig_A_Actions takes nothing returns nothing
    call Do("TRIGSTR_101")
    call Do("TRIGSTR_102")
endfunction

function Trig_Mismatch_Actions takes nothing returns nothing
    call Do("TRIGSTR_112")
endfunction
"""
MEANING = {10: 110, 11: 111, 12: 112, 13: 113, 45: 145, 70: 170}
OWN = {ct.text_key("Own text"): "Власний текст"}
W3E = bytes(range(256)) * 4


def make_en(tmp_path: Path, name="map.w3m") -> Path:
    files = [
        ("war3map.j", EN_J.encode("utf-8")),
        ("war3map.wts", raw_wts(EN_WTS)),
        ("war3map.w3i", w3i(28, ["TRIGSTR_030", "TRIGSTR_031", "TRIGSTR_032", "TRIGSTR_033"])),
        ("war3map.w3u", b"\x00\x01TRIGSTR_045\x00\x02"),
        ("war3map.w3e", W3E),
    ]
    p = tmp_path / name
    p.write_bytes(wc3map.build_map(b"", files))
    return p


def make_ua(tmp_path: Path, name="ua.w3m", en_wts=None, ua_wts=None, ua_j=UA_J) -> Path:
    files = [
        ("war3map.j", ua_j.encode("utf-8")),
        ("war3map.wts", raw_wts(ua_wts or UA_WTS)),
        ("war3map.w3i", w3i(31, ["TRIGSTR_130", "TRIGSTR_131", "TRIGSTR_132", "TRIGSTR_133"], tail=b"\x01" * 40)),
        ("war3map.w3e", W3E),
    ]
    p = tmp_path / name
    p.write_bytes(wc3map.build_map(b"", files))
    return p


@pytest.fixture
def own(monkeypatch):
    monkeypatch.setattr(ct, "STRINGS", {"map.w3m": OWN})
    return OWN


# ---------------------------------------------------------------- wts
def test_parse_wts_handles_comments_labels_and_roundtrip():
    parsed = c131.parse_wts(raw_wts({5: ("Привіт", "EditorSuffix"), 9: ("Текст", "Sound\\a.mp3")}))
    assert parsed == {5: ("Привіт", "EditorSuffix"), 9: ("Текст", "Sound\\a.mp3")}
    again = c131.parse_wts(c131.write_wts({9: "Текст", 5: "Привіт"}, {5: "EditorSuffix"}))
    assert again == {5: ("Привіт", "EditorSuffix"), 9: ("Текст", "")}
    raw = c131.write_wts({5: "Привіт"})
    assert raw.startswith(b"\xef\xbb\xbf") and b"\r\n" in raw


# ---------------------------------------------------------------- зіставлення
def test_positional_w3i_and_function_key(tmp_path):
    en, ua = c131.read_map(make_en(tmp_path)), c131.read_map(make_ua(tmp_path))
    rep = c131.pair_strings("map.w3m", en, ua, table={})
    assert [rep["methods"][i] for i in (30, 31, 32, 33)] == ["w3i"] * 4
    assert rep["texts"][30] == "Назва карти" and rep["texts"][33] == "Гравці"
    assert rep["methods"][1] == rep["methods"][2] == "jfn"
    assert rep["texts"][1] == "Перший рядок" and rep["texts"][2] == "Другий рядок"
    # Trig_Mismatch: у EN 2 посилання, в UA 1 — за ключем функції НЕ зіставляємо
    assert 12 not in rep["methods"] and 13 not in rep["methods"]
    assert {x["id"] for x in rep["left_en"]} == {10, 11, 12, 13, 20, 45}


def test_meaning_table_and_own_translation_and_exclusions(tmp_path, own):
    en, ua = c131.read_map(make_en(tmp_path)), c131.read_map(make_ua(tmp_path))
    rep = c131.pair_strings("map.w3m", en, ua, table=MEANING)
    assert rep["left_en"] == []
    for i in (10, 11, 12, 13, 45):
        assert rep["methods"][i] == "meaning"
    assert rep["texts"][10] == "Соло" and rep["texts"][45] == "Назва юніта"
    assert rep["methods"][20] == "own" and rep["texts"][20] == "Власний текст"
    assert rep["excluded"] == {"keep_en": 1, "placeholder": 1, "non_text": 1, "editor": 1}
    assert set(rep["excluded_ids"]["keep_en"]) == {60} and set(rep["excluded_ids"]["editor"]) == {70}
    assert rep["by_method"] == {"w3i": 4, "jfn": 2, "meaning": 5, "id": 0, "own": 1, "dup": 0}
    assert rep["visible"] == 12 and rep["translated"] == 12
    assert rep["texts"][60] == "Blizzard Entertainment" and rep["texts"][70] == " (Суфікс)"


def test_meaning_table_falls_back_to_own_and_reports_left_english(tmp_path, own):
    en, ua = c131.read_map(make_en(tmp_path)), c131.read_map(make_ua(tmp_path))
    rep = c131.pair_strings("map.w3m", en, ua, table={})
    left = {x["id"]: x["reason"] for x in rep["left_en"]}
    assert 10 in left and "немає пари" in left[10]
    assert 20 not in left                    # власний переклад за відбитком EN-тексту
    # upstream лишив EN-рядок → пробуємо власний переклад, інакше left_en
    ua2 = dict(UA_WTS)
    ua2[110] = ("Solo line", "")
    rep2 = c131.pair_strings("map.w3m", en, c131.read_map(make_ua(tmp_path, "m2.w3m", ua_wts=ua2)),
                             table={**MEANING, 10: 110})
    assert [x["id"] for x in rep2["left_en"]] == [10] and "лишив англійською" in rep2["left_en"][0]["reason"]


def test_quality_override_by_ua_fingerprint(tmp_path, monkeypatch):
    monkeypatch.setattr(ct, "STRINGS", {"map.w3m": {ct.text_key("Соло"): "Соло (правка)"}})
    en, ua = c131.read_map(make_en(tmp_path)), c131.read_map(make_ua(tmp_path))
    rep = c131.pair_strings("map.w3m", en, ua, table={10: 110})
    assert rep["texts"][10] == "Соло (правка)" and rep["methods"][10] == "own"


def test_w3i_literal_fields_patched_by_position_and_own(tmp_path, monkeypatch):
    monkeypatch.setattr(c131, "load_pairs", lambda: {})
    monkeypatch.setattr(ct, "STRINGS", {"en.w3m": {ct.text_key("LitAuthor"): "Власний автор"}})
    en = tmp_path / "en.w3m"
    en.write_bytes(wc3map.build_map(b"", [
        ("war3map.j", b"function Trig_A_Actions takes nothing returns nothing\nendfunction\n"),
        ("war3map.wts", raw_wts({32: ("Desc", ""), 33: ("Players", "")})),
        ("war3map.w3i", w3i(28, ["LitName", "LitAuthor", "TRIGSTR_032", "TRIGSTR_033"])),
    ]))
    ua = tmp_path / "ua.w3m"
    ua.write_bytes(wc3map.build_map(b"", [
        ("war3map.j", b"function Trig_A_Actions takes nothing returns nothing\nendfunction\n"),
        ("war3map.wts", raw_wts({132: ("Опис", ""), 133: ("Гравці", "")})),
        ("war3map.w3i", w3i(31, ["ЛітНазва", "LitAuthor", "TRIGSTR_132", "TRIGSTR_133"], tail=b"\x02" * 24)),
    ]))
    out = tmp_path / "out.w3m"
    rep = c131.build_map(en, ua, out)
    assert rep["overrides"] == ["war3map.w3i", "war3map.wts"] and rep["w3i_version"] == 28
    m = wc3map.MapArchive(str(out))
    meta = wc3map.parse_w3i(m.read_file("war3map.w3i"))
    assert meta["name"] == "ЛітНазва" and meta["author"] == "Власний автор"
    assert meta["description"] == "TRIGSTR_032" and meta["version"] == 28
    # 16-байтний блок v27+ і хвіст w3i збережено як в EN
    en_w3i = wc3map.MapArchive(str(en)).read_file("war3map.w3i")
    out_w3i = m.read_file("war3map.w3i")
    assert out_w3i[:28] == en_w3i[:28] and out_w3i.endswith(en_w3i[wc3map.parse_w3i(en_w3i)["rest_offset"]:])
    wts = c131.parse_wts(m.read_file("war3map.wts"))
    assert wts[32][0] == "Опис" and wts[33][0] == "Гравці"


# ---------------------------------------------------------------- перебудова архіву
def test_rebuilt_archive_keeps_container_files_byte_identical(tmp_path, own, monkeypatch):
    monkeypatch.setattr(c131, "load_pairs", lambda: {"map.w3m": MEANING})
    en_p, ua_p, out_p = make_en(tmp_path), make_ua(tmp_path), tmp_path / "out.w3m"
    rep = c131.build_map(en_p, ua_p, out_p)
    assert rep["overrides"] == ["war3map.wts"] and rep["w3i_version"] == 28 and rep["left_en"] == []
    en, out = wc3map.MapArchive(str(en_p)), wc3map.MapArchive(str(out_p))
    for name in ("war3map.j", "war3map.w3i", "war3map.w3e", "war3map.w3u"):
        assert out.read_file(name) == en.read_file(name), name
    assert out.read_file("war3map.wts") != en.read_file("war3map.wts")
    wts = c131.parse_wts(out.read_file("war3map.wts"))
    assert wts[1][0] == "Перший рядок" and wts[30][0] == "Назва карти" and wts[45][0] == "Назва юніта"
    assert wts[2][1] == "Sound\\x.mp3" and len(wts) == len(EN_WTS)


def test_build_map_refuses_visible_english_and_writes_nothing(tmp_path, own):
    en_p, ua_p = make_en(tmp_path), make_ua(tmp_path)
    out_p = tmp_path / "out.w3m"
    with pytest.raises(c131.Campaign131Error, match="лишилось EN"):
        c131.build_map(en_p, ua_p, out_p)      # без таблиці значень 10,11,12,13,45 лишаються EN
    assert not out_p.exists()


def test_build_map_reports_missing_refs(tmp_path, own):
    en = tmp_path / "en.w3m"
    en.write_bytes(wc3map.build_map(b"", [
        ("war3map.j", b'function Trig_A_Actions takes nothing returns nothing\ncall Do("TRIGSTR_001")\nendfunction\n'),
        ("war3map.wts", raw_wts({2: ("Other", "")})),
        ("war3map.w3i", w3i(28, ["a", "b", "c", "d"])),
    ]))
    ua = make_ua(tmp_path, "ua.w3m")
    with pytest.raises(c131.Campaign131Error, match="немає EN-рядків"):
        c131.build_map(en, ua, tmp_path / "out.w3m")


def test_cli_prints_coverage_report(tmp_path, own, monkeypatch, capsys):
    monkeypatch.setattr(c131, "load_pairs", lambda: {"map.w3m": MEANING})
    en_p, ua_p, out_p = make_en(tmp_path), make_ua(tmp_path), tmp_path / "out.w3m"
    assert c131.main([str(en_p), "--en", str(en_p), "--ua", str(ua_p), "--out", str(out_p)]) == 0
    text = capsys.readouterr().out
    assert "EN-рядків 16, видимих 12, перекладено 12" in text
    assert "w3i 4, функція j 2, таблиця значень 5, однаковий id 0, власний переклад 1, двійник 0" in text
    assert "видимих EN лишилось 0" in text and out_p.is_file()


# ---------------------------------------------------------------- таблиця в git і ціль
def test_pairs_table_has_only_numeric_ids():
    import json
    data = json.loads(c131.PAIRS_PATH.read_text(encoding="utf-8"))
    maps = {k: v for k, v in data.items() if not k.startswith("_")}
    assert "prologue01.w3m" in maps and len(maps["prologue01.w3m"]) >= 1
    for name, pairs in maps.items():
        assert name.endswith((".w3m", ".w3x")) and pairs
        for en_id, ua_id in pairs.items():
            assert en_id.isdigit() and isinstance(ua_id, int) and ua_id >= 0


def test_only_classic_131_rebuilds_campaign_maps():
    assert [t["id"] for t in tp.all_targets() if t.get("campaign_map_rebuild")] == ["classic-1.31"]


# ---------------------------------------------------------------- однаковий id, двійник, клавіша
def _data(wts, j=None):
    return c131.MapData(wts={i: (t, "") for i, t in wts.items()}, j_refs=j or {})


def test_same_id_twin_word_fix_and_hotkey(monkeypatch):
    monkeypatch.setattr(ct, "STRINGS", {})
    monkeypatch.setattr(ct, "WORD_FIXES", {"map.w3m": [("Ілліданна", "Іллідана")]})
    en = _data({1: "Hello", 2: "Hello", 3: "Buy |cffffcc00B|rlade", 4: "Of Illidan", 5: "P", 6: "Lost"})
    ua = _data({1: "Привіт", 3: "Купити клинок ", 4: "Ілліданна", 5: "P"})
    rep = c131.pair_strings("map.w3m", en, ua, table={})
    assert rep["texts"][1] == rep["texts"][2] == "Привіт"
    assert rep["methods"] == {1: "id", 2: "dup", 3: "id", 4: "id"}
    assert rep["texts"][3] == "Купити клинок (|cffffcc00B|r)" and rep["texts"][4] == "Іллідана"
    assert rep["excluded_ids"]["non_text"] == [5] and [x["id"] for x in rep["left_en"]] == [6]


def test_same_id_is_distrusted_when_a_positional_pair_contradicts_it(monkeypatch):
    monkeypatch.setattr(ct, "STRINGS", {})
    en = _data({1: "One", 2: "Two"}, {"F": [1]})
    renumbered = _data({1: "Два", 7: "Один", 2: "Щось інше"}, {"F": [7]})
    rep = c131.pair_strings("map.w3m", en, renumbered, table={})
    assert rep["texts"][1] == "Один" and [x["id"] for x in rep["left_en"]] == [2]
    assert "вимкнено" in rep["warnings"][0]
    copied = _data({1: "Один", 7: "Один", 2: "Два"}, {"F": [7]})         # інший id, але той самий текст — не суперечність
    assert c131.pair_strings("map.w3m", en, copied, table={})["left_en"] == []


# ---------------------------------------------------------------- хук textpack.build
UI_PLAIN = '|Cffc5ff26HEAD|r\n\n|Cfffed312F9|r\n- Line.\n'


def setup_build(tmp_path: Path, with_en=True, monkeypatch=None):
    up = tmp_path / "up"
    (up / "Units").mkdir(parents=True)
    (up / "Units/humanunitstrings.txt").write_text("[hpea]\nTip=Селянин\nHotkey=P\n", encoding="utf-8")
    (up / "classic/roc").mkdir(parents=True)
    (up / "classic/tft").mkdir(parents=True)
    (up / "classic/roc/alpha01.w3m").write_bytes(make_ua(tmp_path, "uasrc.w3m").read_bytes())
    (up / "classic/roc/other.w3m").write_bytes(b"OTHER")
    (up / "classic/tft/beta02.w3x").write_bytes(b"BETA")
    en_dir = tmp_path / "en"
    en_dir.mkdir()
    if with_en:
        (en_dir / "alpha01.w3m").write_bytes(make_en(tmp_path, "ensrc.w3m").read_bytes())
    ui = tmp_path / "ui"
    ui.mkdir()
    (ui / "campaignstrings.txt").write_text(
        '[A]\r\nMission0="Part One","Alpha","Campaign\\Alpha01.w3m"\r\nMission1="Part Two","Other","Campaign\\Other.w3m"\r\n',
        encoding="utf-8")
    (ui / "campaignstrings_exp.txt").write_text(
        '[A]\r\nMission0="Part One","Beta","Campaign\\Frozen\\Beta02.w3x"\r\n', encoding="utf-8")
    (ui / "machelpstrings.txt").write_text(UI_PLAIN, encoding="utf-8")
    monkeypatch.setenv("WC3UA_ROOT", str(tmp_path / "root"))
    monkeypatch.setattr(c131, "load_pairs", lambda: {"alpha01.w3m": MEANING})
    monkeypatch.setattr(ct, "STRINGS", {"alpha01.w3m": OWN})
    monkeypatch.setattr(tp.ui_strings, "load", lambda: {})
    upinfo = {"commit": "a" * 40, "variant": "full", "archive_sha256": "0" * 64, "files_dir": str(up)}
    game = tmp_path / "game"
    game.mkdir(exist_ok=True)
    monkeypatch.setattr(tp, "own_source", lambda *a, **k: tmp_path / "none")
    return lambda: tp.build(tp.load_target("classic-1.31"), upinfo, game=game, out=tmp_path / "out", ui_template=ui, en_maps=en_dir)


def test_textpack_build_puts_rebuilt_maps_where_the_game_opens_them(tmp_path, monkeypatch):
    res = setup_build(tmp_path, monkeypatch=monkeypatch)()
    built = res.files["classic/roc/alpha01.w3m"]
    assert built == tmp_path / "out/classic/roc/alpha01.w3m"
    m = wc3map.MapArchive(str(built))
    assert m.read_file("war3map.w3i") == wc3map.MapArchive(str(tmp_path / "en/alpha01.w3m")).read_file("war3map.w3i")
    wts = c131.parse_wts(m.read_file("war3map.wts"))
    assert wts[30][0] == "Назва карти" and wts[1][0] == "Перший рядок"
    # без EN-карти місія лишається оригінальною: ні upstream-карти, ні нового шляху
    assert [r for r in res.files if r.endswith((".w3m", ".w3x"))] == ["classic/roc/alpha01.w3m"]
    assert sum("українську карту не зібрано" in s for s in res.skipped) == 2
    menu = res.files["UI/campaignstrings.txt"].read_text(encoding="utf-8")
    assert '"classic\\roc\\alpha01.w3m"' in menu and '"Campaign\\Other.w3m"' in menu


def test_textpack_build_unpaired_string_keeps_the_original_mission(tmp_path, monkeypatch):
    build = setup_build(tmp_path, monkeypatch=monkeypatch)
    monkeypatch.setattr(c131, "load_pairs", lambda: {})      # без пари й без власного → видимий EN
    res = build()
    assert not any(r.startswith("classic/") for r in res.files)
    assert any(s.startswith("classic/roc/alpha01.w3m: українську карту не зібрано") for s in res.skipped)


def test_credits_maps_stay_original(tmp_path, monkeypatch):
    build = setup_build(tmp_path, monkeypatch=monkeypatch)
    monkeypatch.setattr(ct, "CREDITS_MAPS", {"alpha01.w3m"})
    res = build()
    assert not any(r.startswith("classic/") for r in res.files) and not any("alpha01" in s for s in res.skipped)


def test_retarget_changes_only_the_next_mission_path():
    built = {"human02.w3m": "classic/roc/human02.w3m", "orcx02.w3x": "classic/tft/orcx02.w3x", "orcx02_02.w3x": "classic/tft/orcx02_02.w3x"}
    known = {*built, "human03.w3m"}
    j = (b'call SetNextLevelBJ( "Campaign\\\\Human02.w3m" )\r\ncall SetNextLevelBJ( "Campaign\\\\Human03.w3m" )\r\n'
         b'set s = CreateSound( "Sound\\\\Dialogue\\\\HumanCampaign\\\\Human02\\\\x.mp3" )\r\ncall InitGameCacheBJ( "Campaigns.w3v" )\r\n')
    new, n = c131.retarget_script(j, built, known)
    assert n == 1 and new == j.replace(b"Campaign\\\\Human02.w3m", b"classic\\\\roc\\\\human02.w3m")   # незібрана місія — як була
    zone = b'set p = "Campaign\\\\FrozenThrone\\\\"\nset m[1] = "OrcX02"\nset m[2] = "OrcX02_02"\nset e = ".w3x"\n'
    assert c131.retarget_script(zone, built, known) == (zone.replace(b"Campaign\\\\FrozenThrone", b"classic\\\\tft"), 1)
    del built["orcx02_02.w3x"]                                             # бракує однієї зони → префікс не чіпаємо
    assert c131.retarget_script(zone, built, known) == (zone, 0)


def test_build_links_rebuilt_missions_to_each_other(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(c131, "retarget", lambda p, built, known: seen.append((p, built, known)) or 1)
    res = setup_build(tmp_path, monkeypatch=monkeypatch)()
    assert seen == [(tmp_path / "out/classic/roc/alpha01.w3m", {"alpha01.w3m": "classic/roc/alpha01.w3m"},
                     {"alpha01.w3m", "other.w3m", "beta02.w3x"})]
    assert res.stats["campaign131"]["classic/roc/alpha01.w3m"]["next"] == 1


@pytest.mark.parametrize("name", ["alpha01.w3m", "ALPHA01.w3m"])
def test_en_container_prefers_the_repack_map_and_survives_our_install(tmp_path, monkeypatch, name):
    """Репак тримає в Campaign/ виправлені карти: беремо їх, а після нашого встановлення — оригінал із бекапу."""
    import install_pack as ip
    monkeypatch.setattr(c131, "is_english", lambda p: p.read_bytes() not in (b"OURS", b"BROKEN"))
    rel, casc, game, new = "classic/roc/Alpha01.w3m", tmp_path / "casc", tmp_path / "game", tmp_path / "new"
    for p, b in ((casc / "Alpha01.w3m", b"CASC"), (game / f"Campaign/{name}", b"REPACK"), (new, b"OURS")):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b)
    assert tp.en_map_for(rel, casc).read_bytes() == b"CASC"
    assert tp.en_map_for(rel, casc, game).read_bytes() == b"REPACK"
    ip.apply_text(game, {"Campaign/alpha01.w3m": new, "Campaign/beta.w3m": new}, {"commit": "x"})
    assert (game / "Campaign/alpha01.w3m").read_bytes() == b"OURS"
    assert tp.en_map_for(rel, casc, game).read_bytes() == b"REPACK"
    assert tp.en_map_for("classic/roc/beta.w3m", casc, game) is None      # наша карта ніколи не стає контейнером
    (game / f"Campaign/{name}").write_bytes(b"BROKEN")                     # нечитна карта → наступне джерело
    assert tp.en_map_for(rel, casc, game).read_bytes() == b"REPACK"
    (game / f"Campaign/{name}").write_bytes(b"OURS")
    ip.uninstall_text(game)
    assert (game / f"Campaign/{name}").read_bytes() == b"REPACK" and not (game / "Campaign/beta.w3m").exists()
    assert tp.campaign_rel("classic/tft/HumanX01.w3x") == "Campaign/FrozenThrone/humanx01.w3x"


def test_own_translation_wins_and_only_for_its_english_text(monkeypatch):
    """Upstream повторив сусідній рядок: правка за EN-текстом міняє лише хибний."""
    monkeypatch.setattr(ct, "STRINGS", {"map.w3m": {ct.text_key("First"): "Перше"}})
    rep = c131.pair_strings("map.w3m", _data({1: "First", 2: "Second"}), _data({1: "Друге", 2: "Друге"}), table={})
    assert rep["texts"] == {1: "Перше", 2: "Друге"}


@pytest.mark.parametrize(("en", "ua"), [
    (("One", "Sound\\a01.mp3"), ("Один", "Sound\\a02.mp3")), (("One\r\nTwo", ""), ("Один", "")), (("Kill 5", ""), ("Убийте 6", ""))])
def test_same_id_with_another_shape_is_not_paired(monkeypatch, en, ua):
    monkeypatch.setattr(ct, "STRINGS", {})
    rep = c131.pair_strings("map.w3m", c131.MapData(wts={1: en}), c131.MapData(wts={1: ua}), table={})
    assert [x["id"] for x in rep["left_en"]] == [1]


def test_unreadable_map_is_a_campaign_error_not_a_crash(tmp_path):
    bad = tmp_path / "bad.w3m"
    bad.write_bytes(b"garbage")
    assert not c131.is_english(bad) and c131.is_english(make_en(tmp_path)) and not c131.is_english(make_ua(tmp_path))
    with pytest.raises(c131.Campaign131Error, match="не читається"):
        c131.build_map(bad, make_ua(tmp_path), tmp_path / "out.w3m")
