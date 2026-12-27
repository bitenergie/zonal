"""Base surfaces loaded from OSM text (large models) give the same model as creating them one by one."""

import pytest

openstudio = pytest.importorskip("openstudio")

from zonal.core.geom.geometry import polygon_normal_unit
from zonal.core.osm.gltf_reader import Face, GltfScene
from zonal.core.osm.osm_builder import BuildOptions, build_model


def quad(x0, y0, z0, x1, y1, z1):
    """A rectangle: one of x / y / z is constant."""
    if z0 == z1:
        return [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0)]
    if y0 == y1:
        return [(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)]
    return [(x0, y0, z0), (x0, y1, z0), (x0, y1, z1), (x0, y0, z1)]


def scene():
    """Two rooms side by side: a shared wall, an out-of-plane window, a sliver face, a wall with a hole in the extras."""
    faces = []

    def add(name, poly, **extras):
        faces.append(Face(name, poly, extras, node_name=name))

    for room, x0 in (("Room A", 0.0), ("Room B", 4.0)):
        common = {"spaceName": room, "thermalZoneName": f"{room} Zone", "buildingStoryName": "Story 1"}
        add(f"{room} Floor", quad(x0, 0, 0, x0 + 4, 3, 0)[::-1], surfaceType="Floor", **common)
        add(f"{room} Roof", quad(x0, 0, 3, x0 + 4, 3, 3), surfaceType="RoofCeiling", **common)
        add(f"{room} South", quad(x0, 0, 0, x0 + 4, 0, 3), surfaceType="Wall", **common)
        add(f"{room} North", quad(x0, 3, 0, x0 + 4, 3, 3)[::-1], surfaceType="Wall", **common)
    add(
        "A East",
        quad(4, 0, 0, 4, 3, 3),
        surfaceType="Wall",
        spaceName="Room A",
        outsideBoundaryCondition="Surface",
        outsideBoundaryConditionObjectName="B West",
        constructionName="Partition",
    )
    add(
        "B West",
        quad(4, 0, 0, 4, 3, 3)[::-1],
        surfaceType="Wall",
        spaceName="Room B",
        outsideBoundaryCondition="Surface",
        outsideBoundaryConditionObjectName="A East",
        constructionName="Partition",
    )
    add("A West", quad(0, 0, 0, 0, 3, 3)[::-1], surfaceType="Wall", spaceName="Room A", sunExposure="NoSun")
    add("B East", quad(8, 0, 0, 8, 3, 3), surfaceType="Wall", spaceName="Room B")
    add("Collapsed", [(0, 0, 0), (1, 0, 0), (1, 0, 0), (0, 0, 0)], surfaceType="Wall", spaceName="Room A")
    add("Upside Floor", quad(0, 0, 0, 4, 3, 0), surfaceType="Floor", spaceName="Room A")  # faces up: fixed
    add(
        "Window",
        [(1, 0, 1), (3, 0, 1), (3, 0, 2), (1, 0, 2)],
        surfaceType="FixedWindow",
        surfaceName="Room A South",
        spaceName="Room A",
    )
    add(
        "Door",
        [(2.5, 0, 0.0), (3.5, 0, 0.0), (3.5, 0, 2.2), (2.5, 0, 2.2)],
        surfaceType="Door",
        surfaceName="Room A South",
        subSurfaceName="Front Door",
        constructionName="Door Construction",
        spaceName="Room A",
    )
    add("Stray", [(30, 30, 1), (31, 30, 1), (31, 30, 2), (30, 30, 2)], surfaceType="FixedWindow", spaceName="Room A")
    add("Same Size", quad(8, 0, 0, 8, 3, 3), surfaceType="FixedWindow", surfaceName="B East", spaceName="Room B")
    add(
        "Sliver",
        [(1, 0, 1), (2, 0, 1), (3, 0, 1), (3, 0, 1.0000000001)],
        surfaceType="FixedWindow",
        surfaceName="Room A South",
        spaceName="Room A",
    )  # collinear: a normal but no area
    add("Skylight", [(5, 1, 3), (7, 1, 3), (7, 2, 3), (5, 2, 3)], surfaceType="Skylight", spaceName="Room B")
    return GltfScene(faces=faces, scene_extras={})


def signature(model):
    surfaces = {}
    for s in model.getSurfaces():
        verts = [(round(p.x(), 6), round(p.y(), 6), round(p.z(), 6)) for p in s.vertices()]
        surfaces[s.nameString()] = (
            s.surfaceType(),
            s.space().get().nameString(),
            s.outsideBoundaryCondition(),
            s.sunExposure(),
            s.windExposure(),
            s.adjacentSurface().get().nameString() if s.adjacentSurface().is_initialized() else None,
            s.construction().get().nameString() if s.construction().is_initialized() else None,
            tuple(verts),
        )
    spaces = {
        sp.nameString(): (
            sp.thermalZone().get().nameString() if sp.thermalZone().is_initialized() else None,
            sp.buildingStory().get().nameString() if sp.buildingStory().is_initialized() else None,
        )
        for sp in model.getSpaces()
    }
    subs = {
        s.nameString(): (
            s.subSurfaceType(),
            s.surface().get().nameString(),
            s.multiplier(),
            s.construction().get().nameString() if s.construction().is_initialized() else None,
            tuple((round(p.x(), 6), round(p.y(), 6), round(p.z(), 6)) for p in s.vertices()),
        )
        for s in model.getSubSurfaces()
    }
    return surfaces, spaces, subs


def build(threshold):
    model, report = build_model(scene(), BuildOptions(y_up=False, bulk_surfaces=threshold))
    return model, report


def test_bulk_equals_one_by_one():
    slow, slow_report = build(10**9)
    fast, fast_report = build(0)
    assert signature(fast) == signature(slow)
    assert sorted(fast_report.warnings) == sorted(slow_report.warnings)
    assert fast_report.surfaces == slow_report.surfaces == 13
    assert fast_report.sub_surfaces == slow_report.sub_surfaces == 4
    assert not any("OSM text" in w for w in fast_report.warnings)
    assert any("Sliver" in w and "no area" in w for w in fast_report.warnings)
    assert any("Collapsed" in w for w in fast_report.warnings)  # geometry repairs ran once
    assert sum("Upside Floor" in w for w in fast_report.warnings) == 1
    floor = next(s for s in fast.getSurfaces() if s.nameString() == "Upside Floor")
    assert polygon_normal_unit([(p.x(), p.y(), p.z()) for p in floor.vertices()])[2] < 0


def test_bulk_keeps_the_callers_model():
    model = openstudio.model.Model()
    kept = openstudio.model.Space(model)
    kept.setName("Existing")
    build_model(scene(), BuildOptions(y_up=False, bulk_surfaces=0, base_model=model))
    assert len(model.getSurfaces()) == 13 and len(model.getSubSurfaces()) == 4
    assert sorted(s.nameString() for s in model.getSpaces()) == ["Existing", "Room A", "Room B"]


def test_bulk_falls_back_for_clashing_names():
    model = openstudio.model.Model()
    openstudio.model.Space(model).setName("Room A")
    built, report = build_model(scene(), BuildOptions(y_up=False, bulk_surfaces=0, base_model=model))
    assert len(built.getSurfaces()) == 13
    assert "Room A 1" in {s.nameString() for s in built.getSpaces()}  # as before: OpenStudio makes the name unique
    assert not any("OSM text" in w for w in report.warnings)


def test_bulk_sub_surface_names_that_clash_are_created_one_by_one():
    faces = scene().faces
    faces.append(
        Face(
            "Window 2",
            [(2.2, 0, 1), (2.4, 0, 1), (2.4, 0, 2), (2.2, 0, 2)],
            {"surfaceType": "FixedWindow", "surfaceName": "Room A South", "subSurfaceName": "Window"},
        )
    )
    model, report = build_model(GltfScene(faces=faces, scene_extras={}), BuildOptions(y_up=False, bulk_surfaces=0))
    slow, slow_report = build_model(
        GltfScene(faces=faces, scene_extras={}), BuildOptions(y_up=False, bulk_surfaces=10**9)
    )
    assert signature(model) == signature(slow)
    assert len(model.getSubSurfaces()) == 5 and sorted(report.warnings) == sorted(slow_report.warnings)


@pytest.mark.parametrize("bulk", [0, 1])
@pytest.mark.parametrize("condition", ["Adiabatic", "Ground"])
def test_openings_of_surfaces_without_outdoors_are_kept(bulk, condition):
    """OpenStudio removes the sub surfaces of a surface when it becomes Adiabatic or Ground."""
    faces = scene()
    south = next(f for f in faces.faces if f.name == "Room A South")
    south.extras["outsideBoundaryCondition"] = condition
    model, _report = build_model(faces, BuildOptions(bulk_surfaces=bulk))
    assert {"Window", "Front Door"} <= {s.nameString() for s in model.getSubSurfaces()}
