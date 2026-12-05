"""Shape of a tree: how often siblings differ in arity.

A node's children are independent trees: each may name a different band, with a different k. A
tree that never mixes arities does so by choice, never by a rule of the route.
These summaries make that outcome visible wherever a tree is reported.

`summary` reads the nested form of `mirror.parse_tree` ('leaf', 'bands' or ('node', band,
children)); `ks[band]` is that band's arity k.
"""
from __future__ import annotations


def _kind(child, ks):
    """What a child is, for comparing siblings: its k, or 'leaf' / 'bands'."""
    return child if isinstance(child, str) else ks[child[1]]


def summary(tree, ks) -> dict:
    """`nodes`, `mixed_arity_nodes` (nodes with node children of at least two different k),
    `mixed_kind_nodes` (nodes whose children are not all alike: different k, or nodes next to
    leaves or `bands`) and `k_by_depth` (the distinct k used at each depth, largest first)."""
    by_depth = []
    totals = {"nodes": 0, "mixed_arity_nodes": 0, "mixed_kind_nodes": 0}

    todo = [(tree, 0)]                      # an explicit stack, not recursion: a tree nested a thousand levels deep must not overflow Python's
    while todo:                             # (every occurrence counts, shared subtrees included)
        node, depth = todo.pop()
        if isinstance(node, str):
            continue
        _, band, children = node
        while len(by_depth) <= depth:
            by_depth.append(set())
        by_depth[depth].add(ks[band])
        totals["nodes"] += 1
        kinds = [_kind(child, ks) for child in children]
        totals["mixed_arity_nodes"] += len({k for k in kinds if isinstance(k, int)}) > 1
        totals["mixed_kind_nodes"] += len(set(kinds)) > 1
        todo.extend((child, depth + 1) for child in children)
    return {**totals, "k_by_depth": [sorted(level, reverse=True) for level in by_depth]}


def summary_raw(raw: dict) -> dict:
    """`summary` of a raw submission (bands with `k`, flat preorder `tree`)."""
    from .mirror import parse_tree
    return summary(parse_tree(raw["tree"]), [band["k"] for band in raw["bands"]])


def line(shape: dict) -> str:
    """One log line: 'mixed-k nodes 1/149; k by depth 8 | 5,4 | 3'."""
    text = f"mixed-k nodes {shape['mixed_arity_nodes']}/{shape['nodes']}"
    if "k_by_depth" in shape:
        text += "; k by depth " + " | ".join(",".join(map(str, level)) for level in shape["k_by_depth"])
    return text
