"""The CMA PhaseProduct leaf on the PhaseProduct board: the worst-case-angle rule (`RULE`).

The PhaseProduct board prices one generic 2048 x 2048 product: no leaf has an exact turn tau, so the CMA leaf's (W, G) is
chosen against the worst constant K any tau can produce. The rule and its proofs are a separate derivation; this module
is its port, with the arithmetic unchanged (every count an int, every error a Fraction; the method laws and the
preparation law are the engine's and return floats). The derivation's seeded witness passed on every gate, with config
hash `WITNESS_CONFIG_HASH` over the derived module of sha256 `WITNESS_SOURCE_SHA256`; `rule_fingerprint` hashes this
file, so the published `ruleSha256` moves with any edit here. The pure core needs only `fractions`; `pp_board_inputs`
reads the frozen engine.

THE LEAF (phase_overlay / cma_leaf / Shor.Cma, unchanged)
    F = W + G,  K = round_half_up(frac(tau) 2^F) mod 2^F,  NAF(K) = sum_j d_j 2^j,
    rows: the digits with j < F (j - G < W),  Ands of row j: a(j) = max(W - max(j - G, 0) - 2, 0),
    error units (2^-W turn): 2^(n-2-G) + nu_lo,  nu_lo = #rows with j < G   (Shor.cma_error_le).

THE WORST CASE (EXACT: a maximum over K in [0, 2^F), attained)
    rows*(W, G)   = ceil(F / 2)
    ands*(W, G)   = (floor(G/2) + 1) (W - 2) + Tail(W - 4 + (G mod 2))     for W >= 3, else 0,
                    Tail(v) = t v - t (t - 1), t = floor((v + 1) / 2)  (v + (v-2) + ... > 0; 0 for v <= 0)
    nu_lo*(W, G)  = ceil(G / 2)
    units*(n,W,G) = 2^(n-2-G) + ceil(G / 2)
  all four attained together by K* = sum_{0 <= 2i < F} 4^i (tau = K* / 2^F), so one adversarial angle maximises cost
  and error at once. ands* and rows* do not depend on n. units* is the maximum of the certified bound, and so an upper
  bound on the leaf's true error.

THE CHOICE ON THE PHASEPRODUCT BOARD (phase_overlay's orders, worst-case totals, the board's own W grid)
    without max_leaf_bits: lexicographic min of (sum ands*, W, G) over W in PP_W_RANGE, G in [n_max - 12, n_max] with
        2 PI_UP sum units* / 2^W <= ceiling; a minimum on the grid's edge is refused (R:cma-grid-edge);
    with max_leaf_bits = k: shapes with n <= k catalytic, one shared W in PP_W_RANGE, each shape its own G_s in
        [max(0, n_s - 2 - W), n_s], lexicographic min of (sum ands*, W, (G_s)); W or any G_s on its edge is refused.
  The board's grid (the full board's non-step span): W in [B_MIN = 4, 64], G in [0, n + 64] (G_s in
  [0, n_s + 64] per shape). A minimum on the upper edge (W = 64, or G at its top) is refused (R:cma-grid-edge); W = 4 and
  G = 0 are the construction's own floors, not truncations. The board's product has a few thousand leaves, so its
  cheapest W lies near 30, below the full run's step grid [32, 64]. The closed forms above do not depend on the grid.

THE POOL, DIVIDED ONCE (qft_overlay.price_design's rule for a catalytic step, the ceiling as the claim)
    pool = ROTATION_FRACTION delta;  0 < ceiling < pool (else R:cma-budget)
    prep = min(pool / 10, (pool - ceiling) / 2);  rest = pool - ceiling - prep
    eps  = rest / R_rest rounded down (R_rest = the rotation sites of shapes wider than k)
    ledger = rounding + prep + R_rest eps <= pool,  rounding = 2 PI_UP sum units* / 2^W <= ceiling

THE PRICE (phase_overlay's census patch on the board's own census)
    T = TBase + sum_cat leaves (T(SignedProduct) - T(board leaf product)) + 4 sum ands* + R_rest rate(rest, eps)
        + catalyst_prep_T(W, prep)
QUBITS (phase_overlay's QUBIT_RULE, uncontrolled, on primitive_overlay's standalone-serial layout, B2's basis)
    liveBase + W + max over root-to-leaf paths of max(tablePeak, parentExtra + leaf), leaf = n + max(2 lz + 1, W - 2)
    for a catalytic leaf, the native leafHold otherwise; + 1 measured ancilla when a channel method keeps rotations.

THE T KIND is read off the declaration, not off this board's leaves (`T_KIND_RULE`): expected exactly when max_leaf_bits
is declared and rest is a method other than Ross-Selinger (fallback, mixed fallback, or direct, priced from the pinned
table's upper-95% mean). The full board inherits the same declaration, and one declaration states one T kind on both
boards, also when wide leaves exist on one board only.
"""
from __future__ import annotations

from collections import Counter
from fractions import Fraction
import math
import re
from typing import Optional

RULE = "pp-cma-worst-case-v1"
#: The block's `rule` text: the rule's name and how its T kind is decided.
T_KIND_RULE = "T kind expected iff maxLeafBits is declared and rest is not ross_selinger"
#: The derivation's seeded witness (verdict PASS) and the module it was run over, of which this is the port.
WITNESS_CONFIG_HASH = "445d805cb9802ad94e52bc4062855a9228da9f291a1478a0b3f094b17ea108bb"
WITNESS_SOURCE_SHA256 = "20b063e6956cb94d36bec3c602d7ba313e3263821b1349933d873b7efb8f643b"
PI_UP = Fraction("3.14159265358979323846264338328")
#: phase_overlay's W grid (the full board's), and the PhaseProduct board's.
W_RANGE = (32, 64)
G_SPAN = 12
B_MIN = 4
PP_W_RANGE = (B_MIN, 64)
#: The board's G span beyond the leaf width.
PP_G_EXTRA = 64
METHODS = ("ross_selinger", "fallback", "mixed_fallback", "direct")
CHANNELS = ("fallback", "mixed_fallback")
MAX_ERROR_RE = re.compile(r"([0-9]+)e-([0-9]+)")
REFUSAL_CLASSES = ("R:cma-ceiling", "R:cma-cutoff", "R:cma-budget", "R:cma-rest", "R:cma-no-catalytic-shape",
                   "R:cma-allowance", "R:cma-grid-edge", "R:cma-catalyst", "R:cma-ledger", "R:cma-inputs")


def rule_fingerprint() -> str:
    from hashlib import sha256
    from pathlib import Path
    return sha256(Path(__file__).read_bytes()).hexdigest()


def expected_kind(max_leaf_bits, rest: str) -> bool:
    """`T_KIND_RULE`: the declaration's T kind."""
    return max_leaf_bits is not None and rest != "ross_selinger"


class CmaWorstCaseRefused(ValueError):
    """A request this rule will not price. The message starts with its class (`REFUSAL_CLASSES`)."""

    @property
    def cls(self) -> str:
        return str(self).split(": ", 1)[0]


def refuse(cls: str, why: str):
    raise CmaWorstCaseRefused(f"{cls}: {why}")


def need(condition, cls: str, why: str) -> None:
    if not condition:
        refuse(cls, why)


# ============================================================================ one leaf: the worst K


def row_ands(W: int, G: int, j: int) -> int:
    """Ands of the row at NAF position j: max(L - 2, 0), L = W - max(j - G, 0) (non-increasing in j)."""
    return max(W - max(j - G, 0) - 2, 0)


def worst_K(W: int, G: int) -> int:
    """K* = sum of 2^j over the even j < F = W + G: its NAF is +1 at every even position below F."""
    return sum(1 << j for j in range(0, W + G, 2))


def worst_rows(W: int, G: int) -> tuple:
    """The rows of K*: ((j, +1) for even j < W + G)."""
    return tuple((j, 1) for j in range(0, W + G, 2))


def worst_rows_count(W: int, G: int) -> int:
    """rows*(W, G) = ceil((W + G) / 2), the most nonzero NAF digits below position F."""
    return (W + G + 1) // 2


def _check(n, W, G):
    if not all(type(x) is int for x in (n, W, G)) or n < 1 or W < 1 or G < 0:
        raise ValueError(f"need integers n >= 1, W >= 1, G >= 0; got n={n!r}, W={W!r}, G={G!r}")


def _tail(v: int) -> int:
    """v + (v - 2) + ... over the positive terms: t v - t (t - 1), t = floor((v + 1) / 2); 0 for v <= 0."""
    if v <= 0:
        return 0
    t = (v + 1) // 2
    return t * v - t * (t - 1)


def worst_rows_ands(n: int, W: int, G: int) -> int:
    """max over K in [0, 2^(W+G)) of the leaf's row Ands (EXACT, attained at `worst_K`):

        ands*(W, G) = (floor(G/2) + 1) (W - 2) + Tail(W - 4 + (G mod 2))   (W >= 3; 0 for W <= 2).

    The floor(G/2) + 1 even positions j <= G are full-width rows (W - 2 Ands each); the even positions above G lose
    j - G wires each, starting at W - 4 (G even) or W - 3 (G odd) and falling by 2. n does not enter (a row's Ands
    depend on its slice width only); it is an argument to keep the signature of the error term."""
    _check(n, W, G)
    if W <= 2:
        return 0
    return (G // 2 + 1) * (W - 2) + _tail(W - 4 + G % 2)


def worst_rows_ands_sum(n: int, W: int, G: int) -> int:
    """The same maximum as a direct sum over K*'s rows (the second derivation `worst_rows_ands` is tested against)."""
    _check(n, W, G)
    return sum(row_ands(W, G, j) for j, _d in worst_rows(W, G))


def worst_nu_lo(W: int, G: int) -> int:
    """nu_lo*(W, G) = ceil(G / 2): the most non-adjacent positions below G (EXACT, attained at `worst_K`)."""
    return (G + 1) // 2


def worst_error_units(n: int, W: int, G: int) -> Fraction:
    """max over K of Shor.cma_error_le's bound, in units of 2^-W turn: 2^(n-2-G) + ceil(G/2) (EXACT as the maximum of
    the certified bound; an upper BOUND on the leaf's true error, which the certified bound already is)."""
    _check(n, W, G)
    return Fraction(2) ** (n - 2 - G) + worst_nu_lo(W, G)


def bound_of(units, W: int) -> Fraction:
    """Operator-norm bound of `units` (2^-W turn) of phase error: 2 PI_UP units / 2^W."""
    return 2 * PI_UP * Fraction(units) / (1 << W)


# ============================================================================ a set of leaves: totals and the choice


def _shape_counts(shapes) -> Counter:
    """{(lx, lz): leaves} from a mapping or an iterable of (lx, lz, leaves)."""
    out = Counter()
    items = shapes.items() if hasattr(shapes, "items") else (((lx, lz), m) for lx, lz, m in shapes)
    for (lx, lz), m in items:
        if not all(type(x) is int for x in (lx, lz, m)) or lx < 1 or lz < 1 or m < 1:
            raise ValueError(f"a leaf shape is (lx >= 1, lz >= 1) with a positive count; got {(lx, lz, m)!r}")
        out[(lx, lz)] += m
    if not out:
        raise ValueError("no leaf shape")
    return out


def default_grid(n_max: int, w_range=W_RANGE) -> list:
    """phase_overlay.default_grid: W in w_range, G in [max(n_max - 12, 0), n_max]."""
    return [(W, G) for W in range(w_range[0], w_range[1] + 1) for G in range(max(n_max - G_SPAN, 0), n_max + 1)]


def shape_grid(n: int, w_range=W_RANGE) -> list:
    """phase_overlay.shape_grid: W in w_range, G in [max(0, n - 2 - W), n] for each W."""
    return [(W, G) for W in range(w_range[0], w_range[1] + 1) for G in range(max(0, n - 2 - W), n + 1)]


def pp_grid(n_max: int) -> list:
    """The PhaseProduct board's grid: W in PP_W_RANGE, G in [0, n_max + PP_G_EXTRA]."""
    return [(W, G) for W in range(PP_W_RANGE[0], PP_W_RANGE[1] + 1) for G in range(0, n_max + PP_G_EXTRA + 1)]


def worst_totals(shapes, grid) -> dict:
    """{(W, G): (sum ands*, sum nu_lo*, sum units*)} over every leaf of `shapes`, one G for all: phase_overlay's
    `totals` with every leaf at its worst K."""
    sh = _shape_counts(shapes)
    leaves = sum(sh.values())
    out = {}
    for W, G in grid:
        a = leaves * worst_rows_ands(1, W, G)
        nu = leaves * worst_nu_lo(W, G)
        u = sum((m * worst_error_units(lx + lz, W, G) for (lx, lz), m in sh.items()), Fraction(0))
        out[(W, G)] = (a, nu, u)
    return out


def _fraction_allowance(allowance) -> Fraction:
    if isinstance(allowance, str):
        m = MAX_ERROR_RE.fullmatch(allowance)
        need(m is not None, "R:cma-ceiling", f"ceiling {allowance!r} is not the compiled form '<units>e-<scale>'")
        allowance = Fraction(int(m.group(1)), 10 ** int(m.group(2)))
    need(isinstance(allowance, (int, Fraction)) and not isinstance(allowance, bool), "R:cma-ceiling",
         f"ceiling {allowance!r} is not exact (a '<units>e-<scale>' string or a Fraction)")
    allowance = Fraction(allowance)
    need(0 < allowance < 1, "R:cma-ceiling", f"ceiling {allowance} is not an error allowance in (0, 1)")
    return allowance


def choose_wg_worst(shapes, allowance, max_error=None, *, grid=None, w_range=None, floors: Optional[bool] = None) -> dict:
    """phase_overlay._choose on worst-case totals: the lexicographic minimum of (sum ands*, W, G) over `grid` with
    2 PI_UP sum units* / 2^W <= allowance. By default the grid is the board's (`pp_grid(n_max)`) and only a minimum on
    its upper edge is refused (W = 4 and G = 0 are floors); `w_range` instead searches phase_overlay's step grid
    (`default_grid(n_max, w_range)`) with both edges refused. Refuses R:cma-allowance when nothing fits and
    R:cma-grid-edge on an edge. Returns {W, G, ands, nuLo, units, bound}."""
    sh = _shape_counts(shapes)
    allowance = _fraction_allowance(allowance)
    label = max_error if max_error is not None else str(allowance)
    n_max = max(lx + lz for lx, lz in sh)
    if floors is None:
        floors = grid is None and w_range is None
    if grid is None:
        grid = pp_grid(n_max) if w_range is None else default_grid(n_max, w_range)
    grid = list(grid)
    best = None
    for (W, G), (ands, nu, units) in worst_totals(sh, grid).items():
        bound = bound_of(units, W)
        if bound <= allowance and (best is None or (ands, W, G) < best[0]):
            best = ((ands, W, G), nu, units, bound)
    need(best is not None, "R:cma-allowance",
         f"no W in [{min(w for w, _ in grid)}, {max(w for w, _ in grid)}] and guard G fits the ceiling {label!r} at the "
         f"worst angle; the leaf is refused, not priced")
    (ands, W, G), nu, units, bound = best
    ws, gs = [w for w, _ in grid], [g for _, g in grid]
    on_edge = (W == max(ws) or G == max(g for w, g in grid if w == W)) if floors else \
        (W in (min(ws), max(ws)) or G in (min(gs), max(gs)))
    need(not on_edge, "R:cma-grid-edge",
         f"the cheapest worst-case (W, G) = ({W}, {G}) within {label!r} lies on the edge of the grid W in "
         f"[{min(ws)}, {max(ws)}], G in [{min(gs)}, {max(gs)}] (grid edge; reported, not priced)")
    return {"W": W, "G": G, "ands": ands, "nuLo": nu, "units": units, "bound": bound}


def choose_shapes_worst(shapes, allowance, max_error=None, *, w_range=None, floors: Optional[bool] = None) -> dict:
    """phase_overlay.choose_shapes (+ shape_plan's edge checks) on worst-case totals: one shared W, each shape (in the
    order (n, lx, lz)) its own G_s, the lexicographic minimum of (sum ands*, W, (G_s)) within the allowance
    (`choose_shapes_exact`). By default each shape searches the board's grid `pp_grid(n_s)` and only a minimum on the
    upper edge is refused (`floors`); `w_range` instead searches phase_overlay's `shape_grid(n_s, w_range)` with both
    edges refused. Returns {W, Gs, shapes, ands, nuLo, units, bound}."""
    if floors is None:
        floors = w_range is None
    w_range = W_RANGE if w_range is None else w_range
    sh = _shape_counts(shapes)
    allowance = _fraction_allowance(allowance)
    label = max_error if max_error is not None else str(allowance)
    order = sorted(sh, key=lambda s: (s[0] + s[1], s[0], s[1]))
    grids = [pp_grid(lx + lz) if floors else shape_grid(lx + lz, w_range) for lx, lz in order]
    scs = [{"grid": g, "totals": worst_totals({s: sh[s]}, g)} for s, g in zip(order, grids)]
    ch = choose_shapes_exact(label, scs, allowance, label,
                             lambda ok, why: need(ok, "R:cma-allowance", why.replace("max_error", "the ceiling")))
    W, gs, ws = ch["W"], ch["Gs"], sorted({w for w, _ in grids[0]})
    need(W != ws[-1] and (floors or W != ws[0]), "R:cma-grid-edge",
         f"the cheapest worst-case W = {W} within {label!r} lies on the edge of the grid W in [{ws[0]}, {ws[-1]}] "
         f"(grid edge; reported, not priced)")
    for (lx, lz), G, grid in zip(order, gs, grids):
        g_at = [g for w, g in grid if w == W]
        lo, hi = min(g_at), max(g_at)
        need(G != hi and (floors or G != lo), "R:cma-grid-edge",
             f"shape {lx}x{lz}'s cheapest worst-case guard G = {G} (W = {W}) within {label!r} lies on the edge of its "
             f"grid G in [{lo}, {hi}] (grid edge; reported, not priced)")
    return {"W": W, "Gs": gs, "shapes": order, "ands": ch["ands"], "nuLo": ch["nuLo"], "units": ch["units"],
            "bound": ch["bound"]}


def _pareto(points):
    """The (units, Ands) points not dominated in both, by units ascending (Ands strictly falling)."""
    out = []
    for u, a in sorted(points):
        if not out or a < out[-1][1]:
            out.append((u, a))
    return out


def choose_shapes_exact(label, scs, allowance, max_error, need_):
    """`phase_overlay.choose_shapes`' answer -- the lexicographic minimum of (sum Ands, W, (G_s)) over one shared W and each
    shape's own G_s, within the allowance -- computed exactly in two steps per W instead of one merge over every tie:

      1. the least Ands at W: backward Pareto fronts F_i of (units, Ands) over the shapes i.. (units as integers: their
         denominators are powers of two), so min Ands(i, C) = the front's last point with units <= C;
      2. the lexicographically least (G_s) among the choices that attain it: shape by shape, the least G_s whose option
         still leaves a completion of exactly that least Ands within the remaining units (an exact test, by step 1's
         fronts), which is the lexicographic minimum because each test is exact.

    Across W the triple (Ands, W, (G_s)) is compared as the merge compares it. Equal to `phase_overlay.choose_shapes` on
    every input (tested), without its merge's growth on tied choices. `scs` = [{"grid", "totals"}] in shape order; `need_`
    (condition, message) refuses. Pure: fractions, math and bisect only."""
    import bisect
    ws = sorted({W for W, _ in scs[0]["grid"]})
    for sc in scs:
        need_(sorted({W for W, _ in sc["grid"]}) == ws, "the shapes' W ranges differ")
    den = 1
    for sc in scs:
        for _a, _nu, u in sc["totals"].values():
            den = den * Fraction(u).denominator // math.gcd(den, Fraction(u).denominator)
    opts = [{W: [] for W in ws} for _ in scs]
    for i, sc in enumerate(scs):
        for (W, G), (a, nu, u) in sc["totals"].items():
            opts[i][W].append((G, a, int(Fraction(u) * den), nu))
    best = None
    k = len(scs)
    for W in ws:
        cap = int(allowance * (1 << W) * den / (2 * PI_UP))       # u <= cap * den  iff  u_int <= floor(cap * den)
        per = [sorted(o[W]) for o in opts]
        fronts = [None] * (k + 1)
        fronts[k] = [(0, 0)]
        for i in range(k - 1, -1, -1):
            own = _pareto([(u, a) for _G, a, u, _nu in per[i]])
            fronts[i] = _pareto([(u + fu, a + fa) for u, a in own for fu, fa in fronts[i + 1] if u + fu <= cap])
            if not fronts[i]:
                break
        if not fronts[0]:
            continue
        keys = [[u for u, _a in f] if f else [] for f in fronts]

        def least(i, c):
            j = bisect.bisect_right(keys[i], c) - 1
            return None if j < 0 else fronts[i][j][1]

        target = least(0, cap)
        if target is None or (best is not None and target >= best[0]):
            continue
        gs, nu_total, used, got = [], 0, 0, 0
        for i in range(k):
            for G, a, u, nu in per[i]:                            # G ascending
                rest = least(i + 1, cap - used - u)
                if rest is not None and got + a + rest == target:
                    gs.append(G)
                    nu_total += nu
                    used += u
                    got += a
                    break
            else:
                raise ValueError(f"{label}: the per-shape choice lost its minimum at W = {W}")
        best = (target, W, tuple(gs), nu_total)
    need_(best is not None, f"no gradient width W in [{ws[0]}, {ws[-1]}] and guards G_s fit its max_error {max_error!r}; "
                            "the allowance is too small and the group is refused, not priced")
    ands, W, gs, nu = best
    units = sum((sc["totals"][(W, G)][2] for sc, G in zip(scs, gs)), Fraction(0))
    return {"W": W, "Gs": gs, "ands": ands, "nuLo": nu, "units": units, "bound": 2 * PI_UP * units / (1 << W)}


def leaf_qubits(lx: int, lz: int, W: int, controlled: bool = False) -> int:
    """phase_overlay.QUBIT_RULE: n + max(2 lz + 1, q + W - 2), q = n when controlled. K-independent: it already charges
    a full-width row's W - 2 carries, which K* has (its row j = 0)."""
    n = lx + lz
    return n + max(2 * lz + 1, (n if controlled else 0) + W - 2)


def lower_float(x: Fraction) -> float:
    """The largest float <= x (qft_overlay._lower_float)."""
    f = float(x)
    return f if Fraction(f) <= x else math.nextafter(f, -math.inf)


def divide(pool: Fraction, ceiling: Fraction, rest_rotations: int) -> dict:
    """The one division of the board's pool: the ceiling claimed, the catalyst's preparation, the rest to rotations.

        prep = min(pool / 10, (pool - ceiling) / 2),  rest = pool - ceiling - prep,  eps = rest / R_rest (rounded down)."""
    need(0 < ceiling < pool, "R:cma-budget",
         f"the ceiling {float(ceiling)!r} leaves no budget in the PhaseProduct board's pool {float(pool)!r}")
    prep = min(pool / 10, (pool - ceiling) / 2)
    rest = pool - ceiling - prep
    eps = lower_float(rest / rest_rotations) if rest_rotations else None
    return {"pool": pool, "claimed": ceiling, "prep": prep, "rest": rest, "eps": eps}


def price_from_inputs(inputs: dict, ceiling, max_leaf_bits=None, rest: str = "ross_selinger", *,
                      w_range=PP_W_RANGE) -> dict:
    """The worst-case CMA price of one PhaseProduct-board product from `pp_board_inputs`' census (see the module
    docstring for every formula). Pure: the engine enters only through `inputs["rate"]` and `inputs["prepT"]`."""
    need(rest in METHODS, "R:cma-rest", f"rest {rest!r} is not one of {METHODS}")
    need(max_leaf_bits is not None or rest == "ross_selinger", "R:cma-rest",
         f"rest {rest!r} without max_leaf_bits: rest names the method of the leaves wider than max_leaf_bits")
    need(max_leaf_bits is None or (type(max_leaf_bits) is int and max_leaf_bits >= 1), "R:cma-cutoff",
         f"max_leaf_bits {max_leaf_bits!r} is not a positive integer leaf width")
    label = ceiling if isinstance(ceiling, str) else str(ceiling)
    c = _fraction_allowance(ceiling)
    shapes = _shape_counts(inputs["shapes"])
    cat = {s: m for s, m in shapes.items() if max_leaf_bits is None or s[0] + s[1] <= max_leaf_bits}
    rot = {s: m for s, m in shapes.items() if s not in cat}
    need(cat, "R:cma-no-catalytic-shape",
         f"max_leaf_bits {max_leaf_bits} leaves no catalytic leaf shape (the narrowest is "
         f"n = {min(lx + lz for lx, lz in shapes)}); refused, as phase_overlay.shape_plan refuses it")
    r_rest = sum((lx + lz) * m for (lx, lz), m in rot.items())
    pool = inputs["rotationFraction"] * inputs["deltaExact"]
    d = divide(pool, c, r_rest)
    # The board's own grid; another `w_range` is phase_overlay's step grid on that range, both edges refused (a seam
    # the tests use to show why the board has its own).
    step_grid = None if tuple(w_range) == PP_W_RANGE else w_range
    if max_leaf_bits is None:
        ch = choose_wg_worst(cat, c, label, w_range=step_grid)
        gs = {s: ch["G"] for s in cat}
        rule = "single-shape"
    else:
        ch = choose_shapes_worst(cat, c, label, w_range=step_grid)
        gs = dict(zip(ch["shapes"], ch["Gs"]))
        rule = "per-shape"
    W = ch["W"]
    need(ch["bound"] <= c, "R:cma-ledger", "the chosen worst-case bound exceeds the ceiling")
    need(W >= B_MIN and 0 < d["prep"] / (W - 3) < 1, "R:cma-catalyst",
         f"a gradient of W = {W} against a preparation budget {float(d['prep'])!r}")
    prep_t = float(inputs["prepT"](W, d["prep"]))
    rate = float(inputs["rate"](rest, d["eps"])) if r_rest else 0.0
    shell_delta, params = 0, []
    for s in sorted(shapes, key=lambda s: (s[0] + s[1], s[0], s[1])):
        lx, lz = s
        m, n = shapes[s], lx + lz
        if s in cat:
            G = gs[s]
            shell, board = inputs["leafCosts"][s]
            shell_delta += m * (shell - board)
            a1 = worst_rows_ands(n, W, G)
            params.append({"lx": lx, "lz": lz, "n": n, "leaves": m, "catalytic": True, "W": W, "G": G,
                           "rowsPerLeaf": worst_rows_count(W, G), "andsPerLeaf": a1, "ands": m * a1,
                           "nuLoPerLeaf": worst_nu_lo(W, G), "unitsPerLeaf": str(worst_error_units(n, W, G)),
                           "shellT": shell, "boardLeafT": board, "leafQubits": leaf_qubits(lx, lz, W)})
        else:
            params.append({"lx": lx, "lz": lz, "n": n, "leaves": m, "catalytic": False, "rotations": m * n})
    ands = sum(p["ands"] for p in params if p["catalytic"])
    need(ands == ch["ands"], "R:cma-ledger", "the per-shape Ands do not add up to the choice's")
    rows_t = 4 * ands
    rotations_eps = r_rest * Fraction(d["eps"]) if r_rest else Fraction(0)
    total_err = ch["bound"] + d["prep"] + rotations_eps
    need(total_err <= pool, "R:cma-ledger", f"the error ledger {float(total_err)!r} exceeds the pool {float(pool)!r}")
    T = inputs["TBase"] + shell_delta + rows_t + r_rest * rate + prep_t
    channel = bool(r_rest) and rest in CHANNELS               # a measured ancilla is in use
    expected = expected_kind(max_leaf_bits, rest)
    # The qubits: phase_overlay's leaf transient on primitive_overlay's serial layout, the gradient resident.
    peak = 0
    for p in inputs["paths"]:
        w = p["leafProducts"] // 2
        leaf = leaf_qubits(w, w, W) if (w, w) in cat else p["leafHold"]
        peak = max(peak, p["tablePeak"], p["parentExtra"] + leaf)
    qubits = inputs["liveBase"] + W + peak + (1 if channel else 0)
    return {"rule": RULE, "form": "cma", "choice": rule, "maxError": label, "maxLeafBits": max_leaf_bits, "rest": rest,
            "rankedT": T, "tKind": "expected" if expected else "deterministic",
            "T": {"TBase": inputs["TBase"], "shellDeltaT": shell_delta, "rowsT": rows_t, "restRotations": r_rest,
                  "restRate": rate, "restT": r_rest * rate, "prepT": prep_t},
            "params": {"W": W, "Gs": {f"{lx}x{lz}": G for (lx, lz), G in gs.items()}, "ands": ands,
                       "nuLo": ch["nuLo"], "units": str(ch["units"]), "shapes": params},
            "ledger": {"rounding": ch["bound"], "prep": d["prep"], "rotations_eps": rotations_eps, "total": total_err,
                       "pool": pool, "claimed": c, "restBudget": d["rest"], "eps": d["eps"]},
            "qubits": qubits}


def price_rotations_from_inputs(inputs: dict, method: str) -> dict:
    """The `rotations m` form on the same census: R rotations at eps = pool / R by m's law, the
    k -> 0 limit a cma leaf with no catalytic shape would have had."""
    need(method in METHODS, "R:cma-rest", f"method {method!r} is not one of {METHODS}")
    R = inputs["rotations"]
    pool = inputs["rotationFraction"] * inputs["deltaExact"]
    eps = lower_float(pool / R)
    rate = float(inputs["rate"](method, eps))
    expected = method != "ross_selinger"           # a rotations leaf's T is an expectation by every printed method
    return {"form": "rotations", "method": method, "rankedT": inputs["TBase"] + R * rate, "eps": eps, "rate": rate,
            "tKind": "expected" if expected else "deterministic"}


# ============================================================================ engine side (shapes, census, laws)


def _need_inputs(condition, why):
    need(condition, "R:cma-inputs", why)


def pp_board_inputs(policy_or_provider, delta, n: int = 2048, *, view=None) -> dict:
    """The PhaseProduct board's census of one n x n product, from the frozen engine: TBase and R (the board's own
    view for a band policy, `tree_overlay.price_pp` for a tree), the leaf shapes (`primitive_overlay._schedule` for a
    band policy, `tree_view.walk` for a tree), each shape's (T(SignedProduct) compute + uncompute, T(board leaf
    product)) from `phase_overlay._leaf_costs`, the standalone serial layout's paths, the method laws, the
    preparation law, and the default and catalyticB2 prices for comparison. Every census is cross-checked. `view` is the
    band policy's PhaseProduct view at this delta when the caller already priced it."""
    from . import engine, fallback_overlay as fo, phase_overlay as po, pp_provider, primitive_overlay as pr
    from .mapping import DELTA_VALUES

    eng = engine.load()
    fa = eng.fullalg
    from l2q_full.catalysis import spec

    keys = [k for k, v in DELTA_VALUES.items() if v == float(delta) or k == delta]
    _need_inputs(len(keys) == 1, f"delta {delta!r} is not one of the boards' deltas")
    key = keys[0]
    tree = isinstance(policy_or_provider, pp_provider.TreeProvider)
    if tree:
        from . import tree_overlay, tree_view
        prov = policy_or_provider
        priced = tree_overlay.price_pp(prov.raw, n, [DELTA_VALUES[key]])
        TBase, R = int(priced["t_without_rotations"]), int(priced["rotations"])
        default_T = priced["priced"][0]["T"]
        shapes = Counter((c[2], c[2]) for c in tree_view.walk(prov.raw, n)[1] if c[0] == "leaf")
        sched = pr._schedule(eng, prov, n)
        _need_inputs(sum(shapes.values()) == priced["leaf_calls"] == sched["leafCalls"],
                     "the tree's leaf calls disagree between its walk, its price and its schedule")
    else:
        from . import pricing
        if view is None:
            view = pricing.price_views(policy_or_provider, "cma worst case", key, ["pp"])["pp"]
        R = int(view["gate_counts"]["rotation"])
        TBase = int(view["t_breakdown"]["t_from_toffoli_class"])
        default_T = view["T"]
        _need_inputs(abs(TBase + R * view["t_breakdown"]["ts_per_rotation"] - default_T) <= 1e-9 * default_T,
                     "the view's T is not its base plus its rotations")
        sched = pr._schedule(eng, policy_or_provider.with_widths("exact"), n)
        _need_inputs((sched["leafCalls"], sched["leafWidth"]) == (view["leaf_calls"], view["leaf_width"]),
                     "the standalone layout disagrees with the priced ladder")
        shapes = Counter({(sched["leafWidth"], sched["leafWidth"]): sched["leafCalls"]})
        leaf_level = view["levels"][-1]
    _need_inputs(sum((lx + lz) * m for (lx, lz), m in shapes.items()) == R == sched["sites"],
                 "the leaf shapes' sites are not the board's rotations")

    def need_(c, why):
        _need_inputs(c, why)

    costs = {s: po._leaf_costs(s[0], s[1], False, need_) for s in shapes}
    if not tree:
        tpr = view["t_breakdown"]["ts_per_rotation"]
        (s, m), = shapes.items()
        _need_inputs(abs(leaf_level["T"] - leaf_level["rotations"] * tpr - m * costs[s][1]) <= 1e-6 * leaf_level["T"],
                     "the board's leaf level is not its leaves' product cost")
    _need_inputs(TBase >= sum(m * costs[s][1] for s, m in shapes.items()), "the leaves cost more than the board")

    def rate(method, eps):
        if method == "ross_selinger":
            return fa.sc.ts_per_rotation_eps(eps)
        if method == "fallback":
            return fo.fallback_rate(eps)
        if method == "mixed_fallback":
            return fo.mixed_fallback_rate(eps)
        from . import synthesis_table
        return synthesis_table.direct(eps)["rate"]

    exact = Fraction(key)
    b2_T, b2_q, b2 = pr._catalytic_b2(sched, exact)
    b2_prep = float(spec.catalyst_prep_T(b2["b"], float(Fraction(b2["prepUpper"]))))
    paths = sched.get("paths", [sched])
    return {"route": "tree" if tree else "policy", "delta": key, "deltaExact": exact,
            "rotationFraction": Fraction(str(eng.tcost.currency.ROTATION_FRACTION)), "TBase": TBase, "rotations": R,
            "shapes": dict(shapes), "leafCosts": costs, "liveBase": sched["liveBase"],
            "paths": [{k: p[k] for k in ("tablePeak", "parentExtra", "leafProducts", "leafHold")} for p in paths],
            "rate": rate, "prepT": lambda W, prep: spec.catalyst_prep_T(W, float(prep)),
            "defaultT": default_T, "defaultQubits": None if tree else view["qubits"],
            "b2": {"rankedT": b2_T + b2_prep, "b": b2["b"], "qubits": b2_q, "prepT": b2_prep,
                   "note": "primitive_overlay catalyticB2 with its preparation at catalyst_prep_T(b, half pool), the "
                           "allowance its attested words must fit"}}


def _ratio(x) -> str:
    return str(Fraction(x))


def block_of(priced: dict) -> dict:
    """`price_from_inputs`' result as the leaf block's parts (`pp_leaf_overlay`): rankedT, tKind, rule, qubits, params
    (W, the choice, the per-shape W/G/rows and the T terms) and the three-part ledger (rounding, preparation, the wide
    leaves' rotations) as exact ratio strings."""
    p, t, led = priced["params"], priced["T"], priced["ledger"]
    shapes = []
    for s in p["shapes"]:
        if s["catalytic"]:
            shapes.append({"n": s["n"], "lx": s["lx"], "lz": s["lz"], "leaves": s["leaves"], "catalytic": True,
                           "W": s["W"], "G": s["G"], "rows": s["rowsPerLeaf"], "andsPerLeaf": s["andsPerLeaf"],
                           "ands": s["ands"], "nuLoPerLeaf": s["nuLoPerLeaf"], "unitsPerLeaf": s["unitsPerLeaf"],
                           "shellT": s["shellT"], "boardLeafT": s["boardLeafT"], "leafQubits": s["leafQubits"]})
        else:
            shapes.append({"n": s["n"], "lx": s["lx"], "lz": s["lz"], "leaves": s["leaves"], "catalytic": False,
                           "W": None, "G": None, "rows": None, "rotations": s["rotations"]})
    eps = led["eps"]
    return {"rankedT": priced["rankedT"], "tKind": priced["tKind"], "rule": f"{RULE}: {T_KIND_RULE}",
            "qubits": priced["qubits"],
            "params": {"choice": priced["choice"], "W": p["W"], "ands": p["ands"], "nuLo": p["nuLo"],
                       "units": _ratio(p["units"]), "shapes": shapes, "TBase": t["TBase"], "shellDeltaT": t["shellDeltaT"],
                       "rowsT": t["rowsT"], "restRotations": t["restRotations"], "restRate": t["restRate"],
                       "restT": t["restT"], "prepT": t["prepT"], "wMin": PP_W_RANGE[0], "wMax": PP_W_RANGE[1],
                       "ruleSha256": f"sha256:{rule_fingerprint()}", "witnessConfig": f"sha256:{WITNESS_CONFIG_HASH}"},
            "ledger": {"pool": _ratio(led["pool"]), "claimed": _ratio(led["claimed"]), "rounding": _ratio(led["rounding"]),
                       "prep": _ratio(led["prep"]), "rotationsEps": _ratio(led["rotations_eps"]),
                       "restBudget": _ratio(led["restBudget"]), "total": _ratio(led["total"]),
                       "eps": None if eps is None else _ratio(eps), "closes": Fraction(led["total"]) <= Fraction(led["pool"])}}


def price_pp_cma(policy_or_provider, delta, ceiling, max_leaf_bits=None, rest="ross_selinger", *,
                 w_range=PP_W_RANGE, view=None) -> dict:
    """The worst-case CMA leaf on the PhaseProduct board, as the leaf block's parts (`block_of`):
    {rankedT, tKind, rule, qubits, params, ledger}. Refuses with `CmaWorstCaseRefused` (class first in the message).
    `ceiling` is the compiled `max_error` ('<units>e-<scale>') or an exact Fraction."""
    return block_of(price_from_inputs(pp_board_inputs(policy_or_provider, delta, view=view), ceiling, max_leaf_bits,
                                      rest, w_range=w_range))
