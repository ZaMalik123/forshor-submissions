"""ApproxQFT's `classic` cut on the HRS-PP-hybrid, written directly as a cut or declared through the approximate-QFT driver.

`HybridCut.classic m` is a cut Lean accepts in the `t1`, `t2` and `t5` slots of `submittedHybridApproxCT`, and the cut the
driver's `classic m` role folds into on the hybrid (`aqft_overlay.fold_into_hybrid`). Written either way, the same cuts
pass the source gate, bind to the same hybrid selection and are priced to the same hybrid block and rows; a driver role
and a direct cut on the same slot are still refused (`R:aqft-stacked`).

WHAT IS REAL: the recorded driver export `data/aqft_F_hybrid_classic` (driver `{ work := .classic 60, dataCarry :=
.classic 60 }` beside the measured hybrid) and the Lean source ForShor compiled for it, the source gate, the intake's
verification route, the publisher, the engine and the overlays. ADDED: the direct form's document, which is the driver
export folded (`fold_into_hybrid`) without the driver's key -- the hybrid block ForShor prints depends on the cuts only, and
it already restates them (`hybrid.approx_ct`) -- and its source, the driver's declaration replaced by the cuts it folds
into. STOOD IN FOR: ForShor's build, the STO mirror and the publisher, as in `test_hybrid_publication`.
"""
from __future__ import annotations

import copy
import gzip
import json
import sys
from pathlib import Path

import pytest

import test_hybrid_publication as H
from test_hybrid_publication import ctx, publisher  # noqa: F401  (fixtures)

import intake_v2
from export_v2 import aqft_overlay as ao

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from scripts.ci import policy_source  # noqa: E402

NAME = "aqft_F_hybrid_classic"
DRIVER_IMPORT = "import ForShor.ShorVerification.Framework.AqftDriver\n"
DRIVER_DECL = "def submittedAqftDriver : Shor.AqftDriver := { work := .classic 60, dataCarry := .classic 60 }\n"
DIRECT_DECL = ("def submittedHybridApproxCT : Shor.HybridApproxCT := "
               "{ t1 := some (.classic 60), t2 := some (.classic 60), t5 := some (.classic 60) }\n")
CUT = {"cut": "classic", "t": 60}


def driver_form():
    doc = json.loads(gzip.decompress((H.DATA / f"{NAME}.json.gz").read_bytes()))
    return doc, (H.DATA / f"{NAME}.Policy.lean").read_text()


def direct_form():
    doc, text = driver_form()
    assert text.count(DRIVER_IMPORT) == 1 and text.count(DRIVER_DECL) == 1
    return (intake_v2.without_aqft(ao.fold_into_hybrid(doc)),
            text.replace(DRIVER_IMPORT, "").replace(DRIVER_DECL, DIRECT_DECL))


def test_the_direct_form_passes_the_source_gate_as_the_driver_form_does():
    """Fails if the source gate refuses the classic cut written directly (before: `submittedComparator is not accepted
    as written: ... submittedHybridApproxCT is accepted only ...`)."""
    for _, text in (driver_form(), direct_form()):
        policy_source.validate(text)
        assert policy_source.declared_comparator(text) is True
    assert policy_source.declared_aqft(driver_form()[1]) is True and policy_source.declared_aqft(direct_form()[1]) is False


def test_the_direct_document_is_the_driver_document_folded():
    driver, _ = driver_form()
    direct, _ = direct_form()
    assert direct["submitted_hybrid_approx_ct"] == driver["hybrid"]["approx_ct"] == {
        "schema": intake_v2.APPROX_CT_SCHEMA, "t1": CUT, "t2": CUT, "t5": CUT}
    assert {k: v for k, v in direct.items() if k != "submitted_hybrid_approx_ct"} == intake_v2.without_aqft(driver)
    assert intake_v2.compiled_comparator(direct) == intake_v2.compiled_comparator(intake_v2.aqft_folded(driver))


def verified(monkeypatch, tmp_path, doc, text):
    """The verifier route's receipt (`verify_submission` on the readout route), ForShor's build answering `doc`."""
    monkeypatch.setattr(intake_v2, "forshor_build", lambda *a, **kw: copy.deepcopy(doc))
    v = intake_v2.verify_submission(None, lean_policy=text, login=H.LOGIN, tree=tmp_path, workdir=tmp_path / "verify",
                                    forshor_tree=tmp_path, qualify_readout=True,
                                    run_mirror_fn=lambda *a, **kw: {"record": {}}, log=lambda s: None)
    return json.loads(json.dumps(v))


@pytest.mark.slow
def test_the_direct_cut_publishes_the_driver_forms_hybrid_block_and_rows(ctx, publisher, monkeypatch, tmp_path):  # noqa: F811
    """Through `verify_submission` and `publish_verification`, both forms: the same hybrid selection in the archive, the
    same hybrid block (its price: census, rows, budget, T, Q) and the same row on every board and delta. Only the
    driver form carries `archive.aqft`, the declaration it was written with."""
    sent = {}
    for form, (doc, text) in (("driver", driver_form()), ("direct", direct_form())):
        v = verified(monkeypatch, tmp_path / form, doc, text)
        assert v["localComparatorQualification"]["evidence"]["selection"]["approx_ct"] == {"t1": CUT, "t2": CUT, "t5": CUT}
        assert ("localAqftQualification" in v) == (form == "driver")
        publisher.publish(v, tmp_path / form)
        sent[form] = json.loads(json.dumps(publisher.sent[-1]))
    driver, direct = sent["driver"], sent["direct"]
    assert driver["archive"]["comparator"] == direct["archive"]["comparator"]
    assert "aqft" in driver["archive"] and "aqft" not in direct["archive"]

    def priced(request):
        out = {}
        for p in request["priced"]:
            full = p["panel"].get("fullRun") or {}
            out[(p["board"], p["delta"])] = (p["row"]["T"], p["row"]["qubits"],
                                             H.price_of(full["hybrid"]) if "hybrid" in full else None)
        return out

    assert priced(direct) == priced(driver)
    assert [d for (b, d), (_, _, h) in priced(direct).items() if b == "full" and h is not None] == ["1e-2"]


def test_a_driver_role_and_a_direct_cut_on_the_same_slot_are_refused_as_stacked():
    """Fails if the classic cut written directly beside the driver role that builds the same transform is admitted."""
    doc, _ = driver_form()
    for slot in ("t1", "t2", "t5"):
        stacked = {**doc, "submitted_hybrid_approx_ct": {"schema": intake_v2.APPROX_CT_SCHEMA, slot: CUT}}
        with pytest.raises(intake_v2.Refused, match="R:aqft-stacked"):
            intake_v2.compiled_aqft(stacked)
    only_work = {**doc, "submitted_aqft_driver": {"schema": ao.SCHEMA, "work": {"choice": "classic", "m": 60}},
                 "submitted_hybrid_approx_ct": {"schema": intake_v2.APPROX_CT_SCHEMA, "t2": CUT}}
    assert intake_v2.compiled_aqft(only_work) == only_work["submitted_aqft_driver"]
