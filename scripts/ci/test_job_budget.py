"""The Lean budget of the submission job. The shipped text of the "Compute the Lean budget" step is extracted from the workflow and
executed with bash (stub `date`), so what is tested is what runs; plus text checks that the job start is recorded first and that the
verifier takes both values from the step's outputs, with the old constants as defaults."""
import os
from pathlib import Path
import re
import subprocess
import tempfile
import textwrap
import unittest

WORKFLOW = (Path(__file__).resolve().parents[2] / ".github/workflows/table-generation-submission.yml").read_text(encoding="utf-8")
NOW = 1_800_000_000


def step_block(name):
    """The text of one step of the verify job, from its `- name:` line to the next step."""
    match = re.search(rf"(?ms)^      - name: {re.escape(name)}\n(.*?)(?=^      (?:- |# )|\Z)", WORKFLOW)
    assert match, name
    return match.group(1)


def run_text(name):
    block = step_block(name)
    single = re.search(r"(?m)^ +run: (?!\|)(.+)$", block)
    if single:
        return single.group(1) + "\n"
    match = re.search(r"(?m)^( +)run: \|\n((?:\1 +.*\n|\n)+)", block)
    assert match, name
    return textwrap.dedent(match.group(2))


def execute(elapsed, started=True):
    """Run the budget step as GitHub does (`bash -e -o pipefail`) with the clock at NOW and the job started `elapsed` s earlier."""
    with tempfile.TemporaryDirectory() as directory:
        directory = Path(directory)
        (directory / "bin").mkdir()
        date = directory / "bin/date"
        date.write_text(f'#!/bin/bash\n[ "$1" = "+%s" ] && echo {NOW} || exec /bin/date "$@"\n')
        date.chmod(0o755)
        output = directory / "output"
        output.write_text("")
        env = {"PATH": f"{directory / 'bin'}:{os.environ['PATH']}", "GITHUB_OUTPUT": str(output)}
        if started:
            env["JOB_STARTED_AT"] = str(NOW - elapsed)
        result = subprocess.run(["bash", "-e", "-o", "pipefail", "-c", run_text("Compute the Lean budget")], env=env, capture_output=True, text=True)
        assert result.returncode == 0, result.stderr
        return dict(line.split("=", 1) for line in output.read_text().split())


class BudgetStepTests(unittest.TestCase):
    def test_early_in_the_job_the_budget_is_todays_constants(self):
        self.assertEqual(execute(100), {"stage": "2400", "mirror": "600"})
        # Today's cold-free case: 600 s admission + 260 s setup is still far inside the cap.
        self.assertEqual(execute(900), {"stage": "2400", "mirror": "600"})
        # The admission wait is now up to 1500 s (scripts/ci/submission_admission.js WAIT_POLLS); with setup it still leaves the whole stage budget.
        self.assertEqual(execute(1500 + 260), {"stage": "2400", "mirror": "600"})

    def test_budget_is_what_is_left_of_the_90_minute_cap_minus_the_reserve(self):
        self.assertEqual(execute(2580), {"stage": "2400", "mirror": "600"})   # exactly the boundary: 5400 - 2580 - 420
        self.assertEqual(execute(2581), {"stage": "2399", "mirror": "600"})
        self.assertEqual(execute(4000), {"stage": "980", "mirror": "600"})
        # The audited cold-window case: 600 + 2397 s before Lean starts.
        self.assertEqual(execute(600 + 2397), {"stage": "1983", "mirror": "600"})

    def test_the_mirror_never_exceeds_the_stage_and_there_is_a_floor(self):
        self.assertEqual(execute(4700), {"stage": "280", "mirror": "280"})
        self.assertEqual(execute(5300), {"stage": "120", "mirror": "120"})
        self.assertEqual(execute(9999), {"stage": "120", "mirror": "120"})

    def test_a_missing_job_start_means_no_time_has_passed(self):
        self.assertEqual(execute(0, started=False), {"stage": "2400", "mirror": "600"})


class WorkflowTextTests(unittest.TestCase):
    def test_the_job_start_is_the_first_step_and_precedes_the_admission_wait(self):
        names = re.findall(r"(?m)^      - name: (.+)$", WORKFLOW)
        self.assertEqual(names[0], "Record the job start")
        self.assertIn("JOB_STARTED_AT=$(date +%s)", run_text("Record the job start"))
        self.assertIn(">> \"$GITHUB_ENV\"", run_text("Record the job start"))
        self.assertLess(names.index("Record the job start"), names.index("Check submission quota before setup"))

    def test_the_verifier_takes_both_budgets_from_the_step_with_todays_defaults(self):
        block = step_block("Run verifier")
        self.assertIn("POLICY_STAGE_TIMEOUT: ${{ steps.budget.outputs.stage || '2400' }}", block)
        self.assertIn("POLICY_MIRROR_TIMEOUT: ${{ steps.budget.outputs.mirror || '600' }}", block)
        self.assertNotRegex(WORKFLOW, r"POLICY_STAGE_TIMEOUT: '2400'")
        step = step_block("Compute the Lean budget")
        self.assertIn("id: budget", step)
        self.assertNotIn("steps.reuse", step)                     # I-21 removed the reuse step; this one always runs
        self.assertLess(WORKFLOW.index("name: Compute the Lean budget"), WORKFLOW.index("name: Run verifier\n"))

    def test_the_budget_constants_match_the_job_cap(self):
        self.assertIn("timeout-minutes: 90", WORKFLOW)
        self.assertIn("5400 - (now - started) - 420", run_text("Compute the Lean budget"))


if __name__ == "__main__":
    unittest.main()
