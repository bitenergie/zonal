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


def ring_spaces(bpy):
    outlines = {
        "south": [(0, 0), (10, 0), (10, 4), (0, 4)],
        "north": [(0, 6), (10, 6), (10, 10), (0, 10)],
        "west": [(0, 4), (4, 4), (4, 6), (0, 6)],
        "east": [(6, 4), (10, 4), (10, 6), (6, 6)],
    }
    cols = {name: make_space(bpy, outline, name=name) for name, outline in outlines.items()}
    for col in cols.values():
        col.zonal.buildingStory = "Story 1"
        for ob in col.objects:
            if all(v.co.z == 0 for v in ob.data.vertices):
                ob.zonal.outsideBoundaryCondition = "Ground"
            elif any(v.co.z == 0 for v in ob.data.vertices):
                ob.zonal.outsideBoundaryCondition = "Outdoors"
    return cols


def test_rebuild_fills_an_empty_area(clean_scene):
    bpy = clean_scene
    ring_spaces(bpy)
    assert bpy.ops.object.zonal_rebuild_rooms(scope="ALL") == {"FINISHED"}
    new = bpy.data.collections["Empty Area 1"]
    assert_closed(new)
    assert new.zonal.buildingStory == "Story 1"
    walls = [o for o in new.objects if "wall" in o.name]
    assert len(walls) == 4
    assert all(o.zonal.outsideBoundaryCondition == "Surface" and o.zonal.adjacentSurface for o in walls)
    assert next(o for o in new.objects if "floor" in o.name).zonal.outsideBoundaryCondition == "Ground"
    assert set(bpy.context.selected_objects) == set(new.objects)
    assert bpy.ops.object.zonal_rebuild_rooms(scope="ALL", source="SURFACES") == {"FINISHED"}  # nothing left to fill
    assert "Empty Area 2" not in bpy.data.collections


def test_rebuild_without_filling(clean_scene):
    bpy = clean_scene
    ring_spaces(bpy)
    assert bpy.ops.object.zonal_rebuild_rooms(scope="ALL", fill=False) == {"FINISHED"}
    assert len(bpy.data.collections) == 4


def test_rebuild_sees_the_unselected_room_in_the_middle(clean_scene):
    bpy = clean_scene
    cols = ring_spaces(bpy)
    make_space(bpy, [(4, 4), (6, 4), (6, 6), (4, 6)], name="middle")
    for ob in bpy.context.scene.objects:
        ob.select_set(any(ob.name in c.objects for c in cols.values()))
    assert bpy.ops.object.zonal_rebuild_rooms() == {"FINISHED"}
    assert not any(c.name.startswith("Empty") for c in bpy.data.collections)


def shell_space(bpy):
    """A 4 x 3 m room whose stored shell is complete while one of its surfaces is missing."""
    from zonal.blender.rebuild import store_shell

    col = make_space(bpy, SQUARE, name="a")
    store_shell(col, polygons(col), 12.0, 36.0)
    bpy.data.objects.remove(col.objects[0])
    return col


def moved_box(col):
    points = [p for poly in polygons(col) for p in poly]
    return [round(f(p[i] for p in points), 2) for f in (min, max) for i in range(3)]


def test_shell_follows_a_moved_model(clean_scene):
    bpy = clean_scene
    col = shell_space(bpy)
    bpy.context.view_layer.objects.active = col.objects[0]
    bpy.ops.object.origin_set(type="ORIGIN_GEOMETRY")
    for step in ((-1000, 500, 20), (3, 0, 0)):  # also after a first rebuild
        for ob in col.objects:
            ob.location = [c + d for c, d in zip(ob.location, step)]
        bpy.context.view_layer.update()
        assert bpy.ops.object.zonal_rebuild_rooms(scope="ALL") == {"FINISHED"}
        assert_closed(col)
    assert moved_box(col) == [-997, 500, 20, -993, 503, 23]


def test_shell_follows_a_turned_model(clean_scene):
    from math import radians

    from mathutils import Matrix

    bpy = clean_scene
    col = shell_space(bpy)
    turn = Matrix.Translation((50, 0, 0)) @ Matrix.Rotation(radians(90), 4, "Z")
    for ob in col.objects:
        ob.matrix_world = turn @ ob.matrix_world
    bpy.context.view_layer.update()
    assert bpy.ops.object.zonal_rebuild_rooms(scope="ALL") == {"FINISHED"}
    assert moved_box(col)[:2] == [47, 0] and moved_box(col)[3:5] == [50, 4]


def test_shell_far_from_its_surfaces_is_not_used(clean_scene):
    bpy = clean_scene
    col = make_space(bpy, SQUARE, name="a")
    far = [[(x + 1000, y, z) for x, y, z in f] for f in polygons(col)]
    col["zonal_shell"] = json.dumps({"faces": far, "area": 12.0})  # stored before places were kept
    assert bpy.ops.object.zonal_rebuild_rooms(scope="ALL") == {"FINISHED"}
    assert moved_box(col) == [0, 0, 0, 4, 3, 3]
