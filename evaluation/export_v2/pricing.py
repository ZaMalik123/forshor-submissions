"""Price one policy with the engine: the raw views `mapping.panel_of` turns into panels."""
from __future__ import annotations

import json
from typing import Any, Callable, Dict, Iterable, Optional

from . import engine
from .mapping import DELTA_VALUES, DESIGN_DELTA, HYBRID_DELTA

N = 2048
FULL_KEYS = ("n", "T", "T_base", "rotations", "T_per_rotation", "eps", "toffoli", "clifford", "cnot", "qubits", "layout",
             "qubits_layout", "qubits_peak", "peak_base_registers", "peak_extra", "negate", "ladder_str",
             "label", "main_label", "parts", "cross_checks", "lean_grid_leaf_T", "literal_lean_T", "work_width", "widths", "m_bits",
             "precision_rule", "census_trust", "trial_count", "end_to_end")


def _all_tables(eng: Any, P: Any) -> list:
    """Every distinct table of the policy (by digest), arity descending, ties in band order. The engine's view keeps one table per
    arity, which drops tables when two bands use different tables of the same `k` (for example, a policy with 11 tables over 7
    arities), while its trust counts every distinct table, and the contract requires the two to agree. For a policy with one table
    per arity this is the engine's own list, in the same order, so panels already published are unchanged. Kept here, outside
    `evaluation/engine`, so the fix does not move `engineRevision` (and so the epoch)."""
    seen: Dict[str, Any] = {}
    for b in P.bands:
        seen.setdefault(b.table.digest, b.table)
    return [eng.policy_view.table_view(t) for t in sorted(seen.values(), key=lambda t: -t.k)]


def _fix_bands_used(view: Dict[str, Any]) -> None:
    """`bands[].used_at_n` from the levels the view itself priced: a band is used at n when its table is on the chain. The engine
    derives it from one table per arity, so a second table of the same k that is on the chain was marked unused. Same meaning,
    computed by digest; kept outside `evaluation/engine` for the same reason as `_all_tables`."""
    used = {l["digest"] for l in view["levels"] if l.get("digest")}
    for b in view["bands"]:
        b["used_at_n"] = b["digest"] in used


def price_views(policy: Any, title: str, delta_key: str, boards: Iterable[str], *, measured: bool = False,
                design: Optional[Dict[str, Any]] = None, pricer: Optional[Callable[..., Any]] = None,
                primitive: Optional[Dict[str, Any]] = None,
                preparation: Optional[Any] = None, hybrid: Optional[Any] = None,
                full_primitive: Optional[Dict[str, Any]] = None,
                fallback: Optional[Dict[str, str]] = None,
                aqft: Optional[Dict[str, Any]] = None,
                leaf: Optional[Any] = None,
                sliced: Optional[Dict[str, str]] = None) -> Dict[str, Dict[str, Any]]:
    """Views for a `tcost` Policy at one delta: 'pp' or 'ptp' is the single-product view; 'full' adds the whole run's pricing.
    The policy is priced at the exact widths the boards use.

    `design` is the compiled full-run QFT design (`full_run_design.design_of`), or None for no design at all, which is the
    engine's default and reproduces every published price byte for byte: the full-run pricer is ALWAYS called with exactly
    the arguments it was called with before this parameter existed, not with `design=None`, and with None nothing else
    happens either. `pricer` replaces `fullalg.price_full` (a test seam).

    A design is NEVER passed to the full-run pricer. The design axis is priced by an out-of-engine OVERLAY
    (`qft_overlay.project`, substituting each designed family's census from in-epoch constructions) precisely because any edit
    to `evaluation/engine` -- including an additive `design=` parameter, including a comment -- moves `dataFingerprint` and
    `engineRevision` and so the epoch (`qft_overlay` module docstring: appending one comment line to `site_engine/fullalg.py`
    moves ab1f8887b1b50e56 to d3bda33d5ddd5dca). So the engine prices the coherent reference exactly as it always did, the
    design is applied on top of that frozen result -- mirroring the `measured` readout hook directly above -- and the
    overlay's answer is reported as `view["full"]["qft"]`. `fullalg.price_full` has no `design` parameter and must not grow
    one.

    `primitive` is the compiled `submitted_primitive` selector and `preparation` its attested catalyst words,
    for the STANDALONE B2/B3 primitive on the single-product boards. Both default to None, and with None the
    single-product branch is the call it has always been -- no key is added to the view, so every panel ever published is
    byte-identical. Like `measured` and `design`, the primitive is priced OUTSIDE the engine, by
    `primitive_overlay.project`, on top of the frozen default view; the engine's own default price in that view is not
    touched, which is what keeps the default panels' digests unmoved.

    `hybrid` is the bound HRS-PP-hybrid census (`comparator_overlay.bind_compiled_hybrid`), or None. With None nothing
    is added. `fallback` is a synthesis-method selection `{site: method}` (`fallback_overlay.split_rotations`: QFT
    families, steps and `global`; fallback, mixed fallback, direct), or None; with one, at `DESIGN_DELTA` only, the full
    board's view gains `full["expected"]` and `full["synthesis"]` (`fallback_overlay.priced_of`) on top of the
    deterministic blocks below. With None nothing is added.
    With a hybrid, the full board's view gains `full["hybrid"] = comparator_overlay.project(...)` on top of the
    frozen coherent result, exactly as `readout` is added; a hybrid is priced at `HYBRID_DELTA` only (its full-board row
    exists there alone), it carries its own design, so a reference `design` beside it is refused, and a measured
    hybrid is priced beside the measured `readout` block it starts from.

    `full_primitive` is the same compiled selector for the FULL order-finding board: catalyticB2 priced by
    `full_board_primitive` on top of the frozen full view (`project_reference` with the design and the readout of this
    call; `project_hybrid` beside a `hybrid`), the pool divided once and the run's one phase gradient shared. It
    defaults to None, and with None the full branch is the call it has always been (no key is added). With synthesis
    methods as well (`fallback`), the scopes the methods name stay rotations in the primitive's projection (one method
    per site), and the methods' terms are priced on the primitive's own tolerance and rate
    (`full_board_primitive.expected_with`); a global method beside the primitive prices the rotations it does not kick
    (`full_leaf_overlay.expected_with`)."""
    eng = engine.load()
    delta = DELTA_VALUES[delta_key]
    from . import pp_provider
    # A PhaseProduct provider other than a band policy (a tree) is priced through the same guards and hooks below; only
    # the two views come from its own recursion (`tree_view`).
    pp = policy if isinstance(policy, pp_provider.PhaseProduct) and policy.route != "policy" else None
    if isinstance(policy, pp_provider.BandProvider):
        policy = policy.policy
    P = policy.with_widths("exact") if pp is None else None
    boards = list(boards)
    if sliced is not None:
        from . import sliced_add_overlay
        sliced_add_overlay.check_request(sliced, boards=boards, tree=pp is not None, hybrid=hybrid, aqft=aqft,
                                         primitive=primitive, full_primitive=full_primitive, fallback=fallback, design=design,
                                         leaf=leaf)
    if hybrid is not None:
        # A precondition on the caller, as the design's below: a hybrid's full-board row exists at HYBRID_DELTA only
        # (`request._build_request` leaves the full board out of the other three deltas).
        if delta_key != HYBRID_DELTA:
            raise ValueError(f"an HRS-PP-hybrid full-board row is priced at delta {HYBRID_DELTA} only, not {delta_key}")
        if design is not None:
            raise ValueError("the HRS-PP-hybrid comparator carries its own design; no reference design or standalone "
                             "primitive is priced beside it")
        if "full" not in boards:
            raise ValueError("the HRS-PP-hybrid comparator belongs to the full order-finding board, which is not being priced")
        if measured != (hybrid.readout == "measured"):
            raise ValueError("a measured hybrid is priced beside the measured readout, a coherent one never")
    if design is not None:
        # The QFT design surface is qualified at one precision only. This stays a
        # PRECONDITION on the caller, not a silent drop: scoping the design to the panel it belongs to is
        # `request._build_request`'s job (it asks for `design=` at `DESIGN_DELTA` and asks for the other three deltas
        # with no `design` keyword at all, which is the call 792464f made), and a design arriving here at another
        # delta is a programming error. Dropping it instead would price one thing and report another.
        if delta_key != DESIGN_DELTA:
            raise ValueError(f"a full-run design is priced at delta {DESIGN_DELTA} only, not {delta_key}")
        if "full" not in boards:
            raise ValueError("a full-run design belongs to the full order-finding board, which is not being priced")
        # A measured readout WITH a design is priced by ONE rule, `readout_qft_overlay.project`:
        # both census patches applied together and the synthesis pool divided once over the joint
        # rotation total. The two single overlays are never stacked, and a measured view never carries `qft`.
    if aqft is not None:
        # forshor_aqft's driver on the reference multiplication, priced on the measured run at every delta by
        # `aqft_overlay.project` on top of the frozen view (`view["full"]["aqft"]`). With no driver nothing here runs. On
        # the hybrid the driver is its cuts (`aqft_overlay.fold_into_hybrid`) and is priced by the `hybrid` hook instead.
        if "full" not in boards or hybrid is not None:
            raise ValueError("an aqft driver on the reference multiplication is priced on the full board, and never "
                             "beside a hybrid (whose cuts carry it)")
    price_full = pricer or eng.fullalg.price_full
    out: Dict[str, Dict[str, Any]] = {}
    for board in boards:
        if pp is not None:
            from . import tree_view
            title_here = f"{title}, full order finding, n = {N}" if board == "full" else title
            if board == "full":
                view = tree_view.full_view(pp, N, delta, delta_key, title_here, measured=measured, design=design,
                                           hybrid=hybrid, full_primitive=full_primitive, fallback=fallback, aqft=aqft,
                                           **({"leaf": leaf} if leaf is not None else {}))
            else:
                view = tree_view.pp_view(pp.raw, N, delta, title_here)
                if primitive:
                    from .primitive_overlay import project
                    view["primitive"] = project(pp, view, primitive, preparation=preparation)
                if leaf is not None:
                    from .pp_leaf_overlay import project as leaf_project
                    _leaf_delta(leaf, delta_key)
                    view["leaf"] = leaf_project(pp, view, leaf, delta_key)
            out[board] = view
        elif board == "full":
            if P.mode != eng.tables.PAIR:
                raise ValueError("only a PhaseProduct policy is priced on the full order-finding board")
            full = price_full(P, N, delta, detail=True)
            view = eng.policy_view.view(P, N, delta, f"{title}, full order finding, n = {N}")
            if sliced is not None:
                # the panel's own single-product numbers are priced under the option too (the board path)
                sliced_add_overlay.adjust_view(P, view, sliced)
            view["full"] = {k: full.get(k) for k in FULL_KEYS}
            full_hooks(P, full, view["full"], delta_key, measured=measured, design=design, hybrid=hybrid,
                       full_primitive=full_primitive, fallback=fallback, aqft=aqft,
                       **({"leaf": leaf} if leaf is not None else {}),
                       **({"sliced": sliced} if sliced is not None else {}))
            view["usage"], view["tables_used"] = full.get("usage"), full.get("tables_used")
            view["tables"] = _all_tables(eng, P)
            _fix_bands_used(view)
            out[board] = view
        else:
            want = eng.tables.PAIR if board == "pp" else eng.tables.TRIPLE
            if P.mode != want:
                raise ValueError(f"a {P.mode} policy does not belong on the {board} board")
            view = eng.policy_view.view(P, N, delta, title)
            if sliced is not None:
                sliced_add_overlay.adjust_view(P, view, sliced)
            if primitive:
                # The standalone primitive's hook. The same shape as the two full-board hooks
                # above: the engine prices the default exactly as it always did, and the overlay is applied
                # ON TOP of that frozen view, so a request naming no primitive is byte-identical. The
                # overlay prices the standalone B2/B3 primitive on the single-product boards only, which is
                # why the hook is here and not in the `full` branch.
                from .primitive_overlay import project
                view["primitive"] = project(P, view, primitive, preparation=preparation)
            if leaf is not None:
                # The PhaseProduct leaf's hook, beside the primitive's and of the same shape: the overlay is applied on
                # top of the frozen default view, and with no leaf nothing here runs.
                if board != "pp":
                    raise ValueError("R:leaf-ptp: a PhaseProduct leaf is not offered on the PhaseTripleProduct board")
                from .pp_leaf_overlay import project as leaf_project
                _leaf_delta(leaf, delta_key)
                view["leaf"] = leaf_project(P, view, leaf, delta_key)
            view["tables"] = _all_tables(eng, P)
            _fix_bands_used(view)
            out[board] = view
    return out


def _leaf_delta(leaf, delta_key: str) -> None:
    """A rotations or cma leaf is priced on the PhaseProduct board at `DESIGN_DELTA` only, as on the full board (the
    uniform leaf is catalyticB2, priced at every delta)."""
    from .phase_leaf import Leaf, leaf_of_selection
    form = (leaf if isinstance(leaf, Leaf) else leaf_of_selection(leaf)).form
    if form != "uniform" and delta_key != DESIGN_DELTA:
        raise ValueError(f"R:leaf-delta: a {form} PhaseProduct leaf is priced at delta {DESIGN_DELTA} only, not "
                         f"{delta_key}")


def full_hooks(P: Any, full: Dict[str, Any], view_full: Dict[str, Any], delta_key: str, *, measured: bool = False,
               design: Optional[Dict[str, Any]] = None, hybrid: Optional[Any] = None,
               full_primitive: Optional[Dict[str, Any]] = None, fallback: Optional[Dict[str, str]] = None,
               aqft: Optional[Dict[str, Any]] = None, leaf: Optional[Any] = None,
               sliced: Optional[Dict[str, str]] = None) -> None:
    """The full board's overlay hooks on the frozen coherent result `full` of `P` (a policy or a PhaseProduct provider,
    `pp_provider`), written into `view_full`: the readout, the approximate-QFT driver, the QFT design, the composed pair,
    the hybrid comparator, the full-board primitive and the expected price. `price_views` calls it for a band policy; a
    tree submission's full board calls it with its provider (`tree_route.publish`), so both are priced by the same
    hooks.

    With a declared PhaseProduct leaf (`leaf`, a rotations or cma `phase_leaf.Leaf`), the deterministic hooks run as
    without it, and then `full_leaf_overlay.project` prices the leaf at every PhaseProduct leaf site on top of them,
    with the synthesis methods (`fallback`) handed to it: one division of the pool over every claim. The standalone
    synthesis-method hook does not run beside a leaf (the leaf's block carries the methods' terms).

    `sliced` (`sliced_add_overlay`; None: nothing changes, byte for byte) prices every shifted `addScaled` as one adder of
    width `w2 - sh`: the coherent result `full` (and `view_full`, from its keys) is corrected IN PLACE first, and `P` is
    wrapped (`SlicedProvider`) so the readout and the QFT design see the same sliced currency; both before the hooks below.
    Combinations the option does not compose with are refused by name (`R:sliced-...`)."""
    if sliced is not None:
        from . import sliced_add_overlay
        sliced_add_overlay.check_request(sliced, tree=getattr(P, "route", "policy") == "tree", hybrid=hybrid, aqft=aqft,
                                         full_primitive=full_primitive, fallback=fallback, design=design, leaf=leaf)
        if "slicedAdd" not in full:
            adjusted, _ann = sliced_add_overlay.adjust_full(P, full, sliced)
            full.update(adjusted)
            for key in view_full:
                if key in adjusted:
                    view_full[key] = adjusted[key]
        view_full["slicedAdd"] = full["slicedAdd"]
        P = sliced_add_overlay.wrap(P, sliced)
    if measured:
        from .readout_overlay import project
        view_full["readout"] = project(P, full)
    if aqft is not None:
        from .aqft_overlay import project as aqft_project
        view_full["aqft"] = aqft_project(P, full, aqft, design, measured=measured)
    if design is not None and aqft is not None:
        pass                    # the design is priced inside the driver's block (one division)
    elif design is not None and measured:
        from .readout_qft_overlay import project
        view_full["readoutQft"] = project(P, full, design)
    elif design is not None:
        from .qft_overlay import project
        view_full["qft"] = project(P, full, design)
    if hybrid is not None:
        from .comparator_overlay import project
        # As JSON: the block holds the bound census's own evidence object, which every delta's block shares.
        view_full["hybrid"] = json.loads(json.dumps(project(P, full, hybrid)))
    if leaf is not None:
        if full_primitive is not None:
            raise ValueError("R:leaf-twice: a PhaseProduct leaf and a full-board primitive are not priced together")
        if aqft is not None:
            raise ValueError("R:leaf-aqft: a PhaseProduct leaf is not priced beside an approximate-QFT driver on the "
                             "reference multiplication")
        from . import full_leaf_overlay
        view_full["leaf"] = json.loads(json.dumps(full_leaf_overlay.project(
            P, full, view_full, leaf, design=design, measured=measured, hybrid=hybrid, fallback=fallback)))
        return
    if fallback and (delta_key != DESIGN_DELTA or not (measured or (hybrid is not None and hybrid.readout == "coherent"))):
        raise ValueError(f"a rotation-fallback design is priced beside the semiclassical readout or the "
                         f"coherent HRS-PP-hybrid at delta {DESIGN_DELTA} only, not {delta_key}")
    if full_primitive is not None:
        # The full-board primitive's hook, on top of the frozen full result like the hooks above: the composed
        # price (readout, design or hybrid, and the primitive in one census, one division of the pool, one
        # gradient). The sites a synthesis method names stay rotations (`keep_rs`): one method per site.
        from . import full_board_primitive as fbp
        keep = fbp.kept_scopes(fallback)
        view_full["primitive"] = json.loads(json.dumps(
            fbp.project_hybrid(P, full, hybrid, full_primitive, keep_rs=keep) if hybrid is not None else
            fbp.project_reference(P, full, full_primitive, design=design, measured=measured, keep_rs=keep)))
        if fallback:
            # As without the primitive: beside the semiclassical readout, or beside the coherent HRS-PP-hybrid (B2's
            # hybrid projection holds the exponent IQFT's rotations it does not kick), at DESIGN_DELTA only.
            if delta_key != DESIGN_DELTA or not (measured or (hybrid is not None and hybrid.readout == "coherent")):
                raise ValueError(f"a synthesis-method design is priced beside the semiclassical readout or the coherent "
                                 f"HRS-PP-hybrid at delta {DESIGN_DELTA} only, not {delta_key}")
            from .full_leaf_overlay import expected_with
            expected, synthesis = expected_with(P, full, view_full, fallback)
            view_full["expected"] = json.loads(json.dumps(expected))
            view_full["synthesis"] = json.loads(json.dumps(synthesis))
    elif fallback:
        # Beside the semiclassical readout, or beside the coherent HRS-PP-hybrid (whose base census holds the
        # exponent IQFT); the coherent reference run offers no method.
        if delta_key != DESIGN_DELTA or not (measured or (hybrid is not None and hybrid.readout == "coherent")):
            raise ValueError(f"a rotation-fallback design is priced beside the semiclassical readout or the "
                             f"coherent HRS-PP-hybrid at delta {DESIGN_DELTA} only, not {delta_key}")
        from .fallback_overlay import priced_of
        expected, synthesis = priced_of(P, full, view_full, fallback)
        view_full["expected"] = json.loads(json.dumps(expected))
        view_full["synthesis"] = json.loads(json.dumps(synthesis))
