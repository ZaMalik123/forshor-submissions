"""The PhaseProduct leaf priced on the PhaseProduct board: `panel["leaf"]`, on top of the frozen default view.

The board prices one 2048 x 2048 product at a generic angle, with the product's own pool `ROTATION_FRACTION * delta`
(the engine's `sto_currency`, read, never edited). One division of that pool per board:

  rotations m   the product's R rotations, each at eps = pool / R, priced by m's law: the engine's KLMPP mean-T laws
                for fallback (1.03 log2(1/(2 eps)) + 5.75) and mixed fallback (0.53 log2(1/(2 eps)) + 4.86), the pinned
                table's upper 95% mean at the next finer grid point for direct -- exactly as `fallback_overlay` prices
                the same methods on the full run. T = T_engine + R (rate - tPerRotation_engine), an expected T for
                every method (`tKind: "expected"`; for direct a measured mean per angle). The two fallback methods are
                channels: one measured ancilla while a rotation is in flight (+1 qubit). Every rotation keeps the
                engine's tolerance, so the ledger is the engine's: R eps = pool.
  uniform       catalyticB2's rule, `primitive_overlay.project` unchanged: its block is the panel's `primitive` block
                (the legacy route publishes it, byte for byte), never a `leaf` block.
  cma           the worst-case-angle CMA rule (`pp_cma.price_pp_cma`, W in [4, 64]): the ceiling claimed from the pool,
                the gradient's preparation, the wide leaves' rotations by `rest`; its T kind is the declaration's
                (`pp_cma.T_KIND_RULE`), stated in the block's `rule`.

The block (`PRICE_SCHEMA`, the shape the results contract accepts): schema, form, method (rotations only), rule, rankedT,
tKind, params, ledger, and qubits only when the leaf changes the panel's Q. `params` holds the declaration in camelCase
(cma: maxError, maxLeafBits, rest) and the realised values (rotations: eps, epsExact; cma: shapes [{n, W, G, rows}]);
`ledger` holds exact ratios as strings. The PhaseProduct block has no `sites` (the full board's block splits them). The
row's T is `rankedT` and its Q is `qubits`, or the panel's own (`mapping.standalone_price_of`); the row carries `tKind`
when it is "expected" (`mapping.row_of`).
Fail closed: every refusal is a `ValueError` whose message starts with its class.
"""
from __future__ import annotations

from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from typing import Any, Dict, Optional, Union

from . import engine, epoch, phase_leaf
from .canon import epoch_of
from .mapping import DELTA_VALUES

EPOCH = "ab1f8887b1b50e56"
RULE = "pp-phase-leaf-v1"
#: The kind of number each method's T is. `direct` is priced from the pinned table's upper-95% mean per angle, an
#: expected T, as the full board prices it, so one declaration has one T kind on both boards.
T_KIND = {"fallback": "expected", "mixed_fallback": "expected", "direct": "expected"}
QUBIT_RULE = "one measured ancilla while a fallback or mixed-fallback rotation is in flight, charged in full (+1)"


def rule_fingerprint() -> str:
    h = sha256(Path(__file__).read_bytes())
    for name in ("phase_leaf.py", "pp_cma.py"):
        h.update(f"\0{name}\0".encode())
        h.update((Path(__file__).parent / name).read_bytes())
    return h.hexdigest()


def _leaf(leaf: Union[phase_leaf.Leaf, Dict[str, Any]]) -> phase_leaf.Leaf:
    if isinstance(leaf, phase_leaf.Leaf):
        return leaf
    return phase_leaf.leaf_of_selection(leaf)


def delta_of(delta) -> Fraction:
    """The board's delta, exact: a delta key ("1e-2") or one of the epoch's delta values."""
    if isinstance(delta, str):
        phase_leaf.need(delta in DELTA_VALUES, "R:leaf-route", f"delta {delta!r} is not one of the epoch's deltas")
        delta = DELTA_VALUES[delta]
    phase_leaf.need(delta in DELTA_VALUES.values(), "R:leaf-route", f"delta {delta!r} is not one of the epoch's deltas")
    return Fraction(str(delta))


def pool_of(delta) -> Fraction:
    """The product's synthesis pool, exact: the engine's `ROTATION_FRACTION` of delta."""
    eng = engine.load()
    return Fraction(str(eng.tcost.currency.ROTATION_FRACTION)) * delta_of(delta)


def _check_view(view: Dict[str, Any], delta) -> None:
    eng = engine.load()
    phase_leaf.need(epoch_of(epoch.model_of()) == EPOCH, "R:leaf-route",
                    f"the PhaseProduct leaf rule is qualified against engine model {EPOCH} only")
    phase_leaf.need(view.get("mode") == eng.tables.PAIR, "R:leaf-route",
                    f"a PhaseProduct leaf is priced on the PhaseProduct board only, not a {view.get('mode')!r} view")
    phase_leaf.need(view.get("n") == eng.fullalg.HERO_N and view.get("widths") == "exact", "R:leaf-route",
                    "the PhaseProduct leaf is priced on the exact-width benchmark only")
    phase_leaf.need(float(view.get("delta")) == float(delta_of(delta)), "R:leaf-route",
                    f"the view was priced at delta {view.get('delta')!r}, not {delta!r}")


def _rate_params(rate: Dict[str, Any]) -> Dict[str, Any]:
    """The method's rate as the block's parameters (numbers, exact ratios and short labels only)."""
    if rate.get("kind") == "law":
        return {"rateKind": "law", "lawA": rate["a"], "lawB": rate["b"]}
    return {"rateKind": "table", "tableN": rate["n"], "tableMean": rate["mean"], "tableSd": rate["sd"],
            "tableUpper": rate["upper"], "tableGridEps": str(Fraction(rate["gridEps"])),
            "tableSha256": f"sha256:{rate['table_sha256']}", "tableProvisional": rate["provisional"]}


def _rotations(view: Dict[str, Any], leaf: phase_leaf.Leaf, delta) -> Dict[str, Any]:
    from . import fallback_overlay
    tb = view["t_breakdown"]
    rotations = int(view["gate_counts"]["rotation"])
    phase_leaf.need(rotations >= 1, "R:leaf-route", "the product has no synthesised rotation")
    pool = pool_of(delta)
    eps = pool / rotations
    phase_leaf.need(abs(float(eps) - float(tb["rotation_eps"])) <= 1e-12 * float(tb["rotation_eps"]), "R:leaf-route",
                    f"the engine's per-rotation tolerance {tb['rotation_eps']!r} is not the pool over the product's "
                    f"{rotations} rotations")
    rs = float(tb["ts_per_rotation"])
    phase_leaf.need(abs(float(view["T"]) - float(tb["t_count"])) <= 1e-9 * float(tb["t_count"]), "R:leaf-route",
                    "the view's T is not its own currency breakdown")
    try:
        rate = fallback_overlay.method_rates([leaf.method], eps)[leaf.method]
    except fallback_overlay.FallbackRefused as error:
        phase_leaf.refuse("R:leaf-route", str(error))
    channel = leaf.method in phase_leaf.CHANNELS
    ranked = float(view["T"]) + rotations * (float(rate["rate"]) - rs)
    phase_leaf.need(ranked > 0, "R:leaf-route", f"the leaf's T {ranked!r} is not a positive count")
    spent = eps * rotations
    return {
        "schema": phase_leaf.PRICE_SCHEMA, "form": "rotations", "method": leaf.method, "rule": RULE,
        "rankedT": ranked, "tKind": T_KIND[leaf.method],
        "params": {"eps": float(eps), "epsExact": str(eps), "epsDia": str(2 * eps), "rotations": rotations,
                   "tPerRotation": float(rate["rate"]), "tPerRotationRossSelinger": rs, **_rate_params(rate),
                   "baseT": float(view["T"]), "baseQubits": int(view["qubits"]),
                   "measuredAncillaQubits": 1 if channel else 0, "ruleSha256": f"sha256:{rule_fingerprint()}"},
        "ledger": {"delta": str(delta_of(delta)), "pool": str(pool), "rotations": rotations, "perRotation": str(eps),
                   "total": str(spent), "closes": spent <= pool},
        # The panel's Q changes only by the channels' one measured ancilla; a direct leaf keeps the panel's own Q.
        **({"qubits": int(view["qubits"]) + 1} if channel else {}),
    }


def _cma(policy, view: Dict[str, Any], leaf: phase_leaf.Leaf, delta) -> Dict[str, Any]:
    from . import pp_cma, pp_provider
    key = delta if isinstance(delta, str) else next(k for k, v in DELTA_VALUES.items() if v == delta)
    try:
        got = pp_cma.price_pp_cma(policy, key, leaf.max_error, max_leaf_bits=leaf.max_leaf_bits, rest=leaf.rest,
                                  view=None if isinstance(policy, pp_provider.PhaseProduct) else view)
    except pp_cma.CmaWorstCaseRefused as error:
        phase_leaf.refuse(error.cls, str(error).split(": ", 1)[1])
    phase_leaf.need(got["tKind"] == ("expected" if pp_cma.expected_kind(leaf.max_leaf_bits, leaf.rest) else "deterministic"),
                    "R:leaf-route", "the CMA rule's T kind is not the declaration's")
    declared = {"maxError": leaf.max_error, **({"maxLeafBits": leaf.max_leaf_bits} if leaf.max_leaf_bits else {}),
                **({"rest": leaf.rest} if leaf.rest != phase_leaf.DEFAULT_METHOD else {})}
    phase_leaf.need(not set(declared) & set(got["params"]), "R:leaf-route", "the CMA rule's parameters name the declaration")
    out = {"schema": phase_leaf.PRICE_SCHEMA, "form": "cma", "rule": got["rule"], "rankedT": got["rankedT"],
           "tKind": got["tKind"], "params": {**declared, **got["params"]}, "ledger": got["ledger"]}
    if int(got["qubits"]) != int(view["qubits"]):
        out["qubits"] = int(got["qubits"])
    return out


def project(policy_or_provider, view: Dict[str, Any], leaf, delta, *, preparation: Optional[Dict[str, str]] = None
            ) -> Dict[str, Any]:
    """The leaf's price on the PhaseProduct board, against the frozen default `view` of the same policy (a band
    policy at exact widths, or a `pp_provider.PhaseProduct`). The default price in `view` is not touched. `uniform`
    returns `primitive_overlay.project`'s block unchanged (with this delta's catalyst `preparation`)."""
    leaf = _leaf(leaf)
    if leaf.form == "uniform":
        from . import primitive_overlay
        return primitive_overlay.project(policy_or_provider, view, dict(phase_leaf.UNIFORM_SELECTION),
                                         preparation=preparation)
    phase_leaf.need(preparation is None, "R:leaf-route", f"a {leaf.form} leaf prepares no catalyst words here")
    _check_view(view, delta)
    if leaf.form == "rotations":
        return _rotations(view, leaf, delta)
    return _cma(policy_or_provider, view, leaf, delta)
