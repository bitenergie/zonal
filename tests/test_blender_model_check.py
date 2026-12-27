"""In-process Blender tests for blender/edit/model_check.py."""

from conftest import requires_bpy
from test_blender_cleanup import SQUARE, add_surface, make_space
from zonal.core.osm.gbxml_same_room import SAME_ROOM_KEY

pytestmark = requires_bpy


def state(bpy):
    return bpy.context.window_manager.zonal


def test_finding_selects_its_surfaces_and_changes_nothing(clean_scene):
    bpy = clean_scene
    make_space(bpy, SQUARE, name="ok")
    far = [(x + 20, y) for x, y in SQUARE]
    col = make_space(bpy, far, name="open")
    roof = next(o for o in col.objects if o.name.startswith("roof"))
    bpy.data.objects.remove(roof)
    before = {o.name: [tuple(v.co) for v in o.data.vertices] for o in bpy.context.scene.objects}
    assert bpy.ops.object.zonal_check_model() == {"FINISHED"}
    st = state(bpy)
    assert [(f.kind, f.name, f.cause) for f in st.findings] == [("ROOF_MISSING", "open", "UNKNOWN")]
    assert (st.clean_rooms, st.checked_rooms) == (1, 2)
    st.finding_index = 0
    (floor,) = bpy.context.selected_objects
    assert floor.name.startswith("floor") and floor.name in col.objects
    assert before == {o.name: [tuple(v.co) for v in o.data.vertices] for o in bpy.context.scene.objects}
    add_surface(bpy, col, [(*p, 3.0) for p in far], "roof")
    assert bpy.ops.object.zonal_check_model() == {"FINISHED"}
    assert not st.findings and st.clean_rooms == 2


def test_sizes_are_metres_in_other_units(clean_scene):
    bpy = clean_scene
    bpy.context.scene.unit_settings.scale_length = 0.01
    col = make_space(bpy, [(100 * x, 100 * y) for x, y in SQUARE], height=300.0)
    bpy.data.objects.remove(next(o for o in col.objects if o.name.startswith("roof")))
    assert bpy.ops.object.zonal_check_model(gap=0.45) == {"FINISHED"}
    (row,) = state(bpy).findings
    assert abs(row.size - 12.0) < 0.6


def test_same_room_surface_is_listed_until_it_is_changed(clean_scene):
    bpy = clean_scene
    col = make_space(bpy, SQUARE)
    roof = next(o for o in col.objects if o.name.startswith("roof"))
    roof[SAME_ROOM_KEY] = "Air"
    roof.zonal.outsideBoundaryCondition = "Adiabatic"
    bpy.ops.object.zonal_check_model()
    assert [f.kind for f in state(bpy).findings] == ["SAME_ROOM"]
    assert state(bpy).clean_rooms == 1
    roof.zonal.outsideBoundaryCondition = "Outdoors"
    bpy.ops.object.zonal_check_model()
    assert not state(bpy).findings


def test_nothing_to_check(clean_scene):
    bpy = clean_scene
    bpy.context.scene.collection.objects.link(bpy.data.objects.new("m", bpy.data.meshes.new("m")))
    assert bpy.ops.object.zonal_check_model() == {"CANCELLED"}
