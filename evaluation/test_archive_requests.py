"""The archive keys of every freed row, read off the WHOLE publish request the integrated producer builds for it (unittest, standard library only).

`scripts/ci/freeing_data/freeing_requests.json.gz` holds one request per freed row (the site's `contracts/fixtures/v2/freeing-requests.json.gz`: the
same bytes the site's `tests/freeing-requests.test.ts` sends through `parsePublishRequest` and the publisher), built by the integrated producer's own
request builders (`export_v2.request`) with no Lean. For each of them this module

  * derives the archive axes the request determines (`archive_policy.axes_of_request`) and writes the entry through `write_policy`, as the intake would;
  * checks that no two rows have the same result kind (`entry_kind`): each freed row is a result of its own, not a repeat of its unfreed twin or of
    another row;
  * checks that the archive and the publisher agree on a participant's second result of one policy (same readout, same leaf and adder: refused by the
    full-board readout rule; a leaf or sliced twin: a variant), and that another participant's is allowed.
"""
from __future__ import annotations

import contextlib
import gzip
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
FIXTURE = ROOT / "scripts" / "ci" / "freeing_data" / "freeing_requests.json.gz"
sys.path.insert(0, str(HERE))
import archive_policy as ap  # noqa: E402

SOURCE = "namespace PolicySubmission\n-- the file\n"
#: request name -> the freed row it stands for (`tests/freeing-requests.test.ts` ROW_OF: the same table); TWINS are the unfreed requests of the same builders.
ROW_OF = {
    "A1-hybrid-steps-125": "A1", "A1-hybrid-step2": "A1", "A1-hybrid-cuts85-steps-125": "A1", "A1-hybrid-cuts85-t125-steps-125": "A1",
    "A1-hybrid-data-catalytic-steps-125": "A1", "A1-hybrid-comparator-catalytic-step2": "A1",
    "A2-step4-fallback-no-leaf": "A2", "A2-step4-mixed-fallback-no-leaf": "A2",
    "B1-comparator-exact-beside-members85": "B1", "B1-work-exact-beside-t1-cut": "B1", "B1-data-exact-beside-t125-cuts": "B1",
    "B2-125-route-B-Y-alone": "B2", "B2-125-route-B-ext-alone": "B2", "B3A-route-A-comparator-catalytic-approximate": "B3-A",
    "C1-driver-beside-hybrid-cma-leaf": "C1", "C1-driver-beside-hybrid-rotations-leaf": "C1", "C1-driver-beside-hybrid-uniform-leaf": "C1",
    "C2-driver-steps-125": "C2", "C2-driver-step2-step4": "C2", "C2-driver-scratch-catalytic-step2": "C2",
    "C3-b2-step2": "C3", "C3-b2-steps-1245": "C3", "C3-b2-data-catalytic-step2": "C3",
    "c4-global-fallback-request": "C4", "c4-leaf-rotations-fallback-request": "C4", "c5-b2-beside-driver-request": "C5",
    "E1-steps-125-global-fallback": "E1", "E1-steps-125-step4-mixed": "E1", "E1-data-catalytic-step2-global-fallback": "E1", "E1-hybrid-steps-global-fallback": "E1",
    "E3-hybrid-comparator-rs-on-catalytic": "E3", "E3-hybrid-data-rs-on-catalytic": "E3",
    "f2-leaf-direct": "F2", "f2-leaf-fallback": "F2", "f2-leaf-mixed_fallback": "F2", "f3-b2-1e-2": "F3",
    "H5-step4-fallback-rotations-leaf-mixed": "H5", "H5-step4-fallback-cma-leaf": "H5",
    "H7-b2-step2-global-fallback": "H7", "H7-b2-data-catalytic-step2-global-mixed": "H7", "H7-b2-step2-work-fallback-named": "H7",
    "d1-hybrid": "D1", "d2-aqft": "D2", "d3-tree": "D3", "d4-ptp": "D4", "d5-b2": "D5",
    "pp-scratch-request": "I1", "ptp-scratch-request": "I1",
    "co:g1-exponent-families": "G1", "co:g1-exponent-and-steps": "G1", "co:g1-exponent-families-steps": "G1",
    "co:g2-design-and-method": "G2", "co:g2-design-global-direct": "G2", "co:g2-design-exponent-site-method": "G2", "co:g2-design-data-site-method": "G2",
    "co:g2-design-step-site-method": "G2", "co-hybrid:hybrid-exponent-method": "G2", "co-hybrid:hybrid-exponent-global-method": "G2",
    "co:g3-leaf-beside-design": "G3", "co:g3-leaf-beside-methods": "G3", "co:g3-leaf-beside-global-method": "G3",
}
TWINS = ["co-base", "co-hybrid:hybrid-plain", "c4-base-driver", "base:hybrid", "base:reference", "base:reference-driver", "pp-plain-request",
         "ptp-plain-request", "d1-hybrid:plain", "d2-aqft:plain", "d3-tree:plain", "d4-ptp:plain", "d5-b2:plain"]
#: Pairs of rows that are one archive key on purpose (none): a pair listed here would be a gap, named with the axis that the intake passes and the request does not.
KNOWN_SAME_KIND: set = set()


def load() -> dict:
    return json.loads(gzip.decompress(FIXTURE.read_bytes()))["requests"]


def board_of(request: dict) -> str:
    return "ptp" if request["submission"]["boards"] == ["ptp"] else "pp"


def verification_of(request: dict, created: str) -> dict:
    return {"digest": request["submission"]["policyDigest"], "mode": request["priced"][0]["panel"]["policyJson"]["mode"], "board": board_of(request),
            "policy": {"bands": []}, "createdAt": created, "envelope": {"record": {"verdict": "accepted"}}, "leanSource": SOURCE,
            "leanSha256": ap.sha256(SOURCE)}


def kind_text(kind: dict) -> str:
    return json.dumps(kind, sort_keys=True)


@contextlib.contextmanager
def pre_entry_rule():
    """Write as the archive did before an order-finding submission named a PhaseProduct-board entry (R:pp-input-*): these
    tests are about the keys the requests determine, not about the entry rule (`test_archive_pp_entry_freeing.py`)."""
    real = ap.order_finding_axes
    ap.order_finding_axes = lambda kind: []
    try:
        yield
    finally:
        ap.order_finding_axes = real


class Checkout:
    def __init__(self, test: unittest.TestCase):
        tmp = tempfile.TemporaryDirectory()
        test.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        (self.path / ap.INDEX_PATH).parent.mkdir(parents=True)
        self.clock = 0

    def put(self, request: dict, head: str, login: str, **extra) -> bool:
        self.clock += 1
        axes = ap.axes_of_request(request)
        with pre_entry_rule():
            return ap.write_policy(self.path, verification_of(request, f"2026-12-01T10:{self.clock:02d}:00Z"), login=login, pull=self.clock,
                                   head_sha=head, run_id="9", source=SOURCE, **axes, **extra)

    def entry(self, head: str) -> dict:
        return next(p for p in ap.read_index(self.path)["policies"] if p["policy_id"] == head)


class FreedRowKeys(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.requests = load()

    def test_every_row_and_twin_request_is_in_the_fixture(self):
        self.assertEqual([n for n in [*ROW_OF, *TWINS] if n not in self.requests], [])

    def test_every_request_is_archived_through_write_policy_and_reads_back_as_its_own_kind(self):
        kinds = {}
        for name in [*ROW_OF, *TWINS]:
            request = self.requests[name]
            c = Checkout(self)
            self.assertTrue(c.put(request, "a1" * 20, "participant"), name)
            entry = c.entry("a1" * 20)
            ap.check_entry(entry)
            axes = ap.axes_of_request(request)
            # every axis the request determines is what the entry records, and nothing else is recorded
            kind = ap.entry_kind(entry)
            for axis, keyword in (("comparator", "comparator"), ("fullPrimitive", "full_primitive"), ("aqft", "aqft"), ("adder", "adder"), ("design", "design"),
                                  ("negation", "negation"), ("steps", "steps"), ("synthesis", "synthesis"), ("leaf", "leaf")):
                if keyword in axes:
                    self.assertEqual(kind.get(axis), json.loads(json.dumps(axes[keyword])) if axis != "synthesis" else dict(sorted(axes[keyword].items())), f"{name}: {axis}")
                else:
                    self.assertIsNone(kind.get(axis), f"{name}: {axis} recorded though the request does not name it")
            kinds[name] = kind_text({k: v for k, v in kind.items()})
        # no two requests are one result: a freed row is never the same archive key as its unfreed twin or as another row
        seen = {}
        clashes = []
        for name, text in kinds.items():
            key = (self.requests[name]["submission"]["policyDigest"], text)
            if key in seen and (seen[key], name) not in KNOWN_SAME_KIND and not (seen[key] in TWINS and name in TWINS):   # two unfreed twins may be one result
                clashes.append((seen[key], name))
            seen.setdefault(key, name)
        self.assertEqual(clashes, [])

    def test_the_steps_key_is_recorded_for_the_composed_rows_and_for_nothing_else(self):
        for name, row in ROW_OF.items():
            steps = ap.steps_of_request(self.requests[name])
            composed = row in ("A1", "C2", "C3", "H7", "E1")
            has_steps = "step" in name.lower() and "step4-fallback" not in name and "step4-mixed" not in name and "site-method" not in name
            if composed and name in ("C3-b2-step2", "H7-b2-step2-work-fallback-named") or name.startswith(("A1", "C2", "C3-b2-steps", "E1-steps", "E1-data", "E1-hybrid", "H7-b2-data", "H7-b2-step2-global")):
                self.assertIsNotNone(steps, name)
            if not composed:
                self.assertIsNone(steps, f"{name}: a row that is not composed records no steps")
        # the key is the declared ceilings and nothing the panels computed
        steps = ap.steps_of_request(self.requests["A1-hybrid-steps-125"])
        self.assertEqual(steps, {s: {"backend": "catalytic", "max_error": "2e-4"} for s in ("step1", "step2", "step5")})
        self.assertEqual(ap.steps_of_request(self.requests["C2-driver-step2-step4"]),
                         {"step2": {"backend": "catalytic", "max_error": "75e-5"}, "step4": {"backend": "catalytic", "max_error": "245e-5"}})

    def test_steps_distinguish_a_composed_row_from_its_unfreed_twin(self):
        twin, row = self.requests["base:hybrid"], self.requests["A1-hybrid-steps-125"]
        self.assertEqual(ap.axes_of_request(twin)["comparator"], ap.axes_of_request(row)["comparator"])   # the comparator key alone could not
        self.assertNotIn("steps", ap.axes_of_request(twin))
        self.assertIn("steps", ap.axes_of_request(row))
        c = Checkout(self)
        c.put(twin, "a1" * 20, "participant")
        with self.assertRaisesRegex(ap.DuplicatePolicy, "full-board readout rule"):      # not "the readout variant planner": they are two results
            c.put(row, "a2" * 20, "participant")
        self.assertEqual([p["policy_id"] for p in ap.read_index(c.path)["policies"]], ["a1" * 20])

    def test_two_step_sets_of_one_policy_are_two_results_and_one_repeat_is_one(self):
        a, b = self.requests["A1-hybrid-steps-125"], self.requests["A1-hybrid-step2"]
        self.assertNotEqual(ap.steps_of_request(a), ap.steps_of_request(b))
        c = Checkout(self)
        c.put(a, "a1" * 20, "participant")
        with self.assertRaisesRegex(ap.DuplicatePolicy, "full-board readout rule"):
            c.put(b, "a2" * 20, "participant")                       # a second measured full-board design of one policy: refused, as the publisher refuses it
        with self.assertRaisesRegex(ap.DuplicatePolicy, "readout variant planner"):
            c.put(a, "a3" * 20, "participant")                       # the same result again: the repeat it has always been
        # another participant's is allowed and recorded as a repeat the rules allow
        dups: list = []
        self.assertTrue(c.put(b, "a4" * 20, "someoneelse", duplicates=dups))
        self.assertEqual(len(dups), 1)

    def test_the_archive_and_the_publisher_agree_on_a_second_result_of_one_policy(self):
        """`tests/freeing-requests.test.ts` publishes the same pairs: refused with `already has the semiclassical design for this policy`
        unless a leaf or the sliced adder tells the two apart (then a variant row of its own); another participant's is accepted."""
        base = self.requests["A1-hybrid-steps-125"]
        refused = told = 0
        for name, request in ((n, self.requests[n]) for n in ROW_OF):
            if name == "A1-hybrid-steps-125" or not request["submission"]["verification"].get("readout") or "full" not in request["submission"]["boards"] \
                    or request["submission"]["policyDigest"] != base["submission"]["policyDigest"]:
                continue
            variant = "leaf" in ap.axes_of_request(request) or "adder" in ap.axes_of_request(request)
            c = Checkout(self)
            c.put(base, "a1" * 20, "participant")
            if variant:
                self.assertTrue(c.put(request, "a2" * 20, "participant"), name)
                told += 1
            else:
                with self.assertRaises(ap.DuplicatePolicy, msg=name):
                    c.put(request, "a2" * 20, "participant")
                refused += 1
            self.assertTrue(c.put(request, "a3" * 20, "someoneelse", duplicates=[]), f"{name}: another participant")
        self.assertGreaterEqual(refused, 15)
        self.assertGreaterEqual(told, 5)

    def test_a_malformed_steps_key_is_refused_and_writes_nothing(self):
        c = Checkout(self)
        request = self.requests["A1-hybrid-steps-125"]
        for bad in ({"step3": {"backend": "catalytic", "max_error": "1e-3"}}, {"step1": {"backend": "fallback", "max_error": "1e-3"}}, {},
                    {"step1": {"backend": "catalytic"}}, {"step1": {"backend": "catalytic", "max_error": ""}}, "step1"):
            with self.assertRaises(ap.ArchiveRefused, msg=str(bad)):
                ap.write_policy(c.path, verification_of(request, "2026-12-01T10:01:00Z"), login="p", pull=1, head_sha="a1" * 20, run_id="9",
                                source=SOURCE, **{**ap.axes_of_request(request), "steps": bad})
        self.assertEqual(ap.read_index(c.path)["policies"], [])
        with self.assertRaises(ap.ArchiveRefused):                    # steps are priced on the PhaseProduct run only
            ap.plan_readout_variant({"schema": ap.INDEX_SCHEMA, "policies": []}, digest="d" * 16, login="p", head_sha="a1" * 20, readout="semiclassical",
                                    board="ptp", mode="PhaseTripleProduct", steps={"step2": {"backend": "catalytic", "max_error": "1e-3"}})

    def test_the_legacy_entry_is_unchanged_by_the_steps_axis(self):
        c = Checkout(self)
        c.clock += 1
        v = verification_of(self.requests["co-base"], "2026-12-01T10:01:00Z")
        self.assertTrue(ap.write_policy(c.path, v, login="p", pull=1, head_sha="a1" * 20, run_id="9", source=SOURCE))
        self.assertNotIn("steps", c.entry("a1" * 20))
        self.assertEqual(ap.entry_kind(c.entry("a1" * 20)), ap.KIND_DEFAULT)


if __name__ == "__main__":
    unittest.main()
