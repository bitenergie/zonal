"""In-process Blender tests for Join Faces (blender/edit/separate.py)."""

import math

import pytest

from conftest import requires_bpy
from test_blender_cleanup import SQUARE, add_surface, assert_closed, make_space
from test_blender_storeys import NEXT, wall_at
from test_blender_surface_ops import bc, select
from test_blender_tools import cube

pytestmark = requires_bpy

LOOSE = "Zonal - Loose Geometry"
WINDOW = [(0, 1, 1), (0, 1, 2), (0, 2, 2), (0, 2, 1)]


def normals(ob):
    """World centre and normal of every face, as Blender shows them."""
    mw = ob.matrix_world
    nm = mw.inverted().transposed().to_3x3()
    return {
        (*(round(c, 3) + 0.0 for c in mw @ p.center), *(round(c, 3) + 0.0 for c in (nm @ p.normal).normalized()))
        for p in ob.data.polygons
    }


def all_normals(obs):
    return set().union(*(normals(o) for o in obs))


def add_window(bpy, col, wall, points=WINDOW, name="window"):
    window = add_surface(bpy, col, points, name)
    window.zonal.surfaceType, window.zonal.parentSurface = "FixedWindow", wall
    return window


def join(bpy, objects, **options):
    select(bpy, *objects)
    return bpy.ops.object.zonal_join_faces(**options)


def report(bpy, objects, **options):
    """Run `join_faces` itself for what it returns."""
    from zonal.blender.edit.separate import join_faces

    select(bpy, *objects)
    return join_faces(bpy.context, objects, **options)


@pytest.mark.parametrize("name", ["Cube", "Room 1", "Mesh.001"])
@pytest.mark.parametrize("scale", [(1, 1, 1), (-2, 1, 1)])
def test_round_trip(clean_scene, name, scale):
    bpy = clean_scene
    ob = cube(bpy, name)
    ob.location, ob.rotation_euler, ob.scale = (3, 4, 5), (0, 0, math.pi / 2), scale
    bpy.context.view_layer.update()
    before = normals(ob)
    select(bpy, ob)
    bpy.ops.object.zonal_separate_faces()
    types = sorted(o.zonal.surfaceType for o in bpy.data.objects)
    assert bpy.ops.object.zonal_join_faces() == {"FINISHED"}
    (ob,) = bpy.data.objects
    assert len(ob.data.polygons) == 6 and len(ob.data.vertices) == 8 and len(bpy.data.meshes) == 1
    assert normals(ob) == before and ob.zonal.surfaceType == "DEFAULT"
    assert ob.name == name
    assert bpy.context.view_layer.objects.active == ob and ob.select_get()
    bpy.ops.object.zonal_separate_faces()
    assert sorted(o.zonal.surfaceType for o in bpy.data.objects) == types == ["Floor", "RoofCeiling"] + ["Wall"] * 4


def test_merge_vertices_off(clean_scene):
    bpy = clean_scene
    col = make_space(bpy, SQUARE)
    assert join(bpy, col.objects, merge=False) == {"FINISHED"}
    assert len(col.objects[0].data.vertices) == 24


def test_two_spaces_are_unmatched_with_their_neighbours(clean_scene):
    bpy = clean_scene
    a, b = make_space(bpy, SQUARE, name="a"), make_space(bpy, NEXT, name="b")
    c = make_space(bpy, [(8, 0), (12, 0), (12, 3), (8, 3)], name="c")
    bpy.ops.object.zonal_match_surfaces(mode="MATCH", scope="ALL")
    left = wall_at(c, 8)
    assert bc(left) == "Surface"
    assert join(bpy, [*a.objects, *b.objects]) == {"FINISHED"}
    for col in (a, b):
        (ob,) = col.objects
        assert len(ob.data.polygons) == 6 and len(ob.data.vertices) == 8
        assert bc(ob) == "" and ob.zonal.adjacentSurface is None
        assert_closed(col)
    assert len(c.objects) == 6 and bc(left) == "" and left.zonal.adjacentSurface is None


def test_one_sided_match_is_cleared(clean_scene):
    bpy = clean_scene
    a, b = make_space(bpy, SQUARE, name="a"), make_space(bpy, NEXT, name="b")
    other = wall_at(b, 4)
    other.zonal.outsideBoundaryCondition, other.zonal.adjacentSurface = "Surface", wall_at(a, 4)
    join(bpy, a.objects)
    assert bc(other) == "" and other.zonal.adjacentSurface is None


@pytest.mark.parametrize("subs, loose", [(False, True), (False, False), (True, True), (True, False)])
def test_sub_surface_options(clean_scene, subs, loose):
    bpy = clean_scene
    a, b = make_space(bpy, SQUARE, name="a"), make_space(bpy, NEXT, name="b")
    points = [(4, y, z) for _, y, z in WINDOW]
    window = add_window(bpy, a, wall_at(a, 4), points)
    partner = add_window(bpy, b, wall_at(b, 4), points[::-1], "partner")
    assert "Zonal Displace" in window.modifiers
    for x, y in ((window, partner), (wall_at(a, 4), wall_at(b, 4))):
        for p, q in ((x, y), (y, x)):
            p.zonal.outsideBoundaryCondition, p.zonal.adjacentSurface = "Surface", q
    before = all_normals([o for o in a.objects if subs or o != window])
    objects = [o for o in a.objects if o != window]  # counts although it is not selected
    assert join(bpy, objects, join_subs=subs, subs_to_loose=loose) == {"FINISHED"}
    ob = next(o for o in a.objects if len(o.data.polygons) > 1)
    assert normals(ob) == before and len(before) == (7 if subs else 6)  # without the viewport offset
    assert len(ob.data.vertices) == (12 if subs else 8)
    assert bc(partner) == "" and partner.zonal.adjacentSurface is None
    assert partner.zonal.parentSurface == wall_at(b, 4) and bc(wall_at(b, 4)) == ""
    if subs:
        assert len(a.objects) == 1 and "window" not in bpy.data.objects
        return
    assert window.zonal.surfaceType == "FixedWindow" and window.zonal.parentSurface is None and bc(window) == ""
    assert [c.name for c in window.users_collection] == [LOOSE if loose else "a"]


def test_sub_surface_without_parent_is_found_by_position(clean_scene):
    bpy = clean_scene
    a = make_space(bpy, SQUARE, name="a")
    on, off = add_window(bpy, a, None), add_window(bpy, a, None, [(4, y, z) for _, y, z in WINDOW], "off")
    join(bpy, [o for o in a.objects if o not in (on, off) and o != wall_at(a, 4)])
    assert on.name in bpy.data.collections[LOOSE].objects and off.name in a.objects


def test_window_left_in_place_is_exported_on_the_joined_mesh(clean_scene, tmp_path):
    bpy = clean_scene
    a = make_space(bpy, SQUARE, name="a")
    add_window(bpy, a, wall_at(a, 0))
    join(bpy, a.objects, subs_to_loose=False)
    path = tmp_path / "out.osm"
    assert bpy.ops.export_scene.openstudio_osm(filepath=str(path)) == {"FINISHED"}
    text = path.read_text(encoding="utf-8")
    assert text.count("OS:Surface,") == 6 and text.count("OS:SubSurface,") == 1


def test_coincident_faces_are_reported(clean_scene):
    bpy = clean_scene
    a = make_space(bpy, SQUARE, name="a")
    wall = wall_at(a, 0)
    add_window(bpy, a, wall, [tuple(v.co) for v in wall.data.vertices])  # as large as its wall
    stats = report(bpy, list(a.objects), join_subs=True)
    assert stats["joined"] == 7 and stats["lost"] == 1
    assert len(a.objects[0].data.polygons) == 6


def test_merge_distance_larger_than_the_faces_changes_nothing(clean_scene):
    bpy = clean_scene
    a = make_space(bpy, SQUARE, name="a")
    assert join(bpy, a.objects, distance=100.0) == {"CANCELLED"}
    assert len(a.objects) == 6


def test_differing_values_are_dropped_and_named(clean_scene):
    bpy = clean_scene
    a = make_space(bpy, SQUARE, name="a")
    for i, o in enumerate(a.objects):
        o.zonal.constructionName = "Brick" if i else "Glass"
        o.zonal.sunExposure = "NoSun"
        o["note"], o["same"] = i, [1, 2]
        o.data["on_mesh"] = 3
    stats = report(bpy, list(a.objects))
    (ob,) = a.objects
    assert stats["dropped"] == {"Construction", "note"}
    assert ob.zonal.constructionName == "" and ob.zonal.sunExposure == "NoSun"
    assert "note" not in ob and list(ob["same"]) == [1, 2] and ob["on_mesh"] == 3


def test_materials_transforms_parents_and_shared_meshes(clean_scene):
    bpy = clean_scene
    a = make_space(bpy, SQUARE, name="a")
    red, blue = bpy.data.materials.new("red"), bpy.data.materials.new("blue")
    floor = next(o for o in a.objects if o.data.polygons[0].normal.z < -0.9)
    keep, wall = wall_at(a, 0), wall_at(a, 4)
    for o in a.objects:
        o.data.materials.append(blue if o is floor else red)
    twin = bpy.data.objects.new("twin", keep.data)  # outside the space
    bpy.context.scene.collection.objects.link(twin)
    holder = bpy.data.objects.new("holder", None)
    holder.location = (1, 0, 0)
    bpy.context.scene.collection.objects.link(holder)
    keep.parent = holder
    floor.scale.x, floor.location.x = -1, 4  # mirrored: covers the same area
    child = bpy.data.objects.new("child", None)
    child.parent, child.location = wall, (1, 2, 3)
    wall.location.z = 0.5
    a.objects.link(child)
    bpy.context.view_layer.update()
    place, before = child.matrix_world.copy(), all_normals([o for o in a.objects if o.type == "MESH"])
    join(bpy, [*(o for o in a.objects if o.type == "MESH" and o != keep), keep])  # the last one is active
    bpy.context.view_layer.update()
    assert keep.parent == holder and normals(keep) == before
    assert {keep.data.materials[p.material_index].name for p in keep.data.polygons} == {"red", "blue"}
    (down,) = [p for p in keep.data.polygons if p.normal.z < -0.9]
    assert keep.data.materials[down.material_index] == blue
    assert child.parent is None and child.matrix_world == place
    assert len(twin.data.polygons) == 1 and twin.data.users == 1


def test_shading_and_partitions_apart(clean_scene):
    bpy = clean_scene
    a = make_space(bpy, SQUARE, name="a")
    for kind in ("SiteShading", "BuildingShading", "InteriorPartitionSurface"):
        for z in (5, 6):
            add_surface(bpy, a, [(x, y, z) for x, y in SQUARE], kind).zonal.surfaceType = kind
    join(bpy, a.objects)
    assert sorted((o.zonal.surfaceType, len(o.data.polygons)) for o in a.objects) == [
        ("BuildingShading", 2),
        ("DEFAULT", 6),
        ("InteriorPartitionSurface", 2),
        ("SiteShading", 2),
    ]


def test_skipped_and_cancelled(clean_scene):
    bpy = clean_scene
    from zonal.blender.edit.surface_ops import move_to_loose

    a = make_space(bpy, SQUARE, name="a")
    bevel, shaped, loose, *rest = list(a.objects)
    bevel.modifiers.new("x", "BEVEL")
    shaped.shape_key_add(name="Basis")
    move_to_loose(loose)
    stats = report(bpy, [bevel, shaped, loose, *rest])
    assert stats["skipped"] == 2 and stats["joined"] == 3
    assert len(a.objects) == 3 and [o.name for o in bpy.data.collections[LOOSE].objects] == [loose.name]
    window = add_window(bpy, a, bevel)
    assert join(bpy, [stats["made"][0], window]) == {"CANCELLED"}  # one surface: nothing to join
    assert window.zonal.parentSurface == bevel and window.name in a.objects
