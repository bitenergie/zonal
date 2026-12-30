"""HVAC systems read from an OpenStudio model: the way back from `compiler`, and the ready-made systems."""

from collections import Counter

import pytest

from hvac_factory import HEATING, HEATING_CHAINS, VAV, VAV_CHAINS, build, heating, vav

openstudio = pytest.importorskip("openstudio")

from zonal.core.hvac import ready_made, topology
from zonal.core.hvac.compiler import compile_spec
from zonal.core.hvac.reader import natural, read_systems
from zonal.core.hvac.sockets import MIXER, THERMAL_ZONES
from zonal.core.hvac.spec import AUTOSIZE

osm = openstudio.model
ROOMS = ("Room 1", "Room 2")
SETPOINT = "SetpointManagerScheduled"


def zones(model, names=ROOMS):
    out = []
    for name in names:
        zone = osm.ThermalZone(model)
        zone.setName(name)
        zone.setThermostatSetpointDualSetpoint(osm.ThermostatSetpointDualSetpoint(model))
        out.append(zone)
    osm.DesignDay(model)
    return out


def compiled(spec):
    """(model with the systems, warnings)"""
    model, warnings = osm.Model(), []
    zones(model)

    def schedule(name):
        found = model.getScheduleByName(name)
        return found.get() if found.is_initialized() else None

    compile_spec(openstudio, model, spec, warnings.append, schedule)
    return model, warnings


def graph(spec):
    """What a specification says apart from the identifiers: every node with all that leads to and from it."""
    colours = {n.uid: hash((n.type, n.name, repr(sorted(n.fields.items())), n.zones)) for n in spec.nodes}
    for _ in spec.nodes:
        colours = {
            uid: hash(
                (
                    c,
                    tuple(
                        sorted((colours[x.source], x.output, x.input, x.order) for x in spec.links if x.target == uid)
                    ),
                    tuple(
                        sorted((colours[x.target], x.output, x.input, x.order) for x in spec.links if x.source == uid)
                    ),
                )
            )
            for uid, c in colours.items()
        }
    return Counter(colours.values())


def read(model):
    return read_systems(openstudio, model)


COOLED = {
    "chw": "PlantLoop",
    "pump": "PumpVariableSpeed",
    "chiller": "ChillerElectricEIR",
    "cw": "PlantLoop",
    "cwp": "PumpConstantSpeed",
    "tower": "CoolingTowerSingleSpeed",
    "s1": SETPOINT,
    "s2": "SetpointManagerFollowOutdoorAirTemperature",
    "ccoil": "CoilCoolingWater",
}
COOLED_CHAINS = (
    "pump > chiller.supply_water > s1.water > chw.supply",
    "ccoil.water > chw.demand",
    "cwp > tower > s2 > cw.supply",
    "chiller.demand_water > cw.demand",
)
COOLING = {"chw": {"SizingPlant.loopType": "Cooling"}, "cw": {"SizingPlant.loopType": "Condenser"}}
HX = "HeatExchangerAirToAirSensibleAndLatent"
SPECS = {
    "heating": heating(),
    "bypass": build(HEATING, *HEATING_CHAINS, "pump > mix", zones={"rooms": ROOMS}),
    "plain": build(
        {k: v for k, v in HEATING.items() if k not in ("b2", "mix")},
        "pump > b1 > sp > loop.supply",
        *HEATING_CHAINS[2:],
        zones={"rooms": ROOMS},
    ),
    "vav": vav(fields={"rooms": {"SizingZone.zoneHeatingDesignSupplyAirTemperature": 35.0}}),
    "chiller": build(
        {**{k: v for k, v in VAV.items() if k != "cool"}, **COOLED},
        "oa > ccoil.air > fan.air > sp.air > air.supply",
        *VAV_CHAINS[1:],
        *COOLED_CHAINS,
        zones={"rooms": ROOMS},
        fields={**COOLING, "chw": {"SizingPlant.loopType": "Cooling", "SizingPlant.designLoopExitTemperature": 7.22}},
    ),
    "outdoor": vav(
        "pre.air > hx.outdoor_air > post.air > oa.outdoor_air",
        "outer.air > hx.relief_air > inner.air > oa.relief_air",
        types={
            "hx": HX,
            "pre": "CoilHeatingElectric",
            "post": "CoilHeatingGas",
            "inner": "FanConstantVolume",
            "outer": "FanVariableVolume",
        },
    ),
    "fan coils": build(
        {**COOLED, **{k: v for k, v in HEATING.items() if k not in ("coil", "base", "pump")}, "p": "PumpConstantSpeed"}
        | {"hcoil": "CoilHeatingWater", "fan": "FanOnOff", "fc": "ZoneHVACFourPipeFanCoil"},
        *COOLED_CHAINS,
        "p > b1 > mix > sp > loop.supply",
        "p > b2 > mix",
        "hcoil.water > loop.demand",
        "hcoil.part > fc.heatingCoil",
        "ccoil.part > fc.coolingCoil",
        "fan.part > fc.supplyAirFan",
        "rooms > fc",
        zones={"rooms": ROOMS},
        fields={"fan": {"pressureRise": 80.0}, **COOLING},
    ),
}


@pytest.mark.parametrize("name", SPECS)
def test_round_trip(name):
    spec = SPECS[name]
    model, warnings = compiled(spec)
    assert warnings == []
    found = read(model)
    assert (found.unknown, found.notes, found.schedules) == ({}, [], [])
    assert graph(found.spec) == graph(spec), [(n.type, n.name, n.fields, n.zones) for n in found.spec.nodes]
    again = read(compiled(found.spec)[0])
    assert graph(again.spec) == graph(spec)


def test_values():
    fields = {
        "b1": {"nominalCapacity": 12345.6, "nominalThermalEfficiency": 0.95, "fuelType": "Propane"},
        "pump": {"ratedPumpHead": 20000.0},
        "loop": {"SizingPlant.designLoopExitTemperature": 55.0, "fluidType": "PropyleneGlycol"},
        "base": {"availabilitySchedule": "Always Off Discrete"},
    }
    spec = build(HEATING, *HEATING_CHAINS, zones={"rooms": ROOMS}, fields=fields)
    model, _ = compiled(spec)
    found = {n.type: n for n in read(model).spec.nodes if n.fields}
    assert found["PlantLoop"].fields == fields["loop"]
    assert found["BoilerHotWater"].fields == fields["b1"]
    assert found["PumpVariableSpeed"].fields == fields["pump"]
    assert found["ZoneHVACBaseboardConvectiveWater"].fields == fields["base"]


def test_autosized_value_that_is_a_number_by_default():
    model, _ = compiled(vav(fields={"oa": {"ControllerOutdoorAir.minimumOutdoorAirFlowRate": 0.1}}))
    terminal = model.getAirTerminalSingleDuctVAVReheats()[0]
    terminal.setMaximumAirFlowRate(0.3)
    found = read(model).spec
    system = next(n for n in found.nodes if n.type == "AirLoopHVACOutdoorAirSystem")
    assert system.fields == {"ControllerOutdoorAir.minimumOutdoorAirFlowRate": 0.1}
    terminals = [n for n in found.nodes if n.type.startswith("AirTerminal")]
    assert sorted(len(n.fields) for n in terminals) == [0, 1]  # different values: two nodes with one zone each
    assert sum(n.type == THERMAL_ZONES for n in found.nodes) == 2
    assert AUTOSIZE not in str(found)


def test_equal_units_in_one_zone_stay_apart():
    model = osm.Model()
    for zone in zones(model):
        for _ in range(2):
            osm.ZoneHVACBaseboardConvectiveElectric(model).addToThermalZone(zone)
    found = read(model).spec
    assert Counter(n.type for n in found.nodes) == {"ZoneHVACBaseboardConvectiveElectric": 2, THERMAL_ZONES: 1}
    assert len(found.links) == 2


def test_names():
    model = osm.Model()
    for zone in zones(model):
        heater = osm.ZoneHVACBaseboardConvectiveElectric(model)
        heater.setName(f"{zone.nameString()} Radiator")
        heater.addToThermalZone(zone)
    loop = osm.PlantLoop(model)
    loop.setName("Circuit 7")
    names = {n.type: n.name for n in read(model).spec.nodes}
    assert names["ZoneHVACBaseboardConvectiveElectric"] == "Radiator"
    assert names["PlantLoop"] == "Circuit 7"


def test_schedule_of_a_setpoint_is_kept_unless_it_is_the_design_temperature():
    model, _ = compiled(heating())
    manager = model.getSetpointManagerScheduleds()[0]
    schedule = manager.schedule().to_ScheduleRuleset().get()
    schedule.setName("Night Setback")
    schedule.defaultDaySchedule().addValue(openstudio.Time(0, 6), 50)
    found = read(model)
    assert found.schedules == ["Night Setback"]
    assert next(n for n in found.spec.nodes if n.type == SETPOINT).fields == {"schedule": "Night Setback"}


def test_what_is_unknown_is_listed():
    model, _ = compiled(vav())
    loop = model.getAirLoopHVACs()[0]
    first, second = model.getThermalZones()
    osm.HumidifierSteamElectric(model).addToNode(loop.supplyOutletNode())
    osm.FanZoneExhaust(model).addToThermalZone(first)
    loop.addAvailabilityManager(osm.AvailabilityManagerOptimumStart(model))
    osm.CoilHeatingElectric(model).setName("Spare")
    plant = osm.PlantLoop(model)
    plant.addSupplyBranchForComponent(osm.BoilerSteam(model))
    unit = osm.ZoneHVACUnitHeater(
        model, model.alwaysOnDiscreteSchedule(), osm.FanConstantVolume(model), coil := osm.CoilHeatingWater(model)
    )
    unit.addToThermalZone(second)
    plant.addDemandBranchForComponent(coil)
    found = read(model)
    assert set(found.unknown) == {
        "Humidifier:Steam:Electric",
        "Fan:ZoneExhaust",
        "AvailabilityManager:OptimumStart",
        "Boiler:Steam",
        "ZoneHVAC:UnitHeater",
    }
    assert [n for n in found.notes if "Spare" in n] == ["Not connected and left out: Spare"]
    assert len(found.notes) == 1
    # the rest of the loop is complete, without a gap where the humidifier was
    assert {i.code for i in topology.analyse(found.spec).issues} <= {"NO_SUPPLY", "NO_DEMAND", "NO_PUMP", "NO_SETPOINT"}
    assert not [n for n in found.spec.nodes if n.type == "CoilHeatingWater"]


def test_other_curves_are_noted():
    model, _ = compiled(vav())
    coil = model.getCoilCoolingDXSingleSpeeds()[0]
    coil.setName("Compressor")
    curve = coil.totalCoolingCapacityFunctionOfTemperatureCurve().to_CurveBiquadratic().get()
    curve.setCoefficient1Constant(0.5)
    assert read(model).notes == ["Default performance curves replace those of Compressor"]


def test_heat_recovery_loop_of_a_chiller():
    model, _ = compiled(SPECS["chiller"])
    loop = osm.PlantLoop(model)
    loop.setName("Recovery")
    assert model.getChillerElectricEIRs()[0].addToTertiaryNode(loop.demandInletNode())
    found = read(model)
    assert [n for n in found.notes if "heat recovery to Recovery" in n]
    assert sum(x.output == "demand_water" for x in found.spec.links) == 1


def test_empty_model():
    found = read(osm.Model())
    assert (found.spec.nodes, found.unknown, found.notes) == ((), {}, [])


def test_prefix_and_order():
    model, _ = compiled(heating())
    assert all(n.uid.startswith("x") for n in read_systems(openstudio, model, "x").spec.nodes)
    assert sorted(["Room 10", "Room 2", "1", "A"], key=natural) == ["1", "A", "Room 2", "Room 10"]


@pytest.mark.parametrize("system", ready_made.SYSTEMS, ids=lambda s: str(s.number))
def test_ready_made_systems(system):
    model = osm.Model()
    ready_made.build(openstudio, model, system.number, zones(model))
    assert read(model).unknown == {}
    spec = ready_made.make(openstudio, system.number, list(ROOMS))
    assert topology.analyse(spec).issues == []
    assert sum(n.type == "AirLoopHVAC" for n in spec.nodes) == (
        0 if system.number < 3 else len(ROOMS) if system.per_zone else 1
    )
    built, warnings = compiled(spec)
    assert warnings == []
    again = read(built)
    assert (again.unknown, again.notes, again.schedules) == ({}, [], [])
    assert graph(again.spec) == graph(spec)
    assert (MIXER in {n.type for n in spec.nodes}) == (system.number in (1, 5, 7, 8))
