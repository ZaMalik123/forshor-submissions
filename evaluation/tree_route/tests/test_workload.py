"""The advisory workload estimate of the `full-qubits` proof (`tree_route.workload`): exact against an independent unmemoised walk, recorded
and logged by every run, named by a later limit stop, and never a verdict unless `REFUSE_ROWS` is switched on.

Fails if the estimate drifts from what the kernel evaluates (the walk below is Lean's `peakNeedF` without a memo), if it changes a verdict,
or if the participant is not told why a limit stop happened.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

EVALUATION = Path(__file__).resolve().parents[2]
REPO = EVALUATION.parent
for path in (EVALUATION, REPO):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from tree_route import starter, verify, workload  # noqa: E402
from tree_route.tests.test_tree_route import FakeLake, document, fake_pricer, fixture  # noqa: E402

pytestmark = pytest.mark.engine
ALL = ["kernel", "document", "audit", "qubits", "widths", "full-qubits"]
#: (rows, visits) of the recorded trees, as counted by the lens' independent emulation of the Lean walk (`emu.py`) and by this module.
RECORDED = {"anneal_free_min_qt": (1_390_030, 87_075), "narrow_live_min_t": (1_213_010, 84_403)}
#: The same trees counted once per DISTINCT call (the root-table text of item I-01; 33,367 visits is the audit's count for the anneal fixture's 64 roots).
RECORDED_ROOTS = {"anneal_free_min_qt": (511_094, 33_367), "ssenge_243": (160_923, 5_990)}


def reference_walk(raw, distinct=False):
    """An independent, plain-recursive, unmemoised walk of `peakNeedF` over the calls `fullPeakF` makes (15 lines, no shared code with the module)."""
    from export_v2 import tree_overlay
    run = tree_overlay.run_of(raw)
    cost = [(len(t.ops) + 1) * t.k for t in run.tables]
    ids = {id(t): i for i, t in enumerate(run.tables)}
    seen, calls, real = [0, 0], [], run.pp
    run.pp = lambda a, b: (calls.append((a, b)), real(a, b))[1]
    w = dict(run.fa.core(tree_overlay.N).widths)
    run.phase_peaks(w["yW"], w["workW"], w["scratchW"])
    phase, calls[:] = list(calls), []
    todo = []
    for xw in tree_overlay.EXPONENT_WIDTHS:
        run.qft_peak(xw)
        todo += phase + calls
        calls.clear()

    def visit(node, wx, wz):
        seen[0] += 1
        if node == "leaf":
            return
        if node == "bands":
            step = run.LP.step(wx, wx)
            while step is not None:
                seen[0] += 1
                seen[1] += cost[ids[id(step[0])]]
                step = run.LP.step(step[1], step[1])
            return
        if node[1] < len(cost):
            seen[1] += cost[node[1]]
        step = run._step(node, wx, wz)
        if step is not None:
            table, child, children = step
            for sub, width in zip(children, run._widths(table, wx, wz, child, len(children))):
                visit(sub, width, width)

    for a, b in (sorted(set(todo)) if distinct else todo):
        visit(run.at(a, b), a, b)
    return seen[1], seen[0]


def test_the_estimate_matches_the_recorded_trees():
    for name, (rows, visits) in RECORDED.items():
        got = workload.estimate(fixture(name)["raw"], text="nomemo")
        assert (got["rows"], got["visits"]) == (rows, visits), name
        assert got["model"] == workload.MODELS["nomemo"] and not got["capped"]
        assert sum(got["byBand"].values()) == got["rows"] and got["ratio"] == round(rows / workload.REFERENCE["rows"]["nomemo"], 2)


def test_the_estimate_of_submission_243_is_the_reference_work():
    raw = fixture("ssenge_243")["raw"]
    for text in ("nomemo", "roots"):
        got = workload.estimate(raw, text=text)
        assert (got["rows"], got["visits"]) == (workload.REFERENCE["rows"][text], workload.REFERENCE["visits"][text]), text
        assert got["ratio"] == 1.0


def test_the_root_table_text_counts_each_distinct_call_once():
    for name, (rows, visits) in RECORDED_ROOTS.items():
        raw = fixture(name)["raw"]
        got = workload.estimate(raw, text="roots")
        assert (got["rows"], got["visits"]) == (rows, visits), name
        assert got["model"] == workload.MODELS["roots"] and got["ppCalls"] == 64
        assert (got["rows"], got["visits"]) == reference_walk(raw, distinct=True), name


def test_the_default_follows_the_text_lean_modules_generates():
    from tree_route import lean_modules
    expected = "roots" if hasattr(lean_modules, "check_roots") else "nomemo"
    assert workload.kernel_text() == expected
    assert workload.estimate(fixture("ref_mixed")["raw"])["model"] == workload.MODELS[expected]


def test_estimate_equals_an_independent_unmemoised_walk():
    for name in ("ref_mixed", "narrow_live_min_t"):
        raw = fixture(name)["raw"]
        got = workload.estimate(raw, text="nomemo")
        assert (got["rows"], got["visits"]) == reference_walk(raw), name
    raw = starter.EXAMPLES["mixed"]()                          # a small hand tree with siblings of different arity
    got = workload.estimate(raw, text="nomemo")
    assert (got["rows"], got["visits"]) == reference_walk(raw)


def test_the_count_stops_at_its_cap_and_says_so():
    got = workload.estimate(fixture("anneal_free_min_qt")["raw"], cap_visits=1000)
    assert got["capped"] and 1000 <= got["visits"] < 2000 and "at least" in workload.sentence(got)


def run(tmp_path, raw=None, **kw):
    doc = document(raw or fixture("ref_mixed")["raw"])
    fake = FakeLake(tmp_path / "tree", doc, **{k: kw.pop(k) for k in ("timeout_at", "qubits_ok") if k in kw})
    result = verify.verify(starter.template(starter.EXAMPLES["mixed"]()).encode(), forshor_tree=None, workdir=tmp_path / "w", lake=fake,
                           pricer=fake_pricer, full_extras=lambda r: {4095: 416, 4096: 416}, **kw)
    return result, fake


def mixed_rows() -> int:
    """The estimate of `run`'s tree under the text this checkout generates (the number depends on the text: see `workload.MODELS`)."""
    return workload.estimate(fixture("ref_mixed")["raw"])["rows"]


def test_the_estimate_is_advisory(tmp_path, monkeypatch, capsys):
    """Even an absurd estimate changes nothing: the run succeeds, the record and the log carry the numbers, the detail is untouched."""
    real = workload.estimate
    monkeypatch.setattr(workload, "estimate", lambda raw, **k: {**real(raw), "rows": 10 ** 9, "ratio": 2310.0})
    result, fake = run(tmp_path)
    assert result["status"] == "success" and fake.calls == ALL and result["detail"] == "kernel-checked tree submission"
    assert result["workload"]["rows"] == 10 ** 9 and result["workload"]["model"] in workload.MODELS.values()
    assert "1,000,000,000 table-row evaluations" in capsys.readouterr().err


def test_an_estimator_fault_never_changes_the_verdict(tmp_path, monkeypatch, capsys):
    def broken(raw, **kw):
        raise RuntimeError("engine moved")
    monkeypatch.setattr(workload, "estimate", broken)
    result, fake = run(tmp_path)
    assert result["status"] == "success" and "workload" not in result
    assert "workload estimate unavailable: RuntimeError: engine moved" in capsys.readouterr().err
    stopped, _ = run(tmp_path / "b", timeout_at="full-qubits")
    assert (stopped["status"], stopped["phase"]) == ("unverified", "full-qubits") and "Estimated work" not in stopped["detail"]


def test_a_hopeless_tree_is_stopped_before_the_qubits_stage_when_the_switch_is_on(tmp_path, monkeypatch):
    rows = mixed_rows()
    monkeypatch.setattr(workload, "REFUSE_ROWS", 100)
    result, fake = run(tmp_path)
    assert fake.calls == ["kernel", "document", "audit"]
    assert (result["status"], result["phase"], result["check"]) == ("unverified", "preflight", "timeout")
    assert f"{rows:,} table-row evaluations" in result["detail"] and "band 0 (k=3)" in result["detail"]
    monkeypatch.setattr(workload, "REFUSE_ROWS", rows + 1)                 # one above the estimate: not refused
    assert run(tmp_path / "b")[0]["status"] == "success"
    monkeypatch.setattr(workload, "REFUSE_ROWS", rows)                     # exactly the estimate: refused (`>=`)
    assert run(tmp_path / "c")[0]["phase"] == "preflight"


def test_the_refusal_switch_ships_off():
    import importlib
    assert importlib.reload(workload).REFUSE_ROWS is None


def test_a_stop_after_the_estimate_names_the_estimate(tmp_path):
    rows = mixed_rows()
    for stage in ("qubits", "widths"):         # R2: the estimate is about the full-qubits proof; a limit at another stage does not name it
        result, _ = run(tmp_path / stage, timeout_at=stage)
        assert (result["status"], result["phase"]) == ("unverified", stage)
        assert "time limit reached" in result["detail"] and "Estimated work" not in result["detail"]
    result, _ = run(tmp_path / "full-qubits", timeout_at="full-qubits")
    assert (result["status"], result["phase"]) == ("unverified", "full-qubits")
    detail = result["detail"]
    assert "time limit reached" in detail and f"Estimated work of the full-qubits proof: {rows:,} table-row evaluations" in detail
    assert detail.index("Estimated work") < detail.index("Lean seconds by stage"), "the estimate precedes the stage seconds"
    early, _ = run(tmp_path / "early", timeout_at="audit")
    assert "Estimated work" not in early["detail"], "a stop before the estimate cannot name it"
    other = run(tmp_path / "other", qubits_ok=False)[0]
    assert other["phase"] == "qubits" and "Estimated work" not in other["detail"], "only limit stops carry it"


def test_estimator_runtime_is_small():
    import time
    start = time.monotonic()
    workload.estimate(fixture("anneal_free_min_qt")["raw"])
    assert time.monotonic() - start < 5
