"""Hand-written part of the HVAC catalogue: which OpenStudio types exist as nodes and what the wheel cannot tell.

To add a type, add an entry to `TYPES` and run `uv run python scripts/hvac_catalog.py`. The script stops with a list of
every setter it cannot assign to an IDD field; settle those in `FIELDS` (give the IDD field), `EXTRA` (no IDD field)
or `SKIP` (with the reason). Autosize methods that do nothing go into `NO_AUTOSIZE`.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..inspector.inspector_schema import ENUM

LOOPS, PLANT, AIR, ZONES, CONTROLS = "Loops", "Plant", "Air", "Zones", "Controls"
GROUPS = (LOOPS, PLANT, AIR, ZONES, CONTROLS)  # order of the Add menu

# constructor arguments that are not parts
ALWAYS_ON, TEMPERATURE = "@always_on", "@temperature"


@dataclass(frozen=True)
class Part:
    """A component built into another one.

    Attributes:
        key: Name of the socket in the specification; the setter is `set<Key>`.
        label: Text of the socket.
        default: Type created when nothing is linked.
    """

    key: str
    label: str
    default: str


@dataclass(frozen=True)
class Override:
    """Hand-written description of one OpenStudio type.

    Attributes:
        label: Name of the node.
        group: Section of the Add menu; "" for types that are not nodes.
        main: Keys of the fields shown on the node itself, for a type with owners on the node of the owner.
        args: Constructor arguments after the model: `ALWAYS_ON`, `TEMPERATURE` or a `Part`.
        owners: Types whose node also shows the fields of this type, e.g. a loop for its sizing object.
        getter: Method of the owner that returns this object.
        partners: Input socket -> type its plug button adds.
    """

    label: str
    group: str = ""
    main: tuple[str, ...] = ()
    args: tuple = ()
    owners: tuple[str, ...] = ()
    getter: str = ""
    partners: tuple[tuple[str, str], ...] = ()

    @property
    def parts(self) -> tuple[Part, ...]:
        """The built-in components among the constructor arguments."""
        return tuple(a for a in self.args if isinstance(a, Part))


TYPES: dict[str, Override] = {
    # --- loops
    "AirLoopHVAC": Override(
        "Air Loop",
        LOOPS,
        main=("designSupplyAirFlowRate", "nightCycleControlType"),
        partners=(("supply", "AirLoopHVACOutdoorAirSystem"), ("demand", "AirTerminalSingleDuctVAVReheat")),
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
    # --- zones
    "AirTerminalSingleDuctConstantVolumeNoReheat": Override(
        "Air Terminal, Constant Volume", ZONES, main=("maximumAirFlowRate",), args=(ALWAYS_ON,)
    ),
    "AirTerminalSingleDuctVAVNoReheat": Override(
        "Air Terminal, VAV", ZONES, main=("maximumAirFlowRate", "constantMinimumAirFlowFraction"), args=(ALWAYS_ON,)
    ),
    "AirTerminalSingleDuctVAVReheat": Override(
        "Air Terminal, VAV Reheat",
        ZONES,
        main=("maximumAirFlowRate", "constantMinimumAirFlowFraction", "maximumReheatAirTemperature"),
        args=(ALWAYS_ON, Part("reheatCoil", "Reheat Coil", "CoilHeatingWater")),
    ),
    "AirTerminalSingleDuctParallelPIUReheat": Override(
        "Air Terminal, Parallel Fan Powered",
        ZONES,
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
}

# (type, setter) -> IDD field, where the names differ
FIELDS = {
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
}

# Autosize methods without effect; this one fails an assertion, which also resets the log settings
NO_AUTOSIZE = {("PlantLoop", "autosizeMinimumLoopFlowRate")}

_ALIAS = "old name of another setter"
_LATER = "comes with phase 6"
_COMPILER = "set by the compiler from the links"
_NODE = "refers to a node of the loop, set by OpenStudio"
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
    ("*", "setAvailabilityManagers"): _LATER,
    ("*", "setAvailabilityManagerPriority"): _LATER,
    ("*", "setReturnPlenum"): _LATER,
    ("PlantLoop", "setPlantEquipmentOperationHeatingLoad"): _LATER,
    ("PlantLoop", "setPlantEquipmentOperationCoolingLoad"): _LATER,
    ("PlantLoop", "setPrimaryPlantEquipmentOperationScheme"): _LATER,
    ("PlantLoop", "setLoopTemperatureSetpointNode"): _NODE,
    ("ControllerOutdoorAir", "setControllerMechanicalVentilation"): _LATER,
    ("ChillerElectricEIR", "setHeatRecoveryLeavingTemperatureSetpointNode"): _LATER,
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
