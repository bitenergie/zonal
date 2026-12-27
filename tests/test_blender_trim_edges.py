"""T-Trim and L-Trim of blender/edit/mesh_tools.py on edges that do not touch and on several objects."""

import bmesh
import pytest

from conftest import requires_bpy

pytestmark = requires_bpy


def _edit(bpy, *objects):
    """Objects in edit mode, all edges selected. Each is ``(edges as point pairs, location)``; the first is active."""
    obs = []
    for segs, loc in objects:
        me = bpy.data.meshes.new("m")
        verts = [(p[0] - loc[0], p[1] - loc[1], 0) for s in segs for p in s]
        me.from_pydata(verts, [(i, i + 1) for i in range(0, len(verts), 2)], [])
        ob = bpy.data.objects.new("m", me)
        ob.location = (*loc, 0)
        bpy.context.scene.collection.objects.link(ob)
        obs.append(ob)
    for ob in bpy.context.scene.objects:
        ob.select_set(ob in obs)
    bpy.context.view_layer.objects.active = obs[0]
    bpy.context.view_layer.update()
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_mode(type="EDGE")
    bpy.ops.mesh.select_all(action="SELECT")
    return obs


def _activate(ob, index=0):
    bm = bmesh.from_edit_mesh(ob.data)
    bm.edges.ensure_lookup_table()
    bm.select_history.clear()
    bm.select_history.add(bm.edges[index])


def _lines(ob):
    """World XY of the edges, sorted."""
    bm = bmesh.from_edit_mesh(ob.data)
    mw = ob.matrix_world
    return sorted(tuple(sorted(tuple(round(x, 4) + 0.0 for x in (mw @ v.co)[:2]) for v in e.verts)) for e in bm.edges)


def _verts(ob):
    return len(bmesh.from_edit_mesh(ob.data).verts)


A, B, C = ((0, 0), (4, 0)), ((9, 0), (6, 0)), ((5, 2), (5, 7))  # two in line with a gap, one above the gap
JOINED = [((0, 0), (5, 0)), ((5, 0), (5, 7)), ((5, 0), (9, 0))]


@pytest.mark.parametrize("active", [0, 1, 2])
def test_three_separate_edges_become_a_t(clean_scene, active):
    (ob,) = _edit(clean_scene, ([A, B, C], (0, 0)))
    _activate(ob, active)
    assert clean_scene.ops.mesh.zonal_trim_edges(mode="T") == {"FINISHED"}
    assert _lines(ob) == JOINED and _verts(ob) == 4


@pytest.mark.parametrize("active", [0, 1, 2])
def test_t_trim_over_three_objects(clean_scene, active):
    parts = [([A], (1, 1)), ([B], (-3, 2)), ([C], (0, 5))]
    parts.insert(0, parts.pop(active))
    obs = _edit(clean_scene, *parts)
    _activate(obs[0])
    assert clean_scene.ops.mesh.zonal_trim_edges(mode="T") == {"FINISHED"}
    assert sorted(line for ob in obs for line in _lines(ob)) == JOINED


def test_t_trim_extends_and_splits_the_active_edge(clean_scene):
    ends = [((x, 3), (x, 8)) for x in (2, 6, 8)]
    a, b = _edit(clean_scene, ([A, ends[0], ends[2]], (0, 0)), ([ends[1]], (2, 2)))
    _activate(a)
    assert clean_scene.ops.mesh.zonal_trim_edges(mode="T") == {"FINISHED"}
    along = [((0, 0), (2, 0)), ((2, 0), (6, 0)), ((6, 0), (8, 0))]
    assert _lines(a) == sorted([*along, ((2, 0), (2, 8)), ((8, 0), (8, 8))])
    assert _lines(b) == [((6, 0), (6, 8))]


def test_l_trim_over_two_objects_and_per_object(clean_scene):
    bpy = clean_scene
    up = ((6, 2), (6, 9))
    a, b = _edit(bpy, ([A], (1, 1)), ([up], (3, 3)))
    assert bpy.ops.mesh.zonal_trim_edges(mode="L") == {"FINISHED"}
    assert _lines(a) == [((0, 0), (6, 0))] and _lines(b) == [((6, 0), (6, 9))]
    bpy.ops.object.mode_set(mode="OBJECT")
    a, b = _edit(bpy, ([A, up], (0, 0)), ([A, up], (2, 0)))
    assert bpy.ops.mesh.zonal_trim_edges(mode="L") == {"FINISHED"}
    assert _lines(a) == _lines(b) == [((0, 0), (6, 0)), ((6, 0), (6, 9))]


def test_l_trim_changes_nothing_on_a_wrong_selection(clean_scene):
    a, b = _edit(clean_scene, ([A, C], (0, 0)), ([A, B, C], (0, 0)))
    before = _lines(a), _lines(b)
    with pytest.raises(RuntimeError, match="exactly two"):
        clean_scene.ops.mesh.zonal_trim_edges(mode="L")
    assert (_lines(a), _lines(b)) == before
