"""Inputs and outputs of the HVAC nodes, derived from the role of the component.

A stream enters and leaves a component through sockets with the same key, so the path through a node needs no table.
Keys are part of saved files: never rename them.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache
from zlib import crc32

from . import catalog as C

# Media; Blender has one socket class for each
AIR, WATER, ZONES, PART, CONTROL = "air", "water", "zones", "part", "control"
SCHEDULE = "schedule"  # from a Schedule node to a field; exists in the editor only, see `schedule_inputs`
REFRIGERANT = "refrigerant"  # from an outdoor unit to its indoor units; also the key of both sockets

# Nodes without an OpenStudio object of their own
MIXER = "Mixer"  # joins parallel branches of a plant loop
THERMAL_ZONES = "ThermalZones"  # a list of zone names

SUPPLY, DEMAND = "supply", "demand"
SUPPLY_WATER, DEMAND_WATER = "supply_water", "demand_water"
OUTDOOR_AIR, RELIEF_AIR = "outdoor_air", "relief_air"
SECOND_SUPPLY = "second_supply"  # the second duct of an air loop: cold, or recirculated air
DUCTS = {SUPPLY: "Supply, Hot", SECOND_SUPPLY: "Supply, Cold"}  # texts of an air loop with two ducts
SUPPLY_PLENUM = "supply_plenum"  # input of an air terminal with one duct
CONTROLS = "controls"  # availability managers and operation schemes of a loop; for plants the first has priority
NIGHT_CYCLE = "AvailabilityManagerNightCycle"
RETURN_PLENUM = "AirLoopHVACReturnPlenum"
INDOOR_UNIT = "ZoneHVACTerminalUnitVariableRefrigerantFlow"


@dataclass(frozen=True)
class Socket:
    """One socket.

    Attributes:
        key: Name in the specification.
        label: Text on the node.
        medium: `AIR`, `WATER`, `ZONES`, `PART`, `CONTROL` or `REFRIGERANT`; only equal media can be linked.
        multi: True if an input takes several links.
    """

    key: str
    label: str
    medium: str
    multi: bool = False


@dataclass(frozen=True)
class Sockets:
    """All sockets of a node type."""

    inputs: tuple[Socket, ...] = ()
    outputs: tuple[Socket, ...] = ()

    def input(self, key: str) -> Socket | None:
        """The input with this key, None if there is none."""
        return next((s for s in self.inputs if s.key == key), None)

    def output(self, key: str) -> Socket | None:
        """The output with this key, None if there is none."""
        return next((s for s in self.outputs if s.key == key), None)


@dataclass(frozen=True)
class ScheduleInput:
    """A schedule field that a Schedule node can be linked to.

    Attributes:
        identifier: Identifier of the socket.
        owned: Type of the owned object that has the field, "" = the node itself.
        field: The field.
        main: True if the field is shown on the node.
    """

    identifier: str
    owned: str
    field: C.HvacField
    main: bool

    @property
    def key(self) -> str:
        """Key in `spec.NodeSpec.fields`."""
        return f"{self.owned}.{self.field.key}" if self.owned else self.field.key


@cache
def schedule_inputs(name: str) -> dict[str, ScheduleInput]:
    """Schedule fields of a node type and of the objects it owns, by the identifier of their socket."""
    t = C.types().get(name)
    owned = C.owned_by("ThermalZone" if name == THERMAL_ZONES else name)
    out = {}
    for owner, x in (*((("", t),) if t else ()), *((o.name, o) for o in owned)):
        for f in x.fields:
            if f.ref == "schedule":
                key = f"schedule.{owner}.{f.key}" if owner else f"schedule.{f.key}"
                if len(key) > 63:  # what Blender allows
                    key = f"{key[:54]}_{crc32(key.encode()):08x}"
                out[key] = ScheduleInput(key, owner, f, f.key in x.main)
    return out


_AIR, _WATER = Socket("air", "Air", AIR), Socket("water", "Water", WATER)
_REFRIGERANT = Socket(REFRIGERANT, "Refrigerant", REFRIGERANT)
_STREAMS = {  # role -> sockets that exist on both sides
    C.WATER_AIR: (_AIR, _WATER),
    C.WATER_WATER: (Socket(SUPPLY_WATER, "Supply Water", WATER), Socket(DEMAND_WATER, "Demand Water", WATER)),
    C.AIR_AIR: (Socket(OUTDOOR_AIR, "Outdoor Air", AIR), Socket(RELIEF_AIR, "Relief Air", AIR)),
}


@cache
def sockets(name: str) -> Sockets | None:
    """Sockets of a node type, None for a type that is unknown or not a node."""
    if name == MIXER:
        return Sockets((Socket("water", "Branches", WATER, multi=True),), (_WATER,))
    if name == THERMAL_ZONES:
        return Sockets(outputs=(Socket("zones", "Zones", ZONES),))
    t = C.types().get(name)
    if t is None or t.role == C.OWNED:
        return None
    if t.role == C.LOOP:
        # Parallel supply branches exist only in plants; several terminals are branches of the air demand side
        air = name == "AirLoopHVAC"
        medium = AIR if air else WATER
        second = (Socket(SECOND_SUPPLY, DUCTS[SECOND_SUPPLY], AIR),) if air else ()
        return Sockets(
            (
                Socket(SUPPLY, "Supply", medium, multi=not air),
                *second,
                Socket(DEMAND, "Demand", medium, multi=True),
                Socket(CONTROLS, "Controls", CONTROL, multi=True),
            )
        )
    if t.role in (C.MANAGER, C.SCHEME):
        zones = (Socket("zones", "Control Zones", ZONES, multi=True),) if name == NIGHT_CYCLE else ()
        return Sockets(zones, (Socket("control", "Control", CONTROL),))
    if t.role == C.OUTDOOR_AIR:
        return Sockets((_AIR, *_STREAMS[C.AIR_AIR]), (_AIR,))
    if t.role == C.OUTDOOR_UNIT:
        return Sockets((_WATER,), (_WATER, _REFRIGERANT))
    parts = tuple(Socket(p.key, p.label, PART) for p in t.parts)
    if t.role == C.UNITARY:
        return Sockets((_AIR, *parts), (_AIR,))
    if t.role in (C.TERMINAL, C.ZONE_EQUIPMENT):
        zones = Socket("zones", "Zones", ZONES, multi=True)
        unit = (_REFRIGERANT,) if name == INDOOR_UNIT else ()
        single_duct = t.role == C.TERMINAL and not C.is_dual_duct(name)
        plenum = (Socket(SUPPLY_PLENUM, "Supply Plenum", AIR),) if single_duct else ()
        return Sockets((zones, *unit, *parts, *plenum), (_AIR,) if t.role == C.TERMINAL else ())
    if t.role == C.PLENUM:
        zone = Socket("zones", "Plenum Zone", ZONES)
        terminals = (Socket("air", "Air Terminals", AIR, multi=True),) if name == RETURN_PLENUM else ()
        return Sockets((zone, *terminals), (_AIR,))
    streams = _STREAMS.get(t.role)
    if streams is None:  # straight components and setpoint managers: every medium they have a place in
        air = {C.AIR_SUPPLY, C.OUTDOOR_STREAM, C.RELIEF_STREAM} & set(t.places)
        water = {C.PLANT_SUPPLY, C.PLANT_DEMAND} & set(t.places)
        streams = ((_AIR,) if air else ()) + ((_WATER,) if water else ())
    part = (Socket("part", "Part", PART),) if name in C.built_in() else ()
    return Sockets(streams, streams + part)
