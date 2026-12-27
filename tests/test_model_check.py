"""Tests for core/rooms/model_check.py (no openstudio)."""

import pytest

from test_rebuild_core import box, shell
from zonal.core.rooms.model_check import Surface, check


def room(name="r", outline=None, z0=0.0, z1=3.0, skip=()):
    faces = shell(outline or box(0, 0, 5, 4), z0, z1)  # floor, roof, walls
    return [Surface(f"{name}{i}", name, f) for i, f in enumerate(faces) if i not in skip]


def kinds(*args, **kw):
    return {f.kind: f for f in check(*args, **kw)}


def test_closed_room_has_no_problems():
    assert check(room()) == []


@pytest.mark.parametrize(("skip", "kind"), [(0, "FLOOR_MISSING"), (1, "ROOF_MISSING")])
def test_floor_and_roof_have_to_match(skip, kind):
    found = kinds(room(skip=[skip]))
    assert set(found) == {kind}
    assert found[kind].size == pytest.approx(20.0, rel=0.03) and found[kind].cause == "UNKNOWN"
    assert found[kind].objects == [f"r{1 - skip}"]


def test_half_a_roof_is_missing():
    half = Surface("half", "r", [(0, 0, 3), (2.5, 0, 3), (2.5, 4, 3), (0, 4, 3)])
    assert kinds([*room(skip=[1]), half])["ROOF_MISSING"].size == pytest.approx(10.0, rel=0.05)


def test_sloped_roof_matches_its_floor():
    faces = room(skip=[1, 3, 5])
    roof = Surface("roof", "r", [(0, 0, 3), (5, 0, 5), (5, 4, 5), (0, 4, 3)])
    walls = [Surface("a", "r", [(5, 0, 0), (5, 4, 0), (5, 4, 5), (5, 0, 5)]), Surface("b", "r", faces[-1].polygon)]
    assert not {"ROOF_MISSING", "FLOOR_MISSING", "WALL_MISSING"} & set(
        kinds([*faces, roof, *walls, *room(skip=[0, 1])])
    )


def test_missing_part_is_looked_for_in_shell_and_neighbour():
    shells = {"r": {"faces": shell(box(0, 0, 5, 4)), "area": 20.0}}
    assert kinds(room(skip=[1]), shells=shells)["ROOF_MISSING"].cause == "SHELL"
    above = room("up", z0=3.0, z1=6.0)
    assert kinds([*room(skip=[1]), *above])["ROOF_MISSING"].cause == "NEIGHBOUR"


def test_walls():
    assert kinds(room(skip=[3]))["WALL_MISSING"].size == pytest.approx(4.0)
    moved = [(5.2, 0, 0), (5.2, 4, 0), (5.2, 4, 3), (5.2, 0, 3)]
    found = kinds([*room(skip=[3]), Surface("w", "r", moved)])
    assert set(found) == {"WALL_OFFSET"} and found["WALL_OFFSET"].objects == ["w"]
    assert kinds([Surface("w", "r", moved)])["NO_LEVEL"].space == "r"


def test_gaps_in_the_floor():
    pieces = [
        Surface(f"f{i}", "r", [(*p, 0.0) for p in reversed(box(*b))])
        for i, b in enumerate([(0, 0, 2, 4), (2.2, 0, 5, 4)])
    ]
    found = kinds([*room(skip=[0]), *pieces])
    assert found["FLOOR_GAPS"].size == pytest.approx(4.0, abs=0.3) and "WALL_MISSING" not in found


def test_facing_the_wrong_way():
    faces = room(skip=[0])
    found = kinds([*faces, Surface("f", "r", room()[0].polygon[::-1])])
    assert set(found) == {"WRONG_SIDE"} and found["WRONG_SIDE"].objects == ["f"]


def test_overlap_and_stated_area():
    found = kinds([*room("a"), *room("b", box(3, 0, 8, 4))])
    assert found["OVERLAP"].size == pytest.approx(8.0, rel=0.1) and found["OVERLAP"].other == "b"
    assert kinds(room(), shells={"r": {"faces": [], "area": 30.0}})["FLOOR_AREA"].size == pytest.approx(10.0, abs=0.7)


def test_room_is_compared_with_its_shell():
    def size(outline, shell_outline, stated):
        found = kinds(room(outline=outline), shells={"r": {"faces": shell(shell_outline), "area": stated}})
        return found["FLOOR_AREA"].size if "FLOOR_AREA" in found else 0.0

    small = box(0, 0, 5, 4)
    assert size(small, small, 60.0) == size(small, small, 1.1) == 0.0  # odd values in the file do not count
    assert size(box(-0.4, -0.4, 5.4, 4.4), small, 20.0) == 0.0  # closed gaps to the neighbours
    assert size(small, box(0, 0, 8, 4), 32.0) == pytest.approx(10.0, abs=1.0)  # 3 m missing, less the strip
    assert size(box(0, 0, 8, 4), small, 20.0) == pytest.approx(10.0, abs=1.0)


def test_neighbours():
    a, b = room("a"), room("b", box(5.2, 0, 9, 4))
    found = kinds([*a, *b])
    assert set(found) == {"UNMATCHED"} and found["UNMATCHED"].size == pytest.approx(12.0)
    assert set(found["UNMATCHED"].objects) == {"a3", "b5"}
    wall, other = a[3], b[5]
    wall.adjacent = other.name
    assert set(kinds([*a, *b])) == {"PARTNER"}
    other.adjacent = wall.name
    assert check([*a, *b]) == []


def test_openings():
    a, b = room("a"), room("b", box(5, 0, 9, 4))
    a[3].adjacent, b[5].adjacent = "b5", "a3"
    window = [(5, 1, 1), (5, 2, 1), (5, 2, 2), (5, 1, 2)]
    one = Surface("w", "a", window, parent="a3", adjacent="v")
    two = Surface("v", "b", window[::-1], parent="b5", adjacent="w")
    assert check([*a, *b], [one, two]) == []
    assert kinds([*a, *b], [one])["OPENING_PARTNER"].objects == ["w"]
    large = Surface("w", "a", [(0, 0, 1), (6, 0, 1), (6, 0, 2), (0, 0, 2)], parent="a2")
    assert set(kinds([*a, *b], [large])) == {"OPENING_WALL"}
    assert set(kinds([*a, *b], [Surface("w", "a", window)])) == {"OPENING_WALL"}


def test_same_room_is_listed():
    faces = room()
    faces[1].same_room = True
    assert kinds(faces)["SAME_ROOM"].objects == ["r1"]


@pytest.mark.parametrize("step", [1, -1])
def test_surfaces_on_top_of_each_other(step):
    again = Surface("again", "r", [(5, 0, 0), (5, 2, 0), (5, 2, 3), (5, 0, 3)][::step])
    found = kinds([*room(), again])
    assert set(found) == {"DOUBLED"} and found["DOUBLED"].size == pytest.approx(6.0)
    assert "again" in found["DOUBLED"].objects and len(found["DOUBLED"].objects) == 2


def test_wall_pieces_side_by_side_are_not_doubled():
    pieces = [Surface(n, "r", [(5, a, 0), (5, b, 0), (5, b, 3), (5, a, 3)]) for n, a, b in (("a", 0, 2), ("b", 2, 4))]
    assert check([*room(skip=[3]), *pieces]) == []
