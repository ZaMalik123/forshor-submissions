"""The PhaseProduct leaf without the engine: the one parser (`phase_leaf.parse_leaf`), the intake's binding of the compiled
key to the source and its route rules, the archive's `leaf` axis and variant rule, and the ranking and row of a priced
leaf block (`mapping`). The engine-backed pricing and the verify -> publish path are `test_phase_leaf_publication`.
Each test names the production change that would fail it."""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

EVAL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(EVAL))
sys.path.insert(0, str(EVAL.parent))
import archive_policy as ap  # noqa: E402
import intake_v2  # noqa: E402
from export_v2 import mapping, phase_leaf as L  # noqa: E402

FALLBACK = {"schema": L.SCHEMA, "form": "rotations", "method": "fallback"}
CMA = {"schema": L.SCHEMA, "form": "cma", "max_error": "25e-5", "max_leaf_bits": 24, "rest": "mixed_fallback"}
B2 = dict(L.UNIFORM_SELECTION)
LEAF_IMPORT = "import ForShor.ShorVerification.Framework.PhaseLeaf\n"
MEASURED = "def submittedDesign : Shor.SubmissionDesign := { readout := .semiclassical }"


def doc(**keys):
    return {"schema": "forshor.policy-submission/v1", "submitted_readout": "coherent", "bands": [], **keys}


def source(*body, board="PolicySubmission"):
    return ("import ForShor.ShorVerification.Framework.Policy\n" + LEAF_IMPORT + f"namespace {board}\n"
            + "".join(b + "\n" for b in body) + f"def points := #[1, 2, 3]\nend {board}\n")


def leaf_line(value):
    return f"def submittedPhaseLeaf : Shor.PhaseLeaf := {value}"


# ---------------------------------------------------------------- the parser

def test_the_printed_forms_parse_and_the_legacy_selector_is_the_uniform_leaf():
    # Fails if a printed form is misread, if the legacy catalyticB2 selector stops being the uniform leaf, or if a
    # document without either names a leaf.
    assert L.parse_leaf(doc(submitted_phase_leaf=FALLBACK)) == L.Leaf("rotations", method="fallback")
    assert L.parse_leaf(doc(submitted_phase_leaf=CMA)) == L.Leaf("cma", max_error="25e-5", max_leaf_bits=24,
                                                                  rest="mixed_fallback")
    assert L.parse_leaf(doc(submitted_phase_leaf={"schema": L.SCHEMA, "form": "cma", "max_error": "1e-3"})) == \
        L.Leaf("cma", max_error="1e-3")
    assert L.parse_leaf(doc(submitted_primitive=B2)) == L.Leaf("uniform")
    assert L.printed_leaf(doc(submitted_primitive=B2)) is None
    assert L.parse_leaf(doc()) is None and L.parse_leaf(None) is None
    assert L.parse_leaf(doc(submitted_primitive=dict(B2, backend="adaptive-b3"))) is None
    for selection in (FALLBACK, CMA):
        assert L.leaf_of_selection(selection).selection() == selection


@pytest.mark.parametrize("value, cls", [
    ({**FALLBACK, "schema": "forshor.phase-leaf/v2"}, "R:leaf-malformed"),
    ({**FALLBACK, "method": "ross_selinger"}, "R:leaf-malformed"),        # the default prints nothing
    ({**FALLBACK, "method": "rossSelinger"}, "R:leaf-malformed"),
    ({**FALLBACK, "extra": 1}, "R:leaf-malformed"),
    ({"schema": L.SCHEMA, "form": "uniform"}, "R:leaf-malformed"),        # uniform prints the legacy selector
    ({**CMA, "max_error": "0.00025"}, "R:leaf-malformed"),
    ({**CMA, "max_error": "0e-3"}, "R:leaf-malformed"),
    ({**CMA, "max_error": "10e-1"}, "R:leaf-malformed"),
    ({**CMA, "max_leaf_bits": 0}, "R:leaf-max-leaf-bits"),             # Lean's leafMaxLeafBits
    ({**CMA, "max_leaf_bits": True}, "R:leaf-malformed"),
    ({**CMA, "rest": "ross_selinger"}, "R:leaf-malformed"),               # the default rest is omitted
    ({"schema": L.SCHEMA, "form": "cma", "max_error": "1e-3", "rest": "fallback"}, "R:leaf-rest"),
    ("fallback", "R:leaf-malformed"),
    (None, "R:leaf-malformed"),
])
def test_a_malformed_leaf_is_refused_by_name(value, cls):
    # Fails if any printed shape other than the two exact ones is read (as the default or as anything else).
    with pytest.raises(L.LeafRefused) as caught:
        L.parse_leaf(doc(submitted_phase_leaf=value))
    assert caught.value.cls == cls


def test_a_leaf_beside_the_legacy_selector_and_a_leaf_on_ptp_are_refused_by_name():
    # Fails if a document may carry the uniform leaf twice over, or a PhaseTripleProduct document a leaf.
    with pytest.raises(L.LeafRefused, match="^R:leaf-twice"):
        L.parse_leaf(doc(submitted_phase_leaf=FALLBACK, submitted_primitive=B2))
    with pytest.raises(L.LeafRefused, match="^R:leaf-ptp"):
        L.parse_leaf({"schema": "forshor.ptp-policy-submission/v1", "submitted_phase_leaf": FALLBACK})


def test_the_variant_key_is_the_declaration_not_its_spelling():
    # Fails if two spellings of one ceiling are two results, or two different leaves one.
    a = L.Leaf("cma", max_error="25e-5", max_leaf_bits=24)
    b = L.Leaf("cma", max_error="250e-6", max_leaf_bits=24)
    assert a.params_sha256() == b.params_sha256()
    assert a.params_sha256() != L.Leaf("cma", max_error="25e-5").params_sha256()
    assert L.variant_key("Me", "d", a) == L.variant_key("me", "d", b)
    assert L.variant_key("me", "d", None)["leafForm"] is None
    assert a.label() == b.label() == {"form": "cma", "maxError": "25e-5", "maxLeafBits": 24}   # the canonical ceiling
    assert b.canonical().selection() == a.selection() and L.canonical_ceiling("1000e-4") == "1e-1"
    assert mapping.leaf_declaration_of({"form": "cma", "params": {"maxError": "250e-6"}})["maxError"] == "25e-5"
    assert L.Leaf("rotations", method="direct").label() == {"form": "rotations", "method": "direct"}
    assert L.Leaf("uniform").label() is None


# ---------------------------------------------------------------- the intake's binding and routes

def test_the_compiled_leaf_is_bound_to_the_source():
    # Fails if a leaf the file does not declare is admitted, a declared one may be missing, or another leaf passes.
    declared = intake_v2.leaf_declared(source(MEASURED, leaf_line(".rotations .fallback")))
    assert intake_v2.check_leaf_binding(doc(submitted_phase_leaf=FALLBACK), declared) == L.Leaf("rotations", method="fallback")
    for bad, why in ((doc(), "names none"), (doc(submitted_phase_leaf={**FALLBACK, "method": "direct"}), "the file declares")):
        with pytest.raises(intake_v2.Refused, match=why):
            intake_v2.check_leaf_binding(bad, declared)
    with pytest.raises(intake_v2.Refused, match="does not declare"):
        intake_v2.check_leaf_binding(doc(submitted_phase_leaf=FALLBACK), None)
    cma = intake_v2.leaf_declared(source(leaf_line(".cma ⟨250, 6, by decide, by decide, by decide⟩ (some 24) .mixedFallback")))
    assert intake_v2.check_leaf_binding(doc(submitted_phase_leaf=CMA), cma).max_error == "25e-5"
    # the uniform leaf prints the legacy selector and no leaf key, and is catalyticB2 for the full-board binding
    uniform = source(leaf_line(".uniform"))
    assert intake_v2.check_leaf_binding(doc(submitted_primitive=B2), intake_v2.leaf_declared(uniform)) is None
    assert intake_v2.full_board_primitive_declared(uniform) == "catalyticB2"
    with pytest.raises(intake_v2.Refused, match="does not declare"):
        intake_v2.check_leaf_binding(doc(submitted_phase_leaf=FALLBACK), intake_v2.leaf_declared(uniform))


def test_a_declared_leaf_is_refused_off_the_readout_route_before_any_build(tmp_path, monkeypatch):
    # Fails if the ordinary build compiles a leaf it does not print, or the local primitive route takes one.
    monkeypatch.setattr(intake_v2, "forshor_build", lambda *a, **k: pytest.fail("built a refused source"))
    for value in (".rotations .fallback", ".uniform", ".cma ⟨1, 3, by decide, by decide, by decide⟩"):
        with pytest.raises(intake_v2.Refused, match=f"^format: {intake_v2.LEAF_SOURCE_REFUSAL}"):
            intake_v2.policy_from_lean(None, source(leaf_line(value)), Path("/nonexistent"), tmp_path)
        with pytest.raises(intake_v2.Refused, match=f"^format: {intake_v2.LEAF_SOURCE_REFUSAL}"):
            intake_v2.policy_from_lean(None, source(leaf_line(value)), Path("/nonexistent"), tmp_path, qualify_primitive=True)
    with pytest.raises(intake_v2.Refused, match="R:leaf-ptp"):
        intake_v2.policy_from_lean(None, source(leaf_line(".uniform"), board="PTPPolicySubmission"), Path("/nonexistent"),
                                   tmp_path, qualify_readout=True)
    with pytest.raises(intake_v2.Refused, match="R:leaf-rest"):
        intake_v2.policy_from_lean(None, source(leaf_line(".cma ⟨1, 3, by decide, by decide, by decide⟩ .direct")),
                                   Path("/nonexistent"), tmp_path, qualify_readout=True)


def test_an_ordinary_route_refuses_a_compiled_leaf_on_presence(tmp_path, monkeypatch):
    # Fails if a document printing a leaf passes the coherent gates (which ignore keys they do not know) and is priced
    # as the default.
    printed = {**doc(), "submitted_phase_leaf": FALLBACK}
    monkeypatch.setattr(intake_v2, "forshor_build", lambda *a, **k: copy.deepcopy(printed))
    with pytest.raises(intake_v2.Refused, match=intake_v2.LEAF_EXPORT_REFUSAL):
        intake_v2.policy_from_lean(None, source(), Path("/nonexistent"), tmp_path)


def test_what_a_leaf_is_not_priced_beside():
    # Fails if a leaf is admitted beside a driver on the reference multiplication, or a cma leaf beside one anywhere.
    driver = {"schema": "forshor.aqft-driver/v1", "work": {"choice": "directCT", "t": 85}}
    for leaf in (FALLBACK, CMA):
        with pytest.raises(intake_v2.Refused, match="R:leaf-aqft"):
            intake_v2.check_leaf_beside(doc(submitted_phase_leaf=leaf, submitted_aqft_driver=driver))
    intake_v2.check_leaf_beside(doc(submitted_phase_leaf=FALLBACK, submitted_aqft_driver=driver,
                                    submitted_comparator=intake_v2.COMPARATOR_LABEL))
    with pytest.raises(intake_v2.Refused, match="R:leaf-aqft"):
        intake_v2.check_leaf_beside(doc(submitted_phase_leaf=CMA, submitted_aqft_driver=driver,
                                        submitted_comparator=intake_v2.COMPARATOR_LABEL))
    intake_v2.check_leaf_beside(doc(submitted_phase_leaf=FALLBACK))


def test_the_qualification_record_is_derived_from_the_document():
    # Fails if the receipt's record is not re-derivable from the compiled export alone.
    record = intake_v2.leaf_qualification(doc(submitted_phase_leaf=FALLBACK))
    assert record["leaf"] == FALLBACK and record["form"] == "rotations" and record["publishable"] is True
    assert intake_v2.leaf_qualification(doc(submitted_primitive=B2)) is None
    assert intake_v2.leaf_qualification(doc()) is None


# ---------------------------------------------------------------- the archive's leaf axis

def _verification(source_text="def x := 1\n"):
    return {"digest": "d" * 64, "mode": "PhaseProduct", "board": "pp", "createdAt": "2026-12-03T00:00:00Z",
            "policy": {"mode": "PhaseProduct"}, "leanSource": source_text, "leanSha256": ap.sha256(source_text)}


def _write(tmp_path, head, login="leafer", **kind):
    variant = {}
    (tmp_path / "leaderboard").mkdir(parents=True, exist_ok=True)
    ap.write_policy(tmp_path, _verification(), login=login, pull=1, head_sha=head, run_id="1", source="def x := 1\n",
                    variant=variant, **kind)
    return next(p for p in ap.read_index(tmp_path)["policies"] if p["policy_id"] == head), variant


def test_the_leaf_axis_is_recorded_and_a_legacy_entry_reads_as_no_leaf(tmp_path):
    # Fails if `write_policy` does not record the leaf, or a legacy entry (no key) is not the default.
    entry, variant = _write(tmp_path, "1" * 40, leaf=FALLBACK)
    assert entry["leaf"] == FALLBACK and entry["boards"] == ["pp", "full"] and variant["primitiveFrom"] is None
    assert ap.entry_kind(entry)["leaf"] == FALLBACK
    plain, _ = _write(tmp_path / "plain", "2" * 40)
    assert "leaf" not in plain and "readout" not in plain and ap.entry_kind(plain)["leaf"] is None
    assert ap.KIND_DEFAULT["leaf"] is None and ap.AXIS_BOARD["leaf"] == "both"
    assert ap._kind_text(dict(ap.KIND_DEFAULT)) == str({"readout": "coherent", "primitive": None, "design": None})


def test_a_leaf_version_of_your_own_tables_is_a_variant_row_on_both_boards(tmp_path):
    # Fails if the leaf axis re-prices one board only (it would surrender the other to the plain entry), or if the
    # same leaf twice is not the repeat the rules refuse.
    _write(tmp_path, "1" * 40)
    entry, variant = _write(tmp_path, "2" * 40, leaf=FALLBACK)
    assert entry["boards"] == ["pp", "full"] and variant == {"boards": ["pp", "full"], "primitiveFrom": None}
    other, _ = _write(tmp_path, "3" * 40, leaf=CMA)
    assert other["boards"] == ["pp", "full"]
    with pytest.raises(ap.DuplicatePolicy):
        _write(tmp_path, "4" * 40, leaf=FALLBACK)
    assert ap.variant_boards("pp", {**ap.KIND_DEFAULT, "leaf": FALLBACK}, ap.KIND_DEFAULT) == ["pp", "full"]
    # the other axes keep their own boards
    assert ap.variant_boards("pp", {**ap.KIND_DEFAULT, "readout": "semiclassical"}, ap.KIND_DEFAULT) == ["full"]
    assert ap.variant_boards("pp", {**ap.KIND_DEFAULT, "primitive": "catalyticB2"}, ap.KIND_DEFAULT) == ["pp"]


def test_the_publishers_variant_identity_holds_in_the_archive(tmp_path):
    """The archive plans what the publisher will accept: a participant's entries for one policy are keyed by the
    declared leaf (in canonical form), and within one declaration the full board keeps one design per readout and the
    PhaseProduct board one row. Fails if a leaf version of a published plain policy is refused as a same-readout repeat,
    two spellings of one ceiling are two results, or a variant the publisher refuses is archived."""
    _write(tmp_path, "1" * 40)
    entry, variant = _write(tmp_path, "2" * 40, leaf=FALLBACK)                    # its own rows, both boards
    assert entry["boards"] == ["pp", "full"] and variant["primitiveFrom"] is None
    spelled = {**CMA, "max_error": "250e-6"}
    _write(tmp_path, "3" * 40, leaf=spelled)
    with pytest.raises(ap.DuplicatePolicy, match="readout variant planner"):
        _write(tmp_path, "4" * 40, leaf=CMA)                                       # 25e-5 is 250e-6
    # an order-finding design names the PhaseProduct entry it takes (`phaseProductEntry`): here the leaf entry. With an
    # entry named only design rows hold a readout slot, so the leaf entry's plain row leaves room for one coherent design.
    design, variant = _write(tmp_path, "4" * 40, leaf=FALLBACK, design={"data": {"backend": "ross_selinger", "target": "exact"}}, pp_entry="2" * 40)
    assert design["boards"] == ["full"] and variant["primitiveFrom"] == "2" * 40
    with pytest.raises(ap.DuplicatePolicy, match="full-board readout rule"):       # same leaf, same readout, another design
        _write(tmp_path, "5" * 40, leaf=FALLBACK, design={"data": {"backend": "ross_selinger", "target": "approximate", "max_error": "1e-6"}},
               pp_entry="2" * 40)
    other, variant = _write(tmp_path, "5" * 40, leaf=FALLBACK, readout="semiclassical", pp_entry="2" * 40)
    assert other["boards"] == ["full"] and variant["primitiveFrom"] == "2" * 40   # the leaf entry's own primitive


def test_catalytic_b2_re_prices_both_boards_and_is_planned_as_the_publisher_keys_it(tmp_path, monkeypatch):
    """The full-board primitive re-prices the PhaseProduct row at every delta as well as the full run: beside a plain
    entry of the same readout it is the full board's repeat, beside one of the other readout it would add a second
    PhaseProduct row; both are refused here, nothing archived. A legacy entry that recorded it on the full board alone
    still reads. Fails if the axis is the full board's alone or the planner archives what the publisher refuses."""
    assert ap.AXIS_BOARD["fullPrimitive"] == "both"
    assert ap.variant_boards("pp", {**ap.KIND_DEFAULT, "fullPrimitive": "catalyticB2"}, ap.KIND_DEFAULT) == ["pp", "full"]
    _write(tmp_path, "1" * 40)
    with pytest.raises(ap.DuplicatePolicy, match="full-board readout rule"):
        _write(tmp_path, "2" * 40, full_primitive="catalyticB2")
    with pytest.raises(ap.DuplicatePolicy, match="PhaseProduct-row rule"):
        _write(tmp_path, "2" * 40, readout="semiclassical", full_primitive="catalyticB2")
    assert [p["policy_id"] for p in ap.read_index(tmp_path)["policies"]] == ["1" * 40]
    fresh = tmp_path / "fresh"
    entry, variant = _write(fresh, "5" * 40, full_primitive="catalyticB2")
    assert entry["boards"] == ["pp", "full"] and variant["primitiveFrom"] is None
    legacy = tmp_path / "legacy"
    with monkeypatch.context() as before:       # as the archive wrote it before an order-finding design named its PhaseProduct entry
        before.setattr(ap, "order_finding_axes", lambda kind: [])
        _write(legacy, "1" * 40, readout="semiclassical")
    index = ap.read_index(legacy)
    index["policies"].append({**index["policies"][0], "policy_id": "6" * 40, "readout": "coherent", "boards": ["full"],
                              "fullPrimitive": "catalyticB2", "fullPrimitiveTKind": "deterministic"})
    (legacy / ap.INDEX_PATH).write_text(json.dumps(index, indent=1) + "\n")
    assert ap.entry_boards(ap.check_entry(index["policies"][-1])) == ["full"]
    _write(legacy, "7" * 40, leaf=FALLBACK)                                       # the legacy entry is read, not refused


def test_a_result_refused_after_planning_writes_nothing(tmp_path):
    """`write_policy`'s `check` sees the planned variant before any file is written: a caller that refuses it (the
    variant's pricing fails) leaves the archive as it was. Fails if the entry is written before the check."""
    _write(tmp_path, "1" * 40)
    seen = []

    def refuse(variant):
        seen.append(variant)
        raise ValueError("the variant does not price")
    with pytest.raises(ValueError, match="does not price"):
        _write(tmp_path, "2" * 40, readout="semiclassical", check=refuse, pp_entry="1" * 40)
    assert seen == [{"boards": ["full"], "primitiveFrom": "1" * 40}]
    assert [p["policy_id"] for p in ap.read_index(tmp_path)["policies"]] == ["1" * 40]
    assert not (tmp_path / ap.DIR / ("2" * 40)).exists()


def test_a_malformed_or_ptp_leaf_axis_is_refused(tmp_path):
    with pytest.raises(ap.ArchiveRefused, match="unknown PhaseProduct leaf"):
        _write(tmp_path, "1" * 40, leaf={"schema": L.SCHEMA, "form": "uniform"})
    with pytest.raises(ap.ArchiveRefused, match="R:leaf-ptp"):
        ap.plan_readout_variant({"policies": []}, digest="d", login="x", head_sha="1" * 40, readout="coherent",
                                board="ptp", mode="PhaseTripleProduct", leaf=FALLBACK)


# ---------------------------------------------------------------- the ranked price and the row

def _block(**over):
    block = {"schema": L.PRICE_SCHEMA, "form": "rotations", "method": "fallback", "rule": "pp-phase-leaf-v1",
             "rankedT": 9.0, "tKind": "expected", "params": {"eps": 1e-9, "epsExact": "1/1000000000"},
             "ledger": {"pool": "1/200", "total": "1/200"}, "qubits": 11}
    return {**block, **over}


def _pp_panel(block):
    return {"rowId": "a" * 40, "board": "pp", "T": 10.0, "qubits": 10, "ladderLabel": "2048:leaf", "fullRun": None,
            "verification": {"stoMirror": None, "forshorPolicy": None}, **({"leaf": block} if block else {})}


def _row(panel):
    return mapping.row_of(panel, origin="submission", name="n_sub1", created_at="x", pull_request_url=None,
                          submission_id="a" * 40, detail="d")


def test_a_pp_leaf_ranks_its_own_t_and_q_and_labels_an_expected_t():
    # Fails if the PhaseProduct row does not rank the leaf, or an expected leaf T is ranked unlabelled.
    from export_v2.pytests.test_design_price_plumbing import SITE_ROW_FIELDS
    row = _row(_pp_panel(_block()))
    assert (row["T"], row["qubits"], row["tKind"]) == (9.0, 11, "expected") and set(row) <= SITE_ROW_FIELDS
    direct = _block(method="direct")
    del direct["qubits"]
    row = _row(_pp_panel(direct))
    assert (row["T"], row["qubits"], row["tKind"]) == (9.0, 10, "expected")
    det = _block(form="cma", tKind="deterministic", params={"maxError": "25e-5", "shapes": [{"n": 8, "W": 31, "G": 3, "rows": 4}]})
    del det["method"]
    row = _row(_pp_panel(det))
    assert "tKind" not in row and row["T"] == 9.0
    plain = _row(_pp_panel(None))
    assert (plain["T"], plain["qubits"]) == (10.0, 10) and "tKind" not in plain


@pytest.mark.parametrize("over", [
    {"tKind": "deterministic"},                     # a fallback leaf is an expectation
    {"T": 9.0}, {"selection": FALLBACK}, {"ruleSha256": "0" * 64},       # keys the contract does not accept
    {"sites": {"step1": 1}},                        # sites are the full board's
    {"rankedT": 0}, {"qubits": 0}, {"form": "uniform"}, {"method": "ross_selinger"},
])
def test_a_pp_leaf_block_outside_the_contract_is_refused(over):
    # Fails if `standalone_price_of` ranks a block the results contract refuses.
    with pytest.raises(ValueError):
        _row(_pp_panel(_block(**over)))


def test_a_pp_panel_never_ranks_a_leaf_beside_the_primitive():
    with pytest.raises(ValueError, match="R:leaf-twice"):
        _row({**_pp_panel(_block()), "primitive": {"rankedT": 1, "rankedTKind": "deterministic", "tDeterministic": 1,
                                                   "qubits": 1}})


def test_a_full_leaf_ranks_first_and_starts_its_q_from_the_price_beside_it():
    # Fails if a full run's leaf is not ranked first, its Q is not the price it starts from when it offers none, or it
    # is admitted beside a full-board primitive.
    block = _block(sites={"step1": {"sites": 1}})
    del block["qubits"]
    full = {"T": 20.0, "qubits": 30, "readout": {"T": 15.0, "qubits": 25}, "leaf": block, "ladderLabel": "2048:leaf"}
    price = mapping.ranked_price_of(full)
    assert (price["T"], price["qubits"]) == (9.0, 25)
    row = _row({"rowId": "a" * 40, "board": "full", "ladderLabel": "x", "fullRun": full,
                "verification": {"stoMirror": None, "forshorPolicy": None}})
    assert row["tKind"] == "expected"
    with pytest.raises(ValueError, match="R:leaf-twice"):
        mapping.ranked_price_of({**full, "primitive": {}})
    with pytest.raises(ValueError, match="sites"):
        mapping.ranked_price_of({**full, "leaf": _block()})
    assert "leaf" in mapping.DESIGN_BLOCKS and not mapping.reference_circuit_priced(full)
