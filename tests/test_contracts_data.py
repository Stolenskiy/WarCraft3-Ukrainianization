"""Contract suite, data tier: built text pack + CASC-extracted EN originals (`make contracts`).

Local caches only (`data/local/cache/`, gitignored). In `make verify`/CI these tests skip cleanly when the caches
are absent; `make contracts` sets WC3UA_CONTRACTS_STRICT=1 and the report step fails first with a hint.
Known gaps are IDs only in tests/contracts_baseline.json — the ratchet fails on new IDs AND on fixed IDs
(remove them with `python tools/contracts.py baseline`).
"""
import os

import contracts as c
import pytest

STRICT = os.environ.get(c.STRICT_ENV) == "1"


def _require_data():
    try:
        c.check_data_available()
    except c.DataMissing as ex:
        if STRICT:
            pytest.fail(f"contract data missing (make contracts fails, never skips): {ex}")
        pytest.skip(f"contract data missing (run `make contracts`): {ex}")


def _ratchet(section: str):
    _require_data()
    baseline = c.load_baseline()
    assert section in baseline, f"{c.BASELINE_PATH} has no '{section}' list"
    current = set(c.current_ids()[section])
    known = set(baseline[section])
    new, fixed = c.ratchet_diff(current, known)
    assert not new, (f"new {section} gaps not in tests/contracts_baseline.json ({len(new)}); "
                     f"first: {new[:15]} — fix them, or add deliberately via `python tools/contracts.py baseline`")
    assert not fixed, (f"{len(fixed)} {section} gaps from the baseline no longer occur: {fixed[:15]} — "
                       "shrink the baseline: `python tools/contracts.py baseline`")


def test_completeness_ratchet():
    _ratchet("completeness")
    summary = c.render_summary()
    assert "RoC=" in summary and "TFT=" in summary


def test_quality_ratchet():
    _ratchet("quality")


def test_hotkeys_ratchet():
    _ratchet("hotkeys")


def test_engine_fields_unchanged():
    _require_data()
    found = c.engine_findings()
    assert not found, f"engine keys/numbers differ from EN: {[f.key for f in found[:15]]}"


def test_fdf_structure_keeps_131_template():
    _require_data()
    found = c.fdf_structure_findings()
    assert not found, f"built FDF differs from the 1.31 EN template: {[f.key for f in found[:10]]}"


def test_lan_install_is_client_side_only():
    _require_data()
    paths = c.installed_paths()
    assert len(paths) > 100, f"enumeration looks incomplete: {len(paths)} paths"
    assert "classic/roc/orc05.w3m" in paths and "classic/tft/orcx01.w3x" in paths and not any(p.startswith("Campaign/") for p in paths)
    bad = c.lan_findings(paths)
    assert not bad, f"paths forbidden by ADR 0008 in the classic-1.31 install: {[f.key for f in bad[:20]]}"


def test_missions_are_linked_to_our_maps():
    """Campaign\\… opens the game's own EN map: the menu and every map script must lead to the built classic/ maps."""
    _require_data()
    import re

    import wc3map
    b = c.build_dir()
    for sub, menu in (("roc", "campaignstrings.txt"), ("tft", "campaignstrings_exp.txt")):
        built = {p.name for p in (b / "classic" / sub).iterdir()}
        text = (b / "UI" / menu).read_text(encoding="utf-8-sig")
        reached = {x.lower() for x in re.findall(r'"classic\\(?:roc|tft)\\([^"]+)"', text)}
        assert not re.findall(r'^Mission\d+=.*"Campaign\\', text, re.M), f"{menu}: a mission still opens the EN map"
        left = []
        for name in sorted(built):
            j = wc3map.MapArchive(str(b / "classic" / sub / name)).read_file("war3map.j").decode("latin-1")
            reached |= {x.lower() for x in re.findall(r'"classic\\\\(?:roc|tft)\\\\([^"]+)"', j)}
            if f'"classic\\\\{sub}\\\\"' in j:                                 # Rexxar zones: folder + name + extension
                reached |= {f"{x.lower()}.w3x" for x in re.findall(r'"([A-Za-z0-9_]+)"', j)} & built
            left += [(name, x) for x in re.findall(r'"Campaign\\\\([^"]*)"', j, re.I)
                     if x.split("\\")[-1].lower() not in c.ct.CREDITS_MAPS]
        assert len(built) == {"roc": 42, "tft": 51}[sub]
        assert not left, f"scripts still lead to EN maps: {left[:5]}"
        assert reached >= built, f"unreachable: {sorted(built - reached)[:5]}"
        assert not {x for x in reached if x.endswith((".w3m", ".w3x"))} - built, "a path leads to a map that was not built"
