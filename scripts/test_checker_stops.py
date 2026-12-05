#!/usr/bin/env python3
"""What the two policy checkers make of a Lean command that did not succeed, and of their own failures.

Four fault classes, the same for both checkers (and the same words as the tree route):

* verdict: Lean reported an error in the generated module for a source file, or a check the checker owns failed: `rejected` at that stage;
* limit: the command's own exit status says SIGKILL, memcap's record says memory or timeout, Lean says it reached its recursion, memory or
  heartbeat limit, or the deadline had too little left: `rejected` at the stage `memory` or `timeout` (the intake reads those two as resource stops);
* tool: a failure that left no Lean error message (a crash, a full disk, a missing program), or memcap could not supervise: `incomplete`, kind `tool`;
* deterministic: the checker raised on the policy it was given, or two of its own results disagree: `incomplete`, kind `deterministic`.

A phrase in the command's output never decides a limit; only the exit status, memcap's record and Lean's own error lines for a source file do.
Everything runs against a scripted `run_group`: no Lean, no process is started.

Run: python3 -m pytest scripts/test_checker_stops.py
"""
import contextlib
import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import check_banded_policy as cbp  # noqa: E402
import check_ptp_policy as ptp  # noqa: E402
import memcap  # noqa: E402

EVIDENCE = ROOT / "evaluation" / "export_v2" / "evidence-archive"
LEAN_ERROR = "error: TableGeneration/RecursiveCost/Instances/Generated.lean:12:4: "          # how Lake prints an error Lean reported for a file
LEAN_ERROR_LEAN = "TableGeneration/RecursiveCost/Instances/Generated.lean:12:4: error: "     # and how `lean` itself prints it


def evidence_policy(tool):
    for path in sorted(EVIDENCE.glob("*/*.evidence.json")):
        record = json.loads(path.read_text())["record"]
        if record.get("tool") == tool and record.get("verdict") == "accepted":
            return json.loads(path.with_name(path.name.replace(".evidence.json", ".policy.json")).read_text())
    pytest.skip(f"no accepted {tool} evidence in the archive")


def proc(returncode=0, stdout="", stderr="", outcome=None):
    done = subprocess.CompletedProcess([], returncode, stdout, stderr)
    done.outcome = outcome
    return done


class Script:
    """A scripted `run_group`: the data build, the certificate build and each replay answer from `answers` (a process, or a function of the command)."""

    def __init__(self, module, answers):
        self.module, self.answers, self.cmds = module, answers, []

    def kind(self, cmd):
        tail = cmd[cmd.index("--") + 1:] if "--log" in cmd else cmd
        if tail[:3] == ["lake", "build", self.module.DATA_MOD]:
            return "data"
        if tail[:3] == ["lake", "build", self.module.CERT_MOD]:
            return "cert"
        if "scripts/trusted/ReplayPrefix.lean" in tail:
            return "replay"
        return "other"

    def __call__(self, cmd, **kw):
        cmd = list(cmd)
        self.cmds.append(cmd)
        kind = self.kind(cmd)
        answer = self.answers.get(kind, proc())
        done = answer(cmd) if callable(answer) else answer
        if kind == "replay" and "--log" in cmd and getattr(done, "memlog", None) is not None:
            Path(cmd[cmd.index("--log") + 1]).write_text(done.memlog)
        return done


def replay_output(cmd, verdict="replayed", theorems=()):
    nonce = cmd[-3]
    return proc(0, f"AF_TRUSTED_{nonce}\n" + json.dumps({"verdict": verdict, "decls": 1, "theorems": list(theorems)}) + "\n")


def run_checker(monkeypatch, tmp_path, module, answers, policy=None, deadline=None, extra=()):
    script = Script(module, answers)
    monkeypatch.setattr(module, "run_group", script)
    monkeypatch.setattr(module, "SLOT", memcap.LeanSlot(env={"RUNNER_ENVIRONMENT": "github-hosted"}))     # no `lean` polling
    monkeypatch.setattr(module, "DEADLINE", deadline or memcap.Deadline())
    monkeypatch.setattr(memcap.Deadline, "from_env", classmethod(lambda cls, *a, **k: deadline or memcap.Deadline()))
    out = tmp_path / "record.json"
    pol = tmp_path / "policy.json"
    if module is cbp:
        pol.write_text(json.dumps(policy or evidence_policy("check_banded_policy")))
        monkeypatch.setattr(cbp.subprocess, "run", lambda cmd, **kw: Path(cmd[-1]).mkdir(parents=True, exist_ok=True) or subprocess.CompletedProcess(cmd, 0, "", ""))
        args = [str(pol), "--target-width", "2048", "--widths", "exact", "--fast", "--workdir", str(tmp_path / "work"), "--out", str(out), *extra]
    else:
        (tmp_path / ptp.INST).mkdir(parents=True)
        monkeypatch.setattr(ptp, "ROOT", tmp_path)
        pol.write_text(json.dumps(policy or evidence_policy("check_ptp_policy")))
        args = [str(pol), "--target-width", "2048", "--widths", "exact", "--fast", "--out", str(out), *extra]
    with contextlib.redirect_stdout(io.StringIO()):
        code = module.main(args)
    return code, json.loads(out.read_text()), script


def stop_of(record):
    """`(class, stage_or_kind)` of a record, in the words of the four fault classes."""
    if record["verdict"] == "accepted":
        return "accepted", None
    if record["verdict"] == "incomplete":
        return record["incomplete"]["kind"], record["incomplete"]["stage"]
    stage = record["rejection"]["stage"]
    return ("limit" if stage in ("memory", "timeout") else "verdict"), stage


BOTH = pytest.mark.parametrize("module", [cbp, ptp], ids=["banded", "ptp"])


# --- a build that fails ----------------------------------------------------------------------------------------------

@BOTH
@pytest.mark.parametrize("stage,key", [("data", "data"), ("cert", "cert")])
@pytest.mark.parametrize("form", [LEAN_ERROR, LEAN_ERROR_LEAN], ids=["lake-form", "lean-form"])
def test_a_lean_error_in_a_generated_module_is_a_verdict(monkeypatch, tmp_path, module, stage, key, form):
    answers = {"data": proc(), "cert": proc()}
    answers[key] = proc(1, form + "type mismatch\n")
    code, record, _ = run_checker(monkeypatch, tmp_path, module, answers)
    assert (code, stop_of(record)) == (1, ("verdict", stage))


@BOTH
@pytest.mark.parametrize("rc", [-9, 137])
def test_a_command_killed_by_sigkill_is_a_memory_stop(monkeypatch, tmp_path, module, rc):
    code, record, _ = run_checker(monkeypatch, tmp_path, module, {"cert": proc(rc, "", "")})
    assert (code, stop_of(record)) == (1, ("limit", "memory"))
    assert "out-of-memory killer" in record["rejection"]["reason"] and "the build of the certificate" in record["rejection"]["reason"]


@BOTH
def test_lakes_line_for_a_killed_lean_child_is_a_memory_stop_only_without_a_lean_error(monkeypatch, tmp_path, module):
    killed = "error: Lean exited with code 137\nerror: build failed\n"
    _, record, _ = run_checker(monkeypatch, tmp_path, module, {"cert": proc(1, killed)})
    assert stop_of(record) == ("limit", "memory")


@BOTH
def test_text_that_looks_like_a_kill_cannot_turn_a_verdict_into_a_stop(monkeypatch, tmp_path, module):
    spoof = LEAN_ERROR + "type mismatch\nerror: Lean exited with code 137\nkilled: memory 9.00 GB > cap 8 GB\nkilled: timeout 5 s\nexcessive memory consumption detected\n"
    _, record, _ = run_checker(monkeypatch, tmp_path, module, {"cert": proc(1, spoof)})
    assert stop_of(record) == ("verdict", "cert")


@BOTH
@pytest.mark.parametrize("wording,expected", [
    ("excessive memory consumption detected", ("limit", "memory")), ("(kernel) excessive memory consumption detected", ("limit", "memory")),
    ("maximum recursion depth has been reached", ("deterministic", "cert")), ("(kernel) deep recursion detected", ("deterministic", "cert")),
    ("(kernel) deterministic timeout", ("deterministic", "cert")), ("(deterministic) timeout at `whnf`, maximum number of heartbeats (200000)", ("deterministic", "cert")),
    ("(kernel) interrupted", ("tool", "cert")),
])
def test_lean_saying_it_reached_a_limit_is_the_tree_routes_class(monkeypatch, tmp_path, module, wording, expected):
    # Lean's memory message is a memory limit; its recursion, heartbeat and stack limits repeat on the same input (deterministic); an interruption is a tool stop.
    _, record, _ = run_checker(monkeypatch, tmp_path, module, {"cert": proc(1, LEAN_ERROR + wording + "\n")})
    kind, stage = stop_of(record)
    assert kind == expected[0] and (kind != "limit" or stage == expected[1])
    assert record["verdict"] == ("rejected" if kind == "limit" else "incomplete")


@BOTH
@pytest.mark.parametrize("message", ["type mismatch: maximum recursion depth has been reached", 'the string "(kernel) deterministic timeout" is not a Nat',
                                     "unsolved goals\n(deterministic) timeout at `whnf`"])
def test_limit_wording_quoted_inside_a_message_decides_nothing(monkeypatch, tmp_path, module, message):
    _, record, _ = run_checker(monkeypatch, tmp_path, module, {"cert": proc(1, LEAN_ERROR + message + "\n")})
    assert stop_of(record) == ("verdict", "cert")


@BOTH
def test_limit_wording_outside_lean_error_lines_decides_nothing(monkeypatch, tmp_path, module):
    printed = "maximum recursion depth has been reached\n" + LEAN_ERROR + "type mismatch\n"
    _, record, _ = run_checker(monkeypatch, tmp_path, module, {"cert": proc(1, printed)})
    assert stop_of(record) == ("verdict", "cert")


@BOTH
@pytest.mark.parametrize("rc,out,err", [(1, "", "error: could not write to the cache: No space left on device"), (-11, "", ""), (1, "", ""), (127, "", "cannot run 'lake'")])
def test_a_failure_without_a_lean_error_message_is_a_tool_failure(monkeypatch, tmp_path, module, rc, out, err):
    for stage in ("data", "cert"):
        answers = {"data": proc(), "cert": proc()}
        answers[stage] = proc(rc, out, err)
        (tmp_path / stage).mkdir()
        code, record, _ = run_checker(monkeypatch, tmp_path / stage, module, answers)
        assert (code, stop_of(record)[0]) == (3, "tool"), (stage, record)
        assert record["verdict"] == "incomplete" and "rejection" not in record


# --- memcap's own record --------------------------------------------------------------------------------------------

def replayed(memlog, rc=1, out=""):
    done = proc(rc, out)
    done.memlog = json.dumps(memlog)
    return done


@BOTH
@pytest.mark.parametrize("outcome,stage", [("killed: memory 12.04 GB > cap 12.0 GB", "memory"), ("killed: timeout 900 s", "timeout")])
def test_memcaps_record_decides_a_replay_stop(monkeypatch, tmp_path, module, outcome, stage):
    _, record, _ = run_checker(monkeypatch, tmp_path, module, {"replay": replayed({"outcome": outcome}, 1, "compiler noise\n" * 99)})
    assert stop_of(record) == ("limit", stage) and record["rejection"]["reason"] == outcome


@BOTH
def test_memcap_failing_to_supervise_is_a_tool_failure(monkeypatch, tmp_path, module):
    _, record, _ = run_checker(monkeypatch, tmp_path, module, {"replay": replayed({"outcome": "failed: the process tree could not be sampled (OSError: ps)"}, 125)})
    assert stop_of(record)[0] == "tool" and "could not be sampled" in record["incomplete"]["reason"]


@BOTH
def test_a_replay_that_ends_normally_without_a_verdict_is_deterministic(monkeypatch, tmp_path, module):
    _, record, _ = run_checker(monkeypatch, tmp_path, module, {"replay": replayed({"outcome": "finished"}, 0, "nothing useful\n")})
    assert stop_of(record)[0] == "deterministic"


@BOTH
def test_a_replay_that_fails_with_a_lean_error_is_a_verdict(monkeypatch, tmp_path, module):
    _, record, _ = run_checker(monkeypatch, tmp_path, module, {"replay": replayed({"outcome": "finished"}, 1, LEAN_ERROR + "unknown constant\n")})
    assert stop_of(record) == ("verdict", "replay")


@BOTH
def test_a_replay_that_does_not_confirm_is_a_verdict(monkeypatch, tmp_path, module):
    _, record, _ = run_checker(monkeypatch, tmp_path, module, {"replay": lambda cmd: replay_output(cmd, verdict="mismatch")})
    assert stop_of(record) == ("verdict", "replay")


def all_theorems(module, record_policy=None, corrupt=None, drop=None, axioms=()):
    """Replay answers carrying every theorem the audit asks for, with the pinned statements (`corrupt` changes one, `drop` removes one)."""
    wanted = []
    if module is cbp:
        names = list(cbp.HEADLINE) + list(cbp.EXACT)
        pins = {"correct": cbp.PINNED_CORRECT, "correct_reg": cbp.PINNED_CORRECT_REG, "correct_tight": cbp.PINNED_CORRECT_TIGHT, **cbp.target_pins(2048)}
        ns = cbp.NS
    else:
        names = list(ptp.HEADLINE) + list(ptp.HEADLINE_EXACT)
        pins = dict(ptp.PINS, **ptp.target_pins(2048))
        ns = ptp.NS
    for name in names:
        if name == drop:
            continue
        kind = pins.get(name) or "some statement"
        wanted.append({"name": f"{ns}.{name}", "axioms": list(axioms) if name == corrupt else [], "sorry": False,
                       "type": (kind + " (changed)") if name == corrupt and not axioms else kind})
    return lambda cmd: replay_output(cmd, theorems=wanted)


@BOTH
def test_a_complete_replay_is_accepted(monkeypatch, tmp_path, module):
    code, record, _ = run_checker(monkeypatch, tmp_path, module, {"replay": all_theorems(module)})
    assert (code, record["verdict"]) == (0, "accepted"), record.get("rejection") or record.get("incomplete")


@BOTH
def test_a_theorem_missing_from_the_replay_is_deterministic_not_a_rejection(monkeypatch, tmp_path, module):
    code, record, _ = run_checker(monkeypatch, tmp_path, module, {"replay": all_theorems(module, drop="correct")})
    assert (code, stop_of(record)) == (3, ("deterministic", "audit"))


@BOTH
def test_a_pinned_statement_that_differs_is_deterministic_not_a_rejection(monkeypatch, tmp_path, module):
    code, record, _ = run_checker(monkeypatch, tmp_path, module, {"replay": all_theorems(module, corrupt="correct")})
    assert (code, stop_of(record)) == (3, ("deterministic", "audit")) and "pinned" in record["incomplete"]["reason"]


@BOTH
def test_an_axiom_outside_the_allowed_set_is_a_verdict(monkeypatch, tmp_path, module):
    code, record, _ = run_checker(monkeypatch, tmp_path, module, {"replay": all_theorems(module, corrupt="correct", axioms=("sorryAx",))})
    assert (code, stop_of(record)) == (1, ("verdict", "audit"))


# --- the checker's own failures ------------------------------------------------------------------------------------

@BOTH
@pytest.mark.parametrize("error,cls", [(ValueError("bad number"), "deterministic"), (KeyError("bands"), "deterministic"), (RecursionError("deep"), "deterministic"),
                                       (TypeError("x"), "deterministic"), (OSError("disk"), "tool"), (MemoryError(), "limit")])
def test_a_python_exception_is_never_a_rejection(monkeypatch, tmp_path, module, error, cls):
    def boom(cmd):
        raise error
    code, record, _ = run_checker(monkeypatch, tmp_path, module, {"data": boom})
    assert code == 3 or cls == "limit"
    assert stop_of(record)[0] == cls
    if cls == "deterministic":
        assert type(error).__name__ in record["incomplete"]["reason"]


# --- time ----------------------------------------------------------------------------------------------------------

@BOTH
def test_a_command_that_reaches_its_limit_is_a_time_stop_naming_the_stage(monkeypatch, tmp_path, module):
    _, record, _ = run_checker(monkeypatch, tmp_path, module, {"cert": proc(-9, outcome="timeout")})
    assert stop_of(record) == ("limit", "timeout")
    assert "the build of the certificate" in record["rejection"]["reason"] and "time limit" in record["rejection"]["reason"]


@BOTH
def test_a_stage_that_would_start_with_too_little_left_is_a_time_stop_naming_the_stage(monkeypatch, tmp_path, module):
    world = [0.0]
    deadline = memcap.Deadline(30.0, clock=lambda: world[0])                     # 30 s left, a stage needs 60
    code, record, script = run_checker(monkeypatch, tmp_path, module, {}, deadline=deadline)
    assert (code, stop_of(record)) == (1, ("limit", "timeout"))
    assert "the build of the data module" in record["rejection"]["reason"] and "30 s" in record["rejection"]["reason"]
    assert script.cmds == [], "nothing was started"


@BOTH
def test_every_command_is_cut_to_what_is_left_of_the_deadline(monkeypatch, tmp_path, module):
    world = [0.0]
    deadline = memcap.Deadline(500.0, clock=lambda: world[0])
    seen = []

    def watch(cmd, **kw):
        seen.append(kw["timeout"])
        world[0] += 100
        return proc()
    monkeypatch.setattr(module, "run_group", watch)
    monkeypatch.setattr(module, "DEADLINE", deadline)
    monkeypatch.setattr(module, "SLOT", memcap.LeanSlot(env={"RUNNER_ENVIRONMENT": "github-hosted"}))
    if module is cbp:
        cmd = ["lake", "build", "M"]
        for _ in range(3):
            module.run(cmd, Path("."), 7200, "a stage")
    else:
        for _ in range(3):
            module.run(["lake", "build", "M"], 7200, "a stage")
    assert seen == [500.0, 400.0, 300.0]
    assert all(left <= 500 for left in seen)
    world[0] = 460.0                                                            # 40 s left: too little
    with pytest.raises(module.Reject) as stop:
        module.run(["lake", "build", "M"], *( (Path("."), 7200, "the last stage") if module is cbp else (7200, "the last stage")))
    assert stop.value.stage == "timeout" and "the last stage" in stop.value.reason


@BOTH
def test_the_replay_limit_inside_memcap_is_cut_to_the_deadline_too(monkeypatch, tmp_path, module):
    world = [0.0]
    deadline = memcap.Deadline(400.0, clock=lambda: world[0])
    _, record, script = run_checker(monkeypatch, tmp_path, module, {"replay": replayed({"outcome": "finished"}, 1, LEAN_ERROR + "x\n")}, deadline=deadline, extra=["--timeout", "3600"])
    replay = next(cmd for cmd in script.cmds if "ReplayPrefix.lean" in " ".join(cmd))
    inner = int(replay[replay.index("--timeout") + 1])
    assert inner <= 400, "memcap's own limit may not exceed what is left of the job"


# --- exit codes ----------------------------------------------------------------------------------------------------

@BOTH
def test_exit_codes_tell_the_three_outcomes_apart(monkeypatch, tmp_path, module):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    (tmp_path / "c").mkdir()
    assert run_checker(monkeypatch, tmp_path / "a", module, {"replay": all_theorems(module)})[0] == 0
    assert run_checker(monkeypatch, tmp_path / "b", module, {"cert": proc(1, LEAN_ERROR + "x\n")})[0] == 1
    assert run_checker(monkeypatch, tmp_path / "c", module, {"cert": proc(1, "")})[0] == 3


@BOTH
@pytest.mark.parametrize("rc", [134, -6, 139])
def test_a_stack_overflow_that_ends_the_command_is_deterministic(monkeypatch, tmp_path, module, rc):
    _, record, _ = run_checker(monkeypatch, tmp_path, module, {"cert": proc(rc, "", "Stack overflow detected. Aborting.")})
    assert stop_of(record)[0] == "deterministic" and record["verdict"] == "incomplete"
