"""A tree goes through the verification and the publication a band policy goes through, for every selector.

One parametrised test per route: `tree_route.verify.verify` (the real stages, ForShor answered by the scripted lake,
whose printed document names the selector) and then `intake_v2.publish_tree_verification`, which is
`publish_verification` with the tree's PhaseProduct provider in the policy's place (the network and the ledger's write are
stood in for, as in the band policies' publication tests). Whatever a selector's rule is on a band policy is its rule on
a tree, so the assertions are the policy's: the boards and deltas a result is priced at, the archive's axes, the same
readout evidence on the same document at verification and at publication, and the pool rule on a hybrid.

The HRS-PP-hybrid and the approximate-QFT driver are verified and published like every other selector. A selector named in
`pp_provider.TREE_SELECTORS_AWAITING_PROOFS` is refused at verification by name instead: the cases below are then marked
to fail, and the refusal-by-name tests run.

WHAT IS REAL: the tree (`starter.EXAMPLES["bands"]`, whose bands are the recorded hybrid exports' policy, and the shipped
mixed tree), every stage of the verification but ForShor's own, the gates, the bindings, the pricing, the request and its
archive axes. The hybrid blocks are the recorded exports' (`export_v2/pytests/data`, printed by ForShor for the same
bands). STOOD IN FOR: ForShor's printed document (the scripted lake), the policy check's record, the publisher.
"""
from __future__ import annotations

import copy
import hashlib
import sys
from pathlib import Path

import pytest

EVALUATION = Path(__file__).resolve().parents[2]
REPO = EVALUATION.parent
for p in (EVALUATION, REPO, EVALUATION / "export_v2" / "pytests"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import intake_v2  # noqa: E402
from export_v2 import engine, mapping, pp_provider  # noqa: E402
from export_v2.canon import sha256_hex  # noqa: E402
from tree_route import starter  # noqa: E402
from tree_route.tests.test_tree_publish import published, record_for, tree_source  # noqa: E402

pytestmark = [pytest.mark.slow, pytest.mark.engine]

FULL_RUN_IMPORT = "ForShor.ShorVerification.Framework.FullRunDesign"
COMPARATOR_IMPORT = "ForShor.ShorVerification.Framework.ComparatorChoice"
AQFT_IMPORT = "ForShor.ShorVerification.Framework.AqftDriver"
PRIMITIVE_IMPORT = "ForShor.ShorVerification.Framework.PrimitiveSynthesis"
SEMICLASSICAL = "def submittedDesign : Shor.SubmissionDesign := { readout := .semiclassical }"
DESIGN = "def submittedFullRunDesign : Shor.FullRunDesign :="
SELECTION = "forshor.full-run-selection/v1"
LOCAL = "forshor.design-local/v1"
CATALYTIC_EXACT = {"backend": "catalytic", "target": "exact"}
CEILING = "⟨1, 3, by decide, by decide, by decide⟩"
DRIVER = {"schema": "forshor.aqft-driver/v1", "work": {"choice": "arithmeticCT", "t": 85},
          "dataCarry": {"choice": "directCT", "t": 85}}
COMPARATOR = "def submittedComparator : Shor.ComparatorChoice := .hrsPPHybrid"


def selection(**body):
    return {"submitted_full_run": {"schema": SELECTION, "design": {"schema": LOCAL, **body}}}


def measured(**extra):
    return {"submitted_readout": "semiclassical", **extra}


def lowerer_record(driver=False, measured=True):
    """The `lowerer` record ForShor's tree print puts in the hybrid block (`HRSHybrid.TreeProofs.record`)."""
    theorems = {"census": ["Hybrid.siteList_rows", "Hybrid.census_coreFor"], "core_error": ["Hybrid.hybridCore_error"],
                "circuit": ["Hybrid.balancedMeasured2048_of" if measured else "Hybrid.balancedCoherent2048_of"]}
    if driver:
        theorems["driver"] = ["Hybrid.aqftLowSpec", "Hybrid.aqftHybridCore_peak"]
    return {"kind": "tree", "reading": "the hybrid's theorems are read at ofTree P t",
            "instance": "Shor.PhaseProductLowerer.ofTree", "facts": "Shor.PhaseProductLowerer.ofTreeFacts",
            "obligations": "Shor.PhaseProductLowerer.treeObligations",
            "angle_free": "Shor.PhaseProductLowerer.ofTree_angleFree", "theorems": theorems,
            "premises": "the pools printed in `pools` fit the hybrid's sites"}


def recorded_hybrid(key):
    """The hybrid selection keys of a recorded export (`_hybrid_support.DOCS[key]`), as a tree prints them: the hybrid
    block carries the tree's `lowerer` record."""
    import _hybrid_support as S
    return with_lowerer(S.raw(key))


def with_lowerer(doc):
    keys = {k: copy.deepcopy(doc[k]) for k in doc if k.startswith("submitted_") or k == "hybrid"}
    keys["hybrid"]["lowerer"] = lowerer_record("submitted_aqft_driver" in keys, keys.get("submitted_readout") == "semiclassical")
    return keys


def recorded_hybrid_driver():
    """The recorded hybrid export with an approximate-QFT driver (`data/aqft_hybrid_driver_B`): on the hybrid the driver's
    roles are the hybrid's cuts, and the block's record names the driver's theorems."""
    import gzip
    import json
    with gzip.open(EVALUATION / "export_v2" / "pytests" / "data" / "aqft_hybrid_driver_B.json.gz") as f:
        return with_lowerer(json.load(f))


def recorded_with_methods(key, method="fallback", driver=False):
    """A recorded hybrid export (the coherent `A`, or the measured driver export) with a global synthesis method and the
    comparator family's added to its selection, as ForShor prints them for that declaration (the two combinations:
    methods beside the coherent hybrid, methods beside the driver on the hybrid)."""
    import _synthesis_support as SS
    import _hybrid_support as S
    if driver:
        doc, text = SS.recorded("aqft_hybrid_driver_B")
    else:
        doc, text = S.raw(key), ""
    doc, _ = SS.with_methods(doc, text or "import ForShor.ShorVerification.Framework.ComparatorChoice\n"
                                          "\n\nend PolicySubmission", method)
    return with_lowerer(doc)


#: id -> (printed selection keys, framework imports, declarations, the archive's axes beyond the readout)
CASES = {
    "plain": ({}, (), (), {}),
    "coherent-readout": ({"submitted_readout": "coherent"}, (), (), {}),
    "semiclassical-readout": (measured(), (), (SEMICLASSICAL,), {}),
    "coherent-exponent-design": (
        {"submitted_readout": "coherent", **selection(qft={"exponent": CATALYTIC_EXACT})}, (FULL_RUN_IMPORT,),
        (f"{DESIGN} {{ exponent := some ⟨.catalytic, .exact⟩ }}",), {"design": True}),
    "qft-design": (
        measured(**selection(modmul="reference", qft={f: CATALYTIC_EXACT for f in ("data", "work", "scratch")})),
        (FULL_RUN_IMPORT,), (SEMICLASSICAL, f"{DESIGN} {{ data := some ⟨.catalytic, .exact⟩, "
                                            f"work := some ⟨.catalytic, .exact⟩, scratch := some ⟨.catalytic, .exact⟩ }}"),
        {"design": True}),
    "synthesis-global": (
        measured(**selection(synthesis={"global": "fallback"})), (FULL_RUN_IMPORT,),
        (SEMICLASSICAL, f"{DESIGN} {{ synthesis := some .fallback }}"), {"synthesis": True}),
    "synthesis-step": (
        measured(**selection(phase_product={"step2": {"backend": "mixed_fallback"}})), (FULL_RUN_IMPORT,),
        (SEMICLASSICAL, f"{DESIGN} {{ step2 := some .mixedFallback }}"), {"synthesis": True}),
    "synthesis-family": (
        measured(**selection(qft={"data": {"rotation_backend": "direct"}})), (FULL_RUN_IMPORT,),
        (SEMICLASSICAL, f"{DESIGN} {{ dataRotations := some .direct }}"), {"synthesis": True}),
    "catalytic-steps": (
        measured(**selection(phase_product={"step2": {"backend": "catalytic", "max_error": "1e-3", "max_leaf_bits": 24},
                                            "step4": {"backend": "catalytic", "max_error": "1e-3", "max_leaf_bits": 24}})),
        (FULL_RUN_IMPORT,), (SEMICLASSICAL, f"{DESIGN} {{ step2 := some (.catalytic {CEILING}), "
                                            f"step4 := some (.catalytic {CEILING}) }}"), {"design": True}),
    "catalytic-b2": (
        measured(submitted_primitive={"schema": "forshor.primitive-selection/v1", "scope": "pp", "backend": "catalytic-b2"}),
        (PRIMITIVE_IMPORT,), (SEMICLASSICAL, "def submittedPrimitive : Shor.PrimitiveSynthesis := .catalyticB2"),
        {"full_primitive": "catalyticB2"}),
    "hybrid-measured": (
        recorded_hybrid("B"), (COMPARATOR_IMPORT,), (SEMICLASSICAL, COMPARATOR), {"comparator": True}),
    "hybrid-coherent": (recorded_hybrid("A"), (COMPARATOR_IMPORT,), (COMPARATOR,), {"comparator": True}),
    "hybrid-driver": (
        recorded_hybrid_driver(), (COMPARATOR_IMPORT, AQFT_IMPORT),
        (SEMICLASSICAL, COMPARATOR, "def submittedAqftDriver : Shor.AqftDriver := "
                                    "{ work := .directCT 85, dataCarry := .arithmeticCT 85 }"),
        {"comparator": True, "aqft": True}),
    "hybrid-coherent-synthesis": (
        recorded_with_methods("A"), (COMPARATOR_IMPORT, FULL_RUN_IMPORT),
        (COMPARATOR, f"{DESIGN} {{ comparatorRotations := some .fallback, synthesis := some .fallback }}"),
        {"comparator": True, "synthesis": True}),
    "hybrid-driver-synthesis": (
        recorded_with_methods(None, driver=True), (COMPARATOR_IMPORT, AQFT_IMPORT, FULL_RUN_IMPORT),
        (SEMICLASSICAL, COMPARATOR, "def submittedAqftDriver : Shor.AqftDriver := "
                                    "{ work := .directCT 85, dataCarry := .arithmeticCT 85 }",
         f"{DESIGN} {{ comparatorRotations := some .fallback, synthesis := some .fallback }}"),
        {"comparator": True, "aqft": True, "synthesis": True}),
    "driver": (measured(submitted_aqft_driver=DRIVER), (AQFT_IMPORT,),
               (SEMICLASSICAL, "def submittedAqftDriver : Shor.AqftDriver := "
                               "{ work := .arithmeticCT 85, dataCarry := .directCT 85 }"), {"aqft": True}),
}
CMP_CATALYTIC = f"{DESIGN} {{ comparator := some ⟨.catalytic, .exact⟩ }}"
CUTS = ("def submittedHybridApproxCT : Shor.HybridApproxCT := "
        "{ t1 := some (.truncated 85), t2 := some (.truncated 85), t5 := some (.truncated 85) }")
STEP3 = "def submittedHybridStep3 : Shor.HybridStep3 := .flagCarry"


def route(name):
    return f"def submittedScaledCatalyticRoute : Shor.ScaledCatalyticRoute := {name}"


def hybrid_print_case(*declarations, imports=(), measured=True, **axes):
    return ({}, (COMPARATOR_IMPORT, *imports), ((SEMICLASSICAL,) if measured else ()) + (COMPARATOR, *declarations),
            {"comparator": True, **axes})


#: Cases with no scripted selection keys: only a real print (`test_tree_real_prints`) says what ForShor prints for them. The
#: mixed tree (explicit nodes beside band tables) with the hybrid, whose census is its own recursion's.
PRINT_ONLY = {
    "hybrid-mixed": ({}, (COMPARATOR_IMPORT,), (SEMICLASSICAL, COMPARATOR), {"comparator": True}),
    # the approximate-QFT driver on the hybrid, on the mixed tree: the driver's cuts are folded into the hybrid's slots, whose
    # census is the tree's own recursion
    "hybrid-driver-mixed": ({}, (COMPARATOR_IMPORT, AQFT_IMPORT),
                            (SEMICLASSICAL, COMPARATOR, "def submittedAqftDriver : Shor.AqftDriver := "
                                                        "{ work := .directCT 85, dataCarry := .arithmeticCT 85 }"),
                            {"comparator": True, "aqft": True}),
    # the scaled-QFT route B (it builds the a = -M member under a catalytic comparator family, a design, so only on the
    # semiclassical readout: Lean refuses it beside the coherent one), the flag-carry Step 3 and the approximate-CT cuts, on the
    # bands tree, measured and coherent
    "hybrid-route-leafY-measured": hybrid_print_case(CMP_CATALYTIC, route(".leafY"), imports=(FULL_RUN_IMPORT,)),
    "hybrid-route-extendedHalf-measured": hybrid_print_case(CMP_CATALYTIC, route(".extendedHalf"), imports=(FULL_RUN_IMPORT,)),
    "hybrid-flag-carry-measured": hybrid_print_case(STEP3),
    "hybrid-flag-carry-coherent": hybrid_print_case(STEP3, measured=False),
    "hybrid-cuts-measured": hybrid_print_case(CUTS),
    "hybrid-cuts-coherent": hybrid_print_case(CUTS, measured=False),
}
#: The selectors a case names, in `pp_provider.TREE_SELECTORS_AWAITING_PROOFS`'s words.
SELECTORS = {"hybrid-measured": "hrs-pp-hybrid", "hybrid-coherent": "hrs-pp-hybrid", "hybrid-driver": "hrs-pp-hybrid",
             "hybrid-coherent-synthesis": "hrs-pp-hybrid", "hybrid-driver-synthesis": "hrs-pp-hybrid", "driver": "aqft-driver"}


def awaiting(case):
    return SELECTORS.get(case) in pp_provider.TreeProvider.awaiting_proofs


def params():
    out = []
    for case in CASES:
        marks = []
        if SELECTORS.get(case):
            marks.append(pytest.mark.xfail(
                condition=awaiting(case), strict=True, raises=AssertionError,
                reason="a tree's Lean proofs for this selector are not over the lowerer yet "
                       "(pp_provider.TREE_SELECTORS_AWAITING_PROOFS)"))
        out.append(pytest.param(case, id=case, marks=marks))
    return out


def tree_for(case):
    bands = case.startswith("hybrid") and (case not in PRINT_ONLY or "mixed" not in case)
    return starter.EXAMPLES["bands"]() if bands else starter.EXAMPLES["mixed"]()


def catalyst_words(monkeypatch):
    """The catalyst preparation words, made by the certified synthesiser on the operator's machine
    (`b2_preparation.run_driver`): here words of no T at the widths and budgets the provider's own layout asks for, in
    the driver's result shape, so the real `bind` rules on them."""
    from fractions import Fraction
    from export_v2 import b2_preparation as B

    def driver(policy, **kw):
        cases = B.cases(policy)
        return {"schema": B.SCHEMA, "provenance": {"driverSha256": hashlib.sha256(B.DRIVER.read_bytes()).hexdigest()},
                "cases": {k: {"b": c["b"], "budget": c["budget"], "metric": "op_projective",
                              "wordTolerance": str(Fraction(c["budget"]) / (c["b"] - 3)),
                              "words": {f"{(1 << j) - 1}/{1 << j}": "H" for j in range(4, c["b"] + 1)}}
                          for k, c in cases.items()}}

    monkeypatch.setattr(B, "run_driver", driver)


def case_source(case):
    """`(tree, source)` of a case: the tree and the source that declares its selectors."""
    _, imports, declarations, _ = {**CASES, **PRINT_ONLY}[case]
    raw = tree_for(case)
    return raw, tree_source(raw, imports, declarations)


def run(case, tmp_path, monkeypatch, printed=None):
    """`(verification, model, axes)` of a case. `printed` is the document ForShor printed for the case's source (a real
    print, `test_tree_real_prints`); without it the scripted lake prints the tree's own data and the case's selection keys."""
    keys, imports, declarations, axes = {**CASES, **PRINT_ONLY}[case]
    if axes.get("full_primitive"):
        catalyst_words(monkeypatch)
    raw, source = case_source(case)
    v, model = record_for(tmp_path, raw, copy.deepcopy(keys), source=source, printed=printed)
    return v, model, axes


@pytest.mark.parametrize("case", params())
def test_a_tree_is_verified_and_published_as_a_band_policy_is(case, tmp_path, monkeypatch):
    v, model, axes = run(case, tmp_path, monkeypatch)
    assert_published_as_a_band_policy_is(v, model, axes, monkeypatch)


def assert_full_board_q_is_proved_only_for_the_circuit_the_proof_covers(request):
    """A tree's full-board Q is labelled kernel-checked, and its panel names the module, exactly when the panel prices the plain
    balanced reference circuit (no design block): the module states that circuit's peak. A tree that prices a design (a readout,
    a QFT design, catalytic steps, the hybrid, the driver, catalyticB2, a synthesis method) is labelled as a band policy's Q is,
    evaluated, and names no proof: the reference circuit's number is not its Q."""
    full = [p for p in request["priced"] if p["board"] == "full"]
    assert full
    for p in full:
        f, tree = p["panel"]["fullRun"], p["panel"]["tree"]
        designs = [k for k in mapping.DESIGN_BLOCKS if k in f]
        if designs:
            assert "fullQubitsProof" not in tree, designs
            assert f["qubitsLabel"] == mapping.peak_label(False) and f["qubitsRule"] == mapping.peak_rule(False), designs
            assert "kernel-checked" not in f["qubitsLabel"] and "TreePolicyFullQubits" not in f["qubitsRule"], designs
        else:
            proof = tree["fullQubitsProof"]
            assert proof["theorem"] == "TreePolicyFullQubits.fullQubits"
            assert "TreePolicyFullQubits.fullQubits" in f["qubitsLabel"] and "kernel-checked" in f["qubitsLabel"]
            w = f["widths"]
            assert p["row"]["qubits"] == f["qubits"] == w["xW"] + w["yW"] + 1 + w["workW"] + w["scratchW"] + 1 + proof["extra"]
            assert f["peakExtra"] == proof["extra"]


def assert_pp_board_q_is_proved_only_when_it_is_the_ranked_q(request):
    """The PhaseProduct board's kernel-checked Q (`TreePolicyQubits`) is the row's Q, except beside the standalone primitive
    (catalyticB2), whose own Q is the ranked one: the panel then carries a band policy's label for its Q, and the kernel-checked
    number is not presented as the ranked Q."""
    pp = [p for p in request["priced"] if p["board"] == "pp"]
    assert pp
    for p in pp:
        panel = p["panel"]
        if "primitive" in panel:
            assert p["row"]["qubits"] == panel["primitive"]["qubits"] != panel["qubits"]
            assert "kernel-checked" not in panel["qubitsLabel"] and "TreePolicyQubits" not in panel["qubitsRule"]
            assert panel["qubitsLabel"] == engine.load().frontier.QUBITS_LABEL_PEAK
        else:
            assert p["row"]["qubits"] == panel["qubits"]
            assert "TreePolicyQubits.qubits" in panel["qubitsLabel"] and "kernel-checked" in panel["qubitsLabel"]


def assert_published_as_a_band_policy_is(v, model, axes, monkeypatch):
    assert v["status"] == "success", v.get("detail")
    request, archive = published(v, model, monkeypatch)

    # the boards and deltas of a policy's rule: every board at every delta, the hybrid's full board at 1e-2 only (rule
    # of the pool), its PhaseProduct board at all four
    hybrid = "comparator" in axes
    expected = {(b, d) for b in ("pp", "full") for d in mapping.DELTA_KEYS
                if not (hybrid and b == "full" and d != mapping.HYBRID_DELTA)}
    assert {(p["board"], p["delta"]) for p in request["priced"]} == expected
    full = {p["delta"]: p for p in request["priced"] if p["board"] == "full"}
    assert all(p["panel"]["tree"] for p in request["priced"])
    assert_full_board_q_is_proved_only_for_the_circuit_the_proof_covers(request)
    assert_pp_board_q_is_proved_only_when_it_is_the_ranked_q(request)

    # the archive's axes, the ones a band policy's publication records, and the route
    assert archive["route"] == "tree"
    assert archive["readout"] == ("semiclassical" if v["printed"].get("submitted_readout") == "semiclassical" else "coherent")
    assert (archive.get("design") is not None) == bool(axes.get("design"))
    assert (archive.get("synthesis") is not None) == bool(axes.get("synthesis"))
    assert archive.get("full_primitive") == axes.get("full_primitive")
    assert (archive.get("comparator") is not None) == hybrid
    assert (archive.get("aqft") is not None) == bool(axes.get("aqft"))
    assert (request["archive"].get("comparator") is not None) == hybrid
    assert (request["archive"].get("aqft") is not None) == bool(axes.get("aqft"))
    assert (request["archive"].get("primitive") is not None) == bool(axes.get("full_primitive"))

    # a measured result's readout evidence is bound on the same document at verification and at publication
    readout = v.get("localReadoutQualification", {}).get("evidence")
    if v["printed"].get("submitted_readout") == "semiclassical":
        assert readout is not None
        view = pp_provider.TreeProvider(v["printed"]["raw"]).export_view(intake_v2.without_primitive(v["printed"]))
        assert readout["irSha256"] == sha256_hex(view) and readout["sourceSha256"] == hashlib.sha256(
            v["leanSource"].encode()).hexdigest()
        # on the hybrid with a driver, the request's readout evidence is bound on the document with the driver's cuts
        # restated (`intake_v2.aqft_folded`), for a policy as for a tree
        sent = readout
        if hybrid and axes.get("aqft"):
            folded = intake_v2.aqft_folded(intake_v2.fallback_rotations(view, hybrid=True)[0])
            sent = pp_provider.TreeProvider(v["printed"]["raw"]).readout_evidence(
                folded, readout["verifierPin"], v["leanSource"].encode())
            assert sent["irSha256"] != readout["irSha256"]
        assert request["submission"]["verification"]["readout"] == sent
        for p in request["priced"]:
            assert p["panel"]["verification"]["readout"] == sent
    else:
        assert "readout" not in request["submission"]["verification"]

    # the rows are the policy's: the synthesis methods' row is an expected T at the design delta alone
    row = full[mapping.DESIGN_DELTA if not hybrid else mapping.HYBRID_DELTA]["row"]
    assert (row.get("tKind") == "expected") == bool(axes.get("synthesis"))
    if axes.get("synthesis"):
        assert [d for d, p in full.items() if "expected" in p["panel"]["fullRun"]] == [mapping.DESIGN_DELTA]
    if axes.get("full_primitive"):
        # the full board's price and, as for a policy, the PhaseProduct board's own row repriced with the primitive
        assert all("primitive" in p["panel"]["fullRun"] for p in full.values())
        assert all(p["panel"]["primitive"]["primitive"] == "catalyticB2" and p["row"]["T"] == p["panel"]["primitive"]["rankedT"]
                   for p in request["priced"] if p["board"] == "pp")
    if axes.get("aqft") and not hybrid:
        assert all("aqft" in p["panel"]["fullRun"] for p in full.values())
    if hybrid:
        assert "hybrid" in full[mapping.HYBRID_DELTA]["panel"]["fullRun"]
        assert full[mapping.HYBRID_DELTA]["panel"]["fullRun"]["hybrid"]["evidence"]["policyDigest"] == \
            request["submission"]["policyDigest"]
        # the panel cites the lowerer record exactly as ForShor printed it
        assert full[mapping.HYBRID_DELTA]["panel"]["fullRun"]["hybrid"]["evidence"]["lowerer"] == \
            v["printed"]["hybrid"]["lowerer"]


@pytest.mark.parametrize("case", [c for c in SELECTORS])
def test_a_selector_without_its_proofs_is_refused_at_verification_by_name(case, tmp_path, monkeypatch):
    """While a name is on `TREE_SELECTORS_AWAITING_PROOFS` the verification refuses it, by that name, before any
    pricing; once it leaves, this test has nothing to say and is skipped."""
    if not awaiting(case):
        pytest.skip("this selector's proofs are over the tree's lowerer")
    v, _, _ = run(case, tmp_path, monkeypatch)
    assert v["status"] == "refused" and v["phase"] == "forshor", v
    assert v["detail"].startswith(f"R:tree-lowerer-proofs: a tree's {SELECTORS[case]} is not accepted yet"), v["detail"]
    assert "publishable" not in v or v["publishable"] is False


def cut_hybrid(tmp_path, cut):
    """The recorded hybrid export F (members cut at `cut`) as a tree's print, with the tree's source declaring the cut."""
    import test_hybrid_publication as H
    doc, _ = H.cut_members(cut)
    keys = {k: copy.deepcopy(doc[k]) for k in doc if k.startswith("submitted_") or k == "hybrid"}
    keys["hybrid"]["lowerer"] = lowerer_record(measured=keys.get("submitted_readout") == "semiclassical")
    imports, declarations = (COMPARATOR_IMPORT,), (SEMICLASSICAL, COMPARATOR,
                                                   "def submittedHybridApproxCT : Shor.HybridApproxCT := { wide := some "
                                                   f"{cut}, carry := some {cut}, accum := some {cut}, low := some {cut} }}")
    raw = starter.EXAMPLES["bands"]()
    return record_for(tmp_path, raw, keys, source=tree_source(raw, imports, declarations))


def test_a_hybrid_beyond_its_pool_is_refused_at_verification_by_name(tmp_path):
    """Rule of the pool: a hybrid's full-board row is priced at 1e-2 alone, so its allowances must fit that delta's pool
    at verification (never `passed, then refused at publication`), on a tree as on a band policy. A tree whose
    selector has no proofs yet is refused for that first (`test_a_selector_without_its_proofs...`)."""
    if awaiting("hybrid-measured"):
        pytest.skip("this selector's proofs are over the tree's lowerer")
    import intake_v2
    v, _ = cut_hybrid(tmp_path, 30)
    assert v["status"] == "refused" and v["phase"] == "forshor", v
    assert v["detail"].startswith(f"{intake_v2.HYBRID_POOL_REFUSAL}: R:budget: ") and "pool 0.005" in v["detail"]


@pytest.mark.xfail(condition=awaiting("hybrid-measured"), strict=True, raises=AssertionError,
                   reason="the hybrid's proofs are not over a tree's lowerer yet")
def test_a_hybrid_that_fits_the_1e2_pool_alone_publishes_full_at_1e2_and_pp_at_four(tmp_path, monkeypatch):
    v, model = cut_hybrid(tmp_path, 33)
    assert v["status"] == "success", v.get("detail")
    request, _ = published(v, model, monkeypatch)
    assert sorted((p["board"], p["delta"]) for p in request["priced"]) == sorted(
        [("pp", d) for d in mapping.DELTA_KEYS] + [("full", "1e-2")])


def test_a_hybrid_block_without_its_lowerer_record_is_refused_at_verification_by_name(tmp_path):
    """The tree's hybrid block names the lowerer its theorems are read at; a block without it, for another kind of
    lowerer, with a field it does not know, or whose driver theorems do not follow the document, is refused."""
    if awaiting("hybrid-measured"):
        pytest.skip("this selector's proofs are over the tree's lowerer")
    keys = recorded_hybrid("B")
    drop = copy.deepcopy(keys)
    del drop["hybrid"]["lowerer"]
    kind = copy.deepcopy(keys)
    kind["hybrid"]["lowerer"]["kind"] = "policy"
    extra = copy.deepcopy(keys)
    extra["hybrid"]["lowerer"]["note"] = "x"
    driver = copy.deepcopy(keys)
    driver["hybrid"]["lowerer"]["theorems"]["driver"] = ["Hybrid.aqftLowSpec"]
    for i, bad in enumerate((drop, kind, extra, driver)):
        raw = starter.EXAMPLES["bands"]()
        v, _ = record_for(tmp_path / str(i), raw, bad, source=tree_source(raw, (COMPARATOR_IMPORT,), (SEMICLASSICAL, COMPARATOR)))
        assert v["status"] == "refused" and v["phase"] == "forshor", v
        assert "R:hybrid-lowerer" in v["detail"], v["detail"]


@pytest.mark.parametrize("case", list(SELECTORS))
def test_the_refusal_by_name_still_works_when_a_selector_is_listed(case, tmp_path, monkeypatch):
    """The mechanism outlives the list being empty: naming a selector in `awaiting_proofs` refuses a tree that selects it,
    at verification, before any pricing."""
    monkeypatch.setattr(pp_provider.TreeProvider, "awaiting_proofs", (SELECTORS[case],))
    v, _, _ = run(case, tmp_path, monkeypatch)
    assert v["status"] == "refused" and v["phase"] == "forshor", v
    assert v["detail"].startswith(f"R:tree-lowerer-proofs: a tree's {SELECTORS[case]} is not accepted yet"), v["detail"]
