"""Tests for core/osm/gbxml_ground.py (no openstudio)."""

import pytest

from zonal.core.osm.gbxml_ground import correct_ground


def run(tmp_path, file_type, condition, rooms='<AdjacentSpaceId spaceIdRef="r"/>', openings=0, imported=True):
    path = tmp_path / "a.xml"
    path.write_text(
        f'<gbXML xmlns="http://www.gbxml.org/schema"><Surface id="s" surfaceType="{file_type}">{rooms}'
        f"{'<Opening/>' * openings}</Surface></gbXML>"
    )
    surface = {"name": "s", "kind": "surface", "props": {"outsideBoundaryCondition": condition}}
    windows = [{"name": "w", "kind": "subsurface", "props": {"surfaceName": "s"}}] * openings
    notes = correct_ground(path, [surface, *windows] if imported else [])
    return surface["props"], notes


@pytest.mark.parametrize("file_type", ["SlabOnGrade", "UndergroundSlab", "UndergroundWall"])
def test_ground_by_type(tmp_path, file_type):
    props, notes = run(tmp_path, file_type, "Outdoors")
    assert props == {"outsideBoundaryCondition": "Ground", "sunExposure": "NoSun", "windExposure": "NoWind"}
    assert len(notes) == 1


@pytest.mark.parametrize("file_type", ["RaisedFloor", "ExposedFloor", "Roof", "ExteriorWall"])
def test_outdoors_by_type(tmp_path, file_type):
    props, notes = run(tmp_path, file_type, "Ground")
    assert (props["outsideBoundaryCondition"], props["sunExposure"]) == ("Outdoors", "SunExposed") and len(notes) == 1


@pytest.mark.parametrize(
    ("file_type", "condition"),
    [
        ("SlabOnGrade", "Ground"),
        ("SlabOnGrade", "Surface"),
        ("RaisedFloor", "Adiabatic"),
        ("InteriorFloor", "Outdoors"),
    ],
)
def test_other_surfaces_stay(tmp_path, file_type, condition):
    assert run(tmp_path, file_type, condition) == ({"outsideBoundaryCondition": condition}, [])


def test_underground_wall_with_a_window_stays_outdoors(tmp_path):
    props, notes = run(tmp_path, "UndergroundWall", "Outdoors", openings=1)
    assert props["outsideBoundaryCondition"] == "Outdoors" and "windows" in notes[0]


def test_surface_without_a_room_is_named(tmp_path):
    _, notes = run(tmp_path, "ExteriorWall", "", rooms="<AdjacentSpaceId/>", openings=2, imported=False)
    assert "no room" in notes[0] and "2 opening" in notes[0] and notes[0].endswith(": s")
    assert run(tmp_path, "Shade", "", rooms="", imported=False)[1] == []
