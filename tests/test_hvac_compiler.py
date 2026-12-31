"""HVAC specifications built in OpenStudio: order of the components, copies per zone and every trap of the API."""

from dataclasses import replace

import pytest

from hvac_factory import (
    CONDENSER_CHAINS,
    CONDENSER_LOOP,
    DUAL_OUTDOOR,
    EACH_FAN,
    FULL_FLOW,
    HEATING,
    HEATING_CHAINS,
    HOT_WATER,
    RADIANT_CONST,
    RADIANT_ELECTRIC,
    UNIT,
    UNIT_HEAT_PUMP,
    UNIT_PARTS,
    UNIT_VENTILATOR,
    VENTILATOR,
    VENTILATOR_PARTS,
    VRF_INDOOR,
    VRF_OUTDOOR,
    WATER_COILS,
    build,
    dual,
    heat_floor,
    heating,
    hot_water,
    plenums,
    radiant,
    unitary,
    vav,
    ventilator,
    vrf,
)

openstudio = pytest.importorskip("openstudio")

from zonal.core.hvac import catalog as C
from zonal.core.hvac.compiler import compile_spec, schedule_range
from zonal.core.hvac.factory import BUILT_IN_SCHEDULES
from zonal.core.hvac.sockets import THERMAL_ZONES
from zonal.core.hvac.spec import AUTOSIZE, CurveSpec, HvacSpec, LinkSpec, dumps
from zonal.core.hvac.topology import BUILT_IN_RANGES
from zonal.core.inspector.inspector_schema import dumps_model
from zonal.core.osm.gltf_reader import Face, GltfScene
from zonal.core.osm.osm_builder import BuildOptions, build_model

osm = openstudio.model
ROOMS = ("Room 1", "Room 2")
BOILER, SETPOINT = "BoilerHotWater", "SetpointManagerScheduled"


@pytest.fixture
def model():
    """Two zones with thermostats and a design day: a specification without problems gives no warning."""
    m = osm.Model()
    for name in ROOMS:
        zone = osm.ThermalZone(m)
        zone.setName(name)
        zone.setThermostatSetpointDualSetpoint(osm.ThermostatSetpointDualSetpoint(m))
    osm.DesignDay(m)
    return m


def run(model, spec):
    """Compile and return the warnings."""
    warnings = []

    def schedule(name):
        found = model.getScheduleByName(name)
        return found.get() if found.is_initialized() else None

    compile_spec(openstudio, model, spec, warnings.append, schedule)
    return warnings


def names(components):
    """Names in the order of the loop, without nodes, splitters, mixers and zones."""
    hidden = ("OS_Node", "OS_Connector_Splitter", "OS_Connector_Mixer", "OS_ThermalZone")
    hidden += ("OS_AirLoopHVAC_ZoneSplitter", "OS_AirLoopHVAC_ZoneMixer")
    return [c.nameString() for c in components if c.iddObjectType().valueName() not in hidden]


def shape(side_components, inlet, outlet, splitter, mixer):
    """(before, branches, after) of one side; `components()` alone does not list the branches in order."""
    branches = [names(side_components(x.to_HVACComponent().get(), mixer)) for x in splitter.outletModelObjects()]
    return names(side_components(inlet, splitter)), branches, names(side_components(mixer, outlet))


def supply(loop):
    return shape(
        loop.supplyComponents,
        loop.supplyInletNode(),
        loop.supplyOutletNode(),
        loop.supplySplitter(),
        loop.supplyMixer(),
    )


def demand(loop):
    return shape(
        loop.demandComponents,
        loop.demandInletNode(),
        loop.demandOutletNode(),
        loop.demandSplitter(),
        loop.demandMixer(),
    )


def plant(model, *chains, fields=None, demand=True, **types):
    """Compile one plant loop; returns (loop, warnings)."""
    known = {**HEATING, "pipe": "PipeAdiabatic", "p2": "PumpConstantSpeed", **types}
    chains = [*chains, *(HEATING_CHAINS[2:] if demand else ())]
    used = {k: v for k, v in known.items() if k in " ".join(chains).replace(".", " ").split()}
    warnings = run(model, build(used, *chains, zones={"rooms": ROOMS}, fields=fields))
    return model.getPlantLoops()[0], warnings


# --- plant loops


def test_heating_system(model):
    assert run(model, heating()) == []
    (loop,) = model.getPlantLoops()
    assert supply(loop) == (["Pump Variable Speed"], [["Boiler"], ["Boiler 1"]], [])
    coils = [[f"Heating Coil Baseboard {room}"] for room in ROOMS]
    assert demand(loop) == ([], coils, [])  # one branch per zone
    for zone in model.getThermalZones():
        assert names(zone.equipment()) == [f"Baseboard Water {zone.nameString()}"]
    assert len(loop.supplyOutletNode().setpointManagers()) == 1


def test_order_before_and_behind_the_branches(model):
    loop, warnings = plant(
        model, "pump > pipe > b1 > mix > p2 > sp > loop.supply", "pipe > b2 > mix", b1="DistrictHeatingWater"
    )
    assert warnings == []
    pumps = ["Pump Variable Speed", "Bypass Pipe"]
    assert supply(loop) == (pumps, [["District Heating"], ["Boiler"]], ["Pump Constant Speed"])


def test_series_on_one_branch(model):
    loop, warnings = plant(model, "pump > b1 > pipe > b2 > sp > loop.supply")
    assert warnings == []
    assert supply(loop) == (["Pump Variable Speed"], [["Boiler", "Bypass Pipe", "Boiler 1"]], [])


def test_plain_link_is_a_bypass_pipe(model):
    loop, warnings = plant(model, "pump > b1 > mix > sp > loop.supply", "pump > mix")
    assert warnings == []
    assert supply(loop) == (["Pump Variable Speed"], [["Boiler"], ["Plant Loop Bypass"]], [])


def test_setpoint_managers_find_their_node(model):
    chains = ("pump > b1 > s1 > b2 > mix > s2 > p2 > sp > loop.supply",)
    loop, warnings = plant(model, *chains, s1=SETPOINT, s2=SETPOINT)
    assert warnings == []
    first = next(b for b in model.getBoilerHotWaters() if b.nameString() == "Boiler")
    (inner,) = first.outletModelObject().get().to_Node().get().setpointManagers()
    (middle,) = loop.supplyMixer().outletModelObject().get().to_Node().get().setpointManagers()
    (last,) = loop.supplyOutletNode().setpointManagers()
    assert len({inner.nameString(), middle.nameString(), last.nameString()}) == 3


def test_chiller_and_tower(model):
    types = {"chw": "PlantLoop", "cw": "PlantLoop", "ch": "ChillerElectricEIR", "tower": "CoolingTowerSingleSpeed"}
    types |= {"p1": "PumpConstantSpeed", "p2": "PumpConstantSpeed", "s1": SETPOINT, "s2": SETPOINT}
    types |= {"fc": "ZoneHVACFourPipeFanCoil", "cool": "CoilCoolingWater", "heat": "CoilHeatingElectric"}
    fields = {
        "chw": {"SizingPlant.loopType": "Cooling", "SizingPlant.designLoopExitTemperature": 7.0},
        "cw": {"SizingPlant.loopType": "Condenser", "SizingPlant.designLoopExitTemperature": 29.0},
    }
    spec = build(
        {**types, "rooms": THERMAL_ZONES},
        "p1.water > ch.supply_water",
        "ch.supply_water > s1.water",
        "s1.water > chw.supply",
        "ch.demand_water > cw.demand",
        "p2 > tower > s2 > cw.supply",
        "cool.water > chw.demand",
        "cool.part > fc.coolingCoil",
        "heat.part > fc.heatingCoil",
        "rooms > fc",
        fields=fields,
        zones={"rooms": ROOMS},
    )
    assert run(model, spec) == []
    (chiller,) = model.getChillerElectricEIRs()
    assert chiller.condenserType() == "WaterCooled"
    assert chiller.plantLoop().get().sizingPlant().loopType() == "Cooling"
    assert chiller.secondaryPlantLoop().get().sizingPlant().loopType() == "Condenser"
    (manager,) = chiller.plantLoop().get().supplyOutletNode().setpointManagers()
    schedule = manager.to_SetpointManagerScheduled().get().schedule().to_ScheduleRuleset().get()
    assert schedule.defaultDaySchedule().values()[0] == 7.0  # no schedule given: temperature of the loop
    assert len(model.getScheduleRulesets()) == 2  # the placeholders are gone
    fans = [z.equipment()[0].to_ZoneHVACFourPipeFanCoil().get() for z in model.getThermalZones()]
    assert {f.supplyAirFan().nameString() for f in fans} == {f"Fan Coil Four Pipe {r} Fan" for r in ROOMS}


# --- air loops


def test_air_loop(model):
    assert run(model, vav()) == []
    (loop,) = model.getAirLoopHVACs()
    supply = ["Outdoor Air System", "Cooling Coil DX Single Speed", "Fan Variable Volume"]
    assert names(loop.supplyComponents()) == supply
    assert names(loop.demandComponents()) == [f"Air Terminal VAV Reheat {r}" for r in ROOMS]
    assert len(loop.thermalZones()) == 2 and len(loop.supplyOutletNode().setpointManagers()) == 1


def test_reheat_and_main_coil_on_the_plant(model):
    types = {"reheat": "CoilHeatingWater", "main": "CoilHeatingWater", "loop": "PlantLoop"}
    types |= {"pump": "PumpVariableSpeed", "b1": BOILER, "hsp": SETPOINT}
    spec = vav(
        "main.air > oa.air", "main.water > loop.demand", "reheat.water > loop.demand",
        "pump > b1 > hsp > loop.supply", types=types,
    )  # fmt: skip
    nodes = tuple(
        n if n.uid != "main" else type(n)(n.uid, n.type, "Preheat", {"ControllerWaterCoil.minimumActuatedFlow": 0.001})
        for n in spec.nodes
    )
    assert run(model, HvacSpec(nodes, spec.links)) == []
    (plant_loop,) = model.getPlantLoops()
    coils = ["Preheat", *(f"Heating Coil Water {r}" for r in ROOMS)]
    assert names(plant_loop.demandComponents()) == coils
    main = model.getCoilHeatingWaterByName("Preheat").get()
    assert main.controllerWaterCoil().get().minimumActuatedFlow() == 0.001
    assert names(model.getAirLoopHVACs()[0].supplyComponents())[0] == "Preheat"


def test_outdoor_streams(model):
    hx = "HeatExchangerAirToAirSensibleAndLatent"
    types = {"hx": hx, "pre": "CoilHeatingElectric", "post": "CoilHeatingGas"}
    types |= {"inner": "FanConstantVolume", "outer": "FanConstantVolume"}
    spec = vav(
        "pre.air > hx.outdoor_air",
        "hx.outdoor_air > post.air",
        "post.air > oa.outdoor_air",
        "outer.air > hx.relief_air",
        "hx.relief_air > inner.air",
        "inner.air > oa.relief_air",
        types=types,
    )
    named = tuple(type(n)(n.uid, n.type, n.uid, n.fields, n.zones) for n in spec.nodes)
    assert run(model, HvacSpec(named, spec.links)) == []
    (system,) = model.getAirLoopHVACOutdoorAirSystems()
    assert names(system.oaComponents()) == ["pre", "hx", "post"]
    assert names(system.reliefComponents()) == ["inner", "hx", "outer"]


def test_zone_on_two_air_loops(model):
    types = {"air2": "AirLoopHVAC", "cav": "AirTerminalSingleDuctConstantVolumeNoReheat", "fan2": "FanConstantVolume"}
    types |= {"sp2": SETPOINT}
    assert run(model, vav("fan2 > sp2 > air2.supply", "cav > air2.demand", "rooms > cav", types=types)) == []
    assert [len(z.airLoopHVACs()) for z in model.getThermalZones()] == [2, 2]


def test_single_zone_reheat_gets_a_control_zone(model):
    assert run(model, vav(types={"sp": "SetpointManagerSingleZoneReheat"})) == []
    assert model.getSetpointManagerSingleZoneReheats()[0].controlZone().is_initialized()


def test_ideal_loads_are_switched_off(model):
    for zone in model.getThermalZones():
        zone.setUseIdealAirLoads(True)
    warnings = run(model, vav())
    assert len(warnings) == 2 and all("ideal air loads switched off" in w for w in warnings)
    assert all(z.equipment() and not z.useIdealAirLoads() for z in model.getThermalZones())


# --- values


def test_fields(model):
    for name, value in (("Loop 55", 55.0), ("Half", 0.5)):
        osm.ScheduleRuleset(model, value).setName(name)
    fields = {
        "loop": {"SizingPlant.designLoopExitTemperature": 60, "fluidType": "PropyleneGlycol"},
        "b1": {"nominalCapacity": 45000, "fuelType": "Propane", "nominalThermalEfficiency": 0.93},
        "b2": {"nominalCapacity": AUTOSIZE},
        "sp": {"schedule": "Loop 55"},
        "rooms": {"SizingZone.zoneHeatingDesignSupplyAirTemperature": 33.0},
    }
    spec = build(HEATING, *HEATING_CHAINS, zones={"rooms": ROOMS}, fields=fields)
    assert run(model, spec) == []
    boiler = model.getBoilerHotWaterByName("Boiler").get()
    assert (boiler.nominalCapacity().get(), boiler.fuelType(), boiler.nominalThermalEfficiency()) == (
        45000,
        "Propane",
        0.93,
    )
    assert model.getBoilerHotWaterByName("Boiler 1").get().isNominalCapacityAutosized()
    (loop,) = model.getPlantLoops()
    assert loop.fluidType() == "PropyleneGlycol" and loop.sizingPlant().designLoopExitTemperature() == 60
    assert model.getSetpointManagerScheduleds()[0].schedule().nameString() == "Loop 55"
    assert [z.sizingZone().zoneHeatingDesignSupplyAirTemperature() for z in model.getThermalZones()] == [33.0, 33.0]


def test_control_variable_and_its_schedule(model):
    osm.ScheduleRuleset(model, 0.5).setName("Half")
    fields = {"sp": {"controlVariable": "MaximumMassFlowRate", "schedule": "Half"}}
    assert run(model, build(HEATING, *HEATING_CHAINS, zones={"rooms": ROOMS}, fields=fields)) == []
    assert model.getSetpointManagerScheduleds()[0].controlVariable() == "MaximumMassFlowRate"


@pytest.mark.parametrize(
    ("uid", "key", "value", "text"),
    [
        ("b1", "nominalCapacity", "much", "could not set Nominal Capacity"),
        ("b1", "fuelType", "Wood", "could not set Fuel Type"),
        ("b1", "nominalThermalEfficiency", AUTOSIZE, "could not set Nominal Thermal Efficiency"),
        ("b1", "normalizedBoilerEfficiencyCurve", "None", "no performance curve 'None'"),
        ("b1", "colour", 1, "unknown field 'colour'"),
        ("b1", "SizingPlant.loopType", "Heating", "has no Plant Sizing"),
        ("sp", "schedule", "Nothing", "schedule 'Nothing' not found"),
        ("sp", "controlVariable", "MaximumMassFlowRate", "needs a schedule"),
        ("coil", "ControllerWaterCoil.minimumActuatedFlow", 1, "has no Water Coil Controller"),
    ],
)
def test_bad_values_are_warnings(model, uid, key, value, text):
    spec = build(HEATING, *HEATING_CHAINS, zones={"rooms": ROOMS}, fields={uid: {key: value}})
    warnings = run(model, spec)
    assert warnings and all(text in w for w in warnings)
    assert len(model.getPlantLoops()[0].supplyOutletNode().setpointManagers()) == 1


EFFICIENCY = "normalizedBoilerEfficiencyCurve"


def with_curve(*curves):
    values = {EFFICIENCY: curves[0].name, "efficiencyCurveTemperatureEvaluationVariable": "LeavingBoiler"}
    fields = {"b1": values, "b2": values}
    return build(HEATING, *HEATING_CHAINS, zones={"rooms": ROOMS}, fields=fields, curves=curves)


def test_curve_is_shared_and_unused_ones_are_not_built(model):
    spec = with_curve(
        CurveSpec("Part Load", "CurveQuadratic", {"coefficient2x": 0.25, "minimumCurveOutput": 0.0}),
        CurveSpec("Spare", "CurveLinear"),
    )
    assert run(model, spec) == []
    (curve,) = model.getCurves()
    curve = curve.to_CurveQuadratic().get()
    assert curve.nameString() == "Part Load" and curve.coefficient2x() == 0.25
    assert curve.minimumCurveOutput().get() == 0.0 and not curve.maximumCurveOutput().is_initialized()
    assert all(b.normalizedBoilerEfficiencyCurve().get().handle() == curve.handle() for b in model.getBoilerHotWaters())


def test_curve_replaces_the_default_one(model):
    spec = vav()
    coil = next(n for n in spec.nodes if n.type == "CoilCoolingDXSingleSpeed")
    key = "totalCoolingCapacityFunctionOfTemperatureCurve"
    nodes = tuple(replace(n, fields={key: "Flat"}) if n.uid == coil.uid else n for n in spec.nodes)
    before = openstudio.model.Model()
    openstudio.model.CoilCoolingDXSingleSpeed(before)
    curves = (CurveSpec("Flat", "CurveBiquadratic", {"coefficient1Constant": 1.0}),)
    run(model, replace(spec, nodes=nodes, curves=curves))
    made = model.getCoilCoolingDXSingleSpeeds()[0]
    assert made.totalCoolingCapacityFunctionOfTemperatureCurve().nameString() == "Flat"
    assert len(model.getCurveBiquadratics()) == len(before.getCurveBiquadratics())


@pytest.mark.parametrize("kind", ["CurveQuintLinear", "CurveNew"])
def test_curve_that_does_not_fit_is_not_used(model, kind):
    warnings = run(model, with_curve(CurveSpec("Part Load", kind)))
    assert len(warnings) == 2 and all("Part Load" in w for w in warnings)
    assert not model.getCurves() and len(model.getBoilerHotWaters()) == 2


# --- what cannot be built


def test_missing_zone(model):
    spec = build(HEATING, *HEATING_CHAINS, zones={"rooms": ("Room 2", "Attic")})
    assert "HVAC: thermal zone 'Attic' does not exist" in run(model, spec)
    assert len(model.getZoneHVACBaseboardConvectiveWaters()) == 1


def test_broken_loop_is_left_out_with_all_it_feeds(model):
    chains = [c.replace("coil.water >", "coil.water > pipe >") for c in HEATING_CHAINS]
    types = {**HEATING, "pipe": "PipeAdiabatic", "elec": "ZoneHVACBaseboardConvectiveElectric"}
    warnings = run(model, build(types, *chains, "rooms > elec", zones={"rooms": ROOMS}))
    assert any("Plant Loop: left out" in w for w in warnings) and "Baseboard Water: left out" in warnings
    assert not model.getPlantLoops() and not model.getBoilerHotWaters() and not model.getCoilHeatingWaterBaseboards()
    assert len(model.getZoneHVACBaseboardConvectiveElectrics()) == 2


def test_unitary_system(model):
    """Its parts, the only zone as the one that controls it, and nothing in the empty slot."""
    parts = {**UNIT_PARTS, "heatingCoil": "CoilHeatingWater"}
    spec = unitary(UNIT, parts, *hot_water("heatingCoil"), types=HOT_WATER, fields={"air": FULL_FLOW})
    assert run(model, spec) == []
    unit = model.getAirLoopHVACUnitarySystems()[0]
    assert unit.airLoopHVAC().is_initialized() and unit.isSupplyAirFlowRateDuringCoolingOperationAutosized()
    assert unit.supplyFan().get().to_FanOnOff().is_initialized()
    assert unit.heatingCoil().get().plantLoop().is_initialized()
    assert not unit.supplementalHeatingCoil().is_initialized() and not model.getCoilHeatingElectrics()
    assert unit.controllingZoneorThermostatLocation().get().nameString() == "Room 1"


def test_setpoint_behind_a_unitary_system(model):
    fields = {"u": {"controlType": "SetPoint"}}
    assert run(model, unitary(types={"m": "SetpointManagerScheduled"}, fields=fields, end=("m",))) == []
    loop = model.getAirLoopHVACs()[0]
    assert model.getSetpointManagerScheduleds()[0].setpointNode().get() == loop.supplyOutletNode()
    assert not model.getAirLoopHVACUnitarySystems()[0].controllingZoneorThermostatLocation().is_initialized()


def test_default_parts_of_a_unitary_heat_pump(model):
    assert run(model, unitary(UNIT_HEAT_PUMP, {})) == []
    assert model.getFanOnOffs()[0].nameString() == "Unitary Heat Pump Fan"
    assert model.getAirLoopHVACUnitaryHeatPumpAirToAirs()[0].controllingZone().is_initialized()


@pytest.mark.parametrize(
    ("parts", "fields"),
    [
        ({**UNIT_PARTS, "coolingCoil": "CoilHeatingGas"}, {}),
        ({**UNIT_PARTS, "heatingCoil": "CoilHeatingWater"}, {}),  # without water
        ({}, {}),
        (UNIT_PARTS, {"controllingZoneorThermostatLocation": "Room 2"}),
    ],
)
def test_air_loop_is_left_out_with_its_unitary_system(model, parts, fields):
    """Without it nothing would move or heat the air."""
    assert any("Air Loop: left out" in w for w in run(model, unitary(UNIT, parts, fields={"u": fields})))
    assert not model.getAirLoopHVACs() and not model.getAirLoopHVACUnitarySystems() and not model.getFanOnOffs()


def test_vrf(model):
    """One outdoor unit, and in every zone an indoor unit with its own coils and fan."""
    parts = {"supplementalHeatingCoil": "CoilHeatingGas"}
    assert run(model, vrf(parts=parts, fields={"i": {"supplyAirFanPlacement": "BlowThrough"}})) == []
    (outdoor,) = model.getAirConditionerVariableRefrigerantFlows()
    assert outdoor.condenserType() == "AirCooled" and outdoor.minimumHeatPumpPartLoadRatio() == 0.5
    assert [x.nameString() for x in outdoor.terminals()] == [f"VRF Indoor Unit {room}" for room in ROOMS]
    for unit in outdoor.terminals():
        zone = unit.thermalZone().get().nameString()
        assert unit.supplyAirFanPlacement() == "BlowThrough"
        assert unit.coolingCoil().get().nameString() == f"VRF Indoor Unit {zone} Cooling Coil"
        assert unit.supplementalHeatingCoil().get().nameString() == f"Heating Coil Gas {zone}"
    assert len(model.getFanOnOffs()) == len(model.getCoilCoolingDXVariableRefrigerantFlows()) == 2


def test_water_cooled_vrf(model):
    """The link to a loop decides, whatever was chosen; EnergyPlus takes no wet bulb temperature then."""
    for name in ("High", "Low"):
        osm.ScheduleRuleset(model, 20.0).setName(name)
    fields = {
        "loop": {"SizingPlant.loopType": "Cooling"},
        "m": {"highSetpointSchedule": "High", "lowSetpointSchedule": "Low"},
        "o": {"condenserType": "EvaporativelyCooled"},
    }
    warnings = run(model, vrf(*CONDENSER_CHAINS, types=CONDENSER_LOOP, fields=fields))
    assert len(warnings) == 1 and "is cooled by the water of" in warnings[0]
    (outdoor,) = model.getAirConditionerVariableRefrigerantFlows()
    assert outdoor.plantLoop().is_initialized() and outdoor.condenserType() == "WaterCooled"
    assert outdoor.heatingPerformanceCurveOutdoorTemperatureType() == "DryBulbTemperature"
    assert len(outdoor.terminals()) == 2


@pytest.mark.parametrize(
    "spec",
    [
        build({"o": VRF_OUTDOOR}),
        build({"i": VRF_INDOOR, "rooms": THERMAL_ZONES}, "rooms > i", zones={"rooms": ROOMS}),
        vrf(fields={"o": {"minimumHeatPumpPartLoadRatio": 0.1}}),
        vrf(parts={"supplyAirFan": "FanVariableVolume"}),
        vrf("o.water > loop.supply", types={"loop": "PlantLoop"}),
        build(
            {"o": VRF_OUTDOOR, "i": VRF_INDOOR, "z": THERMAL_ZONES}, "o > i.refrigerant", "z > i", zones={"z": ("X",)}
        ),
    ],
    ids=["no indoor", "no outdoor", "part load", "fan", "loop", "unknown zone"],
)
def test_vrf_is_left_out_as_a_whole(model, spec):
    assert any(w.endswith(("left out", "left out because of these problems")) for w in run(model, spec))
    assert not model.getAirConditionerVariableRefrigerantFlows()
    assert not model.getZoneHVACTerminalUnitVariableRefrigerantFlows() and not model.getFanOnOffs()


@pytest.fixture
def heated(model):
    """The model with a heated floor in every zone, and setpoints of its own in the first one."""
    for zone in model.getThermalZones():
        heat_floor(openstudio, zone)
    thermostat = model.getThermalZoneByName("Room 1").get().thermostatSetpointDualSetpoint().get()
    for name in ("Heating", "Cooling"):
        schedule = osm.ScheduleRuleset(model, 20.0)
        schedule.setName(f"{name} Room 1")
        assert getattr(thermostat, f"set{name}SetpointTemperatureSchedule")(schedule)
    return model


def test_radiant_floor(heated):
    """One system for every zone, coils on branches of their own, setpoints of the thermostat if it has any."""
    assert run(heated, radiant(fields={"r": {"numberofCircuits": "CalculateFromCircuitLength"}})) == []
    systems = {x.thermalZone().get().nameString(): x for x in heated.getZoneHVACLowTempRadiantVarFlows()}
    assert sorted(systems) == list(ROOMS)
    for room, constant in (("Room 1", None), ("Room 2", "Zonal Radiant {} Setpoint")):
        system = systems[room]
        assert len(system.surfaces()) == 1 and system.numberofCircuits() == "CalculateFromCircuitLength"
        heating = system.heatingCoil().get().to_CoilHeatingLowTempRadiantVarFlow().get()
        cooling = system.coolingCoil().get().to_CoilCoolingLowTempRadiantVarFlow().get()
        assert heating.plantLoop().get().nameString() == "Plant Loop"
        assert cooling.plantLoop().get().handle() != heating.plantLoop().get().handle()
        found = [
            heating.heatingControlTemperatureSchedule().get().nameString(),
            cooling.coolingControlTemperatureSchedule().get().nameString(),
        ]
        assert found == [constant.format(x) if constant else f"{x} Room 1" for x in ("Heating", "Cooling")]


def test_radiant_schedule_goes_before_the_thermostat(heated):
    osm.ScheduleRuleset(heated, 23.0).setName("Mine")
    spec = radiant(RADIANT_ELECTRIC, fields={"r": {"heatingSetpointTemperatureSchedule": "Mine"}})
    assert run(heated, spec) == []
    systems = heated.getZoneHVACLowTemperatureRadiantElectrics()
    assert {x.heatingSetpointTemperatureSchedule().nameString() for x in systems} == {"Mine"} and len(systems) == 2


def test_constant_flow_radiant_floor_with_one_coil(heated):
    """OpenStudio wants both coils; the one that is not linked gets no water."""
    assert run(heated, radiant(RADIANT_CONST, slots=("heatingCoil",))) == []
    systems = heated.getZoneHVACLowTempRadiantConstFlows()
    assert len(systems) == 2 and len(heated.getPlantLoops()) == 1
    for x in systems:
        assert x.heatingCoil().plantLoop().is_initialized() and not x.coolingCoil().plantLoop().is_initialized()


def test_radiant_floor_only_where_there_is_a_heat_source(model):
    zone = model.getThermalZoneByName("Room 2").get()
    heat_floor(openstudio, zone)
    (warning,) = run(model, radiant())
    assert "without a heat source" in warning and warning.endswith("Room 1")
    (system,) = model.getZoneHVACLowTempRadiantVarFlows()
    assert system.thermalZone().get().nameString() == "Room 2"
    assert len(model.getCoilHeatingLowTempRadiantVarFlows()) == 1


def test_radiant_floor_is_left_out_as_a_whole(model):
    warnings = run(model, radiant())
    assert any(w.endswith("left out") for w in warnings)
    assert not model.getZoneHVACLowTempRadiantVarFlows() and not model.getCoilHeatingLowTempRadiantVarFlows()


def test_second_radiant_system_of_a_floor_is_left_out(heated):
    spec = build(
        {"a": RADIANT_ELECTRIC, "b": RADIANT_ELECTRIC, "z": THERMAL_ZONES}, "z > a", "z > b", zones={"z": ROOMS}
    )
    assert any("works on the same surfaces" in w for w in run(heated, spec))
    assert len(heated.getZoneHVACLowTemperatureRadiantElectrics()) == 2


def add_zones(model, *names):
    for name in names:
        osm.ThermalZone(model).setName(name)


def way(loop, zone, model):
    """The components the air of a zone goes through on the demand side."""
    zone = model.getThermalZoneByName(zone).get()
    return names([*loop.demandComponents(loop.zoneSplitter(), zone), *loop.demandComponents(zone, loop.zoneMixer())])


def test_plenums(model):
    add_zones(model, "Above", "Below")
    assert run(model, plenums()) == []
    (loop,) = model.getAirLoopHVACs()
    for room in ROOMS:
        assert way(loop, room, model) == ["Supply Plenum", f"Air Terminal VAV Reheat {room}", "Return Plenum"]
    (back,), (front,) = model.getAirLoopHVACReturnPlenums(), model.getAirLoopHVACSupplyPlenums()
    assert back.thermalZone().get().nameString() == "Above" and front.thermalZone().get().nameString() == "Below"
    assert len(back.inletModelObjects()) == len(front.outletModelObjects()) == 2


def test_plenum_only_for_some_rooms_and_after_constant_terminals(model):
    """OpenStudio puts a supply plenum in front of a terminal it does not know the inlet node of."""
    add_zones(model, "Above", "Below", "Room 3")
    types = {"box": "AirTerminalSingleDuctConstantVolumeNoReheat", "z": THERMAL_ZONES}
    spec = plenums("box > air.demand", "z > box", "front > box.supply_plenum", types=types, zones={"z": ("Room 3",)})
    assert run(model, spec)[:-1] == []  # Room 3 has no thermostat
    (loop,) = model.getAirLoopHVACs()
    assert way(loop, "Room 3", model) == ["Supply Plenum", "Air Terminal Constant Volume Room 3"]
    assert way(loop, "Room 1", model)[-1] == "Return Plenum"


def test_plenum_on_the_second_air_loop_of_a_zone(model):
    add_zones(model, "Above", "Below")
    first = vav()
    second = plenums()
    rename = lambda x: replace(x, source="p" + x.source, target="p" + x.target)
    nodes = (*first.nodes, *(replace(n, uid="p" + n.uid) for n in second.nodes))
    assert run(model, HvacSpec(nodes, (*first.links, *map(rename, second.links)))) == []
    ways = [way(loop, "Room 1", model) for loop in model.getAirLoopHVACs()]
    assert sorted(map(len, ways)) == [1, 3]


@pytest.mark.parametrize(
    ("zones", "text"),
    [
        ({"above": ("Nowhere",)}, "does not exist"),
        ({"above": ()}, "serves no thermal zone"),
        ({"above": ("Above", "Below")}, "is one thermal zone"),
        ({"above": ("Below",)}, "served twice"),
        ({"above": ("Room 1",)}, "has equipment of its own"),
    ],
)
def test_plenum_that_cannot_be_built_is_left_out(model, zones, text):
    add_zones(model, "Above", "Below")
    warnings = run(model, plenums(zones=zones))
    assert any(text in w for w in warnings) and any(w.endswith("left out") for w in warnings), warnings
    (loop,) = model.getAirLoopHVACs()
    assert len(loop.thermalZones()) == 2
    assert len(model.getAirLoopHVACReturnPlenums()) + len(model.getAirLoopHVACSupplyPlenums()) == 1


def test_plenum_loses_its_ideal_loads(model):
    add_zones(model, "Above", "Below")
    model.getThermalZoneByName("Above").get().setUseIdealAirLoads(True)
    assert ["ideal air loads switched off" in w for w in run(model, plenums())] == [True]
    assert len(model.getAirLoopHVACReturnPlenums()) == 1


def ducts(loop):
    """Components both ducts share, those of the hot and those of the cold one."""
    splitter = loop.supplySplitter().get()
    shared = names(loop.supplyComponents(loop.supplyInletNode(), splitter))
    return shared, *(names(loop.supplyComponents(splitter, node)) for node in loop.supplyOutletNodes())


def setpoints(loop, i):
    """(node, setpoint manager, its reference and fan nodes) on the way to the end of a duct."""
    out = []
    for x in loop.supplyComponents(loop.supplyInletNode(), loop.supplyOutletNodes()[i])[1:]:
        for m in x.to_Node().get().setpointManagers() if x.to_Node().is_initialized() else ():
            mixed = m.to_SetpointManagerMixedAir()
            nodes = ()
            if mixed.is_initialized():
                mixed = mixed.get()
                nodes = [n().get() for n in (mixed.referenceSetpointNode, mixed.fanInletNode, mixed.fanOutletNode)]
            out.append((x.to_Node().get(), type(m).__name__ if not nodes else "mixed", nodes))
    return out


def test_two_ducts(model):
    assert run(model, dual()) == []
    (loop,) = model.getAirLoopHVACs()
    assert loop.isDualDuct()
    label = lambda name: C.types()[name].label.replace(",", "")
    shared = [label("AirLoopHVACOutdoorAirSystem"), label("FanVariableVolume")]
    assert ducts(loop) == (shared, [label("CoilHeatingGas")], [label("CoilCoolingDXSingleSpeed")])
    hot, cold = loop.supplyOutletNodes()
    value = lambda node: node.setpointManagers()[0].to_SetpointManagerScheduled().get().schedule()
    day = lambda s: s.to_ScheduleRuleset().get().defaultDaySchedule().values()[0]
    assert (day(value(hot)), round(day(value(cold)), 1)) == (40.0, 12.8)  # the design temperatures of the loop
    assert len(loop.thermalZones()) == 2


def test_setpoints_in_front_of_the_fan_of_their_duct(model):
    assert run(model, dual(**EACH_FAN)) == []
    (loop,) = model.getAirLoopHVACs()
    outlets = loop.supplyOutletNodes()
    fans = {}
    for i in (0, 1):
        path = list(loop.supplyComponents(loop.supplyInletNode(), outlets[i]))
        at = next(k for k, x in enumerate(path) if "Fan" in x.iddObjectType().valueName())
        fans[i] = [path[at - 1], path[at + 1]]
        *between, last = [s for s in setpoints(loop, i)]
        assert last[0] == outlets[i] and last[1] != "mixed"
        found = [nodes for _node, kind, nodes in between if kind == "mixed"]
        assert found[-1] == [outlets[i], *fans[i]]
        assert found[0] == [outlets[1], *path_fan(loop)]  # the shared part follows the cold duct
    assert sum(len(names([x])) for x in loop.supplyComponents()) == 5


def path_fan(loop):
    """The nodes around the fan of the cold duct."""
    path = list(loop.supplyComponents(loop.supplyInletNode(), loop.supplyOutletNodes()[1]))
    at = next(k for k, x in enumerate(path) if "Fan" in x.iddObjectType().valueName())
    return [path[at - 1], path[at + 1]]


def test_first_duct_with_outdoor_air_has_the_cooling_temperature(model):
    types = {"cool1": "CoilCoolingDXSingleSpeed"}
    assert run(model, dual(DUAL_OUTDOOR, hot=("cool1", "s1"), types=types, fields={"air": {}})) == []
    (loop,) = model.getAirLoopHVACs()
    manager = loop.supplyOutletNodes()[0].setpointManagers()[0].to_SetpointManagerScheduled().get()
    assert round(manager.schedule().to_ScheduleRuleset().get().defaultDaySchedule().values()[0], 1) == 12.8


def test_loop_with_a_wrong_terminal_is_left_out(model):
    warnings = run(model, dual("AirTerminalSingleDuctVAVNoReheat"))
    assert any("2 supply duct(s)" in w for w in warnings)
    assert len(model.getAirLoopHVACs()) == 0


def test_loose_parts_are_not_built(model):
    types = {"spare": BOILER, "loose": "AirTerminalSingleDuctVAVNoReheat", "cold": "CoilCoolingWater"}
    run(model, vav("cold.air > oa.air", "rooms > loose", types=types))
    assert not model.getBoilerHotWaters() and not model.getAirTerminalSingleDuctVAVNoReheats()
    assert not model.getCoilCoolingWaters()  # has no water
    assert len(model.getAirLoopHVACs()[0].thermalZones()) == 2


def test_empty_loops_and_nothing(model):
    assert run(model, HvacSpec()) == []
    assert len(run(model, build({"loop": "PlantLoop", "air": "AirLoopHVAC"}))) == 7


def test_damaged_links_never_raise(model):
    import random

    rng = random.Random(3)
    base = [*heating().nodes, *(type(n)("a_" + n.uid, n.type, zones=n.zones) for n in vav().nodes)]
    good = [*heating().links, *(LinkSpec("a_" + x.source, x.output, "a_" + x.target, x.input) for x in vav().links)]
    for _ in range(25):
        links = [x for x in good if rng.random() > 0.15]
        a, b = rng.choice(good), rng.choice(good)
        links.append(LinkSpec(a.source, a.output, b.target, b.input, 7))
        m = model.clone(True).to_Model()
        run(m, HvacSpec(tuple(base), tuple(links)))


# --- in the model builder


def scene(spec, zones=ROOMS, store=None):
    """One floor per zone with the specification as scene extra."""
    faces = []
    for i, zone in enumerate(zones):
        floor = [(i * 4, 0, 0), (i * 4, 3, 0), (i * 4 + 4, 3, 0), (i * 4 + 4, 0, 0)]
        extras = {"surfaceType": "Floor", "spaceName": f"Space {i}", "thermalZoneName": zone}
        faces.append(Face(f"Floor {i}", floor, extras, node_name=f"Floor {i}"))
    extras = {"zonalHvac": spec}
    if store:
        extras["zonalModel"] = dumps_model(store)
    return GltfScene(faces, extras)


@pytest.mark.parametrize("bulk", [0, 1500])
def test_build_model(bulk):
    model, report = build_model(scene(dumps(vav())), BuildOptions(bulk_surfaces=bulk))
    assert len(model.getAirLoopHVACs()[0].thermalZones()) == 2
    assert report.hvac == 9 and "9 HVAC components" in report.summary()
    assert any("no design days" in w for w in report.warnings)


def test_zone_made_on_export_is_found_by_the_name_of_its_space():
    spec = vav(zones={"rooms": ("Space 0", "Space 1")})
    model, _ = build_model(scene(dumps(spec), zones=("", "")), BuildOptions(new_zone_for_space=True))
    assert len(model.getAirLoopHVACs()[0].thermalZones()) == 2


def test_ideal_loads_and_air_loop_text_of_the_store():
    fields = {"idealAirLoads": True, "airLoops": "Old Loop"}
    store = [{"type": "ThermalZone", "name": name, "values": fields} for name in ROOMS]
    model, report = build_model(scene(dumps(vav()), store=store))
    assert [a.nameString() for a in model.getAirLoopHVACs()] == ["Air Loop"]
    assert all(len(z.equipment()) == 1 for z in model.getThermalZones())
    assert sum("Old Loop ignored" in w for w in report.warnings) == 2
    assert sum("ideal air loads switched off" in w for w in report.warnings) == 2


def test_damaged_text_is_a_warning():
    model, report = build_model(scene('{"version": 99}'))
    assert not model.getAirLoopHVACs() and any("newer version" in w for w in report.warnings)
    assert report.hvac == 0 and "HVAC" not in report.summary()


def test_energy_recovery_ventilator(model):
    """One for every zone; the controller exists only with a value of its own, and 0 °C is one."""
    controller = f"{VENTILATOR}Controller"
    assert run(model, ventilator(parts=VENTILATOR_PARTS)) == []
    units = model.getZoneHVACEnergyRecoveryVentilators()
    assert sorted(u.thermalZone().get().nameString() for u in units) == list(ROOMS)
    assert all(u.supplyAirFan().to_FanSystemModel().is_initialized() for u in units)
    assert all(u.exhaustAirFan().to_FanOnOff().is_initialized() for u in units)
    assert len(model.getHeatExchangerAirToAirSensibleAndLatents()) == 2 and len(model.getFanOnOffs()) == 2
    assert not any(x.supplyAirOutletTemperatureControl() for x in model.getHeatExchangerAirToAirSensibleAndLatents())
    assert not model.getZoneHVACEnergyRecoveryVentilatorControllers()
    for unit in units:
        unit.remove()
    fields = {
        f"{controller}.temperatureLowLimit": 0.0,
        f"{controller}.exhaustAirTemperatureLimit": "ExhaustAirTemperatureLimit",
    }
    assert run(model, ventilator(fields={"u": fields})) == []
    made = [u.controller().get() for u in model.getZoneHVACEnergyRecoveryVentilators()]
    assert len({x.nameString() for x in made}) == 2
    for x in made:
        assert x.temperatureLowLimit().get() == 0 and not x.temperatureHighLimit().is_initialized()
        assert x.exhaustAirTemperatureLimit() == "ExhaustAirTemperatureLimit"


def test_ventilator_of_the_wrong_size_is_left_out(model):
    warnings = run(model, ventilator(fields={"u": {"supplyAirFlowRate": 0.05}}))
    assert any("autosize both" in w for w in warnings) and any(w.endswith("left out") for w in warnings)
    assert not model.getZoneHVACEnergyRecoveryVentilators() and not model.getFanOnOffs()


def test_unit_ventilator(model):
    """Coils nobody linked do not exist, the others are on their loops; the outdoor air is on from the start."""
    assert run(model, ventilator(UNIT_VENTILATOR)) == []
    for unit in model.getZoneHVACUnitVentilators():
        assert not unit.heatingCoil().is_initialized() and not unit.coolingCoil().is_initialized()
        assert unit.minimumOutdoorAirSchedule().nameString() == "Always On Discrete"
        unit.remove()
    assert run(model, ventilator(UNIT_VENTILATOR, WATER_COILS, water=("coolingCoil", "heatingCoil"))) == []
    units = model.getZoneHVACUnitVentilators()
    assert len(units) == 2
    for unit in units:
        heating = unit.heatingCoil().get().to_CoilHeatingWater().get()
        cooling = unit.coolingCoil().get().to_CoilCoolingWater().get()
        assert heating.plantLoop().is_initialized() and cooling.plantLoop().is_initialized()


# --- control zones and values of schedules


@pytest.mark.parametrize("kind", ["Reheat", "Cooling", "Heating"])
def test_setpoint_keeps_its_control_zone(model, kind):
    """OpenStudio takes the first zone of the loop when the manager gets its node."""
    name = f"SetpointManagerSingleZone{kind}"
    assert run(model, vav(types={"sp": name}, fields={"sp": {"controlZone": "Room 2"}})) == []
    (manager,) = getattr(model, f"get{name}s")()
    assert manager.controlZone().get().nameString() == "Room 2"


def test_control_zone_on_another_loop(model):
    """The loop keeps a setpoint, and the warning tells which zone it follows."""
    attic = osm.ThermalZone(model)
    attic.setName("Attic")
    spec = vav(types={"sp": "SetpointManagerSingleZoneReheat"}, fields={"sp": {"controlZone": "Attic"}})
    warnings = run(model, spec)
    assert len(warnings) == 2 and "does not serve the control zone Attic" in warnings[0]
    assert warnings[1].endswith("follows Room 1 instead of Attic")
    (loop,) = model.getAirLoopHVACs()
    assert len(loop.supplyOutletNode().setpointManagers()) == 1


def test_range_of_a_schedule(model):
    constant = osm.ScheduleConstant(model)
    constant.setValue(3)
    assert schedule_range(constant) == (3, 3)
    ruleset = osm.ScheduleRuleset(model, 1.0)
    assert schedule_range(ruleset) == (1, 1)
    day = osm.ScheduleDay(model, 0.0)
    ruleset.setWinterDesignDaySchedule(day)
    assert schedule_range(ruleset) == (0, 1)
    osm.ScheduleRule(ruleset).daySchedule().addValue(openstudio.Time(0, 24, 0, 0), 2.0)
    assert schedule_range(ruleset) == (0, 2)
    compact = osm.ScheduleCompact(model)
    for text in ("Through: 12/31", "For: AllDays", "Until: 08:00", "0.25", "Until: 24:00", "4"):
        compact.pushExtensibleGroup([text])
    assert schedule_range(compact) == (0.25, 4)
    assert schedule_range(osm.ScheduleYear(model)) is None
    built_in = {name: schedule_range(getattr(model, make)()) for name, make in BUILT_IN_SCHEDULES.items()}
    assert built_in == BUILT_IN_RANGES


def test_fan_that_switches_off_is_left_out(model):
    """EnergyPlus would stop the whole simulation because of it."""
    off = osm.ScheduleRuleset(model, 0.0)
    off.setName("Off")
    fields = {"i": {"supplyAirFanOperatingModeSchedule": "Off"}}
    warnings = run(model, vrf(parts={"supplyAirFan": "FanConstantVolume"}, fields=fields))
    assert "constant volume fan" in warnings[0] and len(warnings) > 1
    assert not model.getZoneHVACTerminalUnitVariableRefrigerantFlows()


def test_swapped_radiant_temperatures_are_left_out(model):
    cold = osm.ScheduleRuleset(model, 10.0)
    cold.setName("Cold")
    for zone in model.getThermalZones():
        heat_floor(openstudio, zone)
    spec = radiant(RADIANT_CONST, fields={"heatingCoil": {"heatingHighWaterTemperatureSchedule": "Cold"}})
    warnings = run(model, spec)
    assert "is below" in warnings[0]
    assert not model.getZoneHVACLowTempRadiantConstFlows()
