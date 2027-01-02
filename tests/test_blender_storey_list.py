"""In-process Blender tests for blender/panels/storey_list.py (Storeys dropdown of the viewport header)."""

import pytest

from conftest import requires_bpy
from test_blender_cleanup import SQUARE, make_space

pytestmark = requires_bpy


@pytest.fixture
def model(clean_scene):
    """Two storeys, the upper one with a shading surface kept in another collection."""
    bpy = clean_scene
    low, high = make_space(bpy, SQUARE, name="a"), make_space(bpy, SQUARE, name="b")
    low.zonal.buildingStory, high.zonal.buildingStory = "Z Ground", "A Upper"
    for ob in high.objects:
        ob.location.z = 3
    shades = bpy.data.collections.new("Shades")
    bpy.context.scene.collection.children.link(shades)
    shade = high.objects[0].copy()
    shades.objects.link(shade)
    shade.zonal.surfaceType, shade.zonal.shadingSpace = "SpaceShading", high
    bpy.context.view_layer.update()
    return bpy, low, high, shade


def test_storeys_are_sorted_by_height(model):
    from zonal.blender.panels.props import library_add
    from zonal.blender.panels.storey_list import storeys

    bpy, low, high, shade = model
    library_add(bpy.context.scene, "story", "Empty")
    rows = storeys(bpy.context)
    assert [n for n, _ in rows] == ["A Upper", "Z Ground", "Empty"]
    assert {o.name for o in rows[0][1]} == {shade.name, *(o.name for o in high.objects)}
    assert len(rows[1][1]) == len(low.objects) and rows[2][1] == []


def test_toggle_visible(model):
    bpy, low, high, shade = model
    high.objects[0].hide_set(True)  # partly hidden: the first click hides the rest
    assert bpy.ops.object.zonal_storey_visible(name="A Upper") == {"FINISHED"}
    assert all(o.hide_get() for o in [shade, *high.objects]) and not any(o.hide_get() for o in low.objects)
    bpy.ops.object.zonal_storey_visible(name="A Upper")
    assert not any(o.hide_get() for o in [shade, *high.objects])


def test_toggle_selectable(model):
    bpy, low, high, _shade = model
    low.objects[0].select_set(True)
    high.objects[0].select_set(True)
    assert bpy.ops.object.zonal_storey_selectable(name="Z Ground") == {"FINISHED"}
    assert all(o.hide_select for o in low.objects) and not any(o.hide_select for o in high.objects)
    assert not low.objects[0].select_get() and high.objects[0].select_get()
    bpy.ops.object.zonal_storey_selectable(name="Z Ground")
    assert not any(o.hide_select for o in low.objects)


def test_toggle_surface_type(model):
    from zonal.blender.panels.storey_list import type_objects

    bpy, low, high, shade = model
    window, door = low.objects[0].copy(), low.objects[0].copy()
    for ob, kind in ((window, "Skylight"), (door, "GlassDoor")):
        low.objects.link(ob)
        ob.zonal.surfaceType = kind
    bpy.context.view_layer.update()
    found = type_objects(bpy.context)
    assert found["WINDOW"] == [window] and found["DOOR"] == [door] and found["SHADING"] == [shade]
    walls = found["WALL"]
    assert {o.users_collection[0].name for o in walls} == {"a", "b"}
    walls[0].select_set(True)
    window.select_set(True)
    assert bpy.ops.object.zonal_type_selectable(group="WALL") == {"FINISHED"}
    assert all(o.hide_select for o in walls) and not walls[0].select_get()
    assert window.select_get() and not any(o.hide_select for o in [window, door, shade, *found["FLOOR"]])
    bpy.ops.object.zonal_type_selectable(group="WALL")
    assert not any(o.hide_select for o in walls)


def test_surface_type_without_objects(model):
    from zonal.blender.panels.storey_list import OBJECT_OT_zonal_type_selectable as Op

    bpy, *_ = model
    props = type("Props", (), {"bl_rna": bpy.ops.object.zonal_type_selectable.get_rna_type(), "group": "DOOR"})
    assert "glass doors" in Op.description(bpy.context, props)
    assert bpy.ops.object.zonal_type_selectable(group="DOOR") == {"CANCELLED"}


def test_storey_without_objects_and_excluded_collection(model):
    from zonal.blender.panels.storey_list import storey_objects

    bpy, _low, _high, _shade = model
    assert bpy.ops.object.zonal_storey_visible(name="Nothing") == {"CANCELLED"}
    bpy.context.view_layer.layer_collection.children["a"].exclude = True
    bpy.context.view_layer.update()
    assert storey_objects(bpy.context)["Z Ground"] == []


def test_panel_draws_a_row_per_storey(model):
    from zonal.blender.panels import storey_list

    bpy, *_ = model
    bpy.ops.object.zonal_storey_visible(name="Z Ground")
    bpy.ops.object.zonal_type_selectable(group="SHADING")
    log, types = [], []

    class Layout:
        def column(self, **kw):
            return self

        row = column

        def label(self, text="", **kw):
            log.append(text)

        def operator(self, idname, icon="", **kw):
            if idname == "object.zonal_type_selectable":
                types.append(kw["depress"])
            else:
                log.append(icon)
            return type("Op", (), {})()

        def popover(self, panel, **kw):
            log.append(panel)

    me = type("P", (), {"layout": Layout()})
    storey_list.VIEW3D_PT_zonal_storeys.draw(me, bpy.context)
    assert types == [True, True, True, False, False, False]  # no windows and doors, shading locked
    on, eye = "RESTRICT_SELECT_OFF", "HIDE_OFF"
    assert log == ["Storeys", "A Upper", on, eye, "Z Ground", on, "HIDE_ON"]
    log.clear()
    storey_list.draw_header(me.layout, bpy.context)
    assert log == ["VIEW3D_PT_zonal_storeys"]


def test_header_is_restored(addon, monkeypatch):
    from zonal.blender.panels import storey_list

    header = addon.types.VIEW3D_HT_header
    calls = []
    monkeypatch.setattr(storey_list, "draw_header", lambda *a: calls.append("storeys"))
    assert header.draw_xform_template is storey_list._draw_xform
    storey_list.unregister()
    try:
        assert header.draw_xform_template.__module__ == "bl_ui.space_view3d"
        monkeypatch.setattr(header, "draw_xform_template", staticmethod(lambda *a: calls.append("blender")))
        storey_list.register()
        header.draw_xform_template(None, None)
        assert calls == ["blender", "storeys"]
        storey_list.unregister()
    finally:
        monkeypatch.undo()
        storey_list.register()
