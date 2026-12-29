"""Verify-time PhaseProduct input checks (`check_pp_input_bundle`, `verify_only`)."""
from __future__ import annotations

import copy
import gzip
import json
from pathlib import Path
import re
import subprocess
import sys
import time
from typing import Any

import pytest

HERE = Path(__file__).resolve().parent
RUST_V2_DIR = HERE.parent
EVAL_DIR = RUST_V2_DIR.parent
REPO_ROOT = EVAL_DIR.parent
for _p in (str(RUST_V2_DIR), str(EVAL_DIR), str(REPO_ROOT / "scripts" / "ci")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import export_site_v2  # noqa: E402
import intake_rust  # noqa: E402
import program_identity  # noqa: E402

DATA_DIR = HERE / "data"
PR569 = json.loads((DATA_DIR / "pr569_policy.json").read_text(encoding="utf-8"))
PR570 = json.loads((DATA_DIR / "pr570_policy.json").read_text(encoding="utf-8"))
BUNDLE_63C96EFB = json.loads(gzip.decompress((DATA_DIR / "entry_63c96efb_bundle.json.gz").read_bytes()).decode("utf-8"))
ENTRY_ID = "63c96efb7451020d35231798e2a1aef6e055f734"


def _test_binary() -> Path:
    for cand in (
        Path("/private/var/folders/9b/f1mkdfl16898l4bcj2pz6sxr0000gn/T/opencode/ws3_fsr_build/forshor"),
        Path("/Users/joshua/Desktop/ForShor_Release_Train/repos/ws0/out-t12/forshor"),
    ):
        if cand.is_file():
            return cand
    return program_identity._resolve_binary()


def test_pr569_refused_at_verify_in_seconds(tmp_path: Path):
    src = tmp_path / "policy.json"
    src.write_text(json.dumps(PR569), encoding="utf-8")
    dummy_bin = tmp_path / "forshor"
    dummy_bin.write_bytes(b"mock-binary")
    calls: list[Any] = []

    def mock_runner(*args: Any, **kwargs: Any):
        calls.append((args, kwargs))
        raise AssertionError("binary should not be called when pp-input check refuses")

    t0 = time.monotonic()
    res = intake_rust.verify_only(
        source_path=src,
        binary=dummy_bin,
        login="alice",
        verification_out=tmp_path / "v.json",
        result_out=tmp_path / "r.json",
        runner=mock_runner,
        pp_entry_bundle=BUNDLE_63C96EFB,
        pp_chain_flag="off",
    )
    elapsed = time.monotonic() - t0
    assert elapsed < 10.0
    assert len(calls) == 0
    assert res.get("refused") is True
    assert res["refusal"].code == "R:pp-input-policy"
    assert res["refusal_object"]["code"] == "R:pp-input-policy"
    assert res["refusal_object"]["class"] == "rule"


def test_pr570_accepted(tmp_path: Path):
    src = tmp_path / "policy.json"
    src.write_text(json.dumps(PR570), encoding="utf-8")
    dummy_bin = tmp_path / "forshor"
    dummy_bin.write_bytes(b"mock-binary")
    calls: list[Any] = []

    class ReachedBinary(RuntimeError):
        pass

    def mock_runner(_bin: Path, payload: dict[str, Any], _cat: Path | None = None):
        calls.append(payload)
        raise ReachedBinary("reached binary")

    with pytest.raises(ReachedBinary):
        intake_rust.verify_only(
            source_path=src,
            binary=dummy_bin,
            login="npdeep",
            verification_out=tmp_path / "v.json",
            result_out=tmp_path / "r.json",
            runner=mock_runner,
            pp_entry_bundle=BUNDLE_63C96EFB,
            pp_chain_flag="off",
        )
    assert len(calls) >= 1


def _full_sub_on_63c96efb(**overrides: Any) -> dict[str, Any]:
    csub = copy.deepcopy(BUNDLE_63C96EFB["verification"]["canonicalSubmission"])
    doc: dict[str, Any] = {
        "board": "full",
        "phaseProductEntry": ENTRY_ID,
        "request": copy.deepcopy(csub["request"]),
        "submitted": {
            "submitted_phase_leaf": copy.deepcopy(csub["submitted"]["submitted_phase_leaf"]),
            "submitted_readout": "semiclassical",
        },
    }
    doc.update(overrides)
    return doc


def _class_table_cases() -> list[tuple[str, str, dict[str, Any], dict[str, Any]]]:
    """24 cases: 6 codes x 2 boards (compose, full) x 2 examples each, with predicted code."""
    cases: list[tuple[str, str, dict[str, Any], dict[str, Any]]] = []

    # 1. R:pp-input-missing
    c_miss_1 = {k: v for k, v in PR570.items() if k != "phaseProductEntry"}
    c_miss_2 = {**c_miss_1, "readout": "coherent"}
    f_miss_1 = {k: v for k, v in _full_sub_on_63c96efb().items() if k != "phaseProductEntry"}
    f_miss_2 = {**f_miss_1, "power_order": "descending"}
    cases += [
        ("compose_missing_1", "R:pp-input-missing", c_miss_1, BUNDLE_63C96EFB),
        ("compose_missing_2", "R:pp-input-missing", c_miss_2, BUNDLE_63C96EFB),
        ("full_missing_1", "R:pp-input-missing", f_miss_1, BUNDLE_63C96EFB),
        ("full_missing_2", "R:pp-input-missing", f_miss_2, BUNDLE_63C96EFB),
    ]

    # 2. R:pp-input-board
    b_ptp = copy.deepcopy(BUNDLE_63C96EFB)
    b_ptp["entry"]["board"] = "ptp"
    b_ptp["entry"]["boards"] = ["ptp"]
    b_full_only = copy.deepcopy(BUNDLE_63C96EFB)
    b_full_only["entry"]["board"] = "full"
    b_full_only["entry"]["boards"] = ["full"]
    cases += [
        ("compose_board_1", "R:pp-input-board", PR570, b_ptp),
        ("compose_board_2", "R:pp-input-board", PR570, b_full_only),
        ("full_board_1", "R:pp-input-board", _full_sub_on_63c96efb(), b_ptp),
        ("full_board_2", "R:pp-input-board", _full_sub_on_63c96efb(), b_full_only),
    ]

    # 3. R:pp-input-policy
    f_pol_1 = _full_sub_on_63c96efb()
    f_pol_1["request"]["bands"][0]["threshold"] = 4000
    f_pol_2 = _full_sub_on_63c96efb()
    f_pol_2["request"]["overflow"] = "shave"
    c_pol_2 = copy.deepcopy(PR570)
    c_pol_2["modules"]["d"] = copy.deepcopy(PR569["modules"]["d"])
    cases += [
        ("compose_policy_1", "R:pp-input-policy", PR569, BUNDLE_63C96EFB),
        ("compose_policy_2", "R:pp-input-policy", c_pol_2, BUNDLE_63C96EFB),
        ("full_policy_1", "R:pp-input-policy", f_pol_1, BUNDLE_63C96EFB),
        ("full_policy_2", "R:pp-input-policy", f_pol_2, BUNDLE_63C96EFB),
    ]

    # 4. R:pp-input-kind
    # For full (non-compose route), kind compares adder, leaf, primitive.
    f_kind_1 = _full_sub_on_63c96efb()
    f_kind_1["request"]["sliced_add"] = False  # 63c96efb has sliced_add=True
    f_kind_2 = _full_sub_on_63c96efb()
    f_kind_2["submitted"].pop("submitted_phase_leaf", None)  # 63c96efb has signed_product leaf
    # For compose: compose designs bypass kind check (isComposedDesign), while non-compose full designs check kind.
    # To test R:pp-input-kind across both full and a compose-translated / non-compose-routed variant:
    f_kind_3 = _full_sub_on_63c96efb()
    f_kind_3["submitted"]["submitted_primitive"] = {
        "schema": "forshor.primitive-selection/v1",
        "scope": "pp",
        "backend": "catalytic-b2",
    }
    f_kind_4 = _full_sub_on_63c96efb()
    f_kind_4["submitted"]["submitted_phase_leaf"] = {
        "schema": "forshor.phase-leaf/v1",
        "form": "rotations",
        "method": "fallback",
    }
    cases += [
        ("kind_adder", "R:pp-input-kind", f_kind_1, BUNDLE_63C96EFB),
        ("kind_leaf_missing", "R:pp-input-kind", f_kind_2, BUNDLE_63C96EFB),
        ("kind_primitive", "R:pp-input-kind", f_kind_3, BUNDLE_63C96EFB),
        ("kind_leaf_diff", "R:pp-input-kind", f_kind_4, BUNDLE_63C96EFB),
    ]

    # 5. R:pp-input-retired
    b_ret_1 = copy.deepcopy(BUNDLE_63C96EFB)
    b_ret_1["retired"] = True
    b_ret_2 = copy.deepcopy(BUNDLE_63C96EFB)
    b_ret_2["retiredIds"] = [ENTRY_ID]
    cases += [
        ("compose_retired_1", "R:pp-input-retired", PR570, b_ret_1),
        ("compose_retired_2", "R:pp-input-retired", PR570, b_ret_2),
        ("full_retired_1", "R:pp-input-retired", _full_sub_on_63c96efb(), b_ret_1),
        ("full_retired_2", "R:pp-input-retired", _full_sub_on_63c96efb(), b_ret_2),
    ]

    # 6. R:pp-input-unknown
    b_unk_1 = {"id": ENTRY_ID, "lookup": {"schema": "forshor.pp-entry-lookup/v1", "id": ENTRY_ID, "found": False}}
    b_unk_2 = {"id": ENTRY_ID, "lookup": {"schema": "forshor.pp-entry-lookup/v1", "id": ENTRY_ID, "found": True}, "entry": None}
    cases += [
        ("compose_unknown_1", "R:pp-input-unknown", PR570, b_unk_1),
        ("compose_unknown_2", "R:pp-input-unknown", PR570, b_unk_2),
        ("full_unknown_1", "R:pp-input-unknown", _full_sub_on_63c96efb(), b_unk_1),
        ("full_unknown_2", "R:pp-input-unknown", _full_sub_on_63c96efb(), b_unk_2),
    ]
    return cases


def test_pp_input_class_table():
    pattern = re.compile(r"^Rejected: .+\. Fix: .+$")
    for label, expected_code, sub_doc, bundle in _class_table_cases():
        ref = intake_rust.check_pp_input_bundle(sub_doc, bundle)
        assert ref is not None, f"{label}: expected refusal {expected_code}, got None"
        assert ref.code == expected_code, f"{label}: expected {expected_code}, got {ref.code}"
        formatted = f"Rejected: {ref.message.rstrip('. ')}. Fix: {ref.fix}"
        assert pattern.match(formatted), f"{label}: {formatted!r} did not match pattern"


def test_entry_program_matches_published_digest():
    bin_path = _test_binary()
    cases = json.loads((DATA_DIR / "compose_full_board_cases.json").read_text(encoding="utf-8"))
    count = 0
    for name, doc in cases.items():
        if doc.get("board") not in ("compose", "full"):
            continue
        got = program_identity.entry_program(doc, binary=bin_path)
        proc = subprocess.run(
            [str(bin_path), "program-digest"],
            input=json.dumps(program_identity._prepare_policy(doc)).encode("utf-8"),
            capture_output=True,
            check=True,
        )
        want = json.loads(proc.stdout.decode("utf-8"))["digest"]
        assert got == want, name
        count += 1
    assert count > 0
    print(f"verified {count} compose/full rows against forshor program-digest")


def test_mutation_skip_kind_check_fails(monkeypatch: pytest.MonkeyPatch):
    fixed = intake_rust._bundle_kind_axes(BUNDLE_63C96EFB)
    monkeypatch.setattr(intake_rust, "_sub_kind_axes", lambda _doc: fixed)
    with pytest.raises(AssertionError):
        test_pp_input_class_table()
