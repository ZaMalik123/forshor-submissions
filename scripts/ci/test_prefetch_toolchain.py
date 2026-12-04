"""prefetch_toolchain.sh against a stub `elan` and a stub `sleep` on PATH: retries, the marker protocol, and what it refuses to install."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parent / "prefetch_toolchain.sh"
# Fails the first STUB_FAILURES calls (counted in a file), then succeeds.
ELAN = """#!/bin/bash
echo "elan $*" >> "$STUB_LOG"
n=$(cat "$STUB_COUNT" 2>/dev/null || echo 0); echo $((n + 1)) > "$STUB_COUNT"
[ "$n" -ge "${STUB_FAILURES:-0}" ]
"""
SLEEP = """#!/bin/bash
echo "sleep $*" >> "$STUB_LOG"
"""


def run_script(names, failures=0):
    with tempfile.TemporaryDirectory() as directory:
        directory = Path(directory)
        bin_dir = directory / "bin"
        bin_dir.mkdir()
        (bin_dir / "elan").write_text(ELAN)
        (bin_dir / "sleep").write_text(SLEEP)
        for path in bin_dir.iterdir():
            path.chmod(0o755)
        trees = []
        for index, name in enumerate(names):
            tree = directory / f"tree{index}"
            tree.mkdir()
            if name is not None:
                (tree / "lean-toolchain").write_text(name + "\n")
            trees.append(str(tree))
        marker = directory / "marker"
        environment = {"PATH": f"{bin_dir}:{os.environ['PATH']}", "STUB_LOG": str(directory / "log"), "STUB_COUNT": str(directory / "count"),
                       "STUB_FAILURES": str(failures), "POLICY_TOOLCHAIN_DIR": str(marker)}
        result = subprocess.run(["bash", str(SCRIPT), *trees], env=environment, capture_output=True, text=True)
        log = (directory / "log").read_text() if (directory / "log").exists() else ""
        markers = sorted(p.name for p in marker.iterdir())
        pid = (marker / "pid").read_text().strip()
        return result, log, markers, pid


class PrefetchTests(unittest.TestCase):
    def test_success_writes_pid_then_done_and_installs_each_distinct_toolchain_once(self):
        result, log, markers, pid = run_script(["leanprover/lean4:v4.36.0-rc1", "leanprover/lean4:v4.36.0-rc1", "leanprover/lean4:v4.30.0"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(markers, ["done", "pid"])
        self.assertTrue(pid.isdigit())
        self.assertEqual(log.count("elan toolchain install leanprover/lean4:v4.36.0-rc1"), 1)
        self.assertEqual(log.count("elan toolchain install leanprover/lean4:v4.30.0"), 1)

    def test_a_failing_download_is_retried_three_times_with_backoff(self):
        result, log, markers, _ = run_script(["leanprover/lean4:v4.36.0-rc1"], failures=2)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(markers, ["done", "pid"])
        self.assertEqual(log.count("elan toolchain install"), 3)
        self.assertIn("sleep 5", log)
        self.assertIn("sleep 20", log)

    def test_three_failures_leave_the_failed_marker(self):
        result, log, markers, _ = run_script(["leanprover/lean4:v4.36.0-rc1"], failures=3)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(markers, ["failed", "pid"])
        self.assertEqual(log.count("elan toolchain install"), 3)

    def test_names_outside_the_expected_form_are_never_passed_to_elan(self):
        for bad in ("leanprover/lean4:v4.36.0; touch /tmp/x", "$(id)", "../x", "stable", "leanprover/lean4-nightly:nightly-2026-01-01", "", None):
            result, log, markers, _ = run_script([bad])
            self.assertEqual(result.returncode, 0, bad)
            self.assertNotIn("elan toolchain install", log, bad)
            self.assertEqual(markers, ["done", "pid"])


if __name__ == "__main__":
    unittest.main()
