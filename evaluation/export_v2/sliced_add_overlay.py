"""The bit-sliced adder option: a PhaseProduct submission may declare that every shifted `addScaled` is ONE adder.

`AddScaled dst src neg sh` is `dst := dst + 2^sh * src (mod 2^w2)`. Under this option it is one modular adder of width
`w2 - sh`: the low `w2 - sh` bits of `src` are added into the high `w2 - sh` bits of `dst`. The shifted source is never
formed. `sh = 0` is unchanged; `w2 - sh == 1` is one CNOT (Qualtran's `Add(QInt(1))` is degenerate); `w2 - sh <= 0` adds
nothing (the source is shifted out of the register).

What the engine charges instead, on its two paths (survey: section 2.1):

  * the full-run path (`l2q_full.cost_conventions.level_callees`): `Add(QInt(w2))`, or `Subtract(QInt(w2))` for a negated
    source, and nothing for the shift (the structure pads a zero view);
  * the PhaseProduct board path (`tcost.bloqs._level_call_graph`): `Add(QInt(W2))` or `AddNegSrcW(W2)` PLUS `ShiftL(W2, sh)`
    and `ShiftR(W2, sh)` (`sh` CNOTs each).

This module prices the DIFFERENCE and applies it on top of the engine's UNMODIFIED output, exactly as the other overlays do.
Nothing under `evaluation/engine/` or `evaluation/estimator/` changes (any edit there starts a new epoch). The engine's own
bloq pricing functions price both sides of every difference (`Add`, `Subtract`, `AddNegSrcW`, `ShiftL`, `ShiftR`, `CNOT`
through `QECGatesCost` and `CNOTCount`); no closed form of T is written here.

The saving is read from the policy's own table operations. The engine's census keeps only the count of shifted adds, not
their shifts, so this module walks `table.ops` per level: `nodes x sides x (the per-op difference)`. The levels are the
engine's own (`PhasePolicy.step` for the full run, `tcost.tables.chain_for` for the board).

WHERE THE SAVING ENTERS. Only in the coherent census. `adjust_full` corrects the engine's coherent result (`T_base`, `T`,
`toffoli`, `clifford`, `cnot`, `gate_counts`, `parts`, `usage`, the grid-leaf and scanned-width cross-checks, `end_to_end`), and
`SlicedProvider` hands every overlay the same sliced currency for a phase-product site and for a QFT (`site_cost`, `qft_cost`),
so the semiclassical readout (which removes the exponent IQFT it re-prices with `qft_cost`) and the QFT designs (which
substitute a family for the native `PolicyQFT(w)` it prices with `qft_cost`) subtract and substitute in the same currency.
Overlays do not stack: no second saving is ever subtracted from an overlay's result, and `mapping.ranked_price_of` picks the
ranked block as before. The annotation `slicedAdd` that rides beside the ranked block is evidence, not a price.

WHAT DOES NOT CHANGE: rotations, the rotation precision, the T per rotation, and every qubit field (`qubits_peak`,
`peak_extra`, `qubits_layout`). The board's Q comes from `policy_peak`, where a table that adds charges one scratch qubit
whatever the adder's width. The literal Lean tier (`cross_checks.literal_lean`, `literal_lean_T`) is Lean's own resource model at
the pinned verifier, which the option does not change, so it is left as the engine priced it.

REFUSED BY NAME (`R:sliced-...`, see `REFUSALS`): the HRS-PP hybrid comparator, the approximate-QFT driver, the standalone and
the full-board primitive, the synthesis methods, catalytic phase-product steps in a design, a tree submission, the
PhaseTripleProduct board. Each re-derives table arithmetic from a census or a schedule of its own that this rule does not
cover, so pricing it would be a silent guess.
"""
from __future__ import annotations

from collections import Counter
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import engine, epoch, pp_provider
from .canon import epoch_of

EPOCH = "ab1f8887b1b50e56"
RULE = "sliced-shifted-add-v1"

#: The gate channels of the engine's `gate_counts` (`fullalg._gate_counts`).
CHANNELS = ("and", "toffoli", "cswap", "t", "rotation", "clifford", "measurement", "cnot")

#: Every combination this rule refuses, by stable name. The message always starts with the name.
REFUSALS = {
    "R:sliced-hybrid": "the bit-sliced adder is not priced beside the HRS-PP-hybrid comparator: the comparator prices table "
                       "arithmetic from its own census (`hybrid_census`), which this rule does not slice",
    "R:sliced-aqft": "the bit-sliced adder is not priced beside the approximate-QFT driver: the driver prices its multiplication "
                     "from its own tables (`aqft_overlay`), which this rule does not slice",
    "R:sliced-primitive": "the bit-sliced adder is not priced beside a standalone primitive: the primitive's schedule prices "
                          "table adders through its own call graph and takes its qubit peak from adder width",
    "R:sliced-full-primitive": "the bit-sliced adder is not priced beside the full-board primitive (catalyticB2): it prices "
                               "table adders through the primitive's own schedule",
    "R:sliced-synthesis": "the bit-sliced adder is not priced beside a synthesis method (fallback, mixed fallback, direct): "
                          "the expected-T terms are priced on the unsliced census",
    "R:sliced-phase-step": "the bit-sliced adder is not priced beside catalytic phase-product steps: a step replaces a phase "
                           "product and prices its shell arithmetic from the unsliced table census",
    "R:sliced-leaf": "the bit-sliced adder is not priced beside a PhaseProduct leaf (rotations, uniform or cma): the leaf "
                     "prices every phase-product site from the unsliced table census",
    "R:sliced-tree": "the bit-sliced adder is not priced on a tree submission: a tree's own recursion carries its own "
                     "arithmetic census",
    "R:sliced-ptp": "the bit-sliced adder is declared on PhaseProduct submissions: the PhaseTripleProduct board is not priced "
                    "under it",
    "R:sliced-lean-peak": "a full-board Q is labelled as Lean-evaluated only for the circuit Lean's proof states, and a "
                          "bit-sliced adder circuit is a different one",
    "R:sliced-reference": "the bit-sliced adder requires the current exact reference price",
}


def _refuse(name: str, detail: str = "") -> None:
    raise ValueError(f"{name}: {REFUSALS[name]}" + (f" ({detail})" if detail else ""))


def rule_fingerprint() -> str:
    return sha256(Path(__file__).read_bytes()).hexdigest()


def declared(sliced: Any) -> Tuple[str, str]:
    """`(declaration, sourceSha256)` of the `sliced` argument: a dict `{"declaration": str, "sourceSha256": str}`."""
    if not isinstance(sliced, dict) or set(sliced) != {"declaration", "sourceSha256"} or not all(
            isinstance(sliced[k], str) and sliced[k] for k in sliced):
        raise ValueError("the bit-sliced adder is declared as {'declaration': <str>, 'sourceSha256': <str>}")
    return sliced["declaration"], sliced["sourceSha256"]


def check_request(sliced: Any, *, boards=(), tree: bool = False, hybrid: Any = None, aqft: Any = None, primitive: Any = None,
                  full_primitive: Any = None, fallback: Any = None, design: Any = None, leaf: Any = None) -> None:
    """Refuse, by name, every combination the option does not compose with. Nothing is priced when this raises."""
    declared(sliced)
    if tree:
        _refuse("R:sliced-tree")
    if "ptp" in list(boards):
        _refuse("R:sliced-ptp")
    if leaf is not None:
        _refuse("R:sliced-leaf")
    if hybrid is not None:
        _refuse("R:sliced-hybrid")
    if aqft is not None:
        _refuse("R:sliced-aqft")
    if primitive:
        _refuse("R:sliced-primitive")
    if full_primitive is not None:
        _refuse("R:sliced-full-primitive")
    if fallback:
        _refuse("R:sliced-synthesis")
    if design is not None:
        from .phase_overlay import parse_phase
        steps = sorted(parse_phase(design))
        if steps:
            _refuse("R:sliced-phase-step", f"steps {steps}")


# ------------------------------------------------------------------------------------------------------- one op's price
def _require_epoch() -> None:
    if epoch_of(epoch.model_of()) != EPOCH:
        raise ValueError(f"the bit-sliced adder rule is qualified against engine model {EPOCH} only; this tree's model is "
                         f"{epoch_of(epoch.model_of())}")


@lru_cache(maxsize=None)
def _cost(bloq: Any, path: str) -> Tuple[Tuple[str, int], ...]:
    """The engine's own price of one bloq: its gate channels (`fullalg._gate_counts`) and `T`, the rotation-free T of the
    path's currency (the full run's `cost_conventions.split`, the board's `sto_currency.t_from_counts` at zero rotation price).
    `bloq` None is nothing."""
    out = {c: 0 for c in CHANNELS}
    out["T"] = 0
    if bloq is not None:
        from qualtran.resource_counting import QECGatesCost, get_cost_value
        from tcost.counts import CNOTCount
        g = get_cost_value(bloq, QECGatesCost())
        rot = g.rotation
        out.update({"and": int(g.and_bloq), "toffoli": int(g.toffoli), "cswap": int(g.cswap), "t": int(g.t),
                    "rotation": int(sum(rot.values()) if isinstance(rot, dict) else rot), "clifford": int(g.clifford),
                    "measurement": int(g.measurement), "cnot": int(get_cost_value(bloq, CNOTCount()))})
        if out["rotation"]:
            raise ValueError(f"{bloq} holds a rotation; an adder must not")
        if path == "full":
            out["T"] = int(g.total_t_count(ts_per_rotation=0))
        else:
            import sto_currency as sc
            out["T"] = int(out["t"] + sc.TS_PER_TOFFOLI * (out["toffoli"] + out["and"] + out["cswap"]))
    return tuple(out.items())


def _leaf(path: str, m: int, neg: bool) -> Any:
    """The one gate-level bloq of a modular add on `m` bits: None if `m <= 0` (shifted out of the register), a CNOT if
    `m == 1` (Qualtran's `Add(QInt(1))` is degenerate), else the engine's own adder for the path and sign."""
    from qualtran import QInt
    from qualtran.bloqs.arithmetic import Add, Subtract
    from qualtran.bloqs.basic_gates import CNOT
    if m <= 0:
        return None
    if m == 1:
        return CNOT()
    if path == "full":
        return Subtract(QInt(m)) if neg else Add(QInt(m))
    from tcost.bloqs import AddNegSrcW
    return AddNegSrcW(m) if neg else Add(QInt(m))


@lru_cache(maxsize=None)
def op_saving(path: str, w2: int, sh: int, neg: bool) -> Tuple[Tuple[str, int], ...]:
    """The engine's price of ONE shifted `addScaled` on ONE side at child width `w2`, less the price of the one adder of
    width `w2 - sh`, per channel and in `T`. `path` is "full" (`Add`/`Subtract(QInt(w2))`) or "board" (`Add(QInt(W2))` or
    `AddNegSrcW(W2)` plus `ShiftL(W2, sh)` and `ShiftR(W2, sh)`)."""
    if sh <= 0:
        raise ValueError("a shifted add has a shift of at least 1")
    from qualtran import QInt
    from qualtran.bloqs.arithmetic import Add, Subtract
    if path == "full":
        old = [Subtract(QInt(w2)) if neg else Add(QInt(w2))]
    elif path == "board":
        from tcost.bloqs import AddNegSrcW, ShiftL, ShiftR
        old = [AddNegSrcW(w2) if neg else Add(QInt(w2)), ShiftL(w2, sh), ShiftR(w2, sh)]
    else:
        raise ValueError(f"unknown path {path!r}")
    new = dict(_cost(_leaf(path, w2 - sh, neg), path))
    out = {k: -v for k, v in new.items()}
    for b in old:
        for k, v in _cost(b, path):
            out[k] += v
    return tuple(out.items())


# ------------------------------------------------------------------------------------------------------- vectors
def _zero() -> Dict[str, int]:
    out = {c: 0 for c in CHANNELS}
    out["T"] = 0
    return out


def _add(acc: Dict[str, int], vec: Any, m: int = 1) -> None:
    for k, v in (vec.items() if isinstance(vec, dict) else vec):
        acc[k] += m * v


def _shifted_ops(table: Any) -> Counter:
    """`Counter[(sh, neg)]` of the shifted `addScaled` operations of a table: an `l2q_full` table (operations are dicts) or a
    `tcost` table (tuples `("addScaled", dst, src, neg, sh)`)."""
    out: Counter = Counter()
    for op in table.ops:
        if isinstance(op, dict):
            if op["op"] == "addScaled" and int(op.get("shift", 0)) > 0:
                out[(int(op["shift"]), bool(op.get("negSrc")))] += 1
        elif op[0] == "addScaled" and int(op[4]) > 0:
            out[(int(op[4]), bool(op[3]))] += 1
    return out


class Level:
    """One recursion level of one root: its index, the adder (child) width, the nodes at this level, the sides, and the
    table's shifted ops `{(sh, neg): count per node per side}`."""
    __slots__ = ("level", "width", "nodes", "sides", "ops")

    def __init__(self, level, width, nodes, sides, ops):
        self.level, self.width, self.nodes, self.sides, self.ops = level, width, nodes, sides, ops

    def saving(self, path: str) -> Dict[str, int]:
        out = _zero()
        for (sh, neg), n in self.ops.items():
            _add(out, op_saving(path, self.width, sh, neg), self.nodes * self.sides * n)
        return out


def full_levels(lp: Any, wx: int, wz: int) -> List[Level]:
    """The levels of one phase-product site `(wx, wz)` under the l2q policy `lp`, as `PolicyPhaseProduct` descends them: each
    node of a level makes `q(k)` children at the child width, and every side runs the table's program."""
    out, nodes, level = [], 1, 0
    while True:
        s = lp.step(wx, wz)
        if s is None:
            return out
        T, w2 = s
        out.append(Level(level, int(w2), nodes, 2, _shifted_ops(T)))
        nodes *= int(T.census()["phaseProduct"])
        wx = wz = int(w2)
        level += 1


def board_levels(P: Any, n: int) -> List[Level]:
    """The levels of the single-product board's recursion at width `n`, as `site_engine.policy_view.levels` walks them."""
    from tcost import tables as tt
    from tcost.bloqs import arity
    sides = arity(P.mode)
    out, w, nodes = [], int(n), 1
    for i, T in enumerate(tt.chain_for(P, n)):
        w2 = int(T.child_width(w, P.widths))
        out.append(Level(i, w2, nodes, sides, _shifted_ops(T)))
        nodes *= tt.point_count(P.mode, T.k)
        w = w2
    return out


def _qft_twiddles(w: int, mult: int, acc: Counter) -> None:
    """Every twiddle phase product inside `qft(w)`: `(left + 1, right + 1)` at each split (`fullalg._qft_twiddles`,
    `policy_shor_price.PolicyQFT.build_call_graph`)."""
    todo = Counter({int(w): mult})
    while todo:
        v = max(todo)
        m = todo.pop(v)
        if v < 2:
            continue
        left, right = v // 2, v - v // 2
        acc[("phase_product", left + 1, right + 1)] += m
        todo[left] += m
        todo[right] += m


class Census:
    """The sliced saving of one band policy's sites, memoized: a phase-product site's levels and a QFT's twiddles."""

    def __init__(self, lp: Any):
        self.lp = lp
        self._levels: Dict[Tuple[int, int], List[Level]] = {}
        self._site: Dict[Tuple[str, int, int], Dict[str, int]] = {}

    def levels(self, a: int, b: int) -> List[Level]:
        key = (int(a), int(b))
        if key not in self._levels:
            self._levels[key] = full_levels(self.lp, *key)
        return self._levels[key]

    def site(self, name: str, a: int, b: int) -> Dict[str, int]:
        """The saving of one plain site: a (controlled) phase product, or `qft(a)` (`b` is 0)."""
        key = (name, int(a), int(b))
        if key not in self._site:
            if name in ("phase_product", "cphase_product"):
                out = _zero()
                for lv in self.levels(a, b):
                    _add(out, lv.saving("full"))
            elif name == "qft":
                out = _zero()
                twiddles: Counter = Counter()
                _qft_twiddles(a, 1, twiddles)
                for (nm, x, y), m in twiddles.items():
                    _add(out, self.site(nm, x, y), m)
            else:
                raise ValueError(f"not a priced site: {name}")
            self._site[key] = out
        return self._site[key]

    def roots(self, sites: Any) -> Counter:
        """The distinct phase products a run makes, `{(name, a, b): count}`, with every QFT's twiddles expanded
        (`fullalg.parts`' `roots`)."""
        roots: Counter = Counter()
        for (name, a, b), k in sites:
            if name == "qft":
                _qft_twiddles(a, k, roots)
            else:
                roots[(name, a, b)] += k
        return roots

    def per_level(self, roots: Counter, path: str = "full") -> List[Dict[str, Any]]:
        """The annotation's `perLevel`: for each (level, adder width, shift, sign) the nodes, the adders and the T saved, over
        every root (`roots`: `{(name, a, b): count}`)."""
        acc: Dict[Tuple[int, int, int, bool], List[int]] = {}
        for (name, a, b), k in roots.items():
            for lv in self.levels(a, b):
                for (sh, neg), n in lv.ops.items():
                    row = acc.setdefault((lv.level, lv.width, sh, neg), [0, 0, 0])
                    row[0] += k * lv.nodes
                    row[1] += k * lv.nodes * lv.sides * n
                    row[2] += k * lv.nodes * lv.sides * n * dict(op_saving(path, lv.width, sh, neg))["T"]
        return _rows(acc)


def _rows(acc: Dict[Tuple[int, int, int, bool], List[int]]) -> List[Dict[str, Any]]:
    return [{"level": lvl, "width": w, "nodes": v[0], "sh": sh, "neg": neg, "count": v[1], "savedT": float(v[2])}
            for (lvl, w, sh, neg), v in sorted(acc.items(), key=lambda kv: (kv[0][0], kv[0][1], kv[0][2], kv[0][3]))]


@lru_cache(maxsize=16)
def census_of(lp: Any) -> Census:
    return Census(lp)


def annotation(declaration: str, source_sha256: str, saved: Dict[str, int], per_level: List[Dict[str, Any]]) -> Dict[str, Any]:
    """The evidence block that rides beside the ranked block (`fullRun.slicedAdd`, `panel.slicedAdd`)."""
    return {"rule": RULE, "ruleSha256": rule_fingerprint(), "declaration": declaration, "sourceSha256": source_sha256,
            "savedT": float(saved["T"]), "savedClifford": int(saved["clifford"]), "savedCnot": int(saved["cnot"]),
            "perLevel": per_level}


# ------------------------------------------------------------------------------------------------------- the full run
def _check_reference(fa: Any, full: Dict[str, Any]) -> None:
    ok = (full.get("n") == fa.HERO_N and full.get("width_rule") == "exact" and full.get("negate") == fa.HEADLINE.negate
          and "parts" in full and "usage" in full)
    if not ok:
        _refuse("R:sliced-reference", "the detailed coherent result of the exact reference run is required")


def _scan_saving(fa: Any, pp: Any, n: int) -> Dict[str, int]:
    """The saving at upstream ForShor's scanned widths (`fullalg._scan_tier`'s run)."""
    ls = fa.lpol.with_width_rule(pp.lp, "scan")
    cs = fa.core_scan(int(n))
    cen = census_of(ls)
    out = _zero()
    for site, k in cs.raw_sites:
        for sub, m in fa.pr.expand_sites(ls, ((site, 1),), cs.balanced_doc, cs.widths):
            _add(out, cen.site(*sub), k * m)
    return out


def adjust_full(policy: Any, full: Dict[str, Any], sliced: Dict[str, str]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """The coherent result `full` (`fullalg.price_full(..., detail=True)`'s shape, as `pp.coherent`) with every shifted
    `addScaled` priced as one adder of width `w2 - sh`; and the annotation block. Returns `(adjusted, annotation)`;
    `full` is not modified. Every rotation field and every qubit field is carried over unchanged.

    The per-part and per-root rows are rebuilt with the same integer split and the same float expression as
    `fullalg.parts`, so `part.T == base + rotations * T_per_rotation` holds exactly as the overlays require, and the legacy
    rows are reproduced from the engine's own bloqs first (a refusal if they are not)."""
    import json
    _require_epoch()
    declaration, source = declared(sliced)
    eng = engine.load()
    fa = eng.fullalg
    _check_reference(fa, full)
    pp = pp_provider.of(policy)
    if isinstance(pp, SlicedProvider):
        pp = pp.base
    if pp.route != "policy":
        _refuse("R:sliced-tree")
    out = json.loads(json.dumps(full))
    cen = census_of(pp.lp)
    negate = full["negate"]
    spec = fa.HEADLINE.with_(negate=negate)
    tpr = full["T_per_rotation"]
    core = fa.core(int(full["n"]))
    TCost = fa.cc.TCost

    # the parts: one row per template call, plus the template's own arithmetic (unchanged)
    sites = list(core.raw_sites)
    rows = [r for r in out["parts"] if r["site"] != "own"]
    if len(rows) != len(sites):
        _refuse("R:sliced-reference", "the parts are not the template's calls")
    total = _zero()
    for row, (site, k) in zip(rows, sites):
        old, new, sav = fa.cc.ZERO, fa.cc.ZERO, _zero()
        for sub, m in pp.expand_sites(((site, 1),), core.balanced_doc, core.widths):
            legacy = pp.site_cost(sub, negate)
            s = cen.site(*sub)
            old = old + legacy.scale(m)
            new = new + TCost(legacy.base - s["T"], legacy.rot).scale(m)
            _add(sav, s, m)
        old, new = old.scale(k), new.scale(k)
        if row["T"] != old.base + old.rot * tpr or int(row["rotations"]) != old.rot:
            _refuse("R:sliced-reference", f"the part {row['part']!r} is not reproduced by the engine's own site costs")
        row["T"] = new.base + new.rot * tpr
        _add(total, sav, k)
    # the usage rows: every distinct root with its count
    roots = cen.roots(((s, k) for s, k in _expanded_sites(pp, core)))
    usage_by = {(u["site"], u["xw"], u["zw"]): u for u in out["usage"]}
    if set(usage_by) != set(roots) or any(usage_by[key]["count"] != k for key, k in roots.items()):
        _refuse("R:sliced-reference", "the usage rows are not the run's distinct phase products")
    for key, u in usage_by.items():
        legacy = pp.site_cost(key, negate).scale(u["count"])
        if u["T"] != legacy.base + legacy.rot * tpr:
            _refuse("R:sliced-reference", f"the usage row {key} is not reproduced by the engine's own site costs")
        u["T"] = (legacy.base - cen.site(*key)["T"] * u["count"]) + legacy.rot * tpr

    # the run: its census, price and gate counts
    saved_t = total["T"]
    new_base = int(full["T_base"]) - saved_t
    out["T_base"] = new_base
    out["T"] = new_base + int(full["rotations"]) * tpr
    out["toffoli"] = int(full["toffoli"]) - (total["and"] + total["toffoli"] + total["cswap"])
    out["clifford"] = int(full["clifford"]) - total["clifford"]
    out["cnot"] = int(full["cnot"]) - total["cnot"]
    out["gate_counts"] = {c: int(v) - total[c] for c, v in full["gate_counts"].items()}
    parts_total = out["T"]
    for r in out["parts"]:
        r["share"] = r["T"] / parts_total if parts_total else 0.0
    pp_t = sum(u["T"] for u in out["usage"]) or 1.0
    for u in out["usage"]:
        u["share"] = u["T"] / pp_t
    # cross-checks: the grid-leaf tier prices the same adders; the scanned-widths tier prices the same adders at its own widths;
    # the literal Lean tier is Lean's own resource model and is not changed.
    cc_ = out["cross_checks"]
    g = cc_["lean_grid_leaf"]
    g["T_base"] = int(g["T_base"]) - saved_t
    g["T"] = g["T_base"] + int(g["rotations"]) * g["T_per_rotation"]
    out["lean_grid_leaf_T"] = g["T"]
    if "forshor_scan_ir" in cc_:
        sc = cc_["forshor_scan_ir"]
        sc["T_base"] = int(sc["T_base"]) - _scan_saving(fa, pp, int(full["n"]))["T"]
        sc["T"] = sc["T_base"] + int(sc["rotations"]) * sc["T_per_rotation"]
    if out.get("trial_count") is not None:
        out["end_to_end"] = out["trial_count"] * out["T"]
    ann = annotation(declaration, source, total, cen.per_level(roots, "full"))
    out["slicedAdd"] = ann
    return out, ann


def _expanded_sites(pp: Any, core: Any):
    for site, k in core.raw_sites:
        for sub, m in pp.expand_sites(((site, 1),), core.balanced_doc, core.widths):
            yield sub, k * m


# ------------------------------------------------------------------------------------------------------- the board view
def _board_rebase(old_t: float, rot: int, tpr: float, saved: int) -> float:
    """`(base - saved) + rot * tpr` for a price whose integer base is recovered from `old_t = base + rot * tpr`."""
    base = round(old_t - rot * tpr)
    return (base - saved) + rot * tpr


def adjust_view(policy: Any, view: Dict[str, Any], sliced: Dict[str, str]) -> Dict[str, Any]:
    """The single-product board view (`site_engine.policy_view.view`) of a PhaseProduct policy with its shifted adders sliced:
    `T`, `engine2_T`, `agree`, `levels[].T`, `gate_counts`, `t_breakdown` and the scanned-width cross-check. `view` is changed
    in place; the annotation is returned (and set as `view["slicedAdd"]`). Qubit fields and rotations are untouched."""
    _require_epoch()
    declaration, source = declared(sliced)
    if view.get("mode") != "PhaseProduct":
        _refuse("R:sliced-ptp")
    P = policy.policy if isinstance(policy, pp_provider.BandProvider) else policy
    n = int(view["n"])
    tb = view["t_breakdown"]
    rot = int(view["gate_counts"]["rotation"])
    tpr = tb["ts_per_rotation"]
    levels = board_levels(P, n)
    total = _zero()
    for lv in levels:
        row = view["levels"][lv.level]
        if int(row["child_width"]) != lv.width:
            raise ValueError("the board's levels are not the view's")
        sav = lv.saving("board")
        _add(total, sav)
        row["T"] = _board_rebase(row["T"], int(row["rotations"]), tpr, sav["T"])
    saved_t = total["T"]
    t_nonrot = int(tb["t_from_toffoli_class"]) - saved_t
    tb["t_from_toffoli_class"] = t_nonrot
    tb["t_count"] = t_nonrot + tb["t_from_rotations"]
    old_engine2 = view["engine2_T"]
    view["T"] = tb["t_count"]
    view["engine2_T"] = _board_rebase(old_engine2, rot, tpr, saved_t)
    view["agree"] = view["engine2_T"] == view["T"]
    view["gate_counts"] = {c: int(v) - (total[c] if c in total else 0) for c, v in view["gate_counts"].items()}
    scan = view.get("scan_cross_check")
    if scan:
        s_levels = board_levels(P.with_widths("scan"), n)
        s_tot = _zero()
        for lv in s_levels:
            _add(s_tot, lv.saving("board"))
        r = int(scan["rotations"])
        s_tpr = _scan_tpr(view["delta"], r)
        scan["T"] = _board_rebase(scan["T"], r, s_tpr, s_tot["T"])
        scan["engine2_T"] = _board_rebase(scan["engine2_T"], r, s_tpr, s_tot["T"])
        scan["agree"] = scan["engine2_T"] == scan["T"]
    acc: Dict[Tuple[int, int, int, bool], List[int]] = {}
    for lv in levels:
        for (sh, neg), cnt in lv.ops.items():
            row = acc.setdefault((lv.level, lv.width, sh, neg), [0, 0, 0])
            row[0] += lv.nodes
            row[1] += lv.nodes * lv.sides * cnt
            row[2] += lv.nodes * lv.sides * cnt * dict(op_saving("board", lv.width, sh, neg))["T"]
    ann = annotation(declaration, source, total, _rows(acc))
    view["slicedAdd"] = ann
    return ann


def _scan_tpr(delta: float, rotations: int) -> float:
    import sto_currency as sc
    return sc.ts_per_rotation(delta, rotations) if rotations else 0


# ------------------------------------------------------------------------------------------------------- the provider
class SlicedProvider(pp_provider.PhaseProduct):
    """A band policy's provider whose site and QFT costs are the sliced currency: every overlay that re-derives a QFT or a
    phase-product site (the readout, the QFT design, the composed price) reads the same prices `adjust_full` put in the
    coherent census. Everything else (reserves, peaks, the balanced expansion) is the base provider's."""

    route = "policy"

    def __init__(self, base: Any, sliced: Optional[Dict[str, str]] = None):
        base = pp_provider.of(base)
        if isinstance(base, SlicedProvider):
            base = base.base
        if base.route != "policy":
            _refuse("R:sliced-tree")
        self.base = base
        self.sliced = sliced
        self._census = census_of(base.lp)

    def __getattr__(self, name: str) -> Any:        # `policy`, `lp` and anything a provider adds
        if name in ("base", "sliced", "_census"):
            raise AttributeError(name)
        return getattr(self.base, name)

    def __eq__(self, other: Any) -> bool:
        return isinstance(other, SlicedProvider) and self.base == other.base

    def __hash__(self) -> int:
        return hash(("sliced", self.base))

    def _check(self, spec_or_none: Any) -> None:
        if spec_or_none is not None and (spec_or_none.adder != "qualtran" or spec_or_none.negsrc != "subtract"):
            raise ValueError("the bit-sliced adder is priced on the Qualtran adders with a negated source as one Subtract only")

    def coherent(self, delta: float) -> Dict[str, Any]:
        if self.sliced is None:
            raise ValueError("this provider was not given a declaration")
        return adjust_full(self.base, self.base.coherent(delta), self.sliced)[0]

    def qft_cost(self, w: int, spec: Any) -> Any:
        self._check(spec)
        legacy = self.base.qft_cost(w, spec)
        return type(legacy)(legacy.base - self._census.site("qft", int(w), 0)["T"], legacy.rot)

    def site_cost(self, site: Tuple[str, int, int], negate: str) -> Any:
        legacy = self.base.site_cost(site, negate)
        name, a, b = site
        return type(legacy)(legacy.base - self._census.site(name, int(a), int(b))["T"], legacy.rot)


def _delegate(name: str):
    def method(self, *args, **kwargs):
        return getattr(self.base, name)(*args, **kwargs)
    method.__name__ = name
    return method


for _name in ("to_json", "export_view", "panel", "readout_evidence", "reserve_need", "qft_workspace_need", "peak_reserve",
              "site_peak", "qft_peak", "phase_peaks", "expand_sites", "expand_balanced", "leaf_census"):
    setattr(SlicedProvider, _name, _delegate(_name))


def wrap(policy: Any, sliced: Optional[Dict[str, str]] = None) -> SlicedProvider:
    """The sliced provider of a band policy (or of a band provider)."""
    return SlicedProvider(policy, sliced)
