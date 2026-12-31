"""Loops found in HVAC specifications, and one case for every issue code."""

import random
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from hvac_factory import (
    CONDENSER_CHAINS,
    CONDENSER_LOOP,
    DUAL_OUTDOOR,
    DUAL_VAV,
    EACH_FAN,
    FULL_FLOW,
    HEATING,
    HEATING_CHAINS,
    HOT_WATER,
    RADIANT,
    RADIANT_CONST,
    RADIANT_ELECTRIC,
    UNIT,
    UNIT_BYPASS,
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
    heating,
    hot_water,
    plenums,
    radiant,
    unitary,
    vav,
    ventilator,
    vrf,
)
from zonal.core.hvac import topology
from zonal.core.hvac.sockets import THERMAL_ZONES
from zonal.core.hvac.spec import CurveSpec, HvacSpec, LinkSpec, NodeSpec
from zonal.core.hvac.topology import Facts, Side, Streams, analyse

PLANT = {"loop": "PlantLoop", "pump": "PumpConstantSpeed", "b1": "BoilerHotWater", "b2": "BoilerHotWater"}
PLANT |= {"pipe": "PipeAdiabatic", "mix": "Mixer", "sp": "SetpointManagerScheduled"}


def supply(*chains, **types):
    """Supply side of a plant loop drawn with `chains`, and the codes of its issues that concern the shape."""
    names = " ".join(chains).replace(".", " ").split()
    used = {k: v for k, v in {**PLANT, **types}.items() if k in names}
    t = analyse(build(used, *chains))
    return t.loops[0].supply, {i.code for i in t.issues} - {"NO_DEMAND", "NO_SETPOINT", "NO_PUMP"}


def codes(spec, facts=None):
    return [i.code for i in analyse(spec, facts).issues]


def the(spec, code, facts=None):
    """The only issue with this code."""
    (issue,) = [i for i in analyse(spec, facts).issues if i.code == code]
    return issue


# --- shape of a side


def test_heating_system():
    t = analyse(heating(), Facts(frozenset({"Room 1", "Room 2"}), design_days=True))
    assert t.issues == []
    (loop,) = t.loops
    assert loop.supply == Side(("pump",), (("b1",), ("b2",)), ("sp",))
    assert loop.demand == Side((), (("coil",),), ())
    assert t.parts == {"base": {"heatingCoil": "coil"}} and t.hosts == {"coil": "base"}
    assert t.served_zones("coil") == t.served_zones("base") == ("Room 1", "Room 2")
    assert t.served_zones("pump") == ()


def test_series():
    assert supply("pump > b1 > b2 > sp > loop.supply") == (Side(("pump",), (("b1", "b2"),), ("sp",)), set())


def test_parallel_into_the_loop_without_mixer():
    side, issues = supply("pump > b1 > loop.supply", "pump > b2 > loop.supply")
    assert side == Side(("pump",), (("b1",), ("b2",)), ()) and not issues


def test_branch_pumps():
    side, issues = supply("p1 > b1 > mix > sp > loop.supply", "p2 > b2 > mix", p1=PLANT["pump"], p2=PLANT["pump"])
    assert side == Side((), (("p1", "b1"), ("p2", "b2")), ("sp",)) and not issues


def test_bypass_as_pipe_and_as_plain_link():
    side, issues = supply("pump > b1 > mix > loop.supply", "pump > pipe > mix", "pump > mix")
    assert side.branches == (("b1",), ("pipe",), ()) and side.before == ("pump",) and not issues


def test_mixer_with_a_single_branch():
    assert supply("pump > b1 > mix > sp > loop.supply") == (Side(("pump",), (("b1",),), ("sp",)), set())


def test_two_components_before_the_splitter():
    side, issues = supply("pump > pipe > b1 > loop.supply", "pipe > b2 > loop.supply")
    assert side == Side(("pump", "pipe"), (("b1",), ("b2",)), ()) and not issues


def test_branches_follow_the_order_of_the_links_not_of_the_list():
    spec = heating()
    for seed in range(5):
        links = list(spec.links)
        random.Random(seed).shuffle(links)
        assert analyse(HvacSpec(spec.nodes, tuple(links))).loops[0].supply.branches == (("b1",), ("b2",))


def test_chiller_on_two_loops():
    types = {"chw": "PlantLoop", "cw": "PlantLoop", "ch": "ChillerElectricEIR", "tower": "CoolingTowerSingleSpeed"}
    types |= {"p1": "PumpConstantSpeed", "p2": "PumpConstantSpeed", "s1": PLANT["sp"], "s2": PLANT["sp"]}
    spec = build(
        types,
        "p1.water > ch.supply_water",
        "ch.supply_water > s1.water",
        "s1.water > chw.supply",
        "ch.demand_water > cw.demand",
        "p2 > tower > s2 > cw.supply",
    )
    t = analyse(spec)
    chw, cw = t.loops
    assert chw.supply == Side(("p1",), (("ch",),), ("s1",)) and cw.demand.branches == (("ch",),)
    # nothing uses the chilled water, and both loops are still sized as heating loops
    assert [i.code for i in t.issues] == ["WRONG_LOOP_TYPE", "NO_DEMAND", "WRONG_LOOP_TYPE"]


def test_air_loop():
    t = analyse(vav())
    assert t.issues == []
    (loop,) = t.loops
    assert loop.supply.branches == (("oa", "cool", "fan", "sp"),) and loop.demand.branches == (("vav",),)
    assert t.outdoor == {"oa": Streams()}


def test_outdoor_streams_run_with_the_air():
    types = {
        "hx": "HeatExchangerAirToAirSensibleAndLatent",
        "pre": "CoilHeatingElectric",
        "exhaust": "FanConstantVolume",
    }
    spec = vav(
        "hx.outdoor_air > pre.air",
        "pre.air > oa.outdoor_air",
        "exhaust.air > hx.relief_air",
        "hx.relief_air > oa.relief_air",
        types=types,
    )
    t = analyse(spec)
    assert t.outdoor["oa"] == Streams(("hx", "pre"), ("hx", "exhaust")) and t.issues == []


def test_plant_loops_come_first():
    types = {"reheat": "CoilHeatingWater", "loop": "PlantLoop"}
    t = analyse(vav("reheat.water > loop.demand", types=types))
    assert [x.uid for x in t.loops] == ["loop", "air"]
    assert t.loops[0].demand.branches == (("reheat",),) and t.served_zones("reheat") == ("Room 1", "Room 2")


# --- issues


def test_unknown_type():
    spec = heating()
    nodes = tuple(NodeSpec(n.uid, "Future") if n.uid == "b2" else n for n in spec.nodes)
    issue = the(HvacSpec(nodes, spec.links), "UNKNOWN_TYPE")
    assert issue.uids == ("b2",) and issue.values == {"type": "Future"}


@pytest.mark.parametrize(
    "link",
    [
        LinkSpec("b1", "steam", "loop", "supply", 9),
        LinkSpec("b1", "water", "loop", "steam", 9),
        LinkSpec("nobody", "water", "loop", "supply", 9),
        LinkSpec("pump", "water", "b1", "water", 9),  # twice
        LinkSpec("b2", "water", "b1", "water", 9),  # input is taken
    ],
)
def test_invalid_link(link):
    spec = heating()
    assert codes(HvacSpec(spec.nodes, (*spec.links, link))) == ["INVALID_LINK"]


def test_wrong_medium():
    spec = vav()
    issue = the(HvacSpec(spec.nodes, (*spec.links, LinkSpec("fan", "air", "vav", "zones", 9))), "WRONG_MEDIUM")
    assert issue.values == {"source": "air", "target": "zones"}


def test_ring():
    types = {**PLANT, "p2": "PipeAdiabatic"}
    spec = build(types, "b1 > pipe > pump > b1", "pipe > sp > loop.supply", "b2 > p2 > mix")
    t = analyse(spec)
    assert t.issues[0].code == "RING" and t.issues[0].uids == ("b1", "pipe", "pump")


def test_not_in_loop():
    assert the(heating(extra="BoilerHotWater"), "NOT_IN_LOOP").uids == ("extra",)
    issue = the(vav(types={"reheat": "CoilHeatingWater"}), "NOT_IN_LOOP")
    assert issue.uids == ("reheat",) and issue.values == {"socket": "water"}
    assert the(vav(types={"spare": "FanOnOff"}), "NOT_IN_LOOP").values == {"socket": "part"}
    assert the(vav(types={"spare": "AirTerminalSingleDuctVAVNoReheat"}), "NOT_IN_LOOP").uids == ("spare",)


def test_baseboard_coil_without_baseboard():
    chains = [c for c in HEATING_CHAINS if "base" not in c]
    spec = build({k: v for k, v in HEATING.items() if k not in ("base", "rooms")}, *chains)
    assert the(spec, "NOT_IN_LOOP").values == {"socket": "part"}


def test_unused_zones_is_only_a_warning():
    t = analyse(heating(more=THERMAL_ZONES))
    assert [i.code for i in t.issues] == ["UNUSED_ZONES"] and t.errors == []


def test_two_uses():
    assert the(vav("reheat.air > oa.air"), "TWO_USES").uids == ("reheat",)  # built in and in the stream
    spec = build({**HEATING, "loop2": "PlantLoop"}, *HEATING_CHAINS, "sp.water > loop2.supply", zones={"rooms": ("A",)})
    assert "TWO_USES" in codes(spec)
    types = {"loop": "PlantLoop"}
    assert the(vav("sp.water > loop.supply", types=types), "TWO_USES").uids == ("sp",)  # air and water


def test_wrong_side():
    spec = build({**HEATING, "b3": "BoilerHotWater"}, *HEATING_CHAINS, "b3 > loop.demand", zones={"rooms": ("A",)})
    issue = the(spec, "WRONG_SIDE")
    assert issue.uids == ("b3", "loop") and issue.values == {"place": "plant_demand"}
    chiller = build({"loop": "PlantLoop", "ch": "ChillerElectricEIR"}, "ch.supply_water > loop.demand")
    assert "WRONG_SIDE" in codes(chiller)
    assert the(vav("sp2.air > oa.outdoor_air", types={"sp2": PLANT["sp"]}), "WRONG_SIDE").values == {
        "place": "outdoor_stream"
    }


@pytest.mark.parametrize(
    "chains",
    [
        ("pump > pipe > b1 > mix > loop.supply", "pump > b2 > mix", "pipe > mix"),  # splits again in a branch
        ("pump > b1 > mix > pipe > loop.supply", "pump > b2 > mix", "p3 > b3 > loop.supply"),  # mixer in a branch
        ("p3 > pump > b1 > loop.supply", "pump > b2 > loop.supply", "p3 > b3 > loop.supply"),
    ],
)
def test_two_splitters(chains):
    _side, issues = supply(*chains, p3="PumpConstantSpeed", b3="BoilerHotWater")
    assert issues == {"TWO_SPLITTERS"}


def test_empty_loops():
    assert codes(build({"loop": "PlantLoop"})) == ["NO_PUMP", "NO_SUPPLY", "NO_DEMAND", "NO_SETPOINT"]
    assert codes(build({"air": "AirLoopHVAC"})) == ["NO_SUPPLY", "NO_DEMAND", "NO_SETPOINT"]


def test_no_fan():
    spec = build({"air": "AirLoopHVAC", "cool": "CoilCoolingDXSingleSpeed"}, "cool > air.supply")
    assert the(spec, "NO_FAN").uids == ("air",)


def test_plant_setpoint_must_be_behind_the_mixer():
    side, _ = supply("pump > b1 > sp > loop.supply", "pump > b2 > loop.supply")
    assert side.after == ()
    assert "NO_SETPOINT" in codes(build(PLANT, "pump > b1 > sp > loop.supply", "pump > b2 > loop.supply"))


def test_mixed_air_setpoint_is_no_end():
    types = {"air": "AirLoopHVAC", "cool": "CoilCoolingDXSingleSpeed", "fan": "FanConstantVolume"}
    types |= {"mixed": "SetpointManagerMixedAir", "sp": "SetpointManagerScheduled"}
    assert codes(build(types, "cool > mixed > fan > sp.air > air.supply")) == ["NO_DEMAND"]
    alone = build({k: v for k, v in types.items() if k != "sp"}, "cool > mixed > fan > air.supply")
    assert "NO_SETPOINT" in codes(alone)
    last = build(types, "cool > fan > sp.air > mixed > air.supply")
    assert the(last, "MIXED_AIR_AT_END").uids == ("mixed", "air")


def test_humidifier_needs_a_setpoint():
    types = {"air": "AirLoopHVAC", "hum": "HumidifierSteamElectric", "fan": "FanConstantVolume"}
    types |= {"sp": "SetpointManagerScheduled", "wet": "SetpointManagerMultiZoneHumidityMinimum"}
    types |= {"dry": "SetpointManagerMultiZoneHumidityMaximum"}
    assert codes(build(types, "hum > dry > wet > fan > sp.air > air.supply")) == ["NO_DEMAND"]
    assert the(build(types, "hum > dry > fan > wet > sp.air > air.supply"), "NO_HUMIDITY_SETPOINT").uids == ("hum",)
    chain = "hum > sp.air > fan > wet > dry > air.supply"
    moist = build(types, chain, fields={"sp": {"controlVariable": "MinimumHumidityRatio"}})
    assert "NO_HUMIDITY_SETPOINT" not in codes(moist)


def test_humidity_setpoint_needs_a_humidistat():
    spec = vav("cool > wet.air > fan", types={"wet": "SetpointManagerMultiZoneHumidityMaximum"})
    links = [x for x in spec.links if (x.source, x.target) != ("cool", "fan") or x.output != "air" or x.order]
    spec = HvacSpec(spec.nodes, tuple(type(x)(x.source, x.output, x.target, x.input) for x in links))
    assert the(spec, "NO_HUMIDISTAT", Facts(humidistats=frozenset())).uids == ("wet", "air")
    assert codes(spec, Facts(humidistats=frozenset({"Room 2"}))) == codes(spec) == []


def test_missing_value():
    types = {**PLANT, "sp": "SetpointManagerScheduledDualSetpoint"}
    spec = build(types, "pump > b1 > sp.water > loop.supply", fields={"sp": {"highSetpointSchedule": "High"}})
    assert the(spec, "MISSING_VALUE").values == {"field": "Low Setpoint Schedule"}


def test_loop_with_boiler_and_tower():
    types = {**PLANT, "tower": "FluidCoolerSingleSpeed"}
    chain = "pump > b1 > tower > sp > loop.supply"
    for kind in ("Heating", "Condenser"):
        assert "WRONG_LOOP_TYPE" not in codes(build(types, chain, fields={"loop": {"SizingPlant.loopType": kind}}))
    assert "WRONG_LOOP_TYPE" in codes(build(types, chain, fields={"loop": {"SizingPlant.loopType": "Cooling"}}))


def test_heat_exchanger_needs_a_second_loop():
    types = {"loop": "PlantLoop", "x": "HeatExchangerFluidToFluid"}
    assert "NOT_IN_LOOP" in codes(build(types, "x.supply_water > loop.supply"))
    assert "NOT_IN_LOOP" not in codes(build({**types, "x": "ChillerElectricEIR"}, "x.supply_water > loop.supply"))


def test_double_setpoint():
    chain = "pump > b1 > sp > sp2 > loop.supply"
    types = {**PLANT, "sp2": "SetpointManagerOutdoorAirReset"}
    assert the(build(types, chain), "DOUBLE_SETPOINT").uids == ("sp", "sp2")
    other = build(types, chain, fields={"sp2": {"controlVariable": "MaximumTemperature"}})
    assert "DOUBLE_SETPOINT" not in codes(other)
    apart = build(types, "pump > sp > b1 > sp2 > loop.supply")
    assert "DOUBLE_SETPOINT" not in codes(apart)


def test_setpoint_behind_ground_heat_exchanger():
    """Only in parallel branches: `test_setpoint_behind_ground_heat_exchanger` of the simulations shows why."""
    types = {"loop": "PlantLoop", "pump": "PumpVariableSpeed", "g": "GroundHeatExchangerVertical"}
    types["sp"] = "SetpointManagerScheduled"
    bypass = {**types, "mix": "Mixer", "pipe": "PipeAdiabatic", "sp2": types["sp"]}
    issue = the(build(bypass, "pump > g > sp > mix > sp2 > loop.supply", "pump > pipe > mix"), "SETPOINT_BEHIND_GROUND")
    assert issue.uids == ("sp", "g") and issue.severity == topology.WARNING
    behind = build(bypass, "pump > g > mix > sp > loop.supply", "pump > pipe > sp2 > mix")
    alone = build(types, "pump > g > sp > loop.supply")
    assert all("SETPOINT_BEHIND_GROUND" not in codes(x) for x in (behind, alone))


def test_empty_part_matters_only_if_the_default_needs_water():
    terminal = {"vav": "AirTerminalSingleDuctVAVReheat"}
    assert the(build(terminal), "EMPTY_PART").values == {"slot": "Reheat Coil"}
    assert "EMPTY_PART" not in codes(build({"ac": "ZoneHVACPackagedTerminalAirConditioner"}))


def test_wrong_part():
    issue = the(vav(types={"reheat": "FanOnOff"}), "WRONG_PART")
    assert issue.uids == ("vav", "reheat") and issue.values == {"slot": "Reheat Coil"}


def test_part_in_series():
    chains = [c.replace("coil.water >", "coil.water > pipe >") for c in HEATING_CHAINS]
    spec = build({**HEATING, "pipe": "PipeAdiabatic"}, *chains, zones={"rooms": ("A",)})
    assert the(spec, "PART_IN_SERIES").uids == ("coil", "loop")


def test_no_zones():
    assert the(vav(zones={"rooms": ()}), "NO_ZONES").uids == ("vav",)


def test_zone_twice():
    more = {"more": THERMAL_ZONES}
    issue = the(vav("more > vav", types=more, zones={"more": ("Room 2", "Room 3")}), "ZONE_TWICE")
    assert issue.uids == ("vav",) and issue.values == {"zone": "Room 2"}
    types = {"cav": "AirTerminalSingleDuctConstantVolumeNoReheat"}
    issues = analyse(vav("cav > air.demand", "rooms > cav", types=types)).issues
    assert [(i.code, i.uids) for i in issues] == [("ZONE_TWICE", ("vav", "cav"))]
    assert issues[0].values == {"zone": "Room 1, Room 2"}


def test_same_zone_on_two_air_loops_is_fine():
    types = {"air2": "AirLoopHVAC", "cav": "AirTerminalSingleDuctConstantVolumeNoReheat"}
    assert "ZONE_TWICE" not in codes(vav("cav > air2.demand", "rooms > cav", types=types))


def test_facts_about_the_building():
    assert codes(vav()) == []  # nothing known, nothing checked
    issue = the(vav(), "NO_THERMOSTAT", Facts(thermostats=frozenset({"Room 1"})))
    assert issue.uids == ("vav",) and issue.values == {"zone": "Room 2"} and issue.severity == topology.WARNING
    assert codes(vav(), Facts(design_days=False)) == ["NO_DESIGN_DAYS"]
    assert codes(HvacSpec(), Facts(design_days=False)) == []
    known = Facts(thermostats=frozenset(), zones=frozenset({"Room 1"}))
    issue = the(vav(), "UNKNOWN_ZONE", known)
    assert issue.uids == ("rooms",) and issue.values == {"zone": "Room 2"}
    assert codes(vav(), known) == ["UNKNOWN_ZONE", "NO_THERMOSTAT"]  # not another one for the unknown zone


def test_many_zones_are_one_issue():
    zones = {"rooms": [f"Room {i}" for i in range(1, 6)]}
    issue = the(vav(zones=zones), "NO_THERMOSTAT", Facts(thermostats=frozenset()))
    assert issue.values == {"zone": "Room 1, Room 2, Room 3 (+2)"}


def test_loop_type():
    issue = the(
        build({"loop": "PlantLoop", "ch": "ChillerElectricEIR"}, "ch.supply_water > loop.supply"), "WRONG_LOOP_TYPE"
    )
    assert issue.uids == ("loop", "ch") and issue.values == {"loopType": "Heating"}
    right = {"loop": {"SizingPlant.loopType": "Cooling"}}
    spec = build({"loop": "PlantLoop", "ch": "ChillerElectricEIR"}, "ch.supply_water > loop.supply", fields=right)
    assert "WRONG_LOOP_TYPE" not in codes(spec)


def test_messages():
    issue = the(vav(types={"reheat": "FanOnOff"}), "WRONG_PART")
    assert topology.message(issue, str.upper) == "VAV: REHEAT does not fit into 'Reheat Coil'"


EFFICIENCY = "normalizedBoilerEfficiencyCurve"


@pytest.mark.parametrize(
    ("kind", "values", "code"),
    [
        (None, {}, "UNKNOWN_CURVE"),
        ("CurveNew", {}, "UNKNOWN_CURVE"),
        ("CurveQuintLinear", {}, "WRONG_CURVE"),
        ("CurveQuadratic", {"minimumValueofx": 1.5}, "CURVE_LIMITS"),  # the maximum is 1 in a new curve
        ("CurveQuadratic", {"minimumCurveOutput": 0.5, "maximumCurveOutput": 0.0}, "CURVE_LIMITS"),
        ("CurveQuadratic", {"minimumCurveOutput": 0.5}, "CURVE_NOT_USED"),
        ("CurveBiquadratic", {}, "CURVE_NOT_USED"),
    ],
)
def test_curves(kind, values, code):
    curves = (CurveSpec("Part Load", kind, values),) if kind else ()
    fields = {"b1": {EFFICIENCY: "Part Load"}, "b2": {EFFICIENCY: ""}}
    spec = build(HEATING, *HEATING_CHAINS, zones={"rooms": ("Room 1",)}, fields=fields, curves=curves)
    issues = analyse(spec).issues
    assert [i.code for i in issues] == [code] * bool(code)
    assert not issues or (issues[0].uids == ("b1",) and "Part Load" in topology.message(issues[0], str))


def test_boiler_curve_needs_a_temperature():
    fields = {"b1": {EFFICIENCY: "Load", "efficiencyCurveTemperatureEvaluationVariable": "EnteringBoiler"}}
    curves = (CurveSpec("Load", "CurveLinear"),)
    assert codes(build(HEATING, *HEATING_CHAINS, zones={"rooms": ("A",)}, fields=fields, curves=curves)) == []


def test_curves_of_owned_objects():
    curves = (CurveSpec("Limit", "CurveBiquadratic"),)
    key = "ControllerOutdoorAir.electronicEnthalpyLimitCurve"
    outdoor = next(n for n in vav().nodes if n.type == "AirLoopHVACOutdoorAirSystem")
    nodes = tuple(replace(n, fields={key: "Limit"}) if n is outdoor or n.uid == outdoor.uid else n for n in vav().nodes)
    assert codes(replace(vav(), nodes=nodes, curves=curves)) == ["WRONG_CURVE"]


LOAD, DRY = "PlantEquipmentOperationHeatingLoad", "PlantEquipmentOperationOutdoorDryBulb"


def operated(*schemes, **ranges):
    """The heating system with operation schemes `s0`, `s1`, ..."""
    types = {f"s{i}": t for i, t in enumerate(schemes)}
    chains = [f"{uid} > loop.controls" for uid in types]
    zones = {"rooms": ("Room 1",)}
    return build({**HEATING, **types}, *HEATING_CHAINS, *chains, zones=zones, ranges=ranges)


BOTH = (None, ("b1", "b2"))


@pytest.mark.parametrize(
    ("schemes", "ranges", "expected"),
    [
        ([LOAD], {"s0": [(5000, ["b1"]), BOTH]}, []),
        ([LOAD, DRY], {"s0": [BOTH], "s1": [(15, ["b2"]), (None, [])]}, []),
        ([DRY], {"s0": [(-10, ["b2", "b1"]), (5, ["b1"])]}, []),  # nothing above the last limit
        ([LOAD], {"s0": [(5000, ["b1"]), (None, ["b1"])]}, ["NOT_IN_SCHEME"]),
        ([LOAD], {}, ["EMPTY_SCHEME", "NOT_IN_SCHEME", "NOT_IN_SCHEME"]),
        ([LOAD], {"s0": [(None, ["b1", "b2", "pump"])]}, ["SCHEME_EQUIPMENT"]),
        ([LOAD], {"s0": [(None, ["b1", "b2", "gone"])]}, ["SCHEME_EQUIPMENT"]),
        ([LOAD], {"s0": [(5000, ["b1"]), (5000, ["b2"])]}, ["SCHEME_LIMITS"]),
        ([LOAD], {"s0": [(-5, ["b1"]), BOTH]}, ["SCHEME_LIMITS"]),
        ([DRY], {"s0": [(80, ["b1"]), BOTH]}, ["SCHEME_LIMITS"]),
        ([LOAD], {"s0": [BOTH, (5, ["b1"])]}, ["SCHEME_LIMITS"]),
        ([LOAD, LOAD], {"s0": [BOTH], "s1": [BOTH]}, ["TWO_SCHEMES"]),
        ([DRY, "PlantEquipmentOperationOutdoorWetBulb"], {"s0": [BOTH], "s1": [BOTH]}, ["TWO_SCHEMES"]),
        (["AvailabilityManagerNightCycle"], {}, ["WRONG_CONTROL"]),
    ],
)
def test_operation_of_a_plant(schemes, ranges, expected):
    found = analyse(operated(*schemes, **ranges))
    assert [i.code for i in found.issues] == expected
    assert found.controls["loop"] == tuple(f"s{i}" for i in range(len(schemes)))
    assert all(topology.message(i, str) for i in found.issues)


CYCLE = {"controlType": "CycleOnAny"}


@pytest.mark.parametrize(
    ("kind", "fields", "zone", "expected"),
    [
        ("AvailabilityManagerNightCycle", {}, None, ["NIGHT_CYCLE_OFF"]),
        ("AvailabilityManagerNightCycle", CYCLE, "Room 2", []),
        ("AvailabilityManagerNightCycle", CYCLE, "Attic", ["WRONG_CONTROL_ZONE"]),
        (
            "AvailabilityManagerNightVentilation",
            {"controlZone": "Attic", "ventilationTemperatureSchedule": "Low"},
            None,
            ["WRONG_CONTROL_ZONE"],
        ),
        ("AvailabilityManagerOptimumStart", {"controlType": "ControlZone"}, None, ["MISSING_VALUE"]),
        ("AvailabilityManagerOptimumStart", {"controlType": "ControlZone", "controlZone": "Room 1"}, None, []),
        ("AvailabilityManagerScheduled", {}, None, []),
        (LOAD, {}, None, ["WRONG_CONTROL"]),
    ],
)
def test_availability_of_an_air_loop(kind, fields, zone, expected):
    types, chains, zones = {"m": kind}, ["m > air.controls"], {}
    if zone:
        types["z"], zones["z"] = THERMAL_ZONES, (zone,)
        chains.append("z > m.zones")
    assert codes(vav(*chains, types=types, zones=zones, fields={"m": fields})) == expected


def test_one_night_cycle_and_loose_managers():
    night = "AvailabilityManagerNightCycle"
    types = {"n1": night, "n2": night}
    fields = {"n1": CYCLE, "n2": CYCLE}
    assert codes(vav("n1 > air.controls", "n2 > air.controls", types=types, fields=fields)) == ["TWO_NIGHT_CYCLES"]
    fields = {"n1": CYCLE, "air": {"nightCycleControlType": "CycleOnAny"}}
    assert codes(vav("n1 > air.controls", types={"n1": night}, fields=fields)) == ["TWO_NIGHT_CYCLES"]
    assert codes(vav(types={"n1": night})) == ["NOT_IN_LOOP"]


ALWAYS = {"supplyAirFanOperatingModeSchedule": "Always On Discrete"}
WATER_UNIT = {**UNIT_PARTS, "heatingCoil": "CoilHeatingWater"}
WATER_SIZES = {"uFactorTimesAreaValue": 150.0, "maximumWaterFlowRate": 0.0002}


@pytest.mark.parametrize(
    ("kind", "parts", "fields", "expected"),
    [
        (UNIT, UNIT_PARTS, {}, []),  # neither an own fan nor a setpoint manager: both are in the unit
        (UNIT_HEAT_PUMP, {}, {}, []),
        (UNIT_BYPASS, {}, {}, []),
        (UNIT, {}, {}, ["NO_COIL", "NO_FAN"]),
        (UNIT, {"supplyFan": "FanOnOff", "supplementalHeatingCoil": "CoilHeatingGas"}, {}, ["NO_COIL"]),
        (UNIT, {"heatingCoil": "CoilHeatingGas"}, {}, ["NO_FAN"]),
        (UNIT, {**UNIT_PARTS, "coolingCoil": "CoilHeatingGas"}, {}, ["WRONG_PART"]),
        (UNIT, UNIT_PARTS, {"controlType": "SetPoint"}, ["NO_SETPOINT"]),
        (UNIT, {**UNIT_PARTS, "supplyFan": "FanVariableVolume"}, {}, ["FAN_CANNOT_CYCLE"]),
        (UNIT, {**UNIT_PARTS, "supplyFan": "FanVariableVolume"}, ALWAYS, []),
        (UNIT, {**UNIT_PARTS, "supplyFan": "FanSystemModel"}, {}, []),
        (UNIT_HEAT_PUMP, {"supplyAirFan": "FanConstantVolume"}, {}, ["FAN_CANNOT_CYCLE"]),
        (UNIT_BYPASS, {"supplyAirFan": "FanConstantVolume"}, {}, []),
        (UNIT_HEAT_PUMP, {}, {"controllingZone": "Room 1"}, []),
        (UNIT_HEAT_PUMP, {}, {"controllingZone": "Attic"}, ["WRONG_CONTROL_ZONE"]),
    ],
)
def test_unitary_systems(kind, parts, fields, expected):
    assert codes(unitary(kind, parts, fields={"u": fields})) == expected


def test_zone_that_controls_a_unitary_system():
    zone = {"controllingZoneorThermostatLocation": "Room 2"}
    two = ("Room 1", "Room 2")
    assert analyse(unitary()).unit_zones == {"u": "Room 1"}
    assert codes(unitary(zones=two)) == ["MISSING_VALUE"]
    assert codes(unitary(zones=two, fields={"u": zone})) == []
    assert codes(unitary(UNIT_BYPASS, {}, zones=two)) == []
    follows = unitary(
        types={"m": "SetpointManagerScheduled"}, zones=two, fields={"u": {"controlType": "SetPoint"}}, end=("m",)
    )
    assert codes(follows) == []


@pytest.mark.parametrize(
    ("fields", "expected"),
    [({}, ["HEATING_FLOW"]), ({"air": FULL_FLOW}, []), ({"heatingCoil": WATER_SIZES}, [])],
)
def test_water_coil_in_a_unitary_system(fields, expected):
    """It exists once, so it may share its branch; EnergyPlus cannot size it for a part of the air."""
    spec = unitary(UNIT, WATER_UNIT, *hot_water("heatingCoil"), types=HOT_WATER, fields=fields)
    assert codes(spec) == expected
    row = "pump > boiler > sp > hot.supply", "heatingCoil.water > c2.water > hot.demand"
    types = {**HOT_WATER, "c2": "CoilHeatingWaterBaseboard", "b": "ZoneHVACBaseboardConvectiveWater"}
    shared = unitary(UNIT, WATER_UNIT, *row, "c2.part > b.heatingCoil", "rooms > b", types=types, fields=fields)
    assert set(codes(shared)) == {"PART_IN_SERIES", *expected}  # only the coil of the baseboard


DEFROST = "defrostEnergyInputRatioModifierFunctionofTemperatureCurve"
LOW_LOAD = "coolingEnergyInputRatioModifierFunctionofLowPartLoadRatioCurve"
LOW_CURVE = CurveSpec("Low", "CurveCubic", {"minimumValueofx": 0.2})


@pytest.mark.parametrize(
    ("fields", "curves", "expected"),
    [
        ({}, (), []),
        ({"condenserType": "EvaporativelyCooled"}, (), []),
        ({"masterThermostatPriorityControlType": "ZonePriority"}, (), []),
        ({"masterThermostatPriorityControlType": "MasterThermostatPriority"}, (), ["MISSING_VALUE"]),
        ({"zoneforMasterThermostatLocation": "Room 2"}, (), []),
        ({"zoneforMasterThermostatLocation": "Attic"}, (), ["MASTER_ZONE"]),
        ({"defrostStrategy": "ReverseCycle"}, (), ["MISSING_VALUE"]),
        ({"defrostStrategy": "ReverseCycle", DEFROST: "D"}, (CurveSpec("D", "CurveBiquadratic"),), []),
        ({"minimumHeatPumpPartLoadRatio": 0.25}, (), ["PART_LOAD", "PART_LOAD"]),  # for cooling and for heating
        ({"minimumHeatPumpPartLoadRatio": 0.25, LOW_LOAD: "Low"}, (LOW_CURVE,), ["PART_LOAD"]),
    ],
)
def test_vrf_outdoor_unit(fields, curves, expected):
    assert codes(replace(vrf(fields={"o": fields}), curves=curves)) == expected


def test_vrf_units_belong_together():
    t = analyse(vrf())
    assert t.indoor == {"o": ("i",)} and t.zones["i"] == ("Room 1", "Room 2")
    assert codes(build({"o": VRF_OUTDOOR})) == ["NO_INDOOR_UNIT"]
    assert codes(build({"i": VRF_INDOOR, "z": THERMAL_ZONES}, "z > i", zones={"z": ("A",)})) == ["NO_OUTDOOR_UNIT"]
    more = vrf("o.refrigerant > j", "attic > j", types={"j": VRF_INDOOR, "attic": THERMAL_ZONES})
    assert analyse(more).indoor == {"o": ("i", "j")} and codes(more) == ["NO_ZONES"]


def test_water_cooled_vrf():
    water = {
        "loop": {"SizingPlant.loopType": "Cooling"},
        "m": {"highSetpointSchedule": "a", "lowSetpointSchedule": "b"},
    }
    assert codes(vrf(*CONDENSER_CHAINS, types=CONDENSER_LOOP, fields=water)) == []
    chosen = {**water, "o": {"condenserType": "EvaporativelyCooled"}}
    assert codes(vrf(*CONDENSER_CHAINS, types=CONDENSER_LOOP, fields=chosen)) == ["WATER_COOLED"]
    assert "WRONG_SIDE" in codes(vrf("o.water > loop.supply", types={"loop": "PlantLoop"}))
    two = {"loop": "PlantLoop", "loop2": "PlantLoop"}
    assert "TWO_USES" in codes(vrf("o.water > loop.demand", "o.water > loop2.demand", types=two))


def heated(**rooms):
    """Facts about the surfaces with a heat source; keys are zones with `_` for the space."""
    return Facts(heated={k.replace("_", " "): tuple(v) for k, v in rooms.items()})


FLOORS = heated(Room_1=[("Floor", "a")], Room_2=[("Floor", "b")])


@pytest.mark.parametrize("kind", [RADIANT, RADIANT_CONST, RADIANT_ELECTRIC])
def test_radiant_system(kind):
    assert codes(radiant(kind), FLOORS) == codes(radiant(kind)) == []
    if kind != RADIANT_ELECTRIC:
        assert codes(radiant(kind, slots=("heatingCoil",)), FLOORS) == []
        assert codes(radiant(kind, slots=()), FLOORS) == ["NO_COIL"]


@pytest.mark.parametrize(
    ("surfaces", "lost"),
    [
        ("Floors", ["Room 2"]),
        ("Ceilings", ["Room 1"]),
        ("CeilingsAndFloors", []),
        ("AllSurfaces", []),
    ],
)
def test_radiant_system_needs_surfaces(surfaces, lost):
    """Rooms without one are left out, the others stay; rooms nobody knows about are left alone."""
    facts = heated(Room_1=[("Floor", "a"), ("Floor", "c")], Room_2=[("RoofCeiling", "b")])
    spec = radiant(fields={"r": {"radiantSurfaceType": surfaces}}, zones=("Room 1", "Room 2", "Attic"))
    t = analyse(spec, facts)
    assert [(i.code, i.values["zone"]) for i in t.issues] == [("NO_HEAT_SOURCE", z) for z in lost]
    assert t.zones["r"] == tuple(z for z in ("Room 1", "Room 2", "Attic") if z not in lost)


def test_one_radiant_system_for_each_slab():
    """Also through the slab: the floor of a room can be the ceiling of the one below."""
    slab = heated(Room_1=[("RoofCeiling", "slab"), ("Floor", "a")], Room_2=[("Floor", "slab")])
    assert codes(radiant(), slab) == []
    issue = the(radiant(fields={"r": {"radiantSurfaceType": "CeilingsAndFloors"}}), "HEATED_TWICE", slab)
    assert issue.uids == ("r", "r") and issue.values["zone"] == "Room 2"
    two = build(
        {"a": RADIANT_ELECTRIC, "b": RADIANT_ELECTRIC, "z": THERMAL_ZONES}, "z > a", "z > b", zones={"z": ("Room 1",)}
    )
    assert the(two, "HEATED_TWICE", FLOORS).uids == ("b", "a")


@pytest.mark.parametrize(
    ("fields", "limit"),
    [
        ({}, None),
        ({"ratedPowerConsumption": 50.0}, None),  # EnergyPlus sizes the flow and does not look at the power
        ({"ratedFlowRate": 0.0003}, 60),
        ({"ratedFlowRate": 0.0003, "ratedPowerConsumption": 59.0}, 60),
        ({"ratedFlowRate": 0.0003, "ratedPowerConsumption": 60.0}, None),
        ({"ratedFlowRate": 0.0003, "ratedPumpHead": 30000.0, "ratedPowerConsumption": 20.0}, None),
    ],
)
def test_pump_of_a_radiant_system(fields, limit):
    found = analyse(radiant(RADIANT_CONST, fields={"r": fields})).issues
    assert [(i.code, i.values["limit"]) for i in found] == ([("PUMP_POWER", limit)] if limit else [])


def test_plenums():
    t = analyse(plenums())
    assert t.issues == []
    assert t.loops[0].demand == Side(("front",), (("vav",),), ("back",))
    assert t.plenums == {"vav": ("front", "back")} and t.plenum_zones == {"back": "Above", "front": "Below"}
    assert analyse(plenums(front=False)).plenums == {"vav": (None, "back")}
    assert analyse(vav()).plenums == {"vav": (None, None)}


def test_plenum_of_some_terminals():
    box = {"box": "AirTerminalSingleDuctVAVNoReheat", "z": THERMAL_ZONES}
    t = analyse(plenums("box > air.demand", "z > box", types=box, zones={"z": ("Room 3",)}))
    assert t.issues == []
    assert t.plenums == {"vav": ("front", "back"), "box": (None, None)}


@pytest.mark.parametrize(
    ("spec", "code", "uids"),
    [
        (plenums(zones={"above": ()}), "NO_ZONES", ("back",)),
        (plenums(zones={"above": ("Above", "Attic")}), "PLENUM_ZONES", ("back",)),
        (plenums(zones={"above": ("Room 1",)}), "PLENUM_CONDITIONED", ("back", "vav")),
        (plenums(zones={"above": ("Below",)}), "ZONE_TWICE", ("front", "back")),
        (plenums("vav > air.demand"), "TWO_USES", ("vav",)),
        (plenums("front > air.demand"), "WRONG_SIDE", ("front", "air")),
        (plenums("cool.air > back.air"), "WRONG_SIDE", ("cool", "air")),
        (vav("cool.air > vav.supply_plenum"), "WRONG_SIDE", ("cool", "air")),
        (vav("back > vav.supply_plenum", types={"back": "AirLoopHVACReturnPlenum"}), "WRONG_SIDE", ("back", "air")),
        (vav(types={"back": "AirLoopHVACReturnPlenum"}), "NOT_IN_LOOP", ("back",)),
    ],
)
def test_plenum_that_does_not_work(spec, code, uids):
    assert uids in [i.uids for i in analyse(spec).issues if i.code == code]


def test_two_ducts():
    t = analyse(dual())
    assert t.issues == []
    assert t.loops[0].dual_duct
    assert t.loops[0].supply == Side(("oa", "fan"), (("heat", "s1"), ("cool", "s2")), ())
    t = analyse(dual(**EACH_FAN))
    assert t.issues == []
    assert t.loops[0].supply == Side(("oa",), (("heat", "fan1", "s1"), ("cool", "fan2", "s2")), ())
    nothing_shared = analyse(dual(**{**EACH_FAN, "shared": ()}))
    assert nothing_shared.issues == [] and nothing_shared.loops[0].supply.before == ()
    assert not analyse(vav()).loops[0].dual_duct


@pytest.mark.parametrize(
    ("spec", "code", "uids"),
    [
        (dual(hot=("heat",)), "DUCT_SETPOINT", ("air",)),
        (dual(hot=("heat", "mixed"), types={"mixed": "SetpointManagerMixedAir"}), "MIXED_AIR_AT_END", ("mixed", "air")),
        (dual("AirTerminalSingleDuctVAVNoReheat"), "WRONG_TERMINAL", ("box", "air")),
        (
            vav("box > air.demand", "z > box", types={"box": DUAL_VAV, "z": THERMAL_ZONES}),
            "WRONG_TERMINAL",
            ("box", "air"),
        ),
        (dual(hot=("cool", "s1"), cold=("heat", "s2")), "DUCTS_SWAPPED", ("air", "heat", "cool")),
        (dual(fields={"air": {}}), "HOT_DUCT", ("air",)),
        (dual(shared=("oa",), hot=("heat", "fan1", "s1")), "NO_FAN", ("air",)),
        (dual(shared=("oa", "u"), types={"u": UNIT}), "UNIT_IN_DUCT", ("u",)),
        (dual(shared=("fan",), cold=("oa", "cool", "s2")), "OUTDOOR_AIR_IN_DUCT", ("oa",)),
        (dual(shared=(), hot=(), cold=("fan2", "cool", "s2")), "EMPTY_DUCT", ("air",)),
    ],
)
def test_ducts_that_do_not_work(spec, code, uids):
    assert the(spec, code).uids == uids


def test_duct_that_splits_again():
    """The common part may only split once."""
    types = {"air": "AirLoopHVAC", "a": "CoilHeatingGas", "b": "CoilHeatingGas", "c": "CoilHeatingGas"}
    assert "TWO_SPLITTERS" not in codes(build(types, "a > b > air.supply", "a > c > air.second_supply"))
    spec = build(types | {"d": "CoilHeatingGas"}, "a > b > air.supply", "a > c > air.second_supply", "d > a", "d > b")
    assert set(codes(spec)) & {"TWO_SPLITTERS", "INVALID_LINK"}


def test_first_duct_with_outdoor_air_is_not_hot():
    spec = dual(DUAL_OUTDOOR, hot=("cool1", "s1"), types={"cool1": "CoilCoolingDXSingleSpeed"}, fields={"air": {}})
    assert analyse(spec).issues == []


def test_every_code_has_a_test():
    text = Path(__file__).read_text(encoding="utf-8")
    assert [c for c in topology.ISSUES if f'"{c}"' not in text] == []


def test_random_links_never_raise():
    rng = random.Random(1)
    systems = {"a_": vav(), "p_": plenums(), "d_": dual()}
    base = [*heating().nodes]
    base += [NodeSpec(k + n.uid, n.type, zones=n.zones) for k, spec in systems.items() for n in spec.nodes]
    keys = [
        "air",
        "water",
        "part",
        "zones",
        "supply",
        "second_supply",
        "supply_plenum",
        "demand",
        "outdoor_air",
        "relief_air",
        "reheatCoil",
        "heatingCoil",
    ]
    for _ in range(300):
        links = [
            LinkSpec(rng.choice(base).uid, rng.choice(keys), rng.choice(base).uid, rng.choice(keys), rng.randrange(5))
            for _ in range(200)
        ]
        analyse(HvacSpec(tuple(base), tuple(links)))


def test_works_without_blender_and_openstudio():
    code = (
        "import sys; sys.path[:0] = ['src', 'tests']\n"
        "from hvac_factory import vav\n"
        "from zonal.core.hvac.topology import analyse\n"
        "assert not analyse(vav()).issues\n"
        "assert not {'bpy', 'openstudio'} & set(sys.modules)"
    )
    subprocess.run([sys.executable, "-c", code], check=True)


FLOW, EXHAUST = "supplyAirFlowRate", "exhaustAirFlowRate"
AREA, PERSON = "ventilationRateperUnitFloorArea", "ventilationRateperOccupant"


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        ({}, []),
        ({"u": {FLOW: 0.1, EXHAUST: 0.1}}, []),
        ({"u": {FLOW: 0.1}}, ["FLOWS_TOGETHER"]),
        ({"u": {EXHAUST: 0.1}}, ["FLOWS_TOGETHER"]),
        ({"u": {FLOW: 0.1, EXHAUST: 0.0}}, ["MISSING_VALUE"]),
        ({"u": {AREA: 0.0}}, []),
        ({"u": {AREA: 0.0, PERSON: 0.0}}, ["NO_FLOW_RATE"]),
        ({"u": {AREA: 0.0, PERSON: 0.0, FLOW: 0.1, EXHAUST: 0.1}}, []),
        ({"heatExchanger": {"nominalSupplyAirFlowRate": 0.1}}, ["PART_NOT_AUTOSIZED"]),
        ({"supplyAirFan": {"designMaximumAirFlowRate": 0.1}}, ["PART_NOT_AUTOSIZED"]),
        ({"exhaustAirFan": {"maximumFlowRate": 0.1}}, ["PART_NOT_AUTOSIZED"]),
        ({"exhaustAirFan": {"maximumFlowRate": 0.1}, "u": {FLOW: 0.1, EXHAUST: 0.1}}, []),
    ],
)
def test_flows_of_an_energy_recovery_ventilator(fields, expected):
    assert codes(ventilator(parts=VENTILATOR_PARTS, fields=fields)) == expected


def test_ventilator_with_humidity_control_needs_humidistats():
    spec = ventilator(fields={"u": {f"{VENTILATOR}Controller.highHumidityControlFlag": True}})
    assert codes(spec) == codes(spec, Facts(humidistats=frozenset(("Room 1", "Room 2")))) == []
    assert the(spec, "ZONE_HUMIDISTAT", Facts(humidistats=frozenset(("Room 1",)))).values["zone"] == "Room 2"


def test_heat_recovery_is_built_in_or_in_the_outdoor_air():
    both = vav(
        "hx.outdoor_air > oa.outdoor_air",
        "hx.relief_air > oa.relief_air",
        "hx.part > u.heatExchanger",
        "rooms > u",
        types={"hx": "HeatExchangerAirToAirSensibleAndLatent", "u": VENTILATOR},
    )
    assert codes(both) == ["TWO_USES"]


FAN = "supplyAirFanOperatingModeSchedule"
SCHEDULES = Facts(
    schedules={"Zero": (0.0, 0.0), "Mixed": (0.0, 1.0), "Half": (0.5, 1.0), "Two": (1.0, 2.0)}
    | {f"{t}": (float(t), float(t)) for t in (15, 20, 25, 40)}
    | {"15-25": (15.0, 25.0), "20-40": (20.0, 40.0)}
)


def packaged(kind, fan, schedule):
    """A unit in a room with an electric coil if it takes one, and a fan (None: the default one)."""
    parts = {"supplyAirFan": fan} if fan else {}
    chains = ["rooms > u", *(f"{slot}.part > u.{slot}" for slot in parts)]
    return build(
        {"u": kind, "rooms": THERMAL_ZONES, **parts},
        *chains,
        zones={"rooms": ("Room 1",)},
        fields={"u": {FAN: schedule}},
    )


@pytest.mark.parametrize(
    "schedule", ["Zero", "Mixed", "Two", "Half", "Unknown", "Always Off Discrete", "Always On Discrete"]
)
def test_constant_volume_fan_that_switches_off(schedule):
    """Found in EnergyPlus for every one of these units and fans."""
    expected = ["FAN_SWITCHES_OFF"] if schedule in ("Zero", "Mixed", "Two", "Always Off Discrete") else []
    constant, fields = "FanConstantVolume", {FAN: schedule}
    make = {
        "vrf": lambda fan: vrf(parts={"supplyAirFan": fan}, fields={"i": fields}),
        "ventilator": lambda fan: ventilator(UNIT_VENTILATOR, {"supplyAirFan": fan}, fields={"u": fields}),
        "unit": lambda fan: unitary(UNIT, {**UNIT_PARTS, "supplyFan": fan}, fields={"u": fields}),
        "ac": lambda fan: packaged("ZoneHVACPackagedTerminalAirConditioner", fan, schedule),
        "heat pump": lambda fan: packaged("ZoneHVACPackagedTerminalHeatPump", fan, schedule),
    }
    for system in make.values():
        found = [c for c in codes(system(constant), SCHEDULES) if c == "FAN_SWITCHES_OFF"]
        assert found == expected
        assert "FAN_SWITCHES_OFF" not in codes(system("FanOnOff"), SCHEDULES)
    assert codes(ventilator(UNIT_VENTILATOR, fields={"u": fields}), SCHEDULES) == expected  # its default fan
    assert codes(vrf(fields={"i": fields}), SCHEDULES) == []
    for kind in (UNIT_BYPASS, UNIT_HEAT_PUMP):  # these run
        assert codes(unitary(kind, {"supplyAirFan": constant}, fields={"u": fields}), SCHEDULES) == []


WARM, COOL = "heatingHighWaterTemperatureSchedule", "heatingLowWaterTemperatureSchedule"


@pytest.mark.parametrize(
    ("fields", "wrong"),
    [
        ({}, False),
        ({WARM: "25", COOL: "40"}, True),
        ({WARM: "25", COOL: "25"}, False),
        ({WARM: "20"}, True),  # below the default of the other one
        ({WARM: "20-40", COOL: "15-25"}, False),
        ({WARM: "15-25", COOL: "20-40"}, True),
        ({WARM: "20-40", COOL: "25"}, True),  # at some time
        ({WARM: "Unknown", COOL: "40"}, False),
    ],
)
def test_swapped_temperatures_of_a_radiant_system(fields, wrong):
    found = analyse(radiant(RADIANT_CONST, fields={"heatingCoil": fields}), SCHEDULES).issues
    assert [i.code for i in found] == (["HIGH_BELOW_LOW"] if wrong else [])
    assert all(i.uids == ("heatingCoil",) and "High Water" in i.values["field"] for i in found)


def test_dehumidifier_needs_a_humidistat():
    spec = build({"u": "ZoneHVACDehumidifierDX", "z": THERMAL_ZONES}, "z > u", zones={"z": ("Room 1", "Room 2")})
    issue = the(spec, "DEHUMIDIFIER_OFF", Facts(humidistats=frozenset({"Room 1"})))
    assert issue.values == {"zone": "Room 2"} and issue.severity == topology.WARNING
    assert codes(spec) == []


@pytest.mark.parametrize("kind", ["Reheat", "Cooling", "Heating"])
def test_control_zone_of_a_setpoint(kind):
    make = lambda zone: vav(types={"sp": f"SetpointManagerSingleZone{kind}"}, fields={"sp": {"controlZone": zone}})
    assert codes(make("Room 2")) == codes(make("")) == []
    issue = the(make("Attic"), "WRONG_CONTROL_ZONE")
    assert issue.uids == ("sp", "air") and issue.values == {"zone": "Attic"}


def test_unit_ventilator():
    assert codes(ventilator(UNIT_VENTILATOR)) == []
    assert codes(ventilator(UNIT_VENTILATOR, {"heatingCoil": "CoilHeatingGas"})) == []
    assert codes(ventilator(UNIT_VENTILATOR, WATER_COILS, water=("coolingCoil", "heatingCoil"))) == []
    assert codes(ventilator(UNIT_VENTILATOR, WATER_COILS, water=("heatingCoil",))) == ["NOT_IN_LOOP"]
    assert codes(ventilator(UNIT_VENTILATOR, {"coolingCoil": "CoilCoolingDXSingleSpeed"})) == ["WRONG_PART"]
    fixed = {"outdoorAirControlType": "FixedTemperature"}
    assert codes(ventilator(UNIT_VENTILATOR, fields={"u": fixed})) == ["MISSING_VALUE"]
    fixed[topology.MIXED_TEMPERATURE] = "Mixed Air"
    assert codes(ventilator(UNIT_VENTILATOR, fields={"u": fixed})) == []
