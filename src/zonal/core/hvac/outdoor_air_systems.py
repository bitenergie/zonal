"""Ready-made HVAC systems with units in the zones and an air loop that brings only the outdoor air they need."""

from __future__ import annotations

from itertools import pairwise

from .sockets import THERMAL_ZONES
from .spec import HvacSpec, LinkSpec, NodeSpec

SETPOINT = "SetpointManagerScheduled"
TERMINAL = "AirTerminalSingleDuctConstantVolumeNoReheat"
NO_OUTDOOR_AIR = {  # the units would bring outdoor air as well
    f"outdoorAirFlowRate{when}": 0.0
    for when in ("DuringCoolingOperation", "DuringHeatingOperation", "WhenNoCoolingorHeatingisNeeded")
}
CYCLING = {"supplyAirFanOperatingModeSchedule": "Always Off Discrete"}  # the fan stops when there is nothing to do


def _plant(leaving: float, difference: float, kind: str = "") -> dict:
    """Sizing of a plant loop in °C and K; without a kind it is a heating loop, the default."""
    fields = {
        "SizingPlant.designLoopExitTemperature": leaving,
        "SizingPlant.loopDesignTemperatureDifference": difference,
    }
    return fields | ({"SizingPlant.loopType": kind} if kind else {})


def _outdoor_air(cooling: str, heating: str, terminal: str = TERMINAL, supply: float = 18.0, **fields) -> tuple:
    """Nodes and chains of the air loop: heat recovery, two coils, a fan and supply air of one temperature in °C."""
    sizing = {
        "SizingSystem.typeofLoadtoSizeOn": "VentilationRequirement",
        "SizingSystem.centralHeatingMaximumSystemAirFlowRatio": 1.0,
        "SizingSystem.centralCoolingDesignSupplyAirTemperature": supply,
        "SizingSystem.centralHeatingDesignSupplyAirTemperature": supply,
    }
    nodes = {
        "air": ("AirLoopHVAC", sizing, "Outdoor Air System"),
        "outdoor": ("AirLoopHVACOutdoorAirSystem",),
        "recovery": ("HeatExchangerAirToAirSensibleAndLatent",),
        "air_cooling": (cooling,),
        "air_heating": (heating,),
        "fan": ("FanConstantVolume", {"pressureRise": 600.0}),
        "air_setpoint": (SETPOINT,),
        "terminal": (terminal, fields),
        "rooms": (THERMAL_ZONES,),
    }
    chains = (
        "recovery.outdoor_air > outdoor.outdoor_air",
        "recovery.relief_air > outdoor.relief_air",
        "outdoor.air > air_cooling.air > air_heating.air > fan.air > air_setpoint.air > air.supply",
        "terminal.air > air.demand",
        "rooms.zones > terminal.zones",
    )
    return nodes, chains


HOT_WATER = (
    {
        "hot": ("PlantLoop", _plant(60.0, 15.0), "Hot Water Loop"),
        "hot_pump": ("PumpVariableSpeed",),
        "boiler": ("BoilerHotWater",),
        "hot_setpoint": (SETPOINT,),
    },
    ("hot_pump.water > boiler.water > hot_setpoint.water > hot.supply", "air_heating.water > hot.demand"),
)
CHILLED_WATER = (
    {
        "cold": ("PlantLoop", _plant(7.0, 5.0, "Cooling"), "Chilled Water Loop"),
        "cold_pump": ("PumpVariableSpeed",),
        "chiller": ("ChillerElectricEIR",),
        "cold_setpoint": (SETPOINT,),
        "condenser": ("PlantLoop", _plant(29.0, 5.0, "Condenser"), "Condenser Water Loop"),
        "condenser_pump": ("PumpVariableSpeed",),
        "tower": ("CoolingTowerSingleSpeed",),
        "condenser_setpoint": ("SetpointManagerFollowOutdoorAirTemperature",),
    },
    (
        "cold_pump.water > chiller.supply_water > cold_setpoint.water > cold.supply",
        "air_cooling.water > cold.demand",
        "chiller.demand_water > condenser.demand",
        "condenser_pump.water > tower.water > condenser_setpoint.water > condenser.supply",
    ),
)
FAN_COILS = (
    {
        "unit": ("ZoneHVACFourPipeFanCoil", {"maximumOutdoorAirFlowRate": 0.0}),
        "unit_cooling": ("CoilCoolingWater",),
        "unit_heating": ("CoilHeatingWater",),
    },
    (
        "unit_cooling.part > unit.coolingCoil",
        "unit_heating.part > unit.heatingCoil",
        "unit_cooling.water > cold.demand",
        "unit_heating.water > hot.demand",
        "rooms.zones > unit.zones",
    ),
)
CHILLED_BEAMS = (  # the water of the beams must not be cold enough for condensation
    {
        "beam": ("CoilCoolingCooledBeam",),
        "beams": ("PlantLoop", _plant(15.0, 2.0, "Cooling"), "Chilled Beam Loop"),
        "beams_pump": ("PumpVariableSpeed",),
        "exchanger": ("HeatExchangerFluidToFluid", {"controlType": "CoolingSetpointModulated"}),
        "beams_setpoint": (SETPOINT,),
        "baseboard": ("ZoneHVACBaseboardConvectiveWater",),
        "baseboard_heating": ("CoilHeatingWaterBaseboard",),
    },
    (
        "beam.part > terminal.coolingCoil",
        "beam.water > beams.demand",
        "beams_pump.water > exchanger.supply_water > beams_setpoint.water > beams.supply",
        "exchanger.demand_water > cold.demand",
        "baseboard_heating.part > baseboard.heatingCoil",
        "baseboard_heating.water > hot.demand",
        "rooms.zones > baseboard.zones",
    ),
)
VRF = (  # the outdoor unit stops below -20 °C, and only the electric coils heat
    {
        "condensing_unit": ("AirConditionerVariableRefrigerantFlow",),
        "unit": ("ZoneHVACTerminalUnitVariableRefrigerantFlow", NO_OUTDOOR_AIR | CYCLING),
        "unit_electric": ("CoilHeatingElectric",),
    },
    (
        "condensing_unit.refrigerant > unit.refrigerant",
        "unit_electric.part > unit.supplementalHeatingCoil",
        "rooms.zones > unit.zones",
    ),
)
GEOTHERMAL = (  # nothing sizes the bore field; 0.25 l/s for each of its 120 holes
    {
        "ground": ("PlantLoop", _plant(25.0, 5.0, "Condenser"), "Ground Loop"),
        "ground_pump": ("PumpVariableSpeed",),
        "bore_field": ("GroundHeatExchangerVertical", {"designFlowRate": 0.03}),
        "ground_setpoint": (SETPOINT,),
        "unit": ("ZoneHVACWaterToAirHeatPump", NO_OUTDOOR_AIR),
        "unit_cooling": ("CoilCoolingWaterToAirHeatPumpEquationFit",),
        "unit_heating": ("CoilHeatingWaterToAirHeatPumpEquationFit",),
    },
    (
        "ground_pump.water > bore_field.water > ground_setpoint.water > ground.supply",
        "unit_cooling.part > unit.coolingCoil",
        "unit_heating.part > unit.heatingCoil",
        "unit_cooling.water > ground.demand",
        "unit_heating.water > ground.demand",
        "rooms.zones > unit.zones",
    ),
)
WATER_COILS = ("CoilCoolingWater", "CoilHeatingWater")
ELECTRIC_COILS = ("CoilCoolingDXSingleSpeed", "CoilHeatingElectric")
BEAMS = ("AirTerminalSingleDuctConstantVolumeCooledBeam", 14.0)
PARTS = {  # number of the system -> groups of nodes and chains
    11: (_outdoor_air(*WATER_COILS), HOT_WATER, CHILLED_WATER, FAN_COILS),
    12: (_outdoor_air(*WATER_COILS, *BEAMS, cooledBeamType="Active"), HOT_WATER, CHILLED_WATER, CHILLED_BEAMS),
    13: (_outdoor_air(*ELECTRIC_COILS), VRF),
    14: (_outdoor_air(*ELECTRIC_COILS), GEOTHERMAL),
}


def make(number: int, zones: list[str], prefix: str = "") -> HvacSpec:
    """Specification of one of `PARTS` for the zones with these names; `prefix` starts the node identifiers."""
    nodes, links, count = [], [], {}
    for group, chains in PARTS[number]:
        for uid, (kind, *more) in group.items():
            fields: dict = more[0] if more else {}
            name: str = more[1] if len(more) > 1 else ""
            served = tuple(zones) if kind == THERMAL_ZONES else ()
            nodes.append(NodeSpec(prefix + uid, kind, name, dict(fields), served))
        for chain in chains:
            for (a, output), (b, into) in pairwise(step.split(".") for step in chain.split(" > ")):
                order = count[b, into] = count.get((b, into), -1) + 1
                links.append(LinkSpec(prefix + a, output, prefix + b, into, order))
    return HvacSpec(tuple(nodes), tuple(links))
