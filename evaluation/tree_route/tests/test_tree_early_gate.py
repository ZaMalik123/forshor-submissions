"""The palette / pin / points / envelope gate of the tree route runs once, early, as a dry run (after the audit stage, before the Lean
stages that cost minutes) and once more, unchanged, after the widths proof. Python only: the lake is scripted.

Fails if a doomed palette or a wrong verifier pin is still reported only after the qubit, widths and full-qubit proofs, or if the early dry run
changes what a passing run records.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

EVALUATION = Path(__file__).resolve().parents[2]
REPO = EVALUATION.parent
for path in (EVALUATION, REPO):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from tree_route import starter, verify  # noqa: E402
from tree_route.tests.test_tree_publish import board_tables_field  # noqa: E402
from tree_route.tests.test_tree_route import FakeLake, document, fake_pricer, fixture  # noqa: E402

pytestmark = pytest.mark.engine
EARLY = ["kernel", "document", "audit"]
ALL = ["kernel", "document", "audit", "qubits", "widths", "full-qubits"]


def sto_tree(tmp_path: Path) -> Path:
    """A scratch STO checkout whose pin files are the epoch's (what `evidence.tree_pins` reads)."""
    from export_v2 import epoch
    model = epoch.model_of()
    sto = tmp_path / "sto"
    sto.mkdir(parents=True, exist_ok=True)
    (sto / "lean-toolchain").write_text(model["lean"] + "\n")
    (sto / "lake-manifest.json").write_text(json.dumps({"packages": [{"name": "ForShor", "rev": model["forshor"]["pin"]}]}))
    (sto / "PROVENANCE.md").write_text(f"upstream `main` at `{model['sto']['commit'][:7]}`\n")
    return sto


def doc_with_palette(raw=None):
    from export_v2 import point_rule
    from tree_route import publish
    raw = raw or fixture("anneal_free_min_qt")["raw"]
    doc = document(raw)
    doc["board_tables"] = board_tables_field(point_rule.policy_rule(publish.policy_json_of(raw)))
    return doc


def run(tmp_path, doc, monkeypatch, commit="pin", **kw):
    from export_v2.readout_overlay import VERIFIER_PIN
    monkeypatch.setattr(verify, "checkout_commit", lambda tree: VERIFIER_PIN if commit == "pin" else commit)
    fake = FakeLake(tmp_path / "tree", doc, **{k: kw.pop(k) for k in ("timeout_at",) if k in kw})
    source = starter.template(starter.EXAMPLES["mixed"]()).encode()
    kw.setdefault("sto_tree", sto_tree(tmp_path))
    result = verify.verify(source, forshor_tree=tmp_path / "forshor", workdir=tmp_path / "work", lake=fake, pricer=fake_pricer,
                           full_extras=lambda raw: {4095: 416, 4096: 416}, **kw)
    return result, fake


def test_a_document_the_kernels_board_fields_do_not_match_stops_before_the_expensive_lean_stages(tmp_path, monkeypatch):
    """The printed document has no `board_tables` (the platform's verifier did not print them): a stop of the verification, never a rejection."""
    result, fake = run(tmp_path, document(fixture("anneal_free_min_qt")["raw"]), monkeypatch)
    assert (result["status"], result["phase"], result["fault"], result["deterministic"]) == ("tool-failure", "points", "deterministic", True), result["detail"]
    assert fake.calls == EARLY, "the qubit, widths and full-qubit proofs must not run for a palette the gate will refuse"
    assert "envelope" not in result and not (tmp_path / "work" / "evidence").exists()


def test_a_wrong_verifier_pin_stops_before_any_lean(tmp_path, monkeypatch):
    result, fake = run(tmp_path, doc_with_palette(), monkeypatch, commit="0" * 40)
    assert (result["status"], result["phase"], result["fault"], result["deterministic"]) == ("tool-failure", "setup", "deterministic", True)
    assert "000000000" in result["detail"] and result["status"] != "refused", "a checkout at another commit is never a rejection of the policy"
    assert fake.calls == [], "an environment error costs no Lean second"
    assert "Lean seconds" not in result["detail"]


def test_an_envelope_the_policy_check_rejects_stops_early(tmp_path, monkeypatch):
    result, fake = run(tmp_path, doc_with_palette(), monkeypatch, sto_tree=None,
                       mirror_fn=lambda policy_json, *a, **k: {"schema": "something else"})
    assert (result["status"], result["phase"]) == ("refused", "mirror") and "not a mirror-evidence envelope" in result["detail"]
    assert fake.calls == EARLY


def test_a_passing_run_is_unchanged_by_the_early_gate(tmp_path, monkeypatch):
    seen = []
    real = verify._palette_gate

    def spy(policy_json, **kw):
        out = real(policy_json, **kw)
        seen.append((Path(kw["workdir"]).name, kw["widths_sha256"], out))
        return out
    monkeypatch.setattr(verify, "_palette_gate", spy)
    result, fake = run(tmp_path, doc_with_palette(), monkeypatch)
    assert result["status"] == "success", result["detail"]
    assert fake.calls == ALL and result["publishable"] is True and result["envelope"]["harness"] == "forshor_tree_check"
    assert [name for name, *_ in seen] == ["preflight", "work"], "one dry run, then the real call"
    early, late = seen
    assert early[1] == late[1] == result["widthsProof"]["sha256"], "the early hash of the widths text is the proved module's"
    assert early[2] == late[2] == result["envelope"], "the dry run reaches the same envelope"
    assert list(result)[:8] == ["schema", "route", "board", "leanSha256", "createdAt", "publishable", "leanSource", "printed"]
    assert (tmp_path / "work" / "evidence").is_dir()


def test_a_failed_run_carries_no_envelope_and_no_evidence_file(tmp_path, monkeypatch):
    result, fake = run(tmp_path, doc_with_palette(), monkeypatch, timeout_at="full-qubits")
    assert (result["status"], result["phase"]) == ("unverified", "full-qubits") and fake.calls == ALL
    assert "envelope" not in result and result["publishable"] is False
    assert not (tmp_path / "work" / "evidence").exists(), "only the dry run wrote evidence, and into its own directory"
    assert list((tmp_path / "work" / "preflight" / "evidence").glob("*.evidence.json"))


def test_the_early_hash_is_the_hash_of_the_text_the_widths_proof_states(tmp_path, monkeypatch):
    """Guards drift between the dry run's hash and the proved module's: the module the lake received is the text that was hashed."""
    result, _ = run(tmp_path, doc_with_palette(), monkeypatch)
    text = (tmp_path / "tree" / verify.WIDTHS).read_text(encoding="utf-8")
    assert hashlib.sha256(text.encode()).hexdigest() == result["widthsProof"]["sha256"]


def test_a_refused_palette_still_leaves_the_evidence_the_diagnostics_step_collects(tmp_path, monkeypatch):
    """The late gate writes `work/evidence/*.json` (uploaded as `mirror-diagnostics`) even when it refused (bad STO pins, a palette the policy
    check rejects); the early dry run writes to `work/preflight/evidence`, so a refusal copies it to the place the workflow collects from."""
    def refusing(policy_json, board, sto, out, fast=False):
        out.mkdir(parents=True, exist_ok=True)
        (out / "b8.record.json").write_text("{}")
        (out / "b8.evidence.json").write_text("{}")
        return {"schema": "something else"}
    result, fake = run(tmp_path, doc_with_palette(), monkeypatch, sto_tree=None, mirror_fn=refusing)
    assert (result["status"], result["phase"]) == ("refused", "mirror"), result["detail"]
    assert fake.calls == EARLY
    assert sorted(p.name for p in (tmp_path / "work" / "evidence").glob("*.json")) == ["b8.evidence.json", "b8.record.json"]
