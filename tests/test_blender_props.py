"""In-process tests of blender_props (Object.zonal fields, library, template operators, panels)."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from conftest import requires_bpy

pytestmark = requires_bpy


def _mesh(bpy, name="Obj", collection=None):
    bpy.ops.mesh.primitive_plane_add()
    ob = bpy.context.object
    ob.name = name
    if collection is not None:
        for c in list(ob.users_collection):
            c.objects.unlink(ob)
        collection.objects.link(ob)
    return ob


def test_pure_helpers(clean_scene):
    bpy = clean_scene
    from zonal.blender.panels import props as bp

    scene = bpy.context.scene
    assert bp.library_add(scene, "zone", "Z1") is True
    assert bp.library_add(scene, "zone", "Z1") is False
    assert bp.library_add(scene, "zone", "") is False
    assert bp.library_names(scene, "zone") == ["Z1"]
    assert bp.used_names(scene, "nonsense") == set()
    ob = _mesh(bpy)
    key = bp.LIBRARY_CATEGORIES["zone"][0]
    ob[key] = "Z2"
    assert bp.used_names(scene, "zone") == {"Z2"}
    assert {"Z1", "Z2"} <= set(bp.category_names(scene, "zone"))
    ctx = SimpleNamespace(scene=scene)
    assert "Z1" in bp._library_search("zone")(None, ctx, "")


def test_assign_space(clean_scene):
    bpy = clean_scene
    from zonal.blender.panels import props as bp

    ob = _mesh(bpy)
    bp.assign_space(ob, "Room")
    assert [c.name for c in ob.users_collection] == ["Room"]
    bp.assign_space(ob, "Room")  # existing collection, already linked
    other = _mesh(bpy, "Other")
    bp.assign_space(other, "Room")
    assert len(bpy.data.collections["Room"].objects) == 2


def test_string_fields(clean_scene):
    bpy = clean_scene
    ob = _mesh(bpy)
    ob.zonal.thermalZoneName = "Zone X"  # outside any space: kept on the object itself
    assert ob["thermalZoneName"] == "Zone X" and ob.zonal.thermalZoneName == "Zone X"
    ob.zonal.thermalZoneName = ""
    assert "thermalZoneName" not in ob
    ob.zonal.thermalZoneName = ""  # already absent
    ob.zonal.spaceName = "Sp"
    assert ob.users_collection[0].name == "Sp"
    ob.zonal.thermalZoneName = "Zone Y"  # in a space now: stored on the space
    assert "thermalZoneName" not in ob and bpy.data.collections["Sp"].zonal.thermalZone == "Zone Y"
    parent = _mesh(bpy, "P")
    ob.zonal.parentSurface = parent
    assert ob.zonal.parentSurface.name == "P"
    empty = bpy.data.objects.new("E", None)
    bpy.context.scene.collection.objects.link(empty)
    empty.zonal.spaceName = "NoAssign"  # non mesh: no collection move
    assert "NoAssign" not in bpy.data.collections
    ob.zonal.parentSurface = empty  # the pointer only accepts mesh objects (poll), Python is not stopped
    assert ob.zonal.parentSurface == empty


def test_enum_fields(clean_scene):
    bpy = clean_scene
    ob = _mesh(bpy)
    assert ob.zonal.sunExposure == "DEFAULT"
    ob.zonal.sunExposure = "NoSun"
    assert ob.zonal.sunExposure == "NoSun" and "sunExposure" not in ob
    ob.zonal.sunExposure = "DEFAULT"
    ob.zonal.surfaceType = "Wall"
    assert ob.zonal.surfaceType == "Wall"
    ob.zonal.surfaceType = "DEFAULT"
    with pytest.raises(TypeError):
        ob.zonal.outsideBoundaryCondition = "bogus"
    assert ob.zonal.outsideBoundaryCondition == "DEFAULT"


def test_lib_add_operator(clean_scene):
    bpy = clean_scene
    from zonal.blender.panels import props as bp

    scene = bpy.context.scene
    ob = _mesh(bpy)
    ob.select_set(True)
    assert bpy.ops.object.zonal_lib_add("EXEC_DEFAULT", category="zone", name="ZoneN") == {"FINISHED"}
    assert ob["thermalZoneName"] == "ZoneN" and "ZoneN" in bp.library_names(scene, "zone")
    assert bpy.ops.object.zonal_lib_add("EXEC_DEFAULT", category="zone", name="") == {"CANCELLED"}
    assert bpy.ops.object.zonal_lib_add("EXEC_DEFAULT", category=bp.SPACE, name="Sp9") == {"FINISHED"}
    assert ob.users_collection[0].name == "Sp9" and "spaceName" not in ob
    # a space with no mesh target still creates its collection
    ob.select_set(False)
    bpy.data.objects.remove(ob)
    assert bpy.ops.object.zonal_lib_add("EXEC_DEFAULT", category=bp.SPACE, name="Sp10") == {"FINISHED"}
    assert bpy.data.collections.get("Sp10") is not None

    wm = MagicMock()
    ctx = SimpleNamespace(scene=scene, window_manager=wm)
    op = SimpleNamespace(category=bp.SPACE, name="")
    bp.OBJECT_OT_zonal_lib_add.invoke(op, ctx, None)
    assert op.name.startswith("Space")
    op = SimpleNamespace(category="zone", name="")
    bp.OBJECT_OT_zonal_lib_add.invoke(op, ctx, None)
    assert op.name
    assert wm.invoke_props_dialog.call_count == 2


def test_clear_remove_targets(clean_scene):
    bpy = clean_scene
    from zonal.blender.panels import props as bp

    scene = bpy.context.scene
    ob = _mesh(bpy)
    ob["thermalZoneName"] = "A"
    assert bp._targets(bpy.context) == [ob]  # selected mesh
    assert bpy.ops.object.zonal_lib_clear(key="thermalZoneName") == {"FINISHED"}
    assert "thermalZoneName" not in ob
    assert bpy.ops.object.zonal_lib_clear(key="thermalZoneName") == {"FINISHED"}
    bp.library_add(scene, "zone", "A")
    assert bpy.ops.scene.zonal_lib_remove(category="zone", name="nope") == {"FINISHED"}
    assert bp.library_names(scene, "zone") == ["A"]
    assert bpy.ops.scene.zonal_lib_remove(category="zone", name="A") == {"FINISHED"}
    assert bp.library_names(scene, "zone") == []
    # active (not selected) object fallback
    ob.select_set(False)
    assert bp._targets(SimpleNamespace(selected_objects=[], object=ob)) == []
    assert bp._targets(SimpleNamespace(selected_objects=[], object=None)) == []


def test_templates(clean_scene, tmp_path):
    bpy = clean_scene
    from zonal.blender.panels import props as bp

    scene = bpy.context.scene
    assert bpy.ops.scene.zonal_load_template(use_default=True) == {"FINISHED"}
    assert scene.zonal.template_path == str(bp.DEFAULT_TEMPLATE)
    assert bpy.ops.scene.zonal_clear_template() == {"FINISHED"}
    assert scene.zonal.template_path == ""
    with pytest.raises(RuntimeError):  # ERROR report becomes an exception through bpy.ops
        bpy.ops.scene.zonal_load_template(filepath=str(tmp_path / "missing.osm"))
    f = tmp_path / "t.osm"
    f.write_text("OS:SpaceType,\n  {x},\n  Tmpl Type;\n", encoding="utf-8")
    assert bpy.ops.scene.zonal_load_template(filepath=str(f)) == {"FINISHED"}

    wm = MagicMock()
    ctx = SimpleNamespace(scene=scene, window_manager=wm)
    cls = bp.SCENE_OT_zonal_load_template
    assert cls.invoke(SimpleNamespace(use_default=False), ctx, None) == {"RUNNING_MODAL"}
    wm.fileselect_add.assert_called_once()
    me = SimpleNamespace(use_default=True, execute=lambda c: {"FINISHED"})
    assert cls.invoke(me, ctx, None) == {"FINISHED"}


def test_panels(clean_scene):
    bpy = clean_scene
    from zonal.blender.panels import props as bp

    scene = bpy.context.scene
    ob = _mesh(bpy)
    ctx = SimpleNamespace(scene=scene, object=ob)
    assert bp.VIEW3D_PT_zonal_properties.poll(ctx)
    assert not bp.VIEW3D_PT_zonal_properties.poll(SimpleNamespace(object=None))
    empty = bpy.data.objects.new("E", None)
    assert not bp.VIEW3D_PT_zonal_properties.poll(SimpleNamespace(object=empty))

    ob.zonal.surfaceType = "FixedWindow"
    ob.zonal.outsideBoundaryCondition = "Surface"
    bp.VIEW3D_PT_zonal_properties.draw(SimpleNamespace(layout=MagicMock()), ctx)
    ob["spaceName"] = "S"
    ob.zonal.surfaceType = "Wall"
    ob.zonal.outsideBoundaryCondition = "Outdoors"
    lay = MagicMock()
    lay.panel.return_value = (MagicMock(), MagicMock())
    bp.draw_object_fields(lay, ctx, ob)
    bp.assign_space(ob, "Col")
    del ob["spaceName"]
    bp.draw_object_fields(lay, ctx, ob)

    for i in range(35):
        bp.library_add(scene, "zone", f"Z{i}")
    lay = MagicMock()
    bp.VIEW3D_PT_zonal_library.draw(SimpleNamespace(layout=lay), ctx)
    scene.zonal.template_path = "C:/x/t.osm"
    bp.VIEW3D_PT_zonal_library.draw(SimpleNamespace(layout=lay), ctx)


class _Rows:
    """Fake layout that records its props and operators in drawing order."""

    enabled = True

    def __init__(self, calls=None):
        self.calls = [] if calls is None else calls

    def row(self, **kw):
        return _Rows(self.calls)

    column = split = row

    def panel(self, idname, **kw):
        self.calls.append(idname)
        return _Rows([]), None

    def label(self, **kw):
        pass

    separator = template_list = label

    def prop(self, data, name, **kw):
        self.calls.append(name)

    def operator(self, idname, **kw):
        self.calls.append(idname.split(".zonal_")[1])
        return SimpleNamespace()


def test_boundary_is_the_first_section(clean_scene):
    from zonal.blender.panels import props as bp

    subs = [c.bl_label for c in bp.CLASSES if issubclass(c, bp._PropertiesSub)]
    assert subs == ["Boundary", "Space", "Thermal Zone"]
    layout = _Rows()
    bp.draw_object_fields(layout, clean_scene.context, _mesh(clean_scene))
    sections = [c for c in layout.calls if c.startswith("zonal_obj_")]
    assert sections == ["zonal_obj_boundary", "zonal_obj_space", "zonal_obj_zone"]


def test_select_button_follows_the_value(clean_scene):
    bpy = clean_scene
    from zonal.blender.panels import inspector as bi
    from zonal.blender.panels import props as bp

    ob = _mesh(bpy)
    ob.zonal.spaceName = "Office"
    ob.zonal.thermalZoneName = "Zone"
    for key, buttons in (
        ("spaceName", ["lib_add"]),
        ("constructionName", ["lib_add", "lib_clear"]),
        ("transmittanceScheduleName", ["lib_add", "lib_clear"]),
        ("surfaceName", ["pick_object", "lib_clear"]),
    ):
        layout = _Rows()
        bp._field(layout, ob, key)
        assert layout.calls == [bp.attr_of(key), "select_members", *buttons]

    layout = _Rows()
    bp.draw_zone_fields(layout, bpy.context, ob)
    setpoints = layout.calls[1:]  # after the ideal air loads
    assert len(setpoints) == 16
    for i in range(0, 16, 4):
        assert setpoints[i + 1 : i + 4] == ["select_members", "zone_add", "zone_clear"]

    insp = bpy.context.scene.zonal_inspector
    insp.picker, insp.type = "TYPE", "ThermalZone"
    layout = _Rows()
    bi.VIEW3D_PT_zonal_inspector.draw(SimpleNamespace(layout=layout), bpy.context)
    assert layout.calls == ["picker", "type", "object", "select_members", "model_add", "model_remove"]
