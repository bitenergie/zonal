"""Hand-written part of the HVAC catalogue: which OpenStudio types exist as nodes and what the wheel cannot tell.

To add a type, add an entry to `TYPES` and run `uv run python scripts/hvac_catalog.py`. The script stops with a list of
every setter it cannot assign to an IDD field; settle those in `FIELDS` (give the IDD field), `EXTRA` (no IDD field)
or `SKIP` (with the reason). Autosize methods that do nothing go into `NO_AUTOSIZE`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..inspector.inspector_schema import ENUM

LOOPS, PLANT, AIR, TERMINALS, ZONES, CONTROLS = "Loops", "Plant", "Air", "Air Terminals", "Zones", "Controls"
OPERATION = "Operation"
GROUPS = (LOOPS, PLANT, AIR, TERMINALS, ZONES, CONTROLS, OPERATION)  # order of the Add menu

ALWAYS_ON = "@always_on"  # constructor argument: the schedule for the availability


@dataclass(frozen=True)
class Constant:
    """A constructor argument: a schedule with the same temperature all the time, in °C.

    Made with temperature limits: setpoint managers and radiant coils refuse any other kind.
    """

    name: str
    value: float


TEMPERATURE = Constant("Zonal Supply Temperature", 60.0)
# Without a schedule of its own a radiant system follows the thermostat of its zone; these are for zones without one
RADIANT_HEATING = Constant("Zonal Radiant Heating Setpoint", 20.0)
RADIANT_COOLING = Constant("Zonal Radiant Cooling Setpoint", 26.0)
THERMOSTAT = {  # (type, field with a schedule) -> method of the thermostat that has the same one
    ("CoilHeatingLowTempRadiantVarFlow", "heatingControlTemperatureSchedule"): "heatingSetpointTemperatureSchedule",
    ("CoilCoolingLowTempRadiantVarFlow", "coolingControlTemperatureSchedule"): "coolingSetpointTemperatureSchedule",
    (
        "ZoneHVACLowTemperatureRadiantElectric",
        "heatingSetpointTemperatureSchedule",
    ): "heatingSetpointTemperatureSchedule",
}
RADIANT_SURFACES = "radiantSurfaceType"  # field of all radiant systems
VENTILATOR = "ZoneHVACEnergyRecoveryVentilator"
UNIT_VENTILATOR = "ZoneHVACUnitVentilator"
OUTDOOR_AIR_TERMINAL = "AirTerminalDualDuctVAVOutdoorAir"  # first duct outdoor air, second duct recirculated air


@dataclass(frozen=True)
class Part:
    """A component built into another one.

    Attributes:
        key: Name of the socket in the specification; the setter is `set<Key>`.
        label: Text of the socket.
        default: Type created when nothing is linked.
        getter: Method that returns the part if it is not called like the key.
        optional: True if the component also works without it; then nothing is created when nothing is linked, or a
            coil without water if the constructor wants one.
        types: Types EnergyPlus accepts, where OpenStudio takes any component.
    """

    key: str
    label: str
    default: str
    getter: str = ""
    optional: bool = False
    types: tuple[str, ...] = ()


@dataclass(frozen=True)
class Override:
    """Hand-written description of one OpenStudio type.

    Attributes:
        label: Name of the node.
        group: Section of the Add menu; "" for types that are not nodes.
        main: Keys of the fields shown on the node itself, for a type with owners on the node of the owner.
        args: Constructor arguments after the model: `ALWAYS_ON`, a `Constant` or a `Part`.
        owners: Types whose node also shows the fields of this type, e.g. a loop for its sizing object.
        getter: Method of the owner that returns this object, or several with dots between them.
        on_demand: True if the owner has this object only once one of its values is set.
        partners: Input socket -> type its plug button adds.
        late: Parts the constructor makes itself; another one is set afterwards.
        supply_air_only: True to refuse the plant loops and outdoor air streams, where OpenStudio takes it by mistake.
            For availability managers: only for air loops.
        needs: Keys of the fields EnergyPlus cannot do without and OpenStudio leaves empty.
    """

    label: str
    group: str = ""
    main: tuple[str, ...] = ()
    args: tuple = ()
    owners: tuple[str, ...] = ()
    getter: str = ""
    on_demand: bool = False
    partners: tuple[tuple[str, str], ...] = ()
    late: tuple[Part, ...] = ()
    supply_air_only: bool = False
    needs: tuple[str, ...] = ()

    @property
    def parts(self) -> tuple[Part, ...]:
        """All built-in components."""
        return (*(a for a in self.args if isinstance(a, Part)), *self.late)


# Field of the availability managers with a sensor: OpenStudio wants a node, the user chooses a place of the loop
SENSOR = "sensorNode"
SENSOR_PLACES = {  # choice -> method of the loop, "" = outdoor air
    "SupplyOutlet": "supplyOutletNode",
    "SupplyInlet": "supplyInletNode",
    "DemandInlet": "demandInletNode",
    "DemandOutlet": "demandOutletNode",
    "OutdoorAir": "",
}
_SENSOR = dict(
    key=SENSOR,
    label="Sensor",
    kind=ENUM,
    choices=tuple(SENSOR_PLACES),
    default="SupplyOutlet",
    setter="setSensorNode",
    note="Place where the temperature is measured. SupplyInlet is what comes back from the building.",
)

# Field of a VRF outdoor unit. The third choice, WaterCooled, follows from the link to a condenser loop.
CONDENSER = "condenserType"
_CONDENSER = dict(
    key=CONDENSER,
    label="Condenser Type",
    kind=ENUM,
    choices=("AirCooled", "EvaporativelyCooled"),
    default="AirCooled",
    setter="setCondenserType",
    note="How the outdoor unit gives off its heat. Linked to a plant loop it is cooled by water.",
)
WATER_COOLED = {  # what a link to a condenser loop decides; EnergyPlus accepts nothing else
    CONDENSER: "WaterCooled",
    "heatingPerformanceCurveOutdoorTemperatureType": "DryBulbTemperature",
}
MASTER_CONTROL = "masterThermostatPriorityControlType"
_MASTER_CONTROL = dict(
    key=MASTER_CONTROL,
    label="Master Thermostat Priority Control Type",
    kind=ENUM,
    choices=("LoadPriority", "ZonePriority", "ThermostatOffsetPriority", "MasterThermostatPriority"),
    default="LoadPriority",
    setter="setMasterThermostatPriorityControlType",
    note="Decides whether the system heats or cools: the sum of the loads, the number of zones, the zone farthest from "
    "its setpoint, or one zone. Without effect with heat recovery.",
)

_VRF_COOLING, _VRF_HEATING = "CoilCoolingDXVariableRefrigerantFlow", "CoilHeatingDXVariableRefrigerantFlow"
_FANS = ("FanConstantVolume", "FanVariableVolume", "FanOnOff", "FanSystemModel")
_HEATERS = ("CoilHeatingWater", "CoilHeatingElectric", "CoilHeatingGas")
_RECOVERY = "HeatExchangerAirToAirSensibleAndLatent"
_CYCLING = ("FanOnOff", "FanSystemModel")

TYPES: dict[str, Override] = {
    # --- loops
    "AirLoopHVAC": Override(
        "Air Loop",
        LOOPS,
        main=("designSupplyAirFlowRate", "nightCycleControlType"),
        partners=(
            ("supply", "AirLoopHVACOutdoorAirSystem"),
            ("demand", "AirTerminalSingleDuctVAVReheat"),
            ("controls", "AvailabilityManagerNightCycle"),
        ),
    ),
    "SizingSystem": Override(
        "System Sizing",
        main=("centralCoolingDesignSupplyAirTemperature", "centralHeatingDesignSupplyAirTemperature"),
        owners=("AirLoopHVAC",),
        getter="sizingSystem",
    ),
    "PlantLoop": Override(
        "Plant Loop",
        LOOPS,
        main=("fluidType",),
        partners=(("supply", "BoilerHotWater"),),
    ),
    "SizingPlant": Override(
        "Plant Sizing",
        main=("loopType", "designLoopExitTemperature", "loopDesignTemperatureDifference"),
        owners=("PlantLoop",),
        getter="sizingPlant",
    ),
    "AirLoopHVACOutdoorAirSystem": Override("Outdoor Air System", AIR),
    "ControllerOutdoorAir": Override(
        "Outdoor Air Controller",
        main=("minimumOutdoorAirFlowRate", "economizerControlType"),
        owners=("AirLoopHVACOutdoorAirSystem",),
        getter="getControllerOutdoorAir",
    ),
    # --- plant
    "PumpConstantSpeed": Override(
        "Pump, Constant Speed", PLANT, main=("ratedFlowRate", "ratedPumpHead", "motorEfficiency", "pumpControlType")
    ),
    "PumpVariableSpeed": Override(
        "Pump, Variable Speed", PLANT, main=("ratedFlowRate", "ratedPumpHead", "motorEfficiency", "pumpControlType")
    ),
    "BoilerHotWater": Override(
        "Boiler", PLANT, main=("fuelType", "nominalCapacity", "nominalThermalEfficiency", "designWaterFlowRate")
    ),
    "ChillerElectricEIR": Override(
        "Chiller, Electric", PLANT, main=("referenceCapacity", "referenceCOP", "chillerFlowMode")
    ),
    "CoolingTowerSingleSpeed": Override(
        "Cooling Tower, Single Speed",
        PLANT,
        main=("designWaterFlowRate", "designAirFlowRate", "fanPoweratDesignAirFlowRate"),
    ),
    "DistrictHeatingWater": Override("District Heating", PLANT, main=("nominalCapacity",)),
    "DistrictCooling": Override("District Cooling", PLANT, main=("nominalCapacity",)),
    "PipeAdiabatic": Override("Bypass Pipe", PLANT),
    "HeaderedPumpsConstantSpeed": Override(
        "Pumps in Parallel, Constant Speed",
        PLANT,
        main=(
            "numberofPumpsinBank",
            "totalRatedFlowRate",
            "ratedPumpHead",
            "motorEfficiency",
        ),
    ),
    "HeaderedPumpsVariableSpeed": Override(
        "Pumps in Parallel, Variable Speed",
        PLANT,
        main=(
            "numberofPumpsinBank",
            "totalRatedFlowRate",
            "ratedPumpHead",
            "motorEfficiency",
        ),
    ),
    "HeatPumpPlantLoopEIRHeating": Override(
        "Heat Pump, Plant Heating",
        PLANT,
        main=(
            "referenceCapacity",
            "referenceCoefficientofPerformance",
        ),
    ),
    "HeatPumpPlantLoopEIRCooling": Override(
        "Heat Pump, Plant Cooling",
        PLANT,
        main=(
            "referenceCapacity",
            "referenceCoefficientofPerformance",
        ),
    ),
    "HeatPumpWaterToWaterEquationFitHeating": Override(
        "Heat Pump, Water to Water Heating",
        PLANT,
        main=("ratedHeatingCapacity", "ratedHeatingPowerConsumption", "referenceCoefficientofPerformance"),
    ),
    "HeatPumpWaterToWaterEquationFitCooling": Override(
        "Heat Pump, Water to Water Cooling",
        PLANT,
        main=("ratedCoolingCapacity", "ratedCoolingPowerConsumption", "referenceCoefficientofPerformance"),
    ),
    "HeatExchangerFluidToFluid": Override(
        "Heat Exchanger, Water",
        PLANT,
        main=(
            "heatExchangerUFactorTimesAreaValue",
            "controlType",
            "heatTransferMeteringEndUseType",
        ),
    ),
    "GroundHeatExchangerVertical": Override(
        "Ground Heat Exchanger, Vertical",
        PLANT,
        main=(
            "designFlowRate",
            "numberofBoreHoles",
            "boreHoleLength",
        ),
    ),
    "CoolingTowerTwoSpeed": Override(
        "Cooling Tower, Two Speed",
        PLANT,
        main=(
            "designWaterFlowRate",
            "highFanSpeedAirFlowRate",
            "highFanSpeedFanPower",
        ),
    ),
    "CoolingTowerVariableSpeed": Override(
        "Cooling Tower, Variable Speed",
        PLANT,
        main=(
            "designWaterFlowRate",
            "designAirFlowRate",
            "designFanPower",
        ),
    ),
    "FluidCoolerSingleSpeed": Override(
        "Fluid Cooler, Dry",
        PLANT,
        main=(
            "designWaterFlowRate",
            "designAirFlowRate",
            "nominalCapacity",
        ),
    ),
    "EvaporativeFluidCoolerSingleSpeed": Override(
        "Fluid Cooler, Evaporative",
        PLANT,
        main=(
            "designAirFlowRate",
            "designWaterFlowRate",
        ),
    ),
    "WaterHeaterMixed": Override(
        "Water Heater",
        PLANT,
        main=(
            "tankVolume",
            "heaterMaximumCapacity",
            "heaterFuelType",
            "heaterThermalEfficiency",
        ),
    ),
    "WaterUseConnections": Override("Water Use", PLANT),
    "WaterUseEquipment": Override(
        "Water Use Schedule",
        main=("flowRateFractionSchedule",),
        owners=("WaterUseConnections",),
        getter="waterUseEquipment",
    ),
    "WaterUseEquipmentDefinition": Override(
        "Water Use Definition",
        main=("peakFlowRate", "targetTemperatureSchedule"),
        owners=("WaterUseConnections",),
        getter="waterUseEquipment.waterUseEquipmentDefinition",
    ),
    # --- air
    "FanConstantVolume": Override(
        "Fan, Constant Volume", AIR, main=("maximumFlowRate", "pressureRise", "fanTotalEfficiency")
    ),
    "FanVariableVolume": Override(
        "Fan, Variable Volume",
        AIR,
        main=("maximumFlowRate", "pressureRise", "fanTotalEfficiency", "fanPowerMinimumFlowFraction"),
    ),
    "FanOnOff": Override("Fan, On Off", AIR, main=("maximumFlowRate", "pressureRise", "fanTotalEfficiency")),
    "CoilHeatingWater": Override(
        "Heating Coil, Water", AIR, main=("ratedCapacity", "maximumWaterFlowRate", "uFactorTimesAreaValue")
    ),
    "CoilCoolingWater": Override("Cooling Coil, Water", AIR, main=("designWaterFlowRate", "designAirFlowRate")),
    "ControllerWaterCoil": Override(
        "Water Coil Controller", owners=("CoilHeatingWater", "CoilCoolingWater"), getter="controllerWaterCoil"
    ),
    "CoilHeatingElectric": Override("Heating Coil, Electric", AIR, main=("nominalCapacity", "efficiency")),
    "CoilHeatingGas": Override("Heating Coil, Gas", AIR, main=("fuelType", "nominalCapacity", "gasBurnerEfficiency")),
    "CoilCoolingDXSingleSpeed": Override(
        "Cooling Coil, DX Single Speed",
        AIR,
        main=("ratedTotalCoolingCapacity", "ratedSensibleHeatRatio", "ratedCOP", "ratedAirFlowRate"),
    ),
    "CoilCoolingDXTwoSpeed": Override(
        "Cooling Coil, DX Two Speed",
        AIR,
        main=("ratedHighSpeedTotalCoolingCapacity", "ratedHighSpeedCOP", "ratedLowSpeedTotalCoolingCapacity"),
    ),
    "CoilHeatingDXSingleSpeed": Override(
        "Heating Coil, DX Single Speed", AIR, main=("ratedTotalHeatingCapacity", "ratedCOP", "ratedAirFlowRate")
    ),
    "HeatExchangerAirToAirSensibleAndLatent": Override(
        "Heat Recovery",
        AIR,
        main=(
            "nominalSupplyAirFlowRate",
            "sensibleEffectivenessat100HeatingAirFlow",
            "sensibleEffectivenessat100CoolingAirFlow",
            "heatExchangerType",
        ),
    ),
    "FanSystemModel": Override(
        "Fan, System Model",
        AIR,
        main=(
            "designMaximumAirFlowRate",
            "designPressureRise",
            "fanTotalEfficiency",
            "speedControlMethod",
        ),
    ),
    "EvaporativeCoolerDirectResearchSpecial": Override(
        "Evaporative Cooler, Direct",
        AIR,
        main=(
            "coolerDesignEffectiveness",
            "primaryAirDesignFlowRate",
        ),
        args=(ALWAYS_ON,),
    ),
    "EvaporativeCoolerIndirectResearchSpecial": Override(
        "Evaporative Cooler, Indirect",
        AIR,
        main=(
            "coolerMaximumEffectiveness",
            "primaryDesignAirFlowRate",
        ),
    ),
    "HumidifierSteamElectric": Override(
        "Humidifier, Electric",
        AIR,
        main=(
            "ratedCapacity",
            "ratedPower",
        ),
        supply_air_only=True,
    ),
    "HumidifierSteamGas": Override(
        "Humidifier, Gas",
        AIR,
        main=(
            "ratedCapacity",
            "ratedGasUseRate",
            "thermalEfficiency",
        ),
        supply_air_only=True,
    ),
    "CoilHeatingWaterToAirHeatPumpEquationFit": Override(
        "Heating Coil, Water Source Heat Pump",
        AIR,
        main=(
            "ratedHeatingCapacity",
            "ratedHeatingCoefficientofPerformance",
        ),
    ),
    "CoilCoolingWaterToAirHeatPumpEquationFit": Override(
        "Cooling Coil, Water Source Heat Pump",
        AIR,
        main=(
            "ratedTotalCoolingCapacity",
            "ratedCoolingCoefficientofPerformance",
        ),
    ),
    # --- unitary systems: fan and coils in one component of the supply air
    "AirLoopHVACUnitarySystem": Override(
        "Unitary System",
        AIR,
        main=(
            "controlType",
            "controllingZoneorThermostatLocation",
            "supplyAirFanOperatingModeSchedule",
            "fanPlacement",
        ),
        late=(
            Part("supplyFan", "Fan", "FanOnOff", optional=True, types=_FANS),
            Part(
                "coolingCoil",
                "Cooling Coil",
                "CoilCoolingDXSingleSpeed",
                optional=True,
                types=(
                    "CoilCoolingWater",
                    "CoilCoolingDXSingleSpeed",
                    "CoilCoolingDXTwoSpeed",
                    "CoilCoolingWaterToAirHeatPumpEquationFit",
                ),
            ),
            Part(
                "heatingCoil",
                "Heating Coil",
                "CoilHeatingGas",
                optional=True,
                types=(
                    *_HEATERS,
                    "CoilHeatingDXSingleSpeed",
                    "CoilHeatingWaterToAirHeatPumpEquationFit",
                ),
            ),
            Part(
                "supplementalHeatingCoil",
                "Supplemental Heating Coil",
                "CoilHeatingElectric",
                optional=True,
                types=_HEATERS,
            ),
        ),
        supply_air_only=True,
    ),
    "AirLoopHVACUnitaryHeatPumpAirToAir": Override(
        "Unitary Heat Pump",
        AIR,
        main=("controllingZone", "supplyAirFanOperatingModeSchedule"),
        args=(
            ALWAYS_ON,
            Part("supplyAirFan", "Fan", "FanOnOff"),
            Part("heatingCoil", "Heating Coil", "CoilHeatingDXSingleSpeed"),
            Part("coolingCoil", "Cooling Coil", "CoilCoolingDXSingleSpeed"),
            Part(
                "supplementalHeatingCoil",
                "Supplemental Heating Coil",
                "CoilHeatingElectric",
                types=("CoilHeatingElectric", "CoilHeatingGas"),  # OpenStudio writes a water coil without air nodes
            ),
        ),
        supply_air_only=True,
    ),
    "AirLoopHVACUnitaryHeatCoolVAVChangeoverBypass": Override(
        "Unitary VAV with Bypass",
        AIR,
        main=("priorityControlMode", "supplyAirFanOperatingModeSchedule", "supplyAirFanPlacement"),
        args=(
            Part("supplyAirFan", "Fan", "FanConstantVolume"),
            Part("coolingCoil", "Cooling Coil", "CoilCoolingDXSingleSpeed"),
            Part("heatingCoil", "Heating Coil", "CoilHeatingGas"),
        ),
        supply_air_only=True,
    ),
    # --- zones
    "AirTerminalSingleDuctConstantVolumeNoReheat": Override(
        "Air Terminal, Constant Volume", TERMINALS, main=("maximumAirFlowRate",), args=(ALWAYS_ON,)
    ),
    "AirTerminalSingleDuctVAVNoReheat": Override(
        "Air Terminal, VAV", TERMINALS, main=("maximumAirFlowRate", "constantMinimumAirFlowFraction"), args=(ALWAYS_ON,)
    ),
    "AirTerminalSingleDuctVAVReheat": Override(
        "Air Terminal, VAV Reheat",
        TERMINALS,
        main=("maximumAirFlowRate", "constantMinimumAirFlowFraction", "maximumReheatAirTemperature"),
        args=(ALWAYS_ON, Part("reheatCoil", "Reheat Coil", "CoilHeatingWater")),
    ),
    "AirTerminalSingleDuctParallelPIUReheat": Override(
        "Air Terminal, Parallel Fan Powered",
        TERMINALS,
        main=("maximumPrimaryAirFlowRate", "maximumSecondaryAirFlowRate", "minimumPrimaryAirFlowFraction"),
        args=(
            ALWAYS_ON,
            Part("fan", "Fan", "FanConstantVolume"),
            Part("reheatCoil", "Reheat Coil", "CoilHeatingElectric"),
        ),
    ),
    "ZoneHVACFourPipeFanCoil": Override(
        "Fan Coil, Four Pipe",
        ZONES,
        main=("maximumSupplyAirFlowRate", "maximumOutdoorAirFlowRate", "capacityControlMethod"),
        args=(
            ALWAYS_ON,
            Part("supplyAirFan", "Fan", "FanOnOff"),
            Part("coolingCoil", "Cooling Coil", "CoilCoolingWater"),
            Part("heatingCoil", "Heating Coil", "CoilHeatingWater"),
        ),
    ),
    "ZoneHVACBaseboardConvectiveWater": Override(
        "Baseboard, Water", ZONES, args=(ALWAYS_ON, Part("heatingCoil", "Heating Coil", "CoilHeatingWaterBaseboard"))
    ),
    "CoilHeatingWaterBaseboard": Override(
        "Heating Coil, Baseboard", ZONES, main=("heatingDesignCapacity", "maximumWaterFlowRate")
    ),
    "ZoneHVACBaseboardConvectiveElectric": Override(
        "Baseboard, Electric", ZONES, main=("nominalCapacity", "efficiency")
    ),
    "ZoneHVACPackagedTerminalAirConditioner": Override(
        "Packaged Terminal AC",
        ZONES,
        main=("supplyAirFlowRateDuringCoolingOperation", "supplyAirFlowRateDuringHeatingOperation", "fanPlacement"),
        args=(
            ALWAYS_ON,
            Part("supplyAirFan", "Fan", "FanOnOff"),
            Part("heatingCoil", "Heating Coil", "CoilHeatingElectric"),
            Part("coolingCoil", "Cooling Coil", "CoilCoolingDXSingleSpeed"),
        ),
    ),
    "ZoneHVACPackagedTerminalHeatPump": Override(
        "Packaged Terminal Heat Pump",
        ZONES,
        main=("supplyAirFlowRateDuringCoolingOperation", "supplyAirFlowRateDuringHeatingOperation", "fanPlacement"),
        args=(
            ALWAYS_ON,
            Part("supplyAirFan", "Fan", "FanOnOff"),
            Part("heatingCoil", "Heating Coil", "CoilHeatingDXSingleSpeed"),
            Part("coolingCoil", "Cooling Coil", "CoilCoolingDXSingleSpeed"),
            Part("supplementalHeatingCoil", "Supplemental Heating Coil", "CoilHeatingElectric"),
        ),
    ),
    "AirTerminalSingleDuctConstantVolumeReheat": Override(
        "Air Terminal, Constant Volume Reheat",
        TERMINALS,
        main=(
            "maximumAirFlowRate",
            "maximumReheatAirTemperature",
        ),
        args=(
            ALWAYS_ON,
            Part("reheatCoil", "Reheat Coil", "CoilHeatingWater"),
        ),
    ),
    "AirTerminalSingleDuctSeriesPIUReheat": Override(
        "Air Terminal, Series Fan Powered",
        TERMINALS,
        main=(
            "maximumAirFlowRate",
            "maximumPrimaryAirFlowRate",
            "minimumPrimaryAirFlowFraction",
        ),
        args=(
            Part("fan", "Fan", "FanConstantVolume"),
            Part("reheatCoil", "Reheat Coil", "CoilHeatingElectric"),
        ),
    ),
    "AirTerminalSingleDuctVAVHeatAndCoolNoReheat": Override(
        "Air Terminal, VAV Heat and Cool",
        TERMINALS,
        main=(
            "maximumAirFlowRate",
            "zoneMinimumAirFlowFraction",
        ),
    ),
    "AirTerminalSingleDuctVAVHeatAndCoolReheat": Override(
        "Air Terminal, VAV Heat and Cool Reheat",
        TERMINALS,
        main=(
            "maximumAirFlowRate",
            "zoneMinimumAirFlowFraction",
        ),
        args=(Part("reheatCoil", "Reheat Coil", "CoilHeatingWater"),),
    ),
    "AirTerminalSingleDuctConstantVolumeCooledBeam": Override(
        "Chilled Beam",
        TERMINALS,
        main=(
            "supplyAirVolumetricFlowRate",
            "cooledBeamType",
            "numberofBeams",
        ),
        args=(
            ALWAYS_ON,
            Part("coolingCoil", "Cooling Coil", "CoilCoolingCooledBeam", "coilCoolingCooledBeam"),
        ),
    ),
    "CoilCoolingCooledBeam": Override("Cooling Coil, Chilled Beam", ZONES),
    "AirTerminalDualDuctVAV": Override(
        "Air Terminal, Dual Duct VAV", TERMINALS, main=("maximumDamperAirFlowRate", "zoneMinimumAirFlowFraction")
    ),
    "AirTerminalDualDuctConstantVolume": Override(
        "Air Terminal, Dual Duct Constant Volume", TERMINALS, main=("maximumAirFlowRate",)
    ),
    OUTDOOR_AIR_TERMINAL: Override(
        "Air Terminal, Dual Duct Outdoor Air",
        TERMINALS,
        main=("maximumTerminalAirFlowRate", "controlForOutdoorAir", "perPersonVentilationRateMode"),
    ),
    "AirLoopHVACSupplyPlenum": Override("Supply Plenum", TERMINALS),
    "AirLoopHVACReturnPlenum": Override(
        "Return Plenum", TERMINALS, partners=(("air", "AirTerminalSingleDuctVAVReheat"),)
    ),
    "ZoneHVACUnitHeater": Override(
        "Unit Heater",
        ZONES,
        main=(
            "maximumSupplyAirFlowRate",
            "fanControlType",
        ),
        args=(
            ALWAYS_ON,
            Part("supplyAirFan", "Fan", "FanConstantVolume"),
            Part("heatingCoil", "Heating Coil", "CoilHeatingElectric"),
        ),
    ),
    "ZoneHVACWaterToAirHeatPump": Override(
        "Water Source Heat Pump",
        ZONES,
        main=(
            "supplyAirFlowRateDuringCoolingOperation",
            "supplyAirFlowRateDuringHeatingOperation",
            "fanPlacement",
        ),
        args=(
            ALWAYS_ON,
            Part("supplyAirFan", "Fan", "FanOnOff"),
            Part("heatingCoil", "Heating Coil", "CoilHeatingWaterToAirHeatPumpEquationFit"),
            Part("coolingCoil", "Cooling Coil", "CoilCoolingWaterToAirHeatPumpEquationFit"),
            Part("supplementalHeatingCoil", "Supplemental Heating Coil", "CoilHeatingElectric"),
        ),
    ),
    "ZoneHVACBaseboardRadiantConvectiveWater": Override(
        "Baseboard, Radiant Water",
        ZONES,
        main=("fractionRadiant",),
        late=(Part("heatingCoil", "Heating Coil", "CoilHeatingWaterBaseboardRadiant"),),
    ),
    "CoilHeatingWaterBaseboardRadiant": Override(
        "Heating Coil, Radiant Baseboard",
        ZONES,
        main=(
            "heatingDesignCapacity",
            "maximumWaterFlowRate",
        ),
    ),
    "ZoneHVACBaseboardRadiantConvectiveElectric": Override(
        "Baseboard, Radiant Electric",
        ZONES,
        main=(
            "heatingDesignCapacity",
            "efficiency",
            "fractionRadiant",
        ),
    ),
    "ZoneHVACCoolingPanelRadiantConvectiveWater": Override(
        "Cooling Panel",
        ZONES,
        main=("fractionRadiant",),
        late=(Part("coolingCoil", "Cooling Coil", "CoilCoolingWaterPanelRadiant"),),
    ),
    "CoilCoolingWaterPanelRadiant": Override(
        "Cooling Coil, Panel",
        ZONES,
        main=(
            "coolingDesignCapacity",
            "maximumChilledWaterFlowRate",
            "controlType",
        ),
    ),
    "ZoneHVACHighTemperatureRadiant": Override(
        "Radiant Heater, High Temperature",
        ZONES,
        main=(
            "maximumPowerInput",
            "fuelType",
            "combustionEfficiency",
            "heatingSetpointTemperatureSchedule",
        ),
        needs=("heatingSetpointTemperatureSchedule",),
    ),
    "ZoneHVACDehumidifierDX": Override(
        "Dehumidifier",
        ZONES,
        main=(
            "ratedWaterRemoval",
            "ratedEnergyFactor",
            "ratedAirFlowRate",
        ),
    ),
    "FanZoneExhaust": Override(
        "Exhaust Fan",
        ZONES,
        main=(
            "maximumFlowRate",
            "pressureRise",
            "fanTotalEfficiency",
        ),
    ),
    "ZoneVentilationDesignFlowRate": Override(
        "Zone Ventilation",
        ZONES,
        main=(
            "designFlowRate",
            "airChangesperHour",
            "ventilationType",
        ),
    ),
    "AirConditionerVariableRefrigerantFlow": Override(
        "VRF Outdoor Unit",
        ZONES,
        main=(
            "grossRatedTotalCoolingCapacity",
            "grossRatedCoolingCOP",
            "ratedHeatingCOP",
            "heatPumpWasteHeatRecovery",
        ),
    ),
    "ZoneHVACTerminalUnitVariableRefrigerantFlow": Override(
        "VRF Indoor Unit",
        ZONES,
        main=(
            "supplyAirFlowRateDuringCoolingOperation",
            "supplyAirFlowRateDuringHeatingOperation",
            "supplyAirFanOperatingModeSchedule",
            "supplyAirFanPlacement",
        ),
        args=(
            Part("coolingCoil", "Cooling Coil", _VRF_COOLING, types=(_VRF_COOLING,)),
            Part("heatingCoil", "Heating Coil", _VRF_HEATING, types=(_VRF_HEATING,)),
            Part("supplyAirFan", "Fan", "FanOnOff", types=("FanConstantVolume", "FanOnOff", "FanSystemModel")),
        ),
        late=(
            Part(
                "supplementalHeatingCoil",
                "Supplemental Heating Coil",
                "CoilHeatingElectric",
                optional=True,
                types=("CoilHeatingElectric", "CoilHeatingGas"),  # EnergyPlus never sends water through a water coil
            ),
        ),
        partners=(("refrigerant", "AirConditionerVariableRefrigerantFlow"),),
    ),
    "CoilCoolingDXVariableRefrigerantFlow": Override(
        "Cooling Coil, VRF", ZONES, main=("ratedTotalCoolingCapacity", "ratedSensibleHeatRatio", "ratedAirFlowRate")
    ),
    "CoilHeatingDXVariableRefrigerantFlow": Override(
        "Heating Coil, VRF", ZONES, main=("ratedTotalHeatingCapacity", "ratedAirFlowRate")
    ),
    "ZoneHVACLowTempRadiantVarFlow": Override(
        "Radiant Surfaces, Variable Flow",
        ZONES,
        main=(RADIANT_SURFACES, "temperatureControlType", "hydronicTubingLength"),
        late=(
            Part("heatingCoil", "Heating Coil", "CoilHeatingLowTempRadiantVarFlow", optional=True),
            Part("coolingCoil", "Cooling Coil", "CoilCoolingLowTempRadiantVarFlow", optional=True),
        ),
    ),
    "CoilHeatingLowTempRadiantVarFlow": Override(
        "Heating Coil, Radiant Variable Flow",
        ZONES,
        main=("heatingControlTemperatureSchedule", "heatingControlThrottlingRange", "maximumHotWaterFlow"),
        args=(RADIANT_HEATING,),
    ),
    "CoilCoolingLowTempRadiantVarFlow": Override(
        "Cooling Coil, Radiant Variable Flow",
        ZONES,
        main=(
            "coolingControlTemperatureSchedule",
            "coolingControlThrottlingRange",
            "maximumColdWaterFlow",
            "condensationControlType",
        ),
        args=(RADIANT_COOLING,),
    ),
    "ZoneHVACLowTempRadiantConstFlow": Override(
        "Radiant Surfaces, Constant Flow",
        ZONES,
        main=(RADIANT_SURFACES, "temperatureControlType", "hydronicTubingLength", "ratedFlowRate"),
        args=(
            ALWAYS_ON,
            Part("heatingCoil", "Heating Coil", "CoilHeatingLowTempRadiantConstFlow", optional=True),
            Part("coolingCoil", "Cooling Coil", "CoilCoolingLowTempRadiantConstFlow", optional=True),
        ),
    ),
    "CoilHeatingLowTempRadiantConstFlow": Override(
        "Heating Coil, Radiant Constant Flow",
        ZONES,
        main=(
            "heatingHighWaterTemperatureSchedule",
            "heatingLowWaterTemperatureSchedule",
            "heatingHighControlTemperatureSchedule",
            "heatingLowControlTemperatureSchedule",
        ),
        args=(
            Constant("Zonal Radiant Heating Water High", 40.0),
            Constant("Zonal Radiant Heating Water Low", 25.0),
            Constant("Zonal Radiant Heating Control High", 21.0),
            Constant("Zonal Radiant Heating Control Low", 19.0),
        ),
    ),
    "CoilCoolingLowTempRadiantConstFlow": Override(
        "Cooling Coil, Radiant Constant Flow",
        ZONES,
        main=(
            "coolingHighWaterTemperatureSchedule",
            "coolingLowWaterTemperatureSchedule",
            "coolingHighControlTemperatureSchedule",
            "coolingLowControlTemperatureSchedule",
        ),
        args=(
            Constant("Zonal Radiant Cooling Water High", 20.0),
            Constant("Zonal Radiant Cooling Water Low", 15.0),
            Constant("Zonal Radiant Cooling Control High", 27.0),
            Constant("Zonal Radiant Cooling Control Low", 25.0),
        ),
    ),
    "ZoneHVACLowTemperatureRadiantElectric": Override(
        "Radiant Surfaces, Electric",
        ZONES,
        main=(
            RADIANT_SURFACES,
            "maximumElectricalPowertoPanel",
            "heatingSetpointTemperatureSchedule",
            "heatingThrottlingRange",
        ),
        args=(ALWAYS_ON, RADIANT_HEATING),
    ),
    VENTILATOR: Override(
        "Energy Recovery Ventilator",
        ZONES,
        main=(
            "supplyAirFlowRate",
            "exhaustAirFlowRate",
            "ventilationRateperUnitFloorArea",
            "ventilationRateperOccupant",
        ),
        args=(
            Part("heatExchanger", "Heat Recovery", _RECOVERY, types=(_RECOVERY,)),
            Part("supplyAirFan", "Supply Fan", "FanOnOff", types=_CYCLING),
            Part("exhaustAirFan", "Exhaust Fan", "FanOnOff", types=_CYCLING),
        ),
    ),
    f"{VENTILATOR}Controller": Override(
        "Ventilator Controller", owners=(VENTILATOR,), getter="controller", on_demand=True
    ),
    UNIT_VENTILATOR: Override(
        "Unit Ventilator",
        ZONES,
        main=(
            "maximumSupplyAirFlowRate",
            "outdoorAirControlType",
            "minimumOutdoorAirFlowRate",
            "maximumOutdoorAirFlowRate",
        ),
        args=(Part("supplyAirFan", "Fan", "FanConstantVolume", types=_FANS),),
        late=(
            Part("coolingCoil", "Cooling Coil", "CoilCoolingWater", optional=True, types=("CoilCoolingWater",)),
            Part("heatingCoil", "Heating Coil", "CoilHeatingWater", optional=True, types=_HEATERS),
        ),
    ),
    "SizingZone": Override("Zone Sizing", owners=("ThermalZone",), getter="sizingZone"),
    # --- controls
    "SetpointManagerScheduled": Override(
        "Setpoint, Scheduled", CONTROLS, main=("schedule", "controlVariable"), args=(TEMPERATURE,)
    ),
    "SetpointManagerSingleZoneReheat": Override(
        "Setpoint, Single Zone Reheat",
        CONTROLS,
        main=("controlZone", "minimumSupplyAirTemperature", "maximumSupplyAirTemperature"),
    ),
    "SetpointManagerOutdoorAirReset": Override(
        "Setpoint, Outdoor Air Reset",
        CONTROLS,
        main=(
            "outdoorLowTemperature",
            "setpointatOutdoorLowTemperature",
            "outdoorHighTemperature",
            "setpointatOutdoorHighTemperature",
        ),
    ),
    "SetpointManagerFollowOutdoorAirTemperature": Override(
        "Setpoint, Follow Outdoor Air",
        CONTROLS,
        main=("offsetTemperatureDifference", "minimumSetpointTemperature", "maximumSetpointTemperature"),
    ),
    "SetpointManagerMixedAir": Override("Setpoint, Mixed Air", CONTROLS),
    "SetpointManagerWarmest": Override(
        "Setpoint, Warmest Zone",
        CONTROLS,
        main=(
            "minimumSetpointTemperature",
            "maximumSetpointTemperature",
            "strategy",
        ),
    ),
    "SetpointManagerColdest": Override(
        "Setpoint, Coldest Zone",
        CONTROLS,
        main=(
            "minimumSetpointTemperature",
            "maximumSetpointTemperature",
            "strategy",
        ),
    ),
    "SetpointManagerSingleZoneCooling": Override(
        "Setpoint, Single Zone Cooling",
        CONTROLS,
        main=(
            "controlZone",
            "minimumSupplyAirTemperature",
            "maximumSupplyAirTemperature",
        ),
    ),
    "SetpointManagerSingleZoneHeating": Override(
        "Setpoint, Single Zone Heating",
        CONTROLS,
        main=(
            "controlZone",
            "minimumSupplyAirTemperature",
            "maximumSupplyAirTemperature",
        ),
    ),
    "SetpointManagerMultiZoneCoolingAverage": Override(
        "Setpoint, Average Cooling",
        CONTROLS,
        main=(
            "minimumSetpointTemperature",
            "maximumSetpointTemperature",
        ),
    ),
    "SetpointManagerMultiZoneHeatingAverage": Override(
        "Setpoint, Average Heating",
        CONTROLS,
        main=(
            "minimumSetpointTemperature",
            "maximumSetpointTemperature",
        ),
    ),
    "SetpointManagerMultiZoneHumidityMinimum": Override(
        "Setpoint, Minimum Humidity",
        CONTROLS,
        main=(
            "minimumSetpointHumidityRatio",
            "maximumSetpointHumidityRatio",
        ),
    ),
    "SetpointManagerMultiZoneHumidityMaximum": Override(
        "Setpoint, Maximum Humidity",
        CONTROLS,
        main=(
            "minimumSetpointHumidityRatio",
            "maximumSetpointHumidityRatio",
        ),
    ),
    "SetpointManagerFollowGroundTemperature": Override(
        "Setpoint, Follow Ground",
        CONTROLS,
        main=(
            "referenceGroundTemperatureObjectType",
            "offsetTemperatureDifference",
            "minimumSetpointTemperature",
            "maximumSetpointTemperature",
        ),
    ),
    "SetpointManagerScheduledDualSetpoint": Override(
        "Setpoint, Scheduled High and Low",
        CONTROLS,
        main=("highSetpointSchedule", "lowSetpointSchedule"),
        needs=("highSetpointSchedule", "lowSetpointSchedule"),
    ),
    # --- operation of the loops
    "AvailabilityManagerNightCycle": Override(
        "Night Cycle", OPERATION, main=("controlType", "thermostatTolerance", "cyclingRunTime"), supply_air_only=True
    ),
    "AvailabilityManagerOptimumStart": Override(
        "Optimum Start",
        OPERATION,
        main=("controlType", "controlZone", "maximumValueforOptimumStartTime", "controlAlgorithm"),
        supply_air_only=True,
    ),
    "AvailabilityManagerNightVentilation": Override(
        "Night Ventilation",
        OPERATION,
        main=(
            "ventilationTemperatureSchedule",
            "ventilationTemperatureDifference",
            "controlZone",
            "nightVentingFlowFraction",
        ),
        supply_air_only=True,
        needs=("ventilationTemperatureSchedule",),
    ),
    "AvailabilityManagerScheduled": Override("Availability, Scheduled", OPERATION, main=("schedule",)),
    "AvailabilityManagerScheduledOn": Override("Availability, Scheduled On", OPERATION, main=("schedule",)),
    "AvailabilityManagerScheduledOff": Override(
        "Availability, Scheduled Off", OPERATION, main=("schedule",), needs=("schedule",)
    ),
    "AvailabilityManagerHighTemperatureTurnOff": Override(
        "Turn Off at High Temperature", OPERATION, main=(SENSOR, "temperature")
    ),
    "AvailabilityManagerHighTemperatureTurnOn": Override(
        "Turn On at High Temperature", OPERATION, main=(SENSOR, "temperature")
    ),
    "AvailabilityManagerLowTemperatureTurnOff": Override(
        "Turn Off at Low Temperature", OPERATION, main=(SENSOR, "temperature")
    ),
    "AvailabilityManagerLowTemperatureTurnOn": Override(
        "Turn On at Low Temperature", OPERATION, main=(SENSOR, "temperature")
    ),
    "PlantEquipmentOperationHeatingLoad": Override("Operation by Heating Load", OPERATION),
    "PlantEquipmentOperationCoolingLoad": Override("Operation by Cooling Load", OPERATION),
    "PlantEquipmentOperationOutdoorDryBulb": Override("Operation by Outdoor Dry-Bulb", OPERATION),
    "PlantEquipmentOperationOutdoorWetBulb": Override("Operation by Outdoor Wet-Bulb", OPERATION),
    "PlantEquipmentOperationOutdoorDewpoint": Override("Operation by Outdoor Dewpoint", OPERATION),
    "PlantEquipmentOperationOutdoorRelativeHumidity": Override("Operation by Outdoor Humidity", OPERATION),
}

# (type, setter) -> IDD field, where the names differ
FIELDS = {
    ("AirLoopHVACUnitaryHeatPumpAirToAir", "setControllingZone"): "Controlling Zone or Thermostat Location",
    (
        "AirConditionerVariableRefrigerantFlow",
        "setZoneforMasterThermostatLocation",
    ): "Zone Name for Master Thermostat Location",
    ("SizingSystem", "setAllOutdoorAirinCooling"): "100% Outdoor Air in Cooling",
    ("SizingSystem", "setAllOutdoorAirinHeating"): "100% Outdoor Air in Heating",
    (
        "ChillerElectricEIR",
        "setCoolingCapacityFunctionOfTemperature",
    ): "Cooling Capacity Function of Temperature Curve Name",
    (
        "ChillerElectricEIR",
        "setElectricInputToCoolingOutputRatioFunctionOfTemperature",
    ): "Electric Input to Cooling Output Ratio Function of Temperature Curve Name",
    (
        "ChillerElectricEIR",
        "setElectricInputToCoolingOutputRatioFunctionOfPLR",
    ): "Electric Input to Cooling Output Ratio Function of Part Load Ratio Curve Name",
    ("ChillerElectricEIR", "setBasinHeaterSchedule"): "Basin Heater Operating Schedule Name",
    ("HeatPumpWaterToWaterEquationFitHeating", "setRatedHeatingCapacity"): "Reference Heating Capacity",
    (
        "HeatPumpWaterToWaterEquationFitHeating",
        "setRatedHeatingPowerConsumption",
    ): "Reference Heating Power Consumption",
    ("HeatPumpWaterToWaterEquationFitCooling", "setRatedCoolingCapacity"): "Reference Cooling Capacity",
    (
        "HeatPumpWaterToWaterEquationFitCooling",
        "setRatedCoolingPowerConsumption",
    ): "Reference Cooling Power Consumption",
    (
        "AirTerminalSingleDuctVAVReheat",
        "setMinimumHotWaterOrStreamFlowRate",
    ): "Minimum Hot Water or Steam Flow Rate",
}

# Fields without an IDD field: type -> dictionaries of `HvacField` values
EXTRA = {
    "AirLoopHVAC": (
        dict(
            key="nightCycleControlType",
            label="Night Cycle Control Type",
            kind=ENUM,
            choices=("StayOff", "CycleOnAny", "CycleOnControlZone", "CycleOnAnyZoneFansOnly"),
            default="StayOff",
            setter="setNightCycleControlType",
            note="Lets the fan run at night when a zone leaves its setpoints.",
        ),
    ),
    "AirConditionerVariableRefrigerantFlow": (_MASTER_CONTROL, _CONDENSER),
    "AvailabilityManagerHighTemperatureTurnOff": (_SENSOR,),
    "AvailabilityManagerHighTemperatureTurnOn": (_SENSOR,),
    "AvailabilityManagerLowTemperatureTurnOff": (_SENSOR,),
    "AvailabilityManagerLowTemperatureTurnOn": (_SENSOR,),
}

# Autosize methods without effect; this one fails an assertion, which also resets the log settings
NO_AUTOSIZE = {("PlantLoop", "autosizeMinimumLoopFlowRate")}

# Limits that are off as long as they are empty: 0 °C is something else
NO_LIMIT = {
    (f"{VENTILATOR}Controller", f"set{x}")
    for x in ("TemperatureHighLimit", "TemperatureLowLimit", "EnthalpyHighLimit", "DewpointTemperatureLimit")
}

_ALIAS = "old name of another setter"
_LATER = "comes with phase 6"
_COMPILER = "set by the compiler from the links"
_FLOW = "follows from the air flow that is set last"
_NODE = "refers to a node of the loop, set by OpenStudio"
# Coefficients of a curve that has its own field
SKIP_PATTERN = re.compile(r"set\w+Coefficient\d")
# Kinds of curves that are not offered -> reason
SKIP_CURVES = {
    "CurveFanPressureRise": "only for fan components, which are not in the catalogue",
    "CurveFunctionalPressureDrop": "only for the pressure simulation of plant loops",
    "CurveTriquadratic": "no component of the catalogue takes three inputs",
}
# (type or "*", setter) -> reason
SKIP = {
    ("*", "setFanEfficiency"): _ALIAS,
    ("*", "setAvailableSchedule"): _ALIAS,
    ("*", "setParasiticElectricLoad"): _ALIAS,
    ("*", "setParasiticGasLoad"): _ALIAS,
    ("*", "setRatedEvaporatorFanPowerPerVolumeFlowRate"): _ALIAS,
    ("*", "setRatedSupplyFanPowerPerVolumeFlowRate"): _ALIAS,
    ("*", "setZoneMinimumAirFlowMethod"): _ALIAS,
    ("*", "setLatentEffectivenessat75CoolingAirFlow"): "writes a curve, which has its own field",
    ("*", "setLatentEffectivenessat75HeatingAirFlow"): "writes a curve, which has its own field",
    ("*", "setSensibleEffectivenessat75CoolingAirFlow"): "writes a curve, which has its own field",
    ("*", "setSensibleEffectivenessat75HeatingAirFlow"): "writes a curve, which has its own field",
    ("*", "setRatedLoadSideFlowRate"): _ALIAS,
    ("*", "setRatedSourceSideFlowRate"): _ALIAS,
    ("*", "setCoolerEffectiveness"): _ALIAS,
    ("AirConditionerVariableRefrigerantFlow", "setRatedCoolingCOP"): _ALIAS,
    ("AirConditionerVariableRefrigerantFlow", "setRatedTotalCoolingCapacity"): _ALIAS,
    ("AirConditionerVariableRefrigerantFlow", "setRatedTotalHeatingCapacity"): _ALIAS,
    ("AirConditionerVariableRefrigerantFlow", "setRatedTotalHeatingCapacitySizingRatio"): _ALIAS,
    ("*", "setMaximumCyclingRate"): "deprecated, not used any more",
    ("*", "setHeatPumpTimeConstant"): "deprecated, not used any more",
    ("*", "setFractionofOnCyclePowerUse"): "deprecated, not used any more",
    ("*", "setHeatPumpFanDelayTime"): "deprecated, not used any more",
    ("*", "setCompanionCoolingHeatPump"): _LATER,
    ("*", "setCompanionHeatingHeatPump"): _LATER,
    ("CurveDoubleExponentialDecay", "setCoefficient3C4"): _ALIAS,
    ("CurveDoubleExponentialDecay", "setCoefficient3C5"): _ALIAS,
    ("GroundHeatExchangerVertical", "setUndisturbedGroundTemperatureModel"): _LATER,
    ("CoolingTowerVariableSpeed", "setModelCoefficient"): _LATER,
    ("FanSystemModel", "setSpeeds"): _LATER,
    ("HeatExchangerFluidToFluid", "setComponentOverrideLoopDemandSideInletNode"): _NODE,
    ("HeatExchangerFluidToFluid", "setComponentOverrideLoopSupplySideInletNode"): _NODE,
    ("FluidCoolerSingleSpeed", "setOutdoorAirInletNode"): _NODE,
    ("EvaporativeCoolerDirectResearchSpecial", "setSensorNode"): _NODE,
    ("SetpointManagerMixedAir", "setFanInletNode"): _NODE,
    ("SetpointManagerMixedAir", "setFanOutletNode"): _NODE,
    ("SetpointManagerMixedAir", "setReferenceSetpointNode"): _NODE,
    ("WaterUseEquipment", "setDefinition"): _COMPILER,
    ("WaterUseEquipment", "setWaterUseEquipmentDefinition"): _COMPILER,
    ("WaterUseEquipment", "setSpace"): "only for the heat gains of the space",
    ("WaterUseEquipment", "setSpaceType"): "only for the heat gains of the space",
    (VENTILATOR, "setController"): _COMPILER,
    ("*", "setAvailabilityManagers"): _COMPILER,
    ("*", "setAvailabilityManagerPriority"): _COMPILER,
    ("AvailabilityManagerNightCycle", "setControlThermalZones"): _COMPILER,
    ("AvailabilityManagerNightCycle", "setCoolingControlThermalZones"): "all zones of the loop by default",
    ("AvailabilityManagerNightCycle", "setHeatingControlThermalZones"): "all zones of the loop by default",
    ("AvailabilityManagerNightCycle", "setHeatingZoneFansOnlyThermalZones"): "all zones of the loop by default",
    ("*", "setReturnPlenum"): _LATER,
    ("AirLoopHVACSupplyPlenum", "setThermalZone"): _COMPILER,
    ("AirTerminalDualDuctVAV", "setDesignSpecificationOutdoorAirObject"): _LATER,
    ("AirLoopHVACReturnPlenum", "setThermalZone"): _COMPILER,
    ("AirLoopHVACUnitaryHeatCoolVAVChangeoverBypass", "setPlenumorMixer"): _LATER,
    ("AirLoopHVACUnitaryHeatPumpAirToAir", "setFanPlacement"): "OpenStudio names the nodes for BlowThrough only",
    ("AirLoopHVACUnitarySystem", "setDesignSpecificationMultispeedObject"): _LATER,
    ("AirLoopHVACUnitarySystem", "setOutdoorDryBulbTemperatureSensorNodeName"): _NODE,
    ("AirLoopHVACUnitarySystem", "setSupplyAirFlowRateMethodDuringCoolingOperation"): _FLOW,
    ("AirLoopHVACUnitarySystem", "setSupplyAirFlowRateMethodDuringHeatingOperation"): _FLOW,
    ("AirLoopHVACUnitarySystem", "setSupplyAirFlowRateMethodWhenNoCoolingorHeatingisRequired"): _FLOW,
    (
        "AirConditionerVariableRefrigerantFlow",
        "setThermostatPrioritySchedule",
    ): "EnergyPlus refuses the control type Scheduled, although it is in its dictionary",
    (
        "ZoneHVACTerminalUnitVariableRefrigerantFlow",
        "setControllingZoneorThermostatLocation",
    ): "only for units in an air loop",
    ("PlantLoop", "setPlantEquipmentOperationHeatingLoad"): _COMPILER,
    ("PlantLoop", "setPlantEquipmentOperationCoolingLoad"): _COMPILER,
    ("PlantLoop", "setPrimaryPlantEquipmentOperationScheme"): _COMPILER,
    ("PlantLoop", "setLoopTemperatureSetpointNode"): _NODE,
    ("ControllerOutdoorAir", "setControllerMechanicalVentilation"): _LATER,
    ("ChillerElectricEIR", "setHeatRecoveryLeavingTemperatureSetpointNode"): _LATER,
    ("HeatPumpPlantLoopEIRHeating", "setCondenserType"): "follows from the link to a source loop, set by OpenStudio",
    ("HeatPumpPlantLoopEIRCooling", "setCondenserType"): "follows from the link to a source loop, set by OpenStudio",
    ("AirTerminalSingleDuctSeriesPIUReheat", "setFanControlType"): "the other choice needs a Fan:SystemModel",
    ("WaterHeaterMixed", "setSourceSideFlowControlMode"): _LATER,
    ("ChillerElectricEIR", "setCondenserType"): "follows from the link to a condenser loop, set by OpenStudio",
    ("AirTerminalSingleDuctParallelPIUReheat", "setFanControlType"): "the other choice needs a Fan:SystemModel",
    ("ControllerOutdoorAir", "setHighHumidityControl"): "deprecated, follows from the humidistat zone",
    ("CoilCoolingDXSingleSpeed", "setCondenserAirInletNodeName"): _NODE,
    ("CoilHeatingElectric", "setTemperatureSetpointNode"): _NODE,
    ("ControllerWaterCoil", "setSensorNode"): _NODE,
    ("ControllerWaterCoil", "setActuatorNode"): _NODE,
    ("ControllerWaterCoil", "setAction"): "differs for heating and cooling coils, set by OpenStudio",
    ("*", "setOutdoorAirMixerName"): "internal name",
    ("*", "setOutdoorAirMixerObjectType"): "internal name",
    ("AirLoopHVACOutdoorAirSystem", "setControllerOutdoorAir"): _COMPILER,
    ("SizingPlant", "setPlantLoop"): _COMPILER,
    ("SetpointManagerScheduled", "setControlVariableAndSchedule"): "sets two fields at once",
}
