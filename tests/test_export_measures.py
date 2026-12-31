"""Measures that run with every export (`core/export_measures.py`, list *Run on Export* in `panels/measures.py`)."""

import json
from pathlib import Path

import pytest

from test_blender_measures import bm, chosen  # noqa: F401  (fixtures)
from test_measures_core import CLI, MEASURES, needs_cli

openstudio = pytest.importorskip("openstudio")

from zonal.core import export_measures as xm
from zonal.core import measures_core as mc

FOLDER = Path(__file__).parent / "data" / "export_measures"


@pytest.fixture(scope="module")
def measures():
    return {m.folder.name: m for m in mc.find_measures([FOLDER, MEASURES])}


@pytest.fixture
def plan(measures, tmp_path):
    """Makes the measures of an export from (folder name, values)."""

    def make(*steps):
        chosen_ = [xm.Step(measures[n], measures[n].args, v) for n, v in steps]
        return xm.ExportMeasures(CLI, chosen_, [tmp_path], tmp_path / "files")

    return make


def written(path):
    """An example model as .idf."""
    model = openstudio.model.exampleModel()
    openstudio.energyplus.ForwardTranslator().translateModel(model).save(openstudio.path(str(path)), True)
    return model


def test_kinds(measures):
    kinds = {name: (m.kind, m.class_name, m.script.name) for name, m in measures.items()}
    assert kinds["eplus_python"] == (mc.ENERGYPLUS, "ZonalEplusPython", "measure.py")
    assert kinds["reporting"][0] == mc.REPORTING and kinds["zonal_test_measure"][0] == mc.MODEL
    assert mc.measure_uid(FOLDER / "reporting") == measures["reporting"].uid and mc.measure_uid(FOLDER) == ""


@needs_cli
def test_energyplus_measures(plan, tmp_path):
    """Ruby and Python, one after another, without losing what OpenStudio does not know."""
    path, warnings = tmp_path / "a.idf", []
    model = written(path)
    with path.open("a") as f:
        f.write("ZoneEarthtube, Thermal Zone 1, , 0.1, 5, 30, 1;\n")
    measures = plan(("eplus_ruby", {"text": "House", "number": 2.0}), ("eplus_python", {}))
    measures.change_idf(path, model, warnings.append)
    text = path.read_text()
    assert "House 2" in text and "Zone Air Temperature From Measure" in text and "ZoneEarthtube" in text
    assert measures.done == ["Zonal EnergyPlus Ruby", "Zonal EnergyPlus Python"] and warnings == []
    assert (tmp_path / "files" / "zonal_eplus_ruby" / "note.txt").read_text() == "House"


@needs_cli
def test_failure_and_not_applicable(plan, tmp_path):
    path, warnings = tmp_path / "a.idf", []
    model = written(path)
    before = path.read_bytes()
    measures = plan(("eplus_ruby", {"text": "skip", "number": 1.0}))
    measures.change_idf(path, model, warnings.append)
    assert warnings == ["Zonal EnergyPlus Ruby: not applicable, nothing changed (told to skip)"] and not measures.done
    with pytest.raises(
        RuntimeError, match="Nothing exported, the measure 'Zonal EnergyPlus Ruby' failed: told to fail"
    ):
        plan(("eplus_ruby", {"text": "fail", "number": 1.0})).change_idf(path, model, warnings.append)
    with pytest.raises(RuntimeError, match="'Text' needs a value"):
        plan(("eplus_ruby", {})).change_idf(path, model, warnings.append)
    assert openstudio.IdfFile.load(openstudio.path(str(path))).is_initialized() and b"Building" in before


@needs_cli
def test_lost_references_are_told(plan, tmp_path):
    path, warnings = tmp_path / "a.idf", []
    model = written(path)
    with path.open("a") as f:
        f.write("ZoneInfiltration:DesignFlowRate, Leak, Thermal Zone 1, Nowhere, Flow/Zone, 0.1;\n")
    plan(("eplus_python", {})).change_idf(path, model, warnings.append)
    assert len(warnings) == 1 and "'Leak' refers to 'Nowhere'" in warnings[0]


@needs_cli
def test_model_measure(plan, tmp_path):
    model = openstudio.model.exampleModel()
    handle = model.getSurfaces()[0].handle()
    measures = plan(("zonal_test_measure", {"factor": "2", "count": 1, "flag": True}), ("reporting", {}))
    changed = measures.change_model(model, [].append)
    assert changed.getConstructionByName("Measure Wall").is_initialized()
    assert changed.getSurface(handle).is_initialized()  # later steps find the objects of the first build
    assert measures.done == ["Zonal Test Measure"]


@needs_cli
def test_arguments_leave_the_measure_alone(measures, tmp_path):
    """The CLI writes a new measure.xml while it lists the arguments."""
    model, xml = openstudio.model.exampleModel(), measures["eplus_ruby"].folder / "measure.xml"
    before = xml.read_bytes()
    args = mc.compute_arguments(CLI, measures["eplus_ruby"], model, tmp_path)
    assert [a.name for a in args] == ["text", "number"] and xml.read_bytes() == before


def test_workflow(plan, tmp_path):
    osm, osw = tmp_path / "h.osm", tmp_path / "h" / "workflow.osw"
    model = openstudio.model.exampleModel()
    xm.set_workflow_steps(osm, [])
    assert not osw.exists()
    steps = ("eplus_ruby", {"text": "A", "number": 2.0}), ("reporting", {})
    for _ in range(2):  # the second export replaces the steps
        plan(*steps).add_to_workflow(osm, model)
        data = json.loads(osw.read_text())
        assert [s["measure_dir_name"] for s in data["steps"]] == ["eplus_ruby", "reporting"]
    assert data["steps"][0]["arguments"] == {"text": "A", "number": 2.0} and data["seed_file"] == "../h.osm"
    assert (tmp_path / "h" / "measures" / "reporting" / "measure.rb").is_file()
    data["steps"].insert(0, {"measure_dir_name": "own", "arguments": {}})
    osw.write_text(json.dumps(data))
    xm.set_workflow_steps(osm, [])
    assert [s["measure_dir_name"] for s in json.loads(osw.read_text())["steps"]] == ["own"]


@needs_cli
def test_openstudio_runs_the_workflow(plan, tmp_path):
    osm = tmp_path / "h.osm"
    model = openstudio.model.exampleModel()
    model.save(openstudio.path(str(osm)), True)
    plan(("eplus_ruby", {"text": "House", "number": 2.0}), ("eplus_python", {})).add_to_workflow(osm, model)
    cmd = [str(CLI), "run", "--measures_only", "--workflow", str(tmp_path / "h" / "workflow.osw")]
    code, log = mc.run_cli(cmd, tmp_path, tmp_path / "log.txt", 120.0)
    text = (tmp_path / "h" / "run" / "in.idf").read_text()
    assert code == 0 and "House 2" in text and "Zone Air Temperature From Measure" in text


def test_other_measure_of_the_same_folder_name(plan, measures, tmp_path):
    other = tmp_path / "h" / "measures" / "reporting"
    other.mkdir(parents=True)
    (other / "measure.xml").write_text((FOLDER / "eplus_ruby" / "measure.xml").read_text())
    assert xm._copy_measure(measures["reporting"], other.parent).name == "reporting_2"


def test_left_out(plan):
    warnings = []
    plan(("eplus_ruby", {}), ("reporting", {})).tell_left_out((mc.ENERGYPLUS, mc.REPORTING), warnings.append)
    plan(("eplus_ruby", {})).tell_left_out((mc.REPORTING,), warnings.append)
    assert warnings == ["Measures left out, they need an .osm or .idf: Zonal EnergyPlus Ruby, Zonal Reporting"]


# --- in Blender


@pytest.fixture
def listed(bm, chosen, clean_scene):  # noqa: F811
    """Adds a measure to the list, with values, and returns its entry."""
    bm.prefs.measures_folder = str(FOLDER.parent)
    bm.forget_measures()
    found = {m.folder.name: m for m in bm.all_measures()}

    def add(name, **values):
        s = clean_scene.context.scene.zonal_measures
        s.measure = found[name].uid
        for key, value in values.items():
            s.args[key].set_value(value)
        assert clean_scene.ops.scene.zonal_export_measure_add() == {"FINISHED"}
        return clean_scene.context.scene.zonal_export_measures[-1]

    return add


@needs_cli
def test_export_runs_the_list(listed, clean_scene, tmp_path):
    listed("zonal_test_measure", factor="2")
    listed("eplus_ruby", text="House")
    listed("reporting")
    export = clean_scene.ops.export_scene
    walls = [o for o in clean_scene.context.scene.objects if o.type == "MESH"]
    assert export.openstudio_idf(filepath=str(tmp_path / "o.idf")) == {"FINISHED"}
    text = (tmp_path / "o.idf").read_text()
    assert "House 1.5" in text and "Measure Wall" in text
    assert export.openstudio_osm(filepath=str(tmp_path / "o.osm")) == {"FINISHED"}
    assert "Measure Wall" in (tmp_path / "o.osm").read_text()
    steps = json.loads((tmp_path / "o" / "workflow.osw").read_text())["steps"]
    assert [s["name"] for s in steps] == ["Zonal: Zonal EnergyPlus Ruby", "Zonal: Zonal Reporting"]
    assert walls == [o for o in clean_scene.context.scene.objects if o.type == "MESH"]  # the scene stays


@needs_cli
def test_failed_measure_leaves_the_old_file(listed, clean_scene, tmp_path):
    listed("eplus_ruby", text="fail")
    path = tmp_path / "o.idf"
    path.write_text("old")
    with pytest.raises(RuntimeError, match="Nothing exported"):
        clean_scene.ops.export_scene.openstudio_idf(filepath=str(path))
    assert path.read_text() == "old"


def test_only_measures_of_the_user_run(listed, clean_scene, tmp_path):
    """A .blend from somewhere else can name a measure, but not bring one."""
    item = listed("reporting")
    item.measure = "unknown"
    with pytest.raises(RuntimeError, match="not in your measure folders"):
        clean_scene.ops.export_scene.openstudio_osm(filepath=str(tmp_path / "o.osm"))
    item.use = False
    assert clean_scene.ops.export_scene.openstudio_osm(filepath=str(tmp_path / "o.osm")) == {"FINISHED"}


def test_scripts_disabled(listed, bm, clean_scene, tmp_path, monkeypatch):  # noqa: F811
    from zonal.blender.panels import scripts

    listed("reporting")
    monkeypatch.setattr(scripts, "scripts_disabled", lambda: True)
    assert clean_scene.ops.export_scene.openstudio_osm(filepath=str(tmp_path / "o.osm")) == {"FINISHED"}
    assert not (tmp_path / "o").exists()


def test_list(listed, bm, clean_scene):  # noqa: F811
    from unittest.mock import MagicMock

    a, b = listed("eplus_ruby", text="A").title, listed("reporting").title
    items, edit = clean_scene.context.scene.zonal_export_measures, clean_scene.ops.scene.zonal_export_measure_edit
    items[0].show = items[1].show = True
    assert items[0].args["text"].value() == "A"
    assert bm.VIEW3D_PT_zonal_export_measures.poll(clean_scene.context)
    fake = MagicMock()
    bm.VIEW3D_PT_zonal_export_measures.draw(fake, clean_scene.context)
    assert edit(index=0, action="DOWN") == {"FINISHED"} and [i.title for i in items] == [b, a]
    assert edit(index=1, action="DOWN") == {"CANCELLED"}
    assert edit(index=0, action="REMOVE") == {"FINISHED"} and [i.title for i in items] == [a]
    with pytest.raises(RuntimeError, match="only runs with an export"):
        clean_scene.ops.scene.zonal_run_measure()


@needs_cli
def test_refresh_arguments_of_the_list(listed, clean_scene):
    item = listed("zonal_test_measure", factor="2")
    wall = next(o for o in clean_scene.context.scene.objects if o.type == "MESH" and o.zonal.surfaceType == "Wall")
    wall.zonal.constructionName = "My Brick"
    assert clean_scene.ops.scene.zonal_measure_arguments(index=0) == {"FINISHED"}
    assert "My Brick" in item.args["construction"].choices_json and item.args["factor"].value() == "2"
