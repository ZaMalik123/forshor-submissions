"""The boards' point rule (`export_v2/point_rule.py`): a policy on dyadic points takes the STO mirror exactly as before; a
PhaseProduct policy with any other point takes the general path (ForShor's kernel check of the tables, STO's contract
without `validPoint?`, the exact-width threshold rule) and records `pointRule: "general-kernel"`.

Every test names the production change that would fail it."""
from __future__ import annotations

import copy
import gzip
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import pytest

EVALUATION = Path(__file__).resolve().parents[2]
ROOT = EVALUATION.parent
if str(EVALUATION) not in sys.path:
    sys.path.insert(0, str(EVALUATION))

from export_v2 import canon, evidence, point_rule as pr  # noqa: E402

DATA = Path(__file__).parent / "data"
NONDYADIC = json.loads((DATA / "nondyadic_tables.json").read_text())
SCALED_ADD = NONDYADIC["scaledAdd"]["policy"]
GOLDEN = json.loads((DATA / "golden.json").read_text())
MODEL = GOLDEN["model"]


def one_band(table, threshold=2048):
    return {"name": "one table", "mode": "PhaseProduct", "bands": [{"threshold": threshold, **table}]}


def harness_module():
    spec = importlib.util.spec_from_file_location("_cbp_for_test", ROOT / "scripts" / "check_banded_policy.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------- the rule itself

def test_valid_point_is_spec_validPoint_in_every_spelling():
    # Fails if the predicate drifts from Spec.lean `validPoint?` (0 or a signed power of two, on int z and on frac m).
    cases = {"0": True, "inf": True, "1": True, "-1": True, "8": True, "-1/16": True, "1/2": True,
             "3": False, "-3": False, "1/3": False, "-1/5": False, "5": False, "6": False, "12": False}
    for text, want in cases.items():
        p = pr.point_of(text)
        assert pr.valid_point(text) is want
        assert pr.valid_point(p) is want and pr.valid_point(list(p)) is want
        assert pr.valid_point({"kind": p[0], **({"z": p[1]} if p[0] == "int" else {"m": p[1]})}) is want
        assert pr.valid_point([p[0] == "frac", p[1]]) is want
    assert pr.normalize_point("1/1") == pr.normalize_point("1") == ("int", 1)
    assert pr.normalize_point("-1/1") == ("int", -1) and pr.normalize_point("inf") == ("frac", 0)


def test_every_dyadic_policy_takes_the_sto_path():
    # Fails if a policy the boards already admit is moved off the STO mirror: the starter examples, the checker's own
    # fixtures and every policy of the evidence archive are dyadic and keep their path, records and receipts.
    docs = [json.loads(p.read_text()) for p in sorted((ROOT / "policies").glob("*.json"))]
    docs += [json.loads(p.read_text()) for p in sorted((EVALUATION / "export_v2" / "evidence-archive").glob("*/*.policy.json"))]
    docs += [json.loads(p.read_text()) for p in sorted((EVALUATION / "starter" / "pack" / "examples").glob("*.policy.json"))
             if "bands" in json.loads(p.read_text()) and "point_order" in json.dumps(json.loads(p.read_text()))]
    assert len(docs) > 40
    for doc in docs:
        doc = doc.get("policy", doc)
        assert pr.policy_rule(doc) == pr.DYADIC
        assert not evidence._general_rule(doc)


def test_the_gate_names_each_band():
    gate = pr.point_gate(SCALED_ADD["bands"])
    assert [g["pointRule"] for g in gate] == [pr.GENERAL, pr.GENERAL, pr.DYADIC]
    assert pr.policy_rule(SCALED_ADD) == pr.GENERAL
    assert pr.non_dyadic_points(SCALED_ADD["bands"])[:2] == ["band 0, point 3 = 3", "band 0, point 4 = -3"]


# ---------------------------------------------------------------- the Python twin against the Lean mirror (dyadic tables)

def test_the_table_contract_agrees_with_the_lean_mirror_on_every_recorded_table():
    # Each one-band run of the STO mirror (`engine/data/table_sto_mirror`) records Lean's own `PolicyTable.check` per
    # band. Fails if the transcription of the five conjuncts (plus validPoint?) disagrees with Lean on any of them.
    n = 0
    for path in sorted((EVALUATION / "engine" / "data" / "table_sto_mirror").glob("*.json")):
        if path.name.endswith(".policy.json"):
            continue
        rec = json.loads(path.read_text())
        if "report" not in rec:
            continue
        pol = json.loads(path.with_name(path.name[:-5] + ".policy.json").read_text())
        for band, lean in zip(pol["bands"], rec["report"]["bands"]):
            ours = not pr.table_problems(pol["mode"], band["k"], band["point_order"], band["operations"]) \
                and all(pr.valid_point(p) for p in band["point_order"])
            assert ours == lean["check"], path.name
            n += 1
    assert n >= 50


def _exact_records():
    for path in sorted((EVALUATION / "export_v2" / "evidence-archive").glob("*/*.record.json")):
        yield path.name, json.loads(path.read_text()), json.loads(path.with_name(path.name.replace(".record.", ".policy.")).read_text())
    for path in sorted(DATA.glob("*.verification.json.gz")):
        v = json.loads(gzip.decompress(path.read_bytes()))
        yield path.name, v["envelope"]["record"], v["policy"]


def test_the_exact_ladder_and_threshold_rule_agree_with_the_kernel_on_every_recorded_policy():
    # Every accepted exact-width record of the STO mirror carries the kernel-proved exact ladder
    # (`exact_ladder_at_target`) and `chain_contracts_tight`. Fails if the general path's ladder or threshold rule moves
    # away from Tight.lean / Threshold.lean on any recorded PhaseProduct policy.
    n = 0
    for name, rec, pol in _exact_records():
        if pol["mode"] != "PhaseProduct" or rec.get("verdict") != "accepted" or rec.get("widths_rule") != "exact":
            continue
        n += 1
        assert all(not pr.table_problems(pol["mode"], b["k"], b["point_order"], b["operations"]) for b in pol["bands"]), name
        assert pr.exact_ladder(pol, rec["target_width"]) == rec["exact_ladder"], name
        assert pr.threshold_failure(pol, rec["target_width"]) is None, name
    assert n >= 20


def test_the_checkers_negative_controls_are_refused_by_the_twin():
    # docs/CHECKER.md: the Lean mirror rejects these. Fails if the twin admits one (the declared-ladder controls do not
    # apply: the boards never read a declared ladder).
    pol = json.loads((ROOT / "policies" / "faulty_point_order.json").read_text())
    assert any(pr.table_problems(pol["mode"], b["k"], b["point_order"], b["operations"]) for b in pol["bands"])
    for name in ("threshold_noshrink_pp", "threshold_degenerate_pp"):
        pol = json.loads((ROOT / "policies" / f"{name}.json").read_text())
        assert pr.threshold_failure(pol, 2048) is not None, name


def test_the_threshold_sentence_is_the_harness_sentence():
    # Fails if the general path's threshold refusal stops being the STO harness's sentence.
    cbp = harness_module()
    for f in ({"kind": "no_shrink", "band": 2, "threshold": 3, "k": 3, "width": 5, "child_width": 6},
              {"kind": "degenerate_limbs", "band": 1, "threshold": 1, "k": 6, "width": 4, "child_width": 9}):
        assert pr.threshold_reason(f, 2048) == cbp.threshold_reason(f, 2048)
    bad = copy.deepcopy(SCALED_ADD); bad["bands"][2]["threshold"] = 3
    doc = {"bands": [{"threshold": b["threshold"], "k": b["k"], "operations": b["operations"]} for b in bad["bands"]]}
    assert pr.threshold_failure(bad, 2048) == cbp.threshold_failure_py(doc, 2048)


# ---------------------------------------------------------------- the general path

def test_the_non_dyadic_tables_are_admitted():
    # Fails if a table ForShor's kernel admits (distinct points, ordered consumption, return to start) is refused for
    # its points.
    rec = pr.check_policy(SCALED_ADD, 2048)
    assert rec["verdict"] == "accepted" and rec["pointRule"] == pr.GENERAL
    assert rec["exact_ladder"] == [{"width": 2048, "k": 6}, {"width": 352, "k": 5}, {"width": 78, "k": 3}, {"width": 29, "k": None}]
    for table in NONDYADIC["annealed"]:
        assert pr.table_rule(table["point_order"]) == pr.GENERAL
        assert pr.check_policy(one_band(table), 2048)["verdict"] == "accepted"
    assert pr.check_policy(SCALED_ADD, 2048) == rec                   # a pure function: a publisher re-derives it


def test_the_tree_routes_gate_admits_raw_bands():
    # The tree route's printed bands: points [is_reciprocal, value], operations as codes.
    codes = {"shiftL": 0, "shiftR": 1, "negate": 2, "addScaled": 3, "phaseProduct": 4}

    def raw(b):
        pts = [[p[0] == "frac", p[1]] for p in map(pr.point_of, b["point_order"])]
        ops = [[3, o[1], o[2], int(o[3] == -1), o[4]] if o[0] == "addScaled" else [codes[o[0]], *o[1:]] for o in b["operations"]]
        return {"threshold": b["threshold"], "k": b["k"], "points": pts, "ops": ops}

    got = pr.admit_tables([raw(b) for b in SCALED_ADD["bands"]])
    assert got["admissible"] and got["pointRule"] == pr.GENERAL
    assert [b["pointRule"] for b in got["bands"]] == [pr.GENERAL, pr.GENERAL, pr.DYADIC]
    broken = [raw(b) for b in SCALED_ADD["bands"]]
    broken[0]["points"][4] = broken[0]["points"][3]
    assert not pr.admit_tables(broken)["admissible"]


@pytest.mark.parametrize("mutate,stage,phrase", [
    (lambda p: p["bands"][0]["point_order"].__setitem__(4, "3"), "check", "points not distinct after normalization: 3"),
    (lambda p: p["bands"][0]["point_order"].__setitem__(slice(3, 5), ["-3", "3"]), "check", "consumption: phaseProduct"),
    (lambda p: p["bands"][1]["operations"].append(["shiftL", 0, 1]), "check", "return: the program does not return"),
    (lambda p: p["bands"][1]["operations"].insert(0, ["addScaled", 1, 1, 1, 0]), "check", "safety: addScaled with dst = src"),
    (lambda p: p["bands"].reverse(), "check", "thresholds not strictly decreasing"),
    (lambda p: p["bands"][2].__setitem__("threshold", 3), "threshold", "threshold too low: band 2"),
])
def test_a_broken_non_dyadic_policy_is_refused_with_the_mirrors_message_class(mutate, stage, phrase):
    # Fails if the general path admits a table STO's contract (without its point clause) or the threshold rule refuses,
    # or refuses it in other words than the STO mirror's stages (`check`: "... fail STO's table contract", `threshold`).
    bad = copy.deepcopy(SCALED_ADD)
    mutate(bad)
    rec = pr.check_policy(bad, 2048)
    assert rec["verdict"] == "rejected" and rec["rejection"]["stage"] == stage, rec.get("rejection")
    assert phrase in rec["rejection"]["reason"] + rec["rejection"]["detail"]
    if stage == "check" and "thresholds" not in phrase:
        assert "fail STO's table contract" in rec["rejection"]["reason"]


def test_the_general_path_is_phase_product_only_and_never_takes_a_dyadic_policy():
    ptp = copy.deepcopy(SCALED_ADD); ptp["mode"] = "PhaseTripleProduct"
    assert pr.check_policy(ptp, 2048)["rejection"]["stage"] == "points"
    dyadic = json.loads((ROOT / "policies" / "ref_pp_2048.json").read_text())
    assert pr.check_policy(dyadic, 2048)["rejection"]["stage"] == "points"


# ---------------------------------------------------------------- the envelope and the evidence

REFUSE_STUB = "import sys\nsys.exit('the STO harness must not run for a policy on non-dyadic points')\n"


def make_tree(tmp_path, stub=REFUSE_STUB):
    tree = tmp_path / "tree"
    (tree / "scripts").mkdir(parents=True)
    (tree / "lean-toolchain").write_text(MODEL["lean"] + "\n")
    (tree / "lake-manifest.json").write_text(json.dumps({"packages": [{"name": "Fast_multiplication", "rev": MODEL["forshor"]["pin"]}]}))
    (tree / "PROVENANCE.md").write_text(f"- **Base:** upstream `main` at `{MODEL['sto']['commit'][:7]}`\n")
    for name in ("check_banded_policy.py", "check_ptp_policy.py"):
        (tree / "scripts" / name).write_text(stub)
    return tree


PIN = "3" * 40                                     # a stand-in for the pinned verifier in these unit tests


def kernel_of(policy, pin=PIN):
    """The kernel record the intake assembles once ForShor's build has passed (`board_check` printed) and `lean_lib
    PolicyBoardLadder` has built: the shape `intake_v2.general_kernel_envelope` produces."""
    ladder = pr.check_policy(policy, 2048)["exact_ladder"]
    kernel = pr.kernel_block(board_check_of(ladder), pin)
    kernel["theorems"] = list(pr.KERNEL_THEOREMS)
    kernel["ladderModuleSha256"] = hashlib.sha256(pr.ladder_module(kernel["exactLadder"]).encode()).hexdigest()
    return kernel


def board_check_of(ladder):
    return {"point_rule": "general-kernel", "theorem": "PolicySubmission.board_check",
            "statement": "Shor.Board.obligation PolicySubmission.policy.policy = true", "checks": "...",
            "width": 2048, "exact_ladder": [dict(r) for r in ladder]}


@pytest.fixture
def pinned(monkeypatch):
    from export_v2 import readout_overlay
    monkeypatch.setattr(readout_overlay, "VERIFIER_PIN", PIN)


def test_without_the_kernel_a_non_dyadic_policy_is_refused_and_the_harness_never_runs(tmp_path, pinned):
    # Fails if a non-dyadic policy reaches the Lean harness, or if a Python-only record is ever accepted.
    env = evidence.run_mirror(SCALED_ADD, "pp", make_tree(tmp_path), tmp_path / "out")
    assert env["harness"] == pr.HARNESS and env["record"]["verdict"] == "rejected"
    assert env["record"]["rejection"]["stage"] == "points" and "board_check" in env["record"]["rejection"]["reason"]
    got, why = evidence.stomirror_from_envelope(env, SCALED_ADD, MODEL, "pp")
    assert got is None and "did not accept" in why


def test_the_kernel_record_becomes_evidence_with_its_proof(tmp_path, pinned):
    # Fails if the evidence of a non-dyadic policy stops carrying the kernel's proof, or names the wrong path.
    kernel = kernel_of(SCALED_ADD)
    env = evidence.general_envelope(SCALED_ADD, make_tree(tmp_path), tmp_path / "out", kernel)
    assert env["record"]["verdict"] == "accepted" and env["record"]["kernel"] == kernel
    assert env["record"]["crossCheck"]["tool"] == pr.TOOL and env["record"]["crossCheck"]["verdict"] == "accepted"
    got, why = evidence.stomirror_from_envelope(env, SCALED_ADD, MODEL, "pp")
    assert why is None
    assert got == {"harness": pr.HARNESS, "widths": "exact", "verdict": "accepted", "recordSha256": canon.sha256_hex(env["record"]),
                   "claim": pr.CLAIM, "ran": {"lean": MODEL["lean"], "stoCommit": MODEL["sto"]["commit"],
                                              "forshorPin": MODEL["forshor"]["pin"]}, "pointRule": pr.GENERAL,
                   "kernel": kernel}
    assert set(got["kernel"]["theorems"]) == {"PolicySubmission.board_check", "PolicySubmission.board_ladder"}
    assert evidence.stomirror_from_envelope(env, SCALED_ADD, MODEL, "full")[0] == got
    assert evidence.stomirror_from_envelope(env, SCALED_ADD, MODEL, "ptp")[0] is None


@pytest.mark.parametrize("edit,phrase", [
    (lambda r: r["kernel"].pop("theorems"), "no complete kernel proof"),
    (lambda r: r.pop("kernel"), "no complete kernel proof"),
    (lambda r: r["kernel"].__setitem__("theorems", ["PolicySubmission.board_check"]), "board_check and board_ladder"),
    (lambda r: r["kernel"].__setitem__("forshorCommit", "4" * 40), "not the pinned verifier"),
    (lambda r: r["kernel"]["exactLadder"][1].__setitem__("width", 351), "ladder module"),
    (lambda r: r["crossCheck"].__setitem__("exact_ladder", []), "cross-check is not the one re-derived"),
])
def test_a_general_record_without_a_matching_kernel_proof_is_refused(tmp_path, pinned, edit, phrase):
    # The record is held to the kernel's fields and to the re-derived cross-check: fails if a record whose proof is
    # missing, incomplete, from another verifier, or inconsistent with its own ladder module is accepted.
    env = evidence.general_envelope(SCALED_ADD, make_tree(tmp_path), tmp_path / "out", kernel_of(SCALED_ADD))
    forged = copy.deepcopy(env)
    edit(forged["record"])
    got, why = evidence.stomirror_from_envelope(forged, SCALED_ADD, MODEL, "pp")
    assert got is None and phrase in why, why


def test_a_kernel_record_at_a_recorded_earlier_pin_is_kept_and_any_other_pin_is_not(tmp_path, pinned):
    # A published row keeps the kernel proof it was published with after the pin moves (`readout_pins` records the
    # earlier pins): fails if a record at a recorded pin is refused as "not the pinned verifier", or if the pins
    # recorded for the readout stop at it (an unrecorded revision is still refused, by both record checks).
    from export_v2 import readout_pins
    env = evidence.general_envelope(SCALED_ADD, make_tree(tmp_path), tmp_path / "out", kernel_of(SCALED_ADD))
    recorded = sorted(pin for pin, _ in readout_pins.RECORDED_READOUT_PAIRS)
    assert "ca934108f733b51cd5c5098cb131074c346cf6ca" in recorded
    for pin in recorded:
        old = copy.deepcopy(env)
        old["record"]["kernel"]["forshorCommit"] = pin
        got, why = evidence.stomirror_from_envelope(old, SCALED_ADD, MODEL, "pp")
        assert why is None and got["kernel"]["forshorCommit"] == pin, why
    other = copy.deepcopy(env)
    other["record"]["kernel"]["forshorCommit"] = "5252151" + "0" * 33
    assert "not the pinned verifier" in evidence.stomirror_from_envelope(other, SCALED_ADD, MODEL, "pp")[1]
    assert pr._kernel_pin_ok("4" * 40, "1" * 40) is False
    assert pr._kernel_pin_ok(recorded[0], "1" * 40) is True and pr._kernel_pin_ok("1" * 40, "1" * 40) is True


def test_a_disagreement_between_the_kernel_and_the_cross_check_is_a_tool_failure(tmp_path, pinned):
    # Fails if a cross-check that disagrees with the kernel becomes a pass or a verdict: it is `Unverified`.
    kernel = kernel_of(SCALED_ADD)
    kernel["exactLadder"] = kernel["exactLadder"][:1] + [{"width": 351, "k": 5}] + kernel["exactLadder"][2:]
    with pytest.raises(evidence.Unverified):
        evidence.general_envelope(SCALED_ADD, make_tree(tmp_path), tmp_path / "out", kernel)
    bad = copy.deepcopy(SCALED_ADD); bad["bands"][0]["point_order"][4] = "3"
    with pytest.raises(evidence.Unverified):
        evidence.general_envelope(bad, make_tree(tmp_path / "b"), tmp_path / "b" / "out", kernel_of(SCALED_ADD))
    dyadic = json.loads((ROOT / "policies" / "ref_pp_2048.json").read_text())
    env = evidence.general_envelope(SCALED_ADD, make_tree(tmp_path / "c"), tmp_path / "c" / "out", kernel_of(SCALED_ADD))
    swapped = copy.deepcopy(env); swapped["policyDigest"] = canon.policy_digest(dyadic)
    assert "dyadic" in evidence.stomirror_from_envelope(swapped, dyadic, MODEL, "pp")[1]


def test_the_kernel_block_is_read_strictly_from_forshors_document():
    ladder = pr.check_policy(SCALED_ADD, 2048)["exact_ladder"]
    assert pr.kernel_block(board_check_of(ladder), PIN)["exactLadder"] == ladder
    for bad in (None, {}, {**board_check_of(ladder), "extra": 1}, {**board_check_of(ladder), "theorem": "x"},
                {**board_check_of(ladder), "width": 1024}, {**board_check_of(ladder), "exact_ladder": ladder[:-1]}):
        with pytest.raises(pr.PointRuleError):
            pr.kernel_block(bad, PIN)
    src = pr.ladder_module(ladder)
    assert "theorem board_ladder" in src and "decide +kernel" in src and "#assert_axioms _root_.PolicySubmission.board_ladder" in src
    assert "[(2048, some 6), (352, some 5), (78, some 3), (29, none)]" in src


def test_a_dyadic_policy_still_runs_the_harness_and_its_evidence_is_unchanged(tmp_path):
    # Fails if the gate changes anything for a dyadic policy: the harness runs and the evidence has the six keys it
    # always had (no pointRule).
    stub = ("import hashlib, json, sys\nfrom pathlib import Path\nargs = sys.argv[1:]\npolicy = Path(args[0]); out = Path(args[args.index('--out') + 1])\n"
            "doc = json.loads(policy.read_text())\n"
            "out.write_text(json.dumps({'tool': 'stub', 'policy_sha256': hashlib.sha256(policy.read_bytes()).hexdigest(), 'target_width': 2048,"
            " 'widths_rule': 'exact', 'mode': doc['mode'], 'verdict': 'accepted', 'bands': [{'threshold': b['threshold'], 'k': b['k']} for b in doc['bands']]}))\n")
    dyadic = json.loads((ROOT / "policies" / "ref_pp_2048.json").read_text())
    env = evidence.run_mirror(dyadic, "pp", make_tree(tmp_path, stub), tmp_path / "out")
    assert env["harness"] == "check_banded_policy" and env["record"]["tool"] == "stub"
    got, why = evidence.stomirror_from_envelope(env, dyadic, MODEL, "pp")
    assert why is None and set(got) == {"harness", "widths", "verdict", "recordSha256", "claim", "ran"}


# ---------------------------------------------------------------- intake: the kernel check is required

def printed_of(policy):
    def op(o):
        o = pr.op_of(o)
        if o[0] == "addScaled":
            return {"op": "addScaled", "dst": o[1], "src": o[2], "negSrc": o[3], "shift": o[4]}
        return {"op": o[0], "i": o[1], **({"n": o[2]} if len(o) > 2 else {})}
    pts = lambda b: [{"kind": "int", "z": v} if k == "int" else {"kind": "frac", "m": v} for k, v in map(pr.point_of, b["point_order"])]
    return {"schema": "forshor.policy-submission/v1",
            "bands": [{"threshold": b["threshold"], "k": b["k"], "points": pts(b), "ops": [op(o) for o in b["operations"]]} for b in policy["bands"]]}


@pytest.mark.slow
def test_intake_requires_forshors_kernel_check_for_non_dyadic_points():
    # Fails if a non-dyadic policy is admitted without ForShor's build of exactly its bands, or if a dyadic one is asked
    # for anything new.
    import intake_v2
    from export_v2 import engine
    eng = engine.load()
    assert intake_v2.general_points_planned(SCALED_ADD, None, None).startswith("band 0, point 3 = 3")
    assert intake_v2.general_points_planned(SCALED_ADD, None, Path("forshor")) is None
    assert intake_v2.general_points_planned(SCALED_ADD, {"bands": []}, None) is None
    assert intake_v2.general_points_planned(json.loads((ROOT / "policies" / "ref_pp_2048.json").read_text()), None, None) is None
    P = eng.tables.Policy.from_json(SCALED_ADD)
    intake_v2.require_kernel_checked_points(eng, P, printed_of(SCALED_ADD))
    other = copy.deepcopy(SCALED_ADD); other["bands"] = other["bands"][:2]
    for printed in (None, {"schema": "forshor.ptp-policy-submission/v1", "bands": []}, printed_of(other)):
        with pytest.raises(intake_v2.Refused) as caught:
            intake_v2.require_kernel_checked_points(eng, P, printed)
        assert caught.value.stage == "points"


def test_intake_admits_a_non_dyadic_policy_only_on_forshors_kernel(tmp_path, monkeypatch, pinned):
    # The intake's general path (`general_kernel_envelope`), with git and lake answered here. Fails if it admits a
    # non-dyadic policy without ForShor's `board_check` from the pinned verifier and a built `board_ladder`, or turns a
    # disagreement between the kernel and the Python cross-check into anything but `Incomplete("unverified")`.
    import subprocess as sp
    import intake_v2
    state = {"head": PIN, "dirty": "", "rc": 0, "log": ""}
    calls = []

    def check_output(cmd, cwd=None, text=None, **kw):
        return state["head"] + "\n" if cmd[1] == "rev-parse" else state["dirty"]

    def run(cmd, *, cwd=None, timeout=None, pass_fds=(), stdout_path=None, merge_stderr=False, **kw):
        # the lake command goes through `tree_route.guard.run` (its record, not a CompletedProcess)
        calls.append(list(cmd))
        Path(stdout_path).write_text(state["log"])            # the real guard opens the log, as `open(log, "w")` did
        return {"returncode": state["rc"], "outcome": None, "reason": None, "signal": None, "stdout": "", "stderr": ""}

    monkeypatch.setattr(intake_v2.subprocess, "check_output", check_output)
    monkeypatch.setattr(intake_v2.guard, "run", run)
    ladder = pr.check_policy(SCALED_ADD, 2048)["exact_ladder"]
    printed = {**printed_of(SCALED_ADD), "board_check": board_check_of(ladder)}

    def attempt(name, doc=printed):
        work = tmp_path / name
        (work / "forshor-tree" / "ForShor" / "ShorVerification" / "Submission").mkdir(parents=True)
        return intake_v2.general_kernel_envelope(SCALED_ADD, doc, tmp_path / "forshor", work, make_tree(work)), work

    env, work = attempt("ok")
    assert calls == [["lake", "build", "PolicyBoardLadder"]]
    module = work / "forshor-tree" / "ForShor" / "ShorVerification" / "Submission" / "PolicyBoardLadder.lean"
    assert module.read_text() == pr.ladder_module(ladder)
    got, why = evidence.stomirror_from_envelope(env, SCALED_ADD, MODEL, "pp")
    assert why is None and got["kernel"]["theorems"] == list(pr.KERNEL_THEOREMS) and got["kernel"]["exactLadder"] == ladder

    without = {k: v for k, v in printed.items() if k != "board_check"}
    with pytest.raises(intake_v2.Refused) as caught:
        attempt("missing", without)
    assert caught.value.stage == "points" and "no board_check" in caught.value.reason
    state["head"] = "4" * 40
    with pytest.raises(intake_v2.Incomplete) as caught:        # a checkout that is not the pinned verifier is the platform's fault, never a refusal
        attempt("other-pin")
    assert caught.value.stage == "setup" and caught.value.deterministic and "pinned verifier" in str(caught.value)
    state["head"] = PIN
    state["rc"] = 1
    with pytest.raises(intake_v2.Incomplete) as caught:         # lake failed without naming an error in the module: the build did not complete
        attempt("ladder-died")
    assert caught.value.stage == "tool"
    state["log"] = "error: ./ForShor/ShorVerification/Submission/PolicyBoardLadder.lean:3:1: the ladder does not hold\n"
    with pytest.raises(intake_v2.Incomplete) as caught:         # Lean names an error in the ladder module: the kernel did not confirm it
        attempt("ladder-refused")
    assert caught.value.stage == "unverified" and caught.value.deterministic
    state["rc"], state["log"] = 0, ""
    other = {**printed, "board_check": board_check_of([ladder[0], {"width": 351, "k": 5}, *ladder[2:]])}
    with pytest.raises(intake_v2.Incomplete) as caught:
        attempt("disagree", other)
    assert caught.value.stage == "unverified"


# ---------------------------------------------------------------- the price is the op census at exact widths

@pytest.mark.slow
def test_the_non_dyadic_policy_prices_as_recorded():
    # The search recorded 9.720M T at 4,319 qubits (Q x T 4.198e10) for the generated k = 6 policy on the PhaseProduct
    # board. Fails if the board's price of a non-dyadic table stops being the op census at the exact widths admitted here.
    from export_v2 import engine
    eng = engine.load()
    P = eng.tables.Policy.from_json(SCALED_ADD)
    view = eng.policy_view.view(P.with_widths("exact"), 2048, 0.01, "non-dyadic")
    rec = NONDYADIC["scaledAdd"]["recorded"]
    assert round(view["T"] / 1e6, 3) == rec["T"] / 1e6 and view["qubits"] == rec["qubits"]
    assert f"{view['T'] * view['qubits']:.3e}" == f"{rec['QxT']:.3e}"
    assert pr.priced_widths_agree(SCALED_ADD, pr.check_policy(SCALED_ADD, 2048)["exact_ladder"])
