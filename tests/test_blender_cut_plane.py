"""In-process Blender tests for blender/edit/cut_plane.py (cut by plane)."""

import math

import pytest

from conftest import requires_bpy
from test_blender_cleanup import SQUARE, add_surface, assert_closed, make_space
from test_blender_modeling import _boxes, _mesh_object
from test_blender_storeys import NEXT, wall_at, zs
from test_blender_surface_ops import bc, select

pytestmark = requires_bpy


def add_plane(bpy, points, name="cutter"):
    """An untyped plane outside every space, made the active object."""
    ob = add_surface(bpy, bpy.context.scene.collection, points, name)
    bpy.context.view_layer.objects.active = ob
    return ob


def upright(x, y0=-1, y1=4):
    return [(x, y0, -1), (x, y1, -1), (x, y1, 9), (x, y0, 9)]


def level(z, x0=-1, x1=5):
    return [(x0, -1, z), (x1, -1, z), (x1, 4, z), (x0, 4, z)]


def cut(bpy, **kw):
    assert bpy.ops.object.zonal_cut_plane("INVOKE_DEFAULT", **kw) == {"FINISHED"}


def parts_of(bpy):
    return [bpy.data.collections[n] for n in ("a", "a 1")]


def volume(col):
    """Enclosed volume, positive if every face points outwards."""
    from zonal.core.geom.geometry import cross, dot

    total = 0.0
    for ob in col.objects:
        p = [tuple(ob.matrix_world @ v.co) for v in ob.data.vertices]
        total += sum(dot(p[0], cross(p[i], p[i + 1])) for i in range(1, len(p) - 1)) / 6
    return total


def test_wall_divides_a_room(clean_scene):
    bpy = clean_scene
    a = make_space(bpy, SQUARE, name="a")
    a.zonal.buildingStory, a.zonal.spaceType, a.zonal.thermalZone = "Level 1", "Office", "Z"
    add_plane(bpy, upright(1))
    cut(bpy)
    parts = parts_of(bpy)
    assert "cutter" not in bpy.data.objects
    for c, size in zip(parts, (9, 27)):
        assert len(c.objects) == 6 and abs(volume(c) - size) < 1e-3
        assert_closed(c)
    walls = [wall_at(c, 1) for c in parts]
    assert [o.zonal.surfaceType for o in walls] == ["Wall", "Wall"]
    assert walls[0].zonal.adjacentSurface == walls[1] and walls[1].zonal.adjacentSurface == walls[0]
    assert [c.zonal.buildingStory for c in parts] == ["Level 1", "Level 1"]
    assert [c.zonal.spaceType for c in parts] == ["Office", "Office"]
    assert [c.zonal.thermalZone for c in parts] == ["Z", "a 1"]


def test_level_updates_story_and_copies_the_zone(clean_scene):
    bpy = clean_scene
    from zonal.blender.panels.inspector import ensure_item, get_item

    sc = bpy.context.scene
    a, b = make_space(bpy, SQUARE, name="a", height=6.0), make_space(bpy, NEXT, name="b")
    for o in b.objects:
        o.location.z = 3
    a.zonal.buildingStory, b.zonal.buildingStory, a.zonal.thermalZone = "Ground", "Upper", "Z"
    zone = ensure_item(sc, "ThermalZone", "Z")
    zone.multiplier = 3
    plane = add_plane(bpy, level(3.1, x1=4))
    cut(bpy, scope="ALL", remove_plane=False)
    parts = parts_of(bpy)
    assert [zs(c) for c in parts] == [{0, 3.1}, {3.1, 6}]
    assert [c.zonal.buildingStory for c in parts] == ["Ground", "Upper"]
    assert get_item(sc, "ThermalZone", "a 1").multiplier == 3
    assert plane.name in bpy.data.objects and "b 1" not in bpy.data.collections


def test_new_story_name_and_same_zone(clean_scene):
    bpy = clean_scene
    a, b = make_space(bpy, SQUARE, name="a", height=6.0), make_space(bpy, NEXT, name="b", height=6.0)
    for c in (a, b):
        c.zonal.buildingStory, c.zonal.thermalZone = "Level 1", "Z"
    add_plane(bpy, level(3, x1=9))
    cut(bpy, scope="ALL", new_zone=False)
    assert {bpy.data.collections[n].zonal.buildingStory for n in ("a 1", "b 1")} == {"Level 2"}
    assert {c.zonal.thermalZone for c in bpy.data.collections} == {"Z"}


def test_sloped_plane_makes_an_attic(clean_scene):
    bpy = clean_scene
    make_space(bpy, SQUARE, name="a", height=6.0)
    add_plane(bpy, [(-1, -1, 2.5), (5, -1, 2.5), (5, 4, 5), (-1, 4, 5)])
    cut(bpy)
    parts = parts_of(bpy)
    for c in parts:
        assert len(c.objects) == 6
        assert_closed(c)
    assert abs(volume(parts[0]) + volume(parts[1]) - 72) < 1e-3
    lid = next(o for o in parts[0].objects if o.zonal.surfaceType == "RoofCeiling")
    assert bc(lid) == "Surface" and lid.zonal.adjacentSurface.zonal.surfaceType == "Floor"
    assert 0.8 < lid.data.polygons[0].normal.z < 0.99


@pytest.mark.parametrize("turn", [20, 70, 110, 200, 290])
def test_turned_and_moved_plane(clean_scene, turn):
    bpy = clean_scene
    make_space(bpy, SQUARE, name="a")
    plane = add_plane(bpy, [(-9, -9, 0), (9, -9, 0), (9, 9, 0), (-9, 9, 0)])
    plane.rotation_euler, plane.location = (math.radians(turn), 0, math.radians(35)), (2, 1.5, 1.5)
    cut(bpy)
    parts = parts_of(bpy)
    assert abs(sum(map(volume, parts)) - 36) < 1e-2 and min(map(volume, parts)) > 1
    for c in parts:
        assert any(bc(o) == "Surface" for o in c.objects)


@pytest.mark.parametrize("add, left", [({"Floor"}, {"Floor"}), ({"RoofCeiling"}, {"RoofCeiling"}), (set(), set())])
def test_choose_the_added_surfaces(clean_scene, add, left):
    bpy = clean_scene
    make_space(bpy, SQUARE, name="a", height=6.0)
    before = set(bpy.data.objects.keys())
    add_plane(bpy, level(3))
    cut(bpy, add=add)
    made = [o for n in set(bpy.data.objects.keys()) - before if zs_of(o := bpy.data.objects[n]) == {3}]
    assert {o.zonal.surfaceType for o in made} == left and all(bc(o) == "Adiabatic" for o in made)


def zs_of(ob):
    return {round(v.co.z, 3) for v in ob.data.vertices}


def test_reach_and_scope(clean_scene):
    bpy = clean_scene
    a = make_space(bpy, SQUARE, name="a")
    make_space(bpy, NEXT, name="b")
    make_space(bpy, [(20, 0), (24, 0), (24, 3), (20, 3)], name="c")

    def names():
        return sorted(c.name for c in bpy.data.collections)

    plane = add_plane(bpy, level(1.5, x0=0, x1=4))  # ends exactly at the walls of a
    cut(bpy, scope="ALL", remove_plane=False)
    assert names() == ["a", "a 1", "b", "c"]
    # without its edges, but only the selected space
    select(bpy, next(o for o in bpy.data.collections["b"].objects), plane)
    cut(bpy, limit=False, remove_plane=False)
    assert names() == ["a", "a 1", "b", "b 1", "c"]
    # only the plane is selected: the entire model
    select(bpy, plane)
    cut(bpy, limit=False)
    assert names() == ["a", "a 1", "b", "b 1", "c", "c 1"]
    assert len(a.objects) == 6


def test_neighbour_window_and_a_plane_inside_the_space(clean_scene):
    bpy = clean_scene
    a, b = make_space(bpy, SQUARE, name="a", height=6.0), make_space(bpy, NEXT, name="b", height=6.0)
    bpy.ops.object.zonal_match_surfaces(mode="MATCH", scope="ALL")
    wall = wall_at(a, 0)
    window = add_surface(bpy, a, [(0, 1, 1), (0, 1, 5), (0, 2, 5), (0, 2, 1)], "window")
    window.zonal.surfaceType, window.zonal.parentSurface = "FixedWindow", wall
    plane = add_surface(bpy, a, level(3, x1=4), "cutter")  # drawn into the collection of the space
    select(bpy, wall, plane)
    cut(bpy, remove_plane=False)
    assert [c.name for c in plane.users_collection] == [bpy.context.scene.collection.name]
    windows = [o for o in bpy.data.objects if o.zonal.surfaceType == "FixedWindow"]
    assert len(windows) == 2
    assert all(o.zonal.parentSurface.users_collection[0] == o.users_collection[0] for o in windows)
    shared = [o for o in b.objects if bc(o) == "Surface"]
    assert {o.zonal.adjacentSurface.users_collection[0].name for o in shared} == {"a", "a 1"}


def test_surface_of_the_model_as_plane(clean_scene):
    bpy = clean_scene
    make_space(bpy, SQUARE, name="a", height=6.0)
    b = make_space(bpy, NEXT, name="b")
    roof = next(o for o in b.objects if o.name.startswith("roof"))
    roof.zonal.surfaceType = "RoofCeiling"
    bpy.context.view_layer.objects.active = roof
    cut(bpy, scope="ALL", limit=False)
    assert [zs(c) for c in parts_of(bpy)] == [{0, 3}, {3, 6}]
    assert roof.name in b.objects and len(b.objects) == 6


def test_only_cut_mesh_and_messages(clean_scene):
    bpy = clean_scene
    a = make_space(bpy, SQUARE, name="a")
    plane = add_plane(bpy, upright(1))
    cut(bpy, split=False, scope="ALL", remove_plane=False)
    assert len(a.objects) == 10 and len(bpy.data.collections) == 1
    for o in list(a.objects):
        bpy.data.objects.remove(o)
    bpy.context.view_layer.update()
    mass = _mesh_object(bpy, "mass", *_boxes((0, 0, 0, 4, 3, 6)))
    select(bpy, mass, plane)
    cut(bpy, remove_plane=False)
    assert len(mass.data.polygons) == 11
    # by name, as from the redo panel; and without a usable plane
    select(bpy, mass)
    assert bpy.ops.object.zonal_cut_plane(plane="missing") == {"FINISHED"}
    assert bpy.ops.object.zonal_cut_plane(plane="cutter", split=False) == {"FINISHED"}
    assert len(mass.data.polygons) == 11 and "cutter" not in bpy.data.objects


def test_options_panel_names_real_properties(clean_scene):
    from unittest.mock import MagicMock

    from zonal.blender.edit.cut_plane import OBJECT_OT_zonal_cut_plane as Op

    op = MagicMock()
    Op.draw(op, None)
    drawn = [c.args[1] for c in op.mock_calls if c[0].endswith("prop")]
    assert sorted(drawn) == sorted(Op.__annotations__)
