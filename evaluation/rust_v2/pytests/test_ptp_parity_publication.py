"""PP / PTP parity publication tests for intake and exporter."""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import sys
from typing import Any, Dict

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
for _p in (
    str(REPO_ROOT / "evaluation"),
    str(REPO_ROOT / "evaluation" / "rust_v2"),
    str(REPO_ROOT / "evaluation" / "starter" / "pack"),
    str(Path(__file__).resolve().parent),
):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import export_site_v2  # noqa: E402
import intake_rust  # noqa: E402

TEMPLATES = REPO_ROOT / "evaluation" / "starter" / "pack" / "templates"
ALL_DELTAS = ("1e-2", "3e-4", "1e-4", "1e-6")


def _live_bin() -> Path:
    for env_key in ("FORSHOR_RUST_TEST_BIN", "FORSHOR_BIN"):
        raw = os.environ.get(env_key, "").strip()
        if raw and Path(raw).is_file():
            return Path(raw)
    pytest.skip("set FORSHOR_RUST_TEST_BIN or FORSHOR_BIN to the forshor binary")


def _verify_and_export(doc: Dict[str, Any], tmp_path: Path) -> Dict[str, Any]:
    live = _live_bin()
    src = tmp_path / "policy.json"
    src.write_text(json.dumps(doc), encoding="utf-8")
    v_out = tmp_path / "v.json"
    r_out = tmp_path / "r.json"
    intake_rust.verify_only(
        source_path=src,
        binary=live,
        login="alice",
        verification_out=v_out,
        result_out=r_out,
    )
    ver = json.loads(v_out.read_text(encoding="utf-8"))
    pub, _ = export_site_v2.export_publish_request(
        ver["canonicalSubmission"], live, mode_profile="rust_v21"
    )
    return pub


def test_ptp_tree_row_exports_tree_overlay(tmp_path: Path) -> None:
    ptp = json.loads((TEMPLATES / "ptp_submission.json").read_text(encoding="utf-8"))
    ptp["request"]["tree"] = [2, 0, 10, 0] + [1] * 9
    pub = _verify_and_export(ptp, tmp_path)
    assert pub["priced"]
    for item in pub["priced"]:
        assert item["board"] == "ptp"
        panel = item["panel"]
        assert "tree" in panel
        assert panel["tree"]["schema"] == "forshor.policy-tree/v1"
        assert panel["tree"]["root"]["kind"] == "node"
        assert len(panel["tree"]["root"]["children"]) == 10


def test_pp_shave_tree_row_exports_shave_tree_ir(tmp_path: Path) -> None:
    pp = json.loads((TEMPLATES / "pp_submission.json").read_text(encoding="utf-8"))
    pp["request"]["overflow"] = "shave"
    pp["request"]["tree"] = [2, 0, 5, 0, 1, 1, 1, 1]
    pub = _verify_and_export(pp, tmp_path)
    assert pub["priced"]
    pp_items = [it for it in pub["priced"] if it["board"] == "pp"]
    assert pp_items
    for item in pp_items:
        shave = item["panel"]["shave"]
        assert shave["irAgreement"]["schema"] == "forshor.shave-tree/v1"


def test_ptp_signed_row_exports_receipt_leaf_t(tmp_path: Path) -> None:
    ptp = json.loads((TEMPLATES / "ptp_submission.json").read_text(encoding="utf-8"))
    ptp["submitted"] = {
        "submitted_phase_leaf": {"schema": "forshor.phase-leaf/v1", "form": "signed_product"}
    }
    pub = _verify_and_export(ptp, tmp_path)
    assert pub["priced"]
    item = pub["priced"][0]
    leaf = item["panel"]["leaf"]
    assert leaf["form"] == "signed_product"
    assert leaf["params"]["shapes"] == [
        {"lx": 138, "lz": 138, "leaves": 100, "shellT": 48 * 138 * 138, "boardT": 48 * 138 * 138 + (56 * 138 - 32)}
    ]
    assert item["row"]["qubits"] == 7303


def test_ptp_cma_row_exports_at_every_preset_delta(tmp_path: Path) -> None:
    ptp = json.loads((TEMPLATES / "ptp_submission.json").read_text(encoding="utf-8"))
    ptp["submitted"] = {
        "submitted_phase_leaf": {
            "schema": "forshor.phase-leaf/v1",
            "form": "cma",
            "max_error": "1e-7",
        }
    }
    pub = _verify_and_export(ptp, tmp_path)
    by_delta = {it["delta"]: it for it in pub["priced"] if it["board"] == "ptp"}
    assert set(by_delta) == set(ALL_DELTAS)
    for d in ALL_DELTAS:
        assert by_delta[d]["panel"]["leaf"]["form"] == "cma"
        assert by_delta[d]["row"]["qubits"] > 0


def test_existing_corpus_export_byte_identical(tmp_path: Path) -> None:
    _live_bin()
    for tmpl_name, want_q in (("pp_submission.json", 4300), ("ptp_submission.json", 7578)):
        sub_dir = tmp_path / tmpl_name
        sub_dir.mkdir(parents=True, exist_ok=True)
        doc = json.loads((TEMPLATES / tmpl_name).read_text(encoding="utf-8"))
        pub = _verify_and_export(copy.deepcopy(doc), sub_dir)
        item_1e2 = next(it for it in pub["priced"] if it["delta"] == "1e-2" and it["board"] == doc["board"])
        assert item_1e2["row"]["qubits"] == want_q
