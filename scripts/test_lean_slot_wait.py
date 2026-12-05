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
import contextlib
import io
import json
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

    def test_a_bad_setting_falls_back_to_the_default(self):
        for bad in ("", "soon", "nan-ish"):
            self.assertEqual(slot_wait_budget({memcap.SLOT_WAIT_ENV: bad}), 300.0)
        self.assertEqual(slot_wait_budget({memcap.SLOT_WAIT_ENV: "-5"}), 0.0)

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


class CheckerRun(unittest.TestCase):
    """`run` of each checker: the wait is charged to the stage's limit, and a taken slot stops before Lean starts."""

    def check(self, module, call):
        calls = []
        original = subprocess.run

        def fake(cmd, **kw):
            calls.append((list(cmd), kw))
            return subprocess.CompletedProcess(cmd, 0, "", "")
        world = World(busy=2, frees_after=30)
        module.SLOT = world.slot(poll=10)
        subprocess.run = fake
        try:
            call()
        finally:
            subprocess.run = original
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
        cbp.SLOT = world.slot(env={"RUNNER_ENVIRONMENT": "github-hosted"})
        original = subprocess.run
        subprocess.run = lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, "", "")
        try:
            cbp.run(["lake", "build", "M"], Path("."), 100)
        finally:
            subprocess.run = original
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
        original = subprocess.run

        def fake(cmd, **kw):
            if cmd[0] == "pgrep":
                return subprocess.CompletedProcess(cmd, 0, "1001\n1002\n", "")
            if cmd[0] in ("lake", "lean") or any(part in ("lake", "lean") for part in cmd):
                started.append(list(cmd))
                raise AssertionError(f"Lean was started although the slot never freed: {cmd}")
            return original(cmd, **kw)
        world = World(busy=2)
        module.SLOT = world.slot(env={memcap.SLOT_WAIT_ENV: "45"}, poll=15)
        subprocess.run = fake
        try:
            with contextlib.redirect_stdout(io.StringIO()):                # the checker prints its record
                code = module.main(args)
        finally:
            subprocess.run = original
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
