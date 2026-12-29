"""The synthesis methods of a full run -- fallback, mixed fallback and direct -- priced on top of a frozen projection.

This module does not grant publication authority, and it is NOT an epoch input (it lives in `export_v2` for the reason
`qft_overlay` does). It edits no other overlay: `qft_overlay`, `readout_overlay`, `readout_qft_overlay` and
`comparator_overlay` are imported, never edited, so their published `ruleSha256` pins do not move.

THE METHODS (`Shor.RotationBackend`, the verifier's `rotation_backend` / step `backend` / `synthesis.global` labels)
-----------------------------------------------------------------------------------------------------
  ross_selinger   the board formula, 3.075 log2(1/eps) + 0.86 T per rotation (the default; nothing here changes it)
  fallback        KLMPP 2023 fallback synthesis (Kliuchnikov et al., arXiv:2203.10064 §3.3): a projective-rotation word,
                  one measured ancilla, and on failure a classically controlled fallback word. Priced by the engine's own
                  law, `Clifford_plus_T_scaling/tcount/fair.py` `fb_site_t(eps) = 1.03 log2(1 / (2 eps)) + 5.75`, KLMPP
                  Table 1's MEAN T at diamond distance 2 eps
  mixed_fallback  KLMPP 2023 mixed fallback (§3.5): a mixture of fallback protocols, drawn afresh at every site on every
                  shot. Priced by the engine's own law, `fair.mf_site_t(eps) = 0.53 log2(1 / (2 eps)) + 4.86`
  direct          a certified Ross-Selinger word per angle. Priced by its measured mean T per angle at eps_dia = 2 eps,
                  upper 95%, from the pinned offline table (`synthesis_table`)

Reading an engine module does not move the epoch. The two fallback methods are channels: each holds one measured ancilla
while a rotation is in flight, and applies only where a rotation is uncontrolled after its And, which is how every board
rotation is built. The circuit is unchanged: a method re-synthesises the rotations of the site it names and nothing else.

WHERE A METHOD APPLIES (the selection, `split_rotations`)
-----------------------------------------------------------------------------------------------------
  * a QFT family's `rotation_backend`: data, work, scratch on the reference route; data, work, comparator beside the
    HRS-PP-hybrid;
  * a phase-product step's `backend` (step1, step2, step4, step5): on the reference route the reference multiplier's
    step products (the frozen coherent parts); beside the HRS-PP-hybrid the hybrid's own step products, read off its
    census (`HYBRID_STEP_SLOTS`: Step 1 load, Step 2 subtract, Step 4 the low and high products, Step 5 unload);
  * `synthesis.global`: every other rotation of the run (the readout's feed-forward phases included; beside the hybrid,
    every hybrid rotation its family fields do not name) and a catalyst's b - 3 preparation rotations.
A per-site field overrides the global one. An explicit `ross_selinger` is an override, and a selection whose every
method resolves to Ross-Selinger is no synthesis design at all (explicit default = omission).

THE PRICE AND THE ERROR BUDGET
-----------------------------------------------------------------------------------------------------
The base projection (the measured readout, the measured readout with a QFT design, or the measured HRS-PP-hybrid) has
divided the synthesis pool once over the run's rotation total R and fixed one tolerance eps per rotation. Every method
keeps that tolerance: a channel is synthesised at diamond distance 2 eps (its TV share D/2 <= eps, the share a unitary at
operator norm eps takes), and `direct` is read at the next finer grid point, at or below 2 eps. So the error ledger is
unchanged and nothing is re-divided (the double-spend `pytests/test_full_run_chain.py` guards against):

  tExpected = T + sum over sites R_site (rate(method_site, eps) - tPerRotation) + (prep_new - prep_old)

R_site is read off the base projection's own census: a family's banded or native rotations, a step's coherent part, and
for the global method every remaining rotation. A catalytic family has no synthesised rotation (`R:fallback-catalytic`).
Qubits: +1 when a fallback or mixed-fallback site has rotations (sites run one after another), charged in full.
Execution assumption, stated on every published price: mixed fallback's draws are fresh at every site on every shot and
independent across sites.

THE KIND OF NUMBER
-----------------------------------------------------------------------------------------------------
tExpected is an expectation (for `direct`, a measured mean per angle), so this result carries `rankedTKind: "expected"`,
`tExpected` and `rankedT`, and never a bare `T`. It is published as an expected T: `terms` turns it into the shared
expected-T terms (`expected_t`), `expected_of` composes the panel's `fullRun.expected` block on top of the deterministic
price the panel would otherwise rank, and `synthesis_of` states the methods, their laws or table statistics and the
sites as `fullRun.synthesis`. Like every full-run design it is priced at `mapping.DESIGN_DELTA` only.

FAIL CLOSED. Every refusal is a `FallbackRefused` (a `qft_overlay.QftOverlayRefused`, so a `ValueError`) whose message starts
with its class.
"""
from __future__ import annotations

import copy
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from . import engine, epoch, qft_overlay
from .canon import epoch_of

EPOCH = "ab1f8887b1b50e56"
RULE = "synthesis-methods-v1"
#: The families whose rotations may take a method, by route. The reference has `data`, `work`, `scratch`; the hybrid
#: has no scratch register and adds its `comparator` family.
REFERENCE_FAMILIES = ("data", "work", "scratch")
HYBRID_FAMILIES = ("data", "work", "comparator")
STEPS = ("step1", "step2", "step4", "step5")
GLOBAL = "global"
REST = "rest"
ROTATION_FIELD = "rotation_backend"
FALLBACK = "fallback"
MIXED = "mixed_fallback"
DIRECT = "direct"
DEFAULT = "ross_selinger"
METHODS = (DEFAULT, FALLBACK, MIXED, DIRECT)
CHANNELS = (FALLBACK, MIXED)
#: The shared expected-T method of each method's terms (`expected_t.METHODS`).
TERM_METHOD = {FALLBACK: "rotation-fallback", MIXED: "rotation-mixed-fallback", DIRECT: "rotation-direct"}
#: The laws, by name, for the receipt.
LAWS = {FALLBACK: {"a": 1.03, "b": 5.75, "engine": "Clifford_plus_T_scaling/tcount/fair.py fb_site_t"},
        MIXED: {"a": 0.53, "b": 4.86, "engine": "Clifford_plus_T_scaling/tcount/fair.py mf_site_t"}}
RATE_RULE = ("fb_site_t(eps) = 1.03 log2(1 / (2 eps)) + 5.75 (KLMPP 2023 Table 1 mean T at diamond 2 eps; in-epoch "
             "Clifford_plus_T_scaling/tcount/fair.py), at the run's own per-rotation tolerance eps")
QUBIT_RULE = "one measured ancilla while a fallback or mixed-fallback rotation is in flight, charged in full (+1)"
#: The one-sentence basis every published term carries.
BASIS = {
    FALLBACK: ("KLMPP 2023 fallback synthesis: a projective-rotation word, one measured ancilla and a classically "
               "controlled fallback word; mean T per rotation at the run's tolerance (in-epoch fair.fb_site_t)"),
    MIXED: ("KLMPP 2023 mixed fallback: a mixture of fallback protocols drawn afresh at every site on every shot, one "
            "measured ancilla; mean T per rotation at the run's tolerance (in-epoch fair.mf_site_t)"),
    DIRECT: ("a certified Ross-Selinger word per angle; measured mean T per angle at diamond distance 2 eps, upper 95%, "
             "from the pinned table"),
}
ASSUMPTIONS = (
    "every measurement inside a synthesis protocol is used only by that protocol's own feed-forward, then discarded",
    "mixed fallback draws its mixture component afresh at every site on every shot, independently across sites (a "
    "classical random source is an execution requirement)",
    "every ancilla a protocol uses starts in |0>",
    "every executed angle is synthesised with a certificate at or below its target; the price is a mean, the error "
    "bound is each executed protocol's own certificate",
)
REFUSAL_CLASSES = ("R:fallback-value", "R:fallback-family", "R:fallback-exponent", "R:fallback-catalytic",
                   "R:fallback-route", "R:fallback-census", "R:cmp-scratch-family",
                   "R:fallback-catalytic-step", "R:synthesis-malformed", "R:synthesis-table", "R:cmp-step4-method")


class FallbackRefused(qft_overlay.QftOverlayRefused):
    """A synthesis-method request this overlay will not price; `cls` is its refusal class."""

    @property
    def cls(self) -> str:
        return str(self).split(": ", 1)[0]


def refuse(cls: str, why: str):
    raise FallbackRefused(f"{cls}: {why}")


def need(condition, cls: str, why: str) -> None:
    if not condition:
        refuse(cls, why)


def rule_fingerprint() -> str:
    return sha256(Path(__file__).read_bytes()).hexdigest()


def _mapping(value) -> bool:
    return hasattr(value, "keys") and hasattr(value, "__getitem__")


def _method(value, where: str) -> str:
    need(isinstance(value, str) and value in METHODS, "R:fallback-value",
         f"{where}: {value!r} is not a synthesis method (offered: {list(METHODS)})")
    return value


# ============================================================================ the selection
def split_rotations(selection, *, hybrid: bool = False) -> Tuple[Any, Dict[str, str]]:
    """`(selection without its synthesis fields, {site: method})` for a compiled `submitted_full_run` selection.

    Sites are a family name, a step name or `global`. With no synthesis field this returns the selection itself and
    `{}`: nothing here touches a design that asks for no method. A family object that held only its rotation backend is
    dropped (absent = unchanged); a step that names a construction (a catalytic step, a selective kick) is left for its
    own converter. A selection whose every method is `ross_selinger` returns `{}` (with the fields stripped). Refuses, by
    name: an unknown method (`R:fallback-value`), the exponent family (`R:fallback-exponent`), a family the route has no
    rotation of (`R:fallback-family`; `scratch` beside the hybrid is `R:cmp-scratch-family`), a method on a catalytic
    family (`R:fallback-catalytic`), a Step 4 method beside the hybrid (`R:cmp-step4-method`) and a malformed
    `synthesis` object (`R:synthesis-malformed`)."""
    if not _mapping(selection) or "design" not in selection or not _mapping(selection["design"]):
        return selection, {}
    body = selection["design"]
    stripped = copy.deepcopy(dict(selection))
    sbody = stripped["design"]
    rotations: Dict[str, str] = {}
    touched = False
    if "synthesis" in body:
        syn = body["synthesis"]
        need(_mapping(syn) and set(syn) <= {GLOBAL}, "R:synthesis-malformed",
             f"`synthesis` is {syn!r}: it carries `global` only")
        if syn.get(GLOBAL) is not None:
            rotations[GLOBAL] = _method(syn[GLOBAL], "synthesis.global")
        del sbody["synthesis"]
        touched = True
    steps = body.get("phase_product")
    if _mapping(steps):
        for step in sorted(steps):
            value = steps[step]
            if not (_mapping(value) and value.get("backend") in METHODS):
                continue
            need(set(value) == {"backend"} and step in STEPS, "R:synthesis-malformed",
                 f"phase-product {step!r}: a synthesis method is a step's `backend` alone ({sorted(value)})")
            need(not (hybrid and step == "step4" and value["backend"] != DEFAULT), "R:cmp-step4-method",
                 f"phase-product 'step4' {value['backend']!r} beside the HRS-PP-hybrid: a Step 4 method names the scratch "
                 "comparator's work x scratch product, which the hybrid removes; beside the hybrid, step methods take "
                 "Steps 1, 2 and 5")
            rotations[step] = value["backend"]
            del sbody["phase_product"][step]
            touched = True
        if not sbody["phase_product"]:
            del sbody["phase_product"]
    qft = sbody.get("qft")
    if _mapping(qft) and any(_mapping(v) and ROTATION_FIELD in v for v in qft.values()):
        families = HYBRID_FAMILIES if hybrid else REFERENCE_FAMILIES
        for family in list(qft):
            value = qft[family]
            if not (_mapping(value) and ROTATION_FIELD in value):
                continue
            method = _method(value[ROTATION_FIELD], f"QFT family {family!r} rotation_backend")
            need(family != "exponent", "R:fallback-exponent",
                 "QFT family 'exponent': a full run is priced on the semiclassical readout, which has no exponent QFT")
            if hybrid and family == "scratch":
                refuse("R:cmp-scratch-family", f"QFT family 'scratch' rotation_backend {method!r}: the hybrid has no "
                                               "scratch register, so no scratch rotation exists")
            need(family in families, "R:fallback-family",
                 f"QFT family {family!r} has no rotation on this route (families: {list(families)})")
            rest = {k: v for k, v in value.items() if k != ROTATION_FIELD}
            need(method == DEFAULT or rest.get("backend") != "catalytic", "R:fallback-catalytic",
                 f"QFT family {family!r} is catalytic: its kept phases are exact additions into the shared gradient, so "
                 f"it has no synthesised rotation for a synthesis method")
            rotations[family] = method
            if rest:
                qft[family] = rest
            else:
                del qft[family]
            touched = True
    if not touched:
        return selection, {}
    if all(m == DEFAULT for m in rotations.values()):
        return stripped, {}
    return stripped, dict(sorted(rotations.items()))


def resolve(rotations: Dict[str, str], sites) -> Dict[str, str]:
    """{site: method}: the per-site field if set, else the global one, else Ross-Selinger."""
    glob = rotations.get(GLOBAL, DEFAULT)
    return {s: rotations.get(s, glob) for s in sites}


def duplicate_key(rotations: Optional[Dict[str, str]], *, hybrid: bool = False) -> Optional[Dict[str, str]]:
    """The synthesis axis of a result's duplicate key: the RESOLVED methods of every site the route offers (the
    families, the steps, the rest of the run), or None for the default. Two spellings that resolve alike (a global
    method, or the same method named at every site) are one result."""
    if not rotations:
        return None
    sites = (HYBRID_FAMILIES if hybrid else REFERENCE_FAMILIES) + STEPS + (REST,)
    out = resolve(rotations, sites)
    return None if all(m == DEFAULT for m in out.values()) else out


# ============================================================================ the rotation counts
def _fa():
    return engine.load().fullalg


def reference_rotations(coherent, base, families) -> Dict[str, Dict[str, Any]]:
    """`{family: {rotations, construction, width}}` for the reference route: a family the base projection banded counts its
    band (`bandedRotations * count`); an untouched family counts its native QFT part (the frozen coherent census)."""
    fa = _fa()
    designed = base.get("families") or {}
    untouched = [f for f in families if f not in designed or designed[f].get("construction") == "native"]
    sites = qft_overlay._family_sites(fa, coherent, untouched) if untouched else {}
    out = {}
    for f in families:
        entry = designed.get(f)
        if entry is not None and entry.get("construction") != "native":
            need(entry["construction"] == "banded", "R:fallback-catalytic",
                 f"QFT family {f!r} is built as {entry['construction']!r}: no synthesised rotation")
            out[f] = {"rotations": int(entry["bandedRotations"]) * int(entry["count"]), "construction": "banded",
                      "width": int(entry["width"]), "count": int(entry["count"])}
        else:
            w, count, row = sites[f]
            out[f] = {"rotations": int(row["rotations"]), "construction": "native", "width": int(w), "count": count}
        need(out[f]["rotations"] >= 1, "R:fallback-census", f"QFT family {f!r} has no synthesised rotation")
    return out


#: The hybrid's own phase-product steps, by census slot (`hybrid_census.PP_SLOT_TAG`): Step 1 loads, Step 2 subtracts,
#: Step 4 accumulates the low and high products, Step 5 unloads. Step 3's product has no step field; the global method
#: reaches it.
HYBRID_STEP_SLOTS = {"step1": ("load",), "step2": ("subtract",), "step4": ("site4Low", "site4High"),
                     "step5": ("unload",)}


def hybrid_step_rotations(projection, steps) -> Dict[str, Dict[str, Any]]:
    """`{step: {rotations, ...}}` for the hybrid's own steps: every round's rotations of the step's census slots."""
    R = int(projection["rounds"])
    out = {}
    for s in steps:
        rows = [r for r in projection["census"] if r["slot"] in HYBRID_STEP_SLOTS[s]]
        need(rows, "R:fallback-census", f"the hybrid's {s} has no census row")
        rot = sum(R * int(r["perRound"]) * int(r["rotations"]) for r in rows)
        need(rot >= 1, "R:fallback-census", f"the hybrid's {s} has no synthesised rotation")
        out[s] = {"rotations": rot, "construction": "hybrid census", "slots": sorted({r["slot"] for r in rows})}
    return out


def hybrid_rotations(projection, families) -> Dict[str, Dict[str, Any]]:
    """`{family: {rotations, ...}}` for the hybrid route, from the projection's own census rows and designed families.
    The `comparator` family includes its a = -M member (`cmpLowM`), which a `comparator` QftChoice also covers."""
    from . import hybrid_census as hc

    R = int(projection["rounds"])
    designed = projection.get("families") or {}
    out = {}
    for f in families:
        slots = hc.QFT_FAMILY_SLOTS[f] + (hc.QFT_FAMILY_SLOTS["cmpScaled"] if f == "comparator" else ())
        rows = [r for r in projection["census"] if r["slot"] in slots]
        need(rows, "R:fallback-census", f"QFT family {f!r} has no census row")
        if f in designed:
            members = designed[f]["members"]
            need(all(m.get("construction") == "banded" for m in members if "construction" in m)
                 and not any(m.get("a") == "-M" for m in members), "R:fallback-catalytic",
                 f"QFT family {f!r} is catalytic: no synthesised rotation")
            rot = sum(int(m["bandedRotations"]) * int(m["count"]) for m in members)
            rot += sum(R * int(r["perRound"]) * int(r["rotations"]) for r in rows
                       if r["slot"] not in {m["slot"] for m in members})
            construction = "banded"
        else:
            rot = sum(R * int(r["perRound"]) * int(r["rotations"]) for r in rows)
            construction = "native"
        need(rot >= 1, "R:fallback-census", f"QFT family {f!r} has no synthesised rotation")
        out[f] = {"rotations": rot, "construction": construction, "slots": sorted({r["slot"] for r in rows})}
    return out


# ============================================================================ the price
def fallback_rate(eps: float) -> float:
    """The in-epoch fallback mean T per rotation at tolerance eps (`fair.fb_site_t`)."""
    engine.load()
    from l2q_full import paths
    return float(paths.tcount_module("fair").fb_site_t(eps))


def mixed_fallback_rate(eps: float) -> float:
    """The in-epoch mixed-fallback mean T per rotation at tolerance eps (`fair.mf_site_t`)."""
    engine.load()
    from l2q_full import paths
    return float(paths.tcount_module("fair").mf_site_t(eps))


def exact_eps(base) -> Fraction:
    """The base projection's per-rotation tolerance as an exact fraction: its synthesis budget (the pool less what a QFT
    design or the hybrid carved) or, for the readout alone, ROTATION_FRACTION delta, over its rotations. Checked against
    the base's own float."""
    from .mapping import DELTA_VALUES, DESIGN_DELTA
    budget = base.get("budget") or {}
    rest = Fraction(budget["synthesisBudget"]) if budget.get("synthesisBudget") else \
        Fraction(str(DELTA_VALUES[DESIGN_DELTA])) / 2
    eps = rest / int(base["rotations"])
    need(abs(float(eps) - float(base["eps"])) <= 1e-12 * float(base["eps"]), "R:fallback-census",
         f"the base projection's eps {base['eps']!r} is not its synthesis budget over its rotations")
    return eps


def method_rates(methods, eps: Fraction, receipt: Optional[Dict[str, Any]] = None) -> Dict[str, Dict[str, Any]]:
    """{method: what its rate is and why}: a law (fallback, mixed fallback) at the run's tolerance eps, or the pinned
    table's statistics at eps_dia = 2 eps (direct), or, finer than the table, the binary `receipt`'s price."""
    from . import synthesis_table
    out: Dict[str, Dict[str, Any]] = {}
    for m in sorted(set(methods) - {DEFAULT}):
        if m in LAWS:
            rate = (fallback_rate if m == FALLBACK else mixed_fallback_rate)(float(eps))
            a, b = LAWS[m]["a"], LAWS[m]["b"]
            out[m] = {"kind": "law", "law": f"{a} log2(1/eps_dia) + {b}", "a": a, "b": b, "engine": LAWS[m]["engine"],
                      "eps": float(eps), "epsDia": float(2 * eps), "rate": rate}
        else:
            try:
                out[m] = synthesis_table.direct(eps, receipt)
            except synthesis_table.TableRefused as error:
                msg = str(error)
                cls = (
                    "limit"
                    if msg.startswith("direct_below_floor")
                    else ("fault" if msg.startswith("rotation_receipt_missing") else "R:synthesis-table")
                )
                refuse(cls, msg)
    return out


def reference_step_of(coherent, part) -> Optional[str]:
    """The reference multiplier's phase-product step a frozen coherent part belongs to (by its site and shape), or None."""
    w = coherent["widths"]
    y, work, scratch = w["yW"], w["workW"], w["scratchW"]
    shape = {("balanced_cphase_product", y + 1, work + 1): "step1", ("balanced_cphase_product", y + 2, work + 1): "step5",
             ("balanced_phase_product", work + 1, y + 2): "step2", ("balanced_phase_product", work + 1, scratch + 1): "step4"}
    return shape.get((part["site"], part.get("xw"), part.get("zw")))


def _step_parts(coherent) -> Dict[str, int]:
    """{step: rotations} of the reference multiplier's four phase-product steps, off the frozen coherent parts."""
    out = {s: 0 for s in STEPS}
    for part in coherent["parts"]:
        step = reference_step_of(coherent, part)
        if step is not None:
            out[step] += int(part["rotations"])
    return out


def sites_of(coherent, base, rotations, *, route: str) -> Dict[str, Dict[str, Any]]:
    """{site: {rotations, method, ...}} of the run `base` prices: each named family and step, and `rest` (every other
    rotation) for the global method. Each named site's rotations are read off the base's own census; `rest` is what they
    leave of the base's rotation total."""
    families = HYBRID_FAMILIES if route.startswith("hybrid") else REFERENCE_FAMILIES
    named_families = sorted(f for f in rotations if f in families)
    priced_families = [f for f in named_families if rotations[f] != DEFAULT]
    out: Dict[str, Dict[str, Any]] = {}
    if priced_families:
        counts = (hybrid_rotations(base, priced_families) if route.startswith("hybrid")
                  else reference_rotations(coherent, base, priced_families))
        for f, c in counts.items():
            out[f] = dict(c, method=rotations[f])
    for f in named_families:
        if f not in out:         # an explicit Ross-Selinger family: counted so the global method does not reach it
            counts = (hybrid_rotations(base, [f]) if route.startswith("hybrid")
                      else _quiet_reference(coherent, base, f))
            out[f] = dict(counts[f], method=DEFAULT)
    named_steps = sorted(s for s in rotations if s in STEPS)
    if named_steps and route.startswith("hybrid"):
        for s, c in hybrid_step_rotations(base, named_steps).items():
            out[s] = dict(c, method=rotations[s])
    elif named_steps:
        parts = _step_parts(coherent)
        for s in named_steps:
            out[s] = {"rotations": parts[s], "method": rotations[s], "construction": "coherent part"}
    named = sum(int(v["rotations"]) for v in out.values())
    total = int(base["rotations"])
    need(named <= total, "R:fallback-census", f"the named sites' {named} rotations are not part of the run's {total}")
    if rotations.get(GLOBAL, DEFAULT) != DEFAULT:
        out[REST] = {"rotations": total - named, "method": rotations[GLOBAL], "construction": "every other rotation"}
    return out


def _quiet_reference(coherent, base, family):
    """A reference family's rotations without the refusals of a method (an explicit Ross-Selinger family may be
    catalytic, and then has none)."""
    designed = (base.get("families") or {}).get(family)
    if designed is not None and designed.get("construction") not in ("native", "banded"):
        return {family: {"rotations": 0, "construction": designed.get("construction")}}
    return reference_rotations(coherent, base, [family])


def project(base, counts: Dict[str, Dict[str, Any]], *, route: str) -> Dict[str, Any]:
    """The synthesis price on top of the base projection `base` (a dict with `T`, `rotations`, `tPerRotation`, `eps`,
    `qubits` and its budget), for the sites `counts` (`sites_of`; a bare `{family: {rotations}}` is fallback on each)."""
    need(epoch_of(epoch.model_of()) == EPOCH, "R:fallback-route",
         f"the synthesis rule is qualified against engine model {EPOCH} only")
    sites = {k: dict(v, method=v.get("method", FALLBACK)) for k, v in counts.items()}
    priced = {k: v for k, v in sites.items() if v["method"] != DEFAULT and int(v["rotations"]) > 0}
    need(priced or any(v["method"] != DEFAULT for v in sites.values()), "R:fallback-family",
         "no site selects a synthesis method")
    rs = float(base["tPerRotation"])
    eps = exact_eps(base)
    methods = method_rates({v["method"] for v in sites.values()}, eps)
    delta = 0.0
    for k, v in sites.items():
        v["tPerRotation"] = rs if v["method"] == DEFAULT else methods[v["method"]]["rate"]
        v["deltaT"] = int(v["rotations"]) * (v["tPerRotation"] - rs)
        delta += v["deltaT"]
    prep = None
    catalyst = base.get("catalyst") or {}
    glob = sites.get(REST, {}).get("method")
    if glob and catalyst.get("prepRotations"):
        n = int(catalyst["prepRotations"])
        prep_rate = method_rates([glob], Fraction(catalyst["prepBudget"]) / n)[glob]
        new = n * prep_rate["rate"] + 1.0
        prep = {"method": glob, "rotations": n, "prepBudget": str(catalyst["prepBudget"]),
                "prepTBase": float(catalyst["prepT"]), "prepT": new, "deltaT": new - float(catalyst["prepT"]),
                "rate": prep_rate}
        delta += prep["deltaT"]
    channel = any(v["method"] in CHANNELS for v in priced.values()) or bool(prep and prep["method"] in CHANNELS)
    extra = 1 if channel else 0
    t_expected = float(base["T"]) + delta
    families = {k: v for k, v in sites.items() if k in REFERENCE_FAMILIES + HYBRID_FAMILIES}
    fb_rotations = sum(int(v["rotations"]) for v in sites.values() if v["method"] == FALLBACK)
    return {
        "mode": "synthesis-methods", "route": route, "pricingRule": RULE, "ruleSha256": rule_fingerprint(),
        "epoch": EPOCH, "families": dict(sorted(families.items())), "sites": dict(sorted(sites.items())),
        "methods": methods, "catalystPrep": prep, "fallbackRotations": fb_rotations,
        "rotations": int(base["rotations"]), "eps": float(base["eps"]), "epsExact": str(eps),
        "tPerRotationRossSelinger": rs,
        "tPerRotationFallback": methods[FALLBACK]["rate"] if FALLBACK in methods else None,
        "rateRule": RATE_RULE, "baseT": float(base["T"]), "baseMode": base.get("mode"),
        "tKind": "expected", "rankedTKind": "expected", "tExpected": t_expected, "rankedT": t_expected,
        "baseQubits": int(base["qubits"]), "qubits": int(base["qubits"]) + extra, "measuredAncillaQubits": extra,
        "qubitRule": QUBIT_RULE, "assumptions": list(ASSUMPTIONS),
        "ledger": "unchanged: every rotation keeps the base projection's tolerance eps; nothing is re-divided",
        "tNote": "tExpected = baseT + sum over sites of rotations * (tPerRotation - tPerRotationRossSelinger) + the "
                 "catalyst preparation's change; an expected T count (for direct, a measured mean per angle), never a "
                 "worst case, published and ranked as an expected T",
        "publishable": True,
    }


def _base_reference(policy, coherent, stripped):
    from . import readout_overlay, readout_qft_overlay
    design = readout_qft_overlay.design_of_measured(stripped)
    from .phase_overlay import STEPS as PHASE_STEPS, is_catalytic_step
    steps = sorted(k for k, v in (design or {}).items() if k in PHASE_STEPS and is_catalytic_step(v))
    need(not steps, "R:fallback-catalytic-step",
         f"a synthesis method with the catalytic phase-product step(s) {steps}: the two are not priced together (Lean's "
         "`FullRunDesign.body?` has no body for them)")
    if design is not None:
        return readout_qft_overlay.project(policy, coherent, design)
    return dict(readout_overlay.project(policy, coherent), mode="semiclassical")


def price_reference(policy, coherent, selection) -> Dict[str, Any]:
    """The reference route: the measured readout, with the selection's QFT design if it has one, then the methods."""
    stripped, rotations = split_rotations(selection)
    need(rotations, "R:fallback-family", "the selection names no synthesis method")
    base = _base_reference(policy, coherent, stripped)
    return project(base, sites_of(coherent, base, rotations, route="reference-measured"), route="reference-measured")


def strip_document(document, *, hybrid: bool) -> Tuple[Dict[str, Any], Dict[str, str]]:
    """`(document without its synthesis fields, rotations)`. A selection left with no QFT family and no other body key is
    removed outright: with nothing but its methods, the design is the reference design (the key's absence), which every
    binder reads as such."""
    selection = document.get("submitted_full_run")
    stripped, rotations = split_rotations(selection, hybrid=hybrid)
    if stripped is selection:
        return document, {}
    out = dict(document)
    body = stripped["design"]
    if body.get("qft") or any(k not in ("schema", "qft", "modmul") for k in body):
        out["submitted_full_run"] = stripped
    else:
        del out["submitted_full_run"]
    return out, rotations


HYBRID_ROUTES = {"hrs-pp-hybrid-measured": "hybrid-measured", "hrs-pp-hybrid-coherent": "hybrid-coherent"}


def price_hybrid(policy, coherent, document, *, verifier_pin, lean_source) -> Dict[str, Any]:
    """The hybrid route, on either readout: the document's methods split off, the rest bound and priced by
    `comparator_overlay` exactly as without them, then the methods. On the coherent run the base census holds the exponent
    IQFT's rotations too, which the global method reaches."""
    from . import comparator_overlay

    doc, rotations = strip_document(document, hybrid=True)
    need(rotations, "R:fallback-family", "the selection names no synthesis method")
    bound = comparator_overlay.bind_compiled_hybrid(policy, doc, verifier_pin=verifier_pin, lean_source=lean_source)
    base = comparator_overlay.project(policy, coherent, bound)
    route = HYBRID_ROUTES[base["mode"]]
    return project(base, sites_of(coherent, base, rotations, route=route), route=route)


# ============================================================================ publication
SCOPE = {**{f: f"qft:{f}" for f in REFERENCE_FAMILIES + HYBRID_FAMILIES}, **{s: f"step:{s}" for s in STEPS},
         REST: "run:other-rotations"}


def terms(detail) -> list:
    """The shared expected-T terms of one priced result: one per site with a method and rotations (families, then steps,
    then the rest of the run, then the catalyst's preparation), so baseT + sum(T) = tExpected. The one measured ancilla
    is charged on the first fallback or mixed-fallback term (rotations run one at a time, so the sites share it)."""
    from . import expected_t

    rs = detail["tPerRotationRossSelinger"]
    sites = detail.get("sites") or {f: dict(c, method=FALLBACK, tPerRotation=detail["tPerRotationFallback"])
                                    for f, c in detail["families"].items()}
    order = [f for f in REFERENCE_FAMILIES + ("comparator",) if f in sites] + \
        [s for s in STEPS if s in sites] + ([REST] if REST in sites else [])
    out, charged = [], False
    for site in order:
        c = sites[site]
        if c["method"] == DEFAULT or not int(c["rotations"]):
            continue
        q = 1 if c["method"] in CHANNELS and not charged else 0
        charged |= bool(q)
        out.append(expected_t.term(method=TERM_METHOD[c["method"]], scope=SCOPE[site], sites=int(c["rotations"]),
                                   T=int(c["rotations"]) * (c["tPerRotation"] - rs), qubits=q, rule=RULE,
                                   ruleSha256=detail["ruleSha256"], basis=BASIS[c["method"]]))
    prep = detail.get("catalystPrep")
    if prep:
        q = 1 if prep["method"] in CHANNELS and not charged else 0
        out.append(expected_t.term(method=TERM_METHOD[prep["method"]], scope="catalyst:preparation",
                                   sites=int(prep["rotations"]), T=prep["deltaT"], qubits=q, rule=RULE,
                                   ruleSha256=detail["ruleSha256"], basis=BASIS[prep["method"]]))
    return out


def synthesis_of(detail, rotations) -> Dict[str, Any]:
    """`fullRun.synthesis`: what the expected price was priced with -- the declared methods, every site's method,
    rotations and rate, each method's law (at the run's eps) or table statistics (n, mean, sd, upper, table sha256), the
    catalyst's preparation, the measured ancilla and the execution assumptions."""
    return {"pricingRule": RULE, "ruleSha256": detail["ruleSha256"], "route": detail["route"],
            "design": {"global": rotations.get(GLOBAL), "sites": {k: v for k, v in sorted(rotations.items()) if k != GLOBAL}},
            "eps": detail["eps"], "epsExact": detail["epsExact"],
            "tPerRotationRossSelinger": detail["tPerRotationRossSelinger"],
            "sites": {k: {"method": v["method"], "rotations": int(v["rotations"]), "tPerRotation": v["tPerRotation"]}
                      for k, v in detail["sites"].items()},
            "methods": detail["methods"],
            "catalystPrep": None if not detail["catalystPrep"] else {
                k: detail["catalystPrep"][k] for k in ("method", "rotations", "prepBudget", "prepTBase", "prepT")},
            "qubitsExtraUnproved": detail["measuredAncillaQubits"], "assumptions": detail["assumptions"]}


def _detail(policy, coherent, view_full, rotations):
    base = view_full.get("hybrid") or view_full.get("readoutQft") or view_full.get("readout")
    need(base is not None, "R:fallback-route",
         "a full-run design is offered beside the semiclassical readout, or beside the coherent HRS-PP-hybrid")
    if "hybrid" in view_full:
        route = HYBRID_ROUTES.get(view_full["hybrid"].get("mode"))
        need(route is not None, "R:fallback-route", "a hybrid's synthesis price starts from its measured or coherent run")
    else:
        route = "reference-measured"
    rotations = {k: v for k, v in rotations.items()}
    return base, project(base, sites_of(coherent, base, rotations, route=route), route=route)


def expected_of(policy, coherent, view_full, rotations) -> Dict[str, Any]:
    """`fullRun.expected` for a full-run view already holding its deterministic blocks (`pricing.price_views`): the base
    is the block the panel would rank (`hybrid` ?? `readoutQft` ?? `readout`; a synthesis design is measured-only).
    `rotations` is `split_rotations`' map (a bare `{family: "fallback"}` is the rotation-fallback design it always was)."""
    from . import expected_t

    base, detail = _detail(policy, coherent, view_full, rotations)
    block = expected_t.compose({"T": base["T"], "qubits": base["qubits"]}, terms(detail))
    need(abs(block["T"] - detail["tExpected"]) <= 1e-9 * detail["tExpected"] and block["qubits"] == detail["qubits"],
         "R:fallback-census", "the published terms do not reproduce the priced expected T")
    return block


def priced_of(policy, coherent, view_full, rotations) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """(`fullRun.expected`, `fullRun.synthesis`) from one pricing."""
    from . import expected_t

    base, detail = _detail(policy, coherent, view_full, rotations)
    block = expected_t.compose({"T": base["T"], "qubits": base["qubits"]}, terms(detail))
    need(abs(block["T"] - detail["tExpected"]) <= 1e-9 * detail["tExpected"] and block["qubits"] == detail["qubits"],
         "R:fallback-census", "the published terms do not reproduce the priced expected T")
    return block, synthesis_of(detail, rotations)
