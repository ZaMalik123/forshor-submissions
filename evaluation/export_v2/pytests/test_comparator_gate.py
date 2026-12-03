"""The comparator selector (`submittedComparator`, `submittedHybridApproxCT`) at hosted intake and at the export gates.

Since the comparator is priced the HRS-PP-hybrid comparator is accepted in its shipped forms (`comparator_declared` reports it, and the
readout route binds it through `export_v2.comparator_overlay`); every other non-default form is refused by name on every
route, and the explicit default `.scratch` is identical to omission. No Lean runs here: the compiled
document is stubbed exactly as `test_intake_explicit_defaults.py` stubs it (ForShor's `ComparatorChoice.attest` adds no
key for `.scratch`, so the two spellings compile to the same document). Each test names the production change that
would make it fail.
"""
import json
from pathlib import Path
import sys

import pytest

EVAL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(EVAL))
sys.path.insert(0, str(EVAL.parent))
import intake_v2  # noqa: E402
import policy_options  # noqa: E402

POLICY = "import ForShor.ShorVerification.Framework.Policy\n"
COMPARATOR_IMPORT = "import ForShor.ShorVerification.Framework.ComparatorChoice\n"
DEFAULT = "def submittedComparator : Shor.ComparatorChoice := .scratch"
HYBRID = "def submittedComparator : Shor.ComparatorChoice := .hrsPPHybrid"
APPROX = "def submittedHybridApproxCT : Shor.HybridApproxCT := { t1 := some (.truncated 85), t2 := some (.truncated 85), t5 := some (.truncated 85) }"
APPROX_V1 = "def submittedHybridApproxCT : Shor.HybridApproxCT := { t1 := 85, t2 := 85, t5 := 85 }"
PREFIX = "submittedComparator is not accepted as written: line "
SHAPE = ("one public `def` at column 0 directly inside `namespace PolicySubmission`, with the repo type, the value on the "
         "same line, nothing continuing it on the next line, no attribute or modifier line before it, and declared exactly once")
SHIPPED_ONLY = f"the HRS-PP-hybrid comparator is accepted only in its shipped form `{HYBRID}` ({SHAPE}), on the PhaseProduct board"
APPROX_ONLY = (f"`submittedHybridApproxCT` is accepted only beside `{HYBRID}`, as one structure literal on the line of its "
               "declaration that sets only cutoff slots -- `t1`, `t2`, `t5` to `some (.truncated t)`, `some (.leadingBit t)` or "
               "`some (.classic m)`, `wide`, `carry`, `accum`, `low` to `some t` (each may be `none`) -- with t and m numerals, as "
               + SHAPE)
DROPIN = EVAL / "starter" / "pack" / "examples" / "forshor_dropin.policy.json"


def lean(*declarations, namespace="PolicySubmission", imports=COMPARATOR_IMPORT):
    return f"{POLICY}{imports}namespace {namespace}\n" + "".join(d + "\n" for d in declarations) + f"def points := #[1, 2, 3]\nend {namespace}\n"


def wrong_shape(line):
    return (f"{PREFIX}{line}, this declaration selects the default scratch comparator, but not in the shipped form `{DEFAULT}` "
            f"({SHAPE}); rewrite it, or omit it, and the ordinary route accepts the policy")


# ---- the source refusal, at least two examples per class, exact messages

@pytest.mark.parametrize("text", [lean(imports=""), lean(DEFAULT), lean(DEFAULT.replace("Shor.", "_root_.Shor.", 1)),
                                  lean("def submittedComparator : Shor.ComparatorChoice := Shor.ComparatorChoice.scratch")])
def test_omission_and_the_explicit_default_pass(text):
    # Fails if the intake searches the raw token instead of the default-stripped residual.
    assert intake_v2.comparator_declared(text) is False


@pytest.mark.parametrize("text", [lean(HYBRID), lean("def submittedComparator : Shor.ComparatorChoice := Shor.ComparatorChoice.hrsPPHybrid"),
                                  lean(HYBRID, APPROX),
                                  lean(HYBRID, "def submittedScaledCatalyticRoute : Shor.ScaledCatalyticRoute := .extendedHalf")])
def test_the_shipped_hybrid_is_declared(text):
    # R:cmp-unpriced is lifted. Fails if the intake refuses the shipped hybrid again, or reports it as the default.
    assert intake_v2.comparator_declared(text) is True


REFUSED = [
    # the hybrid off its shipped form
    (lean(HYBRID + "\n  |> id"), f"{PREFIX}4, this declaration selects the non-default comparator `.hrsPPHybrid |> id`, and {SHIPPED_ONLY}"),
    (lean(HYBRID, namespace="PTPPolicySubmission"),
     f"{PREFIX}4, this declaration selects the non-default comparator `.hrsPPHybrid`, and {SHIPPED_ONLY}"),
    # the approximate CT (no default form that cuts; accepted only beside the hybrid, in its literal form)
    (lean(APPROX), f"{PREFIX}4, {APPROX_ONLY}"),
    (lean(DEFAULT, APPROX), f"{PREFIX}5, {APPROX_ONLY}"),
    (lean(HYBRID, APPROX_V1), f"{PREFIX}5, {APPROX_ONLY}"),
    # the default written the wrong way
    (lean(DEFAULT, DEFAULT), wrong_shape(5)),
    (lean("private " + DEFAULT), wrong_shape(4)),
    (lean(DEFAULT, namespace="PTPPolicySubmission"), None),          # PTPPolicyCheck refuses the default too
    # a bare mention
    (lean("def other := submittedComparator"),
     f"{PREFIX}4, the name is used here but does not declare a selector, and an ordinary submission may not mention it at all; remove the mention"),
    (lean(DEFAULT, "def other := submittedComparator"),
     f"{PREFIX}5, the name is used here but does not declare a selector, and an ordinary submission may not mention it at all; remove the mention"),
]


@pytest.mark.parametrize("text,message", REFUSED)
def test_every_other_form_is_refused_by_name(text, message):
    # Fails if a form off the shipped ones is admitted, or a mis-shaped default is read as the default.
    with pytest.raises(intake_v2.Refused) as caught:
        intake_v2.comparator_declared(text)
    assert caught.value.stage == "format"
    if message is None:
        assert caught.value.reason.startswith(f"{PREFIX}4, this declaration selects the default scratch comparator, but not in the shipped form")
    else:
        assert caught.value.reason == message


@pytest.mark.parametrize("text", [lean(HYBRID + "\n  |> id"), lean(APPROX)])
def test_the_refusal_comes_before_any_build(text, tmp_path, monkeypatch):
    # Fails if `policy_from_lean` builds (or prices) a refused comparator selection before refusing it.
    monkeypatch.setattr(intake_v2, "forshor_build", lambda *a, **k: pytest.fail("built a refused source"))
    for route in ({}, {"qualify_readout": True}, {"qualify_primitive": True}):
        with pytest.raises(intake_v2.Refused, match="^format: submittedComparator is not accepted as written"):
            intake_v2.policy_from_lean(None, text, Path("/nonexistent"), tmp_path, **route)


def test_the_hybrid_is_built_on_the_readout_route_only(tmp_path, monkeypatch):
    # The executable prints the hybrid only with `--balanced --readout submitted`: fails if the hybrid is built on a
    # route without the readout (Lean's flag rule would refuse it there), or not built on the readout route.
    seen = []
    monkeypatch.setattr(intake_v2, "forshor_build", lambda tree, text, workdir, timeout=7200, kind="pp", **kw:
                        seen.append(kw) or (_ for _ in ()).throw(intake_v2.Refused("forshor", "stub")))
    for route in ({}, {"qualify_primitive": True}):
        with pytest.raises(intake_v2.Refused, match=f"^format: submittedComparator is not accepted as written: "
                                                    f"{intake_v2.COMPARATOR_NEEDS_SUBMITTED_READOUT}$"):
            intake_v2.policy_from_lean(None, lean(HYBRID), Path("/nonexistent"), tmp_path, **route)
    with pytest.raises(intake_v2.Refused, match="^forshor: stub$"):
        intake_v2.policy_from_lean(None, lean(HYBRID), Path("/nonexistent"), tmp_path, qualify_readout=True)
    assert seen == [{"qualify_readout": True}]


def test_the_explicit_default_takes_the_omitting_files_path(tmp_path, monkeypatch):
    # Both spellings reach the same next step (the build) with no comparator refusal in between.
    seen = []
    monkeypatch.setattr(intake_v2, "forshor_build", lambda tree, text, workdir, timeout=7200, kind="pp", **kw:
                        seen.append(kind) or (_ for _ in ()).throw(intake_v2.Refused("forshor", "stub")))
    for text in (lean(imports=""), lean(DEFAULT)):
        with pytest.raises(intake_v2.Refused, match="^forshor: stub$"):
            intake_v2.policy_from_lean(None, text, Path("/nonexistent"), tmp_path)
    assert seen == ["pp", "pp"]


# ---- the compiled export: the pack's gates refuse it on presence; the intake binds it to the source

@pytest.fixture(scope="module")
def printed():
    return json.loads(DROPIN.read_text())


@pytest.mark.parametrize("key,value", [("submitted_comparator", "HRS-PP-hybrid"), ("submitted_comparator", "scratch"),
                                       ("submitted_hybrid_approx_ct", {"schema": "forshor.hybrid-approx-ct/v1", "t1": 85, "t2": 85, "t5": 85})])
def test_a_compiled_comparator_selection_is_refused_on_presence(printed, key, value):
    # Fails if any export gate lets a comparator-bearing document through to be priced as the scratch comparator.
    document = {**printed, key: value}
    expected = f"{policy_options.COMPARATOR_ROUTE} (the export carries {key})"
    for gate in (policy_options.check_coherent_export, policy_options.check_no_full_run_export,
                 policy_options.check_measured_full_run_export, policy_options.check_no_comparator_export):
        # (the local full-run gate calls the same `check_no_comparator_export`; it is not named here because
        # `test_full_run_opt_in.test_no_shipped_route_calls_the_opt_in` keeps its callers to an allowlist)
        with pytest.raises(ValueError) as caught:
            gate(document)
        assert str(caught.value) == expected, gate.__name__
    # The intake: without the hybrid in the source, refused on presence by name; with it, the export must name it.
    with pytest.raises(intake_v2.Refused) as caught:
        intake_v2.check_comparator_binding(document, False)
    assert caught.value.reason == (f"{intake_v2.COMPARATOR_BINDING_MISMATCH}: the export carries {key} and the file "
                                   "declares no HRS-PP-hybrid comparator")
    # ... and the ordinary gates rule on the document without the hybrid's keys, which is the document as printed
    policy_options.check_coherent_export(intake_v2.without_comparator(document))


def test_a_document_without_the_keys_is_unchanged_on_every_gate(printed):
    # The default compiles to no key: the coherent document passes exactly as before.
    policy_options.check_coherent_export(printed)
    policy_options.check_no_full_run_export(printed)
    intake_v2.check_comparator_binding(printed, False)
    assert intake_v2.without_comparator(printed) == printed
    with pytest.raises(intake_v2.Refused, match="the file declares the HRS-PP-hybrid comparator and the export names none"):
        intake_v2.check_comparator_binding(printed, True)


@pytest.mark.parametrize("key", ["submittedComparator", "submitted_comparator", "submittedHybridApproxCT", "submitted_hybrid_approx_ct"])
def test_table_json_cannot_select_the_comparator(key):
    with pytest.raises(ValueError, match="table policy JSON cannot select circuit design options"):
        policy_options.check_table_options({"bands": [], key: "HRS-PP-hybrid"})
