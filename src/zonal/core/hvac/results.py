"""Results of the systems: what EnergyPlus shall report, and its values for every node of a specification.

The names tie them together: an object is called like its node (`catalog.object_name`), and the compiler calls the
OpenStudio node behind it `<object> Outlet`. EnergyPlus writes names in capitals.
"""

from __future__ import annotations

import sqlite3
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np

from . import catalog as C
from .sockets import (
    AIR,
    DEMAND_WATER,
    DUCTS,
    OUTDOOR_AIR,
    RELIEF_AIR,
    SECOND_SUPPLY,
    SUPPLY,
    SUPPLY_WATER,
    THERMAL_ZONES,
    WATER,
    sockets,
)
from .spec import HvacSpec, NodeSpec
from .topology import analyse

FREQUENCIES = ("Hourly", "Daily", "Monthly")  # finest first
TEMPERATURE, FLOW = "System Node Temperature", "System Node Mass Flow Rate"  # of an OpenStudio node
RETURN = "Supply Inlet"  # end of the name of the node where the air of the rooms comes back to its loop
STILL = 1e-6  # kg/s; less is no flow, and the temperature of the node means nothing

HEATING, COOLING, ELECTRICITY = "Heating", "Cooling", "Electricity"
FUEL, REJECTED = "Fuel", "Rejected Heat"
_FUEL_FIELDS = ("fuelType", "heaterFuelType")


def _three(start: str, total: str = "Total ") -> dict[str, str]:
    """Heating, cooling and electricity of a unit."""
    return {
        f"{start} {total}Heating Rate": HEATING,
        f"{start} {total}Cooling Rate": COOLING,
        f"{start} Electricity Rate": ELECTRICITY,
    }


def _heat_pump(use: str) -> dict[str, str]:
    """A heat pump between two plant loops."""
    return {"Heat Pump Load Side Heat Transfer Rate": use, "Heat Pump Electricity Rate": ELECTRICITY}


_HEATING_COIL = {"Heating Coil Heating Rate": HEATING}
_COOLING_COIL = {"Cooling Coil Total Cooling Rate": COOLING}
_TOWER = {"Cooling Tower Heat Transfer Rate": REJECTED, "Cooling Tower Fan Electricity Rate": ELECTRICITY}
_RADIANT = {"Zone Radiant HVAC Heating Rate": HEATING, "Zone Radiant HVAC Cooling Rate": COOLING}

# Start of the type -> EnergyPlus output variable -> text; the first start that fits counts. `{fuel}` is the fuel of the
# node. Variables with the same text are added up. Types without an entry report nothing of their own.
VARIABLES: tuple[tuple[str, dict[str, str]], ...] = (
    (
        "PlantLoop",
        {
            "Plant Supply Side Outlet Temperature": "Supply Temp.",
            "Plant Supply Side Inlet Temperature": "Return Temp.",
            "Plant Supply Side Heating Demand Rate": HEATING,
            "Plant Supply Side Cooling Demand Rate": COOLING,
            "Plant Supply Side Unmet Demand Rate": "Unmet Load",
        },
    ),
    ("Pump", {"Pump Electricity Rate": ELECTRICITY}),
    ("HeaderedPumps", {"Pump Electricity Rate": ELECTRICITY}),
    ("Boiler", {"Boiler Heating Rate": HEATING, "Boiler {fuel} Rate": FUEL}),
    (
        "Chiller",
        {
            "Chiller Evaporator Cooling Rate": COOLING,
            "Chiller Electricity Rate": ELECTRICITY,
            "Chiller Condenser Heat Transfer Rate": REJECTED,
        },
    ),
    ("CoolingTower", _TOWER),
    ("FluidCooler", _TOWER),
    ("EvaporativeFluidCooler", _TOWER),
    ("DistrictHeatingWater", {"District Heating Water Rate": HEATING}),
    ("DistrictCooling", {"District Cooling Water Rate": COOLING}),
    ("HeatPumpPlantLoopEIRHeating", _heat_pump(HEATING)),
    ("HeatPumpPlantLoopEIRCooling", _heat_pump(COOLING)),
    ("HeatPumpWaterToWaterEquationFitHeating", _heat_pump(HEATING)),
    ("HeatPumpWaterToWaterEquationFitCooling", _heat_pump(COOLING)),
    ("HeatExchangerFluidToFluid", {"Fluid Heat Exchanger Heat Transfer Rate": "Heat Transfer"}),
    ("GroundHeatExchanger", {"Ground Heat Exchanger Heat Transfer Rate": "Heat Transfer"}),
    ("WaterHeater", {"Water Heater Heating Rate": HEATING, "Water Heater {fuel} Rate": FUEL}),
    ("WaterUseConnections", {"Water Use Connections Hot Water Mass Flow Rate": "Hot Water"}),
    ("FanZoneExhaust", {"Fan Electricity Rate": ELECTRICITY, "Fan Air Mass Flow Rate": "Exhaust Air"}),
    ("Fan", {"Fan Electricity Rate": ELECTRICITY}),
    ("CoilHeatingWaterBaseboard", {}),
    ("CoilHeatingLowTempRadiant", {}),
    ("CoilCoolingLowTempRadiant", {}),
    ("CoilCoolingWaterPanelRadiant", {}),
    ("CoilCoolingCooledBeam", {}),
    ("CoilHeatingWaterToAir", _HEATING_COIL | {"Heating Coil Electricity Rate": ELECTRICITY}),
    ("CoilHeatingWater", _HEATING_COIL),
    ("CoilHeatingDXVariableRefrigerantFlow", _HEATING_COIL),
    ("CoilHeatingGas", _HEATING_COIL | {"Heating Coil {fuel} Rate": FUEL}),
    ("CoilHeating", _HEATING_COIL | {"Heating Coil Electricity Rate": ELECTRICITY}),
    ("CoilCoolingWaterToAir", _COOLING_COIL | {"Cooling Coil Electricity Rate": ELECTRICITY}),
    ("CoilCoolingWater", _COOLING_COIL),
    ("CoilCoolingDXVariableRefrigerantFlow", _COOLING_COIL),
    ("CoilCooling", _COOLING_COIL | {"Cooling Coil Electricity Rate": ELECTRICITY}),
    ("HeatExchangerAirToAir", _three("Heat Exchanger")),
    ("EvaporativeCooler", {"Evaporative Cooler Electricity Rate": ELECTRICITY}),
    ("HumidifierSteamElectric", {"Humidifier Electricity Rate": ELECTRICITY}),
    ("HumidifierSteamGas", {"Humidifier NaturalGas Rate": FUEL}),
    ("AirLoopHVACUnitaryHeatPumpAirToAir", {}),  # only its parts report something
    ("AirLoopHVACUnitary", _three("Unitary System")),
    (
        "AirTerminal",
        {"Zone Air Terminal Sensible Heating Rate": HEATING, "Zone Air Terminal Sensible Cooling Rate": COOLING},
    ),
    (
        "ZoneHVACFourPipeFanCoil",
        {
            "Fan Coil Heating Rate": HEATING,
            "Fan Coil Total Cooling Rate": COOLING,
            "Fan Coil Fan Electricity Rate": ELECTRICITY,
        },
    ),
    ("ZoneHVACBaseboardConvectiveWater", {"Baseboard Total Heating Rate": HEATING}),
    ("ZoneHVACBaseboardRadiantConvectiveWater", {"Baseboard Total Heating Rate": HEATING}),
    ("ZoneHVACBaseboard", {"Baseboard Total Heating Rate": HEATING, "Baseboard Electricity Rate": ELECTRICITY}),
    ("ZoneHVACPackagedTerminalAirConditioner", _three("Zone Packaged Terminal Air Conditioner")),
    ("ZoneHVACPackagedTerminalHeatPump", _three("Zone Packaged Terminal Heat Pump")),
    ("ZoneHVACWaterToAirHeatPump", _three("Zone Water to Air Heat Pump")),
    (
        "ZoneHVACUnitHeater",
        {"Zone Unit Heater Heating Rate": HEATING, "Zone Unit Heater Fan Electricity Rate": ELECTRICITY},
    ),
    (
        "ZoneHVACUnitVentilator",
        {
            "Zone Unit Ventilator Heating Rate": HEATING,
            "Zone Unit Ventilator Total Cooling Rate": COOLING,
            "Zone Unit Ventilator Fan Electricity Rate": ELECTRICITY,
        },
    ),
    ("ZoneHVACEnergyRecoveryVentilator", _three("Zone Ventilator")),
    ("ZoneHVACCoolingPanel", {"Cooling Panel Total Cooling Rate": COOLING}),
    (
        "ZoneHVACHighTemperatureRadiant",
        {"Zone Radiant HVAC Heating Rate": HEATING, "Zone Radiant HVAC {fuel} Rate": FUEL},
    ),
    (
        "ZoneHVACLowTemperatureRadiantElectric",
        {"Zone Radiant HVAC Heating Rate": HEATING, "Zone Radiant HVAC Electricity Rate": ELECTRICITY},
    ),
    ("ZoneHVACLowTempRadiantConstFlow", _RADIANT | {"Zone Radiant HVAC Pump Electricity Rate": ELECTRICITY}),
    ("ZoneHVACLowTempRadiantVarFlow", _RADIANT),
    (
        "ZoneHVACDehumidifier",
        {
            "Zone Dehumidifier Electricity Rate": ELECTRICITY,
            "Zone Dehumidifier Removed Water Mass Flow Rate": "Removed Water",
        },
    ),
    (
        "AirConditionerVariableRefrigerantFlow",
        {
            "VRF Heat Pump Total Heating Rate": HEATING,
            "VRF Heat Pump Total Cooling Rate": COOLING,
            "VRF Heat Pump Heating {fuel} Rate": FUEL,
            "VRF Heat Pump Cooling {fuel} Rate": FUEL,
        },
    ),
    (
        "ZoneHVACTerminalUnitVariableRefrigerantFlow",
        {"Zone VRF Air Terminal Total Heating Rate": HEATING, "Zone VRF Air Terminal Total Cooling Rate": COOLING},
    ),
    (THERMAL_ZONES, {"Zone Mean Air Temperature": "Room Air"}),
)

_OUTLETS = {  # (role, key of the output) -> method that returns what follows the component
    (C.WATER_AIR, AIR): "airOutletModelObject",
    (C.WATER_AIR, WATER): "waterOutletModelObject",
    (C.WATER_WATER, SUPPLY_WATER): "supplyOutletModelObject",
    (C.WATER_WATER, DEMAND_WATER): "demandOutletModelObject",
    (C.AIR_AIR, OUTDOOR_AIR): "primaryAirOutletModelObject",
    (C.AIR_AIR, RELIEF_AIR): "secondaryAirOutletModelObject",
    (C.OUTDOOR_AIR, AIR): "mixedAirModelObject",
}
# OpenStudio puts a terminal into a distribution unit, which has the results
_UNITS_OF_AIR = ("ADU {}", "{} Air Distribution Unit")
_NO_OUTLET = {"", C.LOOP, C.PLENUM, C.SETPOINT, C.MANAGER, C.SCHEME}


# --- names


def outlets(hvac_type: str) -> dict[str, str]:
    """Streams that leave a component: key -> text, "" if there is only one."""
    t = C.types().get(hvac_type)
    if t is None or t.role in _NO_OUTLET:
        return {}
    found = {s.key: s.label for s in sockets(hvac_type).outputs if s.medium in (AIR, WATER)}
    if (t.role, next(iter(found), AIR)) not in _OUTLETS or len(found) < 2:
        return {next(iter(found), AIR): ""}  # one object with a socket for each use, or equipment in a zone
    return found


def outlet_name(name: str, stream: str) -> str:
    """Name of the OpenStudio node behind an object."""
    return " ".join(x for x in (name, stream, "Outlet") if x)


def outlet_node(hvac_type: str, key: str, obj):
    """The OpenStudio node behind an object, None if nothing is connected there."""
    method = _OUTLETS.get((C.types()[hvac_type].role, key), "outletModelObject")
    found = None
    for name in (method, "outletNode"):  # equipment in zones has only the second
        found = getattr(obj, name)() if hasattr(obj, name) else None
        if found is not None and hasattr(found, "is_initialized"):
            found = found.get() if found.is_initialized() else None
        if found is not None:
            break
    node = found.to_Node() if found is not None else None
    return node.get() if node is not None and node.is_initialized() else None


# --- what EnergyPlus shall report


def variables(node: NodeSpec) -> dict[str, str]:
    """Output variables of a node -> their texts."""
    found = next((v for start, v in VARIABLES if node.type.startswith(start)), {})
    t = C.types().get(node.type)
    fuel_field = next((f for key in _FUEL_FIELDS if t and (f := t.field(key))), None)
    fuel = node.fields.get(fuel_field.key, fuel_field.default) if fuel_field else ""
    text = lambda x: ELECTRICITY if x == FUEL and fuel == "Electricity" else x
    return {k.format(fuel=fuel): text(x) for k, x in found.items()}


def request(openstudio, model, spec: HvacSpec, nodes: Iterable[str], frequency: str):
    """Let EnergyPlus report the variables of all components, and temperature and flow at the named nodes.

    A variable the model asks for already with this frequency is not asked for twice, which EnergyPlus would report.
    """
    pairs = {(name, "*"): None for n in spec.nodes for name in variables(n)}
    pairs |= {(name, node): None for node in nodes for name in (TEMPERATURE, FLOW)}
    known = {
        (v.variableName(), v.keyValue()) for v in model.getOutputVariables() if v.reportingFrequency() == frequency
    }
    for name, key in pairs.keys() - known:
        if (name, "*") not in known:
            variable = openstudio.model.OutputVariable(name, model)
            variable.setKeyValue(key)
            variable.setReportingFrequency(frequency)


# --- reading them


@dataclass(frozen=True)
class Size:
    """A value EnergyPlus found for an autosized field."""

    text: str
    value: float
    unit: str


@dataclass
class Results:
    """All results of the systems in one `eplusout.sql`.

    Attributes:
        path: The file.
        frequency: One of `FREQUENCIES`.
        times: (month, day, hour, minute) at the end of every interval.
        hours: Length of every interval.
        series: (variable, key in capitals) -> (values, unit).
        sizes: Name of an object in capitals -> its sizes.
    """

    path: str
    frequency: str = ""
    times: list[tuple[int, int, int, int]] = field(default_factory=list)
    hours: np.ndarray = field(default_factory=lambda: np.zeros(0))
    series: dict[tuple[str, str], tuple[np.ndarray, str]] = field(default_factory=dict)
    sizes: dict[str, list[Size]] = field(default_factory=dict)

    def get(self, variable: str, key: str) -> np.ndarray | None:
        """Values of one variable, None if they were not reported."""
        found = self.series.get((variable, key.upper()))
        return found[0] if found else None


def all_variables() -> set[str]:
    """Every variable a node can have."""
    fuels = {c for t in C.types().values() for key in _FUEL_FIELDS if (f := t.field(key)) for c in f.choices}
    names = {name for _start, found in VARIABLES for name in found}
    return {TEMPERATURE, FLOW} | {name.format(fuel=fuel) for name in names for fuel in fuels}


def read(path: str) -> Results:
    """Read the results of the systems with SQLite itself: OpenStudio needs seconds for a building of some size.

    Raises:
        ValueError: The file is no result of EnergyPlus.
    """
    if not Path(path).is_file():
        raise ValueError(f"File not found: {path}")
    db = sqlite3.connect(path)
    try:
        return _read(db, path)
    except sqlite3.Error as e:
        raise ValueError(f"Could not read the SQL file: {e}") from e
    finally:
        db.close()


def _read(db, path: str) -> Results:
    out = Results(path)
    sizes = "SELECT CompName, Description, Value, Units FROM ComponentSizes WHERE Description LIKE 'Design %'"
    for name, text, value, unit in db.execute(sizes):
        if name and value is not None:
            size = Size(text.removeprefix("Design Size ").removeprefix("Design "), value, unit or "")
            out.sizes.setdefault(name.upper(), []).append(size)
    wanted = all_variables()
    rows = db.execute(
        "SELECT ReportDataDictionaryIndex, Name, KeyValue, Units, ReportingFrequency FROM ReportDataDictionary "
        "WHERE IsMeter = 0"
    )
    rows = [r for r in rows if r[1] in wanted and r[4] in FREQUENCIES and r[2]]
    if not rows:
        return out
    count = Counter(r[4] for r in rows)
    out.frequency = max(FREQUENCIES, key=lambda f: count[f])  # the finest of equal ones
    rows = sorted(r for r in rows if r[4] == out.frequency)
    # The run period; design days only if nothing else was simulated
    period = db.execute(
        "SELECT EnvironmentPeriodIndex FROM EnvironmentPeriods WHERE EnvironmentPeriodIndex IN "
        "(SELECT DISTINCT EnvironmentPeriodIndex FROM Time) "
        "ORDER BY EnvironmentType != 3, EnvironmentPeriodIndex LIMIT 1"
    ).fetchone()
    times = {
        t[0]: t[1:]
        for t in db.execute(
            "SELECT TimeIndex, Month, Day, Hour, Minute, Interval FROM Time "
            "WHERE EnvironmentPeriodIndex = ? AND COALESCE(WarmupFlag, 0) = 0",
            period or (0,),
        )
    }
    if not times:
        return out
    ids = np.array([r[0] for r in rows])
    data = np.fromiter(
        db.execute(
            "SELECT TimeIndex, ReportDataDictionaryIndex, Value FROM ReportData WHERE TimeIndex BETWEEN ? AND ? "
            f"AND ReportDataDictionaryIndex IN ({','.join(map(str, ids.tolist()))})",
            (min(times), max(times)),
        ),
        dtype=[("time", "i8"), ("row", "i8"), ("value", "f8")],
    )
    data = data[np.isin(data["time"], np.fromiter(times, "i8", len(times)))]
    steps, at = np.unique(data["time"], return_inverse=True)
    table = np.full((len(rows), len(steps)), np.nan, "f4")
    table[np.searchsorted(ids, data["row"]), at] = data["value"]
    out.times = [tuple(v or 0 for v in times[t][:4]) for t in steps.tolist()]
    out.hours = np.array([(times[t][4] or 0) / 60 for t in steps.tolist()])
    twice = Counter((r[1], r[2].upper()) for r in rows)
    for (_id, name, key, unit, _frequency), values in zip(rows, table, strict=True):
        if twice[name, key.upper()] == 1:  # else two objects have the name, and nobody knows whose values they are
            out.series[name, key.upper()] = (values, unit)
    return out


# --- values of the nodes


@dataclass(frozen=True)
class Row:
    """One line of a node.

    Attributes:
        text: What it is; not translated.
        unit: Unit of the values.
        values: Zone of the copy, or None -> values.
        flow: Mass flow in kg/s of the same copies, if the values are temperatures of a stream.
    """

    text: str
    unit: str
    values: dict[str | None, np.ndarray]
    flow: dict[str | None, np.ndarray] = field(default_factory=dict)

    def only(self, zone: str | None) -> Row:
        """The same for one copy."""
        pick = lambda x: {zone: x[zone]} if zone in x else {}
        return replace(self, values=pick(self.values), flow=pick(self.flow))


@dataclass(frozen=True)
class NodeResults:
    """Lines and sizes of a node; `twice` if another node has the same name, so that they cannot be told apart."""

    rows: tuple[Row, ...] = ()
    sizes: dict[str | None, list[Size]] = field(default_factory=dict)
    twice: bool = False


def of_nodes(results: Results, spec: HvacSpec) -> dict[str, NodeResults]:
    """The results of every node that has some, by uid."""
    topology = analyse(spec)
    nodes = {n.uid: n for n in spec.nodes}
    copies = {}
    for n in spec.nodes:
        if n.type == THERMAL_ZONES:
            copies[n.uid] = {zone: zone for zone in n.zones}
        elif outlets(n.type) or variables(n) or n.type == "AirLoopHVAC":
            zones = topology.served_zones(n.uid)
            if not zones and C.types()[n.type].role in (C.TERMINAL, C.ZONE_EQUIPMENT):
                continue
            copies[n.uid] = {zone: C.object_name(n, zone) for zone in zones or (None,)}
    used = Counter(
        name.upper() for uid, names in copies.items() if nodes[uid].type != THERMAL_ZONES for name in names.values()
    )
    out, streams = {}, {}
    for uid, names in copies.items():
        node = nodes[uid]
        if node.type != THERMAL_ZONES and any(used[name.upper()] > 1 for name in names.values()):
            out[uid] = NodeResults(twice=True)
            continue
        streams[uid] = [
            row
            for stream in outlets(node.type).values()
            if (row := _stream(results, stream or "Outlet", {z: outlet_name(n, stream) for z, n in names.items()}))
        ]
        sizes = {zone: found for zone, name in names.items() if (found := results.sizes.get(name.upper()))}
        out[uid] = NodeResults((*streams[uid], *_own(results, node, names)), sizes)
    for loop in topology.loops:
        if loop.type == "AirLoopHVAC" and not out[loop.uid].twice:
            ends = {"Supply Air": loop.supply.nodes}
            if loop.dual_duct:
                texts = (DUCTS[SUPPLY], DUCTS[SECOND_SUPPLY])
                ends = {t: (*loop.supply.before, *b) for t, b in zip(texts, loop.supply.branches, strict=False)}
            rows = []
            for text, chain in ends.items():
                last = next((u for u in reversed(chain) if streams.get(u)), None)
                rows += [replace(streams[last][0], text=text)] if last else []
            back = _stream(results, "Return Air", {None: f"{copies[loop.uid][None]} {RETURN}"})
            rows += [back] if back else []
            out[loop.uid] = replace(out[loop.uid], rows=(*rows, *out[loop.uid].rows))
    return {uid: x for uid, x in out.items() if x.rows or x.sizes or x.twice}


def _stream(results: Results, text: str, names: dict[str | None, str]) -> Row | None:
    """Temperature and flow behind a component."""
    get = lambda variable: {z: v for z, n in names.items() if (v := results.get(variable, n)) is not None}
    values = get(TEMPERATURE)
    return Row(text, "C", values, get(FLOW)) if values else None


def _own(results: Results, node: NodeSpec, names: dict[str | None, str]) -> list[Row]:
    """What EnergyPlus reports for the component itself."""
    rows: dict[str, Row] = {}
    for variable, text in variables(node).items():
        forms = _UNITS_OF_AIR if node.type.startswith("AirTerminal") else ("{}",)
        keys = {
            z: next((k for f in forms if (variable, k := f.format(n).upper()) in results.series), "")
            for z, n in names.items()
        }
        found = {z: v for z, key in keys.items() if (v := results.get(variable, key)) is not None}
        if not found:
            continue
        unit = next(results.series[variable, keys[z]][1] for z in found)
        if text in rows:
            found = {z: v + rows[text].values.get(z, 0) for z, v in found.items()}
        rows[text] = Row(text, unit, found)
    if node.type == "PlantLoop":  # most loops only heat or only cool, and all loads are met
        return [r for r in rows.values() if r.unit != "W" or any(v.any() for v in r.values.values())]
    return list(rows.values())


# --- as text

_SCALES = {"W": ((1e6, "MW"), (1e3, "kW")), "kWh": ((1e3, "MWh"),)}
_UNITS = {"C": "°C", "m3/s": "m³/s", "m3/s-m2": "m³/s·m²"}


def number(value: float, unit: str) -> str:
    """A value with its unit, three digits and the prefix that suits it."""
    for factor, name in _SCALES.get(unit, ()):
        if abs(value) >= factor:
            value, unit = value / factor, name
            break
    if unit == "m3/s" and 0 < abs(value) < 0.01:
        value, unit = value * 1000, "l/s"
    if unit == "C":
        text = f"{value:.1f}"
    elif abs(value) >= 100:
        text = f"{value:.0f}"
    else:
        text = f"{value:.3g}" if abs(value) >= 1e-3 or not value else f"{value:.2g}"
    return f"{text} {_UNITS.get(unit, unit)}".rstrip()


def _span(values: np.ndarray, unit: str) -> str:
    """Lowest and highest value."""
    low, high = (number(float(f(values)), unit) for f in (np.nanmin, np.nanmax))
    return low if low == high else f"{low.partition(' ')[0]} … {high}"


def _total(copies: dict) -> np.ndarray:
    """Sum of all copies."""
    return np.nansum(list(copies.values()), axis=0)


def _split(row: Row, pick) -> tuple[np.ndarray, np.ndarray | None]:
    """The chosen values of all copies, without those of a stream that stands still, and their flow."""
    values = np.stack([pick(v) for v in row.values.values()])
    if not row.flow:
        return values, None
    flow = np.stack([pick(row.flow.get(z, np.zeros_like(v))) for z, v in row.values.items()])
    return np.where(flow > STILL, values, np.nan), np.nansum(flow, axis=0)


def at_time(row: Row, i: int, translate: Callable[[str], str] = str) -> str:
    """The values of one interval; several copies are added up, temperatures give a range."""
    if row.unit != "C":
        return number(float(_total({z: v[i] for z, v in row.values.items()})), row.unit)
    values, flow = _split(row, lambda v: v[i : i + 1])
    if np.isnan(values).all():
        return translate("Off")
    text = _span(values, "C")
    return text if flow is None else f"{text}, {number(float(flow[0]), 'kg/s')}"


def over_period(row: Row, hours: np.ndarray, translate: Callable[[str], str] = str) -> list[tuple[str, str]]:
    """Lines (name, value) for all intervals together.

    Temperatures give their range while there is flow, and the highest flow; all else its highest value, and power also
    the energy.
    """
    name, most = translate(row.text), translate("max.")
    if row.unit != "C":
        total = _total(row.values)
        text = f"{most} {number(float(total.max()), row.unit)}"
        if row.unit == "W":
            text += f", {number(float((total * hours).sum()) / 1000, 'kWh')}"
        return [(name, text)]
    values, flow = _split(row, lambda v: v)
    if np.isnan(values).all():
        return [(name, translate("Off"))]
    lines = [(name, _span(values, "C"))]
    if flow is not None:
        lines.append((translate("Flow Rate"), f"{most} {number(float(flow.max()), 'kg/s')}"))
    return lines


def texts() -> set[str]:
    """Everything the user interface translates."""
    return {x for _start, found in VARIABLES for x in found.values()} | {
        "Outlet",
        "Supply Air",
        "Return Air",
        "Flow Rate",
        "Off",
        "max.",
    }
