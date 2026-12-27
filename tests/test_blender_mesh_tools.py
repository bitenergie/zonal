"""In-process Blender tests for blender/edit/mesh_tools.py (edit mode operators of the Mesh Tools panel)."""

import bmesh
import pytest

from conftest import requires_bpy

pytestmark = requires_bpy


def edit_object(bpy, verts, edges=(), faces=()):
    """A mesh object with the given geometry, active, in edit mode with everything selected."""
    me = bpy.data.meshes.new("m")
    me.from_pydata(verts, list(edges), list(faces))
    me.update()
    ob = bpy.data.objects.new("m", me)
    bpy.context.scene.collection.objects.link(ob)
    for o in bpy.context.scene.objects:
        o.select_set(False)
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.mode_set(mode="EDIT")
    bm = bmesh.from_edit_mesh(me)
    for g in (bm.verts, bm.edges, bm.faces):
        for x in g:
            x.select_set(True)
    bm.select_flush_mode()
    return ob


def counts(ob):
    bm = bmesh.from_edit_mesh(ob.data)
    return len(bm.verts), len(bm.edges), len(bm.faces)


def test_panel_only_in_edit_mode(clean_scene):
    bpy = clean_scene
    from zonal.blender.edit import mesh_tools as mt

    assert not mt.VIEW3D_PT_zonal_mesh_tools.poll(bpy.context)  # object mode
    edit_object(bpy, [(0, 0, 0), (1, 0, 0)], [(0, 1)])
    assert mt.VIEW3D_PT_zonal_mesh_tools.poll(bpy.context)
    assert mt.VIEW3D_PT_zonal_mesh_2d.bl_parent_id == mt.VIEW3D_PT_zonal_mesh_tools.bl_idname


def test_intersect_edges_cross_and_t(clean_scene):
    bpy = clean_scene
    ob = edit_object(bpy, [(0, 0, 0), (10, 0, 0), (5, -5, 0), (5, 5, 0)], [(0, 1), (2, 3)])
    assert bpy.ops.mesh.zonal_intersect_edges() == {"FINISHED"}
    assert counts(ob) == (5, 4, 0)
    bpy.ops.object.mode_set(mode="OBJECT")
    bpy.data.objects.remove(ob)
    ob = edit_object(bpy, [(0, 0, 0), (10, 0, 0), (5, 0, 0), (5, 5, 0)], [(0, 1), (2, 3)])  # T
    bpy.ops.mesh.zonal_intersect_edges()
    assert counts(ob) == (4, 3, 0)


def test_faces_from_edges_makes_cells(clean_scene):
    bpy = clean_scene
    v = [(0, 0, 0), (20, 0, 0), (20, 10, 0), (0, 10, 0), (10, -3, 0), (10, 13, 0)]
    ob = edit_object(bpy, v, [(0, 1), (1, 2), (2, 3), (3, 0), (4, 5)])
    assert bpy.ops.mesh.zonal_faces_from_edges() == {"FINISHED"}
    bm = bmesh.from_edit_mesh(ob.data)
    bm.normal_update()
    assert len(bm.faces) == 2
    assert all(abs(f.calc_area() - 100) < 1e-4 and f.normal.z > 0.99 for f in bm.faces)


def test_trim_t_and_l(clean_scene):
    bpy = clean_scene
    ob = edit_object(bpy, [(0, 0, 0), (4, 0, 0), (10, -5, 0), (10, 5, 0)], [(0, 1), (2, 3)])
    bm = bmesh.from_edit_mesh(ob.data)
    bm.edges.ensure_lookup_table()
    bm.select_history.add(bm.edges[1])  # active = cutter
    assert bpy.ops.mesh.zonal_trim_edges(mode="T") == {"FINISHED"}
    bm = bmesh.from_edit_mesh(ob.data)
    assert len(bm.verts) == 4 and len(bm.edges) == 3  # cutter split at (10, 0), trimmed edge joined to it
    mid = next(v for v in bm.verts if abs(v.co.x - 10) < 1e-6 and abs(v.co.y) < 1e-6)
    assert len(mid.link_edges) == 3
    bpy.ops.object.mode_set(mode="OBJECT")
    bpy.data.objects.remove(ob)
    ob = edit_object(bpy, [(0, 0, 0), (4, 0, 0), (6, 2, 0), (6, 9, 0)], [(0, 1), (2, 3)])
    assert bpy.ops.mesh.zonal_trim_edges(mode="L") == {"FINISHED"}
    bm = bmesh.from_edit_mesh(ob.data)
    assert any(abs(v.co.x - 6) < 1e-6 and abs(v.co.y) < 1e-6 for v in bm.verts)


def test_center_edges(clean_scene):
    bpy = clean_scene
    ob = edit_object(bpy, [(0, 0, 0), (10, 0, 0), (3, 2, 0), (14, 2, 0)], [(0, 1), (2, 3)])
    assert bpy.ops.mesh.zonal_center_edges() == {"FINISHED"}
    bm = bmesh.from_edit_mesh(ob.data)
    sel = [e for e in bm.edges if e.select]
    assert len(sel) == 1 and len(bm.edges) == 3
    assert {round(v.co.y, 6) for v in sel[0].verts} == {1.0}


def test_extend_open_edges(clean_scene):
    bpy = clean_scene
    ob = edit_object(bpy, [(0, 0, 0), (7, 0, 0), (10, -5, 0), (10, 5, 0)], [(0, 1), (2, 3)])
    assert bpy.ops.mesh.zonal_extend_open_edges(max_length=5.0) == {"FINISHED"}
    bm = bmesh.from_edit_mesh(ob.data)
    assert len(bm.verts) == 4 and len(bm.edges) == 3  # target split, extended vertex merged into the split point
    assert any(abs(v.co.x - 10) < 1e-6 and abs(v.co.y) < 1e-6 and len(v.link_edges) == 3 for v in bm.verts)
    bpy.ops.object.mode_set(mode="OBJECT")
    bpy.data.objects.remove(ob)
    ob = edit_object(bpy, [(0, 0, 0), (2, 0, 0), (10, -5, 0), (10, 5, 0)], [(0, 1), (2, 3)])
    bpy.ops.mesh.zonal_extend_open_edges(max_length=5.0)  # too far
    assert counts(ob) == (4, 2, 0)


def _coords(ob, axis):
    return [v.co[axis] for v in bmesh.from_edit_mesh(ob.data).verts]


@pytest.mark.parametrize(
    ("reference", "z"), [("CENTER", 3.5), ("AVERAGE", 10 / 3), ("FRONT", 5.0), ("BACK", 2.0), ("VALUE", 0.5)]
)
def test_flatten_reference(clean_scene, reference, z):
    bpy = clean_scene
    ob = edit_object(bpy, [(0, 0, 3), (1, 0, 2), (1, 1, 5)], [(0, 1), (1, 2)])
    assert bpy.ops.mesh.zonal_flatten(plane="XY", reference=reference, position=0.5) == {"FINISHED"}
    assert _coords(ob, 2) == pytest.approx([z] * 3)


@pytest.mark.parametrize(
    ("plane", "reference", "y"), [("XZ", "FRONT", 1.0), ("XZ", "BACK", 4.0), ("XZ", "VALUE", 7.0)]
)
def test_flatten_world_plane(clean_scene, plane, reference, y):
    bpy = clean_scene
    ob = edit_object(bpy, [(0, 1, 0), (1, 4, 0), (2, 2, 1)])
    assert bpy.ops.mesh.zonal_flatten(plane=plane, reference=reference, position=7.0) == {"FINISHED"}
    assert _coords(ob, 1) == pytest.approx([y] * 3)


def test_flatten_to_the_selection_plane(clean_scene):
    bpy = clean_scene
    # a square tilted 45 degrees about X, one vertex pushed off along the normal
    verts = [(0, 0, 0), (4, 0, 0), (4, 4, 4), (0, 4, 4), (2, 1.9, 2.1)]
    ob = edit_object(bpy, verts)
    assert bpy.ops.mesh.zonal_flatten() == {"FINISHED"}
    bm = bmesh.from_edit_mesh(ob.data)
    heights = [v.co.z - v.co.y for v in bm.verts]
    assert max(heights) - min(heights) < 0.05  # one plane (slightly tilted by the outlier's fit)


def test_flatten_to_the_active_edge(clean_scene):
    bpy = clean_scene
    ob = edit_object(bpy, [(0, 0, 0), (4, 4, 0), (3, 1, 2)], [(0, 1)])
    bm = bmesh.from_edit_mesh(ob.data)
    bm.edges.ensure_lookup_table()
    bm.select_history.add(bm.edges[0])
    assert bpy.ops.mesh.zonal_flatten(plane="EDGE", reference="ACTIVE") == {"FINISHED"}
    bm = bmesh.from_edit_mesh(ob.data)
    assert all(abs(v.co.x - v.co.y) < 1e-5 for v in bm.verts)
    assert sorted(v.co.z for v in bm.verts) == pytest.approx([0, 0, 2])


@pytest.mark.parametrize("options", [{"plane": "EDGE"}, {"reference": "ACTIVE"}])
def test_flatten_needs_an_active_element(clean_scene, options):
    bpy = clean_scene
    edit_object(bpy, [(0, 0, 0), (1, 0, 1)], [(0, 1)])
    with pytest.raises(RuntimeError, match="active selected"):
        bpy.ops.mesh.zonal_flatten(**options)


def test_extrude_walls_face_and_edges(clean_scene):
    bpy = clean_scene
    ob = edit_object(bpy, [(0, 0, 0), (4, 0, 0), (4, 3, 0), (0, 3, 0)], faces=[(0, 1, 2, 3)])
    assert bpy.ops.mesh.zonal_extrude_walls(height=3.0) == {"FINISHED"}
    bm = bmesh.from_edit_mesh(ob.data)
    assert counts(ob) == (8, 12, 6)
    # closed solid with outward normals: volume positive
    assert bm.calc_volume(signed=True) == pytest.approx(36.0)
    bpy.ops.object.mode_set(mode="OBJECT")
    bpy.data.objects.remove(ob)
    ob = edit_object(bpy, [(0, 0, 0), (4, 0, 0), (4, 3, 0), (0, 3, 0)], [(0, 1), (1, 2), (2, 3), (3, 0)])
    bpy.ops.mesh.zonal_extrude_walls(height=2.0, cap_top=False)
    assert counts(ob)[2] == 4  # four walls


def test_extrude_walls_without_roof_face(clean_scene):
    bpy = clean_scene
    ob = edit_object(bpy, [(0, 0, 0), (4, 0, 0), (4, 3, 0), (0, 3, 0)], faces=[(0, 1, 2, 3)])
    bpy.ops.mesh.zonal_extrude_walls(height=3.0, cap_top=False)
    bm = bmesh.from_edit_mesh(ob.data)
    bm.normal_update()
    assert len(bm.faces) == 5 and not any(f.normal.z > 0.99 for f in bm.faces)
    assert all(f.normal.z < -0.99 or abs(f.normal.z) < 1e-6 for f in bm.faces)


def test_roof_builder(clean_scene):
    bpy = clean_scene
    ob = edit_object(bpy, [(0, 0, 3), (10, 0, 3), (10, 6, 3), (0, 6, 3)], faces=[(0, 1, 2, 3)])
    assert bpy.ops.mesh.zonal_roof_builder(mode="HEIGHT", height=2.0) == {"FINISHED"}
    bm = bmesh.from_edit_mesh(ob.data)
    bm.normal_update()
    assert len(bm.faces) == 5  # base + 4 roof faces
    assert max(v.co.z for v in bm.verts) == pytest.approx(5.0)
    assert sum(1 for f in bm.faces if 0 < f.normal.z < 0.99) == 4


def test_roof_builder_rejects_vertical_face(clean_scene):
    bpy = clean_scene
    edit_object(bpy, [(0, 0, 0), (4, 0, 0), (4, 0, 3), (0, 0, 3)], faces=[(0, 1, 2, 3)])
    assert bpy.ops.mesh.zonal_roof_builder() == {"CANCELLED"}


def test_intersect_wrapper_returns_to_edit_mode(clean_scene):
    bpy = clean_scene
    edit_object(bpy, [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)], faces=[(0, 1, 2, 3)])
    bpy.ops.mesh.zonal_intersect_mesh()
    assert bpy.context.mode == "EDIT_MESH"


def test_extrude_walls_clockwise_face_is_still_outward(clean_scene):
    bpy = clean_scene
    ob = edit_object(bpy, [(0, 0, 0), (0, 3, 0), (4, 3, 0), (4, 0, 0)], faces=[(0, 1, 2, 3)])  # normal -Z
    bpy.ops.mesh.zonal_extrude_walls(height=3.0)
    assert bmesh.from_edit_mesh(ob.data).calc_volume(signed=True) == pytest.approx(36.0)


def test_roof_builder_merges_adjacent_faces(clean_scene):
    bpy = clean_scene
    v = [(0, 0, 0), (6, 0, 0), (12, 0, 0), (12, 6, 0), (6, 6, 0), (0, 6, 0)]
    ob = edit_object(bpy, v, faces=[(0, 1, 4, 5), (1, 2, 3, 4)])  # two squares = one 12 x 6 rectangle
    assert bpy.ops.mesh.zonal_roof_builder(mode="HEIGHT", height=3.0) == {"FINISHED"}
    bm = bmesh.from_edit_mesh(ob.data)
    bm.normal_update()
    roof = [f for f in bm.faces if 0 < f.normal.z < 0.99]
    assert len(roof) == 4  # one hip roof, not two
    assert max(vv.co.z for vv in bm.verts) == pytest.approx(3.0)
    assert sum(f.calc_area() for f in roof) > 72.0


def test_roof_builder_ring_of_faces_has_a_hole(clean_scene):
    bpy = clean_scene
    o = [(0, 0, 0), (12, 0, 0), (12, 12, 0), (0, 12, 0)]
    i = [(4, 4, 0), (8, 4, 0), (8, 8, 0), (4, 8, 0)]
    faces = [(k, (k + 1) % 4, 4 + (k + 1) % 4, 4 + k) for k in range(4)]
    ob = edit_object(bpy, o + i, faces=faces)
    assert bpy.ops.mesh.zonal_roof_builder(mode="HEIGHT", height=1.0) == {"FINISHED"}
    assert len(bmesh.from_edit_mesh(ob.data).faces) > 4


def test_extrude_walls_adjacent_faces_share_one_inside_wall(clean_scene):
    bpy = clean_scene
    v = [(0, 0, 0), (4, 0, 0), (8, 0, 0), (8, 3, 0), (4, 3, 0), (0, 3, 0)]
    ob = edit_object(bpy, v, faces=[(0, 1, 4, 5), (1, 2, 3, 4)])
    bpy.ops.mesh.zonal_extrude_walls(height=3.0)
    bm = bmesh.from_edit_mesh(ob.data)
    assert len(bm.faces) == 11  # 2 floors + 2 roofs + 6 outer walls + ONE shared wall
    assert len({tuple(sorted(v.index for v in f.verts)) for f in bm.faces}) == 11


def test_extruded_rooms_become_matched_spaces(clean_scene):
    """Extrude 2D Faces + Create Spaces From Mesh: the single shared wall becomes one matched surface per space."""
    bpy = clean_scene
    v = [(0, 0, 0), (4, 0, 0), (8, 0, 0), (8, 3, 0), (4, 3, 0), (0, 3, 0)]
    edit_object(bpy, v, faces=[(0, 1, 4, 5), (1, 2, 3, 4)])
    bpy.ops.mesh.zonal_extrude_walls(height=3.0)
    bpy.ops.object.mode_set(mode="OBJECT")
    assert bpy.ops.object.zonal_spaces_from_mesh(zone_per_space=True) == {"FINISHED"}
    assert len(bpy.data.collections) == 2
    for col in bpy.data.collections:
        assert len(col.objects) == 6
        assert sum(o.zonal.outsideBoundaryCondition == "Surface" for o in col.objects) == 1


def test_join_vertices_sharing_a_face_does_not_raise(clean_scene):
    """vert_splice raises (and can crash Blender) for vertices of one face: _join welds them instead."""
    bpy = clean_scene
    from zonal.blender.edit import mesh_tools as mt

    ob = edit_object(bpy, [(0, 0, 0), (4, 0, 0), (4, 3, 0), (0, 3, 0), (9, 9, 0), (9, 5, 0)], [(4, 5)], [(0, 1, 2, 3)])
    bm = bmesh.from_edit_mesh(ob.data)
    bm.verts.ensure_lookup_table()
    assert mt._join(bm, bm.verts[2], bm.verts[0])  # diagonal corners of one face
    bm.verts.ensure_lookup_table()
    assert not mt._join(bm, bm.verts[0], bm.verts[0])
    assert len(bm.verts) == 5 and len(bm.faces) == 0  # the quad collapsed into a degenerate triangle and went away
