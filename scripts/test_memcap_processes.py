#!/usr/bin/env python3
"""`memcap.py` and `memcap.run_group`: no command, and no process it started, outlives its supervisor.

Every test runs a fake command (a Python one-liner) that starts a grandchild and records its pid; after the supervisor ends,
the grandchild must be gone. No Lean, no real memory pressure.

Run: python3 -m pytest scripts/test_memcap_processes.py
"""
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import memcap  # noqa: E402

MEMCAP = ROOT / "scripts" / "memcap.py"

# A command that starts a grandchild (a long sleep), writes the grandchild's pid to argv[1], then sleeps itself.
PARENT = "import subprocess,sys,time;g=subprocess.Popen(['sleep','397']);open(sys.argv[1],'w').write(str(g.pid));time.sleep(397)"
# The same, but the grandchild leaves the session first (it is not in the command's group any more).
LEAVER = ("import subprocess,sys,time;"
          "g=subprocess.Popen(['sleep','398'],start_new_session=True);open(sys.argv[1],'w').write(str(g.pid));time.sleep(398)")


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    try:                                              # a zombie is dead for our purposes
        state = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
    except OSError:
        return True
    return bool(state) and not state.startswith("Z")


def gone(pid, within=8.0):
    deadline = time.monotonic() + within
    while time.monotonic() < deadline:
        if not alive(pid):
            return True
        time.sleep(0.05)
    return False


def wait_for_file(path, within=10.0):
    deadline = time.monotonic() + within
    while time.monotonic() < deadline:
        if path.exists() and path.read_text().strip():
            return int(path.read_text())
        time.sleep(0.05)
    raise AssertionError(f"{path} was never written")


@pytest.fixture
def pidfile(tmp_path):
    return tmp_path / "grandchild.pid"


@pytest.fixture(autouse=True)
def sweep_sleepers():
    yield
    for tag in ("397", "398", "399"):                  # nothing of these tests may leak, whatever failed
        subprocess.run(["pkill", "-f", f"^sleep {tag}$"], capture_output=True)


def run_memcap(args, command, **kw):
    return subprocess.run([sys.executable, str(MEMCAP), "--poll", "0.05", *args, "--", *command], capture_output=True, text=True, **kw)


def record(path):
    return json.loads(Path(path).read_text())


def test_a_timeout_kills_the_command_and_its_grandchild(tmp_path, pidfile):
    log = tmp_path / "m.json"
    done = run_memcap(["--timeout", "1", "--log", str(log)], [sys.executable, "-c", PARENT, str(pidfile)])
    assert done.returncode == 137
    rec = record(log)
    assert rec["outcome"].startswith("killed: timeout ") and memcap.limit_rejection(rec) == ("timeout", rec["outcome"])
    assert gone(int(pidfile.read_text()))


def test_a_timeout_kills_a_grandchild_that_left_the_session(tmp_path, pidfile):
    log = tmp_path / "m.json"
    run_memcap(["--timeout", "1", "--log", str(log)], [sys.executable, "-c", LEAVER, str(pidfile)])
    assert gone(int(pidfile.read_text())), "a descendant that left the group is still the command's child and is killed with it"


def test_the_memory_cap_kills_the_tree(tmp_path, pidfile):
    log = tmp_path / "m.json"
    done = run_memcap(["--cap-gb", "0.000001", "--timeout", "60", "--log", str(log)], [sys.executable, "-c", PARENT, str(pidfile)])
    rec = record(log)
    assert done.returncode == 137 and memcap.limit_rejection(rec)[0] == "memory", rec
    assert gone(int(pidfile.read_text()))


def test_sigterm_to_memcap_kills_the_tree_and_is_recorded(tmp_path, pidfile):
    log = tmp_path / "m.json"
    proc = subprocess.Popen([sys.executable, str(MEMCAP), "--poll", "0.05", "--log", str(log), "--timeout", "60", "--",
                             sys.executable, "-c", PARENT, str(pidfile)], stderr=subprocess.DEVNULL)
    grandchild = wait_for_file(pidfile)
    proc.send_signal(signal.SIGTERM)
    assert proc.wait(timeout=15) == 128 + signal.SIGTERM
    assert gone(grandchild)
    assert memcap.tool_failure(record(log)) and "signal" in record(log)["outcome"]


def test_sigint_to_memcap_kills_the_tree(tmp_path, pidfile):
    proc = subprocess.Popen([sys.executable, str(MEMCAP), "--poll", "0.05", "--timeout", "60", "--",
                             sys.executable, "-c", PARENT, str(pidfile)], stderr=subprocess.DEVNULL)
    grandchild = wait_for_file(pidfile)
    proc.send_signal(signal.SIGINT)
    proc.wait(timeout=15)
    assert gone(grandchild)


def test_sigkill_of_memcap_does_not_orphan_the_command(tmp_path, pidfile):
    """The watchdog notices the supervisor is gone (its pipe closes) and kills the session."""
    proc = subprocess.Popen([sys.executable, str(MEMCAP), "--poll", "0.05", "--timeout", "60", "--",
                             sys.executable, "-c", PARENT, str(pidfile)], stderr=subprocess.DEVNULL)
    grandchild = wait_for_file(pidfile)
    proc.kill()
    proc.wait()
    assert gone(grandchild), "killing memcap itself must not leave the command running"


def test_killing_the_group_of_a_harness_does_not_orphan_what_memcap_ran(tmp_path, pidfile):
    """The mirror kills the harness's process group when it times out: memcap is in that group, its command is not."""
    harness = subprocess.Popen([sys.executable, str(MEMCAP), "--poll", "0.05", "--timeout", "60", "--",
                                sys.executable, "-c", PARENT, str(pidfile)], stderr=subprocess.DEVNULL, start_new_session=True)
    grandchild = wait_for_file(pidfile)
    os.killpg(harness.pid, signal.SIGKILL)
    harness.wait()
    assert gone(grandchild)


def test_an_exception_while_supervising_kills_the_command(tmp_path, pidfile, monkeypatch):
    log = tmp_path / "m.json"

    def boom(pid):
        wait_for_file(pidfile)
        raise RuntimeError("sampling broke")
    monkeypatch.setattr(memcap, "tree", boom)
    with pytest.raises(SystemExit) as stop:
        memcap.main(["--poll", "0.05", "--timeout", "60", "--log", str(log), "--", sys.executable, "-c", PARENT, str(pidfile)])
    assert stop.value.code == 125
    assert memcap.tool_failure(record(log)) and "RuntimeError" in record(log)["outcome"]
    assert gone(int(pidfile.read_text()))


def test_a_process_table_that_cannot_be_read_fails_closed(tmp_path, pidfile, monkeypatch):
    """`ps` missing (or failing) for five polls in a row: the command is killed, not left running without a cap."""
    log = tmp_path / "m.json"

    real = memcap._rows

    def no_ps():
        if not pidfile.exists():            # let the command start its grandchild before the process table goes away
            return real()
        raise FileNotFoundError("ps")
    monkeypatch.setattr(memcap, "_rows", no_ps)
    with pytest.raises(SystemExit) as stop:
        memcap.main(["--poll", "0.01", "--timeout", "60", "--log", str(log), "--", sys.executable, "-c", PARENT, str(pidfile)])
    assert stop.value.code == 125
    reason = memcap.tool_failure(record(log))
    assert reason and "could not be sampled" in reason
    assert memcap.limit_rejection(record(log)) is None, "a supervision failure is not a limit"
    assert gone(int(pidfile.read_text()))


def test_a_transient_sampling_failure_is_survived(tmp_path, monkeypatch):
    log = tmp_path / "m.json"
    real, calls = memcap._rows, {"n": 0}

    def flaky():
        calls["n"] += 1
        if calls["n"] <= memcap.SAMPLE_FAILURES - 1:
            raise OSError("ps hiccup")
        return real()
    monkeypatch.setattr(memcap, "_rows", flaky)
    with pytest.raises(SystemExit) as stop:
        memcap.main(["--poll", "0.01", "--timeout", "60", "--log", str(log), "--", sys.executable, "-c", "import time;time.sleep(0.6)"])
    assert stop.value.code == 0 and record(log)["outcome"] == "finished"


def test_kill_all_of_a_group_that_is_already_gone_is_quiet():
    proc = subprocess.Popen(["true"], start_new_session=True)
    proc.wait()
    memcap.kill_all(proc.pid)                          # no such group: no exception
    memcap.kill_all(2 ** 22 + 12345)


def test_a_command_ended_by_an_outside_sigkill_is_a_memory_stop(tmp_path):
    log = tmp_path / "m.json"
    done = run_memcap(["--log", str(log)], ["sh", "-c", "kill -9 $$"])
    rec = record(log)
    assert done.returncode == 137 and memcap.limit_rejection(rec)[0] == "memory"
    assert "out-of-memory" in rec["outcome"]


def test_a_command_that_ends_by_itself_keeps_its_status(tmp_path):
    log = tmp_path / "m.json"
    ok, bad = tmp_path / "ok.json", tmp_path / "bad.json"
    assert run_memcap(["--log", str(ok)], ["sh", "-c", "exit 0"]).returncode == 0
    assert run_memcap(["--log", str(bad)], ["sh", "-c", "exit 3"]).returncode == 3
    assert record(ok)["outcome"] == "finished" == record(bad)["outcome"]
    assert memcap.limit_rejection(record(bad)) is None and memcap.tool_failure(record(bad)) is None


def test_a_missing_program_is_a_failed_start_not_a_hang(tmp_path):
    done = run_memcap(["--log", str(tmp_path / "m.json")], ["no-such-program-anywhere"])
    assert done.returncode == 127


def test_a_planted_module_in_the_working_directory_is_not_imported(tmp_path):
    (tmp_path / "select.py").write_text("raise SystemExit(99)\n")
    log = tmp_path / "m.json"
    done = subprocess.run([sys.executable, str(MEMCAP), "--log", str(log), "--", "true"], cwd=tmp_path, capture_output=True, text=True)
    assert done.returncode == 0 and record(log)["outcome"] == "finished"


# --- run_group ---------------------------------------------------------------------------------------------------

def test_run_group_returns_output_and_status():
    done = memcap.run_group([sys.executable, "-c", "import sys;print('out');print('err',file=sys.stderr);sys.exit(4)"], timeout=30)
    assert (done.returncode, done.stdout, done.stderr, done.outcome) == (4, "out\n", "err\n", None)


def test_run_group_timeout_kills_the_grandchild(pidfile):
    done = memcap.run_group([sys.executable, "-c", PARENT, str(pidfile)], timeout=1.5)
    assert done.outcome == "timeout"
    assert gone(int(pidfile.read_text()))


def test_run_group_kills_stragglers_of_a_command_that_returned(pidfile):
    done = memcap.run_group(["sh", "-c", "sleep 399 & echo $! > " + str(pidfile)], timeout=30)
    assert done.returncode == 0
    assert gone(int(pidfile.read_text())), "a background process of a finished command is not left behind"


def test_run_group_kills_the_command_when_waiting_raises(pidfile, monkeypatch):
    """An exception while waiting (here an unexpected one) still ends the whole session."""
    real_wait, state = subprocess.Popen.wait, {"raised": False}

    def failing(self, timeout=None):
        if not state["raised"]:
            wait_for_file(pidfile)
            state["raised"] = True
            raise RuntimeError("waiting broke")
        return real_wait(self, timeout)
    monkeypatch.setattr(subprocess.Popen, "wait", failing)
    with pytest.raises(RuntimeError):
        memcap.run_group([sys.executable, "-c", PARENT, str(pidfile)], timeout=30)
    monkeypatch.undo()
    assert gone(int(pidfile.read_text()))


def test_run_group_sigterm_kills_the_command(pidfile, tmp_path):
    runner = tmp_path / "runner.py"
    runner.write_text(f"import sys;sys.path.insert(0,{str(ROOT / 'scripts')!r});import memcap\n"
                      f"memcap.run_group([sys.executable,'-c',{PARENT!r},{str(pidfile)!r}],timeout=60)\n")
    proc = subprocess.Popen([sys.executable, str(runner)])
    grandchild = wait_for_file(pidfile)
    proc.send_signal(signal.SIGTERM)
    proc.wait(timeout=15)
    assert gone(grandchild)


def test_run_group_sigkill_of_the_caller_does_not_orphan_the_command(pidfile, tmp_path):
    runner = tmp_path / "runner.py"
    runner.write_text(f"import sys;sys.path.insert(0,{str(ROOT / 'scripts')!r});import memcap\n"
                      f"memcap.run_group([sys.executable,'-c',{PARENT!r},{str(pidfile)!r}],timeout=60)\n")
    proc = subprocess.Popen([sys.executable, str(runner)])
    grandchild = wait_for_file(pidfile)
    proc.kill()
    proc.wait()
    assert gone(grandchild)


def test_run_group_raises_for_a_missing_directory():
    with pytest.raises(OSError):
        memcap.run_group(["true"], cwd="/no/such/directory", timeout=5)
