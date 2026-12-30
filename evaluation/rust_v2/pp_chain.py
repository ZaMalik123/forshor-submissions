"""PhaseProduct input auto-entry chain (`pp_chain`): decision table, derived PP doc, and derived entry ID."""
from __future__ import annotations

import copy
from dataclasses import dataclass
from pathlib import Path
import re
from typing import Any, Optional

import archive_policy
import export_site_v2
import intake_rust
import program_identity
from refusal import Refusal
import rules

_HEX40_RE = re.compile(r"^[0-9a-f]{40}$")


@dataclass(frozen=True)
class ChainDecision:
    action: str
    entry_id: Optional[str] = None
    pp_doc: Optional[dict[str, Any]] = None
    refusal: Optional[Refusal] = None
    ignored_entry: Optional[str] = None

    def to_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "action": self.action,
            "entry_id": self.entry_id,
            "pp_doc": self.pp_doc,
            "refusal": self.refusal.to_json() if self.refusal is not None else None,
        }
        if self.ignored_entry is not None:
            out["ignored_entry"] = self.ignored_entry
        return out


def derived_entry_id(head_sha: str, policy_digest: str) -> str:
    """Deterministic 40-hex submission ID of a derived PhaseProduct entry (`forshor.pp-input/v1`)."""
    return export_site_v2.sha256_canonical(
        {"schema": "forshor.pp-input/v1", "head": head_sha, "policyDigest": policy_digest}
    )[:40]


def derive_pp_input(canonical_sub: dict[str, Any]) -> Optional[dict[str, Any]]:
    """Derive the standalone PhaseProduct submission document for an order-finding submission."""
    board = canonical_sub.get("board")
    if board == "compose":
        mod = export_site_v2._compose_product_module(canonical_sub)
        if mod is None or mod.get("mode") != "PhaseProduct":
            return None
        return {"board": "pp", "request": copy.deepcopy(mod)}
    if board == "full":
        req = canonical_sub.get("request")
        if not isinstance(req, dict) or req.get("mode") != "PhaseProduct" or not isinstance(req.get("bands"), list):
            return None
        raw_sub = canonical_sub.get("submitted") or {}
        sub_out: dict[str, Any] = {}
        for k in ("submitted_phase_leaf", "submitted_primitive", "leaf", "primitive", "adder"):
            if k in raw_sub:
                sub_out[k] = copy.deepcopy(raw_sub[k])
        return {"board": "pp", "request": copy.deepcopy(req), "submitted": sub_out}
    return None


def _norm_adder(adder: Any) -> Optional[str]:
    if not adder or adder in ("default", "cuccaro", "plain"):
        return None
    return str(adder)


def _extract_entry_login(sub: dict[str, Any]) -> str:
    if isinstance(sub.get("githubLogin"), str):
        return sub["githubLogin"]
    if isinstance(sub.get("source"), dict) and isinstance(sub["source"].get("github_login"), str):
        return sub["source"]["github_login"]
    for c in sub.get("contributors") or []:
        if isinstance(c, dict) and c.get("role") == "submitter" and isinstance(c.get("githubLogin"), str):
            return c["githubLogin"]
    return ""


def _extract_submitted_at(sub: dict[str, Any]) -> str:
    if isinstance(sub.get("submittedAt"), str):
        return sub["submittedAt"]
    if isinstance(sub.get("source"), dict) and isinstance(sub["source"].get("created_at"), str):
        return sub["source"]["created_at"]
    return ""


def _extract_entry_id(sub: dict[str, Any]) -> str:
    return str(sub.get("id") or sub.get("policy_id") or "")


def _extract_entry_boards(sub: dict[str, Any]) -> list[str]:
    if isinstance(sub.get("boards"), list):
        return [str(b) for b in sub["boards"]]
    if isinstance(sub.get("board"), str):
        return [str(sub["board"])]
    return []


def _extract_entry_adder(sub: dict[str, Any]) -> Optional[str]:
    if "adder" in sub:
        return _norm_adder(sub.get("adder"))
    req = (sub.get("canonicalSubmission") or {}).get("request") or sub.get("request") or {}
    if isinstance(req, dict):
        if req.get("sliced_add") is True:
            return "sliced"
        if "adder" in req:
            return _norm_adder(req.get("adder"))
    return None


def _entry_program_keys(
    sub: dict[str, Any],
    state: dict[str, Any],
    *,
    binary: Optional[Path] = None,
) -> set[str]:
    """Return the set of program digests (`policyDigest` and, where computable, `entry_program`) for `sub`."""
    keys: set[str] = set()
    for k in ("policyDigest", "digest", "programDigest"):
        if isinstance(sub.get(k), str) and sub[k]:
            keys.add(sub[k])
    csub = sub.get("canonicalSubmission") or (sub.get("verification") or {}).get("canonicalSubmission")
    if isinstance(csub, dict):
        try:
            keys.add(intake_rust._sub_program_digest(csub, binary=binary))
        except Exception:  # noqa: BLE001
            pass
        try:
            keys.add(program_identity.entry_program(csub, binary=binary))
        except Exception:  # noqa: BLE001
            pass
    elif isinstance(sub.get("request"), dict):
        doc = {"board": "pp", "request": sub["request"], "submitted": sub.get("submitted") or {}}
        try:
            keys.add(intake_rust._sub_program_digest(doc, binary=binary))
        except Exception:  # noqa: BLE001
            pass
        try:
            keys.add(program_identity.entry_program(doc, binary=binary))
        except Exception:  # noqa: BLE001
            pass
    return keys


def _entry_matches_kind_axes(
    sub: dict[str, Any],
    state: dict[str, Any],
    target_axes: Optional[dict[str, Any]],
    *,
    is_composed: bool = False,
) -> bool:
    if target_axes is None:
        return True
    if sub.get("overflow") != target_axes.get("overflow"):
        if not (sub.get("overflow") in (None, "grow") and target_axes.get("overflow") in (None, "grow")):
            return False
    if is_composed:
        return True
    if "negation" in target_axes and (sub.get("negation") or None) != (target_axes.get("negation") or None):
        return False
    if "leaf" in target_axes:
        t_leaf = target_axes.get("leaf")
        if not (isinstance(t_leaf, dict) and t_leaf.get("form") in export_site_v2.PP_ONLY_LEAF_FORMS):
            sub_leaf = sub.get("leaf")
            if sub_leaf is None and isinstance(state.get("rows"), dict):
                eid = _extract_entry_id(sub)
                for rlist in state["rows"].values():
                    if isinstance(rlist, list):
                        for r in rlist:
                            if isinstance(r, dict) and r.get("rowId") == eid and "leaf" in r:
                                sub_leaf = r.get("leaf")
                                break
            if isinstance(sub_leaf, dict):
                sub_leaf = {k: v for k, v in sub_leaf.items() if k != "schema"}
            if sub_leaf != t_leaf:
                return False
    if "primitive" in target_axes:
        sub_prim = sub.get("primitive") or sub.get("afPrimitive") or sub.get("fullPrimitive")
        if sub_prim == "catalyticB2":
            sub_prim = "catalytic-b2"
        elif sub_prim == "adaptiveB3":
            sub_prim = "adaptive-b3"
        if sub_prim != target_axes.get("primitive"):
            return False
    return True


def find_rebind_entry(
    state: dict[str, Any],
    policy_digest: str,
    adder: Optional[str],
    own_login: str,
    *,
    target_axes: Optional[dict[str, Any]] = None,
    extra_digests: Optional[set[str]] = None,
    is_composed: bool = False,
    binary: Optional[Path] = None,
) -> Optional[str]:
    """Find an already-published, non-retired PhaseProduct entry with equal program digest and adder.
    Prefers `own_login`'s entry, then the earliest `submittedAt`, then the lowest `id`.
    """
    if not isinstance(state, dict):
        return None
    retired = set(state.get("retiredSubmissionIds") or state.get("retired_ids") or [])
    raw_subs = state.get("submissions")
    if raw_subs is None:
        raw_subs = state.get("policies") or []
    wanted_digests = {policy_digest} | (extra_digests or set())
    want_adder = _norm_adder(adder)

    candidates: list[dict[str, Any]] = []
    for sub in raw_subs:
        if not isinstance(sub, dict):
            continue
        eid = _extract_entry_id(sub)
        if not eid or eid in retired or sub.get("retired") is True:
            continue
        if "pp" not in _extract_entry_boards(sub):
            continue
        sub_keys = _entry_program_keys(sub, state, binary=binary)
        if not (sub_keys & wanted_digests):
            continue
        if not is_composed and _extract_entry_adder(sub) != want_adder:
            continue
        if not _entry_matches_kind_axes(sub, state, target_axes, is_composed=is_composed):
            continue
        candidates.append(sub)

    if not candidates:
        return None

    own_low = (own_login or "").lower()
    candidates.sort(
        key=lambda s: (
            0 if _extract_entry_login(s).lower() == own_low else 1,
            _extract_submitted_at(s),
            _extract_entry_id(s),
        )
    )
    return _extract_entry_id(candidates[0])


def _design_adder(canonical_sub: dict[str, Any], pp_doc: dict[str, Any]) -> Optional[str]:
    req = pp_doc.get("request") or {}
    if req.get("sliced_add") is True:
        return "sliced"
    if isinstance(req.get("adder"), str):
        return _norm_adder(req["adder"])
    return None


def _bundle_from_state(state: dict[str, Any], entry_id: str) -> Optional[dict[str, Any]]:
    if not isinstance(state, dict):
        return None
    if isinstance(state.get("bundles"), dict) and entry_id in state["bundles"]:
        return state["bundles"][entry_id]
    if state.get("id") == entry_id and ("entry" in state or "lookup" in state):
        return state
    retired = set(state.get("retiredSubmissionIds") or state.get("retired_ids") or [])
    raw_subs = state.get("submissions") if "submissions" in state else state.get("policies")
    if not isinstance(raw_subs, list):
        return None
    found = next((s for s in raw_subs if isinstance(s, dict) and _extract_entry_id(s) == entry_id), None)
    if found is None:
        return {
            "id": entry_id,
            "lookup": {"schema": "forshor.pp-entry-lookup/v1", "id": entry_id, "found": False},
            "retiredIds": list(retired),
        }
    boards = _extract_entry_boards(found)
    entry_obj = {
        "policy_id": entry_id,
        "board": "pp" if "pp" in boards else (boards[0] if boards else found.get("board", "pp")),
        "boards": boards,
        "digest": found.get("policyDigest") or found.get("digest"),
        "mode": found.get("mode") or "PhaseProduct",
        "adder": found.get("adder"),
        "leaf": found.get("leaf"),
        "primitive": found.get("primitive") or found.get("afPrimitive"),
        "overflow": found.get("overflow"),
        "negation": found.get("negation"),
    }
    return {
        "id": entry_id,
        "lookup": {"schema": "forshor.pp-entry-lookup/v1", "id": entry_id, "found": True},
        "entry": entry_obj,
        "verification": found.get("verification") or {},
        "retiredIds": list(retired),
    }


def decide(
    canonical_sub: dict[str, Any],
    *,
    state: Optional[dict[str, Any]] = None,
    own_login: str = "",
    pending_heads: Optional[set[str]] = None,
    flag: str = "off",
    head_sha: Optional[str] = None,
    pp_entry_bundle: Optional[dict[str, Any] | Path] = None,
    binary: Optional[Path] = None,
) -> ChainDecision:
    """Run the PhaseProduct input decision table for `canonical_sub`."""
    state = state or {}
    pending = pending_heads or set()
    board = canonical_sub.get("board")
    declared = canonical_sub.get("phaseProductEntry")

    # Row: PTP mode (or ptp board, or request.mode == PhaseTripleProduct with phaseProductEntry)
    req_mode = (canonical_sub.get("request") or {}).get("mode")
    if board == "ptp" or req_mode == "PhaseTripleProduct":
        if declared is not None or board == "full":
            return ChainDecision(action="refuse", refusal=rules.pp_rule_refusal("input-ptp"))
        return ChainDecision(action="as_is")

    if board == "compose":
        mod = export_site_v2._compose_product_module(canonical_sub)
        if mod is not None and mod.get("mode") == "PhaseTripleProduct":
            return ChainDecision(action="refuse", refusal=rules.pp_rule_refusal("input-ptp"))

    # Row: the file has phaseProductEntry but no design (pp-input-unused)
    if board in ("pp", "full") and not export_site_v2.has_full_only_design(canonical_sub):
        if declared is not None:
            if flag == "off":
                return ChainDecision(action="refuse", refusal=rules.pp_rule_refusal("input-unused"))
            return ChainDecision(action="as_is", entry_id=None, ignored_entry=declared)
        return ChainDecision(action="as_is")

    # Order-finding design (compose or full with design)
    if canonical_sub.get("experiment") is True and declared is None:
        return ChainDecision(action="as_is")
    pp_doc = derive_pp_input(canonical_sub)
    if pp_doc is None:
        return ChainDecision(action="refuse", refusal=rules.pp_rule_refusal("input-missing"))

    if declared is not None and (not isinstance(declared, str) or not _HEX40_RE.fullmatch(declared)):
        return ChainDecision(action="refuse", refusal=rules.pp_rule_refusal("input-form"))

    # Check if named entry is a verified pending head
    if isinstance(declared, str) and declared in pending:
        wait_ref = rules.pp_rule_refusal("input-unknown", entry=declared[:7])
        return ChainDecision(action="wait", entry_id=declared, refusal=wait_ref)

    eff_bundle = pp_entry_bundle if pp_entry_bundle is not None else (
        _bundle_from_state(state, declared) if isinstance(declared, str) else None
    )
    mismatch = intake_rust.check_pp_input_bundle(canonical_sub, eff_bundle, binary=binary)

    if declared is not None and mismatch is None:
        return ChainDecision(action="as_is", entry_id=declared)

    # Mismatch (or declared is None)
    if flag == "off":
        ref = mismatch or rules.pp_rule_refusal("input-missing")
        return ChainDecision(action="refuse", refusal=ref)

    # Compute program digest and adder for rebind / derive
    policy_digest = intake_rust._sub_program_digest(pp_doc, binary=binary)
    extra_digests: set[str] = {policy_digest}
    try:
        extra_digests.add(program_identity.entry_program(pp_doc, binary=binary))
    except Exception:  # noqa: BLE001
        pass

    adder = _design_adder(canonical_sub, pp_doc)
    is_composed = board == "compose" or (board == "full" and intake_rust.needs_compose_route(canonical_sub))
    target_axes = None if is_composed else intake_rust._sub_kind_axes(canonical_sub)

    rebind_target = find_rebind_entry(
        state,
        policy_digest,
        adder,
        own_login,
        target_axes=target_axes,
        extra_digests=extra_digests,
        is_composed=is_composed,
        binary=binary,
    )
    if rebind_target is not None:
        return ChainDecision(action="rebind", entry_id=rebind_target, pp_doc=pp_doc)

    if flag == "rebind":
        ref = mismatch or rules.pp_rule_refusal("input-missing")
        return ChainDecision(action="refuse", refusal=ref)

    eff_head = head_sha if (isinstance(head_sha, str) and _HEX40_RE.fullmatch(head_sha)) else ("0" * 40)
    derived_id = derived_entry_id(eff_head, policy_digest)
    return ChainDecision(action="derive", entry_id=derived_id, pp_doc=pp_doc)
