"""Tests for core/gbxml_facing.py (no openstudio)."""

import pytest

from test_rebuild_core import box, shell
from zonal.core.gbxml_facing import correct_facing
from zonal.core.geometry import polygon_normal_unit

ROOM = shell(box(0, 0, 5, 4))
FLOOR = [(*p, 0.0) for p in box(0, 0, 5, 4)][::-1]  # faces down, out of the room
ROOF = [(*p, 3.0) for p in box(0, 0, 5, 4)]  # faces up


def thing(points, surface_type, kind="surface", **props):
    return {
        "name": kind,
        "kind": kind,
        "space": "r",
        "polygon": [list(p) for p in points],
        "props": {"surfaceType": surface_type, **props},
    }


def run(*objects, faces=ROOM, path=None):
    before = [[*map(tuple, o["polygon"])] for o in objects]
    notes = correct_facing(path, {"r": {"faces": faces}}, list(objects))
    turned = [[*map(tuple, o["polygon"])] != b for o, b in zip(objects, before)]
    return [o["props"]["surfaceType"] for o in objects], turned, notes


def test_right_surfaces_are_not_touched():
    assert run(thing(FLOOR, "Floor"), thing(ROOF, "RoofCeiling")) == (["Floor", "RoofCeiling"], [False, False], [])


@pytest.mark.parametrize(("points", "kind", "up"), [(FLOOR, "Floor", -1), (ROOF, "RoofCeiling", 1)])
def test_surface_inside_out_is_turned_and_keeps_its_type(points, kind, up):
    surface = thing(points[::-1], kind)
    types, turned, notes = run(surface)
    assert (types, turned, len(notes)) == ([kind], [True], 1)
    assert polygon_normal_unit(surface["polygon"])[2] == pytest.approx(up)


@pytest.mark.parametrize(
    ("points", "wrong", "right"), [(ROOF, "Floor", "RoofCeiling"), (FLOOR, "RoofCeiling", "Floor")]
)
def test_wrong_type_is_corrected_without_turning(points, wrong, right):
    types, turned, notes = run(thing(points, wrong))
    assert (types, turned, len(notes)) == ([right], [False], 1)


def test_skylight_turns_with_its_roof():
    pane = [(*p, 3.0) for p in box(1, 1, 2, 2)]
    inside_out = thing(pane[::-1], "Skylight", "subsurface", surfaceName="surface")
    right = thing(pane, "Skylight", "subsurface", surfaceName="surface")
    _, turned, _ = run(thing(ROOF[::-1], "RoofCeiling"), inside_out, right)
    assert turned == [True, True, False]


@pytest.mark.parametrize(("in_file", "condition"), [("Roof", "Outdoors"), ("UndergroundCeiling", "Ground")])
def test_only_a_roof_turned_over_leaves_the_ground(tmp_path, in_file, condition):
    path = tmp_path / "a.xml"
    path.write_text(
        f'<gbXML xmlns="http://www.gbxml.org/schema"><Surface id="surface" surfaceType="{in_file}"/></gbXML>'
    )
    roof = thing(ROOF[::-1], "RoofCeiling", outsideBoundaryCondition="Ground", sunExposure="NoSun")
    run(roof, path=path)
    assert roof["props"]["outsideBoundaryCondition"] == condition
    assert roof["props"]["sunExposure"] == ("SunExposed" if condition == "Outdoors" else "NoSun")


EAST = [(5, 0, 0), (5, 4, 0), (5, 4, 3), (5, 0, 3)]  # faces out of the room


@pytest.mark.parametrize("points", [EAST, EAST[::-1]])
def test_wall_ends_up_facing_out(points):
    wall = thing(points, "Wall")
    pane = thing(
        [(5, 1, 1), (5, 2, 1), (5, 2, 2), (5, 1, 2)][:: 1 if points is EAST else -1], "FixedWindow", "subsurface"
    )
    pane["props"]["surfaceName"] = "surface"
    types, turned, notes = run(wall, pane)
    assert (
        types == ["Wall", "FixedWindow"] and turned == [points is not EAST] * 2 and len(notes) == (points is not EAST)
    )
    assert polygon_normal_unit(wall["polygon"])[0] == polygon_normal_unit(pane["polygon"])[0] == pytest.approx(1)


@pytest.mark.parametrize("swapped", [True, False])
def test_shared_wall_is_turned_only_if_both_sides_are_wrong(swapped):
    """Rooms side by side with their surfaces swapped, or two rooms that overlap."""
    a = thing(EAST[::-1], "Wall", outsideBoundaryConditionObjectName="b")
    b = {**thing(EAST, "Wall", outsideBoundaryConditionObjectName="a"), "name": "b", "space": "s"}
    a["name"] = "a"
    other = shell(box(5, 0, 9, 4)) if swapped else ROOM
    notes = correct_facing(None, {"r": {"faces": ROOM}, "s": {"faces": other}}, [a, b])
    assert [round(polygon_normal_unit(o["polygon"])[0]) for o in (a, b)] == ([1, -1] if swapped else [-1, 1])
    assert len(notes) == swapped


def test_wall_of_a_narrow_pier_is_not_turned():
    """A slot of the room in front of the wall, the rest of the room close behind it."""
    faces = [*shell(box(0, 0, 4.5, 4)), *shell(box(5, 0, 5.1, 4))]
    assert run(thing(EAST[::-1], "Wall"), faces=ROOM)[1] == [True]
    assert run(thing(EAST, "Wall"), faces=faces)[1] == [False]


def test_wall_away_from_its_room_is_not_turned():
    wall = [(x + 0.9, y, z) for x, y, z in EAST][::-1]  # the room begins 0.9 m in front of it
    assert run(thing(wall, "Wall"))[1] == [False]


def test_nothing_changes_where_the_shell_does_not_tell():
    far = [(x + 50, y, z) for x, y, z in ROOF]
    below_open_shell = [f for f in ROOM if any(p[2] != 3.0 for p in f)]  # without a roof
    assert run(thing(far, "Floor")) == (["Floor"], [False], [])
    assert run(thing(FLOOR[::-1], "Floor"), faces=below_open_shell) == (["Floor"], [False], [])
