"""Which ForShor executable the tree route builds and runs: `forshor_tree_policy_submission_core` (no HRS hybrid in its import closure) or the
original. `scripts/tree_copy.py:core_exe_for` decides; `verify.Lake` carries the answer. Lean is stubbed.

Each test names the production change that would fail it."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

EVALUATION = Path(__file__).resolve().parents[2]
REPO = EVALUATION.parent
for path in (EVALUATION, REPO):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from tree_route import starter, verify  # noqa: E402

TWIN = "lean_exe forshor_tree_policy_submission where\n  root := `A\n\nlean_exe forshor_tree_policy_submission_core where\n  root := `B\n"
OLD = "lean_exe forshor_tree_policy_submission where\n  root := `A\n"


def as_guard(fn):
    """`Lake._run` runs its command under `tree_route.guard.run` (I-09) and reads its record; this stands a `subprocess.run`-style stub in for it."""
    def run(args, **kw):
        done = fn(args, **kw)
        return {"returncode": done.returncode, "outcome": None, "reason": None, "signal": None, "stdout": done.stdout,
                "stderr": done.stderr, "seconds": 0.0}
    return run


def test_the_lake_wrapper_builds_and_runs_what_it_was_told(monkeypatch, tmp_path):
    # fails if `Lake.build`/`Lake.exe` go back to the module constants
    seen = []
    monkeypatch.setattr(verify.guard, "run", as_guard(lambda args, **kw: seen.append(list(args)) or subprocess.CompletedProcess(args, 0, "", "")))
    for core, build, exe in ((False, ["TreePolicySubmission", "forshor_tree_policy_submission"], "forshor_tree_policy_submission"),
                             (True, ["TreePolicySubmission", "forshor_tree_policy_submission_core"], "forshor_tree_policy_submission_core")):
        seen.clear()
        lake = verify.Lake(tmp_path, 60.0, core=core)
        lake.build(tmp_path / "k.json")
        lake.exe(["2048"], tmp_path / "d.json")
        assert seen == [["lake", "build", *build], ["lake", "exe", exe, "2048"]]


def test_the_default_lake_is_the_original(tmp_path):
    # CONTROL: `Lake(tree, timeout)` as every existing caller writes it
    lake = verify.Lake(tmp_path, 60.0)
    assert (lake.targets, lake.exe_name) == (verify.TARGETS, verify.EXE)


def verified_with(monkeypatch, tmp_path, lakefile, source_suffix=""):
    """Run `verify` with a stubbed `Lake` that stops at the kernel stage; return the `core` flag it was constructed with."""
    forshor = tmp_path / "forshor"
    forshor.mkdir()
    if lakefile is not None:
        (forshor / "lakefile.lean").write_text(lakefile)
    got = {}

    class Recorder:
        def __init__(self, tree, timeout, core=False):
            got["core"] = core
            self.tree = tree

        def build(self, log):
            return {"returncode": 1, "stdout": "", "stderr": "error: stop here", "seconds": 0.1}

    monkeypatch.setattr(verify, "Lake", Recorder)
    monkeypatch.setattr(verify, "_prepare", lambda forshor_tree, workdir, source: tmp_path / "prepared")
    source = (starter.template(starter.EXAMPLES["mixed"]()) + source_suffix).encode("utf-8")
    record = verify.verify(source, forshor_tree=forshor, workdir=tmp_path / "work")
    assert record["phase"] in {"kernel", "axioms"}, record
    return got["core"]


def test_a_tree_without_the_hybrid_takes_the_twin_when_the_checkout_has_it(monkeypatch, tmp_path):
    # fails if `verify` stops passing `core=` (the twin would never run)
    assert verified_with(monkeypatch, tmp_path, TWIN) is True


def test_a_tree_that_only_comments_on_the_hybrid_takes_the_twin(monkeypatch, tmp_path):
    # fails if the raw text is searched instead of the comment-stripped code
    assert verified_with(monkeypatch, tmp_path, TWIN, "\n-- .hrsPPHybrid is not selected here\n") is True


def test_a_tree_that_declares_the_hybrid_takes_the_original(tmp_path):
    # fails if the hybrid test is removed from the routing (a hybrid tree would be refused by the twin)
    sys.path.insert(0, str(REPO / "scripts"))
    import tree_copy
    (tmp_path / "lakefile.lean").write_text(TWIN)
    source = starter.template(starter.EXAMPLES["mixed"]()).replace(
        "end TreePolicySubmission", "def submittedComparator : Shor.ComparatorChoice := .hrsPPHybrid\nend TreePolicySubmission")
    assert ".hrsPPHybrid" in source
    assert tree_copy.core_exe_for(tmp_path, source, "forshor_tree_policy_submission") == "forshor_tree_policy_submission"


def test_a_misrouted_tree_is_rebuilt_and_run_with_the_original(monkeypatch, tmp_path):
    # SAFETY NET: the core executable's refusal of a hybrid tree (exit 2 with the marker) leads to the original, not to a verdict
    seen = []

    def run(args, **kw):
        seen.append(list(args))
        if args[:3] == ["lake", "exe", "forshor_tree_policy_submission_core"]:
            return subprocess.CompletedProcess(args, 2, "", "x: this tree declares submittedComparator := .hrsPPHybrid, which needs the HRS hybrid; use y")
        return subprocess.CompletedProcess(args, 0, "{}", "")

    monkeypatch.setattr(verify.guard, "run", as_guard(run))
    lake = verify.Lake(tmp_path, 60.0, core=True)
    record = lake.exe(["2048"], tmp_path / "d.json")
    assert record["returncode"] == 0 and record["stdout"] == "{}"
    assert seen == [["lake", "exe", "forshor_tree_policy_submission_core", "2048"], ["lake", "build", "forshor_tree_policy_submission"],
                    ["lake", "exe", "forshor_tree_policy_submission", "2048"]]


def test_other_core_failures_pass_through(monkeypatch, tmp_path):
    # CONTROL: no marker, no retry
    seen = []
    monkeypatch.setattr(verify.guard, "run", as_guard(lambda args, **kw: seen.append(list(args)) or subprocess.CompletedProcess(args, 2, "", "not a width: x")))
    record = verify.Lake(tmp_path, 60.0, core=True).exe(["x"], tmp_path / "d.json")
    assert record["returncode"] == 2 and len(seen) == 1


@pytest.mark.parametrize("lakefile", [OLD, None], ids=["pin-without-twin", "no-lakefile"])
def test_a_checkout_without_the_twin_takes_the_original(monkeypatch, tmp_path, lakefile):
    # CONTROL for version skew
    assert verified_with(monkeypatch, tmp_path, lakefile) is False
