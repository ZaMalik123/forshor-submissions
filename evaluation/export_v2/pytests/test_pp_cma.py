"""Tests of the worst-case-angle CMA leaf rule on the PhaseProduct board (`export_v2/pp_cma.py`), the derivation's own
tests ported with it, plus the prices its witness recorded. The pure tests need no engine; the rest read the row rule,
phase_overlay's choice and the frozen engine. The full-size checks are the derivation's witness (`pp_cma.WITNESS_*`).
"""
from __future__ import annotations

from fractions import Fraction
import json
import random
import sys
from pathlib import Path

import pytest

EVALUATION = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(EVALUATION)]

from export_v2 import pp_cma as cw  # noqa: E402


# --------------------------------------------------------------------------- pure: the closed forms


def test_closed_form_equals_the_direct_sum():
    for W in range(1, 80):
        for G in range(0, 80):
            assert cw.worst_rows_ands(5, W, G) == cw.worst_rows_ands_sum(5, W, G), (W, G)


def test_worst_K_has_the_even_digits():
    from export_v2.cma_leaf import naf
    for W in range(1, 30):
        for G in range(0, 20):
            K = cw.worst_K(W, G)
            assert 0 <= K < 1 << (W + G)
            assert naf(K) == list(cw.worst_rows(W, G))
            assert len(cw.worst_rows(W, G)) == cw.worst_rows_count(W, G)


def test_hand_values():
    """Worked by hand: (W, G) = (6, 2): rows at 0, 2, 4, 6 -> 4 + 4 + 2 + 0 = 10 (Lean's golden 1/3 vector is this K);
    (42, 16): 9 full rows of 40 plus 38 + 36 + ... + 2 = 380 -> 740."""
    assert cw.worst_rows_ands(4, 6, 2) == 10 and cw.worst_nu_lo(6, 2) == 1
    assert cw.worst_rows_ands(22, 42, 16) == 9 * 40 + 380 == 740
    assert cw.worst_rows_ands(22, 43, 15) == 8 * 41 + sum(range(40, 0, -2)) == 748
    assert cw.worst_error_units(22, 42, 16) == 2 ** 4 + 8
    assert cw.worst_error_units(22, 42, 22) == Fraction(1, 4) + 11
    assert cw.worst_rows_ands(1, 2, 7) == cw.worst_rows_ands(1, 1, 0) == 0


@pytest.mark.parametrize("bad", [(0, 5, 1), (3, 0, 1), (3, 5, -1), (3, 5.0, 1), (True, 5, 1)])
def test_bad_arguments_raise(bad):
    with pytest.raises(ValueError):
        cw.worst_rows_ands(*bad)


def test_limits():
    """W -> 64, G -> n: ands* grows with both (more, wider rows); units* falls with G to 1/4 + ceil(n/2) at G = n,
    the nu_lo term dominating, which is why the grid stops at G = n."""
    for G in range(0, 40):
        assert all(cw.worst_rows_ands(1, W + 1, G) > cw.worst_rows_ands(1, W, G) for W in range(3, 64))
    for W in range(3, 64):
        assert all(cw.worst_rows_ands(1, W, G + 1) >= cw.worst_rows_ands(1, W, G) for G in range(0, 60))
    for n in range(2, 40):
        assert cw.worst_error_units(n, 40, n) == Fraction(1, 4) + (n + 1) // 2
    # G = 0: no floored row, the error is the rounding of K alone
    assert cw.worst_error_units(20, 40, 0) == 2 ** 18 and cw.worst_nu_lo(40, 0) == 0


# --------------------------------------------------------------------------- (a) brute force on the production rule


def test_brute_force_production_rule_small():
    """Every K for W + G <= 12 through phase_overlay's own enumeration (`phase_rounds`). The witness runs W + G <= 18."""
    from export_v2.phase_rounds import _columns_exact, _grid_counts
    for F in range(1, 13):
        grid = [(F - G, G) for G in range(F)]
        best = [(0, 0)] * F
        for K in range(1 << F):
            got = _grid_counts(_columns_exact([2 * K], [1], F + 1, [F]), grid)
            best = [(max(a, b[0]), max(nu, b[1])) for (a, nu), b in zip(got, best)]
        for G in range(F):
            assert best[G] == (cw.worst_rows_ands(1, F - G, G), cw.worst_nu_lo(F - G, G)), (F - G, G)


def test_lean_golden_vectors_through_cma_leaf():
    """`CmaBound.lean`'s #guard vectors (tau, n, W, G) -> (ands, nuLo, units) reproduced by `cma_leaf.plan_rows` with the
    row rule, and each below the worst case."""
    from export_v2.cma_leaf import plan_rows
    golden = [(Fraction(1, 3), 4, 6, 2, 10, 1, 2), (Fraction(5, 7), 3, 5, 1, 3, 0, 1), (Fraction(1, 2), 2, 4, 0, 0, 0, 1),
              (Fraction(0), 4, 6, 2, 0, 0, 1), (Fraction(3, 8), 4, 5, 3, 1, 0, Fraction(1, 2)),
              (Fraction(11, 13), 6, 8, 4, 16, 2, 3), (Fraction(-1, 9), 5, 7, 2, 10, 1, 3),
              (Fraction(1099511627775, 1099511627776), 8, 10, 6, 0, 0, 1)]
    for tau, n, W, G, ands, nu, units in golden:
        rows = plan_rows(tau, n, W, G)
        a = sum(cw.row_ands(W, G, j) for j, _d in rows)
        v = sum(1 for j, _d in rows if j < G)
        assert (a, v, Fraction(2) ** (n - 2 - G) + v) == (ands, nu, units)
        assert a <= cw.worst_rows_ands(n, W, G) and units <= cw.worst_error_units(n, W, G)


def test_row_ands_is_the_circuits():
    from export_v2.cma_leaf import CmaRow
    for L in range(1, 70):
        assert sum(op[0] == "AND" for op in CmaRow(5, L, 0, 1).ops) == max(L - 2, 0)


# --------------------------------------------------------------------------- (c) random K at production sizes


def test_random_production_sizes():
    from export_v2.cma_leaf import naf
    rng = random.Random(1203)
    for _ in range(20000):
        W, G = rng.randint(32, 64), rng.randint(0, 200)
        K = rng.getrandbits(W + G)
        rows = [(j, d) for j, d in naf(K) if j - G < W]
        assert sum(cw.row_ands(W, G, j) for j, _ in rows) <= cw.worst_rows_ands(1, W, G)
        assert sum(1 for j, _ in rows if j < G) <= cw.worst_nu_lo(W, G)


# --------------------------------------------------------------------------- the choice mirrors phase_overlay's


def _kind(error):
    return "edge" if "grid edge" in str(error) else "allowance"


@pytest.mark.parametrize("shapes", [{(10, 10): 5625}, {(11, 11): 23034375}, {(10, 10): 3375, (11, 11): 750, (20, 20): 7}])
def test_single_shape_choice_is_phase_overlays(shapes):
    from export_v2 import phase_overlay as po
    rng = random.Random(str(shapes))
    for w_range in ((32, 64), (4, 64)):
        grid = cw.default_grid(max(a + b for a, b in shapes), w_range)
        totals = cw.worst_totals(shapes, grid)
        for _ in range(15):
            allowance = Fraction(rng.randint(1, 4999), 10 ** rng.choice((5, 6, 7)))
            try:
                m = cw.choose_wg_worst(shapes, allowance, grid=grid)
                mine = (m["W"], m["G"], m["ands"], m["units"], m["bound"])
            except cw.CmaWorstCaseRefused as error:
                mine = {"R:cma-grid-edge": "edge", "R:cma-allowance": "allowance"}[error.cls]
            try:
                t = po._choose("pp", totals, allowance, "x", grid)
                theirs = (t["W"], t["G"], t["ands"], t["units"], t["bound"])
            except po.PhaseOverlayRefused as error:
                theirs = _kind(error)
            assert mine == theirs, (w_range, allowance)


def test_per_shape_choice_is_phase_overlays():
    from export_v2 import phase_overlay as po
    shapes = {(10, 10): 3375, (11, 11): 750, (14, 14): 9}
    order = sorted(shapes, key=lambda s: (sum(s), s))
    rng = random.Random(7)
    for w_range in ((32, 64), (4, 64)):
        scs = [{"grid": cw.shape_grid(sum(s), w_range), "totals": cw.worst_totals({s: shapes[s]}, cw.shape_grid(sum(s), w_range))}
               for s in order]
        for _ in range(15):
            allowance = Fraction(rng.randint(1, 4999), 10 ** rng.choice((5, 6, 7)))
            try:
                m = cw.choose_shapes_worst(shapes, allowance, w_range=w_range)
                mine = (m["W"], m["Gs"], m["ands"], m["units"])
            except cw.CmaWorstCaseRefused as error:
                mine = {"R:cma-grid-edge": "edge", "R:cma-allowance": "allowance"}[error.cls]
            try:
                t = po.choose_shapes("pp", scs, allowance, "x")
                edge = t["W"] in w_range or any(G in (max(0, sum(s) - 2 - t["W"]), sum(s)) for s, G in zip(order, t["Gs"]))
                theirs = "edge" if edge else (t["W"], t["Gs"], t["ands"], t["units"])
            except po.PhaseOverlayRefused as error:
                theirs = _kind(error)
            assert mine == theirs, (w_range, allowance)


# --------------------------------------------------------------------------- the PhaseProduct-board price (pure)


def _inputs(shapes=None, rotations_fraction=Fraction(1, 2)):
    shapes = shapes or {(10, 10): 5625}
    return {"shapes": shapes, "rotationFraction": rotations_fraction, "deltaExact": Fraction(1, 100),
            "TBase": 16375488, "rotations": sum((a + b) * m for (a, b), m in shapes.items()),
            "leafCosts": {s: (1600 * (s[0] * s[1]) // 100, 1824 * (s[0] * s[1]) // 100) for s in shapes},
            "liveBase": 4096, "paths": [{"tablePeak": 712, "parentExtra": 110, "leafProducts": 2 * s[0],
                                         "leafHold": 4 * s[0] + 1} for s in shapes],
            "rate": lambda m, eps: 100.0, "prepT": lambda W, prep: 50.0 * (W - 3) + 1}


def test_price_ledger_and_formula():
    o = cw.price_from_inputs(_inputs(), "1e-3", w_range=(4, 64))
    led, p = o["ledger"], o["params"]
    assert all(isinstance(led[k], Fraction) for k in ("rounding", "prep", "rotations_eps", "total", "pool"))
    assert led["pool"] == Fraction(1, 200) and led["prep"] == Fraction(1, 2000) and led["rounding"] <= Fraction(1, 1000)
    assert led["total"] == led["rounding"] + led["prep"] <= led["pool"]
    W, G = p["W"], p["Gs"]["10x10"]
    assert p["ands"] == 5625 * cw.worst_rows_ands(20, W, G)
    assert o["rankedT"] == 16375488 + 5625 * (1600 - 1824) + 4 * p["ands"] + 50.0 * (W - 3) + 1
    assert o["qubits"] == 4096 + W + max(712, 110 + 20 + max(21, W - 2))
    assert o["tKind"] == "deterministic"


def test_rest_rotations_and_kind():
    shapes = {(10, 10): 100, (30, 30): 2}
    o = cw.price_from_inputs(_inputs(shapes), "1e-3", 24, "fallback", w_range=(4, 64))
    assert o["tKind"] == "expected" and o["T"]["restRotations"] == 120
    led = o["ledger"]
    assert led["rotations_eps"] == 120 * Fraction(led["eps"]) <= led["restBudget"]
    assert led["total"] <= led["pool"]
    # The T kind is the declaration's: `direct` (the pinned table's upper-95% mean) is expected too, a declared
    # Ross-Selinger rest is deterministic, and so is a leaf without max_leaf_bits.
    direct = cw.price_from_inputs(_inputs(shapes), "1e-3", 24, "direct", w_range=(4, 64))
    assert direct["tKind"] == "expected" and direct["qubits"] == o["qubits"] - 1        # no measured ancilla
    assert cw.price_from_inputs(_inputs(shapes), "1e-3", 24, "ross_selinger", w_range=(4, 64))["tKind"] == "deterministic"
    # with no wide leaf on this board the declared method still makes the T kind expected, and no ancilla is charged
    narrow = cw.price_from_inputs(_inputs(), "1e-3", 24, "fallback", w_range=(4, 64))
    plain = cw.price_from_inputs(_inputs(), "1e-3", 24, "ross_selinger", w_range=(4, 64))
    assert narrow["tKind"] == "expected" and (narrow["rankedT"], narrow["qubits"]) == (plain["rankedT"], plain["qubits"])


@pytest.mark.parametrize("args,cls", [
    (("1e-3", None, "fallback"), "R:cma-rest"),            # rest without max_leaf_bits (Lean's leafRest)
    (("1e-3", 24, "selective"), "R:cma-rest"),
    (("1e-3", 19, "ross_selinger"), "R:cma-no-catalytic-shape"),
    (("5e-3", None, "ross_selinger"), "R:cma-budget"),     # the whole pool
    (("0.001", None, "ross_selinger"), "R:cma-ceiling"),
    (("1e-3", 0, "ross_selinger"), "R:cma-cutoff"),
    (("1e-3", True, "ross_selinger"), "R:cma-cutoff"),
    (("1e-3", None, "ross_selinger"), "R:cma-grid-edge"),  # phase_overlay's W in [32, 64] on this board
])
def test_refusals_are_named(args, cls):
    with pytest.raises(cw.CmaWorstCaseRefused) as error:
        cw.price_from_inputs(_inputs(), *args, w_range=cw.W_RANGE)
    assert error.value.cls == cls and cls in cw.REFUSAL_CLASSES


def test_cutoff_above_every_shape_is_the_single_shape_rule_when_interior():
    a = cw.price_from_inputs(_inputs(), "1e-3", None, w_range=(4, 64))
    b = cw.price_from_inputs(_inputs(), "1e-3", 24, w_range=(4, 64))
    assert (a["rankedT"], a["params"]["W"], a["params"]["Gs"]) == (b["rankedT"], b["params"]["W"], b["params"]["Gs"])


# --------------------------------------------------------------------------- engine-backed


def test_the_board_has_its_own_grid():
    # Fails if the PhaseProduct board's W grid moves back to the full run's (every reference case would be refused).
    assert cw.PP_W_RANGE == (4, 64) and cw.W_RANGE == (32, 64) and cw.RULE == "pp-cma-worst-case-v1"
    o = cw.price_from_inputs(_inputs(), "1e-3")
    assert 4 < o["params"]["W"] < 64
    assert len(cw.WITNESS_CONFIG_HASH) == len(cw.WITNESS_SOURCE_SHA256) == 64


def test_the_block_is_the_results_contracts_shape():
    # Fails if the published parts carry a key or a value the contract's leaf records refuse (identifiers mapped to
    # numbers, exact ratios, short labels, or one level of lists and records of those).
    import re
    b = cw.block_of(cw.price_from_inputs(_inputs({(10, 10): 100, (30, 30): 2}), "1e-3", 24, "fallback"))
    assert set(b) == {"rankedT", "tKind", "rule", "qubits", "params", "ledger"} and len(b["rule"]) <= 200
    key = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,39}$")
    scalar = re.compile(r"^(0|[1-9][0-9]*)(/[1-9][0-9]*)?$|^[0-9]+e-[0-9]+$|^[A-Za-z][A-Za-z0-9_.:+-]{0,79}$")

    def is_scalar(v):
        return v is None or isinstance(v, (bool, int, float)) or (isinstance(v, str) and bool(scalar.match(v)))

    def is_record1(v):
        return isinstance(v, dict) and all(key.match(k) and (is_scalar(x) or (isinstance(x, list) and all(map(is_scalar, x))))
                                           for k, x in v.items())

    def is_value(v):
        return (is_scalar(v) or (isinstance(v, list) and (all(map(is_scalar, v)) or all(map(is_record1, v))))
                or is_record1(v))

    def ok(record, _depth):
        return isinstance(record, dict) and len(record) <= 64 and all(key.match(k) and is_value(v) for k, v in record.items())
    assert ok(b["params"], 0) and ok(b["ledger"], 0)
    assert all(Fraction(b["ledger"][k]) >= 0 for k in ("pool", "claimed", "rounding", "prep", "rotationsEps", "total"))
    assert Fraction(b["ledger"]["total"]) == sum(Fraction(b["ledger"][k]) for k in ("rounding", "prep", "rotationsEps"))
    assert [s["n"] for s in b["params"]["shapes"]] == [20, 60] and b["params"]["shapes"][1]["W"] is None


@pytest.fixture(scope="module")
def reference():
    import gzip
    from export_v2 import engine
    from intake_v2 import policy_from_document
    eng = engine.load()
    doc = json.loads(gzip.decompress((EVALUATION / "export_v2/pytests/data/readout_submitted_931bbf1.json.gz").read_bytes()))
    policy = policy_from_document(eng, doc["document"])
    exact = policy.with_widths("exact")
    return policy, exact, eng.fullalg.price_full(exact, 2048, 1e-2, detail=True)


@pytest.mark.slow
def test_dominance_step2_every_leaf(reference):
    """(b) on Step 2 at its recorded design (75e-5 -> (W, G) = (42, 16)): every leaf's Ands and units are below the
    worst case, and the leaves sum to phase_overlay's own totals."""
    from export_v2 import leaf_census, phase_overlay as po
    from export_v2.cma_leaf import plan_rows
    _policy, exact, coherent = reference
    c = leaf_census.leaf_census(exact, coherent, "step2")
    p = po.step_plan(exact, coherent, "step2", "75e-5", Fraction(75, 10 ** 5))
    W, G = p["W"], p["G"]
    assert (W, G) == (42, 16)
    sa = snu = 0
    for x in c.shared:
        rows = plan_rows(x.tau, x.lx + x.lz, W, G)
        a = sum(cw.row_ands(W, G, j) for j, _ in rows)
        nu = sum(1 for j, _ in rows if j < G)
        assert a <= cw.worst_rows_ands(22, W, G) and nu <= cw.worst_nu_lo(W, G)
        sa, snu = sa + x.mult * a, snu + x.mult * nu
    assert (sa * c.calls, snu * c.calls) == (p["ands"], p["nuLo"])
    w = cw.choose_wg_worst({(11, 11): c.leaves_per_call * c.calls}, Fraction(75, 10 ** 5))
    assert w["ands"] >= p["ands"]


@pytest.mark.slow
def test_pp_board_band_policy(reference):
    policy, _exact, _coherent = reference
    inp = cw.pp_board_inputs(policy, 1e-2)
    assert inp["shapes"] == {(10, 10): 5625} and inp["rotations"] == 112500
    with pytest.raises(cw.CmaWorstCaseRefused, match="R:cma-grid-edge"):
        cw.price_from_inputs(inp, "25e-5", w_range=cw.W_RANGE)
    o = cw.price_from_inputs(inp, "25e-5", w_range=(4, 64))
    assert o["ledger"]["total"] <= o["ledger"]["pool"] and o["tKind"] == "deterministic"
    rs = cw.price_rotations_from_inputs(inp, "ross_selinger")
    assert rs["rankedT"] == pytest.approx(inp["defaultT"], rel=1e-12)


#: The PhaseProduct-board prices the derivation's witness recorded (`ppBoard`), on the board's grid: (route, ceiling,
#: max_leaf_bits, rest) -> (rankedT, W, guards by shape, qubits). The T kind is the declaration's (`T_KIND_RULE`).
WITNESSED = {
    ("band", "25e-5", None, "ross_selinger"): (25241925.024268825, 32, {(10, 10): 14}, 4840),
    ("band", "25e-5", 24, "fallback"): (25241925.024268825, 32, {(10, 10): 14}, 4840),
    ("band", "1e-3", None, "ross_selinger"): (24251817.428775102, 30, {(10, 10): 14}, 4838),
    ("band", "1e-3", 24, "ross_selinger"): (24251817.428775102, 30, {(10, 10): 14}, 4838),
    ("tree", "25e-5", 24, "ross_selinger"): (28135489.49295171, 32, {(10, 10): 13, (11, 11): 15}, 6903),
    ("tree", "25e-5", 24, "fallback"): (28063801.450656913, 32, {(10, 10): 13, (11, 11): 15}, 6904),
    ("tree", "1e-3", 24, "ross_selinger"): (27421657.963735815, 30, {(10, 10): 13, (11, 11): 15}, 6901),
    ("tree", "1e-3", 24, "fallback"): (27348788.765168447, 30, {(10, 10): 13, (11, 11): 15}, 6902),
}


@pytest.mark.slow
def test_the_board_prices_are_the_witnessed_ones(reference):
    """Fails if the port moves any price, choice or qubit count the derivation's witness recorded."""
    from export_v2 import pp_provider
    from tree_route import starter
    policy, _exact, _coherent = reference
    inputs = {"band": cw.pp_board_inputs(policy, 1e-2),
              "tree": cw.pp_board_inputs(pp_provider.TreeProvider(starter.EXAMPLES["mixed"]()), 1e-2)}
    for (route, ceiling, k, rest), (T, W, gs, q) in WITNESSED.items():
        o = cw.price_from_inputs(inputs[route], ceiling, k, rest)
        assert (o["rankedT"], o["params"]["W"], o["qubits"]) == (T, W, q), (route, ceiling, k, rest)
        assert o["params"]["Gs"] == {f"{a}x{b}": g for (a, b), g in gs.items()}
        assert o["tKind"] == ("expected" if cw.expected_kind(k, rest) else "deterministic")
    # One guard for every shape up to the widest leaf (n = 1374) was refused on the board's earlier span
    # [n_max - 12, n_max] (its minimum on the lower edge); on [0, n_max + 64] it is interior and priced.
    for ceiling, (T, W, G, q) in {"25e-5": (416352740.606987, 37, 1351, 6908),
                                  "1e-3": (393472543.5531736, 35, 1351, 6906)}.items():
        o = cw.price_from_inputs(inputs["tree"], ceiling)
        assert (o["rankedT"], o["params"]["W"], set(o["params"]["Gs"].values()), o["qubits"]) == (T, W, {G}, q)
        assert 0 < G < 1374 + cw.PP_G_EXTRA


def test_the_boards_span_choice_is_the_lexicographic_minimum():
    """On the board's grid the single-shape choice is the lexicographic minimum of (sum ands*, W, G) within the
    ceiling, brute force, and only an upper-edge minimum is refused (W = 4 and G = 0 are floors). Fails if the span or
    the edge rule moves."""
    shapes = {(10, 10): 5625, (3, 4): 7}
    grid = cw.pp_grid(20)
    assert min(w for w, _ in grid) == 4 and max(w for w, _ in grid) == 64 and (4, 0) in grid and (64, 84) in grid
    for ceiling in ("25e-5", "1e-3", "1e-6"):
        c = cw._fraction_allowance(ceiling)
        totals = cw.worst_totals(shapes, grid)
        want = min(((a, W, G) for (W, G), (a, _nu, u) in totals.items() if cw.bound_of(u, W) <= c))
        got = cw.choose_wg_worst(shapes, ceiling, grid=grid, floors=True)
        assert (got["ands"], got["W"], got["G"]) == want
        assert got["W"] < 64 and got["G"] < 20 + cw.PP_G_EXTRA
