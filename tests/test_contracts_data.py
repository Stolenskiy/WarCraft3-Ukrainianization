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
    assert "Campaign/orc05.w3m" in paths and "Campaign/FrozenThrone/orcx01.w3x" in paths and not any(p.startswith("classic/") for p in paths)
    bad = c.lan_findings(paths)
    assert not bad, f"paths forbidden by ADR 0008 in the classic-1.31 install: {[f.key for f in bad[:20]]}"
