"""Failure and repair paths of core/osm/osm_builder.py: each must warn, raise or fall back, never pass silently."""

import json
from unittest.mock import MagicMock

import pytest

pytest.importorskip("openstudio")
import openstudio

from gltf_factory import box_quads
from zonal.core.inspector import inspector_schema as S
from zonal.core.osm import model_writer as mw
from zonal.core.osm import osm_builder as ob
from zonal.core.osm import surface_geometry as sg
from zonal.core.osm.gltf_reader import Face, GltfScene
from zonal.core.osm.kept import KeptFile

TYPES = ["Floor", "RoofCeiling", "Wall", "Wall", "Wall", "Wall"]


def box_scene(store=None):
    faces = [
        Face(f"S {k}", [tuple(map(float, p)) for p in quad], {"spaceName": "Office", "surfaceType": t}, f"S {k}")
        for (k, quad), t in zip(box_quads(0, 0, 0, 10, 5, 3).items(), TYPES)
    ]
    extras = {"zonalModel": S.dumps_model(store)} if store else {}
    return GltfScene(faces, extras, "t")


def build(store=None, **opts):
    return ob.build_model(box_scene(store), ob.BuildOptions(y_up=False, **opts))


def builder(model=None):
    return ob._Builder(box_scene(), ob.BuildOptions(y_up=False, base_model=model))


def test_bad_colour_is_reported():
    store = [{"type": "BuildingStory", "name": "Story A", "values": {"renderingColor": "red"}}]
    _model, report = build(store)
    assert any("is not a #RRGGBB colour" in w for w in report.warnings)


def test_missing_setpoint_schedule_is_reported():
    key = next(iter(S.ZONE_SETPOINTS))
    store = [
        {"type": "ThermalZone", "name": "Z", "values": {key: "no such schedule"}},
        {"type": "Space", "name": "Office", "values": {"thermalZone": "Z"}},
    ]
    model, report = build(store)
    assert any("'no such schedule' not found" in w for w in report.warnings)
    assert not model.getThermostatSetpointDualSetpoints()  # no empty thermostat


def test_template_schedules_are_not_overwritten():
    model = openstudio.model.Model()
    constant = openstudio.model.ScheduleConstant(model)
    constant.setName("Fixed")
    ruleset = openstudio.model.ScheduleRuleset(model)
    ruleset.setName("Weekly")
    b = builder(model)

    b.apply_store_schedule("Fixed", {"scheduleValue": 0.25, "dayProfiles": json.dumps({"default": [[24, 1]]})})
    assert constant.value() == 0.25  # the value of a template constant may change, its profile may not
    b.apply_store_schedule("Weekly", {"scheduleValue": 0.5})
    assert len(model.getScheduleConstants()) == 1
    assert sum("Inspector rules / values ignored" in w for w in b.report.warnings) == 2


def test_type_limits_are_created_once():
    b = builder()
    assert b.type_limits(None) is None and b.type_limits({"name": ""}) is None
    limits = b.type_limits({"name": "Fraction", "lower": 0.0, "upper": 1.0})
    assert limits.upperLimitValue().get() == 1.0
    assert b.type_limits({"name": "Fraction", "upper": 5.0}).handle() == limits.handle()
    assert limits.upperLimitValue().get() == 1.0


def test_times_round_up_to_the_next_hour():
    time = builder()._time(7.9999)
    assert (time.hours(), time.minutes()) == (8, 0)


def test_unreadable_weather_file_is_reported(tmp_path):
    bad = tmp_path / "bad.epw"
    bad.write_text("not an epw", "utf-8")
    b = builder()
    b.apply_weather_file({"epwPath": str(bad)}, "WeatherFile")
    assert any("bad.epw" in w for w in b.report.warnings)


def test_missing_adjacent_partner_resets_the_boundary():
    b = builder()
    wall = MagicMock()
    wall.adjacentSurface.return_value.is_initialized.return_value = False
    wall.outsideBoundaryCondition.return_value = "Surface"  # OpenStudio itself refuses to set this state
    b.surfaces["W"] = wall
    b.pending_adjacent.append(("surface", "W", "gone"))
    b.resolve_adjacency()
    assert any("'gone' not found" in w for w in b.report.warnings)
    assert any("without an adjacent surface" in w for w in b.report.warnings)
    wall.assignDefaultSunExposure.assert_called_once()
    wall.assignDefaultWindExposure.assert_called_once()


@pytest.mark.parametrize("accepted", [True, False])
def test_one_way_adjacency_is_repaired_or_reset(accepted):
    b = builder()
    for kind, store in (("Surface", b.surfaces), ("SubSurface", b.sub_surfaces)):
        obj = MagicMock()
        partner = getattr(obj, f"adjacent{kind}").return_value
        partner.is_initialized.return_value = True
        back = getattr(partner.get.return_value, f"adjacent{kind}").return_value
        back.is_initialized.return_value = False
        getattr(obj, f"setAdjacent{kind}").return_value = accepted
        store["a"] = obj
    b.check_adjacency()
    assert sum("does not point back, fixed" in w for w in b.report.warnings) == 2
    assert b.surfaces["a"].resetAdjacentSurface.called is not accepted
    assert b.sub_surfaces["a"].resetAdjacentSubSurface.called is not accepted


def test_bulk_load_falls_back_when_the_text_does_not_load(monkeypatch):
    class Broken:
        def loadModel(self, path):
            return MagicMock(**{"is_initialized.return_value": False})

    monkeypatch.setattr(openstudio.osversion, "VersionTranslator", Broken)
    model, report = build(bulk_surfaces=0)
    assert any("created one by one instead" in w for w in report.warnings)
    assert len(model.getSurfaces()) == 6 and len(model.getSpaces()) == 1


@pytest.mark.parametrize(
    ("module", "translator", "method", "write"),
    [
        ("gbxml", "GbXMLForwardTranslator", "modelToGbXML", mw.scene_to_gbxml),
        ("sdd", "SddForwardTranslator", "modelToSDD", mw.scene_to_sdd),
    ],
)
def test_translator_failure_raises_with_its_errors(monkeypatch, tmp_path, module, translator, method, write):
    fake = MagicMock()
    getattr(fake, method).return_value = False
    fake.errors.return_value = [MagicMock(**{"logMessage.return_value": "bad thing"})]
    monkeypatch.setattr(getattr(openstudio, module), translator, lambda: fake)
    with pytest.raises(RuntimeError, match="could not write .*: bad thing"):
        write(box_scene(), tmp_path / "out.xml")


def test_idf_failure_raises(monkeypatch, tmp_path):
    fake = MagicMock()
    fake.translateModel.return_value.save.return_value = False
    fake.errors.return_value = []
    monkeypatch.setattr(openstudio.energyplus, "ForwardTranslator", lambda: fake)
    with pytest.raises(RuntimeError, match="could not write"):
        mw.scene_to_idf(box_scene(), tmp_path / "out.idf")


def test_weather_copy_failure_is_a_warning(tmp_path):
    report = ob.BuildReport()
    model = MagicMock(**{"getWeatherFile.side_effect": RuntimeError("locked")})
    mw._localize_weather_file(model, tmp_path / "m.osm", report)
    assert report.warnings == ["weather file: could not copy next to the .osm (locked)"]


def test_workflow_drops_a_stale_weather_file(tmp_path):
    osw = tmp_path / "m" / "workflow.osw"
    mw._write_workflow(osw, "m.osm", None)
    assert not osw.exists()  # nothing to say and nothing to update
    mw._write_workflow(osw, "m.osm", "old.epw")
    mw._write_workflow(osw, "m.osm", None)
    data = json.loads(osw.read_text("utf-8"))
    assert "weather_file" not in data and data["seed_file"] == "../m.osm"


def warned(b, *parts):
    return any(all(p in w for p in parts) for w in b.report.warnings)


def test_refused_values_are_reported():
    """OpenStudio answers False instead of raising: each refusal is a warning that names the object."""
    b, refused = builder(), MagicMock()
    refused.nameString.return_value = "W"
    refused.setConstruction.return_value = False
    b.apply_construction(refused, {"constructionName": "C"})
    assert warned(b, "W:", "could not set construction 'C'")

    wall, other = MagicMock(), MagicMock()
    wall.setAdjacentSurface.return_value = False
    b.surfaces.update(W=wall, O=other)
    b.pending_adjacent.append(("surface", "W", "O"))
    b.check_adjacency = lambda: None
    b.resolve_adjacency()
    assert warned(b, "W:", "could not set adjacency to 'O'")


def test_errors_of_kept_and_extra_objects_do_not_stop_the_build():
    b, broken = builder(), MagicMock()
    broken.seed.side_effect = RuntimeError("boom")
    broken.kept.name = "old.osm"
    b.run_extras(broken, "seed")
    assert warned(b, "Extra objects are left out", "boom")
    b.keepers = [broken]
    b.run_kept("seed")
    assert warned(b, "old.osm", "unknown values are left out", "boom")


def test_degenerate_polygons_are_skipped():
    b = builder()
    assert b.geometry.sanitize([(0, 0, 0), (1, 0, 0)], "edge") is None
    assert warned(b, "edge", "fewer than 3 distinct vertices")
    assert b.geometry.sanitize([(0, 0, 0), (1, 0, 0), (1, 0, 0)], "line") is None
    assert warned(b, "line", "no area")


def test_sub_surface_far_from_the_wall_it_names_is_not_moved():
    b = builder()
    wall = [(0, 0, 0), (4, 0, 0), (4, 0, 3), (0, 0, 3)]
    b.geometry.polys["W"] = (wall, (0.0, -1.0, 0.0), None)

    def window(y, tilt=0.0):
        return [(1, y, 1), (2, y, 1), (2, y + tilt, 2), (1, y + tilt, 2)]

    far, tilted = window(1.0), window(0.0, 1.0)
    assert b.geometry.conform_to_parent(far, "W", "far") == far
    assert b.geometry.conform_to_parent(tilted, "W", "tilted") == tilted
    assert not b.report.warnings
    near = b.geometry.conform_to_parent(window(0.04), "W", "near")
    assert all(abs(p[1]) < 1e-9 for p in near) and warned(b, "near", "not in the plane of 'W'")


WALL = [(0.0, 0.0, 0.0), (4.0, 0.0, 0.0), (4.0, 0.0, 3.0), (0.0, 0.0, 3.0)]
LINE = [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (1.0, 0.0, 0.0)]


def rectangle(x0, x1, z0, z1):
    return [(x0, 0.0, z0), (x1, 0.0, z0), (x1, 0.0, z1), (x0, 0.0, z1)]


def wall_builder():
    b = builder()
    b.geometry.polys["W"] = (WALL, (0.0, -1.0, 0.0), "Office")
    return b


def test_kept_model_and_extra_text_that_cannot_be_read(monkeypatch):
    def broken(*_args):
        raise RuntimeError("boom")

    monkeypatch.setattr(ob, "Keeper", broken)
    kept = MagicMock(spec=KeptFile, idf=False)
    kept.name = "old.osm"
    _model, report = build(kept=[kept], extra=[("notes", "No:Such:Object, a;")])
    assert any("old.osm: its unknown values are left out: boom" in w for w in report.warnings)
    assert any("notes: there is no object type No:Such:Object" in w for w in report.warnings)


def test_template_categories_without_getter_are_skipped(monkeypatch, tmp_path):
    template = tmp_path / "t.osm"
    source = openstudio.model.Model()
    openstudio.model.SpaceType(source).setName("Lab")
    assert source.save(openstudio.path(str(template)), True)
    monkeypatch.setitem(ob._CLASS_GETTERS, "SpaceType", ("getNotInThisVersion", "getSpaceTypes"))
    model, _report = build(extra_templates=[(str(template), ["SpaceType"])])
    assert [t.nameString() for t in model.getSpaceTypes()] == ["Lab"]


def test_resources_are_created_by_their_category():
    b = builder()
    assert b.masslessmat("M").to_MasslessOpaqueMaterial().is_initialized()
    assert b.defsubsurf("D").to_DefaultSubSurfaceConstructions().is_initialized()
    b.opts.excluded.add(("schedule", "Gone"))
    b.is_excluded = lambda kind, name: name == "Gone"
    b.apply_store_schedule("Gone", {"scheduleValue": 1.0})
    assert not b.model.getScheduleConstants()
    b.apply_store_schedule("On", {"scheduleValue": 1.0, "dayProfiles": json.dumps({"limits": {"name": "Fraction"}})})
    assert b.model.getScheduleConstants()[0].scheduleTypeLimits().get().nameString() == "Fraction"


@pytest.mark.parametrize("raises", [False, True])
def test_refused_thermostat_and_ideal_loads(raises):
    b, tz = builder(), MagicMock()
    key, (label, owner, setter) = next(iter(S.ZONE_SETPOINTS.items()))
    b.resolve_ref = lambda *_args: object()
    b.osm = MagicMock()
    cls = "ThermostatSetpointDualSetpoint" if owner == "thermostat" else "ZoneControlHumidistat"
    answer = {"side_effect": RuntimeError("boom")} if raises else {"return_value": False}
    getattr(getattr(b.osm, cls).return_value, setter).configure_mock(**answer)
    tz.setUseIdealAirLoads.configure_mock(**answer)
    b.apply_zone_hvac(tz, {key: "Heat", "idealAirLoads": True}, "Zone")
    assert warned(b, f"Zone: {label}", "boom" if raises else "'Heat' was rejected")
    assert warned(b, "Zone: ", "ideal air loads: boom" if raises else "could not enable ideal air loads")


def test_refused_layers_and_missing_simulation_objects():
    b, construction = builder(), MagicMock(spec=["nameString", "setLayers"])
    construction.setLayers.return_value = False
    b.apply_layers(construction, {"layer1": b.opaquemat("Brick").nameString()}, "C")
    assert warned(b, "C: could not set the layers")

    b.model = MagicMock()
    b.model.getSite.side_effect = RuntimeError("boom")
    b.ensure_simulation_objects()
    assert warned(b, "getSite: boom")
    b.model.getTimestep.assert_called_once()  # the others are still made


def test_refused_weather_data(monkeypatch, tmp_path):
    b = builder()
    b.os, b.osm = MagicMock(), MagicMock()
    b.osm.WeatherFile.setWeatherFile.return_value.is_initialized.return_value = False
    monkeypatch.setattr(ob.ddy, "read", lambda _path: [])
    monkeypatch.setattr(ob.ddy, "chosen", lambda _days, _all: ["day"])
    monkeypatch.setattr(ob.ddy, "add_to_model", lambda *_args: ["Wind Speed = fast"])
    b.apply_weather_file({"epwPath": "x.epw", "ddyPath": "x.ddy"}, "Weather")
    assert warned(b, "Weather: could not use 'x.epw'")
    assert warned(b, "Weather: design day value not accepted: Wind Speed = fast")

    b.model, weather = MagicMock(), MagicMock()
    b.model.getSite.return_value.setLatitude.return_value = False
    b.model.getSite.return_value.setElevation.side_effect = RuntimeError("boom")
    b.sync_site(weather, "Weather")
    assert warned(b, "could not set the Site latitude") and warned(b, "Weather: Site: boom")


def daylight_scene(store, *items):
    scene = box_scene(store)
    eye = [[float(i == j) for j in range(4)] for i in range(4)]
    scene.scene_extras["daylighting"] = [{"space": "Office", "matrix": eye, **item} for item in items]
    return scene


def test_daylighting_problems_are_reported():
    store = [
        {"type": "ThermalZone", "name": "Other", "values": {"primaryDaylightingControl": "Sensor"}},
        {
            "type": "ThermalZone",
            "name": "Z",
            "values": {"primaryDaylightingControl": "Sensor", "primaryDaylightingFraction": 7.0},
        },
        {"type": "Space", "name": "Office", "values": {"thermalZone": "Z"}},
    ]
    control = {"type": "DaylightingControl"}
    scene = daylight_scene(
        store,
        {**control, "name": "Sensor"},
        {**control, "name": "Flat", "matrix": [1.0]},
        {"type": "Lamp", "name": "L"},
    )
    model, report = ob.build_model(scene, ob.BuildOptions(y_up=False))
    text = "\n".join(report.warnings)
    assert "Flat: " in text and "Lamp" not in text
    assert "ThermalZone 'Other': DaylightingControl 'Sensor' is in a space of another zone" in text
    assert "ThermalZone 'Z': DaylightingControl 'Sensor' is already in use" in text
    assert "could not set the daylighting fraction 7.0" in text
    assert any(c.nameString() == "Sensor" for c in model.getDaylightingControls())


def test_excluded_zone_gets_no_daylighting():
    b = builder()
    b.store = [{"type": "ThermalZone", "name": "Z", "fields": {"primaryDaylightingFraction": 0.5}}]
    b.zone = lambda _name: None
    b.apply_zone_daylighting({})
    assert not b.report.warnings and not b.model.getThermalZones()


def test_faces_of_one_mesh_are_classified_by_their_tilt():
    scene = box_scene()
    for face in scene.faces:
        face.extras["surfaceType"], face.node_face_count = "Wall", 6
    model, _report = ob.build_model(scene, ob.BuildOptions(y_up=False))
    assert sorted(s.surfaceType() for s in model.getSurfaces()) == ["Floor", "RoofCeiling"] + ["Wall"] * 4


def test_names_that_cannot_be_written_as_text_are_not_bulk_loaded():
    for name in ("S wall", "a;b"):
        scene = box_scene()
        scene.faces[0].name = scene.faces[1].name = name
        b = ob._Builder(scene, ob.BuildOptions(y_up=False, bulk_surfaces=0))
        base = [(f, "Wall") for f in scene.faces]
        b.geometry.prepare(base, [])
        b.load_surfaces(base, [])
        assert not b.bulk


def test_bulk_loaded_space_gets_its_metadata():
    b = builder()
    b.bulk_spaces["Office"] = space = b.osm.Space(b.model)
    b.metadata["space", "Office"] = {"name": "Office"}
    b.apply_metadata = MagicMock()
    assert b.space("Office", {}) is space
    b.apply_metadata.assert_called_once_with("space", space, {"name": "Office"})


def test_polygons_openstudio_refuses_are_skipped():
    """The window of a refused wall is left out with it; a refused window leaves its wall alone."""
    b, wall, window = builder(), Face("Wall", WALL), Face("Window", rectangle(1, 2, 1, 2), {"surfaceName": "Wall"})
    b.geometry.prepare([(wall, "Wall")], [window])
    b.osm, b.space = MagicMock(), MagicMock()
    b.osm.Surface.side_effect = b.osm.SubSurface.side_effect = RuntimeError("boom")
    b.add_surface(wall, "Wall")
    assert warned(b, "Wall: too thin for OpenStudio, skipped") and not b.surfaces
    b.add_sub_surface(window, "FixedWindow")
    assert warned(b, "'Window': its base surface 'Wall' was skipped")

    b.surfaces["Wall"] = MagicMock()
    b.add_sub_surface(window, "FixedWindow")
    assert warned(b, "'Window': OpenStudio rejected its vertices (boom)") and not b.sub_surfaces


def test_bulk_load_that_fails_does_not_repeat_the_checks(monkeypatch):
    """Both ways to make the objects use the same checked polygons, so no warning comes twice."""
    scene = box_scene()
    scene.faces[0].polygon.reverse()
    monkeypatch.setattr(ob.bulk_load, "load", lambda *_args: None)
    model, report = ob.build_model(scene, ob.BuildOptions(y_up=False, bulk_surfaces=0))
    assert sum("upside-down" in w for w in report.warnings) == 1 and len(model.getSurfaces()) == 6


def test_bulk_load_fails_when_the_model_lacks_objects_or_cannot_be_saved(monkeypatch):
    wall = ("W", "Wall", "Office", WALL)
    assert ob.bulk_load.load(openstudio, MagicMock(**{"save.return_value": False}), [wall], []) is None
    empty = MagicMock()
    empty.loadModel.return_value.get.return_value = openstudio.model.Model()
    monkeypatch.setattr(openstudio.osversion, "VersionTranslator", lambda: empty)
    assert ob.bulk_load.load(openstudio, openstudio.model.Model(), [wall], []) is None


def test_sub_surface_that_cannot_be_attached_is_reported():
    b, window = wall_builder(), Face("Window", rectangle(1, 2, 1, 2), {"surfaceName": "W"})
    b.surfaces["W"], b.osm = MagicMock(), MagicMock()
    b.osm.SubSurface.return_value.setSurface.return_value = False
    b.osm.SubSurface.return_value.nameString.return_value = "Window"
    b.geometry.prepare_sub_surfaces([window])
    b.add_sub_surface(window, "FixedWindow")
    assert warned(b, "'Window': could not attach to 'W'")


def test_sub_surfaces_without_base_or_area_are_skipped(monkeypatch):
    b = builder()
    assert b.geometry.prepare_sub_surface(Face("Alone", rectangle(1, 2, 1, 2))) is None
    assert warned(b, "'Alone': no parent surface found")

    b = wall_builder()
    b.geometry.conform_to_parent = lambda *_args: LINE
    assert b.geometry.prepare_sub_surface(Face("Flat", rectangle(1, 2, 1, 2), {"surfaceName": "W"})) is None
    assert warned(b, "Flat", "no area")


def test_windows_as_large_as_their_wall():
    b = wall_builder()
    full, small = (Face(n, p, {"surfaceName": "W"}) for n, p in (("Full", WALL), ("Small", rectangle(1, 2, 1, 2))))
    b.geometry.prepare_sub_surfaces([full, small])  # the full one covers the other: smaller edges do not help
    assert warned(b, "'Full': same size as its base surface 'W', skipped")
    assert b.geometry.subs[id(full)] is None and b.geometry.subs[id(small)] is not None


def test_full_window_that_cannot_be_made_smaller_is_skipped(monkeypatch):
    b, full = wall_builder(), Face("Full", WALL, {"surfaceName": "W"})
    monkeypatch.setattr(sg, "inset", lambda _poly, _margin: rectangle(1, 2, 1, 2))  # far too small
    b.geometry.prepare_sub_surfaces([full])
    assert b.geometry.subs[id(full)] is None and warned(b, "'Full': same size as its base surface 'W', skipped")


def test_shading_control_problems():
    b, window = builder(), MagicMock()
    b.scene.scene_extras["shadingControls"] = {"Blinds": {"constructionName": "Shaded Window"}}
    window.nameString.return_value = "Window"
    for setter in ("setShadingControl", "addShadingControl"):
        getattr(window, setter).return_value = False
    b.pending_shading.append((window, "Blinds"))
    b.apply_shading_controls()
    assert b.model.getConstructionByName("Shaded Window").is_initialized()
    assert warned(b, "Window: could not set shading control 'Blinds'")


def test_notch_that_cannot_be_restored_is_reported(monkeypatch):
    b = wall_builder()
    b.surfaces["W"] = MagicMock(**{"setVertices.return_value": False})
    b.sub_polys["W"] = [rectangle(1, 2, 0, 2)]
    monkeypatch.setattr(ob, "fill_notches", lambda poly, _polys: poly[:3])
    b.fill_parent_notches()
    assert warned(b, "W: could not restore notch") and b.geometry.polys["W"][0] == WALL


def test_degenerate_shading_and_partitions_are_skipped():
    b = builder()
    b.add_shading(Face("Fin", LINE), next(iter(ob.schema.SHADING_TYPES)))
    b.add_partition(Face("Desk", LINE))
    assert warned(b, "Fin", "no area") and warned(b, "Desk", "no area")
    assert not b.report.shading_surfaces and not b.report.partitions


def test_refused_transmittance_schedule_is_reported():
    b = builder()
    b.osm, b.resolve_ref = MagicMock(), lambda *_args: object()
    b.osm.ShadingSurface.return_value.nameString.return_value = "Fin"
    b.osm.ShadingSurface.return_value.setTransmittanceSchedule.return_value = False
    b.apply_construction = MagicMock()
    b.add_shading(Face("Fin", WALL, {"transmittanceScheduleName": "T"}), next(iter(ob.schema.SHADING_TYPES)))
    assert warned(b, "Fin: could not set transmittance schedule 'T'")


def test_adjacent_surface_with_another_boundary_is_fixed():
    b, wall = builder(), MagicMock()
    other = wall.adjacentSurface.return_value.get.return_value
    other.adjacentSurface.return_value.get.return_value.handle.return_value = wall.handle.return_value
    wall.outsideBoundaryCondition.return_value = "Outdoors"
    b.surfaces["W"], b.equal_corners = wall, MagicMock()
    b.check_adjacency()
    assert warned(b, "W: has an adjacent surface but boundary 'Outdoors', fixed")
    wall.setOutsideBoundaryCondition.assert_called_once_with("Surface")


def test_weather_file_name_that_is_refused_is_a_warning(tmp_path):
    source, model, report = tmp_path / "w" / "a.epw", MagicMock(), ob.BuildReport()
    source.parent.mkdir()
    source.write_text("epw", "utf-8")
    weather = model.getWeatherFile.return_value
    weather.url.return_value.get.return_value = str(source)
    weather.iddObject.return_value.numFields.return_value = 1
    weather.iddObject.return_value.getField.return_value.get.return_value.name.return_value = "Url"
    weather.setString.return_value = False
    mw._localize_weather_file(model, tmp_path / "m.osm", report)
    assert report.warnings == ["weather file: could not copy next to the .osm (could not set the Url field)"]
    assert (tmp_path / "files" / "a.epw").is_file()


@pytest.mark.parametrize("write", [mw.scene_to_gbxml, mw.scene_to_idf_untranslated])
def test_formats_without_measures_say_so(write, tmp_path):
    measures = MagicMock()
    measures.change_model.side_effect = lambda model, _warn: model
    measures.tell_left_out.side_effect = lambda kinds, warn: warn(f"left out {kinds}")
    path = tmp_path / "out.xml"
    report = write(box_scene(), path, ob.BuildOptions(y_up=False, measures=measures))
    assert f"left out {(mw.ENERGYPLUS, mw.REPORTING)}" in report.warnings and path.is_file()


def test_untranslated_idf_that_cannot_be_written_raises(monkeypatch, tmp_path):
    model = MagicMock()
    model.toIdfFile.return_value.save.return_value = False
    monkeypatch.setattr(mw, "_final_model", lambda _scene, _opts: (model, ob.BuildReport()))
    with pytest.raises(RuntimeError, match="could not write"):
        mw.scene_to_idf_untranslated(box_scene(), tmp_path / "out.idf")
