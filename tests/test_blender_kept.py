"""What Zonal cannot represent of an imported model comes back on export (`core/osm/kept.py`, `blender/data/kept.py`)."""

from collections import Counter
from dataclasses import replace
from types import SimpleNamespace

import pytest

openstudio = pytest.importorskip("openstudio")
osm = openstudio.model


def load(path):
    return openstudio.osversion.VersionTranslator().loadModel(openstudio.path(str(path))).get()


def counts(model) -> Counter:
    return Counter(o.iddObject().name() for o in model.objects())


def messages() -> str:
    from zonal.blender import preferences

    return "\n".join(preferences.LAST_MESSAGES)


@pytest.fixture
def source(tmp_path):
    """The example model of OpenStudio with things Zonal has no fields for."""
    m = osm.exampleModel()
    zone, space = m.getThermalZones()[0], m.getSpaceByName("Space 1").get()
    ground = osm.PlantLoop(m)
    ground.setName("Ground")
    bores = osm.GroundHeatExchangerVertical(m)
    bores.setName("Bores")
    bores.setNumberofBoreHoles(12)
    bores.removeAllGFunctions()
    bores.addGFunction(-10.0, 1.5)
    bores.addGFunction(0.0, 9.0)
    ground.addSupplyBranchForComponent(bores)
    chilled = osm.PlantLoop(m)
    chilled.setName("Chilled")
    central = osm.CentralHeatPumpSystem(m)
    central.setName("Central")
    chilled.addSupplyBranchForComponent(central)
    sensor = osm.EnergyManagementSystemSensor(m, "Zone Mean Air Temperature")
    sensor.setName("Warmth")
    sensor.setKeyName(zone.nameString())
    program = osm.EnergyManagementSystemProgram(m)
    program.setName("Program")
    program.addLine("SET x = Warmth")
    loop = m.getAirLoopHVACs()[0]
    for name, key in (
        ("Air System Outdoor Air Flow Fraction", loop),
        ("System Node Temperature", loop.supplyOutletNode()),
    ):
        variable = osm.OutputVariable(name, m)
        variable.setKeyValue(key.nameString())
    load_ = osm.ElectricEquipment(osm.ElectricEquipmentDefinition(m))
    load_.setName("Printer Room")
    load_.setSpace(space)
    space.additionalProperties().setFeature("owner", "Ada")
    air = osm.DesignSpecificationOutdoorAir(m)
    air.setName("Much Air")
    m.getSpaceByName("Space 2").get().setDesignSpecificationOutdoorAir(air)
    surface(m, "Surface 1").setViewFactortoGround(0.37)
    m.getSimulationControl().setMaximumNumberofWarmupDays(77)
    m.getSizingParameters().setHeatingSizingFactor(1.77)
    zone.sizingZone().setZoneCoolingDesignSupplyAirTemperature(13.3)
    path = tmp_path / "in.osm"
    m.save(openstudio.path(str(path)), True)
    return path


def surface(model, name):
    return model.getSurfaceByName(name).get()


@pytest.fixture
def scene(clean_scene, source):
    clean_scene.ops.import_scene.openstudio_osm(filepath=str(source))
    return clean_scene.context.scene


@pytest.fixture
def export(clean_scene, tmp_path):
    def run():
        out = tmp_path / "out.osm"
        assert clean_scene.ops.export_scene.openstudio_osm(filepath=str(out), use_selection=False) == {"FINISHED"}
        return load(out)

    return run


def test_unknown_values_come_back(scene, source, export):
    before, m = load(source), export()
    a, b = counts(before), counts(m)
    groups = {"OS:ShadingSurfaceGroup", "OS:InteriorPartitionSurfaceGroup"}  # the builder joins them
    assert not {k: (n, b[k]) for k, n in a.items() if b[k] < n and k not in groups}
    assert m.getSimulationControl().maximumNumberofWarmupDays() == 77
    assert m.getSizingParameters().heatingSizingFactor() == 1.77
    zone = m.getThermalZones()[0]
    assert zone.sizingZone().zoneCoolingDesignSupplyAirTemperature() == pytest.approx(13.3)
    assert zone.thermostatSetpointDualSetpoint().is_initialized()
    assert surface(m, "Surface 1").viewFactortoGround().get() == pytest.approx(0.37)
    space = m.getSpaceByName("Space 1").get()
    assert "Printer Room" in [e.nameString() for e in space.electricEquipment()]
    assert space.additionalProperties().getFeatureAsString("owner").get() == "Ada"
    assert m.getEnergyManagementSystemSensorByName("Warmth").get().keyName() == zone.nameString()
    assert "Warmth" in "".join(m.getEnergyManagementSystemProgramByName("Program").get().lines())


def test_systems_get_their_values_back(scene, export):
    assert "CentralHeatPumpSystem has no node, kept for the export: Central" in messages()
    m = export()
    bores = m.getGroundHeatExchangerVerticals()[0]
    assert [(g.lnValue(), g.gValue()) for g in bores.gFunctions()] == [(-10.0, 1.5), (0.0, 9.0)]
    central = m.getCentralHeatPumpSystemByName("Central").get()
    assert central.plantLoop().get().nameString() == "Chilled"
    managers = m.getSetpointManagerMixedAirs()
    assert len(managers) == 4 and all(x.setpointNode().is_initialized() for x in managers)


def test_output_variables_follow_new_names(scene, source, export):
    """Zonal names components itself where OpenStudio had numbered them."""
    m = export()
    loop = m.getAirLoopHVACs()[0]
    assert loop.nameString() != load(source).getAirLoopHVACs()[0].nameString()
    asked = [(v.variableName(), v.keyValue()) for v in m.getOutputVariables()]
    assert ("Air System Outdoor Air Flow Fraction", loop.nameString()) in asked
    assert ("System Node Temperature", loop.supplyOutletNode().nameString()) in asked


def test_changes_in_zonal_win(scene, clean_scene, export):
    tree = scene.zonal.hvac_tree
    node = next(n for n in tree.nodes if n.bl_idname.endswith("GroundHeatExchangerVertical"))
    group = next(g for _t, g in node.field_groups())
    group.numberofBoreHoles = 20
    ob = clean_scene.data.objects["Surface 1"]
    ob.zonal.constructionName = "Interior Wall"
    m = export()
    assert surface(m, "Surface 1").construction().get().nameString() == "Interior Wall"
    assert not surface(m, "Surface 1").isConstructionDefaulted()
    bores = m.getGroundHeatExchangerVerticals()[0]
    assert bores.numberofBoreHoles().get() == 20 and len(bores.gFunctions()) == 2


def test_inherited_constructions_stay_inherited(scene, source, export):
    m = export()
    for s in load(source).getSurfaces():
        assert surface(m, s.nameString()).isConstructionDefaulted() == s.isConstructionDefaulted()


def test_loads_of_a_deleted_room(scene, clean_scene, export):
    col = clean_scene.data.collections["Space 1"]
    clean_scene.data.batch_remove([*col.objects])
    clean_scene.data.collections.remove(col)
    m = export()
    assert "in.osm: left out, as what they belong to is gone:" in messages() and "ElectricEquipment" in messages()
    assert not m.getElectricEquipmentByName("Printer Room").is_initialized()


def test_file_imported_twice(scene, clean_scene, source, export):
    clean_scene.ops.import_scene.openstudio_osm(filepath=str(source))
    assert len(scene.zonal.kept) == 2
    m = export()
    rooms = {
        e.space().get().nameString() for e in m.getElectricEquipments() if e.nameString().startswith("Printer Room")
    }
    assert len(rooms) == 2 and "Space 1" in rooms
    seen = [s.viewFactortoGround().get() for s in m.getSurfaces() if s.viewFactortoGround().is_initialized()]
    assert len(seen) == 2


def test_rounds_add_nothing(clean_scene, source, tmp_path):
    found, path = [], source
    for i in range(3):
        clean_scene.ops.wm.read_factory_settings(use_empty=True)
        clean_scene.ops.import_scene.openstudio_osm(filepath=str(path))
        path = tmp_path / f"round{i}.osm"
        clean_scene.ops.export_scene.openstudio_osm(filepath=str(path), use_selection=False)
        found.append(counts(load(path)))
    assert found[0] == found[1] == found[2]


def test_template_wins_by_name(clean_scene, source, export, tmp_path):
    t = osm.Model()
    material = osm.StandardOpaqueMaterial(t)
    slab = osm.Construction(t)
    slab.setName("Slab")
    slab.insertLayer(0, material)
    template = tmp_path / "template.osm"
    t.save(openstudio.path(str(template)), True)
    clean_scene.context.scene.zonal.template_path = str(template)
    clean_scene.ops.import_scene.openstudio_osm(filepath=str(source))
    assert "the scene has others of the same name already, which are used: Slab" in messages()
    m = export()
    assert m.getConstructionByName("Slab").get().numLayers() == 1
    assert m.getSimulationControl().maximumNumberofWarmupDays() == 77


def test_other_system_exported(scene, export):
    """The tree of the file is a variant then: nothing of its systems is put back."""
    scene.zonal.hvac_tree = None
    m = export()
    assert not m.getCentralHeatPumpSystems() and not m.getGroundHeatExchangerVerticals()
    assert m.getElectricEquipmentByName("Printer Room").is_initialized()


def test_forget_and_do_not_keep(scene, clean_scene, source, export):
    assert clean_scene.ops.scene.zonal_remove_kept(index=0) == {"FINISHED"}
    assert not scene.zonal.kept
    assert not export().getElectricEquipmentByName("Printer Room").is_initialized()
    clean_scene.ops.import_scene.openstudio_osm(filepath=str(source), keep_unknown=False)
    assert not scene.zonal.kept


def test_saved_with_the_file(scene, clean_scene, export, tmp_path):
    from zonal.core.osm import kept

    path = tmp_path / "saved.blend"
    clean_scene.ops.wm.save_as_mainfile(filepath=str(path))
    clean_scene.ops.wm.open_mainfile(filepath=str(path))
    kept._files.clear()
    assert export().getElectricEquipmentByName("Printer Room").is_initialized()


def test_script_result_replaces_the_file(scene, clean_scene, export):
    from zonal.blender.panels import scripts

    context = clean_scene.context
    src = scripts._scene_model(context)
    src.model.getElectricEquipmentByName("Printer Room").get().remove()
    src.model.getSimulationControl().setMaximumNumberofWarmupDays(50)
    src.model.getGroundHeatExchangerVerticals()[0].setGroundThermalConductivity(1.23)
    op = SimpleNamespace(report=lambda *_a: None)
    scripts.replace_scene(op, context, src, src.model, "My Script")
    assert [k.name for k in scene.zonal.kept] == ["My Script"]
    m = export()
    assert not m.getElectricEquipmentByName("Printer Room").is_initialized()
    assert m.getSimulationControl().maximumNumberofWarmupDays() == 50
    assert m.getGroundHeatExchangerVerticals()[0].groundThermalConductivity().get() == pytest.approx(1.23)
    assert m.getCentralHeatPumpSystemByName("Central").get().plantLoop().is_initialized()


def test_idf(clean_scene, source, export, tmp_path):
    path = tmp_path / "in.idf"
    openstudio.energyplus.ForwardTranslator().translateModel(load(source)).save(openstudio.path(str(path)), True)
    clean_scene.ops.import_scene.openstudio_idf(filepath=str(path))
    assert "objects of the .idf: they come back when you export an .idf" in messages()
    m = export()
    assert m.getElectricEquipments()
    assert m.getSimulationControl().maximumNumberofWarmupDays() == 77


def test_large_models(clean_scene, source, export, monkeypatch):
    """They are loaded as text in between (`load_surfaces`), which replaces the model."""
    from zonal.blender.io import exporters

    made = exporters.build_options
    monkeypatch.setattr(exporters, "build_options", lambda *a, **k: replace(made(*a, **k), bulk_surfaces=0))
    clean_scene.ops.import_scene.openstudio_osm(filepath=str(source))
    test_unknown_values_come_back(None, source, export)


def test_file_of_an_older_openstudio(source):
    from zonal.core.osm import kept

    text = source.read_text(encoding="utf-8")
    now = openstudio.openStudioVersion()
    assert now in text
    older = kept._read(openstudio, text.replace(now, "3.9.0", 1))
    assert {o.name for o in older.values() if o.type == "OS_Space"} >= {"Space 1", "Space 2"}
    with pytest.raises(RuntimeError, match="cannot be read"):
        kept._read(openstudio, "no model")


def test_component_whose_loop_is_gone(scene, export):
    tree = scene.zonal.hvac_tree
    gone = [n for n in tree.nodes if "Chilled" in (n.name, n.label) or getattr(n, "component_name", "") == "Chilled"]
    assert gone, [(n.bl_idname, n.name, n.label) for n in tree.nodes]
    for n in gone:
        tree.nodes.remove(n)
    m = export()
    assert "Central could not be connected again" in messages()
    assert not m.getCentralHeatPumpSystemByName("Central").is_initialized()
    assert m.getGroundHeatExchangerVerticals()


@pytest.fixture
def founded(clean_scene, tmp_path):
    """A floor on a foundation, which Zonal does not know."""
    m = osm.exampleModel()
    kiva = osm.FoundationKiva(m)
    kiva.setName("Footing")
    floor = next(s for s in m.getSurfaces() if s.surfaceType() == "Floor")
    assert floor.setAdjacentFoundation(kiva)
    path = tmp_path / "in.osm"
    m.save(openstudio.path(str(path)), True)
    clean_scene.ops.import_scene.openstudio_osm(filepath=str(path))
    return floor.nameString()


def test_foundation_comes_back(founded, export):
    m = export()
    floor = surface(m, founded)
    assert floor.outsideBoundaryCondition() == "Foundation"
    assert floor.adjacentFoundation().get().nameString() == "Footing"


def test_foundation_of_a_floor_that_has_none_any_more(founded, clean_scene, export):
    clean_scene.data.objects[founded].zonal.outsideBoundaryCondition = "Ground"
    m = export()
    floor = surface(m, founded)
    assert floor.outsideBoundaryCondition() == "Ground" and not floor.adjacentFoundation().is_initialized()
