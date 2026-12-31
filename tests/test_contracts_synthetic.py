"""Contract suite, synthetic tier: pure fixtures, runs in `make verify` (no game data, no Chrome).

Each test is a small check of one agreement from docs/contracts.md. Real data (built pack + EN originals)
is checked by tests/test_contracts_data.py under `make contracts`; helpers live in tools/contracts.py.
"""
import re
from pathlib import Path

import contracts as c
import pytest

REPO = Path(__file__).resolve().parent.parent

# ---------------------------------------------------------------- hotkeys
EN_UNITS = """[Ainf]
Tip=Learn |cffffcc00F|rire
Hotkey=F
Unhotkey=F
Ubertip="Shoots a fireball."

[Ahea]
Researchtip="Learn |cffffcc00B|reathe (%d)","Learn |cffffcc00B|reathe (%d)"
Researchhotkey="B","B"
"""


def test_hotkeys_unchanged_and_marked_pass():
    assert c.hotkey_problems(EN_UNITS, EN_UNITS) == []


def test_hotkey_value_changed_is_flagged():
    ua = EN_UNITS.replace("Hotkey=F", "Hotkey=I")
    rules = {(f.ident, f.rule) for f in c.hotkey_problems(EN_UNITS, ua)}
    assert ("[Ainf] hotkey", "hotkey-changed") in rules
    assert ("[Ainf] tip -> I", "marker-missing") in rules


def test_missing_marker_for_same_key_is_flagged():
    ua = EN_UNITS.replace("Tip=Learn |cffffcc00F|rire", "Tip=Вивчити вогняну кулю")
    found = c.hotkey_problems(EN_UNITS, ua)
    assert [f.rule for f in found] == ["marker-missing"]
    assert found[0].ident == "[Ainf] tip -> F"


def test_hotkey_added_or_removed_is_flagged():
    added = EN_UNITS.replace("Hotkey=F", "Hotkey=F\nUnhotkey=Q")
    assert any(f.rule == "hotkey-changed" and f.ident == "[Ainf] unhotkey" for f in c.hotkey_problems(EN_UNITS, added))
    removed = EN_UNITS.replace("Researchhotkey=\"B\",\"B\"\n", "")
    assert any(f.rule == "hotkey-changed" and f.ident == "[Ahea] researchhotkey"
               for f in c.hotkey_problems(EN_UNITS, removed))


def test_multi_level_researchtip_uses_matching_key_per_piece():
    ok = EN_UNITS.replace('Researchtip="Learn |cffffcc00B|reathe (%d)","Learn |cffffcc00B|reathe (%d)"',
                          'Researchtip="Вивчити подих (%d) (|cffffcc00B|r)","Вивчити подих (%d) (|cffffcc00B|r)"')
    assert c.hotkey_problems(EN_UNITS, ok) == []
    bad = EN_UNITS.replace('Researchtip="Learn |cffffcc00B|reathe (%d)","Learn |cffffcc00B|reathe (%d)"',
                           'Researchtip="Вивчити подих (%d) (|cffffcc00B|r)","Вивчити подих (%d)"')
    assert [f.rule for f in c.hotkey_problems(EN_UNITS, bad)] == ["marker-missing"]


def test_grey_hint_and_non_letter_keys_are_skipped():
    en = '[Aesc]\nTip=Stop\nHotkey=ESC\n\n[Agrey]\nTip=|cffc3dbffHint|r\nHotkey=G\n'
    assert c.hotkey_problems(en, en) == []
    ua = '[Aesc]\nTip=Стоп\nHotkey=ESC\n\n[Agrey]\nTip=|cffc3dbffПідказка|r\nHotkey=G\n'
    assert c.hotkey_problems(en, ua) == []


def test_quoted_hotkey_value_is_normalised():
    en = '[Aq]\nTip=Go |cffffcc00Q|r\nHotkey=Q\n'
    ua = '[Aq]\nTip=Йти |cffffcc00Q|r\nHotkey="Q"\n'
    assert c.hotkey_problems(en, ua) == []


def test_broken_hotkey_line_from_real_bug_is_flagged():
    en = "[Rhfs]\nTip=Research |cffffcc00S|rhards\nHotkey=S\n"
    ua = "[Rhfs]\nTip=Дослідити уламки\nHotkey=SUbertip:custom,V1=Текст\nHotkey=S\n"
    rules = {f.rule for f in c.hotkey_problems(en, ua)}
    assert rules == {"hotkey-changed", "marker-missing"}


# ---------------------------------------------------------------- engine fields
def test_engine_keys_and_numbers_unchanged_pass():
    en = "[A001]\nRequires=ATR2\nOrder=thunderbolt\nOrderOn=thunderbolt,on\nOrderOff=thunderbolt,off\n" \
         "DependencyOr=ANcg\nDataA1=25\nCool1=6.0\nGlobalsound=Ability_MarkTarget\nUbertip=Stuns.\n"
    ua = en.replace("Stuns.", "Оглушує.")
    assert c.engine_problems(en, ua) == []


@pytest.mark.parametrize(("old", "new", "rule"), [
    ("Requires=ATR2", "Requires=ATR3", "engine-key-changed"),
    ("Order=thunderbolt", "Order=Thunderbolt", "engine-key-changed"),
    ("DependencyOr=ANcg", "DependencyOr=ANbf", "engine-key-changed"),
    ("Globalsound=Ability_MarkTarget", "Globalsound=Ability_Mark", "engine-key-changed"),
    ("DataA1=25", "DataA1=26", "numeric-changed"),
    ("Cool1=6.0", "Cool1=6.5", "numeric-changed"),
])
def test_engine_field_changes_are_flagged(old, new, rule):
    en = "[A001]\nRequires=ATR2\nOrder=thunderbolt\nDependencyOr=ANcg\nDataA1=25\nCool1=6.0\n" \
         "Globalsound=Ability_MarkTarget\nUbertip=Stuns.\n"
    ua = en.replace(old, new)
    assert rule in {f.rule for f in c.engine_problems(en, ua)}


# ---------------------------------------------------------------- text quality
@pytest.mark.parametrize(("ua", "en", "expected"), [
    ("Вивчити вогняну кулю", "Learn fireball", []),
    ("Прискорює відновлення здоровёя", "Regenerates health", ["russian-letter"]),
    ("Это очень сильный юнит", "Very strong unit", ["russian-letter", "russian-word"]),
    ("Текст уже перекладено", "Text is already translated", []),
    ("|cffffcc00A|r броня", "|cffffcc00A|r armor", []),
    ("|cffffcc00A броня", "|cffffcc00A|r armor", ["color"]),
    ("Броня|r", "Armor", ["color"]),
    ("|cff00 броня", "armor", ["color"]),
    ("|cffffffffОдиниця", "|cffffffffUnit", []),          # EN also leaves the colour open
    ("Потрібно %s дні, %d золота", "Requires %s days, %d gold", []),
    ("Потрібно %s дні", "Requires %s days, %d gold", ["placeholder"]),
    ("50% шанс", "50% chance", []),
    ("100%% точність", "100%% accuracy", []),
    ("", "Some text", ["empty"]),
])
def test_quality_rules(ua, en, expected):
    assert sorted(c.quality_rules(ua, en)) == sorted(expected)


def test_latin_remnants_only_for_cyrillic_strings():
    assert c.latin_remnants("Дизайн рівня від Deltree") == ["Deltree"]
    assert c.latin_remnants("Натисніть <Acdb,DataA1> у Battle.net") == ["Battle", "net"]
    assert c.latin_remnants("|cffffcc00HP|r відновлено") == ["HP"]
    assert c.latin_remnants("Plain English only") == []


# ---------------------------------------------------------------- baseline ratchet
def test_ratchet_diff_splits_new_and_fixed():
    new, fixed = c.ratchet_diff({"a", "b", "c"}, {"b", "c", "d"})
    assert new == ["a"] and fixed == ["d"]
    assert c.ratchet_diff({"x"}, {"x"}) == ([], [])


def test_finding_key_is_stable_and_id_only():
    f = c.Finding("Units/x.txt", "[S] tip", game="roc", rule="color", detail="why", en="EN", ua="UA")
    assert f.key == "Units/x.txt [S] tip [color]"
    assert "EN" not in f.key and "UA" not in f.key


# ---------------------------------------------------------------- LAN safety (ADR 0008)
@pytest.mark.parametrize("rel", [
    "Units/orcunitstrings.txt", "Units/orc/peon/peonyes1.wav", "UI/tipstrings.txt",
    "UI/framedef/globalstrings.fdf", "UI/campaigninfoclassic.txt", "doodads/doodadskinstrings.txt",
    "fonts/frizqt__.ttf", "movies/captions/introx.srt", "classic/roc/human01.w3m", "classic/tft/humanx01.w3x",
    "Campaign/human01.w3m", "Campaign/FrozenThrone/humanx01.w3x",
])
def test_client_side_paths_are_allowed(rel):
    assert c.lan_findings([rel]) == []


@pytest.mark.parametrize("rel", [
    "Maps/custom.w3x", "_retail_/Maps/custom.w3x", "classic/roc/sub/human01.w3m", "classic/maps/x.w3m", "Campaign/sub/x.w3m",
    "war3map.w3x", "Units/foo.slk", "Units/foo_func.txt", "UI/MiscData.txt", "UI/MiscGame.txt",
    "Units/x.j", "Units/x.ai", "Scripts/main.txt", "maps/melee/x.w3x",
])
def test_gameplay_data_paths_are_lan_forbidden(rel):
    found = c.lan_findings([rel])
    assert [f.rule for f in found] == ["lan-forbidden"], rel


def test_path_outside_adr_0008_allowlist_is_flagged():
    found = c.lan_findings(["README.txt", "Tools/helper.txt"])
    assert [f.rule for f in found] == ["lan-outside-allowlist", "lan-outside-allowlist"]


# ---------------------------------------------------------------- FDF 1.31 structure
def _fdf(path: Path, keys: list[str]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("STRINGTABLE {\n" + "".join(f'  {k} "Text {k}",\n' for k in keys) + "}\n", encoding="utf-8")
    return path


def test_fdf_structure_matches_template(tmp_path):
    en, build = tmp_path / "en", tmp_path / "build"
    _fdf(en / "globalstrings.fdf", ["A", "B"])
    _fdf(build / "UI/framedef/globalstrings.fdf", ["A", "B"])
    assert c.fdf_structure_findings(build, en) == []


def test_fdf_structure_reorder_or_missing_is_flagged(tmp_path):
    en, build = tmp_path / "en", tmp_path / "build"
    _fdf(en / "globalstrings.fdf", ["A", "B"])
    _fdf(build / "UI/framedef/globalstrings.fdf", ["B", "A"])
    assert [f.rule for f in c.fdf_structure_findings(build, en)] == ["fdf-structure-changed"]
    (build / "UI/framedef/globalstrings.fdf").unlink()
    assert [f.rule for f in c.fdf_structure_findings(build, en)] == ["fdf-missing"]


# ---------------------------------------------------------------- WTS parser (campaign maps)
WTS = """STRING 1
// comment, Label
{
Hello world
}

STRING 2
// Hotkey
{
X
}

STRING 3 // EditorSuffix, suffix
{
 suffix
}

STRING 4
{
------------------------------------------------------------------------------
Text with braces
}
"""


def test_parse_wts_keeps_blocks_with_comments_between_id_and_brace():
    got = c.parse_wts(WTS)
    assert set(got) == {1, 2, 3, 4}
    assert got[1] == ("Hello world", "Label")
    assert got[2] == ("X", "Hotkey")
    assert got[3][1] == "suffix"
    assert "Text with braces" in got[4][0]


def test_wts_visibility_skips_engine_labels_and_placeholders():
    assert not c._wts_visible("S", "Hotkey")
    assert not c._wts_visible("suffix", "EditorSuffix")
    assert not c._wts_visible("Blizzard Entertainment", "")
    assert not c._wts_visible("(null)", "")
    assert not c._wts_visible("42", "")
    assert c._wts_visible("Hello world", "Text")


# ---------------------------------------------------------------- registry and docs
def test_surfaces_lock_roc_tft_split():
    required = {
        ("Units/*.txt", "both"),
        ("UI/campaignstrings.txt", "roc"),
        ("UI/campaignstrings_exp.txt", "tft"),
        ("_balance/custom_v0.w3mod", "roc"),
        ("_balance/melee_v0.w3mod", "roc"),
        ("_balance/custom_v1.w3mod", "tft"),
        ("classic/roc/*.w3m|x", "roc"),
        ("classic/tft/*.w3m|x", "tft"),
        ("movies/captions/*.srt", "both"),
    }
    got = {(s.path, s.game) for s in c.SURFACES}
    assert required <= got
    assert len({s.path for s in c.SURFACES}) == len(c.SURFACES), "duplicate surface row"
    assert all(s.game in ("roc", "tft", "both") for s in c.SURFACES)
    assert all(s.kind in ("units", "fdf", "ui_kv", "ui_plain", "balance", "maps", "srt") for s in c.SURFACES)


def test_contracts_doc_exists_and_lists_run_commands():
    doc = (REPO / "docs/contracts.md").read_text(encoding="utf-8")
    assert "make contracts" in doc and "python tools/run.py contracts" in doc
    assert "contracts_baseline.json" in doc
    known = "\n".join(p.read_text(encoding="utf-8") for p in (REPO / "tests").glob("test_*.py"))
    missing = sorted({t for t in re.findall(r"`(test_[a-z0-9_]+)`", doc) if not re.search(rf"def {t}\b", known)})
    assert not missing, f"docs/contracts.md mentions unknown tests: {missing}"


def test_contracts_wiring():
    mk = (REPO / "Makefile").read_text(encoding="utf-8")
    assert re.search(r"^contracts:", mk, re.M)
    assert "tests/test_contracts_synthetic.py" in mk
    assert "tests/test_contracts_data.py" not in mk.split("\nverify:")[0] + mk.split("CORE_TESTS_A :=")[1].split("\n")[0]
    import run
    assert "tests/test_contracts_synthetic.py" in run.CORE_TESTS_C
    assert "tests/test_contracts_data.py" not in run.CORE_TESTS_A + run.CORE_TESTS_B + run.CORE_TESTS_C + run.CORE_TESTS_D


def test_tip_level_count_must_match_en():
    # лапки навколо всього списку рівнів злили б підказки рівнів в одну (так зламався [Rhla])
    en = "[Rx]\nTip=Level |cffffcc00A|r one,Level |cffffcc00A|r two\nHotkey=A,A\n"
    ua = '[Rx]\nTip="Рівень один (|cffffcc00A|r),Рівень два (|cffffcc00A|r)"\nHotkey=A,A\n'
    assert ("[Rx] tip", "levels-changed") in {(f.ident, f.rule) for f in c.hotkey_problems(en, ua)}
    ok = "[Rx]\nTip=Рівень один (|cffffcc00A|r),Рівень два (|cffffcc00A|r)\nHotkey=A,A\n"
    assert c.hotkey_problems(en, ok) == []
