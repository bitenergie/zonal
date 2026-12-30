"""Read the design days of an EnergyPlus .ddy file (pure Python; only `add_to_model` needs a model).

OpenStudio's own reader takes files made for EnergyPlus 6 and older without a warning, but puts the values into wrong
fields: they had another order. Both orders are read here.
"""

from __future__ import annotations

import os
import re
from functools import lru_cache

_NEW = [
    "name",
    "month",
    "day",
    "dayType",
    "maxDryBulb",
    "range",
    "rangeType",
    "rangeSchedule",
    "humidityType",
    "wetBulb",
    "humiditySchedule",
    "humidityRatio",
    "enthalpy",
    "wetBulbRange",
    "pressure",
    "windSpeed",
    "windDirection",
    "rain",
    "snow",
    "dst",
    "solar",
    "beam",
    "diffuse",
    "taub",
    "taud",
    "clearness",
]
_OLD = [
    "name",
    "maxDryBulb",
    "range",
    "wetBulb",
    "pressure",
    "windSpeed",
    "windDirection",
    "clearness",
    "rain",
    "snow",
    "day",
    "month",
    "dayType",
    "dst",
    "humidityType",
]
# value -> setter of OpenStudio's DesignDay and the type it takes
_SETTERS = {
    "month": ("setMonth", int),
    "day": ("setDayOfMonth", int),
    "dayType": ("setDayType", str),
    "maxDryBulb": ("setMaximumDryBulbTemperature", float),
    "range": ("setDailyDryBulbTemperatureRange", float),
    "humidityType": ("setHumidityConditionType", str),
    "wetBulb": ("setWetBulbOrDewPointAtMaximumDryBulb", float),
    "humidityRatio": ("setHumidityRatioAtMaximumDryBulb", float),
    "enthalpy": ("setEnthalpyAtMaximumDryBulb", float),
    "wetBulbRange": ("setDailyWetBulbTemperatureRange", float),
    "pressure": ("setBarometricPressure", float),
    "windSpeed": ("setWindSpeed", float),
    "windDirection": ("setWindDirection", float),
    "rain": ("setRainIndicator", bool),
    "snow": ("setSnowIndicator", bool),
    "dst": ("setDaylightSavingTimeIndicator", bool),
    "solar": ("setSolarModelIndicator", str),
    "taub": ("setAshraeClearSkyOpticalDepthForBeamIrradiance", float),
    "taud": ("setAshraeClearSkyOpticalDepthForDiffuseIrradiance", float),
    "clearness": ("setSkyClearness", float),
}
_REQUIRED = ("month", "day", "dayType", "maxDryBulb", "pressure")
_USUAL = re.compile(r"Ann (Htg 99\.6% Condns DB|Clg 0?\.4% Condns )", re.IGNORECASE)


def _value(text: str, kind: type):
    """The text as int, float, bool or str."""
    if kind is bool:
        return text.lower() in ("yes", "1")
    return int(float(text)) if kind is int else kind(text)


def parse(text: str) -> list[dict]:
    """The usable design days of a .ddy file as ``{name of the value: value}``; empty values are left out."""
    days = []
    for block in re.sub(r"!.*", "", text).split(";"):
        parts = [p.strip() for p in block.split(",")]
        if parts[0].lower() != "sizingperiod:designday" or len(parts) < 5:
            continue
        parts = parts[1:]
        order = _NEW if parts[3].lower().endswith("day") else _OLD
        raw = {k: v for k, v in zip(order, parts) if v}
        try:
            day = {"name": raw["name"], **{k: _value(raw[k], t) for k, (_s, t) in _SETTERS.items() if k in raw}}
        except (KeyError, ValueError):
            continue
        if all(k in day for k in _REQUIRED):
            days.append(day)
    return days


@lru_cache(maxsize=8)
def _read(path: str, mtime: float) -> tuple[dict, ...]:
    """Cached `parse` of a file. `mtime` only invalidates the cache."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return tuple(parse(f.read()))
    except OSError:
        return ()


def read(path: str) -> tuple[dict, ...]:
    """The design days of a file, () if it cannot be read."""
    try:
        return _read(path, os.stat(path).st_mtime)
    except OSError:
        return ()


def chosen(days, everything: bool = False) -> list[dict]:
    """The days systems are usually sized with (heating 99.6 %, cooling 0.4 %), all if there are none of them."""
    usual = [d for d in days if _USUAL.search(d["name"])]
    return list(days) if everything or not usual else usual


def add_to_model(osm, model, days) -> list[str]:
    """Replace the design days of a model; returns ``day: value`` for each value OpenStudio refused."""
    for old in list(model.getDesignDays()):
        old.remove()
    refused = []
    for day in days:
        obj = osm.DesignDay(model)
        obj.setName(day["name"])
        obj.setDryBulbTemperatureRangeModifierType("DefaultMultipliers")
        for key, (setter, _type) in _SETTERS.items():
            if key in day and getattr(obj, setter)(day[key]) is False:
                refused.append(f"{day['name']}: {key}")
    return refused
