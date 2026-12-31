"""tools/ui_strings.py + хук textpack.build: UI-таблиці 1.31 (campaignstrings, machelpstrings) на синтетичних шаблонах."""
import json
import re
from pathlib import Path

import textpack as tp
import ui_strings as u

REPO = Path(__file__).resolve().parent.parent
CYR = re.compile(r"[А-Яа-яЇїІіЄєҐґ]")

TPL = (
    '[Index]\r\n'
    '// коментар\r\n'
    'List="A","B"\r\n'
    '\r\n'
    '[A]\r\n'
    'Header="Head A"\r\n'
    'Name="Title A"\r\n'
    'DefaultOpen=1\r\n'
    'Background="BackdropA"\r\n'
    'AmbientSound="LoopA"\r\n'
    'OpenCinematic="Reel","Opening A","OpenA"\r\n'
    'EndCinematic=""\r\n'
    'Mission0="Part One","Alpha","Campaign\\Alpha01.w3m"\r\n'
    'Mission1="Part Two","Beta","Campaign\\Frozen\\Beta02.w3x"\r\n'
    'Mission2="Finale","Gamma","Doodads\\Cinematic\\End\\End.mdl"\r\n'
)
TABLE = {"A": {
    "Header": ["Голова"], "Name": ["Назва"], "OpenCinematic": ["Ролик", "Вступ"],
    "Mission0": ["Частина перша", "Альфа"], "Mission1": ["Частина друга", "Бета"], "Mission2": ["Фінал", "Гамма"],
}}
MAPS = {"alpha01.w3m": "classic\\roc\\Alpha01.w3m", "beta02.w3x": "classic\\tft\\beta02.w3x"}
SYNTH_TABLE = {
    "campaignstrings.txt": TABLE,
    "campaignstrings_exp.txt": {"A": {"Header": ["Голова"], "Mission0": ["Частина перша", "Бета"]}},
    "machelpstrings.txt": {"L1": "|Cffc5ff26ГОЛОВА|r", "L4": "- Рядок один."},
}


def write(path: Path, text: str, bom=False, nl="\r\n") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((b"\xef\xbb\xbf" if bom else b"") + text.replace("\r\n", "\n").replace("\n", nl).encode("utf-8"))
    return path


def lines_of(path: Path):
    return path.read_bytes().decode("utf-8").splitlines()


# ---------------------------------------------------------------- campaignstrings
def test_build_campaign_replaces_only_our_fields(tmp_path):
    tpl = write(tmp_path / "t.txt", TPL)
    out = tmp_path / "o.txt"
    st = u.build_campaign(tpl, TABLE, out, maps={}, redirect=False)
    src, got = TPL.encode().split(b"\r\n"), out.read_bytes().split(b"\r\n")
    assert len(src) == len(got) and out.read_bytes().count(b"\r\n") == len(src) - 1
    changed = {i for i, (a, b) in enumerate(zip(src, got, strict=True)) if a != b}
    assert changed == {5, 6, 10, 12, 13, 14}                      # лише наші рядки; решта байт у байт із шаблону
    assert got[10] == 'OpenCinematic="Ролик","Вступ","OpenA"'.encode()   # id ролика не змінюємо
    assert got[12] == 'Mission0="Частина перша","Альфа","Campaign\\Alpha01.w3m"'.encode()
    assert got[8] == b'Background="BackdropA"' and got[9] == b'AmbientSound="LoopA"'
    assert got[11] == b'EndCinematic=""'
    assert st == {"values": 6, "fields": 10, "unused": [], "mismatch": [], "missions": 3,
                  "redirected": [], "not_redirected": []}
    en, ua = TPL.encode().split(b"\r\n"), got
    for a, b in zip(en, ua, strict=True):                                      # кількість полів у кожному значенні така сама
        if b"Mission" in a or b"Cinematic" in a:
            assert len(u.split_fields(a.decode().split("=", 1)[1])) == len(u.split_fields(b.decode().split("=", 1)[1]))


def test_build_campaign_keeps_bom_and_lf(tmp_path):
    tpl = write(tmp_path / "t.txt", TPL, bom=True, nl="\n")
    out = tmp_path / "o.txt"
    u.build_campaign(tpl, TABLE, out)
    raw = out.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf") and b"\r\n" not in raw and raw.count(b"\n") == len(TPL.splitlines())


def test_build_campaign_mismatch_and_unused(tmp_path):
    tpl = write(tmp_path / "t.txt", TPL)
    out = tmp_path / "o.txt"
    bad = {"A": {"Header": ["Раз", "Два"], "NoSuchKey": ["Зайве"]}}
    st = u.build_campaign(tpl, bad, out)
    assert st["mismatch"] == ["[A] Header"] and st["unused"] == ["[A] NoSuchKey"] and st["values"] == 0
    assert 'Header="Head A"' in out.read_text(encoding="utf-8")


def test_redirect_uses_pack_maps_with_their_case(tmp_path):
    tpl = write(tmp_path / "t.txt", TPL)
    out = tmp_path / "o.txt"
    st = u.build_campaign(tpl, TABLE, out, maps=MAPS, redirect=True)
    text = out.read_text(encoding="utf-8")
    assert '"classic\\roc\\Alpha01.w3m"' in text and '"classic\\tft\\beta02.w3x"' in text
    assert st["missions"] == 3 and len(st["redirected"]) == 2
    assert st["not_redirected"] == [{"key": "[A] Mission2", "path": "Doodads\\Cinematic\\End\\End.mdl",
                                      "reason": "не карта (кінцева сцена)"}]


def test_redirect_missing_map_reported_and_path_kept(tmp_path):
    tpl = write(tmp_path / "t.txt", TPL)
    out = tmp_path / "o.txt"
    st = u.build_campaign(tpl, TABLE, out, maps={"alpha01.w3m": MAPS["alpha01.w3m"]}, redirect=True)
    assert len(st["redirected"]) == 1 and len(st["not_redirected"]) == 2
    assert st["not_redirected"][0]["key"] == "[A] Mission1" and "немає карти" in st["not_redirected"][0]["reason"]
    assert '"Campaign\\Frozen\\Beta02.w3x"' in out.read_text(encoding="utf-8")


def test_redirect_off_keeps_original_paths(tmp_path):
    tpl = write(tmp_path / "t.txt", TPL)
    out = tmp_path / "o.txt"
    st = u.build_campaign(tpl, TABLE, out, maps=MAPS, redirect=False)
    text = out.read_text(encoding="utf-8")
    assert '"Campaign\\Alpha01.w3m"' in text and '"Campaign\\Frozen\\Beta02.w3x"' in text
    assert st["redirected"] == [] and st["not_redirected"] == [] and st["missions"] == 3


# ---------------------------------------------------------------- machelpstrings
PLAIN = "|Cffc5ff26HEAD|r\n\n|Cfffed312F9|r\n- Line one.\n- Line two."


def test_build_plain_replaces_by_line_number_and_keeps_layout(tmp_path):
    tpl = write(tmp_path / "t.txt", PLAIN)
    out = tmp_path / "o.txt"
    st = u.build_plain(tpl, {"L1": "|Cffc5ff26ГОЛОВА|r", "L4": "- Рядок один.", "L99": "зайве", "L2": "порожній"}, out)
    raw = out.read_bytes()
    assert raw == "|Cffc5ff26ГОЛОВА|r\r\n\r\n|Cfffed312F9|r\r\n- Рядок один.\r\n- Line two.".encode()
    assert not raw.endswith(b"\n")                                # рядок без переводу в кінці лишається таким
    assert st == {"lines": 2, "unused": ["L99"], "mismatch": ["L2"]}


def test_build_plain_keeps_bom(tmp_path):
    tpl = write(tmp_path / "t.txt", PLAIN, bom=True)
    out = tmp_path / "o.txt"
    u.build_plain(tpl, {"L1": "|Cffc5ff26ГОЛОВА|r"}, out)
    assert out.read_bytes().startswith(b"\xef\xbb\xbf")


# ---------------------------------------------------------------- таблиця в git
def test_translation_table_structure():
    data = json.loads(u.TABLE_PATH.read_text(encoding="utf-8"))
    assert set(data) == {"_comment", "campaignstrings.txt", "campaignstrings_exp.txt", "machelpstrings.txt"}
    assert "оригінал" in data["_comment"] or "ADR" in data["_comment"]
    for name in ("campaignstrings.txt", "campaignstrings_exp.txt"):
        assert data[name], name
        for sec, keys in data[name].items():
            assert re.fullmatch(r"[A-Za-z]+", sec), sec
            for key, row in keys.items():
                kind = re.sub(r"\d+$", "", key)
                assert kind in ("Header", "Name", "IntroCinematic", "OpenCinematic", "EndCinematic", "Mission"), key
                assert isinstance(row, list) and len(row) == (1 if kind in ("Header", "Name") else 2), key
                for s in row:
                    assert isinstance(s, str) and s.strip() and CYR.search(s), (sec, key, s)
                    assert '"' not in s and "\n" not in s and "\\" not in s, (sec, key, s)
    mac = data["machelpstrings.txt"]
    assert len(mac) >= 60
    for key, line in mac.items():
        assert re.fullmatch(r"L\d+", key) and isinstance(line, str) and line.strip() and CYR.search(line), key
        assert "\n" not in line


# ---------------------------------------------------------------- хук textpack.build
UNITS = "[hpea]\nTip=Селянин\nHotkey=P\n"


def make_up(tmp_path: Path) -> Path:
    up = tmp_path / "up"
    (up / "Units").mkdir(parents=True)
    (up / "Units/humanunitstrings.txt").write_text(UNITS, encoding="utf-8")
    (up / "classic/roc").mkdir(parents=True)
    (up / "classic/roc/alpha01.w3m").write_bytes(b"W3M")
    (up / "classic/tft").mkdir(parents=True)
    (up / "classic/tft/beta02.w3x").write_bytes(b"W3X")
    return up


def make_tpl(tmp_path: Path) -> Path:
    d = tmp_path / "ui-en"
    write(d / "campaignstrings.txt", TPL)
    write(d / "campaignstrings_exp.txt", '[A]\nHeader="Head A"\nMission0="Part One","Beta","Campaign\\Frozen\\Beta02.w3x"\n')
    write(d / "machelpstrings.txt", PLAIN)
    return d


def run_build(tmp_path, monkeypatch, target=None, ui_template="default"):
    monkeypatch.setenv("WC3UA_ROOT", str(tmp_path / "root"))
    monkeypatch.setattr(u, "load", lambda: SYNTH_TABLE)
    up = {"commit": "a" * 40, "variant": "full", "archive_sha256": "0" * 64, "files_dir": str(make_up(tmp_path))}
    tpl = make_tpl(tmp_path) if ui_template == "default" else ui_template
    return tp.build(target or tp.load_target("classic-1.31"), up, out=tmp_path / "out", ui_template=tpl)


def test_textpack_build_adds_ui_files_and_redirects(tmp_path, monkeypatch):
    t = {**tp.load_target("classic-1.31"), "campaign_map_redirect": True}
    res = run_build(tmp_path, monkeypatch, target=t)
    roc = res.files["UI/campaignstrings.txt"].read_text(encoding="utf-8")
    exp = res.files["UI/campaignstrings_exp.txt"].read_text(encoding="utf-8")
    mac = res.files["UI/machelpstrings.txt"].read_text(encoding="utf-8")
    assert '"classic\\roc\\alpha01.w3m"' in roc and '"Campaign\\Alpha01.w3m"' not in roc
    assert '"classic\\tft\\beta02.w3x"' in exp
    assert "|Cffc5ff26ГОЛОВА|r" in mac and "- Рядок один." in mac and "|Cfffed312F9|r" in mac
    ui = res.stats["ui"]
    assert len(ui["campaignstrings.txt"]["redirected"]) == 1 and ui["campaignstrings_exp.txt"]["values"] == 2
    assert ui["machelpstrings.txt"]["lines"] == 2


def test_textpack_build_switch_off_keeps_campaign_paths(tmp_path, monkeypatch):
    # реальна ціль: вимкнено 2026-12-31 (1.31.1 не відкриває Reforged-карти upstream)
    t = tp.load_target("classic-1.31")
    assert t["campaign_map_redirect"] is False
    res = run_build(tmp_path, monkeypatch, target=t)
    roc = res.files["UI/campaignstrings.txt"].read_text(encoding="utf-8")
    exp = res.files["UI/campaignstrings_exp.txt"].read_text(encoding="utf-8")
    assert '"Campaign\\Alpha01.w3m"' in roc and '"classic\\roc' not in roc
    assert '"Campaign\\Frozen\\Beta02.w3x"' in exp
    assert res.stats["ui"]["campaignstrings.txt"]["redirected"] == []


def test_textpack_build_without_ui_template_skips_not_breaks(tmp_path, monkeypatch):
    res = run_build(tmp_path, monkeypatch, ui_template=None)
    assert not any(r.startswith("UI/campaignstrings") or r.startswith("UI/machelp") for r in res.files)
    assert any("UI 1.31" in s for s in res.skipped)


def test_ui_tables_are_client_side_only(tmp_path):
    import install_pack as ip
    for rel in ("UI/campaignstrings.txt", "UI/campaignstrings_exp.txt", "UI/machelpstrings.txt"):
        assert ip.lan_forbidden(rel) is None, rel
    assert ip.lan_forbidden("Campaign/Alpha01.w3m") is not None        # у Campaign/ нічого не кладемо (ADR 0008)
    assert ip.lan_forbidden("classic/roc/alpha01.w3m") is None
    src = tmp_path / "src.txt"
    src.write_text("x", encoding="utf-8")
    plan = ip.plan_text(tmp_path / "root", {"UI/campaignstrings.txt": src})
    assert [f["rel"] for f in plan["files"]] == ["UI/campaignstrings.txt"] and plan["skipped"] == []
