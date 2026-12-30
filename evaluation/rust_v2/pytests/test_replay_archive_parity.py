"""Whole-corpus parity harness, offline mini corpus: six archived rows (pp, ptp, full, two compose, a second pp),
priced by the baseline release, re-run through a candidate binary, every request also decoded to a design tree."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

HERE = Path(__file__).resolve().parent
RUST_V2 = HERE.parent
sys.path.insert(0, str(RUST_V2))
sys.dont_write_bytecode = True

import replay_archive_parity as rap  # noqa: E402

DATA = HERE / "data"
V110_COMMIT = "06ad2505ef6548b28f93bb5b73269537869194de"


def _bin(var: str) -> str:
    raw = os.environ.get(var, "").strip()
    if not raw or not Path(raw).is_file():
        if os.environ.get("CI"):
            pytest.fail(f"{var} must name a forshor binary in CI")
        pytest.skip(f"{var} not set")
    return raw


def run_battery(corpus: Path, *, new: str, release: dict, assert_decode: bool, out: Path) -> dict:
    rows = [e["id"] for e in json.loads((corpus / "submissions.json").read_text())["submissions"]]
    cmd = [sys.executable, "-B", str(RUST_V2 / "parity_battery.py"),
           "--subs", str(RUST_V2.parent.parent), "--archive", str(corpus),
           "--submissions", str(corpus / "submissions.json"), "--catalog", str(corpus / "catalog.json"),
           "--prev", V110_COMMIT, "--new", new, "--new-commit", "candidate", "--out", str(out),
           "--only-rows", ",".join(rows), "--jobs", "4"]
    for commit, binary in release.items():
        cmd += ["--release", f"{commit}={binary}"]
    if assert_decode:
        cmd.append("--assert-decode")
    proc = subprocess.run(cmd, check=False, capture_output=True, text=True)
    if not out.is_file():
        pytest.fail(f"battery wrote no report (rc {proc.returncode}):\n{proc.stderr[-4000:]}")
    return json.loads(out.read_text())


def test_replay_archive_parity_mini(tmp_path):
    rep = run_battery(DATA / "parity_mini", new=_bin("FORSHOR_RUST_TEST_BIN"),
                      release={V110_COMMIT: _bin("FORSHOR_RUST_V110_BIN")}, assert_decode=True, out=tmp_path / "r.json")
    assert rep["schema"] == "forshor-rust.compatible-release-parity/v3"
    assert rep["reprice"] == {} and rep["undecodable"] == []
    assert len(rep["rows"]) == 6
    # Coverage states how each request was answered by the design pricer; every request is counted once.
    cov = rep["foldCoverage"]
    assert cov and all(isinstance(n, int) and n > 0 for n in cov.values())


def _snapshot(q=10, t=100.0, **extra):
    row = {"rowId": "r", "qubits": q, "T": t, "name": "n", "origin": "o", "pullRequestUrl": "u", "submissionId": "s",
           "overflow": "grow", "tKind": "exact", **extra}
    return {"rows": {"pp/1e-2": [row]}}


def test_exact_mode_has_zero_tolerance():
    base, other = _snapshot(t=1e30), _snapshot(t=1e30 * (1 + 1e-13))
    assert rap.compare_snapshots(base, other)["ok"]                       # within the default relative tolerance
    exact = rap.compare_snapshots(base, other, exact=True)
    assert not exact["ok"] and exact["relTol"] == 0.0
    assert exact["findings"][0]["kind"] == "t_mismatch"


def test_exact_mode_compares_error_strings_byte_for_byte():
    base, other = _snapshot(error="1/3"), _snapshot(error="2/6")
    assert rap.compare_snapshots(base, other)["ok"] is True
    assert rap.compare_snapshots(base, other, exact=True)["findings"][0]["kind"] == "string_mismatch"
