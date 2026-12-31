"""Pure model of a ScheduleRuleset built from a prioritised rule list (no bpy / openstudio).

Each `Rule` has an hour range with a value (`outside` elsewhere, default = the schedule's default value) and a
calendar: weekdays x months x days of the month. Rule order = priority (first = highest). `applications` turns the
calendar into what OpenStudio's ScheduleRule can express: a date range + weekday flags, or a list of specific dates.
"""

from __future__ import annotations

import calendar
import datetime
import json
from dataclasses import dataclass

YEAR = 2009  # OpenStudio's default assumed year (decides which dates fall on which weekday)
WEEKDAY_NAMES = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
MONTH_NAMES = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
# optional day schedules of a ruleset besides the default day: key -> (label, OpenStudio name part)
EXTRA_DAYS = {
    "summer": ("Summer Design Day", "SummerDesignDay"),
    "winter": ("Winter Design Day", "WinterDesignDay"),
    "custom1": ("Custom Day 1", "CustomDay1"),
    "custom2": ("Custom Day 2", "CustomDay2"),
}


@dataclass
class Rule:
    """One schedule rule: a value in an hour range on the dates matching a calendar pattern.

    Attributes:
        name: Rule name.
        start: First hour of the range (0..24).
        end: Last hour of the range (0..24).
        value: Value inside the hour range.
        outside: Value outside the range; None uses the schedule's default value.
        weekdays: Seven flags, Monday to Sunday.
        months: Twelve flags, January to December.
        days: Thirty-one flags for the days of the month.
    """

    name: str = "Rule"
    start: float = 0.0  # hour 0..24
    end: float = 24.0
    value: float = 1.0
    outside: float | None = None  # None -> the schedule's default value
    weekdays: tuple = (True,) * 7  # Mon..Sun
    months: tuple = (True,) * 12
    days: tuple = (True,) * 31
    dates: tuple = ()  # absolute dates ((month, day), ...) added to the pattern above
    exclude: tuple = ()  # absolute dates taken out of the pattern
    profile: tuple = ()  # time table ((until hour, value), ...); replaces start / end / value / outside


def normalize_profile(points) -> list[tuple[float, float]]:
    """A time table sorted by time, hours clipped to 0..24, one value per time, always ending at 24 h."""
    out: list[tuple[float, float]] = []
    for until, value in sorted(((min(24.0, float(u)), float(v)) for u, v in points), key=lambda p: p[0]):
        if until > (out[-1][0] if out else 0.0):
            out.append((until, value))
    if out and out[-1][0] < 24.0:
        out[-1] = (24.0, out[-1][1])
    return out


def segments(rule: Rule, default: float) -> list[tuple[float, float]]:
    """The rule's day as [(end hour, value)] covering 0..24 (an empty / inverted range means the whole day)."""
    if table := normalize_profile(rule.profile):
        return table
    s, e = min(24.0, max(0.0, rule.start)), min(24.0, max(0.0, rule.end))
    if e <= s:
        return [(24.0, rule.value)]
    out = default if rule.outside is None else rule.outside
    segs = []
    if s > 0:
        segs.append((s, out))
    segs.append((e, rule.value))
    if e < 24:
        segs.append((24.0, out))
    return segs


def value_range(default: float, rules: list[Rule], days: dict) -> tuple[float, float]:
    """Lowest and highest value of all day schedules of a ruleset; `days` as in `loads_days`."""
    tables = [normalize_profile(days.get("default", ())) or [(24.0, default)]]
    tables += [segments(rule, default) for rule in rules if applications(rule)]
    tables += [normalize_profile(days.get(key, ())) for key in EXTRA_DAYS]
    values = [value for table in tables for _until, value in table]
    return min(values), max(values)


def _runs(flags) -> list[tuple[int, int]]:
    """Consecutive true runs of a 1-based month flag list -> [(first, last)]."""
    runs, first = [], None
    for i, on in enumerate(list(flags) + [False], 1):
        if on and first is None:
            first = i
        elif not on and first is not None:
            runs.append((first, i - 1))
            first = None
    return runs


def applications(rule: Rule, year: int = YEAR) -> list[dict]:
    """[{weekdays, start (m, d) | None, end (m, d) | None, dates [(m, d)]}]; empty when the rule never applies.

    Effective dates = (weekday / month / day-of-month pattern - `exclude`) + `dates` (valid ones only). Without
    exclusions the pattern keeps its compact form (date range + weekday flags) and `dates` is one extra entry."""
    extra = _valid(rule.dates, year)
    if rule.exclude:
        dates = sorted((set(pattern_dates(rule, year)) - set(rule.exclude)) | set(extra))
        return [{"weekdays": (True,) * 7, "start": None, "end": None, "dates": dates}] if dates else []
    apps = _pattern_applications(rule, year)
    if extra:
        apps.append({"weekdays": (True,) * 7, "start": None, "end": None, "dates": extra})
    return apps


def _valid(dates, year: int) -> list[tuple[int, int]]:
    """The (month, day) pairs that exist in `year`, sorted and without duplicates."""
    return sorted({(m, d) for m, d in dates if 1 <= m <= 12 and 1 <= d <= calendar.monthrange(year, m)[1]})


def pattern_dates(rule: Rule, year: int = YEAR) -> list[tuple[int, int]]:
    """Every (month, day) matching the weekday / month / day-of-month pattern."""
    return [
        (m, d)
        for m in range(1, 13)
        if rule.months[m - 1]
        for d in range(1, calendar.monthrange(year, m)[1] + 1)
        if rule.days[d - 1] and rule.weekdays[datetime.date(year, m, d).weekday()]
    ]


def effective(rule: Rule, month: int, day: int, year: int = YEAR) -> bool:
    """True when the rule applies on that date (what the calendar shows)."""
    if (month, day) in rule.dates:
        return True
    if (month, day) in rule.exclude or day > calendar.monthrange(year, month)[1]:
        return False
    return rule.months[month - 1] and rule.days[day - 1] and rule.weekdays[datetime.date(year, month, day).weekday()]


def _pattern_applications(rule: Rule, year: int) -> list[dict]:
    """Express the weekday / month / day pattern of a rule as OpenStudio rule applications.
    Returns:
        Dicts with `weekdays`, `start`, `end` and `dates`: one date range per run of months when every day of the month
            is on, otherwise one list of specific dates.
    """
    if not (any(rule.weekdays) and any(rule.months) and any(rule.days)):
        return []
    if all(rule.days):  # month runs with a date range and weekday flags
        out = []
        for m1, m2 in _runs(rule.months):
            whole = m1 == 1 and m2 == 12
            out.append(
                {
                    "weekdays": tuple(rule.weekdays),
                    "start": None if whole else (m1, 1),
                    "end": None if whole else (m2, calendar.monthrange(year, m2)[1]),
                    "dates": [],
                }
            )
        return out
    dates = pattern_dates(rule, year)
    return [{"weekdays": (True,) * 7, "start": None, "end": None, "dates": dates}] if dates else []


def _flags(values, n: int) -> tuple:
    """`values` as exactly `n` booleans, padded with True."""
    v = [bool(x) for x in (values or [])][:n]
    return tuple(v + [True] * (n - len(v)))


def _points(data) -> tuple:
    """Day profile data as a tuple of (until hour, value) floats."""
    return tuple((float(u), float(v)) for u, v in data)


def dumps_days(days: dict) -> str:
    """The day schedules besides the rules as JSON ("" when empty).

    Keys: ``default`` and `EXTRA_DAYS` -> [(until, value)], ``limits`` -> {name, lower, upper, numeric, unit}.
    """
    data = {k: v for k, v in days.items() if v}
    return json.dumps(data, separators=(",", ":")) if data else ""


def loads_days(text) -> dict:
    """Inverse of `dumps_days` (tolerant: bad input -> {})."""
    try:
        data = json.loads(text) if isinstance(text, str) and text else {}
        out: dict = {k: _points(data[k]) for k in ("default", *EXTRA_DAYS) if data.get(k)}
        if isinstance(data.get("limits"), dict):
            out["limits"] = data["limits"]
        return out
    except (ValueError, TypeError, AttributeError):
        return {}


def dumps(rules: list[Rule]) -> str:
    """Serialise rules to the compact JSON stored in the Inspector's rules field."""
    return json.dumps(
        [
            {
                "name": r.name,
                "from": r.start,
                "to": r.end,
                "value": r.value,
                "outside": r.outside,
                "weekdays": list(r.weekdays),
                "months": list(r.months),
                "days": list(r.days),
                "dates": [list(x) for x in r.dates],
                "exclude": [list(x) for x in r.exclude],
                **({"profile": [list(x) for x in r.profile]} if r.profile else {}),
            }
            for r in rules
        ],
        separators=(",", ":"),
    )


def loads(text) -> list[Rule]:
    """Inverse of `dumps` (tolerant: bad input -> [])."""
    try:
        data = json.loads(text) if isinstance(text, str) and text else []
        return [
            Rule(
                name=str(d.get("name") or "Rule"),
                start=float(d.get("from", 0.0)),
                end=float(d.get("to", 24.0)),
                value=float(d.get("value", 1.0)),
                outside=None if d.get("outside") is None else float(d["outside"]),
                weekdays=_flags(d.get("weekdays"), 7),
                months=_flags(d.get("months"), 12),
                days=_flags(d.get("days"), 31),
                dates=tuple((int(m), int(day)) for m, day in d.get("dates", [])),
                exclude=tuple((int(m), int(day)) for m, day in d.get("exclude", [])),
                profile=_points(d.get("profile", [])),
            )
            for d in data
        ]
    except (ValueError, TypeError, AttributeError):
        return []
