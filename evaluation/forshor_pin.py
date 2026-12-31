"""The one Python source of the operational ForShor pin: `evaluation/policy-trees.json`.

`operational_pin()` is the ForShor commit a submission is compiled in, and `operational_tree()` is the git tree of that
commit. Every Python copy of the pin reads it from here; `scripts/ci/repin_forshor.py` moves it. The frozen model pin
(`lake-manifest.json`) is a different commit and is not read here.
"""
from __future__ import annotations

import functools
import json
from pathlib import Path

POLICY_TREES = Path(__file__).resolve().parent / "policy-trees.json"
MODEL_PIN = "21e129aeefc0fd1bbb8fa63402f5799af2490788"
OPERATIONAL_PIN = "247c2a7d71e78c5b02abf69f6abdb0932043fd8e"


@functools.lru_cache(maxsize=None)
def _forshor_entry() -> dict:
    return json.loads(POLICY_TREES.read_text(encoding="utf-8"))["forshor"]


def operational_pin() -> str:
    """`forshor.ref` of `evaluation/policy-trees.json`."""
    return _forshor_entry()["ref"]


def operational_tree() -> str:
    """`forshor.tree` of `evaluation/policy-trees.json`; raises if the file does not record one."""
    entry = _forshor_entry()
    if "tree" not in entry:
        raise KeyError(f"{POLICY_TREES} has no forshor.tree: the tree of the operational pin is recorded when the pin is "
                       "moved (scripts/ci/repin_forshor.py --ref SHA --tree SHA --forshor CHECKOUT)")
    return entry["tree"]
