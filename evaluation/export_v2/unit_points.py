"""Unit-fraction points, read as Lean reads them, without touching `evaluation/engine` (so the epoch does not move).

The bug. The engine's `tcost.tables.parse_point` collapses `frac +-1` ("1/1", "-1/1") into `int +-1`, mirroring Lean's
`normalizePoint`. Lean uses that collapse ONLY to test that the points are distinct (`(pts.map normalizePoint).Nodup`);
`expectedRow` reads each point as written, and for an even k the rows differ (k = 4: frac -1 is [-1, 1, -1, 1], int -1 is
[1, -1, 1, -1]). So a table Lean accepts, one that consumes `Point.frac (-1)`, was refused by the engine's replay
("register [-1, 1, -1, 1] != expectedRow(-1) = [1, -1, 1, -1]"), and the submission failed after Lean had accepted it.

The fix here. `engine.load()` hands out its `tables` with `Table.from_json` and `Policy.from_json` replaced by the readers in
this module. They are the engine's own readers whenever no point is a unit fraction (the same call, so the same bytes), and
otherwise the same reader with the unit fractions kept and the distinctness test done on the normalized points, as Lean
does. Nothing is priced from a point (a level costs the table's operation census), so no price moves; the only change is that
a table the engine used to refuse and Lean accepts is now replayed correctly. The engine's files are untouched.
"""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any, Dict, Iterable, List


def _unit_fraction_spelling(p: Any) -> bool:
    """Whether `p` is spelled as the point +-1 in the fraction kind: "1/1", "-1/1", ("frac", +-1) or ["frac", +-1]."""
    if isinstance(p, (list, tuple)):
        return len(p) == 2 and str(p[0]) == "frac" and int(p[1]) in (1, -1)
    s = str(p).strip()
    if "/" not in s:
        return False
    num, _, den = s.partition("/")
    try:
        return int(num) in (1, -1) and abs(int(den)) == 1
    except ValueError:
        return False


def spells_unit_fraction(table_doc: Any) -> bool:
    order = table_doc.get("point_order") if isinstance(table_doc, dict) else None
    return isinstance(order, list) and any(_unit_fraction_spelling(p) for p in order)


def _point(tt, p: Any):
    """`tt.parse_point` with `frac +-1` kept (the engine's reader for every other point, so every other error is its own)."""
    if _unit_fraction_spelling(p):
        if isinstance(p, (list, tuple)):
            return ("frac", int(p[1]))
        num, _, den = str(p).strip().partition("/")
        return ("frac", int(num) * int(den))
    return tt.parse_point(p)


def table_from_json(tt, real_from_json, d: Dict[str, Any]):
    """The engine's `Table.from_json`, with unit-fraction points kept. Any table that spells none goes to the engine unchanged."""
    if not spells_unit_fraction(d):
        return real_from_json(d)
    for key in ("mode", "k", "point_order", "operations"):
        if key not in d:
            raise tt.TableError(f"table is missing {key!r}")
    order, ops = d["point_order"], d["operations"]
    if not isinstance(ops, list) or not ops:
        raise tt.TableError("point_order and operations must be lists (operations non-empty)")
    if len(ops) > tt.MAX_OPS:
        raise tt.TableError(f"{len(ops)} operations exceeds the bound {tt.MAX_OPS}")
    try:
        mode, k = str(d["mode"]), int(d["k"])
        tt.arity(mode)
        parsed_ops = tuple(tt.parse_op(o) for o in ops)
    except (TypeError, ValueError, IndexError, KeyError) as e:
        raise tt.TableError(f"malformed table: {e}") from e
    points = tuple(_point(tt, p) for p in order)
    # C1 as Lean states it: distinct AFTER normalization (so "-1" and "-1/1" are one point and a duplicate).
    if len({tt.normalize_point(p) for p in points}) != len(points):
        raise tt.TableError("duplicate points")
    t = tt.Table(mode=mode, k=k, point_order=points, ops=parsed_ops)
    t.check()
    return t


def policy_from_json(tt, real_from_json, d: Dict[str, Any], widths: str = "exact"):
    """The engine's `Policy.from_json`, reading each band's table with `table_from_json`. A policy that spells no unit fraction
    is the engine's own call."""
    bands_doc = d.get("bands") if isinstance(d, dict) else None
    if not isinstance(bands_doc, list) or not any(spells_unit_fraction(dict(b.get("table", b))) for b in bands_doc):
        return real_from_json(d, widths) if widths != "exact" else real_from_json(d)
    mode = str(d["mode"])
    bands = []
    for b in bands_doc:
        tab = dict(b.get("table", b))
        tab.setdefault("mode", mode)
        th = b["threshold"]
        if type(th) is not int or th < 0:
            raise tt.TableError(f"band threshold must be a non-negative integer, got {th!r}")
        bands.append(tt.Band(th, table_from_json(tt, tt.Table.from_json, tab)))
    return tt.Policy(mode=mode, bands=tuple(bands), name=str(d.get("name", "")), widths=widths)


class _Reader:
    """A stand-in for the engine's `Table` or `Policy` class that reads with this module's `from_json` and is the class for
    everything else (calling it builds the engine's own objects; attributes are the class's)."""

    def __init__(self, real, from_json):
        object.__setattr__(self, "_real", real)
        object.__setattr__(self, "from_json", from_json)

    def __call__(self, *a, **kw):
        return self._real(*a, **kw)

    def __getattr__(self, name):
        return getattr(self._real, name)


def tables_view(tt) -> SimpleNamespace:
    """The engine's `tcost.tables` module as a namespace whose `Table.from_json` and `Policy.from_json` keep unit-fraction points."""
    real_table, real_policy = tt.Table.from_json, tt.Policy.from_json
    view = SimpleNamespace(**{k: v for k, v in vars(tt).items() if not k.startswith("__")})
    view.Table = _Reader(tt.Table, lambda d: table_from_json(tt, real_table, d))
    view.Policy = _Reader(tt.Policy, lambda d, widths="exact": policy_from_json(tt, real_policy, d, widths))
    return view
