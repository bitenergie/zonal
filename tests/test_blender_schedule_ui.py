"""In-process tests of blender/panels/schedule_ui (rule list operators, calendar <-> pattern sync, export, drawing)."""

import datetime
import json
from unittest.mock import MagicMock

from conftest import requires_bpy

pytestmark = requires_bpy


def _schedule(bpy):
    from zonal.blender.panels import inspector as bi

    scene = bpy.context.scene
    item = bi.ensure_item(scene, "ScheduleConstant", "Occ")
    scene.zonal_inspector.type, scene.zonal_inspector.object = "ScheduleConstant", "Occ"
    bpy.ops.scene.zonal_rule_add()
    return scene, item, item.rules[0]


def _cal(rule, month):
    """What the calendar shows for a month: the effective flags of the month's days."""
    return list(getattr(rule, f"dates_{month:02d}"))


def test_calendar_follows_the_pattern(clean_scene):
    from zonal.blender.panels import schedule_ui as su

    bpy = clean_scene
    _scene, item, rule = _schedule(bpy)
    assert all(_cal(rule, 6)[:30])  # a new rule applies all year
    rule.months[5] = False  # untick June in the pattern -> the calendar changes at once
    assert not any(_cal(rule, 6))
    assert all(_cal(rule, 7)[:31])
    bpy.ops.scene.zonal_rule_select(what="WEEKDAYS", mode="WEEKEND")  # only Sat / Sun
    jan = _cal(rule, 1)
    assert [d + 1 for d, on in enumerate(jan) if on] == [3, 4, 10, 11, 17, 18, 24, 25, 31]  # January 2009
    rule.days[2] = False  # day 3 off in the pattern
    assert not _cal(rule, 1)[2] and _cal(rule, 1)[3]
    assert su.effective_count(rule) == sum(
        1
        for m in range(1, 13)
        for d in range(1, 29 if m == 2 else 31 if m in (4, 6, 9, 11) else 32)
        if rule.months[m - 1] and rule.days[d - 1] and datetime.date(2009, m, d).weekday() >= 5
    )


def test_calendar_edits_become_overrides(clean_scene):
    from zonal.blender.panels import schedule_ui as su

    bpy = clean_scene
    _scene, item, rule = _schedule(bpy)
    arr = rule.dates_12
    arr[24] = False  # Dec 25 off although the pattern has it -> exclusion
    assert su.excluded_dates(rule) == ((12, 25),) and not su.included_dates(rule)
    assert not _cal(rule, 12)[24]
    rule.months[11] = False  # December off in the pattern: the exclusion changes nothing visible
    assert not any(_cal(rule, 12))
    rule.dates_12[0] = True  # Dec 1 on although the pattern is off -> inclusion
    assert su.included_dates(rule) == ((12, 1),) and _cal(rule, 12)[0]
    rule.months[11] = True  # pattern back on: Dec 25 is still excluded, Dec 1 is on in both ways
    assert not _cal(rule, 12)[24] and _cal(rule, 12)[0]
    bpy.ops.scene.zonal_rule_dates(mode="RESET")
    assert all(_cal(rule, 12)[:31]) and not su.included_dates(rule) and not su.excluded_dates(rule)


def test_navigation_and_bulk_operators(clean_scene):
    from zonal.blender.panels import schedule_ui as su

    bpy = clean_scene
    _scene, item, rule = _schedule(bpy)
    bpy.ops.scene.zonal_rule_dates(mode="PREV")
    assert rule.view_month == 12
    bpy.ops.scene.zonal_rule_dates(mode="NEXT")
    bpy.ops.scene.zonal_rule_dates(mode="NEXT")
    assert rule.view_month == 2
    bpy.ops.scene.zonal_rule_dates(mode="MONTH_OFF")
    assert not any(_cal(rule, 2)) and len(su.excluded_dates(rule)) == 28
    bpy.ops.scene.zonal_rule_dates(mode="MONTH_ON")
    assert all(_cal(rule, 2)[:28]) and not su.excluded_dates(rule)

    monday = datetime.date(2009, 2, 2).toordinal()
    bpy.ops.scene.zonal_rule_dates(mode="WEEK", ordinal=monday)  # all on -> toggles the week off
    assert [d + 1 for d, on in enumerate(_cal(rule, 2)) if on and d < 28] == [1] + list(range(9, 29))
    bpy.ops.scene.zonal_rule_dates(mode="WEEK", ordinal=monday)
    assert all(_cal(rule, 2)[:28])

    su.set_date(rule, 12, 25, False)
    rule.view_month = 5
    bpy.ops.scene.zonal_rule_dates(mode="GOTO")
    assert rule.view_month == 12
    bpy.ops.scene.zonal_rule_dates(mode="CLEAR")
    assert not any(rule.months) and su.effective_count(rule) == 0


def test_overrides_are_exported_and_summarised(clean_scene):
    from zonal.blender.panels import inspector as bi
    from zonal.blender.panels import schedule_ui as su

    bpy = clean_scene
    scene, item, rule = _schedule(bpy)
    for i in range(12):
        rule.months[i] = i == 5  # June only
    su.set_date(rule, 12, 25, True)  # outside the pattern -> included
    su.set_date(rule, 6, 10, False)  # inside the pattern -> excluded
    data = json.loads(json.loads(bi.export_json(scene))["objects"][0]["fields"]["rules"])[0]
    assert data["dates"] == [[12, 25]] and data["exclude"] == [[6, 10]]
    assert "+1 -1 dates" in su.summary(rule)


def test_draw_rules_with_calendar(clean_scene):
    from zonal.blender.panels import schedule_ui as su

    bpy = clean_scene
    _scene, item, rule = _schedule(bpy)
    lay = MagicMock()
    lay.panel.return_value = (MagicMock(), MagicMock())
    su.draw_rules(lay, item)
    for month in (1, 2, 12):
        rule.view_month = month
        su.draw_rules(lay, item)
    item.rules.clear()
    su.draw_rules(lay, item)  # no rules: hint only


def test_template_schedules_in_library_and_inspector(clean_scene):
    from zonal.blender.panels import inspector as bi

    bpy = clean_scene
    scene = bpy.context.scene
    stale = scene.zonal_library.add()
    stale.name, stale.category = "Office Bldg Light,   ! Name", "schedule"
    bpy.ops.scene.zonal_load_template(use_default=True)
    names = [i.name for i in scene.zonal_library if i.category == "schedule"]
    assert "Office Bldg Light" in names and not any("!" in n for n in names)

    scene.zonal_library_category = "schedule"
    bpy.ops.scene.zonal_lib_inspect(category="schedule", name="Office Bldg Light")
    insp = scene.zonal_inspector
    assert (insp.type, insp.object) == ("ScheduleConstant", "Office Bldg Light")
    insp.name = "Renamed"  # template schedules keep their name
    assert insp.object == "Office Bldg Light"
    info = bi.template_schedule(scene, insp.object)
    assert info["kind"] == "ScheduleRuleset"
    layout = MagicMock()
    layout.panel.return_value = (MagicMock(), MagicMock())
    bi._draw_store_fields(layout, scene, bi.S.TYPES[insp.type], bi.get_item(scene, insp.type, insp.object))
    assert layout.panel.call_count == len(info["sections"])


def test_rename_schedule_updates_references(clean_scene):
    from zonal.blender.panels import inspector as bi

    scene = clean_scene.context.scene
    bi.ensure_item(scene, "ScheduleConstant", "Heat")
    zone = bi.ensure_item(scene, "ThermalZone", "Z")
    zone.heatingSetpoint = "Heat"
    scene.zonal_inspector.type, scene.zonal_inspector.object = "ScheduleConstant", "Heat"
    scene.zonal_inspector.name = "Heat 21"
    assert bi.get_item(scene, "ThermalZone", "Z").heatingSetpoint == "Heat 21"


def test_duplicate_and_edit_template_schedule(clean_scene):
    from zonal.blender.panels import inspector as bi

    bpy = clean_scene
    scene = bpy.context.scene
    bpy.ops.scene.zonal_load_template(use_default=True)
    insp = scene.zonal_inspector
    insp.picker, insp.type = "TYPE", "ScheduleConstant"
    insp.object = "Office Bldg Light"
    assert bpy.ops.scene.zonal_schedule_duplicate(name="My Light") == {"FINISHED"}
    assert insp.object == "My Light" and bi.template_schedule(scene, "My Light") is None
    item = bi.get_item(scene, "ScheduleConstant", "My Light")
    assert len(item.profile) > 1 and len(item.rules) and len(item.rules[0].profile)
    assert item.rules[0].name.startswith("My Light")

    n = len(item.profile)
    bpy.ops.scene.zonal_profile_edit(target="default", mode="ADD", index=0)
    assert len(item.profile) == n + 1 and item.profile[0].until < item.profile[1].until
    item.profile[0].value = 0.9
    bpy.ops.scene.zonal_profile_edit(target="default", mode="REMOVE", index=n)
    assert len(item.profile) == n and item.profile[n - 1].until == 24.0

    layout = MagicMock()
    layout.panel.return_value = (MagicMock(), MagicMock())
    bi._draw_store_fields(layout, scene, bi.S.TYPES[insp.type], item)

    exported = json.loads(bi.export_json(scene))["objects"]
    fields = next(o for o in exported if o["name"] == "My Light")["fields"]
    assert json.loads(fields["dayProfiles"])["default"][0][1] == 0.9
    assert json.loads(fields["rules"])[0]["profile"]

    assert bpy.ops.scene.zonal_schedule_duplicate(name="My Light") == {"FINISHED"}  # a copy of the copy
    other = bi.get_item(scene, "ScheduleConstant", insp.object)
    assert insp.object != "My Light" and len(other.profile) == n

    bpy.ops.scene.zonal_profile_edit(target="rule", mode="CLEAR")
    assert not len(other.rules[0].profile)
    bpy.ops.scene.zonal_profile_edit(target="rule", mode="NEW")
    assert len(other.rules[0].profile)
    bpy.ops.scene.zonal_profile_edit(target="default", mode="CLEAR")
    assert not len(other.profile)
    bpy.ops.scene.zonal_profile_edit(target="winter", mode="NEW")
    assert any(d.key == "winter" for d in other.extra_days)
    bpy.ops.scene.zonal_profile_edit(target="winter", mode="CLEAR")
    assert not any(d.key == "winter" for d in other.extra_days)


def test_rules_are_moved_and_removed(clean_scene):
    bpy = clean_scene
    _scene, item, _rule = _schedule(bpy)
    for _ in range(2):
        bpy.ops.scene.zonal_rule_add()
    ops = bpy.ops.scene

    def names():
        return [r.name for r in item.rules]

    assert names() == ["Rule 1", "Rule 2", "Rule 3"] and item.rule_index == 2
    ops.zonal_rule_move(direction="DOWN")  # the last one stays
    assert names() == ["Rule 1", "Rule 2", "Rule 3"]
    ops.zonal_rule_move(direction="UP")
    assert names() == ["Rule 1", "Rule 3", "Rule 2"] and item.rule_index == 1
    ops.zonal_rule_move(direction="DOWN")
    assert names() == ["Rule 1", "Rule 2", "Rule 3"] and item.rule_index == 2
    ops.zonal_rule_remove()
    assert names() == ["Rule 1", "Rule 2"] and item.rule_index == 1  # still a valid one
    ops.zonal_rule_remove()
    ops.zonal_rule_remove()
    assert not names() and item.rule_index == 0
    assert not ops.zonal_rule_remove.poll()


def test_rule_row_and_summary(clean_scene):
    from zonal.blender.panels import schedule_ui as su

    bpy = clean_scene
    _scene, _item, rule = _schedule(bpy)
    for i in range(7):
        rule.weekdays[i] = i < 5
    rule.days[30] = False
    text = su.summary(rule)
    assert "5 wd" in text and "30 d" in text
    su.set_date(rule, 2, 31, True)  # no such day
    assert not su.included_dates(rule)
    layout = MagicMock()
    su.ZONAL_UL_schedule_rules.draw_item(None, None, layout, None, rule, None, None, "", 0)
    assert [c.kwargs["text"] for c in layout.row.return_value.label.call_args_list] == ["1", su.summary(rule)]
