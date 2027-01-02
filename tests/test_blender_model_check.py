"""In-process Blender tests for blender/edit/model_check.py."""

import json

import pytest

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


def test_same_room_surface_is_listed_on_request_until_it_is_changed(clean_scene):
    bpy = clean_scene
    col = make_space(bpy, SQUARE)
    roof = next(o for o in col.objects if o.name.startswith("roof"))
    roof[SAME_ROOM_KEY] = "Air"
    roof.zonal.outsideBoundaryCondition = "Adiabatic"
    bpy.ops.object.zonal_check_model()
    assert not state(bpy).findings
    bpy.ops.object.zonal_check_model(compare=True)
    assert [f.kind for f in state(bpy).findings] == ["SAME_ROOM"]
    assert state(bpy).clean_rooms == 1
    roof.zonal.outsideBoundaryCondition = "Outdoors"
    bpy.ops.object.zonal_check_model(compare=True)
    assert not state(bpy).findings


def test_nothing_to_check(clean_scene):
    bpy = clean_scene
    bpy.context.scene.collection.objects.link(bpy.data.objects.new("m", bpy.data.meshes.new("m")))
    assert bpy.ops.object.zonal_check_model() == {"CANCELLED"}


def kinds(bpy):
    return sorted(f.kind for f in state(bpy).findings)


def typed(col):
    """Zone, storey and names as an exported model has them."""
    import bpy

    from zonal.blender.panels.inspector import ensure_item

    item = ensure_item(bpy.context.scene, "Space", col.name)
    item.thermalZone, item.buildingStory = f"{col.name} zone", "Level 1"
    return col


def with_template(bpy):
    from zonal.blender.panels.props import DEFAULT_TEMPLATE

    bpy.context.scene.zonal.template_path = str(DEFAULT_TEMPLATE)


def test_imported_gbxml_only_counts_on_request(clean_scene, tmp_path):
    """Import, edit, check: the stored shell no longer describes the room, which is no fault of the model."""
    bpy = clean_scene
    typed(make_space(bpy, SQUARE, name="room"))
    path = str(tmp_path / "a.xml")
    assert bpy.ops.export_scene.openstudio_gbxml(filepath=path) == {"FINISHED"}
    bpy.ops.wm.read_factory_settings(use_empty=True)
    assert bpy.ops.import_scene.openstudio_gbxml(filepath=path) == {"FINISHED"}
    from zonal.blender.edit.model_check import has_import_data
    from zonal.blender.edit.rebuild import store_shell

    (col,) = [c for c in bpy.data.collections if any(o.type == "MESH" for o in c.objects)]
    assert not has_import_data(bpy.context.scene)  # OpenStudio writes no shell
    store_shell(col, [[tuple(v.co) for v in o.data.vertices] for o in col.objects], 12.0, 36.0)
    assert has_import_data(bpy.context.scene)
    stored = json.loads(col["zonal_shell"])
    for ob in col.objects:  # 4 x 3 m become 6 x 3 m
        for v in ob.data.vertices:
            v.co.x = 6.0 if v.co.x > 3.9 else v.co.x
    bpy.ops.object.zonal_check_model()
    assert not state(bpy).findings and state(bpy).clean_rooms == 1
    bpy.ops.object.zonal_check_model(compare=True)
    assert kinds(bpy) == ["FLOOR_AREA"]
    from zonal.blender.edit.model_check import _label

    assert _label("FLOOR_AREA")[0].endswith("(gbXML)") and not _label("DOUBLED")[0].endswith("(gbXML)")
    assert json.loads(col["zonal_shell"]) == stored  # Rebuild Rooms and the export need it


def test_mesh_with_several_faces_is_listed(clean_scene):
    bpy = clean_scene
    col = make_space(bpy, SQUARE)
    bpy.ops.mesh.primitive_cube_add()
    cube = bpy.context.object
    for c in list(cube.users_collection):
        c.objects.unlink(cube)
    col.objects.link(cube)
    bpy.data.objects.remove(next(o for o in col.objects if o.name.startswith("roof")))
    bpy.ops.object.zonal_check_model()
    assert [(f.kind, json.loads(f.objects)) for f in state(bpy).findings] == [("MULTI_FACE", [cube.name])]
    assert (state(bpy).clean_rooms, state(bpy).checked_rooms) == (0, 1)
    cube.zonal.surfaceType = "SiteShading"
    bpy.ops.object.zonal_check_model()
    assert kinds(bpy) == ["ROOF_MISSING"]


@pytest.mark.parametrize("fmt", ["OSM", "IDF", "GBXML", "SDD"])
def test_formats_change_nothing(clean_scene, tmp_path, fmt):
    pytest.importorskip("openstudio")
    bpy = clean_scene
    with_template(bpy)
    col = typed(make_space(bpy, SQUARE, name="room"))
    window = add_surface(bpy, col, [(1, 0, 1), (2, 0, 1), (2, 0, 2), (1, 0, 2)], "window")
    window.zonal.surfaceType = "FixedWindow"
    window.zonal.parentSurface = next(o for o in col.objects if all(v.co.y == 0 for v in o.data.vertices))
    bpy.ops.wm.save_as_mainfile(filepath=str(tmp_path / "a.blend"))
    for m in list(window.modifiers):
        window.modifiers.remove(m)
    before = sorted(o.name for o in bpy.data.objects)
    assert bpy.ops.object.zonal_check_model(check_for=fmt) == {"FINISHED"}
    found = [(f.kind, f.name, f.message) for f in state(bpy).findings]
    assert [f[0] for f in found] == (["NO_WEATHER", "NO_DESIGN_DAYS"] if fmt == "IDF" else []), found
    assert state(bpy).clean_rooms == 1  # findings without a room do not count
    assert sorted(o.name for o in bpy.data.objects) == before and not window.modifiers
    assert [p.name for p in tmp_path.iterdir()] == ["a.blend"]


def test_format_findings_select_objects(clean_scene):
    pytest.importorskip("openstudio")
    bpy = clean_scene
    with_template(bpy)
    make_space(bpy, SQUARE, name="ok")
    bad = make_space(bpy, [(x + 20, y) for x, y in SQUARE], name="bad")
    typed(bpy.data.collections["ok"])
    wall = next(o for o in bad.objects if o.name.startswith("wall"))
    wall.data.flip_normals()
    bpy.ops.object.zonal_check_model(check_for="OSM")
    st = state(bpy)
    assert kinds(bpy) == ["FLIPPED", "NO_ZONE"] and st.clean_rooms == 1
    st.finding_index = next(i for i, f in enumerate(st.findings) if f.kind == "FLIPPED")
    assert bpy.context.selected_objects == [wall]


def test_problem_of_the_room_is_not_told_twice(clean_scene):
    pytest.importorskip("openstudio")
    bpy = clean_scene
    with_template(bpy)
    col = typed(make_space(bpy, SQUARE))
    bpy.data.objects.remove(next(o for o in col.objects if o.name.startswith("roof")))
    floor = next(o for o in col.objects if o.name.startswith("floor"))
    floor.zonal.surfaceType = "Floor"
    floor.data.flip_normals()
    bpy.ops.object.zonal_check_model(check_for="GBXML")
    assert kinds(bpy) == ["ROOF_MISSING", "WRONG_SIDE"]  # not NOT_CLOSED, not EXPORT_REPAIR
    assert "upside-down" in next(f.message for f in state(bpy).findings if f.kind == "WRONG_SIDE")


def test_without_openstudio(clean_scene, monkeypatch):
    bpy = clean_scene
    make_space(bpy, SQUARE)
    from zonal.blender import preferences

    def missing():
        raise ImportError("OpenStudio python bindings not found")

    monkeypatch.setattr(preferences, "load_openstudio", missing)
    assert bpy.ops.object.zonal_check_model() == {"FINISHED"} and not state(bpy).findings
    assert bpy.ops.object.zonal_check_model(check_for="OSM") == {"FINISHED"}
    (row,) = state(bpy).findings
    assert (row.kind, row.name, row.severity) == ("BUILD_FAILED", "", "ERROR") and "not found" in row.message


def test_panel_passes_the_options_of_the_scene(clean_scene):
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    from zonal.blender.edit.model_check import VIEW3D_PT_zonal_model_check as Panel

    bpy = clean_scene
    col = make_space(bpy, SQUARE)
    scene = bpy.context.scene
    scene.zonal_check_for = "IDF"
    bpy.ops.object.zonal_check_model(check_for="IDF")
    state(bpy).finding_index = 0

    def draw():
        layout = MagicMock()
        Panel.draw(SimpleNamespace(layout=layout), bpy.context)
        operator = layout.row.return_value.operator.return_value
        return [c.args[1] for c in layout.prop.call_args_list], operator

    shown, operator = draw()
    assert not shown and (operator.check_for, operator.compare) == ("IDF", False)
    next(iter(col.objects))[SAME_ROOM_KEY] = "Air"
    scene.zonal_check_compare = True
    shown, operator = draw()
    assert shown == ["zonal_check_compare"] and operator.compare is True


def test_list_and_explanation_of_a_problem(clean_scene):
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    from zonal.blender.edit import model_check as M

    bpy = clean_scene
    col = make_space(bpy, SQUARE, name="open")
    bpy.data.objects.remove(next(o for o in col.objects if o.name.startswith("roof")))
    bpy.ops.object.zonal_check_model()
    st = state(bpy)
    (row,) = st.findings

    def labels(draw):
        layout = MagicMock()
        draw(layout)
        return [str(kw.get("text", "")) for name, _args, kw in layout.mock_calls if name.endswith("label")]

    def item():
        return labels(lambda lay: M.ZONAL_UL_findings.draw_item(None, None, lay, None, row, None, None, "", 0))

    def panel():
        return labels(lambda lay: M.VIEW3D_PT_zonal_model_check.draw(SimpleNamespace(layout=lay), bpy.context))

    title, explanation = M._label(row.kind)
    assert item() == [title, "open", f"{row.size:.0f} {M.UNITS[row.kind]}"]
    st.finding_index = 0
    text = panel()
    assert title in text and explanation.split()[0] in " ".join(text) and "0 / 1" in text
    assert "Other Room" not in text
    row.other, row.message, row.cause = "next", "a hint", "NONE"
    text = panel()
    assert {"Other Room", "next", "a hint"} <= set(text)
    row.name = ""  # a problem of the model, not of a room
    assert "Whole Model" in item() and "Whole Model" in panel()
    st.findings_scene = "Another"
    assert "Rooms Without Problems" not in panel()  # the result belongs to another scene
    assert M.VIEW3D_PT_zonal_model_check.poll(SimpleNamespace(mode="OBJECT"))
    assert not M.VIEW3D_PT_zonal_model_check.poll(SimpleNamespace(mode="EDIT_MESH"))


def test_filter_looks_in_problem_and_room(clean_scene):
    from types import SimpleNamespace

    from zonal.blender.edit import model_check as M

    bpy = clean_scene
    for i, name in enumerate(("Office", "Hall")):
        col = make_space(bpy, [(x + 20 * i, y) for x, y in SQUARE], name=name)
        bpy.data.objects.remove(next(o for o in col.objects if o.name.startswith("roof")))
    bpy.ops.object.zonal_check_model()
    st = state(bpy)

    def shown(text):
        fake = SimpleNamespace(filter_name=text, bitflag_filter_item=8)
        flags, order = M.ZONAL_UL_findings.filter_items(fake, None, st, "findings")
        assert order == []
        return [r.name for r, f in zip(st.findings, flags, strict=True) if f] if flags else None

    assert shown("") is None
    assert shown("hall") == ["Hall"] and shown("nowhere") == []
    assert sorted(shown(M._label(st.findings[0].kind)[0])) == ["Hall", "Office"]
