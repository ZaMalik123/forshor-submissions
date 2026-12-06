"""The full-qubits module evaluates the tree's peak recurrence once per distinct root pair (a table the kernel proves harmless),
states exactly the theorems it stated before, is structurally well formed Lean, and old records (the text without the table)
still publish. No Lean runs here: the REAL-Lean check of the generated text is the receipt test at the end of this file."""
from __future__ import annotations

import copy
import hashlib
import json
import re
import sys
from pathlib import Path

import pytest

EVALUATION = Path(__file__).resolve().parents[2]
REPO = EVALUATION.parent
for p in (EVALUATION, REPO):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from tree_route import lean_modules, publish, starter, verify  # noqa: E402
from tree_route.tests.test_tree_route import FakeLake, document, fixture  # noqa: E402

#: `full_qubits_source(416)` as `main` 5b41e23 generated it (the text of every record verified before the table).
OLD_FULL_416_SHA256 = "5889c9efb8b98f2f6970b13086249968e22c5c0986217a301881bcc66a4a448a"
ROOTS = [(2, 2), (2, 3), (17, 18), (2048, 2049), (2348, 2348)]
DECLARATIONS = ("theorem ", "lemma ", "def ", "abbrev ", "instance ", "structure ", "inductive ", "@[", "private ", "protected ",
                "noncomputable ", "opaque ", "axiom ", "example")


# ---------------------------------------------------------------- a structural lint for every generated module
# A parse failure seen earlier: `set_option ... in` was placed between a docstring and its theorem ("unexpected token 'set_option';
# expected 'lemma'"), and a test text without a docstring did not show it. This lint reads the text the way the Lean parser's
# first pass does, so the shapes that cannot parse are found without Lean. It does NOT replace the real-Lean receipt below.

def lean_lint(text: str) -> list:
    """Problems of the text, in the order of the file: comments are replaced by a marker line (`<<DOC>>` for `/-- -/`, `<<MOD>>` for
    `/-! -/`), then every marker and every `set_option ... in` must be followed by what the parser expects."""
    problems = []
    if text.count("/-") != text.count("-/"):
        problems.append("an unterminated comment")
    flat = re.sub(r"/--.*?-/", "<<DOC>>", text, flags=re.S)
    flat = re.sub(r"/-!.*?-/", "<<MOD>>", flat, flags=re.S)
    flat = re.sub(r"(?m)^\s*--.*$", "", flat)
    lines = [(i + 1, l.strip()) for i, l in enumerate(flat.split("\n")) if l.strip()]
    names, spaces, imports_done = [], [], False
    for k, (no, s) in enumerate(lines):
        following = lines[k + 1][1] if k + 1 < len(lines) else ""
        before = lines[k - 1][1] if k else ""
        if s.startswith("import "):
            if imports_done:
                problems.append(f"line {no}: import after a declaration")
        else:
            imports_done = True
        if s == "<<DOC>>" and not following.startswith(DECLARATIONS):
            problems.append(f"line {no}: a docstring is followed by `{following[:40]}`, not by a declaration")
        if s.startswith("set_option") and s.endswith(" in"):
            if before == "<<DOC>>":
                problems.append(f"line {no}: set_option between a docstring and its declaration")
            if not (following == "<<DOC>>" or following.startswith(DECLARATIONS)):
                problems.append(f"line {no}: `set_option ... in` is followed by `{following[:40]}`")
        elif s.startswith("set_option"):
            problems.append(f"line {no}: set_option without `in`")
        m = re.match(r"(?:private |protected |noncomputable )*(?:theorem|lemma|def|abbrev|structure|inductive) ([^\s:(\[{]+)", s)
        if m:
            names.append((spaces[-1] if spaces else "", m.group(1)))
        if s.startswith("namespace "):
            spaces.append(s.split()[1])
        elif s.startswith("end "):
            if not spaces or s.split()[1] != spaces[-1]:
                problems.append(f"line {no}: `{s}` does not close the open namespace")
            else:
                spaces.pop()
    if spaces:
        problems.append(f"namespace {spaces[-1]} is not closed")
    # a name used before the line that declares it (a reordered or misspelled lemma): references are matched as whole words not
    # preceded by `.` (so `Tree.forceTables` is not the local `forceTables`), in the comment-free text
    for _, name in names:
        declared = next(no for no, s in lines if re.match(rf"(?:private |protected |noncomputable )*(?:theorem|lemma|def|abbrev|structure|inductive) {re.escape(name)}(?![\w.'])", s))
        for no, s in lines:
            if no < declared and re.search(rf"(?<![\w.']){re.escape(name)}(?![\w.'])", s) and not s.startswith(("import ", "#print")):
                problems.append(f"line {no}: `{name}` is used before its declaration (line {declared})")
    dup = sorted({n for n in names if names.count(n) > 1})
    if dup:
        problems.append(f"declared twice: {dup}")
    code = "\n".join(s for _, s in lines)
    for open_, close in ("()", "[]", "\u27e8\u27e9"):
        if code.count(open_) != code.count(close):
            problems.append(f"unbalanced {open_}{close}")
    return problems


def all_generated_modules():
    """The text of all four generated modules (each in its current and, where there is one, its legacy form), for the three tree
    fixtures and for a width code long enough to need the raised recursion limit."""
    out = {}
    for name in ("ref_mixed", "anneal_free_min_qt", "narrow_live_min_t"):
        out[f"audit/{name}"] = lean_modules.audit_source(fixture(name)["raw"])
    code = [2, 0, 3, 2048, 2048, 700, 5] + [0, 700, 700] * 30
    out.update({"qubits": lean_modules.qubits_source(2048, 117), "widths": lean_modules.widths_source(2048, code),
                "widths-legacy": lean_modules.widths_source(2048, code, legacy=True),
                "full": lean_modules.full_qubits_source(416, ROOTS), "full-empty-table": lean_modules.full_qubits_source(416, []),
                "full-64-roots": lean_modules.full_qubits_source(748, [(i, j) for i in range(8) for j in range(8)]),
                "full-legacy": lean_modules.full_qubits_source(416, legacy=True)})
    return out


def test_every_generated_module_is_structurally_well_formed():
    modules = all_generated_modules()
    assert {k.split("/")[0] for k in modules} >= {"audit", "qubits", "widths", "full"}      # all four generators are covered
    for name, text in modules.items():
        assert lean_lint(text) == [], name


def test_the_lint_finds_a_misplaced_set_option_and_the_other_shapes_that_cannot_parse():
    """Mutation check of the lint itself: each text below is broken one way, and the lint must say so."""
    good = lean_modules.full_qubits_source(416, ROOTS)
    assert lean_lint(good) == []
    doc = "/-- Both exponent widths' budgets, every table's rows forced once and the peak recurrence evaluated once at each listed\nwidth pair. -/\n"
    assert "set_option maxHeartbeats 0 in\n" + doc + "theorem peaks" in good
    bad = good.replace("set_option maxHeartbeats 0 in\n" + doc + "theorem peaks", doc + "set_option maxHeartbeats 0 in\ntheorem peaks")
    assert bad != good and any("set_option" in p for p in lean_lint(bad))
    assert any("declared twice" in p for p in lean_lint(good.replace("theorem peakAt4095", "theorem peakAt4096")))
    assert any("unbalanced" in p for p in lean_lint(good.replace("(a', b'), v) :: rest", "(a', b'), v :: rest", 1)))
    assert any("not by a declaration" in p for p in lean_lint(good.replace("theorem peakAt4096 :", "open Shor\ntheorem peakAt4096 :")))
    assert lean_lint(good.replace("end TreePolicyFullQubits", "")) != []
    # a lemma used before its declaration (the order of the proof matters to Lean, not to a text diff)
    early = good.replace("theorem peaks :", "theorem peaks0 : True := by\n  have := peakPair\n  trivial\n\ntheorem peaks :")
    assert any("used before its declaration" in p for p in lean_lint(early))
    widths = lean_modules.widths_source(2048, [0, 1, 1])
    assert any("set_option" in p for p in lean_lint(widths.replace(
        lean_modules.WIDTHS_REC_DEPTH + "/-- **The widths**", "/-- **The widths**").replace(
        "theorem widths :", lean_modules.WIDTHS_REC_DEPTH + "theorem widths :")))   # the same mistake, in the widths module


# ---------------------------------------------------------------- the old text is still reproducible; the statements are unchanged

def test_the_text_before_the_table_is_still_generated_exactly():
    old = lean_modules.full_qubits_source(416, legacy=True)
    assert hashlib.sha256(old.encode()).hexdigest() == OLD_FULL_416_SHA256
    assert lean_modules.full_qubits_source(416, ROOTS, legacy=True) == old            # `roots` is ignored for the old text
    assert "rootPairs" not in old and "rootPairs" in lean_modules.full_qubits_source(416, ROOTS)


def _statements(text: str) -> dict:
    """`{name: statement}` of the theorems whose statements the table must not touch, whitespace-normalised."""
    out = {}
    for name in ("peakAt4096", "peakAt4095", "fullQubits"):
        m = re.search(rf"theorem {name} :(.*?):=", text, flags=re.S)
        out[name] = re.sub(r"\s+", " ", m.group(1)).strip()
    return out


def test_the_table_changes_no_statement_and_no_axiom_audit_line():
    old, new = lean_modules.full_qubits_source(748, legacy=True), lean_modules.full_qubits_source(748, ROOTS)
    assert _statements(old) == _statements(new) and "748" in _statements(new)["peakAt4096"]
    mark = "/-- **The full board's qubit count**"
    assert old.split(mark)[1] == new.split(mark)[1]                                      # fullQubits, its proof, `end`, #print axioms
    for name in ("peakAt4096", "peakAt4095", "fullQubits"):
        assert f"#print axioms {lean_modules.FULL_QUBITS_NAMESPACE}.{name}\n" in new
    assert old.splitlines()[:2] == new.splitlines()[:2]                                  # the imports
    # mutation check of the comparison: another width in the new text is seen
    mutated = new.replace("4095 2048 2347 4398) = 748", "4094 2048 2347 4398) = 748")
    assert mutated != new and _statements(old) != _statements(mutated)


def test_every_listed_pair_is_data_and_the_table_is_checked():
    text = lean_modules.full_qubits_source(748, ROOTS)
    assert "def rootPairs : List (ℕ × ℕ) :=\n  [(2, 2), (2, 3), (17, 18), (2048, 2049), (2348, 2348)]" in text
    assert lean_modules.full_qubits_source(748, [])                                       # an empty table is legal (just slow)
    for bad in ([(3, 2), (2, 2)], [(2, 2), (2, 2)], [(-1, 2)], [(True, 2)], [(2,)], [(2, 2, 2)], ["ab"], (2, 2), [(2.0, 2)],
                [(2, lean_modules.MAX_ROOT_WIDTH + 1)], [(2 ** 70, 2 ** 70)], [(None, 2)], [("2", 2)],
                [(i, i) for i in range(lean_modules.MAX_ROOTS + 1)]):
        with pytest.raises(ValueError):
            lean_modules.full_qubits_source(748, bad)
    with pytest.raises(ValueError, match="root pairs"):
        lean_modules.full_qubits_source(748)
    with pytest.raises(ValueError):
        lean_modules.full_qubits_source(-1, ROOTS)


# ---------------------------------------------------------------- Python computes the roots

@pytest.mark.engine
@pytest.mark.parametrize("name", ["ref_mixed", "anneal_free_min_qt"])
def test_the_roots_are_the_pairs_the_budget_asks_the_recurrence_at_and_the_extras_are_unchanged(name):
    from export_v2 import tree_overlay
    raw = fixture(name)["raw"]
    extras, roots = tree_overlay._full_peak(raw)
    assert extras == tree_overlay.full_peak_extras(raw) and roots == tree_overlay.full_peak_roots(raw)
    assert roots == sorted(set(roots)) and all(type(a) is int and type(b) is int for a, b in roots)
    assert len(extras) == 2 and len(set(extras.values())) == 1
    lean_modules.check_roots(roots)
    # both exponent widths are asked: the QFT chains' widths are among the roots (the tree's own run, widths 2048, 4095, 4096)
    run = tree_overlay.run_of(raw)
    seen = []
    run.pp = lambda a, b: (seen.append((a, b)), 0)[1]
    run.qft_peak(4096)
    assert seen and set(seen) <= set(roots)


@pytest.mark.engine
def test_the_anneal_fixture_has_the_64_roots_the_lean_audit_counted():
    from export_v2 import tree_overlay
    roots = tree_overlay.full_peak_roots(fixture("anneal_free_min_qt")["raw"])
    assert len(roots) == 64 and tree_overlay.full_peak_extras(fixture("anneal_free_min_qt")["raw"]) == {4095: 748, 4096: 748}


# ---------------------------------------------------------------- the stage writes the table and the record keeps it

@pytest.mark.engine
def test_the_stage_writes_the_module_with_the_roots_and_the_record_carries_them(tmp_path):
    from tree_route.tests.test_tree_route import fake_pricer
    doc = document()
    fake = FakeLake(tmp_path / "tree", doc)
    result = verify.verify(starter.template(doc["raw"]).encode(), forshor_tree=None, workdir=tmp_path / "work", lake=fake,
                           pricer=fake_pricer, full_extras=lambda raw: {4095: 416, 4096: 416},
                           full_roots=lambda raw: [(2, 2), (3, 4)])
    assert result["status"] == "success", result
    written = (tmp_path / "tree" / verify.FULL_QUBITS).read_text(encoding="utf-8")
    proof = result["fullQubitsProof"]
    assert proof["roots"] == [[2, 2], [3, 4]] and proof["source"] == written == lean_modules.full_qubits_source(416, [(2, 2), (3, 4)])
    assert proof["sha256"] == hashlib.sha256(written.encode()).hexdigest()
    assert "  [(2, 2), (3, 4)]" in written and written.count("= 416 := by") == 2
    json.dumps(result)                                                                    # the record stays JSON


@pytest.mark.engine
def test_a_root_list_the_module_refuses_is_a_tool_failure_not_a_verdict(tmp_path):
    from tree_route.tests.test_tree_route import fake_pricer
    doc = document()
    result = verify.verify(starter.template(doc["raw"]).encode(), forshor_tree=None, workdir=tmp_path / "work",
                           lake=FakeLake(tmp_path / "tree", doc), pricer=fake_pricer,
                           full_extras=lambda raw: {4095: 416, 4096: 416}, full_roots=lambda raw: [(3, 3), (2, 2)])
    assert result["status"] == "tool-failure" and "sorted and distinct" in result["detail"]


# ---------------------------------------------------------------- publication: old records still publish, new ones too

@pytest.mark.slow
@pytest.mark.engine
def test_a_record_verified_with_the_earlier_full_qubits_text_still_publishes(tmp_path, monkeypatch):
    """The full-qubits module gained its root table. A record verified with the text before (its source and hash name that text,
    and it has no `roots`) must still be accepted; a record with the new text and its roots too; a record whose source is
    neither, or whose roots are not the ones its text was generated from, must be refused."""
    from export_v2.evidence import EvidenceStore
    from tree_route.tests.test_tree_publish import record_for
    raw = fixture("ref_mixed")["raw"]
    current = lean_modules.full_qubits_source
    with monkeypatch.context() as m:                       # the record as the verifier produced it before the change
        m.setattr(lean_modules, "full_qubits_source", lambda extra, roots=None, legacy=True: current(extra, legacy=True))
        old, model = record_for(tmp_path / "old", raw)
    old["fullQubitsProof"].pop("roots", None)               # the old verifier wrote none
    assert "rootPairs" not in old["fullQubitsProof"]["source"] and old["status"] == "success"
    publish.check_record(old, model=model, store=EvidenceStore(envelope=old["envelope"]))
    new, model = record_for(tmp_path / "new", raw)
    assert "rootPairs" in new["fullQubitsProof"]["source"] and new["fullQubitsProof"]["roots"]
    publish.check_record(new, model=model, store=EvidenceStore(envelope=new["envelope"]))

    def refused(record):
        with pytest.raises(publish.TreeRefused, match="full-qubits"):
            publish.check_record(record, model=model, store=EvidenceStore(envelope=record["envelope"]))

    tampered = copy.deepcopy(new)
    tampered["fullQubitsProof"]["source"] += "\n-- tampered\n"
    tampered["fullQubitsProof"]["sha256"] = hashlib.sha256(tampered["fullQubitsProof"]["source"].encode()).hexdigest()
    refused(tampered)
    other_roots = copy.deepcopy(new)                       # roots that are not the ones the text was generated from
    other_roots["fullQubitsProof"]["roots"] = other_roots["fullQubitsProof"]["roots"][:-1]
    refused(other_roots)
    unsorted = copy.deepcopy(new)
    unsorted["fullQubitsProof"]["roots"] = unsorted["fullQubitsProof"]["roots"][::-1]
    refused(unsorted)
    no_roots = copy.deepcopy(new)
    del no_roots["fullQubitsProof"]["roots"]
    refused(no_roots)                                      # the new text without the roots it names
    junk = copy.deepcopy(new)
    junk["fullQubitsProof"]["roots"] = "nope"
    refused(junk)
    legacy_tampered = copy.deepcopy(old)
    legacy_tampered["fullQubitsProof"]["source"] += "\n-- tampered\n"
    legacy_tampered["fullQubitsProof"]["sha256"] = hashlib.sha256(legacy_tampered["fullQubitsProof"]["source"].encode()).hexdigest()
    refused(legacy_tampered)


@pytest.mark.slow
@pytest.mark.engine
def test_the_legacy_acceptance_is_what_publishes_an_old_record(tmp_path, monkeypatch):
    """Mutation check: with the old text no longer reproducible (what deleting `legacy` from `full_qubits_source` does), the
    earlier record is refused. If this test passed with the old record accepted, the test above would prove nothing."""
    from export_v2.evidence import EvidenceStore
    from tree_route.tests.test_tree_publish import record_for
    raw = fixture("ref_mixed")["raw"]
    current = lean_modules.full_qubits_source
    with monkeypatch.context() as m:
        m.setattr(lean_modules, "full_qubits_source", lambda extra, roots=None, legacy=True: current(extra, legacy=True))
        old, model = record_for(tmp_path / "old", raw)
    old["fullQubitsProof"].pop("roots", None)
    with monkeypatch.context() as m:
        m.setattr(lean_modules, "full_qubits_source",
                  lambda extra, roots=None, legacy=False: current(extra, roots) if not legacy else current(extra, legacy=True) + "-- gone\n")
        with pytest.raises(publish.TreeRefused, match="full-qubits"):
            publish.check_record(old, model=model, store=EvidenceStore(envelope=old["envelope"]))


@pytest.mark.engine
def test_a_record_names_exactly_one_acceptable_text_and_its_roots_are_validated(tmp_path):
    """The record decides which text is acceptable by whether it carries `roots`: no key, the text before the table; a key, the text
    those roots generate. Everything else is refused (and with the reason the full-qubits stage gives, not an exception)."""
    from export_v2.evidence import EvidenceStore
    from tree_route.tests.test_tree_publish import record_for
    raw = fixture("ref_mixed")["raw"]
    new, model = record_for(tmp_path / "new", raw)
    proof = new["fullQubitsProof"]
    legacy = lean_modules.full_qubits_source(proof["extra"], legacy=True)

    def check(record):
        return publish.check_record(record, model=model, store=EvidenceStore(envelope=record["envelope"]))

    def refused(mutate):
        record = copy.deepcopy(new)
        mutate(record["fullQubitsProof"])
        with pytest.raises(publish.TreeRefused, match="full-qubits"):
            check(record)

    def restate(p, roots):
        p["roots"] = roots
        try:
            p["source"] = lean_modules.full_qubits_source(p["extra"], roots)    # as the text of those roots, where there is one
        except ValueError:
            pass
        p["sha256"] = hashlib.sha256(p["source"].encode()).hexdigest()

    check(new)
    ok_empty = copy.deepcopy(new)
    restate(ok_empty["fullQubitsProof"], [])                  # a self-consistent empty table is legal (it only costs kernel time)
    check(ok_empty)
    refused(lambda p: p.update(source=legacy, sha256=hashlib.sha256(legacy.encode()).hexdigest()))   # legacy text WITH roots
    refused(lambda p: restate(p, [tuple(r) for r in p["roots"]]))                                    # not JSON lists
    refused(lambda p: restate(p, [[a, b] for a, b in p["roots"]] + [[0, 0]]))                          # unsorted (appended smaller)
    refused(lambda p: restate(p, p["roots"] + [p["roots"][-1]]))                                       # duplicate
    refused(lambda p: restate(p, [[True, 2]]))                                                         # a bool is not a natural
    refused(lambda p: restate(p, [[-1, 2]]))
    refused(lambda p: restate(p, [[2 ** 70, 2]]))
    refused(lambda p: restate(p, None))                                                                # null roots
    refused(lambda p: restate(p, "nope"))
    refused(lambda p: restate(p, [[i, i] for i in range(lean_modules.MAX_ROOTS + 1)]))               # over the cap
    refused(lambda p: p.update(extra=p["extra"] + 1))
    refused(lambda p: p.update(sha256="0" * 64))
    refused(lambda p: p.pop("source"))


RECORD_LARGE = REPO / "scripts" / "tests" / "large_integer_tree_verification.json"


def test_the_full_qubits_text_the_verifier_wrote_on_ci_is_what_the_legacy_generator_makes_and_what_the_publisher_accepts():
    """The record was verified before the full-qubits root table existed: no `roots`, the earlier text. Its `source` must be byte for
    byte the text `legacy=True` generates (so every record already on a lane still publishes), and `full_qubits_text` must name it
    as the acceptable text. A record with the same source and a `roots` key is not acceptable."""
    full = json.loads(RECORD_LARGE.read_text(encoding="utf-8"))["fullQubitsProof"]
    assert "roots" not in full and "rootPairs" not in full["source"]
    assert full["source"] == lean_modules.full_qubits_source(full["extra"], legacy=True)
    assert hashlib.sha256(full["source"].encode()).hexdigest() == full["sha256"]
    assert publish.full_qubits_text(full, full["extra"]) == full["source"]
    assert publish.full_qubits_text({**full, "roots": [[2, 2]]}, full["extra"]) != full["source"]
    assert publish.full_qubits_text({**full, "roots": "nope"}, full["extra"]) is None


# ---------------------------------------------------------------- the ForShor names the module uses exist (static read, no Lean)

FORSHOR_NAMES = (r"def forceN\b", r"theorem forceN_eq\b", r"def peakNeedF\b", r"def fullPeakF\b", r"def forceTables\b",
                 r"theorem forceTables_eq\b", r"def litsOfF\b", r"structure TableRows\b", r"def orderFindingPeakWith\b",
                 r"def sitePeakU\b", r"def qftPeakF\b", r"def defaultRule\b", r"theorem treeReferenceBalancedPeakIs_of\b")


def test_the_forshor_declarations_the_full_qubits_module_names_exist_at_the_verifier_pin():
    """Set FORSHOR_TREE to a ForShor checkout at the verifier's pin (the Lean tree the verifier runs in). A rename there would
    otherwise show only as a Lean error after a pin move."""
    import os
    tree = os.environ.get("FORSHOR_TREE")
    if not tree or not (Path(tree) / "ForShor").is_dir():
        pytest.skip("FORSHOR_TREE is not set")
    sources = "\n".join(f.read_text(encoding="utf-8", errors="replace") for f in (Path(tree) / "ForShor").rglob("*.lean"))
    for pattern in FORSHOR_NAMES:
        assert re.search(pattern, sources), pattern
