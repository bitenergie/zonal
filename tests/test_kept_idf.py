"""What OpenStudio loses of an EnergyPlus .idf comes back on .idf export (`core/osm/kept_idf.py`, `idf_repair.py`)."""

import re

import pytest

from test_blender_kept import export, messages  # noqa: F401  (fixture)

openstudio = pytest.importorskip("openstudio")
K = pytest.importorskip("zonal.core.osm.kept_idf")
IDD = openstudio.IddFileType("EnergyPlus")
MORE = """
UtilityCost:Tariff, Power, Electricity:Facility, kWh, , , , , , , , , , , ;
UtilityCost:Charge:Simple, Flat, Power, totalEnergy, Annual, EnergyCharges, 0.2;
ZoneList, Every Zone, Thermal Zone 1;
ElectricEquipment, Fridge, Every Zone, Always On, EquipmentLevel, 100;
Schedule:Constant, Always On, , 1;
ZoneEarthtube, Thermal Zone 1, Always On, 0.1, 5, 30, 1, Natural, 0, 1, 0.1, 0.01, 10, 1.5, 0.5, HeavyAndSaturated, 15, 6, 10;
EnergyManagementSystem:Sensor, Warmth, Thermal Zone 1, Zone Mean Air Temperature;
EnergyManagementSystem:Program, Look, SET x = Warmth;
EnergyManagementSystem:ProgramCallingManager, Caller, BeginTimestepBeforePredictor, Look;
"""


def objects(path) -> dict[str, list[list[str]]]:
    found = {}
    for o in openstudio.IdfFile.load(openstudio.path(str(path)), IDD).get().objects():
        found.setdefault(o.iddObject().name(), []).append(K._plain(o).fields)
    return found


def named(path, kind, name) -> list[str] | None:
    return next((o for o in objects(path).get(kind, ()) if o[0].casefold() == name.casefold()), None)


@pytest.fixture
def idf(tmp_path):
    """Writes the example model of OpenStudio, with systems, as an .idf with more objects."""

    def write(more="", change=lambda text: text, model=None):
        path = tmp_path / "in.idf"
        workspace = openstudio.energyplus.ForwardTranslator().translateModel(model or openstudio.model.exampleModel())
        workspace.save(openstudio.path(str(path)), True)
        path.write_text(change(path.read_text(encoding="utf-8")) + more, encoding="utf-8")
        return path

    return write


@pytest.fixture
def travel(clean_scene, tmp_path):
    """Imports a file, changes the scene and exports it again."""

    def run(path, change=lambda scene: None):
        out = tmp_path / "out.idf"
        assert clean_scene.ops.import_scene.openstudio_idf(filepath=str(path)) == {"FINISHED"}
        change(clean_scene.context.scene)
        assert clean_scene.ops.export_scene.openstudio_idf(filepath=str(out)) == {"FINISHED"}
        return out

    return run


def test_everything_comes_back(idf, travel):
    path = idf(MORE, lambda text: re.sub(r"\nLifeCycleCost:[^;]*;", "", text))
    before, after = objects(path), objects(travel(path))
    assert "left out" not in messages()
    for kind in ("AirLoopHVAC", "Branch", "Coil:Heating:Fuel", "ZoneHVAC:EquipmentConnections", "UtilityCost:Tariff"):
        assert len(after[kind]) == len(before[kind]), kind
    for kind in ("ZoneEarthtube", "EnergyManagementSystem:Sensor", "ElectricEquipment"):
        assert len(after[kind]) == len(before[kind]), kind
    assert not any(kind.startswith("LifeCycleCost") for kind in after)  # EnergyPlus crashes with it and a tariff


def test_systems_come_back_as_a_whole(idf, travel, clean_scene):
    """Without a zone they refer to there is none of them, instead of a part."""

    def remove(scene):
        for obj in list(scene.objects):
            clean_scene.data.objects.remove(obj)
        clean_scene.ops.mesh.primitive_cube_add()

    after = objects(travel(idf(MORE), remove))
    assert "its HVAC systems are left out" in messages() and "control programs (EMS) are left out" in messages()
    assert "AirLoopHVAC" not in after and "Branch" not in after
    assert not any(kind.startswith("EnergyManagementSystem") for kind in after)


def test_other_version(idf, travel):
    """The fields of its objects can mean something else."""
    path, seen = idf(MORE, lambda text: text.replace(openstudio.energyPlusVersion()[:4], "24.2", 1)), []
    after = objects(travel(path, lambda scene: seen.append(messages())))
    assert "IDFVersionUpdater" in seen[0] and "UtilityCost:Tariff" not in after


def test_setpoint_of_the_scene_wins(idf, travel):
    def change(scene):
        zone = scene.zonal.thermal_zone[0]
        zone.heatingSetpoint = "Warm"

    more = "ScheduleTypeLimits, Degrees, , , Continuous, Temperature;\nSchedule:Constant, Warm, Degrees, 23;\n"
    path = travel(idf(MORE + more), change)
    kind, name = objects(path)["ZoneControl:Thermostat"][0][3:5]
    assert named(path, kind, name)[1:] == ["Warm", "Medium Office Cooling Setpoint Schedule"]


def test_only_in_an_idf(idf, travel, export):  # noqa: F811
    travel(idf(MORE))
    export()
    assert "EnergyPlus objects are left out: only an .idf can have them" in messages()


def test_run_periods(idf, travel):
    """OpenStudio reads one at most, and loses its first weekday and the holidays."""
    more = "RunPeriod, Winter, 1, 14, , 1, 15, , Tuesday, Yes, Yes;\nRunPeriod, Summer, 7, 7, , 7, 8, , Monday, Yes;\n"
    path = idf(more, lambda text: text.replace("RunPeriod,", "CommentOnly,", 1) if "\nRunPeriod," in text else text)
    periods = objects(travel(path))["RunPeriod"]
    assert [p[0] for p in periods] == ["Winter", "Summer"] and periods[0][7:9] == ["Tuesday", "Yes"]


# --- repairs


def test_heat_source(idf):
    from zonal.core.osm import osm_reader

    more = """
Construction, Heated Slab, Layer A, Layer B, Layer A, Layer B;
ConstructionProperty:InternalHeatSource, Pipes, Heated Slab, 3, 3, 1, 0.15;
Material, Layer A, Rough, 0.1, 1, 2000, 900;
Material, Layer B, Rough, 0.05, 1, 2000, 900;
"""

    def use(text):
        first = text.index("\nBuildingSurface:Detailed,")
        end = text.index(";", first)
        lines = text[first:end].split("\n")
        lines[4] = "  Heated Slab,"
        return text[:first] + "\n".join(lines) + text[end:]

    text = osm_reader.read_idf(idf(more, use))["text"]
    assert text.count("OS:Construction:InternalSource,") == 1
    model = openstudio.osversion.VersionTranslator().loadModelFromString(text).get()
    made = model.getConstructionWithInternalSources()[0]
    assert made.nameString() == "Heated Slab" and made.sourcePresentAfterLayerNumber() == 3


def test_floor_outdoors_that_names_itself():
    from zonal.core.osm import idf_repair

    model = openstudio.model.exampleModel()
    surface = model.getSurfaces()[0]
    surface.setOutsideBoundaryCondition("Adiabatic")
    text = f"BuildingSurface:Detailed,{surface.nameString()},Floor,,Z,,Outdoors,{surface.nameString()},NoSun,NoWind;"
    file = openstudio.IdfFile(IDD)
    file.addObject(openstudio.IdfObject.load(text).get())
    idf_repair.repair(file, model)
    assert surface.outsideBoundaryCondition() == "Outdoors"
    assert (surface.sunExposure(), surface.windExposure()) == ("NoSun", "NoWind")


def test_spelling_of_surface_types():
    from zonal.core.osm import osm_reader

    assert osm_reader._surface_type("GLASSDOOR") == "GlassDoor"
    assert osm_reader._surface_type("wall") == "Wall"


# --- single steps


def extra(text):
    kind, *values = (v.strip() for v in text.split(","))
    return K.Extra(kind, values)


def test_loss_as_text():
    loss = K.Loss(
        [extra("Zone, A, 1")], [["Fan", "f"]], [("People", "P", 9, "Büro")], ["A"], setpoints={"A": ["h", ""]}
    )
    back = K.Loss.loads(loss.dumps())
    assert [o.text() for o in back.objects] == [o.text() for o in loss.objects]
    assert [list(b) for b in back.blanks] == [["People", "P", 9, "Büro"]] and back.setpoints == loss.setpoints


def test_loads_with_another_number():
    """OpenStudio does not want the name of a zone twice."""
    a, b = extra("People, Hall_2, Hall_2, S, people, 3"), extra("People, Hall_3, Hall_2 Space, S, People, 3, , , 0.3")
    assert K._renumbered(a, b)
    assert not K._renumbered(a, extra("People, Hall_3, Hall_3 Space, S, People, 3"))
    assert not K._renumbered(a, extra("People, Hall_3, Hall_2 Space, S, People, 4"))


def test_lists_lose_what_is_gone():
    kept, dropped = K._complete(
        openstudio,
        [extra("Zone, A")],
        [extra("ZoneList, L, A, B"), extra("ZoneList, M, B"), extra("ZoneGroup, G, M, 1")],
        [],
    )
    assert [o.fields for o in kept] == [["L", "A"]] and [o.fields[0] for o in dropped] == ["M", "G"]


def test_names_the_file_does_not_define():
    group = extra("ZoneGroup, G, M, 1")
    assert K._complete(openstudio, [], [group], ["M"]) == ([group], [])


def test_setpoints_changed_in_zonal():
    listed = extra("ZoneControl:Thermostat, T, All, Type, ThermostatSetpoint:SingleHeating, Warm")
    made = K._set_thermostats([listed], [extra("ZoneList, All, A, B")], {"b": ["Heat", "Cool"]})
    assert [o.fields[:2] for o in made[:2]] == [["A T", "A"], ["B T", "B"]]
    assert made[0].fields[2:] == listed.fields[2:]
    assert made[1].fields[2:] == ["Thermostat Type 4", "ThermostatSetpoint:DualSetpoint", "B Setpoints"]
    assert [o.fields for o in made[2:]] == [["Thermostat Type 4", "", "4"], ["B Setpoints", "Heat", "Cool"]]
    single = K._set_thermostats([extra("ZoneControl:Thermostat, T, A, Type")], [], {"a": ["", "Cool"]})
    assert single[0].fields[0] == "T" and single[2].type == "ThermostatSetpoint:SingleCooling"


def test_loads_of_lists_in_programs():
    """EnergyPlus names them after the space as soon as there is one."""
    actuator = extra("EnergyManagementSystem:Actuator, X, A Lamps, Lights, Electricity Rate")
    objects = [extra("Space, A Space, A"), extra("ZoneList, All, A"), extra("Lights, Lamps, All, S")]
    K._name_loads(openstudio, objects, [actuator])
    assert actuator.fields[1] == "A Space Lamps"


def test_values_openstudio_empties():
    file = openstudio.IdfFile(IDD)
    for text in ("People, P, Z, S, People, 3;", "Schedule:Constant, Busy, , 100;"):
        file.addObject(openstudio.IdfObject.load(text).get())
    K._fill(openstudio, file, [("People", "P", 9, "Busy"), ("People", "P", 4, "7"), ("People", "P", 14, "Gone")], {})
    people = K._plain(next(o for o in file.objects() if o.iddObject().name() == "People")).fields
    assert people[9] == "Busy" and people[4] == "3" and "Gone" not in people


def test_unreadable_objects():
    """One object OpenStudio finds invalid makes it refuse the file; a second run period confuses it."""
    file = openstudio.IdfFile(IDD)
    for text in (
        "Zone, A;",
        "Timestep, 700;",
        "RunPeriod, A, 1, 1, , 2, 1;",
        "RunPeriod, B, 1, 1, , 2, 1;",
        "Boiler:HotWater, B;",
    ):
        file.addObject(openstudio.IdfObject.load(text).get())
    taken = [o.iddObject().name() for o in K.without_unreadable(openstudio, file)]
    assert taken == ["Timestep", "RunPeriod", "Boiler:HotWater"]


def repaired(model, text):
    """`model` after the repair with the objects of `text`."""
    from zonal.core.osm import idf_repair

    file = openstudio.IdfFile(IDD)
    for part in text.split(";")[:-1]:
        file.addObject(openstudio.IdfObject.load(f"{part.strip()};").get())
    idf_repair.repair(file, model)
    return model


def test_copy_of_a_construction_with_a_heat_source():
    """OpenStudio makes "<name> 1" for the surfaces: they get the original back. A construction of the file stays."""
    model = openstudio.model.Model()
    made = {}
    for name in ("Slab", "Slab 1", "Slab 2"):
        made[name] = openstudio.model.ConstructionWithInternalSource(model)
        made[name].setName(name)
        material = openstudio.model.StandardOpaqueMaterial(model)
        made[name].setLayers(openstudio.model.MaterialVector([material] * 4))
    points = [openstudio.Point3d(*p) for p in ((0, 0, 0), (0, 4, 0), (4, 4, 0), (4, 0, 0))]
    surface = openstudio.model.Surface(openstudio.Point3dVector(points), model)
    surface.setConstruction(made["Slab 1"])
    repaired(
        model,
        "Construction, Slab 2, L;"
        "ConstructionProperty:InternalHeatSource, Lost, Nowhere, 1, 1, 1, 0.15;"
        "ConstructionProperty:InternalHeatSource, Pipes, Slab, 2, 3, 1, 0.15;",
    )
    assert surface.construction().get().nameString() == "Slab"
    assert {c.nameString() for c in model.getConstructionWithInternalSources()} == {"Slab", "Slab 2"}
    slab = model.getConstructionWithInternalSourceByName("Slab").get()
    assert slab.sourcePresentAfterLayerNumber() == 2
    assert slab.temperatureCalculationRequestedAfterLayerNumber() == 3


def test_exposed_perimeter():
    model = openstudio.model.exampleModel()
    floor = next(s for s in model.getSurfaces() if s.surfaceType() == "Floor")
    floor.setAdjacentFoundation(openstudio.model.FoundationKiva(model))
    exposed = floor.createSurfacePropertyExposedFoundationPerimeter("ExposedPerimeterFraction", 0.9).get()
    repaired(
        model,
        f"SurfaceProperty:ExposedFoundationPerimeter, {floor.nameString()}, ExposedPerimeterFraction, , 0.25;",
    )
    assert exposed.exposedPerimeterFraction() == 0.25
