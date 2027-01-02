"""In-process tests of the Measures panel with the `bpy` module; real runs need an OpenStudio Application."""

import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from test_measures_core import CLI, MEASURES, needs_cli
from zonal.core import measures_core as mc


@pytest.fixture
def bm(clean_scene, monkeypatch, tmp_path):
    """The panel module with the test measure, a linked application and a saved .blend."""
    from zonal.blender.panels import measures

    prefs = SimpleNamespace(
        disable_user_scripts=False,
        openstudio_path="",
        openstudio_app_path=str(CLI or ""),
        measures_folder=str(MEASURES),
        backup_active_file=True,
        backup_keep=2,
        show_warnings=True,
        new_zone_for_space=True,
        warning_banner_max=10,
        displace_offset=0.0,
        plane_fix_tol=1e-4,
        plane_warn_dist=0.0254,
        sub_plane_dist=0.05,
        sub_parallel=0.98,
        auto_refresh_render=False,
        center_far_imports=False,
        ask_export_after_save=False,
    )
    monkeypatch.setattr(measures.preferences, "prefs", lambda: prefs)
    monkeypatch.setattr(mc, "default_folders", list)
    clean_scene.ops.wm.save_as_mainfile(filepath=str(tmp_path / "house.blend"))
    measures.forget_measures()
    measures.prefs = prefs
    yield measures
    measures.forget_measures()
    clean_scene.ops.wm.read_factory_settings(use_empty=True)


@pytest.fixture
def chosen(bm, clean_scene):
    """The settings with the test measure chosen, on a scene with one L-shaped storey."""
    scripts = clean_scene.context.scene.zonal_scripts
    scripts.category = "Create Standard Building Shapes"
    scripts.script = "Set L-Shape Floor Plan"
    args = {a.key: a for a in scripts.args}
    args["perimeter_zone_depth"].float_value, args["num_floors"].float_value = 0.0, 1.0
    assert clean_scene.ops.scene.zonal_run_script() == {"FINISHED"}
    bm.all_measures()
    s = clean_scene.context.scene.zonal_measures
    s.measure = bm.all_measures()[0].uid
    return s


def meshes(bpy):
    return [o for o in bpy.context.scene.objects if o.type == "MESH"]


def set_factor(s, value):
    s.args["factor"].string_value = value


def test_measure_choice_and_arguments(bm, clean_scene):
    s = clean_scene.context.scene.zonal_measures
    assert clean_scene.ops.scene.zonal_measures_search() == {"FINISHED"}
    s.category = "Envelope"
    assert s.measure == "NONE" and not s.args
    s.measure = bm.all_measures()[0].uid
    assert [(a.key, a.value()) for a in s.args] == [("construction", ""), ("factor", ""), ("count", 3), ("flag", True)]
    # entered values survive a refresh
    set_factor(s, "7")
    bm.set_arguments(s, bm.current_measure(s).args, keep=True)
    assert s.args["factor"].string_value == "7"
    s.category = "ALL"
    assert s.measure != "NONE"


def test_stored_choice_survives_other_measures(bm, clean_scene):
    """The enum number does not depend on the position in the list."""
    s = clean_scene.context.scene.zonal_measures
    m = bm.all_measures()[0]
    s.measure = m.uid
    bm._found.insert(0, mc.Measure("other", "other", "Other", "", "HVAC", Path()))
    assert s.measure == m.uid


def test_panels_draw(bm, clean_scene):
    ctx = clean_scene.context
    s = ctx.scene.zonal_measures
    subs = [c for c in bm.CLASSES if issubclass(c, bm._MeasuresSub)]

    def draw():
        layout = MagicMock()
        fake = SimpleNamespace(layout=layout)
        bm.VIEW3D_PT_zonal_measures.draw(fake, ctx)
        for c in subs:
            if c.poll(ctx):
                c.draw(fake, ctx)
                if hasattr(c, "draw_header"):
                    c.draw_header(fake, ctx)
        return str(layout.mock_calls)

    assert "Searching" in draw()  # not in the draw call itself: a timer
    assert ctx and clean_scene.app.timers.is_registered(bm._search_soon)
    clean_scene.app.timers.unregister(bm._search_soon)
    bm._search_soon()
    assert "zonal_run_measure" not in draw()
    s.measure = bm.all_measures()[0].uid
    text = draw()
    assert "zonal_run_measure" in text and "Refresh to list" in text and "open_window" in text
    s.output, s.source = "SCENE", "FILE"
    assert "HVAC systems are not imported" in draw()
    bm.prefs.disable_user_scripts = True
    assert not bm.VIEW3D_PT_zonal_measures.poll(ctx)


def test_run_errors_leave_the_scene(bm, chosen, clean_scene):
    bpy = clean_scene
    before = {o.name for o in meshes(bpy)}

    def fails(text):
        with pytest.raises(RuntimeError, match=text):
            bpy.ops.scene.zonal_run_measure()
        assert chosen.status == "Failed" and {o.name for o in meshes(bpy)} == before

    bm.prefs.openstudio_app_path = ""
    fails("add-on preferences")
    bm.prefs.openstudio_app_path = "C:/nowhere/OpenStudioApp.exe"
    fails("No OpenStudio CLI")
    bm.prefs.openstudio_app_path = str(Path(__file__))
    chosen.source, chosen.input_path, chosen.output_path = "FILE", "//a.osm", "//a.osm"
    fails("No OpenStudio CLI")


@needs_cli
def test_required_value_and_same_file(bm, chosen, clean_scene):
    with pytest.raises(RuntimeError, match=r"'Factor \(m\)' needs a value"):
        clean_scene.ops.scene.zonal_run_measure()
    chosen.source, chosen.input_path, chosen.output_path = "FILE", "//a.osm", "//a.osm"
    with pytest.raises(RuntimeError, match="is the input file"):
        clean_scene.ops.scene.zonal_run_measure()


@needs_cli
def test_run_to_file_and_new_blender(bm, chosen, clean_scene, tmp_path, monkeypatch):
    bpy = clean_scene
    started = []
    monkeypatch.setattr(bm, "open_in_new_blender", started.append)
    before = {o.name for o in meshes(bpy)}
    set_factor(chosen, "1")
    chosen.open_window = True
    assert bpy.ops.scene.zonal_run_measure() == {"FINISHED"}
    assert bpy.ops.scene.zonal_run_measure() == {"FINISHED"}
    files = [tmp_path / f"house_zonal_test_measure{n}.osm" for n in ("", "_2")]
    assert started == files and all(f.is_file() for f in files)
    assert {o.name for o in meshes(bpy)} == before and not (tmp_path / "zonal_backups").exists()
    assert "Walls changed" in bpy.data.texts[bm.LOG_TEXT].as_string()


@needs_cli
def test_run_updates_active_file_with_backup(bm, chosen, clean_scene, tmp_path):
    bpy = clean_scene
    n = len(meshes(bpy))
    set_factor(chosen, "1")
    chosen.output = "SCENE"
    for _ in range(3):
        assert bpy.ops.scene.zonal_run_measure() == {"FINISHED"}
    walls = [o for o in meshes(bpy) if o.zonal.surfaceType == "Wall"]
    assert len(meshes(bpy)) == n
    # each run starts from the constructions the run before has left: OpenStudio numbers the new one
    assert {o.zonal.constructionName for o in walls} == {"Measure Wall 2"}
    backups = sorted((tmp_path / "zonal_backups").glob("house_*.blend"))
    assert len(backups) == 2  # backup_keep
    assert Path(bpy.data.filepath).name == "house.blend"
    # the result is the template now, so the new construction is exported again
    assert Path(bpy.context.scene.zonal.template_path).parent == tmp_path / "zonal_measures"
    from zonal.blender.panels import scripts

    model = scripts._scene_model(bpy.context).model
    assert model.getConstructionByName("Measure Wall 2").is_initialized()


@needs_cli
def test_files_of_the_measure_are_kept(bm, chosen, clean_scene, tmp_path):
    folder = tmp_path / "measures" / "zonal_test_measure"
    shutil.copytree(MEASURES / "zonal_test_measure", folder)
    rb = folder / "measure.rb"
    line = "runner.registerFinalCondition"
    rb.write_text(rb.read_text(encoding="utf-8").replace(line, f"File.write('table.csv', 'a,b')\n    {line}"), "utf-8")
    bm.prefs.measures_folder = str(folder.parent)
    bm.forget_measures()
    set_factor(chosen, "1")
    assert clean_scene.ops.scene.zonal_run_measure() == {"FINISHED"}
    (table,) = (tmp_path / "zonal_measures").glob("house_zonal_test_measure_*/table.csv")
    assert table.read_text() == "a,b"


@needs_cli
def test_not_applicable_changes_nothing(bm, chosen, clean_scene, tmp_path):
    set_factor(chosen, "0")
    chosen.output = "SCENE"
    assert clean_scene.ops.scene.zonal_run_measure() == {"CANCELLED"}
    assert "not applicable" in chosen.status and not (tmp_path / "zonal_backups").exists()


@needs_cli
def test_refresh_lists_model_objects_and_run_finds_them(bm, chosen, clean_scene):
    """The scene is built into a new model for the run: the chosen construction must still be found."""
    bpy = clean_scene
    ob = next(o for o in meshes(bpy) if o.zonal.surfaceType == "Wall")
    ob.zonal.constructionName = "My Brick"
    assert bpy.ops.scene.zonal_measure_arguments() == {"FINISHED"}
    chosen.args["construction"].enum_value = "object:OS:Construction|My Brick"
    set_factor(chosen, "1")
    assert bpy.ops.scene.zonal_run_measure() == {"FINISHED"}
    assert "construction=My Brick" in bpy.data.texts[bm.LOG_TEXT].as_string()


def test_new_blender_command(bm, clean_scene, monkeypatch):
    calls = []
    monkeypatch.setattr(subprocess, "Popen", calls.append)
    path = Path("C:/it's here/a.osm")
    bm.open_in_new_blender(path)
    (_exe, flag, code) = calls[0]
    assert flag == "--python-expr"
    compile(code, "expr", "exec")
    assert repr(str(path)) in code


def test_backup_can_be_switched_off(bm, tmp_path):
    bm.prefs.backup_active_file = False
    assert bm.save_backup() is None and not (tmp_path / "zonal_backups").exists()


# --- running in the background of the window, files as input, the list of the export


class Operator:
    """The Run operator without Blender around it: its methods, and a run that ends when told."""

    def __init__(self, bm, result=None):
        cls = bm.SCENE_OT_zonal_run_measure
        for name in ("invoke", "modal", "cancel", "_start", "_finish", "_end_modal", "_clean_up", "_write_log"):
            setattr(self, name, getattr(cls, name).__get__(self))
        self._run = MagicMock()
        self._run.running.return_value = True
        self._run.result.return_value = result
        self._measure = SimpleNamespace(title="M", folder="f", name="m")
        self._timer, self.report = object(), MagicMock()


def window(bpy):
    context = MagicMock()
    context.scene = bpy.context.scene
    return context


def ended(context, op):
    context.window_manager.event_timer_remove.assert_called_once_with(op._timer)
    context.workspace.status_text_set.assert_called_with(None)
    return True


def test_run_can_be_cancelled(bm, clean_scene, tmp_path):
    op, context = Operator(bm), window(clean_scene)
    op._work = tmp_path / "work"
    op._work.mkdir()
    event = SimpleNamespace(type="TIMER", value="NOTHING")
    assert op.modal(context, event) == {"RUNNING_MODAL"}
    assert op.modal(context, SimpleNamespace(type="MOUSEMOVE", value="NOTHING")) == {"RUNNING_MODAL"}
    assert op.modal(context, SimpleNamespace(type="ESC", value="PRESS")) == {"CANCELLED"}
    op._run.cancel.assert_called_once()
    assert ended(context, op) and not op._work.exists()
    assert context.scene.zonal_measures.status == "Cancelled"


def test_blender_quits_during_a_run(bm, clean_scene, tmp_path):
    op, context = Operator(bm), window(clean_scene)
    op._work = tmp_path / "work"
    op._work.mkdir()
    op.cancel(context)
    op._run.cancel.assert_called_once()
    assert ended(context, op) and not op._work.exists()


def test_failed_run_points_to_the_log(bm, clean_scene, tmp_path):
    result = mc.RunResult("Fail", [("ERROR", "Factor is negative")], None, "cli output")
    op, context = Operator(bm, result), window(clean_scene)
    op._work = tmp_path / "work"
    op._work.mkdir()
    op._run.running.return_value = False
    assert op.modal(context, SimpleNamespace(type="TIMER", value="NOTHING")) == {"CANCELLED"}
    assert ended(context, op) and context.scene.zonal_measures.status == "Failed"
    assert bm.LOG_TEXT in op.report.call_args.args[1]
    log = clean_scene.data.texts[bm.LOG_TEXT].as_string()
    assert "ERROR: Factor is negative" in log and "cli output" in log


def test_invoke_starts_a_timer(bm, clean_scene):
    op, context = Operator(bm), window(clean_scene)
    op._start = lambda _context: False
    assert op.invoke(context, None) == {"CANCELLED"}
    context.window_manager.event_timer_add.assert_not_called()
    op._start = lambda _context: True
    assert op.invoke(context, None) == {"RUNNING_MODAL"}
    context.window_manager.modal_handler_add.assert_called_once_with(op)


def test_run_without_a_measure(bm, clean_scene):
    for disabled, text in ((False, "No measure selected"), (True, "disabled in the add-on preferences")):
        bm.prefs.disable_user_scripts = disabled
        with pytest.raises(RuntimeError, match=text):
            clean_scene.ops.scene.zonal_run_measure()
    with pytest.raises(RuntimeError, match="No measure selected"):
        clean_scene.ops.scene.zonal_measure_arguments()
    with pytest.raises(RuntimeError, match="No measure selected"):
        clean_scene.ops.scene.zonal_export_measure_add()
    assert not clean_scene.context.scene.zonal_export_measures


def test_file_as_input(bm, clean_scene, tmp_path):
    import openstudio

    s = clean_scene.context.scene.zonal_measures
    s.source, s.input_path = "FILE", "//missing.osm"
    with pytest.raises(RuntimeError, match="Choose an existing"):
        bm._source(clean_scene.context, s)
    model = openstudio.model.Model()
    openstudio.model.Space(model).setName("Only")
    assert model.save(openstudio.toPath(str(tmp_path / "in.osm")), True)
    s.input_path = "//in.osm"
    source, folders = bm._source(clean_scene.context, s)
    assert [x.nameString() for x in source.model.getSpaces()] == ["Only"]
    assert folders == [tmp_path, tmp_path / "in", tmp_path / "in" / "files"]


def test_measures_of_the_export_are_drawn(bm, clean_scene):
    bpy = clean_scene
    scene = bpy.context.scene
    scene.zonal_measures.measure = bm.all_measures()[0].uid
    for _ in range(2):
        assert bpy.ops.scene.zonal_export_measure_add() == {"FINISHED"}
    first, second = scene.zonal_export_measures
    assert [(a.key, a.value()) for a in first.args] == [(a.key, a.value()) for a in scene.zonal_measures.args]

    def draw():
        layout = MagicMock()
        Panel = bm.VIEW3D_PT_zonal_export_measures
        fake = SimpleNamespace(layout=layout)
        fake._draw_args = lambda *a: Panel._draw_args(fake, *a)
        Panel.draw(fake, bpy.context)
        return str(layout.mock_calls)

    assert "'string_value'" not in draw()  # folded
    first.show = True
    assert "'string_value'" in draw() and "Not in your measure folders" not in draw()
    second.measure = "gone"
    assert "Not in your measure folders" in draw()
    first.args.clear()
    assert "No arguments" in draw()
    edit = bm.SCENE_OT_zonal_export_measure_edit.description
    assert edit(None, SimpleNamespace(action="REMOVE")) != edit(None, SimpleNamespace(action="UP"))


def test_list_of_measures_cannot_be_read(bm, clean_scene, monkeypatch, capsys):
    def fail():
        raise ImportError("no openstudio")

    monkeypatch.setattr(bm, "all_measures", fail)
    with pytest.raises(RuntimeError, match="no openstudio"):
        clean_scene.ops.scene.zonal_measures_search()
    bm._search_soon()
    assert bm._found == [] and "cannot list the measures: no openstudio" in capsys.readouterr().out
    bm.prefs.openstudio_app_path = ""
    layout = MagicMock()
    bm.VIEW3D_PT_zonal_measures.draw(SimpleNamespace(layout=layout), clean_scene.context)
    assert "No measures found" in str(layout.mock_calls) and "Set the OpenStudio Application" in str(layout.mock_calls)
