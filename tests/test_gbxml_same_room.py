"""Tests for core/osm/gbxml_same_room.py (no openstudio)."""

import pytest

from test_rebuild_core import box, shell
from zonal.core.geom.geometry import polygon_area, polygon_normal_unit
from zonal.core.osm.gbxml_same_room import SAME_ROOM_KEY, match_neighbours, same_room_surfaces

LEVEL = lambda outline, z: [(*p, z) for p in outline]
ROOM = shell(box(0, 0, 5, 4))
ROOF = LEVEL(box(0, 0, 5, 4), 3.0)


def surface(name, points, rooms=("r", "r"), kind="Air", inner=""):
    loop = "".join(
        "<CartesianPoint>" + "".join(f"<Coordinate>{c}</Coordinate>" for c in p) + "</CartesianPoint>" for p in points
    )
    adjacent = "".join(f'<AdjacentSpaceId spaceIdRef="{r}"/>' for r in rooms)
    return (
        f'<Surface id="{name}" surfaceType="{kind}">{adjacent}<PlanarGeometry><PolyLoop>{loop}</PolyLoop>'
        f"</PlanarGeometry>{inner}</Surface>"
    )


def kept(faces):
    props = {"spaceName": "r", "thermalZoneName": "z", "surfaceType": "Wall", "constructionName": "c"}
    return [
        {"name": f"k{i}", "kind": "surface", "space": "r", "polygon": [list(p) for p in f], "props": dict(props)}
        for i, f in enumerate(faces)
    ]


def run(tmp_path, *surfaces, faces, shell_faces=ROOM):
    path = tmp_path / "a.xml"
    path.write_text(f'<gbXML xmlns="http://www.gbxml.org/schema" lengthUnit="Meters">{"".join(surfaces)}</gbXML>')
    return same_room_surfaces(path, {"r": {"faces": shell_faces, "area": 20, "volume": 60}}, kept(faces))


def without(z):
    return [f for f in ROOM if any(p[2] != z for p in f)]


@pytest.mark.parametrize("points", [ROOF, ROOF[::-1]])
def test_missing_roof_comes_back_adiabatic_and_faces_out(tmp_path, points):
    added, notes = run(tmp_path, surface("roof", points, inner="<Opening/>"), faces=without(3.0))
    (roof,) = added
    assert polygon_normal_unit(roof["polygon"])[2] == pytest.approx(1.0)
    props = roof["props"]
    assert (props["surfaceType"], props["outsideBoundaryCondition"]) == ("RoofCeiling", "Adiabatic")
    assert (props["spaceName"], props["thermalZoneName"], props[SAME_ROOM_KEY]) == ("r", "z", "Air")
    assert "constructionName" not in props
    assert len(notes) == 2 and "opening" in notes[1]


def test_floor_and_wall_come_back(tmp_path):
    floor, wall = LEVEL(box(0, 0, 5, 4), 0.0), [(5, 0, 0), (5, 4, 0), (5, 4, 3), (5, 0, 3)]
    faces = [f for f in without(0.0) if any(p[0] != 5 for p in f)]
    added, _ = run(tmp_path, surface("f", floor), surface("w", wall, kind="InteriorWall"), faces=faces)
    assert {o["props"]["surfaceType"] for o in added} == {"Floor", "Wall"}
    assert {o["name"]: round(polygon_normal_unit(o["polygon"])[2]) for o in added} == {"f": -1, "w": 0}


def test_surface_of_a_kept_one_is_not_doubled(tmp_path):
    assert run(tmp_path, surface("again", LEVEL(box(0, 0, 5, 4), 3.1)), faces=ROOM)[0] == []


def test_surface_inside_the_room_is_left_out(tmp_path):
    wall = [(2, 0, 0), (2, 3, 0), (2, 3, 3), (2, 0, 3)]
    added, notes = run(tmp_path, surface("free", wall), faces=ROOM)
    assert added == [] and "inside a room" in notes[0]


def test_slab_within_a_room_is_no_second_floor(tmp_path):
    """The shell leaves out a thick slab, but the file has only one surface for it."""
    tall = shell(box(0, 0, 5, 4), 0.0, 7.0)
    slab = shell(box(1, 1, 4, 3), 3.0, 4.0)
    added, notes = run(tmp_path, surface("slab", LEVEL(box(1, 1, 4, 3), 4.0)), faces=tall, shell_faces=[*tall, *slab])
    assert added == [] and "inside a room" in notes[0]


def test_wrong_facing_neighbours_do_not_matter(tmp_path):
    faces = [f[::-1] for f in without(3.0)]
    assert len(run(tmp_path, surface("roof", ROOF), faces=faces)[0]) == 1


def test_surfaces_between_two_rooms_are_not_touched(tmp_path):
    assert run(tmp_path, surface("roof", ROOF, rooms=("r", "s")), surface("o", ROOF, rooms=("r",)), faces=ROOM) == (
        [],
        [],
    )


def test_room_without_shell_is_reported(tmp_path):
    added, notes = run(tmp_path, surface("roof", ROOF, rooms=("x", "x")), faces=ROOM)
    assert added == [] and "left out" in notes[0]


def flat(name, space, outline, z, up, condition, new=False):
    props = {
        "surfaceType": "RoofCeiling" if up else "Floor",
        "outsideBoundaryCondition": condition,
        "constructionName": "c",
    }
    if new:
        props[SAME_ROOM_KEY] = "Air"
    polygon = [[*p, z] for p in (outline if up else outline[::-1])]
    return {"name": name, "kind": "surface", "space": space, "polygon": polygon, "props": props}


def below(outline, z=3.3, condition="Outdoors", space="up", **kw):
    return [
        flat("roof", "r", box(0, 0, 5, 4), 3.0, True, "Adiabatic", new=True),
        flat("floor", space, outline, z, False, condition, **kw),
    ]


@pytest.mark.parametrize("kw", [{}, {"condition": "Adiabatic", "new": True}])
def test_room_behind_is_matched_across_the_slab(kw):
    objects = below(box(0, 0, 5, 4), **kw)
    before = [o["polygon"] for o in objects]
    (note,) = match_neighbours(objects)
    assert "20 m²" in note and [o["polygon"] for o in objects] == before
    assert [o["props"]["outsideBoundaryConditionObjectName"] for o in objects] == ["floor", "roof"]
    for o in objects:
        assert o["props"]["outsideBoundaryCondition"] == "Surface"
        assert SAME_ROOM_KEY not in o["props"] and "constructionName" not in o["props"]


def test_partly_overlapping_surfaces_are_split_in_their_own_planes():
    objects = below(box(2, 0, 9, 4))
    match_neighbours(objects)
    found = {}
    for o in objects:
        assert [p[2] for p in o["polygon"]] == pytest.approx([3.0 if o["space"] == "r" else 3.3] * len(o["polygon"]))
        assert polygon_normal_unit(o["polygon"])[2] == pytest.approx(1 if o["space"] == "r" else -1)
        found[o["space"], o["props"]["outsideBoundaryCondition"]] = polygon_area(o["polygon"])
    assert found == {
        ("r", "Surface"): pytest.approx(12),
        ("up", "Surface"): pytest.approx(12),
        ("r", "Adiabatic"): pytest.approx(8),
        ("up", "Outdoors"): pytest.approx(16),
    }
    assert len({o["name"] for o in objects}) == 4
    by_name = {o["name"]: o for o in objects}
    for o in objects:
        if other := o["props"].get("outsideBoundaryConditionObjectName"):
            assert by_name[other]["props"]["outsideBoundaryConditionObjectName"] == o["name"]
        else:
            assert o["props"]["constructionName"] == "c"


@pytest.mark.parametrize(
    "objects",
    [
        below(box(0, 0, 5, 4), z=3.6),  # too far
        below(box(0, 0, 5, 4), condition="Ground"),
        below(box(0, 0, 5, 4), condition="Surface"),
        below(box(0, 0, 5, 4), space="r"),
        below(box(4.95, 0, 9, 4)),  # a narrow strip
        [
            *below(box(0, 0, 5, 4)),
            {"name": "w", "kind": "subsurface", "space": "up", "polygon": [], "props": {"surfaceName": "floor"}},
        ],
    ],
)
def test_other_surfaces_are_not_matched(objects):
    assert match_neighbours(objects) == []
    assert objects[0]["props"]["outsideBoundaryCondition"] == "Adiabatic"


def test_the_nearest_room_is_taken():
    objects = [*below(box(0, 0, 5, 4)), flat("near", "mid", box(0, 0, 5, 4), 3.1, False, "Outdoors")]
    match_neighbours(objects)
    assert objects[0]["props"]["outsideBoundaryConditionObjectName"] == "near"
    assert objects[1]["props"]["outsideBoundaryCondition"] == "Outdoors"
