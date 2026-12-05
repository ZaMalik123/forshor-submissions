"""How the band and PhaseTripleProduct route turns a stopped Lean command, a checker record and an exception into the four fault classes
(verdict, limit, tool, deterministic), and how every wall-clock limit on Lean work is cut from one deadline.

Every Lean command is a scripted `guard.run`; no Lean runs. Every test names the production change that would make it fail.
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

EVAL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(EVAL))
sys.path.insert(0, str(EVAL.parent / "scripts"))

try:
    import intake_v2
except Exception as error:                                       # the engine's dependencies are not installed here
    pytest.skip(f"intake_v2 is not importable: {error}", allow_module_level=True)
import memcap  # noqa: E402

POSITIONED = "error: ForShor/ShorVerification/Submission/PolicyTemplate.lean:41:2: "
OK = {"returncode": 0, "outcome": None, "reason": None, "signal": None, "stdout": "", "stderr": ""}


def record(returncode, stdout="", stderr="", outcome=None):
    return {"returncode": returncode, "outcome": outcome, "reason": None, "signal": None, "stdout": stdout, "stderr": stderr}


class Guard:
    """A scripted `guard.run`: the lexical gate, `lake build` and `lake exe` answer from `answers`; every call's timeout is kept."""

    def __init__(self, build=OK, exe=OK, gate=OK, build_log=""):
        self.answers = {"gate": gate, "build": build, "exe": exe}
        self.build_log, self.calls = build_log, []

    def __call__(self, args, *, cwd=None, timeout=None, pass_fds=(), stdout_path=None, merge_stderr=False, **kw):
        kind = "gate" if args[0] == "bash" else args[1]
        self.calls.append((kind, timeout))
        answer = self.answers[kind]
        if kind == "build" and stdout_path is not None:
            Path(stdout_path).write_text(self.build_log)
        return answer(args) if callable(answer) else answer


@pytest.fixture
def tree(tmp_path):
    root = tmp_path / "forshor"
    (root / "ForShor" / "ShorVerification" / "Submission").mkdir(parents=True)
    (root / "scripts").mkdir()
    (root / "scripts" / "check_template_lexical.sh").write_text("#!/usr/bin/env bash\nexit 0\n")
    work = tmp_path / "work"
    work.mkdir()
    return root, work


def build(monkeypatch, tree, guard, deadline=None, timeout=7200, source="namespace PolicySubmission\n"):
    monkeypatch.setattr(intake_v2.guard, "run", guard)
    root, work = tree
    return intake_v2.forshor_build(root, source, work, timeout, deadline=deadline)


# --- a failed command: verdict, limit or tool -------------------------------------------------------------------------

def test_a_lean_error_in_the_submitted_file_is_a_refusal(monkeypatch, tree):
    # Production change that would fail this: treating every failed build as a tool failure.
    guard = Guard(build=record(1), build_log=POSITIONED + "type mismatch\nerror: build failed\n")
    with pytest.raises(intake_v2.Refused) as stop:
        build(monkeypatch, tree, guard)
    assert stop.value.stage == "forshor" and "type mismatch" in stop.value.reason


@pytest.mark.parametrize("log", ["error: build failed\n", "", "Segmentation fault\n", "error: could not write: No space left on device\n"],
                         ids=["bare-build-failed", "empty", "crash", "disk-full"])
def test_a_failed_build_with_no_lean_error_is_a_tool_failure_never_a_refusal(monkeypatch, tree, log):
    # Production change that would fail this: `Refused("forshor", BUILD_FAILED ...)` on any nonzero exit status.
    guard = Guard(build=record(1), build_log=log)
    with pytest.raises(intake_v2.Incomplete) as stop:
        build(monkeypatch, tree, guard)
    assert stop.value.stage == "tool" and not stop.value.deterministic and "not a verdict" in str(stop.value)


@pytest.mark.parametrize("wording,stage,deterministic", [
    ("excessive memory consumption detected", "memory", False), ("(kernel) excessive memory consumption detected", "memory", False),
    ("maximum recursion depth has been reached", "unverified", True), ("(kernel) deep recursion detected", "unverified", True),
    ("(kernel) deterministic timeout", "unverified", True), ("(deterministic) timeout at `whnf`, maximum number of heartbeats (200000)", "unverified", True),
    ("(kernel) interrupted", "tool", False),
])
def test_lean_reaching_its_own_limit_is_worded_as_on_the_tree_route(monkeypatch, tree, wording, stage, deterministic):
    # Memory is a limit; recursion depth and heartbeats repeat on the same input, so the stop says so and is not retried unchanged.
    guard = Guard(build=record(1), build_log=POSITIONED + wording + "\n")
    with pytest.raises(intake_v2.Incomplete) as stop:
        build(monkeypatch, tree, guard)
    assert stop.value.stage == stage and stop.value.deterministic is deterministic
    assert str(stop.value).startswith(intake_v2.DETERMINISTIC_NOTE) == deterministic


@pytest.mark.parametrize("spoof", [
    "type mismatch: maximum recursion depth has been reached",
    'the string "(kernel) deterministic timeout" is not a Nat\nkilled: timeout 5 s\nkilled: memory 9.00 GB > cap 8 GB',
    "unsolved goals\nerror: Lean exited with code 137\nexcessive memory consumption detected",
])
def test_text_the_submission_can_print_never_turns_a_refusal_into_a_stop(monkeypatch, tree, spoof):
    # Production change that would fail this: deciding a limit by searching the build log for a phrase.
    guard = Guard(build=record(1), build_log=POSITIONED + spoof + "\n")
    with pytest.raises(intake_v2.Refused) as stop:
        build(monkeypatch, tree, guard)
    assert stop.value.stage == "forshor"


@pytest.mark.parametrize("code", [-9, 137])
def test_a_build_ended_by_sigkill_is_a_memory_stop(monkeypatch, tree, code):
    with pytest.raises(intake_v2.Incomplete) as stop:
        build(monkeypatch, tree, Guard(build=record(code)))
    assert stop.value.stage == "memory"


def test_a_refusal_printed_by_the_executable_is_a_refusal_but_a_crash_is_not(monkeypatch, tree):
    # Production change that would fail this: reading a nonzero `lake exe` status as a refusal whatever it is.
    with pytest.raises(intake_v2.Refused) as stop:
        build(monkeypatch, tree, Guard(exe=record(1, stderr="the bands are not strictly decreasing")))
    assert stop.value.stage == "forshor" and "not strictly decreasing" in stop.value.reason
    for code in (-11, -6, 134, 139):
        with pytest.raises(intake_v2.Incomplete) as crash:
            build(monkeypatch, tree, Guard(exe=record(code, stderr="")))
        assert crash.value.stage == "tool", code
    with pytest.raises(intake_v2.Incomplete) as killed:
        build(monkeypatch, tree, Guard(exe=record(137)))
    assert killed.value.stage == "memory"


def test_the_lexical_gate_that_crashes_or_times_out_is_not_a_refusal(monkeypatch, tree):
    with pytest.raises(intake_v2.Incomplete) as stop:
        build(monkeypatch, tree, Guard(gate=record(None, outcome="timeout")))
    assert stop.value.stage == "timeout" and "lexical gate" in str(stop.value)
    with pytest.raises(intake_v2.Incomplete) as crash:
        build(monkeypatch, tree, Guard(gate=record(-11)))
    assert crash.value.stage == "tool"
    with pytest.raises(intake_v2.Refused) as refused:
        build(monkeypatch, tree, Guard(gate=record(1, stdout="reaches compiled code\n")))
    assert refused.value.stage == "lexical"


# --- one deadline -----------------------------------------------------------------------------------------------------

def deadline_with(left):
    now = [0.0]
    return memcap.Deadline(left, clock=lambda: now[0]), now


def test_every_lean_command_of_the_build_is_cut_from_the_deadline(monkeypatch, tree):
    # Production change that would fail this: giving `lake build` and `lake exe` their own 7200 s limits again.
    deadline, _ = deadline_with(500.0)
    guard = Guard(exe=record(0, stdout=json.dumps({"bands": []})))
    build(monkeypatch, tree, guard, deadline=deadline, timeout=7200)
    assert [kind for kind, _ in guard.calls] == ["gate", "build", "exe"]
    assert all(timeout <= 500 for _, timeout in guard.calls), guard.calls
    assert dict(guard.calls)["build"] == 500 and dict(guard.calls)["gate"] <= intake_v2.SOURCE_GATE_SECONDS


def test_a_command_is_also_cut_to_its_own_limit(monkeypatch, tree):
    deadline, _ = deadline_with(5000.0)
    guard = Guard(exe=record(0, stdout="{}"))
    build(monkeypatch, tree, guard, deadline=deadline, timeout=2400)
    assert dict(guard.calls)["build"] == 2400 and dict(guard.calls)["exe"] == 2400


def test_a_stage_that_would_start_with_too_little_left_is_a_time_stop_naming_the_stage(monkeypatch, tree):
    deadline, now = deadline_with(1000.0)
    guard = Guard(exe=record(0, stdout="{}"))

    def slow_build(args):
        now[0] = 970.0                                             # the build ate nearly everything: 30 s left for the extraction
        return OK
    guard.answers["build"] = slow_build
    with pytest.raises(intake_v2.Incomplete) as stop:
        build(monkeypatch, tree, guard, deadline=deadline)
    assert stop.value.stage == "timeout" and "ForShor's circuit extraction and checks" in str(stop.value) and "30 s" in str(stop.value)
    assert [kind for kind, _ in guard.calls] == ["gate", "build"], "the extraction was not started"


def test_a_build_that_reaches_the_end_of_the_budget_says_so(monkeypatch, tree):
    deadline, _ = deadline_with(300.0)
    with pytest.raises(intake_v2.Incomplete) as stop:
        build(monkeypatch, tree, Guard(build=record(None, outcome="timeout")), deadline=deadline)
    assert stop.value.stage == "timeout" and "job's time budget" in str(stop.value) and "ForShor's Lean build" in str(stop.value)


def test_the_mirror_and_its_stages_are_cut_from_the_deadline(tmp_path):
    seen = {}

    def fake(policy_json, board, tree_, out_dir, **kw):
        seen.update(kw)
        return {"record": {}}
    deadline, _ = deadline_with(900.0)
    intake_v2._run_mirror_or_incomplete(fake, {}, "pp", tmp_path, tmp_path, deadline, timeout=7200, python="p", stage_timeout=2400, fast=True)
    assert seen["timeout"] == 900 and seen["stage_timeout"] == 900 and seen["fast"] is True
    assert seen["deadline_epoch"] is not None, "the harness is handed the deadline too"
    unlimited = {}
    intake_v2._run_mirror_or_incomplete(lambda *a, **kw: unlimited.update(kw), {}, "pp", tmp_path, tmp_path, None, timeout=600, python="p", stage_timeout=None, fast=True)
    assert unlimited["timeout"] == 600 and unlimited["stage_timeout"] is None and "deadline_epoch" not in unlimited, "no deadline, no change"


def test_the_mirror_is_not_started_with_too_little_left(tmp_path):
    deadline, _ = deadline_with(40.0)
    with pytest.raises(intake_v2.Incomplete) as stop:
        intake_v2._run_mirror_or_incomplete(lambda *a, **kw: pytest.fail("started"), {}, "pp", tmp_path, tmp_path, deadline, timeout=600, python="p", stage_timeout=None, fast=True)
    assert stop.value.stage == "timeout" and "the Lean mirror" in str(stop.value) and "40 s" in str(stop.value)


def test_the_mirrors_outer_limit_is_a_time_stop(tmp_path):
    def slow(*a, **kw):
        raise subprocess.TimeoutExpired("harness", 600)
    with pytest.raises(intake_v2.Incomplete) as stop:
        intake_v2._run_mirror_or_incomplete(slow, {}, "pp", tmp_path, tmp_path, None, timeout=600, python="p", stage_timeout=None, fast=True)
    assert stop.value.stage == "timeout" and "the Lean mirror" in str(stop.value)


def test_a_run_started_with_a_job_clock_gets_the_deadline_from_the_environment(monkeypatch):
    import time
    monkeypatch.setenv("JOB_STARTED_AT", str(time.time() - 1000))
    monkeypatch.delenv("POLICY_JOB_DEADLINE", raising=False)
    deadline = memcap.Deadline.from_env(stage_timeout=2400)
    assert deadline.remaining() == pytest.approx(5400 - 420 - 1000, abs=2)
    monkeypatch.delenv("JOB_STARTED_AT")
    assert memcap.Deadline.from_env(stage_timeout=2400).remaining() == pytest.approx(2400, abs=2)


# --- the checker's record ---------------------------------------------------------------------------------------------

def envelope(**record_fields):
    return {"record": record_fields}


@pytest.mark.parametrize("stage", ["memory", "timeout"])
def test_a_limit_the_checker_recorded_is_an_incomplete_stop(stage):
    stop = intake_v2.mirror_stop(envelope(verdict="rejected", rejection={"stage": stage, "reason": f"killed: {stage} 9 s", "detail": ""}), "x")
    assert isinstance(stop, intake_v2.Incomplete) and stop.stage == stage and not stop.deterministic


def test_a_verdict_the_checker_recorded_is_a_refusal():
    stop = intake_v2.mirror_stop(envelope(verdict="rejected", rejection={"stage": "threshold", "reason": "threshold too low", "detail": "d"}), "x")
    assert isinstance(stop, intake_v2.Refused) and stop.stage == "threshold" and "threshold too low" in stop.reason


def test_a_tool_failure_the_checker_recorded_is_not_deterministic():
    stop = intake_v2.mirror_stop(envelope(verdict="incomplete", incomplete={"kind": "tool", "stage": "the build of the data module", "reason": "no Lean error message", "detail": "d"}), "x")
    assert isinstance(stop, intake_v2.Incomplete) and stop.stage == "tool" and not stop.deterministic and "data module" in str(stop)


def test_a_deterministic_stop_the_checker_recorded_says_so_first():
    stop = intake_v2.mirror_stop(envelope(verdict="incomplete", incomplete={"kind": "deterministic", "stage": "audit", "reason": "pin differs", "detail": "d"}), "x")
    assert isinstance(stop, intake_v2.Incomplete) and stop.deterministic and str(stop).startswith("[deterministic: ")


@pytest.mark.parametrize("record_fields", [dict(verdict="accepted"), dict(verdict="rejected"), dict(verdict="rejected", rejection={}), {}],
                         ids=["accepted-but-unmatched", "rejected-without-stage", "empty-rejection", "empty"])
def test_evidence_that_does_not_match_this_run_is_deterministic_never_a_refusal(record_fields):
    # Production change that would fail this: `Refused("mirror", why)` for a record that merely disagrees with the run (pins, bands, hash).
    stop = intake_v2.mirror_stop(envelope(**record_fields), "the evidence is for another policy")
    assert isinstance(stop, intake_v2.Incomplete) and stop.deterministic and "another policy" in str(stop)


# --- exceptions of our own code ---------------------------------------------------------------------------------------

@pytest.fixture
def run_main(monkeypatch, tmp_path):
    source = tmp_path / "Policy.lean"
    source.write_text("namespace PolicySubmission\n")

    def call(error):
        def boom(*a, **k):
            raise error
        monkeypatch.setattr(intake_v2, "verify_submission", boom)
        out = tmp_path / "result.json"
        code = intake_v2.main(["--no-publish", "--login", "tester", "--lean-policy", str(source), "--tree", str(tmp_path), "--out", str(out),
                               "--workdir", str(tmp_path / "w")])
        return code, json.loads(out.read_text())
    return call


@pytest.mark.parametrize("error", [ValueError("bad number"), KeyError("leaf"), TypeError("x"), IndexError("i"), AttributeError("a"), RecursionError("deep"),
                                   ZeroDivisionError("z"), UnicodeError("u"), AssertionError("a")])
def test_an_exception_on_the_submitted_bytes_is_a_deterministic_stop_never_a_refusal(run_main, error):
    # Production change that would fail this: the generic arm, which said only "ValueError: ..." (read as "nothing to change") or let the exception escape.
    code, result = run_main(error)
    assert code == 2 and result["failed"] is True and result["deterministic"] is True and "refused" not in result
    assert result["error"].startswith("[deterministic: ") and type(error).__name__ in result["error"]


@pytest.mark.parametrize("error", [OSError("disk"), RuntimeError("the harness wrote no record"), subprocess.CalledProcessError(1, "git")])
def test_an_operating_system_or_tool_failure_is_a_tool_failure(run_main, error):
    code, result = run_main(error)
    assert code == 2 and result["failed"] is True and "deterministic" not in result and "refused" not in result
    assert not result["error"].startswith("[deterministic")


def test_running_out_of_memory_is_a_memory_stop(run_main):
    code, result = run_main(MemoryError())
    assert code == 2 and result["failed"] is True and result["stage"] == "memory" and "not a verdict" in result["error"]


def test_a_deterministic_incomplete_reaches_the_result_with_its_flag_and_its_note_first(run_main):
    code, result = run_main(intake_v2.Incomplete("audit", "the statement differs", deterministic=True))
    assert code == 2 and result["failed"] is True and result["deterministic"] is True and result["stage"] == "audit"
    assert result["error"].startswith("[deterministic: ") and "the statement differs" in result["error"]


def test_the_deterministic_note_is_the_tree_routes():
    # Production change that would fail this: rewording the note in one route only (the consumers read the same words from both).
    try:
        from tree_route import verify
    except Exception as error:
        pytest.skip(f"the tree route is not importable: {error}")
    assert intake_v2.DETERMINISTIC_NOTE == verify.DETERMINISTIC_NOTE.strip()


# --- the checkout is not the pinned one -------------------------------------------------------------------------------

def test_a_checkout_that_is_not_the_pinned_verifier_is_a_deterministic_stop_not_a_refusal(monkeypatch, tmp_path):
    # Production change that would fail this: `Refused("forshor", ...)`, which told a participant to fix what only the platform can.
    monkeypatch.setattr(intake_v2, "checkout_state", lambda tree: ("f" * 40, False))
    with pytest.raises(intake_v2.Incomplete) as stop:
        intake_v2._pinned_verifier_or_refused(tmp_path, "namespace PolicySubmission\n", "a" * 40, "readout qualification")
    assert stop.value.deterministic and stop.value.stage == "setup" and "fffffff" in str(stop.value) and "aaaaaaa" in str(stop.value)
    monkeypatch.setattr(intake_v2, "checkout_state", lambda tree: ("a" * 40, True))
    with pytest.raises(intake_v2.Incomplete) as dirty:
        intake_v2._pinned_verifier_or_refused(tmp_path, "namespace PolicySubmission\n", "a" * 40, "readout qualification")
    assert "local changes" in str(dirty.value)


def test_git_that_cannot_say_is_a_tool_failure(tmp_path):
    with pytest.raises(intake_v2.Incomplete) as stop:
        intake_v2.checkout_state(tmp_path / "no-such-directory")
    assert stop.value.stage == "tool" and not stop.value.deterministic


# --- the attribute-opener bound holds for a direct caller -------------------------------------------------------------

def test_the_opener_bound_is_the_source_gates():
    sys.path.append(str(EVAL.parent / "scripts" / "ci"))
    import policy_source
    assert intake_v2.ATTRIBUTE_OPENER.pattern == policy_source._ATTRIBUTE_OPENER.pattern


@pytest.mark.parametrize("opener", ["@[", "attribute ["])
def test_a_direct_caller_cannot_reach_the_shell_gate_with_too_many_attribute_openers(monkeypatch, tree, opener):
    # Production change that would fail this: leaving the bound to the CI wrapper, so `intake_v2` run by hand fed the quadratic shell scan.
    sys.path.append(str(EVAL.parent / "scripts" / "ci"))
    import policy_source
    limit = policy_source.MAX_ATTRIBUTE_OPENERS
    guard = Guard(exe=record(0, stdout="{}"))
    build(monkeypatch, tree, guard, source="namespace PolicySubmission\n" + (opener + "inline] ") * limit)       # at the limit: accepted
    flood = "namespace PolicySubmission\n" + (opener + "inline] ") * (limit + 1)
    guard = Guard()
    with pytest.raises(intake_v2.Refused) as stop:
        build(monkeypatch, tree, guard, source=flood)
    assert stop.value.stage == "policy-source" and str(limit + 1) in stop.value.reason
    assert guard.calls == [], "no shell gate ran over it"


def test_a_flood_of_openers_is_refused_at_once_by_forshor_build(monkeypatch, tmp_path):
    monkeypatch.setattr(intake_v2.guard, "run", lambda *a, **k: pytest.fail("a command ran"))
    source = "namespace PolicySubmission\n" + "@[" * 20000
    import time
    started = time.monotonic()
    with pytest.raises(intake_v2.Refused) as stop:
        intake_v2.forshor_build(tmp_path / "no-checkout", source, tmp_path / "w")
    assert stop.value.stage == "policy-source" and time.monotonic() - started < 1.0
