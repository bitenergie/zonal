"""Interactive parts of blender/edit/modeling.py (Info Tool, dialogs, panels, pie) driven with stand-in events."""

import sys
from types import SimpleNamespace
from unittest.mock import MagicMock

from conftest import requires_bpy
from test_blender_surface_ops import quad, select

pytestmark = requires_bpy

PLAN = [(0, 0, 0), (10, 0, 0), (10, 5, 0), (0, 5, 0)]


def _event(kind, value="PRESS"):
    return SimpleNamespace(type=kind, value=value, mouse_region_x=5, mouse_region_y=7)


def _info_tool(cls):
    """A stand-in operator instance that runs the real methods of `cls`."""
    op = SimpleNamespace(lines=[], mouse=(0, 0), hit=None)
    op._pick = lambda c, e: cls._pick(op, c, e)
    op._end = lambda c: cls._end(op, c)
    return op


def test_info_tool_hover_select_and_leave(clean_scene, monkeypatch):
    bpy = clean_scene
    from bpy_extras import view3d_utils

    from zonal.blender.edit.modeling import VIEW3D_OT_zonal_info_tool as Tool

    floor = quad(bpy, "floor", PLAN, space="Office", stype="Floor")
    other = quad(bpy, "other", [(20, 0, 0), (21, 0, 0), (21, 1, 0)], space="Office", stype="Floor")
    select(bpy, other)
    origin = [(5.0, 2.0, 10.0)]
    monkeypatch.setattr(view3d_utils, "region_2d_to_origin_3d", lambda *a: origin[0])
    monkeypatch.setattr(view3d_utils, "region_2d_to_vector_3d", lambda *a: (0.0, 0.0, -1.0))
    context = MagicMock()
    context.scene, context.view_layer = bpy.context.scene, bpy.context.view_layer
    op = _info_tool(Tool)
    op._handle = handle = object()
    removed = []
    monkeypatch.setattr(bpy.types.SpaceView3D, "draw_handler_remove", lambda h, region: removed.append(h))

    assert Tool.modal(op, context, _event("MIDDLEMOUSE")) == {"PASS_THROUGH"}
    assert Tool.modal(op, context, _event("NUMPAD_1")) == {"PASS_THROUGH"}
    assert Tool.modal(op, context, _event("A")) == {"RUNNING_MODAL"}

    assert Tool.modal(op, context, _event("MOUSEMOVE")) == {"RUNNING_MODAL"}
    assert op.hit == (floor, 0) and op.mouse == (5, 7)
    assert any("Office" in line for line in op.lines)

    assert Tool.modal(op, context, _event("LEFTMOUSE")) == {"RUNNING_MODAL"}
    assert list(bpy.context.view_layer.objects.selected) == [floor]
    assert bpy.context.view_layer.objects.active == floor

    origin[0] = (500.0, 500.0, 10.0)  # nothing under the mouse
    Tool.modal(op, context, _event("MOUSEMOVE"))
    assert op.hit == (None, -1) and op.lines == []

    assert Tool.modal(op, context, _event("ESC")) == {"CANCELLED"}
    assert removed == [handle]
    context.workspace.status_text_set.assert_called_with(None)


def test_info_tool_invoke_poll_and_draw(clean_scene, monkeypatch):
    bpy = clean_scene
    from zonal.blender.edit import modeling

    Tool = modeling.VIEW3D_OT_zonal_info_tool
    view = SimpleNamespace(area=SimpleNamespace(type="VIEW_3D"), region_data=object())
    assert Tool.poll(view)
    assert not Tool.poll(SimpleNamespace(area=None, region_data=None))

    added = []
    monkeypatch.setattr(bpy.types.SpaceView3D, "draw_handler_add", lambda *a: added.append(a) or "handle")
    context, op = MagicMock(), SimpleNamespace()
    assert Tool.invoke(op, context, _event("LEFTMOUSE")) == {"RUNNING_MODAL"}
    assert op._handle == "handle" and op.mouse == (5, 7) and added[0][0] is modeling._draw_info
    context.window_manager.modal_handler_add.assert_called_once_with(op)

    blf = MagicMock()
    monkeypatch.setitem(sys.modules, "blf", blf)
    modeling._draw_info(op)
    blf.draw.assert_not_called()
    op.lines = ["Floor", "Office"]
    modeling._draw_info(op)
    assert [c.args[1] for c in blf.draw.call_args_list] == ["Floor", "Office"]


def test_dialogs_take_the_zone_default_from_the_preferences(clean_scene, monkeypatch):
    from zonal.blender import preferences
    from zonal.blender.edit import modeling

    monkeypatch.setattr(preferences, "prefs", lambda: SimpleNamespace(new_zone_for_space=False))
    for cls in (modeling.OBJECT_OT_zonal_spaces_from_diagram, modeling.OBJECT_OT_zonal_spaces_from_mesh):
        op, context = SimpleNamespace(zone_per_space=True), MagicMock()
        cls.invoke(op, context, None)
        assert op.zone_per_space is False
        context.window_manager.invoke_props_dialog.assert_called_once_with(op)
    op, context = SimpleNamespace(), MagicMock()
    modeling.OBJECT_OT_zonal_set_space_attributes.invoke(op, context, None)
    context.window_manager.invoke_props_dialog.assert_called_once_with(op)


class _Layout:
    """Fake layout that records its buttons as (operator, text, kind of layout)."""

    def __init__(self, kind="panel", buttons=None):
        self.kind, self.buttons = kind, [] if buttons is None else buttons

    def column(self, align=False):
        return _Layout("aligned" if align else "column", self.buttons)

    row = column

    def grid_flow(self, **kw):
        assert kw["row_major"] and kw["columns"] == 2 and kw["even_columns"] and kw["align"]
        return _Layout("grid", self.buttons)

    def operator(self, idname, text=None, **kw):
        self.buttons.append((idname, text, self.kind))
        return SimpleNamespace()


def _buttons(panel, mode="OBJECT"):
    """The buttons of a panel as (operator without prefix, text): those of the grid and the full-width ones below it."""
    layout = _Layout()
    context = SimpleNamespace(mode=mode, scene=SimpleNamespace(zonal_match_scope="ALL"))
    panel.draw(SimpleNamespace(layout=layout), context)
    grid = [(i.split(".zonal_")[1], t) for i, t, kind in layout.buttons if kind == "grid"]
    wide = [(i.split(".zonal_")[1], t) for i, t, kind in layout.buttons if kind == "aligned"]
    assert len(grid) + len(wide) == len(layout.buttons)  # nothing outside: no gaps
    assert [kind for _, _, kind in layout.buttons] == ["grid"] * len(grid) + ["aligned"] * len(wide)
    return grid, wide


def test_surface_and_subsurface_buttons(clean_scene, monkeypatch):
    from zonal.blender.panels import sidebar

    monkeypatch.setattr(sidebar, "field_row", lambda *a, **k: MagicMock())
    assert _buttons(sidebar.VIEW3D_PT_zonal_modeling_matching) == (
        [("match_surfaces", "Match"), ("match_surfaces", "Unmatch")],
        [("match_surfaces", "Intersect"), ("separate_faces", None), ("join_faces", None)],
    )
    assert _buttons(sidebar.VIEW3D_PT_zonal_modeling_loose) == (
        [("project_loose", "Project Selected"), ("project_loose", "Project All")],
        [("to_loose", None)],
    )


def test_spaces_and_shading_buttons(clean_scene):
    from zonal.blender.edit import modeling

    assert _buttons(modeling.VIEW3D_PT_zonal_modeling_spaces) == (
        [
            ("spaces_from_diagram", "From Diagram"),
            ("spaces_from_mesh", "From Mesh"),
            ("cut_storeys", None),
            ("cut_plane", None),
            ("set_space_attributes", "Set Attributes"),
            ("zone_per_space", None),
        ],
        [],
    )
    grid, wide = _buttons(modeling.VIEW3D_PT_zonal_modeling_shading)
    assert [text for _, text in grid] == ["Site", "Building", "Space", "Interior Partition"] and not wide


def test_cleanup_buttons_in_object_and_edit_mode(clean_scene):
    from zonal.blender.edit import cleanup

    grid, wide = _buttons(cleanup.VIEW3D_PT_zonal_modeling_cleanup)
    assert not wide and [op for op, _ in grid] == [
        *("rebuild_rooms", "exterior_shell"),
        *("align_walls", "join_coplanar"),
        *("close_roof_gaps", "remove_short_segments"),
        *("remove_self_intersections", "remove_holes"),
    ]
    grid, wide = _buttons(cleanup.VIEW3D_PT_zonal_mesh_cleanup, mode="EDIT_MESH")
    assert not wide and [op for op, _ in grid] == [
        *("join_coplanar", "remove_short_segments"),
        *("remove_self_intersections", "remove_holes"),
    ]


def test_pie_lists_the_tools(clean_scene):
    from zonal.blender.edit import modeling

    layout = MagicMock()
    modeling.VIEW3D_MT_PIE_zonal_tools.draw(SimpleNamespace(layout=layout), None)
    assert layout.menu_pie.return_value.operator.call_count == 7


def test_space_tools_without_usable_selection(clean_scene):
    bpy = clean_scene
    loose = quad(bpy, "loose", PLAN, loose=True)
    select(bpy, loose)
    assert bpy.ops.object.zonal_set_space_attributes(space_type="Office") == {"CANCELLED"}
    assert bpy.ops.object.zonal_set_shading(group="SiteShading") == {"CANCELLED"}
    assert bpy.ops.object.zonal_set_partition() == {"CANCELLED"}
    assert bpy.ops.object.zonal_spaces_from_mesh() == {"CANCELLED"}
