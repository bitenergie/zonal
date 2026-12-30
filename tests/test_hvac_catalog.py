"""The generated HVAC catalogue must match the installed openstudio wheel, and everything in it must work."""

import importlib.util
from pathlib import Path

import pytest

from zonal.core.hvac import catalog as C
from zonal.core.hvac import factory, overrides
from zonal.core.inspector.inspector_schema import AUTOCALC, ENUM, REF

openstudio = pytest.importorskip("openstudio")
ROOT = Path(__file__).resolve().parent.parent
TYPES = C.types()


def _script():
    spec = importlib.util.spec_from_file_location("hvac_catalog", ROOT / "scripts" / "hvac_catalog.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


G = _script()


@pytest.fixture(params=TYPES.values(), ids=TYPES.keys())
def fresh(request):
    """(catalogue type, new OpenStudio object); the models stay alive during the test."""
    obj, _alive = G.new_object(openstudio, request.param.name)
    yield request.param, obj


def _plain(value):
    """Content of a boost optional."""
    if hasattr(value, "is_initialized"):
        return value.get() if value.is_initialized() else None
    return value


def test_file_is_up_to_date():
    fresh_text = G.dumps(G.generate(openstudio))
    assert C.PATH.read_text(encoding="utf-8") == fresh_text, "run scripts/hvac_catalog.py"


def test_unknown_setter_and_unneeded_entry_are_reported(monkeypatch):
    skip = dict(overrides.SKIP)
    del skip["PlantLoop", "setLoopTemperatureSetpointNode"]
    skip["PipeAdiabatic", "setNothing"] = "typo"
    monkeypatch.setattr(overrides, "SKIP", skip)
    with pytest.raises(G.CatalogError) as e:
        G.generate(openstudio)
    assert "setLoopTemperatureSetpointNode" in str(e.value) and "setNothing" in str(e.value)


def test_missing_constructor_arguments_are_reported(monkeypatch):
    entry = overrides.Override("Unit Heater", overrides.ZONES)
    monkeypatch.setitem(overrides.TYPES, "ZoneHVACUnitHeater", entry)
    with pytest.raises(G.CatalogError, match="ZoneHVACUnitHeater: needs `args`.*Schedule"):
        G.generate(openstudio)


def test_defaults_equal_the_getters(fresh):
    t, obj = fresh
    for f in t.fields:
        getter = getattr(obj, f.key, None)
        if (
            getter is None
            or f.kind == REF
            or f.default is None
            or f.key == overrides.SENSOR
            or f.key == "endUseSubcategory"
        ):
            continue  # FanConstantVolume returns "" for the subcategory General
        value = _plain(getter())
        assert value == (pytest.approx(f.default) if isinstance(value, float) else f.default), f.key


def test_setters_accept_defaults_and_choices(fresh):
    t, obj = fresh
    for f in (f for f in t.fields if f.key != overrides.SENSOR):  # the compiler looks for the node
        for value in (f.default, *f.choices):
            if value is not None:
                assert getattr(obj, f.setter)(value) is not False, (f.key, value)


def test_autosize_switches_back(fresh):
    t, obj = fresh
    for f in (f for f in t.fields if f.kind == AUTOCALC):
        getattr(obj, f.setter)(2 if f.whole else 0.5)
        getattr(obj, f.auto_setter)()
        if f.auto_setter.startswith("reset"):  # a limit that is off
            assert not getattr(obj, f.key)().is_initialized(), f.key
            continue
        suffix = "Autosized" if f.auto_setter.startswith("autosize") else "Autocalculated"
        assert getattr(obj, "is" + f.setter[3:] + suffix)(), f.key


def test_fields_are_consistent():
    for t in TYPES.values():
        keys = [f.key for f in t.fields]
        assert len(keys) == len(set(keys)), t.name
        assert set(t.main) <= set(keys) and len(t.main) <= 4, t.name
        for f in t.fields:
            assert (f.kind == REF) == bool(f.ref) and (f.kind == ENUM) == bool(f.choices), (t.name, f.key)
            assert (f.kind == AUTOCALC) == bool(f.auto_setter), (t.name, f.key)
            assert f.kind != ENUM or f.default is None or f.default in f.choices, (t.name, f.key)
            assert not any(c in "23456789" for c in f.unit), f.unit  # m³, not m3


def test_types_are_consistent():
    for t in TYPES.values():
        assert (t.role == C.OWNED) == bool(t.owners), t.name
        assert (t.group in overrides.GROUPS) != bool(t.owners), t.name
        assert t.places or t.role in (C.LOOP, C.OWNED) or t.name in C.built_in(), f"{t.name} fits nowhere"
        assert all(p.default in p.allowed for p in t.parts), t.name
        assert all(name in TYPES for _socket, name in t.partners), t.name


def test_every_allowed_part_can_be_built_in():
    for t in TYPES.values():
        for p in t.parts:
            for name in p.allowed:
                model = openstudio.model.Model()
                part = factory.create(openstudio, model, name)
                host = factory.create(openstudio, model, t.name, {p.key: part})
                assert _plain(getattr(host, p.getter)()).handle() == part.handle(), (t.name, p.key, name)


def test_places():
    assert set(TYPES["CoilHeatingWater"].places) >= {C.AIR_SUPPLY, C.PLANT_DEMAND}
    assert TYPES["BoilerHotWater"].places == (C.PLANT_SUPPLY,)
    assert TYPES["HeatExchangerAirToAirSensibleAndLatent"].places == (C.OUTDOOR_STREAM, C.RELIEF_STREAM)
    assert TYPES["AirTerminalSingleDuctVAVReheat"].places == (C.AIR_DEMAND,)
    assert TYPES["ZoneHVACFourPipeFanCoil"].places == (C.ZONE,)


def test_water_coil_controller_needs_a_plant():
    model = openstudio.model.Model()
    coil = factory.create(openstudio, model, "CoilHeatingWater")
    assert factory.owned(coil, "ControllerWaterCoil") is None
    openstudio.model.PlantLoop(model).addDemandBranchForComponent(coil)
    coil.addToNode(openstudio.model.AirLoopHVAC(model).supplyOutletNode())
    assert factory.owned(coil, "ControllerWaterCoil") is not None


def test_owned_types():
    assert [t.name for t in C.owned_by("PlantLoop")] == ["SizingPlant"]
    assert [t.name for t in C.owned_by("CoilCoolingWater")] == ["ControllerWaterCoil"]


def test_default_value_of_unset_fields():
    boiler = TYPES["BoilerHotWater"]
    assert boiler.field("nominalCapacity").auto and boiler.field("nominalCapacity").default_value == 0.0
    assert boiler.field("normalizedBoilerEfficiencyCurve").default_value == ""
    assert boiler.field("nominalThermalEfficiency").default_value == 0.8
    assert boiler.field("nothing") is None


def test_curves():
    kinds = C.curve_types()
    assert "CurveBiquadratic" in kinds and "TableLookup" not in kinds
    assert [t.variables for t in kinds.values()] == sorted(t.variables for t in kinds.values())
    fields = [f for t in TYPES.values() for f in t.fields if f.ref == "curve"]
    assert set(kinds) == {k for f in fields for k in f.curves}, "a kind nothing takes, or an unknown one"
    for f in fields:
        assert not f.curve or f.curve in f.curves, f.key
        assert all(kinds[f.curve].field(k) for k, _v in f.curve_values), f.key
    limit = kinds["CurveBiquadratic"].field("minimumCurveOutput")
    assert limit.auto and limit.auto_setter == "resetMinimumCurveOutput"  # 0 is a limit, not set is none


def test_field_of():
    assert C.field_of("PlantLoop", "SizingPlant.loopType") is C.types()["SizingPlant"].field("loopType")
    assert C.field_of("BoilerHotWater", "fuelType").key == "fuelType"
    assert C.field_of("BoilerHotWater", "Nothing.fuelType") is None and C.field_of("Mixer", "fuelType") is None


def test_operation_types():
    assert TYPES["AvailabilityManagerNightCycle"].places == (C.AIR_CONTROLS,)
    assert TYPES["AvailabilityManagerScheduled"].places == (C.AIR_CONTROLS, C.PLANT_CONTROLS)
    load, humidity = (TYPES[f"PlantEquipmentOperation{x}"] for x in ("HeatingLoad", "OutdoorRelativeHumidity"))
    assert load.places == (C.PLANT_CONTROLS,) and (load.limits, load.unit) == ((0, 1e9), "W")
    assert (humidity.limits, humidity.unit) == ((0, 100), "%")
    loops = openstudio.model.PlantLoop, openstudio.model.AirLoopHVAC
    assert all(hasattr(x, m) for x in loops for m in overrides.SENSOR_PLACES.values() if m)
