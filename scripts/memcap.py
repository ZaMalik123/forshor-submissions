#!/usr/bin/env python3
"""Run a command under a memory cap and a timeout (macOS or Linux), and the Lean process rules the two policy checkers share.

    memcap.py --cap-gb 10 --timeout 1800 --log run.mem.json -- CMD ARGS...

Polls every second the whole process tree's resident plus swapped memory on Linux, or `top -stats mem` (resident +
compressed) on macOS, and kills the tree when the sum exceeds the cap or the timeout passes. Writes peak memory, wall
time and outcome to --log. Exit code: the command's, 137 if memcap killed it (or the system's out-of-memory killer did),
125 if memcap itself could not supervise it (the command is killed then: no command outlives its supervisor).

The `outcome` in the log is one of `finished`, `killed: memory ...`, `killed: timeout ...` or `failed: ...`. It is memcap's
own record of what it observed, never read out of the command's output.

No process of the command survives memcap on any exit path. The command runs in its own session behind a small
watchdog that holds a pipe to memcap: when memcap ends for any reason, SIGKILL included, the pipe closes and the watchdog
kills the whole session. memcap itself kills the session on a timeout, on the cap, on SIGTERM/SIGHUP/SIGINT, on an
exception, and when it cannot sample the process tree.

This module also holds what the two checkers share: the bounded wait for a free Lean slot (`LeanSlot`, parsed in one place by
`parse_slot_wait`), the one wall-clock deadline every Lean stage is cut from (`Deadline`), and `run_group`, which runs one
command the way memcap does but without a memory cap.
"""
import argparse, json, math, os, platform, re, select, signal, subprocess, sys, tempfile, threading, time
from pathlib import Path

UNITS = {"B": 1, "K": 1 << 10, "M": 1 << 20, "G": 1 << 30}


def limit_rejection(record):
    """Identify a guard termination from its record, never from compiler output."""
    if not isinstance(record, dict):
        return None
    outcome = record.get("outcome", "")
    for stage, prefix in (("memory", "killed: memory "), ("timeout", "killed: timeout ")):
        if isinstance(outcome, str) and outcome.startswith(prefix):
            return stage, outcome
    return None


def tool_failure(record):
    """The reason memcap could not supervise its command (`failed: ...`), from its record, or None. Not a verdict on the command."""
    outcome = record.get("outcome") if isinstance(record, dict) else None
    return outcome if isinstance(outcome, str) and outcome.startswith("failed: ") else None


#: The exit codes of a command that ended by SIGKILL that nobody here asked for: the system's out-of-memory killer
#: (`lake` reports its child's signal as 128 + n, so the code is 137 as often as -9).
OOM_CODES = (-9, 137)
#: `lake build` does not forward a SIGKILLed `lean` child's code: it logs this line and exits 1; only `lake env lean` and `lake exe` forward 137.
_LEAN_KILLED = re.compile(r"^error: Lean exited with code 137\b", re.M)
#: An error message Lean itself reported for a source file, in Lake's form (`error: F.lean:L:C: ...`) or Lean's own (`F.lean:L:C: error: ...`).
_LEAN_ERROR = re.compile(r"^(?:error: .+?\.lean:\d+:\d+:|.+?\.lean:\d+:\d+: error:)(?: (.*))?$")


def lean_error_lines(*texts):
    """The lines of `texts` that are error messages Lean reported for a source file."""
    return [line for text in texts for line in text.splitlines() if _LEAN_ERROR.match(line)]


def lean_error_messages(*texts):
    """The first line of the message of each error Lean reported for a source file (what follows the position)."""
    return [match.group(1) or "" for text in texts for line in text.splitlines() if (match := _LEAN_ERROR.match(line))]


def sigkill_code(returncode, *texts):
    """137 or -9 when a command ended by SIGKILL that nobody asked for (the system's out-of-memory killer): the command's own code, or, for a
    failed `lake build`, the line Lake logs for its killed `lean` child when no genuine Lean error is reported beside it. None otherwise."""
    if returncode in OOM_CODES:
        return returncode
    if returncode not in (None, 0) and any(_LEAN_KILLED.search(text) for text in texts) and not lean_error_lines(*texts):
        return 137
    return None


# --- what a stopped Lean command means -------------------------------------------------------------------------------
#: Lean's own wordings for stopping on a limit or being interrupted, as (pattern, class, label). Read only from the error messages Lean
#: reported for a source file (`lean_error_messages`), only where the message BEGINS with the wording (Lean's own limit errors do; a message
#: that merely quotes some text does not). The classes are the tree route's (`tree_route/classify.py`): Lean's memory message is a `memory`
#: limit; recursion depth and heartbeats are `deterministic` (the same input stops the same way, so retrying cannot help); an interruption is
#: a `tool` stop. An error message that is none of these is not a stop.
_LEAN_WORDINGS = (
    (re.compile(r"(?:\(kernel\) )?excessive memory consumption detected", re.I), "memory", "memory"),
    (re.compile(r"(?:\(kernel\) )?(?:maximum recursion depth has been reached|deep recursion detected)", re.I), "deterministic", "recursion depth"),
    (re.compile(r"(?:\(kernel\) )?(?:maximum number of heartbeats|\(deterministic\) timeout|deterministic timeout)", re.I), "deterministic", "heartbeat"),
    (re.compile(r"\(kernel\) interrupted", re.I), "tool", "interruption"),
)
#: Faults of the machine or the toolchain: an error message that says so, or a line of stderr, is a `tool` stop wherever it appears.
_ENVIRONMENT = re.compile(r"no space left on device|permission denied|failed to fetch|object file .* does not exist|unknown module prefix"
                          r"|unknown package|failed to read file|no such file or directory|INTERNAL PANIC|segmentation fault|bus error"
                          r"|cannot allocate memory|too many open files", re.I)
_STACK_OVERFLOW = re.compile(r"stack overflow", re.I)
DETAIL_TAIL = 3000


class LeanStop(Exception):
    """A Lean command ended in a way that is not a verdict on the policy. `kind`: `memory` or `timeout` (a limit), `tool` (the command or
    the runner failed; running again may help) or `deterministic` (the checker cannot finish and running the same policy again gives the same
    stop). `stage` names what stopped, `reason` says how, `detail` is the tail of the command's output."""

    def __init__(self, kind, stage, reason, detail=""):
        super().__init__(f"{kind} at {stage}: {reason}")
        self.kind, self.stage, self.reason, self.detail = kind, stage, reason, detail


def lean_limit(*texts):
    """`(class, label)` when a Lean error message in `texts` says Lean reached one of its limits (class `memory`, `deterministic`) or was
    interrupted (`tool`), else None. The classes are `_LEAN_WORDINGS`'s, in its order."""
    messages = lean_error_messages(*texts)
    for pattern, kind, label in _LEAN_WORDINGS:
        if any(pattern.match(message) for message in messages):
            return kind, label
    return None


def _died_by_signal(code):
    return code is not None and (code < 0 or code >= 128)


def lean_stop(process, doing):
    """The `LeanStop` for a finished command that did not succeed, or None when it failed with an error message Lean reported for a source
    file (a verdict on that file, for the caller to word). The order is the tree route's: the command's own exit status first (SIGKILL that
    nobody asked for is a memory stop); then Lean's own limit wordings in its error messages; then a fault of the machine or the toolchain
    (a tool stop); then, for a command that died of a signal, a stack overflow on stderr (deterministic) or the death itself (a tool stop).
    A failure that left no Lean error message at all (a crash, a missing toolchain, a full disk) is a tool failure, never a rejection."""
    if process.returncode == 0:
        return None
    out, err = process.stdout or "", process.stderr or ""
    tail = (err + out)[-DETAIL_TAIL:]
    killed = sigkill_code(process.returncode, out, err)
    if killed is not None:
        return LeanStop("memory", doing, f"memory limit (the command was killed with SIGKILL, code {killed}: the runner's out-of-memory killer) reached {doing}", tail)
    limit = lean_limit(out, err)
    if limit is not None:
        kind, label = limit
        if kind == "memory":
            return LeanStop("memory", doing, f"memory limit (Lean reached its memory limit) reached {doing}", tail)
        if kind == "deterministic":
            return LeanStop("deterministic", doing, f"Lean's {label} limit was reached {doing}", tail)
        return LeanStop("tool", doing, f"Lean was interrupted ({label}) {doing}", tail)
    if any(_ENVIRONMENT.search(message) for message in lean_error_messages(out, err)) or any(_ENVIRONMENT.search(line) for line in err.splitlines()):
        return LeanStop("tool", doing, f"the toolchain or the machine failed {doing}", tail)
    if _died_by_signal(process.returncode) and any(_STACK_OVERFLOW.search(line) for line in err.splitlines()):
        return LeanStop("deterministic", doing, f"Lean's stack limit was reached {doing}", tail)
    if not lean_error_lines(out, err):
        return LeanStop("tool", doing, f"{doing} ended with exit status {process.returncode} and no Lean error message", tail)
    return None


def exception_stop(error, doing="the checker"):
    """The `LeanStop` for a Python exception raised by the checker itself. The checker only reads the policy it was given, so the same policy raises the
    same exception again: `deterministic`, never a rejection. An operating-system error (a missing program, a full disk) is a `tool` failure, and
    running out of memory is a memory stop."""
    text = f"{type(error).__name__}: {error}"[:600]
    if isinstance(error, MemoryError):
        return LeanStop("memory", doing, f"memory limit (the checker itself ran out of memory) reached {doing}")
    if isinstance(error, (OSError, subprocess.SubprocessError)):
        return LeanStop("tool", doing, f"{doing} failed: {text}")
    return LeanStop("deterministic", doing, f"{doing} raised {text}")


def apply_stop(record, stop):
    """Write a `LeanStop` into a checker's record. A limit keeps the record shape consumers read (`verdict: rejected`, the stage `memory` or
    `timeout`) because the intake reads those two stages as resource stops; a tool or deterministic stop is `verdict: incomplete`."""
    if stop.kind in ("memory", "timeout"):
        record["verdict"] = "rejected"
        record["rejection"] = {"stage": stop.kind, "reason": stop.reason, "detail": stop.detail}
    else:
        record["verdict"] = "incomplete"
        record["incomplete"] = {"kind": stop.kind, "stage": stop.stage, "reason": stop.reason, "detail": stop.detail}


# --- the machine rule "no third Lean process", shared by the two policy checkers ----------------------------------
LEAN_SLOT_LIMIT = 2                      # do not start Lean while this many `lean` processes already run on the machine
SLOT_WAIT_ENV = "FORSHOR_LEAN_SLOT_WAIT"   # seconds one checker run may wait for a slot in all; "0" skips the rule
SLOT_WAIT_DEFAULT = 300.0                # below the 600 s outer mirror limit, so the slot message is the one reported
SLOT_WAIT_MAX = 3600.0                   # the longest wait any setting can ask for
SLOT_BUSY = "another Lean process held the slot"


class LeanSlotBusy(Exception):
    """The slot wait ran out. Not a verdict on the policy: nothing was checked."""


def parse_slot_wait(value):
    """Seconds a run may wait for a Lean slot, from the text of `FORSHOR_LEAN_SLOT_WAIT`. The one parser of that setting.

    A number of seconds, at most `SLOT_WAIT_MAX` (a larger one is that maximum). `0` or a negative number switches the rule off (no wait).
    Unset, empty, not a number, not plain ASCII, `nan`, `inf` and `-inf` are not settings: they give `SLOT_WAIT_DEFAULT`, so no value can
    make a run wait without bound."""
    if value is None or not isinstance(value, str) or not value.strip() or not value.isascii():
        return SLOT_WAIT_DEFAULT
    try:
        seconds = float(value)
    except ValueError:
        return SLOT_WAIT_DEFAULT
    if not math.isfinite(seconds):
        return SLOT_WAIT_DEFAULT
    return min(max(seconds, 0.0), SLOT_WAIT_MAX)


def slot_wait_budget(env=None):
    """Seconds a checker run may spend waiting for a Lean slot, in total. Zero on a GitHub-hosted runner (a fresh VM runs
    nothing else, and an orphan `lean` of an earlier step must not stall the job), and when `FORSHOR_LEAN_SLOT_WAIT` is zero or negative."""
    env = os.environ if env is None else env
    if env.get("RUNNER_ENVIRONMENT") == "github-hosted":
        return 0.0
    return parse_slot_wait(env.get(SLOT_WAIT_ENV))


class LeanSlot:
    """Waits while `limit` or more `lean` processes run, for at most the budget in total over the run (it is reset by
    `reset()` at the start of one). `wait(stage_timeout)` returns the seconds spent waiting, so the caller can take them
    off the stage's own limit, or raises `LeanSlotBusy` once the budget (never more than the stage's limit, nor than what is left of
    the deadline) is used up."""

    def __init__(self, *, limit=LEAN_SLOT_LIMIT, poll=15.0, env=None, clock=time.monotonic, sleep=time.sleep):
        self.limit, self.poll, self.env, self.clock, self.sleep = limit, poll, env, clock, sleep
        self.waited = 0.0

    def reset(self):
        self.waited = 0.0

    def running(self):
        """The `lean` process ids, or None when `pgrep` cannot be run (then the rule cannot be enforced and is skipped)."""
        try:
            return subprocess.run(["pgrep", "-x", "lean"], capture_output=True, text=True, timeout=30).stdout.split()
        except (OSError, subprocess.SubprocessError):
            return None

    def wait(self, stage_timeout=None, deadline=None):
        budget = slot_wait_budget(self.env)
        for bound in (stage_timeout, None if deadline is None else deadline.remaining()):
            if bound is None:
                continue
            bound = float(bound)
            budget = min(budget, 0.0 if math.isnan(bound) else bound)       # a bound that is not a number allows no wait; infinity is no bound
        if budget <= 0:
            return 0.0
        started = self.clock()
        while True:
            pids = self.running()
            elapsed = self.clock() - started
            if pids is None or len(pids) < self.limit:
                self.waited += elapsed
                return elapsed
            left = budget - self.waited - elapsed
            if left <= 0:
                self.waited += elapsed
                raise LeanSlotBusy(f"{SLOT_BUSY}: {len(pids)} `lean` processes were running (limit {self.limit}) after "
                                   f"{self.waited:.0f}s of the {budget:.0f}s slot wait, so nothing was checked; this is not a "
                                   f"verdict on the policy. Close other Lean users (an editor's Lean server counts) and run "
                                   f"it again, or set {SLOT_WAIT_ENV}=0 to start anyway")
            self.sleep(min(self.poll, left))


def charge_wait(cmd, waited):
    """`cmd` with the seconds spent waiting for a slot taken off its own time limit: `memcap.py ... --timeout T` gets
    T - waited (at least 1), anything else is unchanged (the caller shortens its own limit)."""
    cmd = list(cmd)
    if waited and len(cmd) > 1 and Path(str(cmd[1])).name == "memcap.py" and "--timeout" in cmd:
        at = cmd.index("--timeout") + 1
        cmd[at] = str(max(int(float(cmd[at]) - waited), 1))
    return cmd


# --- one deadline for all the Lean work of a run -------------------------------------------------------------------
JOB_STARTED_ENV = "JOB_STARTED_AT"       # epoch seconds at which the verification job started (the workflow's first step)
JOB_DEADLINE_ENV = "POLICY_JOB_DEADLINE"  # epoch seconds by which all Lean work must be over; wins over the one derived from the start
JOB_LIMIT_ENV = "POLICY_JOB_LIMIT_S"
JOB_RESERVE_ENV = "POLICY_REPORT_RESERVE_S"
JOB_LIMIT_S = 5400.0                     # the verification job's time limit (90 minutes)
REPORT_RESERVE_S = 420.0                 # kept for the steps after Lean: the result, the diagnostics, the upload
MIN_STAGE_SECONDS = 60.0                 # a Lean stage is not started with less than this left


class StageBudgetExhausted(Exception):
    """A stage would start with less time left than it needs. A time limit, not a verdict on the policy."""

    def __init__(self, stage, left, minimum):
        self.stage, self.left, self.minimum = stage, left, minimum
        super().__init__(f"{stage} was not started: {max(left, 0):.0f} s were left of the job's time budget "
                         f"(a stage needs at least {minimum:g} s)")


def _finite(text):
    """A finite float from text (an environment value), or None."""
    if not isinstance(text, str) or not text.strip() or not text.isascii():
        return None
    try:
        value = float(text)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


class Deadline:
    """The time by which every Lean stage of a run must be over: the job's start plus its limit minus a reserve for reporting. Every
    wall-clock limit (a build, an executable, the mirror, a retry, a slot wait, each Lean call) is cut from it with `cap`, so no stage
    can outlive the job, and a stage that would start with too little left raises `StageBudgetExhausted` naming itself.

    `end` is a value of `clock` (default `time.monotonic`), or None for no deadline (a local run, where only each stage's own limit applies)."""

    def __init__(self, end=None, *, clock=time.monotonic):
        self.end, self.clock = end, clock

    @classmethod
    def from_env(cls, env=None, *, stage_timeout=None, clock=time.monotonic, wall=time.time):
        """The deadline the environment gives: `POLICY_JOB_DEADLINE` (epoch seconds), else `JOB_STARTED_AT` plus `POLICY_JOB_LIMIT_S`
        (default 5400) minus `POLICY_REPORT_RESERVE_S` (default 420). A value that is not a finite number is ignored. With neither, and a
        `stage_timeout` (the Lean budget the job computed), the deadline is that long from now; with nothing at all there is none."""
        env = os.environ if env is None else env
        now_wall, now = wall(), clock()
        stated = _finite(env.get(JOB_DEADLINE_ENV))
        if stated is not None:
            return cls(now + (stated - now_wall), clock=clock)
        started = _finite(env.get(JOB_STARTED_ENV))
        if started is not None and started > 0:
            limit = _finite(env.get(JOB_LIMIT_ENV))
            reserve = _finite(env.get(JOB_RESERVE_ENV))
            limit = JOB_LIMIT_S if limit is None or limit <= 0 else limit
            reserve = REPORT_RESERVE_S if reserve is None or reserve < 0 else reserve
            started = min(started, now_wall)                    # a start in the future is the present
            return cls(now + (started + limit - reserve - now_wall), clock=clock)
        if stage_timeout is not None and math.isfinite(float(stage_timeout)) and float(stage_timeout) > 0:
            return cls(now + float(stage_timeout), clock=clock)
        return cls(None, clock=clock)

    def remaining(self):
        """Seconds left (infinity when there is no deadline; negative once it has passed)."""
        return math.inf if self.end is None else self.end - self.clock()

    def epoch(self, wall=time.time):
        """The deadline as epoch seconds (what `POLICY_JOB_DEADLINE` carries to a child process), or None."""
        return None if self.end is None else wall() + self.remaining()

    def cap(self, stage, wanted=None, minimum=MIN_STAGE_SECONDS):
        """The seconds a stage may run: `wanted` (its own limit, if any) cut to what is left. Raises `StageBudgetExhausted` when less
        than `minimum` is left. Always finite when `wanted` is."""
        left = self.remaining()
        if left < minimum:
            raise StageBudgetExhausted(stage, left, minimum)
        if wanted is None or not math.isfinite(float(wanted)):
            return left
        return min(float(wanted), left)


# --- processes: no command outlives its supervisor ---------------------------------------------------------------
#: Runs a command as the leader's child of a new session and kills the whole session when the pipe to the supervisor closes (the
#: supervisor ended, SIGKILL included) or when it is itself signalled. Its exit status is the command's (128 + n for a signal).
_WATCHDOG = r"""
import os, select, signal, subprocess, sys
fd = int(sys.argv[1])
def die(signum=None, frame=None):
    try:
        os.killpg(os.getpgrp(), signal.SIGKILL)
    except OSError:
        pass
    os._exit(137)
for number in (signal.SIGTERM, signal.SIGHUP):
    signal.signal(number, die)
try:
    child = subprocess.Popen(sys.argv[2:])
except OSError as error:
    sys.stderr.write("cannot run " + repr(sys.argv[2:3]) + ": " + str(error) + "\n")
    sys.exit(127)
while True:
    try:
        ready = select.select([fd], [], [], 0.1)[0]
    except InterruptedError:
        ready = []
    if ready:
        try:
            data = os.read(fd, 64)
        except OSError:
            data = b""
        if not data:
            die()
    code = child.poll()
    if code is not None:
        sys.exit(code if code >= 0 else 128 - code)
"""
STOP_SIGNALS = tuple(s for s in (signal.SIGTERM, getattr(signal, "SIGHUP", None), signal.SIGINT) if s is not None)
SAMPLE_FAILURES = 5          # consecutive polls without a process-tree sample after which the command is killed


def _spawn(cmd, cwd=None, env=None, stdout=None, stderr=None):
    """Start `cmd` behind the watchdog in a new session. Returns `(process, write_end)`: keep `write_end` open for as long as the command may run."""
    read_end, write_end = os.pipe()
    try:
        proc = subprocess.Popen([sys.executable, "-I", "-c", _WATCHDOG, str(read_end), *map(str, cmd)], cwd=cwd, env=env, stdout=stdout, stderr=stderr,
                                pass_fds=(read_end,), start_new_session=True)
    except BaseException:
        os.close(write_end)
        raise
    finally:
        os.close(read_end)
    return proc, write_end


def _rows():
    """`{pid: (ppid, pgid)}` of every process: from /proc on Linux, else one `ps` call. Raises OSError, ValueError or SubprocessError when neither works."""
    rows = {}
    if sys.platform.startswith("linux") and Path("/proc/self/stat").exists():
        for name in os.listdir("/proc"):
            if name.isdigit():
                try:
                    stat = Path(f"/proc/{name}/stat").read_text()
                    fields = stat[stat.rindex(")") + 2:].split()
                    rows[int(name)] = (int(fields[1]), int(fields[2]))
                except (OSError, ValueError, IndexError):
                    continue
        return rows
    out = subprocess.run(["ps", "-A", "-o", "pid=,ppid=,pgid="], capture_output=True, text=True, timeout=30, check=True).stdout
    for line in out.splitlines():
        if line.strip():
            pid, ppid, pgid = map(int, line.split())
            rows[pid] = (ppid, pgid)
    return rows


def _closure(rows, root):
    """The group led by `root` and every descendant of its members (a process that left the group is still its parent's child)."""
    members = {pid for pid, (_, pgrp) in rows.items() if pgrp == root} | {root}
    grew = True
    while grew:
        grew = False
        for pid, (ppid, _) in rows.items():
            if ppid in members and pid not in members:
                members.add(pid)
                grew = True
    return members


def tree(pid):
    return sorted(_closure(_rows(), pid))


def kill_all(root):
    """SIGKILL the session led by `root` and, when the process table can be read, every descendant that left it. A group that is already gone is not an error."""
    try:
        members = _closure(_rows(), root) - {root, os.getpid()}
    except (OSError, ValueError, subprocess.SubprocessError):
        members = set()                                   # the group kill below does not need the table
    for pid in members:
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
    try:
        os.killpg(root, signal.SIGKILL)
    except ProcessLookupError:
        pass
    except PermissionError:                               # a group of zombies: macOS reports that instead of ESRCH
        pass


class Stopped(BaseException):
    """The supervisor was signalled (SIGTERM, SIGHUP, SIGINT)."""

    def __init__(self, signum):
        super().__init__(signum)
        self.signum = signum


def _stop_handlers():
    """Make the stop signals raise `Stopped` in the main thread; returns the function that restores the previous handlers."""
    previous = {}
    if threading.current_thread() is threading.main_thread():
        def raise_stopped(signum, frame):
            raise Stopped(signum)
        for number in STOP_SIGNALS:
            previous[number] = signal.signal(number, raise_stopped)

    def restore():
        for number, handler in previous.items():
            signal.signal(number, signal.SIG_DFL if handler is None else handler)
    return restore


def run_group(cmd, *, cwd=None, timeout, env=None):
    """Run `cmd` (text output) in its own session under a wall-clock limit, as `subprocess.run(timeout=)` should: no process of the command
    survives this call on any exit path (the limit, an exception, SIGTERM/SIGHUP/SIGINT here, a SIGKILL of this process). Returns a
    `CompletedProcess` with an `outcome` attribute: None, or `"timeout"` when the limit ended the command (its returncode is then -9
    and means nothing). Raises what starting the command raises (a missing program, a bad directory)."""
    started = time.monotonic()
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        proc, write_end = _spawn(cmd, cwd, env, out, err)
        restore = _stop_handlers()
        outcome = None
        try:
            try:
                proc.wait(timeout=max(float(timeout), 0.0))
            except subprocess.TimeoutExpired:
                outcome = "timeout"
        except Stopped as stopped:
            kill_all(proc.pid)
            proc.wait()
            raise SystemExit(128 + stopped.signum) from None
        finally:
            kill_all(proc.pid)                           # stragglers of a finished command, the limit, or an exception
            proc.wait()
            os.close(write_end)
            restore()
        texts = []
        for handle in (out, err):
            handle.seek(0)
            texts.append(handle.read().decode("utf-8", "replace").replace("\r\n", "\n").replace("\r", "\n"))
    done = subprocess.CompletedProcess(list(cmd), proc.returncode, texts[0], texts[1])
    done.outcome, done.seconds = outcome, round(time.monotonic() - started, 2)
    return done


def mem(pid):
    if sys.platform.startswith("linux"):
        try:
            status = Path(f"/proc/{pid}/status").read_text()
        except (FileNotFoundError, ProcessLookupError):
            return 0
        # Include swapped pages: RSS alone would evade the cap on small runners.
        return sum(int(kb) * 1024 for kb in re.findall(r"^(?:VmRSS|VmSwap):\s+(\d+)\s+kB", status, re.M))
    out = subprocess.run(["top", "-l", "1", "-pid", str(pid), "-stats", "mem"], capture_output=True, text=True, timeout=60).stdout
    vals = re.findall(r"^\s*([\d.]+)([BKMG])\+?-?\s*$", out, re.M)
    return int(float(vals[-1][0]) * UNITS[vals[-1][1]]) if vals else 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--cap-gb", type=float, default=10)
    ap.add_argument("--timeout", type=float, default=1800)
    ap.add_argument("--log")
    ap.add_argument("--poll", type=float, default=1.0, help=argparse.SUPPRESS)
    ap.add_argument("cmd", nargs=argparse.REMAINDER)
    a = ap.parse_args(argv)
    cmd = a.cmd[1:] if a.cmd and a.cmd[0] == "--" else a.cmd
    if not cmd:
        ap.error("no command")
    if not math.isfinite(a.timeout) or not math.isfinite(a.cap_gb):
        ap.error("--timeout and --cap-gb must be finite numbers")
    cap = int(a.cap_gb * (1 << 30))
    t0 = time.monotonic()
    proc, write_end = _spawn(cmd)
    restore = _stop_handlers()
    peak, outcome, stopped_by = 0, None, None
    peak_process_count = 0
    misses = 0
    try:
        while proc.poll() is None:
            if time.monotonic() - t0 > a.timeout:
                outcome = f"killed: timeout {a.timeout} s"
                break
            try:
                processes = tree(proc.pid)
                total = sum(mem(q) for q in processes)
                misses = 0
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                misses += 1
                if misses >= SAMPLE_FAILURES:                 # no process table, no cap: stop rather than run unsupervised
                    outcome = f"failed: the process tree could not be sampled ({type(error).__name__}: {error}); the command was killed"
                    break
                time.sleep(a.poll)
                continue
            if total > peak:
                peak_process_count = len(processes)
            peak = max(peak, total)
            if total > cap:
                outcome = f"killed: memory {total / (1 << 30):.2f} GB > cap {a.cap_gb} GB"
                break
            time.sleep(a.poll)
    except Stopped as stopped:
        stopped_by = stopped.signum
        outcome = f"failed: memcap was stopped by signal {stopped.signum}; the command was killed"
    except BaseException as error:                            # whatever else: no command outlives its supervisor
        outcome = f"failed: memcap raised {type(error).__name__}: {error}; the command was killed"
    finally:
        kill_all(proc.pid)                                    # a killed command, stragglers of a finished one, or an error
        proc.wait()
        os.close(write_end)
        restore()
    if outcome is None and proc.returncode == 137:            # SIGKILL from outside: the system's out-of-memory killer
        outcome = "killed: memory SIGKILL from outside (exit 137: the system's out-of-memory killer)"
    if outcome is None:
        rc = proc.returncode
    elif outcome.startswith("failed: "):
        rc = 125
    else:
        rc = 137
    rec = {"cmd": cmd, "exit": rc, "outcome": outcome or "finished", "peak_gb": round(peak / (1 << 30), 2),
           "seconds": round(time.monotonic() - t0, 1), "cap_gb": a.cap_gb,
           "platform": sys.platform, "architecture": platform.machine(),
           "memory_metric": "sum(VmRSS + VmSwap)" if sys.platform.startswith("linux") else "sum(top mem: resident + compressed)",
           "memory_unit": "GiB", "peak_process_count": peak_process_count}
    if sys.platform.startswith("linux"):
        try:
            host = Path("/proc/meminfo").read_text()
            rec["host_memory_gb"] = round(int(re.search(r"^MemTotal:\s+(\d+)\s+kB", host, re.M).group(1)) / (1 << 20), 2)
        except (OSError, AttributeError):
            pass  # Diagnostics must not change the command's result.
    if a.log:
        with open(a.log, "w") as f:
            json.dump(rec, f)
    print(json.dumps(rec), file=sys.stderr)
    sys.exit(128 + stopped_by if stopped_by else rc)


if __name__ == "__main__":
    main()
