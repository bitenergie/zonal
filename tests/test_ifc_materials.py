"""The IFC "Materials" and "Constructions" scripts on synthetic IFC2X3 / IFC4 / IFC4X3 files and on real ones."""

import os
from pathlib import Path

import pytest

openstudio = pytest.importorskip("openstudio")
pytest.importorskip("ifcopenshell")

from ifc_factory import IfcFactory
from zonal.core import scripts_core as sc
from zonal.core.osm.gltf_reader import Face, GltfScene
from zonal.core.osm.osm_builder import BuildOptions, build_model
from zonal.user_scripts.ifc import constructions as C
from zonal.user_scripts.ifc import materials as M
from zonal.user_scripts.ifc.layers import Materials
from zonal.user_scripts.ifc.source import IfcData, open_file

SCHEMAS = ["IFC2X3", "IFC4", "IFC4X3"]


def built_factory(schema="IFC4"):
    return IfcFactory(schema).build(boundaries=False)


def run(factory_or_path, name="Constructions", tmp_path=None):
    """(model, context) of one script run on a factory (written to disk) or a file."""
    path = factory_or_path
    if isinstance(factory_or_path, IfcFactory):
        path = factory_or_path.write(Path(tmp_path) / "model.ifc")
    model, ctx = openstudio.model.Model(), sc.ScriptContext()
    assert sc.get("IFC", name).execute(model, {"ifc_path": str(path)}, ctx), ctx.messages
    return model, ctx


def construction(model, name):
    found = model.getConstructionByName(name)
    assert found.is_initialized(), (name, sorted(c.nameString() for c in model.getConstructions()))
    return found.get()


def layer_names(model, name):
    return [x.nameString() for x in construction(model, name).layers()]


def opaque(model, name):
    return model.getStandardOpaqueMaterialByName(name).get()


def warnings(ctx):
    return [m.text for m in ctx.messages if m.level == "WARNING"]


def resistance(layer):
    if layer.to_StandardOpaqueMaterial().is_initialized():
        m = layer.to_StandardOpaqueMaterial().get()
        return m.thickness() / m.conductivity()
    if layer.to_AirGap().is_initialized():
        return layer.to_AirGap().get().thermalResistance()
    return layer.to_MasslessOpaqueMaterial().get().thermalResistance()


def wall(f, name, material, cls="IfcWall"):
    """One more element with a Body box 2 x 0.25 x 3 m and a material association."""
    rep = f.representation([f.box(0, 0, 0, 2, 0.25, 3)])
    element = f.product(cls, name, f.local(parent=f.storey_place), [rep])
    f.associate(element, material)
    return element


def test_scripts_registered():
    for name in ("Materials", "Constructions"):
        s = sc.get("IFC", name)
        assert (s.reads_scene, s.edits_geometry, s.produces_template, s.template_extra) == (False, False, True, True)


@pytest.mark.parametrize("schema", SCHEMAS)
def test_constructions(schema, tmp_path):
    model, ctx = run(built_factory(schema), tmp_path=tmp_path)
    forward = ["Plaster 15 mm", "Concrete 200 mm", "Insulation 100 mm"]
    assert layer_names(model, "Ext Wall") == forward
    assert layer_names(model, "Ext Wall Reversed") == forward[::-1]
    assert layer_names(model, "Int Wall") == ["Concrete 100 mm"]
    assert not model.getConstructionByName("Int Wall Reversed").is_initialized()
    assert layer_names(model, "Slab") == ["Concrete 200 mm"]
    m = opaque(model, "Insulation 100 mm")
    values = (m.thickness(), m.conductivity(), m.density(), m.specificHeat())
    assert values == pytest.approx((0.1, 0.035, 30, 1450))
    assert layer_names(model, "Window U=1.10") == ["Glazing U=1.10"]
    assert model.getSimpleGlazingByName("Glazing U=1.10").get().uFactor() == pytest.approx(1.1)
    assert layer_names(model, "Window") == ["Glazing"]
    assert [c.nameString() for c in model.getConstructionAirBoundarys()] == ["Air Wall"]
    assert not any("Missing or invalid" in w for w in warnings(ctx))


@pytest.mark.parametrize("schema", SCHEMAS)
def test_materials_script(schema, tmp_path):
    f = built_factory(schema)
    f.material("Unused id(abc-123)", 0.5, 500, 900)
    model, ctx = run(f, "Materials", tmp_path)
    assert {m.nameString() for m in model.getStandardOpaqueMaterials()} == {
        "Plaster 15 mm",
        "Concrete 200 mm",
        "Concrete 100 mm",
        "Insulation 100 mm",
        "Unused id(abc-123) 100 mm",
    }
    assert "abc-123" in opaque(model, "Unused id(abc-123) 100 mm").comment()
    assert model.getSimpleGlazingByName("Glazing U=1.10").is_initialized()
    assert not model.getConstructions()


def test_missing_values_one_warning(tmp_path):
    f = built_factory()
    bare = f.e("IfcMaterial", Name="Bare")
    odd = f.material("Odd", 0, 1000, 1)  # 0: not set; 1 J/kgK: implausible
    layers = [f.e("IfcMaterialLayer", Material=x, LayerThickness=100.0) for x in (bare, odd)]
    wall(f, "w", f.e("IfcMaterialLayerSet", MaterialLayers=layers, LayerSetName="Poor"))
    model, ctx = run(f, tmp_path=tmp_path)
    [text] = [w for w in warnings(ctx) if "Missing or invalid" in w]
    assert "Bare (conductivity, density, specific heat)" in text and "Odd (conductivity, specific heat)" in text
    m = opaque(model, "Odd 100 mm")
    assert (m.conductivity(), m.density(), m.specificHeat()) == pytest.approx((M.CONDUCTIVITY, 1000, 1000))


@pytest.mark.parametrize("schema", SCHEMAS)
def test_project_units(schema, tmp_path):
    f = built_factory(schema)
    gram = f.e("IfcSIUnit", UnitType="MASSUNIT", Name="GRAM")
    centimetre = f.e("IfcSIUnit", UnitType="LENGTHUNIT", Prefix="CENTI", Name="METRE")
    kilojoule = f.e("IfcSIUnit", UnitType="ENERGYUNIT", Prefix="KILO", Name="JOULE")
    kilogram = f.e("IfcSIUnit", UnitType="MASSUNIT", Prefix="KILO", Name="GRAM")
    kelvin = f.e("IfcSIUnit", UnitType="THERMODYNAMICTEMPERATUREUNIT", Name="KELVIN")

    def derived(kind, *parts):
        elements = [f.e("IfcDerivedUnitElement", Unit=u, Exponent=x) for u, x in parts]
        return f.e("IfcDerivedUnit", Elements=elements, UnitType=kind)

    assignment = f.file.by_type("IfcUnitAssignment")[0]
    assignment.Units = [
        *assignment.Units,
        derived("MASSDENSITYUNIT", (gram, 1), (centimetre, -3)),
        derived("SPECIFICHEATCAPACITYUNIT", (kilojoule, 1), (kilogram, -1), (kelvin, -1)),
    ]
    f.material("Imperial", 0.5, 2.4, 0.9)  # g/cm3, kJ/kgK
    data = IfcData(f.file)
    values = M.MaterialProperties(data).values(f.materials["Imperial"])
    assert values == pytest.approx({"ThermalConductivity": 0.5, "MassDensity": 2400, "SpecificHeatCapacity": 900})


def test_optical_and_database_pset(tmp_path):
    f = built_factory()
    m = f.materials["Plaster"]
    for pset, values in (
        ("Pset_MaterialOptical", {"ThermalIrEmissivityFront": 0.8, "SolarReflectanceFront": 0.3}),
        ("materialsdb.org_layer", {"id": "29C2DF1A"}),
    ):
        props = [f.e("IfcPropertySingleValue", Name=k, NominalValue=f.value(v)) for k, v in values.items()]
        f.e("IfcMaterialProperties", Name=pset, Properties=props, Material=m)
    model, _ctx = run(f, tmp_path=tmp_path)
    plaster = opaque(model, "Plaster 15 mm")
    assert plaster.thermalAbsorptance() == pytest.approx(0.8)
    assert plaster.solarAbsorptance() == pytest.approx(0.7)
    assert "29C2DF1A" in plaster.comment()


def test_optical_2x3(tmp_path):
    f = built_factory("IFC2X3")
    f.e("IfcOpticalMaterialProperties", Material=f.materials["Plaster"], ThermalIrEmissivityFront=0.75)
    model, _ctx = run(f, tmp_path=tmp_path)
    assert opaque(model, "Plaster 15 mm").thermalAbsorptance() == pytest.approx(0.75)


def test_air_membrane_and_zero_layers(tmp_path):
    f = built_factory()
    air = f.e("IfcMaterial", Name="Lame d'air")
    barrier = f.material("Air barrier", 0.2, 900, 1500)
    concrete = f.materials["Concrete"]

    def layer(material, thickness, **kw):
        return f.e("IfcMaterialLayer", Material=material, LayerThickness=float(thickness), **kw)

    layers = [
        layer(air, 25),
        layer(barrier, 0.2),
        layer(concrete, 0),
        layer(None, 50),
        layer(concrete, 100),
        layer(air, 40, IsVentilated=True),
        layer(concrete, 80),
    ]
    wall(f, "w", f.e("IfcMaterialLayerSet", MaterialLayers=layers, LayerSetName="Cavity"))
    model, ctx = run(f, tmp_path=tmp_path)
    made = construction(model, "Cavity").layers()
    assert [x.nameString() for x in made] == [
        "Lame d'air 25 mm surface layer",
        "Air barrier 0.2 mm",
        "Air Gap 50 mm",
        "Concrete 100 mm",
        "Lame d'air 40 mm ventilated",
        "Concrete 80 mm",
    ]
    assert made[0].to_MasslessOpaqueMaterial().is_initialized() and resistance(made[0]) == pytest.approx(0.18)
    assert made[1].to_MasslessOpaqueMaterial().is_initialized()  # thinner than 1 mm
    assert made[2].to_AirGap().is_initialized()
    assert resistance(made[4]) == pytest.approx(M.MIN_RESISTANCE)
    assert any("without thickness left out" in w for w in warnings(ctx))


def test_more_than_ten_layers(tmp_path):
    f = built_factory()
    names = ["Plaster", "Concrete", "Insulation"] * 5
    thicknesses = [0.01 + 0.001 * i for i in range(15)]
    f.layer_set("Many", list(zip(names, thicknesses, strict=True)))
    wall(f, "w", f.layer_sets["Many"])
    model, ctx = run(f, tmp_path=tmp_path)
    layers = construction(model, "Many").layers()
    assert len(layers) == C.MAX_LAYERS
    assert [x.nameString() for x in construction(model, "Many Reversed").layers()] == [x.nameString() for x in layers][
        ::-1
    ]
    k = {"Plaster": 0.7, "Concrete": 2.3, "Insulation": 0.035}
    expected = sum(t / k[n] for n, t in zip(names, thicknesses, strict=True))
    assert sum(map(resistance, layers)) == pytest.approx(expected)
    total = sum(x.to_StandardOpaqueMaterial().get().thickness() for x in layers)
    assert total == pytest.approx(sum(thicknesses))
    assert any("More than 10 layers" in w for w in warnings(ctx))


@pytest.mark.parametrize("schema", SCHEMAS)
def test_material_list_distributes_element_thickness(schema, tmp_path):
    f = built_factory(schema)
    materials = [f.materials["Plaster"], f.materials["Concrete"]]
    wall(f, "w", f.e("IfcMaterialList", Materials=materials))
    column = wall(f, "c", f.materials["Insulation"], "IfcColumn")
    model, ctx = run(f, tmp_path=tmp_path)
    data = IfcData(f.file)
    name = Materials(data).construction_names[column.id()]
    assert layer_names(model, name) == ["Insulation 100 mm"]  # nothing tells a column's thickness
    assert layer_names(model, "Plaster + Concrete") == ["Plaster 125 mm", "Concrete 125 mm"]
    assert layer_names(model, "Plaster + Concrete Reversed") == ["Concrete 125 mm", "Plaster 125 mm"]
    assert any("distributed" in w for w in warnings(ctx))
    assert any("thickness unknown" in w for w in warnings(ctx))


@pytest.mark.parametrize("schema", ["IFC4", "IFC4X3"])
def test_constituents_and_profiles(schema, tmp_path):
    f = built_factory(schema)
    plaster, concrete = f.materials["Plaster"], f.materials["Concrete"]

    def constituents(name, fractions):
        parts = [
            f.e("IfcMaterialConstituent", Name=m.Name, Material=m, Fraction=x)
            for m, x in zip((plaster, concrete), fractions, strict=True)
        ]
        return f.e("IfcMaterialConstituentSet", Name=name, MaterialConstituents=parts)

    wall(f, "fractions", constituents("By fraction", (0.2, 0.8)))
    partial = wall(f, "partial", constituents("Partial", (None, None)))
    # only one of the two constituents has a width quantity (BIMxBEM raised KeyError)
    width = f.e("IfcQuantityLength", Name="Width", LengthValue=50.0)
    part = f.e("IfcPhysicalComplexQuantity", Name="Plaster", HasQuantities=[width], Discrimination="layer")
    qto = f.root("IfcElementQuantity", "Qto_WallBaseQuantities", Quantities=[part])
    f.root("IfcRelDefinesByProperties", RelatedObjects=[partial], RelatingPropertyDefinition=qto)
    profile = f.e("IfcRectangleProfileDef", ProfileType="AREA", XDim=100.0, YDim=100.0)
    profiles = [f.e("IfcMaterialProfile", Material=concrete, Profile=profile)]
    profile_set = f.e("IfcMaterialProfileSet", Name="Profiled", MaterialProfiles=profiles)
    wall(f, "profiled", f.e("IfcMaterialProfileSetUsage", ForProfileSet=profile_set))
    model, _ctx = run(f, tmp_path=tmp_path)
    assert layer_names(model, "By fraction") == ["Plaster 50 mm", "Concrete 200 mm"]
    assert layer_names(model, "Partial") == ["Plaster 50 mm", "Concrete 200 mm"]
    assert layer_names(model, "Profiled") == ["Concrete 250 mm"]


def test_doors_and_glazed_names(tmp_path):
    f = built_factory()
    wood = f.material("Wood", 0.13, 500, 1600)
    glass = f.material("Glass", 1.0, 2500, 750)
    f.associate(f.door, wood)
    f.pset(f.door, "Pset_DoorCommon", {"ThermalTransmittance": 2.0})
    f.associate(f.window, f.e("IfcMaterialList", Materials=[glass, wood]))
    glazed = wall(f, "Glazed door", glass, "IfcDoor")
    f.pset(glazed, "Pset_DoorCommon", {"ThermalTransmittance": 1.4, "GlazingAreaFraction": 0.8})
    model, _ctx = run(f, tmp_path=tmp_path)
    [door] = construction(model, "Wood").layers()
    assert resistance(door) == pytest.approx(1 / 2.0 - M.SURFACE_RESISTANCE)
    assert layer_names(model, "Window U=1.40") == ["Glazing U=1.40"]
    assert layer_names(model, "Glass") == ["Glazing U=1.40"]  # a name only glazed elements use
    # whichever way a script names a window, the construction is glazing
    assert layer_names(model, "Glass + Wood") == layer_names(model, "Glass + Wood Reversed") == ["Glazing U=1.10"]


def check_names_resolve(path, model):
    """Every name another script can ask for belongs to a construction of the model."""
    data = IfcData(*open_file(str(path)))
    materials = Materials(data)
    made = {c.nameString() for c in model.getConstructions()}
    skipped = set()
    for spec in M.plan(data, materials, M.Notes()):
        for element in spec.elements:
            for normal in (None, (1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)):
                name = materials.os_construction_name(element, normal)
                if name not in made:
                    skipped.add(name)
    return skipped


def face(name, polygon, **extras):
    return Face(name=name, node_name=name, polygon=polygon, extras={"spaceName": "S", **extras})


@pytest.mark.parametrize("main_template", [False, True])
def test_export_uses_the_layered_constructions(tmp_path, main_template):
    model, _ctx = run(built_factory(), tmp_path=tmp_path)
    extra = tmp_path / "constructions.osm"
    assert model.save(openstudio.path(str(extra)), True)
    options = BuildOptions(extra_templates=[(str(extra), ["SpaceType", "DefaultConstructionSet", "Construction"])])
    if main_template:
        options.template_osm = str(Path(__file__).parents[1] / "src" / "zonal" / "templates" / "MinimalTemplate.osm")
    south = [(0, 0, 0), (4, 0, 0), (4, 0, 3), (0, 0, 3)]
    north = [(4, 3, 0), (0, 3, 0), (0, 3, 3), (4, 3, 3)]
    window = [(1, 0, 1), (2, 0, 1), (2, 0, 2), (1, 0, 2)]
    scene = GltfScene(
        scene_extras={},
        faces=[
            face("south", south, surfaceType="Wall", constructionName="Ext Wall Reversed"),
            face("north", north, surfaceType="Wall", constructionName="Air Wall", outsideBoundaryCondition="Outdoors"),
            face("window", window, surfaceType="FixedWindow", surfaceName="south", constructionName="Window U=1.10"),
        ],
    )
    exported, report = build_model(scene, options)
    used = exported.getSurfaceByName("south").get().construction().get().to_Construction().get()
    assert used.nameString() == "Ext Wall Reversed", report.warnings
    assert [x.nameString() for x in used.layers()] == ["Insulation 100 mm", "Concrete 200 mm", "Plaster 15 mm"]
    assert used.layers()[1].to_StandardOpaqueMaterial().get().conductivity() == pytest.approx(2.3)
    air = exported.getSurfaceByName("north").get().construction().get()
    assert air.to_ConstructionAirBoundary().is_initialized() and air.nameString() == "Air Wall"
    sub = exported.getSubSurfaces()[0].construction().get().to_Construction().get()
    assert sub.layers()[0].to_SimpleGlazing().get().uFactor() == pytest.approx(1.1)
    # both directions share the material objects, so EnergyPlus sees mirrored constructions
    assert len([m for m in exported.getStandardOpaqueMaterials() if m.nameString().startswith("Concrete 200")]) == 1


# --- real files ----------------------------------------------------------------------------
_DEFAULT = Path(__file__).parents[1] / "reference" / "IfcRelSpaceBoundary_TestFiles" / "IfcRelSpaceBoundary2ndLevel"
_FOLDER = Path(os.environ.get("ZONAL_IFC_TESTFILES", _DEFAULT))
_FILES = sorted(p for p in _FOLDER.glob("*") if p.suffix.lower() in (".ifc", ".ifczip")) if _FOLDER.is_dir() else []


@pytest.mark.skipif(not _FILES, reason="no IFC test files (ZONAL_IFC_TESTFILES)")
@pytest.mark.parametrize("path", _FILES, ids=lambda p: p.name)
def test_real_files(path, tmp_path):
    run(path, "Materials")
    model, _ctx = run(path)
    assert not check_names_resolve(path, model)
    assert len(model.getConstructionAirBoundarys()) == 1
    made = {c.nameString(): [x.nameString() for x in c.layers()] for c in model.getConstructions()}
    for c in model.getConstructions():
        layers = c.layers()
        assert 1 <= len(layers) <= C.MAX_LAYERS
        assert not layers[0].to_AirGap().is_initialized() and not layers[-1].to_AirGap().is_initialized()
        if c.nameString().endswith(" Reversed"):
            assert made[c.nameString().removesuffix(" Reversed")] == made[c.nameString()][::-1]
    for m in model.getStandardOpaqueMaterials():
        assert 0 < m.thickness() <= M.MAX_GUESS and m.conductivity() > 0 and m.density() > 0
    workspace = openstudio.energyplus.ForwardTranslator().translateModel(model)
    assert len(workspace.getObjectsByType(openstudio.IddObjectType("Construction"))) == len(made)
