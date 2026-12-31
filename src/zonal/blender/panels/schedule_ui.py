"""Inspector UI of a ScheduleConstant turned into a ScheduleRuleset: a prioritised rule list plus a calendar.

Each rule = hour range + value, weekday toggles, month checkboxes and a day-of-month grid (all multi-select: click,
or drag across the toggles). List order = priority (top wins). Pure logic: `core/inspector/schedule_rules.py`.
"""

from __future__ import annotations

import calendar
import datetime

import bpy
from bpy.props import (
    BoolProperty,
    BoolVectorProperty,
    CollectionProperty,
    EnumProperty,
    FloatProperty,
    IntProperty,
    StringProperty,
)

from ...core.inspector import schedule_rules as R
from ..icons import ik
from ..widgets import draw_range


class ZonalTypeLimits(bpy.types.PropertyGroup):
    """ScheduleTypeLimits of an editable schedule (copied from the template schedule it was duplicated from)."""

    name: StringProperty(name="Name")  # "" = none
    has_lower: BoolProperty(name="Lower Limit")
    lower: FloatProperty(name="Lower Limit Value")
    has_upper: BoolProperty(name="Upper Limit")
    upper: FloatProperty(name="Upper Limit Value")
    numeric: StringProperty(name="Numeric Type")
    unit: StringProperty(name="Unit Type")


def limits_to_dict(limits) -> dict | None:
    """The type limits in the schema's form (None: no type limits)."""
    if not limits.name:
        return None
    return {
        "name": limits.name,
        "lower": round(limits.lower, 5) if limits.has_lower else None,
        "upper": round(limits.upper, 5) if limits.has_upper else None,
        "numeric": limits.numeric,
        "unit": limits.unit,
    }


def limits_from_dict(limits, data: dict | None) -> None:
    """Fill the type limits from the schema's form (None / {} clears them)."""
    data = data or {}
    limits.name = data.get("name") or ""
    limits.has_lower, limits.lower = data.get("lower") is not None, float(data.get("lower") or 0.0)
    limits.has_upper, limits.upper = data.get("upper") is not None, float(data.get("upper") or 0.0)
    limits.numeric, limits.unit = data.get("numeric") or "", data.get("unit") or ""


class ZonalTimeValue(bpy.types.PropertyGroup):
    """One row of a time table: the value that applies until that hour."""

    until: FloatProperty(name="Until", default=24.0, min=0.0, max=24.0, precision=2, description="Hour of the day")
    value: FloatProperty(name="Value", default=0.0, precision=3, description="Value up to this hour")


class ZonalDayProfile(bpy.types.PropertyGroup):
    """An extra day schedule (design / custom day): `key` of `schedule_rules.EXTRA_DAYS`."""

    key: StringProperty()
    points: CollectionProperty(type=ZonalTimeValue)


class ZonalScheduleRule(bpy.types.PropertyGroup):
    """Editable counterpart of `schedule_rules.Rule`."""

    name: StringProperty(name="Name", default="Rule")
    hour_from: FloatProperty(name="From", default=0.0, min=0.0, max=24.0, precision=2, description="Start hour")
    hour_to: FloatProperty(name="To", default=24.0, min=0.0, max=24.0, precision=2, description="End hour")
    value: FloatProperty(name="Value", default=1.0, description="Schedule value between From and To")
    use_outside: BoolProperty(
        name="Outside",
        description="Value outside the hour range (off: the schedule's default value)",
    )
    outside: FloatProperty(name="Outside", default=0.0)
    weekdays: BoolVectorProperty(name="Weekdays", size=7, default=(True,) * 7)
    months: BoolVectorProperty(name="Months", size=12, default=(True,) * 12)
    days: BoolVectorProperty(name="Days of the Month", size=31, default=(True,) * 31)
    view_month: IntProperty(name="Calendar Month", min=1, max=12, default=1)
    profile: CollectionProperty(type=ZonalTimeValue)  # time table instead of the hour range


# Absolute dates of the year. The calendar shows the EFFECTIVE state of every date (weekday / month / day pattern,
# minus excluded dates, plus included dates), so pattern and calendar always agree. Editing a day stores the
# difference to the pattern as a bit mask per month (`inc_MM` / `exc_MM`). Blender arrays hold at most 32 items,
# so there is one 31-day vector per month (dates_01 .. dates_12) with get / set callbacks.
def date_prop(month: int) -> str:
    """Name of the day-of-month toggle property of a month."""
    return f"dates_{month:02d}"


def _bit(r, key: str, month: int, day: int) -> bool:
    """Read the day's bit of the month mask `key` ("inc" or "exc")."""
    return bool(int(r.get(f"{key}_{month:02d}", 0)) >> (day - 1) & 1)


def _put(r, key: str, month: int, day: int, on: bool) -> None:
    """Set or clear the day's bit of the month mask `key`."""
    name = f"{key}_{month:02d}"
    v = int(r.get(name, 0))
    r[name] = (v | (1 << (day - 1))) if on else (v & ~(1 << (day - 1)))


def pattern_has(r, month: int, day: int) -> bool:
    """Whether the weekday / month / day pattern of the rule covers the date."""
    return (
        day <= calendar.monthrange(R.YEAR, month)[1]
        and bool(r.months[month - 1])
        and bool(r.days[day - 1])
        and bool(r.weekdays[datetime.date(R.YEAR, month, day).weekday()])
    )


def is_date(r, month: int, day: int) -> bool:
    """True when the rule applies on that date."""
    return _bit(r, "inc", month, day) or (pattern_has(r, month, day) and not _bit(r, "exc", month, day))


def set_date(r, month: int, day: int, on: bool) -> None:
    """Make the rule apply (or not) on that date by storing the difference to the pattern."""
    if day > calendar.monthrange(R.YEAR, month)[1]:
        return
    pat = pattern_has(r, month, day)
    _put(r, "inc", month, day, on and not pat)
    _put(r, "exc", month, day, pat and not on)


def _overrides(r, key: str) -> tuple:
    """The (month, day) pairs set in the masks of `key`."""
    return tuple((m, d) for m in range(1, 13) for d in range(1, 32) if _bit(r, key, m, d))


def included_dates(r) -> tuple:
    """Dates added on top of the pattern."""
    return _overrides(r, "inc")


def excluded_dates(r) -> tuple:
    """Dates removed from the pattern."""
    return _overrides(r, "exc")


def effective_count(r) -> int:
    """Number of dates of the year the rule applies to."""
    return sum(is_date(r, m, d) for m in range(1, 13) for d in range(1, calendar.monthrange(R.YEAR, m)[1] + 1))


def clear_overrides(r) -> None:
    """Drop all added and removed dates, going back to the pattern."""
    for m in range(1, 13):
        r[f"inc_{m:02d}"] = 0
        r[f"exc_{m:02d}"] = 0


def _make_dates_prop(month: int):
    """Bool vector property showing and editing the effective dates of a month."""

    def get(self):
        """Effective state of the 31 days."""
        return [is_date(self, month, d) for d in range(1, 32)]

    def set_(self, values):
        """Apply the days whose state changed."""
        for d in range(1, 32):
            if bool(values[d - 1]) != is_date(self, month, d):
                set_date(self, month, d, bool(values[d - 1]))

    return BoolVectorProperty(name=f"Dates {R.MONTH_NAMES[month - 1]}", size=31, get=get, set=set_)


for _m in range(1, 13):
    ZonalScheduleRule.__annotations__[date_prop(_m)] = _make_dates_prop(_m)


def to_rule(r: ZonalScheduleRule) -> R.Rule:
    """The pure `Rule` of an editable rule."""
    return R.Rule(
        r.name,
        round(r.hour_from, 5),  # drop single-precision noise
        round(r.hour_to, 5),
        round(r.value, 5),
        round(r.outside, 5) if r.use_outside else None,
        tuple(bool(x) for x in r.weekdays),
        tuple(bool(x) for x in r.months),
        tuple(bool(x) for x in r.days),
        included_dates(r),
        excluded_dates(r),
        _table(r.profile),
    )


def _table(points) -> tuple:
    """Time table points as rounded (until, value) tuples."""
    return tuple((round(p.until, 5), round(p.value, 5)) for p in points)


def _fill_table(points, table) -> None:
    """Replace the points of a time table."""
    points.clear()
    for until, value in table:
        p = points.add()
        p.until, p.value = until, value


def export_rules(item) -> str:
    """The item's rule list as the schema's JSON ("" without rules: a plain constant schedule)."""
    return R.dumps([to_rule(r) for r in item.rules]) if len(item.rules) else ""


def export_days(item) -> str:
    """Default day table, extra days and type limits as the schema's JSON ("" without any)."""
    days: dict = {d.key: _table(d.points) for d in item.extra_days}
    days["default"] = _table(item.profile)
    if limits := limits_to_dict(item.type_limits):
        days["limits"] = limits
    return R.dumps_days(days)


def load_schedule(item, data: dict) -> None:
    """Fill a store item with the editable schedule `data` ({"value", "rules": [R.Rule], "days"})."""
    days = data["days"]
    item.scheduleValue = data["value"]
    limits_from_dict(item.type_limits, days.get("limits"))
    _fill_table(item.profile, days.get("default", ()))
    item.extra_days.clear()
    for key in R.EXTRA_DAYS:
        if days.get(key):
            day = item.extra_days.add()
            day.key = key
            _fill_table(day.points, days[key])
    item.rules.clear()
    for rule in data["rules"]:
        r = item.rules.add()
        r.name = rule.name
        r.hour_from, r.hour_to, r.value = rule.start, rule.end, rule.value
        r.use_outside = rule.outside is not None
        r.outside = rule.outside or 0.0
        r.weekdays, r.months, r.days = rule.weekdays, rule.months, rule.days
        for key, dates in (("inc", rule.dates), ("exc", rule.exclude)):
            for m, d in dates:
                _put(r, key, m, d, True)
        _fill_table(r.profile, rule.profile)
    item.rule_index = 0


def summary(r: ZonalScheduleRule) -> str:
    """Short description of a rule for the list."""
    if len(r.profile):
        parts = [f"table ({len(r.profile)})"]
    else:
        parts = [f"{r.hour_from:g}-{r.hour_to:g} h = {r.value:g}"]
    wd = sum(r.weekdays)
    if wd < 7:
        parts.append(f"{wd} wd")
    mo = sum(r.months)
    if mo < 12:
        parts.append(f"{mo} mo")
    dy = sum(r.days)
    if dy < 31:
        parts.append(f"{dy} d")
    inc, exc = len(included_dates(r)), len(excluded_dates(r))
    if inc or exc:
        parts.append(" ".join(x for x in (f"+{inc}" if inc else "", f"-{exc}" if exc else "") if x) + " dates")
    return ", ".join(parts)


POINTER = "zonal_schedule"  # context pointer of a layout that shows another schedule than the Inspector


def _item(context):
    """The store item of the schedule a button belongs to: that of its layout, else the one in the Inspector."""
    from .inspector import get_item

    item = getattr(context, POINTER, None)
    if item is not None:
        return item
    insp = context.scene.zonal_inspector
    if insp.type != "ScheduleConstant" or not insp.object:
        return None
    return get_item(context.scene, insp.type, insp.object)


class ZONAL_UL_schedule_rules(bpy.types.UIList):
    """Schedule rules in priority order."""

    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        """Draw priority, name and summary."""
        row = layout.row(align=True)
        row.label(text=f"{index + 1}")
        row.prop(item, "name", text="", emboss=False)
        row.label(text=summary(item))


class _RuleOp:
    """Poll and target shared by the schedule operators."""

    # Adjust Last Operation has no layout: without the name it would change the schedule of the Inspector
    schedule: StringProperty(options={"HIDDEN", "SKIP_SAVE"})

    @classmethod
    def poll(cls, context):
        """Needs an editable schedule."""
        return _item(context) is not None

    def item(self, context):
        """The schedule to change, the same when the operator is repeated with other settings."""
        from .inspector import get_item

        item = get_item(context.scene, "ScheduleConstant", self.schedule) or _item(context)
        self.schedule = item.name
        return item


class SCENE_OT_zonal_rule_add(_RuleOp, bpy.types.Operator):
    """Add a rule at the end of the list."""

    bl_idname = "scene.zonal_rule_add"
    bl_label = "Add Rule"
    bl_description = "Add a rule at the end of the list (lowest priority)"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        """Add and select the new rule."""
        item = self.item(context)
        rule = item.rules.add()
        rule.name = f"Rule {len(item.rules)}"
        _fill_table(rule.profile, _table(item.profile))  # a time table schedule: start from its default day
        item.rule_index = len(item.rules) - 1
        return {"FINISHED"}


class SCENE_OT_zonal_rule_remove(_RuleOp, bpy.types.Operator):
    """Remove the selected rule."""

    bl_idname = "scene.zonal_rule_remove"
    bl_label = "Remove Rule"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        """Needs a selected rule."""
        item = _item(context)
        return item is not None and 0 <= item.rule_index < len(item.rules)

    def execute(self, context):
        """Remove it and keep the index valid."""
        item = self.item(context)
        item.rules.remove(item.rule_index)
        context.scene.update_tag()  # Check System reads schedules
        item.rule_index = max(0, min(item.rule_index, len(item.rules) - 1))
        return {"FINISHED"}


class SCENE_OT_zonal_rule_move(_RuleOp, bpy.types.Operator):
    """Change the priority of the selected rule."""

    bl_idname = "scene.zonal_rule_move"
    bl_label = "Move Rule"
    bl_description = "Change the priority: the top rule wins"
    bl_options = {"REGISTER", "UNDO"}

    direction: EnumProperty(items=[("UP", "Up", ""), ("DOWN", "Down", "")])

    def execute(self, context):
        """Swap it with its neighbour."""
        item = self.item(context)
        i = item.rule_index
        j = i - 1 if self.direction == "UP" else i + 1
        if 0 <= i < len(item.rules) and 0 <= j < len(item.rules):
            item.rules.move(i, j)
            item.rule_index = j
        return {"FINISHED"}


class SCENE_OT_zonal_rule_select(_RuleOp, bpy.types.Operator):
    """Select weekdays, months or days of the rule."""

    bl_idname = "scene.zonal_rule_select"
    bl_label = "Select"
    bl_options = {"REGISTER", "UNDO"}

    what: EnumProperty(items=[("WEEKDAYS", "Weekdays", ""), ("MONTHS", "Months", ""), ("DAYS", "Days", "")])
    mode: EnumProperty(
        items=[
            ("ALL", "All", "Select all"),
            ("NONE", "None", "Deselect all"),
            ("INVERT", "Invert", "Invert the selection"),
            ("WORKDAYS", "Mon-Fri", "Monday to Friday"),
            ("WEEKEND", "Sat-Sun", "Saturday and Sunday"),
        ]
    )

    def execute(self, context):
        """Apply the selection mode to the chosen toggles."""
        item = self.item(context)
        if not 0 <= item.rule_index < len(item.rules):
            return {"CANCELLED"}
        arr = getattr(item.rules[item.rule_index], self.what.lower())
        for i in range(len(arr)):
            arr[i] = {
                "ALL": True,
                "NONE": False,
                "INVERT": not arr[i],
                "WORKDAYS": i < 5,
                "WEEKEND": i >= 5,
            }[self.mode]
        return {"FINISHED"}


class SCENE_OT_zonal_rule_dates(_RuleOp, bpy.types.Operator):
    """Navigation and bulk selection of the year calendar of the active rule."""

    bl_idname = "scene.zonal_rule_dates"
    bl_label = "Dates"
    bl_options = {"REGISTER", "UNDO", "INTERNAL"}

    mode: EnumProperty(
        items=[
            ("PREV", "Previous Month", ""),
            ("NEXT", "Next Month", ""),
            ("GOTO", "First Change", "Show the month of the first date changed from the pattern"),
            ("WEEK", "Week", "Toggle the whole week"),
            ("MONTH_ON", "Select Month", "Select every day of the shown month"),
            ("MONTH_OFF", "Clear Month", "Deselect every day of the shown month"),
            ("CLEAR", "Clear All", "Deselect every date of the year (months off, no extra dates)"),
            ("RESET", "Reset Dates", "Forget the dates added / removed by hand: back to the pattern"),
        ]
    )
    ordinal: IntProperty(description="Monday of the week (date ordinal) for mode Week")

    def execute(self, context):
        """Browse the calendar or toggle weeks and months."""
        item = self.item(context)
        if not 0 <= item.rule_index < len(item.rules):
            return {"CANCELLED"}
        rule = item.rules[item.rule_index]
        m = rule.view_month
        if self.mode == "PREV":
            rule.view_month = 12 if m == 1 else m - 1
        elif self.mode == "NEXT":
            rule.view_month = 1 if m == 12 else m + 1
        elif self.mode == "GOTO":
            sel = included_dates(rule) + excluded_dates(rule)
            rule.view_month = min(sel)[0] if sel else datetime.date.today().month
        elif self.mode == "WEEK":
            days = [datetime.date.fromordinal(self.ordinal + i) for i in range(7)]
            on = not all(is_date(rule, d.month, d.day) for d in days)
            for d in days:
                set_date(rule, d.month, d.day, on)
        elif self.mode in ("MONTH_ON", "MONTH_OFF"):
            for d in range(1, calendar.monthrange(R.YEAR, m)[1] + 1):
                set_date(rule, m, d, self.mode == "MONTH_ON")
        elif self.mode == "CLEAR":
            for i in range(12):
                rule.months[i] = False
            clear_overrides(rule)
        elif self.mode == "RESET":
            clear_overrides(rule)
        return {"FINISHED"}


class SCENE_OT_zonal_profile_edit(_RuleOp, bpy.types.Operator):
    """Edit a time table."""

    bl_idname = "scene.zonal_profile_edit"
    bl_label = "Edit Time Table"
    bl_options = {"REGISTER", "UNDO", "INTERNAL"}

    target: StringProperty()  # "default", "rule" (the active one) or a key of schedule_rules.EXTRA_DAYS
    mode: EnumProperty(
        items=[
            ("NEW", "Create", "Create the time table"),
            ("ADD", "Add Time", "Split this time span in two"),
            ("REMOVE", "Remove Time", "Remove this row"),
            ("CLEAR", "Remove Table", "Remove the whole time table"),
        ]
    )
    index: IntProperty()

    def execute(self, context):
        """Create, change or remove points of the default day, an extra day or the active rule."""
        item = self.item(context)
        rule = None
        if self.target == "rule":
            if not 0 <= item.rule_index < len(item.rules):
                return {"CANCELLED"}
            rule = item.rules[item.rule_index]
        extra = next((i for i, d in enumerate(item.extra_days) if d.key == self.target), -1)
        if rule is not None:
            points = rule.profile
        elif self.target == "default":
            points = item.profile
        elif self.target in R.EXTRA_DAYS:
            if extra < 0 and self.mode == "NEW":
                item.extra_days.add().key = self.target
                extra = len(item.extra_days) - 1
            if extra < 0:
                return {"CANCELLED"}
            points = item.extra_days[extra].points
        else:
            return {"CANCELLED"}
        i = self.index
        if self.mode == "NEW":
            constant = ((24.0, item.scheduleValue),)
            if rule is not None:
                table = R.segments(to_rule(rule), item.scheduleValue)
            else:
                table = _table(item.profile) or constant
            _fill_table(points, table)
        elif self.mode == "CLEAR":
            if self.target == "default" and len(points):
                item.scheduleValue = points[0].value
            if rule is None and extra >= 0:
                item.extra_days.remove(extra)
            else:
                points.clear()
        elif not 0 <= i < len(points):
            return {"CANCELLED"}
        elif self.mode == "ADD":
            start = points[i - 1].until if i else 0.0
            middle, value = round((start + points[i].until) * 2) / 4, points[i].value  # quarter hours
            p = points.add()
            p.until, p.value = middle, value
            points.move(len(points) - 1, i)
        elif len(points) > 1:
            points.remove(i)
            points[len(points) - 1].until = 24.0
        context.scene.update_tag()  # Check System reads schedules
        return {"FINISHED"}


def _profile_op(layout, target: str, mode: str, index: int = 0, **kw):
    """Add a time table operator button with its arguments."""
    op = layout.operator("scene.zonal_profile_edit", **kw)
    op.target, op.mode, op.index = target, mode, index


def _draw_table(layout, points, target: str) -> None:
    """Draw the editable until / value table."""
    col = _plain(layout).column(align=True)
    row = col.row(align=True)
    row.label(text="Until (h)")
    row.label(text="Value")
    row.label(text="", icon="BLANK1")
    row.label(text="", icon="BLANK1")
    for i, point in enumerate(points):
        row = col.row(align=True)
        sub = row.row(align=True)
        sub.enabled = i < len(points) - 1  # the last span always ends at midnight
        sub.prop(point, "until", text="")
        row.prop(point, "value", text="")
        _profile_op(row, target, "ADD", i, text="", icon="ADD")
        _profile_op(row, target, "REMOVE", i, text="", icon="REMOVE")


def draw_days(layout, item) -> None:
    """The default day table and the design / custom days (called from the Inspector for a schedule)."""
    layout.separator()
    if item.type_limits.name:
        layout.label(text=f"Type Limits: {item.type_limits.name}")
    if not len(item.profile):
        _profile_op(layout, "default", "NEW", text="Use Time Table for the Default Day", icon="TIME")
    else:
        header, body = layout.panel("zonal_schedule_default_day", default_closed=False)
        header.label(text="Default Day")
        if body is not None:
            _draw_table(body, item.profile, "default")
            _profile_op(body, "default", "CLEAR", text="Use a Constant Value")
    present = {d.key: d for d in item.extra_days}
    for key, (label, _part) in R.EXTRA_DAYS.items():
        if key not in present:
            continue
        header, body = layout.panel(f"zonal_schedule_day_{key}", default_closed=True)
        header.label(text=label)
        if body is not None:
            _draw_table(body, present[key].points, key)
            _profile_op(body, key, "CLEAR", text=f"Remove {label}", icon="X")
    row = layout.row(align=True)
    for key in ("summer", "winter"):
        if key not in present:
            _profile_op(row, key, "NEW", text=R.EXTRA_DAYS[key][0], icon="ADD")


def _dates_op(layout, mode: str, **kw):
    """Add a calendar operator button."""
    text = kw.pop("text", "")
    op = layout.operator("scene.zonal_rule_dates", text=text, **kw)
    op.mode = mode
    return op


def _plain(layout):
    """Plain button layout like the Blender calendar example: no property split / decorators (the Inspector
    panel turns property split on, which would turn every toggle into a label + button pair)."""
    layout.use_property_split = False
    layout.use_property_decorate = False
    return layout


def _draw_year_calendar(layout, rule) -> None:
    """Month view of the year (weekday aligned like a wall calendar). It shows the effective dates of the rule, so
    it follows the weekday / month / day pattern; click or drag to add / remove dates."""
    layout = _plain(layout)
    m = rule.view_month
    split = layout.split(factor=0.1, align=True)
    _dates_op(split, "GOTO", **ik("reset", "RECOVER_LAST"))
    header = split.split(factor=0.7)
    row = header.row()
    row.label(text=calendar.month_name[m].upper())
    row.label(text=str(R.YEAR))
    row = header.row(align=True)
    _dates_op(row, "PREV", text="<")
    _dates_op(row, "NEXT", text=">")

    first = datetime.date(R.YEAR, m, 1)
    start = first - datetime.timedelta(days=first.weekday())  # Monday of the first shown week
    grid = layout.column(align=True)  # one aligned column: rows touch each other, no gaps
    for r in range(7):
        row = grid.row(align=True)
        for c in range(8):
            col = row.column(align=True)
            if r == 0:
                col.label(text="#" if c == 0 else calendar.day_abbr[c - 1].upper())
                continue
            monday = start + datetime.timedelta(days=(r - 1) * 7)
            if c == 0:
                _dates_op(col, "WEEK", text=f"w{monday.isocalendar()[1]}", emboss=False).ordinal = monday.toordinal()
                continue
            d = monday + datetime.timedelta(days=c - 1)
            col.prop(rule, date_prop(d.month), index=d.day - 1, text=str(d.day), toggle=True, emboss=d.month == m)
    row = layout.row(align=True)
    _dates_op(row, "MONTH_ON", text="Month")
    _dates_op(row, "MONTH_OFF", text="Clear Month")
    _dates_op(row, "RESET", text="Reset")
    _dates_op(row, "CLEAR", text="Clear All")
    layout.label(text=f"Weekdays follow {R.YEAR}; w# toggles a week; Reset = back to the pattern")


def _draw_days_of_month(layout, rule) -> None:
    """Day-of-month toggles in the calendar's cell layout (7 equal columns, no spacing)."""
    grid = _plain(layout).column(align=True)
    for r in range(5):
        row = grid.row(align=True)
        for c in range(7):
            col = row.column(align=True)
            i = r * 7 + c
            if i < 31:
                col.prop(rule, "days", index=i, text=str(i + 1), toggle=True)
            else:
                col.label(text="")


def _buttons(layout, what: str, modes):
    """A row of selection buttons for one toggle group."""
    row = layout.row(align=True)
    for mode, label in modes:
        op = row.operator("scene.zonal_rule_select", text=label)
        op.what, op.mode = what, mode


_BASIC = (("ALL", "All"), ("NONE", "None"), ("INVERT", "Invert"))


def draw_rules(layout, item) -> None:
    """The rule list + the calendar of the active rule (called from the Inspector for a ScheduleConstant)."""
    layout.separator()
    layout.label(text="Rules (top = highest priority)", icon="SORTTIME")
    row = layout.row()
    row.template_list("ZONAL_UL_schedule_rules", "", item, "rules", item, "rule_index", rows=4)
    col = row.column(align=True)
    col.operator("scene.zonal_rule_add", text="", **ik("rule_add", "ADD"))
    col.operator("scene.zonal_rule_remove", text="", **ik("rule_remove", "REMOVE"))
    col.separator()
    col.operator("scene.zonal_rule_move", text="", **ik("rule_up", "TRIA_UP")).direction = "UP"
    col.operator("scene.zonal_rule_move", text="", **ik("rule_down", "TRIA_DOWN")).direction = "DOWN"
    if not len(item.rules):
        text = "the default day applies all year" if len(item.profile) else "constant schedule (Value above)"
        layout.label(text=f"No rules: {text}", icon="INFO")
        return
    if not 0 <= item.rule_index < len(item.rules):
        return
    rule = item.rules[item.rule_index]
    col = layout.column(align=True)
    col.prop(rule, "name")
    if len(rule.profile):
        _draw_table(layout, rule.profile, "rule")
        _profile_op(layout, "rule", "CLEAR", text="Use One Hour Range")
    else:
        draw_range(col, rule, "hour_from", "hour_to", "Hours")
        col.prop(rule, "value")
        row = col.row(align=True)
        row.prop(rule, "use_outside")
        sub = row.row(align=True)
        sub.enabled = rule.use_outside
        sub.prop(rule, "outside", text="")
        if not rule.use_outside:
            col.label(text="Outside the hours: the schedule's default Value")
        _profile_op(col, "rule", "NEW", text="Use Time Table", icon="TIME")

    header, body = layout.panel("zonal_rule_weekdays", default_closed=False)
    header.label(text=f"Weekdays ({sum(rule.weekdays)}/7)")
    if body is not None:
        row = _plain(body).row(align=True)
        for i, name in enumerate(R.WEEKDAY_NAMES):
            row.prop(rule, "weekdays", index=i, text=name, toggle=True)
        _buttons(body, "WEEKDAYS", (("WORKDAYS", "Mon-Fri"), ("WEEKEND", "Sat-Sun"), *_BASIC))

    header, body = layout.panel("zonal_rule_months", default_closed=False)
    header.label(text=f"Months ({sum(rule.months)}/12)")
    if body is not None:
        grid = _plain(body).grid_flow(row_major=True, columns=4, even_columns=True, align=True)
        for i, name in enumerate(R.MONTH_NAMES):
            grid.prop(rule, "months", index=i, text=name)
        _buttons(body, "MONTHS", _BASIC)

    header, body = layout.panel("zonal_rule_days", default_closed=True)
    header.label(text=f"Days of the Month ({sum(rule.days)}/31)")
    if body is not None:
        _draw_days_of_month(body, rule)
        body.label(text="Click or drag across days to multi-select")
        _buttons(body, "DAYS", _BASIC)

    header, body = layout.panel("zonal_rule_dates", default_closed=False)
    header.label(text=f"Dates of the Year ({effective_count(rule)} days)")
    if body is not None:
        _draw_year_calendar(body, rule)


CLASSES = (
    ZonalTypeLimits,
    ZonalTimeValue,
    ZonalDayProfile,
    ZonalScheduleRule,
    ZONAL_UL_schedule_rules,
    SCENE_OT_zonal_rule_add,
    SCENE_OT_zonal_rule_remove,
    SCENE_OT_zonal_rule_move,
    SCENE_OT_zonal_rule_select,
    SCENE_OT_zonal_rule_dates,
    SCENE_OT_zonal_profile_edit,
)
