"""Full-board adaptive-b3 exporter arm (`full-rust-primitive-b3/v1`) and vendored `b3_atlases_v1.json` tests."""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import subprocess
from typing import Any, Dict

import pytest

import test_rust_v2 as base  # noqa: E402  (sets sys.path for rust_v2 modules)
import export_site_v2  # noqa: E402

RUST_V2_DIR = Path(__file__).resolve().parents[1]
ATLASES_PATH = RUST_V2_DIR / "b3_atlases_v1.json"

DESIGN_A_BILL: Dict[str, Any] = {
    "Q": 9294,
    "T": 2398671989439.666,
    "T_kind": "expected",
    "primitive": {
        "atlas": {
            "id": "standalone",
            "rule": "standalone-b3-certified-digits/v1",
            "sha256": "30fd0481b413753e564c48fc57ca430820447d312929cf388bdf70450d258a41",
            "siteAllowance": "1/225000000000",
            "siteExpectedT": "114001/100",
        },
        "backend": "adaptive-b3",
        "budget_rule": "pool-half-delta-hd-half/v1",
        "error_unit": "half_diamond",
        "phase_T": 1159933339165,
        "scope": "pp",
        "sites": 1017476460,
    },
    "attribution": {
        "B3": {
            "allowance": "22610588e-10",
            "atlas": {
                "id": "standalone",
                "rule": "standalone-b3-certified-digits/v1",
                "sha256": "30fd0481b413753e564c48fc57ca430820447d312929cf388bdf70450d258a41",
                "siteAllowance": "1/225000000000",
                "siteExpectedT": "114001/100",
            },
            "budget_rule": "pool-half-delta-hd-half/v1",
            "error_unit": "half_diamond",
            "per_site_expected_T": "114001/100",
            "phase_T": 1159933339165,
            "probe_qubits": 1,
            "site_allowance": "1/225000000000",
            "sites": 1017476460,
            "t_kind": "expected_adaptive",
        }
    },
}

WHOLE_RUN_J41_BILL: Dict[str, Any] = {
    "Q": 9252,
    "T": 18820833069721.52,
    "T_kind": "expected",
    "primitive": {
        "atlas": {
            "id": "2^-41",
            "rule": "full-run-b3-certified-digits/v1",
            "sha256": "a58a5ebf24fd8a6bb2054ee50452cc6755454667e28ff5223895b5430937f93d",
            "siteAllowance": "1/2199023255552",
            "siteExpectedT": "138401/100",
        },
        "backend": "adaptive-b3",
        "budget_rule": "pool-half-delta-hd-half/v1",
        "error_unit": "half_diamond",
        "phase_T": 16827357107352,
        "scope": "pp",
        "sites": 12158407170,
    },
    "attribution": {
        "B3": {
            "allowance": "276450172577824559994041919708251953125e-41",
            "atlas": {
                "id": "2^-41",
                "rule": "full-run-b3-certified-digits/v1",
                "sha256": "a58a5ebf24fd8a6bb2054ee50452cc6755454667e28ff5223895b5430937f93d",
                "siteAllowance": "1/2199023255552",
                "siteExpectedT": "138401/100",
            },
            "budget_rule": "pool-half-delta-hd-half/v1",
            "error_unit": "half_diamond",
            "per_site_expected_T": "138401/100",
            "phase_T": 16827357107352,
            "probe_qubits": 1,
            "site_allowance": "1/2199023255552",
            "sites": 12158407170,
            "t_kind": "expected_adaptive",
        }
    },
}

FULL_SHAVE_B3_BILL: Dict[str, Any] = {
    "Q": 12893,
    "T": 266601405056499.0,
    "T_kind": "expected",
    "primitive": {
        "atlas": {
            "id": "2^-45",
            "rule": "full-run-b3-certified-digits/v1",
            "sha256": "255c5e7e21f7d4e077eba30efb6e71af7cfc9d295440ad18128d71e0741604cc",
            "siteAllowance": "1/35184372088832",
            "siteExpectedT": "150101/100",
        },
        "backend": "adaptive-b3",
        "budget_rule": "pool-half-delta-hd-half/v1",
        "error_unit": "half_diamond",
        "kick_sites": 177466931907,
        "phase_T": 266379639461727,
        "realized_as": "adaptive B3 kick at every tap site of the ancilla-free run",
        "scope": "pp",
        "sites": 177466931907,
    },
    "kick": {
        "atlas": {
            "id": "2^-45",
            "rule": "full-run-b3-certified-digits/v1",
            "sha256": "255c5e7e21f7d4e077eba30efb6e71af7cfc9d295440ad18128d71e0741604cc",
            "siteAllowance": "1/35184372088832",
            "siteExpectedT": "150101/100",
        },
        "budget_rule": "pool-half-delta-hd-half/v1",
        "error_unit": "half_diamond",
        "form": "b3",
        "kick_sites": 177466931907,
        "per_site_expected_T": "150101/100",
        "phase_T": 266379639461727,
        "probe_qubits": 1,
        "site_allowance": "1/35184372088832",
        "sites": 177466931907,
        "t_kind": "expected_adaptive",
    },
}


def test_design_a_row_exports():
    blk = export_site_v2.build_full_b3_primitive_block(copy.deepcopy(DESIGN_A_BILL), "1e-2")
    assert blk["rule"] == export_site_v2.FULL_B3_RULE == "full-rust-primitive-b3/v1"
    assert blk["atlas"]["id"] == "standalone"
    assert blk["sites"] == 1017476460
    assert blk["phase_T"] == 1159933339165
    assert blk["errorUnit"] == "half_diamond"
    assert blk["budgetRule"] == "pool-half-delta-hd-half/v1"
    assert blk["rankedT"] == DESIGN_A_BILL["T"]
    assert blk["qubits"] == DESIGN_A_BILL["Q"]


def test_whole_run_j41_exports():
    blk = export_site_v2.build_full_b3_primitive_block(copy.deepcopy(WHOLE_RUN_J41_BILL), "1e-2")
    assert blk["rule"] == export_site_v2.FULL_B3_RULE == "full-rust-primitive-b3/v1"
    assert blk["atlas"]["id"] == "2^-41"
    assert blk["sites"] == 12158407170
    assert blk["phase_T"] == 16827357107352
    assert blk["siteExpectedT"] == "138401/100"
    assert blk["siteAllowance"] == "1/2199023255552"
    assert blk["errorUnit"] == "half_diamond"
    assert blk["budgetRule"] == "pool-half-delta-hd-half/v1"


def test_full_shave_b3_exports():
    blk = export_site_v2.build_full_b3_primitive_block(copy.deepcopy(FULL_SHAVE_B3_BILL), "1e-2")
    assert blk["rule"] == export_site_v2.FULL_B3_RULE == "full-rust-primitive-b3/v1"
    assert blk["atlas"]["id"] == "2^-45"
    assert blk["sites"] == 177466931907
    assert blk["phase_T"] == 266379639461727
    assert blk["siteExpectedT"] == "150101/100"
    assert blk["siteAllowance"] == "1/35184372088832"
    assert blk["errorUnit"] == "half_diamond"
    assert blk["budgetRule"] == "pool-half-delta-hd-half/v1"
    assert blk["rankedT"] == FULL_SHAVE_B3_BILL["T"]
    assert blk["qubits"] == FULL_SHAVE_B3_BILL["Q"]


def test_tampered_expected_t_refused():
    # siteExpectedT="114001/100" paired with atlas 2^-41 -> refused
    bad_atlas = copy.deepcopy(WHOLE_RUN_J41_BILL)
    bad_atlas["primitive"]["atlas"]["siteExpectedT"] = "114001/100"
    bad_atlas["attribution"]["B3"]["atlas"]["siteExpectedT"] = "114001/100"
    with pytest.raises(RuntimeError, match="atlas"):
        export_site_v2.build_full_b3_primitive_block(bad_atlas, "1e-2")

    bad_attr = copy.deepcopy(WHOLE_RUN_J41_BILL)
    bad_attr["attribution"]["B3"]["per_site_expected_T"] = "114001/100"
    with pytest.raises(RuntimeError, match="atlas"):
        export_site_v2.build_full_b3_primitive_block(bad_attr, "1e-2")

    # phase_T rounded twice (+1) -> refused
    bad_phase = copy.deepcopy(WHOLE_RUN_J41_BILL)
    bad_phase["primitive"]["phase_T"] += 1
    bad_phase["attribution"]["B3"]["phase_T"] += 1
    with pytest.raises(RuntimeError, match="census does not add up"):
        export_site_v2.build_full_b3_primitive_block(bad_phase, "1e-2")

    # wrong error_unit -> refused
    bad_unit = copy.deepcopy(WHOLE_RUN_J41_BILL)
    bad_unit["primitive"]["error_unit"] = "operator_norm"
    with pytest.raises(RuntimeError, match="half_diamond"):
        export_site_v2.build_full_b3_primitive_block(bad_unit, "1e-2")

    # wrong budget_rule -> refused
    bad_rule = copy.deepcopy(WHOLE_RUN_J41_BILL)
    bad_rule["primitive"]["budget_rule"] = "unknown-budget-rule/v1"
    with pytest.raises(RuntimeError, match="budget_rule"):
        export_site_v2.build_full_b3_primitive_block(bad_rule, "1e-2")


def test_vendored_atlases_match_binary():
    assert ATLASES_PATH.is_file()
    vendored = ATLASES_PATH.read_bytes()
    doc = json.loads(vendored)
    assert doc["schema"] == "forshor.b3-atlases/v1"
    assert [a["id"] for a in doc["atlases"]] == ["standalone", "2^-40", "2^-41", "2^-45"]

    bin_path = os.environ.get("FORSHOR_RUST_TEST_BIN") or os.environ.get("FORSHOR_BIN")
    if bin_path and os.access(bin_path, os.X_OK):
        out = subprocess.check_output([bin_path, "b3-atlases", "--json"])
        assert vendored == out
