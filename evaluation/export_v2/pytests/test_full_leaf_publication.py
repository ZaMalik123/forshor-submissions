"""The full board's leaf rule and the lift through the real verification and publication (`intake_v2.verify_submission`
-> `publish_verification`), nothing about the full board stood in for: a CMA leaf on the measured reference run, and
catalyticB2 beside a global synthesis method (admitted together at the source gate, the intake and the pricing).

WHAT IS REAL and WHAT IS STOOD IN FOR: as `test_phase_leaf_publication` (whose helpers this file uses): ForShor's build
(it prints the document), the STO mirror, the catalyst synthesiser (recorded words) and the publisher's endpoint.
`LEAF_REQUEST_DUMP=<dir>` writes each request, for a round trip through the results contract's `parsePublishRequest`.
"""
from __future__ import annotations

import pytest

import test_phase_leaf_publication as LP
from test_hybrid_publication import ctx, publisher  # noqa: F401  (fixtures)

from export_v2 import full_leaf_overlay, mapping, phase_leaf as L

pytestmark = pytest.mark.slow
FULL_RUN_IMPORT = "import ForShor.ShorVerification.Framework.FullRunDesign\n"
GLOBAL_LINE = "def submittedFullRunDesign : Shor.FullRunDesign := { synthesis := some .fallback }"
GLOBAL_KEYS = {"submitted_full_run": {"schema": "forshor.full-run-selection/v1",
                                      "design": {"schema": "forshor.design-local/v1", "synthesis": {"global": "fallback"}}}}


def test_a_cma_leaf_is_published_with_the_full_boards_own_price(ctx, publisher, monkeypatch, tmp_path):  # noqa: F811
    """The measured reference run: the PhaseProduct panel's worst-case-angle price and the full panel's exact-turn price
    of one declaration, both at 1e-2 only. Fails if the full panel is not this rule's block or its row is not ranked at
    it."""
    doc, text, readout = LP.BASES["measured"]()
    _v, plain_request, _a = LP.published(ctx, publisher, monkeypatch, tmp_path / "plain", doc, text, readout)
    selection = {"schema": L.SCHEMA, "form": "cma", "max_error": "25e-5"}
    ldoc, ltext = LP.with_leaf(doc, text, selection, f".cma {LP.CEILING}")
    _v, request, archive = LP.published(ctx, publisher, monkeypatch, tmp_path / "leaf", ldoc, ltext, readout)
    LP.assert_the_leaf_moves_only_its_own_numbers(request, plain_request, selection)
    assert archive["leaf"] == selection
    full = next(p for p in request["priced"] if p["board"] == "full")
    block = full["panel"]["fullRun"]["leaf"]
    assert block["rule"].startswith(full_leaf_overlay.RULE) and block["form"] == "cma" and block["tKind"] == "deterministic"
    assert block["params"]["maxError"] == "25e-5" and full_leaf_overlay.ledger_holds(block)
    assert full["row"]["T"] == block["rankedT"] and full["row"]["qubits"] == block["qubits"]
    assert mapping.leaf_declaration_of(block) == {"form": "cma", "maxError": "25e-5"}
    LP.dump("band-measured-cma-real-full", request)


@pytest.mark.parametrize("base", ["measured", "hybrid-measured", "hybrid-coherent"])
def test_b2_beside_a_global_method_is_verified_and_published(ctx, publisher, monkeypatch, tmp_path, base):  # noqa: F811
    """catalyticB2 (the legacy spelling) beside `synthesis := some .fallback`: the source gate and the intake admit it,
    and the full panel carries the primitive block, an expected price whose terms are the rest of the run and the
    gradient's preparation, and the synthesis block naming the global method. Fails if any of the three places still
    refuses the pair, or the method reaches a B2 kick."""
    doc, text, readout = LP.BASES[base]()
    doc, text = LP.with_line(doc, text, LP.B2_LINE, {"submitted_primitive": dict(LP.B2)}, (LP.PRIMITIVE_IMPORT,))
    doc, text = LP.with_line(doc, text, GLOBAL_LINE, GLOBAL_KEYS, (FULL_RUN_IMPORT,))
    _v, request, _a = LP.published(ctx, publisher, monkeypatch, tmp_path, doc, text, readout)
    full = next(p for p in request["priced"] if p["board"] == "full" and p["delta"] == mapping.DESIGN_DELTA)
    f = full["panel"]["fullRun"]
    assert {"primitive", "expected", "synthesis"} <= set(f) and "leaf" not in f
    assert f["synthesis"]["design"]["global"] == "fallback"
    scopes = sorted(t["scope"] for t in f["expected"]["terms"])
    assert scopes == ["catalyst:preparation", "run:other-rotations"]
    rest = next(t for t in f["expected"]["terms"] if t["scope"] == "run:other-rotations")
    assert rest["sites"] == f["primitive"]["rsRotations"]
    assert full["row"]["T"] == f["expected"]["T"] and full["row"]["tKind"] == "expected"
    LP.dump(f"lift-{base}-b2-global-fallback", request)


@pytest.mark.parametrize("base", ["hybrid-measured", "hybrid-coherent"])
@pytest.mark.parametrize("form", ["rotations", "cma"])
def test_a_leaf_beside_the_hybrid_is_published_with_the_full_boards_own_price(ctx, publisher, monkeypatch, tmp_path,
                                                                              base, form):  # noqa: F811
    """A leaf beside the hybrid through the real verifier and publisher: the hybrid's full panel is this rule's block
    (its own Step 4 rows reached; the CMA groups labelled exact or worst-case-bound) and its row is ranked at it."""
    doc, text, readout = LP.BASES[base]()
    _v, plain_request, _a = LP.published(ctx, publisher, monkeypatch, tmp_path / "plain", doc, text, readout)
    selection, value = (LP.rotations("fallback") if form == "rotations"
                        else ({"schema": L.SCHEMA, "form": "cma", "max_error": "25e-5"}, f".cma {LP.CEILING}"))
    ldoc, ltext = LP.with_leaf(doc, text, selection, value)
    _v, request, _a = LP.published(ctx, publisher, monkeypatch, tmp_path / "leaf", ldoc, ltext, readout)
    LP.assert_the_leaf_moves_only_its_own_numbers(request, plain_request, selection)
    full = next(p for p in request["priced"] if p["board"] == "full")
    block = full["panel"]["fullRun"]["leaf"]
    assert block["rule"].startswith(full_leaf_overlay.RULE) and "hybrid_site4Low" in block["sites"]
    if form == "cma":
        assert {x["angle"] for x in block["sites"].values()} == {"exact", "worst-case-bound"}
    assert full["row"]["T"] == block["rankedT"] and full["row"]["qubits"] == block["qubits"]
    LP.dump(f"{base}-{form}-real-full", request)


def test_an_explicit_ross_selinger_step_is_bound_through_publication(ctx, publisher, monkeypatch, tmp_path):  # noqa: F811
    """An explicit Ross-Selinger step through the real verifier and publisher: `step2 := some .rossSelinger` beside a leaf
    keeps Step 2 at the run's
    rate (the printed `{"backend": "ross_selinger"}` is bound, not dropped as the default)."""
    doc, text, readout = LP.BASES["measured"]()
    keys = {"submitted_full_run": {"schema": "forshor.full-run-selection/v1",
                                   "design": {"schema": "forshor.design-local/v1",
                                              "phase_product": {"step2": {"backend": "ross_selinger"}}}}}
    doc, text = LP.with_line(doc, text, "def submittedFullRunDesign : Shor.FullRunDesign := { step2 := some .rossSelinger }",
                             keys, (FULL_RUN_IMPORT,))
    selection, value = LP.rotations("fallback")
    ldoc, ltext = LP.with_leaf(doc, text, selection, value)
    _v, request, _a = LP.published(ctx, publisher, monkeypatch, tmp_path, ldoc, ltext, readout)
    block = next(p for p in request["priced"] if p["board"] == "full")["panel"]["fullRun"]["leaf"]
    assert "step2" not in block["sites"] and "step1" in block["sites"]
    assert {x["scope"]: x["method"] for x in block["params"]["scopes"]}["step:step2"] == "ross_selinger"
    LP.dump("measured-rotations-explicit-rs-step2", request)


def test_a_tree_rotations_leaf_is_published_with_the_full_boards_own_price(monkeypatch, tmp_path):
    """A tree (its own recursion, `mixed`) through its own verification and publication, the full board's rule unpatched."""
    from tree_route import starter
    from tree_route.tests.test_tree_publish import published as tree_published, record_for, tree_source
    raw = starter.EXAMPLES["mixed"]()
    selection, value = LP.rotations("fallback")
    source = tree_source(raw, ("ForShor.ShorVerification.Framework.PhaseLeaf",),
                         (f"def submittedPhaseLeaf : Shor.PhaseLeaf := {value}",))
    v, model = record_for(tmp_path, raw, {L.LEAF_KEY: selection}, source=source)
    assert v["status"] == "success", v.get("detail")
    request, _archive = tree_published(v, model, monkeypatch)
    full = next(p for p in request["priced"] if p["board"] == "full")
    block = full["panel"]["fullRun"]["leaf"]
    assert block["rule"] == full_leaf_overlay.RULE and full["row"]["T"] == block["rankedT"]
    assert {p["delta"] for p in request["priced"]} == {mapping.DESIGN_DELTA}
    LP.dump("tree-rotations-fallback-real-full", request)
