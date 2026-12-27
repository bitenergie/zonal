"""The Properties editor (Object.zonal / draw_object_fields) and the Inspector must show the same values."""

import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from conftest import requires_bpy
from zonal.core import schema
from zonal.core.inspector import inspector_schema as S

pytestmark = requires_bpy

ENUM_KEYS = ("surfaceType", "outsideBoundaryCondition", "sunExposure", "windExposure")


class _Layout:
    """Fake UI layout that records every prop(data, name) call, however deeply nested."""

    def __init__(self, calls=None):
        self.calls = calls if calls is not None else []

    def prop(self, data, name, **kw):
        self.calls.append((data, name))

    def panel(self, *a, **k):
        return _Layout(self.calls), _Layout(self.calls)

    def __getattr__(self, name):
        if name in ("row", "column", "box", "split", "grid_flow"):
            return lambda *a, **k: _Layout(self.calls)
        return lambda *a, **k: MagicMock()


def _cube(bpy, collection="Office"):
    from zonal.blender.panels import inspector as bi

    bi._type_items_state.update(items=[], scene=None, n=-1)
    scene = bpy.context.scene
    col = bpy.data.collections.new(collection)
    scene.collection.children.link(col)
    bpy.ops.mesh.primitive_cube_add(size=2, location=(0, 0, 1))
    cube = bpy.context.object
    for c in list(cube.users_collection):
        c.objects.unlink(cube)
    col.objects.link(cube)
    bpy.ops.object.select_all(action="DESELECT")
    cube.select_set(True)
    bpy.ops.object.zonal_separate_faces()
    surfaces = sorted((o for o in scene.objects if o.type == "MESH"), key=lambda o: o.name)
    return scene, surfaces


def _ctx(bpy):
    return SimpleNamespace(scene=bpy.context.scene, view_layer=bpy.context.view_layer, window_manager=MagicMock())


SPACE_KEYS = (
    "spaceName",
    "thermalZoneName",
    "spaceTypeName",
    "buildingStoryName",
    "buildingUnitName",
    "constructionSetName",
)


@pytest.mark.parametrize("key", ["constructionName", "transmittanceScheduleName"])
def test_string_field_is_stored_on_the_object(clean_scene, key):
    from zonal.blender.data import surface_data as sd

    _scene, surfaces = _cube(clean_scene)
    ob = surfaces[0]
    assert getattr(ob.zonal, key) == "" and sd.value(ob, key) == ""
    setattr(ob.zonal, key, "Alpha")
    assert sd.value(ob, key) == "Alpha" and sd.extras(ob)[key] == "Alpha"
    assert key not in ob  # no plain custom property
    assert sd.set_value(ob, key, "")
    assert key not in sd.extras(ob)


@pytest.mark.parametrize("key", ["surfaceName", "outsideBoundaryConditionObjectName"])
def test_surface_reference_follows_renames_and_deletion(clean_scene, key):
    """References to other surfaces are object pointers: a rename keeps them, deleting the target clears them."""
    from zonal.blender.data import surface_data as sd

    bpy = clean_scene
    _scene, surfaces = _cube(bpy)
    ob, other = surfaces[0], surfaces[1]
    assert sd.set_value(ob, key, other.name)
    assert getattr(ob.zonal, sd.POINTER_FIELDS[key][0]) == other
    other.name = "Renamed"
    assert sd.value(ob, key) == "Renamed" and sd.extras(ob)[key] == "Renamed"
    assert not sd.set_value(ob, key, "missing")  # no such object: not stored
    bpy.data.objects.remove(other)
    assert sd.value(ob, key) == ""


@pytest.mark.parametrize("key", [k for k in SPACE_KEYS if k != "spaceName"])
def test_space_attribute_is_one_value_per_space(clean_scene, key):
    """A space attribute set on one surface is the value of the whole space (Collection.zonal), never per surface."""
    from zonal.blender.panels import inspector as bi

    scene, surfaces = _cube(clean_scene)
    a, b = surfaces[0], surfaces[1]
    setattr(a.zonal, key, "Alpha")
    assert key not in a and key not in b  # no per-surface custom property
    assert getattr(b.zonal, key) == "Alpha"  # the neighbour in the same space shows the same value
    assert getattr(bi.get_item(scene, "Space", "Office"), bi.SPACE_ATTR_FIELD[key]) == "Alpha"
    assert getattr(clean_scene.data.collections["Office"].zonal, bi.SPACE_ATTR_FIELD[key]) == "Alpha"
    setattr(b.zonal, key, "")
    assert getattr(a.zonal, key) == ""


@pytest.mark.parametrize("key", ENUM_KEYS)
def test_enum_field_round_trip(clean_scene, key):
    from zonal.blender.data import surface_data as sd

    _scene, surfaces = _cube(clean_scene)
    ob = surfaces[0]
    ob.zonal.property_unset(key)
    assert getattr(ob.zonal, key) == "DEFAULT" and sd.value(ob, key) == ""
    for choice in sd.ENUM_FIELDS[key][1]:
        assert sd.set_value(ob, key, choice)
        assert getattr(ob.zonal, key) == choice and sd.extras(ob)[key] == choice
        assert sd.set_value(ob, key, "")
        assert getattr(ob.zonal, key) == "DEFAULT" and key not in sd.extras(ob)


def test_unknown_enum_value_is_rejected(clean_scene):
    """A value the schema does not know (e.g. lower case from a file) is not stored; the importer keeps it as a
    plain custom property, so the export still sees and reports it."""
    from zonal.blender.data import surface_data as sd

    _scene, surfaces = _cube(clean_scene)
    ob = surfaces[0]
    ob.zonal.surfaceType = "Wall"
    assert not sd.set_value(ob, "surfaceType", "wall")
    assert ob.zonal.surfaceType == "Wall"
    with pytest.raises(TypeError):
        ob.zonal.surfaceType = "wall"
    rest = sd.apply_extras(ob, {"surfaceType": "wall", "custom": 1})
    assert rest == {"surfaceType": "wall", "custom": 1}


def test_properties_editor_and_inspector_draw_same_values(clean_scene):
    from zonal.blender.data import surface_data as sd
    from zonal.blender.panels import inspector as bi
    from zonal.blender.panels import props as bp

    bpy = clean_scene
    _scene, surfaces = _cube(bpy)
    wall = next(o for o in surfaces if sd.surface_type(o) == "Wall" and o is not surfaces[0])
    wall.zonal.thermalZoneName = "Z1"
    wall.zonal.constructionName = "Ext Wall"
    wall.zonal.outsideBoundaryCondition = "Surface"
    wall.zonal.adjacentSurface = surfaces[0]

    editor = _Layout()
    bp.draw_object_fields(editor, _ctx(bpy), wall)
    inspector = _Layout()
    bi._draw_object_fields(inspector, _ctx(bpy), "Surface", wall)

    # zone HVAC fields (zone_*) are stored on the thermal zone: not shown by the Inspector's Surface type
    ed = {n: getattr(d, n) for d, n in editor.calls if d == wall.zonal and not n.startswith("zone_")}
    ins = {n: getattr(d, n) for d, n in inspector.calls if d == wall.zonal}
    assert ins, "inspector drew nothing for the surface"
    for name, value in ins.items():
        assert name in ed, f"{name} is in the Inspector but not in the Properties editor"
        assert ed[name] == value, f"{name}: editor={ed[name]!r} inspector={value!r}"
    expected = {
        "spaceName": "Office",
        "thermalZoneName": "Z1",
        "constructionName": "Ext Wall",
        "outsideBoundaryCondition": "Surface",
        "adjacentSurface": surfaces[0],
        "surfaceType": "Wall",
    }
    for name, value in {**ed, **ins}.items():
        default = "DEFAULT" if name in ENUM_KEYS else ""
        assert value == expected.get(name, default), name


@pytest.mark.parametrize("tname", sorted(S.OBJECT_FIELDS))
def test_inspector_object_fields_all_exist(clean_scene, tname):
    from zonal.blender.panels.props import attr_of

    _scene, surfaces = _cube(clean_scene)
    for key, _label in S.OBJECT_FIELDS[tname]:
        assert hasattr(surfaces[0].zonal, attr_of(key)), key


def test_inspector_follows_surface_type_changed_in_editor(clean_scene):
    from zonal.blender.panels import inspector as bi

    scene, surfaces = _cube(clean_scene)
    bi.sync_from_object(scene, surfaces[0])
    insp = scene.zonal_inspector
    assert insp.type == "Surface" and insp.object == surfaces[0].name
    surfaces[0].zonal.surfaceType = "FixedWindow"
    bi.sync_from_object(scene, surfaces[0])
    assert insp.type == "SubSurface" and insp.object == surfaces[0].name
    assert surfaces[0].zonal.surfaceType in schema.SUBSURFACE_TYPES


def test_space_in_inspector_matches_editor(clean_scene):
    """The space of a surface is its collection, in the editor and in the Inspector."""
    from zonal.blender.panels import inspector as bi

    _scene, surfaces = _cube(clean_scene, "Office")
    ob = surfaces[0]
    assert ob.zonal.spaceName == "Office"
    assert "spaceName" not in ob
    assert bi._name_for_type(ob, "Space") == "Office"
    ob.zonal.spaceName = "Lab"  # the editor also moves the object into the matching collection
    assert bi._name_for_type(ob, "Space") == "Lab"
    assert [c.name for c in ob.users_collection] == ["Lab"]
    assert ob.zonal.spaceName == "Lab"


def test_space_follows_collection_move(clean_scene):
    """Moving an object to another collection changes its space everywhere (no stale property)."""
    from zonal.blender.panels import inspector as bi

    bpy = clean_scene
    _scene, surfaces = _cube(bpy, "Office")
    ob = surfaces[0]
    ob.zonal.spaceName = "Office"
    other = bpy.data.collections.new("Other")
    bpy.context.scene.collection.children.link(other)
    for c in list(ob.users_collection):
        c.objects.unlink(ob)
    other.objects.link(ob)
    assert ob.zonal.spaceName == "Other"
    assert bi._name_for_type(ob, "Space") == "Other"


def test_store_items_and_object_names_stay_in_sync(clean_scene):
    from zonal.blender.panels import inspector as bi
    from zonal.blender.panels import props as bp

    scene, surfaces = _cube(clean_scene)
    ob = surfaces[0]
    ob.zonal.thermalZoneName = "Z1"
    insp = scene.zonal_inspector
    insp.type = "ThermalZone"
    bi.sync_from_object(scene, ob)
    assert insp.object == ob.zonal.thermalZoneName == "Z1"
    assert bi.get_item(scene, "ThermalZone", "Z1") is not None
    bi.ensure_item(scene, "ThermalZone", "Z2")
    assert {"Z1", "Z2"} <= set(bp.category_names(scene, "zone"))
    assert {"Z1", "Z2"} <= set(bi.object_names(scene, "ThermalZone"))


def test_store_json_and_object_properties_agree(clean_scene):
    scene, surfaces = _cube(clean_scene)
    from zonal.blender.panels import inspector as bi

    surfaces[0].zonal.thermalZoneName = "Z1"
    bi.ensure_item(scene, "ThermalZone", "Z1").multiplier = 3
    data = json.loads(bi.export_json(scene))
    assert "Z1" in json.dumps(data)
    assert "thermalZoneName" not in surfaces[0]
    assert bi.get_item(scene, "Space", "Office").thermalZone == "Z1"
