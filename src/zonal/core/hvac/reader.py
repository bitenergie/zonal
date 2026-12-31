"""Read the HVAC systems of an OpenStudio model into an `HvacSpec`, the opposite of `compiler`.

Equal terminals and equal zone equipment become one node with several zones. What the catalogue does not know is left
out and listed by type and name in `Reading.unknown`, never dropped silently.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field, replace

from ..inspector.inspector_schema import AUTOCALC, FLOAT, REF
from ..tools_core import unique_name
from . import catalog as C
from . import factory
from .compiler import FILLED, ZONE_PREFIX
from .overrides import CONDENSER, MASTER_CONTROL, SENSOR, SENSOR_PLACES, THERMOSTAT, VENTILATOR, WATER_COOLED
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
    REFRIGERANT,
    RELIEF_AIR,
    SUPPLY,
    SUPPLY_PLENUM,
    SUPPLY_WATER,
    THERMAL_ZONES,
    WATER,
)
from .spec import AUTOSIZE, CurveSpec, HvacSpec, LinkSpec, NodeSpec, RangeSpec, rounded
from .topology import CONTROL_ZONE, NIGHT_FIELD, has_hot_duct

GETTERS = {"minimumHotWaterOrStreamFlowRate": "minimumHotWaterOrSteamFlowRate"}  # setter with a typing error
PIPE = "PipeAdiabatic"
# Parts of every loop that need no node
PLUMBING = {
    "OS_Node",
    "OS_Connector_Splitter",
    "OS_Connector_Mixer",
    "OS_AirLoopHVAC_ZoneSplitter",
    "OS_AirLoopHVAC_ZoneMixer",
    "OS_ThermalZone",
    "OS_PortList",
    "OS_Pipe_Adiabatic",
}


@dataclass
class Reading:
    """Result of `read_systems`.

    Attributes:
        spec: What could be read; nodes have no place yet.
        unknown: Type in the notation of the data dictionary -> names of the objects left out.
        notes: Other differences to the model, as complete sentences.
        schedules: Names of the schedules the systems refer to.
        origins: Handle of an object -> (its node, its zone or None).
        left: Handle -> name of the components without a node.
        aside: Those of `notes` that are about components in `left`; they end with "left out".
        kept: The export puts the unknown components back (`core.osm.kept`).
    """

    spec: HvacSpec = field(default_factory=HvacSpec)
    unknown: dict[str, list[str]] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    schedules: list[str] = field(default_factory=list)
    origins: dict[str, tuple[str, str | None]] = field(default_factory=dict)
    left: dict[str, str] = field(default_factory=dict)
    aside: list[str] = field(default_factory=list)
    kept: bool = False

    def messages(self) -> list[str]:
        """What was left out or changed, as warnings for the user."""
        told = "has no node, kept for the export" if self.kept else "is not supported yet, left out"
        out = [f"HVAC: {t} {told}: {listed(names)}" for t, names in self.unknown.items()]
        for note in self.notes:
            saved = self.kept and note in self.aside
            out.append(f"HVAC: {note.replace('left out', 'kept for the export') if saved else note}")
        return out


def listed(names: Iterable[str], most: int = 3) -> str:
    """The first names and how many there are besides."""
    names = list(dict.fromkeys(names))
    return ", ".join(names[:most]) + (f" (+{len(names) - most})" if len(names) > most else "")


def natural(name: str) -> list:
    """Sort key that counts like people: Room 2 before Room 10."""
    return [(0, int(p), "") if p.isdigit() else (1, 0, p.lower()) for p in re.split(r"(\d+)", name) if p]


def read_systems(openstudio, model, prefix: str = "") -> Reading:
    """All HVAC systems of a model.

    Args:
        openstudio: The openstudio module.
        model: The model; it is not changed.
        prefix: Start of the node identifiers, to keep them apart from those of other systems.
    """
    return _Reader(openstudio, model, prefix).run()


def schedules_of(spec: HvacSpec) -> list[str]:
    """Names of the schedules the fields of a specification refer to, without those every model has."""
    found = set()
    for node in spec.nodes:
        for key, value in node.fields.items():
            f = C.field_of(node.type, key)
            if f and f.ref == "schedule" and value and value not in factory.BUILT_IN_SCHEDULES:
                found.add(value)
    return sorted(found)


def _value(result):
    """Content of a boost optional, other values as they are."""
    if hasattr(result, "is_initialized"):
        return result.get() if result.is_initialized() else None
    return result


def _key(obj) -> str:
    """Identity of a model object; Python makes a new wrapper every time."""
    return str(obj.handle())


def _idd(obj) -> str:
    return obj.iddObjectType().valueName()


def _unnumbered(name: str) -> str:
    """A name without the number OpenStudio adds to tell objects apart."""
    return re.sub(r" \d+$", "", name)


def _constant(schedule) -> float | None:
    """Value of a schedule that never changes, else None."""
    constant = schedule.to_ScheduleConstant()
    if constant.is_initialized():
        return constant.get().value()
    ruleset = schedule.to_ScheduleRuleset()
    if not ruleset.is_initialized() or len(ruleset.get().scheduleRules()):
        return None
    values = ruleset.get().defaultDaySchedule().values()
    return values[0] if len(values) == 1 else None


@dataclass
class _Host:
    """Equal terminals or zone equipment of several zones."""

    uid: str
    names: list[str] = field(default_factory=list)
    parts: dict[str, tuple[str, list[str]]] = field(default_factory=dict)  # slot -> (uid, names)


class _Reader:
    """State of one `read_systems` call."""

    def __init__(self, openstudio, model, prefix: str):
        self.os, self.osm, self.model, self.prefix = openstudio, openstudio.model, model, prefix
        self.known = {getattr(self.osm, n).iddObjectType().valueName(): n for n, t in C.types().items() if not t.owners}
        self.owned = {getattr(self.osm, n).iddObjectType().valueName() for n, t in C.types().items() if t.owners}
        self.fresh_model, self.fresh = self.osm.Model(), {}
        self.nodes: dict[str, NodeSpec] = {}
        self.links: list[LinkSpec] = []
        self.counts = Counter()  # (target, input) -> links so far
        self.uids: dict[str, str] = {}  # object -> its node
        self.zone_of: dict[str, str] = {}  # object -> zone it is the copy for
        self.left: dict[str, str] = {}  # objects without a node
        self.aside: list[str] = []  # notes about them
        self.seen: set[str] = set()  # objects that are accounted for
        self.unknown: dict[str, list[str]] = defaultdict(list)
        self.notes: list[str] = []
        self.curves: dict[tuple, CurveSpec] = {}  # (type, values) -> curve
        self.tables: list[str] = []  # objects with a curve the catalogue does not have
        units = model.getAirConditionerVariableRefrigerantFlows()
        self.outdoor = {_key(x): unit for unit in units for x in unit.terminals()}  # indoor unit -> outdoor unit
        self.plenums: dict[str, dict] = {}  # air terminal node -> its plenums
        self.no_outdoor: list[str] = []  # indoor units without one
        self.bare: list[str] = []  # objects without a curve where a new one has it

    def run(self) -> Reading:
        """Loops first, so they have the lowest identifiers, then what is in the zones, then the streams."""
        plants = self.sorted(self.model.getPlantLoops())
        airs = self.sorted(self.model.getAirLoopHVACs())
        for loop in (*airs, *plants):
            self.node(loop)
        self.read_zones()
        for loop in airs:
            self.air_loop(loop)
        for loop in plants:
            self.plant_side(loop, SUPPLY)
            self.plant_side(loop, DEMAND)
        for loop in (*airs, *plants):
            self.controls_of(loop)
        self.sweep()
        if self.tables:
            self.notes.append(f"Performance tables are not supported yet, left out in {listed(self.tables)}")
        if self.bare:
            self.notes.append(f"Default performance curves added to {listed(self.bare)}")
        if self.no_outdoor:
            self.notes.append(f"Indoor units without a supported outdoor unit left out: {listed(self.no_outdoor)}")
        spec = HvacSpec(tuple(self.nodes.values()), tuple(self.links), tuple(self.curves.values()))
        unknown = {k: self.unknown[k] for k in sorted(self.unknown)}
        origins = {key: (uid, self.zone_of.get(key)) for key, uid in self.uids.items()}
        return Reading(spec, unknown, self.notes, schedules_of(spec), origins, self.left, self.aside)

    @staticmethod
    def sorted(objects) -> list:
        """By name: OpenStudio returns objects by handle, which is random."""
        return sorted(objects, key=lambda o: natural(o.nameString()))

    # --- objects and their values

    def concrete(self, obj):
        """The object as its own class instead of a base class; None if the catalogue does not have the type."""
        name = self.known.get(_idd(obj))
        return getattr(obj, f"to_{name}")().get() if name else None

    def leave_out(self, obj):
        """Note an object of an unknown type."""
        if _key(obj) not in self.seen:
            self.seen.add(_key(obj))
            self.unknown[obj.iddObject().name().removeprefix("OS:")].append(obj.nameString())
            self.left[_key(obj)] = obj.nameString()
            parent = _value(obj.to_ParentObject())
            self.seen |= {_key(x) for x in parent.children()} if parent is not None else set()  # not on their own

    def put_aside(self, note: str, *objects):
        """Note components the catalogue has, but not at this place."""
        self.left |= {_key(x): x.nameString() for x in objects}
        self.notes.append(note)
        self.aside.append(note)

    def add(self, type_name: str, name: str = "", fields: dict | None = None, zones=()) -> str:
        """Make a node."""
        uid = f"{self.prefix}{len(self.nodes) + 1}"
        self.nodes[uid] = NodeSpec(uid, type_name, name, fields or {}, tuple(zones))
        return uid

    def node(self, obj) -> str:
        """The node of an object that exists once, made on first use."""
        key = _key(obj)
        if key not in self.uids:
            type_name = self.known[_idd(obj)]
            self.uids[key] = self.add(type_name, self.kept(obj.nameString(), type_name), self.fields(obj, type_name))
            self.seen.add(key)
            if C.types()[type_name].role == C.UNITARY:
                self.unit(obj, type_name)
        return self.uids[key]

    def unit(self, obj, type_name: str):
        """The parts of a unitary system, and its zone if that is not the only one."""
        uid, loop = self.uids[_key(obj)], _value(obj.airLoopHVAC())
        if type_name in CONTROL_ZONE and loop is not None and len(loop.thermalZones()) == 1:
            self.nodes[uid].fields.pop(CONTROL_ZONE[type_name], None)
        for slot in C.types()[type_name].parts:
            item = _value(getattr(obj, slot.getter)())
            part = self.concrete(item) if item is not None else None
            if part is None:
                if item is not None:
                    self.leave_out(item)
                continue
            self.seen.add(_key(part))
            kind = self.known[_idd(part)]
            name, values = (
                self.kept(part.nameString(), kind, f"{obj.nameString()} {slot.label}"),
                self.fields(part, kind),
            )
            if kind == slot.default and not (slot.optional or name or values or self.branch_of(part)):
                continue  # what the compiler makes for an empty socket
            self.uids[_key(part)] = self.add(kind, name, values)
            self.link((self.uids[_key(part)], "part"), uid, slot.key)

    def misplaced(self, obj, *refused: str) -> bool:
        """Note a component where the catalogue does not have it, and an indoor unit without its outdoor unit.

        Args:
            obj: The component.
            refused: Roles that do not belong here: unitary systems only into the supply air, zone equipment into zones.
        """
        type_name = self.known[_idd(obj)]
        role = C.types()[type_name].role
        lost = type_name == INDOOR_UNIT and _key(obj) not in self.outdoor
        if not (lost or role in refused):
            return False
        if _key(obj) not in self.seen:
            self.seen |= {_key(obj), *(_key(x) for x in obj.children())}
            if lost:
                self.no_outdoor.append(obj.nameString())
            else:
                place = "unitary systems are only supported in the supply air"
                if role == C.ZONE_EQUIPMENT:
                    place = "zone equipment is only supported in a zone"
                self.put_aside(f"{obj.nameString()}: {place}, left out", obj)
        return True

    def example(self, type_name: str):
        """A new object of the type, to compare references with."""
        if type_name not in self.fresh:
            t = C.types()[type_name]
            if not t.owners:
                self.fresh[type_name] = factory.create(self.os, self.fresh_model, type_name)
            elif t.owners[0] in C.types():
                self.fresh[type_name] = factory.owned(self.example(t.owners[0]), type_name)
            else:
                self.fresh[type_name] = None
        return self.fresh[type_name]

    def kept(self, name: str, type_name: str, *more: str) -> str:
        """The name of an object, "" if it is one that OpenStudio, this add-on or `more` would give."""
        label = C.types()[type_name].label.replace(",", "")
        defaults = {_unnumbered(self.example(type_name).nameString()), label, *more, *map(_unnumbered, more)}
        return "" if name in defaults or _unnumbered(name) in defaults else name

    def fields(self, obj, type_name: str) -> dict:
        """Values that differ from a new object, with those of the objects it owns."""
        out = self.own_fields(obj, type_name)
        for t in C.owned_by(type_name):
            owned = factory.owned(obj, t.name)
            if owned is not None:
                out |= {f"{t.name}.{k}": v for k, v in self.own_fields(owned, t.name).items()}
        if type_name == "WaterUseConnections" and len(uses := obj.waterUseEquipment()) > 1:
            more = listed(x.nameString() for x in uses[1:])
            self.notes.append(f"{obj.nameString()}: only the first water use is read, left out: {more}")
        if out.get(CONDENSER) == WATER_COOLED[CONDENSER]:  # says the same as the link to a condenser loop
            out = {k: v for k, v in out.items() if k not in WATER_COOLED}
        if out.get(MASTER_CONTROL) == "Scheduled":
            del out[MASTER_CONTROL]
            self.notes.append(f"{obj.nameString()}: EnergyPlus does not accept the priority Scheduled, left out")
        if type_name == "SetpointManagerScheduled":
            self.setpoint_schedule(obj, out)
        return out

    def own_fields(self, obj, type_name: str) -> dict:
        """Values of one object that differ from a new one."""
        out = {}
        for f in C.types()[type_name].fields:
            name = GETTERS.get(f.key, f.key)
            getter = getattr(obj, name, None) or getattr(obj, f"get{name[0].upper()}{name[1:]}")
            if f.kind == AUTOCALC and f.auto_setter and not f.auto_setter.startswith("reset"):
                suffix = "Autosized" if f.auto_setter.startswith("autosize") else "Autocalculated"
                if getattr(obj, f"is{f.setter[3:]}{suffix}")():
                    if not f.auto:
                        out[f.key] = AUTOSIZE
                    continue
            value = _value(getter())
            if f.key == SENSOR:
                value = self.sensor(obj, value)
            if f.kind == REF:
                value = self.reference(obj, type_name, f, name, value)
            if value is None or value == "":
                continue
            if f.kind in (FLOAT, AUTOCALC):
                value = rounded(value)
                same = not f.auto and value == rounded(float(f.default_value))
            else:
                same = f.kind != REF and value == f.default_value
            if not same:
                out[f.key] = value
        return out

    def reference(self, obj, type_name: str, f: C.HvacField, getter: str, value) -> str | None:
        """Name of the object a field refers to, None if a new object has the same one."""
        if f.ref == "curve":
            return self.curve(obj, type_name, f, value)
        if value is None:
            return None
        if value.nameString() == self.thermostat_schedule(obj, type_name, f.key):
            return None  # what the compiler takes without a schedule
        example = self.example(type_name)
        default = _value(getattr(example, getter)()) if example is not None else None
        name = value.nameString()
        if f.ref == "schedule" and _unnumbered(name) in factory.BUILT_IN_SCHEDULES:
            name = _unnumbered(name)  # a copy, as old files have them
        return None if default is not None and name == default.nameString() else name

    @staticmethod
    def thermostat_schedule(obj, type_name: str, key: str) -> str | None:
        """Name of the schedule the thermostat of the zone has for the same purpose as a field of a radiant system."""
        method = THERMOSTAT.get((type_name, key))
        if method is None:
            return None
        host = obj if hasattr(obj, "thermalZone") else _value(obj.containingZoneHVACComponent())
        zone = _value(host.thermalZone()) if host is not None else None
        thermostat = _value(zone.thermostatSetpointDualSetpoint()) if zone is not None else None
        schedule = _value(getattr(thermostat, method)()) if thermostat is not None else None
        return schedule.nameString() if schedule is not None else None

    def curve(self, obj, type_name: str, f: C.HvacField, curve) -> str | None:
        """Name of a performance curve, None if a new object has the same one. Equal curves become one."""
        if curve is None:
            if f.curve:
                self.bare.append(obj.nameString())
            return None
        kind = _idd(curve).replace("OS_Curve_", "Curve")
        t = C.curve_types().get(kind)
        if t is None:
            self.tables.append(obj.nameString())
            return None
        values = factory.curve_values(t, getattr(curve, f"to_{kind}")().get())
        if kind == f.curve and values == dict(f.curve_values):
            return None
        key = (kind, *sorted(values.items()))
        if key not in self.curves:
            name = curve.nameString()
            if _unnumbered(name) == _unnumbered(getattr(self.osm, kind)(self.fresh_model).nameString()):
                name = factory.curve_name(f, C.types()[type_name].label)  # says more than `Curve Biquadratic 3`
            name = unique_name(name, {c.name for c in self.curves.values()})
            self.curves[key] = CurveSpec(name, kind, values)
        return self.curves[key].name

    def setpoint_schedule(self, obj, fields: dict):
        """A constant setpoint at the design temperature of the loop is what the compiler makes without a schedule."""
        node, value = _value(obj.setpointNode()), _constant(obj.schedule())
        if node is None or value is None or "controlVariable" in fields:
            return
        air, plant = _value(node.airLoopHVAC()), _value(node.plantLoop())
        design = (
            air.sizingSystem().centralHeatingDesignSupplyAirTemperature()
            if air is not None and self.in_hot_duct(air, node)
            else air.sizingSystem().centralCoolingDesignSupplyAirTemperature()
            if air is not None
            else plant.sizingPlant().designLoopExitTemperature()
            if plant is not None
            else None
        )
        if design is not None and rounded(value) == rounded(design):
            fields.pop("schedule", None)

    def in_hot_duct(self, loop, node) -> bool:
        """Whether a node is in the first of two ducts and that one is for heating."""
        if not loop.isDualDuct():
            return False
        terminals = (_idd(x) for zone in loop.thermalZones() for x in zone.airLoopHVACTerminals())
        path = loop.supplyComponents(loop.supplySplitter().get(), loop.supplyOutletNodes()[0])
        return has_hot_duct(self.known.get(t) for t in terminals) and _key(node) in map(_key, path)

    def controls_of(self, loop):
        """Availability managers and operation schemes of a loop, in the order of their priority."""
        target, managers = self.node(loop), loop.availabilityManagers()
        for manager in managers:
            obj = self.concrete(manager)
            if obj is None:
                self.leave_out(manager)
            elif _idd(obj) != "OS_AvailabilityManager_NightCycle":
                self.link((self.node(obj), "control"), target, CONTROLS)
            elif len(managers) > 1 or not self.is_loop_field(obj):
                self.link((self.night_cycle(obj), "control"), target, CONTROLS)
                self.nodes[target].fields.pop(NIGHT_FIELD, None)
        if not hasattr(loop, "primaryPlantEquipmentOperationScheme"):
            return
        for name in ("plantEquipmentOperationHeatingLoad", "plantEquipmentOperationCoolingLoad"):
            self.scheme(_value(getattr(loop, name)()), target)
        self.scheme(_value(loop.primaryPlantEquipmentOperationScheme()), target)

    def is_loop_field(self, manager) -> bool:
        """Whether the field of the air loop says all about a night cycle manager."""
        choices = C.types()["AirLoopHVAC"].field(NIGHT_FIELD).choices
        kept = self.kept(manager.nameString(), NIGHT_CYCLE)
        other = self.own_fields(manager, NIGHT_CYCLE).keys() - {"controlType"}
        return manager.controlType() in choices and not (kept or other or len(manager.controlThermalZones()))

    def night_cycle(self, manager) -> str:
        """The node of a night cycle manager with its control zones."""
        uid = self.node(manager)
        lists = (manager.coolingControlThermalZones, manager.heatingControlThermalZones)
        if any(len(zones()) for zones in (*lists, manager.heatingZoneFansOnlyThermalZones)):
            self.notes.append(f"{manager.nameString()}: zones for heating and cooling left out, all zones count")
        zones = tuple(z.nameString() for z in self.sorted(manager.controlThermalZones()))
        if zones:
            nodes = self.nodes.values()
            same = next((n.uid for n in nodes if n.type == THERMAL_ZONES and set(n.zones) == set(zones)), None)
            self.link((same or self.add(THERMAL_ZONES, zones=zones), "zones"), uid, "zones")
        return uid

    def sensor(self, manager, node) -> str | None:
        """Place of the loop a sensor node is at, None if there is no sensor."""
        loop = _value(manager.loop())
        if node is None or loop is None:
            return None
        loop = _value(loop.to_AirLoopHVAC()) or _value(loop.to_PlantLoop())
        for place, method in SENSOR_PLACES.items():
            if _key(getattr(loop, method)() if method else self.model.outdoorAirNode()) == _key(node):
                return place
        self.notes.append(f"{manager.nameString()}: sensor at {node.nameString()} moved to the supply outlet")
        return None

    def scheme(self, found, target: str):
        """The node of an operation scheme with its ranges."""
        obj = self.concrete(found) if found is not None else None
        if obj is None:
            if found is not None:
                self.leave_out(found)
            return
        uid, ranges = self.node(obj), []
        for limit in obj.loadRangeUpperLimits():
            equipment = [self.uids.get(_key(x)) for x in obj.equipment(limit)]
            if None in equipment:
                self.notes.append(f"{obj.nameString()}: unknown equipment left out")
            top = limit >= obj.maximumUpperLimit()
            ranges.append(RangeSpec(None if top else rounded(limit), tuple(u for u in equipment if u)))
        self.nodes[uid] = replace(self.nodes[uid], ranges=tuple(ranges))
        self.link((uid, "control"), target, CONTROLS)

    # --- zones

    def read_zones(self):
        """Terminals and zone equipment, equal ones as one node, and the Thermal Zones nodes."""
        hosts: dict[tuple, _Host] = {}
        groups: dict[tuple, list[str]] = {}  # (sizing, nodes) -> zones
        for zone in self.sorted(self.model.getThermalZones()):
            name, count, found = zone.nameString(), Counter(), []
            for item in zone.equipment():
                obj = self.concrete(item)
                if obj is None:
                    self.leave_out(item)
                    continue
                if self.misplaced(obj, C.UNITARY):
                    continue
                found.append(self.host(obj, name, hosts, count))
            if found:
                sizing = {ZONE_PREFIX + k: v for k, v in self.own_fields(zone.sizingZone(), "SizingZone").items()}
                groups.setdefault((tuple(sorted(sizing.items())), tuple(found)), []).append(name)
        for host in hosts.values():
            self.name_group(host.uid, host.names)
            for uid, names in host.parts.values():
                self.name_group(uid, names)
        for (sizing, found), zones in groups.items():
            uid = self.add(THERMAL_ZONES, fields=dict(sizing), zones=zones)
            for host in found:
                self.link((uid, "zones"), host, "zones")

    def host(self, obj, zone: str, hosts: dict, count: Counter) -> str:
        """The node of a terminal or a piece of equipment, shared with equal ones in other zones."""
        type_name = self.known[_idd(obj)]
        t = C.types()[type_name]
        fields = self.fields(obj, type_name)
        parts = {}
        for slot in t.parts:
            item = _value(getattr(obj, slot.getter)())
            part = self.concrete(item) if item is not None else None
            if part is not None:
                part_type = self.known[_idd(part)]
                values = self.fields(part, part_type)
                if type_name == VENTILATOR:  # OpenStudio switches it off here, without a setpoint it cannot work
                    values.pop("supplyAirOutletTemperatureControl", None)
                parts[slot] = part, part_type, values, self.branch_of(part)
            elif item is not None:
                self.leave_out(item)
        # equal only if they have the same air loop or outdoor unit
        system = _value(obj.airLoopHVAC()) if t.role == C.TERMINAL else self.outdoor.get(_key(obj))
        plenums = self.plenums_of(obj, zone, system) if t.role == C.TERMINAL and system is not None else {}
        key = (
            type_name,
            repr(sorted(fields.items())),
            repr(sorted((k, _key(p)) for k, p in plenums.items())),
            _key(system) if system is not None else "",
            *(repr((s.key, kind, sorted(values.items()), where)) for s, (_, kind, values, where) in parts.items()),
        )
        count[key] += 1  # two equal ones in the same zone are two nodes
        key += (count[key],)
        if key not in hosts:
            hosts[key] = _Host(self.add(type_name, fields=fields))
            self.plenums[hosts[key].uid] = plenums
            if type_name == INDOOR_UNIT:
                self.link((self.node(system), REFRIGERANT), hosts[key].uid, REFRIGERANT)
        host = hosts[key]
        self.uids[_key(obj)], self.zone_of[_key(obj)] = host.uid, zone
        self.seen.add(_key(obj))
        host_name = self.without_zone(obj.nameString(), zone)
        host.names.append(self.kept(host_name, type_name))
        for slot, (part, kind, values, where) in parts.items():
            self.seen.add(_key(part))
            name = self.kept(self.without_zone(part.nameString(), zone), kind, f"{host_name} {slot.label}")
            if slot.key not in host.parts:
                needs_water = C.PLANT_DEMAND in C.types()[kind].places
                if kind == slot.default and not (name or values or where) and (needs_water or not slot.optional):
                    continue  # what the compiler makes for an empty socket, or a coil without water
                host.parts[slot.key] = self.add(kind, fields=values), []
                self.link((host.parts[slot.key][0], "part"), host.uid, slot.key)
            uid, names = host.parts[slot.key]
            self.uids[_key(part)], self.zone_of[_key(part)] = uid, zone
            names.append(name)
        return host.uid

    def plenums_of(self, terminal, zone: str, loop) -> dict:
        """The plenums the air of a terminal goes through: `SUPPLY_PLENUM` and `DEMAND` for the return plenum."""
        zone = self.model.getThermalZoneByName(zone).get()
        found = {}
        for i, splitter in enumerate(loop.zoneSplitters()):
            for x in loop.demandComponents(splitter, zone):
                if (plenum := _value(x.to_AirLoopHVACSupplyPlenum())) is None:
                    continue
                if C.is_dual_duct(self.known[_idd(terminal)]):
                    if _key(plenum) not in self.seen:
                        self.seen.add(_key(plenum))
                        self.notes.append(f"{plenum.nameString()}: supply plenum of duct {i + 1} left out")
                else:
                    found[SUPPLY_PLENUM] = plenum
        for x in loop.demandComponents(zone, loop.zoneMixer()):
            if (plenum := _value(x.to_AirLoopHVACReturnPlenum())) is not None:
                found[DEMAND] = plenum
        for key, plenum in list(found.items()):
            if _value(plenum.thermalZone()) is None:
                self.seen.add(_key(plenum))
                self.notes.append(f"{plenum.nameString()}: plenum without a thermal zone left out")
                del found[key]
        return found

    def plenum(self, obj) -> tuple[str, str]:
        """The node of a plenum with its zone, made on first use."""
        if _key(obj) not in self.uids:
            zones = self.add(THERMAL_ZONES, zones=[obj.thermalZone().get().nameString()])
            self.link((zones, "zones"), self.node(obj), "zones")
        return self.uids[_key(obj)], AIR

    def branch_of(self, part) -> str:
        """Plant loop of a built-in coil; the coil itself if it shares its branch, as such coils cannot be joined."""
        loop = _value(part.plantLoop())
        if loop is None:
            return ""
        for branch in loop.demandSplitter().outletModelObjects():
            path = loop.demandComponents(branch.to_HVACComponent().get(), loop.demandMixer())
            if any(_key(x) == _key(part) for x in path):
                others = [x for x in self.path(path) if _key(x) != _key(part) and _idd(x) not in PLUMBING]
                return _key(part) if others else _key(loop)
        return _key(part)

    @staticmethod
    def without_zone(name: str, zone: str) -> str:
        """The name of a component without that of its zone."""
        return re.sub(rf"(^|\s){re.escape(zone)}(?=\s|$)", "", name).strip()

    def name_group(self, uid: str, names: list[str]):
        """Name a node like the objects it stands for if they have the same name apart from a number."""
        found = set(names) if len(set(names)) == 1 else {_unnumbered(n) for n in names}
        if len(found) == 1 and (name := found.pop()):
            old = self.nodes[uid]
            self.nodes[uid] = replace(old, name=name)

    # --- streams

    def link(self, source: tuple[str, str], target: str, key: str):
        """Link an output to an input, below the links that are there."""
        self.links.append(LinkSpec(*source, target, key, self.counts[target, key]))
        self.counts[target, key] += 1

    def path(self, components) -> list:
        """Components in the order of the flow, with the setpoint managers of the nodes between them."""
        out = []
        for x in components:
            node = _value(x.to_Node())
            if node is None:
                out.append(x)
            else:
                managers = self.sorted(node.setpointManagers())
                self.seen |= {_key(m) for m in managers if m.nameString().endswith(FILLED)}
                out += [m for m in managers if not m.nameString().endswith(FILLED)]
        return out

    def elements(self, components, medium: str, loop=None, side: str = "") -> list[tuple[str, str]]:
        """``(node, socket)`` of everything on a path that has a node."""
        out = []
        for x in self.path(components):
            if _idd(x) in PLUMBING:
                continue
            obj = self.concrete(x)
            if obj is None:
                self.leave_out(x)
                continue
            if _key(obj) not in self.uids and self.inside(obj):
                continue  # belongs to equipment that is left out
            role = C.types()[self.known[_idd(obj)]].role
            key = medium
            if role == C.WATER_WATER:
                key = SUPPLY_WATER if side == SUPPLY else DEMAND_WATER
                second = _value(obj.secondaryPlantLoop())
                if side == DEMAND and (second is None or _key(second) != _key(loop)):
                    self.notes.append(f"{obj.nameString()}: heat recovery to {loop.nameString()} left out")
                    continue
            elif role == C.AIR_AIR:
                key = side
            elif self.misplaced(obj, C.ZONE_EQUIPMENT, *([C.UNITARY] if side in (OUTDOOR_AIR, RELIEF_AIR) else ())):
                continue
            out.append((self.node(obj), key))
        return out

    @staticmethod
    def inside(obj) -> bool:
        """True for a part of another component."""
        return any(
            getattr(obj, name)().is_initialized()
            for name in ("containingHVACComponent", "containingZoneHVACComponent", "containingStraightComponent")
            if hasattr(obj, name)
        )

    def chain(self, elements: list, start=None):
        """Link elements one after the other; returns the last one."""
        for element in elements:
            if start:
                self.link(start, *element)
            start = element
        return start

    def plant_side(self, loop, side: str):
        """One side of a plant loop with its parallel branches."""
        target = self.node(loop)
        if side == SUPPLY:
            find, splitter, mixer = loop.supplyComponents, loop.supplySplitter(), loop.supplyMixer()
            inlet, outlet = loop.supplyInletNode(), loop.supplyOutletNode()
        else:
            find, splitter, mixer = loop.demandComponents, loop.demandSplitter(), loop.demandMixer()
            inlet, outlet = loop.demandInletNode(), loop.demandOutletNode()
        before = self.elements(find(inlet, splitter), WATER, loop, side)
        after = self.elements(find(mixer, outlet), WATER, loop, side)
        branches, bypass = [], None
        for item in splitter.outletModelObjects():
            path = find(item.to_HVACComponent().get(), mixer)
            branch = self.elements(path, WATER, loop, side)
            pipes = [x for x in path if _idd(x) == "OS_Pipe_Adiabatic"]
            real = [e for e in branch if C.types()[self.nodes[e[0]].type].role != C.SETPOINT]
            if not real and pipes:
                bypass = bypass or pipes[0]
            if branch and branch not in branches:  # a built-in coil has a branch in every zone
                branches.append(branch)
        if not branches:
            if elements := [*before, *after]:
                self.link(self.chain(elements), target, side)
            return
        if len(branches) == 1 and bypass is None:
            self.link(self.chain([*before, *branches[0], *after]), target, side)
            return
        start = self.chain(before)
        if after:
            joint = self.add(MIXER)
            ends = joint, WATER
            self.link(self.chain(after, (joint, WATER)), target, side)
        else:
            ends = target, side
        for branch in branches:
            self.link(self.chain(branch, start), *ends)
        if bypass is not None:
            pipe = start or (self.node(bypass.to_PipeAdiabatic().get()), WATER)
            self.link(pipe, *ends)

    def air_loop(self, loop):
        """Supply components, outdoor air system and terminals of an air loop."""
        target = self.node(loop)
        splitter = _value(loop.supplySplitter())
        start = None
        if splitter is not None:
            start = self.chain(self.elements(loop.supplyComponents(loop.supplyInletNode(), splitter), AIR))
        for key, outlet in zip(DUCTS, loop.supplyOutletNodes(), strict=False):
            path = loop.supplyComponents(splitter or loop.supplyInletNode(), outlet)
            if end := self.chain(self.elements(path, AIR), start):
                self.link(end, target, key)
            elif splitter is not None:
                self.notes.append(f"{loop.nameString()}: nothing in one of the two ducts, left out")
        system = _value(loop.airLoopHVACOutdoorAirSystem())
        if system is not None:
            self.outdoor_stream(system, system.oaComponents(), OUTDOOR_AIR)
            # drawn from outdoors to the system like the outdoor air, against the flow
            self.outdoor_stream(system, reversed(system.reliefComponents()), RELIEF_AIR)
        terminals, bare = {}, []
        for zone in self.sorted(loop.thermalZones()):
            own = [x for x in zone.airLoopHVACTerminals() if _key(x.airLoopHVAC().get()) == _key(loop)]
            terminals |= {self.uids[_key(x)]: None for x in own if _key(x) in self.uids}
            if not own:
                bare.append(zone.nameString())
        for uid in terminals:
            plenums = self.plenums.get(uid, {})
            if SUPPLY_PLENUM in plenums:
                self.link(self.plenum(plenums[SUPPLY_PLENUM]), uid, SUPPLY_PLENUM)
            if DEMAND not in plenums:
                self.link((uid, AIR), target, DEMAND)
                continue
            first = _key(plenums[DEMAND]) not in self.uids
            back = self.plenum(plenums[DEMAND])
            self.link((uid, AIR), back[0], AIR)
            if first:
                self.link(back, target, DEMAND)
        if bare:
            self.notes.append(f"{loop.nameString()}: no air terminal in {listed(bare)}, connection left out")

    def outdoor_stream(self, system, components, key: str):
        """Components in the outdoor or relief air."""
        items = [x for x in components if _key(x) != _key(system)]
        for x in items:
            node = _value(x.to_Node())
            for manager in node.setpointManagers() if node is not None else ():
                self.seen.add(_key(manager))
                self.put_aside(f"{manager.nameString()}: setpoint in the outdoor or relief air left out", manager)
        elements = self.elements([x for x in items if not x.to_Node().is_initialized()], AIR, side=key)
        if elements:
            self.link(self.chain(elements), self.node(system), key)

    def sweep(self):
        """List the components no node was made for."""
        loose = []
        for obj in self.sorted(self.model.getHVACComponents()):
            if _key(obj) in self.seen or _idd(obj) in PLUMBING | self.owned or self.inside(obj):
                continue
            if _idd(obj) in self.known:
                loose.append(obj)
            else:
                self.leave_out(obj)
        if loose:
            self.put_aside(f"Not connected and left out: {listed([x.nameString() for x in loose])}", *loose)
