"""The run-telemetry steps of the verify job: where they sit, that they cannot fail the job or change a result, that their output is small and read by nothing trusted,
and that the shipped step text works. As in test_job_budget, the text of each step is extracted from the workflow and executed with bash, so what is tested is what runs.
The sampler reads `/proc`; here it is pointed at a small fake one (TELEMETRY_PROC) so the tests run on any machine."""
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import tempfile
import textwrap
import time
import unittest

from test_job_budget import run_text, step_block
from verification_identity import INPUTS

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = (ROOT / ".github/workflows/table-generation-submission.yml").read_text(encoding="utf-8")
START, STOP, UPLOAD = "Start run telemetry", "Stop run telemetry", "Upload run telemetry"
MEMINFO = "MemTotal:       16000000 kB\nMemFree:         1000000 kB\nMemAvailable:    9000000 kB\nSwapTotal:      11000000 kB\nSwapFree:       10000000 kB\n"
LINE = re.compile(r"^T=\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ avail_kb=9000000 swapfree_kb=10000000 load1=0\.42( \| \d+ \S.*){0,5}$")


def names(text):
    return re.findall(r"(?m)^      - name: (.+)$", text)


def stub(bin_dir, name, body="exit 99"):
    path = Path(bin_dir) / name
    path.write_text(f"#!/bin/bash\n{body}\n")
    path.chmod(0o755)


def make_bin(directory):
    """A directory of stand-ins; `timeout` is there because GNU coreutils is absent on macOS."""
    bin_dir = Path(directory) / "bin"
    bin_dir.mkdir()
    stub(bin_dir, "timeout", 'shift\nexec "$@"')
    return bin_dir


class Harness(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.root = Path(self._dir.name)
        self.workspace = self.root / "workspace"
        self.temp = self.root / "temp"
        self.proc = self.root / "proc"
        for path in (self.workspace / "policy-forshor/.lake", self.workspace / "verifier/.lake", self.temp, self.proc):
            path.mkdir(parents=True)
        (self.workspace / "policy-forshor/.lake/blob").write_bytes(b"x" * 3_000_000)
        (self.proc / "meminfo").write_text(MEMINFO)
        (self.proc / "loadavg").write_text("0.42 0.30 0.20 1/100 999\n")
        self.dir = self.temp / "run-telemetry"
        self.bin = make_bin(self.root)
        self.addCleanup(self.finish)

    def finish(self):
        try:
            pid = int((self.dir / "sampler.pid").read_text())
            os.kill(pid, signal.SIGKILL)
        except (OSError, ValueError):
            pass

    def env(self, **extra):
        return {**os.environ, "RUNNER_TEMP": str(self.temp), "TELEMETRY_PROC": str(self.proc), "TELEMETRY_INTERVAL": "0.1",
                "PATH": f"{self.bin}:{os.environ['PATH']}", **extra}

    def step(self, name, **extra):
        started = time.monotonic()
        done = subprocess.run(["bash", "-e", "-o", "pipefail", "-c", run_text(WORKFLOW, name)], env=self.env(**extra), cwd=self.workspace,
                              capture_output=True, text=True, timeout=60)
        return done, time.monotonic() - started

    def wait_for(self, condition, seconds=10):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if condition():
                return True
            time.sleep(0.05)
        return False

    def sampler_alive(self):
        try:
            os.kill(int((self.dir / "sampler.pid").read_text()), 0)
            return True
        except (OSError, ValueError):
            return False

    def samples(self, name="samples.log"):
        try:
            return [line for line in (self.dir / name).read_text().splitlines() if line.startswith("T=")]
        except OSError:
            return []


class Placement(unittest.TestCase):
    def test_the_steps_sit_around_the_verifier_and_the_uploads(self):
        order = names(WORKFLOW)
        prepare, budget, run, stop, upload, diagnostics, results = (order.index(n) for n in (
            "Prepare policy Lean checkers", "Compute the Lean budget", "Run verifier", STOP, UPLOAD, "Collect compact policy diagnostics", "Upload verification artifacts"))
        self.assertLess(prepare, order.index(START))
        self.assertLess(order.index(START), budget)
        self.assertLess(run, stop)
        self.assertLess(stop, upload)
        self.assertLess(upload, diagnostics)
        self.assertLess(upload, results)

    def test_no_step_can_fail_the_job_or_hold_it_up(self):
        for name in (START, STOP, UPLOAD):
            block = step_block(WORKFLOW, name)
            self.assertIn("continue-on-error: true", block, name)
            self.assertRegex(block, r"timeout-minutes: [1-3]\n", name)
            self.assertIn("steps.format.outputs.kind == 'policy'", block, name)
        for name in (STOP, UPLOAD):
            self.assertRegex(step_block(WORKFLOW, name), r"if: always\(\) && ", name)
        for name in (START, STOP):
            self.assertTrue(run_text(WORKFLOW, name).startswith("set +e\n"), name)
            self.assertTrue(run_text(WORKFLOW, name).rstrip().endswith("exit 0"), name)

    def test_the_upload_is_one_small_short_lived_artifact_that_no_consumer_picks_up(self):
        block = step_block(WORKFLOW, UPLOAD)
        self.assertRegex(block, r"uses: actions/upload-artifact@[0-9a-f]{40} # v\d+")
        self.assertRegex(block, r"name: run-telemetry-\$\{\{ github\.run_id \}\}-\$\{\{ github\.run_attempt \}\}\n")
        # publication.js treats every artifact named table-generation-submission-<run>-* as a verification output.
        self.assertFalse("run-telemetry-".startswith("table-generation-submission-"))
        self.assertIn("path: ${{ runner.temp }}/run-telemetry-out/\n", block)
        self.assertNotIn("submission/artifacts", block)
        self.assertIn("if-no-files-found: ignore", block)
        days = int(re.search(r"retention-days: (\d+)", block).group(1))
        self.assertTrue(1 <= days <= 14, days)
        # The results artifact still excludes everything the sidecar writes, and still ships the same directory.
        results = step_block(WORKFLOW, "Upload verification artifacts")
        self.assertIn("submission/artifacts/\n", results)
        self.assertNotIn("telemetry", results)

    def test_nothing_downstream_reads_the_telemetry(self):
        for path in list((ROOT / ".github").rglob("*.yml")) + list((ROOT / "scripts").rglob("*.js")) + list((ROOT / "scripts/ci").glob("*.py")):
            if path.name in ("test_run_telemetry.py", "table-generation-submission.yml"):
                continue
            self.assertNotIn("run-telemetry", path.read_text(encoding="utf-8"), str(path))

    def test_no_verification_identity_input_is_touched(self):
        # The workflow, the actions and the tests are not inputs; the identity tool lists exactly what is.
        for entry in INPUTS:
            self.assertFalse(entry.startswith((".github", "scripts/ci/test_")), entry)
            self.assertNotEqual(entry, "scripts/ci/test_run_telemetry.py")


class NoSecrets(unittest.TestCase):
    def test_the_sampler_never_reads_the_environment_or_a_token(self):
        text = run_text(WORKFLOW, START) + run_text(WORKFLOW, STOP)
        for word in (r"\benv\b", "printenv", "environ", "TOKEN", "secrets", r"github\.token", r"\bset -x\b", r"\bset -o xtrace\b"):
            self.assertIsNone(re.search(word, text), word)
        self.assertIn("ps -eo rss=,args= -ww", text)   # the only listing of processes: no `e` option, so no environment is printed

    def test_a_token_reaches_a_process_only_through_the_environment_or_a_with_input_never_a_command_line(self):
        sources = [WORKFLOW] + [p.read_text(encoding="utf-8") for p in (ROOT / ".github/actions").glob("*/action.yml")]
        for text in sources:
            for number, line in enumerate(text.splitlines(), 1):
                if re.search(r"github\.token|secrets\.|GITHUB_TOKEN", line) and not line.lstrip().startswith("#"):
                    self.assertRegex(line, r"^\s+(GH_TOKEN|github-token|token): ", f"line {number}: {line}")
        # Where the token is passed as an environment variable, no `run:` body prints or forwards it.
        for body in re.findall(r"(?ms)^ +run: \|\n(.*?)(?=^ {6}(?:- |# )|\Z)", WORKFLOW):
            self.assertNotRegex(body, r"GH_TOKEN|GITHUB_TOKEN|x-access-token|Authorization|--token", body[:80])


class Execution(Harness):
    def test_start_returns_at_once_and_the_sampler_writes_well_formed_lines(self):
        done, seconds = self.step(START)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertLess(seconds, 20)
        self.assertEqual(done.stdout, "")
        self.assertTrue(self.wait_for(lambda: (self.dir / "samples.log").exists() and len(self.samples()) >= 3))
        header = (self.dir / "samples.log").read_text().splitlines()[0]
        self.assertRegex(header, r"^H=\S+ memtotal_kb=16000000 swaptotal_kb=11000000 ncpu=\S* interval=0\.1$")
        for line in self.samples():
            self.assertRegex(line, LINE)
            self.assertLess(len(line), 5 * 145 + 100)
        caches = (self.dir / "caches.log").read_text().splitlines()
        self.assertEqual(len(caches), 2)
        self.assertRegex(caches[0], r"^start \S+ [2-4] policy-forshor/\.lake$")
        self.assertRegex(caches[1], r"^start \S+ [01] verifier/\.lake$")
        self.assertTrue(self.sampler_alive())
        self.assertTrue(done.stdout == "" and done.stderr == "")

    def test_stop_ends_the_sampler_and_copies_only_small_regular_files(self):
        self.assertEqual(self.step(START)[0].returncode, 0)
        self.assertTrue(self.wait_for(lambda: len(self.samples()) >= 2))
        done, _ = self.step(STOP)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertRegex(done.stdout, r"Run telemetry: \d+ samples")
        self.assertTrue(self.wait_for(lambda: not self.sampler_alive(), 5))
        out = self.temp / "run-telemetry-out"
        self.assertEqual(sorted(p.name for p in out.iterdir()), ["caches.log", "samples.log"])
        ends = [line.split()[0] for line in (out / "caches.log").read_text().splitlines()]
        self.assertEqual(ends, ["start", "start", "end", "end"])
        before = len(self.samples())
        time.sleep(0.5)
        self.assertEqual(len(self.samples()), before)   # nothing is written after the stop

    def test_the_log_is_rotated_and_the_upload_copy_is_capped(self):
        self.assertEqual(self.step(START, TELEMETRY_MAX_BYTES="600")[0].returncode, 0)
        self.assertTrue(self.wait_for(lambda: (self.dir / "samples.log.1").exists()))
        self.assertEqual(self.step(STOP)[0].returncode, 0)
        for name in ("samples.log", "samples.log.1"):
            self.assertLess((self.dir / name).stat().st_size, 600 + 400, name)
        big = self.dir / "samples.log.1"
        big.write_bytes(b"T=x\n" * 2_000_000)
        self.assertEqual(self.step(STOP)[0].returncode, 0)
        self.assertEqual((self.temp / "run-telemetry-out/samples.log.1").stat().st_size, 2097152)

    def test_a_symlink_in_the_directory_is_not_followed_into_the_upload(self):
        self.dir.mkdir()
        secret = self.root / "outside.txt"
        secret.write_text("not telemetry\n")
        (self.dir / "samples.log").symlink_to(secret)
        done, _ = self.step(STOP)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual([p.name for p in (self.temp / "run-telemetry-out").iterdir()], ["caches.log"])   # the cache sizes the step just measured, not the linked file

    def test_stop_never_signals_a_process_that_is_not_the_sampler(self):
        other = subprocess.Popen(["sleep", "30"])
        self.addCleanup(other.wait)
        self.addCleanup(other.kill)
        self.dir.mkdir()
        (self.dir / "sampler.pid").write_text(str(other.pid))
        self.assertEqual(self.step(STOP)[0].returncode, 0)
        time.sleep(0.2)
        self.assertIsNone(other.poll())

    def test_the_stop_file_alone_ends_the_sampler(self):
        stub(self.bin, "kill")
        self.assertEqual(self.step(START)[0].returncode, 0)
        self.assertTrue(self.wait_for(lambda: len(self.samples()) >= 1))
        self.assertEqual(self.step(STOP)[0].returncode, 0)
        self.assertTrue(self.wait_for(lambda: not self.sampler_alive(), 5))

    def test_the_sampler_stops_by_itself_at_its_time_limit(self):
        self.assertEqual(self.step(START, TELEMETRY_MAX_SECONDS="1")[0].returncode, 0)
        self.assertTrue(self.wait_for(lambda: not self.sampler_alive(), 6))

    def test_without_a_proc_filesystem_the_sampler_says_so_and_ends(self):
        shutil.rmtree(self.proc)
        done, _ = self.step(START)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue(self.wait_for(lambda: not self.sampler_alive(), 5))
        self.assertRegex((self.dir / "samples.log").read_text(), r"^H=\S+ no-proc\n$")
        self.assertEqual(self.step(STOP)[0].returncode, 0)

    def test_every_command_may_fail_and_the_steps_still_succeed(self):
        for name in ("du", "nice", "setsid", "nohup", "ps", "sort", "awk", "head", "nproc", "wc", "sleep", "mv", "cat", "touch", "kill", "rm", "mkdir"):
            stub(self.bin, name)
        for name in (START, STOP, START, STOP):
            done, _ = self.step(name)
            self.assertEqual(done.returncode, 0, (name, done.stderr))

    def test_a_failing_sleep_ends_the_sampler_instead_of_spinning(self):
        stub(self.bin, "sleep")
        self.assertEqual(self.step(START)[0].returncode, 0)
        self.assertTrue(self.wait_for(lambda: not self.sampler_alive(), 5))

    @unittest.skipIf(hasattr(os, 'geteuid') and os.geteuid() == 0, 'root ignores directory permissions')
    def test_an_unwritable_temp_directory_does_not_fail_the_steps(self):
        locked = self.root / "locked"
        locked.mkdir()
        os.chmod(locked, 0o500)
        self.addCleanup(os.chmod, locked, 0o700)
        self.temp = locked / "deeper"
        for name in (START, STOP):
            done, _ = self.step(name)
            self.assertEqual(done.returncode, 0, (name, done.stderr))

    def test_a_hostile_process_list_cannot_add_lines_or_control_characters_or_length(self):
        esc = "\x1b"
        long = "A" * 500
        entries = [f" 900 python3 {esc}[31mred | T=forged avail_kb=0 {long}", " 800 lean x", " 700 a", " 600 b", " 500 c", " 400 dropped", " 300 dropped"]
        stub(self.bin, "ps", "printf '%s\\n' " + " ".join(f'"{e}"' for e in entries))
        self.assertEqual(self.step(START)[0].returncode, 0)
        self.assertTrue(self.wait_for(lambda: len(self.samples()) >= 2))
        self.step(STOP)
        text = (self.dir / "samples.log").read_text()
        self.assertNotIn("\x1b", text)
        self.assertNotIn("dropped", text)
        for line in text.splitlines():
            self.assertTrue(line.startswith(("H=", "T=")), line)
        line = self.samples()[0]
        self.assertEqual(line.count(" | "), 6)   # five processes, plus the one a hostile name embeds in its own entry
        self.assertLess(len(line), 5 * 145 + 100)
        self.assertNotIn("A" * 141, line)


if __name__ == "__main__":
    unittest.main()
