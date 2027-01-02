"""In-process Blender tests for blender/edit/rebuild.py."""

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
        walls = [o for o in col.objects if o.zonal.parentSurface is None]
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


def test_filled_area_gets_its_own_zone(clean_scene):
    bpy = clean_scene
    cols = ring_spaces(bpy)
    cols["south"].zonal.thermalZone = "Office"
    cols["north"].zonal.thermalZone = "Empty Area 1"  # taken: a room never joins it by chance
    assert bpy.ops.object.zonal_rebuild_rooms(scope="ALL") == {"FINISHED"}
    assert bpy.data.collections["Empty Area 1"].zonal.thermalZone == "Empty Area 1 1"
    assert [cols[n].zonal.thermalZone for n in ("south", "north", "west")] == ["Office", "Empty Area 1", ""]


def test_filled_area_gets_no_zone_in_a_model_without_zones(clean_scene):
    bpy = clean_scene
    ring_spaces(bpy)
    assert bpy.ops.object.zonal_rebuild_rooms(scope="ALL") == {"FINISHED"}
    assert not bpy.data.collections["Empty Area 1"].zonal.thermalZone


def test_rebuild_corrects_the_type_of_floors_and_ceilings(clean_scene):
    bpy = clean_scene
    col = make_space(bpy, SQUARE, name="a")
    level = {o.data.vertices[0].co.z: o for o in col.objects if len({v.co.z for v in o.data.vertices}) == 1}
    floor, ceiling = (level[z].name for z in sorted(level))
    level[min(level)].zonal.surfaceType, level[max(level)].zonal.surfaceType = "RoofCeiling", "Floor"
    assert bpy.ops.object.zonal_rebuild_rooms(scope="ALL") == {"FINISHED"}
    assert bpy.data.objects[floor].zonal.surfaceType == "Floor"
    assert bpy.data.objects[ceiling].zonal.surfaceType == "RoofCeiling"


def window_to_the_middle(bpy):
    south = bpy.data.collections["south"]
    wall = next(o for o in south.objects if all(v.co.y == 4 for v in o.data.vertices))
    window = add_surface(bpy, south, [(5.5, 4, 1), (4.5, 4, 1), (4.5, 4, 2), (5.5, 4, 2)], "window")
    window.zonal.surfaceType = "FixedWindow"
    window.zonal.parentSurface = wall
    return window


def test_rebuild_fills_small_areas_with_windows(clean_scene, tmp_path):
    bpy = clean_scene
    ring_spaces(bpy)
    window_to_the_middle(bpy)
    for again in (False, True):  # the second run finds both windows and keeps them matched
        source = "SURFACES" if again else "SHELL"
        assert bpy.ops.object.zonal_rebuild_rooms(scope="ALL", source=source) == {"FINISHED"}
        new = bpy.data.collections["Empty Area 1"]
        subs = [o for o in bpy.context.scene.objects if o.zonal.parentSurface]
        assert len(subs) == 2
        other = next(o for o in subs if o.name in new.objects)
        window = next(o for o in subs if o is not other)
        assert other.zonal.adjacentSurface == window and window.zonal.adjacentSurface == other
        assert other.zonal.parentSurface.zonal.adjacentSurface == window.zonal.parentSurface
        assert [round(c, 3) for c in other.data.polygons[0].normal] == [0, -1, 0]
        if not again:
            assert set(bpy.context.selected_objects) == set(new.objects)

    import openstudio

    path = tmp_path / "out.osm"
    assert bpy.ops.export_scene.openstudio_osm(filepath=str(path)) == {"FINISHED"}
    model = openstudio.osversion.VersionTranslator().loadModel(openstudio.path(str(path))).get()
    found = model.getSubSurfaces()
    assert len(found) == 2 and all(s.adjacentSubSurface().is_initialized() for s in found)


def test_openings_are_divided_where_matching_split_the_wall(clean_scene):
    bpy = clean_scene
    from zonal.blender.edit.rebuild import _pair_openings

    a = make_space(bpy, [(0, 0), (4, 0), (4, 3), (0, 3)], name="a")
    make_space(bpy, [(4, 0), (8, 0), (8, 2), (4, 2)], name="new")  # covers 2 of the 3 m of the shared wall
    wall = next(o for o in a.objects if all(v.co.x == 4 for v in o.data.vertices))
    window = add_surface(bpy, a, [(4, 1, 1), (4, 2.5, 1), (4, 2.5, 2), (4, 1, 2)], "window")
    window.zonal.surfaceType = "FixedWindow"
    window.zonal.parentSurface = wall
    assert bpy.ops.object.zonal_match_surfaces(mode="MATCH", scope="ALL") == {"FINISHED"}
    (other,), _ = _pair_openings(bpy.context, {"new"}, 1e-3)
    area = lambda o: round(o.data.polygons[0].area, 3)
    inner = other.zonal.adjacentSurface
    (outer,) = [o for o in a.objects if o.zonal.parentSurface and o != inner]
    assert (area(other), area(inner), area(outer)) == (1.0, 1.0, 0.5)
    assert outer.zonal.adjacentSurface is None and outer.zonal.parentSurface.zonal.adjacentSurface is None


def test_openings_follow_the_pieces_of_a_split_wall(clean_scene):
    """A stair over two storeys: each door goes to its storey, one across the slab is divided."""
    bpy = clean_scene
    from zonal.blender.edit.surface_ops import _world_polygon

    stair = make_space(bpy, SQUARE, name="stair", height=6.0)
    make_space(bpy, NEXT, name="low", height=3.0)
    high = make_space(bpy, NEXT, name="high", height=3.0)
    for ob in high.objects:
        for v in ob.data.vertices:
            v.co.z += 3.0
    wall = next(o for o in stair.objects if all(v.co.x == 4 for v in o.data.vertices))
    west = next(o for o in high.objects if all(v.co.x < 4.31 for v in o.data.vertices))

    def door(col, host, name, x, y, z0, z1):
        ys = (y, y + 0.8) if col == stair else (y + 0.8, y)
        poly = [(x, ys[0], z0), (x, ys[1], z0), (x, ys[1], z1), (x, ys[0], z1)]
        ob = add_surface(bpy, col, poly, name)
        ob.zonal.surfaceType, ob.zonal.parentSurface = "Door", host
        return ob

    door(stair, wall, "lower", 4, 0.2, 0.1, 2.1)
    door(stair, wall, "upper", 4, 0.2, 3.1, 5.1)
    door(high, west, "other side", 4.3, 0.2, 3.1, 5.1)
    door(stair, wall, "across", 4, 1.5, 2.0, 4.0)
    assert bpy.ops.object.zonal_rebuild_rooms(scope="ALL") == {"FINISHED"}
    bpy.context.view_layer.update()
    doors = [o for o in stair.objects if o.zonal.parentSurface]
    assert len(doors) == 4
    heights = lambda o: {round(p[2], 3) for p in _world_polygon(o, o.data.polygons[0])}
    for o in doors:
        host = heights(o.zonal.parentSurface)
        assert min(host) <= min(heights(o)) and max(heights(o)) <= max(host)
    upper, other = bpy.data.objects["upper"], bpy.data.objects["other side"]
    assert upper.zonal.adjacentSurface == other and other.zonal.adjacentSurface == upper
    assert upper.zonal.parentSurface.zonal.adjacentSurface == other.zonal.parentSurface


def rebuilt_openings(bpy, there=None, linked=""):
    """Two rooms, a door (y 1 to 2) in the wall of a and one over `there` (y range) in b, after Rebuild Rooms."""
    a, b = make_space(bpy, SQUARE, name="a"), make_space(bpy, NEXT, name="b")
    made = {}
    for name, col, x, y in (("door", a, 4, (1, 2)), ("other", b, 4.3, there and there[::-1])):
        if y is None:
            continue
        wall = next(o for o in col.objects if all(abs(v.co.x - x) < 0.01 for v in o.data.vertices))
        made[name] = add_surface(bpy, col, [(x, y[0], 0.1), (x, y[1], 0.1), (x, y[1], 2), (x, y[0], 2)], name)
        made[name].zonal.surfaceType, made[name].zonal.parentSurface = "Door", wall
    if linked:  # one way only
        made[linked].zonal.outsideBoundaryCondition = "Surface"
        made[linked].zonal.adjacentSurface = next(o for n, o in made.items() if n != linked)
    assert bpy.ops.object.zonal_rebuild_rooms(scope="ALL") == {"FINISHED"}
    return [o for o in a.objects if o.zonal.parentSurface], [o for o in b.objects if o.zonal.parentSurface]


def assert_paired(door, other):
    assert door.zonal.adjacentSurface == other and other.zonal.adjacentSurface == door
    assert door.zonal.parentSurface.zonal.adjacentSurface == other.zonal.parentSurface
    assert door.data.polygons[0].normal.dot(other.data.polygons[0].normal) < -0.99


def test_one_sided_door_gets_a_partner(clean_scene):
    (door,), (other,) = rebuilt_openings(clean_scene)
    assert_paired(door, other)


def test_door_is_linked_with_a_slightly_different_one(clean_scene):
    (door,), (other,) = rebuilt_openings(clean_scene, there=(1.02, 2.02))
    assert other.name == "other"
    assert_paired(door, other)
    ys = [{round(v.co.y, 3) for v in o.data.vertices} for o in (door, other)]
    assert ys[0] == ys[1]


def test_new_partner_arrives_in_the_osm(clean_scene, tmp_path):
    """The partner must not carry the export name of the door it was copied from."""
    import pytest

    openstudio = pytest.importorskip("openstudio")
    bpy = clean_scene
    a = make_space(bpy, SQUARE, name="a")
    make_space(bpy, NEXT, name="b")
    door = add_surface(bpy, a, [(4, 1, 0.1), (4, 2, 0.1), (4, 2, 2), (4, 1, 2)], "door")
    door["subSurfaceName"] = "door"  # as the import does
    door.zonal.surfaceType = "Door"
    door.zonal.parentSurface = next(o for o in a.objects if all(v.co.x == 4 for v in o.data.vertices))
    assert bpy.ops.object.zonal_rebuild_rooms(scope="ALL") == {"FINISHED"}
    path = tmp_path / "out.osm"
    assert bpy.ops.export_scene.openstudio_osm(filepath=str(path)) == {"FINISHED"}
    model = openstudio.osversion.VersionTranslator().loadModel(openstudio.path(str(path))).get()
    doors = model.getSubSurfaces()
    assert len(doors) == 2 and all(d.adjacentSubSurface().is_initialized() for d in doors)


def test_one_way_link_is_repaired(clean_scene):
    (door,), (other,) = rebuilt_openings(clean_scene, there=(1.02, 2.02), linked="other")
    assert_paired(door, other)


def test_different_openings_on_both_sides_are_trimmed_and_paired(clean_scene):
    doors, others = rebuilt_openings(clean_scene, there=(1.5, 2.9))
    assert len(doors) == len(others) == 2
    spans = []
    for door in doors:
        assert_paired(door, door.zonal.adjacentSurface)
        ys = {round(v.co.y, 3) for v in door.data.vertices}
        spans.append((min(ys), max(ys)))
    assert sorted(spans) == [(1, 1.5), (1.5, 2.9)]  # the larger one stays


def test_rebuild_keeps_a_courtyard_of_the_given_size(clean_scene):
    bpy = clean_scene
    ring_spaces(bpy)
    window_to_the_middle(bpy)
    assert bpy.ops.object.zonal_rebuild_rooms(scope="ALL", courtyard=4.0) == {"FINISHED"}
    assert "Empty Area 1" not in bpy.data.collections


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
    from zonal.blender.edit.rebuild import store_shell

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


def shell_of(bpy):
    obs = list(bpy.data.collections["Zonal - Exterior Shell"].objects)
    assert len(obs) == 1
    return obs[0]


def test_exterior_shell_is_one_mesh_beside_the_rooms(clean_scene):
    from zonal.blender.data.scene import collect_scene
    from zonal.blender.io.exporters import default_space_overrides

    bpy = clean_scene
    a, b = make_space(bpy, SQUARE, name="a"), make_space(bpy, NEXT, name="b")
    before = (polygons(a), polygons(b), {o.session_uid for o in bpy.context.scene.objects})
    for _ in range(2):  # the second run replaces the mesh
        assert bpy.ops.object.zonal_exterior_shell(scope="ALL") == {"FINISHED"}
        ob = shell_of(bpy)
        assert_closed(bpy.data.collections["Zonal - Exterior Shell"])
        assert len(ob.data.polygons) == 6 and len(ob.data.vertices) == 8
        assert [round(d, 3) for d in ob.dimensions] == [8, 3, 3]
        assert bpy.context.selected_objects == [ob]
    assert (polygons(a), polygons(b)) == before[:2]
    assert {o.session_uid for o in bpy.context.scene.objects} - {ob.session_uid} == before[2]
    overrides = default_space_overrides(bpy.context.scene.objects)
    exported = {f.name for f in collect_scene(bpy.context, overrides).faces}
    assert a.objects[0].name in exported and ob.name not in exported
    assert bpy.ops.object.zonal_rebuild_rooms(scope="ALL") == {"FINISHED"}  # it is no room
    assert len(ob.data.polygons) == 6


def test_exterior_shell_keeps_other_objects_in_its_collection(clean_scene):
    bpy = clean_scene
    make_space(bpy, SQUARE, name="a")
    bpy.ops.object.zonal_exterior_shell(scope="ALL")
    own = bpy.data.objects.new("mine", None)
    bpy.data.collections["Zonal - Exterior Shell"].objects.link(own)
    bpy.ops.object.zonal_exterior_shell(scope="ALL")
    assert {o.name for o in bpy.data.collections["Zonal - Exterior Shell"].objects} == {"mine", "Exterior Shell"}


def test_exterior_shell_of_the_selection(clean_scene):
    bpy = clean_scene
    a, _ = make_space(bpy, SQUARE, name="a"), make_space(bpy, NEXT, name="b")
    for ob in bpy.context.scene.objects:
        ob.select_set(False)
    assert bpy.ops.object.zonal_exterior_shell() == {"FINISHED"}
    assert "Zonal - Exterior Shell" not in bpy.data.collections
    a.objects[0].select_set(True)
    assert bpy.ops.object.zonal_exterior_shell() == {"FINISHED"}
    assert [round(d, 3) for d in shell_of(bpy).dimensions] == [4, 3, 3]


def test_exterior_shell_in_other_units(clean_scene):
    bpy = clean_scene
    bpy.context.scene.unit_settings.scale_length = 0.01
    big = lambda outline: [(100 * x, 100 * y) for x, y in outline]
    make_space(bpy, big(SQUARE), name="a", height=300.0)
    make_space(bpy, big(NEXT), name="b", height=300.0)
    # Blender limits the property to 2 units: the walls stay 30 cm apart, but both rooms are found
    assert bpy.ops.object.zonal_exterior_shell(scope="ALL") == {"FINISHED"}
    assert [round(d) for d in shell_of(bpy).dimensions] == [800, 300, 300]
    assert len(shell_of(bpy).data.polygons) == 12


def test_exterior_shell_keeps_only_large_courtyards(clean_scene):
    bpy = clean_scene
    ring_spaces(bpy)  # 2 x 2 m in the middle; with a window it can be a courtyard
    window_to_the_middle(bpy)
    assert bpy.ops.object.zonal_exterior_shell(scope="ALL") == {"FINISHED"}
    assert len(shell_of(bpy).data.polygons) == 6
    assert bpy.ops.object.zonal_exterior_shell(scope="ALL", courtyard=3.0) == {"FINISHED"}
    assert len(shell_of(bpy).data.polygons) > 6


def test_flat_face_with_thin_parts_is_exported_whole(clean_scene):
    """A window around a door whose left strip is 3 cm wide, a little out of plane as after a rebuild."""
    bpy = clean_scene
    from zonal.blender.data.scene import object_faces

    col = make_space(bpy, SQUARE, name="a")
    outline = [
        (32.3257, -26.5793, 5.6059),
        (32.3257, -26.5793, 8.0085),
        (32.3255, -23.6402, 8.0085),
        (32.3255, -23.6402, 5.6059),
        (32.3256, -24.62, 5.6059),
        (32.3256, -24.62, 7.7216),
        (32.3259, -26.5504, 7.7216),
        (32.3257, -26.5504, 5.6059),
    ]
    window = add_surface(bpy, col, outline, "window")
    bpy.context.view_layer.update()
    (face,) = object_faces(window, bpy.context.evaluated_depsgraph_get())
    assert face.name == "window" and len(face.polygon) == 8


def test_window_without_a_wall_goes_to_the_nearest_exterior_wall(clean_scene):
    """1.5 m in front of the wall and turned: beyond the normal reach. The wall to the next room is not used."""
    from zonal.blender import preferences

    bpy = clean_scene
    a, b = make_space(bpy, SQUARE, name="a"), make_space(bpy, NEXT, name="b")
    south = add_surface(bpy, a, [(1.5, -1.7, 1), (2.4, -1.3, 1), (2.4, -1.3, 2), (1.5, -1.7, 2)], "south window")
    east = add_surface(bpy, a, [(5.5, 1.1, 1), (5.5, 2.0, 1), (5.5, 2.0, 2), (5.5, 1.1, 2)], "east window")
    for ob in (south, east):
        ob.zonal.surfaceType = "FixedWindow"
        ob.zonal.parentSurface = a.objects[0]
    assert bpy.ops.object.zonal_rebuild_rooms(scope="ALL") == {"FINISHED"}
    wall = south.zonal.parentSurface
    assert south.name in a.objects and wall.name in a.objects
    assert {round(v.co.y, 3) for v in south.data.vertices} == {0}
    assert wall.zonal.outsideBoundaryCondition != "Surface"
    assert any("south window put on the nearest wall" in m for m in preferences.LAST_MESSAGES)
    assert east.zonal.parentSurface is None and east.name not in {*a.objects.keys(), *b.objects.keys()}


def test_wall_rising_above_the_ground_is_split(clean_scene):
    """A basement room with a separate ground wall and a wall with a window above it on the same side."""
    bpy = clean_scene
    a = make_space(bpy, SQUARE, name="a")
    south = next(o for o in a.objects if all(v.co.y == 0 for v in o.data.vertices))
    bpy.data.objects.remove(south)
    low = add_surface(bpy, a, [(0, 0, 0), (4, 0, 0), (4, 0, 1.2), (0, 0, 1.2)], "low")
    high = add_surface(bpy, a, [(0, 0, 1.2), (4, 0, 1.2), (4, 0, 3), (0, 0, 3)], "high")
    low.zonal.outsideBoundaryCondition, high.zonal.outsideBoundaryCondition = "Ground", "Outdoors"
    window = add_surface(bpy, a, [(1, 0, 1.6), (2, 0, 1.6), (2, 0, 2.4), (1, 0, 2.4)], "window")
    window.zonal.surfaceType, window.zonal.parentSurface = "FixedWindow", high
    assert bpy.ops.object.zonal_rebuild_rooms(scope="ALL") == {"FINISHED"}
    heights = {n: {round(v.co.z, 3) for v in bpy.data.objects[n].data.vertices} for n in ("low", "high")}
    assert heights == {"low": {0, 1.2}, "high": {1.2, 3}}
    assert bpy.data.objects["low"].zonal.outsideBoundaryCondition == "Ground"
    assert bpy.data.objects["high"].zonal.outsideBoundaryCondition == "Outdoors"
    assert window.zonal.parentSurface.name == "high"


def test_overlapping_windows_are_trimmed_alike_on_both_sides(clean_scene):
    from zonal.blender.edit import rebuild

    bpy = clean_scene
    a, b = make_space(bpy, SQUARE, name="a"), make_space(bpy, NEXT, name="b")
    wall = {4: next(o for o in a.objects if all(v.co.x == 4 for v in o.data.vertices))}
    wall[4.3] = next(o for o in b.objects if all(round(v.co.x, 3) == 4.3 for v in o.data.vertices))
    windows = {}
    for col, x, name, y0, y1, z0, z1 in (
        (a, 4, "a large", 0.5, 2.5, 0.5, 1.5),
        (b, 4.3, "b large", 0.5, 2.5, 0.5, 1.5),
        (a, 4, "a small", 0.5, 2.0, 1.2, 2.0),  # 30 cm behind the large one, and only in one room
        (b, 4.3, "b inside", 1.0, 1.5, 0.7, 1.2),
    ):
        y0, y1 = (y0, y1) if col == a else (y1, y0)  # facing out of its room
        windows[name] = add_surface(bpy, col, [(x, y0, z0), (x, y1, z0), (x, y1, z1), (x, y0, z1)], name)
        windows[name].zonal.surfaceType, windows[name].zonal.parentSurface = "FixedWindow", wall[x]
    assert bpy.ops.object.zonal_rebuild_rooms(scope="ALL") == {"FINISHED"}
    assert "b inside" not in bpy.data.objects
    small = bpy.data.objects["a small"]
    assert {round(v.co.z, 3) for v in small.data.vertices} == {1.5, 2.0}
    partner = small.zonal.adjacentSurface
    assert partner.name in b.objects and {round(v.co.z, 3) for v in partner.data.vertices} == {1.5, 2.0}
    assert bpy.data.objects["a large"].zonal.adjacentSurface.name == "b large"
    assert rebuild._trim_overlaps(bpy.context, 1.0, 1e-3) == []  # nothing left to trim


def _unchanged_room_and_neighbour(bpy):
    """Two matched rooms 30 cm apart with a door between them; only `a` is rebuilt (moved by half the gap)."""
    a, b = make_space(bpy, SQUARE, name="a"), make_space(bpy, NEXT, name="b")
    east = next(o for o in a.objects if all(v.co.x == 4 for v in o.data.vertices))
    west = next(o for o in b.objects if all(abs(v.co.x - 4.3) < 1e-5 for v in o.data.vertices))
    south = next(o for o in b.objects if all(v.co.y == 0 for v in o.data.vertices))
    east.name, west.name, south.name = "east", "west", "south"
    doors = []
    for col, wall, x in ((a, east, 4), (b, west, 4.3)):
        ring = [(x, 1, 0), (x, 2, 0), (x, 2, 2), (x, 1, 2)]
        door = add_surface(bpy, col, ring if x == 4 else ring[::-1], f"door {col.name}")
        door.zonal.surfaceType, door.zonal.parentSurface = "Door", wall
        doors.append(door)
    for one, two in ((east, west), doors):
        for x, y in ((one, two), (two, one)):
            x.zonal.outsideBoundaryCondition, x.zonal.adjacentSurface = "Surface", y
    return a, b


def test_unchanged_room_is_matched_across_the_gap(clean_scene):
    bpy = clean_scene
    a, b = _unchanged_room_and_neighbour(bpy)
    for ob in bpy.context.scene.objects:
        ob.select_set(ob.users_collection[0] == a)
    before = xs(b)
    assert bpy.ops.object.zonal_rebuild_rooms(fill=False) == {"FINISHED"}
    east, west = bpy.data.objects["east"], bpy.data.objects["west"]
    assert xs(b) == before  # each stays in its plane
    assert east.zonal.adjacentSurface == west and west.zonal.adjacentSurface == east
    one, two = bpy.data.objects["door a"], bpy.data.objects["door b"]
    assert one.zonal.adjacentSurface == two and two.zonal.adjacentSurface == one
    assert {round(v.co.x, 3) for v in two.data.vertices} == {4.3}
    assert not any("zonal_inside" in o for o in bpy.data.objects)


def test_only_former_neighbours_are_matched_across_the_gap(clean_scene):
    bpy = clean_scene
    a, b = _unchanged_room_and_neighbour(bpy)
    for name in ("door a", "door b"):
        bpy.data.objects.remove(bpy.data.objects[name])
    for name in ("east", "west"):  # not matched before
        bpy.data.objects[name].zonal.outsideBoundaryCondition = "DEFAULT"
        bpy.data.objects[name].zonal.adjacentSurface = None
    for ob in bpy.context.scene.objects:
        ob.select_set(ob.users_collection[0] == a)
    bpy.ops.object.zonal_rebuild_rooms(fill=False)
    assert bpy.data.objects["west"].zonal.adjacentSurface is None


def _facade_with_a_column(bpy, x0, x1):
    """A room whose south wall is in three parts; the middle one, `x0` to `x1`, is adiabatic."""
    a = make_space(bpy, SQUARE, name="a")
    south = next(o for o in a.objects if all(v.co.y == 0 for v in o.data.vertices))
    bpy.data.objects.remove(south)
    for name, one, two in (("west bay", 0, x0), ("column", x0, x1), ("east bay", x1, 4)):
        wall = add_surface(bpy, a, [(one, 0, 0), (two, 0, 0), (two, 0, 3), (one, 0, 3)], name)
        wall.zonal.surfaceType = "Wall"
        wall.zonal.outsideBoundaryCondition = "Adiabatic" if name == "column" else "Outdoors"
    assert bpy.ops.object.zonal_rebuild_rooms(scope="ALL") == {"FINISHED"}
    (south,) = (o for o in a.objects if all(abs(v.co.y) < 1e-6 for v in o.data.vertices))
    return south.zonal.outsideBoundaryCondition


def test_facade_does_not_become_adiabatic_because_of_a_column(clean_scene):
    assert _facade_with_a_column(clean_scene, 1.9, 2.1) == "Outdoors"


def test_wall_that_is_mostly_adiabatic_stays_so(clean_scene):
    assert _facade_with_a_column(clean_scene, 0.5, 3.5) == "Adiabatic"


def roof_of(col):
    return next(o for o in col.objects if o.name.startswith("roof"))


def narrow_roof(bpy, col, x0, x1):
    """Replace the roof by one that stops short of the walls."""
    bpy.data.objects.remove(roof_of(col))
    return add_surface(bpy, col, [(x0, 0.2, 3), (x1, 0.2, 3), (x1, 2.8, 3), (x0, 2.8, 3)], "roof")


def test_close_roof_gaps_widens_the_roof_only(clean_scene):
    bpy = clean_scene
    col = make_space(bpy, SQUARE, name="a")
    roof = narrow_roof(bpy, col, 0.2, 3.8)
    walls = {o.name: [tuple(v.co) for v in o.data.vertices] for o in col.objects if o != roof}
    assert bpy.ops.object.zonal_close_roof_gaps(scope="ALL", gap=0.1) == {"FINISHED"}
    assert min(v.co.x for v in roof.data.vertices) > 0.1  # the gap is wider than that
    assert bpy.ops.object.zonal_close_roof_gaps(scope="ALL") == {"FINISHED"}
    assert {(round(v.co.x, 3), round(v.co.y, 3)) for v in roof.data.vertices} == {(x, y) for x, y in SQUARE}
    assert {o.name: [tuple(v.co) for v in o.data.vertices] for o in col.objects if o != roof} == walls
    assert_closed(col)


def test_close_roof_gaps_takes_the_selected_rooms(clean_scene):
    bpy = clean_scene
    a, b = make_space(bpy, SQUARE, name="a"), make_space(bpy, [(x + 10, y) for x, y in SQUARE], name="b")
    roofs = narrow_roof(bpy, a, 0.2, 3.8), narrow_roof(bpy, b, 10.2, 13.8)
    for ob in bpy.context.scene.objects:
        ob.select_set(False)
    assert bpy.ops.object.zonal_close_roof_gaps() == {"FINISHED"}  # nothing selected: nothing happens
    assert min(v.co.x for v in roofs[0].data.vertices) > 0.1
    roofs[0].select_set(True)
    assert bpy.ops.object.zonal_close_roof_gaps() == {"FINISHED"}
    assert round(min(v.co.x for v in roofs[0].data.vertices), 3) == 0
    assert round(min(v.co.x for v in roofs[1].data.vertices), 3) == 10.2


def test_widened_ceiling_without_partner_becomes_adiabatic(clean_scene):
    """Its shape no longer fits the other side; it must not be exposed to the outdoors."""
    bpy = clean_scene
    col = make_space(bpy, SQUARE, name="a")
    ceiling = narrow_roof(bpy, col, 0.2, 3.8)
    other = make_space(bpy, [(x + 20, y) for x, y in SQUARE], name="b")
    floor = next(o for o in other.objects if o.name.startswith("floor"))
    for ob, partner in ((ceiling, floor), (floor, ceiling)):
        ob.zonal.outsideBoundaryCondition = "Surface"
        ob.zonal.adjacentSurface = partner
    assert bpy.ops.object.zonal_close_roof_gaps(scope="ALL") == {"FINISHED"}
    for ob in (ceiling, floor):
        assert ob.zonal.outsideBoundaryCondition == "Adiabatic" and ob.zonal.adjacentSurface is None


def last_messages() -> str:
    from zonal.blender import preferences

    return "\n".join(preferences.LAST_MESSAGES)


def lone_wall(bpy, name="open", x=20):
    """A space that is no room: a single wall."""
    col = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(col)
    add_surface(bpy, col, [(x, 0, 0), (x + 4, 0, 0), (x + 4, 0, 3), (x, 0, 3)], "alone")
    return col


def test_space_that_is_no_room_is_left_unchanged(clean_scene):
    bpy = clean_scene
    col = lone_wall(bpy)
    before = polygons(col)
    assert bpy.ops.object.zonal_rebuild_rooms(scope="ALL") == {"CANCELLED"}
    assert polygons(col) == before and "open: not rebuilt" in last_messages()
    room = make_space(bpy, SQUARE, name="a")
    assert bpy.ops.object.zonal_rebuild_rooms(scope="ALL") == {"FINISHED"}
    assert polygons(col) == before and len(room.objects) == 6


def test_exterior_shell_without_a_closed_room(clean_scene):
    bpy = clean_scene
    lone_wall(bpy)
    there = set(bpy.data.objects)
    assert bpy.ops.object.zonal_exterior_shell(scope="ALL") == {"CANCELLED"}
    assert set(bpy.data.objects) == there


def test_changed_floor_area_is_reported(clean_scene):
    bpy = clean_scene
    make_space(bpy, SQUARE, name="a")
    make_space(bpy, [(4.3, 0), (5.3, 0), (5.3, 3), (4.3, 3)], name="corridor")  # grows on both sides
    make_space(bpy, [(5.6, 0), (9, 0), (9, 3), (5.6, 3)], name="b")
    assert bpy.ops.object.zonal_rebuild_rooms(scope="ALL") == {"FINISHED"}
    assert "corridor: floor area 3.0 m" in last_messages()


def test_align_walls_with_nothing_selected(clean_scene):
    bpy = clean_scene
    a, b = make_space(bpy, SQUARE, name="a"), make_space(bpy, NEXT, name="b")
    for ob in bpy.context.scene.objects:
        ob.select_set(False)
    before = polygons(a), polygons(b)
    assert bpy.ops.object.zonal_align_walls() == {"FINISHED"}
    assert (polygons(a), polygons(b)) == before


def test_align_walls_matches_former_pairs_again(clean_scene):
    bpy = clean_scene
    a, b = make_space(bpy, SQUARE, name="a"), make_space(bpy, NEXT, name="b")
    east = next(o for o in a.objects if all(v.co.x == 4 for v in o.data.vertices))
    west = next(o for o in b.objects if all(abs(v.co.x - 4.3) < 1e-5 for v in o.data.vertices))
    far = next(o for o in b.objects if all(v.co.x == 8 for v in o.data.vertices))
    for one, two in ((east, west), (west, east)):
        one.zonal.outsideBoundaryCondition = "Surface"
        one.zonal.adjacentSurface = two
    south = next(o for o in a.objects if all(v.co.y == 0 for v in o.data.vertices))
    south.zonal.outsideBoundaryCondition = "Surface"  # its partner is gone
    assert bpy.ops.object.zonal_align_walls(scope="ALL") == {"FINISHED"}
    assert east.zonal.adjacentSurface == west and west.zonal.adjacentSurface == east
    assert south.zonal.outsideBoundaryCondition == "Adiabatic"
    assert far.zonal.outsideBoundaryCondition != "Surface"


def test_second_rebuild_keeps_the_shared_walls(clean_scene):
    bpy = clean_scene
    plans = {"a": (0, 0, 5, 4), "b": (5, 0, 10, 4), "c": (0, 4, 5.3, 8), "d": (5.3, 4, 10, 8)}
    cols = {n: make_space(bpy, [(x, y), (u, y), (u, v), (x, v)], name=n) for n, (x, y, u, v) in plans.items()}
    assert bpy.ops.object.zonal_rebuild_rooms(scope="ALL", gap=0.1) == {"FINISHED"}
    assert all(abs(col["zonal_rebuilt"] - 0.1) < 1e-6 for col in cols.values())
    for _ in range(2):
        assert bpy.ops.object.zonal_rebuild_rooms(scope="ALL", gap=0.1) == {"FINISHED"}
        assert (xs(cols["a"])[-1], xs(cols["c"])[-1]) == (5, 5.3)
    assert bpy.ops.object.zonal_rebuild_rooms(scope="ALL", gap=0.45) == {"FINISHED"}  # asks for more: joined
    assert xs(cols["a"])[-1] == xs(cols["c"])[-1]
    for col in cols.values():
        col["zonal_rebuilt"] = 0.45
        assert_closed(col)
