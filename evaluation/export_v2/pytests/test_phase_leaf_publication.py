"""The PhaseProduct leaf through the real verification and publication (`intake_v2.verify_submission` ->
`publish_verification`, and a tree's `tree_route.verify` -> `publish_tree_verification`): the PhaseProduct board's price
(`pp_leaf_overlay`) at 1e-2, the full board's hook, the archive's `leaf` axis, and the refusals by name.

WHAT IS REAL: the recorded compiled exports and the Lean sources ForShor compiled to print them (`test_hybrid_publication`),
every gate, binding, overlay and the request. ADDED: the `submitted_phase_leaf` key and the `def submittedPhaseLeaf ...`
line (the contract's compiled form for that line; these bytes were not printed by ForShor). STOOD IN FOR: ForShor's build
(it prints the document), the STO mirror, the catalyst synthesiser (recorded words), the publisher, and -- where a test
says so -- the full board's leaf rule (`full_leaf_overlay.project`, stood in for where a test checks the PhaseProduct
board's price alone; `test_the_full_board_rule_prices_the_leaf_at_publication` runs it unpatched). A leaf submission's
rows exist at 1e-2 only.

`LEAF_REQUEST_DUMP=<dir>` writes every leaf request built here, for a round trip through the results contract's
`parsePublishRequest`.
"""
from __future__ import annotations

import copy
import gzip
import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

import _hybrid_support as S
import test_hybrid_publication as H
from test_hybrid_publication import ctx, publisher  # noqa: F401  (fixtures)

import intake_v2
from export_v2 import full_leaf_overlay, mapping, phase_leaf as L, pp_leaf_overlay
from export_v2.canon import canonical_json

pytestmark = pytest.mark.slow

PREP = json.loads(gzip.decompress((H.DATA / "b2_preparation_template.json.gz").read_bytes()))
B2 = dict(L.UNIFORM_SELECTION)
B2_LINE = "def submittedPrimitive : Shor.PrimitiveSynthesis := .catalyticB2"
PRIMITIVE_IMPORT = "import ForShor.ShorVerification.Framework.PrimitiveSynthesis\n"
LEAF_IMPORT = "import ForShor.ShorVerification.Framework.PhaseLeaf\n"
HYBRID_LINE = b"def submittedComparator : Shor.ComparatorChoice := .hrsPPHybrid\n"
LEAN_METHOD = {"fallback": ".fallback", "mixed_fallback": ".mixedFallback", "direct": ".direct"}
CEILING = "⟨25, 5, by decide, by decide, by decide⟩"


def rotations(method):
    return {"schema": L.SCHEMA, "form": "rotations", "method": method}, f".rotations {LEAN_METHOD[method]}"


def plain(key):
    text = H.source(key)
    assert text.count(HYBRID_LINE) == 1
    imp = b"import ForShor.ShorVerification.Framework.ComparatorChoice\n"
    return intake_v2.without_comparator(S.raw(key)), text.replace(HYBRID_LINE, b"").replace(imp, b"")


def with_line(doc, text, line, keys, imports=()):
    doc = copy.deepcopy(doc)
    doc.update(copy.deepcopy(keys))
    text = text.decode()
    for imp in imports:
        if imp not in text:
            first = text.index("import ")
            text = text[:first] + imp + text[first:]
    body, tail = text.rsplit("\n\nend PolicySubmission", 1)
    return doc, (body + "\n" + line + "\n\nend PolicySubmission" + tail).encode()


def with_leaf(doc, text, selection, value):
    keys = {L.LEAF_KEY: selection} if selection is not None else {}
    return with_line(doc, text, f"def submittedPhaseLeaf : Shor.PhaseLeaf := {value}", keys, (LEAF_IMPORT,))


#: (export, readout route, Lean source) of each base case.
BASES = {"coherent": lambda: (*plain("A"), True), "measured": lambda: (*plain("B"), True),
         "hybrid-coherent": lambda: (S.raw("A"), H.source("A"), True),
         "hybrid-measured": lambda: (S.raw("B"), H.source("B"), True)}


def fake_full(P, full, view_full, leaf, **hooks):
    """A stand-in for the full board's leaf rule, in the results contract's shape: a price below the run's own."""
    return {"schema": L.PRICE_SCHEMA, "form": leaf.form, **({"method": leaf.method} if leaf.form == "rotations" else {}),
            "rule": "full-leaf-stand-in", "rankedT": float(full["T"]) * 0.75, "tKind": "expected",
            "params": ({"epsExact": "1/1000000"} if leaf.form == "rotations" else {"maxError": leaf.max_error}),
            "ledger": {"pool": "1/200", "total": "1/400"}, "sites": {"step1": {"sites": 1}}}


def verified(ctx, monkeypatch, tmp_path, doc, text, readout):  # noqa: F811
    """The receipt the verifier route itself writes for this export and source (ForShor's build prints `doc`)."""
    from scripts.ci import policy_source
    policy_source.validate(text.decode())                        # the CI source gate admits the file
    monkeypatch.setattr(intake_v2, "forshor_build", lambda *a, **kw: copy.deepcopy(doc))
    monkeypatch.setattr(intake_v2, "b2_preparation_result", lambda P: copy.deepcopy(PREP))
    v = intake_v2.verify_submission(None, lean_policy=text.decode(), login=H.LOGIN, tree=tmp_path,
                                    workdir=tmp_path / "verify", forshor_tree=tmp_path, qualify_readout=readout,
                                    run_mirror_fn=lambda *a, **kw: {"record": {}}, log=lambda s: None)
    v = json.loads(json.dumps(v))
    v["createdAt"] = H.AT
    return v


def published(ctx, publisher, monkeypatch, tmp_path, doc, text, readout):  # noqa: F811
    v = verified(ctx, monkeypatch, tmp_path, doc, text, readout)
    publisher.publish(v, tmp_path)
    request = json.loads(json.dumps(publisher.sent[-1]))
    request["evaluation"]["evaluatedAt"] = H.AT                 # the recovery loop stamps the clock
    return v, request, publisher.archived[-1]


def dump(name, request):
    out = os.environ.get("LEAF_REQUEST_DUMP")
    if out:
        Path(out).mkdir(parents=True, exist_ok=True)
        (Path(out) / f"{name}.json").write_text(canonical_json(request))


def without_source(value):
    """`value` without its source digests (`sourceSha256`, wherever evidence binds the source: the leaf's source has one
    line more)."""
    if isinstance(value, dict):
        return {k: without_source(v) for k, v in value.items() if k != "sourceSha256"}
    if isinstance(value, list):
        return [without_source(v) for v in value]
    return value


def assert_the_leaf_moves_only_its_own_numbers(request, plain_request, selection):
    """Every PhaseProduct panel carries the leaf and ranks it; every full panel carries the full board's block; every
    other byte of every panel is the plain request's (the verification differs only in the source digest)."""
    leaf = L.leaf_of_selection(selection)
    # A leaf submission's rows exist at mapping.DESIGN_DELTA only, on both boards.
    assert {(p["board"], p["delta"]) for p in request["priced"]} == \
        {(p["board"], p["delta"]) for p in plain_request["priced"] if p["delta"] == mapping.DESIGN_DELTA}
    before = {(p["board"], p["delta"]): p for p in plain_request["priced"]}
    for p in request["priced"]:
        old = before[(p["board"], p["delta"])]
        panel, row = p["panel"], p["row"]
        block = panel["leaf"] if p["board"] == "pp" else panel["fullRun"]["leaf"]
        assert mapping.leaf_declaration_of(block) == leaf.label()
        assert row["T"] == block["rankedT"] and row.get("tKind") == ("expected" if block["tKind"] == "expected" else None)
        assert row["qubits"] == block.get("qubits", old["row"]["qubits"])
        assert "leaf" not in row                                 # the publisher writes row.leaf itself
        bare = lambda q: {k: v for k, v in q.items() if k not in ("leaf", "verification", "fullRun")}  # noqa: E731
        assert bare(panel) == bare(old["panel"])
        assert without_source(panel["verification"]) == without_source(old["panel"]["verification"])
        if p["board"] == "full":
            assert without_source({k: v for k, v in panel["fullRun"].items() if k != "leaf"}) == \
                without_source(old["panel"]["fullRun"])
        else:
            assert "sites" not in block and panel["fullRun"] is None
    assert request["archive"] == plain_request["archive"] and "leaf" not in request["archive"]


@pytest.mark.parametrize("method", ["fallback", "mixed_fallback", "direct"])
@pytest.mark.parametrize("base", sorted(BASES))
def test_a_rotations_leaf_is_verified_and_published_on_both_boards(ctx, publisher, monkeypatch, tmp_path, base, method):  # noqa: F811
    """Fails if a declared rotations leaf is not bound at verification, not priced on every PhaseProduct panel at every
    delta (and handed to the full board's rule on every full panel), not ranked with its T kind, or moves any other
    number; or if the archive does not record its axis."""
    if method != "fallback" and base.startswith("hybrid"):
        pytest.skip("the hybrid is exercised with one method; the methods' prices are the same rule on every base")
    doc, text, readout = BASES[base]()
    _v, plain_request, plain_archive = published(ctx, publisher, monkeypatch, tmp_path / "plain", doc, text, readout)
    monkeypatch.setattr(full_leaf_overlay, "project", fake_full)
    selection, value = rotations(method)
    ldoc, ltext = with_leaf(doc, text, selection, value)
    v, request, archive = published(ctx, publisher, monkeypatch, tmp_path / "leaf", ldoc, ltext, readout)
    assert v["localPhaseLeafQualification"] == intake_v2.leaf_qualification(ldoc)
    assert_the_leaf_moves_only_its_own_numbers(request, plain_request, selection)
    assert archive == {**plain_archive, "leaf": selection}
    for p in request["priced"]:
        if p["board"] == "pp":
            block = p["panel"]["leaf"]
            assert block["tKind"] == "expected" and block["params"]["rotations"] == p["panel"]["gateCounts"]["rotation"]
            assert ("qubits" in block) == (method != "direct")
            assert block["ledger"]["closes"] is True and block["ledger"]["total"] == block["ledger"]["pool"]
    dump(f"band-{base}-rotations-{method}", request)


@pytest.mark.parametrize("base", ["coherent", "measured"])
def test_the_full_board_rule_prices_the_leaf_at_publication(ctx, publisher, monkeypatch, tmp_path, base):  # noqa: F811
    """The full board's own rule (`full_leaf_overlay`, unpatched): the request's full panel is the leaf's block at 1e-2
    and its row is ranked at it. Fails if a leaf submission is published with a full board priced as if it had no leaf."""
    doc, text, readout = BASES[base]()
    _v, plain_request, _a = published(ctx, publisher, monkeypatch, tmp_path / "plain", doc, text, readout)
    selection, value = rotations("fallback")
    ldoc, ltext = with_leaf(doc, text, selection, value)
    _v, request, _a = published(ctx, publisher, monkeypatch, tmp_path / "leaf", ldoc, ltext, readout)
    assert_the_leaf_moves_only_its_own_numbers(request, plain_request, selection)
    full = next(p for p in request["priced"] if p["board"] == "full")
    block = full["panel"]["fullRun"]["leaf"]
    assert block["rule"] == full_leaf_overlay.RULE and block["tKind"] == "expected" and block["sites"]
    assert full["row"]["T"] == block["rankedT"] and full["row"]["qubits"] == block["qubits"]
    dump(f"band-{base}-rotations-fallback-real-full", request)


#: cma declarations whose ceiling fits every delta's PhaseProduct pool (the smallest is 5e-7 at delta 1e-6):
#: (compiled object, Lean value).
CMA_CASES = {
    "single-shape": ({"schema": L.SCHEMA, "form": "cma", "max_error": "1e-7"}, ".cma ⟨1, 7, by decide, by decide, by decide⟩"),
    "per-shape-mixed": ({"schema": L.SCHEMA, "form": "cma", "max_error": "1e-7", "max_leaf_bits": 24, "rest": "mixed_fallback"},
                        ".cma ⟨1, 7, by decide, by decide, by decide⟩ (some 24) .mixedFallback"),
}


@pytest.mark.parametrize("case", sorted(CMA_CASES))
@pytest.mark.parametrize("base", ["coherent", "hybrid-measured"])
def test_a_cma_leaf_is_verified_and_published_on_both_boards(ctx, publisher, monkeypatch, tmp_path, base, case):  # noqa: F811
    """Fails if a cma leaf is not priced by the worst-case-angle rule on every PhaseProduct panel, publishes another T
    kind than its declaration's, or moves any other number."""
    from export_v2 import pp_cma
    doc, text, readout = BASES[base]()
    _v, plain_request, plain_archive = published(ctx, publisher, monkeypatch, tmp_path / "plain", doc, text, readout)
    monkeypatch.setattr(full_leaf_overlay, "project", fake_cma_full)
    selection, value = CMA_CASES[case]
    ldoc, ltext = with_leaf(doc, text, selection, value)
    v, request, archive = published(ctx, publisher, monkeypatch, tmp_path / "leaf", ldoc, ltext, readout)
    assert v["localPhaseLeafQualification"]["form"] == "cma"
    assert_the_leaf_moves_only_its_own_numbers(request, plain_request, selection)
    assert archive == {**plain_archive, "leaf": selection}
    leaf = L.leaf_of_selection(selection)
    for p in request["priced"]:
        if p["board"] != "pp":
            continue
        block = p["panel"]["leaf"]
        assert block["rule"].startswith(pp_cma.RULE) and pp_cma.T_KIND_RULE in block["rule"]
        assert block["tKind"] == ("expected" if leaf.max_leaf_bits and leaf.rest != "ross_selinger" else "deterministic")
        assert pp_cma.PP_W_RANGE[0] < block["params"]["W"] < pp_cma.PP_W_RANGE[1]
        assert all(s["W"] == block["params"]["W"] and s["G"] >= 0 and s["rows"] >= 1
                   for s in block["params"]["shapes"] if s["catalytic"])
        assert block["ledger"]["closes"] is True and block["ledger"]["claimed"] == "1/10000000"
    dump(f"band-{base}-cma-{case}", request)


def fake_cma_full(P, full, view_full, leaf, **hooks):
    """`fake_full` for a cma leaf: the full block states the declaration's T kind, as the PhaseProduct block does."""
    from export_v2 import pp_cma
    block = fake_full(P, full, view_full, leaf, **hooks)
    if leaf.form != "cma":
        return block
    block["params"] = {"maxError": leaf.max_error, **({"maxLeafBits": leaf.max_leaf_bits} if leaf.max_leaf_bits else {}),
                       **({"rest": leaf.rest} if leaf.rest != "ross_selinger" else {})}
    block["tKind"] = "expected" if pp_cma.expected_kind(leaf.max_leaf_bits, leaf.rest) else "deterministic"
    return block


@pytest.mark.parametrize("ceiling, value, cls", [
    ("6e-3", "⟨6, 3, by decide, by decide, by decide⟩ (some 24) .mixedFallback", "R:cma-budget"),
    ("25e-5", f"{CEILING} (some 1)", "R:cma-no-catalytic-shape"),
])
def test_a_leaf_the_boards_refuse_is_refused_at_verification(ctx, monkeypatch, tmp_path, ceiling, value, cls):  # noqa: F811
    """The verifier prices a declared leaf at 1e-2 on both boards (a dry run) and refuses it there by the pricer's own
    class: a ceiling that does not fit the pool (6e-3 against 1e-2's 5e-3), a cutoff that leaves no catalytic shape.
    Fails if such a leaf passes verification (it would be refused at publication instead)."""
    doc, text, readout = BASES["measured"]()
    bits = int(value.split("(some ")[1].split(")")[0])
    selection = {"schema": L.SCHEMA, "form": "cma", "max_error": ceiling, "max_leaf_bits": bits,
                 **({"rest": "mixed_fallback"} if value.endswith(".mixedFallback") else {})}
    ldoc, ltext = with_leaf(doc, text, selection, f".cma {value}")
    with pytest.raises(intake_v2.Refused) as caught:
        verified(ctx, monkeypatch, tmp_path, ldoc, ltext, readout)
    assert intake_v2.LEAF_PRICE_REFUSAL in caught.value.reason and cls in caught.value.reason


@pytest.mark.parametrize("base", ["coherent", "measured"])
def test_the_uniform_leaf_publishes_what_catalytic_b2_publishes(ctx, publisher, monkeypatch, tmp_path, base):  # noqa: F811
    """`submittedPhaseLeaf := .uniform` prints the legacy selector, so its request is the legacy spelling's, byte for
    byte on the coherent run; on the measured run the readout evidence binds the source, whose digest differs."""
    doc, text, readout = BASES[base]()
    legacy = with_line(doc, text, B2_LINE, {"submitted_primitive": B2}, (PRIMITIVE_IMPORT,))
    uniform = with_leaf(doc, text, None, ".uniform")
    uniform = ({**uniform[0], "submitted_primitive": dict(B2)}, uniform[1])
    _, old, old_archive = published(ctx, publisher, monkeypatch, tmp_path / "legacy", *legacy, readout)
    v, new, new_archive = published(ctx, publisher, monkeypatch, tmp_path / "uniform", *uniform, readout)
    assert "localPhaseLeafQualification" not in v and new_archive == old_archive
    if base == "coherent":
        assert canonical_json(new) == canonical_json(old)
    else:
        strip = lambda r: json.loads(json.dumps(r).replace(  # noqa: E731
            old["submission"]["verification"]["readout"]["sourceSha256"], "S").replace(
            new["submission"]["verification"]["readout"]["sourceSha256"], "S"))
        assert strip(new) == strip(old) and new != old


@pytest.mark.parametrize("case, stage, match", [
    ("twice", "format", "R:leaf-twice"),
    ("malformed", "format", "R:leaf-malformed"),
    ("unbound", "format", intake_v2.LEAF_BINDING_MISMATCH),
    ("rest", "format", "R:leaf-rest"),
    ("ptp", "format", "R:leaf-ptp"),
])
def test_the_refusals_by_name(ctx, monkeypatch, tmp_path, case, stage, match):  # noqa: F811
    """Fails if a leaf twice (with the legacy selector), a malformed compiled leaf, a leaf the file does not declare,
    `rest` without `maxLeafBits` or a leaf on PhaseTripleProduct passes the verifier."""
    doc, text, readout = BASES["coherent"]()
    selection, value = rotations("fallback")
    if case == "twice":
        doc, text = with_leaf(doc, text, selection, value)
        doc["submitted_primitive"] = dict(B2)
    elif case == "malformed":
        doc, text = with_leaf(doc, text, {**selection, "method": "rossSelinger"}, value)
    elif case == "unbound":
        doc, text = with_leaf(doc, text, selection, ".rotations .direct")
    elif case == "rest":
        doc, text = with_leaf(doc, text, None, f".cma {CEILING} .fallback")
    else:
        doc, text = with_leaf(doc, text, None, ".uniform")
        text = text.replace(b"PolicySubmission", b"PTPPolicySubmission")
    monkeypatch.setattr(intake_v2, "forshor_build", lambda *a, **kw: copy.deepcopy(doc))
    with pytest.raises(intake_v2.Refused) as caught:
        intake_v2.verify_submission(None, lean_policy=text.decode(), login=H.LOGIN, tree=tmp_path, workdir=tmp_path / "v",
                                    forshor_tree=tmp_path, qualify_readout=readout,
                                    run_mirror_fn=lambda *a, **kw: {"record": {}}, log=lambda s: None)
    assert caught.value.stage == stage and match in caught.value.reason


def test_a_receipt_whose_leaf_record_is_not_rederived_is_refused(ctx, publisher, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr(full_leaf_overlay, "project", fake_full)
    doc, text, readout = BASES["coherent"]()
    ldoc, ltext = with_leaf(doc, text, *rotations("fallback"))
    v = verified(ctx, monkeypatch, tmp_path, ldoc, ltext, readout)
    v["localPhaseLeafQualification"]["form"] = "cma"
    with pytest.raises(intake_v2.Refused, match=intake_v2.LEAF_PUBLICATION_REFUSAL):
        publisher.publish(v, tmp_path)
    v = verified(ctx, monkeypatch, tmp_path / "2", doc, text, readout)
    v["localPhaseLeafQualification"] = intake_v2.leaf_qualification(ldoc)
    with pytest.raises(intake_v2.Refused, match=intake_v2.LEAF_PUBLICATION_REFUSAL):
        publisher.publish(v, tmp_path)


# ---------------------------------------------------------------- a tree, through its own verification


@pytest.mark.parametrize("method", ["fallback", "direct", "cma"])
def test_a_tree_with_a_leaf_is_published_as_a_band_policy_is(monkeypatch, tmp_path, method):
    """Band policies and trees obey the same rules: the tree's verification binds the leaf with the same functions, and
    its publication prices it on every PhaseProduct panel with the tree's own provider."""
    from tree_route import starter
    from tree_route.tests.test_tree_publish import published as tree_published, record_for, tree_source
    monkeypatch.setattr(full_leaf_overlay, "project", fake_cma_full)
    raw = starter.EXAMPLES["mixed"]()
    selection, value = CMA_CASES["per-shape-mixed"] if method == "cma" else rotations(method)
    leaf_source = tree_source(raw, ("ForShor.ShorVerification.Framework.PhaseLeaf",),
                              (f"def submittedPhaseLeaf : Shor.PhaseLeaf := {value}",))
    v, model = record_for(tmp_path / "leaf", raw, {L.LEAF_KEY: selection}, source=leaf_source)
    assert v["status"] == "success", v.get("detail")
    assert v["localPhaseLeafQualification"]["leaf"] == selection
    request, archive = tree_published(v, model, monkeypatch)
    pv, pmodel = record_for(tmp_path / "plain", raw)
    plain_request, plain_archive = tree_published(pv, pmodel, monkeypatch)
    assert archive == {**plain_archive, "leaf": selection}
    assert_the_leaf_moves_only_tree_numbers(request, plain_request, selection, method)
    dump(f"tree-{method}", request)


@pytest.mark.parametrize("case", ["declared-not-printed", "printed-not-declared", "mismatched"])
def test_the_tree_route_binds_the_leaf_as_the_band_route_does(monkeypatch, tmp_path, case):
    """The tree's verification binds the printed leaf to the source both ways, with the band route's refusal: a source
    that declares a leaf whose print lacks the key is refused (it was verified as a plain tree), a printed key the
    source does not declare is refused, and a different printed leaf is refused. The tree whose print and source agree
    is `test_a_tree_with_a_leaf_is_published_as_a_band_policy_is`. Fails if any of the three is verified."""
    from tree_route import starter
    from tree_route.tests.test_tree_publish import record_for, tree_source
    monkeypatch.setattr(full_leaf_overlay, "project", fake_cma_full)
    raw = starter.EXAMPLES["mixed"]()
    selection, value = rotations("fallback")
    declared = tree_source(raw, ("ForShor.ShorVerification.Framework.PhaseLeaf",),
                           (f"def submittedPhaseLeaf : Shor.PhaseLeaf := {value}",))
    source, printed = {"declared-not-printed": (declared, {}),
                       "printed-not-declared": (None, {L.LEAF_KEY: selection}),
                       "mismatched": (declared, {L.LEAF_KEY: rotations("direct")[0]})}[case]
    v, _model = record_for(tmp_path, raw, printed, source=source)
    assert v["status"] == "refused" and intake_v2.LEAF_BINDING_MISMATCH in v["detail"], (v["status"], v.get("detail"))
    assert "localPhaseLeafQualification" not in v


def assert_the_leaf_moves_only_tree_numbers(request, plain_request, selection, method):
    before = {(p["board"], p["delta"]): p for p in plain_request["priced"]}
    for p in request["priced"]:
        old = before[(p["board"], p["delta"])]
        block = p["panel"]["leaf"] if p["board"] == "pp" else p["panel"]["fullRun"]["leaf"]
        assert p["row"]["T"] == block["rankedT"] and p["row"]["tKind"] == "expected"
        if p["board"] == "pp":
            # the kernel-checked Q label is kept exactly when the leaf keeps the panel's Q
            assert ("TreePolicyQubits.qubits" in p["panel"]["qubitsLabel"]) == ("qubits" not in block)
            assert ("qubits" in block) == (method != "direct")
            if method == "cma":
                assert [s["catalytic"] for s in block["params"]["shapes"]] == [True, True, False, False]
                assert block["params"]["restRotations"] == 2 * (344 + 687)
            ignore = ("leaf", "verification", "qubitsLabel", "qubitsRule")
            assert {k: v for k, v in p["panel"].items() if k not in ignore} == \
                {k: v for k, v in old["panel"].items() if k not in ignore}


def test_the_pp_leaf_price_is_the_engine_price_moved_by_the_methods_law(ctx):  # noqa: F811
    """The rotations rule restated independently: T = T_engine + R (rate(eps) - tPerRotation) at eps = pool / R, the
    KLMPP laws written out here from their published constants, the direct rate the pinned table's upper end at the
    next finer grid point."""
    import math
    from fractions import Fraction
    from export_v2 import engine, synthesis_table
    eng = engine.load()
    P = S.template_policy()
    for key, value in mapping.DELTA_VALUES.items():
        view = eng.policy_view.view(P, 2048, value, "t")
        R = view["gate_counts"]["rotation"]
        eps = Fraction(1, 2) * Fraction(str(value)) / R
        laws = {"fallback": 1.03 * math.log2(1 / (2 * float(eps))) + 5.75,
                "mixed_fallback": 0.53 * math.log2(1 / (2 * float(eps))) + 4.86}
        grid = max(Fraction(p["eps"]) for p in synthesis_table.load_table()["points"] if Fraction(p["eps"]) <= 2 * eps)
        row = next(p for p in synthesis_table.load_table()["points"] if Fraction(p["eps"]) == grid)
        laws["direct"] = row["methods"]["direct"]["upper"]
        for method, rate in laws.items():
            block = pp_leaf_overlay.project(P, view, rotations(method)[0], key)
            want = view["T"] + R * (rate - view["t_breakdown"]["ts_per_rotation"])
            assert math.isclose(block["rankedT"], want, rel_tol=1e-12), (key, method)
            assert Fraction(block["params"]["epsExact"]) == eps and Fraction(block["ledger"]["pool"]) == eps * R
            assert block["rankedT"] < view["T"]
