"""A declared PhaseProduct leaf (`submitted_phase_leaf`) on the full order-finding board, on the frozen coherent engine.

This module does not grant publication authority by itself, and it is NOT an epoch input (it lives in `export_v2` for
the reason `qft_overlay` does). It edits no other module: `phase_overlay`, `leaf_census`, `qft_overlay`,
`readout_overlay`, `fallback_overlay`, `comparator_overlay` and `full_board_primitive` are imported and reused, never
edited, so every price without a leaf keeps its bytes and its rule fingerprint.

THE LEAF AND ITS SITES
-----------------------------------------------------------------------------------------------------
The leaf (`forshor.phase-leaf/v1`) says how every PhaseProduct leaf phase of the run is realised:

  rotations m        synthesised rotations by method m (fallback, mixed fallback, direct)
  cma c [k] [r]      the CMA leaf (`phase_overlay`, `cma_leaf`): NAF rows of the leaf's exact turn added into the shared
                     phase-gradient register, at most c of error per site group; leaves wider than k bits keep their
                     rotations, priced by r
  uniform            catalyticB2: printed as the legacy `submitted_primitive` and priced by `full_board_primitive`
                     unchanged; this module refuses it (`R:leaf-uniform`)

Its SITES are the ones `full_board_primitive` names for catalyticB2. On the reference run: the Step 1/2/4/5 product
parts and every native QFT part (`PolicyQFT`: twiddle phase products and Hadamard leaves). On the HRS-PP-hybrid: the
census rows `qft`, `scaled_qft`, `approx_qft`, `(c)phase_product` and the balanced products, and the coherent exponent
IQFT. NOT sites: a designed QFT family, `leading_qft`, the hybrid's phase gradients and the feed-forward phases.

THE EFFECTIVE DESIGN (one method per site). A per-site field overrides the leaf at its site:
  * a step `submitted_full_run.phase_product.stepN` (a method, `ross_selinger` included, or a catalytic step);
  * a QFT family's `rotation_backend` (its native twiddles, or its band) and a designed family (its own construction).
The leaf takes every other leaf site. The global `synthesis` method, beside a leaf, takes only the rotations that are not
PhaseProduct leaves (the readout's feed-forward phases, a banded family's Draper rotations, the hybrid's phase gradients
and `leading_qft` phases) and the catalyst's b - 3 preparation rotations.

THE PRICE
-----------------------------------------------------------------------------------------------------
`rotations m`. The run's own projection (the coherent result, `qft`, `readout`, `readoutQft` or `hybrid`) has divided
the pool once over its R rotations at tolerance eps. Every method keeps eps (`fallback_overlay`'s rule: a channel at
diamond distance 2 eps, the direct table at the next finer point), so nothing is re-divided:

    tExpected = T + sum over scopes R_scope (rate(method_scope, eps) - tPerRotation) + (prep_new - prep_old)

the scopes being the leaf sites (method m), the overridden steps and named families (their methods) and the rest of the
run (the global method). T kind: expected.

`cma c k r`. One CMA site group per step (`phase_overlay.phase_plan`, exact tau from `leaf_census`, the step's own grid),
per native QFT family (every call of its QFT: each split v >= 2 of `PolicyQFT(w)` holds one twiddle
`phase_product(v//2 + 1, v - v//2 + 1)` at phi = 2 / 2^v, the IR's `qftPhi`, so a leaf of weight c has the exact turn
tau = frac(c / 2^v)), and beside the HRS-PP-hybrid per leaf census row: exact turns on its native `qft` rows and the
coherent exponent IQFT; the proved worst-case-angle bound (`pp_cma`) on its `scaled_qft`, `approx_qft` and product rows,
whose exact turns are not derived, labelled per class in `sites`. Non-step groups use `GROUP_GRID_RULE`, a span wide
enough that their minimum is interior. The ceiling c is ONE claim for the whole leaf, split over the catalytic groups by
their catalytic leaf occurrences (`group_allowances`), so every occurrence gets the same share of it; an
explicit catalytic step keeps its own max_error. A group whose every leaf is wider than k keeps its rotations (priced by
r). Then ONE division of the pool:

    claimed = QFT family allowances (+ the hybrid's b_CT and b_cmp) + catalytic step overrides + c
    prep    = min(pool / 10, (pool - claimed) / 2),   rest = pool - claimed - prep > 0
    eps     = rest / R' rounded down,                  R' = the rotations the CMA leaves leave
    T       = TBase' + R' ts_per_rotation_eps(eps) + catalyst_prep_T(b, prep)
    b       = max(the catalytic families' (or the hybrid's) register, every group's W)   (ONE register, prepared once)
    bounds  = sum family bounds + sum group bounds + prep + R' eps <= claimed + prep + R' eps <= pool

The leaves wider than k, the overridden and named scopes and the rest keep their rotations at that eps; their methods are
priced on top as above. T kind: deterministic unless a method term exists.

A rotations leaf beside the hybrid covers the hybrid's own Step 4 products: the leaf names PhaseProduct calls by kind,
while `R:cmp-step4-method` is a rule about the `step4` field (which names the scratch comparator's product, absent beside
the hybrid). An explicit Ross-Selinger step or family field beside a leaf is an override that keeps its site at the
run's rate (`leaf_scopes`).

THE LIFT (beside catalyticB2). `expected_with`: catalyticB2 beside a global synthesis method is priced, the method on the
rotations B2 does not kick, one division (B2's). Without a global method it is `full_board_primitive.expected_with`.

FAIL CLOSED. Every refusal is a `LeafRefused` (a `ValueError`) whose message starts with its class.
"""
from __future__ import annotations

from collections import Counter
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from . import engine, epoch, qft_overlay
from .canon import epoch_of
from .mapping import DELTA_VALUES, DESIGN_DELTA
from .phase_overlay import PI_UP

EPOCH = "ab1f8887b1b50e56"
RULE = "full-board-phase-leaf-v1"
SCHEMA = "forshor.phase-leaf-price/v1"
LEAF_SCHEMA = "forshor.phase-leaf/v1"
LEAF_KEY = "submitted_phase_leaf"
FORMS = ("rotations", "uniform", "cma")
STEPS = ("step1", "step2", "step4", "step5")
#: The reference run's QFT families with a native site; `exponent` only on the coherent run.
QFT_FAMILIES = ("data", "work", "scratch", "exponent")
#: The hybrid census rows whose rotations are leaf sites (`full_board_primitive.HYBRID_B2_TEMPLATES`).
HYBRID_PRODUCT_TEMPLATES = ("phase_product", "cphase_product", "balanced_phase_product", "balanced_cphase_product")
TWIDDLE_RULE = ("PolicyQFT(w): each split v >= 2 holds one twiddle phase_product(v//2 + 1, v - v//2 + 1) at phi = 2/2^v "
                "(qftPhi); a leaf of weight c (its product of Toom coefficients) has tau = frac(c / 2^v)")
GROUP_RULE = ("one CMA site group per step, per native QFT family (every call) and per hybrid leaf row; the leaf's "
              "max_error split over them by catalytic leaf occurrences")
POOL_RULE = ("claimed = QFT family allowances (+ b_CT + b_cmp) + catalytic step overrides + the leaf's max_error; prep = min(pool/10, "
             "(pool - claimed)/2); eps = (pool - claimed - prep) / R' rounded down")
GRADIENT_RULE = "one register b = max(catalytic families' k_max + 1, every CMA group's W), prepared once"
QUBIT_RULE = ("base + b + the timeline excess (each CMA group's phase gains n + max(2 lz + 1, q + W - 2)) + 1 measured "
              "ancilla when a fallback or mixed-fallback term exists")
ROTATIONS_LEDGER = "unchanged: every rotation keeps the base projection's tolerance eps; nothing is re-divided"
LEAF_SCOPE = "leaf:phase-product"
REST_SCOPE_WIDE = "leaf:wide"
NONLEAF = "nonleaf"
#: A per-shape step's evidence the step's own `phaseSteps` block publishes (`phase_overlay.block_of`); not restated.
SHAPE_EVIDENCE = ("leafShapes", "census", "openings", "perCall", "perCallNu", "roots", "constantsSha256", "root")


class LeafRefused(ValueError):
    """A leaf request this overlay will not price; never priced at the default."""

    @property
    def cls(self) -> str:
        return str(self).split(": ", 1)[0]


def refuse(cls: str, why: str):
    raise LeafRefused(f"{cls}: {why}")


def need(condition, cls: str, why: str) -> None:
    if not condition:
        refuse(cls, why)


def rule_fingerprint() -> str:
    return sha256(Path(__file__).read_bytes()).hexdigest()


def component_rules() -> Dict[str, str]:
    from . import (comparator_overlay, fallback_overlay, full_board_primitive, phase_overlay, readout_overlay,
                   readout_qft_overlay)
    return {"phase": phase_overlay.rule_fingerprint(), "qft": qft_overlay.rule_fingerprint(),
            "readout": readout_overlay.rule_fingerprint(), "readoutQft": readout_qft_overlay.rule_fingerprint(),
            "synthesis": fallback_overlay.rule_fingerprint(), "comparator": comparator_overlay.rule_fingerprint(),
            "primitive": full_board_primitive.rule_fingerprint()}


def _fa():
    return engine.load().fullalg


def _fo():
    from . import fallback_overlay
    return fallback_overlay


# ============================================================================ the leaf
def leaf_of(leaf) -> Dict[str, Any]:
    """The leaf as `{"form", "method"?, "maxError", "allowance", "maxLeafBits", "rest"}`, from the compiled object
    (`forshor.phase-leaf/v1`, with or without its schema) or the bound `phase_leaf.Leaf` (its printed `selection()`).
    Refuses by name."""
    if not isinstance(leaf, dict) and callable(getattr(leaf, "selection", None)):
        if getattr(leaf, "form", None) == "uniform":
            refuse("R:leaf-uniform", "the uniform leaf is catalyticB2: it prints the legacy `submitted_primitive` object "
                                     "and is priced by full_board_primitive, not here")
        leaf = leaf.selection()
    need(isinstance(leaf, dict), "R:leaf-malformed", f"a leaf is a {LEAF_SCHEMA} object, not {leaf!r}")
    fo = _fo()
    keys = set(leaf) - {"schema"}
    need(leaf.get("schema", LEAF_SCHEMA) == LEAF_SCHEMA, "R:leaf-malformed",
         f"a leaf carries schema {LEAF_SCHEMA}, not {leaf.get('schema')!r}")
    form = leaf.get("form")
    need(form in FORMS, "R:leaf-malformed", f"leaf form {form!r} is not one of {list(FORMS)}")
    if form == "uniform":
        refuse("R:leaf-uniform", "the uniform leaf is catalyticB2: it prints the legacy `submitted_primitive` object "
                                 "and is priced by full_board_primitive, not here")
    if form == "rotations":
        need(keys == {"form", "method"}, "R:leaf-malformed", f"a rotations leaf is {{form, method}}, not {sorted(keys)}")
        method = leaf["method"]
        need(method in fo.METHODS, "R:leaf-malformed", f"leaf method {method!r} is not one of {list(fo.METHODS)}")
        need(method != fo.DEFAULT, "R:leaf-default", "a ross_selinger rotations leaf is the default and prints nothing; "
                                                     "it is never priced as a leaf")
        return {"form": form, "method": method}
    need(keys <= {"form", "max_error", "max_leaf_bits", "rest"} and "max_error" in keys, "R:leaf-malformed",
         f"a cma leaf is {{form, max_error, max_leaf_bits?, rest?}}, not {sorted(keys)}")
    value = leaf["max_error"]
    match = qft_overlay.MAX_ERROR_RE.fullmatch(value) if isinstance(value, str) else None
    need(match is not None, "R:leaf-malformed", f"leaf max_error {value!r} is not the compiled form '<units>e-<scale>'")
    allowance = Fraction(int(match.group(1)), 10 ** int(match.group(2)))
    need(0 < allowance < 1, "R:leaf-malformed", f"leaf max_error {value!r} is not an allowance in (0, 1)")
    k = leaf.get("max_leaf_bits")
    need(k is None or (type(k) is int and k >= 1), "R:leaf-malformed", f"leaf max_leaf_bits {k!r} is not a positive int")
    rest = leaf.get("rest", fo.DEFAULT)
    need(rest in fo.METHODS, "R:leaf-malformed", f"leaf rest {rest!r} is not one of {list(fo.METHODS)}")
    need(k is not None or "rest" not in leaf, "R:leaf-rest",
         "`rest` prices the leaves wider than max_leaf_bits, and the leaf declares no max_leaf_bits")
    return {"form": form, "maxError": value, "allowance": allowance, "maxLeafBits": k, "rest": rest}


# ============================================================================ the QFT twiddle census
def qft_splits(w: int) -> Counter:
    """Counter{v: how many PolicyQFT(v) splits qft(w) makes}, v >= 2: each holds one twiddle at phi = 2 / 2^v."""
    out, todo = Counter(), Counter({int(w): 1})
    while todo:
        v = max(todo)
        m = todo.pop(v)
        if v < 2:
            continue
        out[v] += m
        todo[v // 2] += m
        todo[v - v // 2] += m
    return out


def _product_fact(policy, coherent, a: int, b: int):
    """The factored census (angle-free) of ONE plain phase product a x b under the policy's (or the tree's) recursion.
    `leaf_census` has no entry for a lone product; it is reached through Step 2's plain-call path on a stub result that
    holds exactly that product (`part_of` matches its widths), and only the factored census is read from it."""
    from . import leaf_census, pp_provider
    stub = {"parts": [{"site": "phase_product", "xw": a, "zw": b, "count": 1, "rotations": 0, "balanced_into": None}],
            "widths": {"workW": a - 1, "yW": b - 2, "xW": 0, "scratchW": 0}, "negate": coherent["negate"]}
    c = pp_provider.of(policy).leaf_census(stub, "step2", leaf_census.board_instance())
    return c.fact


def twiddle_leaves(policy, coherent, w: int) -> Counter:
    """Counter{(tau, lx, lz): leaves per call of qft(w)} over every twiddle, with exact turns (`TWIDDLE_RULE`). The
    split walk is checked against the engine's `_qft_twiddles`."""
    from . import leaf_census
    splits = qft_splits(w)
    engine_twiddles = Counter()
    _fa()._qft_twiddles(w, 1, engine_twiddles)
    need(engine_twiddles == Counter({("phase_product", v // 2 + 1, v - v // 2 + 1): m for v, m in splits.items()}),
         "R:leaf-cma-census", f"qft({w}): the twiddle walk is not the engine's")
    out = Counter()
    for v, m in splits.items():
        scale = Fraction(1, 1 << v)
        for weight, lx, lz in leaf_census.leaf_weights(_product_fact(policy, coherent, v // 2 + 1, v - v // 2 + 1)):
            out[((scale * weight) % 1, lx, lz)] += m
    return out


#: The grid of the groups that are not steps (native QFT twiddles, the exponent QFT, the hybrid's rows): wide enough that
#: their minimum is interior (a one-call QFT's cheapest W lies below the step grid's 32). Steps keep `phase_overlay`'s
#: grid, so a leaf on a step prices exactly as the explicit catalytic step does. A minimum on this grid's upper edge is
#: still refused.
GROUP_W_RANGE = (4, 64)
GROUP_G_EXTRA = 64
GROUP_GRID_RULE = ("non-step groups: W in [4, 64]; single shape G in [0, n_max + 64]; per shape G_s in [0, n_s + 64]; a "
                   "minimum on the grid's upper edge (W = 64, or G at its top) is refused; W = 4 and G = 0 are the "
                   "construction's own floors, not truncations")
#: Each group's turns: exact (derived) or the worst-case-angle bound (`pp_cma`) where the exact turns are not derived.
EXACT, WORST = "exact", "worst-case-bound"


def group_grid(n_max: int):
    return [(W, G) for W in range(GROUP_W_RANGE[0], GROUP_W_RANGE[1] + 1) for G in range(0, n_max + GROUP_G_EXTRA + 1)]


def group_shape_grid(n: int):
    return group_grid(n)


def _group_totals(leaves: Counter, calls: int, grid):
    """`(totals, nMult, fTop, turnsSha256)` of one site group: `phase_overlay`'s shared-turn enumeration."""
    from . import phase_overlay as po
    f_top = max(W + G for W, G in grid) + 1
    fs = sorted({W + G for W, G in grid})
    items = sorted(leaves.items())
    zs = [(t.numerator << f_top) // t.denominator for (t, _lx, _lz), _m in items]
    ms = [m for _k, m in items]
    n_mult = Counter()
    for (_t, lx, lz), m in items:
        n_mult[lx + lz] += m
    cols = po._columns(zs, ms, f_top, fs)
    totals = po._sum_totals({}, po._grid_totals(cols, n_mult, grid), calls)
    digest = sha256("".join(f"{z:x}:{m}:{lx}:{lz}\n" for z, m, ((_t, lx, lz), _) in zip(zs, ms, items)).encode())
    return totals, n_mult, f_top, digest.hexdigest()


def _worst_group_totals(shapes: Counter, calls: int, grid):
    """`pp_cma.worst_totals` over every call's leaves: every leaf at its worst K (an upper bound on Ands and error)."""
    from . import pp_cma
    return pp_cma.worst_totals(Counter({k: m * calls for k, m in shapes.items()}), grid)


def _shell_delta(shapes: Counter, calls: int, need_, controlled: bool = False):
    from . import phase_overlay as po
    delta, costed = 0, []
    for (lx, lz), m in sorted(shapes.items()):
        shell, board = po._leaf_costs(lx, lz, controlled, need_)
        delta += (shell - board) * m * calls
        costed.append([lx, lz, m, shell, board])
    return delta, costed


from .pp_cma import _pareto, choose_shapes_exact  # noqa: E402,F401  (one exact per-shape search for both boards)


def _choose_group(label, totals, allowance, max_error, grid, need_):
    """`phase_overlay._choose` on a non-step grid: the lexicographic minimum of (sum Ands, W, G) within the allowance; a
    minimum on the grid's upper edge is refused (the floors W = 4 and G = 0 are the construction's own)."""
    best = None
    for (W, G), (ands, nu, units) in totals.items():
        bound = 2 * PI_UP * units / (1 << W)
        if bound <= allowance and (best is None or (ands, W, G) < best[0]):
            best = ((ands, W, G), nu, units, bound)
    ws, gs = [w for w, _ in grid], [g for _, g in grid]
    need_(best is not None, f"no gradient width W in [{min(ws)}, {max(ws)}] and guard G fit its max_error {max_error!r}; "
                            "the allowance is too small and the group is refused, not priced")
    (ands, W, G), nu, units, bound = best
    need_(W != max(ws) and G != max(g for w, g in grid if w == W),
          f"the cheapest (W, G) = ({W}, {G}) within max_error {max_error!r} lies on the upper edge of the grid W in "
          f"[{min(ws)}, {max(ws)}], G in [{min(gs)}, {max(gs)}] (grid edge; reported, not priced)")
    return {"W": W, "G": G, "ands": ands, "nuLo": nu, "units": units, "bound": bound}


def group_plan(label: str, *, calls: int, max_error: str, allowance: Fraction, cutoff: Optional[int],
               leaves: Optional[Counter] = None, shapes: Optional[Counter] = None, controlled: bool = False,
               step_grid: bool = False) -> Dict[str, Any]:
    """The CMA plan of one site group: `leaves` = Counter{(tau, lx, lz): per call} for exact turns, or `shapes` =
    Counter{(lx, lz): per call} for the worst-case-angle bound (`pp_cma`). Without a cutoff `phase_overlay`'s single-shape
    rule, with one its per-shape rule, on the non-step grid (`GROUP_GRID_RULE`; `step_grid` keeps `phase_overlay`'s);
    the census patch and qubit rule are a step's (`controlled` for a controlled product's leaves)."""
    from . import phase_overlay as po
    need((leaves is None) != (shapes is None), "R:leaf-census", f"{label}: a group has exact turns or a bound, not both")

    def need_(condition, message):
        if not condition:
            refuse("R:leaf-cma", f"{label}: {message}")

    angle = EXACT if leaves is not None else WORST
    if leaves is not None:
        shapes = Counter()
        for (_t, lx, lz), m in leaves.items():
            shapes[(lx, lz)] += m
    sites = calls * sum((lx + lz) * m for (lx, lz), m in shapes.items())
    common = {"site": label, "angle": angle, "maxError": max_error, "allowance": allowance, "controlled": controlled,
              "calls": calls}
    if cutoff is None:
        n_max = max(lx + lz for lx, lz in shapes)
        grid = po.default_grid(n_max) if step_grid else group_grid(n_max)
        if angle == EXACT:
            totals, _n, f_top, digest = _group_totals(leaves, calls, grid)
        else:
            totals, f_top, digest = _worst_group_totals(shapes, calls, grid), None, None
        choice = (po._choose if step_grid else _choose_group)(label, totals, allowance, max_error, grid, need_)
        shell, costed = _shell_delta(shapes, calls, need_, controlled)
        W = choice["W"]
        return {**common, "rule": po.RULE_PHASE, "leaves": calls * sum(shapes.values()), "sitesRemoved": sites,
                "rotationSites": 0, "shellDeltaT": shell, "rowsT": 4 * choice["ands"], **choice, "leafShapes": costed,
                **({"turnBits": f_top, "turnsSha256": digest} if digest else {}),
                "leafQubits": max(po.leaf_qubits(lx, lz, W, controlled) for lx, lz in shapes)}
    order = sorted(shapes, key=lambda s: (s[0] + s[1], s[0], s[1]))
    cat = [s for s in order if s[0] + s[1] <= cutoff]
    rot = [s for s in order if s[0] + s[1] > cutoff]
    need_(cat, f"max_leaf_bits {cutoff} leaves no catalytic leaf shape (the narrowest is {order[0][0]}x{order[0][1]})")
    scs = []
    for sh in cat:
        grid = po.shape_grid(sh[0] + sh[1]) if step_grid else group_shape_grid(sh[0] + sh[1])
        if angle == EXACT:
            sub = Counter({k: m for k, m in leaves.items() if (k[1], k[2]) == sh})
            totals, _n, f_top, digest = _group_totals(sub, calls, grid)
        else:
            sub = Counter({sh: shapes[sh]})
            totals, f_top, digest = _worst_group_totals(sub, calls, grid), None, None
        scs.append({"shape": sh, "grid": grid, "totals": totals, "fTop": f_top, "turnsSha256": digest,
                    "perCall": shapes[sh]})
    choice = choose_shapes_exact(label, scs, allowance, max_error, need_)
    W = choice["W"]
    ws = [w for w, _ in scs[0]["grid"]]
    edges_w = (min(ws), max(ws)) if step_grid else (max(ws),)
    need_(W not in edges_w, f"the cheapest W = {W} within max_error {max_error!r} lies on the edge of the "
                            f"grid W in [{min(ws)}, {max(ws)}] (grid edge; reported, not priced)")
    entries, shell_total, removed = [], 0, 0
    for sc, G in zip(scs, choice["Gs"]):
        gs = [g for w, g in sc["grid"] if w == W]
        need_(G not in ((min(gs), max(gs)) if step_grid else (max(gs),)), f"shape {sc['shape'][0]}x{sc['shape'][1]}'s cheapest guard G = {G} (W = {W}) "
                                           f"lies on the edge of its grid G in [{min(gs)}, {max(gs)}] (grid edge; "
                                           "reported, not priced)")
        lx, lz = sc["shape"]
        m = sc["perCall"]
        shell, costed = _shell_delta(Counter({sc["shape"]: m}), calls, need_, controlled)
        a, nu, u = sc["totals"][(W, G)]
        shell_total += shell
        removed += calls * (lx + lz) * m
        entries.append({"lx": lx, "lz": lz, "n": lx + lz, "catalytic": True, "G": G, "ands": a, "nuLo": nu, "units": u,
                        "leaves": calls * m, "sites": calls * (lx + lz) * m, "shellDeltaT": shell, "leafShapes": costed,
                        "leafQubits": po.leaf_qubits(lx, lz, W, controlled),
                        **({"turnBits": sc["fTop"], "turnsSha256": sc["turnsSha256"]} if sc["turnsSha256"] else {})})
    wide = 0
    for lx, lz in rot:
        m = shapes[(lx, lz)]
        wide += calls * (lx + lz) * m
        entries.append({"lx": lx, "lz": lz, "n": lx + lz, "catalytic": False, "leavesPerCall": m,
                        "sites": calls * (lx + lz) * m})
    entries.sort(key=lambda e: (e["n"], e["lx"], e["lz"]))
    need_(removed + wide == sites, "the shapes do not add up to the group's sites")
    out = {**common, "rule": po.SHAPE_RULE, "maxLeafBits": cutoff, "leaves": sum(e.get("leaves", 0) for e in entries),
           "sitesRemoved": removed, "rotationSites": wide, "shellDeltaT": shell_total, "rowsT": 4 * choice["ands"],
           "W": W, "Gs": list(choice["Gs"]), "ands": choice["ands"], "nuLo": choice["nuLo"], "units": choice["units"],
           "bound": choice["bound"], "leafQubits": max(e["leafQubits"] for e in entries if e["catalytic"]),
           "shapes": entries}
    need_(out["bound"] <= allowance, "the chosen bound exceeds the allowance")
    return out


def leaf_scopes(selection, *, hybrid: bool = False) -> Dict[str, str]:
    """The per-site synthesis fields a leaf is priced against: `fallback_overlay.split_rotations`' map, with every
    EXPLICIT Ross-Selinger step or family field kept: beside a leaf an explicit `ross_selinger` is an override that keeps
    its site at the run's rate, never the default the split drops. Refuses as the split does."""
    fo = _fo()
    _stripped, rotations = fo.split_rotations(selection, hybrid=hybrid)
    out = dict(rotations)
    body = selection.get("design") if isinstance(selection, dict) else None
    if isinstance(body, dict):
        for step, value in (body.get("phase_product") or {}).items():
            if isinstance(value, dict) and value == {"backend": fo.DEFAULT} and step in fo.STEPS:
                out.setdefault(step, fo.DEFAULT)
        for family, value in (body.get("qft") or {}).items():
            if isinstance(value, dict) and value.get(fo.ROTATION_FIELD) == fo.DEFAULT:
                out.setdefault(family, fo.DEFAULT)
    return dict(sorted(out.items()))


# ============================================================================ the run's scopes
def _check(coherent) -> str:
    fa = _fa()
    need(epoch_of(epoch.model_of()) == EPOCH, "R:epoch", f"the leaf rule is qualified against engine model {EPOCH} only")
    need(coherent.get("n") == fa.HERO_N and coherent.get("width_rule") == "exact"
         and coherent.get("negate") == fa.HEADLINE.negate and coherent.get("parts"), "R:reference",
         "the leaf rule needs the current exact reference price with its per-part census (detail=True)")
    keys = [k for k, v in DELTA_VALUES.items() if v == coherent.get("delta")]
    need(keys == [DESIGN_DELTA], "R:leaf-delta",
         f"a PhaseProduct leaf on the full board is priced at delta {DESIGN_DELTA} only (the synthesis methods and the "
         f"catalytic steps are qualified there), not {keys}")
    return keys[0]


def _split_fallback(fallback) -> Tuple[Dict[str, str], Dict[str, str], str]:
    """(named QFT families, step method overrides, global method) of a `split_rotations` map."""
    fo = _fo()
    fallback = dict(fallback or {})
    need(set(fallback) <= set(fo.REFERENCE_FAMILIES + fo.HYBRID_FAMILIES + fo.STEPS) | {fo.GLOBAL},
         "R:leaf-scope", f"unknown synthesis scopes {sorted(fallback)}")
    for k, v in fallback.items():
        need(v in fo.METHODS, "R:fallback-value", f"{k}: {v!r} is not a synthesis method")
    families = {k: v for k, v in fallback.items() if k in fo.REFERENCE_FAMILIES + fo.HYBRID_FAMILIES}
    steps = {k: v for k, v in fallback.items() if k in fo.STEPS}
    return families, steps, fallback.get(fo.GLOBAL, fo.DEFAULT)


def _has_method(families_named, steps_named, glob) -> bool:
    """Whether any scope names a method other than Ross-Selinger (an explicit Ross-Selinger field is an override, not a
    method: it keeps its scope at the run's rate)."""
    fo = _fo()
    return any(v != fo.DEFAULT for v in (*families_named.values(), *steps_named.values(), glob))


def _reference_family_rotations(coherent, families, measured: bool) -> Dict[str, Dict[str, Any]]:
    """{family: {rotations, construction, width, count}} of every reference QFT family present in the run, on a base
    projection's `families` (designed entries): native = its frozen QFT part, banded = its band, merged = 0."""
    w = coherent["widths"]
    out = {}
    present = [f for f in QFT_FAMILIES if not (measured and f == "exponent")]
    native = [f for f in present if (families.get(f) or {}).get("construction", "native") == "native"]
    sites = qft_overlay._family_sites(_fa(), coherent, native)
    for f in present:
        e = families.get(f)
        if e is not None and e.get("construction", "native") != "native":
            rot = int(e["bandedRotations"]) * int(e["count"]) if e["construction"] == "banded" else 0
            need(e["construction"] in ("banded", "bandedMerged"), "R:leaf-census",
                 f"QFT family {f!r} is built as {e['construction']!r}")
            out[f] = {"rotations": rot, "construction": e["construction"], "width": int(e["width"]),
                      "count": int(e["count"])}
        else:
            width, count, row = sites[f]
            out[f] = {"rotations": int(row["rotations"]), "construction": "native", "width": int(width),
                      "count": int(count)}
    qft_parts = sorted(int(p["xw"]) for p in coherent["parts"] if p["site"] == "qft")
    want = sorted(int(qft_overlay.FAMILY_WIDTH[f](w)) for f in QFT_FAMILIES)
    need(qft_parts == want, "R:leaf-census", f"the run's QFT parts {qft_parts} are not the four families' {want}")
    return out


def _rest(scopes: Dict[str, Dict[str, Any]], other: int, glob: str) -> None:
    """The rotations that are not leaf sites and no named scope takes: the global method's `rest` when one is declared,
    else an unpriced `nonleaf` scope (`fallback_overlay.project` reads a `rest` key as the global method)."""
    fo = _fo()
    key = fo.REST if glob != fo.DEFAULT else NONLEAF
    scopes[key] = {"rotations": other, "method": glob, "construction": "every rotation that is not a leaf site"}


def _partition(total: int, scopes: Dict[str, Dict[str, Any]], what: str) -> None:
    got = sum(int(v["rotations"]) for v in scopes.values())
    need(got == total, "R:leaf-census", f"{what}: the scopes' {got} rotations are not the run's {total}")


def _terms(detail, leaf_method_keys, rule_sha) -> list:
    """The shared expected-T terms of a priced detail (`fallback_overlay.project`'s `sites`): one per named family and
    step, ONE for every leaf site together (`leaf:phase-product`), one for the wide leaves (`leaf:wide`), one for the
    rest of the run, then the catalyst's preparation. The one measured ancilla goes on the first channel term."""
    from . import expected_t
    fo = _fo()
    rs = detail["tPerRotationRossSelinger"]
    sites = detail["sites"]
    grouped: Dict[Tuple[str, str], Dict[str, Any]] = {}
    order = []
    for key in [f for f in fo.REFERENCE_FAMILIES + ("comparator",) if f in sites] + [s for s in fo.STEPS if s in sites] \
            + sorted(k for k in sites if k in leaf_method_keys) + sorted(k for k in sites if k.startswith("wide:")) \
            + ([fo.REST] if fo.REST in sites else []):
        c = sites[key]
        if c["method"] == fo.DEFAULT or not int(c["rotations"]):
            continue
        scope = LEAF_SCOPE if key in leaf_method_keys else REST_SCOPE_WIDE if key.startswith("wide:") else fo.SCOPE[key]
        g = grouped.setdefault((scope, c["method"]), {"rotations": 0, "T": 0.0})
        if (scope, c["method"]) not in order:
            order.append((scope, c["method"]))
        g["rotations"] += int(c["rotations"])
        g["T"] += int(c["rotations"]) * (c["tPerRotation"] - rs)
    out, charged = [], False
    for scope, method in order:
        g = grouped[(scope, method)]
        q = 1 if method in fo.CHANNELS and not charged else 0
        charged |= bool(q)
        out.append(expected_t.term(method=fo.TERM_METHOD[method], scope=scope, sites=g["rotations"], T=g["T"], qubits=q,
                                   rule=RULE, ruleSha256=rule_sha, basis=fo.BASIS[method]))
    prep = detail.get("catalystPrep")
    if prep:
        q = 1 if prep["method"] in fo.CHANNELS and not charged else 0
        out.append(expected_t.term(method=fo.TERM_METHOD[prep["method"]], scope="catalyst:preparation",
                                   sites=int(prep["rotations"]), T=prep["deltaT"], qubits=q, rule=RULE,
                                   ruleSha256=rule_sha, basis=fo.BASIS[prep["method"]]))
    return out


def _methods_on(base: Dict[str, Any], scopes: Dict[str, Dict[str, Any]], route: str, leaf_keys=()):
    """`fallback_overlay.project` on `base` for `scopes`, and its terms; (None, []) when no scope takes a method."""
    fo = _fo()
    if not any(v["method"] != fo.DEFAULT and int(v["rotations"]) for v in scopes.values()) and \
            not (fo.REST in scopes and scopes[fo.REST]["method"] != fo.DEFAULT):
        return None, []
    detail = fo.project(base, scopes, route=route)
    terms = _terms(detail, set(leaf_keys), rule_fingerprint())
    need(abs(sum(t["T"] for t in terms) - (detail["tExpected"] - float(base["T"])))
         <= 1e-9 * max(1.0, detail["tExpected"]), "R:leaf-census", "the terms do not reproduce the priced expected T")
    return detail, terms


def _deterministic_base(full, view_full) -> Dict[str, Any]:
    """The price the panel ranks without a leaf (`mapping._deterministic_price_of`, no primitive, no expected price)."""
    from . import mapping
    plain = {k: v for k, v in view_full.items() if k not in ("primitive", "expected", "synthesis", "leaf")}
    return mapping._deterministic_price_of(plain)


# ============================================================================ the published shape
def _sha(digest: str) -> str:
    """A sha256 as the block's label form (`sha256:<hex>`): the site's leaf records take a label that starts with a letter."""
    return "sha256:" + digest


def site_key(cls: str) -> str:
    """A site class as an identifier key of the block's records (`qft:data` -> `qft_data`, `hybrid:site4Low` ->
    `hybrid_site4Low`)."""
    return cls.replace(":", "_")


def _scope_label(key: str) -> str:
    fo = _fo()
    if key.startswith("wide:"):
        return "leaf:wide:" + key[len("wide:"):].replace(":", "-")
    return fo.SCOPE.get(key, key)


def _terms_json(terms) -> list:
    return [{k: t[k] for k in ("scope", "method", "sites", "T", "qubits")} for t in terms]


def _direct_json(d) -> Dict[str, Any]:
    out = {k: d[k] for k in ("rate", "n", "mean", "sd", "clt", "eb", "upper", "epsDia", "gridEps", "provisional")}
    out.update(tableSha256=_sha(d["table_sha256"]), tableFileSha256=_sha(d["tableFileSha256"]))
    return out


def _prep_json(prep) -> Dict[str, Any]:
    return {"method": prep["method"], "rotations": int(prep["rotations"]), "prepBudget": str(prep["prepBudget"]),
            "prepTBase": float(prep["prepTBase"]), "prepT": float(prep["prepT"]), "rate": float(prep["rate"]["rate"])}


# ============================================================================ rotations m
def _rotations_reference(P, full, view_full, leaf, *, design, measured, fallback):
    fo = _fo()
    from . import phase_overlay as po
    families_named, steps_named, glob = _split_fallback(fallback)
    methods = _has_method(families_named, steps_named, glob)
    need(not methods or measured, "R:fallback-route",
         "a full-run synthesis method on the reference run is offered beside the semiclassical readout only")
    catalytic = sorted(po.parse_phase(design))
    need(not (catalytic and methods), "R:fallback-catalytic-step",
         f"a synthesis method with the catalytic phase-product step(s) {catalytic}: the two are not priced together")
    if measured:
        base = view_full.get("readoutQft") if design is not None else view_full.get("readout")
        need(base is not None, "R:leaf-route", "the measured run's own projection is not on the view")
        base = dict(base, mode=base.get("mode", "semiclassical"))
    elif design is not None:
        need("qft" in view_full, "R:leaf-route", "the coherent design's projection is not on the view")
        base = dict(view_full["qft"])
    else:
        base = {"T": full["T"], "rotations": int(full["rotations"]), "tPerRotation": full["T_per_rotation"],
                "eps": full["eps"], "mode": "coherent-reference"}
    ranked = _deterministic_base(full, view_full)
    need(ranked["T"] == base["T"], "R:leaf-route", "the ranked plain price is not the base projection's")
    base["qubits"] = int(ranked["qubits"])
    fams = _reference_family_rotations(full, base.get("families") or {}, measured)
    step_rot = fo._step_parts(full)
    scopes: Dict[str, Dict[str, Any]] = {}
    leaf_keys, classes = [], {}
    for f, c in fams.items():
        if f in families_named:
            scopes[f] = dict(c, method=families_named[f])
        elif c["construction"] == "native":
            key = f"qft:{f}"
            scopes[key] = dict(c, method=leaf["method"])
            leaf_keys.append(key)
    phase_steps = (base.get("phaseSteps") or {}).get("steps") or {}
    for s in STEPS:
        if s in catalytic:
            # Its own CMA leaves. A per-shape step keeps its leaves wider than its own max_leaf_bits as rotations in the
            # base, at the run's Ross-Selinger rate (as beside a cma leaf).
            wide = int((phase_steps.get(s) or {}).get("rotationSites") or 0)
            if wide:
                scopes[f"wide:{s}"] = {"rotations": wide, "method": fo.DEFAULT,
                                       "construction": "leaves wider than the step's max_leaf_bits"}
            continue
        if s in steps_named:
            scopes[s] = {"rotations": step_rot[s], "method": steps_named[s], "construction": "coherent part"}
        else:
            scopes[s + ":leaf"] = {"rotations": step_rot[s], "method": leaf["method"], "construction": "coherent part"}
            leaf_keys.append(s + ":leaf")
    other = (int(full["widths"]["xW"]) - 1 if measured else 0) + sum(
        c["rotations"] for f, c in fams.items() if f not in families_named and c["construction"] == "banded")
    _rest(scopes, other, glob)
    _partition(int(base["rotations"]), scopes, "the reference run")
    for k in leaf_keys:
        classes[k.replace(":leaf", "")] = int(scopes[k]["rotations"])
    route = "reference-measured" if measured else "reference-coherent"
    detail, terms = _methods_on(base, scopes, route, leaf_keys)
    return _rotations_block(leaf, base, detail, terms, classes, leaf_keys, route)


def _rotations_block(leaf, base, detail, terms, classes, leaf_keys, route):
    from . import expected_t
    fo = _fo()
    need(detail is not None and classes and sum(classes.values()) > 0, "R:leaf-no-site",
         "every PhaseProduct leaf site of the run is overridden: the leaf prices nothing")
    expected = expected_t.compose({"T": base["T"], "qubits": base["qubits"]}, terms)
    need(abs(expected["T"] - detail["tExpected"]) <= 1e-9 * detail["tExpected"] and expected["qubits"] == detail["qubits"],
         "R:leaf-census", "the published terms do not reproduce the priced expected T")
    m = leaf["method"]
    rate = detail["methods"][m]["rate"]
    rs = detail["tPerRotationRossSelinger"]
    sites = {site_key(c): {"sites": n, "method": m, "tPerRotation": rate, "T": n * (rate - rs)}
             for c, n in sorted(classes.items())}
    pool = Fraction(_fa().sc.ROTATION_FRACTION) * Fraction(DESIGN_DELTA)
    budget = base.get("budget") or {}
    synthesis = Fraction(budget["synthesisBudget"]) if budget.get("synthesisBudget") else pool
    claims = {k: str(v) for k, v in _rotation_claims(base).items()}
    total = sum((Fraction(v) for v in claims.values()), Fraction(0)) + synthesis
    need(total <= pool, "R:ledger", f"the error ledger {float(total)!r} exceeds the pool {float(pool)!r}")
    scopes = [{"scope": _scope_label(k), "method": v["method"], "sites": int(v["rotations"]),
               "tPerRotation": v["tPerRotation"]} for k, v in sorted(detail["sites"].items()) if k not in leaf_keys]
    params = {"route": route, "baseMode": base.get("mode"), "baseT": float(base["T"]), "baseQubits": int(base["qubits"]),
              "eps": detail["eps"], "epsExact": detail["epsExact"], "tPerRotationRossSelinger": rs,
              "rates": {k: v["rate"] for k, v in sorted(detail["methods"].items())}, "scopes": scopes,
              "terms": _terms_json(expected["terms"]), "measuredAncillaQubits": detail["measuredAncillaQubits"],
              "ruleSha256": _sha(rule_fingerprint()), "synthesisRuleSha256": _sha(detail["ruleSha256"])}
    if "direct" in detail["methods"]:
        params["direct"] = _direct_json(detail["methods"]["direct"])
    if detail["catalystPrep"]:
        params["catalystPrep"] = _prep_json(detail["catalystPrep"])
    block = {"schema": SCHEMA, "form": "rotations", "method": m, "rule": RULE, "rankedT": expected["T"],
             "tKind": "expected", "params": params,
             "ledger": {"pool": str(pool), "claims": claims, "synthesis": str(synthesis), "total": str(total)},
             "sites": sites, "qubits": expected["qubits"]}
    return {"leaf": block, "expected": expected, "detail": detail}


def _rotation_claims(base) -> Dict[str, Fraction]:
    """The base projection's claims beside its synthesis budget: family and step allowances, the hybrid's b_CT and
    b_cmp, the gradient's preparation (from its own budget)."""
    budget = base.get("budget") or {}
    out = {}
    if "ledger" in budget and "hybridCT" in budget["ledger"]:
        led = budget["ledger"]
        out["hybridCT"] = Fraction(led["hybridCT"])
        out["comparator"] = Fraction(led["comparator"])
        out["allowances"] = Fraction(budget["allowances"])
    elif budget.get("allowances") is not None:
        out["allowances"] = Fraction(budget["allowances"])
    if budget.get("prepBudget") not in (None, "None") and Fraction(budget["prepBudget"]) > 0:
        out["gradientPrepare"] = Fraction(budget["prepBudget"])
    return out


def _hybrid_leaf_scopes(h, leaf_method, families_named, steps_named, glob, readout: str):
    """The hybrid's rotations by scope: named families and steps (`fallback_overlay`'s counts), the leaf sites (census rows
    of the product and QFT templates outside a named or designed slot, and the coherent IQFT) and the rest."""
    fo = _fo()
    from . import hybrid_census as hc
    R = int(h["rounds"])
    scopes: Dict[str, Dict[str, Any]] = {}
    if families_named:
        for f, c in fo.hybrid_rotations(h, sorted(families_named)).items():
            scopes[f] = dict(c, method=families_named[f])
    if steps_named:
        for s, c in fo.hybrid_step_rotations(h, sorted(steps_named)).items():
            scopes[s] = dict(c, method=steps_named[s])
    named_slots = {s for f in families_named for s in hc.QFT_FAMILY_SLOTS[f]
                   + (hc.QFT_FAMILY_SLOTS["cmpScaled"] if f == "comparator" else ())}
    named_slots |= {s for st in steps_named for s in fo.HYBRID_STEP_SLOTS[st]}
    member_slots = {m["slot"] for e in (h.get("families") or {}).values() for m in e["members"]}
    templates = ("qft", "scaled_qft", "approx_qft") + HYBRID_PRODUCT_TEMPLATES
    leaf = Counter()
    other = R * int(h["core"]["gradientRotations"]) + (R - 1 if readout == "measured" else 0)
    for r in h["census"]:
        if r["slot"] in named_slots or r["slot"] in member_slots:
            continue
        n = R * int(r["perRound"]) * int(r["rotations"])
        if r["template"] in templates:
            leaf[(r["slot"], r["template"])] += n
        else:
            other += n
    for f, e in (h.get("families") or {}).items():
        if f not in families_named:
            other += sum(int(m.get("bandedRotations", 0)) * int(m["count"]) for m in e["members"]
                         if m.get("construction") == "banded")
    if readout == "coherent":
        leaf[("iqft", "qft")] += int(h["iqftRotations"])
    leaf_keys = []
    for (slot, template), n in sorted(leaf.items()):
        if n:
            key = f"hybrid:{slot}"
            scopes[key] = {"rotations": n, "method": leaf_method, "construction": template, "slot": slot}
            leaf_keys.append(key)
    _rest(scopes, other, glob)
    _partition(int(h["rotations"]), scopes, "the hybrid")
    return scopes, leaf_keys


def _rotations_hybrid(P, full, view_full, leaf, *, fallback, readout):
    fo = _fo()
    h = view_full.get("hybrid")
    need(h is not None, "R:leaf-route", "the hybrid's projection is not on the view")
    route = fo.HYBRID_ROUTES.get(h.get("mode"))
    need(route == f"hybrid-{readout}", "R:leaf-route", f"the hybrid projection {h.get('mode')!r} is not the {readout} run")
    families_named, steps_named, glob = _split_fallback(fallback)
    need(steps_named.get("step4", fo.DEFAULT) == fo.DEFAULT, "R:cmp-step4-method",
         "a Step 4 synthesis method beside the HRS-PP-hybrid (the `step4` field names the scratch comparator's product, "
         "which the hybrid removes; the leaf names the hybrid's own Step 4 products by kind)")
    scopes, leaf_keys = _hybrid_leaf_scopes(h, leaf["method"], families_named, steps_named, glob, readout)
    base = dict(h)
    detail, terms = _methods_on(base, scopes, route, leaf_keys)
    classes = {k: int(scopes[k]["rotations"]) for k in leaf_keys}
    return _rotations_block(leaf, base, detail, terms, classes, leaf_keys, route)


# ============================================================================ cma c k r
#: THE CEILING: a cma leaf's max_error c bounds the leaf's total error on this board. It
#: is ONE claim for all of the leaf's catalytic groups (steps without an override, native QFT twiddles, hybrid rows),
#: split over them in proportion to each group's catalytic leaf occurrences (exact Fractions), so every occurrence gets
#: the same share; each group's (W, G) is chosen against its share. An explicit catalytic step keeps its own max_error.
ALLOWANCE_RULE = "per-leaf: c split over the catalytic groups by their catalytic leaf occurrences"
ALLOWANCE_LABEL = "per-leaf-by-occurrences"


def group_allowances(leaf, occurrences) -> Dict[str, Tuple[str, Fraction]]:
    """{group: (max_error label, share of c)} for `occurrences` = {group: catalytic leaf occurrences >= 1}."""
    need(occurrences and all(type(n) is int and n >= 1 for n in occurrences.values()), "R:leaf-allowance",
         f"the leaf's catalytic groups need positive occurrence counts, not {occurrences!r}")
    total = sum(occurrences.values())
    shares = {k: (leaf["maxError"], leaf["allowance"] * n / total) for k, n in occurrences.items()}
    need(sum((v for _m, v in shares.values()), Fraction(0)) == leaf["allowance"], "R:leaf-allowance",
         "the shares do not add up to the leaf's ceiling")
    return shares


def _occurrences(shapes, calls: int, cutoff) -> int:
    """A group's catalytic leaf occurrences: its leaves no wider than the cutoff (all without one), over every call."""
    return calls * sum(m for (lx, lz), m in shapes.items() if cutoff is None or lx + lz <= cutoff)


def _shapes_of(leaves) -> Counter:
    out = Counter()
    for k, m in leaves.items():
        out[(k[1], k[2]) if len(k) == 3 else k] += m
    return out


def _cma_finish(*, route, leaf, base, rotations, claims, bounds_fixed, groups, b_other, qubits_of, scopes, glob,
                extra_params, evidence, wide=None):
    """The ONE division of the pool over every claim, the shared register, the methods on the rotations left, and the
    block. `groups` = [(key, plan, kind)] of every CMA group (kind step / stepOverride / qftTwiddles / hybridRow);
    `wide` = {key: (rotation sites, angle)} of the leaf site classes whose every leaf is wider than max_leaf_bits."""
    fo = _fo()
    fa = _fa()
    from . import expected_t, phase_overlay as po, pp_cma
    need(base >= 0 and rotations >= 0, "R:leaf-census", f"an invalid census (TBase {base}, rotations {rotations})")
    need(groups, "R:leaf-cma-none", f"max_leaf_bits {leaf['maxLeafBits']} leaves no catalytic leaf anywhere in the run: "
                                    "the leaf is its rest method's rotations leaf, declare that one")
    pool = Fraction(fa.sc.ROTATION_FRACTION) * Fraction(DESIGN_DELTA)
    by_group = {"stepOverrides": sum((g["allowance"] for _k, g, kind in groups if kind == "stepOverride"), Fraction(0))}
    leaf_shares = {f"leaf_{site_key(k)}": g["allowance"] for k, g, kind in groups if kind != "stepOverride"}
    need(not leaf_shares or sum(leaf_shares.values(), Fraction(0)) == leaf["allowance"], "R:ledger",
         "the leaf's groups do not claim exactly its ceiling")
    by_group.update(leaf_shares)
    claimed = sum(claims.values(), Fraction(0)) + sum(by_group.values(), Fraction(0))
    need(claimed < pool, "R:budget", f"the allowances {float(claimed)!r} leave no budget in the pool {float(pool)!r}")
    prep = min(pool / 10, (pool - claimed) / 2)
    rest = pool - claimed - prep
    need(rest > 0, "R:budget", "no synthesis budget left after the allowances and the gradient's preparation")
    # Every rotation of the run may be a CMA leaf (the coherent run with no design): then no rotation is synthesised and
    # the synthesis budget stays unspent.
    eps = qft_overlay._lower_float(rest / rotations) if rotations else None
    rate = fa.sc.ts_per_rotation_eps(eps) if rotations else 0.0
    b = max([b_other] + [int(g["W"]) for _k, g, _kind in groups])
    from l2q_full.catalysis import spec
    need(b >= qft_overlay.B_MIN and 0 < prep / (b - 3) < 1, "R:catalyst",
         f"a gradient of {b} qubits against a preparation budget {float(prep)!r}")
    prep_t = float(spec.catalyst_prep_T(b, float(prep)))
    T = base + rotations * rate + prep_t
    synthesis = rotations * Fraction(eps) if rotations else Fraction(0)
    claims_total = claimed + prep + synthesis
    bounds = bounds_fixed + sum((g["bound"] for _k, g, _kind in groups), Fraction(0))
    for k, g, _kind in groups:
        need(g["bound"] <= g["allowance"], "R:ledger", f"the CMA group {k}'s bound exceeds its allowance")
    need(claims_total <= pool and bounds + prep + synthesis <= claims_total, "R:ledger",
         f"the error ledger {float(claims_total)!r} exceeds the pool {float(pool)!r}")
    qubits, extra, q0 = qubits_of(b)
    _partition(rotations, scopes, "the CMA run")
    det = {"T": T, "qubits": qubits, "rotations": rotations, "tPerRotation": rate, "eps": eps,
           "budget": {"synthesisBudget": str(rest)}, "mode": "phase-leaf-cma-" + route,
           "catalyst": {"prepRotations": b - 3, "prepBudget": str(prep), "prepT": prep_t}}
    need(rotations or glob == fo.DEFAULT, "R:leaf-census", "a global method on a run with no rotation left")
    detail, terms = _methods_on(det, scopes, route) if rotations else (None, [])
    expected = expected_t.compose({"T": T, "qubits": qubits}, terms) if terms else None
    worst = any(g.get("angle") == WORST for _k, g, _kind in groups)
    site_split = {site_key(k): {"sites": int(v["sitesRemoved"]) + int(v.get("rotationSites") or 0),
                                "catalyticSites": int(v["sitesRemoved"]), "rotationSites": int(v.get("rotationSites") or 0),
                                "T": int(v["shellDeltaT"]) + int(v["rowsT"]), "angle": v.get("angle", EXACT)}
                  for k, v, kind in groups if kind != "stepOverride"}
    # A class whose every leaf is wider than max_leaf_bits is a leaf site class too: all rotation sites, by `rest`.
    for k, (n, angle) in sorted((wide or {}).items()):
        site_split[site_key(k)] = {"sites": int(n), "catalyticSites": 0, "rotationSites": int(n), "T": 0, "angle": angle}
    params = {"maxError": leaf["maxError"],
              **({"maxLeafBits": leaf["maxLeafBits"]} if leaf["maxLeafBits"] is not None else {}),
              **({"rest": leaf["rest"]} if leaf["rest"] != fo.DEFAULT else {}),
              "route": route, "allowanceRule": ALLOWANCE_LABEL, "T": T, "TBase": base, "rotations": rotations, "eps": eps,
              "tPerRotation": rate,
              "register": {"b": b, "registerQubits": b, "prepBudget": str(prep), "prepRotations": b - 3, "prepT": prep_t},
              "groups": [_group_json(k, v, kind) for k, v, kind in groups],
              "shapes": [x for k, v, _kind in groups for x in _shapes_json(k, v)],
              "workspaceQubits": extra, "baseQubits": q0, **({"terms": _terms_json(expected["terms"])} if expected else {}),
              "ruleSha256": _sha(rule_fingerprint()), "phaseRuleSha256": _sha(po.rule_fingerprint()),
              **({"boundRuleSha256": _sha(pp_cma.rule_fingerprint())} if worst else {}), **extra_params}
    if detail is not None:
        params.update(epsExact=detail["epsExact"], rates={k: v["rate"] for k, v in sorted(detail["methods"].items())},
                      measuredAncillaQubits=detail["measuredAncillaQubits"])
        if "direct" in detail["methods"]:
            params["direct"] = _direct_json(detail["methods"]["direct"])
        if detail["catalystPrep"]:
            params["catalystPrep"] = _prep_json(detail["catalystPrep"])
    rule = RULE + (f"; exact turns at the steps and native QFTs, the {pp_cma.RULE} worst-case-angle bound at the "
                   "classes labelled so in sites" if worst else "; exact turns")
    # Expected exactly when the block carries method terms, or when the declaration's own kind is expected (`rest`
    # a method beside `maxLeafBits`: `pp_cma.T_KIND_RULE`, also when no leaf of this run is wider than the cutoff).
    kind = "expected" if expected or pp_cma.expected_kind(leaf["maxLeafBits"], leaf["rest"]) else "deterministic"
    block = {"schema": SCHEMA, "form": "cma", "rule": rule, "rankedT": expected["T"] if expected else T,
             "tKind": kind, "params": params,
             "ledger": {"pool": str(pool), "claims": {**{k: str(v) for k, v in claims.items()},
                                                      **{k: str(v) for k, v in by_group.items()}},
                        "leafCeiling": str(leaf["allowance"]),
                        "claimed": str(claimed), "gradientPrepare": str(prep), "synthesis": str(synthesis),
                        "total": str(claims_total), "bounds": str(bounds + prep + synthesis)},
             "sites": site_split, "qubits": expected["qubits"] if expected else qubits}
    evidence = dict(evidence, synthesis=detail, rules={"group": GROUP_RULE, "twiddle": TWIDDLE_RULE, "pool": POOL_RULE,
                                                       "gradient": GRADIENT_RULE, "qubits": QUBIT_RULE,
                                                       "grid": GROUP_GRID_RULE, "allowance": ALLOWANCE_RULE})
    return {"leaf": block, "expected": expected, "detail": evidence}


_TWIDDLE_CACHE: Dict[Tuple[str, int], Counter] = {}


def _twiddles_of(P, full, w: int) -> Counter:
    from .canon import policy_digest
    key = (policy_digest(P.to_json()), int(w))
    if key not in _TWIDDLE_CACHE:
        _TWIDDLE_CACHE[key] = twiddle_leaves(P, full, w)
    return _TWIDDLE_CACHE[key]


def _all_wide(leaves_or_shapes, cutoff) -> bool:
    """Whether a group's every leaf is wider than the leaf's max_leaf_bits (no catalytic shape; it keeps its rotations)."""
    return cutoff is not None and min(lx + lz for lx, lz in _shapes_of(leaves_or_shapes)) > cutoff


def _step_shapes(P, full, step):
    """(calls, Counter{(lx, lz): leaves per call}) of a reference step, from its leaf census."""
    from . import leaf_census
    c = leaf_census.leaf_census(P, full, step)
    out = Counter()
    for x in c.fact:
        out[(x["lx"], x["lz"])] += x["leaves"]
    return c.calls, out


def _cma_reference(P, full, view_full, leaf, *, design, measured, fallback):
    fo = _fo()
    fa = _fa()
    from . import phase_overlay as po, readout_overlay, readout_qft_overlay

    families_named, steps_named, glob = _split_fallback(fallback)
    methods = _has_method(families_named, steps_named, glob)
    need(not methods or measured, "R:fallback-route",
         "a full-run synthesis method on the reference run is offered beside the semiclassical readout only")
    plan = readout_qft_overlay.check_design_under_readout(design) if measured else qft_overlay.parse_design(design)
    overrides = po.parse_phase(design)
    need(not (overrides and methods), "R:fallback-catalytic-step",
         f"a synthesis method with the catalytic phase-product step(s) {sorted(overrides)}: the two are not priced "
         "together")
    cutoffs = po.parse_cutoffs(design)
    leaf_steps = [s for s in STEPS if s not in overrides and s not in steps_named]
    if measured:
        rm = readout_overlay.project(P, full)
        base0, rot0, peak_extra, skip = int(rm["TBase"]), int(rm["rotations"]), int(rm["peakExtra"]), int(rm["rounds"])
        q0 = int(rm["qubits"])
    else:
        base0, rot0, peak_extra, skip = int(full["T_base"]), int(full["rotations"]), int(full["peak_extra"]), None
        q0 = int(full["qubits_peak"])

    def design_census(phase):
        try:
            return qft_overlay.price_design(P, full, plan, base=base0, rotations=rot0, peak_extra=peak_extra,
                                            skip_width=skip, phase_plan=phase or None)
        except qft_overlay.QftOverlayRefused as error:
            refuse("R:qft-design", str(error))

    fams = _reference_family_rotations(full, design_census(None)["families"], measured)
    twiddle_fams = [f for f, c in fams.items() if c["construction"] == "native" and f not in families_named]
    k = leaf["maxLeafBits"]
    # A leaf step or family whose every leaf is wider than max_leaf_bits keeps all its rotations, priced by `rest` (the
    # leaf's rule leaf by leaf); an explicit catalytic step keeps phase_overlay's refusal of a step with no catalytic shape.
    occurrences, wide_steps = {}, []
    for s in leaf_steps:
        calls, shapes = _step_shapes(P, full, s)
        if _all_wide(shapes, k):
            wide_steps.append(s)
        else:
            occurrences[s] = _occurrences(shapes, calls, k)
            if k is not None:
                cutoffs[s] = k
    for f in twiddle_fams:
        shapes = _shapes_of(_twiddles_of(P, full, fams[f]["width"]))
        if not _all_wide(shapes, k):
            occurrences[f"qft:{f}"] = _occurrences(shapes, fams[f]["count"], k)
    need(occurrences, "R:leaf-cma-none", f"max_leaf_bits {k} leaves no catalytic leaf anywhere in the run: the leaf is "
                                         "its rest method's rotations leaf, declare that one")
    shares = group_allowances(leaf, occurrences)
    allowances = {s: overrides[s] if s in overrides else shares[s] for s in STEPS if s in overrides or s in shares}
    # The twiddle groups first (they need only the design's families), so a refused group refuses before the steps'
    # per-round enumeration runs.
    groups, wide_groups = {}, {}
    for f in twiddle_fams:
        c = fams[f]
        leaves = _twiddles_of(P, full, c["width"])
        per_call = sum((lx + lz) * m for (_t, lx, lz), m in leaves.items())
        need(per_call * c["count"] == c["rotations"], "R:leaf-cma-census",
             f"QFT family {f!r}: its twiddle leaves hold {per_call * c['count']} rotation sites, but its part has "
             f"{c['rotations']}")
        if f"qft:{f}" not in shares:
            wide_groups[f] = c["rotations"]
            continue
        label, allowance = shares[f"qft:{f}"]
        groups[f] = group_plan(f"qft:{f}", leaves=leaves, calls=c["count"], max_error=label, allowance=allowance,
                               cutoff=leaf["maxLeafBits"])

    def phase_refuse(message):
        refuse("R:leaf-cma", message)

    step_plans = po.phase_plan(P, full, allowances, refuse=phase_refuse, cutoffs=cutoffs) if allowances else {}
    j = design_census(step_plans)
    need(_reference_family_rotations(full, j["families"], measured) == fams, "R:leaf-census",
         "the design's family census moved when the steps were added")
    designed = set(j["substituted"])
    designed_claim = sum((Fraction(e["allowance"]) for f, e in j["families"].items() if f in designed), Fraction(0))
    family_bounds = sum((qft_overlay.band_error(int(e["width"]), int(e["count"]), int(e["kMax"]) + 1)
                         for f, e in j["families"].items() if f in designed), Fraction(0))
    need(family_bounds <= designed_claim, "R:ledger", "a QFT family's bound exceeds its allowance")
    need(step_plans or groups or wide_steps or wide_groups, "R:leaf-no-site",
         "every PhaseProduct leaf site of the run is overridden")
    base, rotations = int(j["TBase"]), int(j["rotations"])
    for g in groups.values():
        base += g["shellDeltaT"] + g["rowsT"]
        rotations -= g["sitesRemoved"]

    def qubits_of(b):
        sites = qft_overlay._site_extras(fa, P, full, measured)
        workspace = {f: (None if e["construction"] == "banded" else int(e["workspaceQubits"]))
                     for f, e in j["families"].items() if f in designed}
        leafq = {}
        for s, p in step_plans.items():
            ph = po.STEP_PHASE[s]
            leafq[ph] = max(leafq.get(ph, 0), int(p["leafQubits"]))
        for f, g in groups.items():
            leafq[f] = int(g["leafQubits"])
        extra = qft_overlay.site_excess(sites, peak_extra, workspace, lambda c, m: need(c, "R:qubits", m), leaf=leafq)
        return q0 + b + extra, extra, q0

    step_rot = fo._step_parts(full)
    scopes: Dict[str, Dict[str, Any]] = {}
    for f, c in fams.items():
        if f in families_named:
            scopes[f] = dict(c, method=families_named[f])
    for s in STEPS:
        if s in steps_named:
            scopes[s] = {"rotations": step_rot[s], "method": steps_named[s], "construction": "coherent part"}
        elif s in step_plans and step_plans[s].get("rotationSites"):
            method = leaf["rest"] if s in leaf_steps else fo.DEFAULT
            scopes[f"wide:{s}"] = {"rotations": int(step_plans[s]["rotationSites"]), "method": method,
                                   "construction": "leaves wider than max_leaf_bits"}
    for s in wide_steps:
        scopes[f"wide:{s}"] = {"rotations": step_rot[s], "method": leaf["rest"],
                               "construction": "every leaf wider than max_leaf_bits"}
    for f, g in groups.items():
        if g["rotationSites"]:
            scopes[f"wide:qft:{f}"] = {"rotations": int(g["rotationSites"]), "method": leaf["rest"],
                                       "construction": "leaves wider than max_leaf_bits"}
    for f, n in wide_groups.items():
        scopes[f"wide:qft:{f}"] = {"rotations": int(n), "method": leaf["rest"],
                                   "construction": "every leaf wider than max_leaf_bits"}
    other = (int(full["widths"]["xW"]) - 1 if measured else 0) + sum(
        c["rotations"] for f, c in fams.items() if f not in families_named and c["construction"] == "banded")
    _rest(scopes, other, glob)
    entries = [(s, p, "stepOverride" if s in overrides else "step") for s, p in step_plans.items()] + \
        [(f"qft:{f}", g, "qftTwiddles") for f, g in groups.items()]
    return _cma_finish(
        route="reference-measured" if measured else "reference-coherent", leaf=leaf, base=base, rotations=rotations,
        claims={"qftFamilies": designed_claim}, bounds_fixed=family_bounds, groups=entries,
        b_other=int(j["catalyst"]["b"]) if j["catalyst"] else 0, qubits_of=qubits_of, scopes=scopes, glob=glob,
        extra_params={"families": [_family_json(f, e) for f, e in sorted(j["families"].items())]},
        evidence={"groups": groups, "phaseSteps": po.block_of(step_plans, qft_overlay._upper_float) if step_plans else None},
        wide={**{s: (step_rot[s], EXACT) for s in wide_steps}, **{f"qft:{f}": (n, EXACT) for f, n in wide_groups.items()}})


def _group_json(key: str, g, kind: str) -> Dict[str, Any]:
    """One CMA site group's realised record (a step's plan or a twiddle group's), scalars only."""
    from .phase_overlay import RULE_PHASE
    out = {"site": key, "kind": kind, "rule": g.get("rule", RULE_PHASE), "angle": g.get("angle", EXACT),
           "maxError": g["maxError"], "calls": int(g["calls"]),
           "leaves": int(g["leaves"]), "sitesRemoved": int(g["sitesRemoved"]),
           "rotationSites": int(g.get("rotationSites") or 0), "shellDeltaT": int(g["shellDeltaT"]),
           "rowsT": int(g["rowsT"]), "W": int(g["W"]), "ands": int(g["ands"]), "nuLo": int(g["nuLo"]),
           "allowance": str(g["allowance"]), "units": str(g["units"]), "bound": str(g["bound"]),
           "errorBound": qft_overlay._upper_float(g["bound"]), "leafQubits": int(g["leafQubits"]),
           "controlled": bool(g.get("controlled"))}
    if "G" in g:
        out["G"] = int(g["G"])
    else:
        out["Gs"] = [int(e["G"]) for e in g["shapes"] if e["catalytic"]]
    if g.get("maxLeafBits") is not None:
        out["maxLeafBits"] = int(g["maxLeafBits"])
    if g.get("turnsSha256"):
        out["turnsSha256"] = _sha(g["turnsSha256"])
    return out


def _shapes_json(key: str, g) -> list:
    """`[{site, n, lx, lz, W, G, catalytic, leaves, ands?}]`: every leaf shape of a group, with the (W, G) it is added at
    (a single-shape group's one G; a per-shape group's own G_s and Ands; a wide shape keeps its rotations)."""
    W = int(g["W"])
    if "shapes" in g:
        return [{"site": key, "n": e["n"], "lx": e["lx"], "lz": e["lz"], "W": W, "G": e.get("G"),
                 "catalytic": e["catalytic"], "sites": int(e["sites"]),
                 **({"ands": int(e["ands"])} if e["catalytic"] else {})} for e in g["shapes"]]
    calls = int(g["calls"])
    return [{"site": key, "n": lx + lz, "lx": lx, "lz": lz, "W": W, "G": int(g["G"]), "catalytic": True,
             "sites": (lx + lz) * m * calls} for lx, lz, m, _shell, _board in g["leafShapes"]]


def _family_json(f: str, e) -> Dict[str, Any]:
    return {"family": f, "construction": e.get("construction"), "width": e.get("width"), "count": e.get("count"),
            "kMax": e.get("kMax"), "allowance": e.get("allowance")}


def _shapes_of_products(P, full, products) -> Counter:
    """Counter{(lx, lz): leaves} of the plain products `products` = Counter{(a, b): count} under the policy's recursion."""
    out = Counter()
    for (a, b), m in products.items():
        for x in _product_fact(P, full, a, b):
            out[(x["lx"], x["lz"])] += x["leaves"] * m
    return out


def hybrid_row_leaves(P, full, row):
    """(angle, leaves or shapes, controlled) of ONE call of a hybrid census row: a native `qft` row's twiddles with exact
    turns (`twiddle_leaves`); a `scaled_qft` row (PolicyQFT's census, its turns scaled), an `approx_qft` row (the
    truncated CT's twiddles, `hybrid_census.twiddles`), a plain or balanced product row (balanced through the frozen
    reference body, `hybrid_census.expand_balanced`) as leaf shapes for the worst-case-angle bound. The leaf sites must be
    the row's own rotations."""
    from . import hybrid_census as hc
    t, a, b = row["template"], int(row["xw"]), int(row["zw"])
    controlled = False
    if t == "qft":
        leaves = _twiddles_of(P, full, a)
        sites = sum((lx + lz) * m for (_t, lx, lz), m in leaves.items())
        out = (EXACT, leaves)
    else:
        if t == "scaled_qft":
            shapes = Counter()
            for (_t, lx, lz), m in _twiddles_of(P, full, a).items():
                shapes[(lx, lz)] += m
        elif t == "approx_qft":
            shapes = _shapes_of_products(P, full, Counter(hc.twiddles(a, int(row["t"]))))
        elif t in ("phase_product", "cphase_product"):
            shapes, controlled = _shapes_of_products(P, full, Counter({(a, b): 1})), t == "cphase_product"
        elif t in hc.BALANCED:
            subs = hc.expand_balanced(hc.board_lp(P), (t, a, b, *row["caps"]))
            names = {name for (name, _x, _z), _m in subs}
            need(len(names) == 1, "R:leaf-census", f"balanced row {row['slot']} mixes {sorted(names)}")
            controlled = names == {"cphase_product"}
            shapes = _shapes_of_products(P, full, Counter({(x, z): m for (_n, x, z), m in subs}))
        else:
            refuse("R:leaf-census", f"hybrid row {row['slot']}: {t!r} is not a leaf site template")
        sites = sum((lx + lz) * m for (lx, lz), m in shapes.items())
        out = (WORST, shapes)
    need(sites == int(row["rotations"]), "R:leaf-cma-census",
         f"hybrid row {row['slot']} ({t}): its leaves hold {sites} rotation sites, but the row has {row['rotations']}")
    return (*out, controlled)


def _cma_hybrid(P, full, view_full, leaf, bound, fallback):
    """The CMA leaf beside the HRS-PP-hybrid: one group per leaf census row (and the coherent exponent IQFT), exact turns
    on its native `qft` rows and the IQFT, the worst-case-angle bound on the others (their exact turns are not derived);
    one division of the
    pool over the hybrid's own claims (family allowances, b_CT, b_cmp) and the groups'; one register."""
    fo = _fo()
    from . import hybrid_census as hc
    h = view_full.get("hybrid")
    need(h is not None, "R:leaf-route", "the hybrid's projection is not on the view")
    readout = bound.readout
    route = fo.HYBRID_ROUTES.get(h.get("mode"))
    need(route == f"hybrid-{readout}", "R:leaf-route", f"the hybrid projection {h.get('mode')!r} is not the {readout} run")
    families_named, steps_named, glob = _split_fallback(fallback)
    need(steps_named.get("step4", fo.DEFAULT) == fo.DEFAULT, "R:cmp-step4-method",
         "a Step 4 synthesis method beside the HRS-PP-hybrid")
    R = int(h["rounds"])
    named_slots = {s for f in families_named for s in hc.QFT_FAMILY_SLOTS[f]
                   + (hc.QFT_FAMILY_SLOTS["cmpScaled"] if f == "comparator" else ())}
    named_slots |= {s for st in steps_named for s in fo.HYBRID_STEP_SLOTS[st]}
    member_slots = {m["slot"] for e in (h.get("families") or {}).values() for m in e["members"]}
    templates = ("qft", "scaled_qft", "approx_qft") + HYBRID_PRODUCT_TEMPLATES
    rows = [r for r in h["census"] if r["template"] in templates and r["slot"] not in named_slots | member_slots]
    k = leaf["maxLeafBits"]
    row_leaves = {r["slot"]: hybrid_row_leaves(P, full, r) for r in rows}
    occurrences = {f"hybrid:{r['slot']}": _occurrences(_shapes_of(row_leaves[r["slot"]][1]), R * int(r["perRound"]), k)
                   for r in rows if not _all_wide(row_leaves[r["slot"]][1], k)}
    iqft_wide = readout == "coherent" and _all_wide(_twiddles_of(P, full, int(full["widths"]["xW"])), k)
    if readout == "coherent" and not iqft_wide:
        occurrences["hybrid:iqft"] = _occurrences(_shapes_of(_twiddles_of(P, full, int(full["widths"]["xW"]))), 1, k)
    need(occurrences, "R:leaf-cma-none", f"max_leaf_bits {k} leaves no catalytic leaf anywhere in the run")
    shares = group_allowances(leaf, occurrences)
    groups = []
    wide_rows = {}
    for r in rows:
        angle, what, controlled = row_leaves[r["slot"]]
        label = f"hybrid:{r['slot']}"
        if label not in shares:
            wide_rows[label] = R * int(r["perRound"]) * int(r["rotations"])
            continue
        me, allowance = shares[label]
        g = group_plan(label, calls=R * int(r["perRound"]), max_error=me, allowance=allowance,
                       cutoff=leaf["maxLeafBits"], controlled=controlled,
                       **({"leaves": what} if angle == EXACT else {"shapes": what}))
        groups.append((label, dict(g, slot=r["slot"], template=r["template"]), "hybridRow"))
    if readout == "coherent" and iqft_wide:
        wide_rows["hybrid:iqft"] = int(h["iqftRotations"])
    elif readout == "coherent":
        xW = int(full["widths"]["xW"])
        leaves = _twiddles_of(P, full, xW)
        need(sum((lx + lz) * m for (_t, lx, lz), m in leaves.items()) == int(h["iqftRotations"]), "R:leaf-cma-census",
             "the coherent exponent IQFT's twiddle leaves are not its rotations")
        me, allowance = shares["hybrid:iqft"]
        g = group_plan("hybrid:iqft", leaves=leaves, calls=1, max_error=me, allowance=allowance,
                       cutoff=leaf["maxLeafBits"])
        groups.append(("hybrid:iqft", dict(g, slot="iqft", template="qft"), "hybridRow"))
    need(groups or wide_rows, "R:leaf-no-site", "every PhaseProduct leaf site of the hybrid is overridden")
    base = int(h["TBase"]) + sum(g["shellDeltaT"] + g["rowsT"] for _k, g, _kind in groups)
    rotations = int(h["rotations"]) - sum(g["sitesRemoved"] for _k, g, _kind in groups)
    full_scopes, leaf_keys = _hybrid_leaf_scopes(h, fo.DEFAULT, families_named, steps_named, glob, readout)
    scopes = {k: v for k, v in full_scopes.items() if k not in leaf_keys}
    need({f"hybrid:{g['slot']}" for _k, g, _kind in groups} | set(wide_rows) == set(leaf_keys), "R:leaf-census",
         "the CMA groups are not the hybrid's leaf sites")
    for k, n in wide_rows.items():
        scopes[f"wide:{k}"] = {"rotations": int(n), "method": leaf["rest"],
                               "construction": "every leaf wider than max_leaf_bits"}
    for k, g, _kind in groups:
        if g["rotationSites"]:
            scopes[f"wide:{k}"] = {"rotations": int(g["rotationSites"]), "method": leaf["rest"],
                                   "construction": "leaves wider than max_leaf_bits"}
    led = h["budget"]["ledger"]
    claims = {"qftFamilies": Fraction(h["budget"]["allowances"]), "hybridCT": Fraction(led["hybridCT"]),
              "comparator": Fraction(led["comparator"])}
    b_f = int(h["catalyst"]["b"]) if h.get("catalyst") else 0

    def qubits_of(b):
        terms = dict(h["timeline"]["designedTerms"])
        iqft = 0
        for _k, g, _kind in groups:
            if g["slot"] == "iqft":
                iqft = int(g["leafQubits"])
            else:
                need(g["slot"] in terms, "R:qubits", f"hybrid row {g['slot']} has no timeline term")
                terms[g["slot"]] = int(terms[g["slot"]]) + int(g["leafQubits"])
        candidates = [bound.peak_extra + int(h["workspaceQubits"]), *terms.values()]
        if readout == "coherent":
            candidates.append(int(bound.exponent_qft_peak) + iqft)
        new_peak = max(candidates)
        return bound.base + new_peak + b, new_peak - bound.peak_extra, bound.base + bound.peak_extra

    return _cma_finish(route=route, leaf=leaf, base=base, rotations=rotations, claims=claims,
                       bounds_fixed=sum(claims.values(), Fraction(0)), groups=groups, b_other=b_f, qubits_of=qubits_of,
                       scopes=scopes, glob=glob, extra_params={"hybridT": float(h["T"]), "hybridQubits": int(h["qubits"])},
                       evidence={"groups": {k: g for k, g, _kind in groups}},
                       wide={k: (n, EXACT if k == "hybrid:iqft" else row_leaves[k[len("hybrid:"):]][0])
                             for k, n in wide_rows.items()})


# ============================================================================ the entry point
def price(P, full, view_full, leaf, *, design=None, measured: bool = False, hybrid=None,
          fallback=None) -> Dict[str, Any]:
    """`{"leaf": the fullRun.leaf block, "expected": the fullRun.expected block or None, "detail": the receipt's
    evidence}` of a declared leaf on the full board, on top of the view's frozen blocks."""
    lf = leaf_of(leaf)
    _check(full)
    need("aqft" not in view_full, "R:leaf-aqft",
         "a PhaseProduct leaf beside an approximate-QFT driver is not priced (Lean's leafAqft for the catalytic forms; "
         "no composition is built for the rotations form)")
    need("primitive" not in view_full, "R:leaf-twice", "a PhaseProduct leaf beside a full-board primitive")
    if hybrid is not None:
        need(design is None, "R:leaf-route", "the hybrid carries its own design")
        readout = hybrid.readout
        need(measured == (readout == "measured"), "R:leaf-route", "a measured hybrid is priced beside the measured readout")
        h = view_full.get("hybrid")
        need(h is not None, "R:leaf-route", "the hybrid's projection is not on the view")
        if lf["form"] == "cma":
            return _cma_hybrid(P, full, view_full, lf, hybrid, fallback)
        return _rotations_hybrid(P, full, view_full, lf, fallback=fallback, readout=readout)
    if lf["form"] == "cma":
        return _cma_reference(P, full, view_full, lf, design=design, measured=measured, fallback=fallback)
    return _rotations_reference(P, full, view_full, lf, design=design, measured=measured, fallback=fallback)


def project(P, full, view_full, leaf, *, design=None, measured: bool = False, hybrid=None,
            fallback=None) -> Dict[str, Any]:
    """The `fullRun["leaf"]` block (`forshor.phase-leaf-price/v1`) of a declared leaf on the full board."""
    return price(P, full, view_full, leaf, design=design, measured=measured, hybrid=hybrid, fallback=fallback)["leaf"]


def ledger_holds(block: Dict[str, Any]) -> bool:
    """Every claim of a published leaf block's ledger within the pool, re-added from its exact strings."""
    led = block["ledger"]
    pool = Fraction(led["pool"])
    if block["form"] == "rotations":
        total = sum((Fraction(v) for v in led["claims"].values()), Fraction(0)) + Fraction(led["synthesis"])
    else:
        total = Fraction(led["claimed"]) + Fraction(led["gradientPrepare"]) + Fraction(led["synthesis"])
        if Fraction(led["bounds"]) > total:
            return False
    return total == Fraction(led["total"]) and total <= pool


# ============================================================================ the lift: catalyticB2 beside a global method
def _rs_pool_of_explicit(coherent, census, prim, scope, *, hybrid: bool) -> int:
    """The rotations of an explicit-Ross-Selinger scope that stay rotations in catalyticB2's projection (its non-leaf
    rotations): a banded reference family's band; a hybrid family's banded members and its non-leaf rows. A step's and a
    native family's rotations are B2 kicks: none."""
    fo = _fo()
    if scope in fo.STEPS:
        return 0
    if not hybrid:
        e = (prim.get("families") or {}).get(scope)
        return int(e["bandedRotations"]) * int(e["count"]) if e and e.get("construction") == "banded" else 0
    from . import hybrid_census as hc
    R = int(census["rounds"])
    slots = hc.QFT_FAMILY_SLOTS[scope] + (hc.QFT_FAMILY_SLOTS["cmpScaled"] if scope == "comparator" else ())
    members = (census.get("families") or {}).get(scope, {}).get("members", [])
    member_slots = {m["slot"] for m in members}
    from .full_board_primitive import HYBRID_B2_TEMPLATES
    out = sum(int(m.get("bandedRotations", 0)) * int(m["count"]) for m in members if m.get("construction") == "banded")
    out += sum(R * int(r["perRound"]) * int(r["rotations"]) for r in census["census"]
               if r["slot"] in slots and r["slot"] not in member_slots and r["template"] not in HYBRID_B2_TEMPLATES)
    return out


def expected_with(policy, coherent, view_full, rotations) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """(`fullRun.expected`, `fullRun.synthesis`) for a full run whose catalyticB2 projection is
    `view_full["primitive"]`, with synthesis methods. Without a global method this is
    `full_board_primitive.expected_with`, unchanged. With one, the pair is priced (it was refused before the leaf existed): the global method prices the
    rotations B2 does not kick and the named scopes do not take (the feed-forward phases, a banded family's rotations,
    the hybrid's phase gradients and `leading_qft` phases) and the gradient's b - 3 preparation rotations; B2's projection
    is the base, its one division of the pool and its eps unchanged (each rotation keeps eps_B2)."""
    from . import expected_t, full_board_primitive as fbp
    fo = _fo()
    rotations = dict(rotations or {})
    glob = rotations.get(fo.GLOBAL, fo.DEFAULT)
    if glob == fo.DEFAULT:
        return fbp.expected_with(policy, coherent, view_full, rotations)
    prim = view_full["primitive"]
    need(prim["primitive"] == "catalyticB2", "R:primitive-expected", "only catalyticB2 is a full-board primitive")
    need(fbp.kept_scopes(rotations) == list(prim.get("keptScopes", [])), "R:primitive-expected",
         f"the synthesis scopes {fbp.kept_scopes(rotations)} are not the ones the primitive projection kept as rotations "
         f"({prim.get('keptScopes')})")
    hybrid = "hybrid" in view_full
    route = ("hybrid-measured" if view_full["hybrid"].get("mode") == "hrs-pp-hybrid-measured" else "hybrid-coherent") \
        if hybrid else "reference-measured"
    census = view_full["hybrid"] if hybrid else (view_full.get("readoutQft") or view_full.get("readout"))
    need(census is not None, "R:fallback-route", "a full-run design is offered beside the semiclassical readout only")
    named = {k: v for k, v in rotations.items() if k != fo.GLOBAL and v != fo.DEFAULT}
    counts = fo.sites_of(coherent, census, named, route=route) if named else {}
    kept = sum(int(c["rotations"]) for c in counts.values())
    explicit = sum(_rs_pool_of_explicit(coherent, census, prim, k, hybrid=hybrid)
                   for k, v in rotations.items() if k != fo.GLOBAL and v == fo.DEFAULT)
    rest = int(prim["rsRotations"]) - kept - explicit
    # The rest, independently: what B2 does not kick and no named scope takes.
    if hybrid:
        R = int(census["rounds"])
        from .full_board_primitive import HYBRID_B2_TEMPLATES
        from . import hybrid_census as hc
        names = set(rotations) - {fo.GLOBAL}
        taken = {s for f in names if f in fo.HYBRID_FAMILIES for s in hc.QFT_FAMILY_SLOTS[f]
                 + (hc.QFT_FAMILY_SLOTS["cmpScaled"] if f == "comparator" else ())}
        taken |= {s for st in names if st in fo.STEPS for s in fo.HYBRID_STEP_SLOTS[st]}
        members = {m["slot"] for e in (census.get("families") or {}).values() for m in e["members"]}
        want = R * int(census["core"]["gradientRotations"]) + (R - 1 if route == "hybrid-measured" else 0)
        want += sum(R * int(r["perRound"]) * int(r["rotations"]) for r in census["census"]
                    if r["slot"] not in taken and r["slot"] not in members and r["template"] not in HYBRID_B2_TEMPLATES)
        want += sum(int(m.get("bandedRotations", 0)) * int(m["count"]) for f, e in (census.get("families") or {}).items()
                    if f not in names for m in e["members"] if m.get("construction") == "banded")
    else:
        want = int(coherent["widths"]["xW"]) - 1 + sum(
            int(e["bandedRotations"]) * int(e["count"]) for f, e in (prim.get("families") or {}).items()
            if f not in rotations and e.get("construction") == "banded")
    need(rest == want and rest >= 0, "R:primitive-expected",
         f"the global method's {rest} rotations are not the run's {want} non-leaf rotations")
    counts[fo.REST] = {"rotations": rest, "method": glob, "construction": "every rotation catalyticB2 does not kick"}
    base = {"T": prim["T"], "qubits": prim["qubits"], "rotations": prim["rsRotations"],
            "tPerRotation": prim["tPerRotation"], "eps": prim["eps"], "budget": prim["budget"], "mode": prim["mode"],
            "catalyst": prim["catalyst"]}
    detail = fo.project(base, counts, route=route)
    block = expected_t.compose({"T": base["T"], "qubits": base["qubits"]}, fo.terms(detail))
    need(abs(block["T"] - detail["tExpected"]) <= 1e-9 * detail["tExpected"] and block["qubits"] == detail["qubits"],
         "R:fallback-census", "the published terms do not reproduce the priced expected T")
    return block, fo.synthesis_of(detail, rotations)
