"""Short notation for HVAC specifications in tests.

`build({"pump": "PumpVariableSpeed", ...}, "pump > boiler > loop.supply", ...)` links nodes in chains. A socket is
written behind a dot (`chiller.demand_water`). Without one a chain stays in its stream, else the output is the first that fits and the input has the
same key as the output; a link into a loop or a part slot always names its input. Links of one input are ordered as
written.
"""

from itertools import pairwise

from zonal.core.hvac.sockets import THERMAL_ZONES, sockets
from zonal.core.hvac.spec import HvacSpec, LinkSpec, NodeSpec, RangeSpec


def build(types, *chains, zones=None, fields=None, curves=(), ranges=None):
    """A specification; `zones` / `fields` / `ranges` give the values of single nodes by uid."""
    nodes = [
        NodeSpec(
            uid,
            name,
            fields=(fields or {}).get(uid, {}),
            zones=tuple((zones or {}).get(uid, ())),
            ranges=tuple(RangeSpec(limit, tuple(uids)) for limit, uids in (ranges or {}).get(uid, ())),
        )
        for uid, name in types.items()
    ]
    links, count = [], {}
    for chain in chains:
        steps = [s.strip().partition(".") for s in chain.split(">")]
        stream = None
        for (a, _, out), (b, _, into) in pairwise(steps):
            outputs = [s.key for s in sockets(types[a]).outputs]
            inputs = sockets(types[b]).inputs
            wanted = next((s.medium for s in inputs if s.key == into), None)
            if not out and stream in outputs:
                out = stream
            if out not in outputs:
                media = {s.key: s.medium for s in sockets(types[a]).outputs}
                shared = [k for k in outputs if any(s.key == k for s in inputs)]
                out = next((k for k in outputs if media[k] == wanted), (shared or outputs)[0])
            into = into if any(s.key == into for s in inputs) else out
            stream = into
            order = count[b, into] = count.get((b, into), -1) + 1
            links.append(LinkSpec(a, out, b, into, order))
    return HvacSpec(tuple(nodes), tuple(links), tuple(curves))


HEATING = {
    "loop": "PlantLoop",
    "pump": "PumpVariableSpeed",
    "b1": "BoilerHotWater",
    "b2": "BoilerHotWater",
    "mix": "Mixer",
    "sp": "SetpointManagerScheduled",
    "coil": "CoilHeatingWaterBaseboard",
    "base": "ZoneHVACBaseboardConvectiveWater",
    "rooms": THERMAL_ZONES,
}
HEATING_CHAINS = (
    "pump > b1 > mix > sp > loop.supply",
    "pump > b2 > mix",
    "coil.water > loop.demand",
    "coil.part > base.heatingCoil",
    "rooms > base",
)


def heating(**changes):
    """Two boilers in parallel and baseboards in two rooms: a system without any problem."""
    return build({**HEATING, **changes}, *HEATING_CHAINS, zones={"rooms": ("Room 1", "Room 2")})


VAV = {
    "air": "AirLoopHVAC",
    "oa": "AirLoopHVACOutdoorAirSystem",
    "cool": "CoilCoolingDXSingleSpeed",
    "fan": "FanVariableVolume",
    "sp": "SetpointManagerScheduled",
    "vav": "AirTerminalSingleDuctVAVReheat",
    "reheat": "CoilHeatingElectric",
    "rooms": THERMAL_ZONES,
}
VAV_CHAINS = (
    "oa > cool > fan > sp > air.supply",
    "vav > air.demand",
    "reheat > vav.reheatCoil",
    "rooms > vav",
)


def vav(*more, types=None, zones=None, fields=None):
    """A VAV system with electric reheat in two rooms: a system without any problem."""
    zones = {"rooms": ("Room 1", "Room 2"), **(zones or {})}
    return build({**VAV, **(types or {})}, *VAV_CHAINS, *more, zones=zones, fields=fields)


UNIT, UNIT_HEAT_PUMP = "AirLoopHVACUnitarySystem", "AirLoopHVACUnitaryHeatPumpAirToAir"
UNIT_BYPASS = "AirLoopHVACUnitaryHeatCoolVAVChangeoverBypass"
UNIT_PARTS = {"supplyFan": "FanOnOff", "coolingCoil": "CoilCoolingDXSingleSpeed", "heatingCoil": "CoilHeatingGas"}


def unitary(kind=UNIT, parts=UNIT_PARTS, *more, types=None, zones=("Room 1",), fields=None, outdoor=True, end=()):
    """An air loop with the unitary system `u`; `parts` are slot -> type, the uids are the slots.

    `end`: uids between the unit and the loop.
    """
    types = {"air": "AirLoopHVAC", "u": kind, **parts, **(types or {})}
    types |= {"cav": "AirTerminalSingleDuctConstantVolumeNoReheat", "rooms": THERMAL_ZONES}
    chain = ["u", *end, "air.supply"]
    if outdoor:
        types["oa"] = "AirLoopHVACOutdoorAirSystem"
        chain.insert(0, "oa")
    chains = [" > ".join(chain), *(f"{slot}.part > u.{slot}" for slot in parts), "cav > air.demand", "rooms > cav"]
    return build(types, *chains, *more, zones={"rooms": zones}, fields=fields)


HOT_WATER = {
    "hot": "PlantLoop",
    "pump": "PumpVariableSpeed",
    "boiler": "BoilerHotWater",
    "sp": "SetpointManagerScheduled",
}
FULL_FLOW = {"SizingSystem.centralHeatingMaximumSystemAirFlowRatio": 1.0}


def hot_water(slot):
    """Chains of the plant `HOT_WATER` with the coil in a slot of the unit."""
    return "pump > boiler > sp > hot.supply", f"{slot}.water > hot.demand"


VRF_OUTDOOR, VRF_INDOOR = "AirConditionerVariableRefrigerantFlow", "ZoneHVACTerminalUnitVariableRefrigerantFlow"
CONDENSER_LOOP = {
    "loop": "PlantLoop",
    "p": "PumpVariableSpeed",
    "cold": "DistrictCooling",
    "warm": "DistrictHeatingWater",
    "m": "SetpointManagerScheduledDualSetpoint",
}
CONDENSER_CHAINS = "p > cold > warm > m > loop.supply", "o.water > loop.demand"


def vrf(*more, parts=None, types=None, fields=None):
    """The outdoor unit `o` with an indoor unit `i` in each of two rooms: a system without any problem.

    `parts` are slot of the indoor unit -> type, the uids are the slots.
    """
    parts = parts or {}
    types = {"o": VRF_OUTDOOR, "i": VRF_INDOOR, "rooms": THERMAL_ZONES, **parts, **(types or {})}
    chains = ["o.refrigerant > i", "rooms > i", *(f"{slot}.part > i.{slot}" for slot in parts)]
    return build(types, *chains, *more, zones={"rooms": ("Room 1", "Room 2")}, fields=fields)
