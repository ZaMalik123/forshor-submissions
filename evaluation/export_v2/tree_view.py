"""A tree submission's board views, in the shape `mapping.panel_of` reads: the same panel and row a band policy gets.

The engine's `policy_view.view` describes a band policy's one width-keyed chain. A tree chooses its table per call, so
the fields that describe the recursion are re-derived here from the tree, with the engine's own primitives:

  T, gate counts      tcost's closed-form Qualtran counts (`tcost.counts.symbolic_gate_counts`, the engine's
                      `score_policy`), summed node by node: a node's own level (its counts at (w, common width) less its
                      2k - 1 leaf children) plus each child's subtree at its own checkpoint width; `bands` is the chain
                      from that width. On the tree `bands` this is `score_policy` exactly (pytests/test_tree_view.py).
  engine2T, agree     the tree's other price, `tree_overlay.price_pp` (forshor_qualtran's cost conventions)
  levels, ladder      the tree BY DEPTH: level d holds every call at depth d (its T, rotations and call count); its width
                      and arity are the widest recursing call's at that depth, and the last level is the deepest leaves.
                      They are a summary; the panel's `tree` is the structure (`tree_overlay.panel_tree`)
  qubits              the live peak 2n + e, which ForShor's kernel proves for this submission (`TreePolicyQubits.qubits`,
                      `tree_route.verify`), labelled as proved

Everything about the bands (their tables, trust, policy JSON, width rule) is the engine's own view of the bands.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from functools import lru_cache
from typing import Any, Dict

from . import engine, tree_overlay
from tree_route import narrow as narrowing
from tree_route.mirror import parse_tree

PP_QUBITS_LABEL = "live-qubit peak (kernel-checked for this tree: TreePolicyQubits.qubits)"
PP_QUBITS_RULE = ("The live-qubit peak of one signed phase product lowered through this tree: its two operand registers plus "
                  "the most extra qubits live at any moment, Q = 2n + e. ForShor's kernel proves it for this submission "
                  "at the board width: the generated module TreePolicyQubits states Tree.signedPhaseProductQubitsF of the "
                  "submitted tree at n = 2048 equals 2n + e by decide (tree_route.verify, stage qubits); the verification "
                  "record carries the module. Each explicit child is called at its own checkpoint width.")


@lru_cache(maxsize=None)
def _counts(mode: str, tables: tuple, widths: tuple) -> Dict[str, int]:
    """tcost's counts of the chain `tables` at the level widths `widths` (one more width than tables)."""
    import sympy
    tree_overlay._eng()
    import tcost.bloqs as tb
    import tcost.counts as tc
    sym = tc.symbolic_gate_counts(tb.SymbolicPhaseProduct(mode, tables, 0, "product"))
    wv = {tb.width_symbol(i): w for i, w in enumerate(widths)}
    return {k: int(sympy.sympify(v).subs(wv)) for k, v in sym.items()}


def _sub(a: Dict[str, int], b: Dict[str, int], m: int) -> Dict[str, int]:
    return {k: a[k] - m * b.get(k, 0) for k in a}


def walk(raw: dict, n: int, sliced: bool = False):
    """Every call of the tree on n-bit operands: ("node", depth, width, band, table, common width, own counts) for a
    recursing call and ("leaf", depth, width, counts) for a base case, `bands` expanded along the chain.

    `sliced` (freeing:D3; False changes nothing): every shifted `addScaled` priced as one adder, so a node's own counts are
    less the sliced-adder saving of its table's shifted ops at its common width, channel by channel (`sliced_v2`)."""
    policy = tree_overlay.policy_of(raw)
    mode = policy.mode
    out = []

    def level(table, w, child):
        own = _counts(mode, (table,), (w, child))
        counts = _sub(own, _counts(mode, (), (child,)), tree_overlay._arity(table))
        # freeing:D3 begin
        if sliced:
            from . import sliced_add_overlay as sao
            from forshor_qualtran import cost_conventions
            saving = sao.Level(0, int(child), 1, cost_conventions.SIDES[mode], sao._shifted_ops(table)).saving("board")
            counts = {k: v - saving.get(k, 0) for k, v in counts.items()}
        # freeing:D3 end
        return counts

    def visit(node, w, d):
        if node == "bands":
            s = policy.step(w)
            if s is None:
                out.append(("leaf", d, w, _counts(mode, (), (w,))))
                return
            table, child = s
            band = next(i for i, b in enumerate(policy.bands) if b.table is table)
            out.append(("node", d, w, band, table, child, level(table, w, child)))
            for _ in range(tree_overlay._arity(table)):
                visit("bands", child, d + 1)
            return
        table = None
        if node != "leaf":
            _, band, children = node
            if band < len(policy.bands) and len(children) == tree_overlay._arity(policy.bands[band].table):
                table = policy.bands[band].table
                child = table.child_width(w, "exact")
                if not child < w:
                    table = None
        if table is None:
            out.append(("leaf", d, w, _counts(mode, (), (w,))))
            return
        out.append(("node", d, w, band, table, child, level(table, w, child)))
        for sub, width in zip(children, narrowing.checkpoint_widths(table, w, w, child)):
            visit(sub, width, d + 1)

    visit(parse_tree(raw["tree"]), n, 0)
    return policy, out


def pp_view(raw: dict, n: int, delta: float, title: str, negation=None, sliced=None) -> Dict[str, Any]:
    """The PhaseProduct board's view of the tree in `raw`, in `policy_view.view`'s keys. `negation` is the scratch-negation declaration
    (`negation_overlay.declared`), given exactly when `raw` names the scratch method.

    `sliced` (freeing:D3; None changes nothing): the declaration `{"declaration", "sourceSha256"}` of the bit-sliced adder; the
    view is then priced with every shifted add as one adder (`walk(..., sliced=True)`, `tree_overlay.price_pp(..., sliced=True)`) and
    carries the option's annotation as `slicedAdd`."""
    eng = engine.load()
    import sto_currency as currency
    from .pricing import _all_tables

    policy, calls = walk(raw, n, sliced=sliced is not None)       # freeing:D3
    total: Counter = Counter()
    by_depth: Dict[int, Counter] = defaultdict(Counter)
    for c in calls:
        counts = c[-1]
        total.update(counts)
        by_depth[c[1]].update(counts)
    total = {k: int(v) for k, v in total.items()}
    t = currency.t_count(total, delta=delta)
    eps = t["rotation_eps"]

    def t_of(counts):
        if not total.get("rotation"):
            return currency.t_count(dict(counts), delta=delta)["t_count"]
        return currency.t_count(dict(counts), eps=eps)["t_count"]

    pp = tree_overlay.price_pp(raw, n, [delta], sliced=sliced is not None)       # freeing:D3
    base = eng.policy_view.view(policy, n, delta, title)
    depth = max(c[1] for c in calls)
    from forshor_qualtran import cost_conventions
    sides = cost_conventions.SIDES[policy.mode]
    levels = []
    for d in range(depth + 1):
        here = [c for c in calls if c[1] == d]
        nodes = [c for c in here if c[0] == "node"]
        counts = {k: int(v) for k, v in by_depth[d].items()}
        if d < depth:
            widest = max(nodes, key=lambda c: (c[2], -c[3]))
            _, _, w, band, table, child, _ = widest
            levels.append({"level": d, "width": w, "k": table.k, "table": base["bands"][band]["table"],
                           "digest": base["bands"][band]["digest"], "child_width": child,
                           "children": tree_overlay._arity(table), "nodes": len(here),
                           "adders": sum(sides * c[4].census()["addScaled"] for c in nodes),
                           "rotations": counts.get("rotation", 0), "T": t_of(counts)})
        else:
            w = max(c[2] for c in here)
            levels.append({"level": d, "width": w, "k": None, "table": "product leaf", "digest": None,
                           "child_width": None, "children": None, "nodes": len(here), "adders": 0,
                           "rotations": counts.get("rotation", 0), "T": t_of(counts)})
    leaves = [c for c in calls if c[0] == "leaf"]
    leaf_counts: Counter = Counter()
    for c in leaves:
        leaf_counts.update(c[-1])
    used = {c[3] for c in calls if c[0] == "node"}
    bands = [dict(b, used_at_n=i in used) for i, b in enumerate(base["bands"])]
    ladder_str = " -> ".join(f"{l['width']}:{l['k'] or 'leaf'}" for l in levels)
    view = {
        "trust": base["trust"], "title": title, "mode": policy.mode, "n": n, "delta": delta,
        "T": t["t_count"], "engine2_T": pp["priced"][0]["T"],
        "agree": abs(t["t_count"] - pp["priced"][0]["T"]) <= 1e-9 * max(1.0, t["t_count"]),
        "window": [n, n], "ladder_str": ladder_str, "depth": depth, "leaf_width": levels[-1]["width"],
        "leaf_calls": len(leaves), "gate_counts": total, "t_breakdown": t, "widths": "exact",
        "width_rule": base["width_rule"], "qubits": pp["qubits"], "qubits_label": PP_QUBITS_LABEL,
        "qubits_label_band": base["qubits_label"], "qubits_rule_band": base["qubits_rule"],
        "qubits_static": None, "qubits_qualtran_peak": None, "qubits_rule": PP_QUBITS_RULE, "qubits_lean_static": None,
        "scan_cross_check": None, "leaf_share": (t_of({k: int(v) for k, v in leaf_counts.items()}) / t["t_count"]
                                                 if t["t_count"] else 0.0),
        "grid_leaf_cross_check": None, "bands": bands, "levels": levels, "tables": _all_tables(eng, policy),
        "policy_json": base["policy_json"],
        "tree_price": pp,
    }
    # freeing:I1 begin
    if raw["scratch_negation"] != (negation is not None):
        raise ValueError("R:negation-unpriced: a tree that names the scratch negation is priced with its declaration, and only then")
    if negation is not None:
        from . import negation_overlay
        negation_overlay.adjust_tree_view(raw, view, negation)
    # freeing:I1 end
    # freeing:D3 begin
    if sliced is not None:
        from . import sliced_v2
        view["slicedAdd"] = sliced_v2.tree_board_annotation(raw, n, sliced)
    # freeing:D3 end
    return view


# ---------------------------------------------------------------- the full order-finding board

FULL_QUBITS_LABEL = "live-qubit peak of the order-finding run (kernel-checked for this tree: TreePolicyFullQubits.fullQubits)"
FULL_QUBITS_RULE = ("The live-qubit peak of the whole order-finding run: the balanced reference circuit with every phase "
                    "product lowered through this tree (ForShor PhaseProductLowerer.Reference.balancedShorCircuit, the "
                    "default rule, the circuit TreePolicySubmission.orderFinding_correct_balanced certifies), the registers "
                    "(exponent, data with its carry bit, work, scratch, flag) plus the most extra qubits any step needs, "
                    "each step's extra from the tree's peak recurrence (Tree.peakNeed). Kernel-checked for this submission: "
                    "TreePolicyFullQubits.fullQubits (QubitCount.TreeReferenceBalancedPeakIs) states xW + 8795 + extra for "
                    "both 2048-bit exponent widths. It is not the static layout allocation, which is kept in layout.total.")


def _children(run, node, wx, wz):
    """(table, [(child, width, width), ...]) where `node` recurses on (wx, wz) in the full board's run, else None."""
    if node == "bands":
        s = run.LP.step(wx, wz)
        if s is None:
            return None
        table, w2 = s
        return table, [("bands", w2, w2)] * (2 * table.k - 1)
    s = None if node == "leaf" else run._step(node, wx, wz)
    if s is None:
        return None
    table, child, children = s
    widths = run._widths(table, wx, wz, child, len(children))
    return table, [(sub, w, w) for sub, w in zip(children, widths)]


def profile(run, node, wx, wz):
    """The call's recursion by depth, in `fullalg._ladder`'s entries: per depth the widest recursing call's width, arity,
    table id and digest, and the widest leaf of the deepest level last. On `bands` it is the engine's ladder."""
    fa = run.fa
    out, here = [], [(node, wx, wz)]
    while True:
        steps = [(c, _children(run, *c)) for c in here]
        recursing = [(c, s) for c, s in steps if s is not None]
        if not recursing:
            out.append({"W": max(max(a, b) for _, a, b in here), "k": None, "table": "leaf", "digest": None})
            return out
        (_, a, b), (table, _) = max(recursing, key=lambda cs: max(cs[0][1], cs[0][2]))
        tid, dg = fa._table_id(table.name)
        out.append({"W": max(a, b), "k": table.k, "table": tid, "digest": dg})
        here = [sub for _, s in recursing for sub in s[1]]


def full_view(pp, n: int, delta: float, delta_key: str, title: str, **hooks) -> Dict[str, Any]:
    """The full board's view of a tree submission: the PhaseProduct fields of `pp_view`, and `full` from the tree's
    coherent run (`pp_provider.TreeProvider.coherent`) with every overlay hook a band policy's full board takes
    (`pricing.full_hooks`: readout, approximate-QFT driver, QFT design, composed pair, hybrid comparator, full-board
    primitive, expected price),
    called with the provider. The run's gate counts and its cross-check tiers are the tree's own
    (`tree_overlay.full_census`), so a tree's panel carries every field a band policy's does."""
    from . import pricing

    run = pp.run
    fa = run.fa
    full = pp.coherent(delta)
    # freeing:D3 begin
    sliced = hooks.get("sliced")
    if sliced is not None:
        import copy
        full = copy.deepcopy(full)                  # the option corrects `full` in place; the provider's cached result is not its own
    # freeing:D3 end
    view = pp_view(pp.raw, n, delta, title, **({"sliced": sliced} if sliced is not None else {}))       # freeing:D3
    widths = full["widths"]
    import attrs
    core = attrs.evolve(fa.core(n), policy=run.holder, convention=run.spec)
    main = profile(run, run.at(*fa.main_shape(core)), *fa.main_shape(core))
    roots: Counter = Counter()
    for site, k in core.raw_sites:
        for sub, m in pp.expand_sites(((site, 1),), core.balanced_doc, core.widths):
            if sub[0] == "qft":
                fa._qft_twiddles(sub[1], k * m, roots)
            else:
                roots[sub] += k * m
    tpr = full["T_per_rotation"]
    usage, used = [], {}
    for (name, a, b), k in sorted(roots.items(), key=lambda kv: -max(kv[0][1], kv[0][2])):
        s = run.site_cost((name, a, b)).scale(k)
        lad = profile(run, run.at(a, b), a, b)
        usage.append({"W": f"{a}x{b}" if a != b else str(a), "xw": a, "zw": b, "site": name, "count": k,
                      "T": s.base + s.rot * tpr, "ladder": lad,
                      "ladder_str": " -> ".join(f"{x['W']}:{x['k'] or 'leaf'}" for x in lad)})
        for x in lad:
            if x["k"]:
                e = used.setdefault(x["digest"] or x["table"], {"id": x["table"], "digest": x["digest"], "k": x["k"],
                                                                "widths": set(), "roots": 0})
                e["widths"].add(x["W"])
        for key in dict.fromkeys(x["digest"] or x["table"] for x in lad if x["k"]):
            used[key]["roots"] += k
    pp_T = sum(u["T"] for u in usage) or 1.0
    for u in usage:
        u["share"] = u["T"] / pp_T
    # freeing:D3 begin
    if sliced is not None:
        from . import sliced_v2
        sliced_v2.adjust_usage(pp, usage)
    # freeing:D3 end
    tables_used = sorted(({**e, "widths": sorted(e["widths"], reverse=True)} for e in used.values()),
                         key=lambda e: (-e["k"], e["id"]))
    layout = fa.layout(run.holder, widths)
    if layout["total"] != full["qubits_layout"]:
        raise AssertionError(f"the tree's static layout {layout['total']} is not its run's {full['qubits_layout']}")
    census = tree_overlay.full_census(pp.raw, delta, run)
    # freeing:D3 begin
    if sliced is not None:
        from . import sliced_v2
        sliced_v2.adjust_census(pp, census)
    # freeing:D3 end
    whole = dict(full, layout=layout, ladder_str=" -> ".join(f"{x['W']}:{x['k'] or 'leaf'}" for x in main),
                 label=" + ".join(dict.fromkeys(t["id"] for t in tables_used)) or "leaf",
                 main_label=" + ".join(dict.fromkeys(x["table"] for x in main if x["k"])) or "leaf",
                 work_width=widths["workW"], m_bits=fa.precision_m(n).bit_length(), precision_rule=fa.precision_rule(n),
                 census_trust=fa.CENSUS_TRUST, **census)
    view["full"] = {k: whole.get(k) for k in pricing.FULL_KEYS}
    pricing.full_hooks(pp, full, view["full"], delta_key, **hooks)
    view["usage"], view["tables_used"] = usage, tables_used
    return view


def tree_panel(view: Dict[str, Any], raw: dict, *, board: str, full_qubits_proof=None, **panel_args) -> Dict[str, Any]:
    """`mapping.panel_of` on a tree view, with the panel's `tree`. The PhaseProduct board's Q is labelled kernel-checked
    (`TreePolicyQubits`) unless the panel prices the standalone primitive or a PhaseProduct leaf with its own Q, which is then the ranked one. On the full board the Q is labelled as kernel-checked, and the
    panel carries `full_qubits_proof` (the proof module's theorem, sha256 and extra), only when the price is the plain balanced
    reference circuit the module covers (`mapping.reference_circuit_priced`) and the module's extra is the priced peak. Every
    other design keeps the band policy's own label for its Q (evaluated, not Lean-evaluated on this policy): a hybrid, a driver,
    a readout, a QFT design, catalytic steps, catalyticB2 or a synthesis method prices another circuit than the one the module
    states, and the reference circuit's number is not its Q."""
    from . import mapping
    panel = mapping.panel_of(view, board=board, **panel_args)
    panel["tree"] = tree_overlay.panel_tree(raw, view["n"])
    # freeing:I1 begin
    # A scratch-negation tree's Q is a formula under the scratch method, so the panel keeps the band policy's own label for it, like a leaf's.
    scratch = "scratchNegation" in panel
    # freeing:I1 end
    # freeing:D3 begin
    from . import sliced_v2
    unproved = sliced_v2.tree_q_unproved(view)       # the sliced circuit is not the one TreePolicyQubits / TreePolicyFullQubits state
    # freeing:D3 end
    if (board == "pp" and ("primitive" in panel or "qubits" in panel.get("leaf", {}) or scratch)) or unproved:      # freeing:I1 freeing:D3
        # The standalone primitive (or a declared PhaseProduct leaf that offers its own Q) prices another circuit than
        # the phase product `TreePolicyQubits` proves, and its own Q is the ranked one: the panel's own `qubits` keeps
        # the engine's number, labelled as a band policy's is, not proved. A leaf that keeps the Q keeps the proof's label.
        panel["qubitsLabel"], panel["qubitsRule"] = view["qubits_label_band"], view["qubits_rule_band"]
    if board == "full" and full_qubits_proof is not None and not unproved:       # freeing:D3
        f = panel["fullRun"]
        if mapping.reference_circuit_priced(f):
            w, extra = f["widths"], full_qubits_proof["extra"]
            if f["peakExtra"] != extra or f["qubits"] != w["xW"] + (w["yW"] + 1) + w["workW"] + w["scratchW"] + 1 + extra:
                raise ValueError(f"the full board's proof module states extra {extra}, and this panel prices a peak of "
                                 f"{f['qubits']} qubits with extra {f['peakExtra']}")
            f["qubitsLabel"], f["qubitsRule"] = FULL_QUBITS_LABEL, FULL_QUBITS_RULE
            panel["tree"]["fullQubitsProof"] = dict(full_qubits_proof)
    return panel
