"""Find the loops in a specification and check them.

`analyse` turns nodes and links into loops with a supply and a demand side, each of the form

    before -> branches in parallel -> after

and lists everything OpenStudio or EnergyPlus would not accept. It never raises because of what the user drew.
Components are listed in flow direction, setpoint managers at their place between them.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from itertools import pairwise, takewhile
from math import ceil

from . import catalog as C
from .overrides import (
    CONDENSER,
    MASTER_CONTROL,
    OUTDOOR_AIR_TERMINAL,
    RADIANT_SURFACES,
    UNIT_VENTILATOR,
    VENTILATOR,
)
from .sockets import (
    AIR,
    CONTROLS,
    DEMAND,
    DEMAND_WATER,
    DUCTS,
    INDOOR_UNIT,
    MIXER,
    NIGHT_CYCLE,
    OUTDOOR_AIR,
    PART,
    REFRIGERANT,
    RELIEF_AIR,
    RETURN_PLENUM,
    SECOND_SUPPLY,
    SUPPLY,
    SUPPLY_PLENUM,
    SUPPLY_WATER,
    THERMAL_ZONES,
    ZONES,
    sockets,
)
from .spec import AUTOSIZE, CurveSpec, HvacSpec, NodeSpec

ERROR, WARNING = "error", "warning"
NIGHT_FIELD = "nightCycleControlType"  # of an air loop, does the same as the node Night Cycle
# Unitary system -> field with the zone whose thermostat controls it
CONTROL_ZONE = {
    "AirLoopHVACUnitarySystem": "controllingZoneorThermostatLocation",
    "AirLoopHVACUnitaryHeatPumpAirToAir": "controllingZone",
}
# Unitary system -> kinds of fans that can stop between two heating or cooling cycles; the others need a schedule
CYCLING_FANS = {
    "AirLoopHVACUnitarySystem": ("FanOnOff", "FanSystemModel"),
    "AirLoopHVACUnitaryHeatPumpAirToAir": ("FanOnOff",),
}
FAN_SCHEDULE = "supplyAirFanOperatingModeSchedule"
# EnergyPlus stops at these with a constant volume fan whose schedule is ever outside 0 < value <= 1
CONTINUOUS_FAN = (
    "ZoneHVACTerminalUnitVariableRefrigerantFlow",
    UNIT_VENTILATOR,
    "ZoneHVACPackagedTerminalAirConditioner",
    "ZoneHVACPackagedTerminalHeatPump",
    "AirLoopHVACUnitarySystem",
)
DEHUMIDIFIER = "ZoneHVACDehumidifierDX"
CONSTANT_FLOW_COILS = ("CoilHeatingLowTempRadiantConstFlow", "CoilCoolingLowTempRadiantConstFlow")
# Schedules every model has -> their lowest and highest value
BUILT_IN_RANGES = {
    "Always On Discrete": (1.0, 1.0),
    "Always Off Discrete": (0.0, 0.0),
    "Always On Continuous": (1.0, 1.0),
}
MASTER_ZONE = "zoneforMasterThermostatLocation"  # of an outdoor unit
# Fields an outdoor unit needs for some choices: (field, choice, needed field)
UNIT_NEEDS = (
    (MASTER_CONTROL, "MasterThermostatPriority", MASTER_ZONE),
    ("defrostStrategy", "ReverseCycle", "defrostEnergyInputRatioModifierFunctionofTemperatureCurve"),
)
PART_LOAD = "minimumHeatPumpPartLoadRatio"
PART_LOAD_CURVES = (  # EnergyPlus stops if they begin above that ratio
    "coolingEnergyInputRatioModifierFunctionofLowPartLoadRatioCurve",
    "heatingEnergyInputRatioModifierFunctionofLowPartLoadRatioCurve",
)
# Choice of a radiant system -> types of the surfaces it works on
SURFACE_TYPES = {
    "Ceilings": ("RoofCeiling",),
    "Floors": ("Floor",),
    "CeilingsAndFloors": ("RoofCeiling", "Floor"),
    "AllSurfaces": ("RoofCeiling", "Floor", "Wall"),
}
RADIANT_PUMP = "ratedPowerConsumption"
HEATING_FLOW = "centralHeatingMaximumSystemAirFlowRatio"  # made for VAV systems, 0.3 by default
HOT_DUCT = "centralHeatingDesignSupplyAirTemperature"  # OpenStudio starts with 16.7 °C, made for reheat
HOT_ENOUGH = 25.0  # °C
IDLE = ("Pump", "HeaderedPump", "Pipe", MIXER)  # on the supply side of a plant, but no equipment
ZONES_NAMED = 3  # an issue about more zones only counts the others

# Equipment that tells what a plant loop is for -> loop type of its sizing object
LOOP_TYPES = {
    "Boiler": "Heating",
    "DistrictHeating": "Heating",
    "Chiller": "Cooling",
    "DistrictCooling": "Cooling",
    "CoolingTower": "Condenser",
    "FluidCooler": "Condenser",
    "EvaporativeFluidCooler": "Condenser",
    "HeatPumpPlantLoopEIRHeating": "Heating",
    "HeatPumpPlantLoopEIRCooling": "Cooling",
    "HeatPumpWaterToWaterEquationFitHeating": "Heating",
    "HeatPumpWaterToWaterEquationFitCooling": "Cooling",
    "WaterHeater": "Heating",
}
# Equipment between two loops; without the second one a chiller or heat pump works with outdoor air instead
NEEDS_DEMAND = ("HeatExchangerFluidToFluid", "HeatPumpWaterToWater")
MIXED_AIR = "SetpointManagerMixedAir"
VENTILATOR_FLOWS = ("supplyAirFlowRate", "exhaustAirFlowRate")
VENTILATOR_RATES = ("ventilationRateperUnitFloorArea", "ventilationRateperOccupant")
VENTILATOR_HUMIDITY = f"{VENTILATOR}Controller.highHumidityControlFlag"
PART_FLOWS = ("nominalSupplyAirFlowRate", "maximumFlowRate", "designMaximumAirFlowRate")
MIXED_TEMPERATURE = "maximumOutdoorAirFractionorTemperatureSchedule"  # of a unit ventilator
# (type, field of a curve) -> field without which OpenStudio leaves the curve out of the EnergyPlus file, usual choice
CURVE_CHOICES = {
    ("BoilerHotWater", "normalizedBoilerEfficiencyCurve"): (
        "efficiencyCurveTemperatureEvaluationVariable",
        "LeavingBoiler",
    )
}

# code -> (severity, English text). {0}, {1}: names of the nodes; {all}: all of them; the rest: `Issue.values`
ISSUES = {
    "UNKNOWN_TYPE": (ERROR, "{0}: this version of Zonal does not know {type}"),
    "INVALID_LINK": (ERROR, "Link that is not possible: {all}"),
    "WRONG_MEDIUM": (ERROR, "Link from {source} to {target}: {all}"),
    "RING": (ERROR, "Linked in a circle: {all}"),
    "NOT_IN_LOOP": (ERROR, "{0}: the output '{socket}' leads to no loop or equipment"),
    "UNUSED_ZONES": (WARNING, "{0}: linked to nothing"),
    "TWO_USES": (ERROR, "{0}: used in several places at once"),
    "WRONG_SIDE": (ERROR, "{0}: cannot be on this side of {1}"),
    "TWO_SPLITTERS": (ERROR, "{0}: the {side} side splits or joins more than once"),
    "NO_PUMP": (ERROR, "{0}: has no pump"),
    "NO_FAN": (ERROR, "{0}: has no fan"),
    "NO_SUPPLY": (ERROR, "{0}: has no equipment on the supply side"),
    "NO_DEMAND": (ERROR, "{0}: nothing is linked to the demand side"),
    "NO_SETPOINT": (ERROR, "{0}: has no setpoint manager at the end of the supply side"),
    "EMPTY_DUCT": (ERROR, "{0}: nothing is linked to '{socket}'"),
    "DUCT_SETPOINT": (ERROR, "{0}: has no setpoint manager at the end of '{socket}'"),
    "DUCTS_SWAPPED": (WARNING, "{0}: {1} heats the cold duct and {2} cools the hot one"),
    "HOT_DUCT": (WARNING, "{0}: '{field}' is too low for a hot duct"),
    "UNIT_IN_DUCT": (ERROR, "{0}: does not work in an air loop with two ducts"),
    "OUTDOOR_AIR_IN_DUCT": (ERROR, "{0}: has to be in front of the place where the two ducts split"),
    "WRONG_TERMINAL": (ERROR, "{0}: does not fit {1}, which has {count} supply duct(s)"),
    "PLENUM_ZONES": (ERROR, "{0}: is one thermal zone, but {count} are linked"),
    "PLENUM_CONDITIONED": (ERROR, "{0}: its zone has equipment of its own ({1}): {zone}"),
    "DOUBLE_SETPOINT": (ERROR, "{all}: two setpoint managers for {controlVariable} at the same place"),
    "SETPOINT_BEHIND_GROUND": (
        WARNING,
        "{0}: put it behind the mixer; right behind {1} EnergyPlus can switch that off and the loop overheats",
    ),
    "MIXED_AIR_AT_END": (ERROR, "{0}: belongs between the components, it follows the setpoint at the end of {1}"),
    "NO_HUMIDITY_SETPOINT": (ERROR, "{0}: needs a setpoint manager for the minimum humidity ratio right behind it"),
    "NO_HUMIDISTAT": (ERROR, "{0}: no zone of {1} has a humidistat"),
    "MISSING_VALUE": (ERROR, "{0}: '{field}' is empty"),
    "UNKNOWN_CURVE": (ERROR, "{0}: there is no performance curve '{curve}' for '{field}'"),
    "WRONG_CURVE": (ERROR, "{0}: '{field}' does not take the curve '{curve}' ({kind})"),
    "CURVE_LIMITS": (ERROR, "{0}: a minimum of the curve '{curve}' is above its maximum"),
    "CURVE_NOT_USED": (WARNING, "{0}: OpenStudio ignores the curve '{curve}' as long as '{field}' is empty"),
    "WRONG_LOOP_TYPE": (WARNING, "{0}: is sized for {loopType}, but has {1}"),
    "EMPTY_PART": (ERROR, "{0}: link a coil to '{slot}', it needs a water loop"),
    "NO_COIL": (ERROR, "{0}: has neither a cooling nor a heating coil"),
    "FAN_CANNOT_CYCLE": (ERROR, "{0}: '{field}' is empty, but {1} cannot switch on and off with the coils"),
    "FAN_SWITCHES_OFF": (
        ERROR,
        "{0}: with a constant volume fan the values of '{schedule}' have to be above 0 and at most 1 ('{field}')",
    ),
    "HIGH_BELOW_LOW": (ERROR, "{0}: '{field}' is below '{other}'"),
    "NO_OUTDOOR_UNIT": (ERROR, "{0}: is linked to no outdoor unit"),
    "NO_INDOOR_UNIT": (ERROR, "{0}: is linked to no indoor unit"),
    "MASTER_ZONE": (ERROR, "{0}: has no indoor unit in the zone of the master thermostat: {zone}"),
    "PART_LOAD": (ERROR, "{0}: '{field}' is below {limit}, where the '{curve}' begins"),
    "WATER_COOLED": (WARNING, "{0}: is cooled by the water of {1}, '{field}' has no effect"),
    "HEATING_FLOW": (WARNING, "{0}: set '{field}' to 1, else EnergyPlus may not find a size for the water coil in {1}"),
    "NO_HEAT_SOURCE": (ERROR, "{0}: '{surfaces}' without a heat source in their construction: {zone}"),
    "HEATED_TWICE": (ERROR, "{0}: {1} works on the same surfaces: {zone}"),
    "FLOWS_TOGETHER": (ERROR, "{0}: autosize both '{field}' and '{other}' or none of them"),
    "PART_NOT_AUTOSIZED": (ERROR, "{0}: is autosized, so '{field}' of {1} has to be autosized too"),
    "NO_FLOW_RATE": (ERROR, "{0}: cannot be sized, '{field}' and '{other}' are both 0"),
    "ZONE_HUMIDISTAT": (ERROR, "{0}: '{field}' needs a humidistat in {zone}"),
    "DEHUMIDIFIER_OFF": (WARNING, "{0}: never runs without a humidistat in {zone}"),
    "PUMP_POWER": (ERROR, "{0}: '{field}' must be at least {limit} W for this flow and pump head"),
    "WRONG_PART": (ERROR, "{0}: {1} does not fit into '{slot}'"),
    "PART_IN_SERIES": (ERROR, "{0}: exists once per zone, so it needs a branch of its own on {1}"),
    "WRONG_CONTROL": (ERROR, "{0}: does not work with {1}"),
    "TWO_NIGHT_CYCLES": (ERROR, "{all}: only one of them can control the operation at night"),
    "TWO_SCHEMES": (ERROR, "{all}: a loop can only have one of them"),
    "EMPTY_SCHEME": (ERROR, "{0}: no equipment in any range"),
    "SCHEME_EQUIPMENT": (ERROR, "{0}: {count} component(s) in the ranges are not on the supply side of {1}"),
    "SCHEME_LIMITS": (ERROR, "{0}: the limits of the ranges must rise and lie between {low} and {high} {unit}"),
    "NOT_IN_SCHEME": (WARNING, "{0}: never runs, no operation scheme of {1} contains it"),
    "NIGHT_CYCLE_OFF": (WARNING, "{0}: does nothing, its control type is 'StayOff'"),
    "WRONG_CONTROL_ZONE": (ERROR, "{0}: {1} does not serve the control zone {zone}"),
    "NO_ZONES": (ERROR, "{0}: serves no thermal zone"),
    "ZONE_TWICE": (ERROR, "{all}: served twice: {zone}"),
    "UNKNOWN_ZONE": (WARNING, "{0}: unknown thermal zone: {zone}"),
    "NO_THERMOSTAT": (WARNING, "{all}: no thermostat in {zone}"),
    "NO_DESIGN_DAYS": (ERROR, "HVAC: there are no design days, EnergyPlus cannot size the systems"),
}


@dataclass(frozen=True)
class Issue:
    """One problem.

    Attributes:
        code: Key of `ISSUES`.
        uids: Nodes to mark, the main one first.
        values: Details for the text.
    """

    code: str
    uids: tuple[str, ...] = ()
    values: dict = field(default_factory=dict)

    @property
    def severity(self) -> str:
        """`ERROR` or `WARNING`."""
        return ISSUES[self.code][0]


def message(issue: Issue, name: Callable[[str], str], translate: Callable[[str], str] = str) -> str:
    """Text of a problem; `name` gives the name of a node, `translate` the text in another language."""
    names = [name(uid) for uid in issue.uids]
    return translate(ISSUES[issue.code][1]).format(*names, all=", ".join(names), **issue.values)


@dataclass(frozen=True)
class Side:
    """Supply or demand side of a loop, as node uids in flow direction.

    An empty branch is a direct link from the splitter to the mixer: a bypass. The demand side of an air loop has its
    supply plenums before the terminals and its return plenums after them, see `Topology.plenums`.
    """

    before: tuple[str, ...] = ()
    branches: tuple[tuple[str, ...], ...] = ()
    after: tuple[str, ...] = ()

    @property
    def nodes(self) -> tuple[str, ...]:
        """All nodes of the side."""
        return (*self.before, *(uid for b in self.branches for uid in b), *self.after)


@dataclass(frozen=True)
class Loop:
    """An air or plant loop."""

    uid: str
    type: str
    supply: Side
    demand: Side
    dual_duct: bool = False  # the two branches of the supply side end in a hot and a cold duct


@dataclass(frozen=True)
class Streams:
    """Components in the outdoor and the relief air stream of an outdoor air system, in flow direction."""

    outdoor: tuple[str, ...] = ()
    relief: tuple[str, ...] = ()


@dataclass(frozen=True)
class Facts:
    """What the checks need to know about the building; None = unknown, not checked."""

    thermostats: frozenset[str] | None = None  # names of the zones that have one
    design_days: bool | None = None
    zones: frozenset[str] | None = None  # names of all zones and of the spaces
    humidistats: frozenset[str] | None = None  # names of the zones that have one
    # Name of a zone or space -> (surface type, slab) of all its surfaces with a heat source. The two sides of a slab
    # between rooms are the same slab. Names that are missing are unknown.
    heated: dict[str, tuple[tuple[str, str], ...]] | None = None
    # Name of a schedule -> lowest and highest value of all its days, also of days it does not use: EnergyPlus takes
    # them for design days and special days. Names that are missing are unknown.
    schedules: dict[str, tuple[float, float]] = field(default_factory=dict)


@dataclass
class Topology:
    """Result of `analyse`.

    Attributes:
        loops: Plant loops first, then air loops: air loops need the plants for their coils.
        outdoor: Outdoor air system -> its streams.
        zones: Terminal or zone equipment -> names of the zones it serves. A radiant system serves only those where it
            finds a surface.
        parts: Terminal, zone equipment or unitary system -> slot -> linked component. Missing slots get their
            default, unless they are optional.
        hosts: Built-in component -> node it is built into.
        controls: Loop -> its availability managers and operation schemes, by priority.
        control_zones: Night cycle manager -> names of its control zones.
        indoor: Outdoor unit -> its indoor units.
        plenums: Air terminal -> its supply and its return plenum, None without one.
        plenum_zones: Plenum -> name of its zone.
        unit_zones: Unitary system without a controlling zone -> the only zone its loop serves.
        issues: Problems in the order they were found.
    """

    loops: list[Loop] = field(default_factory=list)
    outdoor: dict[str, Streams] = field(default_factory=dict)
    zones: dict[str, tuple[str, ...]] = field(default_factory=dict)
    parts: dict[str, dict[str, str]] = field(default_factory=dict)
    hosts: dict[str, str] = field(default_factory=dict)
    controls: dict[str, tuple[str, ...]] = field(default_factory=dict)
    control_zones: dict[str, tuple[str, ...]] = field(default_factory=dict)
    indoor: dict[str, tuple[str, ...]] = field(default_factory=dict)
    unit_zones: dict[str, str] = field(default_factory=dict)
    plenums: dict[str, tuple[str | None, str | None]] = field(default_factory=dict)
    plenum_zones: dict[str, str] = field(default_factory=dict)
    issues: list[Issue] = field(default_factory=list)

    @property
    def errors(self) -> list[Issue]:
        """The problems that prevent a correct model."""
        return [i for i in self.issues if i.severity == ERROR]

    def served_zones(self, uid: str) -> tuple[str, ...]:
        """Zones a node is copied for: its own or, for a built-in part, those of its host. Empty = exists once."""
        return self.zones.get(self.hosts.get(uid, uid), ())


def has_hot_duct(terminals) -> bool:
    """Whether the first duct of an air loop with these types of terminals is a hot one, not outdoor air."""
    return OUTDOOR_AIR_TERMINAL not in terminals


def scheme_slot(hvac_type: str) -> str:
    """Which of the three places for operation schemes of a plant loop a type takes."""
    return hvac_type.removeprefix("PlantEquipmentOperation") if hvac_type.endswith("Load") else "Primary"


def limits_crossed(t: C.HvacType, curve: CurveSpec) -> bool:
    """Whether a minimum of a curve of type `t` is above its maximum.

    EnergyPlus stops at those of the inputs and calculates nonsense with those of the result.
    """

    def value(f):
        return curve.values.get(f.key, None if f.auto else f.default_value)

    for f in t.fields:
        if f.key.startswith("minimum"):
            low, high = value(f), value(t.field("maximum" + f.key.removeprefix("minimum")))
            if low is not None and high is not None and low > high:
                return True
    return False


def analyse(spec: HvacSpec, facts: Facts | None = None) -> Topology:
    """Find loops, streams, zones and parts of a specification and check them."""
    return _Analysis(spec, facts or Facts()).run()


class _Analysis:
    """State of one `analyse` call. A stream element is a pair (node uid, socket key)."""

    def __init__(self, spec: HvacSpec, facts: Facts):
        self.facts = facts
        self.curves = {c.name: c for c in spec.curves}
        self.out = Topology()
        self.nodes: dict[str, NodeSpec] = {}
        self.sources = defaultdict(list)  # (target, input) -> [(source, output)], top first
        self.uses = defaultdict(list)  # element -> loops or systems it is in
        for n in spec.nodes:
            if sockets(n.type) is None:
                self.issue("UNKNOWN_TYPE", n.uid, type=n.type)
            else:
                self.nodes[n.uid] = n
        self.read_links(spec)

    def run(self) -> Topology:
        """All steps; the later ones use what the earlier ones found."""
        self.cut_rings()
        for uid, n in self.nodes.items():
            if self.role(uid) in (C.TERMINAL, C.ZONE_EQUIPMENT):
                self.read_host(uid, n)
            if self.role(uid) in (C.TERMINAL, C.ZONE_EQUIPMENT, C.UNITARY):
                self.read_parts(uid, n)
            if self.role(uid) == C.PLENUM:
                self.read_plenum(uid)
        self.check_radiant()
        loops = [uid for uid in self.nodes if self.role(uid) == C.LOOP]
        for uid in sorted(loops, key=lambda u: self.nodes[u].type == "AirLoopHVAC"):
            air = self.nodes[uid].type == "AirLoopHVAC"
            dual = bool(air and self.sources.get((uid, SECOND_SUPPLY)))
            supply = self.ducts(uid) if dual else self.side(uid, SUPPLY)
            demand = self.air_demand(uid) if air else self.side(uid, DEMAND)
            self.out.loops.append(Loop(uid, self.nodes[uid].type, supply, demand, dual))
        for uid in self.nodes:
            if self.role(uid) == C.OUTDOOR_AIR:
                self.read_streams(uid)
        for loop in self.out.loops:
            self.check_loop(loop)
            self.check_ducts(loop)
            self.check_controls(loop)
            self.check_units(loop)
        self.check_outdoor_units()
        self.check_uses()
        self.check_values()
        self.check_curves()
        self.check_zones()
        self.join_zones()
        return self.out

    def join_zones(self):
        """One issue for all zones with the same problem: a terminal can serve hundreds."""
        joined: dict[tuple, list[str]] = {}
        for i in self.out.issues:
            joined.setdefault((i.code, i.uids) if "zone" in i.values else (id(i),), []).append(i.values.get("zone"))
        issues = []
        for i in self.out.issues:
            zones = joined.pop((i.code, i.uids) if "zone" in i.values else (id(i),), None)
            if zones and "zone" in i.values:
                more = f" (+{len(zones) - ZONES_NAMED})" if len(zones) > ZONES_NAMED else ""
                i = Issue(i.code, i.uids, {**i.values, "zone": ", ".join(zones[:ZONES_NAMED]) + more})
            if zones:
                issues.append(i)
        self.out.issues = issues

    # --- small helpers

    def issue(self, code: str, *uids: str, **values):
        """Add a problem."""
        self.out.issues.append(Issue(code, uids, values))

    def type(self, uid: str) -> C.HvacType | None:
        """Catalogue type, None for Mixer and Thermal Zones."""
        return C.types().get(self.nodes[uid].type)

    def role(self, uid: str) -> str:
        """Role in the catalogue, "" for Mixer and Thermal Zones."""
        t = self.type(uid)
        return t.role if t else ""

    def is_a(self, uid: str, *prefixes: str) -> bool:
        """True if the OpenStudio class starts with one of the prefixes."""
        return self.nodes[uid].type.startswith(prefixes)

    # --- links

    def read_links(self, spec: HvacSpec):
        """Fill `sources` with the usable links."""
        known = {n.uid for n in spec.nodes}
        for x in sorted(spec.links, key=lambda x: x.order):
            if x.source not in self.nodes or x.target not in self.nodes:
                if not {x.source, x.target} <= known:  # else the node has its own issue already
                    self.issue("INVALID_LINK", *(u for u in (x.source, x.target) if u in known))
                continue
            out = sockets(self.nodes[x.source].type).output(x.output)
            into = sockets(self.nodes[x.target].type).input(x.input)
            found = self.sources[x.target, x.input]
            if out is None or into is None or (found and not into.multi) or (x.source, x.output) in found:
                self.issue("INVALID_LINK", x.source, x.target)
            elif out.medium != into.medium:
                self.issue("WRONG_MEDIUM", x.source, x.target, source=out.medium, target=into.medium)
            else:
                found.append((x.source, x.output))

    def cut_rings(self):
        """Report streams that run in a circle and remove their links, so every walk upstream ends."""
        links = {(s, t) for t, found in self.sources.items() for s in found}
        while True:  # peel off everything that is only before or behind a ring
            starts, ends = {s for s, _t in links}, {t for _s, t in links}
            rest = {(s, t) for s, t in links if s in ends and t in starts}
            if rest == links:
                break
            links = rest
        if links:
            self.issue("RING", *sorted({t[0] for _s, t in links}))
            for s, t in links:
                self.sources[t].remove(s)

    def source(self, element):
        """Element upstream of a component with a single input, None at the start of a chain."""
        found = self.sources.get(element)
        return found[0] if found else None

    # --- sides and streams

    def members(self, start) -> dict:
        """All elements upstream of a socket, as keys in a stable order."""
        found, todo = {}, list(self.sources.get(start, ()))
        while todo:
            element = todo.pop()
            if element not in found:
                found[element] = True
                todo += self.sources.get(element, ())
        return found

    def side(self, loop: str, side: str) -> Side:
        """One side of a loop."""
        start = (loop, side)
        members = self.members(start)
        for element in members:
            self.uses[element].append(loop)
            self.check_place(element, loop, side)
        leaving = Counter(s for t in (*members, start) for s in self.sources.get(t, ()))

        def walk(element):
            """Chain upstream of and with `element` (flow direction) and the splitter or mixer it stops at."""
            chain = []
            while element and self.nodes[element[0]].type != MIXER and leaving[element] < 2:
                chain.append(element[0])
                element = self.source(element)
            return tuple(reversed(chain)), element

        tails, after, joints = self.sources.get(start, []), (), []
        if len(tails) == 1:
            chain, joint = walk(tails[0])
            if joint and self.nodes[joint[0]].type == MIXER:
                after, tails = chain, self.sources.get(joint, [])
        branches = []
        for tail in tails:
            chain, joint = walk(tail)
            branches.append(chain)
            if joint and joint not in joints:
                joints.append(joint)
        before = ()
        if len(joints) == 1 and self.nodes[joints[0][0]].type != MIXER:
            before, joint = walk(self.source(joints[0]))
            before += (joints[0][0],)
            if joint:
                joints.append(joint)
        if len(joints) > 1 or (joints and not before):
            self.issue("TWO_SPLITTERS", loop, *(j[0] for j in joints), side=side)
        if len(branches) == 1 and not before and self.nodes[loop].type != "AirLoopHVAC":
            before, branches, after = self.divide(branches[0], after)
        return Side(before, tuple(branches), after)

    def ducts(self, loop: str) -> Side:
        """Supply side of an air loop with two ducts: what they share, then the hot and the cold one.

        Without anything in common both begin with the return air.
        """
        starts = (loop, SUPPLY), (loop, SECOND_SUPPLY)
        members = {m: True for start in starts for m in self.members(start)}
        for element in members:
            self.uses[element].append(loop)
            self.check_place(element, loop, SUPPLY)
        leaving = Counter(s for t in (*members, *starts) for s in self.sources.get(t, ()))
        branches, joints = [], []
        for start in starts:
            chain, element = [], self.source(start)
            if element is None:
                self.issue("EMPTY_DUCT", loop, socket=DUCTS[start[1]])
            while element and leaving[element] < 2:
                chain.append(element[0])
                element = self.source(element)
            branches.append(tuple(reversed(chain)))
            joints.append(element)
        before, element = [], joints[0]
        while element:
            before.append(element[0])
            element = self.source(element)
            if element and leaving[element] > 1:
                joints.append(element)
        if len(set(joints)) > 1:
            self.issue("TWO_SPLITTERS", loop, *(j[0] for j in dict.fromkeys(joints) if j), side=SUPPLY)
        return Side(tuple(reversed(before)), tuple(branches))

    def air_demand(self, loop: str) -> Side:
        """Demand side of an air loop: its terminals, each a branch of its own, and the plenums."""
        found = {}  # terminal -> return plenum
        supply, back = {}, {}
        for uid, key in self.sources.get((loop, DEMAND), ()):
            self.uses[uid, key].append(loop)
            self.check_place((uid, key), loop, DEMAND)
            inside = [(uid, None)]
            if self.nodes[uid].type == RETURN_PLENUM:
                back[uid] = True
                inside = [(u, uid) for u, _key in self.sources.get((uid, "air"), ())]
            for terminal, plenum in inside:
                if self.role(terminal) != C.TERMINAL:
                    if plenum or self.role(terminal) == C.PLENUM:  # else `check_place` has told
                        self.issue("WRONG_SIDE", terminal, loop, place=C.AIR_DEMAND)
                elif terminal in found:
                    self.issue("TWO_USES", terminal)
                else:
                    found[terminal] = plenum
        for terminal, plenum in found.items():
            if plenum:
                self.uses[terminal, "air"].append(loop)
            first = self.source((terminal, SUPPLY_PLENUM))
            if first and self.role(first[0]) != C.PLENUM or first and self.nodes[first[0]].type == RETURN_PLENUM:
                self.issue("WRONG_SIDE", first[0], loop, place=C.AIR_DEMAND)
                self.uses[first].append(loop)
                first = None
            if first and first[0] not in supply:
                supply[first[0]] = True
                self.uses[first].append(loop)
            self.out.plenums[terminal] = (first[0] if first else None, plenum)
        return Side(tuple(supply), tuple((u,) for u in found), tuple(back))

    def divide(self, chain: tuple[str, ...], after: tuple[str, ...]):
        """Split a plant side without parallel branches as OpenStudio expects it.

        Leading pumps go before the splitter, closing setpoint managers behind the mixer, equipment on one branch.
        """
        first = next((i for i, u in enumerate(chain) if not self.is_a(u, "Pump", "HeaderedPump")), len(chain))
        last = len(chain)
        while not after and last > first and self.role(chain[last - 1]) == C.SETPOINT:
            last -= 1
        middle = chain[first:last]
        return chain[:first], [middle] if middle else [], chain[last:] or after

    def check_place(self, element, loop: str, side: str):
        """Report a component on a side where OpenStudio refuses it."""
        uid, key = element
        t = self.type(uid)
        if t is None:  # a mixer
            return
        place = ("air_" if self.nodes[loop].type == "AirLoopHVAC" else "plant_") + side
        crossed = (key, side) in ((SUPPLY_WATER, DEMAND), (DEMAND_WATER, SUPPLY))
        if place not in t.places or crossed:
            self.issue("WRONG_SIDE", uid, loop, place=place)

    def read_streams(self, uid: str):
        """Outdoor and relief stream of an outdoor air system.

        Both are drawn from outdoors towards the system, else heat recovery would form a ring. Relief air flows the
        other way, so that chain is turned round.
        """
        chains = {}
        for key, place in ((OUTDOOR_AIR, C.OUTDOOR_STREAM), (RELIEF_AIR, C.RELIEF_STREAM)):
            chain, element = [], self.source((uid, key))
            while element:
                chain.append(element[0])
                self.uses[element].append(uid)
                crossed = element[1] in (OUTDOOR_AIR, RELIEF_AIR) and element[1] != key
                if place not in self.type(element[0]).places or crossed:
                    self.issue("WRONG_SIDE", element[0], uid, place=place)
                element = self.source(element)
            chains[key] = tuple(chain)
        self.out.outdoor[uid] = Streams(chains[OUTDOOR_AIR][::-1], chains[RELIEF_AIR])

    # --- terminals and zone equipment

    def read_host(self, uid: str, node: NodeSpec):
        """Zones of a terminal or a piece of zone equipment."""
        names = Counter()
        for source, _output in self.sources.get((uid, "zones"), ()):
            names.update(self.nodes[source].zones)
        self.out.zones[uid] = tuple(names)
        if not names:
            self.issue("NO_ZONES", uid)
        for zone in (z for z, n in names.items() if n > 1):
            self.issue("ZONE_TWICE", uid, zone=zone)

    def read_plenum(self, uid: str):
        """The zone of a plenum."""
        names = [z for source, _output in self.sources.get((uid, "zones"), ()) for z in self.nodes[source].zones]
        if not names:
            self.issue("NO_ZONES", uid)
        elif len(names) > 1:
            self.issue("PLENUM_ZONES", uid, count=len(names))
        else:
            self.out.plenum_zones[uid] = names[0]

    def read_parts(self, uid: str, node: NodeSpec):
        """Built-in parts of a terminal, a piece of zone equipment or a unitary system."""
        parts = self.out.parts[uid] = {}
        for slot in C.types()[node.type].parts:
            linked = self.source((uid, slot.key))
            if linked is None:
                if not slot.optional and C.PLANT_DEMAND in C.types()[slot.default].places:
                    self.issue("EMPTY_PART", uid, slot=slot.label)
                continue
            part = linked[0]
            self.uses[part, PART].append(uid)
            parts[slot.key] = part
            self.out.hosts.setdefault(part, uid)
            if self.nodes[part].type not in slot.allowed:
                self.issue("WRONG_PART", uid, part, slot=slot.label)
        coils = [s for s in C.types()[node.type].parts if "Coil" in s.key and s.key != "supplementalHeatingCoil"]
        idle = all(s.optional and s.key not in parts for s in coils)
        if coils and idle and node.type != UNIT_VENTILATOR:  # which can do with fan and outdoor air
            self.issue("NO_COIL", uid)

    def check_radiant(self):
        """A radiant system needs surfaces with a heat source, and EnergyPlus allows only one system for each."""
        taken = {}  # slab -> system
        for uid in self.out.zones:
            choice = self.type(uid).field(RADIANT_SURFACES)
            if choice is None or self.facts.heated is None:
                continue
            chosen = self.nodes[uid].fields.get(RADIANT_SURFACES, choice.default)
            for zone in self.out.zones[uid]:
                if zone not in self.facts.heated:
                    continue
                slabs = {slab for kind, slab in self.facts.heated[zone] if kind in SURFACE_TYPES.get(chosen, ())}
                if not slabs:
                    self.issue("NO_HEAT_SOURCE", uid, surfaces=chosen, zone=zone)
                    self.out.zones[uid] = tuple(z for z in self.out.zones[uid] if z != zone)
                for other in dict.fromkeys(taken[s] for s in sorted(slabs) if s in taken):
                    self.issue("HEATED_TWICE", uid, other, zone=zone)
                taken |= dict.fromkeys(slabs, uid)

    def has_fan(self, uid: str) -> bool:
        """Whether a component of an air loop is a fan or has one built in."""
        if self.role(uid) != C.UNITARY:
            return self.is_a(uid, "Fan")
        slots = [s for s in self.type(uid).parts if s.is_fan]
        return any(not s.optional or s.key in self.out.parts[uid] for s in slots)

    # --- checks

    def check_loop(self, loop: Loop):
        """Equipment every loop needs."""
        supply = loop.supply.nodes
        air = loop.type == "AirLoopHVAC"
        if air:
            idle = ()
            paths = [loop.supply.before + b for b in loop.supply.branches] if loop.dual_duct else [supply]
            if supply and not all(any(self.has_fan(u) for u in path) for path in paths):
                self.issue("NO_FAN", loop.uid)
            self.check_humidifiers(supply)
        else:
            idle = IDLE
            if not any(self.is_a(u, *IDLE[:2]) for u in (*supply, *loop.demand.nodes)):
                self.issue("NO_PUMP", loop.uid)
            self.check_loop_type(loop)
        if all(self.role(u) == C.SETPOINT or (idle and self.is_a(u, *idle)) for u in supply):
            self.issue("NO_SUPPLY", loop.uid)
        if not loop.demand.nodes:
            self.issue("NO_DEMAND", loop.uid)
        managers = [u for u in (supply if air else loop.supply.after) if self.role(u) == C.SETPOINT]
        ends = loop.supply.branches if loop.dual_duct else [supply] if air else []
        for uid in (u for end in ends for u in self.at_end(end)):
            if self.nodes[uid].type == MIXED_AIR:
                self.issue("MIXED_AIR_AT_END", uid, loop.uid)
        thermostat = any(self.role(u) == C.UNITARY and not self.keeps_setpoint(u) for u in supply)
        if not loop.dual_duct and not thermostat and all(self.nodes[u].type == MIXED_AIR for u in managers):
            self.issue("NO_SETPOINT", loop.uid)
        if len(loop.supply.branches) > 1:
            self.check_ground(loop.supply.branches)
        for side in (loop.supply, loop.demand):
            for chain in (side.before, *side.branches, side.after):
                self.check_setpoints(chain)
                self.check_parts(chain, loop.uid, chain in side.branches)

    def check_ground(self, branches: tuple[tuple[str, ...], ...]):
        """A setpoint right behind a ground heat exchanger makes OpenStudio operate it by that setpoint.

        Otherwise it always runs. In parallel branches the water then goes around it, and nothing cools the loop.
        """
        for source, uid in (pair for b in branches for pair in pairwise(b)):
            if self.is_a(source, "GroundHeatExchanger") and self.role(uid) == C.SETPOINT:
                self.issue("SETPOINT_BEHIND_GROUND", uid, source)

    def at_end(self, chain: tuple[str, ...]) -> list[str]:
        """The setpoint managers behind the last component."""
        return list(takewhile(lambda u: self.role(u) == C.SETPOINT, reversed(chain)))

    def check_ducts(self, loop: Loop):
        """Terminals have to fit the number of ducts, and each of two ducts needs its own setpoint."""
        if loop.type != "AirLoopHVAC":
            return
        terminals = [u for branch in loop.demand.branches for u in branch]
        for uid in terminals:
            if C.is_dual_duct(self.nodes[uid].type) != loop.dual_duct:
                self.issue("WRONG_TERMINAL", uid, loop.uid, count=1 + loop.dual_duct)
        if not loop.dual_duct:
            return
        for uid in loop.supply.nodes:
            if self.role(uid) == C.UNITARY:
                self.issue("UNIT_IN_DUCT", uid)
            elif self.role(uid) == C.OUTDOOR_AIR and uid not in loop.supply.before:
                self.issue("OUTDOOR_AIR_IN_DUCT", uid)
        for key, duct in zip(DUCTS, loop.supply.branches, strict=True):
            managers = [u for u in self.at_end(duct) if self.controlled(u) == "Temperature"]
            if not managers and self.source((loop.uid, key)):
                self.issue("DUCT_SETPOINT", loop.uid, socket=DUCTS[key])
        if not has_hot_duct(self.nodes[u].type for u in terminals):
            return
        coils = [
            {kind: [u for u in duct if self.is_a(u, kind)] for kind in ("CoilHeating", "CoilCooling")}
            for duct in loop.supply.branches
        ]
        cools, heats = coils[0]["CoilCooling"], coils[1]["CoilHeating"]
        if cools and heats and not coils[0]["CoilHeating"]:
            self.issue("DUCTS_SWAPPED", loop.uid, heats[0], cools[0])
        f = C.types()["SizingSystem"].field(HOT_DUCT)
        if self.nodes[loop.uid].fields.get(f"SizingSystem.{HOT_DUCT}", f.default_value) < HOT_ENOUGH:
            self.issue("HOT_DUCT", loop.uid, field=f.label)

    def check_controls(self, loop: Loop):
        """Availability managers and operation schemes of a loop."""
        uids = [source for source, _key in self.sources.get((loop.uid, CONTROLS), ())]
        self.out.controls[loop.uid] = tuple(uids)
        for uid in uids:
            self.uses[uid, "control"].append(loop.uid)
        place = C.AIR_CONTROLS if loop.type == "AirLoopHVAC" else C.PLANT_CONTROLS
        for uid in [u for u in uids if place not in self.type(u).places]:
            self.issue("WRONG_CONTROL", uid, loop.uid)
            uids.remove(uid)
        night = [u for u in uids if self.nodes[u].type == NIGHT_CYCLE]
        if NIGHT_FIELD in self.nodes[loop.uid].fields:
            night.append(loop.uid)
        if len(night) > 1:
            self.issue("TWO_NIGHT_CYCLES", *night)
        for uid in [u for u in night if u != loop.uid]:
            if self.nodes[uid].fields.get("controlType", "StayOff") == "StayOff":
                self.issue("NIGHT_CYCLE_OFF", uid)
        served = {z for u in loop.demand.nodes for z in self.out.zones.get(u, ())}
        setpoints = [u for u in loop.supply.nodes if self.role(u) == C.SETPOINT]
        for uid in (*uids, *setpoints):
            self.check_control_zones(uid, loop, served)
        schemes = [u for u in uids if self.role(u) == C.SCHEME]
        self.check_schemes(schemes, loop)

    def keeps_setpoint(self, uid: str) -> bool:
        """Whether a unitary system follows the setpoint behind it instead of a thermostat."""
        return self.nodes[uid].fields.get("controlType") == "SetPoint"

    def check_units(self, loop: Loop):
        """A unitary system that follows a thermostat needs a zone of its loop; if there is only one, that is it."""
        served = {z: True for u in loop.demand.nodes for z in self.out.zones.get(u, ())}
        for uid in loop.supply.nodes:
            self.check_unit_parts(uid, loop)
            key = CONTROL_ZONE.get(self.nodes[uid].type)
            if key is None or self.keeps_setpoint(uid):
                continue
            if zone := self.nodes[uid].fields.get(key):
                if zone not in served:
                    self.issue("WRONG_CONTROL_ZONE", uid, loop.uid, zone=zone)
            elif len(served) == 1:
                self.out.unit_zones[uid] = next(iter(served))
            elif served:  # else the loop has an issue already
                self.issue("MISSING_VALUE", uid, field=self.type(uid).field(key).label)

    def check_unit_parts(self, uid: str, loop: Loop):
        """Fan and water coils of a unitary system have to go with its values."""
        parts, fan_types = self.out.parts.get(uid, {}), CYCLING_FANS.get(self.nodes[uid].type)
        fan = next((parts[s.key] for s in self.type(uid).parts if s.is_fan and s.key in parts), None)
        if fan and fan_types and not self.is_a(fan, *fan_types) and not self.nodes[uid].fields.get(FAN_SCHEDULE):
            self.issue("FAN_CANNOT_CYCLE", uid, fan, field=self.type(uid).field(FAN_SCHEDULE).label)
        if self.nodes[uid].type != "AirLoopHVACUnitarySystem":
            return
        sizes = ("uFactorTimesAreaValue", "maximumWaterFlowRate")
        coils = [p for p in parts.values() if self.nodes[p].type == "CoilHeatingWater"]
        ratio = C.types()["SizingSystem"].field(HEATING_FLOW)
        flow = self.nodes[loop.uid].fields.get(f"SizingSystem.{HEATING_FLOW}", ratio.default_value)
        if flow != AUTOSIZE and flow < 1 and any(k not in self.nodes[c].fields for c in coils for k in sizes):
            self.issue("HEATING_FLOW", loop.uid, uid, field=ratio.label)

    def check_outdoor_units(self):
        """VRF: every indoor unit needs an outdoor unit and the other way round."""
        found = {uid: [] for uid in self.nodes if self.role(uid) == C.OUTDOOR_UNIT}
        for uid in [u for u, n in self.nodes.items() if n.type == INDOOR_UNIT]:
            if source := self.source((uid, REFRIGERANT)):
                found[source[0]].append(uid)
            else:
                self.issue("NO_OUTDOOR_UNIT", uid)
        for uid, indoor in found.items():
            self.out.indoor[uid] = tuple(indoor)
            fields = self.nodes[uid].fields
            if not indoor:
                self.issue("NO_INDOOR_UNIT", uid)
            for chosen, choice, key in UNIT_NEEDS:
                if fields.get(chosen) == choice and not fields.get(key):
                    self.issue("MISSING_VALUE", uid, field=self.type(uid).field(key).label)
            self.check_part_load(uid)
            zone = fields.get(MASTER_ZONE)
            if zone and indoor and zone not in {z for u in indoor for z in self.out.zones[u]}:
                self.issue("MASTER_ZONE", uid, zone=zone)
            if CONDENSER in fields and (loops := self.uses.get((uid, "water"))):
                self.issue("WATER_COOLED", uid, loops[0], field=self.type(uid).field(CONDENSER).label)

    def check_part_load(self, uid: str):
        """The curves for low part load of an outdoor unit have to begin at its lowest part load."""
        ratio, start = self.type(uid).field(PART_LOAD), "minimumValueofx"
        for f in map(self.type(uid).field, PART_LOAD_CURVES):
            curve = self.curves.get(self.nodes[uid].fields.get(f.key))
            values = curve.values if curve else dict(f.curve_values)
            limit = values.get(start, 0.0)
            if self.nodes[uid].fields.get(PART_LOAD, ratio.default_value) < limit:
                self.issue("PART_LOAD", uid, field=ratio.label, curve=f.label, limit=f"{limit:g}")

    def check_control_zones(self, uid: str, loop: Loop, served: set[str]):
        """EnergyPlus stops at a control zone the air loop does not serve; OpenStudio replaces that of a setpoint."""
        node = self.nodes[uid]
        zones = [node.fields["controlZone"]] if node.fields.get("controlZone") else []
        if node.type == NIGHT_CYCLE:
            linked = [z for source, _key in self.sources.get((uid, "zones"), ()) for z in self.nodes[source].zones]
            zones = self.out.control_zones[uid] = tuple(dict.fromkeys(linked))
        elif node.fields.get("controlType") == "ControlZone" and not zones:
            self.issue("MISSING_VALUE", uid, field=self.type(uid).field("controlZone").label)
        for zone in zones:
            if zone not in served:
                self.issue("WRONG_CONTROL_ZONE", uid, loop.uid, zone=zone)

    def check_schemes(self, schemes: list[str], loop: Loop):
        """Operation schemes: one of a kind, rising limits, and all equipment of the loop in one of them."""
        slots = defaultdict(list)
        for uid in schemes:
            slots[scheme_slot(self.nodes[uid].type)].append(uid)
        for uids in slots.values():
            if len(uids) > 1:
                self.issue("TWO_SCHEMES", *uids)
        supply = [u for u in loop.supply.nodes if self.role(u) != C.SETPOINT and not self.is_a(u, *IDLE)]
        used = set()
        for uid in schemes:
            ranges, t = self.nodes[uid].ranges, self.type(uid)
            named = {u for r in ranges for u in r.equipment}
            used |= named
            if not named:
                self.issue("EMPTY_SCHEME", uid)
            if lost := named - set(supply):
                self.issue("SCHEME_EQUIPMENT", uid, loop.uid, count=len(lost))
            low, high = t.limits
            edges = [low, *(r.limit for r in ranges if r.limit is not None), high]
            open_before_end = any(r.limit is None for r in ranges[:-1])
            if open_before_end or any(a >= b for a, b in pairwise(edges)):
                self.issue("SCHEME_LIMITS", uid, low=low, high=high, unit=t.unit)
        for uid in supply if schemes else ():
            if uid not in used:
                self.issue("NOT_IN_SCHEME", uid, loop.uid)

    def check_humidifiers(self, chain: tuple[str, ...]):
        """EnergyPlus stops at a humidifier without a humidity setpoint on its outlet node."""
        for i, uid in enumerate(chain):
            if self.is_a(uid, "Humidifier"):
                behind = takewhile(lambda u: self.role(u) == C.SETPOINT, chain[i + 1 :])
                if not any(self.controlled(u) == "MinimumHumidityRatio" for u in behind):
                    self.issue("NO_HUMIDITY_SETPOINT", uid)

    def controlled(self, uid: str) -> str:
        """Control variable of a setpoint manager."""
        default = self.type(uid).field("controlVariable").default_value
        return self.nodes[uid].fields.get("controlVariable", default)

    def check_loop_type(self, loop: Loop):
        """A chilled water loop sized as a heating loop does not work, and Heating is the default."""
        default = C.types()["SizingPlant"].field("loopType").default_value
        chosen = self.nodes[loop.uid].fields.get("SizingPlant.loopType", default)
        wanted = {u: w for u in loop.supply.nodes for start, w in LOOP_TYPES.items() if self.is_a(u, start)}
        if wanted and chosen not in wanted.values():  # a loop of heat pumps has a boiler and a tower
            self.issue("WRONG_LOOP_TYPE", loop.uid, next(iter(wanted)), loopType=chosen)

    def check_setpoints(self, chain: tuple[str, ...]):
        """Setpoint managers without a component between them sit on the same OpenStudio node."""
        here = {}
        for uid in chain:
            if self.role(uid) != C.SETPOINT:
                here = {}
                continue
            variable = self.controlled(uid)
            if variable in here:
                self.issue("DOUBLE_SETPOINT", here[variable], uid, controlVariable=variable)
            here[variable] = uid

    def check_parts(self, chain: tuple[str, ...], loop: str, branch: bool):
        """The coil of a terminal is copied for every zone, so nothing else can be in its branch."""
        equipment = [u for u in chain if self.role(u) != C.SETPOINT]
        for uid in equipment:
            if self.out.hosts.get(uid) in self.out.zones and (len(equipment) > 1 or not branch):
                self.issue("PART_IN_SERIES", uid, loop)

    def check_uses(self):
        """Every component must be in exactly one place per stream."""
        for uid, n in self.nodes.items():
            role = self.role(uid)
            if n.type == THERMAL_ZONES:
                if not any((uid, "zones") in found for found in self.sources.values()):
                    self.issue("UNUSED_ZONES", uid)
                continue
            if role in (C.LOOP, C.ZONE_EQUIPMENT):
                continue
            keys = [s.key for s in sockets(n.type).outputs if s.medium not in (ZONES, REFRIGERANT)]
            air = {s.key for s in sockets(n.type).outputs if s.medium == AIR}
            used = {k: self.uses[uid, k] for k in keys if self.uses.get((uid, k))}
            if "part" in used:
                keys = [k for k in keys if k not in air and k != "part"]  # the host leads the air
            elif role == C.OUTDOOR_UNIT or (role == C.SETPOINT and used):
                keys = list(used)  # works with air or with water, needs only one
            elif air:
                keys = [k for k in keys if k != "part"]  # else it exists only built in, like a baseboard coil
            for k in keys:
                if k not in used and (k != DEMAND_WATER or self.is_a(uid, *NEEDS_DEMAND)):
                    self.issue("NOT_IN_LOOP", uid, socket=k)
            one_place = role == C.SETPOINT and len(used) > 1
            if one_place or ("part" in used and air & set(used)) or any(len(u) > 1 for u in used.values()):
                self.issue("TWO_USES", uid)

    def check_values(self):
        """Fields EnergyPlus cannot do without and OpenStudio does not fill."""
        for uid, n in self.nodes.items():
            t = self.type(uid)
            if n.type == "ZoneHVACLowTempRadiantConstFlow":
                self.check_radiant_pump(uid)
            if n.type == VENTILATOR:
                self.check_ventilator(uid)
            if n.type in CONTINUOUS_FAN:
                self.check_fan_schedule(uid)
            if n.type in CONSTANT_FLOW_COILS:
                self.check_temperatures(uid)
            if n.type == DEHUMIDIFIER and self.facts.humidistats is not None:
                for zone in self.out.zones[uid]:
                    if zone not in self.facts.humidistats:
                        self.issue("DEHUMIDIFIER_OFF", uid, zone=zone)
            by_temperature = n.type == UNIT_VENTILATOR and n.fields.get("outdoorAirControlType") == "FixedTemperature"
            if by_temperature and not n.fields.get(MIXED_TEMPERATURE):  # else it would aim at 1 °C
                self.issue("MISSING_VALUE", uid, field=t.field(MIXED_TEMPERATURE).label)
            for key in t.needs if t else ():
                if not n.fields.get(key):
                    self.issue("MISSING_VALUE", uid, field=t.field(key).label)

    def schedule_range(self, name: str | None) -> tuple[float, float] | None:
        """Lowest and highest value of a schedule, None if unknown."""
        return self.facts.schedules.get(name) or BUILT_IN_RANGES.get(name)

    def check_fan_schedule(self, uid: str):
        """A constant volume fan cannot cycle with the coils, so its schedule must never tell it to."""
        slot = next(s for s in self.type(uid).parts if s.is_fan)
        part, name = self.out.parts[uid].get(slot.key), self.nodes[uid].fields.get(FAN_SCHEDULE)
        fan = self.nodes[part].type if part else None if slot.optional else slot.default
        found = self.schedule_range(name)
        if fan == "FanConstantVolume" and found and not 0 < found[0] <= found[1] <= 1:
            self.issue("FAN_SWITCHES_OFF", uid, schedule=name, field=self.type(uid).field(FAN_SCHEDULE).label)

    def check_temperatures(self, uid: str):
        """EnergyPlus stops as soon as a high temperature of a constant flow coil is below the low one.

        That must happen at some time if the lowest or the highest value of the one is below that of the other.
        """
        t, fields = self.type(uid), self.nodes[uid].fields

        def values(f):
            name = fields.get(f.key)
            return self.schedule_range(name) if name else (f.constant, f.constant)

        for high in t.fields:
            low = t.field(high.key.replace("High", "Low"))
            if low is None or low == high:
                continue
            above, below = values(high), values(low)
            if above and below and any(a < b for a, b in zip(above, below, strict=True)):
                self.issue("HIGH_BELOW_LOW", uid, field=high.label, other=low.label)

    def check_ventilator(self, uid: str):
        """The air flows of an energy recovery ventilator, and what the control of the humidity needs."""
        t, fields = self.type(uid), self.nodes[uid].fields
        label = [t.field(key).label for key in VENTILATOR_FLOWS]
        flows = [fields.get(key, AUTOSIZE) for key in VENTILATOR_FLOWS]
        if flows.count(AUTOSIZE) == 1:
            self.issue("FLOWS_TOGETHER", uid, field=label[0], other=label[1])
        elif AUTOSIZE in flows:
            if not any(fields.get(key, t.field(key).default_value) for key in VENTILATOR_RATES):
                first, second = (t.field(key).label for key in VENTILATOR_RATES)
                self.issue("NO_FLOW_RATE", uid, field=first, other=second)
            for part in self.out.parts[uid].values():
                for f in filter(None, map(self.type(part).field, PART_FLOWS)):
                    if self.nodes[part].fields.get(f.key, AUTOSIZE) != AUTOSIZE:
                        self.issue("PART_NOT_AUTOSIZED", uid, part, field=f.label)
        for name, flow in zip(label, flows, strict=True):
            if not flow:
                self.issue("MISSING_VALUE", uid, field=name)
        if fields.get(VENTILATOR_HUMIDITY) and self.facts.humidistats is not None:
            for zone in self.out.zones[uid]:
                if zone not in self.facts.humidistats:
                    name = C.field_of(t.name, VENTILATOR_HUMIDITY).label
                    self.issue("ZONE_HUMIDISTAT", uid, field=name, zone=zone)

    def check_radiant_pump(self, uid: str):
        """EnergyPlus stops at a pump that works without any losses, but only if it does not size the flow itself."""
        flow, head, power, efficiency = (
            self.nodes[uid].fields.get(key, self.type(uid).field(key).default_value)
            for key in ("ratedFlowRate", "ratedPumpHead", RADIANT_PUMP, "motorEfficiency")
        )
        if AUTOSIZE in (flow, head) or not flow or not efficiency:
            return
        limit = flow * head / efficiency
        if power < limit:
            self.issue("PUMP_POWER", uid, field=self.type(uid).field(RADIANT_PUMP).label, limit=ceil(limit))

    def check_curves(self):
        """The curves the fields name must exist, fit and be usable; the compiler skips the others."""
        for uid, n in self.nodes.items():
            crossed = {}
            for key, name in n.fields.items():
                f = C.field_of(n.type, key)
                if f is None or f.ref != "curve" or not name:
                    continue
                curve = self.curves.get(name)
                t = C.curve_types().get(curve.type) if curve else None
                if t is None:
                    self.issue("UNKNOWN_CURVE", uid, curve=name, field=f.label)
                elif curve.type not in f.curves:
                    self.issue("WRONG_CURVE", uid, curve=name, field=f.label, kind=t.label)
                elif limits_crossed(t, curve):
                    crossed[name] = True
                elif (n.type, key) in CURVE_CHOICES and not n.fields.get(needed := CURVE_CHOICES[n.type, key][0]):
                    self.issue("CURVE_NOT_USED", uid, curve=name, field=C.field_of(n.type, needed).label)
            for name in crossed:
                self.issue("CURVE_LIMITS", uid, curve=name)

    def check_zones(self):
        """Zones across several terminals, and what they need."""
        plenums = defaultdict(list)
        for loop in self.out.loops:
            terminals = defaultdict(list)
            for uid in loop.demand.nodes:
                if self.role(uid) == C.TERMINAL:
                    for zone in self.out.zones[uid]:
                        terminals[zone].append(uid)
            for zone, uids in terminals.items():
                if len(uids) > 1:
                    self.issue("ZONE_TWICE", *uids, zone=zone)
            for uid in (*loop.demand.before, *loop.demand.after):
                if zone := self.out.plenum_zones.get(uid):
                    plenums[zone].append(uid)
            dry = [u for u in loop.supply.nodes if self.is_a(u, "SetpointManagerMultiZoneHumidity")]
            if self.facts.humidistats is not None and not self.facts.humidistats & set(terminals):
                for uid in dry:
                    self.issue("NO_HUMIDISTAT", uid, loop.uid)
        for zone, uids in plenums.items():
            if len(uids) > 1:
                self.issue("ZONE_TWICE", *uids, zone=zone)
            if other := next((u for u, zones in self.out.zones.items() if zone in zones), None):
                self.issue("PLENUM_CONDITIONED", uids[0], other, zone=zone)
        known = self.facts.zones
        if known is not None:
            for uid, node in self.nodes.items():
                for zone in node.zones:
                    if zone not in known:
                        self.issue("UNKNOWN_ZONE", uid, zone=zone)
        if self.facts.thermostats is not None:
            served = defaultdict(list)
            for uid, zones in self.out.zones.items():
                for zone in zones:
                    served[zone].append(uid)
            for zone, uids in served.items():
                if zone not in self.facts.thermostats and (known is None or zone in known):
                    self.issue("NO_THERMOSTAT", *uids, zone=zone)
        if self.facts.design_days is False and (self.out.loops or self.out.zones):
            self.issue("NO_DESIGN_DAYS")
