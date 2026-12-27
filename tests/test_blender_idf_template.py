"""An .idf template is stored by its own path and translated whenever it is used."""

import os
from types import SimpleNamespace
from unittest.mock import MagicMock


def _write_idf(path, name):
    text = f"Version,25.1;\nMaterial:NoMass,\n  {name}M, Rough, 1.0;\nConstruction,\n  {name}, {name}M;\n"
    path.write_text(text, "utf-8")


def test_idf_template_keeps_its_path_and_follows_edits(clean_scene, tmp_path):
    bpy = clean_scene
    import openstudio

    from zonal.blender.io import exporters
    from zonal.blender.panels import inspector as bi
    from zonal.blender.panels import props as bp
    from zonal.blender.panels.props import extra_template_paths

    def names(path):
        m = openstudio.osversion.VersionTranslator().loadModel(openstudio.path(path)).get()
        return {c.nameString() for c in m.getConstructions()}

    scene = bpy.context.scene
    main, extra = tmp_path / "main.idf", tmp_path / "extra.idf"
    _write_idf(main, "Old")
    _write_idf(extra, "Extra")
    assert bpy.ops.scene.zonal_load_template(filepath=str(main)) == {"FINISHED"}
    assert bpy.ops.scene.zonal_import_resources(filepath=str(extra)) == {"FINISHED"}
    assert scene.zonal.template_path == str(main)
    assert extra_template_paths(scene) == [str(extra)]

    opts = exporters.build_options(bpy.context, {}, scale=1.0)
    assert names(opts.template_osm) == {"Old"}
    assert names(opts.extra_templates[0][0]) == {"Extra"}
    assert len(bi.template_models(scene)) == 2
    assert bp.library_sources(scene)[("construction", "Old")] == "main.idf"
    assert bp.library_sources(scene)[("construction", "Extra")] == "extra.idf"

    before = main.stat().st_mtime_ns
    _write_idf(main, "New")
    os.utime(main, ns=(before + 10**9, before + 10**9))
    assert names(exporters.build_options(bpy.context, {}, scale=1.0).template_osm) == {"New"}
    assert ("construction", "Old") not in bp.library_sources(scene)

    row = MagicMock()
    item = SimpleNamespace(category="construction", name="New")
    bp.ZONAL_UL_library.draw_item(None, bpy.context, row, scene, item, 0, None, "", 0)
    row.split.return_value.row.return_value.label.assert_called_once_with(text="main.idf")

    # a file that is gone or broken is passed through, for the build to warn about
    main.unlink()
    extra.write_text("not an idf", "utf-8")
    opts = exporters.build_options(bpy.context, {}, scale=1.0)
    assert opts.template_osm == str(main)
    scene.zonal.template_path = ""
    scene.zonal.templates.clear()
