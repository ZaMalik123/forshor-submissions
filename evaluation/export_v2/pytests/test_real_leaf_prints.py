"""The PhaseProduct leaf's REAL ForShor prints (`data/leaf_prints`, printed by the ForShor build that adds the
`submittedPhaseLeaf` declaration; MANIFEST.json holds each print's and template's sha256) through the real verification and publication: every print ForShor accepted
binds and publishes, on both boards, with the price its declaration names (the tree's `S-H-cma25` on the
PhaseProduct board too: its grid spans G in [0, n + 64], so the widest leaf's guard is interior).

WHAT IS REAL: the printed documents, byte for byte, and the templates ForShor built them from. ONE EDIT to each template:
the print harness imports the primitive, full-run and comparator frameworks into every template; the shipped source gate
admits a framework import only beside the selector that needs it (a rule that predates the leaf), so each submission's
source here is its template without the imports of the selectors it does not declare. Imports do not change what ForShor
prints. STOOD IN FOR: ForShor's build (it prints the recorded document), the STO mirror, the catalyst synthesiser
(recorded words) and the publisher's endpoint, as in `test_phase_leaf_publication`.

THE REFUSED TEMPLATES (`MANIFEST.json` `refusals`: the build refused them, so they print nothing, and each is kept with
the rule Lean names) are refused here before any build, by the source gate or the intake, under Lean's class: catalyticB2
in either spelling beside an explicit Ross-Selinger step, a `step4` field beside the hybrid with a leaf, a full-run
design beside a leaf on the coherent readout, and adaptiveB3 beside a global method.

NOT COVERED BY A PRINT (grafted documents in `test_full_leaf_overlay` / `test_full_leaf_publication` keep these cases): a
rotations or cma leaf on the coherent reference readout, a leaf with a QFT design or a family method, catalytic or
method step overrides, the hybrid's cut, flag-carry and catalytic-family exports, and a tree beside the hybrid.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import re
from pathlib import Path

import pytest

import test_phase_leaf_publication as LP
from test_hybrid_publication import ctx, publisher  # noqa: F401  (fixtures)
from test_full_leaf_overlay import site_shape_ok

from export_v2 import full_leaf_overlay as fl, mapping, phase_leaf as L

pytestmark = pytest.mark.slow
PRINTS = Path(__file__).parent / "data" / "leaf_prints"
MANIFEST = json.loads((PRINTS / "MANIFEST.json").read_text())
POLICY = sorted(k.split("/", 1)[1] for k in MANIFEST["prints"] if k.startswith("policy/"))
REFUSED = sorted(k.split("/", 1)[1] for k in MANIFEST["refusals"])
TREE = sorted(k.split("/", 1)[1] for k in MANIFEST["prints"] if k.startswith("tree/"))
#: An import the source gate admits only beside its selector.
SELECTOR_IMPORTS = {"ForShor.ShorVerification.Framework.PrimitiveSynthesis": "submittedPrimitive",
                    "ForShor.ShorVerification.Framework.FullRunDesign": "submittedFullRunDesign",
                    "ForShor.ShorVerification.Framework.ComparatorChoice": "submittedComparator"}


def load(kind, name):
    raw = gzip.decompress((PRINTS / kind / f"{name}.json.gz").read_bytes())
    src = gzip.decompress((PRINTS / kind / f"{name}.Template.lean.gz").read_bytes())
    want = MANIFEST["prints"][f"{kind}/{name}"]
    assert (hashlib.sha256(raw).hexdigest(), hashlib.sha256(src).hexdigest()) == (want["json"], want["template"])
    return json.loads(raw), src.decode()


def submission_source(template: str, kind: str = "policy") -> str:
    """The template without the framework imports of selectors it does not declare (the one edit, see the header)."""
    from scripts.ci.policy_source import strip_lean_comments
    code = strip_lean_comments(template)
    lines = []
    for line in template.split("\n"):
        m = re.fullmatch(r"import (\S+)", line)
        if m and m[1] in SELECTOR_IMPORTS:
            needs = [SELECTOR_IMPORTS[m[1]]]
            if not any(re.search(rf"^def {n}\b", code, re.M) for n in needs):
                continue
        lines.append(line)
    return "\n".join(lines)


def check_request(name, doc, request):
    """The request's panels against what the print declares."""
    leaf = L.printed_leaf(doc)
    full = [p for p in request["priced"] if p["board"] == "full"]
    pp = [p for p in request["priced"] if p["board"] == "pp"]
    hybrid = "submitted_comparator" in doc
    if leaf is not None:
        assert {p["delta"] for p in request["priced"]} == {mapping.DESIGN_DELTA}        # rows at 1e-2 only
        for p in pp:
            assert mapping.leaf_declaration_of(p["panel"]["leaf"]) == leaf.label()
        (f,) = full
        block = f["panel"]["fullRun"]["leaf"]
        assert block["rule"].startswith(fl.RULE) and mapping.leaf_declaration_of(block) == leaf.label()
        assert f["row"]["T"] == block["rankedT"] and f["row"]["qubits"] == block.get("qubits", f["row"]["qubits"])
        assert (f["row"].get("tKind") == "expected") == (block["tKind"] == "expected")
        assert fl.ledger_holds(block) and site_shape_ok(block), name
        assert ("hybrid_site4Low" in block["sites"]) == hybrid                                   # the hybrid's Step 4
        if "+s2rs" in name:                                                                       # explicit RS step
            assert "step2" not in block["sites"] and "step1" in block["sites"]
        if "+syn" in name:                                                                        # global: non-leaf
            assert any(t["scope"] == "run:other-rotations" for t in block["params"]["terms"])
        if leaf.form == "cma" and hybrid:                                                         # bound or exact
            assert {s["angle"] for s in block["sites"].values()} == {"exact", "worst-case-bound"}
        return block
    for f in full:
        fr = f["panel"]["fullRun"]
        assert "leaf" not in fr
        if "submitted_primitive" in doc:
            assert fr["primitive"]["primitive"] == "catalyticB2"
            if "+syn" in name and f["delta"] == mapping.DESIGN_DELTA:                             # the lift
                assert fr["synthesis"]["design"]["global"] == "fallback" and f["row"]["tKind"] == "expected"
                assert {t["scope"] for t in fr["expected"]["terms"]} == {"run:other-rotations", "catalyst:preparation"}
        else:
            assert "primitive" not in fr
    return None


@pytest.mark.parametrize("name", POLICY)
def test_every_real_policy_print_binds_and_publishes(ctx, publisher, monkeypatch, tmp_path, name):  # noqa: F811
    """Fails if a print ForShor accepted is refused by the verifier or the publisher, or published at another price than
    its declaration names."""
    doc, template = load("policy", name)
    v, request, archive = LP.published(ctx, publisher, monkeypatch, tmp_path, doc, submission_source(template).encode(),
                                       True)
    leaf = L.printed_leaf(doc)
    assert ("leaf" in archive) == (leaf is not None)
    check_request(name, doc, request)
    LP.dump(f"print-policy-{name}", request)


@pytest.mark.parametrize("pair", [("S-X-uniform", "S-X-legacyB2"), ("C-X-uniform", "C-X-legacyB2"),
                                  ("S-X-uniform+syn", "S-X-legacyB2+syn"), ("S-H-uniform+syn", "S-H-legacyB2+syn"),
                                  ("C-H-uniform+syn", "C-H-legacyB2+syn")])
def test_the_uniform_prints_publish_what_the_legacy_prints_publish(ctx, publisher, monkeypatch, tmp_path, pair):  # noqa: F811
    """`.uniform` and `submittedPrimitive := .catalyticB2` print byte-identical documents and publish one request (the
    source digest aside)."""
    (u, ut), (b, bt) = load("policy", pair[0]), load("policy", pair[1])
    assert u == b
    _v, ur, _a = LP.published(ctx, publisher, monkeypatch, tmp_path / "u", u, submission_source(ut).encode(), True)
    _v, br, _a = LP.published(ctx, publisher, monkeypatch, tmp_path / "b", b, submission_source(bt).encode(), True)
    assert LP.without_source(ur) == LP.without_source(br)
    assert [(p["board"], p["delta"], p["row"]["T"]) for p in ur["priced"]] == \
        [(p["board"], p["delta"], p["row"]["T"]) for p in br["priced"]]


@pytest.mark.parametrize("name", REFUSED)
def test_every_template_the_build_refused_is_refused_before_the_build(ctx, monkeypatch, tmp_path, name):  # noqa: F811
    """Fails if a template ForShor's build refuses reaches the build here, or is refused under another class than
    Lean's (adaptiveB3 beside a method is the intake's `R:exclusive`, Lean's `exclusive`)."""
    import intake_v2
    from scripts.ci import policy_source
    entry = MANIFEST["refusals"][f"policy/{name}"]
    src = gzip.decompress((PRINTS / "policy" / f"{name}.Template.lean.gz").read_bytes())
    assert hashlib.sha256(src).hexdigest() == entry["template"]
    text = submission_source(src.decode())
    want = entry.get("class", "R:exclusive")
    try:
        policy_source.validate(text)
    except ValueError as error:
        assert want in str(error), str(error)
        return
    monkeypatch.setattr(intake_v2, "forshor_build", lambda *a, **kw: pytest.fail("a refused template reached the build"))
    with pytest.raises(intake_v2.Refused) as caught:
        intake_v2.verify_submission(None, lean_policy=text, login="tester", tree=tmp_path, workdir=tmp_path / "v",
                                    forshor_tree=tmp_path, qualify_readout=True,
                                    run_mirror_fn=lambda *a, **kw: {"record": {}}, log=lambda s: None)
    assert want in caught.value.reason, caught.value.reason


@pytest.mark.parametrize("name", TREE)
def test_every_real_tree_print_binds_and_publishes(monkeypatch, tmp_path, name):
    """The tree prints (the `mixed` tree) through the tree's own verification and publication."""
    from tree_route.tests.test_tree_publish import published as tree_published, record_for
    from tree_route.tests.test_tree_publication import catalyst_words
    catalyst_words(monkeypatch)                     # the certified synthesiser's words, stood in for as there
    doc, template = load("tree", name)
    v, model = record_for(tmp_path, doc["raw"], source=submission_source(template, "tree"), printed=doc)
    assert v["status"] == "success", v.get("detail")
    request, _archive = tree_published(v, model, monkeypatch)
    check_request(name, doc, request)
    LP.dump(f"print-tree-{name}", request)
