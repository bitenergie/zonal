"""Results of the systems: what is requested, read from the SQL file and shown for each node."""

from dataclasses import replace

import numpy as np
import pytest

from hvac_factory import EACH_FAN, dual, heating, vav
from hvac_sql import HEATING_SERIES, NAMES, make_sql, node
from zonal.core.hvac import catalog as C
from zonal.core.hvac import results as R
from zonal.core.hvac.sockets import THERMAL_ZONES
from zonal.core.hvac.spec import NodeSpec


def named(spec, names, **fields):
    """The specification with names and more fields on some nodes."""
    return replace(
        spec,
        nodes=tuple(
            replace(n, name=names.get(n.uid, n.name), fields={**n.fields, **fields.get(n.uid, {})}) for n in spec.nodes
        ),
    )


HEAT = named(heating(), NAMES, b2={"fuelType": "Electricity"})


def shown(found, i=None, hours=(1, 1, 1)):
    """{text: value} of a node."""
    if i is None:
        return dict(x for r in found.rows for x in R.over_period(r, np.array(hours)))
    return {r.text: R.at_time(r, i) for r in found.rows}


def test_every_type_is_known():
    """A new component needs an entry, even if it is an empty one."""
    silent = {C.SETPOINT, C.MANAGER, C.SCHEME, C.OWNED, C.OUTDOOR_AIR, C.PLENUM}
    without = {"AirLoopHVAC", "PipeAdiabatic", "ZoneVentilationDesignFlowRate"}
    starts = [start for start, _found in R.VARIABLES]
    for name, t in C.types().items():
        if t.role not in silent and name not in without:
            assert any(name.startswith(s) for s in starts), name
    for i, start in enumerate(starts):  # the first one that fits counts
        assert not any(start.startswith(s) for s in starts[:i]), start


def test_names_and_fuels():
    fuel = lambda name, **fields: R.variables(NodeSpec("a", name, fields=fields))
    assert fuel("BoilerHotWater")["Boiler NaturalGas Rate"] == R.FUEL
    assert fuel("BoilerHotWater", fuelType="Electricity")["Boiler Electricity Rate"] == R.ELECTRICITY
    assert fuel("AirConditionerVariableRefrigerantFlow")["VRF Heat Pump Heating Electricity Rate"] == R.ELECTRICITY
    assert R.outlets("CoilHeatingWater") == {"air": "Air", "water": "Water"}
    assert R.outlets("FanVariableVolume") == {"air": ""}
    assert R.outlets("PipeAdiabatic") == {"water": ""}
    assert R.outlets("PlantLoop") == R.outlets(THERMAL_ZONES) == R.outlets("Unknown") == {}
    assert R.outlet_name("Coil", "Water") == "Coil Water Outlet" and R.outlet_name("Fan", "") == "Fan Outlet"


def test_read_and_show(tmp_path):
    sizes = [("FIRST", "Design Size Nominal Capacity", 12345.6, "W"), ("FIRST", "User-Specified Flow", 1, "")]
    results = R.read(make_sql(tmp_path / "a.sql", HEATING_SERIES, sizes))
    assert results.frequency == "Hourly" and results.times[0] == (1, 1, 1, 0) and len(results.times) == 3
    assert results.hours.tolist() == [1, 1, 1]
    found = R.of_nodes(results, HEAT)
    assert set(found) == {"loop", "b1", "b2", "base", "rooms"}
    assert shown(found["loop"]) == {"Supply Temp.": "80.0 … 82.0 °C", "Heating": "max. 3 kW, 6 kWh"}
    # the temperature of the hour without flow does not count
    assert shown(found["b1"]) == {
        "Outlet": "80.0 … 81.0 °C",
        "Flow Rate": "max. 0.2 kg/s",
        "Heating": "max. 2 kW, 3 kWh",
        "Fuel": "max. 2.5 kW, 3.75 kWh",
    }
    assert shown(found["b1"], 0) == {"Outlet": "80.0 °C, 0.1 kg/s", "Heating": "2 kW", "Fuel": "2.5 kW"}
    assert shown(found["b1"], 1)["Outlet"] == "Off"
    assert shown(found["b2"], 0) == {"Heating": "500 W", "Electricity": "600 W"}
    # copies are added up hour by hour: 900, 800, 600 W
    assert shown(found["base"]) == {"Heating": "max. 900 W, 2.3 kWh"}
    assert R.at_time(found["base"].rows[0].only("Room 2"), 0) == "800 W"
    assert found["base"].rows[0].only("Room 9").values == {}
    assert shown(found["rooms"], 0) == {"Room Air": "19.0 … 20.0 °C"}
    assert found["b1"].sizes == {None: [R.Size("Nominal Capacity", 12345.6, "W")]}


def test_equal_names_show_nothing(tmp_path):
    results = R.read(make_sql(tmp_path / "a.sql", HEATING_SERIES))
    found = R.of_nodes(results, named(HEAT, {"b2": "first"}))
    assert found["b1"] == found["b2"] == R.NodeResults(twice=True)
    assert found["base"].rows
    # a name of the file that stands for two objects
    twice = {**HEATING_SERIES, ("Boiler Heating Rate", "First", "W"): [9, 9, 9]}
    found = R.of_nodes(R.read(make_sql(tmp_path / "b.sql", twice)), HEAT)
    assert set(shown(found["b1"])) == {"Outlet", "Flow Rate", "Fuel"}


def test_air_loops(tmp_path):
    spec = named(vav(), {"air": "Air", "fan": "Fan", "vav": "Box"})
    series = {
        **node("FAN OUTLET", [13, 14, 15], [1, 1, 1]),
        **node("AIR SUPPLY INLET", [22, 23, 24], [1, 1, 1]),
        ("Zone Air Terminal Sensible Heating Rate", "ADU BOX ROOM 1", "W"): [1, 2, 3],
        ("Zone Air Terminal Sensible Heating Rate", "BOX ROOM 2 AIR DISTRIBUTION UNIT", "W"): [1, 2, 3],
    }
    found = R.of_nodes(R.read(make_sql(tmp_path / "a.sql", series)), spec)
    assert shown(found["air"], 0) == {"Supply Air": "13.0 °C, 1 kg/s", "Return Air": "22.0 °C, 1 kg/s"}
    assert shown(found["vav"], 2) == {"Heating": "6 W"}
    spec = dual(**EACH_FAN)
    ducts = [b for x in R.analyse(spec).loops if x.dual_duct for b in x.supply.branches]
    last = [next(u for u in reversed(b) if R.outlets(next(n.type for n in spec.nodes if n.uid == u))) for b in ducts]
    spec = named(spec, dict(zip(last, ("Warm", "Cool"), strict=True)))
    series = {**node("WARM OUTLET", [40] * 3, [1] * 3), **node("COOL OUTLET", [13] * 3, [2] * 3)}
    found = R.of_nodes(R.read(make_sql(tmp_path / "b.sql", series)), spec)
    loop = next(n.uid for n in spec.nodes if n.type == "AirLoopHVAC")
    assert shown(found[loop], 0) == {"Supply, Hot": "40.0 °C, 1 kg/s", "Supply, Cold": "13.0 °C, 2 kg/s"}


def test_other_files(tmp_path):
    with pytest.raises(ValueError, match="not found"):
        R.read(str(tmp_path / "missing.sql"))
    (tmp_path / "text.sql").write_text("no database, but long enough to be read as one" * 30)
    with pytest.raises(ValueError, match="Could not read"):
        R.read(str(tmp_path / "text.sql"))
    empty = R.read(make_sql(tmp_path / "a.sql", {("Zone Lights Electricity Rate", "ROOM 1", "W"): [1, 1, 1]}))
    assert empty.series == {} and R.of_nodes(empty, HEAT) == {}
    design = R.read(make_sql(tmp_path / "b.sql", HEATING_SERIES, run_period=False))
    assert design.times[0][:2] == (7, 21) and shown(R.of_nodes(design, HEAT)["b2"], 0)["Heating"] == "500 W"
    days = R.read(make_sql(tmp_path / "c.sql", HEATING_SERIES, frequency="Daily", minutes=1440))
    found = R.of_nodes(days, HEAT)["b2"]
    assert days.frequency == "Daily" and shown(found, hours=days.hours)["Heating"] == "max. 500 W, 36 kWh"


@pytest.mark.parametrize(
    ("value", "unit", "text"),
    [
        (0, "W", "0 W"),
        (999, "W", "999 W"),
        (-2345, "W", "-2.35 kW"),
        (3.2e6, "W", "3.2 MW"),
        (12345, "kWh", "12.3 MWh"),
        (0.0123456, "kg/s", "0.0123 kg/s"),
        (0.000123, "m3/s", "0.123 l/s"),
        (0.25, "m3/s", "0.25 m³/s"),
        (0.3, "", "0.3"),
        (7.26, "C", "7.3 °C"),
    ],
)
def test_numbers(value, unit, text):
    assert R.number(value, unit) == text


def test_request_and_names_in_the_model():
    openstudio = pytest.importorskip("openstudio")
    from zonal.core.hvac.compiler import compile_spec

    model = openstudio.model.Model()
    for name in ("Room 1", "Room 2"):
        openstudio.model.ThermalZone(model).setName(name)
    own = openstudio.model.OutputVariable("Boiler Heating Rate", model)  # by a template
    own.setReportingFrequency("Daily")
    compile_spec(openstudio, model, HEAT, lambda text: None, lambda name: None, "Daily")
    asked = [(v.variableName(), v.keyValue()) for v in model.getOutputVariables()]
    assert len(asked) == len(set(asked)) and {v.reportingFrequency() for v in model.getOutputVariables()} == {"Daily"}
    wanted = {("Boiler Heating Rate", "*"), ("Boiler Electricity Rate", "*"), ("Zone Mean Air Temperature", "*")}
    assert wanted | {(R.TEMPERATURE, "First Outlet"), (R.FLOW, "First Outlet")} <= set(asked)
    boiler = model.getBoilerHotWaterByName("First").get()
    assert boiler.outletModelObject().get().nameString() == "First Outlet"
    silent = openstudio.model.Model()
    compile_spec(openstudio, silent, HEAT, lambda text: None, lambda name: None)
    assert len(silent.getOutputVariables()) == 0
