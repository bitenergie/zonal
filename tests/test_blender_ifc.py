"""Scripts panel additions for the IFC scripts: extra templates, plan line meshes and the site hand-off."""

import pytest

from zonal.core import scripts_core as sc
from zonal.core.tools_core import decode_extra_templates

openstudio = pytest.importorskip("openstudio")

CAT = "ZZ IFC Test"


@pytest.fixture
def bs(clean_scene):
    from zonal.blender import scripts

    return scripts


@pytest.fixture
def fakes():
    @sc.register
    class Resources(sc.UserScript):
        category, name = CAT, "IFC Constructions Test"
        reads_scene = False
        edits_geometry = False
        produces_template = True
        template_extra = True

        def run(self, model, args, ctx):
            ctx.site = {"latitude": 47.5, "longitude": 8.5, "elevation": 400.0}
            return True

    @sc.register
    class Lines(sc.UserScript):
        category, name = CAT, "Lines"
        reads_scene = False
        modifies_model = False
        edits_geometry = False

        def run(self, model, args, ctx):
            ctx.line_sets.append(
                {"name": "Ground", "points": [(0, 0, 0), (2, 0, 0), (2, 1, 0)], "edges": [(0, 1), (1, 2)]}
            )
            return True

    @sc.register
    class Added(sc.UserScript):
        category, name = CAT, "Added"
        creates_geometry = True

        def run(self, model, args, ctx):
            return True

    sc.discover()
    yield
    sc.REGISTRY.pop(CAT, None)


def _run(bpy, name):
    s = bpy.context.scene.zonal_scripts
    s.category = CAT
    s.script = name
    assert bpy.ops.scene.zonal_run_script() == {"FINISHED"}, s.status
    return s


def test_extra_template_keeps_main_template(bs, clean_scene, fakes):
    bpy = clean_scene
    scene = bpy.context.scene
    scene.zonal_template_path = "main.osm"
    s = _run(bpy, "IFC Constructions Test")
    _run(bpy, "IFC Constructions Test")  # a second run does not list the file twice
    paths = decode_extra_templates(scene.zonal_extra_templates)
    assert scene.zonal_template_path == "main.osm"
    assert len(paths) == 1 and paths[0].endswith("_ifc_constructions_test.osm")
    assert "site location" in s.status
    weather = next(i for i in scene.zonal_model if i.type == "WeatherFile")
    assert (weather.latitude, weather.longitude, weather.elevation) == pytest.approx((47.5, 8.5, 400.0))


def test_line_sets_become_plain_meshes(bs, clean_scene, fakes):
    bpy = clean_scene
    scene = bpy.context.scene
    scene.unit_settings.scale_length = 0.5  # metres -> Blender units
    s = _run(bpy, "Lines")
    ob = scene.objects["Ground"]
    assert ob.users_collection[0].name == "IFC Plan"
    assert len(ob.data.edges) == 2 and not ob.data.polygons and "surfaceType" not in ob
    assert max(v.co.x for v in ob.data.vertices) == pytest.approx(4.0)
    assert "1 plan object" in s.status


def test_added_geometry_keeps_scene_data(bs, clean_scene, fakes):
    scene = clean_scene.context.scene
    scene["northAxis"] = 30.0
    scene["shadingControls"] = {"Blind": {"shadingType": "InteriorBlind"}}
    _run(clean_scene, "Added")
    assert scene["northAxis"] == 30.0 and "Blind" in scene["shadingControls"]


def test_site_sync_ignores_unset_weather_fields():
    from zonal.core.gltf_reader import GltfScene
    from zonal.core.osm_builder import build_model

    store = '{"objects": [{"type": "WeatherFile", "name": "Weather File", "fields": {"latitude": 47.5}}]}'
    model, report = build_model(GltfScene([], {"zonalModel": store}))
    assert model.getSite().latitude() == pytest.approx(47.5) and not report.warnings


def test_line_sets_into_named_collection(bs, clean_scene):
    bpy = clean_scene
    name = "Zonal - Loose Geometry"
    line_sets = [
        {"name": "W Loose", "collection": name, "points": [(0, 0, 0), (1, 0, 0), (1, 0, 1)], "faces": [[0, 1, 2]]}
    ]
    assert bs._add_line_sets(bpy.context, line_sets) == 1
    assert bs._add_line_sets(bpy.context, line_sets) == 0  # kept, not added twice
    assert [o.name for o in bpy.data.collections[name].objects] == ["W Loose"]
    assert "IFC Plan" not in bpy.data.collections
