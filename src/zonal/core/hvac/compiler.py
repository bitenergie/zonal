"""Build the OpenStudio objects of an `HvacSpec` in a model that already has its thermal zones.

Nothing the user drew raises an exception: problems become warnings, and loops or equipment that cannot be built
correctly are left out as a whole. The order of the steps matters, see `_Compiler.run`.
"""

from __future__ import annotations

from collections.abc import Callable
from itertools import pairwise

from ..inspector import schedule_rules
from ..inspector.inspector_schema import AUTOCALC, BOOL, FLOAT, INT, REF
from ..osm.heat_source import source_of
from . import catalog as C
from . import factory, results
from .overrides import RADIANT_SURFACES, SENSOR, SENSOR_PLACES, THERMOSTAT, WATER_COOLED
from .sockets import DEMAND, SUPPLY, THERMAL_ZONES
from .spec import AUTOSIZE, HvacSpec
from .topology import (
    CONTROL_ZONE,
    MIXED_AIR,
    Facts,
    Loop,
    Side,
    Streams,
    analyse,
    has_hot_duct,
    message,
    scheme_slot,
)

# Errors after which a loop, or a terminal or piece of equipment, would be built wrongly
BREAKS_LOOP = {
    "RING",
    "TWO_SPLITTERS",
    "WRONG_SIDE",
    "PART_IN_SERIES",
    "TWO_USES",
    "EMPTY_DUCT",
    "DUCT_SETPOINT",
    "UNIT_IN_DUCT",
    "OUTDOOR_AIR_IN_DUCT",
    "WRONG_TERMINAL",
}
BREAKS_HOST = {"WRONG_PART", "EMPTY_PART", "NO_COIL", "NO_ZONES", "NO_OUTDOOR_UNIT", "PUMP_POWER", "TWO_USES"}
BREAKS_HOST |= {"FLOWS_TOGETHER", "PART_NOT_AUTOSIZED", "NO_FLOW_RATE", "ZONE_HUMIDISTAT"}
BREAKS_HOST |= {"FAN_SWITCHES_OFF", "HIGH_BELOW_LOW"}
BREAKS_NODE = {
    "NOT_IN_LOOP",
    "MIXED_AIR_AT_END",
    "MISSING_VALUE",
    "NO_HUMIDITY_SETPOINT",
    "FAN_CANNOT_CYCLE",
    "NO_INDOOR_UNIT",
    "MASTER_ZONE",
    "PART_LOAD",
    "PLENUM_ZONES",
    "WRONG_CONTROL",
    "WRONG_CONTROL_ZONE",
    "TWO_NIGHT_CYCLES",
    "TWO_SCHEMES",
    "EMPTY_SCHEME",
    "SCHEME_LIMITS",
}  # EnergyPlus stops at a water coil without water

_OUTLETS = {  # (role, medium or side) -> method that returns what follows the component
    (C.WATER_AIR, "air"): "airOutletModelObject",
    (C.WATER_AIR, "water"): "waterOutletModelObject",
    (C.WATER_WATER, SUPPLY): "supplyOutletModelObject",
    (C.WATER_WATER, DEMAND): "demandOutletModelObject",
    (C.OUTDOOR_AIR, "air"): "mixedAirModelObject",
}
FILLED = "Zonal Default Setpoint"  # end of the name of a setpoint manager nobody drew
ZONE_PREFIX = "SizingZone."  # fields of a Thermal Zones node


def schedule_range(schedule) -> tuple[float, float] | None:
    """Lowest and highest value of all days of an OpenStudio schedule, None if its class is not known here."""
    constant, ruleset, compact = (
        getattr(schedule, f"to_Schedule{kind}")() for kind in ("Constant", "Ruleset", "Compact")
    )
    values = []
    if constant.is_initialized():
        values = [constant.get().value()]
    elif ruleset.is_initialized():
        rs = ruleset.get()
        days = [rs.defaultDaySchedule(), *(r.daySchedule() for r in rs.scheduleRules())]
        days += [
            getattr(rs, name[0].lower() + name[1:] + "Schedule")() for _, name in schedule_rules.EXTRA_DAYS.values()
        ]
        values = [v for day in days for v in day.values()]
    elif compact.is_initialized():
        texts = [
            g.getString(0).get().strip() for g in compact.get().extensibleGroups() if g.getString(0).is_initialized()
        ]
        for before, text in pairwise(texts):  # a value follows each "Until: 18:00"
            if before.lower().startswith("until"):
                try:
                    values.append(float(text))
                except ValueError:
                    return None
    return (min(values), max(values)) if values else None


def heated_surfaces(zones) -> dict[str, tuple]:
    """`topology.Facts.heated` of model zones: their surfaces with a heat source, by names of zones and spaces."""
    found = {}
    for zone in zones:
        slabs = []
        for surface in (s for space in zone.spaces() for s in space.surfaces()):
            if source_of(surface) is not None:
                other = surface.adjacentSurface()
                sides = [surface, *([other.get()] if other.is_initialized() else [])]
                slabs.append((surface.surfaceType(), min(s.nameString() for s in sides)))
        found |= dict.fromkeys((x.nameString() for x in (zone, *zone.spaces())), tuple(slabs))
    return found


def served_by_air(spec: HvacSpec) -> set[str]:
    """Names of the zones that get an air terminal from the specification, and of the plenums."""
    topology = analyse(spec)
    served = {
        zone
        for loop in topology.loops
        if loop.type == "AirLoopHVAC"
        for uid in loop.demand.nodes
        for zone in topology.zones.get(uid, ())
    }
    return served | set(topology.plenum_zones.values())


def compile_spec(
    openstudio,
    model,
    spec: HvacSpec,
    warn: Callable[[str], None],
    schedule: Callable,
    frequency: str = "",
    made: dict | None = None,
) -> int:
    """Create everything in `spec`.

    Args:
        openstudio: The openstudio module.
        model: Model with its final thermal zones; ideal air loads must be set already, since switching them on
            removes all other equipment.
        spec: What to build.
        warn: Called with the text of every problem.
        schedule: Schedule name -> schedule of the model or None.
        frequency: How often EnergyPlus reports the results of the systems (`results.FREQUENCIES`), "" = never.
        made: Gets every object: (node, zone or None) -> object.

    Returns:
        Number of components created.
    """
    compiler = _Compiler(openstudio, model, spec, warn, schedule)
    compiler.run()
    outlets = compiler.name_outlets()
    if frequency:
        results.request(openstudio, model, spec, outlets, frequency)
    if made is not None:
        made |= {**compiler.made, **{(uid, None): loop for uid, loop in compiler.loops.items()}}
    return len(compiler.made)


class _Compiler:
    """State of one `compile_spec` call."""

    def __init__(self, openstudio, model, spec: HvacSpec, warn, schedule):
        self.os, self.osm, self.model = openstudio, openstudio.model, model
        self.warn, self.schedule = warn, schedule
        self.nodes = {n.uid: n for n in spec.nodes}
        self.curves = {c.name: c for c in spec.curves}
        self.made_curves: dict[str, object] = {}
        self.topology = analyse(spec, self.facts())
        self.made: dict[tuple[str, str | None], object] = {}  # (uid, zone or None) -> object
        self.loops: dict[str, object] = {}
        self.setpoints: list[tuple[str, str | None, Callable]] = []  # manager, zone, finds its node at the end
        self.zones: dict[str, object] = {}
        self.left_out: set[str] = set()  # nodes that are not built
        self.filled: set[str] = set()  # mixed air setpoints that have their duct

    def run(self):
        """All steps in the order OpenStudio needs."""
        for issue in self.topology.issues:
            self.warn(message(issue, self.name))
        self.find_zones()
        self.find_left_out()
        loops = [x for x in self.topology.loops if x.uid not in self.left_out]
        for loop in loops:
            self.guard(loop.uid, self.make_loop, loop)
        for uid in self.topology.parts:
            for zone in self.copies(uid):
                self.guard(uid, self.make_host, uid, zone)
        plants = [x for x in loops if x.type != "AirLoopHVAC"]
        # All supply sides first: a chiller has to be on its own loop before it is linked to a condenser loop
        for loop in plants:
            self.guard(loop.uid, self.plant_side, loop, SUPPLY, loop.supply)
        for loop in plants:
            self.guard(loop.uid, self.plant_side, loop, DEMAND, loop.demand)
        for loop in plants:
            self.guard(loop.uid, self.restore_fluid, loop)
        for loop in loops:
            if loop.type == "AirLoopHVAC":
                self.guard(loop.uid, self.air_loop, loop)
        for uid in self.topology.zones:
            if self.role(uid) == C.ZONE_EQUIPMENT:
                self.guard(uid, self.place_equipment, uid)
        for uid in self.topology.indoor:
            if uid not in self.left_out:
                self.guard(uid, self.connect_indoor_units, uid)
        for loop in loops:
            for uid in self.topology.controls[loop.uid]:
                if uid not in self.left_out:
                    self.guard(uid, self.place_control, uid, loop)
        for uid, zone, node in self.setpoints:  # now that every node has its final place
            self.guard(uid, self.place_setpoint, uid, zone, node)
        for loop in loops:
            if loop.dual_duct:
                self.guard(loop.uid, self.fill_setpoints, loop)
        for uid in self.nodes:
            self.guard(uid, self.water_coil_fields, uid)
        self.zone_fields()

    # --- small helpers

    def guard(self, uid: str, step: Callable, *args):
        """Run one step; an exception of OpenStudio costs this component only."""
        try:
            step(*args)
        except Exception as e:
            self.warn(f"{self.name(uid)}: {str(e).splitlines()[0]}")

    def name(self, uid: str, zone: str | None = None) -> str:
        """Name of the OpenStudio object, see `catalog.object_name`."""
        return C.object_name(self.nodes[uid], zone)

    def role(self, uid: str) -> str:
        """Role of the component, "" if it has none."""
        t = C.types().get(self.nodes[uid].type)
        return t.role if t else ""

    def expect(self, done, uid: str, what: str):
        """OpenStudio returns False instead of raising."""
        if not done:
            self.warn(f"{self.name(uid)}: OpenStudio refused to {what}")
        return done

    def facts(self) -> Facts:
        """What the checks need to know about the model."""
        zones = self.model.getThermalZones()

        def names(having):
            return frozenset(x.nameString() for z in zones if having(z) for x in (z, *z.spaces()))

        radiant = any(C.field_of(n.type, RADIANT_SURFACES) for n in self.nodes.values())
        return Facts(
            names(lambda z: z.thermostat().is_initialized()),
            bool(len(self.model.getDesignDays())),
            humidistats=names(lambda z: z.zoneControlHumidistat().is_initialized()),
            heated=heated_surfaces(zones) if radiant else None,
            schedules=self.schedule_ranges(),
        )

    def schedule_ranges(self) -> dict[str, tuple[float, float]]:
        """`topology.Facts.schedules` for the schedules the nodes use."""
        found = {name: self.schedule(name) for n in self.nodes.values() for name in C.schedules_of(n)}
        ranges = {name: schedule_range(s) for name, s in found.items() if s is not None}
        return {name: r for name, r in ranges.items() if r}

    def find_zones(self):
        """Look the zones up once; report the missing ones.

        The name of a space will do as well: zones made on export get names that are not known before.
        """
        t = self.topology
        for name in dict.fromkeys(
            z for zones in (*t.zones.values(), *t.control_zones.values(), t.plenum_zones.values()) for z in zones
        ):
            found = self.model.getThermalZoneByName(name)
            if not found.is_initialized():
                space = self.model.getSpaceByName(name)
                found = space.get().thermalZone() if space.is_initialized() else found
            if found.is_initialized():
                self.zones[name] = found.get()
            else:
                self.warn(f"HVAC: thermal zone '{name}' does not exist")

    def find_left_out(self):
        """Collect the nodes that cannot be built, and what depends on them."""
        t, out = self.topology, self.left_out
        for issue in t.issues:
            if issue.code in BREAKS_HOST:
                out |= {u for x in issue.uids if (u := t.hosts.get(x, x)) in t.parts}
            elif issue.code in ("HEATED_TWICE", "PLENUM_CONDITIONED") or (
                issue.code == "NO_HEAT_SOURCE" and not t.zones[issue.uids[0]]
            ):
                out.add(issue.uids[0])  # the other system stays; without a heat source if there is no zone left
        nodes = {uid for issue in t.issues if issue.code in BREAKS_NODE for uid in issue.uids}
        # A setpoint with a wrong control zone stays, else its loop had none: `keep_control_zone` takes another zone
        lost = {i.uids[0] for i in t.issues if i.code == "WRONG_CONTROL_ZONE"}
        nodes -= {u for u in lost if self.role(u) == C.SETPOINT}
        out |= {u for u in nodes if self.role(u) != C.LOOP}
        inside = {x.uid: {x.uid, *x.supply.nodes, *x.demand.nodes, *t.controls[x.uid]} for x in t.loops}
        for nodes in inside.values():
            for system in [u for u in nodes if u in t.outdoor]:
                nodes |= {*t.outdoor[system].outdoor, *t.outdoor[system].relief}
        for issue in t.issues:
            if issue.code in BREAKS_LOOP:
                out |= {loop for loop, nodes in inside.items() if nodes & set(issue.uids)}
        # An air loop without its unitary system has neither fan nor coils
        units = {u for u in t.parts if self.role(u) == C.UNITARY}
        units = {u for u in units if u in out or out & set(t.parts[u].values())}
        out |= units | {loop for loop, nodes in inside.items() if nodes & units}
        for loop in [x for x in inside if x in out]:
            self.warn(f"{self.name(loop)}: left out because of these problems")
            out |= inside[loop]
        for part, host in t.hosts.items():
            if host in out or part in out:
                out |= {part, host}
        for unit, indoor in t.indoor.items():
            if unit in out:
                out |= {x for u in indoor for x in (u, *t.parts[u].values())}
            elif not any(self.copies(u) for u in indoor):
                out.add(unit)
        plenums, used = [u for u in self.nodes if self.role(u) == C.PLENUM], set()
        for uid in plenums:
            zone = self.zones.get(t.plenum_zones.get(uid))
            key = str(zone.handle()) if zone else None
            if key is None or key in used:  # its zone does not exist or is another plenum already
                out.add(uid)
            used.add(key)
        for host in [u for u in (*t.indoor, *t.zones, *plenums) if u in out]:
            self.warn(f"{self.name(host)}: left out")

    def copies(self, uid: str) -> list[str | None]:
        """Zones a component is created for; [None] if it exists once."""
        if uid in self.left_out:
            return []
        host = self.topology.hosts.get(uid, uid)
        if host not in self.topology.zones:
            return [None]
        return [z for z in self.topology.zones[host] if z in self.zones]

    # --- objects and their values

    def make(self, uid: str, zone: str | None = None, parts: dict | None = None, dual_duct: bool = False):
        """The object of a node, created on first use."""
        if (uid, zone) not in self.made:
            node = self.nodes[uid]
            obj = factory.create(self.os, self.model, node.type, parts, dual_duct)
            obj.setName(self.name(uid, zone))
            self.made[uid, zone] = obj
            self.own_fields(uid, obj)
        return self.made[uid, zone]

    def make_loop(self, loop: Loop):
        """A loop with its sizing object."""
        self.loops[loop.uid] = self.make(loop.uid, dual_duct=loop.dual_duct)

    def restore_fluid(self, loop: Loop):
        """Boilers and other components set the fluid of their loop to water when they are added."""
        fluid = self.nodes[loop.uid].fields.get("fluidType")
        if fluid:
            self.loops[loop.uid].setFluidType(str(fluid))

    def make_host(self, uid: str, zone: str | None):
        """A terminal or a piece of zone equipment for one zone, or a unitary system, with its parts."""
        linked = self.topology.parts[uid]
        obj = self.make(uid, zone, {slot: self.make(part, zone) for slot, part in linked.items()})
        for slot in C.types()[self.nodes[uid].type].parts:
            if slot.key not in linked:  # made by the factory with a name of its own, or left out
                part = getattr(obj, slot.getter)()
                if hasattr(part, "is_initialized"):
                    part = part.get() if part.is_initialized() else None
                if part is not None:
                    part.setName(f"{self.name(uid, zone)} {slot.label}")
        if zone:
            for x in (uid, *linked.values()):
                self.follow_thermostat(x, zone)

    def follow_thermostat(self, uid: str, zone: str):
        """A radiant system without a schedule of its own has the setpoints of the thermostat in its zone."""
        node, thermostat = self.nodes[uid], self.zones[zone].thermostatSetpointDualSetpoint()
        for (name, key), method in THERMOSTAT.items():
            if name == node.type and not node.fields.get(key) and thermostat.is_initialized():
                schedule = getattr(thermostat.get(), method)()
                if schedule.is_initialized():
                    getattr(self.made[uid, zone], self.type_field(uid, key).setter)(schedule.get())

    def own_fields(self, uid: str, obj):
        """Values of a new object and of the objects it owns; those of water coil controllers come at the end."""
        node = self.nodes[uid]
        own, owned = {}, {}
        for key, value in node.fields.items():
            type_name, dot, field = key.rpartition(".")
            if dot:
                owned.setdefault(type_name, {})[field] = value
            else:
                own[key] = value
        own.pop(SENSOR, None)  # set when the loop is complete
        if self.role(uid) == C.OUTDOOR_UNIT and any(
            uid in (*x.supply.nodes, *x.demand.nodes) for x in self.topology.loops
        ):
            own |= WATER_COOLED
        if node.type == "SetpointManagerScheduled":
            own = self.scheduled_setpoint(uid, obj, own)
        self.set_fields(obj, C.types()[node.type], own, obj.nameString())
        for type_name, values in owned.items():
            if type_name != "ControllerWaterCoil":
                self.owned_fields(obj, type_name, values)

    def owned_fields(self, owner, type_name: str, values: dict):
        """Values of an object that belongs to another one, e.g. the sizing of a loop."""
        label = owner.nameString()
        t = C.types().get(type_name)
        obj = factory.owned(owner, type_name, self.os) if t and t.owners else None
        if obj is None:
            self.warn(f"{label}: has no {t.label if t else type_name}, its values are ignored")
        else:
            self.set_fields(obj, t, values, f"{label} {t.label}")

    def set_fields(self, obj, t: C.HvacType, values: dict, label: str):
        """Set values in the order of the catalogue."""
        for f in t.fields:
            if f.key in values:
                value = values[f.key]
                try:
                    done = self.set_field(obj, f, value, label)
                except (TypeError, ValueError):
                    done = False
                if done is False:
                    self.warn(f"{label}: could not set {f.label} to {value!r}")
        for key in values.keys() - {f.key for f in t.fields}:
            self.warn(f"{label}: unknown field '{key}'")

    def set_field(self, obj, f: C.HvacField, value, label: str):
        """Set one value; False if it was refused."""
        if value == AUTOSIZE:
            return getattr(obj, f.auto_setter)() if f.auto_setter else False
        if f.kind == REF:
            if not value:
                return True
            if f.ref == "curve":
                return self.set_curve(obj, f, value)
            value = self.reference(f.ref, value)
            if value is None:
                return False
        elif f.kind in (FLOAT, AUTOCALC):
            value = round(value) if f.whole else float(value)
        elif f.kind == INT:
            value = int(value)
        elif f.kind == BOOL:
            value = bool(value)
        else:
            value = str(value)
        return getattr(obj, f.setter)(value)

    def reference(self, kind: str, name: str):
        """Object another one refers to by name, None if it does not exist."""
        if kind == "schedule":
            built_in = factory.BUILT_IN_SCHEDULES.get(name)
            return getattr(self.model, built_in)() if built_in else self.schedule(name)
        found = self.model.getThermalZoneByName(name)
        return found.get() if found.is_initialized() else None

    def set_curve(self, obj, f: C.HvacField, name: str):
        """Use a curve of the specification, made on first use, and remove the one it replaces.

        The check of the system has told about a curve that is missing or does not fit: the default one stays.
        """
        spec = self.curves.get(name)
        if spec is None or spec.type not in f.curves:
            return True
        if name not in self.made_curves:
            curve = self.made_curves[name] = getattr(self.osm, spec.type)(self.model)
            curve.setName(name)
            self.set_fields(curve, C.curve_types()[spec.type], spec.values, name)
        old = getattr(obj, f.key)()
        if hasattr(old, "is_initialized"):
            old = old.get() if old.is_initialized() else None
        done = getattr(obj, f.setter)(self.made_curves[name])
        if old is not None and old.directUseCount() == 0:
            old.remove()
        return done

    def scheduled_setpoint(self, uid: str, obj, values: dict) -> dict:
        """Schedule and control variable go together: OpenStudio refuses a schedule of another quantity.

        Without a schedule the setpoint is the design temperature of the loop.
        """
        variable = values.get("controlVariable", "Temperature")
        name = values.get("schedule")
        schedule = self.schedule(name) if name else None
        if name and schedule is None:
            self.warn(f"{self.name(uid)}: schedule '{name}' not found")
        placeholder = obj.schedule()
        if schedule is None:
            if "Temperature" not in variable:
                self.warn(f"{self.name(uid)}: {variable} needs a schedule")
                variable = "Temperature"
            schedule = self.osm.ScheduleRuleset(self.model, self.design_temperature(uid))
            schedule.setName(f"{self.name(uid)} Schedule")
        self.expect(obj.setControlVariableAndSchedule(variable, schedule), uid, "use this schedule")
        if placeholder.directUseCount() == 0:
            placeholder.remove()
        return {k: v for k, v in values.items() if k not in ("controlVariable", "schedule")}

    def design_temperature(self, uid: str) -> float:
        """Supply temperature the loop of a setpoint manager is sized for."""
        loop = next(x for x in self.topology.loops if uid in (*x.supply.nodes, *x.demand.nodes))
        obj = self.loops[loop.uid]
        if loop.dual_duct and uid in loop.supply.branches[0] and self.has_hot_duct(loop):
            return obj.sizingSystem().centralHeatingDesignSupplyAirTemperature()
        if loop.type == "AirLoopHVAC":
            return obj.sizingSystem().centralCoolingDesignSupplyAirTemperature()
        return obj.sizingPlant().designLoopExitTemperature()

    def water_coil_fields(self, uid: str):
        """A water coil has its controller only now that it is on an air loop and a plant."""
        prefix = "ControllerWaterCoil."
        values = {k[len(prefix) :]: v for k, v in self.nodes[uid].fields.items() if k.startswith(prefix)}
        if values:
            for obj in [o for (u, _zone), o in self.made.items() if u == uid]:
                self.owned_fields(obj, "ControllerWaterCoil", values)

    def zone_fields(self):
        """Zone sizing, entered on the Thermal Zones nodes."""
        for uid, node in self.nodes.items():
            values = {k.removeprefix(ZONE_PREFIX): v for k, v in node.fields.items()}
            if node.type == THERMAL_ZONES and values:
                for zone in [self.zones[z] for z in node.zones if z in self.zones]:
                    self.guard(uid, self.owned_fields, zone, "SizingZone", values)

    # --- places

    def name_outlets(self) -> list[str]:
        """Name the nodes behind the components after them, so that their results can be found; returns the names."""
        names = []

        def rename(node, name):
            node.setName(name)
            names.append(node.nameString())

        for (uid, zone), obj in self.made.items():
            for key, stream in results.outlets(self.nodes[uid].type).items():
                node = results.outlet_node(self.nodes[uid].type, key, obj)
                if node is not None:
                    rename(node, results.outlet_name(self.name(uid, zone), stream))
        for uid, loop in self.loops.items():
            if self.nodes[uid].type == "AirLoopHVAC":
                rename(loop.supplyInletNode(), f"{self.name(uid)} {results.RETURN}")
        return names

    def outlet(self, uid: str, obj, side: str, medium: str):
        """Node behind a component."""
        role = self.role(uid)
        method = _OUTLETS.get((role, side)) or _OUTLETS.get((role, medium)) or "outletModelObject"
        if not hasattr(obj, method):  # AirLoopHVACUnitarySystem is also zone equipment for OpenStudio
            return obj.outletNode().get()
        return getattr(obj, method)().get().to_Node().get()

    def put(self, uid: str, obj, node):
        """Insert a component at a node."""
        return self.expect(obj.addToNode(node), uid, f"place it at {node.nameString()}")

    def plant_side(self, loop: Loop, name: str, side: Side):
        """Components of one side of a plant loop."""
        obj = self.loops[loop.uid]
        supply = name == SUPPLY
        inlet = obj.supplyInletNode() if supply else obj.demandInletNode()
        outlet = obj.supplyOutletNode() if supply else obj.demandOutletNode()
        # Behind the inlet every component goes in front of the ones added before
        for uid in reversed(self.equipment(side.before)):
            self.put(uid, self.make(uid), inlet)
        for branch in side.branches:
            self.plant_branch(obj, name, branch)
        for uid in self.equipment(side.after):
            self.put(uid, self.make(uid), outlet)
        mixer = obj.supplyMixer() if supply else obj.demandMixer()
        self.note_setpoints(side.before, name, "water", lambda: inlet)
        self.note_setpoints(side.after, name, "water", lambda: mixer.outletModelObject().get().to_Node().get())

    def plant_branch(self, loop, side: str, branch: tuple[str, ...]):
        """One parallel branch; a built-in coil gets one for every zone."""
        add = loop.addSupplyBranchForComponent if side == SUPPLY else loop.addDemandBranchForComponent
        equipment = self.equipment(branch)
        if not equipment:
            if all(u in self.left_out for u in branch) and branch:
                return
            pipe = self.osm.PipeAdiabatic(self.model)
            pipe.setName(f"{loop.nameString()} Bypass")
            add(pipe)
            self.note_setpoints(branch, side, "water", lambda: pipe.outletModelObject().get().to_Node().get())
            return
        for zone in self.copies(equipment[0]):
            node = None
            for uid in equipment:
                obj = self.make(uid, zone)
                if node is None:
                    self.expect(add(obj), uid, f"put it on {loop.nameString()}")
                else:
                    self.put(uid, obj, node)
                node = self.outlet(uid, obj, side, "water")
            self.note_setpoints(branch, side, "water", zone=zone)

    def air_loop(self, loop: Loop):
        """Supply components, outdoor air system, terminals and plenums of an air loop."""
        obj = self.loops[loop.uid]
        chain = loop.supply.nodes
        if loop.dual_duct:
            outlets = obj.supplyOutletNodes()
            self.air_supply(loop.supply.before, lambda: obj.supplySplitterInletNode().get(), obj.supplyInletNode)
            for i, duct in enumerate(loop.supply.branches):
                self.air_supply(duct, lambda n=outlets[i]: n, lambda i=i: obj.supplySplitterOutletNodes()[i])
        else:
            self.air_supply(chain, obj.supplyOutletNode, obj.supplyInletNode)
        for uid in (u for branch in loop.demand.branches for u in branch):
            for zone in self.copies(uid):
                terminal, tz = self.make(uid, zone), self.zones[zone]
                self.no_ideal_loads(tz)
                # `addBranchForZone` would take the zone away from its other loops
                add = obj.multiAddBranchForZone if len(tz.airLoopHVACs()) else obj.addBranchForZone
                if self.expect(add(tz, terminal), uid, f"serve {zone}"):
                    self.place_plenums(uid, tz, obj)
        for uid in self.equipment(chain):
            if zone := self.zones.get(self.topology.unit_zones.get(uid)):
                setter = self.type_field(uid, CONTROL_ZONE[self.nodes[uid].type]).setter
                self.expect(getattr(self.make(uid), setter)(zone), uid, f"follow {zone.nameString()}")

    def air_supply(self, chain: tuple[str, ...], end: Callable, start: Callable):
        """Components in the supply air one behind the other; `end` and `start` find the nodes around them."""
        for uid in self.equipment(chain):
            part = self.make(uid)
            if self.put(uid, part, end()) and uid in self.topology.outdoor:
                self.outdoor_streams(part, self.topology.outdoor[uid])
        self.note_setpoints(chain, SUPPLY, "air", start)

    def place_plenums(self, terminal: str, zone, loop):
        """Lead the air of a zone through the plenums of its terminal."""
        supply, back = self.topology.plenums[terminal]
        node_type = self.osm.Node.iddObjectType()
        for uid, path in (
            (supply, lambda: loop.demandComponents(loop.zoneSplitter(), zone, node_type)),
            (back, lambda: loop.demandComponents(zone, loop.zoneMixer(), node_type)),
        ):
            if uid is None or uid in self.left_out:
                continue
            if (uid, None) not in self.made:
                own = self.zones[self.topology.plenum_zones[uid]]
                self.no_ideal_loads(own)
                self.expect(self.make(uid).setThermalZone(own), uid, f"use {own.nameString()}")
            self.put(uid, self.make(uid), path()[0].to_Node().get())

    def has_hot_duct(self, loop: Loop) -> bool:
        """Whether the first of its two ducts is for heating."""
        return has_hot_duct(self.nodes[u].type for branch in loop.demand.branches for u in branch)

    def fill_setpoints(self, loop: Loop):
        """Setpoints between the components of two ducts: OpenStudio makes them for the first duct only.

        What both ducts share follows the cold one, so the economizer and a preheating coil do not aim at the hot air.
        """
        obj = self.loops[loop.uid]
        temperature = lambda node: [m for m in node.setpointManagers() if m.controlVariable() == "Temperature"]
        for outlet in reversed(obj.supplyOutletNodes()):
            path = list(obj.supplyComponents(obj.supplyInletNode(), outlet))
            fans = [i for i, x in enumerate(path) if x.iddObjectType().valueName().startswith("OS_Fan")]
            fan, at_end = fans[-1] if fans else -1, temperature(outlet)
            around = [path[fan + i].to_Node().get() for i in (-1, 1)] if fans else []
            for i, node in enumerate(x.to_Node() for x in path[1:-1]):
                if not node.is_initialized() or not at_end:
                    continue
                node = node.get()
                managers = [m for m in temperature(node) if m.to_SetpointManagerMixedAir().is_initialized()]
                if not temperature(node):
                    if i + 1 < fan:
                        managers = [self.osm.SetpointManagerMixedAir(self.model)]
                    else:
                        managers = [at_end[0].clone(self.model).to_SetpointManager().get()]
                    managers[0].addToNode(node)
                    managers[0].setName(f"{node.nameString()} {FILLED}")
                for manager in (m.to_SetpointManagerMixedAir() for m in managers):
                    if manager.is_initialized() and str(manager.get().handle()) not in self.filled:
                        self.filled.add(str(manager.get().handle()))
                        manager.get().setReferenceSetpointNode(outlet)
                        if around:
                            manager.get().setFanInletNode(around[0])
                            manager.get().setFanOutletNode(around[1])

    def outdoor_streams(self, system, streams: Streams):
        """Components in the outdoor and relief air.

        At the outdoor node a new component goes in front of the others, at the relief node behind them. Heat recovery
        enters both streams at once, so the relief components before it have to be there already.
        """
        relief = list(streams.relief)

        def add_relief(until=None):
            while relief and relief[0] != until:
                uid = relief.pop(0)
                if uid not in streams.outdoor:
                    self.put(uid, self.make(uid), system.outboardReliefNode().get())

        for uid in reversed(streams.outdoor):
            if uid in relief:
                add_relief(until=uid)
            self.put(uid, self.make(uid), system.outboardOANode().get())
        add_relief()

    def no_ideal_loads(self, zone):
        """Ideal air loads and other equipment exclude each other."""
        if zone.useIdealAirLoads():
            zone.setUseIdealAirLoads(False)
            self.warn(f"{zone.nameString()}: ideal air loads switched off, the zone has HVAC equipment")

    def place_equipment(self, uid: str):
        """Zone equipment in its zones."""
        for zone in self.copies(uid):
            self.no_ideal_loads(self.zones[zone])
            self.expect(self.make(uid, zone).addToThermalZone(self.zones[zone]), uid, f"put it into {zone}")

    def connect_indoor_units(self, uid: str):
        """The indoor units of a VRF outdoor unit, once they are in their zones."""
        outdoor = self.make(uid)
        for indoor in self.topology.indoor[uid]:
            for zone in self.copies(indoor):
                self.expect(outdoor.addTerminal(self.make(indoor, zone)), uid, f"serve {self.name(indoor, zone)}")

    # --- operation of the loops

    def place_control(self, uid: str, loop: Loop):
        """An availability manager or an operation scheme, once all components are in place."""
        obj, control = self.loops[loop.uid], self.make(uid)
        if self.role(uid) == C.SCHEME:
            self.fill_ranges(uid, control, loop.supply.nodes)
            slot = scheme_slot(self.nodes[uid].type)
            use = obj.setPrimaryPlantEquipmentOperationScheme
            if slot != "Primary":
                use = getattr(obj, f"setPlantEquipmentOperation{slot}")
            self.expect(use(control), uid, f"use it for {obj.nameString()}")
            return
        if self.type_field(uid, SENSOR):
            method = SENSOR_PLACES[self.nodes[uid].fields.get(SENSOR, self.type_field(uid, SENSOR).default)]
            control.setSensorNode(getattr(obj, method)() if method else self.model.outdoorAirNode())
        if zones := [self.zones[z] for z in self.topology.control_zones.get(uid, ()) if z in self.zones]:
            control.setControlThermalZones(zones)
        self.expect(obj.addAvailabilityManager(control), uid, f"use it for {obj.nameString()}")

    def fill_ranges(self, uid: str, scheme, supply: tuple[str, ...]):
        """The ranges of an operation scheme; OpenStudio starts with one that has no equipment."""
        for x in self.nodes[uid].ranges:
            equipment = [self.made[u, None] for u in x.equipment if u in supply and (u, None) in self.made]
            if x.limit is None:
                scheme.replaceEquipment(scheme.maximumUpperLimit(), equipment)
            else:
                self.expect(scheme.addLoadRange(x.limit, equipment), uid, f"add the range up to {x.limit:g}")

    def type_field(self, uid: str, key: str) -> C.HvacField | None:
        """Field of the type of a node."""
        return C.types()[self.nodes[uid].type].field(key)

    # --- setpoint managers

    def equipment(self, chain: tuple[str, ...]) -> list[str]:
        """The components of a chain without setpoint managers and what is left out."""
        return [u for u in chain if self.role(u) != C.SETPOINT and u not in self.left_out]

    def note_setpoints(self, chain, side: str, medium: str, node_before=None, zone: str | None = None):
        """Remember where the setpoint managers of a chain belong; `node_before` finds the node ahead of the chain."""
        find = node_before
        for uid in chain:
            if uid in self.left_out:
                continue
            if self.role(uid) != C.SETPOINT:
                find = lambda u=uid: self.outlet(u, self.made[u, zone], side, medium)
            elif find:
                self.setpoints.append((uid, zone, find))
            else:
                self.warn(f"{self.name(uid)}: has no component in front of it on its branch, left out")

    def place_setpoint(self, uid: str, zone: str | None, node: Callable):
        """Put a setpoint manager on its node."""
        manager = self.make(uid, zone)
        if self.put(uid, manager, node()) and self.nodes[uid].type == MIXED_AIR:
            self.fan_of_mixed_air(manager)
        if zone_name := self.nodes[uid].fields.get("controlZone"):
            self.keep_control_zone(uid, manager, zone_name)

    def keep_control_zone(self, uid: str, manager, name: str):
        """OpenStudio replaces the control zone by the first zone of the loop when the manager gets its node."""
        found, loop = self.model.getThermalZoneByName(name), manager.setpointNode().get().airLoopHVAC().get()
        chosen = self.zones.get(name) or (found.get() if found.is_initialized() else None)
        if chosen is not None and any(x.handle() == loop.handle() for x in chosen.airLoopHVACs()):
            self.expect(manager.setControlZone(chosen), uid, f"follow {name}")
        elif manager.controlZone().is_initialized():
            self.warn(f"{self.name(uid)}: follows {manager.controlZone().get().nameString()} instead of {name}")

    def fan_of_mixed_air(self, manager):
        """OpenStudio finds only some kinds of fans for a mixed air setpoint."""
        if manager.fanInletNode().is_initialized():
            return
        loop = manager.setpointNode().get().airLoopHVAC().get()
        parts = list(loop.supplyComponents())
        at = next((i for i, x in enumerate(parts) if x.iddObjectType().valueName().startswith("OS_Fan")), None)
        if at:
            manager.setFanInletNode(parts[at - 1].to_Node().get())
            manager.setFanOutletNode(parts[at + 1].to_Node().get())
