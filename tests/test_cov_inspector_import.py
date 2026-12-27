"""Reading template objects and schedules: colours, specific dates, unreadable files."""

import pytest

from zonal.core.inspector import inspector_import as ii
from zonal.core.inspector import inspector_schema as S

openstudio = pytest.importorskip("openstudio")


def test_colour_of_a_store_object():
    tname, key = next(
        (t.name, f.key) for t in S.TYPES.values() if t.backing == "store" for f in t.fields if f.kind == S.COLOR
    )
    model = openstudio.model.Model()
    obj = getattr(openstudio.model, tname)(model)
    obj.setName("Painted")
    assert key not in (ii.read_fields(model, tname, "Painted") or {})
    colour = openstudio.model.RenderingColor(model)
    colour.setRenderingRedValue(255)
    colour.setRenderingGreenValue(0)
    colour.setRenderingBlueValue(0)
    obj.setRenderingColor(colour)
    assert ii.read_fields(model, tname, "Painted")[key] == S.rgb_to_hex((1.0, 0.0, 0.0))


def test_read_schedule_variants():
    model = openstudio.model.Model()
    constant = openstudio.model.ScheduleConstant(model)
    constant.setName("Always")
    constant.setValue(0.5)
    assert ii.read_schedule(model, "Always") == {"value": 0.5, "rules": [], "days": {}}
    assert ii.read_schedule(model, "nope") is None
    assert ii.read_schedule_from_models([model], "nope") is None
    assert ii.read_schedule_from_models([openstudio.model.Model(), model], "Always")["value"] == 0.5


def test_specific_dates_are_listed_and_cut_after_six():
    model = openstudio.model.Model()
    ruleset = openstudio.model.ScheduleRuleset(model)
    ruleset.setName("Holidays")
    rule = openstudio.model.ScheduleRule(ruleset)
    for day in range(1, 9):
        rule.addSpecificDate(openstudio.Date(openstudio.MonthOfYear(1), day))
    text = ii.describe_from_models([model], "Holidays")
    assert "No weekday" in str(text) and "(+2 more)" in str(text)


def test_load_models_skips_what_it_cannot_read(tmp_path):
    broken = tmp_path / "broken.osm"
    broken.write_text("not a model", "utf-8")
    good = tmp_path / "good.osm"
    openstudio.model.Model().save(openstudio.path(str(good)), True)
    assert len(ii.load_models(["", str(tmp_path / "gone.osm"), str(broken), str(good)])) == 1
