"""Ready-made HVAC systems.

1 to 10 are the system types of ASHRAE 90.1 Appendix G as OpenStudio builds them, the others are from
`outdoor_air_systems`.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from . import outdoor_air_systems
from .reader import read_systems
from .spec import HvacSpec


@dataclass(frozen=True)
class System:
    """One of the systems.

    Attributes:
        number: Up to 10 that of the system type in ASHRAE 90.1.
        label: Name in the menu.
        note: What it consists of.
        per_zone: True if every zone gets an air loop of its own.
    """

    number: int
    label: str
    note: str
    per_zone: bool = False


SYSTEMS = (
    System(1, "Packaged Terminal AC", "PTAC: units in the zones with DX cooling, heating water from a boiler"),
    System(2, "Packaged Terminal Heat Pump", "PTHP: units in the zones with a heat pump and electric heating"),
    System(3, "Packaged Rooftop AC", "PSZ-AC: one air loop per zone with DX cooling and gas heating", True),
    System(
        4, "Packaged Rooftop Heat Pump", "PSZ-HP: one air loop per zone with a heat pump and electric heating", True
    ),
    System(5, "Packaged VAV with Reheat", "DX cooling, terminals with heating water from a boiler"),
    System(6, "Packaged VAV with Fan Powered Boxes", "DX cooling, fan powered terminals with electric reheat"),
    System(7, "VAV with Reheat", "Chiller with cooling tower, terminals with heating water from a boiler"),
    System(8, "VAV with Fan Powered Boxes", "Chiller with cooling tower, fan powered terminals with electric reheat"),
    System(9, "Warm Air Furnace, Gas", "One air loop per zone with gas heating and no cooling", True),
    System(10, "Warm Air Furnace, Electric", "One air loop per zone with electric heating and no cooling", True),
    System(11, "Fan Coils with Outdoor Air System", "Fan coils in the zones, chiller with cooling tower and boiler"),
    System(
        12,
        "Chilled Beams with Outdoor Air System",
        "Active chilled beams and baseboards in the zones, chiller with cooling tower and boiler",
    ),
    System(13, "VRF with Outdoor Air System", "Indoor units in the zones that share one outdoor unit, no water loops"),
    System(
        14,
        "Geothermal Heat Pumps with Outdoor Air System",
        "Heat pumps in the zones on a loop with a bore field, whose size you have to enter",
    ),
)
BY_NUMBER = {s.number: s for s in SYSTEMS}
# Values that differ from those of OpenStudio. Its VAV terminals heat with their smallest air flow only (`Normal`), which
# leaves rooms cold however large the boiler is.
BETTER = {"AirTerminalSingleDuctVAVReheat": {"damperHeatingAction": "Reverse"}}


def build(openstudio, model, number: int, zones: list) -> None:
    """Let OpenStudio add one of its systems, 1 to 10, to a model for these zones."""
    osm = openstudio.model
    add = getattr(osm, f"addSystemType{number}")
    if number in (1, 2):  # units in the zones without an air loop
        add(model, osm.ThermalZoneVector(zones))
        return
    for group in [[z] for z in zones] if BY_NUMBER[number].per_zone else [zones]:
        loop = add(model).to_AirLoopHVAC().get()
        if BY_NUMBER[number].per_zone:
            loop.setName(f"{BY_NUMBER[number].label.replace(',', '')} {group[0].nameString()}")
        for zone in group:
            loop.addBranchForZone(zone)


def make(openstudio, number: int, zones: list[str], prefix: str = "") -> HvacSpec:
    """Specification of a system for the zones with these names.

    Its setpoints are the design temperatures of the loops: the schedules OpenStudio makes are not in the scene.
    `BETTER` has the other values that differ.

    Args:
        openstudio: The openstudio module.
        number: One of `SYSTEMS`.
        zones: Names of the thermal zones, at least one.
        prefix: Start of the node identifiers.
    """
    if number in outdoor_air_systems.PARTS:
        return outdoor_air_systems.make(number, zones, prefix)
    model = openstudio.model.Model()
    made = []
    for name in zones:
        zone = openstudio.model.ThermalZone(model)
        zone.setName(name)
        made.append(zone)
    build(openstudio, model, number, made)
    spec = read_systems(openstudio, model, prefix).spec
    nodes = []
    for node in spec.nodes:
        if node.type == "SetpointManagerScheduled":
            node = replace(node, fields={k: v for k, v in node.fields.items() if k != "schedule"})
        nodes.append(replace(node, fields=node.fields | BETTER.get(node.type, {})))
    return replace(spec, nodes=tuple(nodes))
