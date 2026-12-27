"""Shading surface properties: UI fields and the transmittance schedule through the model."""

from unittest.mock import MagicMock

from conftest import requires_bpy
from zonal.core.osm import osm_builder, osm_reader
from zonal.core.osm.gltf_reader import Face, GltfScene

POLYGON = [(0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1)]


def _build(schedule: str, extras: dict):
    face = Face("Tree", POLYGON, {"surfaceType": "SiteShading", "transmittanceScheduleName": schedule})
    builder = osm_builder._Builder(GltfScene([face], extras, "Blender"), osm_builder.BuildOptions())
    return builder, builder.run()


def test_transmittance_schedule_roundtrip():
    store = '{"objects":[{"type":"ScheduleConstant","name":"Leaves","fields":{"scheduleValue":0.5}}]}'
    builder, report = _build("Leaves", {"zonalModel": store})
    assert not [w for w in report.warnings if "transmittance" in w]
    obj = osm_reader.read_model(builder.model)["objects"][0]
    assert obj["props"]["transmittanceScheduleName"] == "Leaves"


def test_missing_transmittance_schedule_warns():
    _builder, report = _build("Nope", {})
    assert any("'Nope' not found" in w for w in report.warnings)


@requires_bpy
def test_shading_ui(clean_scene):
    bpy = clean_scene
    from zonal.blender.panels import props as bp

    bpy.ops.mesh.primitive_plane_add()
    ob = bpy.context.object
    ctx = MagicMock(object=ob)
    assert bp.VIEW3D_PT_zonal_properties_zone.poll(ctx)
    ob.zonal.surfaceType = "SpaceShading"
    assert not bp.VIEW3D_PT_zonal_properties_zone.poll(ctx)
    ob.zonal.spaceName = "New"  # moves it into the space and names the space it shades
    assert ob.zonal.shadingSpace.name == "New" and ob.zonal.spaceName == "New"
    result = bpy.ops.object.zonal_lib_add(category="schedule", key="transmittanceScheduleName", name="T")
    assert result == {"FINISHED"}
    assert ob.zonal.transmittanceScheduleName == "T"
    layout = MagicMock()
    bp.draw_object_fields(layout, bpy.context, ob)
    layout.panel.assert_not_called()
