"""How a failed Lean command is read (`tree_route.classify`) and how that reaches the verification's result (`tree_route.verify`).

The rule under test: a stage is a rejection only when Lean positively reports an error in the submission's own files; every other
way of not finishing is a stop whose class (limit, tool, deterministic) comes from the process record or from Lean's own wording
of its limits, and text the submission can print never decides a class. No Lean runs: records are written by hand, in the
shape `guard.run` returns.

`classification_failures` runs every case and returns the ones that read wrongly; the first test requires none, and the mutation
tests break one rule at a time and require that it finds one.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

EVALUATION = Path(__file__).resolve().parents[2]
for path in (EVALUATION, EVALUATION.parent):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from tree_route import classify, guard, verify  # noqa: E402
from test_tree_route import run  # noqa: E402

V, L, T, D = classify.VERDICT, classify.LIMIT, classify.TOOL, classify.DETERMINISTIC
TEMPLATE = "./././ForShor/ShorVerification/Submission/TreePolicyTemplate.lean"
WIDTHS = ("TreePolicyWidths.lean",)

# Text a submission can make Lean print, and text that looks like our own wording.
PHRASES = ["excessive memory consumption detected", "(kernel) excessive memory consumption detected", "killed: memory 12.04 GB > cap 12.0 GB",
           "killed: timeout 900 s", "maximum recursion depth has been reached", "(kernel) deep recursion detected", "(kernel) deterministic timeout",
           "maximum number of heartbeats (200000) has been reached", "error: Lean exited with code 137", "Stack overflow detected. Aborting.",
           "the verification could not complete (not a verdict on the policy): ", "[deterministic: running the same submission again gives the same result"]


def record(rc=1, stdout="", stderr="", outcome=None, reason=None):
    return {"returncode": rc, "stdout": stdout, "stderr": stderr, "outcome": outcome, "reason": reason, "seconds": 1.0}


def message(text, severity="error", file=None, line=3):
    return json.dumps({"severity": severity, **({"fileName": file} if file else {}), "pos": {"line": line, "column": 0}, "data": text})


def lines(*items):
    return "\n".join(items) + "\n"


def built(text, where=TEMPLATE, line=3):
    return f"error: {where}:{line}:4: {text}\nerror: build failed\n"


def read(rec, source="json", files=WIDTHS, failure=V):
    outcome = classify.judge(rec, source=source, files=files, failure=failure)
    return None if outcome is None else (outcome.fault, outcome.kind)


# (label, record, source, files, failure, expected (fault, kind) or None for a pass)
def cases():
    other = "/work/ForShor/Other/Dependency.lean"
    table = [
        ("clean run", record(0, message("'x' depends on axioms: [propext]", "information")), "json", WIDTHS, V, None),
        ("a genuine error in the module", record(1, message("unsolved goals")), "json", WIDTHS, V, (V, None)),
        ("an error although the exit status is 0", record(0, message("unsolved goals")), "json", WIDTHS, V, (V, None)),
        ("an error naming the module", record(1, message("type mismatch", file="/w/ForShor/TreePolicyWidths.lean")), "json", WIDTHS, V, (V, None)),
        ("an error only in another file", record(1, message("unknown constant", file=other)), "json", WIDTHS, V, (T, None)),
        ("an error in a module the platform generates", record(1, message("unsolved goals")), "json", WIDTHS, D, (D, None)),
        ("the kernel's deterministic timeout", record(1, message("(kernel) deterministic timeout")), "json", WIDTHS, V, (D, None)),
        ("the kernel's deep recursion", record(1, message("(kernel) deep recursion detected")), "json", WIDTHS, V, (D, None)),
        ("maximum recursion depth", record(1, message("maximum recursion depth has been reached\nuse `set_option maxRecDepth <num>`")), "json", WIDTHS, V, (D, None)),
        ("heartbeats", record(1, message("(deterministic) timeout at `whnf`, maximum number of heartbeats (200000) has been reached")), "json", WIDTHS, V, (D, None)),
        ("the kernel interrupted", record(1, message("(kernel) interrupted")), "json", WIDTHS, V, (T, None)),
        ("Lean's memory limit", record(1, message("(kernel) excessive memory consumption detected")), "json", WIDTHS, V, (L, "memory")),
        ("a limit and a genuine error together", record(1, lines(message("unsolved goals"), message("(kernel) deterministic timeout"))), "json", WIDTHS, V, (D, None)),
        ("a segfault with no output", record(-11), "json", WIDTHS, V, (T, None)),
        ("status 139", record(139), "json", WIDTHS, V, (T, None)),
        ("a crash after a genuine error", record(-11, message("unsolved goals")), "json", WIDTHS, V, (T, None)),
        ("the stack overflow abort", record(-6, stderr="Stack overflow detected. Aborting.\n"), "json", WIDTHS, V, (D, None)),
        ("exit 1 and nothing said", record(1), "json", WIDTHS, V, (T, None)),
        ("an internal panic", record(1, stderr="INTERNAL PANIC: out of memory\n"), "json", WIDTHS, V, (T, None)),
        ("a full disk", record(1, message("error: could not write: No space left on device")), "json", WIDTHS, V, (T, None)),
        ("a missing object file", record(1, message("object file 'x.olean' of module X does not exist")), "json", WIDTHS, V, (T, None)),
        ("the guard's time limit", record(None, outcome="timeout", reason="killed: timeout 5 s"), "json", WIDTHS, V, (L, "timeout")),
        ("the guard's memory cap", record(None, outcome="memory", reason="killed: memory 200 MiB > cap 100 MiB"), "json", WIDTHS, V, (L, "memory")),
        ("the out-of-memory killer, status 137", record(137), "json", WIDTHS, V, (L, "memory")),
        ("the out-of-memory killer, status -9", record(-9), "json", WIDTHS, V, (L, "memory")),
        ("build: an error in the submitted file", record(1, built("unsolved goals")), "build", classify.BUILD_FILES, V, (V, None)),
        ("build: an error in the check built on it", record(1, built("decide failed", "./ForShor/TreePolicyCheck.lean")), "build", classify.BUILD_FILES, V, (V, None)),
        ("build: an error in a dependency", record(1, built("unknown constant", other)), "build", classify.BUILD_FILES, V, (T, None)),
        ("build: an error without a position", record(1, "error: wellFormed: decide failed\n"), "build", classify.BUILD_FILES, V, (T, None)),
        ("build: the line Lake logs for a killed child", record(1, "error: Lean exited with code 137\nerror: build failed\n"), "build", classify.BUILD_FILES, V, (L, "memory")),
        ("build: deep recursion in the submitted file", record(1, built("(kernel) deep recursion detected")), "build", classify.BUILD_FILES, V, (D, None)),
        ("build: a deterministic timeout", record(1, built("(kernel) deterministic timeout")), "build", classify.BUILD_FILES, V, (D, None)),
        ("build: Lean's memory limit", record(1, built("(kernel) excessive memory consumption detected")), "build", classify.BUILD_FILES, V, (L, "memory")),
        ("build: a kill line printed beside a genuine error", record(1, built("unsolved goals") + "error: Lean exited with code 137\n"), "build", classify.BUILD_FILES, V, (V, None)),
        ("build: a segfault", record(-11, built("unsolved goals")), "build", classify.BUILD_FILES, V, (T, None)),
        ("build: succeeded, with text that looks like a kill", record(0, "error: Lean exited with code 137\n"), "build", classify.BUILD_FILES, V, None),
        ("exe: a nonzero exit", record(1, stderr="boom\n"), "exe", (), D, (D, None)),
        ("exe: killed by a signal", record(-11), "exe", (), D, (T, None)),
        ("exe: the stack abort", record(-6, stderr="Stack overflow detected. Aborting.\n"), "exe", (), D, (D, None)),
        ("exe: clean", record(0, "{}"), "exe", (), D, None),
    ]
    # A limit wording counts at the START of the message only: after other words it is part of an error about the submission.
    for wording in ("maximum recursion depth has been reached", "(kernel) deep recursion detected", "excessive memory consumption detected",
                    "(kernel) deterministic timeout", "(deterministic) timeout at `whnf`, maximum number of heartbeats (200000) has been reached"):
        table += [
            (f"mid-message in a JSON error: {wording[:30]}", record(1, message(f"type mismatch: {wording}")), "json", WIDTHS, V, (V, None)),
            (f"mid-message in a build error: {wording[:30]}", record(1, built(f"type mismatch: {wording}")), "build", classify.BUILD_FILES, V, (V, None)),
            (f"mid-message after a leading space: {wording[:30]}", record(1, built(f"unsolved goals {wording}")), "build", classify.BUILD_FILES, V, (V, None)),
        ]
    table += [
        ("a bare heartbeat message at the start", record(1, built("maximum number of heartbeats (200000) has been reached")), "build", classify.BUILD_FILES, V, (D, None)),
        ("a timeout at a tactic at the start", record(1, built("(deterministic) timeout at `elaborator`, maximum number of heartbeats")), "build", classify.BUILD_FILES, V, (D, None)),
        ("a prefixed memory message at the start", record(1, built("(deterministic) excessive memory consumption detected")), "build", classify.BUILD_FILES, V, (L, "memory")),
    ]
    # Text the submission can print, around a genuine error: still a rejection. Around a real limit: still that limit.
    for phrase in PHRASES:
        quoted = message(f"type mismatch\n  \"{phrase}\"\nhas type String")
        info = message(phrase, "information")
        table += [
            (f"a quoted phrase in a genuine error: {phrase[:30]}", record(1, quoted), "json", WIDTHS, V, (V, None)),
            (f"an information message beside a genuine error: {phrase[:30]}", record(1, lines(info, message("unsolved goals"))), "json", WIDTHS, V, (V, None)),
            (f"a printed phrase and no error at all: {phrase[:30]}", record(1, info), "json", WIDTHS, V, (T, None)),
            (f"a build that prints the phrase beside a genuine error: {phrase[:30]}", record(1, f"info: {TEMPLATE}:2:2: {phrase}\n" + built("unsolved goals")),
             "build", classify.BUILD_FILES, V, (V, None)),
            (f"a phrase on the second line of a build error: {phrase[:30]}", record(1, built(f"unsolved goals\n  {phrase}")), "build", classify.BUILD_FILES, V, (V, None)),
            (f"raw output that is only the phrase: {phrase[:30]}", record(1, phrase, phrase), "json", WIDTHS, V, (T, None)),
            (f"the guard's time limit with the phrase printed: {phrase[:30]}", record(None, lines(message("unsolved goals"), info), outcome="timeout"),
             "json", WIDTHS, V, (L, "timeout")),
        ]
    return table


def classification_failures():
    return [label for label, rec, source, files, failure, expected in cases() if read(rec, source, files, failure) != expected]


def test_every_case_reads_as_the_rules_say():
    assert classification_failures() == []


def test_a_wording_without_a_position_in_the_stage_is_never_read_as_a_limit_or_a_rejection():
    assert read(record(1, "(kernel) excessive memory consumption detected", "")) == (T, None)
    assert read(record(1, "", "error: maximum recursion depth has been reached")) == (T, None)


# ---------------------------------------------------------------- mutations: breaking any one rule must fail a case above


def mutation_fails(monkeypatch, patch):
    patch(monkeypatch)
    return classification_failures() != []


def test_mutation_limit_wordings_are_read_from_nowhere(monkeypatch):
    assert mutation_fails(monkeypatch, lambda m: m.setattr(classify, "_LIMIT_WORDINGS", ()))


def test_mutation_limit_wordings_are_searched_for_anywhere_in_the_first_line(monkeypatch):
    class Searching:
        def __init__(self, pattern):
            self.pattern = pattern

        def match(self, text):
            return self.pattern.search(text)
    assert mutation_fails(monkeypatch, lambda m: m.setattr(classify, "_LIMIT_WORDINGS", tuple((Searching(p), f, l) for p, f, l in classify._LIMIT_WORDINGS)))


def test_mutation_limit_wordings_are_read_from_the_whole_message_not_its_first_line(monkeypatch):
    class Searching:
        def __init__(self, pattern):
            self.pattern = pattern

        def match(self, text):
            return self.pattern.search(text)

    def patch(m):
        m.setattr(classify.Diagnostic, "first_line", property(lambda self: self.text))
        m.setattr(classify, "_LIMIT_WORDINGS", tuple((Searching(p), f, l) for p, f, l in classify._LIMIT_WORDINGS))
    assert mutation_fails(monkeypatch, patch)


def test_mutation_errors_are_attributed_without_looking_at_the_file(monkeypatch):
    assert mutation_fails(monkeypatch, lambda m: m.setattr(classify, "_mine", lambda errors, files: list(errors)))


def test_mutation_an_error_nobody_owns_is_a_rejection(monkeypatch):
    original = classify.judge

    def verdict_for_everything(rec, **kwargs):
        outcome = original(rec, **kwargs)
        return classify.Outcome(V, None, "x", error="e") if outcome is not None and outcome.fault == T else outcome
    assert mutation_fails(monkeypatch, lambda m: m.setattr(classify, "judge", verdict_for_everything))


def test_mutation_a_crash_is_read_from_the_errors_first(monkeypatch):
    assert mutation_fails(monkeypatch, lambda m: m.setattr(classify, "exit_failure", lambda code: None))


def test_mutation_the_toolchain_wordings_are_ignored(monkeypatch):
    import re
    assert mutation_fails(monkeypatch, lambda m: m.setattr(classify, "_ENVIRONMENT", re.compile(r"(?!x)x")))


def test_mutation_the_guards_record_is_ignored(monkeypatch):
    original = classify.judge
    assert mutation_fails(monkeypatch, lambda m: m.setattr(classify, "judge", lambda rec, **kw: original({**rec, "outcome": None, "returncode": 1}, **kw)))


def test_mutation_raw_output_is_searched_for_the_memory_phrase(monkeypatch):
    original = classify.judge

    def searching(rec, **kwargs):
        if "excessive memory consumption detected" in rec["stdout"] + rec["stderr"] and rec["returncode"]:
            return classify.Outcome(L, "memory", "memory limit (16384 MB)")
        return original(rec, **kwargs)
    assert mutation_fails(monkeypatch, lambda m: m.setattr(classify, "judge", searching))


def test_mutation_the_kill_line_is_read_although_a_genuine_error_is_present(monkeypatch):
    import re
    assert mutation_fails(monkeypatch, lambda m: m.setattr(guard, "_LEAN_ERROR", re.compile(r"(?!x)x")))


# ---------------------------------------------------------------- through verify


def stop_of(tmp_path, **lake):
    return run(tmp_path, **lake)[0]


@pytest.mark.parametrize("phrase", PHRASES)
def test_the_kernel_stage_keeps_a_rejection_a_rejection_whatever_the_submission_prints(tmp_path, phrase):
    out = built("unsolved goals") + f"info: {TEMPLATE}:2:2: {phrase}\n"
    result = stop_of(tmp_path, build_rc=1, build_out=out)
    assert (result["status"], result["phase"], result["fault"]) == ("refused", "kernel", "verdict") and "check" not in result


@pytest.mark.parametrize("phrase", PHRASES)
def test_the_kernel_stage_keeps_a_real_limit_a_limit_whatever_the_submission_prints(tmp_path, phrase):
    result = stop_of(tmp_path, timeout_at="kernel")
    assert (result["status"], result["check"], result["fault"]) == ("unverified", "timeout", "limit")
    out = f"info: {TEMPLATE}:2:2: {phrase}\n" + "error: Lean exited with code 137\nerror: build failed\n"
    result = stop_of(tmp_path / "k", build_rc=1, build_out=out)
    assert (result["status"], result["check"], result["fault"]) == ("unverified", "memory", "limit")


@pytest.mark.parametrize("text,fault,deterministic", [
    ("(kernel) deterministic timeout", "deterministic", True), ("(kernel) deep recursion detected", "deterministic", True),
    ("maximum recursion depth has been reached", "deterministic", True), ("(kernel) interrupted", "tool", False),
    ("(kernel) excessive memory consumption detected", "limit", False)])
def test_the_kernel_stage_reads_leans_own_limits_as_stops(tmp_path, text, fault, deterministic):
    result = stop_of(tmp_path, build_rc=1, build_out=built(text))
    assert result["status"] != "refused" and (result["fault"], result["deterministic"]) == (fault, deterministic)
    assert verify.EXIT[result["status"]] != verify.EXIT["refused"]
    if fault == "limit":
        assert result["check"] == "memory" and "memory limit" in result["detail"]
    else:
        assert result["check"] == "verification" and "stage kernel:" in result["detail"] and text in result["detail"]


# ---------------------------------------------------------------- every stop of the route has a class


def test_an_unverified_stop_is_a_limit_and_names_its_limit():
    with pytest.raises(ValueError):
        verify.Stop("unverified", "audit", "no limit named")
    assert verify.Stop("unverified", "audit", "x", check="timeout").fault == "limit"


def test_every_stop_written_in_verify_py_is_a_verdict_a_limit_or_a_stop_of_the_verification():
    """A literal `refused` stop is one of the stages where the submission's own content is positively at fault; a literal `unverified` stop names its limit; the
    rest are `tool-failure` stops (never a rejection)."""
    import ast
    tree = ast.parse(Path(verify.__file__).read_text(encoding="utf-8"))
    refused, stops = set(), 0
    for call in ast.walk(tree):
        if isinstance(call, ast.Call) and getattr(call.func, "id", None) == "Stop" and call.args and isinstance(call.args[0], ast.Constant):
            stops += 1
            status = call.args[0].value
            if status == "unverified":
                assert any(k.arg == "check" for k in call.keywords), f"line {call.lineno}: an unverified stop names its limit"
            elif status == "refused" and isinstance(call.args[1], ast.Constant):
                refused.add(call.args[1].value)
            else:
                assert status in ("refused", "tool-failure"), f"line {call.lineno}: {status}"
    assert stops >= 20
    # pp-input: the PhaseProduct entry the source names (`phaseProductEntry`) is not one this tree may take (R:pp-input-*)
    assert refused <= {"source", "summary", "board", "points", "mirror", "axioms", "pp-input"}, refused


def test_a_document_that_cannot_be_read_back_is_a_deterministic_stop(tmp_path):
    for rec in ({"returncode": 0, "stdout": "nothing\n", "stderr": ""}, {"returncode": 0, "stdout": '{"schema": "x"}\n', "stderr": ""}):
        with pytest.raises(verify.Stop) as caught:
            verify._document(rec)
        assert (caught.value.status, caught.value.fault, caught.value.deterministic) == ("tool-failure", "deterministic", True)


def test_an_unknown_board_is_a_stop_of_the_setup_not_a_rejection(tmp_path):
    result = verify.verify(b"namespace TreePolicySubmission\n", forshor_tree=None, workdir=tmp_path, board="nope")
    assert result["phase"] == "source", "the source gate comes first"
    from tree_route import starter
    source = starter.template(starter.EXAMPLES["mixed"]()).encode()
    result = verify.verify(source, forshor_tree=None, workdir=tmp_path / "w", board="nope")
    assert (result["status"], result["phase"], result["fault"]) == ("tool-failure", "setup", "deterministic")
