"""Extra Objects: OpenStudio and EnergyPlus objects as text (`core/osm/extra_objects.py`, `panels/extra_objects.py`)."""

from unittest.mock import MagicMock

import pytest

from test_blender_kept import export, load, messages, scene, source, surface  # noqa: F401  (fixtures)
from zonal.core.osm import extra_objects as X

openstudio = pytest.importorskip("openstudio")
MATERIAL = "OS:Material, , Bricks, Rough, 0.1, 0.5, 1800, 900;\n"
WALL = "OS:Construction, , Brick Wall, , Bricks, Bricks;\n"
METER = "Output:Variable, *, Zone Air Temperature, Hourly;\n"


def read(text):
    return X.read(openstudio, [("T", text)])


def put(model, text):
    warnings = []
    extras = X.ModelExtras(openstudio, read(text).model, warnings.append)
    extras.seed(model)
    extras.late(model)
    return warnings


def translated(text, model=None):
    """Objects of the .idf by type, as lists of values, and the warnings."""
    made = model or openstudio.model.exampleModel()
    file = openstudio.energyplus.ForwardTranslator().translateModel(made).toIdfFile()
    warnings = []
    X.add_to_idf(openstudio, file, read(text).energyplus, warnings.append)
    found = {}
    for o in file.objects():
        values = [v.get() if (v := o.getString(i)).is_initialized() else "" for i in range(o.numFields())]
        found.setdefault(o.iddObject().name(), []).append(values)
    return found, warnings


# --- reading


def test_comments_and_lines():
    objects, rest = X.split("! a; b\nZone,\n  My\n   Zone, !- Name; or not\n  3;\n\n;Timestep,4; Zone, open")
    assert objects == [["Zone", "My Zone", "3"], ["Timestep", "4"]] and rest == "Zone, open"


def test_what_is_wrong_in_a_text():
    text = "Nonsense, 1; Timestep, 700; SimulationControl, maybe; Timestep, 1, 2; OS:Timestep, , x; Zone, open"
    problems = "\n".join(read(text).problems)
    for part in (
        "no semicolon at the end: Zone, open",
        "no object type Nonsense",
        "Number of Timesteps per Hour = 700 is out of range",
        "Do Zone Sizing Calculation = maybe is not a value this field takes",
        "Timestep: has 2 fields, there are only 1",
        "OS:Timestep: Number of Timesteps per Hour = x is not",
    ):
        assert part in problems
    assert not read(MATERIAL + WALL + METER).problems


def test_other_version():
    now = openstudio.energyPlusVersion()
    assert not read(f"Version, {now.rpartition('.')[0]};").problems and not read("Version, 9.4;").objects
    assert "is for EnergyPlus 9.4" in read("Version, 9.4;").problems[0]


def test_looks_like_objects():
    assert X.has_objects(METER) and not X.has_objects("hello") and not X.has_objects("3, 4; 5, 6;")


# --- into the model


def test_names_and_handles():
    m = openstudio.model.Model()
    handle = "{11111111-1111-1111-1111-111111111111}"
    layers = f"OS:Construction, , By Handle, , {handle};"
    assert put(m, WALL + layers + MATERIAL.replace(", ,", f", {handle},")) == []
    assert [len(m.getConstructionByName(n).get().layers()) for n in ("Brick Wall", "By Handle")] == [2, 1]


def test_changes_what_is_there():
    m = openstudio.model.exampleModel()
    zone = m.getThermalZones()[0]
    zone.sizingZone().setZoneHeatingDesignSupplyAirTemperature(41)
    sizing = f"OS:Sizing:Zone, , {zone.nameString()}, SupplyAirTemperature, 12.5;"
    before = len(m.objects())
    assert put(m, sizing + "OS:SimulationControl, , Yes;") == []
    assert zone.sizingZone().zoneCoolingDesignSupplyAirTemperature() == 12.5
    assert zone.sizingZone().zoneHeatingDesignSupplyAirTemperature() == 41  # not in the text
    assert m.getSimulationControl().doZoneSizingCalculation()
    assert len(m.objects()) <= before + 1


def test_twice_is_once():
    m = openstudio.model.exampleModel()
    text = MATERIAL + WALL + "OS:Output:Variable, , , *, Zone Mean Air Temperature, Hourly;"
    put(m, text)
    before = len(m.objects())
    put(m, text)
    assert len(m.objects()) == before


def test_missing_references():
    warnings = put(
        openstudio.model.Model(),
        "OS:Construction, , A, , Nope; OS:Construction, , B, , {11111111-1111-1111-1111-111111111111};",
    )
    assert "Nope: there is no such object" in warnings[0] and "is not in the text" in warnings[1]


# --- into the .idf


def test_energyplus_objects():
    zone = openstudio.model.exampleModel().getThermalZones()[0].nameString()
    text = METER * 2 + f"Zone, {zone}, 45; Timestep, 4; Sizing:Zone, {zone}, SupplyAirTemperature, 13;"
    found, warnings = translated(text)
    plain, _ = translated("")
    assert not warnings
    assert found["Output:Variable"].count(["*", "Zone Air Temperature", "Hourly"]) == 1
    assert found["Timestep"] == [["4"]]
    assert len(found["Zone"]) == len(plain["Zone"]) and found["Zone"][-1][:2] == [zone, "45"]
    assert found["Zone"][-1][2:] == plain["Zone"][0][2:]  # what the text leaves out
    assert len(found["Sizing:Zone"]) == len(plain.get("Sizing:Zone", [0]))


def test_unknown_names():
    _found, warnings = translated("ElectricEquipment, Plug, Attic, Always, EquipmentLevel, 100;")
    assert any("there is no Attic" in w for w in warnings) and any("there is no Always" in w for w in warnings)


# --- in Blender


def paste(bpy, text):
    assert bpy.ops.scene.zonal_extra_paste(text=text) == {"FINISHED"}
    return bpy.context.scene.zonal.extra[-1]


def test_export(scene, clean_scene, export, tmp_path):  # noqa: F811
    from zonal.blender.panels.props import category_names

    item = paste(clean_scene, MATERIAL + WALL + METER)
    assert item.summary == "1 OS:Material, 1 OS:Construction, 1 Output:Variable" and not item.problems
    assert "Brick Wall" in category_names(scene, "construction")
    m = export()
    assert len(m.getConstructionByName("Brick Wall").get().layers()) == 2
    assert "1 added EnergyPlus object(s) are left out" in messages()
    out = tmp_path / "out.idf"
    clean_scene.ops.export_scene.openstudio_idf(filepath=str(out))
    assert "Zone Air Temperature" in out.read_text() and "left out: only" not in messages()
    item.use = False
    assert not export().getConstructionByName("Brick Wall").is_initialized()


def test_kept_value_comes_back(scene, clean_scene, export):  # noqa: F811
    item = paste(clean_scene, "OS:Sizing:Parameters, , 1.5;")
    assert export().getSizingParameters().heatingSizingFactor() == 1.5
    item.use = False
    assert export().getSizingParameters().heatingSizingFactor() == 1.77


def test_buttons(scene, clean_scene, tmp_path):  # noqa: F811
    ops, extra = clean_scene.ops.scene, scene.zonal.extra
    with pytest.raises(RuntimeError, match="No OpenStudio or EnergyPlus objects"):
        ops.zonal_extra_paste(text="hello")
    file = tmp_path / "mine.idf"
    file.write_text(METER)
    assert ops.zonal_extra_open(filepath=str(file)) == {"FINISHED"} and extra[0].text.name == "mine.idf"
    assert ops.zonal_extra_new() == {"FINISHED"} and not extra[1].problems
    extra[1].text.write("Nonsense, 1;")
    assert ops.zonal_extra_check(index=1) == {"FINISHED"} and extra[1].problems == "there is no object type Nonsense"
    assert ops.zonal_extra_edit(index=1) == {"FINISHED"}
    from zonal.blender.panels.extra_objects import VIEW3D_PT_zonal_extra_objects as Panel

    layout = MagicMock()
    Panel.draw(type("Fake", (), {"layout": layout})(), clean_scene.context)
    assert ops.zonal_extra_remove(index=1) == {"FINISHED"} and len(extra) == 1
    assert ops.zonal_extra_remove(index=5) == {"CANCELLED"}


def test_check_for_idf(scene, clean_scene):  # noqa: F811
    from zonal.blender.io.exporters import build_options, export_targets, scene_faces
    from zonal.core.osm.format_check import check_format

    paste(clean_scene, "ElectricEquipment, Plug, Attic, Always, EquipmentLevel, 100;")
    context = clean_scene.context
    overrides = export_targets(context, False)
    found = check_format(scene_faces(context, overrides, 1.0), build_options(context, overrides, scale=1.0), "idf")
    assert any("there is no Attic" in f.message for f in found)


def test_files_and_texts_that_cannot_be_used(scene, clean_scene, tmp_path, monkeypatch):  # noqa: F811
    from zonal.blender.panels import extra_objects as panel

    ops, extra = clean_scene.ops.scene, scene.zonal.extra
    (tmp_path / "a.txt").write_text("hello")
    for name, reason in (("missing.idf", "No such file"), ("a.txt", "No OpenStudio or EnergyPlus objects")):
        with pytest.raises(RuntimeError, match=reason):
            ops.zonal_extra_open(filepath=str(tmp_path / name))
    assert not extra
    assert ops.zonal_extra_check(index=3) == {"CANCELLED"} == ops.zonal_extra_edit(index=3)
    item = paste(clean_scene, METER)
    text, item.text = item.text, None  # deleted in the Text Editor
    assert item.summary == item.problems == ""
    assert ops.zonal_extra_check(index=0) == {"CANCELLED"} == ops.zonal_extra_edit(index=0)

    def fail(*_args):
        raise ImportError("no openstudio")

    monkeypatch.setattr(panel, "refresh", fail)
    item.text = text
    assert item.problems == "no openstudio"
    with pytest.raises(RuntimeError, match="no openstudio"):
        ops.zonal_extra_check(index=0)


def test_long_list_of_problems_is_cut(scene, clean_scene):  # noqa: F811
    from zonal.blender.panels import extra_objects as panel

    item = paste(clean_scene, METER)
    item.problems = "\n".join(f"problem {i}" for i in range(panel.SHOWN + 3))
    layout = MagicMock()
    panel.VIEW3D_PT_zonal_extra_objects.draw(type("Fake", (), {"layout": layout})(), clean_scene.context)
    calls = str(layout.mock_calls)
    assert f"problem {panel.SHOWN - 1}" in calls and f"problem {panel.SHOWN}'" not in calls
    assert "3 more problems" in calls


def test_text_is_shown_in_an_editor(monkeypatch):
    """In an open Text Editor, else in a new window."""
    from types import SimpleNamespace

    from zonal.blender.panels import extra_objects as panel

    def window(kind):
        area = SimpleNamespace(type=kind, spaces=SimpleNamespace(active=SimpleNamespace(text=None)))
        return SimpleNamespace(screen=SimpleNamespace(areas=[area]))

    windows = [window("VIEW_3D"), window("TEXT_EDITOR")]
    opened = []

    def window_new():
        opened.append(1)
        windows.append(window("VIEW_3D"))

    app, wm = SimpleNamespace(background=False), SimpleNamespace(window_new=window_new)
    monkeypatch.setattr(panel, "bpy", SimpleNamespace(app=app, ops=SimpleNamespace(wm=wm)))
    context = SimpleNamespace(window=windows[0], window_manager=SimpleNamespace(windows=windows))
    panel.show(context, "first")
    assert windows[1].screen.areas[0].spaces.active.text == "first" and not opened
    del windows[1]
    panel.show(context, "second")
    assert opened and windows[1].screen.areas[0].type == "TEXT_EDITOR"
    assert windows[1].screen.areas[0].spaces.active.text == "second"


def test_handwritten_objects_need_no_handle():
    """A text written by hand can leave the handle out; schedules made here are not pruned."""
    model = openstudio.model.Model()
    assert not put(model, "OS:Schedule:Constant, Half, , 0.5;")
    found = model.getScheduleConstantByName("Half")
    assert found.is_initialized() and found.get().value() == 0.5


def test_object_openstudio_cannot_create_is_reported():
    warnings, model = [], MagicMock()
    extras = X.ModelExtras(openstudio, read(MATERIAL).model, warnings.append)
    extras.target = lambda _model, _extra: None
    extras.put(model, list(extras.waiting))
    assert warnings == ["T: OpenStudio cannot create OS:Material"] and not extras.waiting
