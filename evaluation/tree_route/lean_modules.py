"""The printed document of a tree submission, and the two modules a check generates for it.

`TreePolicyMain.lean` prints the document with the interpreter, which proves nothing. This module
validates its shape and writes `TreePolicyAudit.lean`: the printed `raw` restated as a Lean
literal by an independent serializer, and one theorem the kernel must prove, that this literal
equals `Shor.TreeDoc.raw` of the submitted object. `Raw` has decidable equality over numbers,
booleans and lists, so the proof is `decide +kernel` and compares values, not spellings.

`TreePolicyQubits.lean` (`qubits_source`) proves the ranked qubit count at the board width: for the claimed
count `Q = 2n + e`,

    peakAt : forceTables (litsOfF P) (fun L => peakNeedF P L t n n) = e   -- by decide +kernel
    qubits : for every angle and operand pair of width n with the reserve the tree needs, the
             lowered phase product started with its operands live peaks at Q qubits.

Projections are written explicitly (`ShorTreeSubmission.tree TreePolicySubmission.policy`), so that no
declaration of the submission can stand in for a field. `qubits` follows from the generic
`Tree.signedPhaseProductQubitsF` (ForShor `QubitCount/Proofs/TreeQubitsFast.lean`). The kernel's time grows
with the number of nodes and of `bands` chains into large tables; the check's time and memory limits bound it,
and a run stopped by either is `unverified`. If the kernel refuses `peakAt`, the claimed count is not the
proved one and the record is not ranked.
"""
from __future__ import annotations

from . import DOCUMENT_SCHEMA
from .mirror import BadDocument, validate_raw
from export_v2.phase_leaf import LEAF_KEY

RESOURCE_KEYS = ("h", "x", "cnot", "toffoli", "rz", "clean_anc")
OBLIGATIONS = ("TreePolicyAudit.docBinding",)
#: Reported by the repo-owned TreePolicyCheck.lean (`#assert_axioms` and `#print axioms`).
CHECK_OBLIGATIONS = ("TreePolicySubmission.policy", "TreePolicySubmission.correct",
                     "TreePolicySubmission.preserves_clean", "TreePolicySubmission.ccorrect",
                     "TreePolicySubmission.cpreserves_clean", "Shor.Tree.lowerSignedPhaseProduct_correct",
                     "Shor.Tree.lowerSignedPhaseProduct_preserves_clean", "Shor.Tree.submission_correct",
                     "Shor.Tree.lowerCSignedPhaseProduct_correct",
                     "Shor.Tree.lowerCSignedPhaseProduct_preserves_clean", "Shor.Tree.csubmission_correct",
                     "Shor.Tree.stepLayout_spec", "Shor.tree_submission_correct",
                     "TreePolicySubmission.orderFinding_correct", "Shor.tree_submission_correct_balanced",
                     "TreePolicySubmission.orderFinding_correct_balanced",
                     "Shor.tree_submission_correct_semiclassical_balanced",
                     "TreePolicySubmission.orderFinding_correct_semiclassical_balanced")


def _resources(value, where):
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) != set(RESOURCE_KEYS) or any(
            type(value[k]) is not int or value[k] < 0 for k in RESOURCE_KEYS):
        raise BadDocument(f"{where}: malformed resources")
    return value


#: A printed tree document's keys: its data and price, and the design selections `TreePolicyMain.lean` appends in the keys a
#: policy export uses (their values are checked by the converters that read them, `intake_v2.bind_readout_route`).
SELECTION_KEYS = ("submitted_readout", "submitted_full_run", "submitted_primitive", "submitted_comparator",
                  "submitted_hybrid_approx_ct", "submitted_scaled_catalytic_route", "submitted_hybrid_step3",
                  "submitted_aqft_driver", "hybrid", "board_tables", LEAF_KEY)
DOCUMENT_KEYS = {"schema", "raw", "well_formed", "nodes", "depth", "prices", *SELECTION_KEYS}


def validate_document(document) -> dict:
    """Check the shape of a printed document and return it."""
    if not isinstance(document, dict) or document.get("schema") != DOCUMENT_SCHEMA:
        raise BadDocument("not a tree policy document")
    if not {"schema", "raw", "well_formed", "nodes", "depth", "prices"} <= set(document) <= DOCUMENT_KEYS:
        raise BadDocument("unexpected top-level fields")
    if document.get("submitted_readout", "coherent") not in ("coherent", "semiclassical"):
        raise BadDocument("submitted_readout: expected coherent or semiclassical")
    validate_raw(document["raw"])
    if type(document["well_formed"]) is not bool:
        raise BadDocument("well_formed: expected a boolean")
    for key in ("nodes", "depth"):
        if type(document[key]) is not int or document[key] < 0:
            raise BadDocument(f"{key}: expected a natural number")
    if not isinstance(document["prices"], list):
        raise BadDocument("prices: expected a list")
    for index, price in enumerate(document["prices"]):
        where = f"prices[{index}]"
        if not isinstance(price, dict) or set(price) != {
                "n", "resources", "leaves", "x_reserve", "z_reserve", "qubits", "plan", "workspace_ok",
                "materialized"}:
            raise BadDocument(f"{where}: unexpected fields")
        for key in ("n", "leaves", "x_reserve", "z_reserve", "qubits"):
            if type(price[key]) is not int or price[key] < 0:
                raise BadDocument(f"{where}.{key}: expected a natural number")
        if _resources(price["resources"], where) is None:
            raise BadDocument(f"{where}: no resources")
        _resources(price["plan"], where), _resources(price["materialized"], where)
        if price["workspace_ok"] not in (None, True, False):
            raise BadDocument(f"{where}.workspace_ok: expected a boolean or null")
        if price["qubits"] != 2 * price["n"] + price["x_reserve"] + price["z_reserve"] + price["resources"]["clean_anc"]:
            raise BadDocument(f"{where}: qubits is not operands + reserves + peak ancillas")
    return document


def _bool(value) -> str:
    return "true" if value else "false"


def _list(items) -> str:
    return "[" + ", ".join(items) + "]"


def audit_source(raw: dict) -> str:
    """Lean source of `TreePolicyAudit`: the printed data as a literal, bound by the kernel."""
    bands = []
    for band in raw["bands"]:
        points = _list(f"({_bool(reciprocal)}, ({value} : ℤ))" for reciprocal, value in band["points"])
        ops = _list(_list(map(str, op)) for op in band["ops"])
        bands.append(f"{{ threshold := {band['threshold']}, k := {band['k']}, points := {points}, ops := {ops} }}")
    literal = (f"{{ bands := {_list(bands)}, exactWidths := {_bool(raw['exact_widths'])}, "
               f"scratchNegation := {_bool(raw['scratch_negation'])}, tree := {_list(map(str, raw['tree']))} }}")
    return "\n\n".join([
        "import ForShor.ShorVerification.Submission.TreePolicyTemplate\n"
        "import ForShor.ShorVerification.Submission.TreeDocument",
        "namespace TreePolicyAudit",
        f"def expected : _root_.Shor.TreeDoc.Raw :=\n  {literal}",
        "theorem docBinding : _root_.Shor.TreeDoc.raw _root_.TreePolicySubmission.policy = expected := by\n"
        "  decide +kernel",
        "end TreePolicyAudit",
        *[f"#print axioms {name}" for name in OBLIGATIONS]]) + "\n"


QUBITS_NAMESPACE = "TreePolicyQubits"
QUBIT_OBLIGATIONS = (f"{QUBITS_NAMESPACE}.peakAt", f"{QUBITS_NAMESPACE}.qubits")


def qubits_source(n: int, extra: int) -> str:
    """Lean source of `TreePolicyQubits` for the count `2 n + extra` at width `n`."""
    if type(n) is not int or type(extra) is not int or n < 1 or extra < 0:
        raise ValueError("the board width must be positive and the extra qubits nonnegative")
    total = 2 * n + extra
    return f"""import ForShor.ShorVerification.Submission.TreePolicyTemplate
import ForShor.ShorVerification.Implementation.QubitCount.Proofs.TreeQubitsFast

/-! Generated by `evaluation/tree_route/lean_modules.py`: the live-peak qubit count of this submission's
signed phase product at width {n}. -/

namespace {QUBITS_NAMESPACE}

open Shor

set_option maxHeartbeats 0 in
/-- The extra qubits at the peak, evaluated by the kernel with every table's rows and every
node's widths evaluated once (`Tree.peakNeedF`). The kernel's time is bounded by
the verifier's time limit, not by heartbeats. -/
theorem peakAt : Tree.forceTables (Tree.litsOfF (ShorTreeSubmission.policy TreePolicySubmission.policy))
    (fun L => Tree.peakNeedF (ShorTreeSubmission.policy TreePolicySubmission.policy) L
      (ShorTreeSubmission.tree TreePolicySubmission.policy) {n} {n})
    = {extra} := by
  decide +kernel

/-- **The qubit count**: for every angle and every pair of {n}-bit operand registers with the
reserve the tree needs, the phase product lowered through this submission's tree, started with
its two operands live, peaks at {total} qubits, scratch included. -/
theorem qubits (phi : Angle) (x z : ExtReg) (hx : x.width = {n}) (hz : z.width = {n})
    (hws : Tree.WorkspaceOK (ShorTreeSubmission.policy TreePolicySubmission.policy) (ShorTreeSubmission.tree TreePolicySubmission.policy) x z) :
    (Tree.lowerSignedPhaseProd (ShorTreeSubmission.policy TreePolicySubmission.policy) (ShorTreeSubmission.tree TreePolicySubmission.policy)
        phi x z).peakQubitsFor (ShorTreeSubmission.policy TreePolicySubmission.policy).negation
        (regQubitSet x.active ∪ regQubitSet z.active) = {total} := by
  rw [Tree.signedPhaseProductQubitsF _ (ShorTreeSubmission.policy_admissible TreePolicySubmission.policy) _ phi x z hws,
    hx, hz, peakAt]

end {QUBITS_NAMESPACE}

#print axioms {QUBITS_NAMESPACE}.peakAt
#print axioms {QUBITS_NAMESPACE}.qubits
"""


FULL_QUBITS_NAMESPACE = "TreePolicyFullQubits"
FULL_QUBIT_OBLIGATIONS = (f"{FULL_QUBITS_NAMESPACE}.peakAt4096", f"{FULL_QUBITS_NAMESPACE}.peakAt4095",
                          f"{FULL_QUBITS_NAMESPACE}.fullQubits")
#: The 2048-bit reference widths the full-board numeral is evaluated at (data, work, scratch; `reference_widths_2048`).
FULL_WIDTHS = (2048, 2347, 4398)


def full_qubits_source(extra: int) -> str:
    """Lean source of `TreePolicyFullQubits`: the balanced 2048-bit reference circuit of this submission's tree peaks at
    `xW + 8795 + extra` qubits (`QubitCount.TreeReferenceBalancedPeakIs`), both exponent widths evaluated by the kernel."""
    if type(extra) is not int or extra < 0:
        raise ValueError("the full board's extra qubits must be a natural number")
    d, w, s = FULL_WIDTHS
    P = "(ShorTreeSubmission.policy TreePolicySubmission.policy)"
    t = "(ShorTreeSubmission.tree TreePolicySubmission.policy)"

    def at(xw):
        return f"""set_option maxHeartbeats 0 in
/-- The width-only balanced budget at {xw} exponent qubits, every table's rows forced once (`Tree.fullPeakF`). -/
theorem peakAt{xw} : Tree.forceTables (Tree.litsOfF {P})
    (fun L => Tree.fullPeakF {P} L {t} {xw} {d} {w} {s}) = {extra} := by
  decide +kernel
"""
    return f"""import ForShor.ShorVerification.Submission.TreePolicyTemplate
import ForShor.ShorVerification.Implementation.QubitCount.Proofs.TreeFullQubits

/-! Generated by `evaluation/tree_route/lean_modules.py`: the live-peak qubit count of this submission's balanced
2048-bit order-finding circuit, the circuit the full board prices and `TreePolicySubmission.orderFinding_correct_balanced`
certifies. -/

namespace {FULL_QUBITS_NAMESPACE}

open Shor

{at(4096)}
{at(4095)}
/-- **The full board's qubit count**: for every 2048-bit modulus, the balanced reference circuit of this submission's
tree peaks at `xW + 8795 + {extra}` qubits from its registers, and never above `4096 + 8795 + {extra}`. -/
theorem fullQubits : QubitCount.TreeReferenceBalancedPeakIs {P} {t} {extra} :=
  QubitCount.treeReferenceBalancedPeakIs_of {P} {t}
    (ShorTreeSubmission.policy_admissible TreePolicySubmission.policy) peakAt4096 peakAt4095

end {FULL_QUBITS_NAMESPACE}

#print axioms {FULL_QUBITS_NAMESPACE}.peakAt4096
#print axioms {FULL_QUBITS_NAMESPACE}.peakAt4095
#print axioms {FULL_QUBITS_NAMESPACE}.fullQubits
"""


WIDTHS_NAMESPACE = "TreePolicyWidths"
WIDTH_OBLIGATIONS = (f"{WIDTHS_NAMESPACE}.widthsAt", f"{WIDTHS_NAMESPACE}.widths")


# `rw [← widthsAt]` rewrites a goal whose right side is the whole width code, a list literal with one entry per width; Lean's
# default recursion limit (512) is exceeded from about 480 entries on (a 15 x 9 x 5 tree has up to ~3,000), which refused
# large trees at the widths stage with "maximum recursion depth has been reached". The limit is raised for that theorem only.
WIDTHS_REC_DEPTH = "set_option maxRecDepth 100000 in\n"


def widths_source(n: int, code, *, legacy: bool = False) -> str:
    """Lean source of `TreePolicyWidths`: the widths every call of the submission's tree runs at on two `n`-bit operands,
    as ForShor's `Tree.widthCode` lists them (the preorder code `tree_overlay.width_code` derives in Python), proved
    equal by the kernel. Every node of the code shrinks its call (the code lists a node only when it does).

    `legacy=True` is the text before `WIDTHS_REC_DEPTH` was added. Records verified with it stay publishable (`publish.py`
    accepts either text); nothing new is generated with it."""
    if type(n) is not int or n < 1 or not isinstance(code, list) or not all(type(c) is int and c >= 0 for c in code):
        raise ValueError("the board width must be positive and the width code a list of naturals")
    literal = _list(map(str, code))
    depth = "" if legacy else WIDTHS_REC_DEPTH
    return f"""import ForShor.ShorVerification.Submission.TreePolicyTemplate
import ForShor.ShorVerification.Implementation.QubitCount.Proofs.TreeQubitsFast

/-! Generated by `evaluation/tree_route/lean_modules.py`: the width of every call of this submission's tree on two
{n}-bit operands, from the definitions the lowering uses (`Shor.Tree.widthCode`). -/

namespace {WIDTHS_NAMESPACE}

open Shor

set_option maxHeartbeats 0 in
/-- The code with every table's rows and every node's widths evaluated once (`Tree.widthCodeF`). -/
theorem widthsAt : Tree.forceTables (Tree.litsOfF (ShorTreeSubmission.policy TreePolicySubmission.policy))
    (fun L => Tree.widthCodeF (ShorTreeSubmission.policy TreePolicySubmission.policy) L
      (ShorTreeSubmission.tree TreePolicySubmission.policy) {n} {n})
    = {literal} := by
  decide +kernel

{depth}/-- **The widths**: the width the lowering hands every call of this submission's tree. -/
theorem widths : Tree.widthCode (ShorTreeSubmission.policy TreePolicySubmission.policy)
    (ShorTreeSubmission.tree TreePolicySubmission.policy) {n} {n} = {literal} := by
  rw [← widthsAt]
  simp only [Tree.forceTables_eq, Tree.litsOfF_eq, Tree.widthCodeF_eq]

end {WIDTHS_NAMESPACE}

#print axioms {WIDTHS_NAMESPACE}.widthsAt
#print axioms {WIDTHS_NAMESPACE}.widths
"""

