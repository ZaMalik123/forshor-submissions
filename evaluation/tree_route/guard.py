"""Run one Lean command in its own process group under a wall-clock budget and a memory cap, and report what happened.

`subprocess.run(timeout=)` kills only its direct child. `lake env lean ...` is `lake` spawning `lean` and waiting (Lake
`CLI/Main.lean`, `Lake.env`), so a timeout killed `lake` and left `lean` running. Here the command is the leader of a new
session, every process of its group is sampled, and the whole group gets SIGKILL on a timeout, on the memory cap, when the
verifier itself is stopped (SIGTERM, SIGHUP, an exception), and on the way out (stragglers of a finished command).
The memory metric is the one `scripts/memcap.py` uses, resident plus swapped pages summed over the processes (on macOS `ps`
has no swap figure and the sum is resident pages only; it counts a page that several processes map once per process, e.g. the shared .olean files, so a cap
should be set from recorded peaks of this same metric, or the metric moved to PSS first). It is always measured (the peaks are data), but it only STOPS a command when
a cap is given: the default is no cap, so a command that ran to its end before still does. A cap is switched on by the operator
(`POLICY_GUARD_CAP_MB`) after the peaks of real runs are known.
"""
from __future__ import annotations

import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

MIB = 1 << 20
#: The optional cap on the whole group's resident plus swapped memory, in MiB, from the environment. UNSET (the default) means no cap.
#: Set it only after the per-stage peaks of real runs are known, never above the runner's RAM (see FIX_FX3.md, "lowering the cap").
CAP_ENV = "POLICY_GUARD_CAP_MB"
POLL_SECONDS = 0.5
#: A command that ended by SIGKILL without the guard having asked for it: the kernel's out-of-memory killer (`lake` reports its
#: child's signal as 128 + n, the shell's convention, so the code seen here is 137 as often as -9).
OOM_CODES = (-9, 137)
#: `lake build` does not forward a SIGKILLed `lean` child's code: its build job logs this line and `lake` itself exits 1 (Lake `Build/Actions.lean`);
#: only `lake env lean` and `lake exe` forward 137. Anchored on `error: ` at a line start, as Lake writes it.
_LEAN_KILLED = re.compile(r"^error: Lean exited with code 137\b", re.M)
#: A message Lean itself reported as an error: `error: <file>.lean:<line>:<col>: ...` (Lake's form). Text a submission prints (a `trace` tactic, a
#: multi-line message) can put a line `error: Lean exited with code 137` at a line start (V5, real `lake build`: `trace "x\nerror: \x4cean exited ..."` passes the
#: source gate because the escape hides the word `Lean`); a build that really lost its `lean` child to SIGKILL has no such error, so a build
#: with a genuine Lean error is a refusal of the policy, not an out-of-memory stop.
_LEAN_ERROR = re.compile(r"^error: \S+\.lean:\d+:\d+:", re.M)
_STOP_SIGNALS = tuple(s for s in (signal.SIGTERM, getattr(signal, "SIGHUP", None)) if s is not None)


def _closure(rows: Dict[int, Tuple[int, int]], root: int) -> set:
    """The pids of the group led by `root` and every descendant of those (a process that left the group is still its parent's child)."""
    members = {pid for pid, (_, pgrp) in rows.items() if pgrp == root} | {root}
    grew = True
    while grew:
        grew = False
        for pid, (ppid, _) in rows.items():
            if ppid in members and pid not in members:
                members.add(pid)
                grew = True
    return members


def _linux_group(root: int, proc: str = "/proc") -> List[Tuple[int, int, int]]:
    """`(pid, rss_bytes, swap_bytes)` of the group led by `root` and of its descendants, from /proc."""
    rows: Dict[int, Tuple[int, int]] = {}
    for name in os.listdir(proc):
        if not name.isdigit():
            continue
        try:
            stat = Path(f"{proc}/{name}/stat").read_text()
            fields = stat[stat.rindex(")") + 2:].split()             # state ppid pgrp ...
            rows[int(name)] = (int(fields[1]), int(fields[2]))
        except (OSError, ValueError, IndexError):
            continue
    out = []
    for pid in _closure(rows, root):
        try:
            status = Path(f"{proc}/{pid}/status").read_text()
        except OSError:
            continue
        rss = sum(int(k) for k in re.findall(r"^VmRSS:\s+(\d+) kB", status, re.M)) * 1024
        swap = sum(int(k) for k in re.findall(r"^VmSwap:\s+(\d+) kB", status, re.M)) * 1024
        out.append((pid, rss, swap))
    return out


def _ps_group(root: int) -> List[Tuple[int, int, int]]:
    """The same from one `ps` call (macOS and other Unixes; `ps` reports resident kilobytes and no swap)."""
    text = subprocess.run(["ps", "-A", "-o", "pid=,ppid=,pgid=,rss="], capture_output=True, text=True).stdout
    table = [tuple(int(x) for x in line.split()) for line in text.splitlines() if len(line.split()) == 4]
    rows = {pid: (ppid, pgid) for pid, ppid, pgid, _ in table}
    members = _closure(rows, root)
    return [(pid, rss * 1024, 0) for pid, _, _, rss in table if pid in members]


def usage(root: int) -> Tuple[int, int, int]:
    """`(rss_bytes, swap_bytes, processes)` of the command's whole tree."""
    rows = _linux_group(root) if sys.platform.startswith("linux") else _ps_group(root)
    return sum(r for _, r, _ in rows), sum(s for _, _, s in rows), len(rows)


def sigkill_code(returncode: Optional[int], *texts: str) -> Optional[int]:
    """137 or -9 when a command ended by SIGKILL that the guard did not ask for (the system's out-of-memory killer): the command's own code, or,
    for a failed `lake build`, the line Lake logs for its killed `lean` child. None otherwise."""
    if returncode in OOM_CODES:
        return returncode
    if returncode not in (None, 0) and any(_LEAN_KILLED.search(text) for text in texts) and not any(_LEAN_ERROR.search(text) for text in texts):
        return 137
    return None


def cap_mb_from_env(env: Optional[Dict[str, str]] = None) -> Optional[int]:
    """The group cap in MiB, or None (the default: no cap). A set value must be a positive integer; anything else is an error rather than a silent no cap."""
    value = (os.environ if env is None else env).get(CAP_ENV, "").strip()
    if not value:
        return None
    if not value.isdigit() or int(value) <= 0:
        raise ValueError(f"{CAP_ENV} must be a positive number of MiB, not {value!r}")
    return int(value)


def kill_group(root: int) -> None:
    try:
        os.killpg(root, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def run(args: Sequence[str], *, cwd: Path, timeout: float, cap_bytes: Optional[int] = None, env: Optional[Dict[str, str]] = None,
        pass_fds: Sequence[int] = (), stdout_path: Optional[Path] = None, merge_stderr: bool = False,
        poll: float = POLL_SECONDS) -> Dict[str, Any]:
    """Run `args`; never raises for the command's own failure. The record: `returncode` (None when the guard ended the command),
    `outcome` (None, `memory` or `timeout`), `reason` (a `killed: ...` sentence in `scripts/memcap.py`'s words), `signal`, `stdout`,
    `stderr`, `seconds`, and the observed peaks `peakRssMiB`, `peakSwapMiB`, `peakTotalMiB`, `peakProcesses` and `polls`.
    `stdout_path` sends stdout to that file (written as it runs; `stdout` is then ""), `merge_stderr` sends stderr to the same stream."""
    started = time.monotonic()
    # Files, not pipes: an orphan that still holds a pipe open cannot block the read, and the output of a killed command survives.
    out = open(stdout_path, "wb") if stdout_path is not None else tempfile.TemporaryFile()
    err = subprocess.STDOUT if merge_stderr else tempfile.TemporaryFile()
    try:
        proc = subprocess.Popen(list(args), cwd=cwd, env=env, stdout=out, stderr=err, pass_fds=tuple(pass_fds), start_new_session=True)
    except BaseException:                                            # `lake` missing, a bad cwd: the caller sees the error as before
        for handle in (out, err):
            if handle is not subprocess.STDOUT:
                handle.close()
        raise
    peak = {"rss": 0, "swap": 0, "total": 0, "procs": 0}
    polls, outcome, reason = 0, None, None
    previous: Dict[int, Any] = {}
    if threading.current_thread() is threading.main_thread():
        def _stopped(signum, frame):                                 # a cancelled job must not leave the group running
            kill_group(proc.pid)
            raise SystemExit(128 + signum)
        for number in _STOP_SIGNALS:
            previous[number] = signal.signal(number, _stopped)
    try:
        while True:
            try:
                proc.wait(timeout=max(0.0, min(poll, timeout - (time.monotonic() - started))))
                break
            except subprocess.TimeoutExpired:
                pass
            try:
                rss, swap, procs = usage(proc.pid)
            except (OSError, ValueError, subprocess.SubprocessError):   # no sample this time (`ps` hiccup): the time limit still holds
                rss, swap, procs = 0, 0, 0
            polls += 1
            if rss + swap > peak["total"]:
                peak.update(rss=rss, swap=swap, total=rss + swap)
            peak["procs"] = max(peak["procs"], procs)
            if cap_bytes is not None and rss + swap > cap_bytes:
                outcome, reason = "memory", f"killed: memory {(rss + swap) >> 20} MiB > cap {cap_bytes >> 20} MiB"
            elif time.monotonic() - started >= timeout:
                outcome, reason = "timeout", f"killed: timeout {timeout:g} s"
            if outcome:
                kill_group(proc.pid)
                proc.wait()
                break
    finally:
        kill_group(proc.pid)                                         # stragglers of a finished command, or a raise
        for number, handler in previous.items():
            signal.signal(number, signal.SIG_DFL if handler is None else handler)
    texts = []
    for handle in (out, err):
        if handle is subprocess.STDOUT or (handle is out and stdout_path is not None):
            texts.append("")
        else:
            handle.seek(0)
            # what `subprocess.run(text=True)` returned: decoded, with universal newlines
            texts.append(handle.read().decode("utf-8", "replace").replace("\r\n", "\n").replace("\r", "\n"))
        if handle is not subprocess.STDOUT:
            handle.close()
    code = proc.returncode
    return {"returncode": None if outcome else code, "outcome": outcome, "reason": reason,
            "signal": -code if code is not None and code < 0 else None, "stdout": texts[0], "stderr": texts[1],
            "seconds": round(time.monotonic() - started, 1), "peakRssMiB": peak["rss"] // MIB, "peakSwapMiB": peak["swap"] // MIB,
            "peakTotalMiB": peak["total"] // MIB, "peakProcesses": peak["procs"], "polls": polls}
