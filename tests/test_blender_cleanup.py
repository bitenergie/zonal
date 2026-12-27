"""In-process Blender tests for blender/edit/cleanup.py (object mode on spaces, edit mode on meshes)."""

from collections import Counter

import bmesh
import pytest

from conftest import requires_bpy
from test_blender_mesh_tools import edit_object

pytestmark = requires_bpy

SQUARE = [(0, 0), (4, 0), (4, 3), (0, 3)]


def add_surface(bpy, col, points, name="s"):
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(map(float, p)) for p in points], [], [list(range(len(points)))])
    me.update()
    ob = bpy.data.objects.new(name, me)
    col.objects.link(ob)
    ob.select_set(True)
    return ob


def make_space(bpy, outline, holes=(), name="Space 1", height=3.0):
    """Surface objects of a prism; `holes` are clockwise loops with walls, floor and roof split around them."""
    col = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(col)
    for loop in [outline, *holes]:
        for a, b in zip(loop, loop[1:] + loop[:1]):
            add_surface(bpy, col, [(*a, 0), (*b, 0), (*b, height), (*a, height)], "wall")
    if not holes:
        add_surface(bpy, col, [(*p, 0) for p in reversed(outline)], "floor")
        add_surface(bpy, col, [(*p, height) for p in outline], "roof")
    else:  # SQUARE with one hole: two U shaped pieces per level
        (a, b, c, d), (e, h, g, f) = outline, holes[0]  # hole given clockwise: e, h(top left), g, f(bottom right)
        for piece in ([a, b, f, e], [b, c, g, f], [c, d, h, g], [d, a, e, h]):
            add_surface(bpy, col, [(*p, 0) for p in reversed(piece)], "floor")
            add_surface(bpy, col, [(*p, height) for p in piece], "roof")
    return col


def polygons(col):
    out = []
    for ob in col.objects:
        out += [
            [tuple(round(c, 3) for c in ob.matrix_world @ ob.data.vertices[i].co) for i in p.vertices]
            for p in ob.data.polygons
        ]
    return out


def assert_closed(col):
    edges = Counter()
    for poly in polygons(col):
        for a, b in zip(poly, poly[1:] + poly[:1]):
            edges[frozenset((a, b))] += 1
    assert set(edges.values()) == {2}, edges


HOLE = [(1, 1), (1, 2), (2, 2), (2, 1)]


@pytest.mark.parametrize("threshold, faces", [(2.0, 6), (0.5, 16)])
def test_remove_holes_space(clean_scene, threshold, faces):
    bpy = clean_scene
    col = make_space(bpy, SQUARE, [HOLE])
    assert_closed(col)
    assert bpy.ops.object.zonal_remove_holes(area_threshold=threshold) == {"FINISHED"}
    assert len(col.objects) == faces
    assert_closed(col)


def test_join_coplanar_space(clean_scene):
    bpy = clean_scene
    col = make_space(bpy, [(0, 0), (2, 0), (4, 0), (4, 3), (0, 3)])
    assert bpy.ops.object.zonal_join_coplanar() == {"FINISHED"}
    assert len(col.objects) == 6
    assert_closed(col)
    assert max(len(p) for p in polygons(col)) == 4


def test_join_keeps_different_constructions(clean_scene):
    bpy = clean_scene
    col = make_space(bpy, [(0, 0), (2, 0), (4, 0), (4, 3), (0, 3)])
    next(o for o in col.objects if o.name.startswith("wall")).zonal.constructionName = "Brick"
    bpy.ops.object.zonal_join_coplanar()
    assert len(col.objects) == 7
    assert_closed(col)


def test_self_intersection_space(clean_scene):
    bpy = clean_scene
    col = make_space(bpy, [(0, 0), (4, 4), (4, 0), (0, 2)])
    assert bpy.ops.object.zonal_remove_self_intersections() == {"FINISHED"}
    assert len(col.objects) == 5
    assert_closed(col)


NOTCHED = [(0, 0), (4, 0), (4, 2.8), (3.8, 2.8), (3.8, 3), (0, 3)]


@pytest.mark.parametrize("keep", [False, True])
def test_short_segments_space(clean_scene, keep):
    bpy = clean_scene
    col = make_space(bpy, NOTCHED)
    wall = next(o for o in col.objects if o.name == "wall")  # y = 0, unchanged
    long = [o for o in col.objects if o.name.startswith("wall")][1]  # x = 4, becomes longer
    other = add_surface(bpy, bpy.context.scene.collection, [(9, 0, 0), (9, 1, 0), (9, 1, 1)], "partner")
    other.select_set(False)
    long.zonal.outsideBoundaryCondition = "Surface"
    long.zonal.adjacentSurface = other
    window = add_surface(bpy, col, [(4, 1, 1), (4, 2, 1), (4, 2, 2), (4, 1, 2)], "window")
    window.zonal.surfaceType = "FixedWindow"
    window.zonal.parentSurface = long
    assert bpy.ops.object.zonal_remove_short_segments(distance=0.5, keep_coplanar=keep) == {"FINISHED"}
    assert window.zonal.parentSurface == long
    assert long.zonal.adjacentSurface is None and other.zonal.adjacentSurface is None
    assert wall.name in col.objects
    col.objects.unlink(window)
    assert len(col.objects) == 6
    assert_closed(col)


def test_lost_window_moves_to_loose_geometry(clean_scene):
    bpy = clean_scene
    col = make_space(bpy, NOTCHED)
    notch = [o for o in col.objects if o.name.startswith("wall")][2]
    window = add_surface(bpy, col, [(3.95, 2.8, 1), (3.85, 2.8, 1), (3.85, 2.8, 2), (3.95, 2.8, 2)], "window")
    window.zonal.surfaceType = "FixedWindow"
    window.zonal.parentSurface = notch
    bpy.ops.object.zonal_remove_short_segments(distance=0.5)
    assert window.zonal.parentSurface is None
    assert window.name in bpy.data.collections["Zonal - Loose Geometry"].objects


def counts(ob):
    bm = bmesh.from_edit_mesh(ob.data)
    return len(bm.verts), len(bm.faces)


def test_edit_mode_join_and_holes(clean_scene):
    bpy = clean_scene
    ring = [(*p, 0) for p in SQUARE] + [(*p, 0) for p in [(1, 1), (2, 1), (2, 2), (1, 2)]]
    ob = edit_object(bpy, ring, faces=[(0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)])
    assert bpy.ops.object.zonal_remove_holes(area_threshold=2.0) == {"FINISHED"}
    assert counts(ob) == (4, 1)


def test_edit_mode_outlines(clean_scene):
    bpy = clean_scene
    ob = edit_object(bpy, [(*p, 0) for p in NOTCHED], faces=[range(6)])
    bpy.ops.object.zonal_remove_short_segments(distance=0.5)
    assert counts(ob) == (4, 1)
    bpy.ops.object.mode_set(mode="OBJECT")
    ob = edit_object(bpy, [(0, 0, 0), (4, 4, 0), (4, 0, 0), (0, 2, 0)], faces=[range(4)])
    bpy.ops.object.zonal_remove_self_intersections()
    assert counts(ob) == (3, 1)


def test_edit_mode_join(clean_scene):
    bpy = clean_scene
    verts = [(0, 0, 0), (2, 0, 0), (4, 0, 0), (4, 3, 0), (2, 3, 0), (0, 3, 0)]
    ob = edit_object(bpy, verts, faces=[(0, 1, 4, 5), (1, 2, 3, 4)])
    bpy.ops.object.zonal_join_coplanar()
    assert counts(ob) == (4, 1)


def test_remove_holes_keyholed_floor(clean_scene):
    bpy = clean_scene
    col = make_space(bpy, SQUARE)
    bpy.data.objects.remove(col.objects["floor"])
    hole = [(1, 1), (1, 2), (2, 2), (2, 1)]  # clockwise
    keyholed = [*SQUARE, SQUARE[0], *hole, hole[0]]
    floor = add_surface(bpy, col, [(*p, 0) for p in reversed(keyholed)], "floor")
    for a, b in zip(hole, hole[1:] + hole[:1]):
        add_surface(bpy, col, [(*a, 0), (*b, 0), (*b, 3), (*a, 3)], "shaft")
    bpy.ops.object.zonal_remove_holes(area_threshold=2.0)
    assert len(col.objects) == 6 and floor.name in col.objects
    assert_closed(col)


def test_short_segments_under_a_sloped_roof(clean_scene):
    bpy = clean_scene
    col = bpy.data.collections.new("Space 1")
    bpy.context.scene.collection.children.link(col)

    def top(p):
        return (*p, 3 + p[0] / 4)

    for a, b in zip(NOTCHED, NOTCHED[1:] + NOTCHED[:1]):
        add_surface(bpy, col, [(*a, 0), (*b, 0), top(b), top(a)], "wall")
    add_surface(bpy, col, [(*p, 0) for p in reversed(NOTCHED)], "floor")
    add_surface(bpy, col, [top(p) for p in NOTCHED], "roof")
    assert bpy.ops.object.zonal_remove_short_segments(distance=0.5) == {"FINISHED"}
    assert len(col.objects) == 6
    assert_closed(col)
    assert all(abs(z - 3 - x / 4) < 1e-3 for p in polygons(col) for x, _y, z in p if z > 0)


U_SHAPE = [(0, 0), (1.5, 0), (1.5, 0.1), (2.5, 0.1), (2.5, 0), (4, 0), (4, 3), (0, 3)]


@pytest.mark.parametrize("floor_and_roof", [True, False])
def test_u_shaped_wall(clean_scene, floor_and_roof):
    bpy = clean_scene
    col = make_space(bpy, U_SHAPE)
    if not floor_and_roof:
        for name in ("floor", "roof"):
            bpy.data.objects.remove(col.objects[name])
    assert bpy.ops.object.zonal_remove_short_segments(distance=0.2) == {"FINISHED"}
    assert len(col.objects) == (6 if floor_and_roof else 4)
    assert {(x, y) for p in polygons(col) for x, y, _z in p} == {(0, 0), (4, 0), (4, 3), (0, 3)}
