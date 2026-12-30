"""Constructions with a heat source between two layers: export, template, Inspector and the room below."""

import pytest

openstudio = pytest.importorskip("openstudio")

from zonal.core.inspector import inspector_import
from zonal.core.inspector.inspector_schema import dumps_model
from zonal.core.osm import heat_source
from zonal.core.osm.gltf_reader import Face, GltfScene
from zonal.core.osm.osm_builder import BuildOptions, build_model
from zonal.core.tools_core import scan_osm_names

osm = openstudio.model
MATERIALS = ("Insulation", "Concrete", "Screed")
LAYERS = {f"layer{i}": name for i, name in enumerate(MATERIALS, 1)}


def store(**source):
    """The Inspector objects: three materials and the construction `Floor` with them."""
    made = [{"type": "StandardOpaqueMaterial", "name": n, "values": {"conductivity": 1.0}} for n in MATERIALS]
    return dumps_model([*made, {"type": "Construction", "name": "Floor", "values": {**LAYERS, **source}}])


def two_storeys(lower=None, upper=None, **source):
    """Two slabs of a room below and a room above; `lower` / `upper` are the constructions of ceiling and floor."""
    ring = [(0, 0), (5, 0), (5, 4), (0, 4)]
    faces = [
        Face(name, [(x, y, 3) for x, y in points], extras, node_name=name)
        for name, points, extras in (
            ("Ceiling", ring, {"surfaceType": "RoofCeiling", "spaceName": "Below", "constructionName": lower}),
            ("Floor", ring[::-1], {"surfaceType": "Floor", "spaceName": "Above", "constructionName": upper}),
        )
    ]
    for f, other in zip(faces, ("Floor", "Ceiling"), strict=True):
        f.extras |= {"outsideBoundaryCondition": "Surface", "outsideBoundaryConditionObjectName": other}
        f.extras = {k: v for k, v in f.extras.items() if v}
    return GltfScene(faces, {"zonalModel": store(**source)})


def source_of(model, name):
    """The construction of a surface, which has to have a source."""
    return heat_source.source_of(model.getSurfaceByName(name).get())


def test_source_makes_another_class_with_the_same_name():
    model, report = build_model(two_storeys(upper="Floor", sourceAfterLayer=1, tubeSpacing=0.2, twoDimensional=True))
    assert not report.warnings
    floor = source_of(model, "Floor")
    assert floor.nameString() == "Floor" and [x.nameString() for x in floor.layers()] == list(MATERIALS)
    assert heat_source.source_values(floor) == {
        "sourceAfterLayer": 1, "temperatureAfterLayer": 0, "tubeSpacing": 0.2,
        "twoDimensional": True, "temperaturePosition": 0.0,
    }  # fmt: skip
    assert not model.getConstructionByName("Floor").is_initialized()


@pytest.mark.parametrize("sides", [{"upper": "Floor"}, {"lower": "Floor"}, {"upper": "Floor", "lower": "Floor"}])
def test_other_side_gets_the_construction_turned_round(sides):
    model, _ = build_model(two_storeys(**sides, sourceAfterLayer=1, temperatureAfterLayer=2))
    pair = [source_of(model, n) for n in ("Floor", "Ceiling")]
    names = [[x.nameString() for x in c.layers()] for c in pair]
    assert names[0] == names[1][::-1]
    a, b = map(heat_source.source_values, pair)
    assert {a["sourceAfterLayer"], b["sourceAfterLayer"]} == {1, 2}
    assert a["temperatureAfterLayer"] + b["temperatureAfterLayer"] == 3
    assert {c.nameString() for c in pair} == {"Floor", "Floor Reversed"}


@pytest.mark.parametrize("source", [3, 7, -1])
def test_impossible_place_leaves_the_source_out(source):
    model, report = build_model(two_storeys(upper="Floor", sourceAfterLayer=source))
    assert any("no place for a heat source" in w for w in report.warnings)
    assert len(model.getConstructionByName("Floor").get().layers()) == 3
    assert not model.getConstructionWithInternalSources()


def template(folder, heated):
    """A template file with the construction `Floor` as the floor of its default set."""
    model = osm.Model()
    layers = [osm.StandardOpaqueMaterial(model, "Rough", 0.1, 1.0, 2000, 900) for _ in MATERIALS]
    for m, name in zip(layers, MATERIALS, strict=True):
        m.setName(name)
    if heated:
        made = heat_source.with_source(osm, model, layers, {"sourceAfterLayer": 2})
    else:
        made = osm.Construction(model)
        made.setLayers(osm.MaterialVector(layers))
    made.setName("Floor")
    surfaces, default = osm.DefaultSurfaceConstructions(model), osm.DefaultConstructionSet(model)
    surfaces.setFloorConstruction(made)
    default.setDefaultInteriorSurfaceConstructions(surfaces)
    default.setName("Set")
    model.getBuilding().setDefaultConstructionSet(default)
    path = folder / "template.osm"
    model.save(openstudio.toPath(str(path)), True)
    return path


def build_with(path, scene):
    """The scene with the template; its default set is that of both rooms."""
    for f in scene.faces:
        f.extras["constructionSetName"] = "Set"
    return build_model(scene, BuildOptions(template_osm=str(path)))[0]


def test_editing_a_construction_of_the_template_heats_all_its_floors(tmp_path):
    model = build_with(template(tmp_path, heated=False), two_storeys(sourceAfterLayer=1))
    assert source_of(model, "Floor").sourcePresentAfterLayerNumber() == 1
    assert source_of(model, "Ceiling").sourcePresentAfterLayerNumber() == 2


def test_source_from_the_template(tmp_path):
    path = template(tmp_path, heated=True)
    assert scan_osm_names(path.read_text("utf-8"))["construction"] == ["Floor"]
    scene = two_storeys(upper="Floor")
    scene.scene_extras.clear()
    model = build_with(path, scene)
    assert source_of(model, "Floor").sourcePresentAfterLayerNumber() == 2
    assert not model.getConstructions()  # no placeholder with the same name
    values = inspector_import.read_fields(model, "Construction", "Floor")
    assert values == {**LAYERS, **inspector_import.S.SOURCE_DEFAULTS, "sourceAfterLayer": 2}
    model = build_with(path, two_storeys(upper="Floor"))  # switched off in the Inspector
    assert not model.getConstructionWithInternalSources()
    assert [x.nameString() for x in model.getConstructionByName("Floor").get().layers()] == list(MATERIALS)


def test_source_from_an_added_template(tmp_path):
    path = template(tmp_path, heated=True)
    scene = two_storeys(upper="Floor")
    scene.scene_extras.clear()
    model, _ = build_model(scene, BuildOptions(extra_templates=[(str(path), ["Construction"])]))
    assert source_of(model, "Floor").sourcePresentAfterLayerNumber() == 2
    model, _ = build_model(scene, BuildOptions(template_osm=str(path), template_types=["SpaceType"]))
    assert not model.getConstructionWithInternalSources()
