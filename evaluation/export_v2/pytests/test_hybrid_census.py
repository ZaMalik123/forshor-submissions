"""The `hybrid` block's walker and binding (`export_v2/hybrid_census.py`).

Every test names the production change that would fail it. Fixtures: the four recorded hybrid exports (`_hybrid_support`).
"""
from collections import Counter
import json

import pytest

import _hybrid_support as S
from export_v2 import hybrid_census as hc, readout_overlay

PIN = readout_overlay.VERIFIER_PIN


def bind(key_or_doc, policy=None):
    d = S.doc(key_or_doc) if isinstance(key_or_doc, str) else key_or_doc
    return hc.bind_compiled_hybrid(policy or S.template_policy(), d, verifier_pin=PIN, lean_source=b"source")


def refused(doc, cls, policy=None):
    with pytest.raises(hc.HybridRefused) as e:
        bind(doc, policy)
    assert e.value.cls == cls, str(e.value)
    return str(e.value)


def core_body(d):
    return next(t for t in d["hybrid"]["ir"]["templates"] if t["name"] == "hybrid_core")["body"]


def calls(node, out=None):
    out = [] if out is None else out
    if isinstance(node, list):
        for x in node:
            calls(x, out)
    elif isinstance(node, dict):
        if node.get("op") == "call":
            out.append(node)
        for k in ("body", "then", "else"):
            if k in node:
                calls(node[k], out)
    return out


# --------------------------------------------------------------------------- the closed form (no engine)


def test_the_closed_form_is_the_emitted_census():
    """`expected_sites(2048, 2347, 0)` is the emitted block's site list, slot by slot and in execution order. Production change
    that would fail this: any edit of the port's order, widths, directions or slots (e.g. dropping the adjoint stream body)."""
    d = S.doc("B")
    X, Z = d["hybrid"]["pools"]["X"], d["hybrid"]["pools"]["Z"]
    port = hc.expected_sites(2048, 2347, 0, balanced=True, pools=(X, Z))
    listed = [(s["slot"], s["family"], s["step"], s["template"], s["xw"], s["zw"], s["adjoint"])
              for s in d["hybrid"]["census"]["sites"]]
    assert [(s.slot, s.family, s.step, s.template, s.xw, s.zw, s.adjoint) for s in port] == listed
    assert [{k: v for k, v in r.items() if k != "caps"} for r in hc.grouped(port)] == d["hybrid"]["census"]["grouped"]
    assert hc.core_ops(2048, 2347) == d["hybrid"]["census"]["ops"]


def test_benchmark_totals_per_round():
    """emission-design §2.1: 18 transforms (4 retained, 6 Step 3, 8 Step 4), 8 products, the a = -M member twice.
    Production change that would fail this: P4 called twice instead of four times (m2), or scaled_qft omitted (m1)."""
    sites = hc.expected_sites(2048, 2347, 0, balanced=False)
    c = Counter((s.template, s.xw, s.zw) for s in sites)
    assert c == Counter({("cphase_product", 2049, 2348): 1, ("cphase_product", 2050, 2348): 1,
                         ("phase_product", 2348, 2050): 5, ("phase_product", 2, 2050): 1,
                         ("qft", 2347, 0): 4, ("qft", 2049, 0): 8, ("qft", 2050, 0): 4, ("scaled_qft", 2347, 0): 2})
    steps = Counter(s.step for s in sites if s.template in hc.QFT_TEMPLATES)
    assert (steps[3], steps[4], steps[1] + steps[2] + steps[5]) == (6, 8, 4)


def test_rows_separate_into_qft_families_and_pp_sites_by_slot():
    """Families by SLOT: work 2, data 2, comparator 12, cmpScaled 2 calls per round; 8 PP sites tagged R1, R2, P3,
    P4ab (x4), R5. Hazard H4: by width, data would take 8 calls. Production change that would fail this: attributing a
    family by width (qft_overlay._family_sites)."""
    rows = hc.grouped(hc.expected_sites(2048, 2347, 0, balanced=True, pools=(3298, 3297)))
    per = {f: sum(r["perRound"] for r in hc.family_rows(rows, f)) for f in hc.QFT_FAMILY_SLOTS}
    assert per == {"work": 2, "data": 2, "comparator": 12, "cmpScaled": 2}
    by_width = sum(r["perRound"] for r in hc.qft_rows(rows) if r["xw"] == 2049)
    assert by_width == 8 != per["data"]
    tags = Counter()
    for r in hc.pp_rows(rows):
        tags[hc.PP_SLOT_TAG[r["slot"]]] += r["perRound"]
    assert tags == {"R1": 1, "R2": 1, "P3": 1, "P4ab": 4, "R5": 1}
    assert [r["template"] for r in rows if r["slot"] == "site3"] == ["phase_product"]          # H2: P3 never balanced


@pytest.mark.parametrize("v", [1, 2047])
def test_an_even_census_is_refused_by_name(v):
    """H1: the board's representative 2^2047 is even (v = 2047); the hybrid's census there is another circuit. Production
    change that would fail this: taking the census at the representative modulus (m6)."""
    assert hc.valuation(2 ** 2047) == 2047 and hc.valuation(2 ** 2047 + 1) == 0
    with pytest.raises(hc.HybridRefused) as e:
        hc.expected_sites(2048, 2347, v, balanced=False)
    assert e.value.cls == "R:hybrid-even-convention"


# --------------------------------------------------------------------------- the binding (engine)


LEADING = hc.Cutoffs(85, ("leading_bit", 85), None)
MEMBERS = hc.Cutoffs(wide=85, carry=85, accum=85, low=85)


@pytest.mark.slow
@pytest.mark.parametrize("key,readout,provider,cut", [("A", "coherent", "balanced", hc.EXACT),
                                                      ("B", "measured", "balanced", hc.EXACT),
                                                      ("C", "measured", "stacked", hc.Cutoffs(85, 85, 85)),
                                                      ("D", "coherent", "stacked", hc.Cutoffs(85, 85, 85)),
                                                      ("E", "measured", "stacked", LEADING),
                                                      ("F", "measured", "balanced", MEMBERS),
                                                      ("G", "coherent", "balanced", MEMBERS),
                                                      ("H", "measured", "balanced", MEMBERS)])
def test_every_recorded_export_binds_and_equals_the_closed_form(key, readout, provider, cut):
    """The walk of the entry template equals the block's site list and the closed form; the bound census is exactly the
    port's for the same policy (pools, rows, timeline, static, split record). Production change that would fail this: a
    walker that loses the direction under `adj`, or a port that differs from Hybrid.hybridRows."""
    b = bind(key)
    assert (b.readout, b.provider, b.pools) == (readout, provider, (3298, 3297))
    design = {"data": {"backend": "catalytic", "target": "exact"}} if key == "H" else None
    assert b.cutoffs == cut and (b.design, b.scaled_route, b.selected) == (design, "A", True)
    if cut.cuts_comparator:
        member_rows = [r for r in b.rows if r["slot"] in hc.MEMBER_SLOTS]
        assert {(r["slot"], r["template"], r["t"], r["perRound"]) for r in member_rows} == {
            ("cmpWide", "approx_qft", 85, 4), ("cmpCarry", "approx_qft", 85, 2), ("cmpAccum", "approx_qft", 85, 4),
            ("cmpLow", "approx_qft", 85, 2)}
        assert [(r["template"], r["xw"], r["perRound"]) for r in b.rows if r["slot"] == "cmpLowM"] == [("scaled_qft", 2347, 2)]
    port = hc.port_binding(S.lp_of(S.template_policy()), readout=readout, cutoffs=b.cutoffs)
    assert (port.sites, port.rows, port.terms, port.static, port.balanced_sites) == \
           (b.sites, b.rows, b.terms, b.static, b.balanced_sites)
    assert b.evidence["censusSha256"] == hc.census_sha256(b.rows)
    if readout == "measured":
        assert b.evidence["readout"]["ruleSha256"] == readout_overlay.rule_fingerprint()
    assert all(s["split_taken"] for s in b.balanced_sites)


@pytest.mark.slow
def test_the_hybrid_block_sits_beside_an_unchanged_reference_export():
    """Every key other than the hybrid's equals the default document (explicit `.scratch`, byte-identical to omission;
    `submitted_readout` is stamped because the recorded run declared the readout in the template, `--readout submitted`).
    Production change that would fail this: emitting the hybrid by retargeting the reference `ir` (hazard H2)."""
    d, default = S.doc("B"), S.explicit_scratch()
    assert d["submitted_readout"] == "semiclassical" and "submitted_readout" not in default
    for k in ("hybrid", hc.COMPARATOR_KEY, hc.APPROX_CT_KEY, "submitted_readout"):
        d.pop(k, None)
    assert d == default


@pytest.mark.slow
def test_the_walk_is_symbolic_in_d_and_w():
    """The walker on the emitted hybrid_round with d, w symbols gives the closed form in (d, w) (impl - ref == 0 per width).
    Production change that would fail this: a template whose widths are only right at 2048."""
    import sympy as sp
    fa = S.eng().fullalg
    d, w, pX, pZ = (sp.Symbol(s, positive=True, integer=True) for s in ("d", "w", "pX", "pZ"))
    hdoc = fa.pr.ir_v1.parse_doc(S.doc("C")["hybrid"]["ir"])
    wv = {"a": sp.Symbol("a"), "N": sp.Symbol("N"), "rounds": sp.Symbol("R"), "j": sp.Symbol("j"), "yW": d, "workW": w,
          "pX": pX, "pZ": pZ}
    regs = {"ctrl": (1, 0), "y": (d, sp.Symbol("cy")), "work": (w, sp.Symbol("cw")), "flag": (1, 0)}
    census, cores, _ = hc.walk(hdoc, "hybrid_round", wv, regs)
    want = hc.expected_sites(d, w, 0, balanced=True, cutoffs=hc.Cutoffs(85, 85, 85), pools=(pX, pZ))
    assert len(cores[0]) == len(want) == 26
    for (tmpl, xw, zw, t, caps, adj), s in zip(cores[0], want):
        assert (tmpl, adj) == (s.template, s.adjoint)
        assert sp.simplify(xw - s.xw) == 0 and sp.simplify(zw - s.zw) == 0
        assert (t is None) == (s.t is None) and (t is None or int(t) == s.t)
        assert (caps is None) == (s.caps is None)
        if caps is not None:
            assert sp.simplify(caps[0] - s.caps[0]) == 0 and sp.simplify(caps[1] - s.caps[1]) == 0
    assert sp.simplify(census.h - 2 * w) == 0 and (census.x, census.cnot, census.toffoli) == (5, 2, 2)


# --------------------------------------------------------------------------- refusals of a mutated block (two per class)


def _mut_convention_v(d):
    d["hybrid"]["convention"]["valuation"] = 2047


def _mut_convention_n(d):
    d["hybrid"]["convention"]["N"] = "even"


def _mut_p3_balanced(d):
    """m8 / H2: P3 retargeted to the balanced template in BOTH the IR and the census (consistent with each other)."""
    for c in calls(core_body(d)):
        if c["template"] == "phase_product" and c["wArgs"][0] == "(1 + 1)":
            c["template"] = "balanced_phase_product"
    for k in ("sites", "grouped"):
        for s in d["hybrid"]["census"][k]:
            if s["slot"] == "site3":
                s["template"] = "balanced_phase_product"


def _mut_p4_twice(d):
    """m2: two of the four P4 products dropped from the census only."""
    sites = d["hybrid"]["census"]["sites"]
    idx = [i for i, s in enumerate(sites) if s["slot"] == "site4Low"][:2]
    for i in reversed(idx):
        del sites[i]


def _mut_caps(d):
    """H3: a balanced call carrying the pools instead of pools - 1."""
    c = next(c for c in calls(core_body(d)) if c["template"] == "balanced_cphase_product")
    c["wArgs"][2] = "pX"


def _mut_slot_by_width(d):
    """H4: a data transform attributed to the comparator because it has the comparator's width."""
    for k in ("sites", "grouped"):
        s = next(s for s in d["hybrid"]["census"][k] if s["slot"] == "qft2")
        s["slot"], s["family"] = "cmpCarry", "comparator"


def _mut_scaled_dropped(d):
    """m1: the a = -M member replaced by an a = 1 transform in the IR and the census."""
    for c in calls(core_body(d)):
        if c["template"] == "scaled_qft":
            c["template"], c["wArgs"] = "qft", c["wArgs"][:3]
    for k in ("sites", "grouped"):
        for s in d["hybrid"]["census"][k]:
            if s["template"] == "scaled_qft":
                s["template"] = "qft"


def _mut_pools(d):
    d["hybrid"]["pools"]["X"] += 1


def _mut_extra_template(d):
    d["hybrid"]["ir"]["templates"].append(dict(next(t for t in d["ir"]["templates"] if t["name"] == "qft")))


def _mut_signature(d):
    t = next(t for t in d["hybrid"]["ir"]["templates"] if t["name"] == "phase_gradient")
    t["wParams"] = ["n", "c"]


def _mut_primitive(d):
    d["submitted_primitive"] = {"schema": "forshor.primitive/v1", "primitive": "b3"}


def _mut_comparator_value(d):
    d["submitted_comparator"] = "scratch"


def _mut_approx_selection(d):
    d["submitted_hybrid_approx_ct"]["t2"]["t"] = 84


def _mut_approx_both(d):
    """The selection, the block's approx_ct and families all say t2 = 84; the IR and census still cut at 85."""
    d["submitted_hybrid_approx_ct"]["t2"]["t"] = 84
    d["hybrid"]["approx_ct"]["t2"]["t"] = 84
    d["hybrid"]["families"]["qft2"]["t"] = 84


def _mut_member_cut(d):
    """A comparator member cutoff on a block from the emitter before member cuts (no families.cmp*): not that emitter's output."""
    sel = d.setdefault("submitted_hybrid_approx_ct", {"schema": hc.APPROX_CT_SCHEMA})
    sel["low"] = {"cut": "truncated", "t": 40}
    d["hybrid"]["approx_ct"] = json.loads(json.dumps(sel))


def _mut_member_family(d):
    """member-cut block: a member's family entry that is not its cut."""
    d["hybrid"]["families"]["cmpLow"]["t"] = 84


def _mut_scaled_cut(d):
    """member-cut block: the a = -M member shown as cut."""
    d["hybrid"]["families"]["cmpLowM"] = {"template": "approx_qft", "t": 85}


def _mut_member_census(d):
    """The selection, block and families say low at 84; the IR and census cut it at 85."""
    for x in (d["submitted_hybrid_approx_ct"], d["hybrid"]["approx_ct"]):
        x["low"]["t"] = 84
    d["hybrid"]["families"]["cmpLow"]["t"] = 84


def _mut_member_leading(d):
    d["submitted_hybrid_approx_ct"]["wide"] = {"cut": "leading_bit", "t": 40}


def _mut_v1_schema(d):
    d["submitted_hybrid_approx_ct"] = {"schema": "forshor.hybrid-approx-ct/v1", "t1": 85, "t2": 85, "t5": 85}


def _mut_route_a(d):
    d[hc.SCALED_ROUTE_KEY] = "A"


def _mut_route_without_catalytic(d):
    d[hc.SCALED_ROUTE_KEY] = "B-Y"


def _mut_timeline(d):
    d["hybrid"]["timeline"] = {"terms": {k: 0 for k in hc.TERM_ORDER}}


def _mut_split_record(d):
    d["hybrid"]["balanced_sites_2048"][0]["split_taken"] = False


def _mut_readout(d):
    d["hybrid"]["readout"] = {"coherent": "semiclassical", "semiclassical": "coherent"}[d["hybrid"]["readout"]]


def _mut_retained(d):
    t = next(t for t in d["ir"]["templates"] if t["name"] == "naive_leaf")
    t["provenance"] = t.get("provenance", "")
    t["wParams"] = list(reversed(t["wParams"]))


def _mut_entry(d):
    d["hybrid"]["ir"]["entry"] = "hybrid_core"


MUTATIONS = [
    ("B", _mut_convention_v, "R:hybrid-even-convention"), ("D", _mut_convention_n, "R:hybrid-even-convention"),
    ("B", _mut_p3_balanced, "R:hybrid-census"), ("B", _mut_p4_twice, "R:hybrid-census"),
    ("A", _mut_caps, "R:hybrid-census"), ("C", _mut_slot_by_width, "R:hybrid-census"),
    ("A", _mut_scaled_dropped, "R:hybrid-census"),
    ("B", _mut_pools, "R:hybrid-pools"), ("D", _mut_pools, "R:hybrid-pools"),
    ("B", _mut_extra_template, "R:hybrid-ir"), ("A", _mut_signature, "R:hybrid-ir"), ("C", _mut_entry, "R:hybrid-ir"),
    ("B", _mut_primitive, "R:exclusive"), ("A", _mut_primitive, "R:exclusive"),
    ("B", _mut_comparator_value, "R:hybrid-comparator"), ("A", _mut_comparator_value, "R:hybrid-comparator"),
    ("C", _mut_approx_selection, "R:hybrid-approx-ct"), ("D", _mut_approx_selection, "R:hybrid-approx-ct"),
    ("C", _mut_approx_both, "R:hybrid-census"), ("E", _mut_approx_both, "R:hybrid-census"),
    ("B", _mut_member_cut, "R:hybrid-approx-ct"), ("E", _mut_member_cut, "R:hybrid-approx-ct"),
    ("F", _mut_member_family, "R:hybrid-approx-ct"), ("G", _mut_member_family, "R:hybrid-approx-ct"),
    ("F", _mut_scaled_cut, "R:hybrid-approx-ct"), ("H", _mut_scaled_cut, "R:hybrid-approx-ct"),
    ("F", _mut_member_census, "R:hybrid-census"), ("G", _mut_member_census, "R:hybrid-census"),
    ("E", _mut_member_leading, "R:hybrid-approx-ct"), ("C", _mut_v1_schema, "R:hybrid-approx-ct"),
    ("B", _mut_route_a, "R:cmp-scaled-route"), ("E", _mut_route_a, "R:cmp-scaled-route"),
    ("B", _mut_route_without_catalytic, "R:cmp-route-without-catalytic"),
    ("A", _mut_route_without_catalytic, "R:cmp-route-without-catalytic"),
    ("B", _mut_timeline, "R:hybrid-timeline"), ("D", _mut_timeline, "R:hybrid-timeline"),
    ("B", _mut_split_record, "R:hybrid-balanced"), ("A", _mut_split_record, "R:hybrid-balanced"),
    ("B", _mut_readout, "R:hybrid-readout"), ("D", _mut_readout, "R:hybrid-readout"),
    ("A", _mut_retained, "R:hybrid-retained"), ("D", _mut_retained, "R:hybrid-retained"),
]


@pytest.mark.slow
@pytest.mark.parametrize("key,mutate,cls", MUTATIONS, ids=[f"{k}-{m.__name__[5:]}" for k, m, _ in MUTATIONS])
def test_a_mutated_export_is_refused_by_name(key, mutate, cls):
    """Each mutation stands for a producer fault (named in its docstring or by its name); the positive control is
    `test_every_recorded_export_binds_and_equals_the_closed_form`. Production change that would fail this: dropping the
    corresponding check from `bind_compiled_hybrid`."""
    d = S.doc(key)
    mutate(d)
    refused(d, cls)


TREE_PRINTS = S.DATA.parents[2] / "tree_route" / "tests" / "prints"
#: sha256 of this module as published in every `fullRun.hybrid` block (`comparator_overlay.component_rules()["census"]`).
#: Changing the module changes every published hybrid panel, so a change here is a re-publication, never a drive-by fix.
CENSUS_SHA256 = "f9ef7e03ed44a094618bb1cd14ea0bd916ab2929a23bb947c4d85a1c33611271"


def tree_lowerer(case):
    """The `lowerer` record of a hybrid block ForShor printed for a tree (`tree_route/tests/prints`)."""
    import gzip
    with gzip.open(TREE_PRINTS / f"{case}.print.json.gz") as f:
        return json.load(f)["hybrid"][hc.LOWERER_KEY]


def test_the_published_census_rule_is_unchanged():
    """Fails if this module's bytes move: its sha256 is every hybrid panel's `componentRules.census`."""
    import hashlib
    from pathlib import Path
    from export_v2 import comparator_overlay as co
    assert hashlib.sha256(Path(hc.__file__).read_bytes()).hexdigest() == CENSUS_SHA256
    assert co.component_rules()["census"] == CENSUS_SHA256


@pytest.mark.slow
@pytest.mark.parametrize("key, case", [("B", "hybrid-measured"), ("A", "hybrid-coherent")])
def test_a_band_policy_block_carrying_a_tree_lowerer_record_is_refused(key, case):
    """A band policy's hybrid theorems are read at the policy itself, so the block ForShor prints for it has no `lowerer`
    record; one copied from a tree's print is refused by name by the intake's binding, which the verifier route and the
    publisher both call (`intake_v2.bind_comparator`), before the census is bound. Production change that would fail
    this: reading the record only when a tree's provider is given, as the census binding does (the band case then
    passes). The plain block binds (`test_every_recorded_export_binds_and_equals_the_closed_form`), and a tree's block
    without the record is refused (`tree_route/tests/test_tree_publication.py`)."""
    import intake_v2
    d = S.doc(key)
    plain = intake_v2.bind_comparator(S.template_policy(), d, "source")
    assert plain is not None
    d["hybrid"][hc.LOWERER_KEY] = tree_lowerer(case)
    with pytest.raises(intake_v2.Refused) as caught:
        intake_v2.bind_comparator(S.template_policy(), d, "source")
    assert (caught.value.stage, caught.value.reason) == ("forshor", intake_v2.HYBRID_LOWERER_REFUSAL)
    assert intake_v2.HYBRID_LOWERER_KEY == hc.LOWERER_KEY


@pytest.mark.slow
def test_another_policy_is_refused():
    """The export's bands must be the priced policy's. Production change that would fail this: binding without the
    policy digest."""
    refused(S.doc("A"), "R:hybrid-policy", policy=S.sp2())


# --------------------------------------------------------------------------- ports at standardPolicy2 (Lean targets)


@pytest.mark.slow
def test_the_qubit_timeline_reproduces_the_lean_peaks():
    """Board route (exact widths): measured 4,789; coherent 8,884 at xW = 4096 (the Lean theorem) and 8,883 at the
    board's xW = 4095. Scan widths: balanced 4,957 / 9,052; unbalanced 5,553 / 9,648 (9,647 at 4095). Production change that
    would fail this: the base without the Step-4 helper (m5), the recycled control kept on the coherent route (e10), the
    scan width rule on the board (e5), or the QFT twiddles balanced (e12)."""
    ex, sc = S.lp_of(S.sp2("exact")), S.lp_of(S.sp2("scan"), "scan")
    m = hc.port_binding(ex, readout="measured")
    c = hc.port_binding(ex, readout="coherent")
    assert (m.qubits, c.qubits, m.peak_extra, m.base, c.base) == (4789, 8883, 390, 4399, 8493)
    assert hc.port_binding(ex, readout="coherent", xW=4096).qubits == 8884
    assert hc.port_binding(sc, readout="measured").qubits == 4957
    assert hc.port_binding(sc, readout="coherent", xW=4096).qubits == 9052
    um = hc.port_binding(sc, readout="measured", balanced=False)
    assert um.qubits == 5553 and um.terms == {"load": 1154, "qft1": 238, "qft2": 212, "subtract": 1149, "cmpWide": 205,
                                              "cmpCarry": 212, "site3": 2, "cmpAccum": 212, "site4Low": 1149,
                                              "cmpLowM": 238, "cmpLow": 238, "site4High": 0, "unload": 1149, "qft5": 238}
    assert hc.port_binding(sc, readout="coherent", balanced=False, xW=4096).qubits == 9648
    assert hc.port_binding(sc, readout="coherent", balanced=False).qubits == 9647
    assert hc.port_binding(ex, readout="measured", cutoffs=hc.Cutoffs(85, 85, 85)).qubits == 4789


@pytest.mark.slow
def test_pools_and_static_layout():
    """Pools (43008, 43007) at scan widths and (14336, 14335) at exact widths ; static 90,414 / 135,469 (scan,
    hybridStatic_standard_2048) and 33,070 / 49,453 (exact); P0's 4,402 with the LeafCapacity floor.
    Production change that would fail this: the static layout without dataTop / helper (e11) or without the floors."""
    sc, ex = S.lp_of(S.sp2("scan"), "scan"), S.lp_of(S.sp2("exact"))
    assert hc.pool_need(sc, 2048, 2347) == (43008, 43007) and hc.pool_need(ex, 2048, 2347) == (14336, 14335)
    assert hc.static_layout(sc, 2048, 2347, 43008, 43007)["total"] == 90414
    assert hc.static_layout(sc, 2048, 2347, 43008, 43007, xW=4096)["total"] == 135469
    assert hc.static_layout(sc, 2048, 2347, 43008, 43007, xW=4095)["total"] == 135469
    assert hc.static_layout(ex, 2048, 2347, 14336, 14335)["total"] == 33070
    assert hc.static_layout(ex, 2048, 2347, 14336, 14335, xW=4095)["total"] == 49453
    assert hc.static_layout(sc, 2048, 2153, *hc.pool_need(sc, 2048, 2153))["total"] == 90220
    assert hc.static_layout(sc, 2048, 2347, 1, 1)["total"] == 4402


@pytest.mark.slow
def test_selective_kick_hooks_enumerate_steps_2_and_4_after_the_balanced_expansion():
    """Root R2 and P4a/P4b are the kick rows (after the balanced expansion); R1, R5 and P3 are refused by name. Production
    change that would fail this: kicking Steps 1/5 or P3, or enumerating before the balanced split."""
    lp = S.lp_of(S.sp2("exact"))
    b = hc.port_binding(lp, readout="measured")
    inv = hc.selective_kick_inventory(lp, b.rows)
    assert [(k["slot"], k["tag"], k["perRound"]) for k in inv["kick"]] == [("subtract", "R2", 1), ("site4Low", "P4ab", 4)]
    assert all(p["site"] == "phase_product" and (p["xw"], p["zw"]) == (2348, 2348)
               for k in inv["kick"] for p in k["plainSites"])
    assert sorted(r["tag"] for r in inv["refused"]) == ["P3", "R1", "R5"]


# --------------------------------------------------------------------------- the intake's selection (field-draft §6)


def intake_selection(d):
    """The binding `intake_v2.compiled_comparator` hands over, written out for this document."""
    a = d.get(hc.APPROX_CT_KEY)
    qft = d.get(hc.FULL_RUN_KEY, {}).get("design", {}).get("qft")
    return {"comparator": "HRS-PP-hybrid", "readout": d["submitted_readout"],
            "approx_ct": None if a is None else {k: v for k, v in a.items() if k != "schema"},
            "scaled_route": d.get(hc.SCALED_ROUTE_KEY, "A"), "design": qft, "hybrid": d["hybrid"]}


def with_design(d, route=None, **qft):
    d[hc.FULL_RUN_KEY] = {"schema": "forshor.full-run-selection/v1",
                          "design": {"schema": "forshor.design-local/v1", "qft": qft}}
    if route:
        d[hc.SCALED_ROUTE_KEY] = route
    return d


@pytest.mark.slow
@pytest.mark.parametrize("key", ["A", "B", "C", "E", "F", "G", "H"])
def test_the_binding_takes_the_intakes_selection(key):
    """`bind_compiled_hybrid(..., selection=)` accepts the intake's binding when it is the document's own, and refuses one
    that is not. Production change that would fail this: ignoring `selection`, or a binding shape other than the intake's."""
    from export_v2 import comparator_overlay as co
    d = S.doc(key)
    b = co.bind_compiled_hybrid(S.template_policy(), d, verifier_pin=co.VERIFIER_PIN, lean_source=b"s",
                                selection=intake_selection(d))
    assert b.evidence["selection"]["approx_ct"] == intake_selection(d)["approx_ct"]
    for k, v in (("scaled_route", "B-Y"), ("readout", "coherent" if key in "BCEFH" else "semiclassical"),
                 ("approx_ct", {"t1": {"cut": "truncated", "t": 84}}), ("design", {"data": {"backend": "ross_selinger",
                                                                                           "target": "exact"}})):
        sel = dict(intake_selection(d), **{k: v})
        with pytest.raises(hc.HybridRefused) as e:
            co.bind_compiled_hybrid(S.template_policy(), d, verifier_pin=co.VERIFIER_PIN, lean_source=b"s", selection=sel)
        assert e.value.cls == "R:hybrid-selection" and k in str(e.value)


@pytest.mark.slow
@pytest.mark.parametrize("route,qubits", [(None, 11438), ("B-Y", 13788), ("B-ext", 12612), ("B-pp", 11440)])
def test_a_compiled_design_and_route_are_bound_and_priced(route, qubits):
    """`submitted_full_run` (comparator cat/exact) and `submitted_scaled_catalytic_route` (absent = A) travel with the bound
    census and decide the price; nothing may override them. Production change that would fail this: route A when B-* is
    printed, or a design read from anywhere but the document."""
    from export_v2 import comparator_overlay as co
    d = with_design(S.doc("B"), route, comparator={"backend": "catalytic", "target": "exact"})
    P, coh = S.template_policy(), S.coherent_of("template")
    p = co.price_run(P, coh, d, verifier_pin=co.VERIFIER_PIN, lean_source=b"s", selection=intake_selection(d))
    assert p["qubits"] == qubits and p["verdict"] == "A"
    assert p["families"]["comparator"]["members"][-1]["route"] == (route or "A")
    b = co.bind_compiled_hybrid(P, d, verifier_pin=co.VERIFIER_PIN, lean_source=b"s")
    with pytest.raises(co.ComparatorRefused) as e:
        co.project(P, coh, b, design={"data": {"backend": "ross_selinger", "target": "exact"}})
    assert e.value.cls == "R:hybrid-selection"


@pytest.mark.slow
@pytest.mark.parametrize("qft,cls", [({"scratch": {"backend": "ross_selinger", "target": "exact"}}, "R:cmp-scratch-family"),
                                     ({"comparator": {"backend": "catalytic", "target": "approximate", "max_error": "1e-4"}},
                                      "R:cmp-approx-inside"),
                                     ({"work": {"backend": "catalytic", "target": "exact"}}, "R:cmp-approx-stacked")])
@pytest.mark.parametrize("key", ["E"])
def test_a_compiled_design_the_overlay_refuses_is_refused_at_binding(qft, cls, key):
    """The intake's entry admits the compiled design at binding time. Production change that would fail this: deferring
    the admission to pricing (a refused design would bind)."""
    from export_v2 import comparator_overlay as co
    d = with_design(S.doc(key), None, **qft)
    with pytest.raises(co.ComparatorRefused) as e:
        co.bind_compiled_hybrid(S.template_policy(), d, verifier_pin=co.VERIFIER_PIN, lean_source=b"s")
    assert e.value.cls == cls


@pytest.mark.slow
def test_a_catalytic_comparator_on_cut_members_is_same_family_stacking():
    """The stacking rule on the comparator family: member cuts and a catalytic comparator QftChoice are two constructions of the
    same transforms (Lean's approxCTNotStacked); a data design beside member cuts is across families and binds (export H).
    Production change that would fail this: R-S checked on data/work only."""
    from export_v2 import comparator_overlay as co
    d = with_design(S.doc("F"), None, comparator={"backend": "catalytic", "target": "exact"})
    with pytest.raises(co.ComparatorRefused) as e:
        co.bind_compiled_hybrid(S.template_policy(), d, verifier_pin=co.VERIFIER_PIN, lean_source=b"s")
    assert e.value.cls == "R:cmp-approx-stacked"
    b = co.bind_compiled_hybrid(S.template_policy(), S.doc("H"), verifier_pin=co.VERIFIER_PIN, lean_source=b"s")
    assert b.evidence["verdict"] == "A"
