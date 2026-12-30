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


RADIANT, RADIANT_CONST = "ZoneHVACLowTempRadiantVarFlow", "ZoneHVACLowTempRadiantConstFlow"
RADIANT_ELECTRIC = "ZoneHVACLowTemperatureRadiantElectric"


def radiant(
    kind=RADIANT, slots=("heatingCoil", "coolingCoil"), fields=None, temperature=40.0, zones=("Room 1", "Room 2")
):
    """The radiant system `r` with a plant loop for each coil: a system without any problem in heated rooms.

    The uids of the coils are their slots, those of the loops `hot` and `cold`.
    """
    types, chains = {"r": kind, "rooms": THERMAL_ZONES}, ["rooms > r"]
    flow = "Const" if kind == RADIANT_CONST else "Var"
    sizes = {}
    for slot in slots if kind != RADIANT_ELECTRIC else ():
        heats = slot == "heatingCoil"
        loop, source = ("hot", "DistrictHeatingWater") if heats else ("cold", "DistrictCooling")
        types |= {slot: f"Coil{'Heating' if heats else 'Cooling'}LowTempRadiant{flow}Flow", loop: "PlantLoop"}
        types |= {
            f"{loop} pump": "PumpVariableSpeed",
            f"{loop} source": source,
            f"{loop} sp": "SetpointManagerScheduled",
        }
        chains += [f"{loop} pump > {loop} source > {loop} sp > {loop}.supply", f"{slot}.water > {loop}.demand"]
        chains.append(f"{slot}.part > r.{slot}")
        sizes[loop] = {
            "SizingPlant.designLoopExitTemperature": temperature if heats else 15.0,
            "SizingPlant.loopDesignTemperatureDifference": 10.0 if heats else 3.0,
        }
        if not heats:
            sizes[loop]["SizingPlant.loopType"] = "Cooling"
    return build(types, *chains, zones={"rooms": zones}, fields={**sizes, **(fields or {})})


def heat_floor(openstudio, zone, kind="Floor"):
    """Give a zone a space with one surface that has a heat source in its construction."""
    osm, model = openstudio.model, zone.model()
    space = osm.Space(model)
    space.setThermalZone(zone)
    ring = [(0, 0), (0, 5), (5, 5), (5, 0)][:: 1 if kind == "Floor" else -1]
    surface = osm.Surface(openstudio.Point3dVector([openstudio.Point3d(x, y, 0) for x, y in ring]), model)
    assert surface.setSurfaceType(kind) and surface.setSpace(space)
    made = osm.ConstructionWithInternalSource(model)
    made.setLayers(osm.MaterialVector([osm.StandardOpaqueMaterial(model) for _ in range(2)]))
    surface.setConstruction(made)
    return surface


RETURN_PLENUM, SUPPLY_PLENUM = "AirLoopHVACReturnPlenum", "AirLoopHVACSupplyPlenum"
PLENUMS = {"back": RETURN_PLENUM, "above": THERMAL_ZONES, "front": SUPPLY_PLENUM, "below": THERMAL_ZONES}


def plenums(*more, back=True, front=True, types=None, zones=None, fields=None):
    """The system of `vav` with a return plenum in the zone `Above` and a supply plenum in the zone `Below`."""
    used = {k: v for k, v in PLENUMS.items() if (back if k in ("back", "above") else front)}
    kinds = {**VAV, **used, **(types or {})}
    chains = [VAV_CHAINS[0], *VAV_CHAINS[2:]]
    chains += ["vav.air > back.air > air.demand", "above > back.zones"] if back else ["vav > air.demand"]
    chains += ["front.air > vav.supply_plenum", "below > front.zones"] if front else []
    places = {"rooms": ("Room 1", "Room 2"), "above": ("Above",), "below": ("Below",), **(zones or {})}
    return build(kinds, *chains, *more, zones=places, fields=fields)


DUAL_VAV, DUAL_CONSTANT = "AirTerminalDualDuctVAV", "AirTerminalDualDuctConstantVolume"
DUAL_OUTDOOR = "AirTerminalDualDuctVAVOutdoorAir"
HOT_AIR = {"SizingSystem.centralHeatingDesignSupplyAirTemperature": 40.0}


def dual(
    terminal=DUAL_VAV, shared=("oa", "fan"), hot=("heat", "s1"), cold=("cool", "s2"), *more, types=None, fields=None
):
    """An air loop with a hot and a cold duct: a system without any problem. The arguments are uids in flow direction."""
    known = {
        "oa": "AirLoopHVACOutdoorAirSystem",
        "fan": "FanVariableVolume",
        "fan1": "FanVariableVolume",
        "fan2": "FanVariableVolume",
        "heat": "CoilHeatingGas",
        "cool": "CoilCoolingDXSingleSpeed",
        "s1": "SetpointManagerScheduled",
        "s2": "SetpointManagerScheduled",
        **(types or {}),
    }
    used = " ".join((*shared, *hot, *cold, *more)).replace(".", " ").split()
    kinds = {"air": "AirLoopHVAC", "box": terminal, "rooms": THERMAL_ZONES}
    kinds |= {k: v for k, v in known.items() if k in used}
    ducts = [
        " > ".join((*shared[-1:], *duct, f"air.{key}"))
        for duct, key in ((hot, "supply"), (cold, "second_supply"))
        if shared[-1:] or duct
    ]
    chains = [" > ".join(shared)] if len(shared) > 1 else []
    fields = {"air": HOT_AIR, **(fields or {})}
    chains += [*ducts, "box > air.demand", "rooms > box", *more]
    return build(kinds, *chains, zones={"rooms": ("Room 1", "Room 2")}, fields=fields)


EACH_FAN = dict(shared=("oa",), hot=("heat", "fan1", "s1"), cold=("cool", "fan2", "s2"))


VENTILATOR, UNIT_VENTILATOR = "ZoneHVACEnergyRecoveryVentilator", "ZoneHVACUnitVentilator"
VENTILATOR_PARTS = {
    "heatExchanger": "HeatExchangerAirToAirSensibleAndLatent",
    "supplyAirFan": "FanSystemModel",
    "exhaustAirFan": "FanOnOff",
}


def ventilator(kind=VENTILATOR, parts=None, fields=None, water=()):
    """The ventilator `u` in each of two rooms: a system without any problem.

    `parts` are slot -> type, the uids are the slots. Coils in `water` get a loop, `hot` or `cold`.
    """
    parts, sizes = parts or {}, {}
    types, chains = {"u": kind, "rooms": THERMAL_ZONES, **parts}, ["rooms > u"]
    chains += [f"{slot}.part > u.{slot}" for slot in parts]
    for slot in water:
        heats = slot == "heatingCoil"
        loop, source = ("hot", "DistrictHeatingWater") if heats else ("cold", "DistrictCooling")
        types |= {loop: "PlantLoop", f"{loop} pump": "PumpVariableSpeed", f"{loop} source": source}
        types[f"{loop} sp"] = "SetpointManagerScheduled"
        chains += [f"{loop} pump > {loop} source > {loop} sp > {loop}.supply", f"{slot}.water > {loop}.demand"]
        if not heats:
            sizes[loop] = {
                "SizingPlant.loopType": "Cooling",
                "SizingPlant.designLoopExitTemperature": 7.0,
                "SizingPlant.loopDesignTemperatureDifference": 5.0,
            }
    return build(types, *chains, zones={"rooms": ("Room 1", "Room 2")}, fields={**sizes, **(fields or {})})


WATER_COILS = {"coolingCoil": "CoilCoolingWater", "heatingCoil": "CoilHeatingWater"}
