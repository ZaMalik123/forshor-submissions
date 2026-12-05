"""The attribute-opener bound of the CI source gate (`policy_source.MAX_ATTRIBUTE_OPENERS`).

ForShor's lexical shell gate rescans a file from every `@[` to its closing bracket, so a file of unclosed `@[` took 55 s at
40 KB and about an hour at 330 KB, with no timeout, while `validate` accepted it. The bound refuses such a file here, before
any Lean or ForShor work, with a deterministic message. Real policies carry no attribute at all.
"""
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import policy_source as ps
from policy_source import MAX_BYTES, validate

MAX_ATTRIBUTE_OPENERS = getattr(ps, 'MAX_ATTRIBUTE_OPENERS', 32)   # the number is the test's own, so it fails by behaviour before the bound exists
OPENER = re.compile(r'@\[|attribute\s*\[')

REPO = Path(__file__).resolve().parents[2]
SAFE = '''import ForShor.ShorVerification.Framework.Policy
namespace PolicySubmission
def points := #[1, 2, 3]
end PolicySubmission
'''


def with_helpers(count):
    """SAFE with `count` attribute-carrying helper definitions inside the namespace."""
    helpers = ''.join(f'@[inline] def helper{i} := {i}\n' for i in range(count))
    return SAFE.replace('end PolicySubmission', helpers + 'end PolicySubmission')


def real_policy_files():
    """Every policy file this repository ships: the starter templates and examples, the AQFT/readout test sources, and the
    submitted PolicyTemplate sources of the engine data."""
    patterns = [('evaluation/starter/pack/templates', '*.lean'), ('evaluation/starter/pack/examples', '*.lean'),
                ('evaluation/export_v2/pytests/data', '*.Policy.lean'),
                ('evaluation/engine/data/forshor_submitted', '*/PolicyTemplate.lean')]
    return sorted(path for folder, pattern in patterns for path in (REPO / folder).glob(pattern))


class AttributeBound(unittest.TestCase):
    def test_the_bound_is_exact(self):
        validate(with_helpers(MAX_ATTRIBUTE_OPENERS))                      # just under (at) the bound: accepted
        with self.assertRaisesRegex(ValueError, rf'{MAX_ATTRIBUTE_OPENERS + 1} attribute openers.*limit of {MAX_ATTRIBUTE_OPENERS}'):
            validate(with_helpers(MAX_ATTRIBUTE_OPENERS + 1))              # just over: refused, naming the count and the limit

    def test_the_bound_holds_at_the_byte_ceiling_in_both_directions(self):
        def at_ceiling(openers):
            """A file of exactly MAX_BYTES bytes: `openers` helpers, then comment lines, then one filler comment line."""
            source = with_helpers(openers)
            pad = '-- ' + 'x' * 100 + '\n'
            source += pad * ((MAX_BYTES - len(source.encode()) - 200) // len(pad))
            source += '--' + 'x' * (MAX_BYTES - len(source.encode()) - 2)
            self.assertEqual(len(source.encode()), MAX_BYTES)
            return source
        full = at_ceiling(MAX_ATTRIBUTE_OPENERS)
        validate(full)                                                     # the largest file with the most openers is accepted
        with self.assertRaisesRegex(ValueError, 'exceeds'):
            validate(full + 'x')                                           # one byte over the size limit
        with self.assertRaisesRegex(ValueError, 'attribute openers'):
            validate(at_ceiling(MAX_ATTRIBUTE_OPENERS + 1))                # one opener over, at the size limit

    def test_the_pathological_shapes_are_refused_at_once(self):
        shapes = {'unclosed openers on one line': '@[' * 20000,
                  'unclosed openers, one per line': '@[a\n' * 20000,
                  'closed openers': '@[a] ' * 20000,
                  'nested openers': '@[@[@[' * 7000,
                  'attribute command openers': 'attribute [a] ' * 20000}
        for name, body in shapes.items():
            with self.subTest(shape=name):
                started = time.monotonic()
                with self.assertRaisesRegex(ValueError, 'attribute openers'):
                    validate(SAFE + body)
                self.assertLess(time.monotonic() - started, 2.0)

    def test_the_count_is_taken_on_the_raw_source(self):
        # Comments and strings are counted too, so that no disagreement between this lexer and the gate's can hide an opener.
        for hidden in ('/- ' + '@[a] ' * (MAX_ATTRIBUTE_OPENERS + 1) + '-/\n', '-- ' + '@[a] ' * (MAX_ATTRIBUTE_OPENERS + 1) + '\n',
                       'def s := "' + '@[a] ' * (MAX_ATTRIBUTE_OPENERS + 1) + '"\n'):
            with self.subTest(hidden=hidden[:12]), self.assertRaisesRegex(ValueError, 'attribute openers'):
                validate(hidden + SAFE)

    def test_the_refusal_comes_before_the_lexer_runs(self):
        original = ps.strip_lean_comments
        ps.strip_lean_comments = lambda text: self.fail('the comment stripper ran before the attribute bound')
        try:
            with self.assertRaisesRegex(ValueError, 'attribute openers'):
                validate(SAFE + '@[' * (MAX_ATTRIBUTE_OPENERS + 1))
        finally:
            ps.strip_lean_comments = original

    def test_a_refusal_through_the_ci_entry_point_carries_the_message(self):
        command = [sys.executable, str(Path(ps.__file__)), '--stdin']
        refused = subprocess.run(command, input=SAFE + '@[' * 50000, text=True, capture_output=True, timeout=30)
        self.assertEqual(refused.returncode, 1)
        self.assertIn('50000 attribute openers', refused.stderr)
        self.assertEqual(subprocess.run(command, input=with_helpers(MAX_ATTRIBUTE_OPENERS), text=True, capture_output=True).returncode, 0)

    def test_every_real_policy_is_untouched_by_the_bound(self):
        files = real_policy_files()
        self.assertGreaterEqual(len(files), 30, 'the corpus of real policies must not be empty by accident')
        counts, accepted = [], 0
        for path in files:
            source = path.read_text(encoding='utf-8')
            counts.append(len(OPENER.findall(source)))
            try:
                validate(source)
                accepted += 1
            except ValueError as error:                                    # older sources may fail other rules; never this one
                self.assertNotIn('attribute openers', str(error), path)
        self.assertEqual(max(counts), 0)                                   # none uses an attribute: the bound is far from real use
        self.assertGreaterEqual(accepted, 12, 'the shipped templates, examples and AQFT sources all pass the whole gate')

    @unittest.skipUnless(os.environ.get('FORSHOR_LEXICAL_GATE'), 'set FORSHOR_LEXICAL_GATE to ForShor\'s scripts/check_template_lexical.sh')
    def test_the_gate_is_fast_on_the_worst_file_the_bound_admits(self):
        # The largest file `validate` accepts that is worst for the shell gate: the most unclosed openers over the most bytes.
        source = SAFE + '@[' * MAX_ATTRIBUTE_OPENERS + '\n' + 'x ' * ((MAX_BYTES - len(SAFE) - 200) // 2)
        validate(source)
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / 'Policy.lean'
            target.write_text(source)
            started = time.monotonic()
            subprocess.run(['bash', os.environ['FORSHOR_LEXICAL_GATE'], str(target)], capture_output=True, timeout=120)
            print(f'lexical gate on the worst admitted file: {time.monotonic() - started:.1f} s')
            self.assertLess(time.monotonic() - started, 60)


if __name__ == '__main__':
    unittest.main()
