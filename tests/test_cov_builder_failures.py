"""Failure and repair paths of core/osm/osm_builder.py: each must warn, raise or fall back, never pass silently."""

import json
from unittest.mock import MagicMock

import pytest

pytest.importorskip("openstudio")
import openstudio

from gltf_factory import box_quads
from zonal.core.inspector import inspector_schema as S
from zonal.core.osm import osm_builder as ob
from zonal.core.osm.gltf_reader import Face, GltfScene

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
        ("gbxml", "GbXMLForwardTranslator", "modelToGbXML", ob.scene_to_gbxml),
        ("sdd", "SddForwardTranslator", "modelToSDD", ob.scene_to_sdd),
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
        ob.scene_to_idf(box_scene(), tmp_path / "out.idf")


def test_weather_copy_failure_is_a_warning(tmp_path):
    report = ob.BuildReport()
    model = MagicMock(**{"getWeatherFile.side_effect": RuntimeError("locked")})
    ob._localize_weather_file(model, tmp_path / "m.osm", report)
    assert report.warnings == ["weather file: could not copy next to the .osm (locked)"]


def test_workflow_drops_a_stale_weather_file(tmp_path):
    osw = tmp_path / "m" / "workflow.osw"
    ob._write_workflow(osw, "m.osm", None)
    assert not osw.exists()  # nothing to say and nothing to update
    ob._write_workflow(osw, "m.osm", "old.epw")
    ob._write_workflow(osw, "m.osm", None)
    data = json.loads(osw.read_text("utf-8"))
    assert "weather_file" not in data and data["seed_file"] == "../m.osm"
