"""Systems built from HVAC specifications run in EnergyPlus (OpenStudio Application needed)."""

import json
import re
import sqlite3
import subprocess
from contextlib import closing
from dataclasses import replace
from itertools import pairwise

import pytest

from conftest import requires_bpy
from hvac_factory import (
    CONDENSER_CHAINS,
    CONDENSER_LOOP,
    DUAL_CONSTANT,
    DUAL_OUTDOOR,
    DUAL_VAV,
    EACH_FAN,
    FULL_FLOW,
    HEATING,
    HEATING_CHAINS,
    HOT_WATER,
    RADIANT_CONST,
    RADIANT_ELECTRIC,
    UNIT,
    UNIT_BYPASS,
    UNIT_HEAT_PUMP,
    UNIT_PARTS,
    UNIT_VENTILATOR,
    VENTILATOR,
    VENTILATOR_PARTS,
    build,
    dual,
    hot_water,
    plenums,
    radiant,
    unitary,
    vav,
    ventilator,
    vrf,
)
from hvac_factory import (
    WATER_COILS as VENTILATOR_COILS,
)
from test_ddy import new_day, old_day
from test_measures_core import CLI, needs_cli

openstudio = pytest.importorskip("openstudio")

from zonal.core.hvac import catalog as C
from zonal.core.hvac import ready_made, results
from zonal.core.hvac.sockets import THERMAL_ZONES
from zonal.core.hvac.spec import CurveSpec, LinkSpec, NodeSpec, RangeSpec, dumps
from zonal.core.hvac.topology import analyse
from zonal.core.inspector.inspector_schema import dumps_model
from zonal.core.osm import ddy
from zonal.core.osm.gltf_reader import Face, GltfScene
from zonal.core.osm.heat_source import source_of
from zonal.core.osm.osm_builder import BuildOptions, build_model

pytestmark = [pytest.mark.slow, needs_cli]
ROOMS = ("Room 1", "Room 2")
SETPOINT = "SetpointManagerScheduled"


def loop_size(kind, exit_, delta):
    """Sizing of a plant loop."""
    return {
        "SizingPlant.loopType": kind,
        "SizingPlant.designLoopExitTemperature": exit_,
        "SizingPlant.loopDesignTemperatureDifference": delta,
    }


HEATED = {  # a floor or ceiling with tubes between two layers of concrete
    "layer1": "Insulation",
    "layer2": "Concrete",
    "layer3": "Concrete",
    "sourceAfterLayer": 2,
}


def two_rooms(spec, heated=()):
    """Two rooms of 6 x 5 x 3 m, side by side, with the systems; `heated` are surface types with a heat source.

    The zones `Above` and `Below` of a system get a space of 1 m over or under both rooms.
    """
    faces = []
    for i, room in enumerate(ROOMS):
        a, b = i * 6.0, i * 6.0 + 6
        polygons = {
            "Floor": [(a, 0, 0), (a, 5, 0), (b, 5, 0), (b, 0, 0)],
            "RoofCeiling": [(a, 0, 3), (b, 0, 3), (b, 5, 3), (a, 5, 3)],
            "Wall S": [(a, 0, 0), (b, 0, 0), (b, 0, 3), (a, 0, 3)],
            "Wall N": [(b, 5, 0), (a, 5, 0), (a, 5, 3), (b, 5, 3)],
            "Wall W": [(a, 5, 0), (a, 0, 0), (a, 0, 3), (a, 5, 3)],
            "Wall E": [(b, 0, 0), (b, 5, 0), (b, 5, 3), (b, 0, 3)],
        }
        for kind, polygon in polygons.items():
            extras = {"surfaceType": kind.split()[0], "spaceName": f"Space {i}", "thermalZoneName": room}
            if kind == "Floor":
                extras["outsideBoundaryCondition"] = "Ground"
            if (kind, i) in (("Wall E", 0), ("Wall W", 1)):
                extras["outsideBoundaryCondition"] = "Adiabatic"
            if extras["surfaceType"] in heated:
                extras["constructionName"] = "Heated"
            faces.append(Face(f"{kind} {i}", polygon, extras, node_name=f"{kind} {i}"))
    used = {z for n in spec.nodes for z in n.zones}
    for zone, low in (("Above", 3), ("Below", -1)):
        base = [(0, 0), (0, 5), (12, 5), (12, 0)]
        walls = [
            [(*p, low), (*q, low), (*q, low + 1), (*p, low + 1)]
            for q, p in zip(base, [*base[1:], base[0]], strict=True)
        ]
        sides = [[(*p, low) for p in base], [(*p, low + 1) for p in reversed(base)], *walls]
        for i, polygon in enumerate(sides if zone in used else ()):
            kind = ("Floor", "RoofCeiling")[i] if i < 2 else "Wall"
            extras = {"surfaceType": kind, "spaceName": f"Space {zone}", "thermalZoneName": zone}
            faces.append(Face(f"{zone} {i}", polygon, extras, node_name=f"{zone} {i}"))
    values = {"Low": 18.0, "High": 30.0, "Tap": 0.3, "Forty": 40.0, "Moist": 0.006}
    schedules = [{"type": "ScheduleConstant", "name": n, "values": {"scheduleValue": v}} for n, v in values.items()]
    layers = {"Insulation": (0.1, 0.04, 30.0, 1400.0), "Concrete": (0.06, 1.7, 2300.0, 900.0)}
    keys = ("thickness", "conductivity", "density", "specificHeat")
    materials = [
        {"type": "StandardOpaqueMaterial", "name": n, "values": dict(zip(keys, v, strict=True), roughness="Rough")}
        for n, v in layers.items()
    ]
    construction = {"type": "Construction", "name": "Heated", "values": HEATED}
    store = dumps_model([*schedules, *([*materials, construction] if heated else [])])
    return GltfScene(faces, {"zonalHvac": dumps(spec), "zonalModel": store})


def complete(model, cooling=25):
    """What a simulation needs besides the systems: constructions, thermostats, outdoor air, design days, dates."""
    osm = openstudio.model
    schedule = lambda value: osm.ScheduleRuleset(model, float(value))
    wall = osm.Construction(model)
    wall.setLayers(osm.MaterialVector([osm.MasslessOpaqueMaterial(model, "Rough", 2.0)]))
    concrete = osm.Construction(model)
    concrete.setLayers(osm.MaterialVector([osm.StandardOpaqueMaterial(model, "Rough", 0.2, 1.7, 2300, 900)]))
    for s in model.getSurfaces():
        if source_of(s) is None:
            s.setConstruction(concrete if s.surfaceType() == "Floor" else wall)
    for zone in model.getThermalZones():
        thermostat = osm.ThermostatSetpointDualSetpoint(model)
        thermostat.setHeatingSetpointTemperatureSchedule(schedule(21))
        thermostat.setCoolingSetpointTemperatureSchedule(schedule(cooling))
        zone.setThermostatSetpointDualSetpoint(thermostat)
    air = osm.DesignSpecificationOutdoorAir(model)
    air.setOutdoorAirFlowperFloorArea(0.0005)
    gains = osm.ElectricEquipmentDefinition(model)  # without a cooling load the cooling coils cannot be sized
    gains.setWattsperSpaceFloorArea(40)
    summer = schedule(0)
    full = osm.ScheduleDay(model, 1.0)
    summer.setSummerDesignDaySchedule(full)
    for space in model.getSpaces():
        equipment = osm.ElectricEquipment(gains)
        equipment.setSchedule(summer)
        equipment.setSpace(space)
        space.setDesignSpecificationOutdoorAir(air)
    # as from a .ddy file, one day in the new and one in the old order; Golden has 81200 Pa
    winter, hot = new_day("Winter", dry=-15, wet=-15), old_day("Summer", dry=33, wet=16)
    days = ddy.parse(winter.replace("97342.", "81200.") + hot.replace("101301.", "81200."))
    assert len(days) == 2 and ddy.add_to_model(osm, model, days) == []
    period = model.getRunPeriod()
    period.setEndMonth(1)
    period.setEndDayOfMonth(3)


def check_results(spec, sql):
    """Every component has all its results."""
    found, topology = results.of_nodes(results.read(str(sql)), spec), analyse(spec)
    gaps = {}
    for n in spec.nodes:
        wanted = set(results.variables(n).values())
        if n.type == "PlantLoop":  # loads that are always 0 are left out
            wanted = {"Supply Temp.", "Return Temp."}
        if n.type == "AirLoopHVAC":
            wanted |= {"Return Air"}
        elif C.types()[n.type].role if n.type in C.types() else "":
            streams = {x or "Outlet" for x in results.outlets(n.type).values()}
            if n.uid in topology.hosts:  # air stays inside the unit
                streams -= {"Air", "Outlet", "Outdoor Air", "Relief Air"}
            if not any(link.target == n.uid and link.input == "demand_water" for link in spec.links):
                streams -= {"Demand Water"}  # cooled by air
            if C.types()[n.type].role in (C.ZONE_EQUIPMENT, C.OUTDOOR_UNIT):  # some have no node of their own
                streams = set()
            wanted |= streams
        rows = found[n.uid].rows if n.uid in found else ()
        if gap := wanted - {r.text for r in rows}:
            gaps[n.uid, n.type] = gap
    assert gaps == {}


def simulate(spec, folder, heated=(), month=1, cooling=25, named=True, warned=()):
    """Build, run three days; returns (severe errors, end use of heating or cooling in GJ, text of the .err file)."""
    weather = next(CLI.parent.parent.rglob("USA_CO_Golden*.epw"), None)
    if weather is None:
        pytest.skip("no weather file next to the OpenStudio Application")
    if named:  # OpenStudio numbers equal names, and the results of the nodes could not be told apart
        spec = replace(spec, nodes=tuple(replace(n, name=n.name or f"Test {n.uid}") for n in spec.nodes))
    model, report = build_model(two_rooms(spec, heated), BuildOptions(hvac_results="Hourly"))
    known = ("no thermostat", "no design days", "without a humidistat", *warned)  # the first two come with `complete`
    assert [w for w in report.warnings if not any(k in w for k in known)] == []
    complete(model, cooling)
    model.getRunPeriod().setBeginMonth(month)
    model.getRunPeriod().setEndMonth(month)
    model.save(openstudio.toPath(str(folder / "in.osm")), True)
    (folder / "in.osw").write_text(json.dumps({"seed_file": "in.osm", "weather_file": str(weather), "steps": []}))
    p = subprocess.run([str(CLI), "run", "-w", "in.osw"], cwd=folder, capture_output=True, timeout=300, check=False)
    err = folder / "run" / "eplusout.err"
    assert err.is_file(), p.stdout.decode("utf-8", "replace")[-2000:]
    text = err.read_text("utf-8", "replace")
    assert "EnergyPlus Completed Successfully" in text, text[-3000:]
    missing = re.search(r"requested but not generated.*?(?=\n   \*\* Warning|\n   \*{5})", text, re.DOTALL)
    assert missing is None, missing.group()
    check_results(spec, folder / "run" / "eplusout.sql")
    table = (folder / "run" / "eplustbl.htm").read_text("utf-8", "replace")
    use = "Heating" if month == 1 else "Cooling"
    row = re.search(rf"<td[^>]*>{use}</td>(.*?)</tr>", table, re.DOTALL).group(1)
    return text.count("** Severe"), sum(map(float, re.findall(r">\s*([\d.]+)<", row))), text


def check(spec, folder, **options):
    """No severe error, and the system really heats in January, or cools in another month."""
    severe, heating, text = simulate(spec, folder, **options)
    assert severe == 0, "\n".join(x for x in text.splitlines() if "Severe" in x or "~~~" in x)
    assert heating > 0.05


@pytest.mark.parametrize("system", ready_made.SYSTEMS, ids=lambda s: str(s.number))
def test_ready_made_systems(system, tmp_path):
    check(ready_made.make(openstudio, system.number, list(ROOMS)), tmp_path)


OUTDOOR_AIR_SYSTEMS = [s for s in ready_made.SYSTEMS if s.number > 10]


@pytest.mark.parametrize("system", OUTDOOR_AIR_SYSTEMS, ids=lambda s: str(s.number))
def test_ready_made_outdoor_air_systems_hold_the_rooms(system, tmp_path):
    """Also on the design days: the VRF outdoor unit stops at -20 °C. The air loop brings only the outdoor air."""
    severe, _, _ = simulate(ready_made.make(openstudio, system.number, list(ROOMS)), tmp_path, month=7)
    assert severe == 0
    query = (
        "select min(Value), max(Value) from ReportData join ReportDataDictionary using (ReportDataDictionaryIndex) "
        "where Name = ? and KeyValue like ?"
    )
    with closing(sqlite3.connect(tmp_path / "run" / "eplusout.sql")) as sql:
        low, high = sql.execute(query, ("Zone Mean Air Temperature", "ROOM _")).fetchone()
        flow = sql.execute(query, ("System Node Mass Flow Rate", "TEST FAN OUTLET")).fetchone()
    assert low > 20.5 and high < 25.5
    needed = 2 * 30 * 0.0005  # m³/s, of the rooms in `complete`
    assert flow == pytest.approx((needed * 0.97, needed * 0.97), rel=0.05)  # density in Golden


def test_setpoint_behind_ground_heat_exchanger(tmp_path):
    """Why the check reports it: with a bypass the water goes around the ground heat exchanger."""
    spec = ready_made.make(openstudio, 14, list(ROOMS))
    more = {"inside": SETPOINT, "mix": "Mixer", "pipe": "PipeAdiabatic"}
    links = [x for x in spec.links if "ground_setpoint" not in (x.source, x.target)]
    chain = ("bore_field", "inside", "mix", "ground_setpoint")
    links += [LinkSpec(a, "water", b, "water") for a, b in pairwise(chain)]
    links += [LinkSpec("ground_pump", "water", "pipe", "water"), LinkSpec("pipe", "water", "mix", "water", 1)]
    links.append(LinkSpec("ground_setpoint", "water", "ground", "supply"))
    spec = replace(spec, nodes=(*spec.nodes, *(NodeSpec(*x) for x in more.items())), links=tuple(links))
    assert [i.code for i in analyse(spec).issues] == ["SETPOINT_BEHIND_GROUND"]
    with pytest.raises(AssertionError, match="too hot"):
        simulate(spec, tmp_path, warned=("put it behind the mixer",))


def test_baseboards(tmp_path):
    check(build({**HEATING}, *HEATING_CHAINS, "pump > mix", zones={"rooms": ROOMS}), tmp_path)


def test_vav_with_reheat_and_chilled_water(tmp_path):
    types = {"cool": "CoilCoolingWater", "reheat": "CoilHeatingWater", "hw": "PlantLoop", "cw": "PlantLoop"}
    types |= {"p1": "PumpVariableSpeed", "p2": "PumpConstantSpeed", "b": "BoilerHotWater", "ch": "ChillerElectricEIR"}
    types |= {"s1": SETPOINT, "s2": SETPOINT, "hx": "HeatExchangerAirToAirSensibleAndLatent"}
    spec = vav(
        "p1 > b > s1 > hw.supply",
        "reheat.water > hw.demand",
        "p2.water > ch.supply_water",
        "ch.supply_water > s2.water",
        "s2.water > cw.supply",
        "cool.water > cw.demand",
        "hx.outdoor_air > oa.outdoor_air",
        "hx.relief_air > oa.relief_air",
        types=types,
        fields={
            "cw": {
                "SizingPlant.loopType": "Cooling",
                "SizingPlant.designLoopExitTemperature": 7.0,
                "SizingPlant.loopDesignTemperatureDifference": 6.0,
            }
        },
    )
    check(spec, tmp_path)


def test_fan_coils_with_outdoor_air_loop_and_tower(tmp_path):
    types = {
        "air": "AirLoopHVAC", "oa": "AirLoopHVACOutdoorAirSystem", "pre": "CoilHeatingElectric",
        "fan": "FanConstantVolume", "s0": SETPOINT, "cav": "AirTerminalSingleDuctConstantVolumeNoReheat",
        "hw": "PlantLoop", "p1": "PumpVariableSpeed", "b": "BoilerHotWater", "s1": SETPOINT,
        "cw": "PlantLoop", "p2": "PumpConstantSpeed", "ch": "ChillerElectricEIR", "s2": SETPOINT,
        "tw": "PlantLoop", "p3": "PumpConstantSpeed", "tower": "CoolingTowerSingleSpeed", "s3": SETPOINT,
        "fc": "ZoneHVACFourPipeFanCoil", "cool": "CoilCoolingWater", "heat": "CoilHeatingWater",
        "rooms": THERMAL_ZONES,
    }  # fmt: skip
    size = lambda kind, exit_, delta: {
        "SizingPlant.loopType": kind,
        "SizingPlant.designLoopExitTemperature": exit_,
        "SizingPlant.loopDesignTemperatureDifference": delta,
    }
    spec = build(
        types,
        "oa > pre > fan > s0 > air.supply",
        "cav > air.demand",
        "rooms > cav",
        "p1 > b > s1 > hw.supply",
        "p2.water > ch.supply_water",
        "ch.supply_water > s2.water",
        "s2.water > cw.supply",
        "ch.demand_water > tw.demand",
        "p3 > tower > s3 > tw.supply",
        "cool.part > fc.coolingCoil",
        "heat.part > fc.heatingCoil",
        "cool.water > cw.demand",
        "heat.water > hw.demand",
        "rooms > fc",
        zones={"rooms": ROOMS},
        fields={"cw": size("Cooling", 7.0, 6.0), "tw": size("Condenser", 29.0, 5.0)},
    )
    check(spec, tmp_path)


def test_heat_pumps_in_the_zones(tmp_path):
    """A loop of water source heat pumps with a boiler and an evaporative cooler, held between two setpoints."""
    spec = build(
        {
            "loop": "PlantLoop", "pumps": "HeaderedPumpsVariableSpeed", "b": "BoilerHotWater",
            "cooler": "EvaporativeFluidCoolerSingleSpeed", "sp": "SetpointManagerScheduledDualSetpoint",
            "hp": "ZoneHVACWaterToAirHeatPump", "cool": "CoilCoolingWaterToAirHeatPumpEquationFit",
            "heat": "CoilHeatingWaterToAirHeatPumpEquationFit", "rooms": THERMAL_ZONES,
        },
        "pumps > cooler > b > sp.water > loop.supply",
        "cool.water > loop.demand",
        "heat.water > loop.demand",
        "cool.part > hp.coolingCoil",
        "heat.part > hp.heatingCoil",
        "rooms > hp",
        zones={"rooms": ROOMS},
        fields={
            "loop": loop_size("Condenser", 30.0, 5.0),
            "sp": {"highSetpointSchedule": "High", "lowSetpointSchedule": "Low"},
        },
    )  # fmt: skip
    check(spec, tmp_path)


def test_water_use_and_radiant_equipment(tmp_path):
    spec = build(
        {
            "tap": "PlantLoop", "p1": "PumpConstantSpeed", "heater": "WaterHeaterMixed", "s1": SETPOINT,
            "use": "WaterUseConnections", "hot": "PlantLoop", "p2": "PumpVariableSpeed",
            "hp": "HeatPumpPlantLoopEIRHeating", "s2": SETPOINT, "base": "ZoneHVACBaseboardRadiantConvectiveWater",
            "coil": "CoilHeatingWaterBaseboardRadiant", "cold": "PlantLoop", "p3": "PumpVariableSpeed",
            "chp": "HeatPumpPlantLoopEIRCooling", "s3": SETPOINT, "panel": "ZoneHVACCoolingPanelRadiantConvectiveWater",
            "pcoil": "CoilCoolingWaterPanelRadiant", "fan": "FanZoneExhaust", "vent": "ZoneVentilationDesignFlowRate",
            "rooms": THERMAL_ZONES,
        },
        "p1.water > heater.supply_water > s1.water > tap.supply",
        "use > tap.demand",
        "p2.water > hp.supply_water > s2.water > hot.supply",
        "coil.water > hot.demand",
        "coil.part > base.heatingCoil",
        "p3.water > chp.supply_water > s3.water > cold.supply",
        "pcoil.water > cold.demand",
        "pcoil.part > panel.coolingCoil",
        *(f"rooms > {x}" for x in ("base", "panel", "fan", "vent")),
        zones={"rooms": ROOMS},
        fields={
            "tap": loop_size("Heating", 55.0, 5.0),
            "hot": loop_size("Heating", 45.0, 5.0),
            "cold": loop_size("Cooling", 15.0, 3.0),
            "use": {
                "WaterUseEquipmentDefinition.peakFlowRate": 0.0001,
                "WaterUseEquipmentDefinition.targetTemperatureSchedule": "Forty",
                "WaterUseEquipment.flowRateFractionSchedule": "Tap",
            },
            "panel": {},
            "pcoil": {"coolingControlTemperatureSchedule": "High"},
            "fan": {"maximumFlowRate": 0.01},
            "vent": {"airChangesperHour": 0.2},
        },
    )  # fmt: skip
    severe, _heating, text = simulate(spec, tmp_path)
    assert severe == 0, text[:3000]
    table = (tmp_path / "run" / "eplustbl.htm").read_text("utf-8", "replace")
    row = re.search(r"<td[^>]*>Water Systems</td>(.*?)</tr>", table, re.DOTALL).group(1)
    assert sum(map(float, re.findall(r">\s*([\d.]+)<", row))) > 0.05


def test_air_side_components(tmp_path):
    """Mixed air setpoints between the components, evaporative cooling, humidifier and a fan with all options."""
    spec = build(
        {
            "air": "AirLoopHVAC", "oa": "AirLoopHVACOutdoorAirSystem", "ev": "EvaporativeCoolerDirectResearchSpecial",
            "in": "EvaporativeCoolerIndirectResearchSpecial", "m1": "SetpointManagerMixedAir",
            "m2": "SetpointManagerMixedAir", "cool": "CoilCoolingDXSingleSpeed", "m3": "SetpointManagerMixedAir",
            "hum": "HumidifierSteamElectric", "wet": SETPOINT, "fan": "FanSystemModel", "sp": "SetpointManagerWarmest",
            "cv": "AirTerminalSingleDuctConstantVolumeReheat", "coil": "CoilHeatingElectric", "rooms": THERMAL_ZONES,
        },
        "oa > in > m1 > ev > m2 > cool > m3 > hum > wet.air > fan.air > sp > air.supply",
        "cv > air.demand",
        "coil.part > cv.reheatCoil",
        "rooms > cv",
        zones={"rooms": ROOMS},
        fields={"wet": {"controlVariable": "MinimumHumidityRatio", "schedule": "Moist"}},
    )  # fmt: skip
    check(spec, tmp_path)


def test_plant_side_components(tmp_path):
    """Ground heat exchanger, water to water heat pump, and a heat exchanger to the loop of the chilled beams."""
    spec = build(
        {
            "ground": "PlantLoop", "p1": "PumpConstantSpeed", "ghx": "GroundHeatExchangerVertical",
            "s1": "SetpointManagerFollowGroundTemperature", "hot": "PlantLoop", "p2": "PumpConstantSpeed",
            "hp": "HeatPumpWaterToWaterEquationFitHeating", "s2": SETPOINT, "heat": "CoilHeatingWater",
            "uh": "ZoneHVACUnitHeater", "cold": "PlantLoop", "p3": "PumpVariableSpeed", "ch": "ChillerElectricEIR",
            "s3": SETPOINT, "beamloop": "PlantLoop", "p4": "PumpVariableSpeed", "hx": "HeatExchangerFluidToFluid",
            "s4": SETPOINT, "tower": "CoolingTowerVariableSpeed", "cw": "PlantLoop", "p5": "PumpConstantSpeed",
            "s5": "SetpointManagerFollowOutdoorAirTemperature", "air": "AirLoopHVAC",
            "oa": "AirLoopHVACOutdoorAirSystem", "dx": "CoilCoolingDXTwoSpeed", "fan": "FanConstantVolume",
            "s6": SETPOINT, "beam": "AirTerminalSingleDuctConstantVolumeCooledBeam", "bc": "CoilCoolingCooledBeam",
            "rooms": THERMAL_ZONES,
        },
        "p1 > ghx > s1.water > ground.supply",
        "hp.demand_water > ground.demand",
        "p2.water > hp.supply_water > s2.water > hot.supply",
        "heat.water > hot.demand",
        "heat.part > uh.heatingCoil",
        "p3.water > ch.supply_water > s3.water > cold.supply",
        "ch.demand_water > cw.demand",
        "p5 > tower > s5.water > cw.supply",
        "hx.demand_water > cold.demand",
        "p4.water > hx.supply_water > s4.water > beamloop.supply",
        "bc.water > beamloop.demand",
        "bc.part > beam.coolingCoil",
        "oa > dx > fan > s6.air > air.supply",
        "beam > air.demand",
        "rooms > beam",
        "rooms > uh",
        zones={"rooms": ROOMS},
        fields={
            "ground": loop_size("Condenser", 20.0, 5.0),
            "hot": loop_size("Heating", 45.0, 5.0),
            "cold": loop_size("Cooling", 7.0, 5.0),
            "beamloop": loop_size("Cooling", 15.0, 3.0),
            "cw": loop_size("Condenser", 29.0, 5.0),
        },
    )  # fmt: skip
    check(spec, tmp_path)


AIR = {
    "air": "AirLoopHVAC", "h": "CoilHeatingElectric", "fan": "FanConstantVolume", "sp": SETPOINT,
    "cav": "AirTerminalSingleDuctConstantVolumeNoReheat", "rooms": THERMAL_ZONES,
}  # fmt: skip


@pytest.mark.parametrize("kind", ["Coldest", "SingleZoneCooling", "SingleZoneHeating", "MultiZoneCoolingAverage"])
def test_setpoint_managers(kind, tmp_path):
    chains = ("h.air > fan > sp > air.supply", "cav > air.demand", "rooms > cav")
    check(build({**AIR, "sp": f"SetpointManager{kind}"}, *chains, zones={"rooms": ROOMS}), tmp_path)


def test_other_terminals(tmp_path):
    spec = build(
        {
            **{k: v for k, v in AIR.items() if k != "cav"},
            "v": "AirTerminalSingleDuctVAVHeatAndCoolReheat", "r": "CoilHeatingGas",
            "s": "AirTerminalSingleDuctSeriesPIUReheat", "room2": THERMAL_ZONES,
        },
        "h.air > fan > sp.air > air.supply",
        "v > air.demand",
        "s > air.demand",
        "r.part > v.reheatCoil",
        "rooms > v",
        "room2 > s",
        zones={"rooms": ROOMS[:1], "room2": ROOMS[1:]},
    )  # fmt: skip
    check(spec, tmp_path)


def test_towers_in_parallel_and_gas_humidifier(tmp_path):
    spec = build(
        {
            **AIR, "oa": "AirLoopHVACOutdoorAirSystem", "cc": "CoilCoolingWater", "g": "HumidifierSteamGas",
            "w": SETPOINT, "tw": "PlantLoop", "pp": "HeaderedPumpsConstantSpeed", "t": "CoolingTowerTwoSpeed",
            "fc": "FluidCoolerSingleSpeed", "mix": "Mixer", "s2": "SetpointManagerFollowOutdoorAirTemperature",
            "cw": "PlantLoop", "p3": "PumpConstantSpeed", "ch": "ChillerElectricEIR", "s3": SETPOINT,
        },
        "oa > cc.air > h.air > g > w.air > fan.air > sp.air > air.supply",
        "cav > air.demand",
        "rooms > cav",
        "pp > t > mix > s2.water > tw.supply",
        "pp > fc > mix",
        "ch.demand_water > tw.demand",
        "p3.water > ch.supply_water > s3.water > cw.supply",
        "cc.water > cw.demand",
        zones={"rooms": ROOMS},
        fields={
            "w": {"controlVariable": "MinimumHumidityRatio", "schedule": "Moist"},
            "tw": loop_size("Condenser", 29.0, 5.0),
            "cw": loop_size("Cooling", 7.0, 5.0),
        },
    )  # fmt: skip
    check(spec, tmp_path)


def test_equipment_without_loops(tmp_path):
    spec = build(
        {
            "dry": "ZoneHVACDehumidifierDX", "radiant": "ZoneHVACHighTemperatureRadiant",
            "base": "ZoneHVACBaseboardRadiantConvectiveElectric", "rooms": THERMAL_ZONES,
        },
        *(f"rooms > {x}" for x in ("dry", "radiant", "base")),
        zones={"rooms": ROOMS},
        fields={"radiant": {"heatingSetpointTemperatureSchedule": "Low"}},
    )  # fmt: skip
    check(spec, tmp_path)


def test_curves_change_the_result(tmp_path):
    """A boiler at half its efficiency needs twice the fuel."""
    used = []
    for factor in (1.0, 0.5):
        folder = tmp_path / str(factor)
        folder.mkdir()
        curve = CurveSpec("Part Load", "CurveCubic", {"coefficient1Constant": factor, "coefficient4xPOW3": 0.0})
        values = {"normalizedBoilerEfficiencyCurve": "Part Load"}
        values["efficiencyCurveTemperatureEvaluationVariable"] = "LeavingBoiler"  # else OpenStudio drops the curve
        fields = {"b1": values, "b2": values}
        spec = build(HEATING, *HEATING_CHAINS, zones={"rooms": ROOMS}, fields=fields, curves=(curve,))
        severe, heating, text = simulate(spec, folder)
        assert severe == 0, text[-3000:]
        used.append(heating)
    assert used[1] == pytest.approx(2 * used[0], rel=0.1)


AVAILABILITY = {
    "AvailabilityManagerNightCycle": {"controlType": "CycleOnControlZone"},
    "AvailabilityManagerOptimumStart": {"controlType": "ControlZone", "controlZone": "Room 1"},
    "AvailabilityManagerNightVentilation": {"controlZone": "Room 2", "ventilationTemperatureSchedule": "Low"},
    "AvailabilityManagerScheduled": {},
    "AvailabilityManagerScheduledOn": {},
    "AvailabilityManagerScheduledOff": {"schedule": "Always On Discrete"},
    "AvailabilityManagerHighTemperatureTurnOff": {"temperature": 60.0},
    "AvailabilityManagerHighTemperatureTurnOn": {"sensorNode": "SupplyInlet"},
    "AvailabilityManagerLowTemperatureTurnOff": {"sensorNode": "OutdoorAir", "temperature": -60.0},
    "AvailabilityManagerLowTemperatureTurnOn": {"sensorNode": "OutdoorAir", "temperature": 5.0},
}


def test_availability_of_air_loops(tmp_path):
    """All managers at once, as their order is a priority: none of them may stop EnergyPlus."""
    types = {f"m{i}": t for i, t in enumerate(AVAILABILITY)} | {"z": THERMAL_ZONES}
    fields = {f"m{i}": f for i, f in enumerate(AVAILABILITY.values())}
    chains = [f"m{i} > air.controls" for i in range(len(AVAILABILITY))]
    check(vav(*chains, "z > m0.zones", types=types, zones={"z": ("Room 1",)}, fields=fields), tmp_path)


def heated(folder, types=None, ranges=None, fields=None):
    """Heating energy of the two boilers with controls."""
    folder.mkdir()
    chains = [f"{uid} > loop.controls" for uid in types or ()]
    spec = build(
        {**HEATING, **(types or {})}, *HEATING_CHAINS, *chains, zones={"rooms": ROOMS}, fields=fields, ranges=ranges
    )
    severe, heating, text = simulate(spec, folder)
    assert severe == 0, "\n".join(x for x in text.splitlines() if "Severe" in x or "~~~" in x)
    return heating


def test_availability_of_plants(tmp_path):
    managers = {k: v for k, v in AVAILABILITY.items() if "Temperature" in k or "Scheduled" in k}
    types = {f"m{i}": t for i, t in enumerate(managers)}
    fields = {f"m{i}": f for i, f in enumerate(managers.values())}
    assert heated(tmp_path / "all", types, fields=fields) > 0.05
    off = {"m": {"sensorNode": "OutdoorAir", "temperature": -40.0}}  # off as soon as it is warmer
    assert heated(tmp_path / "off", {"m": "AvailabilityManagerHighTemperatureTurnOff"}, fields=off) == 0


@pytest.mark.parametrize(
    "kind", ["HeatingLoad", "OutdoorDryBulb", "OutdoorWetBulb", "OutdoorDewpoint", "OutdoorRelativeHumidity"]
)
def test_operation_schemes(kind, tmp_path):
    """The inefficient boiler runs only in the upper range, or in the lower one: that shows in the fuel."""
    fields = {"b1": {"nominalThermalEfficiency": 0.9}, "b2": {"nominalThermalEfficiency": 0.3}}
    types = {"s": f"PlantEquipmentOperation{kind}"}
    middle = {"HeatingLoad": 1e6, "OutdoorRelativeHumidity": 99.9}.get(kind, 50)
    good = heated(tmp_path / "a", types, {"s": [(middle, ["b1"]), (None, ["b2"])]}, fields)
    bad = heated(tmp_path / "b", types, {"s": [(middle, ["b2"]), (None, ["b1"])]}, fields)
    assert bad > 2 * good > 0.1


def test_nothing_runs_in_an_empty_range(tmp_path):
    types = {"s": "PlantEquipmentOperationOutdoorDryBulb"}
    assert heated(tmp_path / "a", types, {"s": [(-60, ["b1", "b2"]), (None, [])]}) == 0


def test_operation_by_cooling_load(tmp_path):
    types = {"cool": "CoilCoolingWater", "cw": "PlantLoop", "p": "PumpVariableSpeed", "s2": SETPOINT, "mix": "Mixer"}
    types |= {"c1": "ChillerElectricEIR", "c2": "ChillerElectricEIR", "s": "PlantEquipmentOperationCoolingLoad"}
    chains = ("p.water > c1.supply_water > mix.water > s2.water > cw.supply", "p.water > c2.supply_water > mix.water")
    spec = vav(
        *chains,
        "cool.water > cw.demand",
        "s > cw.controls",
        types=types,
        fields={"cw": loop_size("Cooling", 7.0, 6.0)},
    )
    ranges = (RangeSpec(3000.0, ("c1",)), RangeSpec(None, ("c1", "c2")))
    nodes = tuple(replace(n, ranges=ranges) if n.uid == "s" else n for n in spec.nodes)
    check(replace(spec, nodes=nodes), tmp_path)


ALWAYS = {"supplyAirFanOperatingModeSchedule": "Always On Discrete"}
WATER_UNIT = {**UNIT_PARTS, "heatingCoil": "CoilHeatingWater"}
DX_HEAT = {**UNIT_PARTS, "heatingCoil": "CoilHeatingDXSingleSpeed"}
GROUND_WATER = {
    "loop": "PlantLoop",
    "p": "PumpVariableSpeed",
    "cold": "DistrictCooling",
    "warm": "DistrictHeatingWater",
    "m": "SetpointManagerScheduledDualSetpoint",
}
UNITS = {
    "cycling": unitary(),
    "continuous": unitary(fields={"u": ALWAYS}),
    "variable": unitary(
        UNIT, {**UNIT_PARTS, "supplyFan": "FanVariableVolume"}, fields={"u": {**ALWAYS, "controlType": "SingleZoneVAV"}}
    ),
    "setpoint": unitary(
        types={"m": "SetpointManagerSingleZoneReheat"},
        fields={"u": {**ALWAYS, "controlType": "SetPoint"}},
        end=("m",),
    ),
    "own fan": unitary(
        UNIT, {"heatingCoil": "CoilHeatingGas"}, types={"f": "FanConstantVolume"}, fields={"u": ALWAYS}, end=("f",)
    ),
    "two zones": unitary(zones=ROOMS, fields={"u": {"controllingZoneorThermostatLocation": "Room 1"}}),
    "water": unitary(UNIT, WATER_UNIT, *hot_water("heatingCoil"), types=HOT_WATER, fields={"air": FULL_FLOW}),
    "supplemental": unitary(
        UNIT,
        {**DX_HEAT, "supplementalHeatingCoil": "CoilHeatingWater", "coolingCoil": "CoilCoolingDXTwoSpeed"},
        *hot_water("supplementalHeatingCoil"),
        types=HOT_WATER,
        fields={"air": FULL_FLOW, "u": ALWAYS},
    ),
    "water source": unitary(
        UNIT,
        {
            "supplyFan": "FanOnOff",
            "coolingCoil": "CoilCoolingWaterToAirHeatPumpEquationFit",
            "heatingCoil": "CoilHeatingWaterToAirHeatPumpEquationFit",
            "supplementalHeatingCoil": "CoilHeatingElectric",
        },
        "p > cold > warm > m > loop.supply",
        "coolingCoil.water > loop.demand",
        "heatingCoil.water > loop.demand",
        types=GROUND_WATER,
        fields={
            "loop": loop_size("Cooling", 25.0, 5.0),
            "m": {"highSetpointSchedule": "High", "lowSetpointSchedule": "Low"},
        },
    ),
    "heat pump": unitary(UNIT_HEAT_PUMP, {}),
    "bypass": unitary(UNIT_BYPASS, {}, zones=ROOMS, outdoor=False),
}


@pytest.mark.parametrize("name", UNITS)
def test_unitary_systems(name, tmp_path):
    check(UNITS[name], tmp_path)


CONDENSER = {
    "loop": loop_size("Cooling", 25.0, 5.0),
    "m": {"highSetpointSchedule": "High", "lowSetpointSchedule": "Low"},
}
CYCLING = {"i": {"supplyAirFanOperatingModeSchedule": "Always Off Discrete"}}
NO_OUTDOOR_AIR = {
    f"outdoorAirFlowRate{x}": 0.0
    for x in ("DuringCoolingOperation", "DuringHeatingOperation", "WhenNoCoolingorHeatingisNeeded")
}
VRF = {
    "plain": vrf(),
    "cycling fan": vrf(fields=CYCLING),
    "system fan": vrf(parts={"supplyAirFan": "FanSystemModel"}, fields=CYCLING),
    "heat recovery": vrf(fields={"o": {"heatPumpWasteHeatRecovery": True}, "i": NO_OUTDOOR_AIR}),
    "evaporative": vrf(fields={"o": {"condenserType": "EvaporativelyCooled"}}),
    "water": vrf(*CONDENSER_CHAINS, types=CONDENSER_LOOP, fields=CONDENSER),
    "gas": vrf(parts={"supplementalHeatingCoil": "CoilHeatingGas"}),
    "master zone": vrf(
        fields={
            "o": {
                "masterThermostatPriorityControlType": "MasterThermostatPriority",
                "zoneforMasterThermostatLocation": "Room 1",
            },
            "i": {"supplyAirFanPlacement": "BlowThrough"},
        }
    ),
    "reverse cycle": replace(
        vrf(
            fields={
                "o": {
                    "defrostStrategy": "ReverseCycle",
                    "defrostEnergyInputRatioModifierFunctionofTemperatureCurve": "Defrost",
                }
            }
        ),
        curves=(CurveSpec("Defrost", "CurveBiquadratic", {"coefficient1Constant": 1.0}),),
    ),
}


@pytest.mark.parametrize("name", VRF)
def test_vrf(name, tmp_path):
    check(VRF[name], tmp_path)


FLOOR, CEILING = ("Floor",), ("RoofCeiling",)
HEATING_COIL, COOLING_COIL = ("heatingCoil",), ("coolingCoil",)
FIXED_PUMP = {"ratedFlowRate": 0.0003, "ratedPowerConsumption": 80.0, "hydronicTubingLength": 150.0}
RADIANT_SYSTEMS = {  # name -> specification, surfaces with a heat source, month
    "variable flow": (radiant(), FLOOR, 1),
    "variable flow, only heating": (radiant(slots=HEATING_COIL), FLOOR, 1),
    "variable flow, cooling ceiling": (
        radiant(
            slots=COOLING_COIL,
            fields={
                "r": {"radiantSurfaceType": "Ceilings"},
                "coolingCoil": {"coolingControlTemperatureSchedule": "Low"},
            },
        ),
        CEILING,
        7,
    ),
    "variable flow, all surfaces": (
        radiant(fields={"r": {"radiantSurfaceType": "AllSurfaces", "setpointControlType": "ZeroFlowPower"}}),
        ("Floor", "RoofCeiling", "Wall"),
        1,
    ),
    "constant flow": (radiant(RADIANT_CONST), FLOOR, 1),
    "constant flow, only heating": (radiant(RADIANT_CONST, HEATING_COIL, {"r": FIXED_PUMP}), FLOOR, 1),
    "constant flow, only cooling": (radiant(RADIANT_CONST, COOLING_COIL), FLOOR, 7),
    "electric": (
        radiant(RADIANT_ELECTRIC, fields={"r": {"temperatureControlType": "OperativeTemperature"}}),
        FLOOR,
        1,
    ),
}


@pytest.mark.parametrize("name", RADIANT_SYSTEMS)
def test_radiant_systems(name, tmp_path):
    spec, heated, month = RADIANT_SYSTEMS[name]
    check(spec, tmp_path, heated=heated, month=month)


CONSTANT_FAN = {"fan": "FanConstantVolume"}
WATER_COILS = {"cool": "CoilCoolingWater", "heat": "CoilHeatingWater", "cw": "PlantLoop", "p2": "PumpVariableSpeed"}
WATER_COILS |= {"chiller": "DistrictCooling", "s3": SETPOINT, **{f"h{k}": v for k, v in HOT_WATER.items()}}
AIR_SYSTEMS = {
    "plenums": plenums(),
    "return plenum": plenums(front=False),
    "supply plenum": plenums(back=False, types={"vav": "AirTerminalSingleDuctConstantVolumeReheat"} | CONSTANT_FAN),
    "two ducts": dual(),
    "two ducts, constant volume": dual(DUAL_CONSTANT, types=CONSTANT_FAN),
    "two ducts, two fans": dual(**EACH_FAN),
    "two ducts, two fans first": dual(shared=("oa",), hot=("fan1", "heat", "s1"), cold=("fan2", "cool", "s2")),
    "two ducts, preheat and economizer": dual(
        shared=("oa", "pre", "fan"),
        types={"pre": "CoilHeatingElectric"},
        fields={"oa": {"ControllerOutdoorAir.economizerControlType": "DifferentialDryBulb"}},
    ),
    "two ducts, water": dual(
        DUAL_VAV,
        ("oa", "fan"),
        ("heat.air", "s1.air"),
        ("cool.air", "s2.air"),
        "hpump > hboiler > hsp > hhot.supply",
        "heat.water > hhot.demand",
        "p2 > chiller > s3 > cw.supply",
        "cool.water > cw.demand",
        types=WATER_COILS,
        fields={"cw": loop_size("Cooling", 7.0, 5.0), "hhot": loop_size("Heating", 80.0, 11.0)},
    ),
    "outdoor air duct": dual(
        DUAL_OUTDOOR,
        ("oa",),
        ("pre", "fan1", "s1"),
        ("cool", "fan2", "s2"),
        types={"pre": "CoilHeatingGas"},
        fields={"air": {}},
    ),
}


@pytest.mark.parametrize("name", AIR_SYSTEMS)
def test_plenums_and_two_ducts(name, tmp_path):
    check(AIR_SYSTEMS[name], tmp_path)


def test_two_ducts_cool_in_summer(tmp_path):
    severe, cooling, _text = simulate(dual(**EACH_FAN), tmp_path, month=7)
    assert severe == 0 and cooling > 0.02  # little: the rooms have gains on the design day only


LIMITS = f"{VENTILATOR}Controller"
VENTILATORS = {  # name -> specification with a heating system, or a cooling one in July, month
    "energy recovery": (ventilator(), 1),
    "energy recovery, fans and wheel": (
        ventilator(
            parts=VENTILATOR_PARTS,
            fields={"heatExchanger": {"heatExchangerType": "Rotary", "frostControlType": "ExhaustOnly"}},
        ),
        1,
    ),
    "energy recovery, economizer": (
        ventilator(
            fields={
                "u": {
                    "supplyAirFlowRate": 0.03,
                    "exhaustAirFlowRate": 0.03,
                    f"{LIMITS}.temperatureHighLimit": 22.0,
                    f"{LIMITS}.temperatureLowLimit": 12.0,
                }
            }
        ),
        7,
    ),
    "unit ventilator, water": (
        ventilator(UNIT_VENTILATOR, VENTILATOR_COILS, water=("coolingCoil", "heatingCoil")),
        1,
    ),
    "unit ventilator, cooling": (
        ventilator(
            UNIT_VENTILATOR,
            {"coolingCoil": "CoilCoolingWater"},
            water=("coolingCoil",),
            fields={"u": {"outdoorAirControlType": "FixedAmount"}},
        ),
        7,
    ),
    "unit ventilator, gas": (
        ventilator(UNIT_VENTILATOR, {"heatingCoil": "CoilHeatingGas", "supplyAirFan": "FanOnOff"}),
        1,
    ),
    "unit ventilator, electric": (
        ventilator(
            UNIT_VENTILATOR,
            {"heatingCoil": "CoilHeatingElectric", "supplyAirFan": "FanSystemModel"},
            fields={
                "u": {
                    "outdoorAirControlType": "FixedTemperature",
                    "maximumOutdoorAirFractionorTemperatureSchedule": "Low",
                }
            },
        ),
        1,
    ),
    "unit ventilator, only air": (ventilator(UNIT_VENTILATOR, {"supplyAirFan": "FanVariableVolume"}), 1),
}
ONLY_AIR = [name for name in VENTILATORS if name.startswith("energy") or name.endswith("air")]


@pytest.mark.parametrize("name", VENTILATORS)
def test_ventilators(name, tmp_path):
    spec, month = VENTILATORS[name]
    if name in ONLY_AIR:  # something has to heat besides
        heater = NodeSpec("heater", "ZoneHVACBaseboardConvectiveElectric")
        links = (*spec.links, LinkSpec("rooms", "zones", "heater", "zones"))
        spec = replace(spec, nodes=(*spec.nodes, heater), links=links)
    severe, used, text = simulate(spec, tmp_path, month=month, cooling=22)  # the rooms stay below 25 °C
    assert severe == 0, "\n".join(x for x in text.splitlines() if "Severe" in x or "~~~" in x)
    assert used > (0.02 if month == 7 else 0.05) or (name in ONLY_AIR and month == 7)


@requires_bpy
def test_results_come_back_to_the_nodes(clean_scene, tmp_path):
    """From the node tree to its results, with two boilers nobody named."""
    from zonal.blender.hvac import results as H
    from zonal.blender.hvac.snapshot import named_tree, write_tree

    clean_scene.ops.scene.zonal_hvac_new()
    scene = clean_scene.context.scene
    tree = scene.zonal.hvac_tree
    write_tree(build(HEATING, *HEATING_CHAINS, zones={"rooms": ROOMS}), tree)
    severe, _heating, _text = simulate(named_tree(tree), tmp_path, named=False)
    assert severe == 0
    scene.zonal_results.sql_path = str(tmp_path / "run" / "eplusout.sql")
    results = H.load(scene.zonal_results.sql_path)
    assert len(results.times) == 72 and set(results.hours.tolist()) == {1.0}
    nodes = {n.uid: n for n in tree.nodes}

    def total(uid, text):
        """Sum of all hours and copies."""
        row = next(r for r in H.of_node(scene, nodes[uid]).rows if r.text == text)
        return float(sum(v.sum() for v in row.values.values()))

    boilers = [total(uid, "Heating") for uid in ("b1", "b2")]
    assert boilers[0] > 0 and boilers[1] == 0  # the first one is large enough
    assert sum(boilers) == pytest.approx(total("loop", "Heating"), rel=0.02)
    assert sum(boilers) == pytest.approx(total("base", "Heating"), rel=0.1)
    assert H.of_node(scene, nodes["base"]).sizes.keys() == set(ROOMS)
