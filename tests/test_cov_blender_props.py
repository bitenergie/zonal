"""Surface eyedropper, library panel, zone setpoints and template files of blender/panels/props.py; script templates."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from conftest import requires_bpy
from test_blender_surface_ops import quad, select

pytestmark = requires_bpy

PLAN = [(0, 0, 0), (10, 0, 0), (10, 5, 0), (0, 5, 0)]


def _view_context(bpy):
    """A window with one 3D viewport covering (0, 0)-(100, 100), over the real scene."""
    region = SimpleNamespace(type="WINDOW", x=0, y=0, width=80, height=100)
    area = SimpleNamespace(type="VIEW_3D", x=0, y=0, width=100, height=100, regions=[region])
    area.spaces = SimpleNamespace(active=SimpleNamespace(region_3d=object()))
    context = MagicMock()
    context.window.screen.areas = [SimpleNamespace(type="OUTLINER"), area]
    context.scene, context.view_layer = bpy.context.scene, bpy.context.view_layer
    return context


def _aim(monkeypatch, x, y):
    from bpy_extras import view3d_utils

    monkeypatch.setattr(view3d_utils, "region_2d_to_origin_3d", lambda *a: (x, y, 10.0))
    monkeypatch.setattr(view3d_utils, "region_2d_to_vector_3d", lambda *a: (0.0, 0.0, -1.0))


def _click(x=10, y=10, kind="LEFTMOUSE"):
    return SimpleNamespace(type=kind, value="PRESS", mouse_x=x, mouse_y=y)


def test_pick_target(clean_scene, monkeypatch):
    bpy = clean_scene
    from zonal.blender.panels.props import pick_target

    floor = quad(bpy, "floor", PLAN, space="Office", stype="Floor")
    quad(bpy, "loose", [(20, 0, 0), (25, 0, 0), (25, 5, 0)], loose=True)
    context = _view_context(bpy)
    _aim(monkeypatch, 5, 2)
    assert pick_target(context, _click()) == floor
    assert pick_target(context, _click(90, 10)) is None  # over the sidebar, not the 3D region
    assert pick_target(context, _click(500, 10)) is None  # no viewport there
    _aim(monkeypatch, 24, 1)
    assert pick_target(context, _click()) is None  # loose geometry is not a surface
    _aim(monkeypatch, 500, 500)
    assert pick_target(context, _click()) is None


def test_eyedropper_operator(clean_scene, monkeypatch):
    bpy = clean_scene
    from zonal.blender.data import surface_data as sd
    from zonal.blender.panels.props import OBJECT_OT_zonal_pick_object as Pick

    floor = quad(bpy, "floor", PLAN, space="A", stype="Floor")
    roof = quad(bpy, "roof", [(20, 0, 0), (30, 0, 0), (30, 5, 0)], space="B", stype="RoofCeiling")
    context = _view_context(bpy)
    op = SimpleNamespace(key="outsideBoundaryConditionObjectName", report=MagicMock())
    op._finish = lambda c: Pick._finish(op, c)
    context.object = floor
    assert Pick.poll(context)
    assert Pick.invoke(op, context, None) == {"RUNNING_MODAL"}
    assert op.target == "floor"
    context.window.cursor_modal_set.assert_called_once_with("EYEDROPPER")

    assert Pick.modal(op, context, _click(kind="MOUSEMOVE")) == {"RUNNING_MODAL"}
    _aim(monkeypatch, 500, 500)
    assert Pick.modal(op, context, _click()) == {"RUNNING_MODAL"}  # clicked nothing: keep waiting
    _aim(monkeypatch, 5, 2)
    assert Pick.modal(op, context, _click()) == {"CANCELLED"}  # itself
    op.report.assert_called_once()
    _aim(monkeypatch, 28, 1)
    assert Pick.modal(op, context, _click()) == {"FINISHED"}
    assert sd.value(floor, "outsideBoundaryConditionObjectName") == roof.name
    assert Pick.modal(op, context, _click(kind="ESC")) == {"CANCELLED"}
    context.window.cursor_modal_restore.assert_called()


def test_zone_setpoint_operators(clean_scene):
    bpy = clean_scene
    from zonal.blender.panels import inspector as bi
    from zonal.blender.panels import props as bp
    from zonal.core.inspector import inspector_schema as S

    floor = quad(bpy, "floor", PLAN, space="Office", stype="Floor")
    select(bpy, floor)
    bi.ensure_item(bpy.context.scene, "Space", "Office").thermalZone = "Z1"
    key = next(iter(S.ZONE_SETPOINTS))

    op, context = SimpleNamespace(key=key), MagicMock()
    context.scene = bpy.context.scene
    bp.OBJECT_OT_zonal_zone_add.invoke(op, context, None)
    assert op.name and not op.name.endswith(" Schedule")

    assert bpy.ops.object.zonal_zone_add(key=key, name="Heat") == {"FINISHED"}
    assert getattr(floor.zonal, bp.zone_attr(key)) == "Heat"
    heat = bi.get_item(bpy.context.scene, "ScheduleConstant", "Heat")
    assert heat.scheduleValue == 20.0
    heat.scheduleValue = 18.0  # a schedule that exists keeps its value
    assert bpy.ops.object.zonal_zone_add(key=key, name="Heat") == {"FINISHED"}
    assert heat.scheduleValue == 18.0
    for other in S.ZONE_SETPOINTS:
        assert bpy.ops.object.zonal_zone_add(key=other, name=f"New {other}") == {"FINISHED"}
        made = bi.get_item(bpy.context.scene, "ScheduleConstant", f"New {other}")
        assert made.scheduleValue == S.NEW_SETPOINTS[other] > 0
    assert bpy.ops.object.zonal_zone_add(key=key, name="") == {"CANCELLED"}
    assert bpy.ops.object.zonal_zone_add(key="nope", name="x") == {"CANCELLED"}
    assert bpy.ops.object.zonal_zone_clear(key="nope") == {"CANCELLED"}
    assert bpy.ops.object.zonal_zone_clear(key=key) == {"FINISHED"}
    assert getattr(floor.zonal, bp.zone_attr(key)) == ""
    assert bpy.ops.object.zonal_lib_clear(key="spaceName") == {"FINISHED"}
    assert floor.users_collection[0].name == "Office"


def test_template_files_panel_and_operators(clean_scene, tmp_path, monkeypatch):
    bpy = clean_scene
    import openstudio

    from zonal.blender.panels import props as bp

    model = openstudio.model.Model()
    openstudio.model.Construction(model).setName("Wall A")
    extra = tmp_path / "extra.osm"
    model.save(openstudio.path(str(extra)), True)
    scene = bpy.context.scene
    scene.zonal.template_path = str(extra)
    assert bpy.ops.scene.zonal_import_resources(filepath=str(extra)) == {"FINISHED"}
    n = len(scene.zonal.templates)

    layout = MagicMock()
    bp.VIEW3D_PT_zonal_library.draw(SimpleNamespace(layout=layout), bpy.context)
    ids = [c.args[0] for c in layout.row.return_value.operator.call_args_list]
    assert ids.count("scene.zonal_reveal_template") == 1 + n

    tip = bp.SCENE_OT_zonal_reveal_template.description(None, SimpleNamespace(path=str(extra)))
    assert tip.startswith(str(extra))
    op = SimpleNamespace(path=str(tmp_path / "gone" / "x.osm"), report=MagicMock())
    assert bp.SCENE_OT_zonal_reveal_template.execute(op, bpy.context) == {"CANCELLED"}
    opened = []
    opened = []
    wm = SimpleNamespace(path_open=lambda filepath: opened.append(filepath))
    monkeypatch.setattr(bp, "bpy", SimpleNamespace(path=bpy.path, ops=SimpleNamespace(wm=wm)))  # no file browser
    assert bp.SCENE_OT_zonal_reveal_template.execute(SimpleNamespace(path=str(extra)), None) == {"FINISHED"}
    assert Path(opened[0]) == tmp_path
    monkeypatch.undo()

    for i in reversed(range(n)):
        assert bpy.ops.scene.zonal_remove_extra_template(index=i) == {"FINISHED"}
    bp.remove_extra_template(scene, 5)  # out of range: ignored
    assert not len(scene.zonal.templates)

    scene.zonal.template_path = ""
    broken = tmp_path / "missing.osm"
    with pytest.raises(RuntimeError):
        bpy.ops.scene.zonal_import_resources(filepath=str(broken))


def test_library_list_and_panel(clean_scene):
    bpy = clean_scene
    from zonal.blender.panels import props as bp

    scene = bpy.context.scene
    for name in ("Brick", "Concrete", "Timber"):
        bp.library_add(scene, "construction", name)
    bp.library_add(scene, "schedule", "Always On")
    scene.zonal_library_category = "construction"

    ul = SimpleNamespace(bitflag_filter_item=1, filter_name="CR", use_filter_sort_alpha=False)
    flags, order = bp.ZONAL_UL_library.filter_items(ul, bpy.context, scene, "zonal_library")
    shown = [i.name for i, f in zip(scene.zonal_library, flags, strict=True) if f]
    assert shown == ["Concrete"] and order == []
    ul.filter_name, ul.use_filter_sort_alpha = "", True
    flags, order = bp.ZONAL_UL_library.filter_items(ul, bpy.context, scene, "zonal_library")
    assert sum(bool(f) for f in flags) == 3 and len(order) == len(scene.zonal_library)

    bp.exclude_name(scene, "construction", "Timber")
    scene.zonal_library_index = 0
    layout = MagicMock()
    body = MagicMock()
    layout.panel.return_value = (MagicMock(), body)
    bp.VIEW3D_PT_zonal_library_list.draw(SimpleNamespace(layout=layout), bpy.context)
    side = layout.row.return_value.column.return_value
    ids = [c.args[0] for c in side.operator.call_args_list]
    assert ids == ["object.zonal_lib_add", "scene.zonal_lib_remove", "scene.zonal_lib_inspect"]
    removed = body.column.return_value.row.return_value
    removed.label.assert_called_once_with(text="Timber")


def test_inspect_needs_a_type_and_a_name(clean_scene):
    bpy = clean_scene
    assert bpy.ops.scene.zonal_lib_inspect(category="construction", name="") == {"CANCELLED"}


def test_script_templates_menu_and_operator(clean_scene):
    bpy = clean_scene
    from zonal.blender.panels import text_templates as tt

    key, (_label, filename, source) = next(iter(tt.TEMPLATES.items()))
    assert bpy.ops.text.zonal_insert_template(template=key) == {"FINISHED"}
    assert bpy.data.texts[filename].as_string().strip() == source.strip()
    assert bpy.ops.text.zonal_insert_template(template="nope") == {"CANCELLED"}

    context = SimpleNamespace(space_data=SimpleNamespace(type="TEXT_EDITOR", text=None))
    tt.TEXT_OT_zonal_insert_template.execute(SimpleNamespace(template=key), context)
    assert context.space_data.text.as_string().strip() == source.strip()

    layout = MagicMock()
    tt.TEXT_MT_zonal_templates.draw(SimpleNamespace(layout=layout), None)
    assert layout.operator.call_count == len(tt.TEMPLATES)
    tt._draw_menu(SimpleNamespace(layout=layout), None)
    assert layout.menu.call_args.args[0] == "TEXT_MT_zonal_templates"
