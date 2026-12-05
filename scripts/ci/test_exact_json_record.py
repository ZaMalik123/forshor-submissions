"""Regression fixture for PR 243: a tree's printed bands carry integers above 2^53 (points of 2^230), the publication scripts read the
verification record with JavaScript and write it back for the Python publisher, which hashes it. Before `a1dd241` (`exact_json.js`)
JSON.parse + JSON.stringify turned 1725436586697640946858688965569256363112777243042596638790631055949824 into 1.725436586697641e+69 and
the publisher refused two verified heads: "the record's printed tree does not match its digest".

`scripts/tests/large_integer_tree_verification.json` is the real record of that PR (only the keys read by the tests). With it: the digest the
Python verifier wrote still equals `digest_of(printed.raw)`; the JS round trip is exact and the Python digest of what JS wrote is the
record's (`scripts/test_policy_publication.js` pins the same record on the JS side); a double-converting round trip is detected by the
digest (negative control: without it the digest check would hold for any round trip). The same record also pins the full-qubits text and
axiom lists the verifier wrote before the root table (`evaluation/tree_route/tests/test_full_qubits_roots.py`).
unittest only (the contributor-cli job runs `unittest discover -s scripts/ci`); the node case is skipped where node is absent."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
for path in (REPO / "evaluation", REPO):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from tree_route.verify import digest_of  # noqa: E402

RECORD = REPO / "scripts" / "tests" / "large_integer_tree_verification.json"
EXACT_JSON = REPO / "scripts" / "ci" / "exact_json.js"
BIG = "1725436586697640946858688965569256363112777243042596638790631055949824"
SAFE = 2 ** 53


def leaves(value):
    if isinstance(value, dict):
        for item in value.values():
            yield from leaves(item)
    elif isinstance(value, list):
        for item in value:
            yield from leaves(item)
    else:
        yield value


class Pr243Record(unittest.TestCase):
    def setUp(self):
        self.text = RECORD.read_text(encoding="utf-8")
        self.record = json.loads(self.text)

    def test_the_record_carries_integers_a_double_cannot_hold_and_no_float(self):
        values = list(leaves(self.record["printed"]["raw"]))
        big = [n for n in values if type(n) is int and abs(n) > SAFE]
        self.assertGreaterEqual(len(big), 2)
        self.assertIn(int(BIG), big)
        self.assertIn(BIG, self.text)
        self.assertFalse([n for n in values if isinstance(n, float)])

    def test_the_digest_the_verifier_wrote_is_the_digest_of_the_printed_tree(self):
        self.assertEqual(digest_of(self.record["printed"]["raw"]), self.record["digest"])

    def test_a_round_trip_that_turns_big_integers_into_doubles_changes_the_digest(self):
        """The failure of PR 243 without JavaScript: every integer above 2^53 read as a double (as JSON.parse does) and written back
        (as JSON.stringify does: 1.725436586697641e+69). The control that gives the digest assertions their teeth."""
        doubled = json.loads(self.text, parse_int=lambda s: int(s) if abs(int(s)) <= SAFE else float(s))
        self.assertTrue([n for n in leaves(doubled["printed"]["raw"]) if isinstance(n, float)])
        self.assertIn("1.725436586697641e+69", json.dumps(doubled))
        self.assertNotEqual(digest_of(doubled["printed"]["raw"]), self.record["digest"])

    @unittest.skipIf(shutil.which("node") is None, "node is not installed")
    def test_the_javascript_round_trip_of_the_record_keeps_the_digest(self):
        """`parseExact`, a field set as the publisher sets its handle, `stringifyExact`; Python then recomputes the digest. The same
        file through JSON.parse / JSON.stringify must FAIL the digest (control), so the test sees the original defect."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "roundtrip.js").write_text(
                "const fs = require('fs');\n"
                f"const {{ parseExact, stringifyExact }} = require({json.dumps(str(EXACT_JSON))});\n"
                "const text = fs.readFileSync(process.argv[2], 'utf8');\n"
                "const exact = parseExact(text); exact.login = 'alice';\n"
                "fs.writeFileSync(process.argv[3], stringifyExact(exact));\n"
                "const plain = JSON.parse(text); plain.login = 'alice';\n"
                "fs.writeFileSync(process.argv[4], JSON.stringify(plain));\n", encoding="utf-8")
            subprocess.run(["node", str(tmp / "roundtrip.js"), str(RECORD), str(tmp / "exact.json"), str(tmp / "plain.json")],
                           check=True, timeout=60)
            exact_text = (tmp / "exact.json").read_text(encoding="utf-8")
            plain_text = (tmp / "plain.json").read_text(encoding="utf-8")
        exact, plain = json.loads(exact_text), json.loads(plain_text)
        self.assertEqual(exact["login"], "alice")
        self.assertIn(BIG, exact_text)
        self.assertNotIn("e+", exact_text)
        self.assertEqual(exact["printed"]["raw"], self.record["printed"]["raw"])
        self.assertEqual(digest_of(exact["printed"]["raw"]), self.record["digest"])
        self.assertIn("1.725436586697641e+69", plain_text)
        self.assertNotEqual(digest_of(plain["printed"]["raw"]), self.record["digest"])


if __name__ == "__main__":
    unittest.main()
