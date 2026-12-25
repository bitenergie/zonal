"""In-process Blender tests for blender/rebuild.py."""

import json

from conftest import requires_bpy
from test_blender_cleanup import SQUARE, add_surface, assert_closed, make_space, polygons

pytestmark = requires_bpy

NEXT = [(4.3, 0), (8, 0), (8, 3), (4.3, 3)]


def xs(col):
    return sorted({p[0] for poly in polygons(col) for p in poly})


def test_rebuild_closes_the_gap_and_matches(clean_scene):
    bpy = clean_scene
    a, b = make_space(bpy, SQUARE, name="a"), make_space(bpy, NEXT, name="b")
    wall = next(o for o in a.objects if all(v.co.x == 4 for v in o.data.vertices))
    wall.name = "east"
    wall.zonal.constructionName = "Brick"
    window = add_surface(bpy, a, [(4, 1, 1), (4, 2, 1), (4, 2, 2), (4, 1, 2)], "window")
    window.zonal.surfaceType = "FixedWindow"
    window.zonal.parentSurface = wall
    assert bpy.ops.object.zonal_rebuild_rooms(scope="ALL") == {"FINISHED"}
    for col in (a, b):
        walls = [o for o in col.objects if o.name != "window"]
        assert len(walls) == 6
    assert xs(a)[-1] == xs(b)[0] == 4.15
    east = bpy.data.objects["east"]
    assert east.zonal.outsideBoundaryCondition == "Surface" and east.zonal.adjacentSurface.name in b.objects
    assert window.zonal.parentSurface == east
    assert {round(window.data.vertices[i].co.x, 3) for i in range(4)} == {4.15}


def test_rebuild_keeps_boundary_conditions(clean_scene):
    bpy = clean_scene
    a = make_space(bpy, SQUARE, name="a")
    make_space(bpy, NEXT, name="b")
    floor = next(o for o in a.objects if all(v.co.z == 0 for v in o.data.vertices))
    south = next(o for o in a.objects if all(v.co.y == 0 for v in o.data.vertices))
    west = next(o for o in a.objects if all(v.co.x == 0 for v in o.data.vertices))
    floor.name, south.name, west.name = "floor", "south", "west"
    floor.zonal.outsideBoundaryCondition = "Ground"
    south.zonal.outsideBoundaryCondition = "Adiabatic"
    west.zonal.outsideBoundaryCondition = "Outdoors"
    west.zonal.sunExposure = "NoSun"
    assert bpy.ops.object.zonal_rebuild_rooms(scope="ALL") == {"FINISHED"}
    floor, south, west = (bpy.data.objects[n] for n in ("floor", "south", "west"))
    assert floor.zonal.outsideBoundaryCondition == "Ground"
    assert south.zonal.outsideBoundaryCondition == "Adiabatic"
    assert west.zonal.outsideBoundaryCondition == "Outdoors" and west.zonal.sunExposure == "NoSun"


def test_rebuild_from_shell_geometry(clean_scene):
    bpy = clean_scene
    col = make_space(bpy, SQUARE, name="a")
    shell = polygons(col)
    col["zonal_shell"] = json.dumps({"faces": shell, "area": 12.0})
    for ob in list(col.objects)[:2]:  # surfaces missing in the imported model
        bpy.data.objects.remove(ob)
    assert bpy.ops.object.zonal_rebuild_rooms(scope="ALL") == {"FINISHED"}
    assert len(col.objects) == 6
    assert_closed(col)


def test_rebuild_takes_only_the_selected_rooms(clean_scene):
    bpy = clean_scene
    a, b = make_space(bpy, SQUARE, name="a"), make_space(bpy, NEXT, name="b")
    for ob in bpy.context.scene.objects:
        ob.select_set(False)
    ids = lambda col: {o.session_uid for o in col.objects}
    old_a, old_b = ids(a), ids(b)
    assert bpy.ops.object.zonal_rebuild_rooms() == {"FINISHED"}  # nothing selected: nothing changes
    assert ids(a) == old_a and ids(b) == old_b
    a.objects[0].select_set(True)
    assert bpy.ops.object.zonal_rebuild_rooms() == {"FINISHED"}
    assert not ids(a) & old_a and ids(b) == old_b


def test_align_walls_moves_the_surfaces_and_windows(clean_scene):
    bpy = clean_scene
    a, b = make_space(bpy, SQUARE, name="a"), make_space(bpy, NEXT, name="b")
    wall = next(o for o in a.objects if all(v.co.x == 4 for v in o.data.vertices))
    wall.name = "east"
    window = add_surface(bpy, a, [(4, 1, 1), (4, 2, 1), (4, 2, 2), (4, 1, 2)], "window")
    window.zonal.surfaceType = "FixedWindow"
    window.zonal.parentSurface = wall
    before = {o.session_uid for o in bpy.context.scene.objects}
    assert bpy.ops.object.zonal_align_walls(scope="ALL") == {"FINISHED"}
    assert {o.session_uid for o in bpy.context.scene.objects} == before  # nothing replaced
    assert window.zonal.parentSurface == wall
    assert {round(window.data.vertices[i].co.x, 3) for i in range(4)} == {4.15}
    assert wall.zonal.outsideBoundaryCondition == "Surface"
    bpy.data.objects.remove(window)
    assert xs(a)[-1] == xs(b)[0] == 4.15
    assert_closed(a)


def test_align_walls_leaves_unselected_rooms(clean_scene):
    bpy = clean_scene
    a, b = make_space(bpy, SQUARE, name="a"), make_space(bpy, NEXT, name="b")
    for ob in bpy.context.scene.objects:
        ob.select_set(ob.users_collection[0] == a)
    other = xs(b)
    assert bpy.ops.object.zonal_align_walls() == {"FINISHED"}
    assert xs(b) == other
    assert xs(a)[-1] == other[0]
