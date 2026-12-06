#!/usr/bin/env python3
"""The bounded Lean slot wait of the two policy checkers (`memcap.LeanSlot`, used by `check_banded_policy.py` and
`check_ptp_policy.py`).

Before: the band checker polled `pgrep -x lean` every 15 s for up to 3,600 s per stage and then started Lean anyway; the PTP checker polled
for ever. Neither wait counted against any stage limit, and a local `./forshor check` with an editor's Lean server open (two `lean`
processes) sat in it. Now the wait is bounded in total, charged to the stage, absent on a GitHub-hosted runner, and a slot that stays taken
is a `timeout` stop (reported Incomplete by the intake) whose reason says another Lean process held the slot.

Everything here uses a fake `pgrep`, a fake clock and a fake sleep: no Lean, no real waiting.

Run: python3 -m unittest scripts/test_lean_slot_wait.py   (or pytest)
"""
import re
import contextlib
import io
import json
import math
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "evaluation"))
import check_banded_policy as cbp  # noqa: E402
import check_ptp_policy as ptp  # noqa: E402
import memcap  # noqa: E402
from memcap import LeanSlot, LeanSlotBusy, charge_wait, slot_wait_budget  # noqa: E402

EVIDENCE = ROOT / "evaluation" / "export_v2" / "evidence-archive"


class World:
    """A fake clock, a fake sleep and a fake `pgrep` that reports `busy` processes until `frees_after` seconds have passed."""

    def __init__(self, busy=2, frees_after=None):
        self.now, self.busy, self.frees_after, self.polls, self.slept = 0.0, busy, frees_after, 0, 0.0

    def clock(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds
        self.slept += seconds

    def pids(self):
        self.polls += 1
        taken = self.busy if self.frees_after is None or self.now < self.frees_after else 0
        return [str(1000 + i) for i in range(taken)]

    def slot(self, env=None, poll=15.0, limit=2):
        slot = LeanSlot(poll=poll, limit=limit, env={} if env is None else env, clock=self.clock, sleep=self.sleep)
        slot.running = self.pids
        return slot


class LeanSlotUnit(unittest.TestCase):
    def test_a_free_slot_costs_nothing(self):
        world = World(busy=1)                                              # one `lean` is under the limit of two
        self.assertEqual(world.slot().wait(100), 0.0)
        self.assertEqual((world.polls, world.slept), (1, 0.0))

    def test_a_slot_that_frees_up_is_waited_for_and_the_wait_is_returned(self):
        world = World(busy=2, frees_after=40)
        self.assertEqual(world.slot(poll=15).wait(3600), 45.0)             # polls at 0, 15, 30, 45: free at the fourth
        self.assertEqual(world.polls, 4)

    def test_a_slot_that_stays_taken_stops_with_a_distinct_message_at_the_budget(self):
        world = World(busy=3)
        slot = world.slot(env={memcap.SLOT_WAIT_ENV: "100"})
        with self.assertRaises(LeanSlotBusy) as stop:
            slot.wait(3600)
        self.assertIn(memcap.SLOT_BUSY, str(stop.exception))
        self.assertIn("another Lean process held the slot", str(stop.exception))
        self.assertIn("3 `lean` processes", str(stop.exception))
        self.assertIn("not a verdict", str(stop.exception))
        self.assertIn(memcap.SLOT_WAIT_ENV, str(stop.exception))           # the way out is named
        self.assertEqual(world.slept, 100.0)                               # exactly the budget, never more, and no real sleeping happened

    def test_the_budget_is_shared_by_every_stage_of_one_run(self):
        world = World(busy=2)
        slot = world.slot(env={memcap.SLOT_WAIT_ENV: "100"})
        world.frees_after = 60
        self.assertEqual(slot.wait(3600), 60.0)                            # the first stage waits 60 s of the 100
        world.frees_after, world.busy = None, 2
        with self.assertRaises(LeanSlotBusy):
            slot.wait(3600)                                                # the second gets only the remaining 40 s
        self.assertEqual(world.slept, 100.0)
        slot.reset()                                                       # a new run starts afresh
        world.frees_after = world.now + 5
        self.assertGreater(slot.wait(3600), 0)

    def test_the_stage_limit_caps_the_wait(self):
        world = World(busy=2)
        with self.assertRaises(LeanSlotBusy):
            world.slot().wait(stage_timeout=40)                            # default budget 300 s, stage limit 40 s
        self.assertEqual(world.slept, 40.0)

    def test_the_default_budget_is_below_the_outer_mirror_limit(self):
        self.assertEqual(slot_wait_budget({}), 300.0)
        self.assertLess(memcap.SLOT_WAIT_DEFAULT, 600)                     # POLICY_MIRROR_TIMEOUT, so this message is the one reported

    def test_no_wait_on_a_github_hosted_runner_or_when_switched_off(self):
        for env in ({"RUNNER_ENVIRONMENT": "github-hosted"}, {memcap.SLOT_WAIT_ENV: "0"},
                    {"RUNNER_ENVIRONMENT": "github-hosted", memcap.SLOT_WAIT_ENV: "900"}):
            with self.subTest(env=env):
                world = World(busy=5)
                self.assertEqual(world.slot(env=env).wait(3600), 0.0)
                self.assertEqual((world.polls, world.slept), (0, 0.0))     # pgrep is not even asked
        self.assertEqual(slot_wait_budget({"RUNNER_ENVIRONMENT": "self-hosted"}), 300.0)   # a shared self-hosted runner keeps the rule

    def test_every_kind_of_setting_has_a_bounded_value(self):
        """`FORSHOR_LEAN_SLOT_WAIT` is parsed in one place (`memcap.parse_slot_wait`); no value can make a run wait without bound."""
        table = {"nan": 300.0, "NaN": 300.0, "-nan": 300.0, "inf": 300.0, "Infinity": 300.0, "-inf": 300.0, "-Infinity": 300.0,   # not settings: the default
                 "1e400": 300.0, "-1e400": 300.0,                          # overflows to infinity
                 "": 300.0, "   ": 300.0, "soon": 300.0, "nan-ish": 300.0, "0x10": 300.0, "30 s": 300.0, "\u0663\u0660": 300.0,
                 "-5": 0.0, "-0.5": 0.0, "0": 0.0, "0.0": 0.0, "-0": 0.0,    # the rule is off
                 "30": 30.0, " 30 ": 30.0, "1e2": 100.0, "2.5": 2.5, "+7": 7.0,
                 "3600": 3600.0, "3601": 3600.0, "1e9": 3600.0, "99999999999999999999": 3600.0}      # a huge value is the maximum
        for text, wanted in table.items():
            with self.subTest(text=text):
                self.assertEqual(memcap.parse_slot_wait(text), wanted)
                self.assertEqual(slot_wait_budget({memcap.SLOT_WAIT_ENV: text}), wanted)
        self.assertEqual(memcap.parse_slot_wait(None), 300.0)
        self.assertEqual(slot_wait_budget({}), 300.0)

    def test_no_setting_waits_for_ever(self):
        for text in ("nan", "inf", "-inf", "1e9", "1e400", "", "abc", "-5", "99999999999999999999"):
            for stage in (None, 2400, float("nan"), float("inf")):
                with self.subTest(text=text, stage=stage):
                    world = World(busy=3)
                    slot = world.slot(env={memcap.SLOT_WAIT_ENV: text})
                    try:
                        slot.wait(stage)
                    except LeanSlotBusy:
                        pass
                    self.assertLessEqual(world.slept, memcap.SLOT_WAIT_MAX)       # the fake clock stops the loop; real time would too
                    self.assertLess(world.polls, 10000)

    def test_a_stage_limit_that_is_not_a_number_allows_no_wait(self):
        world = World(busy=3)
        self.assertEqual(world.slot().wait(float("nan")), 0.0)
        self.assertEqual((world.polls, world.slept), (0, 0.0))

    def test_the_wait_is_cut_to_what_is_left_of_the_deadline(self):
        world = World(busy=3)
        deadline = memcap.Deadline(world.clock() + 70, clock=world.clock)
        with self.assertRaises(LeanSlotBusy):
            world.slot().wait(3600, deadline)                              # default budget 300 s, 70 s left in the job
        self.assertEqual(world.slept, 70.0)
        spent = World(busy=3)
        self.assertEqual(spent.slot().wait(3600, memcap.Deadline(spent.clock() - 5, clock=spent.clock)), 0.0)   # a passed deadline allows no wait

    def test_the_checkers_read_no_environment_of_their_own(self):
        import inspect
        for module in (cbp, ptp):
            with self.subTest(module=module.__name__):
                self.assertIs(module.SLOT.__class__, memcap.LeanSlot)
                self.assertNotIn("os.environ", inspect.getsource(module), "the slot setting and the deadline come from memcap, parsed once")

    def test_a_machine_without_pgrep_is_not_blocked(self):
        slot = LeanSlot(env={}, clock=World().clock, sleep=World().sleep)
        original = subprocess.run
        try:
            def no_pgrep(*args, **kwargs):
                raise FileNotFoundError("pgrep")
            subprocess.run = no_pgrep
            self.assertIsNone(slot.running())
            self.assertEqual(slot.wait(100), 0.0)
        finally:
            subprocess.run = original

    def test_charge_wait_takes_the_wait_off_a_memcap_limit_only(self):
        wrapped = [sys.executable, "/x/scripts/memcap.py", "--cap-gb", "8", "--timeout", "3600", "--log", "l", "--", "lake", "build"]
        charged = charge_wait(wrapped, 45.0)
        self.assertEqual(charged[charged.index("--timeout") + 1], "3555")
        self.assertEqual(charged[:5] + charged[6:], wrapped[:5] + wrapped[6:])           # nothing else moves
        self.assertEqual(charge_wait(wrapped, 0.0), wrapped)
        plain = ["lake", "build", "--timeout", "7"]
        self.assertEqual(charge_wait(plain, 45.0), plain)                  # only a memcap invocation is rewritten
        self.assertEqual(charge_wait(wrapped, 99999.0)[wrapped.index("--timeout") + 1], "1")


class DeadlineUnit(unittest.TestCase):
    """`memcap.Deadline`: the one wall-clock deadline every Lean stage is cut from."""

    NOW = 1_800_000_000.0

    def deadline(self, env, stage_timeout=None):
        world = World()
        return memcap.Deadline.from_env(env, stage_timeout=stage_timeout, clock=world.clock, wall=lambda: self.NOW + world.now), world

    def test_the_deadline_is_the_job_start_plus_its_limit_minus_the_reserve(self):
        deadline, world = self.deadline({"JOB_STARTED_AT": str(self.NOW - 1000)})
        self.assertEqual(deadline.remaining(), 5400 - 420 - 1000)
        world.now += 100
        self.assertEqual(deadline.remaining(), 5400 - 420 - 1100)

    def test_the_limit_and_the_reserve_can_be_stated(self):
        deadline, _ = self.deadline({"JOB_STARTED_AT": str(self.NOW - 10), "POLICY_JOB_LIMIT_S": "1000", "POLICY_REPORT_RESERVE_S": "100"})
        self.assertEqual(deadline.remaining(), 1000 - 100 - 10)

    def test_a_stated_deadline_wins(self):
        deadline, _ = self.deadline({"POLICY_JOB_DEADLINE": str(self.NOW + 77), "JOB_STARTED_AT": str(self.NOW - 1000)})
        self.assertEqual(deadline.remaining(), 77)
        self.assertEqual(deadline.epoch(wall=lambda: self.NOW), self.NOW + 77)

    def test_without_a_job_clock_the_stage_budget_is_the_deadline(self):
        deadline, _ = self.deadline({}, stage_timeout=2400)
        self.assertEqual(deadline.remaining(), 2400)

    def test_with_nothing_there_is_no_deadline(self):
        deadline, _ = self.deadline({})
        self.assertEqual(deadline.remaining(), float("inf"))
        self.assertIsNone(deadline.epoch())
        self.assertEqual(deadline.cap("a stage", 1234), 1234)             # only the stage's own limit applies

    def test_values_that_are_not_finite_numbers_are_ignored(self):
        for bad in ("nan", "inf", "-inf", "", "x", "1e400", "\u0663"):
            with self.subTest(bad=bad):
                deadline, _ = self.deadline({"JOB_STARTED_AT": bad, "POLICY_JOB_DEADLINE": bad, "POLICY_JOB_LIMIT_S": bad}, stage_timeout=2400)
                self.assertEqual(deadline.remaining(), 2400)
                self.assertTrue(math.isfinite(deadline.remaining()))
        deadline, _ = self.deadline({"JOB_STARTED_AT": str(self.NOW - 10), "POLICY_JOB_LIMIT_S": "nan", "POLICY_REPORT_RESERVE_S": "-1"})
        self.assertEqual(deadline.remaining(), 5400 - 420 - 10)           # a bad limit or reserve is the default
        deadline, _ = self.deadline({}, stage_timeout=float("nan"))
        self.assertEqual(deadline.remaining(), float("inf"))

    def test_a_start_in_the_future_is_the_present(self):
        deadline, _ = self.deadline({"JOB_STARTED_AT": str(self.NOW + 99999)})
        self.assertEqual(deadline.remaining(), 5400 - 420)

    def test_a_stage_is_cut_to_what_is_left(self):
        deadline, world = self.deadline({"JOB_STARTED_AT": str(self.NOW - 4000)})            # 980 s left
        self.assertEqual(deadline.cap("the build", 7200), 980)
        self.assertEqual(deadline.cap("the build", 300), 300)
        self.assertEqual(deadline.cap("the build"), 980)
        world.now += 900
        self.assertEqual(deadline.cap("the build", 7200), 80)

    def test_a_stage_that_would_start_with_too_little_left_stops_and_names_itself(self):
        deadline, world = self.deadline({"JOB_STARTED_AT": str(self.NOW - 4000)})
        world.now += 925                                                  # 55 s left, a stage needs 60
        with self.assertRaises(memcap.StageBudgetExhausted) as stop:
            deadline.cap("ForShor's Lean build", 7200)
        self.assertIn("ForShor's Lean build", str(stop.exception))
        self.assertIn("55 s", str(stop.exception))
        world.now += 100                                                  # past the deadline
        with self.assertRaises(memcap.StageBudgetExhausted):
            deadline.cap("the Lean mirror")
        self.assertIn("0 s", str(memcap.StageBudgetExhausted("x", -45, 60)))   # never a negative count

    def test_the_default_reserve_and_limit_are_the_workflows(self):
        workflow = (ROOT / ".github" / "workflows" / "table-generation-submission.yml").read_text()
        limit, reserve = (int(re.search(rf"(?m)^\s*{name}=(\d+)$", workflow).group(1)) for name in ("LIMIT", "RESERVE"))
        self.assertEqual((limit, reserve), (int(memcap.JOB_LIMIT_S), int(memcap.REPORT_RESERVE_S)),
                         "the workflow's first step and `memcap.Deadline` must agree on the job's limit and the reporting reserve")


class CheckerRun(unittest.TestCase):
    """`run` of each checker: the wait is charged to the stage's limit, and a taken slot stops before Lean starts."""

    def check(self, module, call):
        calls = []

        def fake(cmd, **kw):
            calls.append((list(cmd), kw))
            return subprocess.CompletedProcess(cmd, 0, "", "")
        world = World(busy=2, frees_after=30)
        for name, value in (("SLOT", world.slot(poll=10)), ("run_group", fake), ("DEADLINE", memcap.Deadline())):
            self.addCleanup(setattr, module, name, getattr(module, name))
            setattr(module, name, value)
        call()
        return calls

    def test_the_band_checker_charges_the_wait_to_the_stage(self):
        calls = self.check(cbp, lambda: cbp.run(["lake", "build", "M"], Path("."), 100))
        self.assertEqual(calls[0][1]["timeout"], 70)                       # 100 s stage, 30 s waited

    def test_the_ptp_checker_charges_the_wait_to_the_stage(self):
        calls = self.check(ptp, lambda: ptp.run(["lake", "build", "M"], 100))
        self.assertEqual(calls[0][1]["timeout"], 70)

    def test_the_band_checker_does_not_wait_for_a_command_that_is_not_lean(self):
        calls = self.check(cbp, lambda: cbp.run(["cp", "a", "b"], Path("."), 100))
        self.assertEqual(calls[0][1]["timeout"], 100)

    def test_a_memcap_wrapped_stage_has_its_inner_limit_shortened_too(self):
        wrapped = [sys.executable, str(ROOT / "scripts" / "memcap.py"), "--cap-gb", "8", "--timeout", "100", "--", "lake", "env", "lean"]
        for module, call in ((cbp, lambda: cbp.run(wrapped, Path("."), 160)), (ptp, lambda: ptp.run(wrapped, 160))):
            with self.subTest(module=module.__name__):
                calls = self.check(module, call)
                cmd, kw = calls[0]
                self.assertEqual(cmd[cmd.index("--timeout") + 1], "70")    # inner limit 100 - 30
                self.assertEqual(kw["timeout"], 130)                       # outer limit 160 - 30: still inner + 60

    def test_a_hosted_runner_never_polls(self):
        world = World(busy=9)
        for name, value in (("SLOT", world.slot(env={"RUNNER_ENVIRONMENT": "github-hosted"})),
                            ("run_group", lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, "", ""))):
            self.addCleanup(setattr, cbp, name, getattr(cbp, name))
            setattr(cbp, name, value)
        cbp.run(["lake", "build", "M"], Path("."), 100)
        self.assertEqual(world.polls, 0)


def evidence_policy(tool):
    for path in sorted(EVIDENCE.glob("*/*.evidence.json")):
        record = json.loads(path.read_text())["record"]
        if record.get("tool") == tool and record.get("verdict") == "accepted":
            return json.loads(path.with_name(path.name.replace(".evidence.json", ".policy.json")).read_text())
    raise unittest.SkipTest(f"no accepted {tool} evidence in the archive")


class CheckerMain(unittest.TestCase):
    """The whole checkers, with Lean absent: two `lean` processes that never go away give a `timeout` rejection that names the cause,
    Lean is never started, and the stage is one the intake reports as Incomplete."""

    def run_main(self, module, args, tmp):
        started = []

        def fake(cmd, **kw):
            started.append(list(cmd))
            raise AssertionError(f"Lean was started although the slot never freed: {cmd}")
        world = World(busy=2)
        for name, value in (("SLOT", world.slot(env={memcap.SLOT_WAIT_ENV: "45"}, poll=15)), ("run_group", fake)):
            self.addCleanup(setattr, module, name, getattr(module, name))
            setattr(module, name, value)
        with contextlib.redirect_stdout(io.StringIO()):                    # the checker prints its record
            code = module.main(args)
        record = json.loads((tmp / "record.json").read_text())
        return code, record, started, world

    def assert_incomplete_timeout(self, code, record, started, world):
        self.assertEqual(code, 1)
        self.assertEqual(started, [])
        self.assertEqual(record["verdict"], "rejected")
        self.assertEqual(record["rejection"]["stage"], "timeout")
        self.assertIn("another Lean process held the slot", record["rejection"]["reason"])
        self.assertEqual(world.slept, 45.0)                                # the bounded wait, then the stop
        try:
            import intake_v2
        except Exception as error:                                         # the engine environment is not installed here
            self.skipTest(f"intake_v2 not importable: {error}")
        self.assertIn(record["rejection"]["stage"], intake_v2.INCOMPLETE_STAGES)

    def test_the_band_checker_stops_with_a_timeout_stage_when_the_slot_never_frees(self):
        with tempfile.TemporaryDirectory() as directory:
            tmp = Path(directory)
            (tmp / "policy.json").write_text(json.dumps(evidence_policy("check_banded_policy")))
            args = [str(tmp / "policy.json"), "--target-width", "2048", "--widths", "exact", "--fast", "--workdir", str(tmp / "work"),
                    "--out", str(tmp / "record.json")]
            self.assert_incomplete_timeout(*self.run_main(cbp, args, tmp))

    def test_the_ptp_checker_stops_with_a_timeout_stage_when_the_slot_never_frees(self):
        with tempfile.TemporaryDirectory() as directory:
            tmp = Path(directory)
            (tmp / ptp.INST).mkdir(parents=True)
            (tmp / "policy.json").write_text(json.dumps(evidence_policy("check_ptp_policy")))
            original_root, ptp.ROOT = ptp.ROOT, tmp                        # the checker writes its modules under ROOT: keep the repository clean
            try:
                args = [str(tmp / "policy.json"), "--target-width", "2048", "--widths", "exact", "--fast", "--out", str(tmp / "record.json")]
                self.assert_incomplete_timeout(*self.run_main(ptp, args, tmp))
            finally:
                ptp.ROOT = original_root


if __name__ == "__main__":
    unittest.main()
