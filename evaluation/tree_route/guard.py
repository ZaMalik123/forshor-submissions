"""Run one Lean command in its own process group under a wall-clock budget and a memory cap, and report what happened.

`subprocess.run(timeout=)` kills only its direct child. `lake env lean ...` is `lake` spawning `lean` and waiting, so a
timeout that killed `lake` left `lean` running. Here the command is the leader of a new session, every process of its
group and of its descendants is sampled, and on every way out of `run` (the command ending, a timeout, the memory cap, an
exception, SIGINT, SIGTERM or SIGHUP of the verifier) the whole group gets SIGKILL and so does every process of the
command's tree that left the group (`reap`). A process is identified by its pid and start time, so a pid that was reused
is never signalled. If the process table cannot be read the group is still killed, and the record says the cleanup was
`group-only`.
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
#: Set it only after the per-stage peaks of real runs are known, never above the runner's RAM.
CAP_ENV = "POLICY_GUARD_CAP_MB"
POLL_SECONDS = 0.5
#: A command that ended by SIGKILL without the guard having asked for it: the kernel's out-of-memory killer (`lake` reports its
#: child's signal as 128 + n, the shell's convention, so the code seen here is 137 as often as -9).
OOM_CODES = (-9, 137)
#: `lake build` does not forward a SIGKILLed `lean` child's code: its build job logs this line and `lake` itself exits 1 (Lake `Build/Actions.lean`);
#: only `lake env lean` and `lake exe` forward 137. Anchored on `error: ` at a line start, as Lake writes it.
_LEAN_KILLED = re.compile(r"^error: Lean exited with code 137\b", re.M)
#: A message Lean itself reported as an error: `error: <file>.lean:<line>:<col>: ...` (Lake's form). Text a submission prints (a `trace` tactic, a
#: multi-line message) can put a line `error: Lean exited with code 137` at a line start; a build that really lost its `lean` child to SIGKILL has
#: no such error, so a build with a genuine Lean error is a refusal of the policy, not an out-of-memory stop.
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
    except (ProcessLookupError, PermissionError):               # no such group any more (or only zombies, which macOS reports as EPERM)
        pass


#: `(ppid, pgid, state, started)` of every process, from /proc or one `ps` call. `started` identifies a process across pid reuse.
Table = Dict[int, Tuple[int, int, str, str]]


def _linux_table(proc: str = "/proc") -> Table:
    table: Table = {}
    for name in os.listdir(proc):
        if not name.isdigit():
            continue
        try:
            stat = Path(f"{proc}/{name}/stat").read_text()
            fields = stat[stat.rindex(")") + 2:].split()             # state ppid pgrp ... starttime (field 19 from `state`)
            table[int(name)] = (int(fields[1]), int(fields[2]), fields[0], fields[19] if len(fields) > 19 else "")
        except (OSError, ValueError, IndexError):
            continue
    return table


def _ps_table() -> Table:
    done = subprocess.run(["ps", "-A", "-o", "pid=,ppid=,pgid=,state=,lstart="], capture_output=True, text=True, timeout=20)
    table: Table = {}
    for line in done.stdout.splitlines():
        fields = line.split()
        if len(fields) >= 5 and all(f.isdigit() for f in fields[:3]):
            table[int(fields[0])] = (int(fields[1]), int(fields[2]), fields[3], " ".join(fields[4:]))
    if not table:
        raise OSError("ps returned no process table")
    return table


def process_table() -> Table:
    return _linux_table() if sys.platform.startswith("linux") else _ps_table()


def tree_of(table: Table, root: int) -> Dict[int, str]:
    """`{pid: started}` of the live processes of the command led by `root`: its group and every descendant of those."""
    members = _closure({pid: (row[0], row[1]) for pid, row in table.items()}, root) & set(table)
    members.discard(os.getpid())
    if root in table and table[root][1] != root:                    # the leader was reaped and its pid belongs to something else now
        members.discard(root)
    return {pid: table[pid][3] for pid in members if not table[pid][2].startswith("Z")}


def _signal(pids, number: int) -> None:
    for pid in pids:
        try:
            os.kill(pid, number)
        except (ProcessLookupError, PermissionError):
            pass


def reap(root: int, seen: Optional[Dict[int, str]] = None, *, attempts: int = 6, table=None) -> Tuple[List[int], str]:
    """Kill everything the command started and return `(survivors, how)`.

    The command's tree is read from the process table BEFORE anything is killed (once its parent is dead, a descendant that left the group can no longer
    be found), together with every process in `seen` (pids sampled earlier) whose start time still matches. Those processes and the group are stopped,
    the table is read again until nothing new appears (a stopped process forks nothing), and then all of them get SIGKILL. `how` is `complete`, or
    `group-only` when the process table cannot be read: then the group is killed and nothing can be said about processes outside it (`survivors` is
    empty). Never raises."""
    seen = seen or {}
    table = table or process_table
    frozen: Dict[int, str] = {}
    try:
        for _ in range(attempts):
            try:
                now = table()
            except Exception:                                        # noqa: BLE001  (no `ps`, no /proc: the group kill below is all that can be done)
                kill_group(root)
                _signal(frozen, signal.SIGKILL)
                return [], "group-only"
            found = {**tree_of(now, root), **{pid: started for pid, started in seen.items() if pid in now and now[pid][3] == started
                                             and not now[pid][2].startswith("Z") and pid != os.getpid()}}
            new = [pid for pid in found if pid not in frozen]
            if not new:
                break
            frozen.update(found)
            _signal(new, signal.SIGSTOP)
            try:
                os.killpg(root, signal.SIGSTOP)
            except (ProcessLookupError, PermissionError):
                pass
    finally:
        kill_group(root)                                             # always, whatever happened above
        _signal(frozen, signal.SIGKILL)
    victims: Dict[int, str] = {}
    for attempt in range(attempts):
        try:
            now = table()
        except Exception:                                            # noqa: BLE001
            return [], "group-only"
        victims = {pid: started for pid, started in {**tree_of(now, root), **{p: st for p, st in seen.items() if p in now and now[p][3] == st}}.items()
                   if not now[pid][2].startswith("Z") and pid != os.getpid()}
        if not victims:
            return [], "complete"
        _signal(victims, signal.SIGKILL)
        kill_group(root)
        time.sleep(0.02 * (attempt + 1))
    return sorted(victims), "complete"


def run(args: Sequence[str], *, cwd: Path, timeout: float, cap_bytes: Optional[int] = None, env: Optional[Dict[str, str]] = None,
        pass_fds: Sequence[int] = (), stdout_path: Optional[Path] = None, merge_stderr: bool = False,
        poll: float = POLL_SECONDS) -> Dict[str, Any]:
    """Run `args`; never raises for the command's own failure. The record: `returncode` (None when the guard ended the command),
    `outcome` (None, `memory` or `timeout`), `reason` (a `killed: ...` sentence in `scripts/memcap.py`'s words), `signal`, `stdout`,
    `stderr`, `seconds`, the observed peaks `peakRssMiB`, `peakSwapMiB`, `peakTotalMiB`, `peakProcesses` and `polls`, and the cleanup:
    `orphans` (pids that survived the final kill: normally none) and `cleanup` (`complete` or `group-only`).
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
    seen: Dict[int, str] = {}                                        # every process of the command's tree seen so far, with its start time
    previous: Dict[int, Any] = {}
    if threading.current_thread() is threading.main_thread():
        def _stopped(signum, frame):                                 # a cancelled job must not leave the command running
            reap(proc.pid, seen)
            raise SystemExit(128 + signum)
        for number in _STOP_SIGNALS:
            previous[number] = signal.signal(number, _stopped)
    survivors: List[int] = []
    how = "complete"
    try:
        while True:
            try:
                # sample often at first: a process that starts and leaves the group early must be seen before its parent is gone
                proc.wait(timeout=max(0.0, min(poll, 0.05 * 2 ** min(polls, 8), timeout - (time.monotonic() - started))))
                break
            except subprocess.TimeoutExpired:
                pass
            try:
                seen.update(tree_of(process_table(), proc.pid))
            except Exception:                                        # noqa: BLE001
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
                reap(proc.pid, seen)
                proc.wait()
                break
    finally:
        # Every way out: the command ended (stragglers), the limit above, an exception, SIGINT, SIGTERM or SIGHUP (SystemExit from the handler).
        survivors, how = reap(proc.pid, seen)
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
            "peakTotalMiB": peak["total"] // MIB, "peakProcesses": peak["procs"], "polls": polls, "orphans": survivors, "cleanup": how}
