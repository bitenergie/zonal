"""In-process Blender tests for blender/ui.py and the modules it registers, blender/icons.py and the package __init__."""

import pytest

pytest.importorskip("bpy")


def _room(bpy, name="Room", col_name="Office", location=(5, 2.5, 1.5), size=(10, 5, 3)):
    col = bpy.data.collections.get(col_name) or bpy.data.collections.new(col_name)
    if col.name not in bpy.context.scene.collection.children:
        bpy.context.scene.collection.children.link(col)
    bpy.ops.mesh.primitive_cube_add(size=1)
    box = bpy.context.object
    box.name = name
    box.scale = size
    box.location = location
    bpy.ops.object.transform_apply(scale=True)
    for c in list(box.users_collection):
        c.objects.unlink(box)
    col.objects.link(box)
    return box


def _window(bpy):
    bpy.ops.mesh.primitive_plane_add(size=1)
    win = bpy.context.object
    win.name = "Window 1"
    win.scale = (2, 1, 1)
    win.rotation_euler = (1.5707963, 0, 0)
    win.location = (5, 0, 1.5)
    bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
    win.zonal.surfaceType = "FixedWindow"
    win["spaceName"] = "Office"
    return win


def test_init_exports():
    import zonal

    assert zonal.__version__
    assert zonal.bl_info["name"]


def test_prefs_and_status(clean_scene, monkeypatch):
    from zonal.blender import preferences

    class FakePrefs:
        openstudio_path = ""

    fp = FakePrefs()
    monkeypatch.setattr(preferences, "prefs", lambda: fp)
    p = fp
    preferences._status = "stale"
    preferences._on_path_changed(None, None)
    assert preferences._status is None
    ok, msg = preferences.backend_status()
    assert ok and "OpenStudio" in msg
    assert preferences.backend_status() is preferences._status
    # missing add-on
    monkeypatch.undo()
    monkeypatch.setattr(preferences, "ADDON_ID", "nope")
    assert preferences.prefs() is None
    monkeypatch.undo()
    monkeypatch.setattr(preferences, "prefs", lambda: fp)

    # failure path
    monkeypatch.setattr(preferences, "_status", None)
    monkeypatch.setattr(preferences, "load_openstudio", lambda: (_ for _ in ()).throw(ImportError("boom")))
    assert preferences.backend_status() == (False, "boom")
    preferences._status = None
    monkeypatch.undo()
    monkeypatch.setattr(preferences, "prefs", lambda: fp)

    # load_openstudio with a path set
    from zonal.core.osm import openstudio_env

    seen = []
    monkeypatch.setattr(openstudio_env, "load", lambda path: seen.append(path) or "mod")
    p.openstudio_path = "//x"
    assert preferences.load_openstudio() == "mod" and seen[-1].endswith("x")
    p.openstudio_path = ""
    monkeypatch.undo()
    preferences._status = None


def test_prefs_draw(clean_scene):
    from zonal.blender import preferences

    class L:
        def __init__(self):
            self.calls = []

        def label(self, **kw):
            self.calls.append(("label", kw))

        def prop(self, *a, **kw):
            self.calls.append(("prop", a))

        def panel(self, *a, **kw):
            return self, self

        def row(self, *a, **kw):
            return self

        column = row

    class Fake:
        layout = L()
        tab_zonal, tab_data = "zonal", "data"

    preferences.ZonalPreferences.draw(Fake, None)
    assert len(Fake.layout.calls) == 48  # two lists with a title and ten panels each
    for tab in ("zonal", "data"):
        assert [("prop", (tab, key)) in Fake.layout.calls for key in preferences.SIDEBAR_PANELS] == [True] * 10
    preferences._status = (False, "bad")
    Fake.layout = L()
    preferences.ZonalPreferences.draw(Fake, None)
    assert Fake.layout.calls[-1][1]["icon"] == "ERROR"
    preferences._status = None


def test_sync_displace_and_overrides(clean_scene):
    bpy = clean_scene
    from zonal.blender.data import displace
    from zonal.blender.io import exporters
    from zonal.core.tools_core import LOOSE_COLLECTION

    box = _room(bpy)
    win = _window(bpy)
    bpy.ops.object.empty_add()
    empty = bpy.context.object
    displace.sync_subsurface_displace(empty)  # non-mesh early return
    assert not empty.modifiers

    displace.sync_subsurface_displace(win)
    assert displace.DISPLACE_NAME in win.modifiers
    displace.sync_subsurface_displace(win)  # already there
    assert len(win.modifiers) == 1
    win.zonal.surfaceType = "Wall"
    displace.sync_subsurface_displace(win)
    assert not win.modifiers
    win.zonal.surfaceType = "FixedWindow"

    loose = bpy.data.collections.new(LOOSE_COLLECTION)
    bpy.context.scene.collection.children.link(loose)
    bpy.ops.mesh.primitive_plane_add()
    lo = bpy.context.object
    lo.name = "Loose"
    for c in list(lo.users_collection):
        c.objects.unlink(lo)
    loose.objects.link(lo)
    box2 = _room(bpy, "Other", "Spaced")
    box2["spaceName"] = "Custom"
    root = bpy.data.objects.new("rootmesh", bpy.data.meshes.new("rootmesh"))
    bpy.context.scene.collection.objects.link(root)

    out = exporters.default_space_overrides(bpy.context.scene.objects)
    dropped = dict.fromkeys((*exporters.SPACE_ATTR_KEYS, *exporters.ZONE_ATTR_KEYS))
    assert out[box.name] == {exporters.FORCED_KEY: {**dropped, "spaceName": "Office"}}  # the collection is the space
    assert out["Other"] == {
        exporters.FORCED_KEY: {**dropped, "spaceName": "Spaced"}
    }  # a stale spaceName property is ignored
    assert out["rootmesh"] == {}
    assert "Loose" not in out and empty.name not in out


def test_per_surface_space_values_are_ignored(clean_scene):
    bpy = clean_scene
    from zonal.blender.io import exporters
    from zonal.blender.panels import inspector as bi

    a = _room(bpy, "A", "Office")
    a["thermalZoneName"] = "Z1"  # per-surface leftovers: only the Space store counts
    a.data["buildingStoryName"] = "Story 1"
    assert bi.get_space_attr(bpy.context.scene, a, "thermalZoneName") == ""
    forced = exporters.default_space_overrides(bpy.context.scene.objects)["A"][exporters.FORCED_KEY]
    assert forced["thermalZoneName"] is None and forced["buildingStoryName"] is None
    bi.set_space_attr(bpy.context.scene, a, "thermalZoneName", "Z2")
    assert bi.get_space_attr(bpy.context.scene, a, "thermalZoneName") == "Z2"


def test_air_loops_come_from_the_thermal_zone(clean_scene):
    bpy = clean_scene
    from zonal.blender.io import exporters
    from zonal.blender.panels import inspector as bi

    _room(bpy, "A", "Office")
    b = _room(bpy, "B", "Lab")
    b["airLoopHVACNames"] = {"0": "Stale"}
    for space in ("Office", "Lab"):
        bi.ensure_item(bpy.context.scene, "Space", space).thermalZone = "Z"
    bi.ensure_item(bpy.context.scene, "ThermalZone", "Z").airLoops = "Loop 1"
    out = exporters.default_space_overrides(bpy.context.scene.objects)
    assert (
        out["A"][exporters.FORCED_KEY]["airLoopHVACNames"]
        == {"0": "Loop 1"}
        == out["B"][exporters.FORCED_KEY]["airLoopHVACNames"]
    )


def test_export_osm_gbxml_and_import(clean_scene, tmp_path):
    bpy = clean_scene
    from zonal.blender.data import displace

    box = _room(bpy)
    box["thermalZoneName"] = "Zone 1"
    win = _window(bpy)
    bpy.context.scene["northAxis"] = 20.0
    bpy.context.scene.zonal.template_path = ""

    # modifier muting path: displace is visible during export_gltf and restored afterwards
    displace.sync_subsurface_displace(win)
    out = tmp_path / "m.osm"
    assert bpy.ops.export_scene.openstudio_osm(filepath=str(out), match_surfaces=True) == {"FINISHED"}
    assert out.exists() and not out.with_suffix(".glb").exists()  # direct export: no intermediate glTF
    assert win.modifiers[displace.DISPLACE_NAME].show_viewport
    assert "zonalModel" not in bpy.context.scene

    xml = tmp_path / "m.xml"
    assert bpy.ops.export_scene.openstudio_gbxml(filepath=str(xml), apply_unit_scale=False) == {"FINISHED"}
    assert xml.exists()

    # selection-only export
    for o in bpy.context.view_layer.objects:
        o.select_set(o is box)
    out2 = tmp_path / "sel.osm"
    assert bpy.ops.export_scene.openstudio_osm(filepath=str(out2), use_selection=True) == {"FINISHED"}

    # import both formats
    bpy.ops.wm.read_factory_settings(use_empty=True)
    assert bpy.ops.import_scene.openstudio_osm(filepath=str(out)) == {"FINISHED"}
    assert any(o.zonal.surfaceType != "DEFAULT" for o in bpy.data.objects)
    assert "m" in bpy.data.collections
    bpy.ops.wm.read_factory_settings(use_empty=True)
    assert bpy.ops.import_scene.openstudio_gbxml(filepath=str(xml), apply_unit_scale=False) == {"FINISHED"}
    assert len(bpy.data.objects) > 0


def test_export_with_store_and_template(clean_scene, tmp_path):
    bpy = clean_scene
    _room(bpy)

    import zonal.blender.panels.inspector as insp

    orig = insp.export_json
    insp.export_json = lambda scene: '{"Building": {}}'
    try:
        tpl = __import__("pathlib").Path(insp.__file__).parents[1] / "templates" / "MinimalTemplate.osm"
        bpy.context.scene.zonal.template_path = str(tpl)
        out = tmp_path / "t.osm"
        res = bpy.ops.export_scene.openstudio_osm(filepath=str(out))
        assert res == {"FINISHED"}
    finally:
        insp.export_json = orig
        bpy.context.scene.zonal.template_path = ""


def test_export_errors(clean_scene, tmp_path):
    bpy = clean_scene
    with pytest.raises(RuntimeError, match="No mesh objects"):
        bpy.ops.export_scene.openstudio_osm(filepath=str(tmp_path / "a.osm"))
    _room(bpy)
    # build failure: unwritable destination dir
    with pytest.raises(RuntimeError):
        bpy.ops.export_scene.openstudio_osm(filepath=str(tmp_path / "no" / "dir" / "a.osm"))


def test_export_gltf_tolerates_unknown_props(clean_scene, monkeypatch, tmp_path):
    bpy = clean_scene
    from zonal.blender.io import exporters

    _room(bpy)
    assert exporters.export_gltf(bpy.context, str(tmp_path / "x.glb"), False) == {"FINISHED"}


def test_run_build_run_read_paths(monkeypatch):
    from zonal.blender import preferences
    from zonal.blender.io import exporters, importers
    from zonal.core.osm import model_writer, osm_builder, osm_reader

    monkeypatch.setattr(preferences, "load_openstudio", lambda: None)
    monkeypatch.setattr(exporters, "scene_faces", lambda *a: "faces")
    monkeypatch.setattr(model_writer, "scene_to_gbxml", lambda *a: "gb")
    monkeypatch.setattr(model_writer, "scene_to_osm", lambda *a: "osm")
    opts = osm_builder.BuildOptions()
    assert exporters.run_build(None, "b", {}, opts, "gbxml") == "gb"
    assert exporters.run_build(None, "b", {}, opts) == "osm"
    monkeypatch.setattr(osm_reader, "read_gbxml", lambda p: "gb")
    monkeypatch.setattr(osm_reader, "read_osm", lambda p, hvac: "osm")
    assert importers.run_read("a", "gbxml") == "gb"
    assert importers.run_read("a") == "osm"


def test_import_errors_and_warnings(clean_scene, monkeypatch, tmp_path):
    bpy = clean_scene
    from zonal.blender.io import importers

    with pytest.raises(RuntimeError):
        bpy.ops.import_scene.openstudio_osm(filepath=str(tmp_path / "missing.osm"))
    data = {
        "objects": [
            {"name": "tiny", "polygon": [(0, 0, 0), (1, 0, 0)], "space": "S", "kind": "wall", "props": {}},
            {
                "name": "sh",
                "polygon": [(0, 0, 0), (1, 0, 0), (1, 1, 0)],
                "space": None,
                "kind": "shading",
                "props": {"a": 1},
            },
            {
                "name": "un",
                "polygon": [(0, 0, 0), (1, 0, 0), (1, 1, 0)],
                "space": None,
                "kind": "wall",
                "props": {"surfaceType": "FixedWindow"},
            },
            {"name": "un2", "polygon": [(0, 0, 0), (1, 0, 0), (1, 1, 0)], "space": None, "kind": "wall", "props": {}},
        ],
        "northAxis": None,
        "warnings": ["w1"],
    }
    monkeypatch.setattr(importers, "run_read", lambda p, fmt, hvac, keep: data)
    assert bpy.ops.import_scene.openstudio_osm(filepath=str(tmp_path / "x.osm")) == {"FINISHED"}
    assert bpy.data.collections.get("Shading") and bpy.data.collections.get("Unassigned")
    assert bpy.context.scene["northAxis"] == 0.0
    # nothing imported
    monkeypatch.setattr(importers, "run_read", lambda p, fmt, hvac, keep: {"objects": []})
    assert bpy.ops.import_scene.openstudio_osm(filepath=str(tmp_path / "x.osm")) == {"FINISHED"}


def test_far_away_import_is_centered_unless_disabled(clean_scene, monkeypatch, tmp_path):
    bpy = clean_scene
    from types import SimpleNamespace

    from zonal.blender import preferences
    from zonal.blender.io import importers

    def read(*_args):
        polygon = [[5000.0, 2000.0, 300.0], [5010.0, 2000.0, 300.0], [5010.0, 2010.0, 300.0]]
        item = {"name": "F", "kind": "surface", "space": "Room", "polygon": polygon, "props": {}}
        return {"objects": [item], "northAxis": 0.0, "warnings": []}

    def first_vertex():
        ob = next(o for o in bpy.data.objects if o.name.startswith("F"))
        co = tuple(ob.data.vertices[0].co)
        bpy.data.objects.remove(ob)
        return co

    monkeypatch.setattr(importers, "run_read", read)
    path = str(tmp_path / "x.osm")
    assert bpy.ops.import_scene.openstudio_osm(filepath=path) == {"FINISHED"}
    assert first_vertex() == (-5.0, -5.0, 300.0)
    assert preferences.LAST_MESSAGES == ["Model is far from the origin: moved by (-5005, -2005) m"]

    off = SimpleNamespace(center_far_imports=False, show_warnings=True, warning_banner_max=10)
    monkeypatch.setattr(preferences, "prefs", lambda: off)
    assert bpy.ops.import_scene.openstudio_osm(filepath=path) == {"FINISHED"}
    assert first_vertex() == (5000.0, 2000.0, 300.0)
    assert preferences.LAST_MESSAGES == []

    # the glTF importer has its own code path
    monkeypatch.setattr(preferences, "prefs", lambda: None)
    monkeypatch.setattr("zonal.core.osm.gltf_reader.read_gltf", lambda _p: None)
    monkeypatch.setattr(importers, "gltf_items", read)
    assert bpy.ops.import_scene.openstudio_gltf(filepath=str(tmp_path / "x.glb")) == {"FINISHED"}
    assert first_vertex() == (-5.0, -5.0, 300.0)
    assert len(preferences.LAST_MESSAGES) == 1


def test_set_prop_init_props_and_menus(clean_scene):
    bpy = clean_scene
    from zonal.blender import ui

    box = _room(bpy)
    for o in bpy.context.view_layer.objects:
        o.select_set(o is box)
    assert bpy.ops.object.zonal_set_prop(key="spaceName", value="X") == {"FINISHED"}
    assert box.users_collection[0].name == "X"
    # no selection: falls back to the active object
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    bpy.ops.object.zonal_set_prop(key="k", value="v")
    assert box["k"] == "v"
    # active empty is skipped
    bpy.ops.object.empty_add()
    bpy.ops.object.zonal_set_prop(key="k2", value="v")
    assert "k2" not in bpy.context.object

    assert "northAxis" not in bpy.context.scene
    assert bpy.ops.scene.zonal_init_props() == {"FINISHED"}
    assert bpy.context.scene["northAxis"] == 0.0

    class L:
        def __init__(self):
            self.ops = []

        def operator(self, idname, **kw):
            self.ops.append(idname)

    class Self:
        layout = L()

    for f in (ui.menu_func, ui.menu_func_import, ui.menu_func_gbxml, ui.menu_func_import_gbxml):
        f(Self, None)
    assert len(Self.layout.ops) == 4


def test_panels(clean_scene):
    bpy = clean_scene
    from zonal.blender.panels import main

    class Ctx:
        object = None

    assert not main.OBJECT_PT_zonal.poll(Ctx)
    Ctx.object = _room(bpy)
    assert main.OBJECT_PT_zonal.poll(Ctx)

    drawn = []
    from zonal.blender.panels import props

    orig = props.draw_object_fields
    props.draw_object_fields = lambda *a: drawn.append(a)
    try:

        class P:
            layout = None

        main.OBJECT_PT_zonal.draw(P, Ctx)
    finally:
        props.draw_object_fields = orig
    assert drawn

    class Sub:
        def __init__(self):
            self.log = []

        def column(self):
            return self

        def row(self, **kw):
            return self

        def prop(self, *a, **kw):
            self.log.append("prop")

        def operator(self, idname, **kw):
            self.log.append(idname)

        def label(self, **kw):
            self.log.append("label")

        def separator(self, **kw):
            pass

        def menu(self, *a, **kw):
            pass

        def panel(self, *a, **kw):
            return self, self

    class SC:
        scene = bpy.context.scene

    p = type("P", (), {"layout": Sub()})
    main.SCENE_PT_zonal.draw(p, SC)
    for op in ("export_scene.openstudio_osm", "import_scene.openstudio_osm", "scene.zonal_open_in_app"):
        assert op in p.layout.log


def test_icons(clean_scene, monkeypatch):
    from zonal.blender import icons as ic

    assert ic.theme_variant() in ("dark", "light")

    class T:
        class user_interface:
            class wcol_regular:
                text = (1.0, 1.0, 1.0, 1.0)

    class Prefs:
        themes = [T]

    class Ctx:
        preferences = Prefs

    monkeypatch.setattr(ic.bpy, "context", Ctx)
    assert ic.theme_variant() == "dark"
    T.user_interface.wcol_regular.text = (0.0, 0.0, 0.0, 1.0)
    assert ic.theme_variant() == "light"
    T.user_interface.wcol_regular.text = ()
    assert ic.theme_variant() == "dark"
    Prefs.themes = []
    assert ic.theme_variant() == "dark"
    monkeypatch.undo()

    # real collections / icons
    names = [p.stem for p in (ic.ICON_DIR / ic.theme_variant()).glob("*.png")]
    assert names
    ic.unregister()
    coll = ic._collection(ic.theme_variant())
    assert names[0] in coll
    real = ic.icon_id(names[0])
    monkeypatch.setattr(ic, "icon_id", lambda n: 7)
    assert ic.ik(names[0]) == {"icon_value": 7}
    monkeypatch.undo()
    assert real >= 0
    assert ic.icon_id("does_not_exist") == 0
    assert ic.ik("does_not_exist", "EXPORT") == {"icon": "EXPORT"}
    assert ic.ik("does_not_exist") == {"icon": "NONE"}

    # tool_icon: existing .dat vs fallback
    dats = list((ic.ICON_DIR / ic.theme_variant()).glob("*.dat"))
    if dats:
        assert ic.tool_icon(dats[0].stem).endswith(dats[0].stem)
    assert ic.tool_icon("nonexistent") == "ops.mesh.primitive_plane_add_gizmo"

    # exception inside _collection
    monkeypatch.setattr(ic, "_collection", lambda v: (_ for _ in ()).throw(RuntimeError("x")))
    assert ic.icon_id("anything") == 0
    monkeypatch.undo()

    # PanelIcon
    class Lay:
        kw = None

        def label(self, **kw):
            Lay.kw = kw

    class PI(ic.PanelIcon):
        zonal_icon = names[0]
        layout = Lay()

    PI().draw_header(None)
    assert "icon_value" in Lay.kw or "icon" in Lay.kw

    # unregister clears (re-created lazily afterwards)
    ic.unregister()
    assert not ic._previews
    assert ic.icon_id(names[0]) >= 0


def test_export_reports_warnings(clean_scene, monkeypatch, tmp_path):
    bpy = clean_scene
    from zonal.blender.io import exporters

    _room(bpy)

    class Rep:
        warnings = ["w1", "w2"]

        def summary(self):
            return "ok"

    monkeypatch.setattr(exporters, "run_build", lambda *a: Rep())
    assert bpy.ops.export_scene.openstudio_osm(filepath=str(tmp_path / "w.osm")) == {"FINISHED"}


def test_warning_report_and_preferences(clean_scene, monkeypatch):
    bpy = clean_scene
    from zonal.blender import preferences

    class Op:
        def __init__(self):
            self.out = []

        def report(self, kind, msg):
            self.out.append((kind, msg))

    op = Op()
    preferences.report_messages(op, [f"w{i}" for i in range(13)])
    assert preferences.LAST_MESSAGES[-1] == "w12" and len(preferences.LAST_MESSAGES) == 13
    assert len(op.out) == 11 and "3 more" in op.out[-1][1]  # ten warnings + the "more" line
    from types import SimpleNamespace

    prefs = SimpleNamespace(show_warnings=False, unit_system="SI", disable_user_scripts=False)
    monkeypatch.setattr(preferences, "prefs", lambda: prefs)
    op = Op()
    preferences.report_messages(op, ["x"])
    assert op.out == [] and preferences.LAST_MESSAGES == ["x"]  # silent, but still available for the dialog
    prefs.show_warnings = True
    prefs.unit_system = "IP"
    preferences._on_unit_system(prefs, bpy.context)
    assert bpy.context.scene.unit_settings.system == "IMPERIAL"
    prefs.unit_system = "SI"
    preferences._on_unit_system(prefs, bpy.context)
    assert bpy.context.scene.unit_settings.system == "METRIC"
    assert bpy.ops.scene.zonal_show_warnings.poll()
    prefs.disable_user_scripts = True
    with pytest.raises(RuntimeError, match="disabled"):
        bpy.ops.scene.zonal_run_script()
