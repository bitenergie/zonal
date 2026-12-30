"""Systems built from HVAC specifications run in EnergyPlus (OpenStudio Application needed)."""

import json
import re
import subprocess

import pytest

from hvac_factory import HEATING, HEATING_CHAINS, build, vav
from test_ddy import new_day, old_day
from test_measures_core import CLI, needs_cli

openstudio = pytest.importorskip("openstudio")

from zonal.core.hvac import ready_made
from zonal.core.hvac.sockets import THERMAL_ZONES
from zonal.core.hvac.spec import dumps
from zonal.core.osm import ddy
from zonal.core.osm.gltf_reader import Face, GltfScene
from zonal.core.osm.osm_builder import build_model

pytestmark = [pytest.mark.slow, needs_cli]
ROOMS = ("Room 1", "Room 2")
SETPOINT = "SetpointManagerScheduled"


def two_rooms(spec):
    """Two rooms of 6 x 5 x 3 m, side by side, with the systems."""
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
            faces.append(Face(f"{kind} {i}", polygon, extras, node_name=f"{kind} {i}"))
    return GltfScene(faces, {"zonalHvac": dumps(spec)})


def complete(model):
    """What a simulation needs besides the systems: constructions, thermostats, outdoor air, design days, dates."""
    osm = openstudio.model
    schedule = lambda value: osm.ScheduleRuleset(model, float(value))
    wall = osm.Construction(model)
    wall.setLayers(osm.MaterialVector([osm.MasslessOpaqueMaterial(model, "Rough", 2.0)]))
    concrete = osm.Construction(model)
    concrete.setLayers(osm.MaterialVector([osm.StandardOpaqueMaterial(model, "Rough", 0.2, 1.7, 2300, 900)]))
    for s in model.getSurfaces():
        s.setConstruction(concrete if s.surfaceType() == "Floor" else wall)
    for zone in model.getThermalZones():
        thermostat = osm.ThermostatSetpointDualSetpoint(model)
        thermostat.setHeatingSetpointTemperatureSchedule(schedule(21))
        thermostat.setCoolingSetpointTemperatureSchedule(schedule(25))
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


def simulate(spec, folder):
    """Build, run three days; returns (severe errors, end use of heating in GJ, text of the .err file)."""
    weather = next(CLI.parent.parent.rglob("USA_CO_Golden*.epw"), None)
    if weather is None:
        pytest.skip("no weather file next to the OpenStudio Application")
    model, report = build_model(two_rooms(spec))
    known = ("no thermostat", "no design days")  # `complete` adds them afterwards
    assert [w for w in report.warnings if not any(k in w for k in known)] == []
    complete(model)
    model.save(openstudio.toPath(str(folder / "in.osm")), True)
    (folder / "in.osw").write_text(json.dumps({"seed_file": "in.osm", "weather_file": str(weather), "steps": []}))
    p = subprocess.run([str(CLI), "run", "-w", "in.osw"], cwd=folder, capture_output=True, timeout=300, check=False)
    err = folder / "run" / "eplusout.err"
    assert err.is_file(), p.stdout.decode("utf-8", "replace")[-2000:]
    text = err.read_text("utf-8", "replace")
    assert "EnergyPlus Completed Successfully" in text, text[-3000:]
    table = (folder / "run" / "eplustbl.htm").read_text("utf-8", "replace")
    row = re.search(r"<td[^>]*>Heating</td>(.*?)</tr>", table, re.DOTALL).group(1)
    return text.count("** Severe"), sum(map(float, re.findall(r">\s*([\d.]+)<", row))), text


def check(spec, folder):
    """No severe error, and the system really heats in January."""
    severe, heating, text = simulate(spec, folder)
    assert severe == 0, "\n".join(x for x in text.splitlines() if "Severe" in x or "~~~" in x)
    assert heating > 0.05


@pytest.mark.parametrize("system", ready_made.SYSTEMS, ids=lambda s: str(s.number))
def test_ready_made_systems(system, tmp_path):
    check(ready_made.make(openstudio, system.number, list(ROOMS)), tmp_path)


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
