"""prepare_policy_runner.sh run against stub `sudo`, `df`, `free`, ... on PATH: which commands it would run on a runner, without touching the machine."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parent / "prepare_policy_runner.sh"
STUB = """#!/bin/bash
echo "$(basename "$0") $*" >> "$STUB_LOG"
"""
# `df --output=avail -BG <dir>` prints a header and the free space; every other df call just logs.
DF = """#!/bin/bash
echo "df $*" >> "$STUB_LOG"
case "$*" in *--output=avail*) printf 'Avail\\n%s\\n' "${STUB_DF_AVAIL-84G}" ;; esac
"""


def run_script(avail="84G", env=None, runner_environment="github-hosted", runner_os="Linux"):
    with tempfile.TemporaryDirectory() as directory:
        directory = Path(directory)
        bin_dir = directory / "bin"
        bin_dir.mkdir()
        for name in ("sudo", "free", "fallocate", "chmod", "mkswap", "swapon"):
            (bin_dir / name).write_text(STUB)
        (bin_dir / "df").write_text(DF)
        for path in bin_dir.iterdir():
            path.chmod(0o755)
        log = directory / "log"
        temp = directory / "tmp"
        temp.mkdir()
        environment = {"PATH": f"{bin_dir}:{os.environ['PATH']}", "STUB_LOG": str(log), "STUB_DF_AVAIL": avail, "RUNNER_TEMP": str(temp),
                       "RUNNER_ENVIRONMENT": runner_environment, "RUNNER_OS": runner_os, **(env or {})}
        result = subprocess.run(["bash", str(SCRIPT)], env=environment, capture_output=True, text=True)
        return result, (log.read_text() if log.exists() else "")


class PrepareRunnerTests(unittest.TestCase):
    def test_plenty_of_free_disk_keeps_the_preinstalled_sdks(self):
        result, log = run_script("84G")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("rm -rf", log)
        self.assertIn("not reclaiming", result.stdout)
        self.assertIn("swapon", log)  # the swap file is still added

    def test_little_free_disk_reclaims_exactly_the_old_directories(self):
        result, log = run_script("20G")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("sudo rm -rf /usr/share/dotnet /usr/local/lib/android /opt/ghc /opt/hostedtoolcache/CodeQL", log)

    def test_the_threshold_is_the_documented_40_gib_and_can_be_overridden(self):
        self.assertIn("rm -rf", run_script("39G")[1])
        self.assertNotIn("rm -rf", run_script("40G")[1])
        self.assertIn("rm -rf", run_script("84G", {"POLICY_RECLAIM_BELOW_GIB": "100"})[1])

    def test_an_unreadable_df_answer_keeps_the_old_behaviour(self):
        result, log = run_script("")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("rm -rf", log)

    def test_custom_runners_are_never_touched(self):
        for kwargs in ({"runner_environment": "self-hosted"}, {"runner_os": "macOS"}):
            result, log = run_script("10G", **kwargs)
            self.assertEqual(result.returncode, 0)
            self.assertNotIn("sudo", log)
            self.assertIn("existing resource configuration", result.stdout)


if __name__ == "__main__":
    unittest.main()
