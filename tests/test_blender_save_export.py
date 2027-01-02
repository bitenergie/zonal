"""The dialog that asks for an export after saving, and the last export it repeats."""

import os
from pathlib import Path
from types import SimpleNamespace

import pytest


@pytest.fixture
def se(clean_scene, monkeypatch, tmp_path):
    """The module with the preference on, an interactive Blender, a cube and a saved .blend; `asked` lists the scenes."""
    from zonal.blender import preferences
    from zonal.blender.io import save_export

    prefs = SimpleNamespace(
        ask_export_after_save=False,
        openstudio_path="",
        show_warnings=True,
        warning_banner_max=10,
        new_zone_for_space=True,
        backup_active_file=True,
        backup_keep=2,
        plane_fix_tol=1e-4,
        plane_warn_dist=0.0254,
        sub_plane_dist=0.05,
        sub_parallel=0.98,
        disable_user_scripts=False,
        auto_refresh_render=False,
    )
    monkeypatch.setattr(preferences, "prefs", lambda: prefs)
    monkeypatch.setattr(save_export, "_interactive", lambda: True)
    clean_scene.ops.mesh.primitive_cube_add(size=4)
    clean_scene.ops.wm.save_as_mainfile(filepath=str(tmp_path / "House.blend"))
    prefs.ask_export_after_save = True
    save_export.prefs = prefs
    yield save_export
    if clean_scene.app.timers.is_registered(save_export._ask):
        clean_scene.app.timers.unregister(save_export._ask)
    save_export._pending = save_export._dialog = None
    clean_scene.ops.wm.read_factory_settings(use_empty=True)


def _waiting(bpy, se):
    return se._pending is not None and bpy.app.timers.is_registered(se._ask)


def _invoke(se, bpy, **props):
    """The dialog's values after `invoke`, on a stand-in for the operator."""
    dialog = SimpleNamespace(**props)
    wm = SimpleNamespace(invoke_props_dialog=lambda *a, **k: {"RUNNING_MODAL"})
    context = SimpleNamespace(scene=bpy.context.scene, window_manager=wm)
    assert se.SCENE_OT_zonal_export_after_save.invoke(dialog, context, None) == {"RUNNING_MODAL"}
    return dialog


def test_save_and_save_as_ask_once(clean_scene, se, tmp_path):
    bpy = clean_scene
    bpy.ops.wm.save_mainfile()
    assert _waiting(bpy, se)
    bpy.ops.wm.save_mainfile()  # a second save before the timer runs: still one timer
    bpy.ops.wm.save_as_mainfile(filepath=str(tmp_path / "Other.blend"))
    assert _waiting(bpy, se)
    assert se._same_file(se._pending[0], str(tmp_path / "Other.blend"))
    bpy.app.timers.unregister(se._ask)
    assert not bpy.app.timers.is_registered(se._ask)


def test_ignored_saves(clean_scene, se, tmp_path, monkeypatch):
    bpy = clean_scene
    bpy.ops.wm.save_as_mainfile(filepath=str(tmp_path / "copy.blend"), copy=True)
    assert not _waiting(bpy, se)
    from zonal.blender.panels import measures

    assert measures.save_backup().is_file()
    assert not _waiting(bpy, se)

    monkeypatch.setattr(se, "_interactive", lambda: False)
    bpy.ops.wm.save_mainfile()
    assert not _waiting(bpy, se)
    monkeypatch.setattr(se, "_interactive", lambda: True)

    se.prefs.ask_export_after_save = False
    bpy.ops.wm.save_mainfile()
    assert not _waiting(bpy, se)
    se.prefs.ask_export_after_save = True

    bpy.data.objects.remove(bpy.context.scene.objects[0])
    bpy.ops.wm.save_mainfile()
    assert not _waiting(bpy, se)


def test_background_mode_is_detected(se, monkeypatch):
    monkeypatch.undo()
    assert not se._interactive()  # the bpy module has no windows


def test_timer_survives_changes(clean_scene, se, tmp_path):
    bpy = clean_scene
    for path, scene in (("gone.blend", "Scene"), (bpy.data.filepath, "Deleted Scene")):
        se._pending = str(path), scene
        assert se._ask() is None  # one-shot, no error
        assert se._pending is None
    assert se._ask() is None


def test_unregister_drops_the_question(clean_scene, se):
    bpy = clean_scene
    bpy.ops.wm.save_mainfile()
    se.unregister()
    try:
        assert not bpy.app.timers.is_registered(se._ask) and se._pending is None
        assert se._save_post not in bpy.app.handlers.save_post
    finally:
        se.register()
    assert bpy.app.handlers.save_post.count(se._save_post) == 1


def test_handler_stays_after_loading_a_file(clean_scene, se):
    bpy = clean_scene
    bpy.ops.wm.open_mainfile(filepath=bpy.data.filepath)
    assert se._save_post in bpy.app.handlers.save_post


def test_remembers_format_path_and_options(clean_scene, se, tmp_path):
    bpy = clean_scene
    (tmp_path / "out").mkdir()
    export = bpy.ops.export_scene
    assert export.openstudio_idf(
        filepath=str(tmp_path / "out" / "m.idf"), untranslated=True, match_surfaces=True, pixel_shadows=False
    ) == {"FINISHED"}
    bpy.ops.wm.save_mainfile()
    bpy.ops.wm.open_mainfile(filepath=bpy.data.filepath)  # the values are in the .blend
    last = bpy.context.scene.zonal_export
    assert last.filepath.replace("\\", "/") == "//out/m.idf"
    d = _invoke(se, bpy)
    assert (d.format, d.untranslated, d.match_surfaces, d.pixel_shadows) == ("idf", True, True, False)
    assert (d.apply_unit_scale, d.create_constructions, d.filepath) == (True, True, last.filepath)

    # a partial export is not repeated
    bpy.context.scene.objects[0].select_set(True)
    assert export.openstudio_osm(filepath=str(tmp_path / "part.osm"), use_selection=True) == {"FINISHED"}
    assert last.format == "idf_untranslated"


def test_undo_keeps_the_last_export(clean_scene, se, tmp_path):
    bpy = clean_scene
    bpy.ops.ed.undo_push(message="before")
    bpy.context.scene.objects[0].location.x = 3
    bpy.ops.ed.undo_push(message="moved")
    assert bpy.ops.export_scene.openstudio_osm(filepath=str(tmp_path / "m.osm")) == {"FINISHED"}
    bpy.ops.ed.undo()
    assert bpy.context.scene.objects[0].location.x == 0
    assert bpy.context.scene.zonal_export.format == "osm"


def test_file_outside_the_project_stays_absolute(clean_scene, se, tmp_path_factory):
    out = tmp_path_factory.mktemp("elsewhere") / "m.osm"
    assert clean_scene.ops.export_scene.openstudio_osm(filepath=str(out)) == {"FINISHED"}
    assert Path(clean_scene.context.scene.zonal_export.filepath) == out


def test_default_file(clean_scene, se):
    d = _invoke(se, clean_scene)
    assert (d.format, d.filepath) == ("osm", "//House.osm")
    last = clean_scene.context.scene.zonal_export
    last.format, last.filepath = "sdd", "//missing folder/x.xml"
    assert _invoke(se, clean_scene).filepath == "//House_sdd.xml"


@pytest.mark.parametrize(
    ("path", "fmt", "expected"),
    [
        ("//House.osm", "gbxml", "//House.xml"),
        ("//House.xml", "sdd", "//House_sdd.xml"),  # not the gbXML file
        ("//House_sdd.xml", "gbxml", "//House.xml"),
        ("//House_sdd.xml", "sdd", "//House_sdd.xml"),
        ("//House_sdd.osm", "idf", "//House_sdd.idf"),
        ("//House.v2", "idf", "//House.v2.idf"),
    ],
)
def test_path_for_format(se, path, fmt, expected):
    assert se.path_for_format(path, fmt) == expected


def test_typed_extension(se):
    assert se._checked_path("//a.gbxml", "gbxml") == "//a.gbxml"
    assert se._checked_path("//a", "osm") == "//a.osm"
    assert se._checked_path("//", "osm") == "//"


@pytest.mark.parametrize("fmt", ["osm", "gbxml", "idf", "sdd"])
def test_dialog_exports(clean_scene, se, tmp_path, fmt):
    ask = clean_scene.ops.scene.zonal_export_after_save
    assert ask(format=fmt, filepath="//new") == {"FINISHED"}
    last = clean_scene.context.scene.zonal_export
    assert last.format == fmt
    assert os.path.getsize(clean_scene.path.abspath(last.filepath)) > 0


def test_dialog_reports_errors(clean_scene, se, tmp_path):
    ask = clean_scene.ops.scene.zonal_export_after_save
    with pytest.raises(RuntimeError, match="Enter a file name"):
        ask(filepath="//")
    (tmp_path / "taken").write_text("a file, not a folder")
    with pytest.raises(RuntimeError, match="taken"):
        ask(format="osm", filepath="//taken/x.osm")
    assert not clean_scene.context.scene.zonal_export.format


def test_dialog_notes_existing_file(clean_scene, se, tmp_path):
    labels = []
    layout = SimpleNamespace(prop=lambda *a, **k: None, label=lambda text, icon: labels.append(text))
    dialog = SimpleNamespace(layout=layout, format="gbxml", filepath="//House")
    draw = se.SCENE_OT_zonal_export_after_save.draw
    draw(dialog, None)
    assert not labels
    (tmp_path / "House.xml").write_text("imported source")
    draw(dialog, None)
    assert labels == ["This file exists and will be overwritten"]


def test_dialog_corrects_the_file_name(se):
    dialog = SimpleNamespace(filepath="//House.osm", format="idf")
    se._on_format(dialog, None)
    assert dialog.filepath == "//House.idf"
    dialog.filepath = "//Other"
    assert se.SCENE_OT_zonal_export_after_save.check(dialog, None) is True
    assert dialog.filepath == "//Other.idf"
    empty = SimpleNamespace(filepath="", format="idf")
    se._on_format(empty, None)
    assert empty.filepath == ""


def test_closed_dialog_is_noticed(se, monkeypatch):
    class Freed:
        @property
        def bl_idname(self):
            raise ReferenceError("StructRNA has been removed")

    monkeypatch.setattr(se, "_dialog", Freed())
    assert not se._dialog_open()
