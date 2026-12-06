"""The generated full-qubits module must have been elaborated by real Lean (see test_full_qubits_roots.py).
This file fails until the receipt `receipts/full_qubits_real_lean.json` (a real-Lean run of the module at the verifier's pin) is
committed; any later edit of the template fails it again."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

EVALUATION = Path(__file__).resolve().parents[2]
REPO = EVALUATION.parent
for p in (EVALUATION, REPO):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from tree_route import lean_modules  # noqa: E402


RECEIPT = Path(__file__).resolve().parent / "receipts" / "full_qubits_real_lean.json"


def test_the_generated_full_qubits_module_has_a_real_lean_receipt_for_this_exact_template():
    """A generated module that does not parse cannot go unnoticed: any edit of the template text changes its
    skeleton hash, and this test then fails until a real run is recorded (the module elaborated by `lean` in a built ForShor tree
    at the verifier's pin, exit 0, no error, the three obligations' axioms inside the allowed set). No Lean runs here."""
    assert RECEIPT.is_file(), "no real-Lean receipt: elaborate the module with real Lean at the pin and record the run"
    receipt = json.loads(RECEIPT.read_text(encoding="utf-8"))
    skeleton = hashlib.sha256(lean_modules.full_qubits_source(receipt["extra"], []).encode()).hexdigest()
    assert receipt["schema"] == "forshor.real-lean-receipt/v1" and receipt["module"] == lean_modules.FULL_QUBITS_NAMESPACE
    assert receipt["skeletonSha256"] == skeleton, "the template changed since its real-Lean receipt: run it in real Lean again"
    assert receipt["exitCode"] == 0 and receipt["errors"] == 0 and receipt["roots"] > 0
    from export_v2.readout_overlay import VERIFIER_PIN
    assert receipt["forshorPin"] == VERIFIER_PIN and receipt["lean"] == (REPO / "lean-toolchain").read_text().strip()
    from tree_route import ALLOWED_AXIOMS
    assert set(receipt["axioms"]) == set(lean_modules.FULL_QUBIT_OBLIGATIONS)
    assert all(set(a) <= set(ALLOWED_AXIOMS) for a in receipt["axioms"].values())
    # no functionality lost: the three obligations print the axiom lists they printed before the table (a real earlier record)
    before = json.loads((REPO / "scripts" / "tests" / "large_integer_tree_verification.json").read_text(encoding="utf-8"))["axioms"]
    assert receipt["axioms"] == before, "the axiom lists differ from the ones the earlier text printed"
