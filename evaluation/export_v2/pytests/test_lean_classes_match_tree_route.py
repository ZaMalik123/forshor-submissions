"""The band/PTP route and the tree route word the same Lean fault the same way.

Both classifiers read the same Lean outputs here: `memcap.lean_stop` / `memcap.limit_rejection` (the band and PTP checkers and the intake)
and `tree_route.classify.judge` (the tree route). Each output must land in the same class (verdict, limit, tool, deterministic), and a limit
in the same kind (memory, timeout). A change to one wording table that is not made in the other fails here.
"""
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[2]))
sys.path.insert(0, str(HERE.parents[3] / "scripts"))
classify = pytest.importorskip("tree_route.classify")
import memcap  # noqa: E402

HEADER = "error: ./ForShor/ShorVerification/Submission/TreePolicyTemplate.lean:3:1: "
FILES = ("TreePolicyTemplate.lean", "TreePolicyCheck.lean", "TreePolicyMain.lean")


def tree_record(returncode, stdout="", stderr="", outcome=None, reason=None):
    return {"returncode": returncode, "outcome": outcome, "reason": reason, "signal": None, "stdout": stdout, "stderr": stderr}


def tree_class(record):
    judged = classify.judge(record, source="build", files=FILES)
    if judged is None:
        return None
    return (judged.fault, judged.kind) if judged.fault == classify.LIMIT else (judged.fault, None)


def band_class(record):
    guard_stop = None
    if record["outcome"] in ("memory", "timeout"):             # the guard's own record, as memcap writes it
        guard_stop = memcap.limit_rejection({"outcome": f"killed: {record['outcome']} cap"})
        return ("limit", guard_stop[0])
    process = subprocess.CompletedProcess([], record["returncode"], record["stdout"], record["stderr"])
    stop = memcap.lean_stop(process, "the build")
    if stop is None:
        return ("verdict", None) if record["returncode"] else None
    if stop.kind in ("memory", "timeout"):
        return ("limit", stop.kind)
    return (stop.kind, None)


CASES = {
    "memory message": tree_record(1, HEADER + "excessive memory consumption detected\n"),
    "kernel memory message": tree_record(1, HEADER + "(kernel) excessive memory consumption detected\n"),
    "recursion depth": tree_record(1, HEADER + "maximum recursion depth has been reached\nuse `set_option maxRecDepth <num>`\n"),
    "kernel deep recursion": tree_record(1, HEADER + "(kernel) deep recursion detected\n"),
    "heartbeats": tree_record(1, HEADER + "(deterministic) timeout at `whnf`, maximum number of heartbeats (200000) has been reached\n"),
    "kernel deterministic timeout": tree_record(1, HEADER + "(kernel) deterministic timeout\n"),
    "kernel interrupted": tree_record(1, HEADER + "(kernel) interrupted\n"),
    "stack overflow ends the command": tree_record(134, "", "Stack overflow detected. Aborting.\n"),
    "stack overflow, signal status": tree_record(-6, "", "Stack overflow detected. Aborting.\n"),
    "SIGKILL by exit status 137": tree_record(137),
    "SIGKILL by exit status -9": tree_record(-9),
    "Lake's line for a killed lean": tree_record(1, "error: Lean exited with code 137\n"),
    "SIGKILL line beside a real error": tree_record(1, HEADER + "type mismatch\nerror: Lean exited with code 137\n"),
    "type error in the submission": tree_record(1, HEADER + "type mismatch\n  x\nhas type Nat\n"),
    "unsolved goals": tree_record(1, HEADER + "unsolved goals\n"),
    "wording only after a type error's first line": tree_record(1, HEADER + "unsolved goals\nmaximum recursion depth has been reached\n"),
    "wording outside any error": tree_record(1, "maximum recursion depth has been reached\n" + HEADER + "type mismatch\n"),
    "empty failure": tree_record(1),
    "crash by signal, no output": tree_record(-11),
    "no space left on device": tree_record(1, "", "error: could not write: No space left on device\n"),
    "environment fault as an error": tree_record(1, HEADER + "failed to read file 'x.olean'\n"),
    "guard memory kill": tree_record(None, outcome="memory", reason="killed: memory 9 GB > cap 8 GB"),
    "guard time kill": tree_record(None, outcome="timeout", reason="killed: timeout 5 s"),
    "clean pass": tree_record(0),
}


@pytest.mark.parametrize("name", sorted(CASES))
def test_the_same_lean_output_gets_the_same_class_on_both_routes(name):
    record = CASES[name]
    assert band_class(record) == tree_class(record), name


def test_the_table_covers_every_class_and_both_limit_kinds():
    seen = {tree_class(record) for record in CASES.values()}
    assert {("limit", "memory"), ("limit", "timeout"), ("deterministic", None), ("tool", None), ("verdict", None), None} <= seen
