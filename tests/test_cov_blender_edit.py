"""Rare paths of the geometry commands and All Fields in Blender: refusals, leftovers and damaged meshes."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import bmesh
import pytest

from conftest import requires_bpy
from test_blender_cleanup import HOLE, SQUARE, add_surface, counts, make_space
from test_blender_join_faces import join
from test_blender_mesh_tools import edit_object

pytestmark = requires_bpy


def messages():
    """An operator's `self` that collects its reports."""
    said = []
    return SimpleNamespace(report=lambda _kind, text: said.append(text)), said


# --- clean up


def keyholed(z=0.0):
    """SQUARE with HOLE in one outline: along a slit to the hole, around it and back."""
    return [(*p, z) for p in [SQUARE[0], HOLE[0], *HOLE[1:], HOLE[0], *SQUARE]]


@pytest.mark.parametrize("flipped", [False, True])
def test_hole_in_one_outline_is_cut_in_edit_mode(clean_scene, flipped):
    points = keyholed()[::-1] if flipped else keyholed()
    ob = edit_object(clean_scene, points, faces=[tuple(range(len(points)))])
    before = bmesh.from_edit_mesh(ob.data).faces[:][0].normal.z
    assert clean_scene.ops.object.zonal_remove_holes(area_threshold=0.5) == {"FINISHED"}
    assert counts(ob)[1] == 1 and len(bmesh.from_edit_mesh(ob.data).faces[:][0].verts) == 10  # the hole is too large
    assert clean_scene.ops.object.zonal_remove_holes(area_threshold=2.0) == {"FINISHED"}
    assert counts(ob) == (4, 1)
    face = bmesh.from_edit_mesh(ob.data).faces[:][0]
    assert face.calc_area() == pytest.approx(12) and face.normal.z * before > 0


def test_loose_geometry_is_not_cleaned(clean_scene):
    bpy = clean_scene
    make_space(bpy, SQUARE)
    loose = bpy.data.collections.new("Zonal - Loose Geometry")
    bpy.context.scene.collection.children.link(loose)
    ob = add_surface(bpy, loose, keyholed(9.0), "keyholed")
    assert bpy.ops.object.zonal_remove_holes(area_threshold=2.0) == {"FINISHED"}
    assert len(ob.data.vertices) == len(keyholed())


def test_clean_up_panels_follow_the_mode(clean_scene):
    from zonal.blender.edit import cleanup

    for mode, objects, meshes in (("OBJECT", True, False), ("EDIT_MESH", False, True)):
        context = SimpleNamespace(mode=mode)
        assert cleanup.VIEW3D_PT_zonal_modeling_cleanup.poll(context) is objects
        assert cleanup.VIEW3D_PT_zonal_mesh_cleanup.poll(context) is meshes


# --- join faces


def test_join_says_what_was_removed_and_skipped(clean_scene):
    from zonal.blender.edit.separate import OBJECT_OT_zonal_join_faces as Join

    bpy = clean_scene
    col = make_space(bpy, SQUARE)
    walls = [o for o in col.objects if o.name.startswith("wall")]
    walls[0].zonal.constructionName, walls[1].zonal.constructionName = "Brick", "Wood"
    walls[2].modifiers.new("Bevel", "BEVEL")
    for ob in col.objects:
        ob.select_set(True)
    fake, said = messages()
    fake.merge, fake.distance, fake.join_subs, fake.subs_to_loose = True, 1e-4, False, False
    Join.execute(fake, bpy.context)
    assert "values that differed were removed" in said[0] and "Construction" in said[0]
    assert "1 object(s) skipped" in said[0]


def test_join_leaves_edit_mode(clean_scene):
    bpy = clean_scene
    col = make_space(bpy, SQUARE)
    bpy.context.view_layer.objects.active = col.objects[0]
    bpy.ops.object.mode_set(mode="EDIT")
    assert bpy.ops.object.zonal_join_faces() == {"FINISHED"}
    assert bpy.context.mode == "OBJECT" and len(col.objects) == 1


def test_options_without_effect_are_greyed_out(clean_scene):
    from zonal.blender.edit.mesh_tools import MESH_OT_zonal_flatten as Flatten
    from zonal.blender.edit.separate import OBJECT_OT_zonal_join_faces as Join

    rows = [MagicMock(), MagicMock()]
    layout = MagicMock(**{"row.side_effect": rows})
    Join.draw(SimpleNamespace(layout=layout, merge=False, join_subs=False), None)
    assert [r.enabled for r in rows] == [False, True]
    for reference, shown in (("VALUE", 3), ("ACTIVE", 2)):
        layout = MagicMock()
        Flatten.draw(SimpleNamespace(layout=layout, reference=reference), None)
        assert layout.column.return_value.prop.call_count == shown


def test_join_needs_two_surfaces(clean_scene):
    bpy = clean_scene
    col = make_space(bpy, SQUARE)
    assert join(bpy, [col.objects[0]]) == {"CANCELLED"} and len(col.objects) == 6


# --- spaces from a mesh


def test_open_mesh_becomes_a_space_with_a_warning(clean_scene):
    from zonal.blender.edit import modeling

    bpy = clean_scene
    bpy.ops.mesh.primitive_cube_add(size=4)
    cube = bpy.context.object
    bm = bmesh.new()
    bm.from_mesh(cube.data)
    bm.faces.ensure_lookup_table()
    bm.faces.remove(bm.faces[0])
    bm.to_mesh(cube.data)
    bm.free()
    bpy.ops.object.mode_set(mode="EDIT")
    operator = next(
        c
        for c in vars(modeling).values()
        if isinstance(c, type) and "self_intersect" in getattr(c, "__annotations__", {})
    )
    call = bpy.ops
    for part in operator.bl_idname.split("."):
        call = getattr(call, part)
    assert call(self_intersect=False) == {"FINISHED"}
    assert bpy.context.mode == "OBJECT"


def test_library_names_are_suggested(clean_scene, monkeypatch):
    from zonal.blender.edit import modeling

    monkeypatch.setattr(modeling, "library_names", lambda _scene, category: [category])
    assert modeling._library_search("zone")(None, clean_scene.context, "") == ["zone"]


# --- mesh tools


def test_normal_of_points_in_one_place(clean_scene):
    from zonal.blender.edit.mesh_tools import _fit_normal

    assert tuple(_fit_normal([(1, 2, 3)] * 4)) == (0, 0, 1)


def test_flatten_takes_all_vertices_if_none_is_selected(clean_scene):
    bpy = clean_scene
    ob = edit_object(bpy, [(0, 0, 0), (4, 0, 0.2), (4, 4, 0), (0, 4, 0.2)], faces=[(0, 1, 2, 3)])
    bpy.ops.mesh.select_all(action="DESELECT")
    assert bpy.ops.mesh.zonal_flatten() == {"FINISHED"}
    heights = {round(v.co.z, 4) for v in bmesh.from_edit_mesh(ob.data).verts}
    assert heights == {0.1}


def test_flatten_an_empty_mesh(clean_scene):
    edit_object(clean_scene, [])
    assert clean_scene.ops.mesh.zonal_flatten() == {"CANCELLED"}


# --- All Fields


def test_field_operators_without_an_owner(clean_scene):
    from zonal.blender.data import own_fields as F

    bpy = clean_scene
    bpy.context.scene.zonal_inspector.object = ""
    assert F.inspector_owner(bpy.context.scene) is None
    ops = bpy.ops.scene
    assert ops.zonal_field_add(field="Anything") == {"CANCELLED"}
    assert ops.zonal_field_add(tree="gone", node="gone", field="Anything") == {"CANCELLED"}
    assert ops.zonal_field_remove(index=0) == {"CANCELLED"}
    assert F._search(SimpleNamespace(type="OS_Building", name="No such field"), bpy.context, "") == []


def test_field_search_opens_only_with_something_to_offer(clean_scene, monkeypatch):
    from zonal.blender.data import own_fields as F

    add, popup = F.SCENE_OT_zonal_field_add, MagicMock()
    context = SimpleNamespace(window_manager=popup)
    fake, said = messages()
    fake.owner = lambda _context: None
    assert add.invoke(fake, context, None) == {"CANCELLED"} and not said
    fake.owner, fake.offer = lambda _context: "owner", lambda *_args: None
    monkeypatch.setattr(F, "_offered", [])
    assert add.invoke(fake, context, None) == {"CANCELLED"} and "all fields" in said[0]
    monkeypatch.setattr(F, "_offered", ["field"])
    assert add.invoke(fake, context, None) == {"RUNNING_MODAL"}
    popup.invoke_search_popup.assert_called_once_with(fake)
    assert F._items(None, None) is F._choices


def test_imported_file_that_cannot_be_read_offers_no_values(monkeypatch):
    from zonal.blender.data import kept
    from zonal.blender.data import own_fields as F

    def broken(*_args):
        raise RuntimeError("boom")

    monkeypatch.setattr(kept, "kept_files", lambda _scene: [SimpleNamespace(text="")])
    monkeypatch.setattr(F.K, "_read", broken)
    assert list(F._kept_objects(None)) == []
