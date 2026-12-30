"""Наші правки поверх upstream-текстів Units/*.txt (tools/text_overrides.py, data/text-overrides/units.json)."""
import json

import text_overrides as T
from textpack import split_values

SRC = """// коментар
[ostr]
Name=Тверджа
Ubertip="Дозволить дозволить, будівлі."

[Errors]
Emptycontrolgroup=Порожній.
// кінець без нового рядка"""


def ops(d):
    return T.for_file({"units/x.txt": d}, "Units/X.txt")


def test_replace_append_set_and_insert_missing_key():
    o = ops({"OSTR": {"ubertip": {"replace": [["Дозволить дозволить", "Дозволить"]], "append": "|nсіра?"}},
             "Errors": {"Nonunitincontrolgroup": {"set": "Лише юніти."}},
             "Hkee": {"Tip": {"set": "Фортеця, нова"}}})
    out, n, notes = T.apply(SRC, o, "Units/X.txt")
    assert 'Ubertip="Дозволить, будівлі.|nсіра?"' in out and n == 2 and notes == ["Units/X.txt [hkee] tip: немає в upstream — пропущено"]
    assert "// кінець без нового рядка\nNonunitincontrolgroup=Лише юніти.\n" in out
    assert "[Hkee]" not in out and "Name=Тверджа" in out


def test_missing_targets_reported_not_failing():
    o = ops({"ostr": {"Ubertip": {"replace": [["нема", "є"]]}, "Tip": {"append": "x"}}, "zzzz": {"Name": {"append": "x"}}})
    out, n, notes = T.apply(SRC, o, "Units/X.txt")
    assert 'Ubertip="Дозволить дозволить, будівлі."' in out and n == 1
    assert len(notes) == 3 and any("не знайдено" in x for x in notes) and sum("немає в upstream" in x for x in notes) == 2


def test_unquoted_value_gets_quoted_when_comma_appears_and_noop():
    out, _, _ = T.apply("[a]\nTip=Просто\n", ops({"a": {"Tip": {"append": ", ще"}}}))
    assert out == '[a]\nTip="Просто, ще"\n'
    assert T.apply(SRC, {}) == (SRC, 0, [])


def test_load_and_repo_file(tmp_path):
    assert T.load(tmp_path / "nope.json") == {}
    (tmp_path / "o.json").write_text(json.dumps({"_comment": "x", "Units/A.txt": {"s": {"k": {"set": "v"}}}}))
    assert T.load(tmp_path / "o.json") == {"units/a.txt": {"s": {"k": {"set": "v"}}}}
    repo = T.load()
    assert "units/orcunitstrings.txt" in repo
    for _f, secs in repo.items():                    # лише наші операції; set — короткі власні рядки, не тексти upstream
        for keys in secs.values():
            for op in keys.values():
                assert set(op) <= {"replace", "append", "set", "remove", "split_at", "unique"}
                assert all(len(x) < 120 for x in split_values(op.get("set", "")))   # кожен рівень — короткий


def test_remove_splits_merged_line_and_drops_duplicate():
    src = ("[Rhfs]\nTip=Дослідити уламки\nUbertip=\"Текст.\"\n"
           "Hotkey=SUbertip:custom,V1=Довгий, текст.\nHotkey=S\n\n[nw2w]\nTip=Тренувати (|cffffcc00W|r)\nHotkey=W\n")
    o = T.for_file({"units/x.txt": {"Rhfs": {
        "Hotkey": {"split_at": "Ubertip:", "unique": True},
        "Tip": {"replace": [["уламки", "|cffffcc00S|rуламки"]]},
    }, "nw2w": {
        "Hotkey": {"remove": True},
        "Tip": {"replace": [[" (|cffffcc00W|r)", ""]]},
    }}}, "Units/X.txt")
    out, n, notes = T.apply(src, o, "Units/X.txt")
    assert notes == []
    assert "Hotkey=S\nUbertip:custom,V1=Довгий, текст.\n" in out   # склеєний рядок розрізано, текст як є
    assert out.count("Hotkey=S") == 1                                 # дубль прибрано
    assert "Tip=Дослідити |cffffcc00S|rуламки" in out
    assert "Hotkey=W" not in out and "Tip=Тренувати\n" in out        # EN не має Hotkey — рядок прибрано, маркер знято
    assert n == 4


def test_replace_keeps_level_pieces_separate():
    # рівні через кому: лапки навколо всього списку злили б три підказки в одну
    src = '[Rx]\nTip=Рівень один,Рівень два|r (|cffffcc00A|r),Рівень три\nUbertip="Один, з комою","Два"\n'
    o = T.for_file({"units/x.txt": {"Rx": {
        "Tip": {"replace": [["два|r (", "два ("]]},
        "Ubertip": {"replace": [["Два", "Два!"]]},
    }}}, "Units/X.txt")
    out, _, notes = T.apply(src, o, "Units/X.txt")
    assert notes == []
    assert "Tip=Рівень один,Рівень два (|cffffcc00A|r),Рівень три\n" in out
    assert 'Ubertip="Один, з комою","Два!"\n' in out


def test_split_at_without_marker_keeps_later_line():
    src = "[Rx]\nHotkey=S\nHotkey=T\n"
    o = T.for_file({"units/x.txt": {"Rx": {"Hotkey": {"split_at": "Ubertip:", "unique": True}}}}, "Units/X.txt")
    out, _, notes = T.apply(src, o, "Units/X.txt")
    assert "Hotkey=S\nHotkey=T\n" in out                               # нічого не розділено — нічого не прибрано
    assert notes and "не знайдено" in notes[0]
