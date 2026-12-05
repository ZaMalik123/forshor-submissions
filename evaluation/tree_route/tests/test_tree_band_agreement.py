"""A tree and a band policy of the same bands get the same verdict and the same panels, selector for selector.

catalyticB2 on the coherent reference run: the tree route (`tree_route.verify`, then the publisher on the tree's record)
and the band route (`intake_v2.verify_submission` on the readout route the verifier job asks for, then
`publish_verification`) both publish, at the same boards and deltas, with the same primitive blocks and the same ranked
T and Q on every row.

WHAT IS REAL: every stage of both verifications but ForShor's own, the gates, the bindings, the pricing and the
request; the band route's document is the recorded design-free coherent export of the shipped template policy, whose
bands are the tree's (`starter.EXAMPLES["bands"]`). STOOD IN FOR: ForShor's printed documents (the scripted lake and the
recorded export plus the primitive's key, which ForShor prints for that line), the mirror, the publisher, and the catalyst
preparation synthesiser (the same stand-in words on both routes, `test_tree_publication.catalyst_words`).
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

EVALUATION = Path(__file__).resolve().parents[2]
for p in (EVALUATION, EVALUATION.parent, EVALUATION / "export_v2" / "pytests"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import intake_v2  # noqa: E402
import test_coherent_full_board_primitive as C  # noqa: E402
import test_full_board_primitive_publication as FBP  # noqa: E402
import test_hybrid_publication as H  # noqa: E402
from test_hybrid_publication import ctx, publisher  # noqa: E402,F401  (fixtures)
from tree_route import starter  # noqa: E402
from tree_route.tests.test_tree_publication import PRIMITIVE_IMPORT, catalyst_words  # noqa: E402
from tree_route.tests.test_tree_publish import published, record_for, tree_source  # noqa: E402

pytestmark = [pytest.mark.slow, pytest.mark.engine]


def blocks(request):
    """Per (board, delta): the row's T and Q and the primitive block the panel publishes."""
    return {(p["board"], p["delta"]): (p["row"]["T"], p["row"]["qubits"],
                                       p["panel"]["primitive"] if p["board"] == "pp" else p["panel"]["fullRun"]["primitive"])
            for p in request["priced"]}


def test_coherent_catalytic_b2_publishes_the_same_on_a_tree_and_a_band_policy(ctx, publisher, monkeypatch, tmp_path):  # noqa: F811
    """Fails if either route refuses plain coherent catalyticB2, or prices it differently from the other."""
    catalyst_words(monkeypatch)

    # The band policy first: `published` below replaces the publisher's network stand-in with its own.
    doc, text = C.coherent_b2()
    monkeypatch.setattr(intake_v2, "forshor_build", lambda *a, **kw: copy.deepcopy(doc))
    band = intake_v2.verify_submission(None, lean_policy=text.decode(), login=H.LOGIN, tree=tmp_path,
                                       workdir=tmp_path / "verify", forshor_tree=tmp_path, qualify_readout=True,
                                       run_mirror_fn=lambda *a, **kw: {"record": {}}, log=lambda s: None)
    publisher.publish(json.loads(json.dumps(band)), tmp_path)
    band_request = json.loads(json.dumps(publisher.sent[-1]))
    band_archive = publisher.archived[-1]

    raw = starter.EXAMPLES["bands"]()
    assert [(b["threshold"], b["k"]) for b in raw["bands"]] == [(b["threshold"], b["k"]) for b in doc["bands"]]
    tree, model = record_for(tmp_path / "tree", raw, {"submitted_readout": "coherent", "submitted_primitive": dict(FBP.B2)},
                             source=tree_source(raw, (PRIMITIVE_IMPORT,), (FBP.LINE["catalytic-b2"],)))
    assert tree["status"] == "success", tree.get("detail")
    tree_request, tree_archive = published(tree, model, monkeypatch)

    C.assert_b2_on_both_boards(band_request["priced"])
    C.assert_b2_on_both_boards(tree_request["priced"])
    assert band_request["archive"]["primitive"] == tree_request["archive"]["primitive"] == FBP.B2
    assert band_archive["full_primitive"] == tree_archive["full_primitive"] == "catalyticB2"
    assert band_archive["readout"] == tree_archive["readout"] == "coherent"
    assert blocks(band_request) == blocks(tree_request)
