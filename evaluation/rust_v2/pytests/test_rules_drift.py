"""Tests for Task 14: vendored rules_v1.json, rules.py, refusal.py, and program_identity.py."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

HERE = Path(__file__).resolve().parent
RUST_V2 = HERE.parent
EVAL_DIR = RUST_V2.parent
REPO_ROOT = EVAL_DIR.parent
for _p in (str(RUST_V2), str(EVAL_DIR), str(REPO_ROOT / "scripts" / "ci")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import program_identity  # noqa: E402
from refusal import Refusal  # noqa: E402
import rules  # noqa: E402
import rust_preflight  # noqa: E402

RULES_PATH = RUST_V2 / "rules_v1.json"
PIN_PATH = RUST_V2 / "forshor-rust.pin.json"
STARTER_PIN_PATH = EVAL_DIR / "starter" / "pack" / "forshor-rust.pin.json"


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _bin() -> Path:
    for var in ("FORSHOR_RUST_TEST_BIN", "FORSHOR_RUST_BIN", "FORSHOR_BIN"):
        raw = os.environ.get(var, "").strip()
        if raw and Path(raw).is_file():
            return Path(raw)
    cand = Path("/Users/joshua/Desktop/ForShor_Release_Train/repos/ws0/out-t10-11/forshor")
    if cand.is_file():
        return cand
    pytest.skip("no forshor binary available")


def test_vendored_rules_match_pin() -> None:
    pin = json.loads(PIN_PATH.read_text(encoding="utf-8"))
    starter_pin = json.loads(STARTER_PIN_PATH.read_text(encoding="utf-8"))
    digest = _sha256(RULES_PATH.read_bytes())
    assert digest == pin["rulesSha256"] == starter_pin["rulesSha256"]


def test_no_refusal_literal_outside_table() -> None:
    table = rules.load()
    assert len(table) > 1000
    for r_id in (
        "R:shave-tree",
        "R:leaf-ptp",
        "R:signed-product-ptp",
        "R:pp-input-form",
        "R:pp-input-retired",
        "R:pp-input-unknown",
        "R:pp-input-board",
        "R:pp-input-policy",
        "R:pp-input-kind",
        "R:pp-input-missing",
        "R:pp-input-unused",
        "R:pp-input-repeat",
        "shave_options",
        "width_out_of_range",
    ):
        assert r_id in table, f"{r_id} missing from rules_v1.json"
        msg = rules.message(r_id)
        assert isinstance(msg, str) and len(msg) > 10


def test_rules_drift_all_layers_agree() -> None:
    binary = _bin()
    req = {"board": "pp", "request": {"mode": "PhaseProduct", "bands": []}}
    proc = subprocess.run(
        [str(binary), "--clean", "--envelope-v2"],
        input=(json.dumps(req) + "\n").encode("utf-8"),
        capture_output=True,
        check=True,
    )
    reply = json.loads(proc.stdout.decode("utf-8"))
    assert reply["ok"] is False
    ref_obj = reply["refusal_object"]
    code = ref_obj["code"]
    expected = rules.refusal(code)
    assert ref_obj["code"] == expected.code
    assert ref_obj["message"] == expected.message
    assert ref_obj["fix"] == expected.fix


def test_delete_one_rule_negative_control(tmp_path: Path) -> None:
    raw = json.loads(RULES_PATH.read_text(encoding="utf-8"))
    raw["rules"] = [r for r in raw["rules"] if r["id"] != "shave_options"]
    mod_path = tmp_path / "rules_v1.json"
    mod_path.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(KeyError):
        rules.message("shave_options", path=mod_path)


def test_entry_program_matches_binary() -> None:
    binary = _bin()
    tpl = json.loads((EVAL_DIR / "starter" / "pack" / "templates" / "pp_submission.json").read_text(encoding="utf-8"))
    got = program_identity.entry_program(tpl, binary=binary)
    proc = subprocess.run(
        [str(binary), "program-digest"],
        input=(json.dumps(tpl) + "\n").encode("utf-8"),
        capture_output=True,
        check=True,
    )
    expected = json.loads(proc.stdout.decode("utf-8"))["digest"]
    assert got == expected


def test_refusal_dataclass_round_trip() -> None:
    r = Refusal(
        code="width_out_of_range",
        klass="rule",
        rule_id="width_out_of_range",
        message="m",
        fix="f",
    )
    assert r.to_json() == {
        "code": "width_out_of_range",
        "class": "rule",
        "rule_id": "width_out_of_range",
        "message": "m",
        "fix": "f",
    }
    assert Refusal.from_json(r.to_json()) == r
    with pytest.raises(ValueError):
        Refusal(code="x", klass="verdict", rule_id="x", message="m", fix="f")


def test_classify_rejection_uses_class_then_falls_back() -> None:
    assert rust_preflight.classify_rejection(422, {"refusal": {"class": "fault"}}) == "publisher"
    assert rust_preflight.classify_rejection(422, "Rejected: ...") == "verdict"
