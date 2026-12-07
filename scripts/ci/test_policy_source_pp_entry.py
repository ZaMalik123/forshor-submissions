"""The source gate recognises `def phaseProductEntry : String := "<40 hex>"` in one form, and reads an order-finding
design lexically as the archive reads it from the compiled document.

Recognition is lexical only; the publish job (`evaluation/archive_policy.py`) decides the rule again. Fails if a form
other than the shipped one is accepted, if a refusal loses its id, or if an axis the archive counts as an order-finding
design is not one here (or the reverse): the verifier would then refuse a PhaseProduct submission, or build a design
that names no entry."""
import sys
import unittest
from pathlib import Path

import policy_source as ps

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "evaluation"))
import archive_policy as ap  # noqa: E402

ID = "ab" * 20
HEAD = ('import ForShor.ShorVerification.Framework.ToomCookTable\nimport ForShor.ShorVerification.Framework.Policy\n'
        'import ForShor.ShorVerification.Submission.Decide\n')
FULL = 'import ForShor.ShorVerification.Framework.FullRunDesign\n'
AQFT = 'import ForShor.ShorVerification.Framework.AqftDriver\n'
CMP = 'import ForShor.ShorVerification.Framework.ComparatorChoice\n'
LEAF = 'import ForShor.ShorVerification.Framework.PhaseLeaf\n'
POLICY = 'def policy : ShorPolicySubmission where\n  bands := []\n  sorted := by decide\n\n'
ENTRY = f'def phaseProductEntry : String := "{ID}"\n'
HYBRID = 'def submittedComparator : Shor.ComparatorChoice := .hrsPPHybrid\n'


def src(body, head=HEAD, namespace='PolicySubmission'):
    return f'{head}namespace {namespace}\n\nopen Shor Operations\n\n{POLICY}{body}\nend {namespace}\n'


class Selector(unittest.TestCase):
    def test_the_shipped_form_is_read_and_a_file_without_the_name_is_unchanged(self):
        self.assertEqual(ps.declared_pp_entry(src(ENTRY)), ID)
        self.assertEqual(ps.declared_pp_entry(src(f'def phaseProductEntry:String:="{ID}"\n')), ID)
        self.assertIsNone(ps.declared_pp_entry(src('')))
        self.assertEqual(ps.declared_pp_entry(src(f'-- phaseProductEntry mentioned in a comment\n{ENTRY}')), ID)
        ps.validate(src(ENTRY + 'def submittedDesign : Shor.SubmissionDesign := { readout := .semiclassical }\n'))

    def test_every_other_mention_is_refused_with_its_id(self):
        for body, rule in ((f'def phaseProductEntry : String := "{ID.upper()}"\n', 'R:pp-input-form'),
                           (f'def phaseProductEntry : String := "{ID[:39]}"\n', 'R:pp-input-form'),
                           (f'def phaseProductEntry := "{ID}"\n', 'R:pp-input-form'),
                           (f'def phaseProductEntry : String :=\n  "{ID}"\n', 'R:pp-input-form'),
                           (f'private def phaseProductEntry : String := "{ID}"\n', 'R:pp-input-form'),
                           (f'@[simp]\ndef phaseProductEntry : String := "{ID}"\n', 'R:pp-input-form'),
                           (f'  def phaseProductEntry : String := "{ID}"\n', 'R:pp-input-form'),
                           (ENTRY + 'def other : String := phaseProductEntry\n', 'R:pp-input-form'),
                           (ENTRY + ENTRY, 'R:pp-input-twice'),
                           (ENTRY + f'def phaseProductEntry : String := "{"cd" * 20}"\n', 'R:pp-input-twice')):
            with self.subTest(body=body):
                with self.assertRaises(ValueError) as caught:
                    ps.declared_pp_entry(src(body))
                self.assertTrue(str(caught.exception).startswith(ps.PP_ENTRY_REFUSAL), caught.exception)
                self.assertIn(f'({rule})', str(caught.exception))
                with self.assertRaisesRegex(ValueError, rule):
                    ps.validate(src(body))

    def test_a_phase_triple_product_file_takes_no_entry(self):
        with self.assertRaises(ValueError) as caught:
            ps.declared_pp_entry(src(ENTRY, namespace='PTPPolicySubmission'))
        self.assertIn('(R:pp-input-ptp)', str(caught.exception))


#: One declaration per archive axis (`archive_policy.KIND_DEFAULT`), each a file the gate accepts, with the axis value
#: the publish job records for it.
AXES = {
    'readout': (src('def submittedDesign : Shor.SubmissionDesign := { readout := .semiclassical }\n'), 'semiclassical'),
    'design': (src('def submittedFullRunDesign : Shor.FullRunDesign :=\n  { exponent := some ⟨.catalytic, .exact⟩ }\n', HEAD + FULL),
               {'exponent': {'backend': 'catalytic', 'target': 'exact'}}),
    'comparator': (src(HYBRID, HEAD + CMP), {'comparator': ap.HYBRID_COMPARATOR}),
    'synthesis': (src(HYBRID + 'def submittedFullRunDesign : Shor.FullRunDesign :=\n  { synthesis := some .fallback }\n', HEAD + CMP + FULL),
                  {'data': 'fallback'}),
    'aqft': (src('def submittedAqftDriver : Shor.AqftDriver := { work := .classic 5 }\n', HEAD + AQFT), {'schema': ap.AQFT_SCHEMA}),
    'leaf': (src('def submittedPhaseLeaf : Shor.PhaseLeaf := .cma ⟨25, 5, by decide, by decide, by decide⟩\n', HEAD + LEAF),
             {'schema': ap.LEAF_SCHEMA, 'form': 'cma'}),
    'fullPrimitive': (src('def submittedPrimitive : Shor.PrimitiveSynthesis := .catalyticB2\n'), 'catalyticB2'),
    'primitive': (src('def submittedPrimitive : Shor.PrimitiveSynthesis := .adaptiveB3\n'), 'adaptiveB3'),
    'adder': (src('def slicedAdd : Bool := true\n'), 'sliced'),
}


class OrderFindingDesign(unittest.TestCase):
    def test_every_axis_is_a_design_here_exactly_when_the_archive_counts_it_as_one(self):
        self.assertEqual(sorted(AXES), sorted(ap.KIND_DEFAULT), 'one declaration per archive axis')
        for axis, (source, value) in AXES.items():
            with self.subTest(axis=axis):
                ps.validate(source)
                self.assertEqual(bool(ps.declared_order_finding_design(source)),
                                 bool(ap.order_finding_axes({**ap.KIND_DEFAULT, axis: value})))
        self.assertFalse(ps.declared_order_finding_design(src('')))

    def test_a_synthesis_method_never_stands_alone(self):
        # The gate refuses a synthesis method without the semiclassical readout or the comparator, so a file that reaches
        # the parity test above with one always declares another design too; the archive counts the axis by itself.
        source = src('def submittedFullRunDesign : Shor.FullRunDesign :=\n  { synthesis := some .fallback }\n', HEAD + FULL)
        with self.assertRaises(ValueError):
            ps.declared_order_finding_design(source)
        self.assertTrue(ap.order_finding_axes({**ap.KIND_DEFAULT, 'synthesis': {'data': 'fallback'}}))

    def test_the_all_exact_driver_is_no_design(self):
        self.assertFalse(ps.declared_order_finding_design(src('def submittedAqftDriver : Shor.AqftDriver := { }\n', HEAD + AQFT)))


if __name__ == '__main__':
    unittest.main()
