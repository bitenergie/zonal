"""Design days of .ddy files: both field orders, choice, use in a model."""

import pytest

from zonal.core.osm import ddy

HEAD = "! made up\nSite:Location,\n  Town, 47.5, 8.5, 1, 400;\n"


def new_day(name, kind="WinterDesignDay", dry=-10, wet=-10, solar="ASHRAEClearSky, , , , , 0.0"):
    """A design day as EnergyPlus 7 and later write it."""
    return f""" SizingPeriod:DesignDay,
  {name},     !- Name; with a semicolon
         1,      !- Month
        21,      !- Day of Month
  {kind},!- Day Type
     {dry},      !- Maximum Dry-Bulb Temperature {{C}}
       8.5,      !- Daily Dry-Bulb Temperature Range {{C}}
 DefaultMultipliers, , Wetbulb, {wet}, , , , ,
     97342.,      !- Barometric Pressure {{Pa}}
        1.7, 100, No, Yes, No, {solar};
"""


def old_day(name, dry=31.5, wet=19.0):
    """A design day in the order of EnergyPlus 6 and earlier."""
    return f"SizingPeriod:DesignDay,\n {name}, {dry}, 12.9, {wet}, 101301., 2.2, 340, 0.00, 0, 0, 21, 7, SummerDesignDay, 0, Wetbulb;\n"


NAMES = ("Ann Htg 99.6% Condns DB", "Ann Htg 99% Condns DB", "Ann Clg .4% Condns DB=>MWB", "Ann Clg 1% Condns DB=>MWB")


def test_both_orders_give_the_same_values():
    new, old = ddy.parse(HEAD + new_day("A") + old_day("B"))
    assert (new["name"], new["month"], new["day"], new["dayType"]) == ("A", 1, 21, "WinterDesignDay")
    assert (new["maxDryBulb"], new["wetBulb"], new["pressure"], new["windSpeed"]) == (-10, -10, 97342, 1.7)
    assert (new["rain"], new["snow"], new["solar"]) == (False, True, "ASHRAEClearSky")
    assert (old["name"], old["month"], old["day"], old["dayType"]) == ("B", 7, 21, "SummerDesignDay")
    assert (old["maxDryBulb"], old["range"], old["wetBulb"], old["pressure"]) == (31.5, 12.9, 19, 101301)
    assert (old["windDirection"], old["clearness"], old["humidityType"]) == (340, 0, "Wetbulb")


def test_damaged_entries_are_left_out():
    assert ddy.parse("SizingPeriod:DesignDay, A, x, y, WinterDesignDay, 3, 4;") == []
    assert ddy.parse("SizingPeriod:DesignDay, A, 1, 21, WinterDesignDay, 3;") == []  # no pressure
    assert ddy.parse("") == []


def test_choice():
    days = ddy.parse("".join(new_day(f"Town {n}") for n in NAMES))
    assert [d["name"] for d in ddy.chosen(days)] == ["Town " + NAMES[0], "Town " + NAMES[2]]
    assert len(ddy.chosen(days, everything=True)) == 4
    other = ddy.parse(new_day("Hot") + new_day("Cold"))
    assert len(ddy.chosen(other)) == 2


def test_file(tmp_path):
    path = tmp_path / "a.ddy"
    assert ddy.read(str(path)) == ()
    path.write_bytes((HEAD + new_day("Zürich")).encode("latin-1"))
    assert len(ddy.read(str(path))) == 1


def test_days_in_a_model():
    openstudio = pytest.importorskip("openstudio")
    m = openstudio.model.Model()
    openstudio.model.DesignDay(m).setName("From the template")
    tau = new_day("Tau", "SummerDesignDay", 33, 20, "ASHRAETau, , , 0.45, 2.1")
    assert ddy.add_to_model(openstudio.model, m, ddy.parse(new_day("A") + old_day("B") + tau)) == []
    days = {d.nameString(): d for d in m.getDesignDays()}
    assert set(days) == {"A", "B", "Tau"}
    b = days["B"]
    assert (b.maximumDryBulbTemperature(), b.barometricPressure(), b.dayType()) == (31.5, 101301, "SummerDesignDay")
    assert b.wetBulbOrDewPointAtMaximumDryBulb().get() == 19
    assert (
        days["Tau"].solarModelIndicator() == "ASHRAETau"
        and days["Tau"].ashraeClearSkyOpticalDepthForBeamIrradiance() == 0.45
    )
    assert days["A"].snowIndicator() and not days["A"].rainIndicator()


def test_export_uses_the_file(tmp_path):
    pytest.importorskip("openstudio")
    from zonal.core.inspector import inspector_schema as K
    from zonal.core.osm.gltf_reader import GltfScene
    from zonal.core.osm.osm_builder import BuildOptions, build_model

    path = tmp_path / "a.ddy"
    path.write_text("".join(new_day(f"Town {n}") for n in NAMES), encoding="utf-8")

    def build(**values):
        store = K.dumps_model([{"type": "WeatherFile", "name": "Weather File", "values": values}])
        model, report = build_model(GltfScene([], {"zonalModel": store}, "Blender"), BuildOptions())
        return len(model.getDesignDays()), [w for w in report.warnings if "design day" in w]

    assert build(ddyPath=str(path)) == (2, [])
    assert build(ddyPath=str(path), allDesignDays=True) == (4, [])
    count, warnings = build(ddyPath=str(tmp_path / "none.ddy"))
    assert count == 0 and len(warnings) == 1
