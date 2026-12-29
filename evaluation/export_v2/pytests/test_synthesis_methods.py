"""The synthesis methods of a full run (`fallback_overlay`, `synthesis_table`): fallback and mixed fallback priced by the
engine's KLMPP laws, direct by the pinned table of certified Ross-Selinger words, at every site.

Every test names the production change that would fail it. The fast tests need at most the engine's law module; the
`slow` ones price the template policy (`_hybrid_support`) on the measured reference route and beside the HRS-PP-hybrid
(recorded export B), at n = 2048, delta = 1e-2.
"""
from fractions import Fraction
import gzip
import hashlib
import json
import math
from pathlib import Path

import pytest

from export_v2 import expected_t, fallback_overlay as fo, synthesis_table as st

import _hybrid_support as S

DATA = Path(__file__).parent / "data"
SEL = "forshor.full-run-selection/v1"
BODY = "forshor.design-local/v1"
CAT = {"backend": "catalytic", "target": "approximate", "max_error": "25e-5"}
BAND = {"backend": "ross_selinger", "target": "approximate", "max_error": "25e-5"}


def selection(body):
    return {"schema": SEL, "design": {"schema": BODY, **body}}


def law(a, b, eps):
    """KLMPP 2023 Table 1 mean T at diamond 2 eps, transcribed independently of the engine's code."""
    return a * math.log2(1.0 / (2.0 * eps)) + b


# --------------------------------------------------------------------------- the pinned direct table
def test_the_pinned_table_is_the_direct_columns_of_the_final_merged_table():
    """Production change that would fail this: loading a table whose bytes or digests are not the pin's, keeping the other
    methods' sampled columns (they are not prices), a grid with a gap or an overlap at the seam of its two builds, or
    a table still marked provisional."""
    table = st.load_table()
    pin = st.load_pin()
    assert table["_fileSha256"] == pin["fileSha256"] == hashlib.sha256((st.DATA / pin["table"]).read_bytes()).hexdigest()
    assert table["sha256"] == pin["tableSha256"] and st.body_sha256(table) == pin["storedSha256"]
    assert pin["transforms"] == {"methods": ["direct"], "redactions": {f"parts.{i}.provenance.synthback_root": "$SYNTHBACK"
                                                                       for i in (0, 1)}}
    assert all(set(p["methods"]) == {"direct"} for p in table["points"]) and len(table["points"]) == 177
    assert pin["provisional"] is False and "provisionalReason" not in pin
    bits = [p["bits"] for p in table["points"]]
    assert bits == sorted(bits) and (bits[0], bits[-1]) == (12.0, 56.0)
    assert all(abs(b - a - 0.25) < 1e-3 for a, b in zip(bits, bits[1:])), "one quarter-bit grid, no gap, no overlap"
    assert [(p["bits"], p["points"]) for p in table["parts"]] == [([12.0, 44.0], 129), ([44.25, 56.0], 48)]
    assert [p["tableSha256"] for p in pin["parts"]] == [p["sha256"] for p in table["parts"]]
    assert pin["parts"][0]["tableSha256"] == "8e90ee74c165012000fe0b04061757a7a20124a4804a929a7990476b63385786"
    for part in table["parts"]:
        assert part["provenance"]["builder_sha256"] == pin["builderSha256"] and not part["provenance"]["synthback_dirty"]
        assert part["provenance"]["synthback_commit"] == pin["synthback"]
    assert table["salt"] == "f5-synthesis-table-v1" and st.monotonicity_breaches(table) == []


def test_a_table_that_is_not_the_pinned_one_is_refused(tmp_path):
    pin = st.load_pin()
    raw = json.loads((st.DATA / pin["table"]).read_text())
    raw["points"][0]["methods"]["direct"]["upper"] -= 1.0
    (tmp_path / pin["table"]).write_text(json.dumps(raw, sort_keys=True, indent=1) + "\n")
    (tmp_path / "pin.json").write_text(json.dumps(pin))
    with pytest.raises(st.TableRefused, match="R:synthesis-table"):
        st.load_table(tmp_path / "pin.json")


def test_the_lookup_is_the_next_finer_grid_point_and_refuses_beyond_the_grid():
    """Production change that would fail this: rounding eps_dia to the nearest point, which can be coarser, so the
    certified target would exceed the run's share."""
    table = st.load_table()
    for eps in (Fraction(1, 4096), Fraction(1, 5000), Fraction(1, 653897177700), Fraction(1, 2 ** 44),
                Fraction(1, 2 ** 50), Fraction(1, 2 ** 56)):
        grid, row = st.table_point(table, eps)
        assert grid <= eps and all(not (grid < Fraction(p["eps"]) <= eps) for p in table["points"])
    with pytest.raises(st.TableRefused, match="finer than"):
        st.table_point(table, Fraction(1, 2 ** 57))
    d = st.direct(Fraction(1, 10 ** 12))
    assert Fraction(d["gridEps"]) <= Fraction(d["epsDia"]) == Fraction(2, 10 ** 12)
    assert d["rate"] == d["upper"] == pytest.approx(d["mean"] + max(d["clt"], d["eb"]), rel=1e-12)


def test_the_direct_statistics_reproduce_the_pilot_reference_point():
    """The table's statistics, recomputed from the recorded pilot draws at eps = 1e-10: mean 102.31 +- 0.14 against the
    synthesis library's own 102.24 (the reproduction gate the table was built under). Production change that would fail
    this: a different summary rule than the one the table was built with."""
    g = json.loads(gzip.decompress((DATA / "synthesis_direct_pilot.json.gz").read_bytes()))
    vals = g["t_hi"]
    n = len(vals)
    mean = sum(vals) / n
    var = sum((v - mean) ** 2 for v in vals) / (n - 1)
    clt = 1.959963984540054 * math.sqrt(var / n)
    L = math.log(4.0 / 0.05)
    eb = math.sqrt(2.0 * var * L / n) + 7.0 * max(vals) * L / (3.0 * (n - 1))
    s = g["summary"]
    assert (mean, clt, eb) == (pytest.approx(s["mean"], rel=1e-12), pytest.approx(s["clt"], rel=1e-12),
                               pytest.approx(s["eb"], rel=1e-12))
    assert round(mean, 2) == 102.31 and round(clt, 2) == 0.14 and abs(mean - 102.24) <= clt


# --------------------------------------------------------------------------- the laws
def test_the_fallback_laws_are_the_engines():
    """Production change that would fail this: a second implementation, or a different eps convention, than the engine's
    `fair.fb_site_t` / `fair.mf_site_t` at the run's own tolerance eps (diamond 2 eps)."""
    for eps in (3.7e-13, 1e-9, 2.5e-6):
        assert fo.fallback_rate(eps) == pytest.approx(law(1.03, 5.75, eps), rel=1e-12)
        assert fo.mixed_fallback_rate(eps) == pytest.approx(law(0.53, 4.86, eps), rel=1e-12)
    rates = fo.method_rates(["fallback", "mixed_fallback", "direct", "ross_selinger"], Fraction(1, 10 ** 12))
    assert set(rates) == {"fallback", "mixed_fallback", "direct"}
    assert rates["fallback"]["kind"] == rates["mixed_fallback"]["kind"] == "law"
    assert rates["mixed_fallback"]["law"] == "0.53 log2(1/eps_dia) + 4.86" and rates["direct"]["kind"] == st.KIND


# --------------------------------------------------------------------------- the verifier's wire shape
#: The bodies `FullRunDesignTests.lean` §9b and `PolicyTests` pin, as the verifier serializes them.
LEAN_BODIES = {
    "global": ('{"qft":{},"schema":"forshor.design-local/v1","synthesis":{"global":"fallback"}}',
               {"global": "fallback"}),
    "family": ('{"qft":{"data":{"backend":"ross_selinger","rotation_backend":"mixed_fallback","target":"exact"}},'
               '"schema":"forshor.design-local/v1"}', {"data": "mixed_fallback"}),
    "steps": ('{"phase_product":{"step1":{"backend":"fallback"},"step5":{"backend":"ross_selinger"}},"qft":{},'
              '"schema":"forshor.design-local/v1","synthesis":{"global":"direct"}}',
              {"global": "direct", "step1": "fallback", "step5": "ross_selinger"}),
    "explicit-default": ('{"qft":{"data":{"rotation_backend":"ross_selinger"}},"schema":"forshor.design-local/v1"}', {}),
}


@pytest.mark.parametrize("name", sorted(LEAN_BODIES))
def test_the_verifiers_synthesis_bodies_split_to_the_methods_they_declare(name):
    """Production change that would fail this: a key read from another place than `FullRunDesign.jsonWithSynthesis`
    writes it, a label spelled differently from `RotationBackend.label`, or an all-default selection priced as a design."""
    text, expected = LEAN_BODIES[name]
    stripped, rotations = fo.split_rotations({"schema": SEL, "design": json.loads(text)})
    assert rotations == expected
    body = stripped["design"]
    assert "synthesis" not in body and "phase_product" not in body
    assert not any("rotation_backend" in v for v in body["qft"].values())


def test_every_hybrid_site_takes_every_method_its_steps_included():
    """The hybrid's sites take fallback, mixed fallback and direct: the comparator family, the global field, and the
    fields of Steps 1, 2 and 5, which beside the hybrid name the hybrid's own step products; a Step 4 method beside the
    hybrid is refused by name (the hybrid removes the work x scratch product it names). Production change that would
    fail this: refusing a method at any other of the hybrid's sites, or admitting the Step 4 one."""
    for m in ("fallback", "mixed_fallback", "direct"):
        _, rot = fo.split_rotations(selection({"qft": {"comparator": {"rotation_backend": m}}, "synthesis": {"global": m}}),
                                    hybrid=True)
        assert rot == {"comparator": m, "global": m}
        steps = ("step1", "step2", "step5")
        _, rot = fo.split_rotations(selection({"qft": {}, "phase_product": {s: {"backend": m} for s in steps}}),
                                    hybrid=True)
        assert rot == {s: m for s in steps}
        with pytest.raises(fo.FallbackRefused) as refused:
            fo.split_rotations(selection({"qft": {}, "phase_product": {"step4": {"backend": m}}}), hybrid=True)
        assert refused.value.cls == "R:cmp-step4-method"
        assert fo.split_rotations(selection({"qft": {}, "phase_product": {"step4": {"backend": m}}}))[1] == {"step4": m}
    assert "R:cmp-synthesis-step" not in fo.REFUSAL_CLASSES
    # an explicit Ross-Selinger step beside the hybrid is the default and is dropped
    assert fo.split_rotations(selection({"qft": {}, "phase_product": {"step2": {"backend": "ross_selinger"}}}),
                              hybrid=True)[1] == {}


@pytest.mark.parametrize("body,hybrid,cls", [
    ({"qft": {"exponent": {"rotation_backend": "mixed_fallback"}}}, False, "R:fallback-exponent"),
    ({"qft": {"work": {**CAT, "rotation_backend": "direct"}}}, False, "R:fallback-catalytic"),
    ({"qft": {"data": {"rotation_backend": "adaptive_b3"}}}, False, "R:fallback-value"),
    ({"qft": {}, "synthesis": {"global": "adaptiveB3"}}, False, "R:fallback-value"),
    ({"qft": {}, "synthesis": {"global": "fallback", "sites": {}}}, False, "R:synthesis-malformed"),
    ({"qft": {}, "phase_product": {"step2": {"backend": "fallback", "max_error": "1e-3"}}}, False, "R:synthesis-malformed"),
    ({"qft": {"scratch": {"rotation_backend": "direct"}}}, True, "R:cmp-scratch-family"),
])
def test_every_refusal_names_its_class(body, hybrid, cls):
    """No `adaptiveB3` alias: it is not a synthesis method. Production change that would fail this: pricing any of these
    as a default, or reading `adaptiveB3` as fallback."""
    with pytest.raises(fo.FallbackRefused) as refused:
        fo.split_rotations(selection(body), hybrid=hybrid)
    assert refused.value.cls == cls and cls in fo.REFUSAL_CLASSES


def test_a_construction_step_is_left_for_the_converter_that_owns_it():
    sel = selection({"qft": {"data": BAND}, "phase_product": {"step2": {"backend": "catalytic", "max_error": "1e-3"},
                                                              "step4": {"backend": "mixed_fallback"}}})
    stripped, rot = fo.split_rotations(sel)
    assert rot == {"step4": "mixed_fallback"}
    assert stripped["design"]["phase_product"] == {"step2": {"backend": "catalytic", "max_error": "1e-3"}}


def test_the_duplicate_key_is_the_resolved_methods():
    """Two spellings of one resolution are one result; an all-default selection is none. Production change that would
    fail this: a duplicate key built from the spelling, so one result could publish twice."""
    every = {s: "direct" for s in fo.REFERENCE_FAMILIES + fo.STEPS}
    assert fo.duplicate_key({"global": "direct"}) == {**every, "rest": "direct"}
    assert fo.duplicate_key({**every, "global": "direct"}) == fo.duplicate_key({"global": "direct"})
    assert fo.duplicate_key({"data": "fallback"}) != fo.duplicate_key({"data": "mixed_fallback"})
    assert fo.duplicate_key({}) is None and fo.duplicate_key({"data": "ross_selinger"}) is None
    assert set(fo.duplicate_key({"comparator": "direct"}, hybrid=True)) == {"data", "work", "comparator", *fo.STEPS, "rest"}


def test_terms_charge_the_ancilla_once_and_add_up():
    detail = {"tPerRotationRossSelinger": 100.0, "ruleSha256": "a" * 64,
              "sites": {"data": {"method": "direct", "rotations": 2, "tPerRotation": 90.0},
                        "step2": {"method": "fallback", "rotations": 3, "tPerRotation": 40.0},
                        "rest": {"method": "mixed_fallback", "rotations": 5, "tPerRotation": 20.0},
                        "work": {"method": "ross_selinger", "rotations": 7, "tPerRotation": 100.0}},
              "catalystPrep": {"method": "mixed_fallback", "rotations": 38, "deltaT": -10.0}}
    terms = fo.terms(detail)
    assert [t["scope"] for t in terms] == ["qft:data", "step:step2", "run:other-rotations", "catalyst:preparation"]
    assert [t["qubits"] for t in terms] == [0, 1, 0, 0]
    assert [t["method"] for t in terms] == ["rotation-direct", "rotation-fallback", "rotation-mixed-fallback",
                                            "rotation-mixed-fallback"]
    block = expected_t.compose({"T": 1000.0, "qubits": 7}, terms)
    assert block["T"] == 1000.0 - 20 - 180 - 400 - 10 and block["qubits"] == 8
    assert block["methods"] == ["rotation-direct", "rotation-fallback", "rotation-mixed-fallback"]


# --------------------------------------------------------------------------- the price (engine)
@pytest.fixture(scope="module")
def ref():
    return S.template_policy(), S.coherent_of("template")


@pytest.mark.slow
@pytest.mark.parametrize("method", ["fallback", "mixed_fallback", "direct"])
def test_a_global_method_reprices_every_rotation_of_the_reference_run(ref, method):
    """Production change that would fail this: a rotation left at the formula, a re-divided pool, a law at another eps
    convention, or the ancilla charged for a direct word."""
    from export_v2 import readout_overlay
    P, coh = ref
    out = fo.price_reference(P, coh, selection({"qft": {}, "synthesis": {"global": method}}))
    base = readout_overlay.project(P, coh)
    eps = base["eps"]
    rate = {"fallback": law(1.03, 5.75, eps), "mixed_fallback": law(0.53, 4.86, eps),
            "direct": st.direct(fo.exact_eps(base))["upper"]}[method]
    assert out["sites"] == {"rest": {"rotations": base["rotations"], "method": method,
                                     "construction": "every other rotation", "tPerRotation": pytest.approx(rate, rel=1e-12),
                                     "deltaT": pytest.approx(base["rotations"] * (rate - base["tPerRotation"]), rel=1e-12)}}
    assert out["tExpected"] == pytest.approx(base["T"] + base["rotations"] * (rate - base["tPerRotation"]), rel=1e-12)
    assert out["qubits"] == base["qubits"] + (method != "direct")
    assert out["tExpected"] < base["T"]


@pytest.mark.slow
def test_a_per_site_design_prices_each_site_by_its_own_method(ref):
    """Production change that would fail this: the global method overriding a per-site one, or a step read off another
    part of the census."""
    from export_v2 import readout_overlay
    P, coh = ref
    out = fo.price_reference(P, coh, selection({"qft": {"scratch": {"rotation_backend": "ross_selinger"}},
                                                "phase_product": {"step2": {"backend": "direct"}},
                                                "synthesis": {"global": "mixed_fallback"}}))
    base = readout_overlay.project(P, coh)
    w = coh["widths"]
    step2 = next(int(p["rotations"]) for p in coh["parts"] if p["site"] == "balanced_phase_product"
                 and (p["xw"], p["zw"]) == (w["workW"] + 1, w["yW"] + 2))
    scratch = next(int(p["rotations"]) for p in coh["parts"] if p["site"] == "qft" and p["xw"] == w["scratchW"])
    s = out["sites"]
    assert (s["step2"]["rotations"], s["step2"]["method"]) == (step2, "direct")
    assert (s["scratch"]["rotations"], s["scratch"]["method"], s["scratch"]["deltaT"]) == (scratch, "ross_selinger", 0.0)
    assert s["rest"]["rotations"] == base["rotations"] - step2 - scratch
    assert out["qubits"] == base["qubits"] + 1


@pytest.mark.slow
def test_a_rotation_fallback_design_prices_as_it_always_did(ref):
    """`{scratch: fallback}` is base + R_scratch (fb - rs) with one ancilla: the rotation-fallback price, unchanged."""
    from export_v2 import readout_overlay
    P, coh = ref
    out = fo.price_reference(P, coh, selection({"qft": {"scratch": {"rotation_backend": "fallback"}}}))
    base = readout_overlay.project(P, coh)
    w = coh["widths"]["scratchW"]
    rf = next(int(p["rotations"]) for p in coh["parts"] if p["site"] == "qft" and p["xw"] == w and p["zw"] == 0)
    assert out["tExpected"] == pytest.approx(base["T"] + rf * (law(1.03, 5.75, base["eps"]) - base["tPerRotation"]), rel=1e-12)
    assert out["fallbackRotations"] == rf and out["qubits"] == base["qubits"] + 1 and set(out["sites"]) == {"scratch"}


@pytest.mark.slow
def test_a_catalytic_design_with_a_global_method_prices_the_preparation_by_that_method(ref):
    """The catalyst's b - 3 preparation rotations take the global method at prep / (b - 3) each, plus 1 T; a catalytic
    family has no rotation of its own."""
    from export_v2 import readout_qft_overlay as rq
    P, coh = ref
    out = fo.price_reference(P, coh, selection({"qft": {f: CAT for f in ("data", "work", "scratch")},
                                                "synthesis": {"global": "mixed_fallback"}}))
    base = rq.project(P, coh, {f: CAT for f in ("data", "work", "scratch")})
    n = base["catalyst"]["prepRotations"]
    eps_prep = float(Fraction(base["catalyst"]["prepBudget"]) / n)
    assert out["catalystPrep"]["prepT"] == pytest.approx(n * law(0.53, 4.86, eps_prep) + 1.0, rel=1e-12)
    assert out["sites"]["rest"]["rotations"] == base["rotations"]


@pytest.mark.slow
@pytest.mark.parametrize("method", ["fallback", "mixed_fallback", "direct"])
def test_every_method_at_the_hybrids_sites(ref, method):
    """Ruling: the HRS-PP-hybrid's comparator sites take every method. The comparator family by its own field, the rest of
    the hybrid by the global one; the hybrid's own projection is bound exactly as recorded."""
    from export_v2 import comparator_overlay as co, hybrid_census as hc, readout_overlay
    P, coh = ref
    d = S.doc("B")
    d["submitted_full_run"] = selection({"qft": {"comparator": {"rotation_backend": method}},
                                         "synthesis": {"global": method}})
    out = fo.price_hybrid(P, coh, d, verifier_pin=readout_overlay.VERIFIER_PIN, lean_source=b"source")
    base = co.project(P, coh, hc.bind_compiled_hybrid(P, S.doc("B"), verifier_pin=readout_overlay.VERIFIER_PIN,
                                                      lean_source=b"source"))
    slots = hc.QFT_FAMILY_SLOTS["comparator"] + hc.QFT_FAMILY_SLOTS["cmpScaled"]
    rc = sum(base["rounds"] * r["perRound"] * r["rotations"] for r in base["census"] if r["slot"] in slots)
    assert out["sites"]["comparator"]["rotations"] == rc and out["sites"]["rest"]["rotations"] == base["rotations"] - rc
    rate = out["methods"][method]["rate"]
    assert out["tExpected"] == pytest.approx(base["T"] + base["rotations"] * (rate - base["tPerRotation"]), rel=1e-12)
    assert out["qubits"] == base["qubits"] + (method != "direct") and out["route"] == "hybrid-measured"


@pytest.mark.slow
def test_the_hybrids_own_steps_are_priced_off_its_census(ref):
    """Step 2 by fallback and Step 5 by mixed fallback beside the hybrid: each step's rotations are every round's
    rotations of its census slot (Step 2 subtracts, Step 5 unloads), priced by the law at the hybrid run's own eps; R
    is every rotation of the hybrid run, and the pool is divided once, as for every other site. Production change that
    would fail this: a step read off the reference multiplier's parts, another eps, or a re-divided pool."""
    from export_v2 import comparator_overlay as co, hybrid_census as hc, readout_overlay
    P, coh = ref
    d = S.doc("B")
    d["submitted_full_run"] = selection({"qft": {}, "phase_product": {"step2": {"backend": "fallback"},
                                                                      "step5": {"backend": "mixed_fallback"}}})
    out = fo.price_hybrid(P, coh, d, verifier_pin=readout_overlay.VERIFIER_PIN, lean_source=b"source")
    base = co.project(P, coh, hc.bind_compiled_hybrid(P, S.doc("B"), verifier_pin=readout_overlay.VERIFIER_PIN,
                                                      lean_source=b"source"))
    count = lambda slot: sum(base["rounds"] * r["perRound"] * r["rotations"] for r in base["census"] if r["slot"] == slot)
    eps = base["eps"]
    rate = {"step2": law(1.03, 5.75, eps), "step5": law(0.53, 4.86, eps)}
    assert set(out["sites"]) == {"step2", "step5"}
    for s, slot in (("step2", "subtract"), ("step5", "unload")):
        assert out["sites"][s]["rotations"] == count(slot) > 0
        assert out["sites"][s]["tPerRotation"] == pytest.approx(rate[s], rel=1e-12)
    assert out["tExpected"] == pytest.approx(base["T"] + sum(count(slot) * (rate[s] - base["tPerRotation"])
                                                             for s, slot in (("step2", "subtract"), ("step5", "unload"))),
                                             rel=1e-12)
    assert out["qubits"] == base["qubits"] + 1 and out["route"] == "hybrid-measured"
    assert eps == pytest.approx(float(fo.exact_eps(base)), rel=1e-12)
    # under a global method the steps are named sites and every other hybrid rotation is the rest
    d["submitted_full_run"]["design"]["synthesis"] = {"global": "direct"}
    out = fo.price_hybrid(P, coh, d, verifier_pin=readout_overlay.VERIFIER_PIN, lean_source=b"source")
    assert out["sites"]["rest"]["rotations"] == base["rotations"] - count("subtract") - count("unload")


@pytest.mark.slow
def test_no_synthesis_selection_leaves_every_view_byte_for_byte_alone(ref):
    from export_v2 import pricing
    P, _ = ref
    a = pricing.price_views(P, "t", "1e-2", ["pp", "full"], measured=True)
    b = pricing.price_views(P, "t", "1e-2", ["pp", "full"], measured=True, fallback=None)
    assert json.dumps(a, sort_keys=True, default=str) == json.dumps(b, sort_keys=True, default=str)
    assert "expected" not in a["full"]["full"] and "synthesis" not in a["full"]["full"]


@pytest.mark.slow
def test_the_published_blocks_state_what_the_expected_price_was_priced_with(ref):
    """`fullRun.synthesis` beside `fullRun.expected`: the methods (a law and its eps, or the table's n, mean, sd, upper and
    sha256), each site, the ancilla and the execution assumptions, mixed fallback's fresh draws among them."""
    from export_v2 import pricing
    P, _ = ref
    full = pricing.price_views(P, "t", "1e-2", ["full"], measured=True,
                               fallback={"global": "mixed_fallback", "step2": "direct"})["full"]["full"]
    e, sy = full["expected"], full["synthesis"]
    assert e["T"] == pytest.approx(e["baseT"] + sum(t["T"] for t in e["terms"]), rel=1e-12)
    assert sy["design"] == {"global": "mixed_fallback", "sites": {"step2": "direct"}}
    assert sy["methods"]["mixed_fallback"]["kind"] == "law" and sy["methods"]["direct"]["provisional"] is False
    assert {"n", "mean", "sd", "upper", "table_sha256"} <= set(sy["methods"]["direct"])
    assert sy["qubitsExtraUnproved"] == 1 and any("afresh at every site on every shot" in a for a in sy["assumptions"])


# Receipts matching the binary's `rotation_price` shape (R26):
# - at eps_op = 1/(2 * (2^80 - 1)): k = 80, BOUND = 4 * 79 + 10 = 326 (or at 1/2^81: k = 80, BOUND = 330);
# - at eps_op = 1/2^65 (in (56, 72] live table): k = 64, LIVE_TABLE = 266, rotation_table_sha256 = direct table.
RECEIPT_K64_LIVE = {"rotation_price": {
    "basis": "LIVE_TABLE", "k": 64, "t_per_rotation": "266/1", "eps": f"1/{1 << 65}",
    "rotation_table_sha256": "aa04a2c8ee0604229b38a554d3f49ebb711c1551b2f39a13926391287f4539ed"}}
RECEIPT_K79 = {"rotation_price": {
    "basis": "BOUND", "k": 79, "t_per_rotation": "326/1", "eps": f"1/{2 * ((1 << 79) - 1)}"}}


def test_direct_beyond_72_reads_receipt():
    """A target finer than the 56-bit table is priced from the binary receipt, checking eps/k match."""
    eps_79 = Fraction(1, 2 * ((1 << 79) - 1))
    d = st.direct(eps_79, RECEIPT_K79)
    assert d["rate"] == d["upper"] == 326.0 and d["basis"] == "BOUND" and d["k"] == 79
    assert d["receiptTableSha256"] is None
    assert fo.method_rates(["direct"], eps_79, RECEIPT_K79)["direct"]["rate"] == 326.0

    # (56, 72] live table receipt is also accepted and carries the direct table digest.
    eps_64 = Fraction(1, 1 << 65)
    d64 = st.direct(eps_64, RECEIPT_K64_LIVE)
    assert d64["rate"] == d64["upper"] == 266.0 and d64["basis"] == "LIVE_TABLE" and d64["k"] == 64
    assert d64["receiptTableSha256"] == RECEIPT_K64_LIVE["rotation_price"]["rotation_table_sha256"]

    # Inside the <= 56-bit table the receipt is not read.
    inside = st.direct(Fraction(1, 2 ** 40), RECEIPT_K79)
    assert inside["kind"] == st.KIND and "basis" not in inside


def test_direct_below_floor_and_missing_receipt_refused():
    eps_80 = Fraction(1, 2 ** 81)
    # Missing receipt or consumer-shaped rotation_price above the floor -> rotation_receipt_missing (fault).
    for missing in (None, {}, {"rotation_price": {"mode": "ross_selinger_fit", "rotations": "10"}}):
        with pytest.raises(st.TableRefused, match="rotation_receipt_missing"):
            st.direct(eps_80, missing)
        with pytest.raises(fo.FallbackRefused, match="fault: rotation_receipt_missing"):
            fo.method_rates(["direct"], eps_80, missing)
    # Mismatched k / eps -> rotation_receipt_missing (fault).
    with pytest.raises(st.TableRefused, match="rotation_receipt_missing"):
        st.direct(eps_80, RECEIPT_K79)
    # Below the 1e-60 floor or null t_per_rotation -> direct_below_floor (limit).
    for eps_bad, rec_bad in (
        (Fraction(1, 10 ** 61), None),
        (eps_80, {"rotation_price": {"basis": "BOUND", "k": None, "t_per_rotation": None}}),
    ):
        with pytest.raises(st.TableRefused, match="direct_below_floor"):
            st.direct(eps_bad, rec_bad)
        with pytest.raises(fo.FallbackRefused, match="limit: direct_below_floor"):
            fo.method_rates(["direct"], eps_bad, rec_bad)


def test_no_ext_table_copy():
    for module in (st, fo):
        assert not hasattr(module, "DIRECT_EXT_72_CERTIFIED")
        assert str(1 << 72) not in Path(module.__file__).read_text()
