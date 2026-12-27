"""Panels, menus and small operators of ui.py, results.py, search.py and mesh_tools.py."""

from types import SimpleNamespace
from unittest.mock import MagicMock

from conftest import requires_bpy
from test_blender_mesh_tools import edit_object
from test_blender_surface_ops import quad, select

pytestmark = requires_bpy

PLAN = [(0, 0, 0), (10, 0, 0), (10, 5, 0), (0, 5, 0)]


def test_warnings_dialog(clean_scene, monkeypatch):
    bpy = clean_scene
    from zonal.blender import preferences

    Show = preferences.SCENE_OT_zonal_show_warnings
    for messages, labels in (([], 1), ([f"warning {i} " + "x" * 100 for i in range(25)], 22)):
        monkeypatch.setattr(preferences, "LAST_MESSAGES", messages)
        layout, context = MagicMock(), MagicMock()
        Show.invoke(SimpleNamespace(), context, None)
        context.window_manager.invoke_props_dialog.assert_called_once()
        text = bpy.data.texts["Zonal Report"].as_string()
        assert text == ("\n".join(messages) if messages else "No warnings.")
        Show.draw(SimpleNamespace(layout=layout), context)
        shown = [c.kwargs["text"] for c in layout.column.return_value.label.call_args_list]
        assert len(shown) == labels and all(len(t) <= 90 for t in shown)
    assert Show.execute(None, None) == {"FINISHED"}


def test_file_menus(clean_scene):
    from zonal.blender import ui
    from zonal.blender.io import exporters, importers
    from zonal.blender.panels import main

    for cls, kind in ((main.SCENE_MT_zonal_import, "import"), (main.SCENE_MT_zonal_export, "export")):
        layout = MagicMock()
        cls.draw(SimpleNamespace(layout=layout), None)
        ids = [c.args[0] for c in layout.operator.call_args_list]
        assert ids == [f"{kind}_scene.openstudio_{key}" for key, _label in main._FORMATS]
    for draw, op in (
        (ui.menu_func_sdd, exporters.EXPORT_SCENE_OT_openstudio_sdd),
        (ui.menu_func_import_sdd, importers.IMPORT_SCENE_OT_openstudio_sdd),
        (ui.menu_func_idf, exporters.EXPORT_SCENE_OT_openstudio_idf),
        (ui.menu_func_import_idf, importers.IMPORT_SCENE_OT_openstudio_idf),
    ):
        layout = MagicMock()
        draw(SimpleNamespace(layout=layout), None)
        assert layout.operator.call_args.args[0] == op.bl_idname


def test_open_in_openstudio_application(clean_scene, monkeypatch, tmp_path):
    bpy = clean_scene
    import subprocess

    from zonal.blender import preferences
    from zonal.blender.io import exporters

    Open = exporters.SCENE_OT_zonal_open_in_app
    exe = tmp_path / "App.exe"
    exe.write_text("", "utf-8")
    started = []
    monkeypatch.setattr(subprocess, "Popen", lambda args, cwd: started.append(args))
    op = SimpleNamespace(report=MagicMock())

    monkeypatch.setattr(preferences, "prefs", lambda: None)
    assert Open.execute(op, bpy.context) == {"CANCELLED"}  # no executable set

    monkeypatch.setattr(
        preferences, "prefs", lambda: SimpleNamespace(openstudio_app_path=str(exe), show_warnings=False)
    )
    monkeypatch.setattr(exporters, "export_targets", lambda *a: {})
    assert Open.execute(op, bpy.context) == {"CANCELLED"}  # nothing to export

    built = []
    monkeypatch.setattr(exporters, "export_targets", lambda *a: {"ob": {}})
    monkeypatch.setattr(exporters, "build_options", lambda *a, **k: None)
    monkeypatch.setattr(exporters, "run_build", lambda c, out, *a: built.append(out) or SimpleNamespace(warnings=[]))
    assert Open.execute(op, bpy.context) == {"FINISHED"}
    assert built[0].endswith("untitled.osm") and started == [[str(exe), built[0]]]

    monkeypatch.setattr(exporters, "run_build", MagicMock(side_effect=RuntimeError("boom")))
    assert Open.execute(op, bpy.context) == {"CANCELLED"}
    assert op.report.call_args.args == ({"ERROR"}, "boom") and len(started) == 1


def test_results_panels(clean_scene):
    bpy = clean_scene
    from zonal.blender.panels import results as r

    scene = bpy.context.scene
    s = scene.zonal_results
    assert not r._ResultsSub.poll(bpy.context)  # nothing loaded yet
    s.variables.add().name = "Zone Temperature"
    assert r._ResultsSub.poll(bpy.context)

    def draw(cls):
        layout = MagicMock()
        panel = SimpleNamespace(layout=layout)
        panel._begin = lambda context: r._ResultsSub._begin(panel, context)
        cls.draw(panel, bpy.context)
        if hasattr(cls, "draw_header"):
            cls.draw_header(panel, bpy.context)
        return layout

    col = draw(r.VIEW3D_PT_zonal_results_labels).column.return_value
    assert "decimals" in [c.args[1] for c in col.prop.call_args_list]
    col = draw(r.VIEW3D_PT_zonal_results_animation).column.return_value
    assert "start_frame" in [c.args[1] for c in col.prop.call_args_list]

    box = draw(r.VIEW3D_PT_zonal_results_heatmap).column.return_value
    box.label.assert_called_once()  # no material yet: a hint instead of the ramp
    s.manual_range = True
    mat = bpy.data.materials.new(r.HEATMAP_MAT)
    node = mat.node_tree.nodes.new("ShaderNodeValToRGB")
    node.name = "Ramp"
    box = draw(r.VIEW3D_PT_zonal_results_heatmap).column.return_value
    box.template_color_ramp.assert_called_once()
    assert "range_max" in [c.args[1] for c in box.prop.call_args_list]

    for key, stops in r.HEATMAP_PRESETS.items():
        s.preset = key  # the update callback rewrites the ramp
        ramp = node.color_ramp.elements
        assert len(ramp) == len(stops)
        assert [round(e.position, 4) for e in ramp] == [round(p, 4) for p, _c in stops]


def test_search_hits_and_view_layer(clean_scene):
    bpy = clean_scene
    from zonal.blender.panels import search

    a = quad(bpy, "a", PLAN, space="Office", stype="Floor")
    b = quad(bpy, "b", PLAN, space="Office", stype="RoofCeiling")
    select(bpy, b)
    scene = bpy.context.scene
    hits = [SimpleNamespace(name="a"), SimpleNamespace(name="gone")]
    search.hit_picked(SimpleNamespace(hit_index=0, hits=hits), bpy.context)
    assert list(bpy.context.view_layer.objects.selected) == [a]
    assert bpy.context.view_layer.objects.active == a
    for index in (1, 7):  # unknown object, out of range
        search.hit_picked(SimpleNamespace(hit_index=index, hits=hits), bpy.context)
    assert list(bpy.context.view_layer.objects.selected) == [a]

    layout = MagicMock()
    search.ZONAL_UL_search_hits.draw_item(None, bpy.context, layout, None, hits[0], 0, None, "", 0)
    layout.label.assert_called_once_with(text="a", icon="MESH_DATA")

    scene.zonal_search.report = ""
    assert bpy.ops.object.zonal_search_view_layer() == {"CANCELLED"}
    scene.zonal_search.report = "a"
    assert bpy.ops.object.zonal_search_view_layer(name="Found") == {"FINISHED"}
    layer = scene.view_layers["Found"]
    assert not a.hide_get(view_layer=layer) and b.hide_get(view_layer=layer)


def test_mesh_tool_panels(clean_scene):
    from zonal.blender.edit import mesh_tools as mt

    for cls, name in ((mt.VIEW3D_PT_zonal_mesh_2d, "2d"), (mt.VIEW3D_PT_zonal_mesh_3d, "3d")):
        layout = MagicMock()
        cls.draw(SimpleNamespace(layout=layout), None)
        ids = [c.args[0] for c in layout.column.return_value.operator.call_args_list]
        assert ids and all(i.startswith("mesh.zonal_") for i in ids), name
    layout = MagicMock()
    mt.VIEW3D_PT_zonal_mesh_tools.draw(SimpleNamespace(layout=layout), None)
    layout.label.assert_called_once()
    for mode, size in (("PITCH", "pitch"), ("HEIGHT", "height")):
        layout = MagicMock()
        mt.MESH_OT_zonal_roof_builder.draw(SimpleNamespace(layout=layout, mode=mode), None)
        assert size in [c.args[1] for c in layout.column.return_value.prop.call_args_list]


def test_trim_needs_the_right_selection(clean_scene):
    bpy = clean_scene
    import pytest

    edit_object(bpy, [(0, 0, 0), (1, 0, 0), (2, 0, 0), (3, 0, 0)], [(0, 1), (1, 2), (2, 3)])
    with pytest.raises(RuntimeError, match="exactly two"):
        bpy.ops.mesh.zonal_trim_edges(mode="L")
    with pytest.raises(RuntimeError, match="active selected edge"):
        bpy.ops.mesh.zonal_trim_edges(mode="T")
    bpy.ops.object.mode_set(mode="OBJECT")
