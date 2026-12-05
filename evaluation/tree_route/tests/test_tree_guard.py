"""The process-group guard under every Lean command of the tree route (`tree_route.guard`), and the limit stops `verify` builds on it.

No Lean runs here: a fake `lake` on PATH starts a python grandchild standing in for `lean`, as `lake env lean` does."""
import os
import re
import signal
import stat
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tree_route import classify, guard, verify  # noqa: E402


def limit_of(record, source="json"):
    """`(kind, sentence)` when the record is a limit stop, else None."""
    outcome = classify.judge(record, source=source, files=())
    return (outcome.kind, outcome.what) if outcome is not None and outcome.fault == classify.LIMIT else None

FAKE_LEAN = '''
import os, sys, time, json
mode = os.environ["FAKE_MODE"]
open(os.environ["FAKE_PIDS"], "a").write(str(os.getpid()) + "\\n")
print(json.dumps({"severity": "information", "data": "'X' depends on axioms: [propext]"}), flush=True)
if mode == "sleep":
    time.sleep(120)
elif mode == "hog":
    keep = []
    for _ in range(60):
        block = bytearray(40 * 1024 * 1024)
        block[::4096] = b"x" * len(block[::4096])
        keep.append(block)
        time.sleep(0.2)
    time.sleep(60)
elif mode == "oom":
    os.kill(os.getpid(), 9)
'''
# `lake env lean ARGS`: spawn the grandchild and wait for it (Lake's `env` is a spawn and a wait); anything else runs it directly.
FAKE_LAKE = '''#!/bin/sh
case "$1" in env) shift; shift; "$FAKE_PY" "$FAKE_DIR/fakelean.py" "$@"; exit $? ;; *) "$FAKE_PY" "$FAKE_DIR/fakelean.py" "$@"; exit $? ;; esac
'''


@pytest.fixture
def fake(tmp_path, monkeypatch):
    (tmp_path / "bin").mkdir()
    lake = tmp_path / "bin" / "lake"
    lake.write_text(FAKE_LAKE)
    lake.chmod(lake.stat().st_mode | stat.S_IEXEC)
    (tmp_path / "fakelean.py").write_text(FAKE_LEAN)
    (tmp_path / "tree").mkdir()
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}:{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_PY", sys.executable)
    monkeypatch.setenv("FAKE_DIR", str(tmp_path))
    monkeypatch.setenv("FAKE_PIDS", str(tmp_path / "pids"))

    def mode(name):
        monkeypatch.setenv("FAKE_MODE", name)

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
    return tmp_path, mode, alive


def test_a_timeout_ends_the_whole_process_group(fake):
    tmp, mode, alive = fake
    mode("sleep")
    lake = verify.Lake(tmp / "tree", 1.5)
    started = time.monotonic()
    record = lake.lean(tmp / "x.lean", tmp / "log.json")
    took = time.monotonic() - started
    time.sleep(0.3)
    assert record["returncode"] is None and limit_of(record)[0] == "timeout"
    assert took < 9, f"returned after {took:.1f} s"
    assert alive() == [], "the grandchild lean outlived the timeout"


def test_the_5s_minimum_slice_and_the_lean_limit_are_exactly_as_before(fake):
    """Control (nothing about which runs pass changes): a stage that starts after the budget is spent still gets its 5 s, as `subprocess.run(timeout=max(5, ...))`
    gave it, and Lean's `-M` is the base value."""
    tmp, mode, alive = fake
    mode("quick")
    spent = verify.Lake(tmp / "tree", -100.0)
    assert spent.remaining() == 5.0 and verify.Lake(tmp / "tree", 600).remaining() > 5.0
    record = spent.lean(tmp / "x.lean", tmp / "log.json")                 # runs, and finishes, although the deadline has passed
    assert record["returncode"] == 0 and limit_of(record) is None
    assert verify.MEMORY_MB == 16384 and "16384" in record["args"]


def test_a_memory_cap_kills_the_group_and_is_named_memory(fake):
    tmp, mode, alive = fake
    mode("hog")
    lake = verify.Lake(tmp / "tree", 60, cap_mb=200)
    record = lake.lean(tmp / "x.lean", tmp / "log.json")
    time.sleep(0.3)
    kind, sentence = limit_of(record)
    assert kind == "memory" and "memory limit" in sentence and "killed: memory" in sentence
    assert re.search(r"killed: memory \d+ MiB > cap 200 MiB", sentence), sentence      # MiB, not a GiB figure labelled GB
    assert record["peakTotalMiB"] >= 150 and record["seconds"] < 30
    assert alive() == []


@pytest.mark.parametrize("code", [137, -9])
def test_an_oom_kill_without_a_message_is_memory_not_a_refusal(code):
    kind, sentence = limit_of({"returncode": code, "stdout": "", "stderr": "", "seconds": 5.0})
    assert kind == "memory" and "out-of-memory killer" in sentence


def test_a_signalled_child_is_seen_by_the_guard_as_a_kill_not_a_limit_it_asked_for(fake):
    tmp, mode, alive = fake
    mode("oom")                                                    # the fake lean kills itself with SIGKILL, as the OOM killer would
    record = verify.Lake(tmp / "tree", 30).lean(tmp / "x.lean", tmp / "log.json")
    assert record["outcome"] is None and record["returncode"] in (-9, 137), record["returncode"]
    assert limit_of(record)[0] == "memory"


def test_sigkill_code_reads_the_exit_code_and_the_line_real_lake_build_logs_for_its_killed_lean():
    kill = "error: Lean exited with code 137\nerror: build failed\n"
    assert guard.sigkill_code(137) == 137 and guard.sigkill_code(-9) == -9
    assert guard.sigkill_code(1, "", kill) == 137 and guard.sigkill_code(1, kill) == 137
    assert guard.sigkill_code(1, "compiling\n" + kill) == 137
    assert guard.sigkill_code(None, kill) is None and guard.sigkill_code(0, kill) is None
    for text in ("error: Lean exited with code 1", "warning: error: Lean exited with code 137", "Lean exited with code 137", "error: Lean exited with code 1370"):
        assert guard.sigkill_code(1, text) is None, text
    assert limit_of({"returncode": 1, "stdout": kill, "stderr": ""}, source="build")[0] == "memory"
    assert limit_of({"returncode": 1, "stdout": kill, "stderr": ""}, source="json") is None, "only `lake build` logs that line for its killed child"


def test_a_printed_line_cannot_turn_a_real_lean_error_into_an_out_of_memory_stop():
    """Real Lake: a submission's `trace` message can contain a line `error: Lean exited with code 137` at a line start while the build fails on a
    genuine Lean error (`error: <file>.lean:<l>:<c>: ...`); that is a refusal of the policy. The line Lake writes for a SIGKILLed child has no such error."""
    spoof = ("trace: .> lean ...\nerror: ForShor/X.lean:3:2: Tactic `decide` proved that the proposition\n  1 = 2\nis false\n"
             "info: ForShor/X.lean:2:2: hello\nerror: Lean exited with code 137\nSome required targets logged failures:\n- X\n")
    real = "trace: .> lean ...\nerror: Lean exited with code 137\nSome required targets logged failures:\n- X\n"
    assert guard.sigkill_code(1, spoof) is None and guard.sigkill_code(1, real) == 137
    assert guard.sigkill_code(1, "", real, spoof) is None          # any text with a genuine error: a refusal (the band route also passes the log)
    assert guard.sigkill_code(137, spoof) == 137                   # the command's own exit code is still the OOM killer's
    assert limit_of({"returncode": 1, "stdout": spoof, "stderr": ""}, source="build") is None


def test_a_plain_failure_and_a_clean_run_are_not_limits():
    assert limit_of({"returncode": 1, "stdout": "error: x", "stderr": "", "seconds": 1.0}) is None
    assert limit_of({"returncode": 0, "stdout": "", "stderr": "", "seconds": 1.0}) is None
    assert limit_of({"returncode": -11, "stdout": "", "stderr": "", "seconds": 1.0}) is None      # a crash is still what it was


def test_a_printed_memory_message_is_not_a_limit_but_a_bare_timeout_is():
    """A limit is read from the process record (the guard, the exit status), never from a phrase in the output."""
    assert limit_of({"returncode": 1, "stdout": "(kernel) excessive memory consumption detected", "stderr": ""}) is None
    assert limit_of({"returncode": 1, "stdout": "", "stderr": "excessive memory consumption detected"}) is None
    assert limit_of({"returncode": None, "stdout": "", "stderr": ""}) == ("timeout", "time limit")


def test_a_command_that_ends_by_itself_returns_what_subprocess_run_returned(tmp_path):
    """Control: no limit is hit, so the record is the command's own."""
    argv = [sys.executable, "-c", "import sys; print('out\\r\\nline2'); print('err', file=sys.stderr); sys.exit(3)"]
    expected = subprocess.run(argv, capture_output=True, text=True)
    got = guard.run(argv, cwd=tmp_path, timeout=30)
    assert (got["returncode"], got["stdout"], got["stderr"]) == (expected.returncode, expected.stdout, expected.stderr)
    assert got["outcome"] is None and got["signal"] is None and got["reason"] is None


def test_a_straggler_left_behind_by_a_finished_command_is_killed(tmp_path):
    marker = tmp_path / "pid"
    argv = ["sh", "-c", f"{sys.executable} -c \"import os,time; open('{marker}','w').write(str(os.getpid())); time.sleep(60)\" & sleep 0.5"]
    got = guard.run(argv, cwd=tmp_path, timeout=30)
    time.sleep(0.3)
    assert got["returncode"] == 0
    with pytest.raises(ProcessLookupError):
        os.kill(int(marker.read_text()), 0)


def test_sigterm_of_the_verifier_kills_the_group(tmp_path):
    marker = tmp_path / "pid"
    script = tmp_path / "parent.py"
    script.write_text(textwrap.dedent(f'''
        import sys
        from pathlib import Path
        sys.path.insert(0, {str(Path(__file__).resolve().parents[2])!r})
        from tree_route import guard
        guard.run(["sh", "-c", "{sys.executable} -c \\"import os,time; open('{marker}','w').write(str(os.getpid())); time.sleep(60)\\" & wait"],
                  cwd=Path("."), timeout=120)
    '''))
    parent = subprocess.Popen([sys.executable, str(script)], cwd=tmp_path)
    for _ in range(100):
        if marker.exists() and marker.read_text():
            break
        time.sleep(0.1)
    child = int(marker.read_text())
    parent.send_signal(signal.SIGTERM)
    assert parent.wait(timeout=20) == 128 + signal.SIGTERM
    time.sleep(0.3)
    with pytest.raises(ProcessLookupError):
        os.kill(child, 0)


def test_the_output_goes_to_the_file_as_it_runs_and_inherited_descriptors_pass(tmp_path):
    lock = os.open(tmp_path / "lock", os.O_RDONLY | os.O_CREAT)
    try:
        argv = ["sh", "-c", f"echo to-out; echo to-err >&2; test -e /dev/fd/{lock} && echo fd-ok"]
        log = tmp_path / "build.log"
        got = guard.run(argv, cwd=tmp_path, timeout=30, pass_fds=(lock,), stdout_path=log, merge_stderr=True)
    finally:
        os.close(lock)
    assert got["returncode"] == 0 and got["stdout"] == "" and got["stderr"] == ""
    assert log.read_text().splitlines() == ["to-out", "to-err", "fd-ok"]


def test_there_is_no_group_memory_cap_by_default(fake, tmp_path, monkeypatch):
    """The default changes no run's outcome: no cap anywhere unless POLICY_GUARD_CAP_MB is set, while the peaks are still measured."""
    monkeypatch.delenv(guard.CAP_ENV, raising=False)
    assert guard.cap_mb_from_env() is None and verify.Lake(tmp_path, 60).cap_mb is None
    allocate = [sys.executable, "-c", "b = bytearray(300 << 20); b[::4096] = b'x' * len(b[::4096]); import time; time.sleep(1.2); print('done')"]
    got = guard.run(allocate, cwd=tmp_path, timeout=60, poll=0.2)                  # 300 MiB: would die under a 200 MiB cap
    assert got["returncode"] == 0 and got["outcome"] is None and got["stdout"] == "done\n"
    assert got["peakTotalMiB"] >= 250
    capped = guard.run(allocate, cwd=tmp_path, timeout=60, cap_bytes=200 << 20, poll=0.2)
    assert capped["outcome"] == "memory" and capped["returncode"] is None


def test_the_cap_is_switched_on_by_the_environment_only_and_a_bad_value_is_an_error(tmp_path, monkeypatch):
    monkeypatch.setenv(guard.CAP_ENV, "13312")
    assert guard.cap_mb_from_env() == 13312 and verify.Lake(tmp_path, 60).cap_mb == 13312
    assert verify.Lake(tmp_path, 60, cap_mb=200).cap_mb == 200                       # an explicit value wins
    monkeypatch.setenv(guard.CAP_ENV, "")
    assert guard.cap_mb_from_env() is None
    for bad in ("0", "-5", "12.5", "lots"):
        monkeypatch.setenv(guard.CAP_ENV, bad)
        with pytest.raises(ValueError, match=guard.CAP_ENV):
            guard.cap_mb_from_env()


def test_a_failing_sampler_costs_the_memory_check_but_neither_the_command_nor_the_time_limit(tmp_path, monkeypatch):
    def broken(root):
        raise FileNotFoundError("ps")
    monkeypatch.setattr(guard, "usage", broken)
    quick = guard.run(["sh", "-c", "sleep 1; echo done"], cwd=tmp_path, timeout=30, poll=0.2)
    assert quick["returncode"] == 0 and quick["stdout"] == "done\n" and quick["outcome"] is None
    slow = guard.run(["sleep", "60"], cwd=tmp_path, timeout=1.0, poll=0.2)
    assert slow["outcome"] == "timeout" and slow["returncode"] is None


def test_the_signal_handlers_are_put_back(tmp_path):
    before = {n: signal.getsignal(n) for n in guard._STOP_SIGNALS}
    guard.run(["true"], cwd=tmp_path, timeout=30)
    assert {n: signal.getsignal(n) for n in guard._STOP_SIGNALS} == before


def test_the_linux_sampler_reads_the_group_and_its_descendants_from_proc(tmp_path):
    """/proc as the kernel writes it: a leader (pgrp 100), its child that stayed in the group, a grandchild that left it (setsid), and a stranger."""
    def entry(pid, ppid, pgrp, rss, swap):
        d = tmp_path / str(pid)
        d.mkdir()
        (d / "stat").write_text(f"{pid} (le an) ) S {ppid} {pgrp} {pgrp} 0 -1 0\n")        # a name with spaces and a parenthesis
        (d / "status").write_text(f"Name:\tx\nVmRSS:\t{rss} kB\nVmSwap:\t{swap} kB\n")
    entry(100, 1, 100, 1000, 10)
    entry(101, 100, 100, 2000, 20)
    entry(102, 101, 102, 4000, 40)
    entry(200, 1, 200, 8000, 80)
    got = {pid: (rss, swap) for pid, rss, swap in guard._linux_group(100, proc=str(tmp_path))}
    assert got == {100: (1000 * 1024, 10 * 1024), 101: (2000 * 1024, 20 * 1024), 102: (4000 * 1024, 40 * 1024)}


def test_the_platform_sampler_reports_a_real_process_tree(tmp_path):
    proc = subprocess.Popen(["sh", "-c", "sleep 5 & sleep 5 & wait"], start_new_session=True)
    try:
        time.sleep(0.5)
        rss, swap, count = guard.usage(proc.pid)
        assert count >= 3 and rss > 0 and swap >= 0
    finally:
        guard.kill_group(proc.pid)
        proc.wait()


# ---------------------------------------------------------------- no process of a command outlives the guard, on every way out

def gone(pid, wait=3.0):
    """True once `pid` is no longer a live process (a zombie of someone else's child does not count)."""
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        state = subprocess.run(["ps", "-o", "state=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
        if not state or state.startswith("Z"):
            return True
        time.sleep(0.05)
    return False


def pid_from(path, wait=10.0):
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:
        if path.exists() and path.read_text().strip():
            return int(path.read_text())
        time.sleep(0.05)
    raise AssertionError(f"{path} was never written")


def leaver(marker, seconds=60):
    """A shell command that starts a python process in a new session (it leaves the command's process group), then runs `tail`."""
    code = f"import os,time; os.setsid(); open('{marker}','w').write(str(os.getpid())); time.sleep({seconds})"
    return f"{sys.executable} -c \"{code}\" &"


def test_a_descendant_that_left_the_process_group_dies_with_a_timeout(tmp_path):
    marker = tmp_path / "pid"
    got = guard.run(["sh", "-c", leaver(marker) + " wait"], cwd=tmp_path, timeout=2.0, poll=0.1)
    assert got["outcome"] == "timeout"
    assert gone(pid_from(marker)), "a process that called setsid outlived the timeout"
    assert (got["orphans"], got["cleanup"]) == ([], "complete")


def test_a_descendant_that_left_the_group_dies_when_its_parent_command_ends_by_itself(tmp_path):
    marker = tmp_path / "pid"
    got = guard.run(["sh", "-c", leaver(marker) + " sleep 1"], cwd=tmp_path, timeout=30, poll=0.1)
    assert got["returncode"] == 0 and got["outcome"] is None
    assert gone(pid_from(marker)), "a process that called setsid outlived its finished parent"


def test_a_descendant_dies_when_the_memory_cap_ends_the_command(tmp_path):
    marker = tmp_path / "pid"
    hog = f"{sys.executable} -c \"b = bytearray(300 << 20); b[::4096] = b'x' * len(b[::4096]); import time; time.sleep(60)\" &"
    got = guard.run(["sh", "-c", leaver(marker) + " " + hog + " wait"], cwd=tmp_path, timeout=60, cap_bytes=100 << 20, poll=0.1)
    assert got["outcome"] == "memory"
    assert gone(pid_from(marker))


def test_an_exception_inside_the_guard_still_kills_the_command(tmp_path, monkeypatch):
    marker = tmp_path / "pid"

    def interrupted(root):
        raise KeyboardInterrupt
    monkeypatch.setattr(guard, "usage", interrupted)
    with pytest.raises(KeyboardInterrupt):
        guard.run(["sh", "-c", leaver(marker) + " wait"], cwd=tmp_path, timeout=60, poll=0.3)
    assert gone(pid_from(marker))


def test_sigterm_of_the_verifier_kills_a_descendant_that_left_the_group(tmp_path):
    marker = tmp_path / "pid"
    script = tmp_path / "parent.py"
    script.write_text(textwrap.dedent(f'''
        import sys
        from pathlib import Path
        sys.path.insert(0, {str(Path(__file__).resolve().parents[2])!r})
        from tree_route import guard
        guard.run(["sh", "-c", {leaver(marker) + " wait"!r}], cwd=Path("."), timeout=120, poll=0.1)
    '''))
    parent = subprocess.Popen([sys.executable, str(script)], cwd=tmp_path)
    child = pid_from(marker)
    time.sleep(0.8)                                                   # let the guard sample the tree
    parent.send_signal(signal.SIGTERM)
    assert parent.wait(timeout=20) == 128 + signal.SIGTERM
    assert gone(child), "a process that called setsid outlived SIGTERM of the verifier"


def test_sigint_of_the_verifier_kills_the_command(tmp_path):
    marker = tmp_path / "pid"
    script = tmp_path / "parent.py"
    script.write_text(textwrap.dedent(f'''
        import signal, sys
        signal.signal(signal.SIGINT, signal.default_int_handler)      # a job started in the background inherits SIGINT ignored
        from pathlib import Path
        sys.path.insert(0, {str(Path(__file__).resolve().parents[2])!r})
        from tree_route import guard
        guard.run(["sh", "-c", {leaver(marker) + " wait"!r}], cwd=Path("."), timeout=120, poll=0.1)
    '''))
    parent = subprocess.Popen([sys.executable, str(script)], cwd=tmp_path)
    child = pid_from(marker)
    time.sleep(0.8)
    parent.send_signal(signal.SIGINT)
    parent.wait(timeout=20)
    assert gone(child)


def test_without_a_process_table_the_group_is_still_killed_and_the_record_says_so(tmp_path, monkeypatch):
    marker = tmp_path / "pid"

    def no_ps():
        raise FileNotFoundError("ps")
    monkeypatch.setattr(guard, "process_table", no_ps)
    monkeypatch.setattr(guard, "usage", lambda root: (_ for _ in ()).throw(FileNotFoundError("ps")))
    plain = f"{sys.executable} -c \"import os,time; open('{marker}','w').write(str(os.getpid())); time.sleep(60)\" &"
    got = guard.run(["sh", "-c", plain + " wait"], cwd=tmp_path, timeout=1.5, poll=0.1)
    assert got["outcome"] == "timeout" and got["cleanup"] == "group-only"
    assert gone(pid_from(marker)), "the group kill must not depend on `ps`"


def test_a_group_that_is_already_gone_is_not_an_error(tmp_path, monkeypatch):
    def vanished(group, number):
        raise ProcessLookupError
    monkeypatch.setattr(os, "killpg", vanished)
    got = guard.run(["true"], cwd=tmp_path, timeout=30)
    assert got["returncode"] == 0 and got["orphans"] == []
    monkeypatch.undo()


def test_a_reused_pid_is_never_signalled(tmp_path):
    bystander = subprocess.Popen(["sleep", "60"])
    try:
        started = guard.process_table()[bystander.pid][3]
        survivors, how = guard.reap(2 ** 22 + 1, {bystander.pid: "an earlier process that had this pid"})
        assert (survivors, how) == ([], "complete") and bystander.poll() is None, "its start time does not match: another process"
        guard.reap(2 ** 22 + 1, {bystander.pid: started})
        assert bystander.wait(timeout=5) == -9, "its pid and start time match: the same process"
    finally:
        bystander.kill()
        bystander.wait()


def test_a_command_that_leaves_nothing_behind_reports_a_clean_cleanup(tmp_path):
    got = guard.run(["sh", "-c", "echo done"], cwd=tmp_path, timeout=30)
    assert (got["orphans"], got["cleanup"]) == ([], "complete")
