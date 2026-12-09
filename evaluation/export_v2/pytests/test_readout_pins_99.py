"""The fourth recorded readout pair (`export_v2/readout_pins.py`): the pin before the move to the memoized `Tree.reserveNeed` (ForShor PR #95), ForShor 99f671f.

Kept apart from `test_readout_pins.py` because the operational-pin move rewrites every occurrence of the replaced pin in
that file, and this pair IS the replaced pin of the move that recorded it. Fixture: a measured receipt as archived on
`origin/submission-results` (verification.json and Policy.lean, gzip -9n), verified at 99f671f (ruleSha256 bce6ca07):
c1c4539ed217 (a measured receipt under that pair). The rule is tested on the archived evidence object itself: a stored
receipt is admitted unchanged under the recorded pair, a verification made now naming the pair is refused, and evidence the
ledger does not list is refused.

    python -m pytest export_v2/pytests/test_readout_pins_3e.py -q     (from evaluation/)
"""
import copy
import gzip
import hashlib
import json
from pathlib import Path
import sys

import pytest

EVAL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(EVAL))
from export_v2 import readout_pins  # noqa: E402

DATA = Path(__file__).parent / "data"
NINETY = ("99f671f8f1d08b25c78e2b51b736c3524e3f9998", "bce6ca07cc9388898f047ec62a42df3ab3abcb5862a74548274a97908d119994")
HEAD12 = "c1c4539ed217"


@pytest.fixture(scope="module")
def archived():
    v = json.loads(gzip.decompress((DATA / f"archived_measured_{HEAD12}.verification.json.gz").read_bytes()))
    lean = gzip.decompress((DATA / f"archived_measured_{HEAD12}.Policy.lean.gz").read_bytes())
    assert hashlib.sha256(lean).hexdigest() == v["leanSha256"]
    return v


def derived_at_current_pin(evidence):
    """What re-deriving the same compiled document and source at the current pin gives: the stored evidence with the pair moved."""
    cur = readout_pins.current_pair()
    return {**evidence, "verifierPin": cur[0], "ruleSha256": cur[1]}


def test_the_99f671f_pair_is_recorded_and_is_not_the_current_pair():
    # Fails if the pair is dropped from the ledger, or is still the operational pin after the move.
    assert NINETY in readout_pins.RECORDED_READOUT_PAIRS
    assert readout_pins.current_pair() != NINETY


def test_an_archived_99f671f_receipt_names_the_recorded_pair_and_is_in_the_ledger(archived):
    # Fails if a receipt archived under the 99f671f pair is missing from the ledger.
    evidence = archived["localReadoutQualification"]["evidence"]
    assert readout_pins.pair_of(evidence) == NINETY and readout_pins.is_recorded(evidence)
    assert readout_pins.evidence_sha256(evidence) in readout_pins.RECORDED_READOUT_EVIDENCE


def test_stored_99f671f_evidence_is_admitted_unchanged_and_refused_for_a_new_verification(archived):
    # Fails if the publisher refuses stored 99f671f evidence, rewrites its pair, or lets a verification made now name it.
    evidence = archived["localReadoutQualification"]["evidence"]
    derived = derived_at_current_pin(evidence)
    assert readout_pins.admit(evidence, derived, stored_evidence=True) == evidence
    with pytest.raises(ValueError) as caught:
        readout_pins.admit(evidence, derived, stored_evidence=False)
    assert str(caught.value) == readout_pins.RECORDED_ONLY


def test_99f671f_evidence_binding_another_source_or_missing_from_the_ledger_is_refused(archived, monkeypatch):
    # Fails if the ledger admits an object it does not list, or condition 4 is dropped for this pair.
    evidence = archived["localReadoutQualification"]["evidence"]
    derived = derived_at_current_pin(evidence)
    unlisted = copy.deepcopy(evidence)
    unlisted["sourceSha256"] = "0" * 64
    with pytest.raises(ValueError) as caught:
        readout_pins.admit(unlisted, derived, stored_evidence=True)
    assert str(caught.value) == readout_pins.RECORDED_ONLY
    monkeypatch.setattr(readout_pins, "RECORDED_READOUT_EVIDENCE",
                        readout_pins.RECORDED_READOUT_EVIDENCE | {readout_pins.evidence_sha256(unlisted)})
    with pytest.raises(ValueError) as caught:
        readout_pins.admit(unlisted, derived, stored_evidence=True)
    assert str(caught.value) == readout_pins.NOT_BOUND
