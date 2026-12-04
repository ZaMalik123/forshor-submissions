"""An advisory estimate of the kernel work in the `full-qubits` proof, from the printed tree alone, in Python, before any proof starts.

`TreePolicyFullQubits.fullQubits` makes the kernel evaluate ForShor's `peakNeedF` (a recursion over the tree, one table scan per visited
node, no memo) for every call of `fullPeakF`, twice, once per exponent width. That is the stage that dominates a tree's verification and the
one that runs out of the shared budget: the work grows with the tree, the budget does not. This module counts that work exactly as Lean
evaluates it, in two units that need no clock:

  visits   node visits (a `bands` chain counts one per chain step),
  rows     table-row evaluations: a visited node of band b adds `(len(ops(b)) + 1) * k(b)`.

The call list is taken from the run itself (the `pp` calls `full_peak_extras` makes), not copied from Lean. The count reproduces, to the digit,
an independent unmemoised walk (`tests/test_workload.py`).

It is ADVISORY. It never decides a verdict; a stop that follows it names the estimate (`sentence`), and `REFUSE_ROWS` (None: off) is the one
switch that would turn it into a refusal. Work units and ratios are reported, not seconds: the seconds per unit has been measured on one
tree only, so no wall-clock prediction is made here. `WORKLOAD_MODEL` must change with any change to the generated modules that changes what
the kernel evaluates (a root-table memo, a different call list).
"""
from __future__ import annotations

from collections import Counter
from typing import Any, Dict, Optional

#: The kernel text of the full-qubits module decides what is counted. Today's text has the kernel evaluate `peakNeedF` at every call `fullPeakF`
#: makes, for both exponent widths (`nomemo`). A text that lists the DISTINCT calls and has the kernel evaluate each once (`lean_modules.check_roots`,
#: the root table of audit item I-01) is `roots`: the same walk over the distinct calls. `estimate` follows the text `lean_modules` generates.
MODELS = {"nomemo": "lean-fullpeak-nomemo/v1", "roots": "lean-fullpeak-roots/v1"}
#: The work of a tree known to have passed, submission #243 (17 nodes; its `full-qubits` proof took 753 s on the hosted runner, nomemo text), in each model.
REFERENCE = {"source": "submission #243", "rows": {"nomemo": 432_874, "roots": 160_923}, "visits": {"nomemo": 16_217, "roots": 5_990}}
#: Counting stops here (the counts are then lower bounds, `capped`): the walk costs microseconds per visit, the kernel milliseconds.
COUNT_CAP_VISITS = 3_000_000
#: A hard refusal (a `Stop` at stage `preflight`, check `timeout`) when the estimate reaches this many rows. OFF until the seconds per row have
#: been measured on several trees (the audit's proposal, about 2.8 million rows, is unverified).
REFUSE_ROWS: Optional[int] = None


def kernel_text() -> str:
    """Which text the verifier generates: `roots` once `lean_modules` carries the root table, else `nomemo`."""
    from . import lean_modules
    return "roots" if hasattr(lean_modules, "check_roots") else "nomemo"


def estimate(raw: dict, cap_visits: int = COUNT_CAP_VISITS, text: Optional[str] = None) -> Dict[str, Any]:
    """`{model, rows, visits, ppCalls, byBand, dominant, capped, ratio}` for the printed tree `raw` (needs the vendored engine). `text` is the
    kernel text to count (default: the one `lean_modules` generates)."""
    from export_v2 import tree_overlay
    text = text or kernel_text()
    run = tree_overlay.run_of(raw)
    widths = dict(run.fa.core(tree_overlay.N).widths)
    calls = []
    real_pp = run.pp
    run.pp = lambda a, b: (calls.append((a, b)), real_pp(a, b))[1]            # the calls `fullPeakF` makes, recorded as they are made
    run.phase_peaks(widths["yW"], widths["workW"], widths["scratchW"])
    phases, calls[:] = list(calls), []
    per_exponent = []
    for xw in tree_overlay.EXPONENT_WIDTHS:
        run.qft_peak(xw)
        per_exponent.append(list(calls))
        calls.clear()
    all_calls = [call for part in per_exponent for call in phases + part]     # Lean evaluates the phase part once per exponent-width theorem
    if text == "roots":
        all_calls = sorted(set(all_calls))                                    # each distinct call once

    tables = run.tables
    cost = [(len(t.ops) + 1) * t.k for t in tables]
    index = {id(t): i for i, t in enumerate(tables)}
    visits, rows, per_band = 0, 0, Counter()
    capped = False
    for a, b in all_calls:
        stack = [(run.at(a, b), a, b)]
        while stack and not capped:
            node, wx, wz = stack.pop()
            visits += 1
            if node == "leaf":
                continue
            if node == "bands":
                width = wx
                while (step := run.LP.step(width, width)) is not None:
                    visits += 1
                    band = index[id(step[0])]
                    rows += cost[band]
                    per_band[band] += cost[band]
                    width = step[1]
                continue
            band = node[1]
            if band < len(tables):
                rows += cost[band]
                per_band[band] += cost[band]
            step = run._step(node, wx, wz)
            if step is None:
                continue
            table, child, children = step
            stack.extend((sub, w, w) for sub, w in zip(children, run._widths(table, wx, wz, child, len(children))))
            capped = visits >= cap_visits
        if capped:
            break
    top = max(per_band, key=per_band.get) if per_band else None
    return {"model": MODELS[text], "rows": rows, "visits": visits, "ppCalls": len(all_calls),
            "byBand": {str(b): r for b, r in sorted(per_band.items())},
            "dominant": ({"band": top, "k": raw["bands"][top]["k"], "share": round(per_band[top] / rows, 3)} if top is not None and rows else None),
            "capped": capped, "ratio": round(rows / REFERENCE["rows"][text], 2)}


def sentence(work: Dict[str, Any]) -> str:
    """One line for a participant: the work in rows, as a multiple of a tree that passed, and the band that carries it."""
    more = "at least " if work.get("capped") else ""
    reference = REFERENCE["rows"][next(k for k, v in MODELS.items() if v == work["model"])]
    text = (f"Estimated work of the full-qubits proof: {more}{work['rows']:,} table-row evaluations, {more}{work['ratio']:g}x that of "
            f"{REFERENCE['source']} ({reference:,}), a tree that passed")
    top = work.get("dominant")
    if top:
        text += f"; band {top['band']} (k={top['k']}) accounts for {round(100 * top['share'])}% of it"
    return text + ". Work is counted, not timed: it does not predict seconds."
