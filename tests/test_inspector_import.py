"""Inspector fields of existing (template) constructions, materials and schedules must be readable and round-trip."""

from pathlib import Path

import pytest

pytest.importorskip("openstudio")
import openstudio

from zonal.core.inspector import inspector_import as II
from zonal.core.inspector import inspector_schema as S

TEMPLATE = Path(__file__).resolve().parent.parent / "src" / "zonal" / "templates" / "MinimalTemplate.osm"


@pytest.fixture(scope="module")
def models():
    ms = II.load_models([str(TEMPLATE), "", str(TEMPLATE.with_name("missing.osm"))])
    assert len(ms) == 1  # empty / missing paths are skipped
    return ms


def _model():
    return openstudio.model.Model()


def test_construction_layers_and_material_values():
    m = _model()
    mat = openstudio.model.StandardOpaqueMaterial(m)
    mat.setName("Brick")
    mat.setThickness(0.2)
    mat.setConductivity(0.8)
    mat.setRoughness("Rough")
    gyp = openstudio.model.MasslessOpaqueMaterial(m)
    gyp.setName("Gyp")
    gyp.setThermalResistance(0.3)
    c = openstudio.model.Construction(m)
    c.setName("Wall")
    assert c.setLayers(openstudio.model.MaterialVector([mat, gyp]))

    assert II.read_fields(m, "Construction", "Wall") == {"layer1": "Brick", "layer2": "Gyp"}
    brick = II.read_fields(m, "StandardOpaqueMaterial", "Brick")
    assert brick["thickness"] == pytest.approx(0.2) and brick["conductivity"] == pytest.approx(0.8)
    assert brick["roughness"] == "Rough" and brick["solarAbsorptance"] == pytest.approx(0.7)
    assert II.read_fields(m, "MasslessOpaqueMaterial", "Gyp")["thermalResistance"] == pytest.approx(0.3)


def test_schedule_constant_and_kind():
    m = _model()
    s = openstudio.model.ScheduleConstant(m)
    s.setName("Always 0.4")
    s.setValue(0.4)
    assert II.read_fields(m, "ScheduleConstant", "Always 0.4") == {"scheduleValue": pytest.approx(0.4)}
    assert II.schedule_kind(m, "Always 0.4") == "ScheduleConstant"
    assert II.schedule_kind(m, "nope") == ""


def test_missing_and_invalid_inputs():
    m = _model()
    assert II.read_fields(m, "Construction", "nope") is None
    assert II.read_fields(m, "Surface", "x") is None  # object backed
    assert II.read_fields(m, "Bogus", "x") is None
    assert II.read_fields(m, "Construction", "") is None


def test_sets_read_references_by_name():
    m = _model()
    ss = openstudio.model.DefaultScheduleSet(m)
    ss.setName("SS")
    sch = openstudio.model.ScheduleConstant(m)
    sch.setName("Lights")
    assert ss.setLightingSchedule(sch)
    cs = openstudio.model.DefaultConstructionSet(m)
    cs.setName("CS")
    assert II.read_fields(m, "DefaultScheduleSet", "SS") == {"lighting": "Lights"}
    assert II.read_fields(m, "DefaultConstructionSet", "CS") == {}


def test_template_objects_are_all_readable(models):
    """Every construction / material / schedule-set of the bundled template yields values, and they re-apply cleanly."""
    m = models[0]
    for c in m.getConstructions():
        v = II.read_fields(m, "Construction", c.nameString())
        assert v and v["layer1"] == c.layers()[0].nameString()
    for tname, getter in (
        ("StandardOpaqueMaterial", m.getStandardOpaqueMaterials),
        ("MasslessOpaqueMaterial", m.getMasslessOpaqueMaterials),
        ("SimpleGlazing", m.getSimpleGlazings),
        ("DefaultScheduleSet", m.getDefaultScheduleSets),
        ("DefaultConstructionSet", m.getDefaultConstructionSets),
    ):
        for o in getter():
            v = II.read_fields(m, tname, o.nameString())
            assert v is not None
            for fd in S.TYPES[tname].fields:
                if fd.setter and fd.kind == S.FLOAT:
                    assert fd.key in v, f"{tname}.{fd.key} not read for {o.nameString()}"


def test_read_from_models_first_wins(models):
    name = models[0].getConstructions()[0].nameString()
    assert II.read_from_models(models, "Construction", name)["layer1"]
    assert II.read_from_models(models, "Construction", "nope") is None
    assert II.read_from_models([], "Construction", name) is None


def test_describe_template_schedules(models):
    from zonal.core.tools_core import scan_osm_names

    names = scan_osm_names(TEMPLATE.read_text(encoding="utf-8"))["schedule"]
    assert names and all(II.describe_from_models(models, n)["sections"] for n in names)
    info = II.describe_from_models(models, "Office Bldg Light")
    assert info["kind"] == "ScheduleRuleset" and info["limits"] == "Fraction"
    default = next(s for s in info["sections"] if s["title"] == "Default Day")
    assert default["values"][0] == ("05:00", pytest.approx(0.05)) and default["values"][-1][0] == "24:00"
    assert info["sections"][0]["when"].startswith("Sun")
    assert II.describe_from_models(models, "nope") is None


def test_template_schedules_on_export():
    from zonal.core.osm.gltf_reader import GltfScene
    from zonal.core.osm.osm_builder import BuildOptions, _Builder

    m = _model()
    constant = openstudio.model.ScheduleConstant(m)
    constant.setName("Const")
    ruleset = openstudio.model.ScheduleRuleset(m)
    ruleset.setName("Rules")
    b = _Builder(GltfScene([], {}, ""), BuildOptions())
    b.model, b.opts.template_osm = m, "template.osm"
    b.apply_store_schedule("Const", {"scheduleValue": 0.7})
    assert constant.value() == pytest.approx(0.7) and not b.report.warnings
    b.cache.clear()
    b.apply_store_schedule("Rules", {})
    assert not b.report.warnings
    b.apply_store_schedule("Rules", {"scheduleValue": 2.0})
    assert len(b.report.warnings) == 1 and len(m.getScheduleRulesets()) == 1
    b.store = [{"type": "ScheduleConstant", "name": "New", "fields": {}}]
    b.apply_store_schedule("New", {})
    b.prune_schedules()
    assert m.getScheduleByName("New").is_initialized() and not m.getScheduleByName("Rules").is_initialized()


def _day_values(rs, month, day):
    """Hourly values of the ruleset on that date."""
    date = rs.model().getYearDescription().makeDate(month, day)
    d = rs.getDaySchedules(date, date)[0]
    return [round(d.getValue(openstudio.Time(0, h, 30)), 4) for h in range(24)]


@pytest.mark.slow
def test_schedule_copy_matches_the_original(models):
    """Reading a ruleset and building it again gives the same values on every day of the year."""
    import calendar

    from zonal.core.inspector import schedule_rules as R
    from zonal.core.osm.gltf_reader import GltfScene
    from zonal.core.osm.osm_builder import BuildOptions, _Builder
    from zonal.core.tools_core import scan_osm_names

    source = models[0]
    extra = openstudio.model.Model()  # must outlive its schedule
    partial = openstudio.model.ScheduleRuleset(extra)
    partial.setName("Partial")
    partial.defaultDaySchedule().addValue(openstudio.Time(0, 24, 0), 0.0)
    for name, first, last in (("mid", (6, 15), (9, 10)), ("wrap", (11, 20), (2, 5))):
        rule = openstudio.model.ScheduleRule(partial)
        rule.setName(name)
        rule.daySchedule().addValue(openstudio.Time(0, 12, 30), len(name))
        rule.daySchedule().addValue(openstudio.Time(0, 24, 0), 0.5)
        rule.setApplyMonday(True)
        rule.setStartDate(openstudio.Date(openstudio.MonthOfYear(first[0]), first[1]))
        rule.setEndDate(openstudio.Date(openstudio.MonthOfYear(last[0]), last[1]))
    names = scan_osm_names(TEMPLATE.read_text(encoding="utf-8"))["schedule"]
    cases = [(source, n) for n in names] + [(extra, "Partial")]
    for model, name in cases:
        data = II.read_schedule(model, name)
        b = _Builder(GltfScene([], {}, ""), BuildOptions())
        b.store = []
        fields = {
            "scheduleValue": data["value"],
            "rules": R.dumps(data["rules"]) if data["rules"] else "",
            "dayProfiles": R.dumps_days(data["days"]),
        }
        b.apply_store_schedule(name, fields)
        assert not b.report.warnings
        original = model.getScheduleRulesetByName(name).get()
        copy = b.model.getScheduleRulesetByName(name).get()
        for m in range(1, 13):
            for d in range(1, calendar.monthrange(2009, m)[1] + 1):
                assert _day_values(copy, m, d) == _day_values(original, m, d), (name, m, d)
        assert II.read_schedule(b.model, name)["days"] == data["days"]
