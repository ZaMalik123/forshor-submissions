"""The tree route without Lean or the engine: the mirror, the starter, the shape summary, the generated modules, the board
rules, the stages (with a fake `lake`), the policy verifier's dispatch and the archive's route key.

Every test names the production change that would fail it. Pricing against the engine is
`evaluation/export_v2/pytests/test_tree_overlay.py`.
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

from tree_route import DOCUMENT_SCHEMA, board, lean_modules, mirror, shape, starter, verify  # noqa: E402
from scripts.ci import policy_source  # noqa: E402

FIXTURES = EVALUATION / "tree_route" / "fixtures"


def fixture(name: str) -> dict:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- mirror


def test_reference_tables_are_admissible():
    assert mirror.check_table(starter.TOOM3) == []
    assert mirror.check_table(starter.KARATSUBA) == []


def test_each_table_condition_is_detected():
    # Fails if `mirror.check_table` stops checking one of C1-C4 or the exactness of a right shift.
    def problems(change, table=starter.KARATSUBA):
        band = copy.deepcopy(table)
        change(band)
        return " ".join(mirror.check_table(band))

    assert "C1" in problems(lambda b: b["points"].pop())
    assert "C2" in problems(lambda b: b.update(points=[[False, 0], [False, 1], [True, 1]]))
    assert "C3" in problems(lambda b: b["ops"].reverse())
    assert "dst = src" in problems(lambda b: b["ops"].insert(0, [3, 0, 0, 0, 0]))
    assert "C4" in problems(lambda b: b["ops"].pop())
    assert "not exact" in problems(lambda b: b["ops"].insert(0, [1, 0, 1]))
    assert "never consumed" in problems(lambda b: b.update(ops=[]))


def test_tree_encoding_round_trips():
    nested = ("node", 0, ["bands", ("node", 1, ["bands", "leaf", "bands"]), "bands", "leaf", ("node", 0, ["bands"] * 5)])
    flat = starter.flatten(nested)
    assert flat == [2, 0, 5, 1, 2, 1, 3, 1, 0, 1, 1, 0, 2, 0, 5, 1, 1, 1, 1, 1]
    assert mirror.parse_tree(flat) == nested
    for bad in ([], [2, 0, 5, 1, 1], [1, 1], [3], [2, 0]):
        with pytest.raises(mirror.BadDocument):
            mirror.parse_tree(bad)


def test_tree_statistics_and_well_formedness():
    raw = starter.EXAMPLES["mixed"]()
    assert mirror.check_raw(raw) == {"admissible": True, "problems": [], "well_formed": True, "nodes": 3, "depth": 2}
    assert mirror.check_raw(starter.EXAMPLES["bands"]())["nodes"] == 0
    assert not mirror.check_raw(dict(raw, tree=[2, 0, 3, 1, 1, 1]))["well_formed"]     # Toom-3 has five checkpoints
    assert mirror.check_raw(dict(raw, tree=[2, 1, 3, 1, 0, 1]))["well_formed"]
    assert not mirror.check_raw(dict(raw, tree=[2, 9, 3, 1, 1, 1]))["well_formed"]     # no band 9


def _chain(depth: int, raw: dict | None = None) -> dict:
    """A tree nested `depth` levels (one k=3 node with a single node child and four leaves per level): linear in size, the shape a
    submission reaches with auxiliary `def`s."""
    raw = raw or fixture("anneal_free_min_qt")["raw"]
    band = next(i for i, b in enumerate(raw["bands"]) if b["k"] == 3)
    tree = [0]
    for _ in range(depth):
        tree = [2, band, 5, 0, 0, 0, 0] + tree
    return dict(raw, tree=tree)


def _parse_recursive(tree):
    """The recursive definition `mirror.parse_tree` had before it became iterative (kept here as the reference)."""
    def parse(position):
        if position >= len(tree):
            raise mirror.BadDocument("tree: truncated")
        tag = tree[position]
        if tag == 0:
            return "leaf", position + 1
        if tag == 1:
            return "bands", position + 1
        if tag != 2 or position + 2 >= len(tree):
            raise mirror.BadDocument("tree: malformed node")
        band, arity, position = tree[position + 1], tree[position + 2], position + 3
        children = []
        for _ in range(arity):
            child, position = parse(position)
            children.append(child)
        return ("node", band, children), position

    node, end = parse(0)
    if end != len(tree):
        raise mirror.BadDocument("tree: trailing data")
    return node


def _stats_recursive(node, bands) -> dict:
    if node in ("leaf", "bands"):
        return {"well_formed": True, "nodes": 0, "depth": 0}
    _, band, children = node
    stats = [_stats_recursive(child, bands) for child in children]
    here = band < len(bands) and len(children) == 2 * bands[band]["k"] - 1
    return {"well_formed": here and all(s["well_formed"] for s in stats), "nodes": 1 + sum(s["nodes"] for s in stats),
            "depth": 1 + max((s["depth"] for s in stats), default=0)}


def _summary_recursive(tree, ks) -> dict:
    by_depth, totals = [], {"nodes": 0, "mixed_arity_nodes": 0, "mixed_kind_nodes": 0}

    def visit(node, depth):
        if isinstance(node, str):
            return
        _, band, children = node
        while len(by_depth) <= depth:
            by_depth.append(set())
        by_depth[depth].add(ks[band])
        totals["nodes"] += 1
        kinds = [shape._kind(child, ks) for child in children]
        totals["mixed_arity_nodes"] += len({k for k in kinds if isinstance(k, int)}) > 1
        totals["mixed_kind_nodes"] += len(set(kinds)) > 1
        for child in children:
            visit(child, depth + 1)

    visit(tree, 0)
    return {**totals, "k_by_depth": [sorted(level, reverse=True) for level in by_depth]}


def _outcome(function, *args):
    try:
        return ("ok", function(*args))
    except Exception as error:  # noqa: BLE001
        return (type(error).__name__, str(error))


def test_a_very_deep_tree_is_read_without_recursion():
    """Fails if `parse_tree`, `tree_stats` or `shape.summary` recurse once per level: a chain of 1,000 levels (reachable with auxiliary
    `def`s) ended in `RecursionError` after the Lean stages. Nothing here compares two nested trees (that would recurse in the test)."""
    for depth in (1500, 5000, 20000):
        raw = _chain(depth)
        checked = mirror.check_raw(raw)
        assert (checked["admissible"], checked["well_formed"], checked["nodes"], checked["depth"]) == (True, True, depth, depth)
        summary = shape.summary_raw(raw)
        assert summary["nodes"] == depth and summary["mixed_arity_nodes"] == 0 and len(summary["k_by_depth"]) == depth


def test_iterative_readers_equal_the_recursive_definitions():
    """The iterative parse, statistics and shape give the same values, and the same errors with the same texts, as the recursive
    definitions they replaced: on the fixtures, on random trees (well-formed or not, with shared shapes) and on random integer strings."""
    import random
    for name in ("anneal_free_min_qt", "narrow_live_min_t", "ref_mixed"):
        raw = fixture(name)["raw"]
        ks = [band["k"] for band in raw["bands"]]
        nested = mirror.parse_tree(raw["tree"])
        assert nested == _parse_recursive(raw["tree"]), name
        assert mirror.tree_stats(nested, raw["bands"]) == _stats_recursive(nested, raw["bands"]), name
        assert shape.summary(nested, ks) == _summary_recursive(nested, ks), name
    bands = fixture("ref_mixed")["raw"]["bands"]
    ks = [band["k"] for band in bands]
    rng = random.Random(20261204)

    def random_flat(budget):
        if budget <= 0 or rng.random() < 0.3:
            return [rng.choice((0, 1))]
        band = rng.randrange(len(bands) + 1)                      # sometimes a band that does not exist
        arity = 2 * ks[band] - 1 if band < len(bands) and rng.random() < 0.85 else rng.randrange(0, 5)
        return [2, band, arity] + [x for _ in range(arity) for x in random_flat(budget - 1)]

    seen = 0
    for _ in range(300):
        flat = random_flat(4)
        for variant in (flat, flat[:-1], flat + [0], flat[:rng.randrange(len(flat) + 1)]):      # valid, truncated, trailing, cut anywhere
            got, want = _outcome(mirror.parse_tree, variant), _outcome(_parse_recursive, variant)
            assert got == want, variant
            if got[0] == "ok":
                seen += 1
                nested = got[1]
                if all(b < len(bands) for b in _bands_of(nested)):
                    assert _outcome(mirror.tree_stats, nested, bands) == _outcome(_stats_recursive, nested, bands)
                    assert _outcome(shape.summary, nested, ks) == _outcome(_summary_recursive, nested, ks)
    assert seen > 300
    for _ in range(500):                                          # arbitrary natural numbers, including huge arities
        flat = [rng.choice((0, 1, 2, 2, 3, 7, 10 ** 12)) for _ in range(rng.randrange(0, 9))]
        assert _outcome(mirror.parse_tree, flat) == _outcome(_parse_recursive, flat), flat
    for bad in ([], [2, 0, 5, 1, 1], [1, 1], [3], [2, 0], [2, 0, 0], [2, 0, 0, 0], [2, 0, 10 ** 12, 0]):
        assert _outcome(mirror.parse_tree, bad) == _outcome(_parse_recursive, bad), bad


def _bands_of(nested):
    out, todo = [], [nested]
    while todo:
        node = todo.pop()
        if not isinstance(node, str):
            out.append(node[1])
            todo.extend(node[2])
    return out


def test_siblings_may_have_different_arity():
    """A node's children are independent trees. Fails if the mirror (or the shipped example) starts holding siblings to
    one arity, or a child to its parent's."""
    raw = starter.EXAMPLES["mixed"]()
    root = mirror.parse_tree(raw["tree"])
    arities = {len(child[2]) for child in root[2] if isinstance(child, tuple)}
    assert arities == {3, 5}, "the shipped tree keeps a Karatsuba and a Toom-3 node as siblings"
    assert mirror.check_raw(raw)["well_formed"]
    # Each node is held to its own band's 2k - 1, never to its parent's or its siblings': the Karatsuba child given the
    # Toom-3 parent's five children is refused.
    parents_arity = [2, 0, 5, 1, 2, 1, 5, 0, 0, 0, 0, 0, 1, 0, 1]
    assert not mirror.check_raw(dict(raw, tree=parents_arity))["well_formed"]
    searched = fixture("anneal_free_min_qt")["raw"]
    root = mirror.parse_tree(searched["tree"])
    assert {searched["bands"][child[1]]["k"] for child in root[2]} == {4, 5}
    assert mirror.check_raw(searched)["well_formed"]


def test_malformed_raw_is_rejected():
    raw = starter.EXAMPLES["bands"]()
    for change in (lambda r: r.pop("tree"), lambda r: r.update(exact_widths=1),
                   lambda r: r["bands"][0].update(k=-1), lambda r: r["bands"][0]["ops"].append([9, 0]),
                   lambda r: r["bands"][0]["ops"].append([3, 0, 1]), lambda r: r["bands"][0]["points"].append([0, 1]),
                   lambda r: r["tree"].append(-1)):
        broken = copy.deepcopy(raw)
        change(broken)
        with pytest.raises(mirror.BadDocument):
            mirror.validate_raw(broken)


def test_fixtures_agree_with_their_records():
    # Fails if a fixture's raw drifts from the record its prices and node counts come from.
    for name in ("ref_mixed", "anneal_free_min_qt", "narrow_live_min_t"):
        rec = fixture(name)
        stats = mirror.check_raw(rec["raw"])
        assert stats["admissible"], name
        assert (stats["nodes"], stats["depth"]) == (rec["recorded"]["nodes"], rec["recorded"]["depth"]), name
    assert fixture("ref_mixed")["raw"] == starter.EXAMPLES["mixed"]()


# ---------------------------------------------------------------- shape


def test_shape_of_the_shipped_tree_shows_its_mixed_arity():
    assert shape.summary_raw(starter.EXAMPLES["mixed"]()) == {
        "nodes": 3, "mixed_arity_nodes": 1, "mixed_kind_nodes": 2, "k_by_depth": [[3], [3, 2]]}


def test_shape_of_the_recorded_trees():
    anneal = shape.summary_raw(fixture("anneal_free_min_qt")["raw"])
    assert (anneal["nodes"], anneal["mixed_arity_nodes"], anneal["k_by_depth"]) == (149, 1, [[8], [5, 4], [3]])
    uniform = shape.summary_raw(fixture("narrow_live_min_t")["raw"])
    assert (uniform["nodes"], uniform["mixed_arity_nodes"], uniform["k_by_depth"]) == (151, 0, [[8], [5], [3]])
    assert shape.line(anneal) == "mixed-k nodes 1/149; k by depth 8 | 5,4 | 3"


def test_shared_subtrees_count_every_occurrence():
    child = ("node", 1, ["leaf"] * 3)
    tree = ("node", 0, [child, child, ("node", 0, ["leaf"] * 5), "leaf", "bands"])
    assert shape.summary(tree, [3, 2]) == {"nodes": 4, "mixed_arity_nodes": 1, "mixed_kind_nodes": 1,
                                           "k_by_depth": [[3], [3, 2]]}


# ---------------------------------------------------------------- starter and the source gate

GOOD = starter.template(starter.EXAMPLES["mixed"]())


def refusal(text):
    with pytest.raises(ValueError) as caught:
        policy_source.validate(text)
    return str(caught.value)


def test_every_starter_example_passes_the_source_gate():
    for name, build in starter.EXAMPLES.items():
        source = starter.template(build())
        assert policy_source.is_tree_source(source), name
        policy_source.validate(source)


def test_the_template_text():
    assert ("def tree : ShorLoweringTree :=\n  .node 0 5 ![.bands, .node 1 3 ![.bands, .leaf, .bands], "
            ".bands, .leaf, .node 0 5 ![.bands, .bands, .bands, .bands, .bands]]") in GOOD
    assert "bands := [(40, band0), (14, band1)]\n  sorted := by decide\n  widthRule := .exact" in GOOD
    assert "Point.int (-2)" in GOOD and "valid_ops.addScaled 0 1 true 1" in GOOD
    assert "negation := .scratch" not in GOOD


def test_tree_tokens_and_shape_rules():
    # Fails if `policy_source.validate_tree` drops a rule.
    for token in ("_root_", "private", "local", "scoped", "mutual"):
        assert "outside the tree source rules" in refusal(GOOD.replace("def tree", f"theorem bad : True := by {token}\n\ndef tree"))
    for token in ("native_decide", "sorry", "axiom", "set_option", "instance", "implemented_by"):
        assert "outside the policy source rules" in refusal(GOOD.replace("def tree", f"theorem bad : True := by {token}\n\ndef tree"))
    assert "attributes" in refusal(GOOD.replace("def tree", "@[simp] theorem t : True := trivial\n\ndef tree"))
    assert "#" in refusal(GOOD.replace("def tree", "#eval 1\n\ndef tree"))
    assert "imports only" in refusal("import Mathlib\n" + GOOD)
    assert "imports ForShor.ShorVerification.Framework.Policy" in refusal(GOOD.replace("import ForShor.ShorVerification.Framework.Policy\n", ""))
    assert "after the header" in refusal(GOOD.replace("def tree", "import Mathlib\ndef tree"))
    escape = GOOD.replace("def tree", "namespace TreePolicyAudit\ndef expected := 0\nend TreePolicyAudit\n\ndef tree")
    assert "exactly one `namespace TreePolicySubmission`" in refusal(escape)
    assert "finish with one" in refusal(GOOD + "\ndef trailing := 1\n")
    assert "exactly one `def policy : ShorTreeSubmission`" in refusal(
        GOOD.replace("def policy : ShorTreeSubmission", "def policy : ShorPolicySubmission"))
    for decl in ("def policy.tree : ShorLoweringTree := .leaf", "theorem policy.wellFormed : True := trivial"):
        assert "stand in for a field" in refusal(GOOD.replace("def tree", decl + "\n\ndef tree", 1))
    policy_source.validate(GOOD.replace("def tree", "def policyTree := 0\n\ndef tree", 1))
    # A tree takes the selectors a policy takes, under the same source rules (`scripts/ci/policy_source.py`).
    for form in ("def submittedDesign : Shor.SubmissionDesign := { readout := .coherent }",
                 "def submittedDesign : Shor.SubmissionDesign := { readout := .semiclassical }",
                 "def submittedComparator : Shor.ComparatorChoice := .scratch"):
        policy_source.validate(GOOD.replace("def tree", form + "\n\ndef tree", 1))
    hybrid = GOOD.replace("import ForShor.ShorVerification.Framework.Policy\n", "import ForShor.ShorVerification.Framework.Policy\n"
                          f"import {policy_source.COMPARATOR_IMPORT}\n", 1).replace(
        "def tree", "def submittedComparator : Shor.ComparatorChoice := .hrsPPHybrid\n\ndef tree", 1)
    policy_source.validate(hybrid)
    assert "is not accepted as written" in refusal(GOOD.replace("def tree", "def submittedComparator := 0\n\ndef tree"))
    assert "is not accepted as written" in refusal(GOOD.replace(
        "def tree", "def submittedDesign : Shor.SubmissionDesign := { readout := .coherent }\n"
                    "def submittedDesign : Shor.SubmissionDesign := { readout := .semiclassical }\n\ndef tree"))
    assert "the flag-carry Step 3" in refusal(GOOD.replace(
        "def tree", "def submittedHybridStep3 : Shor.HybridStep3 := .flagCarry\n\ndef tree"))
    # The approximate-QFT driver: its framework is imported beside its declaration, and only there.
    with_import = GOOD.replace("import ForShor.ShorVerification.Framework.Policy\n",
                               "import ForShor.ShorVerification.Framework.Policy\n"
                               f"import {policy_source.AQFT_IMPORT}\n", 1)
    policy_source.validate(with_import.replace(
        "def tree", "def submittedAqftDriver : Shor.AqftDriver := { work := .arithmeticCT 85, dataCarry := .directCT 85 }"
                    "\n\ndef tree", 1))
    assert "imports " + policy_source.AQFT_IMPORT in refusal(with_import)
    assert policy_source.AQFT_REFUSAL in refusal(with_import.replace(
        "def tree", "def submittedAqftDriver : Shor.AqftDriver := default\n\ndef tree", 1))
    fewer = GOOD.replace("import ForShor.ShorVerification.Framework.ToomCookTable\n", "")
    policy_source.validate(fewer)


def test_tokens_in_comments_are_fine():
    ok = GOOD.replace("def tree", "-- sorry, no axiom here\n/- set_option /- nested -/ x -/\nabbrev Leaner := 1\n\ndef tree")
    policy_source.validate(ok)


def test_a_policy_file_is_not_a_tree_file():
    assert not policy_source.is_tree_source("namespace PolicySubmission\nend PolicySubmission\n")
    assert policy_source.is_tree_source("-- x\nnamespace TreePolicySubmission\n")
    assert not policy_source.is_tree_source("/- namespace TreePolicySubmission -/\nnamespace PolicySubmission\n")


# ---------------------------------------------------------------- the generated modules

RESOURCES = {"h": 0, "x": 7, "cnot": 100, "toffoli": 16, "rz": 32, "clean_anc": 1}


def document(raw=None, n=2048):
    raw = raw or starter.EXAMPLES["mixed"]()
    stats = mirror.check_raw(raw)
    return {"schema": DOCUMENT_SCHEMA, "raw": raw, "well_formed": stats["well_formed"], "nodes": stats["nodes"],
            "depth": stats["depth"],
            "prices": [{"n": n, "resources": dict(RESOURCES), "leaves": 45, "x_reserve": 40, "z_reserve": 48,
                        "qubits": 2 * n + 40 + 48 + 1, "plan": None, "workspace_ok": None, "materialized": None}]}


def test_document_shape():
    lean_modules.validate_document(document())

    def broken(change):
        doc = document()
        change(doc)
        with pytest.raises(mirror.BadDocument):
            lean_modules.validate_document(doc)

    broken(lambda d: d.update(schema="other"))
    broken(lambda d: d.update(extra=1))
    broken(lambda d: d["prices"][0].update(qubits=1))
    broken(lambda d: d["prices"][0]["resources"].pop("rz"))
    broken(lambda d: d["raw"]["bands"][0].update(threshold="40"))


def test_audit_module_binds_every_field():
    raw = document()["raw"]
    source = lean_modules.audit_source(raw)
    assert "theorem docBinding : _root_.Shor.TreeDoc.raw _root_.TreePolicySubmission.policy = expected" in source
    assert "tree := [2, 0, 5, 1, 2, 1, 3, 1, 0, 1, 1, 0, 2, 0, 5, 1, 1, 1, 1, 1]" in source
    assert "#print axioms TreePolicyAudit.docBinding" in source and "sorry" not in source
    for change in (lambda r: r["bands"][0].update(threshold=41), lambda r: r["bands"][1]["ops"].reverse(),
                   lambda r: r.update(exact_widths=False), lambda r: r["tree"].__setitem__(-1, 0)):
        other = copy.deepcopy(raw)
        change(other)
        assert lean_modules.audit_source(other) != source


def test_qubit_module_states_the_count_by_explicit_projections():
    source = lean_modules.qubits_source(2048, 117)
    assert "= 117 := by\n  decide +kernel" in source
    assert "= 4213 := by" in source
    assert "ShorTreeSubmission.tree TreePolicySubmission.policy" in source and "policy.tree" not in source
    with pytest.raises(ValueError):
        lean_modules.qubits_source(2048, -1)


# ---------------------------------------------------------------- board rules


def test_board_rules():
    board.check(starter.EXAMPLES["mixed"](), "pp")
    board.check(fixture("narrow_live_min_t")["raw"], "pp")
    with pytest.raises(board.BoardRefused, match="exact width"):
        board.check(dict(starter.EXAMPLES["mixed"](), exact_widths=False), "pp")
    with pytest.raises(board.BoardRefused, match="one-qubit negation"):
        board.check(dict(starter.EXAMPLES["mixed"](), scratch_negation=True), "full")
    with pytest.raises(board.BoardRefused, match="unknown board"):
        board.check(starter.EXAMPLES["mixed"](), "ptp")


def test_non_dyadic_points_pass_the_point_gate_and_are_recorded():
    """The boards' point gate admits a table on any point ForShor's kernel check admits; each band records its
    `pointRule`. Fails if the tree route refuses -3, 1/3, 3 or 5 again, or stops recording which bands left the STO path."""
    raw = fixture("anneal_free_min_qt")["raw"]
    bad = board.non_dyadic_points(raw)
    assert bad and all(any(f"= {p}" in item for p in ("-3", "1/3", "-1/3", "3", "5")) for item in bad)
    rules = board.check(raw, "pp")
    general = {int(item.split(",")[0].split()[1]) for item in bad}
    assert {r["band"] for r in rules if r["pointRule"] == "general-kernel"} == general
    assert all(r["pointRule"] == "dyadic-sto" for r in board.check(fixture("narrow_live_min_t")["raw"], "pp"))
    assert [mirror.dyadic([r, v]) for r, v in ((False, 0), (True, 0), (False, -8), (True, 4), (False, 3), (True, -3))] == \
        [True, True, True, True, False, False]


# ---------------------------------------------------------------- the stages, with a fake lake


class FakeLake:
    """Answers `build`, `exe` and `lean` as a ForShor checkout would, from a scripted document."""

    def __init__(self, tree: Path, doc: dict, *, build_rc=0, build_out="", audit_ok=True, qubits_ok=True,
                 axioms=("propext", "Classical.choice", "Quot.sound"), timeout_at=None, peaks=True):
        self.tree, self.doc, self.build_rc, self.build_out, self.peaks = tree, doc, build_rc, build_out, peaks
        self.audit_ok, self.qubits_ok, self.axioms, self.timeout_at = audit_ok, qubits_ok, axioms, timeout_at
        (tree / verify.SUBMISSION_DIR).mkdir(parents=True, exist_ok=True)
        self.calls = []

    def _rec(self, stage, rc, out="", err=""):
        self.calls.append(stage)
        # what `tree_route.guard.run` adds: the stage's peak memory (a scripted figure per call), as integers
        peaks = {"peakRssMiB": 1000 * len(self.calls), "peakSwapMiB": len(self.calls), "peakTotalMiB": 1000 * len(self.calls) + len(self.calls),
                 "peakProcesses": 3} if self.peaks else {}
        if stage == self.timeout_at:
            return {"returncode": None, "stdout": "", "stderr": "", "seconds": 1.0, **peaks}
        return {"returncode": rc, "stdout": out, "stderr": err, "seconds": 1.0, **peaks}

    def build(self, log):
        return self._rec("kernel", self.build_rc, self.build_out)

    def exe(self, args, log):
        return self._rec("document", 0, json.dumps(self.doc, separators=(",", ":")) + "\n")

    def lean(self, module, log):
        name = ("audit" if module == verify.AUDIT else "widths" if module == verify.WIDTHS
                else "full-qubits" if module == verify.FULL_QUBITS else "qubits")
        ok = self.audit_ok if name == "audit" else self.qubits_ok
        decls = {"audit": lean_modules.OBLIGATIONS, "widths": lean_modules.WIDTH_OBLIGATIONS,
                 "qubits": lean_modules.QUBIT_OBLIGATIONS, "full-qubits": lean_modules.FULL_QUBIT_OBLIGATIONS}[name]
        lines = [json.dumps({"severity": "information",
                             "data": f"'{d}' depends on axioms: [{', '.join(self.axioms)}]"}) for d in decls]
        if not ok:
            lines.append(json.dumps({"severity": "error", "pos": {"line": 9}, "data": "decide failed"}))
        return self._rec(name, 0 if ok else 1, "\n".join(lines))


def fake_pricer(raw, rules, deltas):
    return {"model": "tree-site/v2", "rule": "tree-overlay-v1", "n": rules["n"], "qubits": 2 * rules["n"] + 117,
            "leaf_calls": 45, "t_without_rotations": 100, "rotations": 10,
            "priced": [{"delta": d, "T": 1.0, "qubits": 2 * rules["n"] + 117} for d in deltas]}


def run(tmp_path, doc=None, source=None, summary=None, **lake):
    doc = doc or document()
    fake = FakeLake(tmp_path / "tree", doc, **lake)
    source = (source or starter.template(doc["raw"])).encode("utf-8")
    return verify.verify(source, forshor_tree=None, workdir=tmp_path / "work", lake=fake, pricer=fake_pricer,
                         full_extras=lambda raw: {4095: 416, 4096: 416}, **({"summary": summary} if summary is not None else {})), fake


SUMMARY_KEYS = ("summarySource", "summarySha256", "summaryBytes")


@pytest.mark.engine
def test_a_summary_rides_in_the_verification_record_as_data(tmp_path):
    """The publisher refuses a head commit that has a summary.tex when the record does not carry it (all three keys, the exact text): a tree
    that added one verified for 14 minutes and was then lost at publication."""
    import hashlib
    summary = "A one-page summary.\n\\immediate\\write18{touch CANARY} <script>\n"
    with_summary, _ = run(tmp_path / "a", summary=summary)
    assert with_summary["status"] == "success", with_summary
    data = summary.encode("utf-8")
    assert (with_summary["summarySource"], with_summary["summarySha256"], with_summary["summaryBytes"]) == (
        summary, hashlib.sha256(data).hexdigest(), len(data))
    plain, _ = run(tmp_path / "b")
    assert not any(key in plain for key in SUMMARY_KEYS), "no summary: none of the keys"
    assert plain["digest"] == with_summary["digest"], "the summary never changes the policy's digest"
    assert plain["leanSha256"] == with_summary["leanSha256"]


@pytest.mark.engine
def test_a_summary_that_breaks_a_rule_is_refused_before_any_lean(tmp_path):
    result, fake = run(tmp_path, summary="bad\x00text\n")
    assert (result["status"], result["phase"]) == ("refused", "summary") and fake.calls == []
    assert not any(key in result for key in SUMMARY_KEYS)


def test_the_command_line_reads_the_summary_file_and_refuses_a_bad_one(tmp_path):
    bad = tmp_path / "summary.tex"
    bad.write_bytes(b"a\x00")
    out = tmp_path / "out.json"
    code = verify.main(["--lean-policy", str(tmp_path / "Policy.lean"), "--forshor-tree", str(tmp_path / "none"),
                        "--workdir", str(tmp_path / "w"), "--summary", str(bad), "--out", str(out)])
    result = json.loads(out.read_text())
    assert code == verify.EXIT["refused"] and result["refused"] and result["stage"] == "summary" and not result["verified"]


@pytest.mark.engine
def test_a_well_formed_mixed_tree_is_verified_with_its_proved_qubit_count(tmp_path):
    result, fake = run(tmp_path)
    assert result["status"] == "success", result
    assert fake.calls == ["kernel", "document", "audit", "qubits", "widths", "full-qubits"]
    assert result["claim"]["qubits"] == 4213 and result["claim"]["qubitsProved"]
    assert result["qubitsProof"]["extra"] == 117
    # the full board's balanced circuit, proved for both exponent widths
    full = (tmp_path / "tree" / verify.FULL_QUBITS).read_text()
    assert result["fullQubitsProof"]["extra"] == 416 and full.count("= 416 := by") == 2
    assert "TreeReferenceBalancedPeakIs" in full and "peakAt4096 peakAt4095" in full
    assert result["shape"]["mixed_arity_nodes"] == 1
    assert result["publishable"] is False and result["route"] == "tree"
    assert (tmp_path / "tree" / verify.QUBITS).read_text().count("= 117 := by") == 1
    assert result["digest"] == verify.digest_of(document()["raw"])


@pytest.mark.engine
def test_stages_refuse_or_withhold_at_the_stage_that_fails(tmp_path):
    # Fails if a stage's failure is reported under another stage or status.
    assert run(tmp_path / "a", source="namespace PolicySubmission\n")[0]["phase"] == "source"
    kernel = run(tmp_path / "b", build_rc=1, build_out="error: wellFormed: decide failed")[0]
    assert (kernel["status"], kernel["phase"]) == ("refused", "kernel")
    audit = run(tmp_path / "c", audit_ok=False)[0]
    assert (audit["status"], audit["phase"]) == ("unverified", "audit")
    qubits = run(tmp_path / "d", qubits_ok=False)[0]
    assert (qubits["status"], qubits["phase"]) == ("refused", "qubits")   # Option R: a kernel that did not confirm the count (no Lean limit) is a verdict
    split = verify.verify(starter.template(document()["raw"]).encode(), forshor_tree=None, workdir=tmp_path / "e" / "w",
                          lake=FakeLake(tmp_path / "e" / "tree", document()), pricer=fake_pricer,
                          full_extras=lambda raw: {4095: 416, 4096: 417})
    assert (split["status"], split["phase"], split["check"]) == ("tool-failure", "full-qubits", "verification")     # two checkers disagree: not a limit
    assert verify.DETERMINISTIC_NOTE in split["detail"]
    slow = run(tmp_path / "e", timeout_at="kernel")[0]
    assert (slow["status"], slow["phase"]) == ("unverified", "kernel") and "time limit" in slow["detail"]
    assert slow["check"] == "timeout"                       # a resource stop names its limit; the stage stays in `phase`
    axioms = run(tmp_path / "f", axioms=("propext", "sorryAx"))[0]
    assert (axioms["status"], axioms["phase"]) == ("refused", "axioms")


@pytest.mark.parametrize("code,output", [(137, ""), (-9, ""),
                                         (1, "error: Lean exited with code 137\nerror: build failed")])   # real `lake build`: exit 1 and this line
def test_a_kernel_stage_killed_by_the_out_of_memory_killer_is_a_memory_stop_not_a_refusal(tmp_path, code, output):
    """The runner's OOM killer takes `lean` under `lake build`; real Lake does not forward the code: it logs `error: Lean exited with code 137` and exits 1.
    That was `refused kernel`, a verdict on the tree."""
    result = run(tmp_path, build_rc=code, build_out=output)[0]
    assert (result["status"], result["phase"], result["check"]) == ("unverified", "kernel", "memory")
    assert "memory limit" in result["detail"] and "out-of-memory killer" in result["detail"]


def test_a_failed_proof_is_still_a_refusal_and_names_no_limit(tmp_path):
    for rc, text in ((1, "error: wellFormed: decide failed"), (2, "error: wellFormed: decide failed"), (-11, "error: wellFormed: decide failed"),
                     (1, "error: Lean exited with code 1"),                              # another child code
                     (1, "note: error: Lean exited with code 137"),                       # not at a line start
                     (0, "error: Lean exited with code 137")):                            # a build that succeeded is not read from its text
        result = run(tmp_path / f"{rc}-{len(text)}", build_rc=rc, build_out=text)[0]
        if rc:
            assert (result["status"], result["phase"]) == ("refused", "kernel") and "check" not in result, (rc, text)


def test_the_command_line_summary_carries_the_limit_check_only_when_there_is_one(tmp_path, monkeypatch):
    for check in ("memory", None):
        result = {"status": "unverified", "phase": "kernel", "detail": "d", **({"check": check} if check else {})}
        monkeypatch.setattr(verify, "verify", lambda *a, **k: result)
        (tmp_path / "Policy.lean").write_text("x")
        out = tmp_path / f"out-{check}.json"
        verify.main(["--lean-policy", str(tmp_path / "Policy.lean"), "--forshor-tree", str(tmp_path), "--workdir", str(tmp_path / "w"), "--out", str(out)])
        assert json.loads(out.read_text()).get("check") == check


@pytest.mark.engine
def test_a_verification_record_carries_each_stage_s_peak_memory_and_nothing_else_changes(tmp_path):
    """`telemetry` is data for the runner and cap decisions: the six stages' peaks, the two caps. It is in no digest and no verdict: a run with other
    peaks, or with a lake that reports none, gives the same record in every other key."""
    measured, _ = run(tmp_path / "a")
    assert measured["status"] == "success", measured
    t = measured["telemetry"]
    assert (t["capMiB"], t["leanMemoryMiB"]) == (None, verify.MEMORY_MB) == (None, 16384)       # no guard cap by default: reported as null
    assert list(t["stages"]) == ["kernel", "document", "audit", "qubits", "widths", "full-qubits"]
    assert t["stages"]["kernel"] == {"peakRssMiB": 1000, "peakSwapMiB": 1, "peakTotalMiB": 1001, "peakProcesses": 3}
    assert all(isinstance(v, int) for stage in t["stages"].values() for v in stage.values())
    unmeasured = verify.verify(starter.template(document()["raw"]).encode(), forshor_tree=None, workdir=tmp_path / "w",
                               lake=FakeLake(tmp_path / "b" / "tree", document(), peaks=False), pricer=fake_pricer,
                               full_extras=lambda raw: {4095: 416, 4096: 416})
    assert unmeasured["status"] == "success" and set(unmeasured["telemetry"]["stages"]) == set(t["stages"])
    assert all(stage == {} for stage in unmeasured["telemetry"]["stages"].values())

    def without_clock_and_telemetry(record):
        return {k: v for k, v in record.items() if k not in ("telemetry", "createdAt", "seconds")}
    assert without_clock_and_telemetry(measured) == without_clock_and_telemetry(unmeasured)
    assert measured["digest"] == unmeasured["digest"] == verify.digest_of(measured["printed"]["raw"])


@pytest.mark.engine
def test_a_stopped_run_names_peak_memory_in_its_detail(tmp_path):
    result = verify.verify(starter.template(document()["raw"]).encode(), forshor_tree=None, workdir=tmp_path / "w",
                           lake=FakeLake(tmp_path / "t", document(), timeout_at="full-qubits"), pricer=fake_pricer,
                           full_extras=lambda raw: {4095: 416, 4096: 416}, timeout=2400)
    assert ("Lean seconds by stage: kernel 1, document 1, audit 1, qubits 1, widths 1, full-qubits 1; "
            "peak memory MiB by stage (resident + swapped): kernel 1001, document 2002, audit 3003, qubits 4004, widths 5005, full-qubits 6006; ") in result["detail"]
    assert "of the 2400 s budget" in result["detail"]
    nothing = run(tmp_path / "n", build_rc=1, build_out="error: wellFormed: decide failed")[0]
    assert "peak memory MiB by stage (resident + swapped): kernel 1001;" in nothing["detail"]
    quiet = run(tmp_path / "q", build_rc=1, build_out="error: x", peaks=False)[0]                 # a lake that reports no peaks adds no sentence
    assert "peak memory" not in quiet["detail"] and "Lean seconds by stage: kernel 1;" in quiet["detail"]
    assert result["telemetry"]["stages"]["kernel"]["peakTotalMiB"] == 1001                           # also on a stop


def test_a_stop_before_any_lean_has_an_empty_telemetry_and_no_memory_sentence(tmp_path):
    result = run(tmp_path, source="namespace PolicySubmission\n")[0]
    assert result["telemetry"]["stages"] == {} and "peak memory" not in result["detail"]


def test_a_printed_document_the_mirror_disagrees_with_is_a_deterministic_tool_failure(tmp_path):
    """Two checkers disagreeing about the same bytes is no verdict on the policy and no retry changes it: it is labelled so (a limit stop stays
    `unverified`)."""
    doc = document()
    doc["nodes"] = 4
    result = run(tmp_path, doc=doc)[0]
    assert (result["status"], result["phase"], result["check"]) == ("tool-failure", "mirror", "verification")
    assert result["detail"].count(verify.DETERMINISTIC_NOTE) == 1 and "Lean seconds by stage" in result["detail"]
    assert verify.EXIT[result["status"]] == 2


@pytest.mark.engine
def test_the_other_deterministic_stops_say_so_too(tmp_path):
    """Negative extra (the price claims fewer qubits than the operands) and a missing Lean-model price at the board width."""
    def cheap(raw, rules, deltas):
        return {**fake_pricer(raw, rules, deltas), "qubits": 2 * rules["n"] - 1}
    negative = verify.verify(starter.template(document()["raw"]).encode(), forshor_tree=None, workdir=tmp_path / "a" / "w",
                             lake=FakeLake(tmp_path / "a" / "t", document()), pricer=cheap, full_extras=lambda raw: {4095: 416, 4096: 416})
    assert (negative["status"], negative["phase"], negative["check"]) == ("tool-failure", "qubits", "verification")
    assert verify.DETERMINISTIC_NOTE in negative["detail"]
    other_width = document(n=1024)
    noprice = run(tmp_path / "b", doc=other_width)[0]
    assert (noprice["status"], noprice["phase"], noprice["check"]) == ("tool-failure", "price", "verification")
    assert verify.DETERMINISTIC_NOTE in noprice["detail"]


def test_limit_stops_and_verdicts_keep_their_status_and_carry_no_retry_note(tmp_path):
    """Controls: a limit is still `unverified` (only a limit change helps), a kernel error is still a `refused` verdict; neither is a
    deterministic tool failure."""
    slow = run(tmp_path / "a", timeout_at="audit")[0]
    assert (slow["status"], slow["phase"]) == ("unverified", "audit") and "[deterministic:" not in slow["detail"]
    refused = run(tmp_path / "b", build_rc=1, build_out="error: wellFormed: decide failed")[0]
    assert refused["status"] == "refused" and "check" not in refused and "[deterministic:" not in refused["detail"]


def test_a_kernel_that_did_not_confirm_a_proof_is_a_verdict_unless_lean_hit_one_of_its_limits():
    """D7: `unverified` is a limit (no verdict, "could not complete"); a generated proof the kernel does not accept is a verdict (`refused`, a rejection).
    Lean's own recursion, heartbeat and stack limits stay `unverified`. Fails if the three `did not confirm` stops go back to `unverified`."""
    genuine = {"stdout": "", "stderr": "error: tactic 'decide' proved that the proposition is false", "returncode": 1}
    for text in ("maximum recursion depth has been reached", "(deterministic) timeout at `whnf`, maximum number of heartbeats (200000) has been reached",
                 "Stack overflow detected. Aborting."):
        limited = {"stdout": "", "stderr": f"error: {text}", "returncode": 1}
        stop = verify._not_confirmed("widths", "the kernel did not confirm the widths the price uses: ", limited)
        assert (stop.status, stop.stage, stop.check, stop.deterministic) == ("unverified", "widths", None, False), text
    for stage in ("qubits", "widths", "full-qubits"):
        stop = verify._not_confirmed(stage, "the kernel did not confirm the claim: ", genuine)
        assert (stop.status, stop.stage, stop.check) == ("refused", stage, None)
        assert stop.detail.startswith("the kernel did not confirm the claim: error: tactic 'decide'")
        assert verify.EXIT[stop.status] == 1


def test_a_recursion_error_or_any_exception_is_a_tool_failure_named_verification(tmp_path, monkeypatch):
    doc = document()

    def deep(raw):
        raise RecursionError("maximum recursion depth exceeded")
    monkeypatch.setattr(mirror, "check_raw", deep)
    result = run(tmp_path / "a", doc=doc)[0]
    assert (result["status"], result["phase"], result["check"]) == ("tool-failure", "toolchain", "verification")
    assert result["detail"].startswith("RecursionError: maximum recursion depth exceeded") and verify.DETERMINISTIC_NOTE in result["detail"]

    def broken(raw):
        raise OSError("disk full")
    monkeypatch.setattr(mirror, "check_raw", broken)
    result = run(tmp_path / "b", doc=doc)[0]
    assert (result["status"], result["check"]) == ("tool-failure", "verification")
    assert "OSError: disk full" in result["detail"] and verify.DETERMINISTIC_NOTE not in result["detail"], "a transient fault may be retried"


def test_a_deterministic_stops_note_always_fits_the_900_characters_a_check_keeps():
    """`policy_verifier.tree_stop_check` keeps the first DETAIL_CHARS (900) of a stop's detail, and the notifier and the CLI tell a deterministic stop from a
    retryable tool failure by the note inside it. Every `Stop(..., deterministic=True)` in verify.py, the RecursionError handler, and the longest stage
    suffix `finish` can append must therefore end inside the budget; this fails when a future deterministic stop gets a long message (the stops today
    end at about 580 characters; the longest, the peak-extras stop, with two 5-digit extras). Each formatted value counts as 60 characters."""
    import ast
    from scripts import policy_verifier
    budget = policy_verifier.DETAIL_CHARS
    tree = ast.parse(Path(verify.__file__).read_text(encoding="utf-8"))

    def size(node) -> int:
        if isinstance(node, ast.Constant):
            return len(str(node.value))
        if isinstance(node, ast.JoinedStr):
            return sum(size(part) if isinstance(part, ast.Constant) else 60 for part in node.values)
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            return size(node.left) + size(node.right)
        raise AssertionError(f"a deterministic stop's detail must be a literal, an f-string or a sum of them (line {node.lineno}); measure it by hand")

    sites = [size(call.args[2]) for call in ast.walk(tree) if isinstance(call, ast.Call) and getattr(call.func, "id", None) == "Stop"
             and any(k.arg == "deterministic" and getattr(k.value, "value", None) is True for k in call.keywords)]
    assert len(sites) == 4, "mirror, price, negative extra, peak extras: a new deterministic stop must be listed here with its length"
    worst = {name: {"peakTotalMiB": 99_999_999} for name in ("kernel", "document", "audit", "qubits", "widths", "full-qubits")}
    suffix = len(verify.budget_note({name: 2399.99 for name in worst}, worst, 86_400, 86_400))
    recursion = len("RecursionError: ") + 200                       # CPython's own message is about 50 characters
    for detail in sites + [recursion]:
        assert detail + len(verify.DETERMINISTIC_NOTE) + suffix <= budget, (detail, len(verify.DETERMINISTIC_NOTE), suffix, budget)


def test_the_command_line_result_carries_the_check(tmp_path, monkeypatch):
    stopped = {"status": "tool-failure", "phase": "mirror", "detail": "d", "check": "verification"}
    monkeypatch.setattr(verify, "verify", lambda *a, **k: stopped)
    source, out = tmp_path / "Policy.lean", tmp_path / "out.json"
    source.write_bytes(b"x")
    code = verify.main(["--lean-policy", str(source), "--forshor-tree", str(tmp_path), "--workdir", str(tmp_path / "w"), "--out", str(out)])
    written = json.loads(out.read_text())
    assert code == verify.EXIT["tool-failure"] and written["check"] == "verification" and written["status"] == "tool-failure" and not written["verified"]
    monkeypatch.setattr(verify, "verify", lambda *a, **k: {"status": "refused", "phase": "kernel", "detail": "d"})
    verify.main(["--lean-policy", str(source), "--forshor-tree", str(tmp_path), "--workdir", str(tmp_path / "w"), "--out", str(out)])
    assert "check" not in json.loads(out.read_text()), "no check key unless the stop carries one: older consumers see the old shape"


@pytest.mark.engine
def test_a_non_dyadic_tree_is_verified_with_its_point_rule(tmp_path):
    raw = fixture("anneal_free_min_qt")["raw"]
    result = run(tmp_path, doc=document(raw))[0]
    assert result["status"] == "success", result
    assert result["claim"]["pointRule"] == "general-kernel" and result["claim"]["qubitsProved"]


# ---------------------------------------------------------------- dispatch and the archive


def test_the_policy_verifier_dispatches_trees_to_the_tree_route():
    sys.path.insert(0, str(REPO / "scripts"))
    import policy_verifier
    assert policy_verifier.is_policy_file(GOOD) and policy_verifier.is_tree_file(GOOD)
    assert not policy_verifier.is_tree_file("namespace PolicySubmission\n")


def test_the_archive_records_the_route_only_for_trees():
    import archive_policy as ap
    assert ap.entry_route({}) == "policy"
    ap.check_entry({"route": "tree"})
    with pytest.raises(ap.ArchiveRefused):
        ap.check_entry({"route": "policy"})          # the default is recorded as no key
    ap.check_entry({"route": "tree", "readout": "semiclassical"})     # a tree records the axes a policy does


def test_the_starter_pack_writer_is_the_routes_writer():
    """`evaluation/starter/pack/harness/tree_to_template.py` is a standalone copy for participants. Fails if the two drift."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("tree_to_template", EVALUATION / "starter/pack/harness/tree_to_template.py")
    harness = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(harness)
    for name, build in starter.EXAMPLES.items():
        assert harness.template(build()) == starter.template(build()), name
    assert harness.template(fixture("narrow_live_min_t")["raw"]) == starter.template(fixture("narrow_live_min_t")["raw"])


def test_the_starter_pack_template_is_a_tree_with_siblings_of_different_arity():
    shipped = (EVALUATION / "starter/pack/templates/tree.Policy.lean").read_text(encoding="utf-8")
    policy_source.validate(shipped)
    assert ".node 0 5 ![.bands, .node 1 3 ![.bands, .leaf, .bands], .bands, .leaf, .node 0 5 ![" in shipped


def test_the_widths_module_raises_the_recursion_limit_for_its_one_rewrite():
    """A width code of a few hundred entries (a 15 x 9 x 5 tree has about 3,000) overruns Lean's default recursion limit in
    `rw [← widthsAt]` ("maximum recursion depth has been reached", PRs 228 and 239); the limit is raised on that theorem only,
    and the text generated before the change is still reproducible for records verified with it."""
    code = [2, 0, 3, 2048, 2048, 700, 5] + [0, 700, 700] * 3000
    new, old = lean_modules.widths_source(2048, code), lean_modules.widths_source(2048, code, legacy=True)
    depth = lean_modules.WIDTHS_REC_DEPTH
    assert new.count("maxRecDepth") == 1 and "maxRecDepth" not in old
    assert f"{depth}/-- **The widths**" in new and new.replace(depth, "") == old
    # `set_option ... in` goes BEFORE the docstring: after it Lean stops at "unexpected token 'set_option'; expected 'lemma'"
    # (found by the first real-Lean run of the tree route after the change). Each docstring is followed by its declaration.
    assert "-/\nset_option" not in new and "-/\n" + depth not in new
    assert new.index("theorem widthsAt") < new.index(depth) < new.index("theorem widths :")
    assert depth.strip() == "set_option maxRecDepth 100000 in"
    assert lean_modules.widths_source(2048, code) == new            # the default is the new text


@pytest.mark.engine
def test_a_stopped_run_reports_where_its_lean_seconds_went(tmp_path):
    """Every Lean stage draws on one budget (POLICY_STAGE_TIMEOUT), and a run that ran out of it said only "time limit reached"
    (the 900 s failures of PRs 218-233). A stopped run's detail now lists the seconds of each stage that ran and the budget; a
    successful run's detail is untouched."""
    result = verify.verify(starter.template(document()["raw"]).encode(), forshor_tree=None, workdir=tmp_path / "w",
                           lake=FakeLake(tmp_path / "t", document(), timeout_at="full-qubits"), pricer=fake_pricer,
                           full_extras=lambda raw: {4095: 416, 4096: 416}, timeout=2400)
    assert (result["status"], result["phase"]) == ("unverified", "full-qubits")
    assert result["check"] == "timeout"
    assert "time limit reached while proving the full board's qubit count" in result["detail"]
    assert "Lean seconds by stage: kernel 1, document 1, audit 1, qubits 1, widths 1, full-qubits 1;" in result["detail"]
    assert "of the 2400 s budget" in result["detail"]
    early = run(tmp_path / "b", build_rc=1, build_out="error: wellFormed: decide failed")[0]
    assert "Lean seconds by stage: kernel 1;" in early["detail"]
    assert "Lean seconds" not in run(tmp_path / "c", source="namespace PolicySubmission\n")[0]["detail"]   # nothing ran


@pytest.mark.engine
def test_a_deep_tree_the_kernel_accepted_verifies_in_the_stages(tmp_path):
    """A chain of 1,100 levels ended in `tool-failure toolchain: RecursionError` after the three real Lean stages (about 53 s on CI). The width
    recursions are bounded by the shrinking width, not by the syntactic depth, so with the readers iterative a 20,000-level chain passes
    every Python stage (real `width_code`, scripted lake and pricer)."""
    for depth in (1100, 20000):
        raw = _chain(depth)
        short = starter.template(starter.EXAMPLES["mixed"]())     # the starter writer recurses too (participant side, out of scope); verify only hashes the source
        result, fake = run(tmp_path / str(depth), doc=document(raw), source=short)
        assert result["status"] == "success", (depth, result["status"], result["detail"])
        assert fake.calls == ["kernel", "document", "audit", "qubits", "widths", "full-qubits"]
        assert result["mirror"]["nodes"] == depth and result["shape"]["nodes"] == depth
