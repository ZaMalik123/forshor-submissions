"""Width parameterization tests for intake, starter, and export (`test_width_n.py`)."""
from __future__ import annotations

import ast
import copy
import json
import os
from pathlib import Path
import sys
from typing import Any

import pytest

HERE = Path(__file__).resolve().parent
RUST_V2 = HERE.parent
EVAL_DIR = RUST_V2.parent
REPO_ROOT = EVAL_DIR.parent
STARTER_PACK = EVAL_DIR / "starter" / "pack"
for _p in (str(RUST_V2), str(EVAL_DIR), str(STARTER_PACK), str(REPO_ROOT / "scripts" / "ci")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import export_site_v2  # noqa: E402
import geometry  # noqa: E402
import intake_rust  # noqa: E402
import starter  # noqa: E402
import verification_identity  # noqa: E402

TEMPLATES = STARTER_PACK / "templates"
WIDTH_LITERALS = frozenset({2048, 2347, 4095, 4096, 4398, 6144})


def _live_bin() -> Path:
    for var in ("FORSHOR_RUST_TEST_BIN", "FORSHOR_RUST_BIN", "FORSHOR_BIN"):
        raw = os.environ.get(var, "").strip()
        if raw and Path(raw).is_file():
            return Path(raw)
    for cand in (
        REPO_ROOT.parent / "out_t9" / "forshor",
        REPO_ROOT.parent / "out_t7b3" / "forshor",
    ):
        if cand.is_file():
            return cand
    pytest.skip("no forshor binary available")


def intake_check(doc: dict[str, Any]) -> intake_rust.CheckSubmissionResult:
    return intake_rust.check_submission_doc(doc)


def starter_check(doc: dict[str, Any]) -> starter.StarterCheckResult:
    return starter.check_submission_doc(doc)


# ---------------------------------------------------------------------- big-int & caps
def test_int_str_16384_bits_roundtrip() -> None:
    geometry.enable_big_ints()
    m = (1 << 16384) - 1
    assert int(str(m)) == m and len(str(m)) == 4933
    assert intake_rust._parse_positive_int_like(str(m), "modulus") == m
    assert intake_rust._parse_positive_int_like(m, "modulus") == m
    assert starter._parse_positive_int_like(str(m), "modulus") == m
    assert starter._parse_positive_int_like(m, "modulus") == m


def test_decimal_cap_is_4933_digits() -> None:
    with pytest.raises(intake_rust.StrictSubmissionError):
        intake_rust._parse_positive_int_like("1" + "0" * 4933, "modulus")
    with pytest.raises(starter.StarterError):
        starter._parse_positive_int_like("1" + "0" * 4933, "modulus")


def test_caps_read_rule_table() -> None:
    assert intake_rust.MAX_SHIFT == geometry.limit("MAX_SHIFT") == 32768
    assert starter.MAX_SHIFT == intake_rust.MAX_SHIFT
    assert intake_rust.MAX_FF_J == geometry.limit("MAX_FF_J") == 32768
    assert starter.MAX_FF_J == intake_rust.MAX_FF_J
    assert intake_rust.DECIMAL_DIGITS == geometry.limit("decimal_digits") == 4933
    assert starter.DECIMAL_DIGITS == intake_rust.DECIMAL_DIGITS


def test_entry_points_enable_big_ints(monkeypatch: pytest.MonkeyPatch) -> None:
    called: list[str] = []
    monkeypatch.setattr(geometry, "enable_big_ints", lambda: called.append("enabled"))
    for mod in (intake_rust, export_site_v2, starter):
        called.clear()
        with pytest.raises(SystemExit):
            mod.main(["--help"])
        assert called == ["enabled"], mod.__name__


# ---------------------------------------------------------------------- geometry & board sizes
def test_no_width_literals() -> None:
    files = (
        RUST_V2 / "intake_rust.py",
        RUST_V2 / "export_site_v2.py",
        STARTER_PACK / "starter.py",
    )
    for path in files:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        hits = [
            (node.lineno, node.value)
            for node in ast.walk(tree)
            if isinstance(node, ast.Constant)
            and type(node.value) is int
            and node.value in WIDTH_LITERALS
        ]
        assert not hits, f"{path.name} has width literals: {hits}"


def test_board_sizes_match_binary() -> None:
    assert geometry.board_sizes() == [{"n": 2048, "work": 2347, "rounds": 4096}]
    assert export_site_v2.board_sizes() == [{"n": 2048, "work": 2347, "rounds": 4096}]


def test_af_walk_qubits() -> None:
    assert export_site_v2.af_walk_qubits("pp", 2048) == 4096
    assert export_site_v2.af_walk_qubits("ptp", 16384) == 49152
    assert geometry.af_walk_qubits("pp", 2048) == 4096
    assert geometry.af_walk_qubits("ptp", 16384) == 49152


# ---------------------------------------------------------------------- scaling & bounds
def test_geometry_bounds_inclusive_and_refusal() -> None:
    for n in (128, 16384):
        assert intake_check({"widths_n": [n]}).ok
        assert starter_check({"widths_n": [n]}).ok
    for n in (127, 16385):
        r = intake_check({"widths_n": [n]})
        assert not r.ok
        assert r.refusal is not None
        assert r.refusal["code"] == r.refusal["rule_id"] == "width_out_of_range"
        assert starter_check({"widths_n": [n]}).refusal == r.refusal


def test_widths_n_canonical() -> None:
    for bad in ([4096, 4096], [8192, 4096], [2048], ["4096"], [4096.0]):
        r = intake_check({"widths_n": bad})
        assert not r.ok and r.refusal is not None
        assert r.refusal["class"] == "rule"


def test_panels_keyed_by_board_n_delta() -> None:
    rows = [
        {"board": "pp", "n": 4096, "delta": "1e-2", "row": {"rowId": "a" * 40, "qubits": 8500, "T": 1.0e8}},
        {"board": "pp", "n": 16384, "delta": "1e-2", "row": {"rowId": "a" * 40, "qubits": 33178, "T": 1.0e9}},
    ]
    p = export_site_v2.scaling_panels(rows)
    assert sorted(p) == ["pp-16384-1e-2", "pp-4096-1e-2"]
    assert all(r["n"] == 4096 for r in p["pp-4096-1e-2"]["rows"])


def test_scaling_absent_keeps_request_bytes() -> None:
    live = _live_bin()
    pp_doc = json.loads((TEMPLATES / "pp_submission.json").read_text(encoding="utf-8"))
    pub_plain, _ = export_site_v2.export_publish_request(
        pp_doc, live, mode_profile="rust_v21", submitted_at="2026-12-25T00:00:00Z", evaluated_at="2026-12-25T00:00:00Z"
    )
    assert "scaling" not in pub_plain
    with_scaling_doc = {**copy.deepcopy(pp_doc), "widths_n": [4096, 16384]}
    pub_scaling, _ = export_site_v2.export_publish_request(
        with_scaling_doc, live, mode_profile="rust_v21", submitted_at="2026-12-25T00:00:00Z", evaluated_at="2026-12-25T00:00:00Z"
    )
    assert "scaling" in pub_scaling
    assert "pp-4096-1e-2" in pub_scaling["scaling"]
    assert "pp-16384-1e-2" in pub_scaling["scaling"]
    stripped = {k: v for k, v in pub_scaling.items() if k != "scaling"}
    assert stripped == pub_plain


def test_scaling_row_requires_geometry_instance() -> None:
    live = _live_bin()
    pp_doc = json.loads((TEMPLATES / "pp_submission.json").read_text(encoding="utf-8"))
    doc = {**copy.deepcopy(pp_doc), "widths_n": [4096]}

    def bad_scaling_runner(binary: Path, payload: dict[str, Any], catalog_path: Path | None = None, **kw: Any):
        env, res = export_site_v2.run_forshor_clean(binary, payload, catalog_path, **kw)
        if (payload.get("request") or {}).get("widths") == [4096, 4096] or (
            (payload.get("sizes") or [{}])[0].get("n") == 4096
        ):
            res = dict(res, geometry_instance=False)
        return env, res

    pub, _ = export_site_v2.export_publish_request(
        doc, live, mode_profile="rust_v21", runner=bad_scaling_runner,
        submitted_at="2026-12-25T00:00:00Z", evaluated_at="2026-12-25T00:00:00Z",
    )
    # Primary evaluation succeeds; scaling is omitted because no declared width priced cleanly.
    assert len(pub["priced"]) >= 1
    assert "scaling" not in pub


def test_declared_failure_never_refuses_primary() -> None:
    live = _live_bin()
    pp_doc = json.loads((TEMPLATES / "pp_submission.json").read_text(encoding="utf-8"))
    doc = {**copy.deepcopy(pp_doc), "widths_n": [4096, 16384]}

    def fail_16384_runner(binary: Path, payload: dict[str, Any], catalog_path: Path | None = None, **kw: Any):
        if payload.get("board") == "pp" and (payload.get("request") or {}).get("widths") == [16384, 16384]:
            raise export_site_v2.ForShorRefusal(
                "forshor refused request",
                code="unpriced_result",
                refusal_class="REJECTION",
                reason="unpriced_result",
                detail="unpriced",
                board="pp",
                delta="1e-2",
            )
        return export_site_v2.run_forshor_clean(binary, payload, catalog_path, **kw)

    pub, _ = export_site_v2.export_publish_request(
        doc, live, mode_profile="rust_v21", runner=fail_16384_runner,
        submitted_at="2026-12-25T00:00:00Z", evaluated_at="2026-12-25T00:00:00Z",
    )
    assert len(pub["priced"]) >= 1
    assert "scaling" in pub
    assert pub["scaling"]["pp-4096-1e-2"]["rows"][0]["qubits"] > 0
    r16 = pub["scaling"]["pp-16384-1e-2"]["rows"][0]
    assert r16["status"] == "refused"
    assert r16["refusal"]["code"] == "unpriced_result"


def test_carried_rekey_keeps_inflight_verifications() -> None:
    fp = verification_identity.identity(REPO_ROOT, "a" * 40)["fingerprint"]
    assert fp in verification_identity.CARRIED
    assert "1d6d51e289714897ec640b72c7009f940d48c044e2e8f719b51e99b8eda4f48a" in verification_identity.CARRIED[fp]


def test_program_identity_folds_widths_n_and_matches_binary() -> None:
    import program_identity
    live = _live_bin()
    pp_doc = json.loads((TEMPLATES / "pp_submission.json").read_text(encoding="utf-8"))
    d_base = program_identity.entry_program(pp_doc, binary=live)
    d_w1 = program_identity.entry_program({**copy.deepcopy(pp_doc), "widths_n": [4096, 16384]}, binary=live)
    d_w2 = program_identity.entry_program({**copy.deepcopy(pp_doc), "widths_n": [128, 4096, 16384]}, binary=live)
    assert d_base != d_w1
    assert d_w1 != d_w2


def test_mb_linear_a_and_b_accepted_by_intake_and_starter() -> None:
    pp_doc = json.loads((TEMPLATES / "pp_submission.json").read_text(encoding="utf-8"))
    for backend in ("mb_linear_a", "mb_linear_b"):
        doc = {
            "schema": "forshor-rust.submission/v1",
            "board": "full",
            "phaseProductEntry": "a" * 40,
            "request": copy.deepcopy(pp_doc["request"]),
            "submitted": {
                "submitted_readout": "semiclassical",
                "submitted_full_run": {
                    "schema": "forshor.full-run-selection/v1",
                    "design": {
                        "schema": "forshor.design-local/v1",
                        "qft": {
                            "data": {
                                "backend": backend,
                                "target": "approximate",
                                "max_error": "25e-5",
                            }
                        },
                    },
                },
            },
        }
        assert intake_check(doc).ok, f"{backend}: {intake_check(doc).refusal}"
        assert starter_check(doc).ok, f"{backend}: {starter_check(doc).refusal}"
