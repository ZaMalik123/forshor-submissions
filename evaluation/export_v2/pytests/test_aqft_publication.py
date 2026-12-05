"""The approximate-QFT driver published -- `mapping` ranks `fullRun.aqft`, `request` builds it with its archive index
key `archive.aqft`, `archive_policy` records the `aqft` axis, `intake_v2.publish_verification` publishes it.

WHAT IS REAL: the two compiled exports a development build of ForShor printed for a driver
(`data/aqft_reference_driver_A2.json.gz`, the reference multiplication; `data/aqft_hybrid_driver_B.json.gz`, the hybrid)
and the Lean sources it compiled, the readout, comparator and driver bindings, the engine and the overlays.
STOOD IN FOR: the STO mirror record and the publisher, as in `test_hybrid_publication.py`.
Each test names the production change that fails it.
"""
from __future__ import annotations

import copy
import gzip
import hashlib
import json
from pathlib import Path
import sys

import pytest

EVAL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(EVAL))
import archive_policy as ap  # noqa: E402
import intake_v2  # noqa: E402
from export_v2 import aqft_overlay as ao, canon, comparator_overlay, engine, epoch, evidence, mapping, readout_overlay, request  # noqa: E402

DATA = Path(__file__).parent / "data"
HEAD = "a" * 40
LOGIN = "aqftfixture"
AT = "2026-12-01T12:00:00Z"
REF, HYB = "aqft_reference_driver_A2", "aqft_hybrid_driver_B"
REF_COH, HYB_COH = "aqft_C_reference_coherent", "aqft_D_hybrid_coherent"
REF_SCR = "aqft_E_reference_scratch"
HYB_CLS = "aqft_F_hybrid_classic"
REF_DES = "aqft_G_reference_design"
REF_ARI = "aqft_H_reference_arith"
REF_ARS = "aqft_I_reference_arith_scratch"
DRIVER_A = {"schema": ao.SCHEMA, "work": {"choice": "directCT", "t": 85}, "dataCarry": {"choice": "classic", "m": 60}}
DRIVER_B = {"schema": ao.SCHEMA, "work": {"choice": "directCT", "t": 85}, "dataCarry": {"choice": "arithmeticCT", "t": 85}}


def doc(name):
    return json.loads(gzip.decompress((DATA / f"{name}.json.gz").read_bytes()))


def source(name) -> bytes:
    return (DATA / f"{name}.Policy.lean").read_bytes()


@pytest.fixture(scope="module")
def ctx():
    model = epoch.model_of()
    mirror = {"harness": "check_banded_policy", "widths": "exact", "verdict": "accepted", "recordSha256": "b" * 64,
              "claim": "policy-algebra-and-exact-widths",
              "ran": {"lean": model["lean"], "stoCommit": model["sto"]["commit"], "forshorPin": model["forshor"]["pin"]}}

    class Store:
        def stomirror(self, *a):
            return mirror, None

    common = dict(model=model, store=Store(), head_sha=HEAD, pull_number=44, github_login=LOGIN, run_id="7",
                  submitted_at=AT, evaluated_at=AT, archive_commit="e" * 40, accepted_ids=[HEAD], number=1,
                  evaluation_key="d" * 64, base_generation="1")
    return {"model": model, "mirror": mirror, "common": common, "eng": engine.load()}


def policy_json_of(ctx, d):
    return intake_v2.normalise(intake_v2.policy_from_document(ctx["eng"], d).to_json())


def reference_request(ctx, d=None, **changes):
    d = d or doc(REF)
    return json.loads(json.dumps(request.build_measured_request(
        policy_json_of(ctx, d), compiled=d, verifier_pin=readout_overlay.VERIFIER_PIN, lean_source=source(REF),
        **{**ctx["common"], **changes})))


def forshor_of(ctx, d):
    P = ctx["eng"].tables.Policy.from_json(policy_json_of(ctx, d))
    return intake_v2.forshor_record(ctx["eng"], P, intake_v2.without_aqft(intake_v2.without_comparator(d)),
                                    ctx["model"]["forshor"]["pin"])


def hybrid_request(ctx, d=None, name=HYB):
    d = d or doc(name)
    coherent = d["submitted_readout"] == "coherent"
    return json.loads(json.dumps(request.build_hybrid_request(
        policy_json_of(ctx, d), compiled=d, verifier_pin=comparator_overlay.VERIFIER_PIN, lean_source=source(name),
        **{**ctx["common"], **({"forshor": forshor_of(ctx, d)} if coherent else {})})))


def reference_request_of(ctx, name):
    d = doc(name)
    return json.loads(json.dumps(request.build_measured_request(
        policy_json_of(ctx, d), compiled=d, verifier_pin=readout_overlay.VERIFIER_PIN, lean_source=source(name),
        **ctx["common"])))


def coherent_request(ctx):
    d = doc(REF_COH)
    return json.loads(json.dumps(request.build_request(policy_json_of(ctx, d), forshor=forshor_of(ctx, d), compiled=d,
                                                       **ctx["common"])))


@pytest.fixture(scope="module")
def built(ctx):
    plain = intake_v2.without_aqft(doc(REF))
    return {"ref": reference_request(ctx), "plain": reference_request(ctx, plain), "hyb": hybrid_request(ctx),
            "ref_coh": coherent_request(ctx), "hyb_coh": hybrid_request(ctx, name=HYB_COH),
            "ref_scr": reference_request_of(ctx, REF_SCR), "hyb_cls": hybrid_request(ctx, name=HYB_CLS),
            "ref_des": reference_request_of(ctx, REF_DES), "ref_ari": reference_request_of(ctx, REF_ARI),
            "ref_ars": reference_request_of(ctx, REF_ARS)}


# ---------------------------------------------------------------- mapping (no engine)

def test_aqft_is_ranked_beside_its_readout_only():
    full = {"T": 1.0, "qubits": 10, "readout": {"T": 0.9, "qubits": 9},
            "aqft": {"T": 0.8, "qubits": 9, "mode": ao.MODE}}
    assert mapping.ranked_price_of(full) is full["aqft"]
    for extra in ({"qft": {}}, {"readoutQft": {}}, {"hybrid": {}}):
        with pytest.raises(ValueError, match="aqft driver price"):
            mapping.ranked_price_of({**full, **extra})
    with pytest.raises(ValueError, match="aqft driver price"):
        mapping.ranked_price_of({k: v for k, v in full.items() if k != "readout"})
    coherent = {"T": 1.0, "qubits": 10, "aqft": {"T": 0.8, "qubits": 10, "mode": ao.COHERENT_MODE}}
    assert mapping.ranked_price_of(coherent) is coherent["aqft"]
    with pytest.raises(ValueError, match="aqft driver price"):
        mapping.ranked_price_of({**coherent, "readout": {"T": 0.9, "qubits": 9}})


@pytest.mark.parametrize("design", [{"catalyst": {"phaseSteps": ["step2"]}}, {"budget": {"phaseAllowances": "1/100000"}},
                                    {"phaseSteps": {"steps": {}}}])
def test_a_driver_price_carrying_catalytic_steps_is_refused_by_name(design):
    """The guard reads the driver route's own block (`fullRun.aqft.design`), where a step priced with the driver would
    sit; a driver's design never yields `readoutQft`, so a guard on that block alone never fires on this route."""
    full = {"T": 1.0, "qubits": 10, "readout": {"T": 0.9, "qubits": 9},
            "aqft": {"T": 0.8, "qubits": 9, "mode": ao.MODE, "design": {"families": {}, **design}}}
    with pytest.raises(ValueError, match="R:aqft-catalytic-step"):
        mapping.ranked_price_of(full)
    ok = {**full, "aqft": {**full["aqft"], "design": {"families": {}, "catalyst": {"phaseSteps": None}}}}
    assert mapping.ranked_price_of(ok) is ok["aqft"]


def test_the_archive_axis(tmp_path):
    assert ap.KIND_DEFAULT["aqft"] is None and ap.AXIS_BOARD["aqft"] == "full"
    assert ap._aqft_shape(None) and ap._aqft_shape(DRIVER_A) and ap._aqft_shape(DRIVER_B)
    for bad in ({"schema": ao.SCHEMA}, {**DRIVER_A, "exponent": {"choice": "classic", "m": 3}},
                {"schema": ao.SCHEMA, "work": {"choice": "classic", "t": 3}},
                {"schema": ao.SCHEMA, "work": {"choice": "classic", "m": 0}}, {"work": {"choice": "classic", "m": 3}}):
        assert not ap._aqft_shape(bad)
        with pytest.raises(ap.ArchiveRefused, match="unknown aqft driver"):
            ap.plan_readout_variant({"policies": []}, digest="0" * 64, login="x", head_sha="1" * 40,
                                    readout="semiclassical", aqft=bad)


# ---------------------------------------------------------------- real requests (engine)

@pytest.mark.slow
def test_a_reference_driver_request_prices_every_full_panel_and_carries_its_key(built):
    """Fails if `_build_request` does not price `aqft=` at all four deltas, `mapping` does not rank it, or the request
    does not carry `archive.aqft` equal to the blocks' driver."""
    req = built["ref"]
    assert req["archive"]["aqft"] == DRIVER_A and "comparator" not in req["archive"]
    full = [p for p in req["priced"] if p["board"] == "full"]
    assert [p["delta"] for p in full] == list(mapping.DELTA_KEYS)
    for p in full:
        f = p["panel"]["fullRun"]
        a = f["aqft"]
        assert a["budget"]["delta"] == p["delta"] and ao.driver_of_block(a) == DRIVER_A
        assert (p["row"]["T"], p["row"]["qubits"]) == (a["T"], a["qubits"])
        assert a["T"] < f["readout"]["T"] and a["qubits"] == f["readout"]["qubits"]
        assert [r["role"] for r in a["roles"]] == ["work", "dataCarry"]
    request.check_archive_aqft(req)


@pytest.mark.slow
def test_the_driver_moves_the_full_rows_only(built):
    """Fails if the driver changes anything but `fullRun.aqft`, the full rows' T/qubits and the archive key."""
    req, plain = built["ref"], built["plain"]
    assert {k: v for k, v in req["archive"].items() if k != "aqft"} == plain["archive"]
    a_sub, b_sub = copy.deepcopy(req["submission"]), copy.deepcopy(plain["submission"])
    for s in (a_sub, b_sub):      # the readout evidence hashes the document it was bound from (with / without the key)
        s["verification"]["readout"] = None
    assert a_sub == b_sub
    for a, b in zip(req["priced"], plain["priced"]):
        a, b = copy.deepcopy(a), copy.deepcopy(b)
        for p in (a, b):
            p["panel"]["verification"] = None
        if a["board"] == "full":
            del a["panel"]["fullRun"]["aqft"]
            a["row"]["T"], a["row"]["qubits"] = b["row"]["T"], b["row"]["qubits"]
        assert a == b


@pytest.mark.slow
def test_a_hybrid_driver_is_published_as_the_hybrids_cuts(built):
    """On the hybrid the driver is its cuts: the hybrid block's selection carries them, the panel carries no `aqft` block,
    and `archive.aqft` is the declared driver beside `archive.comparator`."""
    req = built["hyb"]
    assert req["archive"]["aqft"] == DRIVER_B
    cuts = req["archive"]["comparator"]["approx_ct"]
    assert cuts == {"t1": {"cut": "leading_bit", "t": 85}, "t5": {"cut": "leading_bit", "t": 85},
                    "t2": {"cut": "truncated", "t": 85}}
    full = [p for p in req["priced"] if p["board"] == "full"]
    assert [p["delta"] for p in full] == ["1e-2"]       # a hybrid's full row is priced at 1e-2 only
    assert all("aqft" not in p["panel"]["fullRun"] and "hybrid" in p["panel"]["fullRun"] for p in full)
    request.check_archive_aqft(req)


@pytest.mark.slow
def test_a_driver_beside_a_design_is_published_with_one_division(built):
    """Item 6: the real export G (driver work directCT 85, dataCarry classic 60; design scratch catalytic/exact). At 1e-2
    the driver's block carries the design half (`qft_overlay.price_design`'s families from the driver's census, one
    division of the pool with both ledgers carved); the other three deltas are the driver alone, as a design's other
    panels are design-free. No `readoutQft` block is priced beside it. Changes that fail it: pricing the design in a
    second block (two divisions), or at every delta."""
    from fractions import Fraction
    req = built["ref_des"]
    assert req["archive"]["aqft"] == DRIVER_A
    for p in (q for q in req["priced"] if q["board"] == "full"):
        f = p["panel"]["fullRun"]
        assert "readoutQft" not in f and "qft" not in f
        a = f["aqft"]
        if p["delta"] == mapping.DESIGN_DELTA:
            d = a["design"]
            assert d["substituted"] == ["scratch"] and d["catalysed"] == ["scratch"] and d["catalyst"]["b"] >= 4
            b = d["budget"]
            pool = Fraction(b["pool"])
            assert Fraction(b["driverAllowance"]) == Fraction(a["budget"]["allowance"])
            assert pool - Fraction(b["driverAllowance"]) - Fraction(b["allowances"]) - Fraction(b["prepBudget"]) == \
                Fraction(b["synthesisBudget"]) == Fraction(a["budget"]["synthesisBudget"])
            assert a["T"] == d["T"] and a["eps"] == d["eps"]
            assert a["qubits"] == a["readoutQubits"] + d["catalystQubits"] + a["workspaceQubits"]
            assert p["row"]["T"] == a["T"] if "T" in p["row"] else True
        else:
            assert "design" not in a
    request.check_archive_aqft(req)


@pytest.mark.slow
def test_arithmetic_ct_is_published_on_the_reference_work_and_data(built):
    """Item 5: `arithmeticCT 85` on work and dataCarry (Lean `aqftCore_factA`, `tableCT_reserve_fact`): each role priced as
    the hybrid's `approx_qft(w, 85)` (the engine's own products), bounded by ctBound at every call, at every delta; the
    table sites' peak (`approxQftPeak`) stays under the measured run's, so the qubits do not move."""
    from fractions import Fraction
    req = built["ref_ari"]
    assert req["archive"]["aqft"] == {"schema": ao.SCHEMA, "work": {"choice": "arithmeticCT", "t": 85},
                                      "dataCarry": {"choice": "arithmeticCT", "t": 85}}
    for p in (q for q in req["priced"] if q["board"] == "full"):
        a, f = p["panel"]["fullRun"]["aqft"], p["panel"]["fullRun"]
        assert {r["role"]: r["choice"] for r in a["roles"]} == {"work": "arithmeticCT", "dataCarry": "arithmeticCT"}
        want = sum(r["calls"] * comparator_overlay.ct_bound(r["width"], r["parameter"]) for r in a["roles"])
        assert Fraction(a["budget"]["allowance"]) == want
        assert a["qubits"] == f["readout"]["qubits"] and a["T"] < f["readout"]["T"]
    request.check_archive_aqft(req)


@pytest.mark.slow
def test_arithmetic_ct_is_published_on_the_reference_scratch_role(built):
    """`arithmeticCT 85` on scratch (Lean `aqftCore_factAll`: the table started on the pool qubit Step 3 leaves live),
    4 calls per round, priced as the hybrid's `approx_qft`, ctBound at every call. ReserveFits is an unchecked premise."""
    from fractions import Fraction
    req = built["ref_ars"]
    assert req["archive"]["aqft"]["scratch"] == {"choice": "arithmeticCT", "t": 85}
    for p in (q for q in req["priced"] if q["board"] == "full"):
        a, f = p["panel"]["fullRun"]["aqft"], p["panel"]["fullRun"]
        s = next(r for r in a["roles"] if r["role"] == "scratch")
        assert s["width"] == f["widths"]["scratchW"] and s["calls"] == 4 * a["rounds"]
        want = sum(r["calls"] * (ao.trunc_bound(r["width"], r["parameter"]) if r["choice"] == "classic"
                                 else comparator_overlay.ct_bound(r["width"], r["parameter"])) for r in a["roles"])
        assert Fraction(a["budget"]["allowance"]) == want
        assert a["qubits"] == f["readout"]["qubits"]
    request.check_archive_aqft(req)


@pytest.mark.slow
def test_classic_on_the_hybrid_is_published_as_its_classic_cuts(built):
    """Item 2: `classic 60` in the hybrid's work and data slots is the `classic` cut (template `classic_qft`,
    Lean `Hybrid.Template.classicQft`, census `classicCensus_2347`): priced per row by `aqft_overlay.classic_cost`, bounded
    by `trunc_bound` in the hybrid's CT ledger, at every delta. Changes that fail it: pricing a classic row as the exact
    QFT, or bounding it by ctBound."""
    req = built["hyb_cls"]
    assert req["archive"]["aqft"] == {"schema": ao.SCHEMA, "work": {"choice": "classic", "m": 60},
                                      "dataCarry": {"choice": "classic", "m": 60}}
    cut = {"cut": "classic", "t": 60}
    assert req["archive"]["comparator"]["approx_ct"] == {"t1": cut, "t5": cut, "t2": cut}
    full = [p for p in req["priced"] if p["board"] == "full"]
    assert [p["delta"] for p in full] == ["1e-2"]       # a hybrid's full row is priced at 1e-2 only
    for p in full:
        h = p["panel"]["fullRun"]["hybrid"]
        rows = [r for r in h["census"] if r["slot"] in ("qft1", "qft2", "qft5")]
        assert [r["template"] for r in rows] == ["classic_qft"] * 3 and all(r["t"] == 60 for r in rows)
        for r in rows:
            assert (r["TBase"], r["rotations"]) == ao.classic_cost(r["xw"], 60)
        R = h["rounds"]
        want = R * sum(r["perRound"] * ao.trunc_bound(r["xw"], 60) for r in rows)
        from fractions import Fraction
        assert Fraction(h["budget"]["ledger"]["hybridCT"]) == want
        assert h["T"] == h["TBase"] + h["rotations"] * h["tPerRotation"]
    request.check_archive_aqft(req)


@pytest.mark.slow
@pytest.mark.parametrize("which, change, message", [
    ("ref", lambda r: r["archive"].__setitem__("aqft", DRIVER_B), "not the driver the panels were priced with"),
    ("ref", lambda r: r["archive"].pop("aqft"), "not the driver the panels were priced with"),
    ("ref", lambda r: r["priced"][1]["panel"]["fullRun"].pop("aqft"), "every full-run panel or on none"),
    ("hyb", lambda r: r["archive"]["comparator"]["approx_ct"].pop("t5"), "does not carry the driver's cuts"),
])
def test_the_archive_key_rule_refuses(built, which, change, message):
    req = copy.deepcopy(built[which])
    change(req)
    with pytest.raises(ValueError, match=message):
        request.check_archive_aqft(req)


@pytest.mark.slow
def test_the_coherent_readout_is_published_on_both_multiplications(built):
    """The coherent seams (Lean `aqftCoherent_dist`, `aqftHybridCoherent_dist`): the reference coherent run carries
    `fullRun.aqft` in its coherent mode (no readout block) at every delta; the coherent hybrid carries the cuts."""
    req = built["ref_coh"]
    assert req["archive"]["aqft"] == DRIVER_A
    for p in (q for q in req["priced"] if q["board"] == "full"):
        f = p["panel"]["fullRun"]
        assert f["aqft"]["mode"] == ao.COHERENT_MODE and "readout" not in f
        assert (p["row"]["T"], p["row"]["qubits"]) == (f["aqft"]["T"], f["aqft"]["qubits"]) and f["aqft"]["T"] < f["T"]
    request.check_archive_aqft(req)
    hyb = built["hyb_coh"]
    assert hyb["archive"]["aqft"] == DRIVER_B and hyb["archive"]["comparator"]["readout"] == "coherent"
    request.check_archive_aqft(hyb)


@pytest.mark.slow
def test_a_scratch_role_is_published_on_the_reference_multiplication(built):
    """The scratch role (Lean `aqftCore_factS`): its 4 calls per round replaced at every delta, the qubits unchanged."""
    req = built["ref_scr"]
    assert req["archive"]["aqft"]["scratch"] == {"choice": "classic", "m": 60}
    for p in (q for q in req["priced"] if q["board"] == "full"):
        a, f = p["panel"]["fullRun"]["aqft"], p["panel"]["fullRun"]
        scr = next(r for r in a["roles"] if r["role"] == "scratch")
        assert scr["width"] == f["widths"]["scratchW"] and scr["calls"] == 4 * a["rounds"]
        assert a["qubits"] == f["readout"]["qubits"] and a["T"] < full_of(built["ref"], p["delta"])["T"]
    request.check_archive_aqft(req)


def full_of(req, delta):
    return next(p for p in req["priced"] if p["board"] == "full" and p["delta"] == delta)["panel"]["fullRun"]["aqft"]


# ---------------------------------------------------------------- the publisher, end to end (engine)

@pytest.fixture
def publisher(ctx, monkeypatch):
    sent, archived = [], []

    def request_json(url, token, payload=None):
        if url.endswith("/v2/state"):
            return {"epoch": canon.epoch_of(ctx["model"]), "model": ctx["model"], "baseGeneration": "1",
                    "nextNumbers": {LOGIN: 1}, "completedEvaluations": {}, "submissionIds": [],
                    "publication": {"updatedAt": AT, "snapshotId": "s" * 64}}
        sent.append(payload)
        return {"snapshotId": "n" * 64, "published": True}

    monkeypatch.setattr(intake_v2, "request_json", request_json)
    monkeypatch.setattr(intake_v2, "_now", lambda: AT)
    monkeypatch.setattr(evidence, "stomirror_from_envelope", lambda *a: (ctx["mirror"], None))
    monkeypatch.setattr(evidence.EvidenceStore, "stomirror", lambda self, *a: (ctx["mirror"], None))

    def write(v, check=None, **kind):
        archived.append(kind)
        return {"path": "p", "commit": "e" * 40, "added": True, "duplicates": [], "primitiveFrom": None, "boards": ["full", "pp"]}

    def publish(v, tmp_path):
        return intake_v2.publish_verification(v, login=LOGIN, pull=44, url="http://publisher", token="t", workdir=tmp_path,
                                              head_sha=HEAD, run_id="7", archive_commit="e" * 40, archive_write=write,
                                              qualified_in_run=True, log=lambda s: None)
    return type("Publisher", (), {"sent": sent, "archived": archived, "publish": staticmethod(publish)})


def receipt(ctx, name):
    """The receipt the verifier route writes for this export (`_verify_submission`), as JSON."""
    d, text = doc(name), source(name)
    pj = policy_json_of(ctx, d)
    P = ctx["eng"].tables.Policy.from_json(pj)
    measured = d["submitted_readout"] == "semiclassical"
    readout = (readout_overlay.bind_compiled_readout(P, d, verifier_pin=readout_overlay.VERIFIER_PIN, lean_source=text)
               if measured else None)
    hybrid = d.get("submitted_comparator") == "HRS-PP-hybrid"
    v = {"schema": intake_v2.VERIFICATION_SCHEMA, "digest": canon.policy_digest(pj), "mode": pj["mode"], "board": "pp",
         "policy": pj, "printed": d, "envelope": {"record": {}}, "model": ctx["model"], "login": LOGIN, "createdAt": AT,
         "forshor": None if measured else forshor_of(ctx, d), "leanSource": text.decode(),
         "leanSha256": hashlib.sha256(text).hexdigest(),
         "localReadoutQualification": {"mode": d["submitted_readout"], "evidence": readout},
         "localAqftQualification": {"driver": d[ao.KEY], "multiplication": "hybrid" if hybrid else "reference"}}
    if hybrid:
        v["localComparatorQualification"] = {"comparator": "HRS-PP-hybrid",
                                             "evidence": intake_v2.bind_comparator(P, d, text.decode()).evidence}
    return json.loads(json.dumps(v))


@pytest.mark.slow
@pytest.mark.parametrize("name, which", [(REF, "ref"), (HYB, "hyb"), (REF_COH, "ref_coh"), (HYB_COH, "hyb_coh"),
                                         (REF_SCR, "ref_scr"), (HYB_CLS, "hyb_cls"), (REF_DES, "ref_des"),
                                         (REF_ARI, "ref_ari")])
def test_the_publisher_publishes_a_qualified_driver(ctx, built, publisher, tmp_path, name, which):
    """Fails if `publish_verification` refuses the contract-backed driver, prices it on another route, or does not hand
    the archive its `aqft` axis."""
    out = publisher.publish(receipt(ctx, name), tmp_path)
    assert out["boards"] == ["full", "pp"]
    payload = json.loads(json.dumps(publisher.sent[-1]))
    req = built[which]
    assert payload["priced"] == req["priced"] and payload["archive"] == req["archive"]
    kind = publisher.archived[-1]
    assert kind["aqft"] == req["archive"]["aqft"]
    assert kind["readout"] == ("coherent" if which.endswith("coh") else "semiclassical")
    assert kind.get("comparator") == req["archive"].get("comparator")


@pytest.mark.slow
def test_the_publisher_refuses_a_receipt_whose_driver_is_not_rederived(ctx, publisher, tmp_path):
    v = receipt(ctx, REF)
    v["localAqftQualification"]["driver"] = DRIVER_B
    with pytest.raises(intake_v2.Refused, match=intake_v2.AQFT_RECEIPT_MISMATCH):
        publisher.publish(v, tmp_path)
    v = receipt(ctx, REF)
    del v["localAqftQualification"]
    with pytest.raises(intake_v2.Refused, match="no localAqftQualification"):
        publisher.publish(v, tmp_path)
    assert not publisher.sent
