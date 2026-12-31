"""Stored file paths follow the .blend when it is saved."""

import tempfile
from pathlib import Path

import pytest


@pytest.fixture
def scene_of(clean_scene, tmp_path, monkeypatch):
    """An unsaved file with a cube, and a temp folder of its own; returns a function for the current scene."""
    temp = tmp_path / "temp"
    temp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temp))
    clean_scene.ops.wm.read_factory_settings(use_empty=True)
    clean_scene.ops.mesh.primitive_cube_add(size=4)
    (tmp_path / "proj" / "sub").mkdir(parents=True)
    yield lambda: clean_scene.context.scene
    clean_scene.ops.wm.read_factory_settings(use_empty=True)


def _template(bpy, name="Wall", **kw):
    import openstudio

    from zonal.blender.panels import scripts

    model = openstudio.model.Model()
    openstudio.model.Construction(model).setName(name)
    return scripts._save_template(bpy.context, model, **kw)


def _weather(scene):
    from zonal.blender.panels.inspector import _weather_item

    return _weather_item(scene)


def _rel(path):
    return path.replace("\\", "/")


def _save(bpy, path, **kw):
    assert bpy.ops.wm.save_as_mainfile(filepath=str(path), **kw) == {"FINISHED"}


def test_export_unsaved_save_export(clean_scene, scene_of, tmp_path):
    bpy, proj = clean_scene, tmp_path / "proj"
    main, extra = _template(bpy), _template(bpy, "Brick", extra_name="Constructions")
    epw = proj / "sub" / "w.epw"
    epw.write_text("LOCATION,Rome,-,ITA,IGDG,162420,41.80,12.23,1.0,3.0\n")
    item = _weather(scene_of())
    item.epwPath = str(epw)
    item.latitude = 50  # an edited value must survive the new path
    scene_of().zonal_results.sql_path = str(proj / "m" / "run" / "eplusout.sql")
    assert bpy.ops.export_scene.openstudio_osm(filepath=str(proj / "m.osm")) == {"FINISHED"}

    _save(bpy, proj / "House.blend")
    main.unlink()
    extra.unlink()
    for reopen in (False, True):
        if reopen:
            bpy.ops.wm.open_mainfile(filepath=str(proj / "House.blend"))  # the new paths are in the file
        s = scene_of()
        assert _rel(s.zonal.template_path) == "//House_template.osm"
        assert [_rel(t.path) for t in s.zonal.templates] == ["//House_constructions.osm"]
        assert _rel(_weather(s).epwPath) == "//sub/w.epw" and _weather(s).latitude == 50
        assert _rel(s.zonal_results.sql_path) == "//m/run/eplusout.sql"
        assert _rel(s.zonal_export.filepath) == "//m.osm"

    assert bpy.ops.export_scene.openstudio_osm(filepath=str(proj / "House.osm")) == {"FINISHED"}
    text = (proj / "House.osm").read_text(encoding="utf-8")
    assert "Wall" in text and "Brick" in text
    _template(bpy, "Brick", extra_name="Constructions")  # run again: the same file, not a second link
    assert len(scene_of().zonal.templates) == 1


def test_save_as_elsewhere(clean_scene, scene_of, tmp_path):
    bpy, proj = clean_scene, tmp_path / "proj"
    _save(bpy, proj / "House.blend")
    _template(bpy)
    scene_of().zonal_export.filepath = "//House.osm"
    other = tmp_path / "other"
    other.mkdir()
    _save(bpy, other / "Variant.blend")
    assert Path(scene_of().zonal.template_path) == proj / "House_template.osm"  # still the same file
    assert scene_of().zonal_export.filepath == "//House.osm"  # never into the first project


def test_copy_leaves_the_open_file_alone(clean_scene, scene_of, tmp_path):
    bpy, proj = clean_scene, tmp_path / "proj"
    path = _template(bpy)
    _save(bpy, proj / "Copy.blend", copy=True)
    assert scene_of().zonal.template_path == str(path)
    bpy.ops.wm.open_mainfile(filepath=str(proj / "Copy.blend"))
    assert _rel(scene_of().zonal.template_path) == "//Copy_template.osm"


def test_failed_save_restores_the_paths(clean_scene, scene_of, tmp_path):
    from zonal.blender import project_files

    path = _template(clean_scene)
    project_files._save_pre(str(tmp_path / "proj" / "House.blend"))
    assert scene_of().zonal.template_path != str(path)
    project_files._save_failed()
    assert scene_of().zonal.template_path == str(path)


def test_unsaved_scenes_do_not_share_a_template(clean_scene, scene_of):
    bpy = clean_scene
    first = _template(bpy)
    assert _template(bpy) == first  # run again in the same scene
    bpy.ops.wm.read_factory_settings(use_empty=True)
    assert _template(bpy) != first


def test_existing_files_are_kept(clean_scene, scene_of, tmp_path):
    bpy, proj = clean_scene, tmp_path / "proj"
    (proj / "House_template.osm").write_text("mine")
    _template(bpy)
    _save(bpy, proj / "House.blend")
    assert (proj / "House_template.osm").read_text() == "mine"
    assert _rel(scene_of().zonal.template_path) == "//House_template_2.osm"


def test_template_of_a_measure_and_of_older_versions(clean_scene, scene_of, tmp_path):
    bpy, proj, temp = clean_scene, tmp_path / "proj", tmp_path / "temp"
    kept = temp / "zonal" / "zonal_measures" / "untitled_m.osm"
    kept.parent.mkdir(parents=True)
    kept.write_text("a")
    old = temp / "zonal_template.osm"
    old.write_text("b")
    scene_of().zonal.template_path = str(kept)
    scene_of().zonal.templates.add().path = str(old)
    _save(bpy, proj / "House.blend")
    assert _rel(scene_of().zonal.template_path) == "//zonal_measures/House_m.osm"
    assert _rel(scene_of().zonal.templates[0].path) == "//House_template.osm"


def test_undo_keeps_the_relinked_export(clean_scene, scene_of, tmp_path):
    bpy, proj = clean_scene, tmp_path / "proj"
    bpy.ops.ed.undo_push(message="before")
    assert bpy.ops.export_scene.openstudio_osm(filepath=str(proj / "m.osm")) == {"FINISHED"}
    bpy.ops.ed.undo_push(message="exported")
    _save(bpy, proj / "House.blend")
    bpy.ops.ed.undo()
    assert _rel(scene_of().zonal_export.filepath) == "//m.osm"
