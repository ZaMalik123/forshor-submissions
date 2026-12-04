"""A declared PhaseProduct leaf on the full order-finding board (`export_v2/full_leaf_overlay.py`), and the lift of the
global synthesis method beside catalyticB2.

WHAT IS REAL: the engine, the shipped template policy, ForShor's REAL leaf prints (`data/leaf_prints`, printed by the
ForShor build that adds the declaration: `print_doc`) wherever a print covers the case -- the measured rotations and cma leaves, cma beside the global
method, cma with max_leaf_bits and rest, the explicit Ross-Selinger step overrides, and the measured hybrid's rotations
and cma leaves -- and elsewhere the recorded compiled exports (`readout_submitted_931bbf1` measured,
`design_free_coherent_submitted` coherent, `fallback_seam_reference` measured with a design and two family methods, the
hybrid exports A-J) with `submitted_phase_leaf` GRAFTED (ForShor prints exactly these keys for the declaration): the
coherent readout (the printing build still refused a leaf there; the verifier admits it), designs, family and step-method
overrides, catalytic step overrides,
other cma ceilings and cutoffs, and the cut, flag-carry and catalytic-family hybrids. The documents are read the way
the binder reads them (`fallback_overlay.strip_document`, `full_run_design.design_of` /
`readout_qft_overlay.design_of_measured`), the run's own blocks are priced by `pricing.full_hooks`, and the leaf by
`full_leaf_overlay.price` on top.

Every test names the production change that would fail it.
"""
from __future__ import annotations

import copy
import gzip
import json
import math
import re
from fractions import Fraction
from hashlib import sha256
from pathlib import Path

import pytest

import _hybrid_support as S
from export_v2 import phase_leaf as L
from export_v2 import (comparator_overlay as co, engine, fallback_overlay as fo, full_board_primitive as fbp,
                       full_leaf_overlay as fl, full_run_design, mapping, phase_overlay as po, pricing, qft_overlay,
                       readout_overlay, readout_qft_overlay, synthesis_table)

pytestmark = pytest.mark.slow
DATA = Path(__file__).parent / "data"
EXPORT = Path(__file__).resolve().parents[1]
B2 = {"schema": "forshor.primitive-selection/v1", "scope": "pp", "backend": "catalytic-b2"}
FB = lambda eps: 1.03 * math.log2(1 / (2 * eps)) + 5.75      # noqa: E731  KLMPP Table 1, fair.fb_site_t
MF = lambda eps: 0.53 * math.log2(1 / (2 * eps)) + 4.86      # noqa: E731  KLMPP Table 1, fair.mf_site_t
RS = lambda eps: max(1.0, 3.075 * math.log2(1 / eps) + 0.86)  # noqa: E731  the board's Ross-Selinger formula
CAT = {"backend": "catalytic", "target": "approximate", "max_error": "25e-5"}
QFT3 = {f: CAT for f in ("data", "work", "scratch")}
LEAVES = {"fallback": {"form": "rotations", "method": "fallback"},
          "mixed_fallback": {"form": "rotations", "method": "mixed_fallback"},
          "direct": {"form": "rotations", "method": "direct"}}
CMA = {"form": "cma", "max_error": "25e-5"}
POOL = Fraction(1, 200)
#: Every block a test prices, checked once more against the ledger and the site's shape at the end of the module.
PRICED = []


# --------------------------------------------------------------------------- documents and the run's blocks
def _gz(name):
    return json.loads(gzip.decompress((DATA / f"{name}.json.gz").read_bytes()))


def coherent_doc():
    return _gz("design_free_coherent_submitted")


def measured_doc():
    return _gz("readout_submitted_931bbf1")["document"]


def seam_doc():
    return _gz("fallback_seam_reference")


#: The real prints (`test_real_leaf_prints`).
PRINTS = DATA / "leaf_prints"


def print_doc(name, kind="policy"):
    """A real ForShor print (its sha256 checked against the manifest)."""
    raw = gzip.decompress((PRINTS / kind / f"{name}.json.gz").read_bytes())
    manifest = json.loads((PRINTS / "MANIFEST.json").read_text())
    assert sha256(raw).hexdigest() == manifest["prints"][f"{kind}/{name}"]["json"]
    return json.loads(raw)


def graft(doc, leaf, *, steps=None, qft=None, synthesis=None):
    """The export with `submitted_phase_leaf` and, when asked, per-step overrides / QFT families / a global method under
    `submitted_full_run` (the keys ForShor prints for them)."""
    doc = copy.deepcopy(doc)
    doc["submitted_phase_leaf"] = {"schema": fl.LEAF_SCHEMA, **leaf}
    if steps or qft or synthesis:
        sel = doc.setdefault("submitted_full_run", {"schema": full_run_design.SELECTION_SCHEMA,
                                                    "design": {"schema": full_run_design.DESIGN_SCHEMA}})
        body = sel["design"]
        if qft:
            body.setdefault("qft", {}).update(copy.deepcopy(qft))
        if steps:
            body.setdefault("phase_product", {}).update(copy.deepcopy(steps))
        if synthesis:
            body["synthesis"] = {"global": synthesis}
    return doc


def bind(doc, *, hybrid=False):
    """(leaf, measured, design, fallback) of a document, read as the binder reads it."""
    measured = doc["schema"] == readout_overlay.MEASURED_SCHEMA
    stripped, fallback = fo.strip_document({k: v for k, v in doc.items() if k != fl.LEAF_KEY}, hybrid=hybrid)
    sel = stripped.get("submitted_full_run")
    design = None
    if sel is not None and not hybrid:
        design = (readout_qft_overlay.design_of_measured if measured else full_run_design.design_of)(sel)
    return doc[fl.LEAF_KEY], measured, design, fallback


def view_of(P, full, *, measured, design=None, hybrid=None):
    v = {k: full.get(k) for k in pricing.FULL_KEYS}
    pricing.full_hooks(P, full, v, "1e-2", measured=measured, design=design, hybrid=hybrid)
    return v


def priced(P, full, doc, *, hybrid=None):
    leaf, measured, design, fallback = bind(doc, hybrid=hybrid is not None)
    v = view_of(P, full, measured=measured, design=design, hybrid=hybrid)
    r = fl.price(P, full, v, leaf, design=design, measured=measured, hybrid=hybrid, fallback=fallback)
    PRICED.append(r["leaf"])
    return r, v


@pytest.fixture(scope="module")
def tpl():
    return S.template_policy(), S.coherent_of("template")


@pytest.fixture(scope="module")
def cma_measured(tpl):
    P, full = tpl
    return priced(P, full, print_doc("S-X-cma25"))


#: The flag-carry Step 3 exports (`test_hybrid_step3`), beside `_hybrid_support`'s A-H.
FLAG_EXPORTS = {"I": "hybrid_e2e_I_measured_flag_carry", "J": "hybrid_e2e_J_coherent_flag_carry"}


def hybrid_doc(key):
    return _gz(FLAG_EXPORTS[key]) if key in FLAG_EXPORTS else S.raw(key)


def hybrid_bound(P, key):
    return co.bind_compiled_hybrid(P, hybrid_doc(key), verifier_pin=readout_overlay.VERIFIER_PIN, lean_source=b"s")


def by_scope(block):
    return {t["scope"]: t for t in block["params"]["terms"]}


# --------------------------------------------------------------------------- rotations m: the hand check
@pytest.mark.parametrize("method", ["fallback", "mixed_fallback", "direct"])
def test_rotations_on_the_coherent_run_by_hand(tpl, method):
    """Coherent reference, no design: every rotation is a leaf site (Steps 1/2/4/5 and the four native QFTs), each re-priced
    by the method's law at the run's own eps. T recomputed from the census by hand. Fails if a site class is left out,
    the pool is re-divided, or the law / table point / ancilla is wrong."""
    P, full = tpl
    r, _v = priced(P, full, graft(coherent_doc(), LEAVES[method]))
    b = r["leaf"]
    R = int(full["rotations"])
    eps = Fraction(1, 200) / R
    assert float(eps) == pytest.approx(full["eps"], rel=1e-12)
    rate = {"fallback": FB, "mixed_fallback": MF}[method](float(eps)) if method != "direct" else \
        synthesis_table.direct(eps)["rate"]
    assert sum(s["sites"] for s in b["sites"].values()) == R
    assert set(b["sites"]) == {"step1", "step2", "step4", "step5", "qft_data", "qft_work", "qft_scratch", "qft_exponent"}
    parts = {p["part"]: int(p["rotations"]) for p in full["parts"]}
    assert b["sites"]["step4"]["sites"] == next(v for k, v in parts.items() if k.startswith("Step 4 cmpLtNW: phase"))
    hand = full["T"] + R * (rate - full["T_per_rotation"])
    assert b["rankedT"] == pytest.approx(hand, rel=1e-12)
    assert b["tKind"] == "expected" and b["form"] == "rotations" and b["method"] == method
    assert b["qubits"] == int(full["qubits"]) + (0 if method == "direct" else 1)
    assert Fraction(b["ledger"]["total"]) == Fraction(b["ledger"]["pool"]) == POOL


@pytest.mark.parametrize("method", ["fallback", "mixed_fallback", "direct"])
def test_rotations_on_the_measured_run_is_every_leaf_scope_named(tpl, method):
    """Measured reference: the leaf is the method named on every family and step, the feed-forward phases untouched.
    Fails if the leaf prices differently from `fallback_overlay` over the same sites, or reaches the feed-forward."""
    P, full = tpl
    r, v = priced(P, full, print_doc({"fallback": "S-X-rot-fallback", "mixed_fallback": "S-X-rot-mixed",
                                      "direct": "S-X-rot-direct"}[method]))
    named = {s: method for s in ("data", "work", "scratch", "step1", "step2", "step4", "step5")}
    expected, _syn = fo.priced_of(P, full, v, named)
    assert r["leaf"]["rankedT"] == pytest.approx(expected["T"], rel=1e-12)
    assert r["leaf"]["qubits"] == expected["qubits"]
    assert r["leaf"]["params"]["scopes"] == [{"scope": "nonleaf", "method": "ross_selinger",
                                              "sites": full["widths"]["xW"] - 1,
                                              "tPerRotation": v["readout"]["tPerRotation"]}]
    assert r["leaf"]["params"]["eps"] == v["readout"]["eps"]


def test_rotations_with_a_design_and_named_families(tpl):
    """`fallback_seam_reference`: data banded (Ross-Selinger approximate) with a data fallback method, scratch fallback.
    The families keep their own methods (band rotations included), the leaf takes work and the steps. Fails if a named
    family is re-priced by the leaf, or a banded family's Draper rotations are treated as leaf sites."""
    P, full = tpl
    doc = graft(seam_doc(), LEAVES["mixed_fallback"])
    r, v = priced(P, full, doc)
    b = r["leaf"]
    assert set(b["sites"]) == {"step1", "step2", "step4", "step5", "qft_work"}
    named = {"data": "fallback", "scratch": "fallback", "work": "mixed_fallback",
             **{s: "mixed_fallback" for s in fl.STEPS}}
    expected, _ = fo.priced_of(P, full, v, named)
    assert b["rankedT"] == pytest.approx(expected["T"], rel=1e-12) and b["qubits"] == expected["qubits"]
    scopes = {s["scope"]: s for s in b["params"]["scopes"]}
    band = v["readoutQft"]["families"]["data"]
    assert scopes["qft:data"]["sites"] == band["bandedRotations"] * band["count"]
    assert Fraction(b["ledger"]["total"]) == POOL and set(b["ledger"]["claims"]) == {"allowances"}


def test_rotations_on_the_coherent_run_with_a_design(tpl):
    """Coherent + a catalytic data family (`qft_overlay.project`): the family has no rotation and is not a site; the
    rest are re-priced at the design's eps; the catalyst's register is in the base qubits. Fails if a designed family is
    kicked, or the pool claims are dropped from the ledger."""
    P, full = tpl
    design = {"data": CAT}
    v = view_of(P, full, measured=False, design=design)
    r = fl.price(P, full, v, LEAVES["fallback"], design=design, measured=False)
    PRICED.append(r["leaf"])
    b, q = r["leaf"], v["qft"]
    assert "qft_data" not in b["sites"]
    assert sum(s["sites"] for s in b["sites"].values()) == q["rotations"]
    eps = Fraction(q["budget"]["synthesisBudget"]) / q["rotations"]
    assert b["rankedT"] == pytest.approx(q["T"] + q["rotations"] * (FB(float(eps)) - q["tPerRotation"]), rel=1e-12)
    assert b["qubits"] == q["qubits"] + 1
    assert set(b["ledger"]["claims"]) == {"allowances", "gradientPrepare"}
    assert Fraction(b["ledger"]["total"]) == POOL


def test_rotations_with_step_overrides(tpl):
    """A step's own field overrides the leaf there: Step 2 fallback, Step 4 an explicit Ross-Selinger. Fails if the leaf
    reaches an overridden step."""
    P, full = tpl
    v = view_of(P, full, measured=True)
    over = {"step2": "fallback", "step4": "ross_selinger"}
    r = fl.price(P, full, v, LEAVES["mixed_fallback"], measured=True, fallback=over)
    PRICED.append(r["leaf"])
    b = r["leaf"]
    assert set(b["sites"]) == {"step1", "step5", "qft_data", "qft_work", "qft_scratch"}
    named = {"data": "mixed_fallback", "work": "mixed_fallback", "scratch": "mixed_fallback", "step1": "mixed_fallback",
             "step5": "mixed_fallback", "step2": "fallback"}
    expected, _ = fo.priced_of(P, full, v, named)
    assert b["rankedT"] == pytest.approx(expected["T"], rel=1e-12)
    assert {s["scope"]: s["method"] for s in b["params"]["scopes"]}["step:step4"] == "ross_selinger"
    # through the document: a step method printed under submitted_full_run
    r2, _ = priced(P, full, graft(measured_doc(), LEAVES["mixed_fallback"], steps={"step2": {"backend": "fallback"}}))
    assert set(r2["leaf"]["sites"]) == {"step1", "step4", "step5", "qft_data", "qft_work", "qft_scratch"}


def test_rotations_beside_a_global_method(tpl):
    """The global method beside a leaf takes only the non-leaf rotations (here the feed-forward phases). Fails if it
    reaches a leaf site, or the feed-forward phases are left out."""
    P, full = tpl
    r, v = priced(P, full, graft(measured_doc(), LEAVES["fallback"], synthesis="direct"))
    b = r["leaf"]
    named = {s: "fallback" for s in ("data", "work", "scratch", *fl.STEPS)}
    expected, _ = fo.priced_of(P, full, v, {**named, "global": "direct"})
    assert b["rankedT"] == pytest.approx(expected["T"], rel=1e-12)
    terms = by_scope(b)
    assert terms["run:other-rotations"]["sites"] == full["widths"]["xW"] - 1
    assert terms["run:other-rotations"]["method"] == "rotation-direct"
    assert terms[fl.LEAF_SCOPE]["sites"] == sum(s["sites"] for s in b["sites"].values())


HYBRID_KEYS = ["A", "B", "C", "H", "I", "J"]


@pytest.mark.parametrize("key", HYBRID_KEYS)
def test_a_rotations_leaf_beside_the_hybrid_covers_its_step4_rows(tpl, key):
    """Beside the HRS-PP-hybrid (coherent A and J, measured B, C, H and I: cuts, a catalytic data family, the
    flag-carry Step 3) the leaf reaches every product and QFT row, the hybrid's own Step 4 rows included. T by hand: the
    hybrid's price plus every leaf site at the method's law. The `step4` FIELD stays refused. Fails if a row is skipped
    or the method reaches a phase gradient or a feed-forward phase."""
    P, full = tpl
    bound = hybrid_bound(P, key)
    doc = print_doc("S-H-rot-fallback") if key == "B" else graft(hybrid_doc(key), LEAVES["fallback"])
    r, v = priced(P, full, doc, hybrid=bound)
    b, h = r["leaf"], v["hybrid"]
    assert "hybrid_site4Low" in b["sites"] and ("hybrid_iqft" in b["sites"]) == (bound.readout == "coherent")
    leaf_sites = sum(x["sites"] for x in b["sites"].values())
    eps = Fraction(h["budget"]["synthesisBudget"]) / h["rotations"]
    assert b["rankedT"] == pytest.approx(h["T"] + leaf_sites * (FB(float(eps)) - h["tPerRotation"]), rel=1e-12)
    R = bound.rounds
    rest = R * h["core"]["gradientRotations"] + (R - 1 if bound.readout == "measured" else 0)
    assert h["rotations"] - leaf_sites >= rest
    assert b["qubits"] == h["qubits"] + 1
    vh = view_of(P, full, measured=bound.readout == "measured", hybrid=bound)
    with pytest.raises(fl.LeafRefused, match="^R:cmp-step4-method"):
        fl.project(P, full, vh, LEAVES["fallback"], measured=bound.readout == "measured", hybrid=bound,
                   fallback={"step4": "direct"})


def test_a_rotations_leaf_beside_the_hybrid_and_a_global_method(tpl):
    """The global method beside the leaf on the hybrid takes the phase gradients and the feed-forward phases only."""
    P, full = tpl
    bound = hybrid_bound(P, "B")
    v = view_of(P, full, measured=True, hybrid=bound)
    b = fl.project(P, full, v, LEAVES["mixed_fallback"], measured=True, hybrid=bound, fallback={"global": "direct"})
    PRICED.append(b)
    R = bound.rounds
    t = by_scope(b)["run:other-rotations"]
    assert t["sites"] == R * v["hybrid"]["core"]["gradientRotations"] + R - 1 and t["method"] == "rotation-direct"


def test_the_tree_twiddle_census_is_the_trees_own():
    """A tree's QFT twiddles go through the tree's own recursion; their leaf sites are its QFT parts' rotations, and a
    rotations leaf prices on the tree as on a band policy. Fails if the twiddle census reads the band chain on a tree."""
    from export_v2 import pp_provider
    starter = pytest.importorskip("tree_route.starter")
    tp = pp_provider.TreeProvider(starter.EXAMPLES["mixed"]())
    tc = tp.coherent(0.01)
    for p in (p for p in tc["parts"] if p["site"] == "qft"):
        leaves = fl.twiddle_leaves(tp, tc, p["xw"])
        assert sum((lx + lz) * m for (_t, lx, lz), m in leaves.items()) * p["count"] == p["rotations"]
    v = view_of(tp, tc, measured=True)
    b = fl.project(tp, tc, v, LEAVES["fallback"], measured=True)
    PRICED.append(b)
    assert sum(s["sites"] for s in b["sites"].values()) == v["readout"]["rotations"] - (tc["widths"]["xW"] - 1)


@pytest.mark.parametrize("key", ["A", "B"])
def test_a_tree_beside_the_hybrid_prices_as_its_band_policy(tpl, key):
    """The tree `bands` (the recorded exports' policy as a tree) beside the hybrid, with the tree's own
    `lowerer` record, prices both leaf forms exactly as the band policy does. Fails if the tree route reads another
    census or another recursion."""
    from export_v2 import pp_provider, request
    starter = pytest.importorskip("tree_route.starter")
    from tree_route.tests.test_tree_publish import document
    from tree_route.tests.test_tree_publication import with_lowerer
    P, full = tpl
    raw = starter.EXAMPLES["bands"]()
    tp = pp_provider.TreeProvider(raw)
    tc = tp.coherent(0.01)
    tbound = request.bind_provider_hybrid(tp, dict(document(raw), **with_lowerer(S.raw(key))), lean_source=b"s")
    bound = hybrid_bound(P, key)
    measured = bound.readout == "measured"
    tv, v = view_of(tp, tc, measured=measured, hybrid=tbound), view_of(P, full, measured=measured, hybrid=bound)
    for leaf in (LEAVES["fallback"], CMA):
        tb = fl.project(tp, tc, tv, leaf, measured=measured, hybrid=tbound)
        b = fl.project(P, full, v, leaf, measured=measured, hybrid=bound)
        PRICED.append(tb)
        assert (tb["rankedT"], tb["qubits"], tb["sites"]) == (b["rankedT"], b["qubits"], b["sites"])


def test_the_band_twiddle_census_is_the_policys_product_census(tpl):
    """Each twiddle's factored census is `leaf_census.factored` of that one product, and its turn is frac(weight / 2^v).
    Fails if the stub route reads another product or another angle."""
    from export_v2 import leaf_census as lc
    P, full = tpl
    lp = lc.l2q_policy(P)
    w = full["widths"]["yW"] + 1
    want = {}
    for v, m in fl.qft_splits(w).items():
        for weight, lx, lz in lc.leaf_weights(lc.factored(lp, ((v // 2 + 1, v - v // 2 + 1, 1),))):
            key = ((Fraction(weight) / (1 << v)) % 1, lx, lz)
            want[key] = want.get(key, 0) + m
    assert dict(fl.twiddle_leaves(P, full, w)) == want


# --------------------------------------------------------------------------- cma c k r
def test_cma_on_the_measured_run_by_hand(tpl, cma_measured):
    """Every step and every native QFT family is one CMA group; the leaf's ceiling c is ONE claim split over them by
    their catalytic leaf occurrences; one division of the pool; one register. T and Q recomputed by hand from the
    groups' census patch and the engine's laws; one twiddle group's Ands recomputed leaf by leaf from `cma_leaf.plan_rows`.
    Fails on any change to the split, the pool rule, the register rule, the site set or the twiddle turns."""
    from export_v2 import cma_leaf
    P, full = tpl
    r, v = cma_measured
    b = r["leaf"]
    assert b["form"] == "cma" and b["tKind"] == "deterministic" and "method" not in b
    assert b["params"]["maxError"] == "25e-5" and "maxLeafBits" not in b["params"] and "rest" not in b["params"]
    groups = {g["site"]: g for g in b["params"]["groups"]}
    assert set(groups) == {"step1", "step2", "step4", "step5", "qft:data", "qft:work", "qft:scratch"}
    c = Fraction(25, 100000)
    occ = {k: g["leaves"] for k, g in groups.items()}                # no cutoff: every leaf occurrence is catalytic
    share = {k: c * n / sum(occ.values()) for k, n in occ.items()}
    assert all(Fraction(groups[k]["allowance"]) == share[k] for k in groups)
    assert {k: Fraction(v) for k, v in b["ledger"]["claims"].items() if k.startswith("leaf_")} == \
        {"leaf_" + k.replace(":", "_"): v for k, v in share.items()}
    assert Fraction(b["ledger"]["leafCeiling"]) == c == sum(share.values())
    for s in fl.STEPS:                                           # the steps are phase_overlay's own plans at their share
        p = po.step_plan(P, full, s, "25e-5", share[s])
        assert (groups[s]["W"], groups[s]["G"], groups[s]["ands"]) == (p["W"], p["G"], p["ands"])
    rm = readout_overlay.project(P, full)
    base = int(rm["TBase"]) + sum(g["shellDeltaT"] + g["rowsT"] for g in groups.values())
    R = int(rm["rotations"]) - sum(g["sitesRemoved"] for g in groups.values())
    assert R == full["widths"]["xW"] - 1                         # only the feed-forward phases stay rotations
    prep = min(POOL / 10, (POOL - c) / 2)
    eps = qft_overlay._lower_float((POOL - c - prep) / R)
    bits = max(g["W"] for g in groups.values())
    engine.load()
    from l2q_full.catalysis import spec
    prep_t = spec.catalyst_prep_T(bits, float(prep))
    assert b["params"]["register"]["b"] == bits and b["params"]["eps"] == eps
    assert b["rankedT"] == base + R * RS(eps) + prep_t
    led = b["ledger"]
    assert Fraction(led["claimed"]) == c and Fraction(led["gradientPrepare"]) == prep
    assert Fraction(led["total"]) == c + prep + R * Fraction(eps) <= POOL
    assert Fraction(led["bounds"]) <= Fraction(led["total"])
    # one twiddle group's rows, leaf by leaf
    g = groups["qft:data"]
    w = full["widths"]["yW"] + 1
    leaves = fl.twiddle_leaves(P, full, w)
    ands = sum(m * sum(max(g["W"] - max(j - g["G"], 0) - 2, 0) for j, _d in cma_leaf.plan_rows(t, lx + lz, g["W"], g["G"]))
               for (t, lx, lz), m in leaves.items()) * g["calls"]
    assert ands == g["ands"] and g["rowsT"] == 4 * ands
    # qubits: the timeline with each group's leaf
    sites = qft_overlay._site_extras(engine.load().fullalg, P, full, True)
    new = dict(sites)
    for s in fl.STEPS:
        new[po.STEP_PHASE[s]] = sites[po.STEP_PHASE[s]] + groups[s]["leafQubits"]
    for f in ("data", "work", "scratch"):
        new[f] = sites[f] + groups[f"qft:{f}"]["leafQubits"]
    assert b["qubits"] == int(rm["qubits"]) + bits + max(0, max(new.values()) - int(rm["peakExtra"]))
    scratch = next(p for p in full["parts"] if p["site"] == "qft" and p["xw"] == full["widths"]["scratchW"])
    assert b["sites"]["qft_scratch"]["catalyticSites"] == int(scratch["rotations"])


def test_cma_with_every_family_designed_is_the_readout_qft_overlays_steps(tpl):
    """With every QFT family designed there is no twiddle group, and the leaf is the four catalytic steps at their shares
    of c: the same T and Q as `readout_qft_overlay.project` with those steps at those max_errors. Fails if this division
    differs from the existing one."""
    P, full = tpl
    r, _v = priced(P, full, graft(measured_doc(), CMA, qft=QFT3))
    b = r["leaf"]
    shares = {g["site"]: Fraction(g["allowance"]) for g in b["params"]["groups"]}
    assert sum(shares.values()) == Fraction(25, 100000)
    # `readout_qft_overlay.project`'s composition (`_joint`), at the shares' exact allowances
    rm = readout_overlay.project(P, full)
    plans = po.phase_plan(P, full, {st: ("25e-5", a) for st, a in shares.items()})
    j = qft_overlay.price_design(P, full, readout_qft_overlay.check_design_under_readout(QFT3), base=int(rm["TBase"]),
                                 rotations=int(rm["rotations"]), peak_extra=rm["peakExtra"], skip_width=rm["rounds"],
                                 phase_plan=plans)
    assert b["rankedT"] == j["T"] and b["qubits"] == int(rm["qubits"]) + j["catalystQubits"] + j["workspaceQubits"]
    assert {g["site"] for g in b["params"]["groups"]} == set(fl.STEPS)


def test_cma_step_overrides(tpl, cma_measured):
    """A catalytic step override keeps its own allowance (and is not a leaf site class); a step method keeps the step's
    rotations, priced by the method at this division's eps, so the price is expected. Fails if the leaf reaches an
    overridden step, or a method is priced at another eps."""
    P, full = tpl
    r, _ = priced(P, full, graft(measured_doc(), CMA, steps={"step2": {"backend": "catalytic", "max_error": "5e-4"}}))
    b = r["leaf"]
    g2 = next(g for g in b["params"]["groups"] if g["site"] == "step2")
    assert g2["kind"] == "stepOverride" and Fraction(g2["allowance"]) == Fraction(5, 10000)
    assert "step2" not in b["sites"]
    claims = b["ledger"]["claims"]
    assert Fraction(claims["stepOverrides"]) == Fraction(5, 10000) and "leaf_step2" not in claims
    assert sum(Fraction(v) for k, v in claims.items() if k.startswith("leaf_")) == Fraction(25, 100000)
    r, _ = priced(P, full, graft(measured_doc(), CMA, steps={"step4": {"backend": "fallback"}}))
    b = r["leaf"]
    assert b["tKind"] == "expected" and "step4" not in b["sites"]
    t = by_scope(b)["step:step4"]
    step4 = fo._step_parts(full)["step4"]
    assert t["sites"] == step4
    assert t["T"] == pytest.approx(step4 * (FB(b["params"]["eps"]) - b["params"]["tPerRotation"]), rel=1e-12)
    assert b["rankedT"] == pytest.approx(b["params"]["T"] + t["T"], rel=1e-12)
    assert b["qubits"] == b["params"]["baseQubits"] + b["params"]["register"]["b"] + b["params"]["workspaceQubits"] + 1


def test_cma_beside_a_global_method(tpl, cma_measured):
    """The global method beside a CMA leaf takes the feed-forward phases and the register's b - 3 preparation rotations.
    Fails if it reaches a leaf, or the preparation stays Ross-Selinger."""
    P, full = tpl
    r, _ = priced(P, full, print_doc("S-X-cma25+syn"))
    b, plain = r["leaf"], cma_measured[0]["leaf"]
    assert b["params"]["T"] == plain["rankedT"] and b["tKind"] == "expected"
    terms = by_scope(b)
    assert terms["run:other-rotations"]["sites"] == full["widths"]["xW"] - 1
    assert terms["catalyst:preparation"]["sites"] == b["params"]["register"]["b"] - 3
    assert b["rankedT"] == pytest.approx(plain["rankedT"] + sum(t["T"] for t in b["params"]["terms"]), rel=1e-12)


def test_cma_on_the_coherent_run(tpl):
    """Coherent, no design: every rotation of the run is a leaf (the four steps and the four native QFTs, the exponent
    IQFT included), so no rotation is synthesised and T = TBase' + the register's preparation. With the exponent family
    designed (catalytic exact) the exponent QFT is not a site and its register is the shared one. Fails if a rotation is
    left unpriced, the exponent IQFT is not a site, or the unspent synthesis budget is counted as spent."""
    P, full = tpl
    r, _ = priced(P, full, graft(coherent_doc(), CMA))
    b = r["leaf"]
    groups = {g["site"]: g for g in b["params"]["groups"]}
    assert set(groups) == {"step1", "step2", "step4", "step5", "qft:data", "qft:work", "qft:scratch", "qft:exponent"}
    assert sum(g["sitesRemoved"] for g in groups.values()) == full["rotations"]
    assert b["params"]["rotations"] == 0 and b["params"]["eps"] is None
    assert b["rankedT"] == int(full["T_base"]) + sum(g["shellDeltaT"] + g["rowsT"] for g in groups.values()) \
        + b["params"]["register"]["prepT"]
    assert Fraction(b["ledger"]["synthesis"]) == 0 and Fraction(b["ledger"]["total"]) < POOL
    assert b["qubits"] == int(full["qubits_peak"]) + b["params"]["register"]["b"] + b["params"]["workspaceQubits"]
    design = {"exponent": {"backend": "catalytic", "target": "exact"}}
    v = view_of(P, full, measured=False, design=design)
    r = fl.price(P, full, v, CMA, design=design, measured=False)
    PRICED.append(r["leaf"])
    b = r["leaf"]
    assert set(b["sites"]) == {"step1", "step2", "step4", "step5", "qft_data", "qft_work", "qft_scratch"}
    assert b["params"]["register"]["b"] == full["widths"]["xW"]       # the exact catalytic exponent family's register
    assert b["qubits"] == int(full["qubits_peak"]) + full["widths"]["xW"] + b["params"]["workspaceQubits"]


def test_a_non_step_group_uses_the_wide_grid():
    """The engine's reference policy's exponent QFT (one call) is cheapest at W = 32 on the step grid's lower edge,
    which that grid refuses; on the non-step grid its minimum is interior and priced. Fails if a non-step group is
    priced on the step grid, or an upper edge is not refused."""
    eng = engine.load()
    P = eng.library.sto_reference_policies()[eng.tables.PAIR].with_widths("exact")
    full = eng.fullalg.price_full(P, 2048, 1e-2, detail=True)
    leaves = fl.twiddle_leaves(P, full, full["widths"]["xW"])
    c = Fraction(25, 100000)
    with pytest.raises(fl.LeafRefused, match=r"^R:leaf-cma: qft:exponent: .*\(32, 60\).*grid edge"):
        fl.group_plan("qft:exponent", leaves=leaves, calls=1, max_error="25e-5", allowance=c, cutoff=None, step_grid=True)
    g = fl.group_plan("qft:exponent", leaves=leaves, calls=1, max_error="25e-5", allowance=c, cutoff=None)
    assert fl.GROUP_W_RANGE[0] < g["W"] < fl.GROUP_W_RANGE[1] and g["W"] < 32 and g["bound"] <= c
    with pytest.raises(fl.LeafRefused, match="upper edge"):
        fl._choose_group("x", {(4, 0): (1, 0, Fraction(0)), (5, 0): (2, 0, Fraction(0))}, c, "25e-5",
                         [(4, 0), (5, 0)], lambda ok, m: ok or fl.refuse("R:leaf-cma", m))


def test_cma_with_max_leaf_bits(tpl):
    """With a cutoff every group takes the per-shape rule; its wider leaves keep their rotations, priced by `rest`. On the
    template (steps 11 x 11): k = 24 keeps the steps catalytic and the twiddles' wide shapes as fallback rotations; k = 16
    keeps every step leaf as rotations (a step with no catalytic shape is all wide, not refused); a cutoff that leaves no
    catalytic leaf anywhere is refused by name. Fails if a wide leaf is dropped or priced at another method."""
    P, full = tpl
    leaf = {"form": "cma", "max_error": "25e-5", "max_leaf_bits": 24, "rest": "fallback"}
    doc = print_doc("S-X-cma25-k24-fallback")
    assert doc[fl.LEAF_KEY] == {"schema": fl.LEAF_SCHEMA, **leaf}
    r, _ = priced(P, full, doc)
    b = r["leaf"]
    assert b["params"]["maxLeafBits"] == 24 and b["params"]["rest"] == "fallback" and b["tKind"] == "expected"
    groups = {g["site"]: g for g in b["params"]["groups"]}
    assert set(groups) == {"step1", "step2", "step4", "step5", "qft:data", "qft:work", "qft:scratch"}
    assert all(g["rule"] == po.SHAPE_RULE for g in groups.values())
    assert all(groups[s]["rotationSites"] == 0 for s in fl.STEPS)
    wide = sum(g["rotationSites"] for g in groups.values())
    assert wide > 0 and by_scope(b)["leaf:wide"]["sites"] == wide
    assert by_scope(b)["leaf:wide"]["method"] == "rotation-fallback"
    assert all(s["catalytic"] == (s["n"] <= 24) for s in b["params"]["shapes"])
    r, _ = priced(P, full, graft(measured_doc(), dict(leaf, max_leaf_bits=16)))
    b = r["leaf"]
    assert not any(g["site"].startswith("step") for g in b["params"]["groups"])
    assert by_scope(b)["leaf:wide"]["sites"] == sum(fo._step_parts(full).values()) + sum(
        g["rotationSites"] for g in b["params"]["groups"])
    with pytest.raises(fl.LeafRefused, match="^R:leaf-cma-none"):
        priced(P, full, graft(measured_doc(), dict(leaf, max_leaf_bits=3)))


def test_a_cma_blocks_kind_and_terms(tpl, cma_measured):
    """A full CMA block carries `params.terms` exactly when the run prices a method beside it (the global method, a
    family or a step method, or `rest` on wide leaves), and it is expected exactly then or when the declaration's own
    kind is expected (`rest` a method beside `maxLeafBits`, the PhaseProduct block's kind), also with no wide leaf.
    Fails if an expected block has no terms to show for it other than its declaration, or a deterministic one has terms."""
    P, full = tpl
    plain = cma_measured[0]["leaf"]
    assert "terms" not in plain["params"] and plain["tKind"] == "deterministic"
    beside = priced(P, full, print_doc("S-X-cma25+syn"))[0]["leaf"]
    assert beside["params"]["terms"] and beside["tKind"] == "expected"
    leaf = {"form": "cma", "max_error": "25e-5", "max_leaf_bits": 24, "rest": "fallback"}
    overrides = {s: {"backend": "catalytic", "max_error": "5e-4"} for s in ("step1", "step5")}
    narrow = priced(P, full, graft(measured_doc(), leaf, qft=QFT3, steps=overrides))[0]["leaf"]
    assert all(g["rotationSites"] == 0 for g in narrow["params"]["groups"])          # no leaf wider than 24 bits
    assert "terms" not in narrow["params"] and narrow["tKind"] == "expected"          # the declaration's own kind


def test_the_full_boards_refusals_are_the_verifiers(tpl):
    """`intake_v2.check_leaf_prices` (the verifier's dry run at 1e-2 on both boards) refuses what the full board refuses,
    by its class: catalytic step overrides and the leaf's ceiling that leave no budget in the pool (R:budget). Fails if
    the dry run admits a leaf the publication would refuse."""
    import intake_v2
    P, _full = tpl
    overrides = {s: {"backend": "catalytic", "max_error": "24e-4"} for s in ("step1", "step5")}
    with pytest.raises(intake_v2.Refused, match="R:budget") as caught:
        intake_v2.check_leaf_prices(P, graft(measured_doc(), CMA, steps=overrides))
    assert caught.value.reason.startswith(intake_v2.LEAF_PRICE_REFUSAL)


def test_one_t_kind_for_a_cma_declaration_on_both_boards(tpl):
    """`{max_error 1e-3, max_leaf_bits 30, rest fallback}` on the template policy: every leaf of the PhaseProduct board is
    catalytic (no rest rotation), yet the declaration's kind is expected, on both boards. Fails if either block states
    deterministic for an expected declaration."""
    from export_v2 import pp_leaf_overlay
    P, full = tpl
    leaf = {"form": "cma", "max_error": "1e-3", "max_leaf_bits": 30, "rest": "fallback"}
    b = priced(P, full, graft(measured_doc(), leaf))[0]["leaf"]
    assert b["tKind"] == "expected" and "terms" not in b["params"]
    views = pricing.price_views(P, "t", "1e-2", ["pp"], leaf=L.leaf_of_selection({"schema": fl.LEAF_SCHEMA, **leaf}))
    pp = views["pp"]["leaf"]
    assert pp["tKind"] == "expected" and mapping.check_leaf_pairing([pp, b]) == mapping.leaf_declaration_of(b)


def test_every_leaf_site_class_is_in_sites_also_when_all_its_leaves_are_wide(tpl):
    """Beside hybrid B with max_leaf_bits 30, Step 3's row has every leaf wider than the cutoff: it keeps its rotations
    (by `rest`) and is still a leaf site class of the block, with no catalytic site. Fails if such a class is missing
    from `sites` (it was only under the wide scope)."""
    P, full = tpl
    bound = co.bind_compiled_hybrid(P, S.raw("B"), verifier_pin=readout_overlay.VERIFIER_PIN, lean_source=b"s")
    b = priced(P, full, graft(S.raw("B"), {**CMA, "max_leaf_bits": 30}), hybrid=bound)[0]["leaf"]
    site3 = b["sites"]["hybrid_site3"]
    assert site3["catalyticSites"] == 0 and site3["rotationSites"] == site3["sites"] == 8402940 and site3["T"] == 0
    assert all(x["sites"] == x["catalyticSites"] + x["rotationSites"] for x in b["sites"].values())


def test_a_per_shape_catalytic_step_beside_a_rotations_leaf_keeps_its_wide_leaves_as_rotations():
    """A tree with mixed leaf shapes, measured, Step 1 catalytic with max_leaf_bits 24 (its 788- and 1574-bit leaves
    stay rotations in the base), beside a rotations leaf: those rotations are the step's own, at the run's
    Ross-Selinger rate, never the leaf's and never unscoped. Fails if the step's wide rotations are in no scope
    (`R:leaf-census`) or are priced by the leaf's method."""
    from export_v2 import pp_provider
    starter = pytest.importorskip("tree_route.starter")
    tp = pp_provider.TreeProvider(starter.EXAMPLES["mixed"]())
    tc = tp.coherent(0.01)
    design = {"step1": {"backend": "catalytic", "max_error": "25e-5", "max_leaf_bits": 24}}
    v = view_of(tp, tc, measured=True, design=design)
    wide = v["readoutQft"]["phaseSteps"]["steps"]["step1"]["rotationSites"]
    assert wide > 0
    b = fl.project(tp, tc, v, LEAVES["fallback"], design=design, measured=True)
    PRICED.append(b)
    scopes = {x["scope"]: x for x in b["params"]["scopes"]}
    assert scopes["leaf:wide:step1"]["sites"] == wide and scopes["leaf:wide:step1"]["method"] == "ross_selinger"
    assert "step1" not in b["sites"]


def test_the_per_shape_group_rule_keeps_wide_shapes_as_rotations():
    """`group_plan` with a cutoff: narrow shapes catalytic with their own guards, wide ones counted as rotation sites;
    the choice is `phase_overlay.choose_shapes`'. Synthetic generic turns. Fails if a wide shape's sites leave the
    census or the choice is not the per-shape rule's."""
    from collections import Counter
    import random
    rng = random.Random(11)
    leaves = Counter()
    for shape, k in (((5, 5), 40), ((6, 7), 30), ((14, 14), 10)):
        for _ in range(k):
            leaves[(Fraction(rng.randrange(1, 1 << 60), 1 << 60), *shape)] += 1
    g = fl.group_plan("synthetic", leaves=leaves, calls=100, max_error="1e-9", allowance=Fraction(1, 10 ** 9), cutoff=13)
    assert g["rule"] == po.SHAPE_RULE
    assert g["rotationSites"] == 100 * 28 * 10 and g["sitesRemoved"] == 100 * (10 * 40 + 13 * 30)
    assert [e["n"] for e in g["shapes"] if e["catalytic"]] == [10, 13]
    assert g["bound"] <= Fraction(1, 10 ** 9)


@pytest.mark.parametrize("key", HYBRID_KEYS)
def test_cma_beside_the_hybrid(tpl, key):
    """Beside the hybrid, one group per leaf census row: exact turns on native `qft` rows and the coherent IQFT, the worst-case-angle
    bound on `scaled_qft`, `approx_qft` and product rows, labelled per class; the hybrid's b_CT and b_cmp and family
    allowances claimed beside the leaf's one ceiling. Fails if a row's angle class is mislabelled, its sites are not the
    row's rotations, or a claim is lost."""
    from export_v2 import pp_cma
    P, full = tpl
    bound = hybrid_bound(P, key)
    doc = print_doc("S-H-cma25") if key == "B" else graft(hybrid_doc(key), CMA)
    r, v = priced(P, full, doc, hybrid=bound)
    b, h = r["leaf"], v["hybrid"]
    by_slot = {x["slot"]: x for x in h["census"]}
    for k, site in b["sites"].items():
        slot = k[len("hybrid_"):]
        template = "qft" if slot == "iqft" else by_slot[slot]["template"]
        assert site["angle"] == ("exact" if template == "qft" else "worst-case-bound"), k
        if slot != "iqft":
            assert site["sites"] == bound.rounds * by_slot[slot]["perRound"] * by_slot[slot]["rotations"]
    assert pp_cma.RULE in b["rule"] and b["params"]["boundRuleSha256"] == "sha256:" + pp_cma.rule_fingerprint()
    claims = b["ledger"]["claims"]
    led = h["budget"]["ledger"]
    assert (Fraction(claims["hybridCT"]), Fraction(claims["comparator"])) == (Fraction(led["hybridCT"]),
                                                                              Fraction(led["comparator"]))
    assert sum(Fraction(x) for kk, x in claims.items() if kk.startswith("leaf_")) == Fraction(25, 100000)
    assert b["params"]["register"]["b"] >= max(g["W"] for g in b["params"]["groups"])


def test_the_exact_chooser_is_phase_overlays():
    """`choose_shapes_exact` returns `phase_overlay.choose_shapes`' (Ands, W, (G_s)) on random instances, ties included.
    Fails if the two-step search loses a tie-break or a minimum."""
    import random
    rng = random.Random(5)
    need_ = lambda ok, m: ok or fl.refuse("R:leaf-cma", m)  # noqa: E731
    checked = 0
    for _ in range(300):
        scs = []
        for _s in range(rng.randint(1, 4)):
            grid = [(W, G) for W in (40, 41, 42) for G in range(0, rng.randint(2, 6))]
            scs.append({"grid": grid, "totals": {wg: (rng.randint(0, 6), rng.randint(0, 3),
                                                      Fraction(rng.randint(1, 40), 1 << rng.randint(0, 3)))
                                                 for wg in grid}})
        allowance = Fraction(rng.randint(1, 80), 10 ** 10)
        try:
            want = po.choose_shapes("step2", scs, allowance, "x")
        except po.QftOverlayRefused:
            with pytest.raises(fl.LeafRefused):
                fl.choose_shapes_exact("x", scs, allowance, "x", need_)
            continue
        got = fl.choose_shapes_exact("x", scs, allowance, "x", need_)
        assert (got["ands"], got["W"], tuple(got["Gs"]), got["units"]) == \
            (want["ands"], want["W"], tuple(want["Gs"]), want["units"])
        checked += 1
    assert checked > 50


def test_an_explicit_ross_selinger_step_is_an_override(tpl):
    """An explicit `{"backend": "ross_selinger"}` on a step beside a leaf is bound (`leaf_scopes`), not dropped as the default,
    and keeps that step at the run's rate. Fails if the leaf reaches the step."""
    P, full = tpl
    doc = print_doc("S-X-rot-fallback+s2rs")
    assert doc["submitted_full_run"]["design"]["phase_product"] == {"step2": {"backend": "ross_selinger"}}
    assert fo.split_rotations(doc["submitted_full_run"])[1] == {}               # the plain split drops it
    scopes = fl.leaf_scopes(doc["submitted_full_run"])
    assert scopes == {"step2": "ross_selinger"}
    v = view_of(P, full, measured=True)
    b = fl.project(P, full, v, doc[fl.LEAF_KEY], measured=True, fallback=scopes)
    PRICED.append(b)
    assert "step2" not in b["sites"]
    assert {x["scope"]: x["method"] for x in b["params"]["scopes"]}["step:step2"] == "ross_selinger"
    cdoc = print_doc("S-X-cma25+s2rs")
    c = fl.project(P, full, v, cdoc[fl.LEAF_KEY], measured=True, fallback=fl.leaf_scopes(cdoc["submitted_full_run"]))
    PRICED.append(c)
    assert "step2" not in c["sites"] and c["tKind"] == "deterministic"
    # Beside the hybrid with a leaf any `step4` field is refused (Lean's leafHybridStep4Field): it names the scratch
    # comparator's product, which the hybrid removes, so it cannot override the hybrid's own Step 4.
    import intake_v2
    hdoc = graft(S.raw("B"), LEAVES["fallback"], steps={"step4": {"backend": "ross_selinger"}})
    with pytest.raises(intake_v2.Refused, match="R:leaf-design.*leafHybridStep4Field"):
        intake_v2.check_leaf_beside(hdoc)


# --------------------------------------------------------------------------- refusals
@pytest.mark.parametrize("leaf, cls", [
    ({"form": "uniform"}, "R:leaf-uniform"),
    ({"form": "rotations", "method": "ross_selinger"}, "R:leaf-default"),
    ({"form": "rotations", "method": "fast"}, "R:leaf-malformed"),
    ({"form": "rotations"}, "R:leaf-malformed"),
    ({"form": "cma"}, "R:leaf-malformed"),
    ({"form": "cma", "max_error": "2.5e-4"}, "R:leaf-malformed"),
    ({"form": "cma", "max_error": "0e-3"}, "R:leaf-malformed"),
    ({"form": "cma", "max_error": "25e-5", "max_leaf_bits": True}, "R:leaf-malformed"),
    ({"form": "cma", "max_error": "25e-5", "rest": "fallback"}, "R:leaf-rest"),
    ({"form": "cma", "max_error": "25e-5", "method": "fallback"}, "R:leaf-malformed"),
    ({"schema": "forshor.phase-leaf/v0", "form": "cma", "max_error": "25e-5"}, "R:leaf-malformed"),
    ("cma", "R:leaf-malformed"),
])
def test_a_malformed_leaf_is_refused_by_name(leaf, cls):
    with pytest.raises(fl.LeafRefused, match=f"^{cls}: "):
        fl.leaf_of(leaf)


def test_the_compiled_leafs_lean_classes_are_the_verifiers(tpl):
    """`max_leaf_bits` 0 is `R:leaf-max-leaf-bits`; a rotations or cma leaf beside a qualified profile or a
    multiplier topology is `R:leaf-design` at the intake (Lean's leafMaxLeafBits and leafAttestable; ForShor's
    messages carry the same class strings). Fails if either is refused under another class, or if an offered override
    is refused."""
    import intake_v2
    with pytest.raises(L.LeafRefused, match="^R:leaf-max-leaf-bits"):
        L.leaf_of_selection({"schema": L.SCHEMA, "form": "cma", "max_error": "25e-5", "max_leaf_bits": 0})
    assert {"R:leaf-max-leaf-bits", "R:leaf-design"} <= set(L.REFUSAL_CLASSES)
    base = graft(measured_doc(), CMA)
    for selection in ({"schema": full_run_design.SELECTION_SCHEMA, "profile": "quotient-catalytic"},
                      {"schema": full_run_design.SELECTION_SCHEMA,
                       "design": {"schema": full_run_design.DESIGN_SCHEMA, "modmul": "quotient_stream"}}):
        with pytest.raises(intake_v2.Refused, match="R:leaf-design"):
            intake_v2.check_leaf_beside({**base, "submitted_full_run": selection})
    for steps in ({"step2": {"backend": "fallback"}}, {"step2": {"backend": "ross_selinger"}},
                  {"step4": {"backend": "catalytic", "max_error": "5e-4", "max_leaf_bits": 30}}):
        intake_v2.check_leaf_beside(graft(measured_doc(), CMA, steps=steps))


def test_the_routes_a_leaf_is_not_priced_on(tpl):
    """Off 1e-2, beside a driver or a primitive, a design method on the coherent run, a method beside a catalytic step
    override, a Step 4 method beside the hybrid: each refused by its name. Fails if any is priced."""
    P, full = tpl
    far = engine.load().fullalg.price_full(P, 2048, 1e-4, detail=True)
    with pytest.raises(fl.LeafRefused, match="^R:leaf-delta"):
        fl.project(P, far, {k: far.get(k) for k in pricing.FULL_KEYS}, CMA)
    v = view_of(P, full, measured=True)
    with pytest.raises(fl.LeafRefused, match="^R:leaf-aqft"):
        fl.project(P, full, {**v, "aqft": {}}, CMA, measured=True)
    with pytest.raises(fl.LeafRefused, match="^R:leaf-twice"):
        fl.project(P, full, {**v, "primitive": {}}, LEAVES["fallback"], measured=True)
    vc = view_of(P, full, measured=False)
    with pytest.raises(fl.LeafRefused, match="^R:fallback-route"):
        fl.project(P, full, vc, LEAVES["fallback"], fallback={"step2": "direct"})
    design = {"step2": {"backend": "catalytic", "max_error": "5e-4"}}
    with pytest.raises(fl.LeafRefused, match="^R:fallback-catalytic-step"):
        fl.project(P, full, v, CMA, design=design, measured=True, fallback={"data": "fallback"})
    bound = hybrid_bound(P, "B")
    vh = view_of(P, full, measured=True, hybrid=bound)
    with pytest.raises(fl.LeafRefused, match="^R:cmp-step4-method"):
        fl.project(P, full, vh, LEAVES["direct"], measured=True, hybrid=bound, fallback={"step4": "fallback"})


# --------------------------------------------------------------------------- the lift: catalyticB2 beside a global method
def test_b2_beside_a_global_method_is_priced_on_the_rotations_it_does_not_kick(tpl):
    """The global method prices the feed-forward phases and the gradient's b - 3 preparation rotations, at B2's eps, on
    B2's projection; the ranked price is that expected T. Recomputed by hand. Fails if the refusal comes back, a B2 kick
    is re-synthesised, or the pool is divided again."""
    P, full = tpl
    views = pricing.price_views(P, "t", "1e-2", ["full"], measured=True, full_primitive=B2,
                                fallback={"global": "fallback"})["full"]
    v = views["full"]
    prim, exp, syn = v["primitive"], v["expected"], v["synthesis"]
    eps = Fraction(prim["budget"]["synthesisBudget"]) / prim["rsRotations"]
    by = {t["scope"]: t for t in exp["terms"]}
    assert sorted(by) == ["catalyst:preparation", "run:other-rotations"]
    ff = full["widths"]["xW"] - 1
    assert prim["rsRotations"] == ff and by["run:other-rotations"]["sites"] == ff
    assert by["run:other-rotations"]["T"] == pytest.approx(ff * (FB(float(eps)) - prim["tPerRotation"]), rel=1e-12)
    n = prim["catalyst"]["prepRotations"]
    prep = Fraction(prim["catalyst"]["prepBudget"])
    assert by["catalyst:preparation"]["sites"] == n
    assert by["catalyst:preparation"]["T"] == pytest.approx(n * FB(float(prep / n)) + 1 - prim["catalyst"]["prepT"],
                                                            rel=1e-12)
    assert exp["baseT"] == prim["T"] and exp["qubits"] == prim["qubits"] + 1
    assert syn["design"]["global"] == "fallback" and syn["eps"] == prim["eps"]
    assert mapping.ranked_price_of(mapping.full_run_of(views))["T"] == exp["T"]
    assert Fraction(prim["budget"]["ledger"]["total"]) <= POOL


def test_b2_beside_a_global_method_and_named_families(tpl):
    """A named family method keeps its scope; an explicit Ross-Selinger banded family keeps its band out of the global
    method's reach. Fails if the global method reaches a named scope."""
    P, full = tpl
    design = {"data": {"backend": "ross_selinger", "target": "approximate", "max_error": "25e-5"}}
    base = pricing.price_views(P, "t", "1e-2", ["full"], measured=True, design=design, full_primitive=B2,
                               fallback={"scratch": "fallback", "global": "mixed_fallback"})["full"]["full"]
    band = base["readoutQft"]["families"]["data"]
    band_rot = band["bandedRotations"] * band["count"]
    by = {t["scope"]: t for t in base["expected"]["terms"]}
    assert by["run:other-rotations"]["sites"] == full["widths"]["xW"] - 1 + band_rot
    explicit = pricing.price_views(P, "t", "1e-2", ["full"], measured=True, design=design, full_primitive=B2,
                                   fallback={"data": "ross_selinger", "scratch": "fallback",
                                             "global": "mixed_fallback"})["full"]["full"]
    by = {t["scope"]: t for t in explicit["expected"]["terms"]}
    assert by["run:other-rotations"]["sites"] == full["widths"]["xW"] - 1
    assert by["qft:scratch"]["sites"] == fo.reference_rotations(full, base["readoutQft"], ["scratch"])["scratch"]["rotations"]


def test_b2_beside_a_global_method_on_the_hybrid(tpl):
    """On the measured hybrid the global method takes the phase gradients and the feed-forward phases."""
    P, full = tpl
    bound = hybrid_bound(P, "B")
    v = pricing.price_views(P, "t", "1e-2", ["full"], measured=True, hybrid=bound, full_primitive=B2,
                            fallback={"global": "fallback"})["full"]["full"]
    by = {t["scope"]: t for t in v["expected"]["terms"]}
    R = bound.rounds
    assert by["run:other-rotations"]["sites"] == R * v["hybrid"]["core"]["gradientRotations"] + R - 1
    assert v["primitive"]["rsRotations"] == by["run:other-rotations"]["sites"]


def test_without_a_global_method_the_composition_is_unchanged(tpl):
    """Byte identity: without a global method `full_leaf_overlay.expected_with` IS `full_board_primitive.expected_with`."""
    P, full = tpl
    sel = {"data": "fallback", "step2": "direct"}
    v = view_of(P, full, measured=True)
    v["primitive"] = json.loads(json.dumps(fbp.project_reference(P, full, B2, measured=True,
                                                                 keep_rs=fbp.kept_scopes(sel))))
    assert json.dumps(fl.expected_with(P, full, v, sel)) == json.dumps(fbp.expected_with(P, full, v, sel))


# --------------------------------------------------------------------------- byte identity, the ledger, the site's shape
#: sha256 of every module this rule reuses, at forshor-submissions c2978c0: their rule fingerprints (and so every
#: published price without a leaf) are unmoved.
REUSED_AT_BASE = {
    "full_board_primitive.py": "0cd292d824e19d617add203b701074a709952b44889153cab71b1bc2c732a311",
    "phase_overlay.py": "a7375d0334253f1a4b632205632590dcce164e70e8df2f8a970350bd0e88fc10",
    "phase_rounds.py": "522ba1ee68ad9ae0340fce519fc09af3c97b9d34c009a0264f2406c7f8b35770",
    "cma_leaf.py": "d4ae463456c9c3c16ea87fd297ef7c7fe3f6d20c5ff031b082e0f136b081c87a",
    "leaf_census.py": "01e26b50ca9a4d1fa682e63ee859356ef0fee97be01949fb1b8b03c3c6b91bed",
    "qft_overlay.py": "e6dc763a52ce51efffb0e9ad11610f14b8d1242e0e7098b9efe877c91380f8f3",
    "fallback_overlay.py": "c587323c05e115dd7ec8f620c71661d9b2f5be04e150e3c22d710ae778a61308",
    "readout_overlay.py": "ea5949aadea3fde89a0904f412396a14f1192ebc3d3da1e145588a590564ec38",
    "readout_qft_overlay.py": "041b6e393e09a61164c2816898f23616cbb0f33cf4ace78e61165dcf77912186",
    "comparator_overlay.py": "b7b411ac0bd450d68e14b86617658f87d07800eb669d415d0587e16b40730ea1",
    "primitive_overlay.py": "879468263e1e9747823a6c89d46f625ed378306e1399b57e6b3f41289272ae55",
    "expected_t.py": "091ffc24425e5b7450e2bb3693d39330a270eb6f5da0fecbe7977e0fda3270d6",
    "synthesis_table.py": "fb8eec34f1e84be80af1156c2e2ada73fdb644f90c651c5eb48a5b2b029de916",
    "hybrid_census.py": "f9ef7e03ed44a094618bb1cd14ea0bd916ab2929a23bb947c4d85a1c33611271",
}


def test_the_reused_modules_and_the_epoch_are_unmoved():
    from export_v2 import canon, epoch
    for name, want in REUSED_AT_BASE.items():
        assert sha256((EXPORT / name).read_bytes()).hexdigest() == want, name
    assert fbp.rule_fingerprint() == REUSED_AT_BASE["full_board_primitive.py"]
    assert canon.epoch_of(epoch.model_of()) == fl.EPOCH == "ab1f8887b1b50e56"


#: The results site's `leafPriceSchema` (its `src/contracts/results-v2.ts`), restated: strict top-level keys, identifier
#: keys, scalars that are numbers, booleans, null, exact ratios, e-notation ceilings or short labels, two levels at most.
_RATIO = re.compile(r"(0|[1-9][0-9]*)(/[1-9][0-9]*)?")
_LABEL = re.compile(r"[A-Za-z][A-Za-z0-9_.:+-]{0,79}")
_KEY = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,39}")


def _scalar(x):
    if x is None or isinstance(x, bool):
        return True
    if isinstance(x, (int, float)):
        return math.isfinite(x)
    return isinstance(x, str) and bool(_RATIO.fullmatch(x) or re.fullmatch(r"[0-9]+e-[0-9]+", x) or _LABEL.fullmatch(x))


def _list(x):
    return isinstance(x, list) and len(x) <= 256 and all(_scalar(v) for v in x)


def _record(x, value):
    return isinstance(x, dict) and len(x) <= 64 and all(_KEY.fullmatch(k) and value(v) for k, v in x.items())


def _record1(x):
    return _record(x, lambda v: _scalar(v) or _list(v))


def _value(x):
    return _scalar(x) or _list(x) or _record1(x) or (isinstance(x, list) and len(x) <= 256 and all(_record1(v) for v in x))


def site_shape_ok(b):
    keys = {"schema", "form", "rule", "rankedT", "tKind", "params", "ledger", "sites", "qubits"} | (
        {"method"} if b.get("form") == "rotations" else set())
    ok = set(b) <= keys and {"schema", "form", "rule", "rankedT", "tKind", "params", "ledger", "sites"} <= set(b)
    ok &= b["schema"] == fl.SCHEMA and b["tKind"] in ("deterministic", "expected") and len(b["rule"]) <= 200
    ok &= _record(b["params"], _value) and _record(b["ledger"], _value) and _record(b["sites"], _value)
    ok &= isinstance(b.get("qubits", 1), int) and b.get("qubits", 1) > 0
    if b["form"] == "rotations":
        ok &= b["method"] in ("fallback", "mixed_fallback", "direct") and b["tKind"] == "expected"
    else:
        p = b["params"]
        ok &= bool(re.fullmatch(r"[0-9]+e-[0-9]+", p["maxError"]))
        ok &= "maxLeafBits" not in p or (type(p["maxLeafBits"]) is int and p["maxLeafBits"] > 0)
        ok &= p.get("rest", "fallback") in ("fallback", "mixed_fallback", "direct")
        # terms present only when non-empty; expected iff terms, or rest beside maxLeafBits
        ok &= "terms" not in p or bool(p["terms"])
        ok &= (b["tKind"] == "expected") == ("terms" in p or ("maxLeafBits" in p and "rest" in p))
    return bool(ok)


def test_every_priced_block_holds_its_ledger_and_the_sites_shape():
    """The pool ledger re-added from each block's exact strings stays within the pool, and every block is one the site's
    contract accepts. A mutated ledger fails. Fails if a block publishes a claim the pool does not hold, or a field the
    site refuses."""
    if len(PRICED) < 15:
        pytest.skip("run with the whole module: this test re-checks the blocks the others priced")
    for b in PRICED:
        assert fl.ledger_holds(b), b["form"]
        assert site_shape_ok(b), json.dumps(b)[:400]
    b = copy.deepcopy(next(x for x in PRICED if x["form"] == "cma"))
    b["ledger"]["claimed"] = str(Fraction(b["ledger"]["claimed"]) + Fraction(1, 100))
    assert not fl.ledger_holds(b)
