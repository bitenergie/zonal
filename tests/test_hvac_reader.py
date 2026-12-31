"""HVAC systems read from an OpenStudio model: the way back from `compiler`, and the ready-made systems."""

from collections import Counter
from dataclasses import replace

import pytest

from hvac_factory import (
    CONDENSER_CHAINS,
    CONDENSER_LOOP,
    DUAL_CONSTANT,
    DUAL_OUTDOOR,
    EACH_FAN,
    FULL_FLOW,
    HEATING,
    HEATING_CHAINS,
    HOT_WATER,
    RADIANT,
    RADIANT_CONST,
    RADIANT_ELECTRIC,
    UNIT,
    UNIT_HEAT_PUMP,
    UNIT_PARTS,
    UNIT_VENTILATOR,
    VAV,
    VAV_CHAINS,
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
from zonal.core.hvac import factory, overrides, ready_made, topology
from zonal.core.hvac.compiler import _Compiler, compile_spec
from zonal.core.hvac.reader import natural, read_systems
from zonal.core.hvac.sockets import MIXER, THERMAL_ZONES
from zonal.core.hvac.spec import AUTOSIZE, CurveSpec, HvacSpec, NodeSpec

osm = openstudio.model
ROOMS = ("Room 1", "Room 2")
PLENUM_ZONES = ("Above", "Below")
SETPOINT = "SetpointManagerScheduled"


def zones(model, names=ROOMS):
    out = []
    for name in names:
        zone = osm.ThermalZone(model)
        zone.setName(name)
        zone.setZoneControlHumidistat(osm.ZoneControlHumidistat(model))
        zone.setThermostatSetpointDualSetpoint(osm.ThermostatSetpointDualSetpoint(model))
        heat_floor(openstudio, zone)
        out.append(zone)
    for name in PLENUM_ZONES:
        osm.ThermalZone(model).setName(name)
    osm.DesignDay(model)
    return out


def compiled(spec):
    """(model with the systems, warnings)"""
    model, warnings = osm.Model(), []
    zones(model)
    osm.ScheduleRuleset(model, 20.0).setName("Twenty")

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
    "plenums": plenums(),
    "return plenum": plenums(front=False),
    "supply plenum": plenums(back=False),
    "plenum of one room": build(
        {**VAV, "back": "AirLoopHVACReturnPlenum", "z": THERMAL_ZONES, "above": THERMAL_ZONES}
        | {"box": "AirTerminalSingleDuctVAVReheat", "coil": "CoilHeatingElectric"},
        *VAV_CHAINS,
        "box.air > back.air > air.demand",
        "coil > box.reheatCoil",
        "z > box",
        "above > back.zones",
        zones={"rooms": ROOMS[:1], "z": ROOMS[1:], "above": PLENUM_ZONES[:1]},
    ),
    "two ducts": dual(),
    "two ducts, two fans": dual(**EACH_FAN),
    "two ducts, nothing shared": dual(DUAL_CONSTANT, **{**EACH_FAN, "shared": ()}),
    "two ducts, setpoints between": dual(
        shared=("oa", "m1", "fan"),
        cold=("cool", "s3", "cool2", "s2"),
        types={"m1": "SetpointManagerMixedAir", "s3": SETPOINT, "cool2": "CoilCoolingDXTwoSpeed"},
    ),
    "outdoor air duct": dual(DUAL_OUTDOOR, hot=("pre", "s1"), types={"pre": "CoilHeatingGas"}, fields={"air": {}}),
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


def anywhere(t):
    """A small system around one component, wherever it fits."""
    types = {"x": t.name, "rooms": THERMAL_ZONES}
    chains, fields = [], {"x": dict.fromkeys(t.needs, "Twenty")}
    if t.name == VRF_INDOOR:
        types["o"] = VRF_OUTDOOR
        chains.append("o.refrigerant > x")
    elif t.name == VRF_OUTDOOR:
        types["i"] = VRF_INDOOR
        chains += ["x.refrigerant > i", "rooms > i"]
    if t.role in (C.TERMINAL, C.ZONE_EQUIPMENT):
        chains.append("rooms > x")
        for i, slot in enumerate(t.parts):
            types[f"part{i}"] = slot.default
            chains.append(f"part{i}.part > x.{slot.key}")
            if C.PLANT_DEMAND in C.types()[slot.default].places:
                types[f"plant{i}"] = "PlantLoop"
                chains.append(f"part{i}.water > plant{i}.demand")
        if t.role == C.TERMINAL:
            types["air"] = "AirLoopHVAC"
            chains.append("x > air.demand")
        if C.is_dual_duct(t.name):
            spec = dual(t.name)
            uid = lambda u: "x" if u == "box" else u
            nodes = tuple(replace(n, uid=uid(n.uid)) for n in spec.nodes)
            return HvacSpec(nodes, tuple(replace(x, source=uid(x.source), target=uid(x.target)) for x in spec.links))
    elif t.role == C.PLENUM:
        types |= {"air": "AirLoopHVAC", "cav": "AirTerminalSingleDuctConstantVolumeNoReheat", "above": THERMAL_ZONES}
        back = t.name.endswith("ReturnPlenum")
        chains += ["rooms > cav", "above > x.zones"]
        chains += ["cav.air > x.air > air.demand"] if back else ["cav > air.demand", "x.air > cav.supply_plenum"]
    elif t.role in (C.MANAGER, C.SCHEME):
        if t.name == NIGHT:  # without any value it would be the field of the loop
            fields["x"] = {"controlType": "CycleOnAny", "cyclingRunTime": 600.0}
        if C.AIR_CONTROLS in t.places:
            types |= {"loop": "AirLoopHVAC", "cav": "AirTerminalSingleDuctConstantVolumeNoReheat"}
            chains += ["rooms > cav", "cav > loop.demand"]
        else:
            types |= {"loop": "PlantLoop", "b": "BoilerHotWater"}
            chains.append("b > loop.supply")
        chains.append("x > loop.controls")
    elif C.AIR_SUPPLY in t.places:
        types |= {"air": "AirLoopHVAC", "fan": "FanSystemModel", "cav": "AirTerminalSingleDuctConstantVolumeNoReheat"}
        chains += ["x.air > fan.air > air.supply", "rooms > cav", "cav > air.demand"]
        if t.role == C.WATER_AIR:
            types["plant"] = "PlantLoop"
            chains.append("x.water > plant.demand")
        if t.role == C.SETPOINT:  # needs something in front
            types["coil"] = "CoilHeatingElectric"
            chains.append("coil.air > x.air")
        if t.name.startswith("Humidifier"):
            types["wet"] = "SetpointManagerMultiZoneHumidityMinimum"
            chains[-3:] = ["x.air > wet.air > fan.air > air.supply", "rooms > cav", "cav > air.demand"]
    elif C.PLANT_SUPPLY in t.places:
        key = "supply_water" if t.role == C.WATER_WATER else "water"
        types |= {"plant": "PlantLoop"}
        chains.append(f"x.{key} > plant.supply")
        if t.role == C.WATER_WATER:
            types["second"] = "PlantLoop"
            chains.append("x.demand_water > second.demand")
    elif C.OUTDOOR_STREAM in t.places:
        types |= {"air": "AirLoopHVAC", "oa": "AirLoopHVACOutdoorAirSystem"}
        chains += ["oa.air > air.supply", "x.outdoor_air > oa.outdoor_air", "x.relief_air > oa.relief_air"]
    elif C.PLANT_DEMAND in t.places:
        types["plant"] = "PlantLoop"
        chains.append("x.water > plant.demand")
    if t.role == C.UNITARY:
        for i, slot in enumerate(t.parts):
            types[f"part{i}"] = slot.default
            chains.append(f"part{i}.part > x.{slot.key}")
        if key := topology.CONTROL_ZONE.get(t.name):
            fields["x"][key] = ROOMS[1]
    if not any("rooms" in c for c in chains):
        del types["rooms"]
    ranges = {"x": [(None, ["b"])]} if t.role == C.SCHEME else {}
    return build(types, *chains, zones={"rooms": ROOMS, "above": PLENUM_ZONES[:1]}, fields=fields, ranges=ranges)


BUILT_IN_ONLY = {"FanOnOff", "CoilHeatingWaterBaseboard", "CoilCoolingCooledBeam"}
BUILT_IN_ONLY |= {"CoilHeatingWaterBaseboardRadiant", "CoilCoolingWaterPanelRadiant", "PipeAdiabatic"}
BUILT_IN_ONLY |= {"CoilCoolingDXVariableRefrigerantFlow", "CoilHeatingDXVariableRefrigerantFlow"}
BUILT_IN_ONLY |= {f"Coil{x}LowTempRadiant{y}Flow" for x in ("Heating", "Cooling") for y in ("Var", "Const")}
PLACED = [t for t in C.types().values() if t.group and t.role != C.LOOP and t.name not in BUILT_IN_ONLY]


@pytest.mark.parametrize("t", PLACED, ids=lambda t: t.name)
def test_every_component_comes_back(t):
    model, warnings = compiled(anywhere(t))
    loops = ("has no", "nothing is linked", "leads to no loop", "is sized for")  # the systems are not complete
    assert [w for w in warnings if not any(x in w for x in loops)] == []
    found = read(model)
    assert (found.unknown, found.notes) == ({}, [])
    node = next(n for n in found.spec.nodes if n.type == t.name)
    assert node.fields.pop("controlZone", ROOMS[0]) == ROOMS[0]  # chosen by OpenStudio
    assert node.fields == next(n for n in anywhere(t).nodes if n.uid == "x").fields
    assert sum(x.source == node.uid or x.target == node.uid for x in found.spec.links) > 0


NIGHT, LOW = "AvailabilityManagerNightCycle", "AvailabilityManagerLowTemperatureTurnOff"


def test_operation_comes_back():
    """Order, control zones, sensors and ranges."""
    types = {"n": NIGHT, "low": LOW, "z": THERMAL_ZONES}
    fields = {
        "n": {"controlType": "CycleOnControlZone", "thermostatTolerance": 0.5},
        "low": {"sensorNode": "OutdoorAir", "temperature": 2.0},
    }
    for order in (("n", "low"), ("low", "n")):
        chains = [f"{x} > air.controls" for x in order]
        model, warnings = compiled(vav(*chains, "z > n.zones", types=types, zones={"z": ROOMS[:1]}, fields=fields))
        assert warnings == []
        found = read(model)
        assert found.notes == [] and found.unknown == {}
        kinds = {n.uid: n for n in found.spec.nodes}
        controls = sorted((x for x in found.spec.links if x.input == "controls"), key=lambda x: x.order)
        assert [kinds[x.source].type for x in controls] == [types[x] for x in order]
        assert {kinds[x.source].type: kinds[x.source].fields for x in controls} == {
            NIGHT: fields["n"],
            LOW: fields["low"],
        }
        zones_of = {kinds[x.source].zones for x in found.spec.links if x.target == controls[order.index("n")].source}
        assert zones_of == {ROOMS[:1]}
        assert "nightCycleControlType" not in next(n for n in found.spec.nodes if n.type == "AirLoopHVAC").fields
        assert graph(read(compiled(found.spec)[0]).spec) == graph(found.spec)


def test_simple_night_cycle_is_a_field_of_the_loop():
    fields = {"air": {"nightCycleControlType": "CycleOnAny"}}
    model, _ = compiled(vav(fields=fields))
    found = read(model).spec
    assert next(n for n in found.nodes if n.type == "AirLoopHVAC").fields == fields["air"]
    assert not [n for n in found.nodes if n.type == NIGHT]
    model.getAvailabilityManagerNightCycles()[0].setCyclingRunTime(600)
    found = read(model).spec
    assert next(n for n in found.nodes if n.type == NIGHT).fields == {
        "controlType": "CycleOnAny",
        "cyclingRunTime": 600,
    }
    assert next(n for n in found.nodes if n.type == "AirLoopHVAC").fields == {}


def test_control_zones_share_the_node_of_the_zones():
    types = {"n": NIGHT}
    model, _ = compiled(
        vav("n > air.controls", "rooms > n.zones", types=types, fields={"n": {"cyclingRunTime": 600.0}})
    )
    assert sum(n.type == THERMAL_ZONES for n in read(model).spec.nodes) == 1


@pytest.mark.parametrize("place", overrides.SENSOR_PLACES)
def test_sensor_places(place):
    types = {"low": LOW}
    fields = {"low": {"sensorNode": place}} if place != "SupplyOutlet" else {}
    for spec in (
        build({**HEATING, **types}, *HEATING_CHAINS, "low > loop.controls", zones={"rooms": ROOMS}, fields=fields),
        vav("low > air.controls", types=types, fields=fields),
    ):
        found = read(compiled(spec)[0])
        assert found.notes == []
        assert next(n for n in found.spec.nodes if n.type == LOW).fields == fields.get("low", {})


def test_sensor_somewhere_else_is_noted():
    model, _ = compiled(vav("low > air.controls", types={"low": LOW}))
    node = model.getAirLoopHVACOutdoorAirSystems()[0].mixedAirModelObject().get().to_Node().get()
    model.getAvailabilityManagerLowTemperatureTurnOffs()[0].setSensorNode(node)
    assert [n for n in read(model).notes if "moved to the supply outlet" in n]


def test_ranges():
    schemes = {"s": "PlantEquipmentOperationHeatingLoad", "d": "PlantEquipmentOperationOutdoorDryBulb"}
    ranges = {"s": [(5000, ["b2"]), (None, ["b1", "b2"])], "d": [(-5, ["b2", "b1"]), (12, ["b1"]), (None, [])]}
    fields = {"b1": {"nominalCapacity": 9000.0}}  # to tell the boilers apart
    chains = (*HEATING_CHAINS, "s > loop.controls", "d > loop.controls")
    model, warnings = compiled(
        build({**HEATING, **schemes}, *chains, zones={"rooms": ROOMS}, fields=fields, ranges=ranges)
    )
    assert warnings == []
    found = read(model)
    assert found.notes == [] and found.unknown == {}
    names = {n.uid: "b1" if n.fields else "b2" for n in found.spec.nodes if n.type == "BoilerHotWater"}
    for uid, kind in schemes.items():
        node = next(n for n in found.spec.nodes if n.type == kind)
        assert [(r.limit, [names[u] for u in r.equipment]) for r in node.ranges] == ranges[uid]


@pytest.mark.parametrize(
    "spec",
    [
        unitary(),  # the only zone controls the unit
        unitary(UNIT_HEAT_PUMP, {}),
        unitary(UNIT_HEAT_PUMP, {"heatingCoil": "CoilHeatingDXSingleSpeed"}, fields={"heatingCoil": {"ratedCOP": 4.0}}),
        unitary(UNIT, {"heatingCoil": "CoilHeatingGas"}, types={"fan": "FanConstantVolume"}, end=("fan",)),
        unitary(
            UNIT,
            {**UNIT_PARTS, "heatingCoil": "CoilHeatingWater"},
            *hot_water("heatingCoil"),
            types=HOT_WATER,
            fields={"air": FULL_FLOW, "u": {"supplyAirFlowRatePerFloorAreaDuringCoolingOperation": 0.01}},
        ),
    ],
    ids=["system", "heat pump", "heat pump with a coil", "own fan", "water"],
)
def test_unitary_systems_come_back(spec):
    model, warnings = compiled(spec)
    assert warnings == []
    found = read(model)
    assert (found.unknown, found.notes) == ({}, []) and graph(found.spec) == graph(spec)


def test_unitary_systems_in_other_places_are_noted():
    """OpenStudio also takes them in a zone and in the outdoor air."""
    model, _warnings = compiled(vav())
    osm = openstudio.model
    for name in ("In Zone", "Outdoors"):
        unit = osm.AirLoopHVACUnitarySystem(model)
        unit.setName(name)
        unit.setSupplyFan(osm.FanOnOff(model))
        if name == "In Zone":
            assert unit.addToThermalZone(model.getThermalZones()[0])
        else:
            assert unit.addToNode(model.getAirLoopHVACOutdoorAirSystems()[0].outboardOANode().get())
    found = read(model)
    assert found.unknown == {} and graph(found.spec) == graph(vav())
    assert sorted(n.split(":")[0] for n in found.notes) == ["In Zone", "Outdoors"]


TWO_SYSTEMS = vrf("p.refrigerant > j", "hall > j", types={"p": VRF_OUTDOOR, "j": VRF_INDOOR, "hall": THERMAL_ZONES})


@pytest.mark.parametrize(
    "spec",
    [
        vrf(),
        vrf(
            parts={"coolingCoil": "CoilCoolingDXVariableRefrigerantFlow", "supplementalHeatingCoil": "CoilHeatingGas"},
            fields={
                "o": {"zoneforMasterThermostatLocation": "Room 2", "condenserType": "EvaporativelyCooled"},
                "coolingCoil": {"ratedSensibleHeatRatio": 0.7},
            },
        ),
        vrf(
            *CONDENSER_CHAINS,
            types=CONDENSER_LOOP,
            fields={
                "loop": {"SizingPlant.loopType": "Cooling"},
                "m": {"highSetpointSchedule": "Twenty", "lowSetpointSchedule": "Twenty"},
            },
        ),
        replace(
            TWO_SYSTEMS,
            nodes=tuple(
                replace(n, zones=(ROOMS[n.uid == "hall"],)) if n.uid in ("rooms", "hall") else n
                for n in TWO_SYSTEMS.nodes
            ),
        ),
    ],
    ids=["plain", "values", "water", "two systems"],  # equal indoor units of two systems stay apart
)
def test_vrf_comes_back(spec):
    model, warnings = compiled(spec)
    assert warnings == []
    found = read(model)
    assert (found.unknown, found.notes) == ({}, []) and graph(found.spec) == graph(spec)


@pytest.mark.parametrize("slots", [("heatingCoil",), ("coolingCoil",), ("heatingCoil", "coolingCoil")], ids=len)
@pytest.mark.parametrize("kind", [RADIANT, RADIANT_CONST])
def test_radiant_floor_comes_back(kind, slots):
    fields = {"r": {"temperatureControlType": "OperativeTemperature", "hydronicTubingLength": 120.0}}
    spec = radiant(kind, slots, fields)
    model, warnings = compiled(spec)
    assert warnings == []
    found = read(model)
    assert (found.unknown, found.notes) == ({}, []) and graph(found.spec) == graph(spec)


@pytest.mark.parametrize("kind", [RADIANT, RADIANT_ELECTRIC])
def test_setpoints_of_the_thermostat_are_no_values(kind):
    """Zones with different thermostats have the same radiant system all the same."""
    model = osm.Model()
    for i, zone in enumerate(zones(model)):
        thermostat = zone.thermostatSetpointDualSetpoint().get()
        thermostat.setHeatingSetpointTemperatureSchedule(osm.ScheduleRuleset(model, 20.0 + i))
        thermostat.setCoolingSetpointTemperatureSchedule(osm.ScheduleRuleset(model, 25.0 + i))
    warnings, spec = [], radiant(kind)
    compile_spec(openstudio, model, spec, warnings.append, lambda name: None)
    found = read(model)
    assert warnings == [] and graph(found.spec) == graph(spec) and found.schedules == []


def test_optional_part_without_water_comes_back():
    spec = vrf(parts={"supplementalHeatingCoil": "CoilHeatingElectric"})
    assert graph(read(compiled(spec)[0]).spec) == graph(spec)


def test_vrf_that_is_not_supported_is_noted():
    model, _warnings = compiled(vrf())
    outdoor = model.getAirConditionerVariableRefrigerantFlows()[0]
    outdoor.setMasterThermostatPriorityControlType("Scheduled")
    alone, fluid, in_loop = (osm.ZoneHVACTerminalUnitVariableRefrigerantFlow(model, x) for x in (False, True, False))
    for name, unit in (("Alone", alone), ("Fluid", fluid)):
        unit.setName(name)
        assert unit.addToThermalZone(model.getThermalZones()[0])
    other = osm.AirConditionerVariableRefrigerantFlowFluidTemperatureControl(model)
    assert other.addTerminal(fluid)
    in_loop.setName("In Loop")
    assert outdoor.addTerminal(in_loop) and in_loop.addToNode(osm.AirLoopHVAC(model).supplyOutletNode())
    found = read(model)
    assert [n for n in graph(found.spec)] and list(found.unknown) == [
        "AirConditioner:VariableRefrigerantFlow:FluidTemperatureControl"
    ]
    assert sum(n.type == VRF_INDOOR for n in found.spec.nodes) == 1
    notes = "\n".join(found.notes)
    assert "without a supported outdoor unit left out: Alone, Fluid" in notes or "left out: Fluid, Alone" in notes
    assert "In Loop: zone equipment is only supported in a zone" in notes and "priority Scheduled" in notes
    assert len(found.notes) == 3


def test_scheme_with_errors_is_left_out():
    chains = (*HEATING_CHAINS, "s > loop.controls")
    types = {**HEATING, "s": "PlantEquipmentOperationHeatingLoad"}
    model, warnings = compiled(build(types, *chains, zones={"rooms": ROOMS}, ranges={"s": [(-5, ["b1"])]}))
    assert any("limits of the ranges" in w for w in warnings)
    assert len(model.getBoilerHotWaters()) == 2 and not model.getPlantEquipmentOperationHeatingLoads()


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
    first, third = model.getThermalZoneByName(ROOMS[0]).get(), osm.ThermalZone(model)
    osm.Duct(model).addToNode(loop.supplyOutletNode())
    osm.ZoneHVACEvaporativeCoolerUnit(model).addToThermalZone(first)
    loop.addAvailabilityManager(osm.AvailabilityManagerDifferentialThermostat(model))
    osm.CoilHeatingElectric(model).setName("Spare")
    plant = osm.PlantLoop(model)
    plant.addSupplyBranchForComponent(osm.BoilerSteam(model))
    coil = osm.CoilHeatingWater(model)
    terminal = osm.AirTerminalSingleDuctConstantVolumeFourPipeInduction(model, coil)
    assert loop.addBranchForZone(third, terminal)
    plant.addDemandBranchForComponent(coil)
    found = read(model)
    assert set(found.unknown) == {
        "Duct",
        "ZoneHVAC:EvaporativeCoolerUnit",
        "AvailabilityManager:DifferentialThermostat",
        "Boiler:Steam",
        "AirTerminal:SingleDuct:ConstantVolume:FourPipeInduction",
    }
    assert [n for n in found.notes if "Spare" in n] == ["Not connected and left out: Spare"]
    assert len(found.notes) == 1
    # the rest of the loop is complete, without a gap where the humidifier was
    assert {i.code for i in topology.analyse(found.spec).issues} <= {"NO_SUPPLY", "NO_DEMAND", "NO_PUMP", "NO_SETPOINT"}
    assert not [n for n in found.spec.nodes if n.type == "CoilHeatingWater"]


CAPACITY = "totalCoolingCapacityFunctionOfTemperatureCurve"


def test_curves_are_read():
    model, _ = compiled(vav())
    coil = model.getCoilCoolingDXSingleSpeeds()[0]
    coil.setName("Compressor")
    curve = coil.totalCoolingCapacityFunctionOfTemperatureCurve().to_CurveBiquadratic().get()
    curve.setCoefficient1Constant(0.5)
    curve.setMinimumCurveOutput(0.0)
    found = read(model)
    assert found.notes == []
    (own,) = found.spec.curves
    assert own.name == "Total Cooling Capacity Function of Temperature - Cooling Coil DX Single Speed"
    assert own.type == "CurveBiquadratic"
    assert own.values["coefficient1Constant"] == 0.5 and own.values["minimumCurveOutput"] == 0.0
    assert next(n for n in found.spec.nodes if n.name == "Compressor").fields[CAPACITY] == own.name
    again, warnings = compiled(found.spec)
    assert warnings == [] and read(again).spec.curves == found.spec.curves
    curve.setName("Catalogue 12")
    assert read(model).spec.curves[0].name == "Catalogue 12"


def test_default_curves_are_not_listed():
    assert read(compiled(vav())[0]).spec.curves == ()


def test_equal_curves_become_one():
    """Two boilers with a curve each, one of them with other values, and names that clash across the kinds."""
    model, _ = compiled(heating())
    for boiler, first in zip(model.getBoilerHotWaters(), (0.9, 0.9), strict=True):
        curve = osm.CurveLinear(model)
        curve.setCoefficient1Constant(first)
        boiler.setNormalizedBoilerEfficiencyCurve(curve)
    assert len(read(model).spec.curves) == 1
    curve.setCoefficient1Constant(0.8)
    spec = read(model).spec
    assert len(spec.curves) == 2 == len({c.name for c in spec.curves})
    assert {n.fields[EFFICIENCY] for n in spec.nodes if n.type == "BoilerHotWater"} == {c.name for c in spec.curves}


EFFICIENCY = "normalizedBoilerEfficiencyCurve"
FIELDS = {}  # kind of curve -> (component, field) that takes it
for _t in C.types().values():
    for _f in _t.fields if not _t.owners else ():
        for _kind in _f.curves:
            FIELDS.setdefault(_kind, (_t.name, _f))


@pytest.mark.parametrize("t", C.curve_types().values(), ids=C.curve_types())
def test_every_kind_of_curve_round_trips(t):
    values = {f.key: 0.125 * (i + 1) for i, f in enumerate(t.fields)}
    component, field = FIELDS[t.name]
    model, unused = osm.Model(), []
    schedule = lambda name: None
    spec = HvacSpec((NodeSpec("a", component, fields={field.key: "Own"}),), (), (CurveSpec("Own", t.name, values),))
    compiler = _Compiler(openstudio, model, spec, unused.append, schedule)
    obj = compiler.make("a")
    curve = getattr(obj, field.key)()
    curve = curve.get() if hasattr(curve, "is_initialized") else curve
    assert curve.nameString() == "Own"
    found = factory.curve_values(t, getattr(curve, f"to_{t.name}")().get())
    assert found == {k: v for k, v in values.items() if t.field(k).auto or v != t.field(k).default_value}


def test_tables_and_missing_curves_are_noted():
    model, _ = compiled(heating())
    boiler = model.getBoilerHotWaters()[0]
    boiler.setName("Old Boiler")
    boiler.setNormalizedBoilerEfficiencyCurve(osm.TableLookup(model))
    tower = osm.CoolingTowerVariableSpeed(model)
    tower.setName("Tower")
    tower.resetFanPowerRatioFunctionofAirFlowRateRatioCurve()
    model.getPlantLoops()[0].addSupplyBranchForComponent(tower)
    assert read(model).notes == [
        "Performance tables are not supported yet, left out in Old Boiler",
        "Default performance curves added to Tower",
    ]


def test_heat_recovery_loop_of_a_chiller():
    model, _ = compiled(SPECS["chiller"])
    loop = osm.PlantLoop(model)
    loop.setName("Recovery")
    assert model.getChillerElectricEIRs()[0].addToTertiaryNode(loop.demandInletNode())
    found = read(model)
    assert [n for n in found.notes if "heat recovery to Recovery" in n]
    assert sum(x.output == "demand_water" for x in found.spec.links) == 1


def test_only_the_first_water_use_is_read():
    model = osm.Model()
    uses = osm.WaterUseConnections(model)
    for name, flow in (("Shower", 0.0002), ("Sink", 0.0001)):
        definition = osm.WaterUseEquipmentDefinition(model)
        definition.setPeakFlowRate(flow)
        equipment = osm.WaterUseEquipment(definition)
        equipment.setName(name)
        uses.addWaterUseEquipment(equipment)
    osm.PlantLoop(model).addDemandBranchForComponent(uses)
    found = read(model)
    assert found.notes == ["Water Use Connections 1: only the first water use is read, left out: Sink"]
    node = next(n for n in found.spec.nodes if n.type == "WaterUseConnections")
    assert node.fields == {"WaterUseEquipmentDefinition.peakFlowRate": 0.0002}


def test_empty_model():
    found = read(osm.Model())
    assert (found.spec.nodes, found.unknown, found.notes) == ((), {}, [])


def test_prefix_and_order():
    model, _ = compiled(heating())
    assert all(n.uid.startswith("x") for n in read_systems(openstudio, model, "x").spec.nodes)
    assert sorted(["Room 10", "Room 2", "1", "A"], key=natural) == ["1", "A", "Room 2", "Room 10"]


@pytest.mark.parametrize("number", [5, 7])
def test_ready_made_terminals_open_to_heat(number):
    """In the model too, and only there: a new terminal keeps the value of OpenStudio."""
    model = openstudio.model.Model()
    zones = [openstudio.model.ThermalZone(model) for _ in ROOMS]
    for zone, name in zip(zones, ROOMS, strict=True):
        zone.setName(name)
    compile_spec(openstudio, model, ready_made.make(openstudio, number, list(ROOMS)), lambda _: None, lambda _: None)
    terminals = model.getAirTerminalSingleDuctVAVReheats()
    assert [t.damperHeatingAction() for t in terminals] == ["Reverse"] * 2
    assert C.types()["AirTerminalSingleDuctVAVReheat"].field("damperHeatingAction").default_value == "Normal"


@pytest.mark.parametrize("system", ready_made.SYSTEMS, ids=lambda s: str(s.number))
def test_ready_made_systems(system):
    if system.number <= 10:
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


def test_ready_made_systems_with_outdoor_air_loop():
    """Only the air loop brings outdoor air, and the nodes of two systems have different identifiers."""
    for number in (11, 12, 13, 14):
        spec = ready_made.make(openstudio, number, list(ROOMS), "a-")
        assert {n.uid[:2] for n in spec.nodes} == {"a-"}
        assert [n.zones for n in spec.nodes if n.type == THERMAL_ZONES] == [ROOMS]
        model, _ = compiled(spec)
        (loop,) = model.getAirLoopHVACs()
        assert loop.sizingSystem().typeofLoadtoSizeOn() == "VentilationRequirement"
        assert [c.maximumOutdoorAirFlowRate().get() for c in model.getZoneHVACFourPipeFanCoils()] == [0.0] * (
            2 if number == 11 else 0
        )
        units = [*model.getZoneHVACTerminalUnitVariableRefrigerantFlows(), *model.getZoneHVACWaterToAirHeatPumps()]
        assert len(units) == (2 if number > 12 else 0)
        for u in units:
            flows = u.outdoorAirFlowRateDuringCoolingOperation(), u.outdoorAirFlowRateDuringHeatingOperation()
            assert [f.get() for f in flows] == [0.0, 0.0]


CONTROLLER = f"{VENTILATOR}Controller"
VENTILATORS = {
    "plain": ventilator(),
    "parts": ventilator(
        parts=VENTILATOR_PARTS, fields={"heatExchanger": {"heatExchangerType": "Rotary", "frostControlType": "None"}}
    ),
    "economizer": ventilator(
        fields={"u": {f"{CONTROLLER}.temperatureLowLimit": 0.0, f"{CONTROLLER}.temperatureHighLimit": 20.0}}
    ),
    "fan and outdoor air": ventilator(UNIT_VENTILATOR),
    "water": ventilator(UNIT_VENTILATOR, WATER_COILS, water=("coolingCoil", "heatingCoil")),
    "heating": ventilator(
        UNIT_VENTILATOR,
        {"heatingCoil": "CoilHeatingGas", "supplyAirFan": "FanOnOff"},
        fields={"u": {"minimumOutdoorAirSchedule": "Always Off Discrete", "outdoorAirControlType": "FixedAmount"}},
    ),
}


@pytest.mark.parametrize("name", VENTILATORS)
def test_ventilators_come_back(name):
    """Parts as OpenStudio makes them get no node; an empty limit and 0 °C are not the same."""
    model, warnings = compiled(VENTILATORS[name])
    assert warnings == []
    found = read(model)
    assert (found.unknown, found.notes) == ({}, [])
    kept = [n for n in VENTILATORS[name].nodes if n.type != "FanOnOff" or name == "heating"]
    # without any value of its own a part is what the compiler makes for an empty socket
    assert Counter((n.type, repr(sorted(n.fields.items()))) for n in found.spec.nodes) == Counter(
        (n.type, repr(sorted((k, v) for k, v in n.fields.items() if v != "None"))) for n in kept
    )


def test_ventilator_as_openstudio_makes_it():
    model = osm.Model()
    (zone, *_rest) = zones(model)
    unit = osm.ZoneHVACEnergyRecoveryVentilator(model)
    unit.addToThermalZone(zone)
    unit.setController(osm.ZoneHVACEnergyRecoveryVentilatorController(model))
    found = read(model)
    assert (found.unknown, found.notes) == ({}, [])
    assert {n.type: n.fields for n in found.spec.nodes} == {VENTILATOR: {}, THERMAL_ZONES: {}}
