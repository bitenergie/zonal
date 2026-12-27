"""Edge cases of blender/edit/mesh_tools.py: trims at end points, repeated runs, skipped and failed faces."""

import bmesh
import pytest

from conftest import requires_bpy
from test_blender_mesh_tools import counts, edit_object

pytestmark = requires_bpy


def _points(ob):
    return sorted((round(v.co.x, 4), round(v.co.y, 4), round(v.co.z, 4)) for v in bmesh.from_edit_mesh(ob.data).verts)


def _activate_edge(ob, index):
    bm = bmesh.from_edit_mesh(ob.data)
    bm.edges.ensure_lookup_table()
    bm.select_history.add(bm.edges[index])


def test_t_trim_onto_the_cutter_ends_and_a_shared_point(clean_scene):
    bpy = clean_scene
    verts = [(10, 0, 0), (10, 10, 0)]  # cutter
    for y in (0, 5, 5.0000001, 10):  # both ends, and two edges meeting it at the same point
        verts += [(2, y, 0), (7, y, 0)]
    verts += [(0, 0, 0), (0, 9, 0)]  # parallel to the cutter: nothing to trim to
    ob = edit_object(bpy, verts, [(i, i + 1) for i in range(0, len(verts), 2)])
    _activate_edge(ob, 0)
    assert bpy.ops.mesh.zonal_trim_edges(mode="T") == {"FINISHED"}
    points = _points(ob)
    assert [p for p in points if p[0] == 10] == [(10, 0, 0), (10, 5, 0), (10, 10, 0)]
    assert not any(p[0] == 7 for p in points)
    assert (0, 0, 0) in points and (0, 9, 0) in points


def test_center_edge_can_replace_the_originals(clean_scene):
    bpy = clean_scene
    ob = edit_object(bpy, [(0, 0, 0), (10, 0, 0), (0, 2, 0), (10, 2, 0)], [(0, 1), (2, 3)])
    assert bpy.ops.mesh.zonal_center_edges(delete_originals=True) == {"FINISHED"}
    assert _points(ob) == [(0, 1, 0), (10, 1, 0)] and counts(ob) == (2, 1, 0)


@pytest.mark.parametrize("end", [-5, 5])
def test_extend_to_the_end_of_an_edge(clean_scene, end):
    bpy = clean_scene
    ob = edit_object(bpy, [(0, end, 0), (7, end, 0), (10, -5, 0), (10, 5, 0)], [(0, 1), (2, 3)])
    assert bpy.ops.mesh.zonal_extend_open_edges(max_length=4.0) == {"FINISHED"}
    assert counts(ob) == (3, 2, 0)  # joined to the end point, the target is not split


def test_faces_are_not_made_twice(clean_scene):
    bpy = clean_scene
    ob = edit_object(bpy, [(0, 0, 0), (4, 0, 0), (4, 3, 0)], [(0, 1), (1, 2), (2, 0)])
    bpy.ops.mesh.zonal_faces_from_edges()
    bm = bmesh.from_edit_mesh(ob.data)
    for edge in bm.edges:
        edge.select_set(True)
    assert bpy.ops.mesh.zonal_faces_from_edges() == {"FINISHED"}
    assert counts(ob) == (3, 3, 1)


def test_flatten_to_the_active_vertex(clean_scene):
    bpy = clean_scene
    ob = edit_object(bpy, [(0, 0, 1), (1, 0, 4), (2, 0, 7)])
    bm = bmesh.from_edit_mesh(ob.data)
    bm.verts.ensure_lookup_table()
    bm.select_history.add(bm.verts[1])
    assert bpy.ops.mesh.zonal_flatten(plane="XY", reference="ACTIVE") == {"FINISHED"}
    assert {p[2] for p in _points(ob)} == {4}


def test_extrude_with_nothing_selected(clean_scene):
    bpy = clean_scene
    ob = edit_object(bpy, [(0, 0, 0), (1, 0, 0)], [(0, 1)])
    bm = bmesh.from_edit_mesh(ob.data)
    for element in [*bm.edges, *bm.verts]:
        element.select_set(False)
    assert bpy.ops.mesh.zonal_extrude_walls() == {"CANCELLED"}
    assert counts(ob) == (2, 1, 0)


def test_roof_removes_the_base_and_skips_walls(clean_scene):
    bpy = clean_scene
    verts = [(0, 0, 0), (6, 0, 0), (6, 4, 0), (0, 4, 0), (20, 0, 0), (20, 4, 0), (20, 4, 3), (20, 0, 3)]
    ob = edit_object(bpy, verts, faces=[(0, 1, 2, 3), (4, 5, 6, 7)])
    assert bpy.ops.mesh.zonal_roof_builder(remove_base=True) == {"FINISHED"}
    bm = bmesh.from_edit_mesh(ob.data)
    flat = [f for f in bm.faces if all(abs(v.co.z) < 1e-6 for v in f.verts)]
    assert not flat  # the base face is gone
    assert any(all(abs(v.co.x - 20) < 1e-6 for v in f.verts) for f in bm.faces)  # the wall is kept


def test_failed_roof_leaves_the_face(clean_scene, monkeypatch):
    bpy = clean_scene
    from zonal.blender.edit import mesh_tools as mt

    def fail(*args):
        raise mt.RoofError("no skeleton")

    monkeypatch.setattr(mt, "roof_faces", fail)
    ob = edit_object(bpy, [(0, 0, 0), (6, 0, 0), (6, 4, 0), (0, 4, 0)], faces=[(0, 1, 2, 3)])
    assert bpy.ops.mesh.zonal_roof_builder() == {"CANCELLED"}
    assert counts(ob) == (4, 4, 1)
