#!/usr/bin/env python3
"""Run a command under a memory cap and a timeout (macOS or Linux).

    memcap.py --cap-gb 10 --timeout 1800 --log run.mem.json -- CMD ARGS...

Polls every second the whole process tree's resident plus swapped memory on Linux,
or `top -stats mem` (resident + compressed) on macOS, and kills the
tree when the sum exceeds the cap or the timeout passes. Writes peak memory,
wall time and outcome to --log. Exit code: the command's, or 137 if killed.
"""
import argparse, json, os, platform, re, signal, subprocess, sys, time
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


# --- the machine rule "no third Lean process", shared by the two policy checkers ----------------------------------
LEAN_SLOT_LIMIT = 2                      # do not start Lean while this many `lean` processes already run on the machine
SLOT_WAIT_ENV = "FORSHOR_LEAN_SLOT_WAIT"   # seconds one checker run may wait for a slot in all; "0" skips the rule
SLOT_WAIT_DEFAULT = 300.0                # below the 600 s outer mirror limit, so the slot message is the one reported
SLOT_BUSY = "another Lean process held the slot"


class LeanSlotBusy(Exception):
    """The slot wait ran out. Not a verdict on the policy: nothing was checked."""


def slot_wait_budget(env=None):
    """Seconds a checker run may spend waiting for a Lean slot, in total. Zero on a GitHub-hosted runner (a fresh VM runs
    nothing else, and an orphan `lean` of an earlier step must not stall the job), and when `FORSHOR_LEAN_SLOT_WAIT=0`."""
    env = os.environ if env is None else env
    if env.get("RUNNER_ENVIRONMENT") == "github-hosted":
        return 0.0
    try:
        return max(float(env[SLOT_WAIT_ENV]), 0.0)
    except (KeyError, ValueError):
        return SLOT_WAIT_DEFAULT


class LeanSlot:
    """Waits while `limit` or more `lean` processes run, for at most the budget in total over the run (it is reset by
    `reset()` at the start of one). `wait(stage_timeout)` returns the seconds spent waiting, so the caller can take them
    off the stage's own limit, or raises `LeanSlotBusy` once the budget (never more than the stage's limit) is used up."""

    def __init__(self, *, limit=LEAN_SLOT_LIMIT, poll=15.0, env=None, clock=time.monotonic, sleep=time.sleep):
        self.limit, self.poll, self.env, self.clock, self.sleep = limit, poll, env, clock, sleep
        self.waited = 0.0

    def reset(self):
        self.waited = 0.0

    def running(self):
        """The `lean` process ids, or None when `pgrep` cannot be run (then the rule cannot be enforced and is skipped)."""
        try:
            return subprocess.run(["pgrep", "-x", "lean"], capture_output=True, text=True).stdout.split()
        except OSError:
            return None

    def wait(self, stage_timeout=None):
        budget = slot_wait_budget(self.env)
        if stage_timeout is not None:
            budget = min(budget, float(stage_timeout))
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
    T - waited (at least 1), anything else is unchanged (the caller shortens its own `subprocess.run` limit)."""
    cmd = list(cmd)
    if waited and len(cmd) > 1 and Path(str(cmd[1])).name == "memcap.py" and "--timeout" in cmd:
        at = cmd.index("--timeout") + 1
        cmd[at] = str(max(int(float(cmd[at]) - waited), 1))
    return cmd


def tree(pid):
    out = subprocess.run(["ps", "-A", "-o", "pid=,ppid="], capture_output=True, text=True).stdout
    kids = {}
    for line in out.splitlines():
        p, pp = map(int, line.split())
        kids.setdefault(pp, []).append(p)
    seen, stack = [], [pid]
    while stack:
        p = stack.pop()
        seen.append(p)
        stack.extend(kids.get(p, []))
    return seen


def mem(pid):
    if sys.platform.startswith("linux"):
        try:
            status = Path(f"/proc/{pid}/status").read_text()
        except (FileNotFoundError, ProcessLookupError):
            return 0
        # Include swapped pages: RSS alone would evade the cap on small runners.
        return sum(int(kb) * 1024 for kb in re.findall(r"^(?:VmRSS|VmSwap):\s+(\d+)\s+kB", status, re.M))
    out = subprocess.run(["top", "-l", "1", "-pid", str(pid), "-stats", "mem"], capture_output=True, text=True).stdout
    vals = re.findall(r"^\s*([\d.]+)([BKMG])\+?-?\s*$", out, re.M)
    return int(float(vals[-1][0]) * UNITS[vals[-1][1]]) if vals else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cap-gb", type=float, default=10)
    ap.add_argument("--timeout", type=float, default=1800)
    ap.add_argument("--log")
    ap.add_argument("cmd", nargs=argparse.REMAINDER)
    a = ap.parse_args()
    cmd = a.cmd[1:] if a.cmd and a.cmd[0] == "--" else a.cmd
    cap = int(a.cap_gb * (1 << 30))
    t0 = time.monotonic()
    p = subprocess.Popen(cmd, start_new_session=True)
    peak, outcome = 0, None
    peak_process_count = 0
    while p.poll() is None:
        processes = tree(p.pid)
        total = sum(mem(q) for q in processes)
        if total > peak:
            peak_process_count = len(processes)
        peak = max(peak, total)
        if total > cap:
            outcome = f"killed: memory {total / (1 << 30):.2f} GB > cap {a.cap_gb} GB"
        elif time.monotonic() - t0 > a.timeout:
            outcome = f"killed: timeout {a.timeout} s"
        if outcome:
            os.killpg(p.pid, signal.SIGKILL)
            p.wait()
            break
        time.sleep(1)
    rc = 137 if outcome else p.returncode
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
    sys.exit(rc)


if __name__ == "__main__":
    main()
