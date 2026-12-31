"""The Lean-pin opt-in gate (`policy_source.OPTIN_LIFTED_AT_PIN`).

Every pair the verifier's pinned ForShor refuses is refused at intake, before any build, with that commit's own message;
a pin move lifts a rule only through `OPTIN_LIFTED_AT_PIN`, and an unlisted commit lifts nothing."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts' / 'ci'))
sys.path.insert(0, str(ROOT / 'evaluation' / 'rust_v2'))

import policy_source as ps  # noqa: E402

OLD_PIN = '6230a6a4981a3395f9d195edd571e5e3b91863c9'
PIN = '247c2a7d71e78c5b02abf69f6abdb0932043fd8e'
HEAD = 'import ForShor.ShorVerification.Framework.Policy\n'
B3 = 'def submittedPrimitive : Shor.PrimitiveSynthesis := .adaptiveB3'
B2 = 'def submittedPrimitive : Shor.PrimitiveSynthesis := .catalyticB2'
MEASURED = 'def submittedDesign : Shor.SubmissionDesign := { readout := .semiclassical }'
HYBRID = ps.SHIPPED_HYBRID_FORM
SHAVE = 'def submittedOverflow : Shor.OverflowMode := .shave'
DRIVER = 'def submittedAqftDriver : Shor.AqftDriver := { work := .directCT 85 }'


def design(value):
    return f'def submittedFullRunDesign : Shor.FullRunDesign := {value}'


QFT = design('{ data := some ⟨.rossSelinger, .approximate ⟨25, 100000, by decide, by decide, by decide⟩⟩ }')
STEP2 = design('{ step2 := some (.catalytic 1 10000) }')
STEP4 = design('{ step4 := some (.catalytic 1 10000) }')
GLOBAL = design('{ synthesis := some .fallback }')
WORK_METHOD = design('{ workRotations := some .fallback }')


def source(*declarations, namespace='PolicySubmission'):
    body = ''.join(d + '\n' for d in declarations)
    return f'{HEAD}namespace {namespace}\n{body}def points := #[1, 2, 3]\nend {namespace}\n'


#: rule -> a submission that breaks it (and, where Lean's order puts one first, the earlier rule it also breaks).
CASES = {
    'exclusive': source(MEASURED, QFT, B3),
    'comparatorExclusive': source(HYBRID, B3),
    'comparatorCatalyticStep': source(MEASURED, HYBRID, STEP4),
    'catalyticStepPrimitive': source(MEASURED, STEP2, B3),
    'primitiveGlobalSynthesis': source(MEASURED, GLOBAL, B3),
    'aqftExclusive': source(MEASURED, DRIVER, B3),
    'aqftSynthesis': source(MEASURED, DRIVER, WORK_METHOD),
    'shavePrimitivePTP': source(SHAVE, B3, namespace='PTPPolicySubmission'),
}
#: Rules the gate's earlier full-run check already refuses by its own named rule (the text main has always shown); the
#: opt-in gate runs last so that text does not move, and still names the rule in `optin_refused`.
REFUSED_EARLIER = {'comparatorCatalyticStep': 'a catalytic phase-product step (`step4`) beside'}


DRIVER_DATA = 'def submittedAqftDriver : Shor.AqftDriver := { dataCarry := .directCT 85 }'
GLOBAL_MIXED = design('{ synthesis := some .mixedFallback }')
DATA_METHOD = design('{ dataRotations := some .fallback }')
STEP4_FIELD = design('{ step4 := some (.catalytic 1 10000) }')
#: rule -> two submissions that break it and nothing else the opt-in gate knows: refused at 6230a6a, accepted at the b3 pin.
LIFT_EXAMPLES = {
    'exclusive': (source(MEASURED, QFT, B3), source(QFT, B3)),
    'comparatorExclusive': (source(HYBRID, B3), source(MEASURED, HYBRID, B3)),
    'comparatorCatalyticStep': (source(MEASURED, HYBRID, STEP4), source(HYBRID, STEP4_FIELD)),
    'catalyticStepPrimitive': (source(MEASURED, STEP2, B3), source(STEP4, B3)),
    'primitiveGlobalSynthesis': (source(MEASURED, GLOBAL, B3), source(GLOBAL_MIXED, B3)),
    'aqftExclusive': (source(MEASURED, DRIVER, B3), source(DRIVER_DATA, B3)),
    'aqftSynthesis': (source(MEASURED, DRIVER, WORK_METHOD), source(DRIVER_DATA, DATA_METHOD)),
}


class PinnedTable(unittest.TestCase):
    def test_the_verifier_pin_is_listed_and_lifts_the_b3_rankable_rules(self):
        pinned = json.loads((ROOT / 'evaluation/policy-trees.json').read_text())['forshor']['ref']
        self.assertEqual(pinned, PIN)
        self.assertEqual(ps.optin_lifted(), ps.OPTIN_B3_RANKABLE_LIFT)
        self.assertEqual(ps.OPTIN_LIFTED_AT_PIN[PIN], ps.OPTIN_B3_RANKABLE_LIFT)
        self.assertEqual(len(ps.OPTIN_B3_RANKABLE_LIFT), 7)

    def test_the_previous_pin_stays_listed_and_lifts_nothing(self):
        self.assertEqual(ps.OPTIN_LIFTED_AT_PIN[OLD_PIN], frozenset())

    def test_new_pin_lifts_seven_rules(self):
        self.assertEqual(set(LIFT_EXAMPLES), set(ps.OPTIN_B3_RANKABLE_LIFT))
        for rule, examples in LIFT_EXAMPLES.items():
            self.assertEqual(len(examples), 2)
            for n, text in enumerate(examples):
                stripped = ps.strip_lean_comments(text)
                with self.subTest(rule=rule, example=n):
                    self.assertIn(rule, ps.optin_refused(stripped))
                    with self.assertRaises(ValueError):
                        ps.check_optin_pinned(stripped, OLD_PIN)
                    ps.check_optin_pinned(stripped, PIN)

    def test_unlisted_ref_lifts_nothing(self):
        self.assertEqual(ps.optin_lifted('0' * 40), frozenset())
        for text in sum(LIFT_EXAMPLES.values(), ()):
            with self.assertRaises(ValueError):
                ps.check_optin_pinned(ps.strip_lean_comments(text), '0' * 40)
        self.assertEqual(ps.optin_lifted(None), ps.OPTIN_LIFTED_AT_PIN.get(ps.pinned_forshor_ref(), frozenset()))

    def test_every_rule_names_its_pinned_definition_and_message(self):
        for rule, (lean, menu, rid, text) in ps.OPTIN_PINNED_RULES.items():
            with self.subTest(rule=rule):
                self.assertTrue(lean.endswith('.' + rule), lean)
                self.assertIn(lean, text)
                self.assertTrue(rid.startswith('R:'))
                self.assertTrue(menu)

    def test_ptp_shave_b3_still_refused(self):
        text = CASES['shavePrimitivePTP']
        _, _, rid, message = ps.OPTIN_PINNED_RULES['shavePrimitivePTP']
        self.assertIn('shavePrimitivePTP', ps.optin_refused(ps.strip_lean_comments(text)))
        for ref in (PIN, None):
            with self.subTest(ref=ref):
                with self.assertRaises(ValueError) as caught:
                    ps.check_optin_pinned(ps.strip_lean_comments(text), ref)
                self.assertEqual(str(caught.exception), f'{rid}: {message}')
        self.assertTrue(message.startswith('submittedOverflow := .shave together with submittedPrimitive := .adaptiveB3 is not '
                                           'accepted on the PhaseTripleProduct board (R:shave-primitive, '
                                           'Shor.ShaveRule.shavePrimitivePTP)'))

    def test_the_b3_rankable_lift_keeps_the_ptp_shave_rule(self):
        self.assertNotIn('shavePrimitivePTP', ps.OPTIN_B3_RANKABLE_LIFT)
        self.assertLessEqual(ps.OPTIN_B3_RANKABLE_LIFT, set(ps.OPTIN_PINNED_RULES))
        self.assertEqual(set(CASES), set(ps.OPTIN_PINNED_RULES))


class RefusedAtIntakeToday(unittest.TestCase):
    """For each rule: the hosted gate (`validate`) and the Lean-source bridge refuse it with the pinned message, at the previous
    pin for the seven lifted rules and at the live pin for the one that stays refused."""

    def test_each_rule_is_refused_by_the_source_gate_with_the_pinned_message(self):
        for rule, text in CASES.items():
            _, _, rid, message = ps.OPTIN_PINNED_RULES[rule]
            with self.subTest(rule=rule):
                self.assertIn(rule, ps.optin_refused(ps.strip_lean_comments(text)))
                if rule in ps.optin_lifted():
                    with self.assertRaises(ValueError) as caught:
                        ps.check_optin_pinned(ps.strip_lean_comments(text), OLD_PIN)
                    self.assertIn(f'{rid}: {message}', str(caught.exception))
                    continue
                with self.assertRaises(ValueError) as caught:
                    ps.validate(text)
                self.assertIn(REFUSED_EARLIER.get(rule, f'{rid}: {message}'), str(caught.exception))

    def test_each_rule_is_refused_by_the_lean_source_bridge(self):
        import legacy_lean_bridge as bridge
        for rule, text in CASES.items():
            _, _, rid, message = ps.OPTIN_PINNED_RULES[rule]
            with self.subTest(rule=rule):
                if rule in ps.optin_lifted():
                    continue          # the bridge reads the live pin, which admits it: see test_new_pin_lifts_seven_rules
                with self.assertRaises(Exception) as caught:
                    bridge.translate_lean_source(text)
                self.assertIn(REFUSED_EARLIER.get(rule, message), str(caught.exception))

    def test_lifting_a_rule_at_a_listed_pin_releases_exactly_that_rule(self):
        ref = 'f' * 40
        try:
            for rule, text in CASES.items():
                with self.subTest(rule=rule):
                    ps.OPTIN_LIFTED_AT_PIN[ref] = frozenset(set(ps.OPTIN_PINNED_RULES) - {rule})
                    with self.assertRaises(ValueError):
                        ps.check_optin_pinned(ps.strip_lean_comments(text), ref)
                    ps.OPTIN_LIFTED_AT_PIN[ref] = frozenset(ps.OPTIN_PINNED_RULES)
                    ps.check_optin_pinned(ps.strip_lean_comments(text), ref)
        finally:
            ps.OPTIN_LIFTED_AT_PIN.pop(ref, None)

    def test_pairs_the_pin_admits_are_not_touched(self):
        for text in (source(MEASURED, QFT, B2), source(HYBRID, B2), source(MEASURED, STEP2, B2), source(MEASURED, DRIVER, B2),
                     source(B3), source(MEASURED, HYBRID, STEP2), source(HYBRID, DRIVER, WORK_METHOD.replace('work', 'data')),
                     source(MEASURED, DRIVER, design('{ dataRotations := some .fallback }')),
                     source(B3, namespace='PTPPolicySubmission'), source(SHAVE, B2, namespace='PTPPolicySubmission'),
                     source(B3, 'def submittedFullRunDesign : Shor.FullRunDesign := .reference')):
            with self.subTest(text=text):
                self.assertEqual(ps.optin_refused(ps.strip_lean_comments(text)), [])

    def test_comments_do_not_trip_the_gate(self):
        text = source(MEASURED, QFT, '-- ' + B3)
        self.assertEqual(ps.optin_refused(ps.strip_lean_comments(text)), [])


class CrossRoute(unittest.TestCase):
    """A b3 design written as Policy.lean and the same design as the compiled document (policy.json route) gets one verdict:
    admitted at the b3 pin by both gates, refused at the previous pin by the source gate."""

    @staticmethod
    def measured_doc():
        import gzip
        data = ROOT / 'evaluation' / 'export_v2' / 'pytests' / 'data' / 'readout_submitted_931bbf1.json.gz'
        return json.loads(gzip.decompress(data.read_bytes()))['document']

    def test_cross_route_same_verdict(self):
        sys.path.insert(0, str(ROOT / 'evaluation'))
        import copy
        import intake_v2
        try:
            from export_v2 import steps_compose
        except ImportError as exc:
            self.skipTest(f'requires export_v2 engine environment: {exc}')
        b3 = {'schema': 'forshor.primitive-selection/v1', 'scope': 'pp', 'backend': 'adaptive-b3'}
        driver = {'schema': 'forshor.aqft-driver/v1', 'work': {'choice': 'directCT', 't': 85}}

        def full_run(**body):
            return {'schema': 'forshor.full-run-selection/v1', 'design': {'schema': 'forshor.design-local/v1', **body}}

        step = {'schema': 'forshor.full-run-selection/v1',
                'design': {'schema': 'forshor.design-local/v1', 'phase_product': {'step2': {'backend': 'catalytic'}}}}
        base = {**copy.deepcopy(self.measured_doc()), 'submitted_primitive': b3}
        pairs = {
            'aqftExclusive': (source(MEASURED, DRIVER, B3), {**base, 'submitted_aqft_driver': driver}),
            'primitiveGlobalSynthesis': (source(MEASURED, GLOBAL, B3),
                                         {**base, 'submitted_full_run': full_run(synthesis={'global': 'fallback'})}),
            'comparatorExclusive': (source(HYBRID, B3), {**base, 'submitted_comparator': intake_v2.COMPARATOR_LABEL}),
            'catalyticStepPrimitive': (source(MEASURED, STEP2, B3), {**base, 'submitted_full_run': step}),
        }
        for rule, (text, document) in pairs.items():
            with self.subTest(rule=rule):
                stripped = ps.strip_lean_comments(text)
                self.assertIn(rule, ps.optin_refused(stripped))
                ps.check_optin_pinned(stripped, PIN)                        # Policy.lean route: admitted at the b3 pin
                steps_compose.check_full_board_primitive_beside(document)   # compiled-document route: admitted
                with self.assertRaises(ValueError):
                    ps.check_optin_pinned(stripped, OLD_PIN)
        # control: a selector that names neither priced primitive is refused on the document route, and has no Lean spelling
        with self.assertRaisesRegex(intake_v2.Refused, 'R:exclusive'):
            steps_compose.check_full_board_primitive_beside(
                {**base, 'submitted_primitive': {**b3, 'backend': 'kitaev'}, 'submitted_aqft_driver': driver})


if __name__ == '__main__':
    unittest.main()
