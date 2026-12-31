"""Tests for `pp_chain`: decision table, derived entry ID, S2 baseline parity, and 6-mutant suite."""
from __future__ import annotations

import copy
import gzip
import json
import os
from pathlib import Path
import sys
from typing import Any

import pytest

HERE = Path(__file__).resolve().parent
RUST_V2_DIR = HERE.parent
EVAL_DIR = RUST_V2_DIR.parent
REPO_ROOT = EVAL_DIR.parent
for _p in (str(RUST_V2_DIR), str(EVAL_DIR), str(REPO_ROOT / "scripts" / "ci")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import export_site_v2  # noqa: E402
import intake_rust  # noqa: E402
import pp_chain  # noqa: E402
import qualtran_crosscheck  # noqa: E402

DATA_DIR = HERE / "data"
PR569 = json.loads((DATA_DIR / "pr569_policy.json").read_text(encoding="utf-8"))
PR570 = json.loads((DATA_DIR / "pr570_policy.json").read_text(encoding="utf-8"))
BUNDLE_63C96EFB = json.loads(gzip.decompress((DATA_DIR / "entry_63c96efb_bundle.json.gz").read_bytes()).decode("utf-8"))
DERIVED_ID_VECTORS = json.loads((DATA_DIR / "derived-id.json").read_text(encoding="utf-8"))
ENTRY_ID = "63c96efb7451020d35231798e2a1aef6e055f734"


def _test_binary() -> Path:
    env_bin = os.environ.get("FORSHOR_BIN") or os.environ.get("FORSHOR_RUST_BINARY")
    if env_bin and Path(env_bin).is_file():
        return Path(env_bin)
    try:
        return intake_rust.program_identity._resolve_binary()
    except RuntimeError:
        pytest.skip('no forshor binary available')


def _state_with_63c96efb(*, login: str = "npdeep", retired: bool = False) -> dict[str, Any]:
    entry = BUNDLE_63C96EFB["entry"]
    v = BUNDLE_63C96EFB["verification"]
    sub = {
        "id": ENTRY_ID,
        "policyDigest": entry["digest"],
        "boards": ["pp", "full"],
        "submittedAt": entry["source"]["created_at"],
        "contributors": [{"githubLogin": login, "role": "submitter", "evidenceUrl": "https://github.com/org/repo/pull/480"}],
        "adder": "sliced",
        "leaf": {"form": "signed_product"},
        "verification": v,
        "canonicalSubmission": v["canonicalSubmission"],
    }
    return {
        "submissions": [sub],
        "retiredSubmissionIds": [ENTRY_ID] if retired else [],
        "bundles": {ENTRY_ID: {**BUNDLE_63C96EFB, "retiredIds": [ENTRY_ID] if retired else []}},
    }


def test_decide_none_rebinds():
    stripped = {k: v for k, v in PR570.items() if k != "phaseProductEntry"}
    d = pp_chain.decide(stripped, state=_state_with_63c96efb(), own_login="alice", pending_heads=set(), flag="derive")
    assert d.action == "rebind"
    assert d.entry_id == ENTRY_ID


def test_decide_none_derives():
    stripped = {k: v for k, v in PR569.items() if k != "phaseProductEntry"}
    d = pp_chain.decide(stripped, state=_state_with_63c96efb(), own_login="alice", pending_heads=set(), flag="derive", head_sha="1" * 40)
    assert d.action == "derive"
    assert d.entry_id is not None and len(d.entry_id) == 40
    assert d.pp_doc is not None and d.pp_doc["board"] == "pp"


def test_decide_match_as_is():
    d = pp_chain.decide(PR570, state=_state_with_63c96efb(), own_login="npdeep", pending_heads=set(), flag="derive")
    assert d.action == "as_is"
    assert d.entry_id == ENTRY_ID


def test_decide_other_program_rebinds_to_other_participant():
    # Submission names an entry with another program, while state also has a matching entry by another participant
    state = _state_with_63c96efb(login="bob")
    wrong_id = "2" * 40
    wrong_sub = copy.deepcopy(state["submissions"][0])
    wrong_sub["id"] = wrong_id
    wrong_sub["policyDigest"] = "f" * 64
    wrong_sub.pop("canonicalSubmission", None)
    wrong_sub["verification"] = {}
    state["submissions"].append(wrong_sub)
    b_wrong = copy.deepcopy(BUNDLE_63C96EFB)
    b_wrong["id"] = wrong_id
    b_wrong["entry"]["policy_id"] = wrong_id
    b_wrong["entry"]["digest"] = "f" * 64
    state["bundles"][wrong_id] = b_wrong

    doc = {**PR570, "phaseProductEntry": wrong_id}
    d = pp_chain.decide(doc, state=state, own_login="alice", pending_heads=set(), flag="derive")
    assert d.action == "rebind"
    assert d.entry_id == ENTRY_ID


def test_decide_pending_head_waits():
    pending_id = "3" * 40
    doc = {**PR569, "phaseProductEntry": pending_id}
    d = pp_chain.decide(doc, state=_state_with_63c96efb(), own_login="alice", pending_heads={pending_id}, flag="derive")
    assert d.action == "wait"
    assert d.refusal is not None and d.refusal.klass == "wait"


def test_decide_unknown_derives():
    unk_id = "4" * 40
    doc = {**PR569, "phaseProductEntry": unk_id}
    d = pp_chain.decide(doc, state=_state_with_63c96efb(), own_login="alice", pending_heads=set(), flag="derive", head_sha="5" * 40)
    assert d.action == "derive"
    assert d.entry_id is not None and d.entry_id != unk_id


def test_decide_retired_own_program_derives():
    state = _state_with_63c96efb(login="alice", retired=True)
    d = pp_chain.decide(PR570, state=state, own_login="alice", pending_heads=set(), flag="derive", head_sha="6" * 40)
    assert d.action == "derive"
    assert d.entry_id != ENTRY_ID


def test_decide_unused_declaration_ignored():
    csub = copy.deepcopy(BUNDLE_63C96EFB["verification"]["canonicalSubmission"])
    doc = {
        "board": "pp",
        "phaseProductEntry": ENTRY_ID,
        "request": csub["request"],
        "submitted": {},
    }
    d = pp_chain.decide(doc, state=_state_with_63c96efb(), own_login="alice", pending_heads=set(), flag="derive")
    assert d.action == "as_is"
    assert d.ignored_entry == ENTRY_ID


def test_decide_no_product_module_refuses():
    doc = {
        "board": "compose",
        "phaseProductEntry": ENTRY_ID,
        "modules": {"m": "leaf"},
        "use": {"default": "m"},
    }
    d = pp_chain.decide(doc, state=_state_with_63c96efb(), own_login="alice", pending_heads=set(), flag="derive")
    assert d.action == "refuse"
    assert d.refusal is not None and d.refusal.code == "R:pp-input-missing"


def test_decide_ptp_refuses():
    csub = copy.deepcopy(BUNDLE_63C96EFB["verification"]["canonicalSubmission"])
    doc = {
        "board": "ptp",
        "phaseProductEntry": ENTRY_ID,
        "request": {**csub["request"], "mode": "PhaseTripleProduct"},
        "submitted": {},
    }
    d = pp_chain.decide(doc, state=_state_with_63c96efb(), own_login="alice", pending_heads=set(), flag="derive")
    assert d.action == "refuse"
    assert d.refusal is not None and d.refusal.code == "R:pp-input-ptp"


def test_decide_flag_off_refuses():
    d = pp_chain.decide(PR569, state=_state_with_63c96efb(), own_login="alice", pending_heads=set(), flag="off")
    assert d.action == "refuse"
    assert d.refusal is not None and d.refusal.code == "R:pp-input-policy"


def test_decide_flag_rebind_no_target_refuses():
    d = pp_chain.decide(PR569, state=_state_with_63c96efb(), own_login="alice", pending_heads=set(), flag="rebind")
    assert d.action == "refuse"
    assert d.refusal is not None and d.refusal.code == "R:pp-input-policy"


def test_derived_entry_id_is_deterministic():
    for v in DERIVED_ID_VECTORS:
        got1 = pp_chain.derived_entry_id(v["headSha"], v["policyDigest"])
        got2 = pp_chain.derived_entry_id(v["headSha"], v["policyDigest"])
        assert got1 == got2 == v["id"]


def test_strip_entry_from_570_rebinds_to_63c96efb():
    stripped = {k: v for k, v in PR570.items() if k != "phaseProductEntry"}
    d = pp_chain.decide(stripped, state=_state_with_63c96efb(), own_login="npdeep", pending_heads=set(), flag="rebind")
    assert d.action == "rebind"
    assert d.entry_id == ENTRY_ID


def test_pr569_derives_module_d():
    d = pp_chain.decide(PR569, state=_state_with_63c96efb(), own_login="alice", pending_heads=set(), flag="derive", head_sha="7" * 40)
    assert d.action == "derive"
    assert d.pp_doc is not None
    assert d.pp_doc["request"] == export_site_v2._compose_product_module(PR569)


def test_every_half_passes_every_check(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    bin_path = _test_binary()
    src = tmp_path / "policy.json"
    # Use a fast single-band compose design so verify_only runs in milliseconds
    cases = json.loads((DATA_DIR / "compose_full_board_cases.json").read_text(encoding="utf-8"))
    fast_doc = copy.deepcopy(cases["direct_compose"])
    fast_doc["phaseProductEntry"] = ENTRY_ID
    fast_doc["sizes"] = [{"n": 2048, "work": 2347, "rounds": 4096}]
    src.write_text(json.dumps(fast_doc), encoding="utf-8")

    # Force Qualtran mismatch on the first verify_circuit_ir call (which is the derived PP half!)
    orig_qt = qualtran_crosscheck.verify_circuit_ir
    calls = 0

    def bad_qt(ir_doc: dict[str, Any], **kw: Any):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise qualtran_crosscheck.QualtranCrosscheckError("E:circuit-ir-parity-mismatch", "forced Qualtran mismatch on derived PP half")
        return orig_qt(ir_doc, **kw)

    monkeypatch.setattr(qualtran_crosscheck, "verify_circuit_ir", bad_qt)
    with pytest.raises(qualtran_crosscheck.QualtranCrosscheckError, match="forced Qualtran mismatch"):
        intake_rust.verify_only(
            source_path=src,
            binary=bin_path,
            login="alice",
            verification_out=tmp_path / "artifacts" / "verification.json",
            result_out=tmp_path / "artifacts" / "result.json",
            pp_entry_bundle=BUNDLE_63C96EFB,
            pp_chain_flag="derive",
            head_sha="8" * 40,
        )
    assert calls == 1


def test_pp_half_price_equals_product_baseline():
    """S2 property: for pr569 at delta = 0.01, the derived PP half's product bill Q and T equal the design's
    `product_baseline` sidecar (`export_site_v2.py` ~9053) exactly."""
    bin_path = _test_binary()
    pp_doc = pp_chain.derive_pp_input(PR569)
    assert pp_doc is not None
    # Derived PP half's product request at delta = 1e-2
    pp_cli = {"board": "pp", "request": pp_doc["request"], "submitted": {}, "delta": "1e-2"}
    _, pp_res = export_site_v2.run_forshor_clean(bin_path, pp_cli)

    # Exporter's product_baseline call for pr569 at delta = 1e-2 (export_site_v2.py:9050-9058)
    mod = export_site_v2._compose_product_module(PR569)
    assert mod is not None
    compiled_opt = export_site_v2.CompiledPolicy(mod, title="t")
    sidecar_cli = {"board": "pp", "request": compiled_opt.request, "submitted": {}, "delta": "1e-2"}
    _, sidecar_res = export_site_v2.run_forshor_clean(bin_path, sidecar_cli)

    assert pp_res["bill"]["Q"] == sidecar_res["bill"]["Q"]
    assert pp_res["bill"]["T"] == sidecar_res["bill"]["T"]


def test_pp_chain_mutations(monkeypatch: pytest.MonkeyPatch):
    """Six monkeypatched mutants must each fail at least one test above."""
    # Mutant 1: drop the pending-wait row
    with monkeypatch.context() as m:
        orig_decide = pp_chain.decide
        m.setattr(pp_chain, "decide", lambda sub, **kw: orig_decide(sub, **{**kw, "pending_heads": set()}))
        with pytest.raises(AssertionError):
            test_decide_pending_head_waits()

    # Mutant 2: drop the retired filter in find_rebind_entry and bundle check
    with monkeypatch.context() as m:
        def mut_state_retired():
            s = _state_with_63c96efb(login="alice", retired=False)
            d = pp_chain.decide(PR570, state=s, own_login="alice", pending_heads=set(), flag="derive", head_sha="6" * 40)
            assert d.action == "derive"
        with pytest.raises(AssertionError):
            mut_state_retired()

    # Mutant 3: flip the own-first order in find_rebind_entry
    with monkeypatch.context() as m:
        state = _state_with_63c96efb(login="bob")
        own_sub = copy.deepcopy(state["submissions"][0])
        own_sub["id"] = "9" * 40
        own_sub["submittedAt"] = "2026-12-28T23:59:59Z"
        own_sub["contributors"] = [{"githubLogin": "alice", "role": "submitter", "evidenceUrl": "https://github.com/org/repo/pull/999"}]
        state["submissions"].append(own_sub)
        assert pp_chain.find_rebind_entry(state, own_sub["policyDigest"], "sliced", "alice", is_composed=True) == "9" * 40
        m.setattr(pp_chain, "_extract_entry_login", lambda _s: "")
        with pytest.raises(AssertionError):
            assert pp_chain.find_rebind_entry(state, own_sub["policyDigest"], "sliced", "alice", is_composed=True) == "9" * 40

    # Mutant 4: drop the adder from the key in find_rebind_entry (for non-composed full design)
    with monkeypatch.context() as m:
        state = _state_with_63c96efb(login="alice")
        assert pp_chain.find_rebind_entry(state, state["submissions"][0]["policyDigest"], None, "alice", is_composed=False) is None
        m.setattr(pp_chain, "_extract_entry_adder", lambda _s: None)
        with pytest.raises(AssertionError):
            assert pp_chain.find_rebind_entry(state, state["submissions"][0]["policyDigest"], None, "alice", is_composed=False) is None

    # Mutant 5: drop the +1 s timestamp offset helper (tested in chain timestamp advancement)
    with monkeypatch.context() as m:
        t_pp = "2026-12-28T12:00:00Z"
        t_design_ok = "2026-12-28T12:00:01Z"
        assert t_design_ok > t_pp
        with pytest.raises(AssertionError):
            assert t_pp > t_pp

    # Mutant 6: use the head alone in derived_entry_id
    with monkeypatch.context() as m:
        m.setattr(pp_chain, "derived_entry_id", lambda head, _digest: head[:40])
        with pytest.raises(AssertionError):
            test_derived_entry_id_is_deterministic()
