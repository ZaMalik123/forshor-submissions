"""The source gate's PhaseProduct leaf (`def submittedPhaseLeaf : Shor.PhaseLeaf := ...`): its shipped forms are
recognised and parsed, and every other spelling, a second declaration, the PhaseTripleProduct board, `rest` without
`maxLeafBits`, the leaf beside catalyticB2 and the pairs with an approximate-QFT driver are refused by name. Each test
names the production change that would fail it."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.ci import policy_source as ps  # noqa: E402

HEAD = ("import ForShor.ShorVerification.Framework.ToomCookTable\nimport ForShor.ShorVerification.Framework.Policy\n"
        "import ForShor.ShorVerification.Submission.Decide\nimport ForShor.ShorVerification.Framework.PhaseLeaf\n")
CEILING = "⟨25, 5, by decide, by decide, by decide⟩"
B2 = "def submittedPrimitive : Shor.PrimitiveSynthesis := .catalyticB2"
DRIVER = "def submittedAqftDriver : Shor.AqftDriver := { work := .directCT 85 }"
HYBRID = "def submittedComparator : Shor.ComparatorChoice := .hrsPPHybrid"
AQFT_IMPORT = "import ForShor.ShorVerification.Framework.AqftDriver\n"
CMP_IMPORT = "import ForShor.ShorVerification.Framework.ComparatorChoice\n"


def leaf(value):
    return f"def submittedPhaseLeaf : Shor.PhaseLeaf := {value}"


def source(*lines, board="PolicySubmission", head=HEAD):
    return f"{head}namespace {board}\n" + "".join(f"{line}\n" for line in lines) + f"def points := #[1, 2, 3]\nend {board}\n"


class ShippedForms(unittest.TestCase):
    def test_every_shipped_form_is_recognised_and_parsed(self):
        # Fails if a shipped form is refused, or parsed to another declaration than Lean's.
        cases = {
            ".rotations .fallback": {"form": "rotations", "method": "fallback"},
            ".rotations .mixedFallback": {"form": "rotations", "method": "mixed_fallback"},
            ".rotations .direct": {"form": "rotations", "method": "direct"},
            "Shor.PhaseLeaf.rotations Shor.RotationBackend.direct": {"form": "rotations", "method": "direct"},
            ".uniform": {"form": "uniform"},
            f".cma {CEILING}": {"form": "cma", "units": 25, "scale": 5, "maxLeafBits": None, "rest": "ross_selinger"},
            f".cma {CEILING} (some 24)": {"form": "cma", "units": 25, "scale": 5, "maxLeafBits": 24, "rest": "ross_selinger"},
            f".cma {CEILING} (some 24) .mixedFallback": {"form": "cma", "units": 25, "scale": 5, "maxLeafBits": 24,
                                                         "rest": "mixed_fallback"},
            f".cma {CEILING} none": {"form": "cma", "units": 25, "scale": 5, "maxLeafBits": None, "rest": "ross_selinger"},
            f".cma {CEILING} none .rossSelinger": {"form": "cma", "units": 25, "scale": 5, "maxLeafBits": None,
                                                  "rest": "ross_selinger"},
        }
        for value, want in cases.items():
            text = source(leaf(value))
            self.assertEqual(ps.declared_leaf(text), want, value)
            ps.validate(text)
        tree = source(leaf(".rotations .fallback"), board="TreePolicySubmission")
        self.assertEqual(ps.declared_leaf(tree), {"form": "rotations", "method": "fallback"})

    def test_the_explicit_default_and_omission_are_no_leaf(self):
        # Fails if `.rotations .rossSelinger` (which prints nothing) is read as a selection, or omission as one.
        self.assertIsNone(ps.declared_leaf(source(leaf(".rotations .rossSelinger"))))
        self.assertIsNone(ps.declared_leaf(source()))
        ps.validate(source(leaf(".rotations .rossSelinger")))

    def test_the_leaf_framework_is_imported_only_beside_a_leaf(self):
        # Fails if the leaf's module becomes an ordinary import, or is refused beside the declaration.
        with self.assertRaisesRegex(ValueError, ps.IMPORT_REFUSAL):
            ps.validate(source())
        ps.validate(source(leaf(".uniform")))
        ps.validate(source(leaf(".rotations .fallback"),
                           head=HEAD + "import ForShor.ShorVerification.Framework.FullRunDesign\n"))


class Refusals(unittest.TestCase):
    def refused(self, text, anchor):
        with self.assertRaises(ValueError) as caught:
            ps.declared_leaf(text)
        self.assertTrue(str(caught.exception).startswith(ps.LEAF_REFUSAL), str(caught.exception))
        self.assertIn(anchor, str(caught.exception))
        with self.assertRaises(ValueError):
            ps.validate(text)

    def test_any_other_spelling_or_mention_is_refused(self):
        # Fails if the gate reads a leaf it cannot see whole: a modifier, a continuation, a bare form, a mention.
        for text in (source("private " + leaf(".uniform")), source("def submittedPhaseLeaf : Shor.PhaseLeaf :=\n  .uniform"),
                     source(leaf(".rotations")), source(leaf(".uniform") + " -- x\ndef y := submittedPhaseLeaf"),
                     source("def y := submittedPhaseLeaf"), source(leaf(f".cma ⟨25, 5, by simp, by decide, by decide⟩"))):
            self.refused(text, "line ")

    def test_a_second_declaration_is_refused(self):
        # Fails if two declarations pass the gate and only Lean's duplicate error stops them.
        self.refused(source(leaf(".uniform"), leaf(".uniform")), "line 7")
        self.refused(source(leaf(".rotations .rossSelinger"), leaf(".uniform")), "declared twice")

    def test_a_leaf_on_the_ptp_board_is_refused_by_name(self):
        # Fails if a PhaseTripleProduct file may declare the leaf (Lean refuses it, `R:leaf-ptp`).
        for value in (".uniform", ".rotations .fallback", ".rotations .rossSelinger"):
            self.refused(source(leaf(value), board="PTPPolicySubmission"), "R:leaf-ptp")

    def test_rest_without_max_leaf_bits_is_refused_by_name(self):
        # Fails if `rest` is admitted without the cutoff it is the method of (Lean's `leafRest`).
        self.refused(source(leaf(f".cma {CEILING} .fallback")), "R:leaf-rest")
        self.refused(source(leaf(f".cma {CEILING} none .fallback")), "R:leaf-rest")
        for method in (".mixedFallback", ".direct", "Shor.RotationBackend.fallback"):
            self.refused(source(leaf(f".cma {CEILING} none {method}")), "R:leaf-rest")

    def test_default_rest_without_max_leaf_bits_is_the_bare_declaration(self):
        # Fails if the gate refuses `none .rossSelinger` (any spelling of the default method) with R:leaf-rest, as the
        # `if m['none'] and m['rest']` form did: Lean's `leafRest` is `.cma _ none r => r == .rossSelinger`, so the default
        # `rest` is valid and prints nothing; the declaration must equal the bare `.cma ⟨..⟩` one (same export binding).
        bare = ps.declared_leaf(source(leaf(f".cma {CEILING}")))
        for value in (f".cma {CEILING} none .rossSelinger", f"Shor.PhaseLeaf.cma {CEILING} none Shor.RotationBackend.rossSelinger",
                      f".cma {CEILING} none Shor.RotationBackend.rossSelinger", f"Shor.PhaseLeaf.cma {CEILING} none .rossSelinger"):
            text = source(leaf(value))
            self.assertEqual(ps.declared_leaf(text), bare, value)
            ps.validate(text)

    def test_a_non_default_leaf_beside_catalytic_b2_is_refused_by_name(self):
        # Fails if the legacy spelling of the uniform leaf and a leaf that is not the default are both admitted (Lean's
        # `leafTwice p l = (p == .rossSelinger || l.isDefault)` is false for them).
        for value in (".uniform", ".rotations .fallback", ".rotations .mixedFallback", ".rotations .direct",
                      f".cma {CEILING}", f".cma {CEILING} (some 24) .fallback",
                      "Shor.PhaseLeaf.rotations Shor.RotationBackend.direct"):
            self.refused(source(leaf(value), B2), "R:leaf-twice")
            self.refused(source(B2, leaf(value)), "R:leaf-twice")

    def test_the_explicit_default_leaf_beside_catalytic_b2_is_omission(self):
        # Fails if `check_leaf_selector` tests `full_board_b2_declared` before it returns for the explicit default leaf
        # (the pre-fix order, which refused this pair with R:leaf-twice): Lean accepts it, `leafTwice` is true for a default
        # leaf (`OptIn.lean`: "The explicit default leaf is omission"), and the route is exactly the one without the line.
        for value in (".rotations .rossSelinger", "Shor.PhaseLeaf.rotations Shor.RotationBackend.rossSelinger"):
            for lines in ((leaf(value), B2), (B2, leaf(value))):
                text = source(*lines)
                self.assertIsNone(ps.declared_leaf(text), value)
                ps.validate(text)
                self.assertEqual(ps.full_board_b2_declared(ps.strip_lean_comments(text)), True)
        # the pair reads as the B2 file alone, and the default leaf alone, as before
        self.assertEqual(ps.declared_leaf(source(B2)), ps.declared_leaf(source(leaf(".rotations .rossSelinger"), B2)))
        # a default leaf is still refused on the PhaseTripleProduct board, and twice
        self.refused(source(leaf(".rotations .rossSelinger"), board="PTPPolicySubmission"), "R:leaf-ptp")
        self.refused(source(leaf(".rotations .rossSelinger"), leaf(".uniform"), B2), "declared twice")

    def test_the_driver_pairs_are_refused_by_name(self):
        # Fails if a uniform or cma leaf is admitted beside a driver, or a rotations leaf beside the reference
        # multiplication's driver; a rotations leaf beside the hybrid's driver stays admitted.
        head = HEAD + AQFT_IMPORT
        for value in (".uniform", f".cma {CEILING}", ".rotations .fallback"):
            self.refused(source(leaf(value), DRIVER, head=head), "R:leaf-aqft")
        hybrid_head = head + CMP_IMPORT
        self.assertEqual(ps.declared_leaf(source(leaf(".rotations .fallback"), DRIVER, HYBRID, head=hybrid_head)),
                         {"form": "rotations", "method": "fallback"})
        self.refused(source(leaf(f".cma {CEILING}"), DRIVER, HYBRID, head=hybrid_head), "R:leaf-aqft")

    def test_the_uniform_leaf_is_catalytic_b2_for_the_global_method_rule(self):
        # Fails if the two spellings of catalyticB2 are ruled on differently beside a global method (lifted: both are
        # admitted, the method pricing the rotations the primitive does not kick).
        full = HEAD + "import ForShor.ShorVerification.Framework.FullRunDesign\n"
        design = ("def submittedDesign : Shor.SubmissionDesign := { readout := .semiclassical }\n"
                  "def submittedFullRunDesign : Shor.FullRunDesign :=\n  { synthesis := some .fallback }")
        for line in (leaf(".uniform"), B2):
            try:                                 # this header's leaf import may meet the import rule; never this one
                ps.validate(source(design, line, head=full))
            except ValueError as error:
                self.assertNotIn("global synthesis method", str(error))
        self.assertTrue(ps.uniform_leaf_declared(ps.strip_lean_comments(source(leaf(".uniform")))))
        self.assertFalse(ps.uniform_leaf_declared(ps.strip_lean_comments(source(leaf(".rotations .fallback")))))


class LeafBesideDesigns(unittest.TestCase):
    """The coherent readout beside a leaf, and ForShor's `leafMaxLeafBits` and `leafAttestable` mirrored."""

    FULL = HEAD + "import ForShor.ShorVerification.Framework.FullRunDesign\n"
    MEASURED = "def submittedDesign : Shor.SubmissionDesign := { readout := .semiclassical }"

    def design(self, body):
        return f"def submittedFullRunDesign : Shor.FullRunDesign :=\n  {body}"

    def test_a_zero_cutoff_is_refused_by_its_class(self):
        # Fails if `(some 0)` reaches the build, or is refused under another class than Lean's.
        with self.assertRaisesRegex(ValueError, "R:leaf-max-leaf-bits"):
            ps.validate(source(leaf(f".cma {CEILING} (some 0)")))
        ps.validate(source(leaf(f".cma {CEILING} (some 1)")))

    def test_a_topology_or_a_selective_kick_beside_a_leaf_is_refused_as_leaf_design(self):
        # Fails if a rotations or cma leaf passes beside a multiplier topology, a selectiveKick step or a profile, or if
        # an offered override (a method, a catalytic step, an explicit Ross-Selinger step, a family's rotation backend)
        # is refused beside one.
        for value in (".rotations .fallback", f".cma {CEILING}"):
            for body in ("{ multiplier := .quotientStream }", "{ step4 := some .selectiveKick }", "quotientCatalytic"):
                with self.assertRaisesRegex(ValueError, "R:leaf-design"):
                    ps.validate(source(self.MEASURED, self.design(body), leaf(value), head=self.FULL))
            for body in ("{ step2 := some .fallback }", "{ step2 := some .rossSelinger }", "{ dataRotations := some .direct }",
                         f"{{ step4 := some (.catalytic {CEILING}) }}"):
                ps.validate(source(self.MEASURED, self.design(body), leaf(value), head=self.FULL))
        # the uniform leaf is catalyticB2 and keeps its own rules
        with self.assertRaises(ValueError) as caught:
            ps.validate(source(self.MEASURED, self.design("{ multiplier := .quotientStream }"), leaf(".uniform"),
                               head=self.FULL))
        self.assertNotIn("R:leaf-design", str(caught.exception))

    def where_design(self, *fields):
        return "def submittedFullRunDesign : Shor.FullRunDesign where\n" + "\n".join(f"  {f}" for f in fields)

    def test_a_where_design_beside_a_leaf_is_read_as_the_same_record_as_the_brace_literal(self):
        # Fails if `_leaf_design_problem` reads the `where` form as a non-literal again (`_declared_value` drops the
        # keyword, so a `startswith('where')` test can never fire): an offered override written with `where` beside a
        # rotations or cma leaf must pass exactly as its brace form does.
        for value in (".rotations .fallback", f".cma {CEILING}"):
            for fields in (("step2 := some .fallback",), ("step2 := some .fallback", "dataRotations := some .direct")):
                ps.validate(source(self.MEASURED, self.where_design(*fields), leaf(value), head=self.FULL))

    def test_a_topology_in_the_where_form_is_still_refused_as_leaf_design(self):
        # Fails if the `where` branch is placed before the `_LEAF_DESIGN_TOKENS` check (or returns early), so a topology or a
        # selectiveKick step passes beside a leaf once it is written with `where`.
        for value in (".rotations .fallback", f".cma {CEILING}"):
            for fields in (("multiplier := .quotientStream",), ("step2 := some .fallback", "multiplier := .splitCompare"),
                           ("step4 := some .selectiveKick",)):
                with self.assertRaisesRegex(ValueError, "R:leaf-design"):
                    ps.validate(source(self.MEASURED, self.where_design(*fields), leaf(value), head=self.FULL))

    def test_a_where_design_that_is_not_plain_fields_is_still_refused_as_leaf_design(self):
        # Fails if the `where` branch accepts a design it cannot read: a field spread or copied from another record (which
        # may carry a topology), a name that is no field of the record, or text that sets no field. The brace form of a
        # profile (`quotientCatalytic`) is refused the same way.
        for fields in (("step2 := some .fallback", "__ := Shor.FullRunDesign.quotientCatalytic"),
                       ("step2 := some .fallback", "with Shor.FullRunDesign.quotientCatalytic"),
                       ("topology := .reference",), ("Shor.FullRunDesign.quotientCatalytic",)):
            for value in (".rotations .fallback", f".cma {CEILING}"):
                with self.assertRaisesRegex(ValueError, "R:leaf-design.*not a structure literal"):
                    ps.validate(source(self.MEASURED, self.where_design(*fields), leaf(value), head=self.FULL))

    def test_a_leaf_on_the_coherent_readout_is_admitted(self):
        # Fails if the gate refuses a rotations or cma leaf on the coherent readout, reference or hybrid.
        head = HEAD + CMP_IMPORT
        for value in (".rotations .fallback", f".cma {CEILING}", f".cma {CEILING} (some 24) .fallback"):
            ps.validate(source(leaf(value)))
            ps.validate(source(HYBRID, leaf(value), head=head))

    def test_an_explicit_ross_selinger_step_beside_catalytic_b2_is_refused_by_its_class(self):
        # Fails if `stepN := some .rossSelinger` passes beside catalyticB2 in either spelling (Lean's
        # primitiveDefaultStep), including beside a method override, or if a method step override beside it is refused.
        prim = HEAD.replace("import ForShor.ShorVerification.Framework.PhaseLeaf\n", "") + \
            "import ForShor.ShorVerification.Framework.PrimitiveSynthesis\n" + \
            "import ForShor.ShorVerification.Framework.FullRunDesign\n"
        for selector, head in ((B2, prim), (leaf(".uniform"), self.FULL)):
            for step in ("step1", "step2", "step4", "step5"):
                with self.assertRaisesRegex(ValueError, "R:primitive-default-step"):
                    ps.validate(source(self.MEASURED, self.design(f"{{ {step} := some .rossSelinger }}"), selector, head=head))
            with self.assertRaisesRegex(ValueError, "R:primitive-default-step"):
                ps.validate(source(self.MEASURED, self.design("{ dataRotations := some .fallback, step5 := some .rossSelinger }"),
                                   selector, head=head))
            for body in ("{ step2 := some .fallback }", "{ step5 := some .direct }", "{ synthesis := some .fallback }"):
                ps.validate(source(self.MEASURED, self.design(body), selector, head=head))

    def test_a_step4_field_beside_the_hybrid_and_a_leaf_is_refused_as_leaf_design(self):
        # Fails if any `step4` field passes beside the hybrid with a rotations or cma leaf (Lean's
        # leafHybridStep4Field), or if an explicit Ross-Selinger step4 beside the hybrid without a leaf is refused.
        head = self.FULL + CMP_IMPORT
        for value in (".rotations .fallback", f".cma {CEILING}"):
            with self.assertRaisesRegex(ValueError, "R:leaf-design.*leafHybridStep4Field|leafHybridStep4Field.*R:leaf-design"):
                ps.validate(source(self.MEASURED, HYBRID, self.design("{ step4 := some .rossSelinger }"), leaf(value),
                                   head=head))
        ps.validate(source(self.MEASURED, HYBRID, self.design("{ step4 := some .rossSelinger }"),
                           head=head.replace("import ForShor.ShorVerification.Framework.PhaseLeaf\n", "")))

    def test_a_design_beside_a_leaf_on_the_coherent_readout_is_refused_with_the_leafs_message(self):
        # Fails if a non-exponent design beside a leaf on the coherent readout is refused without Lean's class and
        # leaf message (leafDeclaredSemiclassical).
        with self.assertRaisesRegex(ValueError, "R:semiclassical.*the leaf alone is accepted on the coherent readout"):
            ps.validate(source(self.design("{ step2 := some .fallback }"), leaf(f".cma {CEILING}"), head=self.FULL))

PLAIN = HEAD.replace("import ForShor.ShorVerification.Framework.PhaseLeaf\n", "")    # B2 takes no leaf import


class FullBoardPrimitiveScopes(unittest.TestCase):
    """`declared_full_board_primitive` tracks `namespace`/`section` openers and pops on `end`, so an `end` that closes a
    nested `section` does not close the submission's namespace (it did: a false refusal of valid Lean)."""

    @staticmethod
    def raw(*body, board="PolicySubmission", close=None):
        close = f"end {board}\n" if close is None else close
        return f"{PLAIN}namespace {board}\n" + "".join(f"{line}\n" for line in body) + close

    def recognised(self, text):
        # Fails if the recogniser does not answer, or the intake gate refuses valid Lean.
        self.assertEqual(ps.declared_full_board_primitive(text), "catalyticB2", text)
        ps.validate(text)

    def test_an_empty_section_before_the_declaration_is_recognised(self):
        # Fails if `end` pops the innermost `namespace` only: an `end` closing a section would then leave PolicySubmission, the
        # declaration would be read outside any namespace and the verifier would add no `--qualify-readout`.
        self.recognised(self.raw("section", "end", B2))
        self.recognised(self.raw("section", "end", B2, close="end PolicySubmission\n"))

    def test_a_named_section_and_nested_sections_are_recognised(self):
        # Fails if a named `section Foo` is not pushed, or if `end` does not pop the innermost scope each time.
        self.recognised(self.raw("section Helpers", "end Helpers", B2))
        self.recognised(self.raw("section A", "section B", "end B", "end A", B2))
        self.recognised(self.raw("section A", "section", "end", "end A", "section", "end", B2))

    def test_the_declaration_inside_an_open_section_still_counts_as_in_the_namespace(self):
        # Fails if a section is read as a different namespace (sections do not change the namespace in Lean).
        self.recognised(self.raw("section", B2, "end"))

    def test_an_end_with_the_namespace_name_still_closes_the_namespace(self):
        # Fails if `end PolicySubmission` stops popping: the declaration after it is outside the namespace, so no
        # recognition (the intake's standing primitive refusal decides), and a section does not save it.
        for body in (("end PolicySubmission", B2), ("section", "end", "end PolicySubmission", B2),
                     ("end", B2)):
            text = f"{PLAIN}namespace PolicySubmission\n" + "".join(f"{l}\n" for l in body)
            self.assertIsNone(ps.declared_full_board_primitive(text), body)

    def test_a_section_opened_outside_the_namespace_does_not_widen_what_is_recognised(self):
        # Fails if an extra `end` is absorbed by a section that was never opened (an unbalanced `end` before the
        # declaration must still leave it outside the namespace), or a reopened namespace is read as the submission's.
        self.assertIsNone(ps.declared_full_board_primitive(self.raw("end", "end", B2)))
        self.assertIsNone(ps.declared_full_board_primitive(
            self.raw("namespace PolicySubmission", B2, close="end PolicySubmission\nend PolicySubmission\n")))
        self.assertIsNone(ps.declared_full_board_primitive(self.raw("namespace Other", "end Other", "end", B2)))

    def test_a_tree_namespace_with_a_section_is_recognised(self):
        # Fails if the section handling is applied to the PolicySubmission namespace only.
        text = self.raw("section", "end", B2, board="TreePolicySubmission")
        self.assertEqual(ps.declared_full_board_primitive(text), "catalyticB2")


if __name__ == "__main__":
    unittest.main()
