"""What the tree route reads of the STO checkout. CI skips building the STO tree for a tree submission (`build-sto: false` in
.github/actions/policy-lean-environment), which is sound only while the tree route reads nothing of `STO_TREE` but its
`lean-toolchain`, `lake-manifest.json` and `PROVENANCE.md` (`export_v2.evidence.tree_pins`). These tests pin that."""
from __future__ import annotations

import builtins
import hashlib
import json
import sys
from pathlib import Path

import pytest

EVALUATION = Path(__file__).resolve().parent
REPO = EVALUATION.parent
for p in (EVALUATION, REPO):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from tree_route import publish  # noqa: E402
from tree_route.tests.test_tree_publish import board_tables_field  # noqa: E402
from tree_route.tests.conftest import engine_available  # noqa: E402
from tree_route.tests.test_tree_route import fixture  # noqa: E402

# This file sits outside `tree_route/tests`, so that directory's conftest (which skips the `engine` tests where the engine's
# dependencies are not installed, as in the maintenance job that installs pytest alone) does not apply: skip here by the same rule.
pytestmark = pytest.mark.skipif(not engine_available(), reason="the vendored engine's dependencies (attrs, sympy, numpy, ...) are not installed")

PIN_FILES = {"lean-toolchain", "lake-manifest.json", "PROVENANCE.md"}


def envelope(tmp_path, name, decoys):
    """`tree_general_envelope` on an STO directory of the three pin files, plus `decoys` (what a built tree would add)."""
    from export_v2 import epoch, evidence, point_rule, tree_overlay
    from export_v2.readout_overlay import VERIFIER_PIN
    from tree_route import lean_modules
    model, raw = epoch.model_of(), fixture("ref_mixed")["raw"]
    policy_json = publish.policy_json_of(raw)
    sto = tmp_path / name / "sto"
    sto.mkdir(parents=True)
    (sto / "lean-toolchain").write_text(model["lean"] + "\n")
    (sto / "lake-manifest.json").write_text(json.dumps({"packages": [{"name": "ForShor", "rev": model["forshor"]["pin"]}]}))
    (sto / "PROVENANCE.md").write_text(f"upstream `main` at `{model['sto']['commit'][:7]}`\n")
    if decoys:
        (sto / ".lake/build/lib").mkdir(parents=True)
        (sto / ".lake/build/lib/Anything.olean").write_bytes(b"\x00olean")
        (sto / "TableGeneration").mkdir()
        (sto / "TableGeneration/Basic.lean").write_text("theorem x : True := trivial\n")
    source = lean_modules.widths_source(2048, tree_overlay.width_code(raw, 2048))
    rule = point_rule.policy_rule(policy_json)
    kernel = point_rule.tree_kernel_block(board_tables_field(rule), VERIFIER_PIN, hashlib.sha256(source.encode()).hexdigest(), rule)
    out = tmp_path / name / "evidence"
    return evidence.tree_general_envelope(policy_json, sto, out, kernel), sto


@pytest.mark.engine
def test_the_envelope_is_the_same_on_a_tree_with_no_build_and_one_with_a_build(tmp_path):
    bare, _ = envelope(tmp_path, "bare", decoys=False)
    full, _ = envelope(tmp_path, "full", decoys=True)
    assert bare == full


@pytest.mark.engine
def test_only_the_three_pin_files_of_the_sto_tree_are_read(tmp_path, monkeypatch):
    sto = tmp_path / "spy" / "sto"
    seen = set()
    real_open = builtins.open
    real_text, real_bytes = Path.read_text, Path.read_bytes

    def note(path):
        try:
            resolved = Path(path).resolve()
        except (TypeError, ValueError, OSError):
            return
        if sto.resolve() in resolved.parents:
            seen.add(resolved.name)

    monkeypatch.setattr(builtins, "open", lambda f, *a, **k: (note(f), real_open(f, *a, **k))[1])
    monkeypatch.setattr(Path, "read_text", lambda self, *a, **k: (note(self), real_text(self, *a, **k))[1])
    monkeypatch.setattr(Path, "read_bytes", lambda self, *a, **k: (note(self), real_bytes(self, *a, **k))[1])
    envelope(tmp_path, "spy", decoys=True)
    assert seen and seen <= PIN_FILES, seen
