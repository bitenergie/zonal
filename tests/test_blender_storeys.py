"""In-process Blender tests for blender/edit/storeys.py (cut by storey height, joined copies)."""

import pytest

from conftest import requires_bpy
from test_blender_cleanup import SQUARE, add_surface, assert_closed, make_space, polygons
from test_blender_modeling import _boxes, _mesh_object
from test_blender_surface_ops import bc, select

pytestmark = requires_bpy

NEXT = [(4, 0), (8, 0), (8, 3), (4, 3)]


def wall_at(col, x):
    return next(o for o in col.objects if all(abs(v.co.x - x) < 1e-6 for v in o.data.vertices))


def zs(col):
    return {p[2] for poly in polygons(col) for p in poly}


def test_split_space_into_storeys(clean_scene):
    bpy = clean_scene
    col = make_space(bpy, SQUARE, name="a", height=9.0)
    wall = wall_at(col, 0)
    wall.zonal.constructionName = "Brick"
    window = add_surface(bpy, col, [(0, 1, 1), (0, 1, 5), (0, 2, 5), (0, 2, 1)], "window")
    window.zonal.surfaceType, window.zonal.parentSurface = "FixedWindow", wall
    col.zonal.spaceType, col.zonal.floorArea = "Office", 12.0
    sensor = bpy.data.objects.new("sensor", None)
    sensor.location = (1, 1, 4)
    col.objects.link(sensor)
    assert bpy.ops.object.zonal_cut_storeys(height=3.0) == {"FINISHED"}
    parts = [bpy.data.collections[n] for n in ("a", "a 1", "a 2")]
    assert "sensor" in parts[1].objects
    bpy.data.objects.remove(sensor)
    assert [zs(c) for c in parts] == [{0, 1, 3}, {3, 5, 6}, {6, 9}]
    assert [c.zonal.buildingStory for c in parts] == ["Story 1", "Story 2", "Story 3"]
    assert {c.zonal.spaceType for c in parts} == {"Office"}
    assert not any(c.zonal.is_property_set("floorArea") for c in parts)
    for c in parts:
        for o in [o for o in c.objects if o.type == "MESH" and o.zonal.parentSurface]:
            assert o.zonal.parentSurface.name in c.objects and o.zonal.parentSurface.zonal.constructionName == "Brick"
    windows = [o for o in bpy.data.objects if o.zonal.surfaceType == "FixedWindow"]
    assert len(windows) == 2
    for o in windows:
        bpy.data.objects.remove(o)
    for c in parts:
        assert len(c.objects) == 6
        assert_closed(c)
    roof = next(o for o in parts[0].objects if o.zonal.surfaceType == "RoofCeiling")
    assert bc(roof) == "Surface" and roof.zonal.adjacentSurface.name in parts[1].objects
    assert roof.data.polygons[0].normal.z > 0.99 and roof.zonal.adjacentSurface.data.polygons[0].normal.z < -0.99


def test_neighbour_is_cut_along_and_stays_matched(clean_scene):
    bpy = clean_scene
    a, b = make_space(bpy, SQUARE, name="a", height=6.0), make_space(bpy, NEXT, name="b", height=6.0)
    bpy.ops.object.zonal_match_surfaces(mode="MATCH", scope="ALL")
    assert bc(wall_at(a, 4)) == "Surface"
    select(bpy, wall_at(a, 0))  # only space a
    assert bpy.ops.object.zonal_cut_storeys() == {"FINISHED"}
    assert "b 1" not in bpy.data.collections and len(b.objects) == 7
    shared = [o for o in b.objects if bc(o) == "Surface"]
    assert {o.zonal.adjacentSurface.users_collection[0].name for o in shared} == {"a", "a 1"}


def test_cut_only_selected_surfaces(clean_scene):
    bpy = clean_scene
    col = make_space(bpy, SQUARE, name="a", height=6.0)
    select(bpy, wall_at(col, 0))
    assert bpy.ops.object.zonal_cut_storeys(split=False) == {"FINISHED"}
    assert len(col.objects) == 7 and len(bpy.data.collections) == 1


def test_minimum_height_ground_floor_and_open_space(clean_scene):
    bpy = clean_scene
    col = make_space(bpy, SQUARE, name="a", height=3.3)
    bpy.ops.object.zonal_cut_storeys(scope="ALL")
    assert len(bpy.data.collections) == 1 and len(col.objects) == 6
    bpy.data.objects.remove(wall_at(col, 0))
    bpy.ops.object.zonal_cut_storeys(scope="ALL", height=1.0, ground=2.0)
    assert len(bpy.data.collections) == 1 and zs(col) == {0, 2, 3.3}  # not closed: only cut


def test_cut_mesh_then_create_spaces(clean_scene):
    bpy = clean_scene
    ob = _mesh_object(bpy, "mass", *_boxes((0, 0, 0, 4, 3, 6)))
    ob.location.z = 10
    bpy.context.view_layer.update()
    select(bpy, ob)
    assert bpy.ops.object.zonal_cut_storeys() == {"FINISHED"}
    assert len(ob.data.polygons) == 11 and {round(v.co.z, 4) for v in ob.data.vertices} == {0, 3, 6}
    assert bpy.ops.object.zonal_spaces_from_mesh() == {"FINISHED"}
    assert sorted(c.name for c in bpy.data.collections) == ["Story 1 Space 1", "Story 2 Space 1"]


@pytest.mark.parametrize("by, names", [("SPACE", 4), ("STOREY", 2), ("MODEL", 1)])
def test_join(clean_scene, by, names):
    bpy = clean_scene
    from zonal.blender.io.exporters import default_space_overrides
    from zonal.blender.panels.inspector import space_names

    make_space(bpy, SQUARE, name="a", height=6.0)
    make_space(bpy, NEXT, name="b", height=6.0)
    bpy.ops.object.zonal_match_surfaces(mode="MATCH", scope="ALL")
    bpy.ops.object.zonal_cut_storeys(scope="ALL")
    before = set(bpy.data.objects.keys())
    spaces = space_names(bpy.context.scene)
    for _ in range(2):  # the second run replaces the copies
        assert bpy.ops.object.zonal_join_geometry(by=by) == {"FINISHED"}
        made = [bpy.data.objects[n] for n in set(bpy.data.objects.keys()) - before]
        assert len(made) == names
    assert before <= set(bpy.data.objects.keys())
    # coincident interior faces become one, and vertices are shared
    faces = {"SPACE": 24, "STOREY": 22, "MODEL": 20}[by]
    assert sum(len(o.data.polygons) for o in made) == faces
    assert space_names(bpy.context.scene) == spaces  # no new spaces, never exported
    assert not set(default_space_overrides(bpy.context.scene.objects)) & {o.name for o in made}
    bpy.ops.object.zonal_join_geometry(by=by, interior=False)
    made = [bpy.data.objects[n] for n in set(bpy.data.objects.keys()) - before]
    assert sum(len(o.data.polygons) for o in made) == {"SPACE": 24, "STOREY": 20, "MODEL": 16}[by]


def test_join_selection_openings_and_missing_story(clean_scene):
    bpy = clean_scene
    a = make_space(bpy, SQUARE, name="a")
    make_space(bpy, NEXT, name="b")
    window = add_surface(bpy, a, [(0, 1, 1), (0, 1, 2), (0, 2, 2), (0, 2, 1)], "window")
    window.zonal.surfaceType = "FixedWindow"
    select(bpy, wall_at(a, 0))
    bpy.ops.object.zonal_join_geometry(scope="SELECTED", openings=False)
    col = bpy.data.collections["Zonal - Joined Spaces"]
    assert [(o.name, len(o.data.polygons)) for o in col.objects] == [("a Joined", 6)]
    select(bpy, wall_at(a, 0))
    bpy.ops.object.zonal_join_geometry(scope="SELECTED")
    assert len(col.objects["a Joined"].data.polygons) == 7
    bpy.ops.object.zonal_join_geometry(by="STOREY")
    assert "Zonal - Joined Storeys" not in bpy.data.collections


def test_join_keeps_materials_transforms_and_the_source(clean_scene):
    bpy = clean_scene
    a = make_space(bpy, SQUARE, name="a")
    red, blue = bpy.data.materials.new("red"), bpy.data.materials.new("blue")
    floor = next(o for o in a.objects if o.data.vertices[0].co.z == 0 and o.data.polygons[0].normal.z < -0.9)
    for o in a.objects:
        o.data.materials.append(blue if o is floor else red)
    floor.scale.x, floor.location.x = -1, 4  # mirrored: covers the same area
    bpy.context.view_layer.update()
    before = polygons(a)
    bpy.ops.object.zonal_join_geometry()
    me = bpy.data.objects["a Joined"].data
    assert len(me.vertices) == 8 and polygons(a) == before
    (down,) = [p for p in me.polygons if abs(p.normal.z) > 0.9 and p.center.z < 1e-6]
    assert me.materials[down.material_index] == blue
    assert {me.materials[p.material_index] for p in me.polygons if p != down} == {red}
