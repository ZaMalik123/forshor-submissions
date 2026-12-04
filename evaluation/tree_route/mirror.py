"""An independent Python check of a printed tree submission.

Lean's kernel is the authority on C1-C4 and on well-formedness. This module re-derives the same
facts from the printed document with its own small interpreter of the table language, written
from the definitions in `Framework/ToomCookTable.lean` and `Framework/Policy.lean` and sharing no
code with the Lean side. A disagreement means the printer or one of the two checkers is wrong;
it is reported as `unverified`, never as a verdict on the submission.
"""
from __future__ import annotations

from fractions import Fraction

OPS = {0: ("shiftL", 3), 1: ("shiftR", 3), 2: ("negate", 2), 3: ("addScaled", 5), 4: ("phaseProduct", 2)}


class BadDocument(ValueError):
    """The printed document is not in the expected shape."""


def _nat(value, where):
    if type(value) is not int or value < 0:
        raise BadDocument(f"{where}: expected a natural number")
    return value


def validate_raw(raw) -> dict:
    """Shape check of the `raw` field. Returns it."""
    if not isinstance(raw, dict) or set(raw) != {"bands", "exact_widths", "scratch_negation", "tree"}:
        raise BadDocument("raw: unexpected fields")
    if type(raw["exact_widths"]) is not bool or type(raw["scratch_negation"]) is not bool:
        raise BadDocument("raw: options must be booleans")
    if not isinstance(raw["bands"], list) or not isinstance(raw["tree"], list):
        raise BadDocument("raw: bands and tree must be lists")
    for index, band in enumerate(raw["bands"]):
        where = f"bands[{index}]"
        if not isinstance(band, dict) or set(band) != {"threshold", "k", "points", "ops"}:
            raise BadDocument(f"{where}: unexpected fields")
        _nat(band["threshold"], where), _nat(band["k"], where)
        if not isinstance(band["points"], list) or not isinstance(band["ops"], list):
            raise BadDocument(f"{where}: points and ops must be lists")
        for point in band["points"]:
            if (not isinstance(point, list) or len(point) != 2 or type(point[0]) is not bool
                    or type(point[1]) is not int):
                raise BadDocument(f"{where}: a point is [is_reciprocal, integer]")
        for op in band["ops"]:
            if not isinstance(op, list) or not op or op[0] not in OPS or len(op) != OPS[op[0]][1]:
                raise BadDocument(f"{where}: malformed operation {op!r}")
            for number in op:
                _nat(number, where)
    for number in raw["tree"]:
        _nat(number, "tree")
    return raw


def point_value(point):
    """A point of the projective line: a Fraction, or 'inf'. `frac m` denotes `1/m`."""
    reciprocal, value = point
    if not reciprocal:
        return Fraction(value)
    return "inf" if value == 0 else Fraction(1, value)


def expected_row(point, k):
    reciprocal, value = point
    return [value ** (k - 1 - j) for j in range(k)] if reciprocal else [value ** j for j in range(k)]


def check_table(band: dict) -> list[str]:
    """C1-C4 for one band, as a list of violated conditions (empty when admissible)."""
    k, points, ops = band["k"], band["points"], band["ops"]
    problems = []
    if k < 2:
        return [f"k = {k}: at least two registers are required"]
    if len(points) != 2 * k - 1:
        problems.append(f"C1: {len(points)} points, expected {2 * k - 1}")
    values = [point_value(p) for p in points]
    if len(set(values)) != len(values):
        problems.append("C2: interpolation points are not pairwise distinct")
    state = [[1 if i == j else 0 for j in range(k)] for i in range(k)]
    start = [row[:] for row in state]
    remaining = list(points)
    for index, op in enumerate(ops):
        name = OPS[op[0]][0]
        if any(register >= k for register in (op[1:2] if name != "addScaled" else op[1:3])):
            problems.append(f"op {index}: register out of range")
            return problems
        if name == "shiftL":
            state[op[1]] = [c * 2 ** op[2] for c in state[op[1]]]
        elif name == "shiftR":
            if any(c % 2 ** op[2] for c in state[op[1]]):
                problems.append(f"C3/C4: op {index}: right shift by {op[2]} is not exact")
                return problems
            state[op[1]] = [c // 2 ** op[2] for c in state[op[1]]]
        elif name == "negate":
            state[op[1]] = [-c for c in state[op[1]]]
        elif name == "addScaled":
            dst, src, neg, shift = op[1:]
            if dst == src:
                problems.append(f"C3: op {index}: addScaled with dst = src")
            sign = -1 if neg else 1
            source = state[src][:]
            state[dst] = [a + sign * b * 2 ** shift for a, b in zip(state[dst], source)]
        else:
            if not remaining:
                problems.append(f"C3: op {index}: a checkpoint with no point left")
                return problems
            point = remaining.pop(0)
            if state[op[1]] != expected_row(point, k):
                problems.append(f"C3: op {index}: register {op[1]} does not hold the row of point {point}")
    if remaining:
        problems.append(f"C3: {len(remaining)} points are never consumed")
    if state != start:
        problems.append("C4: the table does not return to the start state")
    return problems


def parse_tree(tree: list[int]):
    """Nested form of the preorder encoding: 'leaf', 'bands' or ('node', band, [children]).

    Iterative (one explicit frame per open node): a tree nested a thousand levels deep, which a submission reaches with
    auxiliary `def`s, must not end in `RecursionError` (a `tool-failure` after the Lean stages). Same results and the same
    `BadDocument` texts as the recursive definition it replaces."""
    stack: list = []                        # open nodes: [band, arity, children so far]
    position, length = 0, len(tree)
    while True:
        if position >= length:
            raise BadDocument("tree: truncated")
        tag = tree[position]
        if tag == 0 or tag == 1:
            value, position = ("leaf" if tag == 0 else "bands"), position + 1
        else:
            if tag != 2 or position + 2 >= length:
                raise BadDocument("tree: malformed node")
            band, arity, position = tree[position + 1], tree[position + 2], position + 3
            if arity > 0:
                stack.append([band, arity, []])
                continue
            value = ("node", band, [])
        while stack:                        # hand the finished subtree to its parent, closing every parent it completes
            top = stack[-1]
            top[2].append(value)
            if len(top[2]) < top[1]:
                break
            stack.pop()
            value = ("node", top[0], top[2])
        else:
            if position != length:
                raise BadDocument("tree: trailing data")
            return value


def tree_stats(node, bands) -> dict:
    """Well-formedness, node count and depth, computed as `Framework/Policy.lean` defines them (iteratively: see `parse_tree`)."""
    if node in ("leaf", "bands"):
        return {"well_formed": True, "nodes": 0, "depth": 0}
    order: list = []                        # preorder: [parent index, well-formed here, nodes, depth]; a child follows its parent
    todo = [(node, -1)]
    while todo:
        current, parent = todo.pop()
        _, band, children = current
        here = band < len(bands) and len(children) == 2 * bands[band]["k"] - 1
        order.append([parent, here, 1, 1])
        todo.extend((child, len(order) - 1) for child in children if child not in ("leaf", "bands"))
    for index in range(len(order) - 1, 0, -1):          # children before parents
        parent, well_formed, nodes, depth = order[index]
        above = order[parent]
        above[1] = above[1] and well_formed
        above[2] += nodes
        above[3] = max(above[3], 1 + depth)
    return {"well_formed": order[0][1], "nodes": order[0][2], "depth": order[0][3]}


def dyadic(point) -> bool:
    """Whether a point is one the live boards admit: 0, infinity, or a signed power of two or its reciprocal
    (`TableGeneration/Spec.lean`, `validPoint?`)."""
    _, value = point
    magnitude = abs(value)
    return magnitude == 0 or (magnitude & (magnitude - 1)) == 0


def check_raw(raw: dict) -> dict:
    """Everything the mirror can say about a printed submission."""
    validate_raw(raw)
    problems = []
    thresholds = [band["threshold"] for band in raw["bands"]]
    if any(a <= b for a, b in zip(thresholds, thresholds[1:])):
        problems.append("sorted: thresholds do not strictly decrease")
    for index, band in enumerate(raw["bands"]):
        problems.extend(f"band {index}: {p}" for p in check_table(band))
    stats = tree_stats(parse_tree(raw["tree"]), raw["bands"])
    if not stats["well_formed"]:
        problems.append("tree: a node names a missing band or does not have one child per checkpoint (2k-1)")
    return {"admissible": not problems, "problems": problems, **stats}
