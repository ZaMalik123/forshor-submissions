"""What a Lean command's outcome means for the submission: a verdict, or a stop that says nothing about it.

A stage is a verdict (`VERDICT`, the submission is rejected) only when Lean positively reports an `error` diagnostic located in
one of the files that carry the submission's content and the error is not one of Lean's own resource limits. Every other
outcome that is not a clean pass is a stop, and the class says what the participant can do about it:

  LIMIT          memory or time ran out: the guard stopped the command (its own record), the kernel's out-of-memory killer ended it
                 (its exit status), or Lean reported its memory limit as an error of the stage's own file;
  DETERMINISTIC  Lean stopped on one of its own recursion, heartbeat or stack limits, or a stage that works only on the checker's
                 own data failed on it: running the same submission again gives the same stop;
  TOOL           the process died, the machine or the toolchain failed, or Lean ended without any error that can be attributed
                 to the submission (empty output, unknown wording, errors only in files the platform owns).

Text a submission can print (a `trace` message, a string literal quoted in an error) never decides a class on its own: limit
wordings are read from the start of the first line of an error diagnostic located in the stage's own files, a killed process is read from its
exit status, and a wording that is not recognised is a `TOOL` stop, never a verdict.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any, Dict, List, Optional, Sequence

from . import guard

VERDICT, LIMIT, TOOL, DETERMINISTIC = "verdict", "limit", "tool", "deterministic"

#: The files of the kernel stage (`lake build`) that carry the submission or check it: the submitted file, the repo-owned check built on top
#: of it and the executable that prints it. An error anywhere else (a dependency, a platform file) is not about the submission.
BUILD_FILES = ("TreePolicyTemplate.lean", "TreePolicyCheck.lean", "TreePolicyMain.lean")

# Lean's own limit wordings, read ONLY at the start of the first line of an error diagnostic of the stage's files, after the `error: <file>.lean:L:C: ` prefix
# (with the `(kernel) ` or `(deterministic) ` prefix Lean prints), by `match`: a message that merely mentions a wording (a type error quoting it) is not a limit.
# Each is (pattern, class, label).
_PREFIX = r"(?:\((?:kernel|deterministic)\)\s+)?"
_LIMIT_WORDINGS = (
    (re.compile(_PREFIX + r"excessive memory consumption detected", re.I), LIMIT, "memory"),
    (re.compile(_PREFIX + r"(?:maximum recursion depth has been reached|deep recursion detected)", re.I), DETERMINISTIC, "recursion depth"),
    (re.compile(_PREFIX + r"(?:deterministic timeout|timeout at\b|maximum number of heartbeats)", re.I), DETERMINISTIC, "heartbeat"),
    (re.compile(r"\(kernel\)\s+interrupted", re.I), TOOL, "interruption"),
)
# Faults of the machine or the toolchain, read from the first line of an error diagnostic and from stderr: the stop is a TOOL stop.
_ENVIRONMENT = re.compile(r"no space left on device|permission denied|failed to fetch|object file .* does not exist|unknown module prefix"
                          r"|unknown package|failed to read file|no such file or directory|INTERNAL PANIC|segmentation fault|bus error"
                          r"|cannot allocate memory|too many open files", re.I)
_STACK_OVERFLOW = re.compile(r"stack overflow", re.I)

# `lake build` writes one diagnostic per header `error: <file>.lean:<line>:<col>: <message>`; the message continues until the next log line.
_HEADER = re.compile(r"^(error|warning|info): (.+?\.lean):(\d+):(\d+): ?(.*)$")
_BOUNDARY = re.compile(r"^(?:error|warning|info|trace|note): |^[✔✖⚠▷] |^Some required|^Build completed")


@dataclass(frozen=True)
class Diagnostic:
    severity: str
    file: Optional[str]            # the file's name without directories; None when the message names none
    line: Optional[int]
    text: str

    @property
    def first_line(self) -> str:
        return self.text.split("\n", 1)[0]


@dataclass(frozen=True)
class Outcome:
    """`fault` is one of the four classes; `kind` is `memory` or `timeout` for a LIMIT; `what` is the sentence that names the cause, `quote` the
    first line of the Lean message it was read from, if any."""
    fault: str
    kind: Optional[str]
    what: str
    quote: str = ""
    error: str = ""                # the error to show for a VERDICT


def lean_diagnostics(stdout: str) -> List[Diagnostic]:
    """The messages of `lean --json`: one JSON object per line."""
    found = []
    for line in stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            message = json.loads(line)
        except ValueError:
            continue
        if not isinstance(message, dict):
            continue
        pos = message.get("pos")
        name = message.get("fileName")
        found.append(Diagnostic(str(message.get("severity", "")), PurePosixPath(str(name)).name if name else None,
                                pos.get("line") if isinstance(pos, dict) else None, str(message.get("data", ""))))
    return found


def build_diagnostics(text: str) -> List[Diagnostic]:
    """The diagnostics in `lake build`'s log."""
    found: List[Diagnostic] = []
    current: Optional[List[Any]] = None
    for line in text.splitlines():
        header = _HEADER.match(line)
        if header:
            if current:
                found.append(Diagnostic(*current[:3], "\n".join(current[3])))
            current = [header[1], PurePosixPath(header[2]).name, int(header[3]), [header[5]]]
        elif current is not None and not _BOUNDARY.match(line):
            current[3].append(line)
        else:
            if current:
                found.append(Diagnostic(*current[:3], "\n".join(current[3])))
            current = None
    if current:
        found.append(Diagnostic(*current[:3], "\n".join(current[3])))
    return found


def _errors(diagnostics: Sequence[Diagnostic]) -> List[Diagnostic]:
    return [d for d in diagnostics if d.severity == "error"]


def _mine(errors: Sequence[Diagnostic], files: Sequence[str]) -> List[Diagnostic]:
    """The errors located in the stage's own files; a message that names no file is the one module the command was run on."""
    return [d for d in errors if d.file is None or d.file in files]


def shown(error: Diagnostic) -> str:
    where = f"line {error.line}: " if error.line is not None else ""
    return (where + error.text)[:1500]


def exit_failure(code: Optional[int]) -> Optional[str]:
    """A sentence for a command that died by a signal (a negative status, or 128 + n as a shell or Lake reports it); None for an ordinary exit."""
    if code is None:
        return None
    if code < 0:
        return f"the command was killed by signal {-code}"
    if code >= 128:
        return f"the command ended with status {code} (signal {code - 128})"
    return None


def passed(record: Dict[str, Any], *, source: str) -> bool:
    """True when the command succeeded: exit 0 and, for `lean --json`, no error message (Lean exits 0 after some messages)."""
    if record["returncode"] != 0:
        return False
    return not (source == "json" and _errors(lean_diagnostics(record["stdout"])))


def judge(record: Dict[str, Any], *, source: str, files: Sequence[str], failure: str = VERDICT, memory_mb: int = 16384) -> Optional[Outcome]:
    """None when the command passed; otherwise how its failure reads.

    `source` is `json` (`lean --json` on one generated module), `build` (`lake build`: diagnostics in its log) or `exe` (`lake exe`: no diagnostics).
    `files` are the stage's own files. `failure` is what an attributable error means: `VERDICT` for a module that states a claim about the
    submission, `DETERMINISTIC` for a module the platform generates from its own data (a failure there is the platform's, never the submission's)."""
    if record.get("outcome") == "timeout" or (record.get("outcome") is None and record["returncode"] is None):
        return Outcome(LIMIT, "timeout", "time limit")
    if record.get("outcome") == "memory":
        return Outcome(LIMIT, "memory", f"memory limit ({record.get('reason') or 'the guard cap'})")
    texts = (record["stdout"], record["stderr"]) if source == "build" else ()
    killed = guard.sigkill_code(record["returncode"], *texts)       # the exit status; for `lake build` also the line Lake logs for a killed child
    if killed is not None:
        return Outcome(LIMIT, "memory", f"memory limit (the command was killed with SIGKILL, code {killed}: the runner's out-of-memory killer)")
    if passed(record, source=source):
        return None
    if source == "build":
        diagnostics = build_diagnostics(record["stdout"] + "\n" + record["stderr"])
    elif source == "json":
        diagnostics = lean_diagnostics(record["stdout"])
    else:
        diagnostics = []
    errors = _errors(diagnostics)
    mine = _mine(errors, files)
    for error in mine:                                              # Lean's own limits, in the stage's own files
        for pattern, fault, label in _LIMIT_WORDINGS:
            if pattern.match(error.first_line):
                if fault == LIMIT:
                    return Outcome(LIMIT, "memory", f"memory limit ({memory_mb} MB)", error.first_line[:200])
                return Outcome(fault, None, f"Lean's {label} limit was reached" if fault == DETERMINISTIC else f"Lean was interrupted ({label})",
                               error.first_line[:200])
    for error in errors:                                            # machine and toolchain faults (any file)
        if _ENVIRONMENT.search(error.first_line):
            return Outcome(TOOL, None, "the toolchain or the machine failed", error.first_line[:200])
    stderr_line = next((line for line in record["stderr"].splitlines() if _ENVIRONMENT.search(line)), "")
    if stderr_line:
        return Outcome(TOOL, None, "the toolchain or the machine failed", stderr_line.strip()[:200])
    died = exit_failure(record["returncode"])
    if died:
        stack = next((line for line in record["stderr"].splitlines() if _STACK_OVERFLOW.search(line)), "")
        if stack:
            return Outcome(DETERMINISTIC, None, "Lean's stack limit was reached", stack.strip()[:200])
        return Outcome(TOOL, None, died, (record["stderr"].strip().splitlines() or [""])[-1][:200])
    if mine:
        if failure == VERDICT:
            return Outcome(VERDICT, None, "Lean reported an error in the submission", error=shown(mine[0]))
        return Outcome(DETERMINISTIC, None, "Lean reported an error in a module the platform generated", error=shown(mine[0]))
    if source == "exe":
        return Outcome(DETERMINISTIC, None, f"the executable ended with status {record['returncode']}",
                       (record["stderr"].strip().splitlines() or record["stdout"].strip().splitlines() or [""])[-1][:300])
    where = f"; its errors are in {sorted({d.file for d in errors if d.file})}" if errors else ""
    tail = (record["stderr"].strip() or record["stdout"].strip())[-300:]
    return Outcome(TOOL, None, f"Lean exited with status {record['returncode']} and reported no error in the submission's files{where}", tail)
