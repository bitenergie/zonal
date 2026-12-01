"""Names removed from the library are hidden and skipped by the export."""

from conftest import requires_bpy


def test_encoding():
    from zonal.core.tools_core import decode_excluded, encode_excluded

    pairs = {("construction", "A"), ("zone", "B")}
    assert decode_excluded(encode_excluded(pairs)) == pairs
    assert decode_excluded("") == set() and decode_excluded("{bad") == set()


@requires_bpy
def test_remove_skips_template_object_and_restore(clean_scene, tmp_path):
    import openstudio

    bpy = clean_scene
    from zonal.blender import props as bp
    from zonal.blender.ui import build_options, export_targets, run_build

    scene = bpy.context.scene
    assert bpy.ops.scene.zonal_load_template(use_default=True) == {"FINISHED"}
    gone, kept = bp.library_names(scene, "construction")[:2]
    bpy.ops.mesh.primitive_plane_add()
    ob = bpy.context.object
    ob["constructionName"] = gone
    ob["thermalZoneName"] = "Zone R"

    def export():
        out = tmp_path / "m.osm"
        targets = export_targets(bpy.context, False)
        report = run_build(bpy.context, str(out), targets, build_options(bpy.context, targets, scale=1.0))
        model = openstudio.osversion.VersionTranslator().loadModel(openstudio.path(str(out))).get()
        return report, model

    for category, name in (("construction", gone), ("zone", "Zone R")):
        assert bpy.ops.scene.zonal_lib_remove(category=category, name=name) == {"FINISHED"}
        assert name not in bp.category_names(scene, category)
    report, model = export()
    assert not model.getConstructionByName(gone).is_initialized()
    assert model.getConstructionByName(kept).is_initialized()
    assert not list(model.getThermalZones()) and len(model.getSurfaces()) == 1
    assert sum("removed from the library" in w for w in report.warnings) == 2

    # loading the template again keeps it removed
    bpy.ops.scene.zonal_load_template(use_default=True)
    assert gone not in bp.library_names(scene, "construction")

    assert bpy.ops.scene.zonal_lib_restore(category="construction", name=gone) == {"FINISHED"}
    assert gone in bp.category_names(scene, "construction")
    assert export()[1].getConstructionByName(gone).is_initialized()


@requires_bpy
def test_add_from_list_is_exported_and_not_assigned(clean_scene):
    bpy = clean_scene
    from zonal.blender import props as bp
    from zonal.blender.inspector import get_item

    scene = bpy.context.scene
    bpy.ops.mesh.primitive_plane_add()
    ob = bpy.context.object
    bp.exclude_name(scene, "zone", "New Z")
    assert bpy.ops.object.zonal_lib_add("EXEC_DEFAULT", category="zone", name="New Z", assign=False) == {"FINISHED"}
    assert "thermalZoneName" not in ob and get_item(scene, "ThermalZone", "New Z") is not None
    assert not bp.excluded_names(scene, "zone")
    assert scene.zonal_library[scene.zonal_library_index].name == "New Z"
    ob["thermalZoneName"] = "Other"
    assert bpy.ops.scene.zonal_lib_sync(category="zone") == {"FINISHED"}
    assert "Other" in bp.library_names(scene, "zone")
