"""Daylighting Empties in Blender: import, create, export, script round trip."""

import numpy as np
import openstudio
import pytest

from conftest import requires_bpy
from zonal.core.osm import daylighting as core
from zonal.core.osm import osm_reader

pytestmark = requires_bpy


def _source_model():
    """Two spaces (one turned and moved) with a zone each; the first has all three daylighting objects."""
    m = openstudio.model.Model()
    for k, name in enumerate(("A", "B")):
        space = openstudio.model.Space(m)
        space.setName(name)
        if k == 0:
            space.setDirectionofRelativeNorth(30.0)
            space.setXOrigin(2.0)
        zone = openstudio.model.ThermalZone(m)
        zone.setName(f"Zone {name}")
        space.setThermalZone(zone)
        x = 10.0 * k
        floor = [openstudio.Point3d(*p) for p in ((x, 0, 0), (x, 4, 0), (x + 6, 4, 0), (x + 6, 0, 0))]
        s = openstudio.model.Surface(openstudio.Point3dVector(floor), m)
        s.setName(f"Floor {name}")
        s.setSpace(space)
    space, zone = m.getSpaceByName("A").get(), m.getThermalZoneByName("Zone A").get()
    control = openstudio.model.DaylightingControl(m)
    control.setName("Ctl")
    control.setSpace(space)
    core.set_local_pose(control, "DaylightingControl", (1, 2, 0.8), (0, 0, 45))
    control.setIlluminanceSetpoint(320)
    control.setLightingControlType("Continuous/Off")
    control.setMaximumAllowableDiscomfortGlareIndex(22)
    imap = openstudio.model.IlluminanceMap(m)
    imap.setName("Map")
    imap.setSpace(space)
    core.set_local_pose(imap, core.MAP, (0.5, 0.5, 0.8), (0, 0, 0))
    imap.setXLength(4.0)
    imap.setYLength(2.5)
    imap.setNumberofXGridPoints(5)
    glare = openstudio.model.GlareSensor(m)
    glare.setName("Glare")
    glare.setSpace(space)
    core.set_local_pose(glare, "GlareSensor", (2, 2, 1.2), (5, -10, 90))
    glare.setNumberofGlareViewVectors(3)
    assert zone.setPrimaryDaylightingControl(control) and zone.setIlluminanceMap(imap)
    zone.setFractionofZoneControlledbyPrimaryDaylightingControl(0.7)
    return m


def _load(path):
    r = openstudio.osversion.VersionTranslator().loadModel(openstudio.path(str(path)))
    assert r.is_initialized()
    return r.get()


def _data(model):
    out = osm_reader.read_model(model)
    return {d["name"]: d for d in out["daylighting"]}, out["zoneDaylighting"]


def _assert_same(model_a, model_b):
    (a, zones_a), (b, zones_b) = _data(model_a), _data(model_b)
    assert zones_a == zones_b
    assert set(a) == set(b)
    for name, d in a.items():
        assert np.allclose(d["matrix"], b[name]["matrix"], atol=1e-4), name
        assert d["space"] == b[name]["space"]
        assert d["fields"] == pytest.approx(b[name]["fields"]), name
        assert d.get("size") == b[name].get("size")


def _import(bpy, model, tmp_path):
    src = tmp_path / "in.osm"
    assert model.save(openstudio.path(str(src)), True)
    bpy.context.scene.zonal.template_path = ""
    assert bpy.ops.import_scene.openstudio_osm(filepath=str(src)) == {"FINISHED"}


def _export(bpy, tmp_path, **kw):
    out = tmp_path / "out.osm"
    assert bpy.ops.export_scene.openstudio_osm(filepath=str(out), **kw) == {"FINISHED"}
    return _load(out)


def test_import_export_roundtrip(clean_scene, tmp_path):
    bpy = clean_scene
    model = _source_model()
    _import(bpy, model, tmp_path)
    ctl, imap = bpy.data.objects["Ctl"], bpy.data.objects["Map"]
    assert ctl.type == "EMPTY" and ctl.zonal_kind == "DaylightingControl"
    assert tuple(imap.scale)[:2] == pytest.approx((4.0, 2.5))
    zone = bpy.context.scene.zonal.thermal_zone["Zone A"]
    assert zone.primaryDaylightingControl == ctl and zone.illuminanceMap == imap
    _assert_same(model, _export(bpy, tmp_path))


def test_edits_in_blender_are_exported(clean_scene, tmp_path):
    bpy = clean_scene
    _import(bpy, _source_model(), tmp_path)
    ctl, imap = bpy.data.objects["Ctl"], bpy.data.objects["Map"]
    ctl.name = "Renamed"  # the zone holds a pointer
    ctl.location.z = 1.5
    imap.scale.x = 3.0
    ctl.zonal_daylighting_control.illuminanceSetpoint = 250
    model = _export(bpy, tmp_path)
    tz = model.getThermalZoneByName("Zone A").get()
    control = tz.primaryDaylightingControl().get()
    assert control.nameString() == "Renamed" and control.illuminanceSetpoint() == 250
    assert control.positionZCoordinate() == pytest.approx(1.5)
    assert tz.illuminanceMap().get().xLength() == pytest.approx(3.0)


def test_deleted_control_and_selection_only(clean_scene, tmp_path):
    bpy = clean_scene
    _import(bpy, _source_model(), tmp_path)
    for ob in bpy.context.view_layer.objects:
        ob.select_set(ob.name == "Floor B")
    model = _export(bpy, tmp_path, use_selection=True)
    assert not model.getDaylightingControls() and not model.getGlareSensors()
    for c in list(bpy.data.objects["Ctl"].users_collection):
        c.objects.unlink(bpy.data.objects["Ctl"])  # what deleting does: the zone pointer keeps the object alive
    model = _export(bpy, tmp_path)
    assert not model.getDaylightingControls()
    assert not model.getThermalZoneByName("Zone A").get().primaryDaylightingControl().is_initialized()


def test_add_to_selected_spaces_assigns_zones(clean_scene, tmp_path):
    bpy = clean_scene
    model = _source_model()
    for kind in core.TYPES:
        for obj in getattr(model, f"get{kind}s")():
            obj.remove()
    _import(bpy, model, tmp_path)
    for ob in bpy.context.view_layer.objects:
        ob.select_set(ob.name == "Floor B")
    for kind in ("DaylightingControl", "DaylightingControl", "DaylightingControl", "IlluminanceMap", "GlareSensor"):
        assert bpy.ops.scene.zonal_add_daylighting(kind=kind) == {"FINISHED"}
    zone = bpy.context.scene.zonal.thermal_zone["Zone B"]
    assert zone.primaryDaylightingControl.name == "Daylighting Control"
    assert zone.secondaryDaylightingControl != zone.primaryDaylightingControl
    assert zone.illuminanceMap.name == "Illuminance Map"
    assert tuple(zone.primaryDaylightingControl.location) == pytest.approx((13.0, 2.0, 0.762))
    imap = zone.illuminanceMap
    assert tuple(imap.location) == pytest.approx((10.5, 0.5, 0.762))
    assert tuple(imap.scale)[:2] == pytest.approx((5.0, 3.0))
    out = _export(bpy, tmp_path)
    assert len(out.getDaylightingControls()) == 3 and len(out.getGlareSensors()) == 1
    assert {o.space().get().nameString() for o in out.getDaylightingControls()} == {"B"}


def test_placement_off_a_clicked_surface(clean_scene, tmp_path):
    bpy = clean_scene
    from zonal.blender.panels import daylighting

    _import(bpy, _source_model(), tmp_path)
    floor = bpy.data.objects["Floor B"]
    normal = floor.matrix_world.to_3x3() @ floor.data.polygons[0].normal
    assert normal.z < -0.9  # outward
    hit, loc, hit_normal, *_ = bpy.context.scene.ray_cast(
        bpy.context.view_layer.depsgraph, (12.0, 1.0, 5.0), (0.0, 0.0, -1.0)
    )
    assert hit and hit_normal.z < -0.9  # ray_cast gives the face normal, not one turned to the viewer
    ob, message = daylighting.place_on_surface(bpy.context.scene, "GlareSensor", floor, loc, hit_normal)
    assert tuple(ob.location) == pytest.approx((12.0, 1.0, 0.762)) and ob.users_collection[0].name == "B"
    assert ob.name in message
    assert daylighting.place_on_surface(bpy.context.scene, "GlareSensor", ob, loc, hit_normal)[0] is None


def test_concave_floor_point(addon):
    from mathutils import Vector

    from zonal.blender.panels.daylighting import floor_point
    from zonal.core.geom.geometry import point_in_polygon

    # a U shape: the centroid lies in the notch
    poly = [Vector((x, y, 0)) for x, y in ((0, 0), (6, 0), (6, 6), (5, 6), (5, 1), (1, 1), (1, 6), (0, 6))]
    p = floor_point(poly)
    assert point_in_polygon(tuple(p), [tuple(v) for v in poly], (0, 0, 1), 1e-6)


def test_overlay_geometry(clean_scene, tmp_path):
    bpy = clean_scene
    from zonal.blender.panels import daylighting

    _import(bpy, _source_model(), tmp_path)
    bpy.context.view_layer.update()
    lines, points = daylighting.map_lines(bpy.data.objects["Map"])
    assert len(lines) == 8 and len(points) == 5 * 10
    assert len(daylighting.arrow_lines(bpy.data.objects["Ctl"], 0.5)) == 6


def test_script_input_model_replaces_the_empties(clean_scene, tmp_path):
    """Scripts re-import the edited model: the daylighting objects must be replaced, not duplicated."""
    bpy = clean_scene
    from zonal.blender.io.importers import build_scene
    from zonal.blender.panels import scripts as bs

    _import(bpy, _source_model(), tmp_path)
    source = bs._scene_model(bpy.context)
    assert {"Ctl", "Map", "Glare"} <= set(source.replace_objs)
    previous = {}
    for n in source.replace_objs:
        ob = bpy.data.objects[n]
        previous[n] = ob.users_collection[0]
        bpy.data.objects.remove(ob, do_unlink=True)
    build_scene(bpy.context, osm_reader.read_model(source.model), 1.0, "x", previous)
    assert sorted(o.name for o in bpy.context.scene.objects if o.type == "EMPTY") == ["Ctl", "Glare", "Map"]
    _assert_same(_source_model(), _export(bpy, tmp_path))


def test_inspector_lists_and_draws(clean_scene, tmp_path):
    bpy = clean_scene
    from zonal.blender.panels import inspector

    _import(bpy, _source_model(), tmp_path)
    scene = bpy.context.scene
    assert inspector.object_names(scene, "DaylightingControl") == ["Ctl"]
    assert inspector._type_counts(scene)["IlluminanceMap"] == 1
    insp = scene.zonal_inspector
    insp.type = "DaylightingControl"
    assert insp.object == "Ctl" and bpy.context.view_layer.objects.active.name == "Ctl"
    inspector.sync_from_object(scene, bpy.data.objects["Glare"])
    assert (insp.type, insp.object) == ("GlareSensor", "Glare")
    insp.name = "Glare 2"
    assert "Glare 2" in bpy.data.objects
    inspector.sync_from_object(scene, bpy.data.objects["Floor A"])
    assert insp.type == "Surface"
    inspector.build_tree(scene)
    rows = {(r.kind, r.name) for r in bpy.context.window_manager.zonal.tree}
    assert ("IlluminanceMap", "Map") in rows
