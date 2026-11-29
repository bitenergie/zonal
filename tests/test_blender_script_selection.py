"""In-process Blender tests: how the scene selection reaches the user scripts."""

import pytest

from conftest import requires_bpy

pytestmark = requires_bpy

ALTER = "Alter or Add Model Elements"


def pick(bpy, wanted):
    for o in bpy.context.view_layer.objects:
        o.select_set(bool(wanted(o)))


def test_selection_scripts_in_sequence(clean_scene):
    bpy = clean_scene
    s = bpy.context.scene.zonal_scripts
    s.category = "Create Standard Building Shapes"
    s.script = "Set Rectangular Floor Plan"
    assert bpy.ops.scene.zonal_run_script() == {"FINISHED"}
    s.category = ALTER
    pick(bpy, lambda o: o.get("surfaceType") == "Wall" and o.get("outsideBoundaryCondition") == "Outdoors")
    walls = {o.name for o in bpy.context.selected_objects}
    s.script = "Set Window to Wall Ratio"
    assert bpy.ops.scene.zonal_run_script() == {"FINISHED"}
    assert {o.name for o in bpy.context.selected_objects} == walls  # survives the scene update

    # the object name differs from the `subSurfaceName` the model uses
    window = next(o for o in bpy.context.scene.objects if o.get("surfaceType") == "FixedWindow")
    window.name = "My Window"
    pick(bpy, lambda o: o == window)
    s.script = "Add Overhangs by Projection Factor"
    assert bpy.ops.scene.zonal_run_script() == {"FINISHED"}
    shades = [o for o in bpy.context.scene.objects if "Shading" in str(o.get("surfaceType"))]
    assert len(shades) == 1
    assert len(bpy.context.selected_objects) == 1  # the window, under its model name


def test_selection_script_rejects_file_input(clean_scene):
    bpy = clean_scene
    s = bpy.context.scene.zonal_scripts
    s.category = ALTER
    s.script = "Set Window to Wall Ratio"
    s.source = "FILE"
    with pytest.raises(RuntimeError, match="set Input to Scene"):
        bpy.ops.scene.zonal_run_script()
