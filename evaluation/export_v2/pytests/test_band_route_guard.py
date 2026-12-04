"""The band route's own ForShor `lake` commands (`intake_v2._guarded_lake`) run as the tree route's do: in a process group the guard ends whole,
under its memory cap. A stop on a limit is `Incomplete` (not a verdict on the policy); a command that ends by itself is returned unchanged.

No Lean runs: a fake `lake` on PATH starts a python grandchild standing in for `lean`.

Every test names the production change that would make it fail."""
import os
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest

EVAL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(EVAL))
sys.path.insert(0, str(EVAL.parent / "scripts"))

import intake_v2  # noqa: E402
from export_v2.attempt import exclusive_attempt  # noqa: E402
from tree_route import guard  # noqa: E402

GRANDCHILD = '''
import os, sys, time
open(os.environ["FAKE_PIDS"], "a").write(str(os.getpid()) + "\\n")
mode = os.environ["FAKE_MODE"]
print("grandchild output", flush=True)
if mode == "sleep":
    time.sleep(120)
elif mode == "kill":
    os.kill(os.getpid(), 9)
elif mode == "hog":
    keep = []
    for _ in range(60):
        block = bytearray(40 * 1024 * 1024)
        block[::4096] = b"x" * len(block[::4096])
        keep.append(block)
        time.sleep(0.2)
    time.sleep(60)
elif mode == "fail":
    print("error: proof failed", file=sys.stderr)
    sys.exit(1)
elif mode == "lake-oom":                       # real `lake build` with a SIGKILLed `lean`: this line, exit 1
    print("error: Lean exited with code 137", file=sys.stderr)
    sys.exit(1)
'''
# `lake` as Lake's `env`/`build` do: a child, waited for; its exit code is the child's.
LAKE = '''#!/bin/sh
"$FAKE_PY" "$FAKE_DIR/grandchild.py"
exit $?
'''


@pytest.fixture
def fake(tmp_path, monkeypatch):
    (tmp_path / "bin").mkdir()
    lake = tmp_path / "bin" / "lake"
    lake.write_text(LAKE)
    lake.chmod(lake.stat().st_mode | stat.S_IEXEC)
    (tmp_path / "grandchild.py").write_text(GRANDCHILD)
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}:{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_PY", sys.executable)
    monkeypatch.setenv("FAKE_DIR", str(tmp_path))
    monkeypatch.setenv("FAKE_PIDS", str(tmp_path / "pids"))

    def alive():
        pids = (tmp_path / "pids").read_text().split() if (tmp_path / "pids").exists() else []
        found = []
        for pid in map(int, pids):
            try:
                os.kill(pid, 0)
                found.append(pid)
            except ProcessLookupError:
                pass
        return found
    return tmp_path, monkeypatch.setenv, alive


def test_a_time_limit_ends_the_whole_group_and_frees_the_build_lock(fake):
    # Production change that would fail this: going back to subprocess.run(timeout=), which killed `lake` and left `lean` running, still holding
    # the build lock through its inherited descriptor (pass_fds) for the rest of the job.
    tmp, setenv, alive = fake
    setenv("FAKE_MODE", "sleep")
    lock = tmp / ".forshor-build.lock"
    with exclusive_attempt(lock) as fd:
        started = time.monotonic()
        with pytest.raises(intake_v2.Incomplete) as stop:
            intake_v2._guarded_lake(["lake", "build", "X"], tmp, 1.5, fd, tmp / "forshor.log", "ForShor's Lean build",
                                    "ForShor's Lean build reached its 2s time limit")
        assert time.monotonic() - started < 4
    time.sleep(0.3)
    assert stop.value.stage == "timeout" and "ForShor's Lean build reached its 2s time limit" in str(stop.value)
    assert alive() == []
    with exclusive_attempt(lock):                                    # an orphan holding the inherited descriptor would make this raise AttemptBusy
        pass


def test_a_command_killed_by_sigkill_is_an_unfinished_run_not_a_refusal(fake):
    # Production change that would fail this: reading the exit code only, which made an OOM-killed `lake build` `Refused("forshor", BUILD_FAILED ...)`.
    tmp, setenv, alive = fake
    setenv("FAKE_MODE", "kill")
    with exclusive_attempt(tmp / "l") as fd:
        with pytest.raises(intake_v2.Incomplete) as stop:
            intake_v2._guarded_lake(["lake", "exe", "X"], tmp, 30, fd, None, "ForShor's circuit extraction and checks", "unused")
    assert stop.value.stage == "memory" and "SIGKILL" in str(stop.value) and "not a verdict" in str(stop.value)
    assert stop.value.stage in intake_v2.INCOMPLETE_STAGES


@pytest.mark.parametrize("log", [True, False], ids=["build-log", "captured"])
def test_a_failed_lake_build_that_logs_its_lean_child_killed_is_an_unfinished_run(fake, log):
    # Production change that would fail this: reading only the exit code (real `lake build` exits 1 when the OOM killer takes its `lean`).
    tmp, setenv, alive = fake
    setenv("FAKE_MODE", "lake-oom")
    with exclusive_attempt(tmp / "l") as fd:
        with pytest.raises(intake_v2.Incomplete) as stop:
            intake_v2._guarded_lake(["lake", "build"], tmp, 30, fd, tmp / "b.log" if log else None, "ForShor's Lean build", "unused")
    assert stop.value.stage == "memory" and "code 137" in str(stop.value)
    setenv("FAKE_MODE", "fail")                                      # control: an ordinary failure stays a failure of the command
    with exclusive_attempt(tmp / "l") as fd:
        assert intake_v2._guarded_lake(["lake", "build"], tmp, 30, fd, tmp / "b2.log" if log else None, "x", "y").returncode == 1


def test_there_is_no_memory_cap_unless_the_operator_sets_one(fake, monkeypatch):
    # Production change that would fail this: a cap by default (a run that passed before could then stop), or the variable ignored.
    tmp, setenv, alive = fake
    seen = []
    real = guard.run
    monkeypatch.setattr(guard, "run", lambda *a, **k: (seen.append(k["cap_bytes"]), real(*a, **k))[1])
    setenv("FAKE_MODE", "quiet")
    monkeypatch.delenv(guard.CAP_ENV, raising=False)
    with exclusive_attempt(tmp / "l") as fd:
        intake_v2._guarded_lake(["lake", "build"], tmp, 30, fd, None, "x", "y")
        monkeypatch.setenv(guard.CAP_ENV, "4096")
        intake_v2._guarded_lake(["lake", "build"], tmp, 30, fd, None, "x", "y")
    assert seen == [None, 4096 << 20]


def test_the_memory_cap_applies_and_is_an_unfinished_run(fake, monkeypatch):
    # Production change that would fail this: the cap, once switched on (POLICY_GUARD_CAP_MB), not reaching ForShor's own build.
    tmp, setenv, alive = fake
    setenv("FAKE_MODE", "hog")
    monkeypatch.setenv(guard.CAP_ENV, "200")
    with exclusive_attempt(tmp / "l") as fd:
        with pytest.raises(intake_v2.Incomplete) as stop:
            intake_v2._guarded_lake(["lake", "build", "X"], tmp, 60, fd, tmp / "forshor.log", "ForShor's Lean build", "unused")
    time.sleep(0.3)
    assert stop.value.stage == "memory" and "killed: memory" in str(stop.value)
    assert alive() == []


@pytest.mark.parametrize("log", [True, False], ids=["build-log", "captured"])
def test_a_command_that_ends_by_itself_returns_what_subprocess_run_returned(fake, log):
    # Control. Production change that would fail this: any difference in the exit code, the text, or the bytes of the log file for a command
    # that hits no limit (ordinary success, and an ordinary failure that is still a refusal of the policy).
    tmp, setenv, alive = fake
    for mode in ("quiet", "fail"):
        setenv("FAKE_MODE", mode)
        expected = subprocess.run(["lake", "build"], cwd=tmp, capture_output=True, text=True)
        with exclusive_attempt(tmp / "l") as fd:
            got = intake_v2._guarded_lake(["lake", "build"], tmp, 30, fd, tmp / "got.log" if log else None, "x", "y")
        assert got.returncode == expected.returncode == (1 if mode == "fail" else 0)
        if log:
            merged = subprocess.run(["lake", "build"], cwd=tmp, stdout=subprocess.PIPE, stderr=subprocess.STDOUT).stdout
            assert (tmp / "got.log").read_bytes() == merged
        else:
            assert (got.stdout, got.stderr) == (expected.stdout, expected.stderr)
