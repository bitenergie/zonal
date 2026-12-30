"""Inputs and outputs of the HVAC nodes, derived from the role of the component.

A stream enters and leaves a component through sockets with the same key, so the path through a node needs no table.
Keys are part of saved files: never rename them.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache

from . import catalog as C

# Media; Blender has one socket class for each
AIR, WATER, ZONES, PART, CONTROL = "air", "water", "zones", "part", "control"
REFRIGERANT = "refrigerant"  # from an outdoor unit to its indoor units; also the key of both sockets

# Nodes without an OpenStudio object of their own
MIXER = "Mixer"  # joins parallel branches of a plant loop
THERMAL_ZONES = "ThermalZones"  # a list of zone names

SUPPLY, DEMAND = "supply", "demand"
SUPPLY_WATER, DEMAND_WATER = "supply_water", "demand_water"
OUTDOOR_AIR, RELIEF_AIR = "outdoor_air", "relief_air"
CONTROLS = "controls"  # availability managers and operation schemes of a loop; for plants the first has priority
NIGHT_CYCLE = "AvailabilityManagerNightCycle"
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
        return Sockets(
            (
                Socket(SUPPLY, "Supply", medium, multi=not air),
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
        return Sockets((zones, *unit, *parts), (_AIR,) if t.role == C.TERMINAL else ())
    streams = _STREAMS.get(t.role)
    if streams is None:  # straight components and setpoint managers: every medium they have a place in
        air = {C.AIR_SUPPLY, C.OUTDOOR_STREAM, C.RELIEF_STREAM} & set(t.places)
        water = {C.PLANT_SUPPLY, C.PLANT_DEMAND} & set(t.places)
        streams = ((_AIR,) if air else ()) + ((_WATER,) if water else ())
    part = (Socket("part", "Part", PART),) if name in C.built_in() else ()
    return Sockets(streams, streams + part)
