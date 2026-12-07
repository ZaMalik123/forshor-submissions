"""A tree that names the PhaseProduct entry it takes as its input (`def phaseProductEntry : String := "<id>"`, `--pp-entry DIR`): the entry
must hold this very tree, and its tree-only proofs (the PhaseProduct board's Q, the widths, the full board's Q) and its palette envelope are
taken instead of run again, each only when it is exactly the record this run would write, at the same ForShor commit. The lake is scripted.

Fails if a run without an entry changes, if a proof is taken whose module text differs, if an entry of another tree or board is accepted, or if
an unreadable bundle is reported as a verdict.
"""
from __future__ import annotations

import copy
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
from tree_route.tests.test_tree_early_gate import ALL, EARLY, doc_with_palette, sto_tree  # noqa: E402
from tree_route.tests.test_tree_route import FakeLake, fake_pricer  # noqa: E402

pytestmark = pytest.mark.engine
ENTRY = "ab" * 20
TAKEN = ["full-qubits", "palette", "qubits", "widths"]
PROOFS = {"qubits": "qubitsProof", "widths": "widthsProof", "full-qubits": "fullQubitsProof"}


def with_entry(source: str, entry: str = ENTRY) -> str:
    return source.replace("\ndef tree", f'\ndef phaseProductEntry : String := "{entry}"\n\ndef tree', 1)


def run(tmp_path: Path, monkeypatch, doc, source: str, pp_entry_dir=None, gates=None):
    """One verification at the verifier pin, with the scripted lake and an STO tree at the epoch's pins (so the palette envelope is the real
    `tree_general_envelope`). `gates` collects the palette gate's calls."""
    from export_v2.readout_overlay import VERIFIER_PIN
    monkeypatch.setattr(verify, "checkout_commit", lambda tree: VERIFIER_PIN)
    if gates is not None:
        real = verify._palette_gate

        def spy(policy_json, **kw):
            gates.append(Path(kw["workdir"]).name)
            return real(policy_json, **kw)
        monkeypatch.setattr(verify, "_palette_gate", spy)
    fake = FakeLake(tmp_path / "tree", doc)
    result = verify.verify(source.encode("utf-8"), forshor_tree=tmp_path / "forshor", workdir=tmp_path / "work", lake=fake,
                           pricer=fake_pricer, full_extras=lambda raw: {4095: 416, 4096: 416}, sto_tree=sto_tree(tmp_path),
                           pp_entry_dir=pp_entry_dir)
    return result, fake


@pytest.fixture
def parent(tmp_path, monkeypatch):
    """The PhaseProduct entry: a published tree's verification, its document and its source."""
    doc = doc_with_palette()
    source = starter.template(doc["raw"])
    record, _ = run(tmp_path / "parent", monkeypatch, doc, source)
    assert record["status"] == "success" and record["publishable"], record["detail"]
    return record, doc, source


def bundle(directory: Path, record, *, found=True, entry=None, verification=None) -> Path:
    """The bundle `scripts/ci/pp_entry.py fetch` writes for `record` archived as `ENTRY` (`archive_policy.write_policy`'s files)."""
    from export_v2 import pp_input
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "lookup.json").write_text(json.dumps({"schema": pp_input.LOOKUP_SCHEMA, "id": ENTRY, "found": found,
                                                       "archiveCommit": "c" * 40}))
    if found:
        stored = verification if verification is not None else {k: v for k, v in record.items() if k not in ("leanSource", "summarySource")}
        index_entry = {"policy_id": ENTRY, "board": "pp", "boards": ["pp", "full"], "route": "tree", "digest": record["digest"],
                       "mode": record["mode"], **(entry or {})}
        (directory / "entry.json").write_text(json.dumps(index_entry))
        (directory / "verification.json").write_text(json.dumps(stored))
        (directory / "policy.json").write_text(json.dumps({"digest": record["digest"], "mode": record["mode"], "board": "pp",
                                                           "policy": record["policy"]}))
    return directory


def stored(record):
    return {k: v for k, v in record.items() if k not in ("leanSource", "summarySource")}


def test_without_an_entry_the_run_and_its_record_are_unchanged(tmp_path, monkeypatch, parent):
    """No bundle (none given, or a directory the fetch left empty): every stage runs and the record carries no `ppEntry`, whether or not the
    source names an entry."""
    record, doc, source = parent
    child = with_entry(source)
    named, fake = run(tmp_path / "a", monkeypatch, doc, child)
    empty, fake_empty = run(tmp_path / "b", monkeypatch, doc, child, pp_entry_dir=tmp_path / "nothing-fetched")
    for result, lake in ((named, fake), (empty, fake_empty)):
        assert result["status"] == "success" and lake.calls == ALL and "ppEntry" not in result, result["detail"]

    def same(r):
        return {k: v for k, v in r.items() if k not in ("createdAt", "seconds", "leanSha256", "leanSource")}
    assert same(named) == same(empty) == same(record)


def test_an_entry_with_the_same_proofs_is_taken_instead_of_proving_again(tmp_path, monkeypatch, parent):
    record, doc, source = parent
    gates = []
    result, fake = run(tmp_path / "child", monkeypatch, doc, with_entry(source), bundle(tmp_path / "bundle", record), gates=gates)
    assert result["status"] == "success" and result["publishable"], result["detail"]
    assert fake.calls == EARLY, "the qubits, widths and full-qubits modules are not compiled again"
    assert gates == [], "neither palette call runs"
    assert result["ppEntry"] == {"id": ENTRY, "reused": TAKEN}
    for key in (*PROOFS.values(), "envelope"):
        assert result[key] == record[key], key
    assert all(result["stages"][stage] == 0.0 for stage in PROOFS) and set(result["telemetry"]["stages"]) == set(EARLY)
    assert result["axioms"] == record["axioms"] and result["obligations"] == record["obligations"]
    assert result["digest"] == record["digest"]
    assert {k: v for k, v in result["claim"].items() if k != "assurance"} == {k: v for k, v in record["claim"].items() if k != "assurance"}
    assert not (tmp_path / "child" / "tree" / verify.FULL_QUBITS).exists()


def test_the_claim_names_the_reused_proofs_and_the_entry(tmp_path, monkeypatch, parent):
    # Fails if the claim says a reused proof was kernel-checked at this submission: it names the entry it was checked at.
    record, doc, source = parent
    assert ENTRY[:12] not in record["claim"]["assurance"]
    result, _ = run(tmp_path / "child", monkeypatch, doc, with_entry(source), bundle(tmp_path / "bundle", record))
    assurance = result["claim"]["assurance"]
    assert assurance.startswith(record["claim"]["assurance"].split("; evaluated")[0])
    taken = f"TreePolicyQubits.qubits, TreePolicyWidths.widths, TreePolicyFullQubits.fullQubits kernel-checked at PhaseProduct entry {ENTRY[:12]}"
    assert taken in assurance and "not checked again at this submission" in assurance
    other = stored(record)
    other["widthsProof"] = dict(other["widthsProof"], source=other["widthsProof"]["source"] + "\n")
    proved, _ = run(tmp_path / "again", monkeypatch, doc, with_entry(source), bundle(tmp_path / "b2", record, verification=other))
    assert "TreePolicyQubits.qubits, TreePolicyFullQubits.fullQubits kernel-checked at" in proved["claim"]["assurance"]


def test_the_obligations_of_each_reused_proof_are_in_its_theorems_namespace():
    # The publish side (`archive_policy.check_pp_reuse`) compares the copied axiom reports by the namespace of each proof's theorem.
    from tree_route import lean_modules
    for namespace, obligations in ((lean_modules.QUBITS_NAMESPACE, lean_modules.QUBIT_OBLIGATIONS),
                                   (lean_modules.WIDTHS_NAMESPACE, lean_modules.WIDTH_OBLIGATIONS),
                                   (lean_modules.FULL_QUBITS_NAMESPACE, lean_modules.FULL_QUBIT_OBLIGATIONS)):
        assert all(name.startswith(f"{namespace}.") for name in obligations), namespace
        assert not any(name.startswith(f"{namespace}.") for name in (*lean_modules.OBLIGATIONS, *lean_modules.CHECK_OBLIGATIONS))


def test_the_publish_side_accepts_what_was_taken(tmp_path, monkeypatch, parent):
    """The archive's check (`archive_policy.check_pp_reuse`) finds every taken record equal to the entry's archived one."""
    import archive_policy
    record, doc, source = parent
    result, _ = run(tmp_path / "child", monkeypatch, doc, with_entry(source), bundle(tmp_path / "bundle", record))
    archived = tmp_path / "checkout" / archive_policy.DIR / ENTRY
    archived.mkdir(parents=True)
    (archived / "verification.json").write_text(json.dumps(stored(record)))
    archive_policy.check_pp_reuse(tmp_path / "checkout", result, ENTRY)
    assert set(result["ppEntry"]["reused"]) <= {"palette", "mirror", *archive_policy.REUSED_TREE_PROOFS}


@pytest.mark.slow
def test_a_record_with_taken_proofs_is_published_as_the_entry_s_is(tmp_path, monkeypatch):
    """`tree_route.publish.check_record` re-derives every taken record from the printed tree (real pricing) and accepts it unchanged."""
    from export_v2.evidence import EvidenceStore
    from export_v2.readout_overlay import VERIFIER_PIN
    from tree_route import publish
    from tree_route.tests.test_tree_publish import record_for
    from tree_route.tests.test_tree_route import fixture
    monkeypatch.setattr(verify, "checkout_commit", lambda tree: VERIFIER_PIN)
    raw = fixture("ref_mixed")["raw"]
    record, model = record_for(tmp_path / "parent", raw)
    monkeypatch.setattr(verify, "verify", lambda *a, real=verify.verify, **kw: real(*a, **kw, pp_entry_dir=bundle(tmp_path / "bundle", record)))
    child, _ = record_for(tmp_path / "taken", raw, source=with_entry(starter.template(raw)))
    assert child["status"] == "success" and child["ppEntry"] == {"id": ENTRY, "reused": TAKEN}, child.get("detail")
    publish.check_record(child, model=model, store=EvidenceStore(envelope=child["envelope"]))


@pytest.mark.parametrize("stage", sorted(PROOFS))
def test_a_proof_whose_module_text_differs_is_proved_again(tmp_path, monkeypatch, parent, stage):
    record, doc, source = parent
    other = stored(record)
    other[PROOFS[stage]] = dict(other[PROOFS[stage]], source=other[PROOFS[stage]]["source"] + "\n")
    result, fake = run(tmp_path / "child", monkeypatch, doc, with_entry(source), bundle(tmp_path / "bundle", record, verification=other))
    assert result["status"] == "success", result["detail"]
    assert fake.calls == EARLY + [stage]
    assert result["ppEntry"]["reused"] == [s for s in TAKEN if s != stage]
    assert result[PROOFS[stage]] == record[PROOFS[stage]], "the record is the one this run proved"
    assert result["stages"][stage] == 1.0


def test_a_full_qubits_proof_without_the_peak_roots_is_proved_again(tmp_path, monkeypatch, parent):
    """An entry verified before the full board's module named its peak roots holds another module text: it is not taken."""
    record, doc, source = parent
    other = stored(record)
    other["fullQubitsProof"] = {k: v for k, v in other["fullQubitsProof"].items() if k != "roots"}
    result, fake = run(tmp_path / "child", monkeypatch, doc, with_entry(source), bundle(tmp_path / "bundle", record, verification=other))
    assert result["status"] == "success" and fake.calls == EARLY + ["full-qubits"], result["detail"]
    assert result["fullQubitsProof"] == record["fullQubitsProof"] and "roots" in result["fullQubitsProof"]


def test_a_proof_without_its_axiom_report_is_proved_again(tmp_path, monkeypatch, parent):
    from tree_route import lean_modules
    record, doc, source = parent
    other = stored(record)
    other["axioms"] = {k: v for k, v in other["axioms"].items() if k not in lean_modules.WIDTH_OBLIGATIONS}
    result, fake = run(tmp_path / "child", monkeypatch, doc, with_entry(source), bundle(tmp_path / "bundle", record, verification=other))
    assert result["status"] == "success" and fake.calls == EARLY + ["widths"], result["detail"]
    assert all(name in result["axioms"] for name in lean_modules.WIDTH_OBLIGATIONS)


def test_an_entry_kernel_checked_at_another_forshor_commit_gives_nothing(tmp_path, monkeypatch, parent):
    """The entry's commit is the one its palette envelope's kernel record names; at another commit nothing is taken and every stage runs."""
    record, doc, source = parent
    other = stored(record)
    other["envelope"] = copy.deepcopy(other["envelope"])
    other["envelope"]["record"]["kernel"]["forshorCommit"] = "0" * 40
    gates = []
    result, fake = run(tmp_path / "child", monkeypatch, doc, with_entry(source), bundle(tmp_path / "bundle", record, verification=other),
                       gates=gates)
    assert result["status"] == "success" and fake.calls == ALL and gates == ["preflight", "work"], result["detail"]
    assert result["ppEntry"] == {"id": ENTRY, "reused": []}
    assert result["envelope"] == record["envelope"], "this run's own envelope"


def test_an_entry_without_an_envelope_gives_nothing(tmp_path, monkeypatch, parent):
    record, doc, source = parent
    other = {k: v for k, v in stored(record).items() if k != "envelope"}
    result, fake = run(tmp_path / "child", monkeypatch, doc, with_entry(source), bundle(tmp_path / "bundle", record, verification=other))
    assert result["status"] == "success" and fake.calls == ALL and result["ppEntry"]["reused"] == []


def refused(result, fake, rule, calls):
    assert (result["status"], result["phase"], result["fault"]) == ("refused", "pp-input", "verdict"), result["detail"]
    assert f"({rule})" in result["detail"] and fake.calls == calls
    assert result["ppEntry"] == {"id": ENTRY, "reused": []} and "widthsProof" not in result


def test_an_entry_of_another_policy_is_refused(tmp_path, monkeypatch, parent):
    record, doc, source = parent
    child = with_entry(source)
    digest = run(tmp_path / "d", monkeypatch, doc, child, bundle(tmp_path / "bd", record, entry={"digest": "f" * 64}))
    refused(*digest, "R:pp-input-policy", EARLY)
    mode = run(tmp_path / "m", monkeypatch, doc, child, bundle(tmp_path / "bm", record, entry={"mode": "other"}))
    refused(*mode, "R:pp-input-policy", EARLY)
    route = run(tmp_path / "r", monkeypatch, doc, child, bundle(tmp_path / "br", record, entry={"route": "policy"}))
    refused(*route, "R:pp-input-policy", EARLY)
    other_raw = stored(record)
    other_raw["printed"] = dict(other_raw["printed"], raw=dict(other_raw["printed"]["raw"], exact_widths=False))
    printed = run(tmp_path / "p", monkeypatch, doc, child, bundle(tmp_path / "bp", record, verification=other_raw))
    refused(*printed, "R:pp-input-policy", EARLY)
    band = run(tmp_path / "v", monkeypatch, doc, child, bundle(tmp_path / "bv", record, verification=dict(stored(record), route="policy")))
    refused(*band, "R:pp-input-policy", EARLY)


def test_an_entry_the_archive_does_not_have_is_refused_before_any_lean(tmp_path, monkeypatch, parent):
    record, doc, source = parent
    result = run(tmp_path / "c", monkeypatch, doc, with_entry(source), bundle(tmp_path / "b", record, found=False))
    assert (result[0]["status"], result[0]["phase"]) == ("refused", "pp-input") and "R:pp-input-unknown" in result[0]["detail"]
    assert result[1].calls == [] and "ppEntry" not in result[0], "no entry was loaded"


@pytest.mark.parametrize("entry", [{"fullPrimitive": "catalyticB2", "fullPrimitiveTKind": "deterministic", "primitive": "catalyticB2"},
                                   {"leaf": {"schema": "forshor.phase-leaf/v1", "form": "rotations", "method": "fallback"}}])
def test_an_entry_priced_otherwise_on_the_phase_product_row_is_refused(tmp_path, monkeypatch, parent, entry):
    # Fails if the verify side accepts an entry the publish job then refuses (R:pp-input-kind): the full-board primitive
    # and the leaf are compared, as the archive compares them.
    record, doc, source = parent
    refused(*run(tmp_path / "c", monkeypatch, doc, with_entry(source), bundle(tmp_path / "b", record, entry=entry)), "R:pp-input-kind", EARLY)


@pytest.mark.parametrize("entry", [{"board": "ptp", "boards": ["ptp"]}, {"boards": ["full"]}])
def test_an_entry_off_the_phase_product_board_is_refused(tmp_path, monkeypatch, parent, entry):
    record, doc, source = parent
    refused(*run(tmp_path / "c", monkeypatch, doc, with_entry(source), bundle(tmp_path / "b", record, entry=entry)), "R:pp-input-board", EARLY)


@pytest.mark.parametrize("damage", ["lookup", "other-id", "verification"])
def test_an_unreadable_bundle_is_a_stop_of_the_verification_not_a_verdict(tmp_path, monkeypatch, parent, damage):
    record, doc, source = parent
    directory = bundle(tmp_path / "b", record)
    if damage == "lookup":
        (directory / "lookup.json").write_text("{not json")
    elif damage == "other-id":
        (directory / "lookup.json").write_text(json.dumps({"schema": "forshor.pp-entry-lookup/v1", "id": "cd" * 20, "found": True}))
    else:
        (directory / "verification.json").unlink()
    result, fake = run(tmp_path / "c", monkeypatch, doc, with_entry(source), directory)
    assert (result["status"], result["phase"], result["fault"], result["deterministic"]) == ("tool-failure", "pp-input", "tool", False)
    assert result["check"] == "verification" and fake.calls == []


def test_the_command_line_passes_the_bundle(tmp_path, monkeypatch):
    seen = {}

    def fake_verify(source, **kw):
        seen.update(kw)
        return {"status": "success", "phase": "full", "detail": "d"}
    monkeypatch.setattr(verify, "verify", fake_verify)
    (tmp_path / "Policy.lean").write_text("x")
    base = ["--lean-policy", str(tmp_path / "Policy.lean"), "--forshor-tree", str(tmp_path), "--workdir", str(tmp_path / "w")]
    verify.main(base + ["--pp-entry", str(tmp_path / "entry")])
    assert seen["pp_entry_dir"] == tmp_path / "entry"
    verify.main(base)
    assert seen["pp_entry_dir"] is None
