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


SPLIT = [(0, 0), (2, 0), (4, 0), (4, 3), (0, 3)]  # two coplanar walls: "wall" and "wall.001"


def add_window(bpy, col, points, parent):
    window = add_surface(bpy, col, points, "window")
    window.zonal.surfaceType = "FixedWindow"
    window.zonal.parentSurface = parent
    return window


def in_wall(x0, x1, y=0.0):
    return [(x0, y, 1), (x1, y, 1), (x1, y, 2), (x0, y, 2)]


@pytest.mark.parametrize("points", [in_wall(2.5, 3), in_wall(3, 4.02), in_wall(2.5, 3, -0.05)])
def test_join_moves_windows_to_the_joined_wall(clean_scene, points):
    bpy = clean_scene
    col = make_space(bpy, SPLIT)
    walls = [col.objects["wall"], col.objects["wall.001"]]
    windows = [add_window(bpy, col, points, w) for w in walls]
    bpy.ops.object.zonal_join_coplanar()
    left = next(o for o in col.objects if o.name in ("wall", "wall.001"))
    assert len(col.objects) == 6 + 2
    assert all(w.zonal.parentSurface == left for w in windows)


def test_join_leaves_windows_of_other_walls_alone(clean_scene):
    bpy = clean_scene
    col = make_space(bpy, SPLIT)
    side = col.objects["wall.002"]  # x = 4
    window = add_window(bpy, col, [(4.05, 1, 1), (4.05, 2, 1), (4.05, 2, 2), (4.05, 1, 2)], side)
    bpy.ops.object.zonal_join_coplanar()
    assert window.zonal.parentSurface == side and window.name in col.objects


def test_join_slightly_bent_walls_keeps_the_window(clean_scene):
    bpy = clean_scene
    col = make_space(bpy, [(0, 0), (2, -0.03), (4, 0), (4, 3), (0, 3)])
    window = add_window(bpy, col, in_wall(1.8, 1.95, -0.028), col.objects["wall"])
    bpy.ops.object.zonal_join_coplanar(angle=0.1)
    assert len(col.objects) == 7
    assert window.zonal.parentSurface is not None


def test_join_wall_pieces_around_a_window(clean_scene):
    bpy = clean_scene
    col = make_space(bpy, SQUARE)
    bpy.data.objects.remove(col.objects["wall"])  # y = 0
    outer, inner = [(0, 0), (4, 0), (4, 3), (0, 3)], [(1, 1), (3, 1), (3, 2), (1, 2)]
    for k in range(4):
        piece = [outer[k], outer[(k + 1) % 4], inner[(k + 1) % 4], inner[k]]
        wall = add_surface(bpy, col, [(x, 0, z) for x, z in piece], "piece")
    window = add_window(bpy, col, in_wall(1, 3), wall)
    bpy.ops.object.zonal_join_coplanar()
    assert window.zonal.parentSurface.name.startswith("piece")
    host = window.zonal.parentSurface
    assert host.data.polygons[0].normal.y == pytest.approx(-1)
    col.objects.unlink(window)
    assert len(col.objects) == 6
    assert_closed(col)


def test_join_keeps_a_wall_with_a_cut_opening(clean_scene):
    bpy = clean_scene
    col = make_space(bpy, SPLIT)
    bpy.data.objects.remove(col.objects["wall.002"])  # x = 4
    outline = [(0, 0), (3, 0), (3, 3), (0, 3), (0, 0), (1, 1), (1, 2), (2, 2), (2, 1), (1, 1)]
    points = [(4, y, z) for y, z in outline]
    wall = add_surface(bpy, col, points, "cut")
    window = add_window(bpy, col, [(4, 1, 1), (4, 2, 1), (4, 2, 2), (4, 1, 2)], wall)
    bpy.ops.object.zonal_join_coplanar()
    assert [tuple(v.co) for v in wall.data.vertices] == points
    assert window.zonal.parentSurface == wall
    assert len(col.objects) == 7


def test_join_keeps_the_place_of_child_objects(clean_scene):
    from mathutils import Matrix

    bpy = clean_scene
    col = make_space(bpy, SPLIT)
    windows = []
    for name, x in (("wall", 0.5), ("wall.001", 2.5)):
        wall = col.objects[name]
        wall.data.transform(Matrix.Translation((-5, -5, 0)))
        wall.location = (5, 5, 0)
        window = add_window(bpy, col, [(a - 5, b - 5, c) for a, b, c in in_wall(x, x + 0.5)], wall)
        window.parent = wall
        windows.append(window)
    bpy.context.view_layer.update()
    before = [w.matrix_world.copy() for w in windows]
    bpy.ops.object.zonal_join_coplanar()
    bpy.context.view_layer.update()
    assert [w.matrix_world for w in windows] == before
    assert len({w.zonal.parentSurface.name for w in windows}) == 1


def match(a, b):
    for x, y in ((a, b), (b, a)):
        x.zonal.outsideBoundaryCondition = "Surface"
        x.zonal.adjacentSurface = y


def surface_at(col, *centre):
    """The surface whose corners have this mean."""
    for ob in col.objects:
        points = [v.co for v in ob.data.vertices]
        if all(abs(sum(p[k] for p in points) / len(points) - centre[k]) < 1e-3 for k in range(3)):
            return ob
    return None


def test_join_keeps_walls_to_different_rooms_apart(clean_scene):
    bpy = clean_scene
    col = make_space(bpy, SPLIT)
    left = make_space(bpy, [(0, -3), (2, -3), (2, 0), (0, 0)], name="Left")
    right = make_space(bpy, [(2, -3), (4, -3), (4, 0), (2, 0)], name="Right")
    pairs = [(surface_at(col, x, 0, 1.5), surface_at(other, x, 0, 1.5)) for x, other in ((1, left), (3, right))]
    for a, b in pairs:
        match(a, b)
    bpy.ops.object.zonal_join_coplanar()
    assert len(col.objects) == 7
    assert all(a.zonal.adjacentSurface == b and b.zonal.adjacentSurface == a for a, b in pairs)


@pytest.mark.parametrize("both", [True, False])
def test_join_keeps_both_sides_of_a_wall_alike(clean_scene, both):
    bpy = clean_scene
    col = make_space(bpy, SPLIT)
    other = make_space(bpy, [(0, -3), (4, -3), (4, -0.2), (2, -0.2), (0, -0.2)], name="Other")  # behind a thick wall
    for x in (1, 3):
        match(surface_at(col, x, 0, 1.5), surface_at(other, x, -0.2, 1.5))
    if not both:
        for ob in other.objects:
            ob.select_set(False)
    bpy.ops.object.zonal_join_coplanar()
    assert (len(col.objects), len(other.objects)) == ((6, 6) if both else (7, 7))
    for x in (2,) if both else (1, 3):
        a, b = surface_at(col, x, 0, 1.5), surface_at(other, x, -0.2, 1.5)
        assert a.zonal.adjacentSurface == b and b.zonal.adjacentSurface == a
        assert a.zonal.outsideBoundaryCondition == b.zonal.outsideBoundaryCondition == "Surface"
    assert_closed(col)


def test_join_leaves_a_wall_on_top_of_another_matched(clean_scene):
    bpy = clean_scene
    col = make_space(bpy, SPLIT)
    big = col.objects["wall.002"]  # x = 4
    small = add_surface(bpy, col, [(4, 1, 1), (4, 2, 1), (4, 2, 2), (4, 1, 2)], "small")
    partner = add_surface(bpy, make_space(bpy, [(9, 0), (12, 0), (12, 3), (9, 3)], name="Other"), [], "x")
    bpy.data.objects.remove(partner)
    partner = add_surface(bpy, bpy.data.collections["Other"], [(4, 1, 2), (4, 2, 2), (4, 2, 1), (4, 1, 1)], "partner")
    match(small, partner)
    window = add_window(bpy, col, [(4, 1.2, 1.2), (4, 1.8, 1.2), (4, 1.8, 1.8), (4, 1.2, 1.8)], small)
    bpy.ops.object.zonal_join_coplanar()
    assert small.zonal.adjacentSurface == partner and partner.zonal.adjacentSurface == small
    assert window.zonal.parentSurface == small and big.name in col.objects
    assert len(col.objects) == 6 + 2


def test_join_does_not_put_a_window_on_the_wall_around_it(clean_scene):
    bpy = clean_scene
    col = make_space(bpy, SQUARE)
    bpy.data.objects.remove(col.objects["wall"])  # y = 0
    arch = [(0, 0), (1, 0), (1, 2), (3, 2), (3, 0), (4, 0), (4, 3), (0, 3)]
    add_surface(bpy, col, [(x, 0, z) for x, z in arch], "arch").zonal.constructionName = "Brick"
    parts = [add_surface(bpy, col, [(x, 0, 0), (x + 1, 0, 0), (x + 1, 0, 2), (x, 0, 2)], "part") for x in (1, 2)]
    window = add_window(bpy, col, [(0.995, 0, 0.1), (3.005, 0, 0.1), (3.005, 0, 1.9), (0.995, 0, 1.9)], parts[1])
    bpy.ops.object.zonal_join_coplanar()
    assert window.zonal.parentSurface.name.startswith("part")
    assert len(col.objects) == 7 + 1


def test_plain_mesh_is_cleaned_in_object_mode(clean_scene):
    """A mesh of several faces outside of any space is cleaned as it is; one with a surface type is left alone."""
    bpy = clean_scene
    verts = [(0, 0, 0), (2, 0, 0), (4, 0, 0), (4, 3, 0), (2, 3, 0), (0, 3, 0)]

    def mesh(name):
        me = bpy.data.meshes.new(name)
        me.from_pydata(verts, [], [(0, 1, 4, 5), (1, 2, 3, 4)])
        ob = bpy.data.objects.new(name, me)
        bpy.context.scene.collection.objects.link(ob)
        ob.select_set(True)
        bpy.context.view_layer.objects.active = ob
        return ob

    plain, typed = mesh("plain"), mesh("typed")
    typed.zonal.surfaceType = "Wall"
    assert bpy.ops.object.zonal_join_coplanar() == {"FINISHED"}
    assert (len(plain.data.polygons), len(plain.data.vertices)) == (1, 4)
    assert len(typed.data.polygons) == 2
