"""tools/campaign131.py: зіставлення рядків (w3i за позицією, функція j, таблиця значень, власний переклад),
перебудова карти на синтетичних фікстурах, хук textpack.build і переспрямування лише перебудованих карт."""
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
    assert rep["by_method"] == {"w3i": 4, "jfn": 2, "meaning": 5, "own": 1}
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
    assert "w3i 4, функція j 2, таблиця значень 5, власний переклад 1" in text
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


def test_classic_target_has_rebuild_list_not_bool_redirect():
    t = tp.load_target("classic-1.31")
    assert "campaign_map_redirect" not in t
    assert t["campaign_map_rebuild"] == ["prologue01.w3m"]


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
    target = {**tp.load_target("classic-1.31"), "campaign_map_rebuild": ["alpha01.w3m"]}
    upinfo = {"commit": "a" * 40, "variant": "full", "archive_sha256": "0" * 64, "files_dir": str(up)}
    res = tp.build(target, upinfo, out=tmp_path / "out", ui_template=ui, en_maps=en_dir)
    return res, up, ui


def test_textpack_build_rebuilds_only_listed_map_and_redirects_only_it(tmp_path, monkeypatch):
    res, up, _ = setup_build(tmp_path, monkeypatch=monkeypatch)
    assert res.rebuilt == {"classic/roc/alpha01.w3m"}
    built = res.files["classic/roc/alpha01.w3m"]
    assert built == tmp_path / "out/classic/roc/alpha01.w3m"
    assert res.files["classic/roc/other.w3m"] == up / "classic/roc/other.w3m"
    assert res.files["classic/tft/beta02.w3x"] == up / "classic/tft/beta02.w3x"
    # збудована карта — з EN-контейнера, український wts
    m = wc3map.MapArchive(str(built))
    assert m.read_file("war3map.w3i") == wc3map.MapArchive(str(tmp_path / "en/alpha01.w3m")).read_file("war3map.w3i")
    wts = c131.parse_wts(m.read_file("war3map.wts"))
    assert wts[30][0] == "Назва карти" and wts[1][0] == "Перший рядок"
    assert res.stats["campaign131"]["classic/roc/alpha01.w3m"]["by_method"] == {"w3i": 4, "jfn": 2, "meaning": 5, "own": 1}
    roc = res.files["UI/campaignstrings.txt"].read_text(encoding="utf-8")
    exp = res.files["UI/campaignstrings_exp.txt"].read_text(encoding="utf-8")
    assert '"classic\\roc\\alpha01.w3m"' in roc and '"Campaign\\Alpha01.w3m"' not in roc
    assert '"Campaign\\Other.w3m"' in roc                      # не перебудована → шлях як був
    assert '"Campaign\\Frozen\\Beta02.w3x"' in exp and "classic\\tft" not in exp
    ui = res.stats["ui"]
    assert [x["key"] for x in ui["campaignstrings.txt"]["redirected"]] == ["[A] Mission0"]
    assert ui["campaignstrings_exp.txt"]["redirected"] == []


def test_textpack_build_without_en_map_skips_rebuild_and_keeps_path(tmp_path, monkeypatch):
    res, up, _ = setup_build(tmp_path, with_en=False, monkeypatch=monkeypatch)
    assert res.rebuilt == set()
    assert res.files["classic/roc/alpha01.w3m"] == up / "classic/roc/alpha01.w3m"
    assert any("немає EN-карти 1.31" in s for s in res.skipped)
    roc = res.files["UI/campaignstrings.txt"].read_text(encoding="utf-8")
    assert '"Campaign\\Alpha01.w3m"' in roc and "classic\\roc" not in roc
    assert res.stats["ui"]["campaignstrings.txt"]["redirected"] == []


def test_textpack_build_rebuild_failure_skips_map_and_redirect(tmp_path, monkeypatch):
    res, up, _ = setup_build(tmp_path, monkeypatch=monkeypatch)
    monkeypatch.setattr(c131, "load_pairs", lambda: {})      # без пари й без власного → видимий EN
    res = tp.build({**tp.load_target("classic-1.31"), "campaign_map_rebuild": ["alpha01.w3m"]},
                   {"commit": "a" * 40, "variant": "full", "archive_sha256": "0" * 64, "files_dir": str(up)},
                   out=tmp_path / "out2", ui_template=tmp_path / "ui", en_maps=tmp_path / "en")
    assert res.rebuilt == set() and res.files["classic/roc/alpha01.w3m"] == up / "classic/roc/alpha01.w3m"
    assert any("перебудову для 1.31 скасовано" in s for s in res.skipped)
    assert "classic\\roc" not in res.files["UI/campaignstrings.txt"].read_text(encoding="utf-8")
