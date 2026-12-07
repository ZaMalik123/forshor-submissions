"""Publishing a priced HRS-PP-hybrid with the flag-carry Step 3 (`step3: "flag_carry"`).

One seam check: the flag-carry selection flows unchanged through hybrid publication's publish path -- `request` builds it
with its archive index key, `archive_policy` records it on the comparator axis, `intake_v2.publish_verification`
publishes it -- on the measured and the coherent route. The hybrid's own publication rules are hybrid publication's
(`test_hybrid_publication.py`, whose fixtures and helpers this module reuses) and are not re-run here.

WHAT IS REAL: the compiled flag-carry exports I (measured) and J (coherent), printed by a development build of
ForShor from the Lean sources pinned below, the bindings, the engine and the overlays. STOOD IN FOR: the
STO mirror record and the publisher, exactly as in `test_hybrid_publication.py`. The site's `parsePublishRequest` on
the requests these tests build (run on the results site).
"""
from __future__ import annotations

import gzip
import hashlib
import json

import pytest

import _hybrid_support as S
import test_hybrid_publication as G
from test_hybrid_publication import ctx, publisher  # noqa: F401  (fixtures)
from test_hybrid_step3 import flag_export
from export_v2 import mapping

import archive_policy as ap  # noqa: E402

FLAG = "flag_carry"
FLAG_SOURCES = {"I": ("hybrid_e2e_I_measured_flag_carry", "3a720b636a5d4696012df48db14fbac4060c048517a88d5c30b3e0566b7581b3"),
                "J": ("hybrid_e2e_J_coherent_flag_carry", "cdf58eb5dab92113f2f0131594069c718be7e3674f9452cbbd50e4986de97a6d")}
TWIN = {"I": "B", "J": "A"}


def flag_source(key: str) -> bytes:
    name, sha = FLAG_SOURCES[key]
    text = gzip.decompress((G.DATA / f"{name}.Policy.lean.gz").read_bytes())
    assert hashlib.sha256(text).hexdigest() == sha
    return text


@pytest.fixture(scope="module")
def flag_built(ctx):  # noqa: F811
    return {k: G.hybrid_request(ctx, None, doc=flag_export(k), text=flag_source(k)) for k in ("I", "J")}


# ---------------------------------------------------------------- the archive axis (no engine)

FLAG_SEL = {**G.SEL, "step3": FLAG}


def test_the_archive_records_the_flag_carry_selection(tmp_path):
    # Fails if `_comparator_shape` refuses the flag-carry selection, or `write_policy` drops its `step3` key (the two
    # selections would then be the same archive kind).
    # Each hybrid takes a PhaseProduct-board entry (`phaseProductEntry`).
    G._write(tmp_path, "0" * 40)
    entry, _ = G._write(tmp_path, "1" * 40, readout="semiclassical", comparator=FLAG_SEL, pp_entry="0" * 40)
    assert entry["comparator"] == FLAG_SEL and list(entry["comparator"]) == list(ap.COMPARATOR_SELECTION_KEYS) + ["step3"]
    assert ap.entry_kind(entry)["comparator"] == FLAG_SEL
    G._write(tmp_path / "other", "0" * 40)
    plain, _ = G._write(tmp_path / "other", "2" * 40, readout="semiclassical", comparator=G.SEL, pp_entry="0" * 40)
    assert "step3" not in plain["comparator"]


def test_the_flag_carry_hybrid_of_a_published_hybrid_is_a_full_board_variant_only_in_the_other_readout(tmp_path):
    # Fails if the flag-carry and the borrowed-helper hybrid of one policy are read as the same result kind. The
    # publisher keeps one design per readout on the full board, so the flag-carry hybrid next to a published hybrid of
    # the same readout is refused by the full-board readout rule; in the other readout it is the full-only variant.
    # Both take another participant's PhaseProduct entry (`phaseProductEntry`), so the coherent slot on the full board
    # is not already held by your own plain row.
    G._write(tmp_path, "0" * 40, login="other")
    G._write(tmp_path, "1" * 40, readout="semiclassical", comparator=G.SEL, pp_entry="0" * 40)
    with pytest.raises(ap.DuplicatePolicy, match="full-board readout rule"):
        G._write(tmp_path, "2" * 40, readout="semiclassical", comparator=FLAG_SEL, pp_entry="0" * 40)
    coherent_flag = {**FLAG_SEL, "readout": "coherent"}
    entry, variant = G._write(tmp_path, "2" * 40, readout="coherent", comparator=coherent_flag, pp_entry="0" * 40)
    assert entry["boards"] == ["full"] and variant["boards"] == ["full"] and entry["comparator"]["step3"] == FLAG_SEL["step3"]
    with pytest.raises(ap.DuplicatePolicy):
        G._write(tmp_path, "3" * 40, readout="coherent", comparator=coherent_flag, pp_entry="0" * 40)


@pytest.mark.parametrize("step3", ["borrowed_helper", "flagCarry", None, True])
def test_a_malformed_step3_axis_is_refused(tmp_path, step3):
    # Fails if the archive admits a Step 3 value ForShor does not print (the default prints no key).
    with pytest.raises(ap.ArchiveRefused, match="unknown comparator selection"):
        G._write(tmp_path, "1" * 40, readout="semiclassical", comparator={**G.SEL, "step3": step3})


# ---------------------------------------------------------------- real requests and the publisher (engine)

@pytest.mark.slow
@pytest.mark.parametrize("key, mode, qubits, t_1e2", [("I", "hrs-pp-hybrid-measured", 4811, 3.708453e12),
                                                       ("J", "hrs-pp-hybrid-coherent", 8905, 3.708564e12)])
def test_a_flag_carry_request_prices_full_at_1e2_and_carries_its_key(flag_built, key, mode, qubits, t_1e2):
    # Fails if the flag-carry selection is dropped from the blocks or the archive key, or the request is not the
    # borrowed-helper twin's with the flag-carry price on the full rows (same qubits, -8.11 % T at 1e-2).
    req = flag_built[key]
    full = [p for p in req["priced"] if p["board"] == "full"]
    assert [p["delta"] for p in full] == [mapping.HYBRID_DELTA]
    selection = req["archive"]["comparator"]
    assert sorted(selection) == sorted(G.SELECTION_KEYS + ["step3"]) and selection["step3"] == FLAG
    for p in full:
        h = p["panel"]["fullRun"]["hybrid"]
        assert h["mode"] == mode and h["step3"] == FLAG and h["evidence"]["selection"] == selection
        assert (p["row"]["T"], p["row"]["qubits"]) == (h["T"], h["qubits"]) and h["qubits"] == qubits
        assert next(r for r in h["census"] if r["slot"] == "cmpWide")["perRound"] == 2 and h["ops"]["CNOT"] == 0
    assert full[0]["row"]["T"] == pytest.approx(t_1e2, rel=1e-6)


@pytest.mark.slow
@pytest.mark.parametrize("key", ["I", "J"])
def test_the_flag_carry_moves_the_full_hybrid_rows_only(ctx, built, flag_built, key):  # noqa: F811
    # Fails if the flag-carry declaration changes anything but the full rows' hybrid price and its selection: the pp
    # rows are the twin's, and every full block is the twin's except the census/ops/price fields the flag changes.
    req, (twin, _) = flag_built[key], built[TWIN[key]]
    for a, b in zip(req["priced"], twin["priced"]):
        assert a["board"] == b["board"] and a["delta"] == b["delta"]
        if a["board"] == "pp":
            assert a["row"] == b["row"]
            continue
        ha, hb = a["panel"]["fullRun"]["hybrid"], b["panel"]["fullRun"]["hybrid"]
        assert ha["qubits"] == hb["qubits"] and ha["timeline"] == hb["timeline"] and ha["layout"] == hb["layout"]
        assert ha["T"] < hb["T"]


@pytest.fixture(scope="module")
def built(ctx):  # noqa: F811
    return {key: (G.hybrid_request(ctx, key), None) for key in ("A", "B")}


def flag_receipt(ctx, key):  # noqa: F811
    return G.receipt(ctx, None, doc=flag_export(key), text=flag_source(key))


@pytest.mark.slow
@pytest.mark.parametrize("key", ["I", "J"])
def test_the_publisher_publishes_a_flag_carry_hybrid(ctx, flag_built, publisher, tmp_path, key):  # noqa: F811
    # Fails if `publish_verification` refuses the flag-carry hybrid, or the archive call loses its `step3`.
    out = publisher.publish(flag_receipt(ctx, key), tmp_path)
    assert out["boards"] == ["full", "pp"]
    payload = json.loads(json.dumps(publisher.sent[-1]))
    req = flag_built[key]
    assert payload["priced"] == req["priced"] and payload["archive"]["comparator"] == req["archive"]["comparator"]
    readout = "semiclassical" if key == "I" else "coherent"
    assert publisher.archived[-1] == {"readout": readout, "primitive": None, "design": None,
                                      "comparator": req["archive"]["comparator"]}
    assert publisher.archived[-1]["comparator"]["step3"] == FLAG


@pytest.mark.slow
def test_the_publisher_refuses_a_flag_receipt_bound_as_the_borrowed_helper(ctx, publisher, tmp_path):  # noqa: F811
    # Fails if a receipt whose stored evidence omits the flag-carry selection is published (the evidence is re-derived).
    v = flag_receipt(ctx, "I")
    v["localComparatorQualification"]["evidence"]["selection"].pop("step3")
    with pytest.raises(G.intake_v2.Refused):
        publisher.publish(v, tmp_path)
    assert not publisher.sent and not publisher.archived
