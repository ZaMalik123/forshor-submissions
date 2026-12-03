"""Invariance digest for the shared source-gate surface, and the audit of `qualify_full_run`.

The gate is `scripts/ci/policy_source.py` plus the three hosted entry points in `evaluation/intake_v2.py` that
re-apply it. Several changes depend on that surface not moving, so a merge proves it unchanged by digesting the
surface's BEHAVIOUR over a fixed corpus rather than by inspecting a diff.

THIS HARNESS IS NEW AND ITS DIGEST IS A NEW BASELINE. It continues nothing.

`c1cbc44026ca298b7d7fc6df0c515a1c1c22b1f93019f73d5fd7be8a8191d7fe`, the "546 sources x 8 shared entry points"
value quoted in an earlier commit message and re-quoted since, is UNREPRODUCIBLE and no number here should be
reconciled against it. It was computed by a script that was never committed: `validate_qfr` and `c1cbc440` appear
in no committed ref in this repository, under that or any other name, and a separate review reached the same
conclusion independently. Anything citing that digest as a verified invariant is citing a number with no artifact behind it.
`SURFACE_DIGEST` below is this file's own baseline, computed from the corpus this file generates, and it is
deliberately NOT presented as a successor to `c1cbc440...`; there is nothing to be a successor to.

The described defect in that script is still worth designing against, and is the reason `duplicate_columns` exists.
As described, its `validate_qfr` row read `verdict(ps.validate, text, )` against a `verdict(fn, *args)` helper -- a
trailing comma and no keyword argument -- so the row was a byte-copy of the plain `validate` row. That mechanism is
real and checkable against the gate as it stands: `validate`'s `qualify_full_run` is KEYWORD-ONLY, so no positional
helper could ever have reached it (`validate(source, True)` raises `TypeError`). Whether that script was written
that way cannot be confirmed, because the script is gone. What CAN be confirmed is that a row built that way is
dead, and that a digest cannot detect its own dead rows -- so this harness checks for them directly.

ENTRY POINTS: 11 rows, 10 DISTINCT BEHAVIOURS (9 and 8 before the comparator selector). `check_legacy_full_run_source` is a one-line delegation to
`check_full_run_selector` in `evaluation/intake_v2.py`, so the two rows agree on every source by construction.
Both are kept, because they are separately importable entry points that could drift apart, but the honest coverage
number is EIGHT distinct behaviours over NINE rows. `duplicate_columns` reports the pair; see it for why a pair is
not automatically a bug but always makes a raw row count misleading.

CORPUS SIZE IS NOT A TARGET. An earlier draft of this file picked 7 headers and 39 bodies so that
2 x 7 x 39 = 546 would match the size reported for it. That is the same error in a different place -- a number reached
by construction -- and it cost real coverage: the byte ceiling, the bare `#` command, the escaped-identifier
delimiter and the empty `import` were all absent, because adding them would have broken the product. The axes are
now set by the gate's branch list and the size is read off the result.

`refuse_unqualified_*` and `check_legacy_full_run_source` live in `evaluation/intake_v2.py`, so `SURFACE_DIGEST`
moves if that file's behaviour moves -- which is the point of an invariance digest, not a defect in it.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1]), str(HERE), str(HERE.parents[1] / 'evaluation')]

import policy_source as ps

POLICY_IMPORT = 'ForShor.ShorVerification.Framework.Policy'
BOARDS = ('PolicySubmission', 'PTPPolicySubmission')

#: The 12 rows (9 before the comparator selector added its gate and its intake refusal, 11 before the exponent family beside the coherent readout added the intake's
#: coherent-design recogniser `coherent_design_declared`). `validate` appears twice because its two `qualify_full_run` settings are two branches of the gate,
#: and the second one decided verdicts for a release before anything observed it. See the module docstring: these
#: 12 rows carry 11 distinct behaviours, and `duplicate_columns` is what keeps that statement honest.
ENTRY_POINTS = ('validate', 'validate_qfr', 'default_selectors', 'without_default_selectors',
                'check_full_run_selector', 'selector_cause', 'refuse_unqualified_design',
                'refuse_unqualified_primitive', 'check_legacy_full_run_source',
                'check_comparator_selector', 'comparator_declared', 'coherent_design_declared')

#: The rows that agree on every source by construction, so a row count is not a behaviour count.
KNOWN_DUPLICATE_COLUMNS = [('check_full_run_selector', 'check_legacy_full_run_source')]

#: This file's own baseline over its own corpus. Not comparable to any previously reported value.
#: Re-baselined deliberately with the full-run design route (`8ffe4191...` before). Over the 739 sources it had then,
#: NO accept/refuse verdict moved: what moved is the full-run refusal text (its leading sentence and causes now state
#: the rule that failed in a participant's terms), the full-run import refusal's text, and the gate's return value
#: (`None` -> `False`: it now reports whether a design is declared). The corpus also gained the three design bodies.
#: Re-baselined again when the primitive refusal was reworded in participant terms (`8a9c4fb0...` before): over
#: the same 793 sources NO verdict moved; only `refuse_unqualified_primitive`'s text (162) and the primitive
#: cause in `selector_cause` (18) changed.
#: And again when the readout refusal was reworded (`cd211a9b...` before): over the same 793 sources NO verdict
#: moved; only the readout refusal's text changed.
#: And again when the comparator selector was added (`b8864af1...` before): over the 793 sources the corpus had then,
#: NO verdict of the nine earlier rows moved (`scripts/ci/test_source_gate_surface.py` re-checks this against
#: `PRE_COMPARATOR_DIGEST`, the earlier rows' digest over those sources); what moved is the corpus (one header and
#: the comparator bodies), two new rows, and the `selector_cause` row, which now also reports `submittedComparator`.
#: And again when the comparator framework's cut and route rules reached the gate (`6dd32ab4...` before, now `PRE_ROUTE_DIGEST`): over the 1181 sources
#: the corpus had then, NO row moved at all (re-checked by `pre_route_digest`); what moved is the corpus (18 bodies: the
#: route selector's 12 forms, four approximate-CT forms, the three defaults together, a design with kick parameters) and
#: the `selector_cause` row, which now also reports `submittedScaledCatalyticRoute`.
#: And again when the hybrid's refusal was lifted (`f690991d...` before, now `PRE_HYBRID_LIFT_DIGEST`'s source): the intake row
#: is `comparator_declared` (was `refuse_unpriced_comparator`, which returned None where this returns False); over the
#: 1361 sources of the 1541 that do not carry an `_HYBRID_LIFT_MOVED_BODIES` body NO row moved (re-checked by `pre_hybrid_lift_digest`);
#: on those 180, exactly 3 verdicts moved (the shipped `.hrsPPHybrid` on the PhaseProduct board under the three headers
#: that admit it) and the rest moved only their refusal text; the corpus gained the comparator bodies.
#: And again when the exponent family beside the coherent readout admitted the `exponent` QFT family alone beside the coherent readout (`07f445c4...` before, now
#: `PRE_EXPONENT_DIGEST`): over the 1621 sources the corpus had then, NO row of the 11 earlier ones moved (re-checked by
#: `pre_exponent_digest`, the current gate over exactly those sources); what moved is the corpus (four bodies with the coherent-readout exponent family: the
#: exponent design beside the coherent readout, beside the semiclassical one, with another family, and with the hybrid)
#: and one new row, the intake's `coherent_design_declared`.
#: And again when the catalytic phase-product step was merged beside them (`6b761083...` before, now `PRE_CMA_DIGEST`):
#: over the 1701 sources the corpus had then, NO verdict moved and only one message did, the full-run refusal's closing
#: sentence, which now names catalytic phase-product steps (440 observations on 110 sources; re-checked by
#: `pre_cma_digest`, which maps that sentence back). The corpus gained four bodies (1781 sources): a catalytic step
#: beside the readout, admitted; a step naming another route, refused by name; and a catalytic step beside the
#: HRS-PP-hybrid and beside a rotation-fallback backend, each refused by name.
#: And again when the synthesis methods (fallback, mixed fallback, direct) were admitted at every site (`3a374e4e...`
#: before, now `PRE_SYNTHESIS_DIGEST`): over the 1781 sources the corpus had then, NO verdict moved and only two
#: messages did (`_SYNTHESIS_SENTENCES`): the full-run refusal's closing sentence, which now names the synthesis
#: methods, and the catalytic step's refusal beside a method (600 observations on 150 sources; re-checked by
#: `pre_synthesis_digest`, which maps both back). The corpus gained six bodies (1901 sources): `_SYNTHESIS_BODIES`.
#: And again when a step's method was admitted beside the HRS-PP-hybrid (`c1c9930c...` before): over the same 1901
#: sources the only rows that moved are those of the one body that sets it (`fullrun/synthesis-hybrid-step`), which is
#: now decided exactly as the hybrid's global-method body is: accepted where the hybrid is (6 sources), refused by the
#: same header and board causes elsewhere.
#: Re-keyed when 160 corpus sources were renamed (eight bodies: the hybrid's lifted shipped forms `comparator/lifted-*`
#: and the exponent family's `fullrun/exponent-*`, `comparator/hybrid-exponent-coherent`), bodies unchanged: every verdict
#: and every message of every row is identical under the rename. The digests that read those names moved with them
#: (`SURFACE_DIGEST`, `PRE_EXPONENT_DIGEST`, `PRE_CMA_DIGEST`, `PRE_SYNTHESIS_DIGEST`); the earlier ones read none of them.
#: And again when ApproxQFT's `classic` cut was admitted written directly in the hybrid's work and data slots
#: (`27b375e7...` before, now `PRE_CLASSIC_DIGEST`): over the 1901 sources the corpus had then, NO verdict moved and only
#: the approximate CT's shipped-form refusal did (re-checked by `pre_classic_digest`, which maps it back). The corpus
#: gained two bodies (1941 sources): the classic cut in `t1`/`t2`/`t5`, admitted beside the hybrid, and on a comparator
#: member, refused by name.
SURFACE_DIGEST = '37d17d5a8a7ea315d7b05b8227a4e583997ab53e2c2750cc5a7a38b04ca1bb5a'

HEADERS = {
    'policy': f'import {POLICY_IMPORT}\n',
    'policy+fullrun': f'import {POLICY_IMPORT}\nimport {ps.FULL_RUN_IMPORT}\n',
    'fullrun-only': f'import {ps.FULL_RUN_IMPORT}\n',
    'unapproved': f'import {POLICY_IMPORT}\nimport ForShor.OtherModule\n',
    'two-on-a-line': f'import {POLICY_IMPORT} {ps.FULL_RUN_IMPORT}\n',
    'no-import': '',
    'misplaced': f'import {POLICY_IMPORT}\nnamespace Pre\nend Pre\nimport {ps.FULL_RUN_IMPORT}\n',
    'policy+comparator': f'import {POLICY_IMPORT}\nimport {ps.COMPARATOR_IMPORT}\n',
    'empty-import': 'import \n',
    #: First non-blank line is not one of `HEADER_END`'s template commands, so `validate` refuses before the
    #: import loop. `structure`, not `def`: `def` IS a header command, and `deriving`/`instance`/`class` are
    #: caught earlier by `BANNED`, so `structure` is one of the few tokens that actually reaches this branch.
    #: Without this header the "unsupported import/header" refusal is unreachable from the corpus.
    'no-header': 'structure Preamble where\n  x : Nat\n',
}

#: Sources that do not factor over the three axes, so they are named rather than crossed.
EDGE_SOURCES = {
    'oversized': 'import ' + POLICY_IMPORT + '\n-- ' + 'x' * (ps.MAX_BYTES + 1) + '\n',
}


def _selector_forms(selector, type_name, default, non_default, alternate):
    """The 12 shapes the gate must tell apart for one selector: the shipped form, the spellings Lean also reads,
    and the near-misses the default recogniser must NOT consume (count, continuation, modifier, attribute,
    indentation, missing type, bare mention).

    `alternate` is the selector's OTHER recognised spelling of the same default, and has to be given rather than
    derived: `submittedDesign`'s default is a record literal, so deriving `Shor.<type>.<ctor>` from it produces the
    shipped form again and the corpus quietly loses 14 rows to duplicates -- the same defect, one layer down."""
    return [
        ('default-same-line', f'def {selector} : Shor.{type_name} := {default}'),
        ('default-root', f'def {selector} : _root_.Shor.{type_name} := {default}'),
        ('default-alternate', alternate),
        ('default-twice', f'def {selector} : Shor.{type_name} := {default}\ndef {selector} : Shor.{type_name} := {default}'),
        ('default-continued', f'def {selector} : Shor.{type_name} := {default}\n  |> id'),
        ('default-private', f'private def {selector} : Shor.{type_name} := {default}'),
        ('default-attr', f'@[simp]\ndef {selector} : Shor.{type_name} := {default}'),
        ('default-indented', f'  def {selector} : Shor.{type_name} := {default}'),
        ('non-default', f'def {selector} : Shor.{type_name} := {non_default}'),
        ('untyped', f'def {selector} := {default}'),
        ('bare-mention', f'def other := {selector}'),
        ('default+mention', f'def {selector} : Shor.{type_name} := {default}\ndef other := {selector}'),
    ]


_MEASURED = 'def submittedDesign : Shor.SubmissionDesign := { readout := .semiclassical }\n'
_DESIGN = 'def submittedFullRunDesign : Shor.FullRunDesign :=\n  {{ {} }}'

BODIES = (
    [(f'design/{n}', b) for n, b in _selector_forms(
        'submittedDesign', 'SubmissionDesign', '{ readout := .coherent }', '{ readout := .semiclassical }',
        'def submittedDesign : Shor.SubmissionDesign where\n  readout := .coherent')]
    + [(f'primitive/{n}', b) for n, b in _selector_forms(
        'submittedPrimitive', 'PrimitiveSynthesis', '.rossSelinger', '.catalyticB2',
        'def submittedPrimitive : Shor.PrimitiveSynthesis := Shor.PrimitiveSynthesis.rossSelinger')]
    + [(f'fullrun/{n}', b) for n, b in _selector_forms(
        'submittedFullRunDesign', 'FullRunDesign', '.reference', '.quotientExact',
        'def submittedFullRunDesign : Shor.FullRunDesign := Shor.FullRunDesign.reference')]
    # The one non-default full-run form the gate admits: a design declared beside the
    # semiclassical readout, written across lines the way a structure literal naturally is; and its two neighbours,
    # the same design without the readout declaration and beside it but selecting a multiplier topology.
    + [('fullrun/design-beside-readout', _MEASURED + _DESIGN.format('data := some ⟨.rossSelinger, .exact⟩')),
       ('fullrun/design-alone', _DESIGN.format('data := some ⟨.rossSelinger, .exact⟩')),
       ('fullrun/design-topology', _MEASURED + _DESIGN.format('multiplier := .quotientStream')),
       ('fullrun/design-catalytic-step',
        _MEASURED + _DESIGN.format('step2 := some (.catalytic ⟨1, 3, by decide, by decide, by decide⟩)')),
       ('fullrun/design-step-route', _MEASURED + _DESIGN.format('step2 := some .rossSelinger, step4 := some .selectiveKick'))]
    + [(f'comparator/{n}', b) for n, b in _selector_forms(
        'submittedComparator', 'ComparatorChoice', '.scratch', '.hrsPPHybrid',
        'def submittedComparator : Shor.ComparatorChoice := Shor.ComparatorChoice.scratch')]
    # The comparator's neighbours: the approximate CT (no default form), and a full-run design naming the comparator
    # QFT family beside the readout declaration (refused by name until the hybrid is priced).
    + [('comparator/approx-ct', 'def submittedHybridApproxCT : Shor.HybridApproxCT := { t1 := 85, t2 := 85, t5 := 85 }'),
       ('comparator/hybrid-and-approx-ct', 'def submittedComparator : Shor.ComparatorChoice := .hrsPPHybrid\n'
        'def submittedHybridApproxCT : Shor.HybridApproxCT := { t1 := 85, t2 := 85, t5 := 85 }'),
       ('fullrun/design-comparator-family', _MEASURED + _DESIGN.format('comparator := some ⟨.rossSelinger, .exact⟩'))]
    # The rulings after the first comparator draft: the catalytic a = -M route selector (route A is its default),
    # the approximate CT's per-slot cutoffs and its one default form `{}`, the three defaults together, and a design that
    # sets a selective kick's parameters (still refused by name as a phase-product step).
    + [(f'comparator/route/{n}', b) for n, b in _selector_forms(
        'submittedScaledCatalyticRoute', 'ScaledCatalyticRoute', '.inPlaceMultiply', '.extendedHalf',
        'def submittedScaledCatalyticRoute : Shor.ScaledCatalyticRoute := Shor.ScaledCatalyticRoute.inPlaceMultiply')]
    + [('comparator/approx-ct-empty', 'def submittedHybridApproxCT : Shor.HybridApproxCT := {}'),
       ('comparator/approx-ct-empty-private', 'private def submittedHybridApproxCT : Shor.HybridApproxCT := {}'),
       ('comparator/approx-ct-v2', 'def submittedHybridApproxCT : Shor.HybridApproxCT := '
        '{ t1 := some (.truncated 85), wide := some 40 }'),
       ('comparator/approx-ct-leading', 'def submittedHybridApproxCT : Shor.HybridApproxCT := { t2 := some (.leadingBit 12) }'),
       ('comparator/all-defaults', 'def submittedComparator : Shor.ComparatorChoice := .scratch\n'
        'def submittedHybridApproxCT : Shor.HybridApproxCT := {}\n'
        'def submittedScaledCatalyticRoute : Shor.ScaledCatalyticRoute := .inPlaceMultiply'),
       ('fullrun/design-kick-parameters', _MEASURED + _DESIGN.format(
           'data := some ⟨.rossSelinger, .exact⟩, step4 := some (.selectiveKick { maxGradientBits := 8 })'))]
    # The hybrid's shipped forms, accepted (the cutoffs literal, the route beside a catalytic comparator family in a
    # design beside the readout), and two near-misses: the literal across lines, and a cutoff that is not a literal.
    + [('comparator/lifted-hybrid-ct', 'def submittedComparator : Shor.ComparatorChoice := .hrsPPHybrid\n'
        'def submittedHybridApproxCT : Shor.HybridApproxCT := '
        '{ t1 := some (.truncated 85), t2 := some (.leadingBit 85), wide := some 85, low := none }'),
       ('comparator/lifted-hybrid-route-design', _MEASURED + 'def submittedComparator : Shor.ComparatorChoice := .hrsPPHybrid\n'
        'def submittedScaledCatalyticRoute : Shor.ScaledCatalyticRoute := .extendedHalf\n'
        + _DESIGN.format('comparator := some ⟨.catalytic, .exact⟩')),
       ('comparator/lifted-hybrid-ct-multiline', 'def submittedComparator : Shor.ComparatorChoice := .hrsPPHybrid\n'
        'def submittedHybridApproxCT : Shor.HybridApproxCT :=\n  { wide := some 85 }'),
       ('comparator/lifted-hybrid-ct-name', 'def submittedComparator : Shor.ComparatorChoice := .hrsPPHybrid\n'
        'def submittedHybridApproxCT : Shor.HybridApproxCT := { wide := some cut }')]
    # The `exponent` QFT family alone beside the coherent readout (no `submittedDesign`), admitted, for the reference
    # multiplier and the hybrid; and its neighbours, refused: beside the semiclassical readout (the readout removes that
    # QFT) and with another family beside the coherent readout.
    + [('fullrun/exponent-exponent-coherent', _DESIGN.format('exponent := some ⟨.catalytic, .exact⟩')),
       ('fullrun/exponent-exponent-beside-readout', _MEASURED + _DESIGN.format('exponent := some ⟨.catalytic, .exact⟩')),
       ('fullrun/exponent-exponent-and-data', _DESIGN.format('exponent := some ⟨.catalytic, .exact⟩, data := some ⟨.rossSelinger, .exact⟩')),
       ('comparator/hybrid-exponent-coherent', 'def submittedComparator : Shor.ComparatorChoice := .hrsPPHybrid\n'
        + _DESIGN.format('exponent := some ⟨.rossSelinger, .approximate ⟨25, 5, by decide, by decide, by decide⟩⟩'))]
    # The catalytic phase-product step beside the HRS-PP-hybrid and beside a rotation-fallback backend: each pair is
    # refused by name (Lean's `Shor.OptIn.comparatorCatalyticStep`; `FullRunDesign.body?` has no body for the second).
    + [('fullrun/cma-hybrid-catalytic-step', _MEASURED + 'def submittedComparator : Shor.ComparatorChoice := .hrsPPHybrid\n'
        + _DESIGN.format('step2 := some (.catalytic ⟨1, 3, by decide, by decide, by decide⟩)')),
       ('fullrun/cma-catalytic-step-and-rotation', _MEASURED + _DESIGN.format(
           'step2 := some (.catalytic ⟨1, 3, by decide, by decide, by decide⟩), dataRotations := some .fallback'))]
    # The synthesis methods: a global method, a step's and a family's beside the readout, admitted; the global method
    # and a comparator family's beside the HRS-PP-hybrid, admitted, and a step's method there (it names the hybrid's
    # own step products), admitted; and two neighbours refused by name: a value that is not a synthesis method and the
    # exponent family's rotations.
    + [('fullrun/synthesis-global', _MEASURED + _DESIGN.format('synthesis := some .mixedFallback')),
       ('fullrun/synthesis-step-and-family', _MEASURED + _DESIGN.format(
           'synthesis := some .fallback, step2 := some .direct, scratchRotations := some Shor.RotationBackend.rossSelinger')),
       ('fullrun/synthesis-not-a-method', _MEASURED + _DESIGN.format('synthesis := some .adaptiveB3')),
       ('fullrun/synthesis-exponent-rotations', _MEASURED + _DESIGN.format('exponentRotations := some .direct')),
       ('fullrun/synthesis-hybrid-global', _MEASURED + 'def submittedComparator : Shor.ComparatorChoice := .hrsPPHybrid\n'
        + _DESIGN.format('synthesis := some .direct, comparatorRotations := some .mixedFallback')),
       ('fullrun/synthesis-hybrid-step', _MEASURED + 'def submittedComparator : Shor.ComparatorChoice := .hrsPPHybrid\n'
        + _DESIGN.format('step2 := some .fallback'))]
    # ApproxQFT's `classic` cut written directly in the hybrid's work and data slots, admitted beside the hybrid; and on a
    # comparator member, which takes a numeral only, refused by name.
    + [('comparator/classic-cut', 'def submittedComparator : Shor.ComparatorChoice := .hrsPPHybrid\n'
        'def submittedHybridApproxCT : Shor.HybridApproxCT := { t1 := some (.classic 60), t2 := some (.classic 60), '
        't5 := some (.classic 60) }'),
       ('comparator/classic-cut-member', 'def submittedComparator : Shor.ComparatorChoice := .hrsPPHybrid\n'
        'def submittedHybridApproxCT : Shor.HybridApproxCT := { wide := some (.classic 60) }')]
    + [('plain/data', 'def points := #[1, 2, 3]'),
       ('plain/empty', ''),
       ('plain/banned', 'def p := by native_decide'),
       ('plain/hash', '#eval 1'),
       ('plain/escaped', 'def «x» := 1')]
)


def sources():
    """The corpus: (name, source), deterministic order, the digest depends on it.

    The size is whatever the three axes and the edge list produce -- it is NOT a target. An earlier draft of this
    file chose its header and body counts so the product would be 546, the size reported earlier, and that cost
    four real branches of `validate`: the byte ceiling, the bare `#` command, the escaped-identifier delimiter and
    the empty `import`. The axes are now set by the gate's branch list and the count is read off the result."""
    for board in BOARDS:
        for header_name, header in HEADERS.items():
            for body_name, body in BODIES:
                yield (f'{board}|{header_name}|{body_name}',
                       f'{header}namespace {board}\n{body}\nend {board}\n')
    for name, source in EDGE_SOURCES.items():
        yield f'edge|{name}', source


def verdict(call, *args, **kwargs):
    """What one entry point did: `('ok', repr)` or `(exception type, message)`.

    `**kwargs` is the fix. The scratch predecessor was `verdict(call, *args)`, so the one row that needed a keyword
    argument -- `validate(..., qualify_full_run=True)`, whose parameter is keyword-ONLY -- silently became a second
    copy of the row above it. A helper that cannot forward a keyword must not be fed one by a trailing comma."""
    try:
        return ('ok', repr(call(*args, **kwargs)))
    except Exception as error:                      # the gate's refusals are the observable, so record them all
        return (type(error).__name__, str(error))


SELECTORS = ('submittedFullRunDesign', 'submittedPrimitive', 'submittedDesign', 'submittedComparator',
             'submittedScaledCatalyticRoute')


def _selector_causes(text, selectors=SELECTORS):
    """`selector_cause` for every selector still present in the residual. Participant-facing refusal text: it is the
    only part of the surface that tells a person what to DO, and the scratch harness never once called it."""
    residual = ps.without_default_selectors(text)
    out = {}
    for selector in selectors:
        if ps._SELECTOR_TOKEN[selector].search(residual):
            out[selector] = verdict(ps.selector_cause, residual, selector)
        else:
            out[selector] = ('absent', '')
    return out


def observe(source):
    """Every entry point's verdict for one source, keyed by `ENTRY_POINTS`."""
    import intake_v2
    text = ps.strip_lean_comments(source)
    return {
        'validate': verdict(ps.validate, source),
        'validate_qfr': verdict(ps.validate, source, qualify_full_run=True),
        'default_selectors': verdict(ps.default_selectors, text),
        'without_default_selectors': verdict(ps.without_default_selectors, text),
        'check_full_run_selector': verdict(ps.check_full_run_selector, text),
        'selector_cause': ('ok', json.dumps(_selector_causes(text), sort_keys=True)),
        'refuse_unqualified_design': verdict(intake_v2.refuse_unqualified_design, source),
        'refuse_unqualified_primitive': verdict(intake_v2.refuse_unqualified_primitive, source),
        'check_legacy_full_run_source': verdict(intake_v2.check_legacy_full_run_source, source),
        'check_comparator_selector': verdict(ps.check_comparator_selector, text),
        'comparator_declared': verdict(intake_v2.comparator_declared, source),
        'coherent_design_declared': verdict(intake_v2.coherent_design_declared, source),
    }


def observations():
    """(name -> entry point -> verdict) over the whole corpus."""
    return {name: observe(source) for name, source in sources()}


def digest(entry_points=ENTRY_POINTS, observed=None):
    """The invariance digest over `entry_points`, defaulting to all 9 rows."""
    observed = observations() if observed is None else observed
    reduced = {name: {point: rows[point] for point in entry_points} for name, rows in observed.items()}
    return hashlib.sha256(json.dumps(reduced, sort_keys=True).encode()).hexdigest()


#: The baseline before the comparator selector: the nine earlier rows over the 793 sources the corpus had then, with
#: `selector_cause` over the three earlier selectors. `pre_comparator_digest` recomputes it with the CURRENT gate, so
#: equality is the proof that adding the comparator moved no verdict and no message on any earlier source.
PRE_COMPARATOR_DIGEST = 'b8864af1d583cd5c6427eee8eab8ef1add4dec15940727fccd326beeee63b430'
PRE_COMPARATOR_ENTRY_POINTS = ENTRY_POINTS[:9]
_COMPARATOR_ONLY_BODIES = ('comparator/', 'fullrun/design-comparator-family', 'fullrun/design-kick-parameters')


def _pre_comparator_source(name):
    parts = name.split('|')
    return _pre_exponent_source(name) and not (len(parts) == 3 and (parts[1] == 'policy+comparator' or parts[2].startswith(_COMPARATOR_ONLY_BODIES)))


def pre_comparator_digest():
    """The nine earlier rows, recomputed by the current gate, over exactly the sources the corpus had before."""
    observed = {}
    for name, source in sources():
        if _pre_comparator_source(name):
            rows = observe_pre_cma(source)
            rows['selector_cause'] = ('ok', json.dumps(_selector_causes(ps.strip_lean_comments(source), SELECTORS[:3]),
                                                       sort_keys=True))
            observed[name] = rows
    return digest(PRE_COMPARATOR_ENTRY_POINTS, observed), len(observed)


#: The baseline before the comparator framework's cut and route rules reached the gate (the first comparator draft's `SURFACE_DIGEST`): all 11
#: rows over the 1181 sources the corpus had then, with `selector_cause` over the four earlier selectors.
#: `pre_route_digest` recomputes it with the CURRENT gate, so equality proves that the route selector, the approximate CT's
#: `{}` default and the import rule's widening moved no verdict and no message on any source of the first draft.
PRE_ROUTE_DIGEST = '6dd32ab4594f36a95d9c3f4a8b40c95278fa8c0045e308535acb599273e7e607'
_ROUTE_ONLY_BODIES = ('comparator/route/', 'comparator/approx-ct-empty', 'comparator/approx-ct-v2',
                   'comparator/approx-ct-leading', 'comparator/all-defaults', 'fullrun/design-kick-parameters',
                   'comparator/lifted-')


def _pre_route_source(name):
    parts = name.split('|')
    return _pre_exponent_source(name) and not (len(parts) == 3 and parts[2].startswith(_ROUTE_ONLY_BODIES))


#: All 11 rows of the gate as it was before (the intake row then
#: `refuse_unpriced_comparator`), over the 1541 sources the corpus had then minus those with an `_HYBRID_LIFT_MOVED_BODIES`
#: body: 1361 sources. Computed by the earlier gate (forshor-submissions 1e629e7). `pre_hybrid_lift_digest` recomputes it
#: with the CURRENT gate, mapping `comparator_declared`'s False back to the earlier row's None, so equality proves the
#: lift moved no verdict and no message outside the hybrid's own forms.
PRE_HYBRID_LIFT_DIGEST = '85f0725a0c5aeab6d920dcb24c9aadd5b15871dc56955a2fd438b5598454a065'
PRE_HYBRID_LIFT_ENTRY_POINTS = ENTRY_POINTS[:10] + ('refuse_unpriced_comparator',)
#: The bodies whose rows the comparator change moves: every non-default comparator form, every approximate CT (its refusal text names the
#: hybrid's shipped form now) and a design naming the `comparator` family.
_HYBRID_LIFT_MOVED_BODIES = ('comparator/approx-ct', 'comparator/hybrid-and-approx-ct', 'comparator/non-default',
                     'comparator/route/non-default', 'fullrun/design-comparator-family', 'comparator/lifted-')


def _pre_hybrid_lift_source(name):
    parts = name.split('|')
    return _pre_exponent_source(name) and not (len(parts) == 3 and parts[2].startswith(_HYBRID_LIFT_MOVED_BODIES))


def _as_pre_hybrid_lift(rows):
    rows = dict(rows)
    declared = rows.pop('comparator_declared')
    rows['refuse_unpriced_comparator'] = ('ok', 'None') if declared == ('ok', 'False') else declared
    return rows


def pre_hybrid_lift_digest():
    """The 11 earlier rows, recomputed by the current gate, over the sources the comparator change does not move."""
    observed = {name: _as_pre_hybrid_lift(observe_pre_cma(source)) for name, source in sources() if _pre_hybrid_lift_source(name)}
    return digest(PRE_HYBRID_LIFT_ENTRY_POINTS, observed), len(observed)


def pre_route_digest():
    """All 11 rows, recomputed by the current gate, over exactly the sources the first comparator draft had."""
    observed = {}
    for name, source in sources():
        if _pre_route_source(name):
            rows = _as_pre_hybrid_lift(observe_pre_cma(source))
            rows['selector_cause'] = ('ok', json.dumps(_selector_causes(ps.strip_lean_comments(source), SELECTORS[:4]),
                                                       sort_keys=True))
            observed[name] = rows
    return digest(PRE_HYBRID_LIFT_ENTRY_POINTS, observed), len(observed)


#: All 11 earlier rows over the 1621 sources the corpus had before the exponent family beside the coherent readout (`SURFACE_DIGEST` then). `pre_exponent_digest`
#: recomputes it with the CURRENT gate, so equality proves the coherent exponent design moved no verdict and no message
#: on any earlier source.
PRE_EXPONENT_DIGEST = '515ccedf7b08f3aa843913dfd48ad8243b06896bcda4855fb6ed1dca1358955a'
PRE_EXPONENT_ENTRY_POINTS = ENTRY_POINTS[:11]
_EXPONENT_BODIES = ('fullrun/exponent-', 'comparator/hybrid-exponent-')


def _pre_exponent_source(name):
    parts = name.split('|')
    return _pre_cma_source(name) and not (len(parts) == 3 and parts[2].startswith(_EXPONENT_BODIES))


def pre_exponent_digest():
    """The 11 earlier rows, recomputed by the current gate, over exactly the sources the corpus had before the exponent family beside the coherent readout."""
    observed = {name: observe_pre_cma(source) for name, source in sources() if _pre_exponent_source(name)}
    return digest(PRE_EXPONENT_ENTRY_POINTS, observed), len(observed)


#: The catalytic phase-product step: all 12 rows over the 1701 sources the corpus had before it (`SURFACE_DIGEST`
#: then, with the comparator, the comparator framework's cut and route rules). The step changed one participant-facing sentence on
#: sources it does not admit: the full-run refusal's closing sentence now names catalytic phase-product steps.
#: `pre_cma_digest` recomputes the rows with the CURRENT gate, maps that one sentence back (`observe_pre_cma`), and
#: compares; equality proves the step moved no verdict and no other message on any earlier source. Every earlier
#: baseline above is recomputed through the same map.
PRE_CMA_DIGEST = '540101e5e397c208bde069657ed9bdbaf7eaa391b1c1d22df8cb489acd89c6c0'
PRE_CMA_ENTRY_POINTS = ENTRY_POINTS[:12]
_CMA_BODIES = ('fullrun/design-catalytic-step', 'fullrun/design-step-route', 'fullrun/cma-')
_CMA_SENTENCE = ('exact or approximate) and catalytic phase-product steps on the reference topology',
                 'exact or approximate) on the reference topology')


def _pre_cma_source(name):
    parts = name.split('|')
    return _pre_synthesis_source(name) and not (len(parts) == 3 and parts[2].startswith(_CMA_BODIES))


def observe_pre_cma(source):
    """`observe`, with the full-run refusal's closing sentence as it was before the catalytic phase-product step."""
    new, old = _CMA_SENTENCE
    return {point: tuple(v.replace(new, old) for v in row) for point, row in observe_pre_synthesis(source).items()}


#: The synthesis methods: all 13 rows over the 1781 sources the corpus had before them (`SURFACE_DIGEST` then).
#: `pre_synthesis_digest` recomputes the rows with the CURRENT gate, maps the two moved messages back (`observe_pre_synthesis`), and
#: compares; equality proves the methods moved no verdict and no other message on any earlier source. Every earlier
#: baseline is recomputed through the same map.
PRE_SYNTHESIS_DIGEST = '8dfdc1f35db7f9e9b719ca853d50d49c381e95f69cc6247faa6f25f8f66ebcb5'
_SYNTHESIS_BODIES = ('fullrun/synthesis-',)
_SYNTHESIS_SENTENCES = (('exact or approximate), catalytic phase-product steps and synthesis methods (fallback, mixedFallback, '
                  'direct) on the reference topology',
                  'exact or approximate) and catalytic phase-product steps on the reference topology'),
                 ('together with a synthesis method', 'together with a rotation-fallback backend'))


def _pre_synthesis_source(name):
    parts = name.split('|')
    return _pre_classic_source(name) and not (len(parts) == 3 and parts[2].startswith(_SYNTHESIS_BODIES))


def observe_pre_synthesis(source):
    """`observe`, with the two messages the synthesis methods moved as they were before."""
    def back(v):
        for new, old in _SYNTHESIS_SENTENCES:
            v = v.replace(new, old)
        return v
    return {point: tuple(back(v) for v in row) for point, row in observe_pre_classic(source).items()}


#: The classic cut written directly (`.classic m` in `t1`/`t2`/`t5`): every row over the 1901 sources the corpus had
#: before it (`SURFACE_DIGEST` then). It moved no verdict and one message, the approximate CT's shipped-form refusal,
#: which now names the classic cut (480 observations on 120 sources). `pre_classic_digest` recomputes the rows with the
#: CURRENT gate, maps that message back (`observe_pre_classic`), and compares. Every earlier baseline is recomputed
#: through the same map.
PRE_CLASSIC_DIGEST = '27b375e76c5c270062c26e2b603a6dd8b72f8ebbd9a6624dbaf1247ab5b322d3'
_CLASSIC_BODIES = ('comparator/classic-',)
_CLASSIC_SENTENCE = ('`t1`, `t2`, `t5` to `some (.truncated t)`, `some (.leadingBit t)` or `some (.classic m)`, `wide`, '
                     '`carry`, `accum`, `low` to `some t` (each may be `none`) -- with t and m numerals, as ',
                     '`t1`, `t2`, `t5` to `some (.truncated t)` or `some (.leadingBit t)`, `wide`, `carry`, `accum`, '
                     '`low` to `some t` (each may be `none`) -- with t a numeral, as ')


def _pre_classic_source(name):
    parts = name.split('|')
    return not (len(parts) == 3 and parts[2].startswith(_CLASSIC_BODIES))


def observe_pre_classic(source):
    """`observe`, with the approximate CT's refusal as it was before the classic cut was admitted directly."""
    new, old = _CLASSIC_SENTENCE
    return {point: tuple(v.replace(new, old) for v in row) for point, row in observe(source).items()}


def pre_classic_digest():
    """Every row, recomputed by the current gate, over exactly the sources the corpus had before the classic cut."""
    observed = {name: observe_pre_classic(source) for name, source in sources() if _pre_classic_source(name)}
    return digest(ENTRY_POINTS, observed), len(observed)


def pre_synthesis_digest():
    """All 13 rows, recomputed by the current gate, over exactly the sources the corpus had before the methods."""
    observed = {name: observe_pre_synthesis(source) for name, source in sources() if _pre_synthesis_source(name)}
    return digest(ENTRY_POINTS, observed), len(observed)


def pre_cma_digest():
    """The 12 pre-step rows, recomputed by the current gate, over exactly the sources the corpus had before the step."""
    observed = {name: observe_pre_cma(source) for name, source in sources() if _pre_cma_source(name)}
    return digest(PRE_CMA_ENTRY_POINTS, observed), len(observed)


def duplicate_columns(observed=None):
    """Pairs of entry points whose verdicts are identical on EVERY source -- i.e. rows that add no information.

    This is the self-check for the defect that started this harness. A row wired up wrongly (a keyword argument eaten
    by a trailing comma, a copy-pasted call that was never re-pointed) does not fail loudly; it quietly becomes a
    duplicate of its neighbour and inflates the claimed coverage. A digest cannot notice that about itself, so the
    harness is required to notice it instead: any pair here means the surface covers fewer entry points than it
    advertises, and the count in the report is wrong.

    A pair being listed is not automatically a bug -- two entry points can agree because one delegates to the
    other -- but it always means the claimed number must be stated as distinct BEHAVIOURS, not as rows."""
    observed = observations() if observed is None else observed
    columns = {point: tuple(rows[point] for rows in observed.values()) for point in ENTRY_POINTS}
    seen, duplicates = {}, []
    for point, column in columns.items():
        key = hashlib.sha256(repr(column).encode()).hexdigest()
        if key in seen:
            duplicates.append((seen[key], point))
        else:
            seen[key] = point
    return duplicates


def audit_qualify_full_run(observed=None):
    """Which sources `qualify_full_run=True` decides differently, and how.

    The non-negotiable for the change that widened this observation is that no refusal is lost and none is added, so
    the audit is stated as the two directions that would violate it:

      `accepts_more`  -- refused by the plain path, accepted under qualification. EXPECTED and the point of the
                         branch: qualifying a full run is a different question, and the dedicated harness never
                         publishes.
      `refuses_more`  -- accepted by the plain path, refused under qualification. Must be EMPTY. `validate` only
                         ever relaxes on this flag (it skips `check_full_run_selector` and widens
                         `ALLOWED_IMPORTS`), so a non-empty list means the branch is not monotone and is a defect.
      `cause_changed` -- refused by both, with a different message. Not a verdict change, but it is the
                         participant-facing text, so it is reported rather than hidden.
    """
    observed = observations() if observed is None else observed
    report = {'accepts_more': [], 'refuses_more': [], 'cause_changed': [], 'identical': []}
    for name, rows in observed.items():
        plain, qualified = rows['validate'], rows['validate_qfr']
        if plain == qualified:
            report['identical'].append(name)
        elif plain[0] != 'ok' and qualified[0] == 'ok':
            report['accepts_more'].append({'source': name, 'plain_refusal': plain[1]})
        elif plain[0] == 'ok' and qualified[0] != 'ok':
            report['refuses_more'].append({'source': name, 'qualified_refusal': qualified[1]})
        else:
            report['cause_changed'].append({'source': name, 'plain': plain[1], 'qualified': qualified[1]})
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--audit', action='store_true', help='Report what `qualify_full_run=True` decides differently')
    args = parser.parse_args()
    observed = observations()
    if args.audit:
        report = audit_qualify_full_run(observed)
        print(json.dumps({k: (len(v) if k == 'identical' else v) for k, v in report.items()}, indent=2))
    duplicates = duplicate_columns(observed)
    print(f'sources              {len(observed)}')
    print(f'rows                 {len(ENTRY_POINTS)}')
    print(f'distinct behaviours  {len(ENTRY_POINTS) - len(duplicates)}')
    print(f'duplicate columns    {duplicates or "none"}')
    print(f'surface digest       {digest(ENTRY_POINTS, observed)}')


if __name__ == '__main__':
    main()
