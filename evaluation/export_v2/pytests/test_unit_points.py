"""`frac +-1` points are read as Lean reads them, without an engine edit (`export_v2/unit_points.py`)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from export_v2 import engine, unit_points  # noqa: E402

# k = 2, three points. r1 = [0,1] is the row of inf; r1 - r0 = [-1,1] is the row of frac -1 (and not of int -1, which is [1,-1]).
OPS = [["phaseProduct", 0], ["phaseProduct", 1], ["addScaled", 1, 0, -1, 0], ["phaseProduct", 1], ["addScaled", 1, 0, 1, 0]]


@pytest.fixture(scope="module")
def eng():
    return engine.load()


@pytest.fixture(scope="module")
def raw():
    """The engine's own, unwrapped tables module."""
    return engine.load().tcost.tables


def table(eng, points):
    return eng.tables.Table.from_json({"mode": "PhaseProduct", "k": 2, "point_order": points, "operations": OPS})


def policy(points):
    return {"mode": "PhaseProduct", "name": "u", "bands": [{"threshold": 0, "k": 2, "point_order": points, "operations": OPS}]}


def test_the_engine_itself_still_refuses_the_table_lean_accepts(raw):
    """The engine is untouched, so the bug is still there; the loader's view is what fixes it."""
    with pytest.raises(raw.TableError, match=r"register \[-1, 1\] != expectedRow\(-1\) = \[1, -1\]"):
        raw.Table.from_json({"mode": "PhaseProduct", "k": 2, "point_order": ["0", "inf", "-1/1"], "operations": OPS})


@pytest.mark.parametrize("spelling", ["-1/1", ["frac", -1], ("frac", -1)])
def test_a_table_that_consumes_frac_minus_one_replays(eng, spelling):
    assert table(eng, ["0", "inf", spelling]).point_order[2] == ("frac", -1)


def test_the_unit_fraction_round_trips_through_the_policy_json(eng):
    P = eng.tables.Policy.from_json(policy(["0", "inf", "-1/1"]))
    assert P.to_json()["bands"][0]["point_order"] == ["0", "inf", "-1/1"]
    again = eng.tables.Policy.from_json(P.to_json())
    assert again.bands[0].table.digest == P.bands[0].table.digest


def test_the_same_program_still_does_not_replay_for_int_minus_one(eng, raw):
    with pytest.raises(raw.TableError, match=r"register \[-1, 1\] != expectedRow\(-1\) = \[1, -1\]"):
        table(eng, ["0", "inf", "-1"])


@pytest.mark.parametrize("pair", [("-1", "-1/1"), ("-1/1", "-1")])
def test_int_and_frac_of_the_same_unit_are_one_point_for_distinctness(eng, raw, pair):
    """C1 as Lean's Nodup: distinct after normalization."""
    with pytest.raises(raw.TableError, match="duplicate points"):
        table(eng, [pair[0], pair[1], "0"])


def test_the_two_rows_of_minus_one_differ_for_an_even_k(raw):
    assert raw.expected_row(4, ("frac", -1)) == [-1, 1, -1, 1] and raw.expected_row(4, ("int", -1)) == [1, -1, 1, -1]


def test_a_table_that_spells_no_unit_fraction_is_the_engines_own_call(eng, raw):
    """No unit fraction: the same call, the same object kind, the same digest."""
    doc = {"mode": "PhaseProduct", "k": 2, "point_order": ["0", "inf", "1"], "operations": [["phaseProduct", 0], ["phaseProduct", 1], ["addScaled", 1, 0, 0, 0], ["phaseProduct", 1], ["addScaled", 1, 0, 1, 0]]}
    try:
        a = raw.Table.from_json(doc)
    except raw.TableError as e:
        with pytest.raises(raw.TableError, match=str(e)[:30]):
            eng.tables.Table.from_json(doc)
        return
    assert type(eng.tables.Table.from_json(doc)) is raw.Table and eng.tables.Table.from_json(doc).digest == a.digest


def test_other_errors_are_the_engines_own(eng, raw):
    with pytest.raises(raw.TableError, match="needs 3 points"):
        table(eng, ["0", "-1/1"])
    with pytest.raises(raw.TableError, match="unreadable point"):
        table(eng, ["0", "inf", "-1/x"])


def test_the_view_builds_the_engines_own_objects(eng, raw):
    t = table(eng, ["0", "inf", "-1/1"])
    assert type(t) is raw.Table
    band = eng.tables.Band(0, t)
    P = eng.tables.Policy(mode=eng.tables.PAIR, name="x", bands=(band,))
    assert type(P) is raw.Policy
    assert eng.tables.PAIR == raw.PAIR and eng.tables.Policy.constant == raw.Policy.constant


def test_normalise_accepts_the_policy_and_it_prices(eng):
    import intake_v2
    pj = intake_v2.normalise(policy(["0", "inf", "-1/1"]))
    assert pj["bands"][0]["point_order"] == ["0", "inf", "-1/1"]
    assert unit_points.spells_unit_fraction(pj["bands"][0])
