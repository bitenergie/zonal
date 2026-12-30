"""Read the Inspector field values of existing OpenStudio objects (template .osm models) so the panel can show them.

Without this, picking a template construction / schedule / material in the Inspector created an empty store item:
every field blank (and a construction without layers). The getters are derived from the setter names of
`inspector_schema` (``setThermalResistance`` -> ``thermalResistance``, case-insensitive). openstudio is imported by the
caller (the model is passed in), so this module stays importable without it.
"""

from __future__ import annotations

import calendar
import datetime

from ..osm.heat_source import source_values
from . import inspector_schema as S
from . import schedule_rules as R

_GETTER_CACHE: dict[tuple[type, str], str | None] = {}


def _getter(obj, setter: str):
    """The bound getter matching ``setX`` (case-insensitive; None when the class has none)."""
    key = (type(obj), setter)
    if key not in _GETTER_CACHE:
        want = setter[3:].lower()
        _GETTER_CACHE[key] = next((n for n in dir(obj) if n.lower() == want and not n.startswith("_")), None)
    name = _GETTER_CACHE[key]
    return getattr(obj, name) if name else None


def _unwrap(value):
    """OpenStudio optionals -> value / None; model objects -> their name."""
    if hasattr(value, "is_initialized"):
        if not value.is_initialized():
            return None
        value = value.get()
    if hasattr(value, "nameString"):
        return value.nameString()
    return value


def _find(model, tname: str, name: str):
    """The model object of type `tname` called `name`, None if there is none or the type has no by-name getter."""
    getter = getattr(model, f"get{tname}ByName", None)
    if getter is None:
        return None
    found = getter(name)
    if tname == "Construction" and not found.is_initialized():
        found = model.getConstructionWithInternalSourceByName(name)
    return found.get() if found.is_initialized() else None


def read_fields(model, tname: str, name: str) -> dict | None:
    """Field values of the object ``name`` of Inspector type ``tname`` in ``model`` (None: no such object).

    Only the fields a user can edit through the type's definition are returned; unreadable ones are skipped.
    Constructions also return ``layer1..N`` (outside first).
    """
    tdef = S.TYPES.get(tname)
    if tdef is None or tdef.backing != "store" or not name:
        return None
    obj = _find(model, tname, name)
    if obj is None:
        return None
    out = object_fields(obj, tdef)
    if tname == "Construction":
        for i, layer in enumerate(list(obj.layers())[: S.MAX_LAYERS], 1):
            out[f"layer{i}"] = layer.nameString()
        if hasattr(obj, "sourcePresentAfterLayerNumber"):
            out |= source_values(obj)
    return out


def object_fields(obj, tdef) -> dict:
    """The values of the `tdef` fields that have a setter, read from the model object `obj`."""
    out: dict = {}
    for fd in tdef.fields:
        if not fd.setter or fd.kind == S.AUTOCALC:
            continue
        get = _getter(obj, fd.setter)
        if get is None:
            continue
        try:
            if fd.kind == S.COLOR:
                raw = get()
                if hasattr(raw, "is_initialized"):
                    raw = raw.get() if raw.is_initialized() else None
                if raw is None:
                    continue
                out[fd.key] = S.rgb_to_hex(
                    (raw.renderingRedValue() / 255, raw.renderingGreenValue() / 255, raw.renderingBlueValue() / 255)
                )
                continue
            value = _unwrap(get())
        except Exception:
            continue
        if value is None:
            continue
        if fd.kind == S.FLOAT:
            value = float(value)
        elif fd.kind == S.INT:
            value = int(value)
        elif fd.kind == S.BOOL:
            value = bool(value)
        elif fd.kind == S.ENUM and value not in fd.choices:
            continue
        else:
            value = value if isinstance(value, (int, float)) else str(value)
        out[fd.key] = value
    return out


def schedule_kind(model, name: str) -> str:
    """OpenStudio class of the named schedule ("" when absent), e.g. ``ScheduleRuleset`` (not editable as a constant)."""
    found = model.getScheduleByName(name)
    return found.get().iddObject().name().replace("OS:", "").replace(":", "") if found.is_initialized() else ""


_DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def _profile(day) -> list[tuple[str, float]]:
    """A ScheduleDay as [(until "HH:MM", value)]."""
    return [
        (f"{t.days() * 24 + t.hours():02d}:{t.minutes():02d}", v)
        for t, v in zip(day.times(), day.values(), strict=True)
    ]


def _date(d) -> str:
    """A date as "<day> <month name>"."""
    return f"{d.dayOfMonth()} {d.monthOfYear().valueName()}"


def _rule_calendar(rule) -> str:
    """Short text saying on which weekdays and dates a `ScheduleRule` applies."""
    days = [d[:3] for d in _DAYS if getattr(rule, f"apply{d}")()]
    weekdays = "Every day" if len(days) == 7 else " ".join(days) or "No weekday"
    if rule.dateSpecificationType() == "SpecificDates":
        dates = [_date(d) for d in rule.specificDates()]
        more = f" (+{len(dates) - 6} more)" if len(dates) > 6 else ""
        return f"{weekdays}; {', '.join(dates[:6])}{more}"
    start, end = rule.startDate(), rule.endDate()
    if start.is_initialized() and end.is_initialized():
        return f"{weekdays}; {_date(start.get())} - {_date(end.get())}"
    return weekdays


def describe_schedule(model, name: str) -> dict | None:
    """Read-only summary of a schedule of any class (None: no such schedule).

    ``{"kind", "limits", "sections": [{"title", "when", "values": [(until, value)]}]}``; a ruleset lists its rules in
    priority order, then the default day and the design days it defines.
    """
    found = model.getScheduleByName(name)
    if not found.is_initialized():
        return None
    obj = found.get()
    kind = schedule_kind(model, name)
    out: dict = {"kind": kind, "limits": "", "sections": []}

    def add(title, values, when=""):
        """Append one titled value section to the description."""
        out["sections"].append({"title": title, "when": when, "values": values})

    typed = getattr(obj, f"to_{kind}", None)
    typed = typed().get() if typed else obj
    limits = getattr(typed, "scheduleTypeLimits", None)
    if limits is not None and limits().is_initialized():
        out["limits"] = limits().get().nameString()
    if kind == "ScheduleConstant":
        add("Constant", [("24:00", typed.value())])
    elif kind == "ScheduleRuleset":
        for rule in typed.scheduleRules():  # priority order
            add(rule.nameString(), _profile(rule.daySchedule()), _rule_calendar(rule))
        add("Default Day", _profile(typed.defaultDaySchedule()))
        for season in ("Summer", "Winter"):
            if not getattr(typed, f"is{season}DesignDayScheduleDefaulted")():
                add(f"{season} Design Day", _profile(getattr(typed, f"{season.lower()}DesignDaySchedule")()))
    return out


def describe_from_models(models, name: str) -> dict | None:
    """First model that has the schedule wins."""
    for m in models:
        info = describe_schedule(m, name)
        if info is not None:
            return info
    return None


def _points(day) -> tuple:
    """A day schedule as (until hour, value) pairs."""
    return tuple((t.totalSeconds() / 3600, v) for t, v in zip(day.times(), day.values(), strict=True))


def _month_day(d) -> tuple[int, int]:
    """A date as a (month, day) tuple."""
    return d.monthOfYear().value(), d.dayOfMonth()


def _read_rule(rule) -> R.Rule:
    """A ScheduleRule as an Inspector rule: the same dates (of `schedule_rules.YEAR`) and time table."""
    weekdays = tuple(bool(getattr(rule, f"apply{d}")()) for d in _DAYS)
    out = R.Rule(rule.nameString(), weekdays=weekdays, profile=_points(rule.daySchedule()))
    if rule.dateSpecificationType() == "SpecificDates":
        out.months = (False,) * 12
        specific = [_month_day(d) for d in rule.specificDates()]
        out.dates = tuple((m, d) for m, d in specific if weekdays[datetime.date(R.YEAR, m, d).weekday()])
        return out
    start, end = rule.startDate(), rule.endDate()
    if not (start.is_initialized() and end.is_initialized()):
        return out
    first, last = _month_day(start.get()), _month_day(end.get())

    def inside(md) -> bool:
        """Whether (month, day) lies in the rule's date range."""
        return first <= md <= last if first <= last else md >= first or md <= last  # may wrap around new year

    year = [(m, d) for m in range(1, 13) for d in range(1, calendar.monthrange(R.YEAR, m)[1] + 1)]
    out.months = tuple(any(inside(md) for md in year if md[0] == m) for m in range(1, 13))
    out.exclude = tuple(md for md in R.pattern_dates(out) if not inside(md))
    return out


def read_schedule(model, name: str) -> dict | None:
    """An editable copy of a constant or ruleset schedule: ``{"value", "rules", "days"}`` (None: other classes)."""
    kind = schedule_kind(model, name)
    if kind not in ("ScheduleConstant", "ScheduleRuleset"):
        return None
    obj = getattr(model.getScheduleByName(name).get(), f"to_{kind}")().get()
    days: dict = {}
    found = obj.scheduleTypeLimits()
    if found.is_initialized():
        limits = found.get()
        lower, upper, numeric = limits.lowerLimitValue(), limits.upperLimitValue(), limits.numericType()
        days["limits"] = {
            "name": limits.nameString(),
            "lower": lower.get() if lower.is_initialized() else None,
            "upper": upper.get() if upper.is_initialized() else None,
            "numeric": numeric.get() if numeric.is_initialized() else "",
            "unit": limits.unitType(),
        }
    if kind == "ScheduleConstant":
        return {"value": obj.value(), "rules": [], "days": days}
    days["default"] = _points(obj.defaultDaySchedule())
    for key, (_label, part) in R.EXTRA_DAYS.items():
        if not getattr(obj, f"is{part}ScheduleDefaulted")():
            day = getattr(obj, f"{part[0].lower()}{part[1:]}Schedule")()
            days[key] = _points(day.get() if hasattr(day, "is_initialized") else day)
    return {"value": 0.0, "rules": [_read_rule(r) for r in obj.scheduleRules()], "days": days}


def read_schedule_from_models(models, name: str) -> dict | None:
    """`read_schedule` of the first model that has the schedule."""
    for m in models:
        if m.getScheduleByName(name).is_initialized():
            return read_schedule(m, name)
    return None


def load_models(paths) -> list:
    """Load the template .osm files that exist and are readable (others are skipped)."""
    import openstudio

    models = []
    for p in paths:
        if not p:
            continue
        try:
            m = openstudio.osversion.VersionTranslator().loadModel(openstudio.path(str(p)))
        except Exception:
            continue
        if m.is_initialized():
            models.append(m.get())
    return models


def read_from_models(models, tname: str, name: str) -> dict | None:
    """First model that has the object wins (same precedence as the template merge)."""
    for m in models:
        values = read_fields(m, tname, name)
        if values is not None:
            return values
    return None
