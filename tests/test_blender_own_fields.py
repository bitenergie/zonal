"""All Fields: values for OpenStudio fields Zonal has no control for (`all_fields.py`, `blender/data/own_fields.py`)."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from test_blender_kept import export, load, messages, scene, source, surface  # noqa: F401  (fixtures)
from zonal.core.osm import all_fields as A

openstudio = pytest.importorskip("openstudio")
GROUND = "OS_GroundHeatExchanger_Vertical"
TABLE = "G-Function Ln(T/Ts) Value, G-Function G Value"


def labels(kind):
    return [f.label for f in A.fields_of(openstudio, kind)]


def test_fields_of_a_type():
    assert "View Factor to Ground" in labels("OS_Surface")
    assert not {"Surface Type", "Construction Name", "Vertex X-coordinate"} & set(labels("OS_Surface"))
    zone = labels("OS_ThermalZone")
    assert "Daylighting Controls Availability Schedule Name" in zone
    assert labels("OS_Daylighting_Control") == labels("OS_Glare_Sensor") == []  # the place is that of the empty
    assert not {"Zone Air Node Name", "Use Ideal Air Loads", "Zone Air Inlet Port List"} & set(zone)
    assert labels(GROUND)[-1] == TABLE
    assert "Number of Bore Holes" not in labels(GROUND)  # on the node


def test_every_type_has_a_description():
    from zonal.core.hvac import catalog
    from zonal.core.inspector import inspector_schema

    for name in (*catalog.types(), *inspector_schema.TYPES):
        kind = A.idd_type(openstudio, name)
        assert kind, name
        assert all(f.label for f in A.fields_of(openstudio, kind))


@pytest.mark.parametrize("text", ["-10, 1.5; 0, 9", "-10\t1.5\r\n0\t9\n", "[(-10, 1.5), (0, 9)]", "-10 1.5 0 9"])
def test_tables(text):
    assert A.table_text(A.table(text), 2) == "-10, 1.5; 0, 9"
    assert not A.problem(A.LIST, text, 2)


def test_problems():
    assert A.problem(A.FLOAT, "x") == A.problem(A.LIST, "1, x", 2) == A.problem(A.FLOAT, "nan") == "not a number"
    assert A.problem(A.INT, "1.5") == "not a whole number"
    assert A.problem(A.LIST, "1, 2, 3", 2) == "a group is not complete"
    assert not any(A.problem(A.FLOAT, x) for x in ("", "1e-3", "autosize", "Autocalculate"))


def test_damaged_values_are_ignored():
    assert A.loads("{") == A.loads('[["node"]]') == A.loads(None) == []
    values = [A.Value("item", "Zone", "OS_ThermalZone", "Volume", "3")]
    assert A.loads(A.dumps(values)) == values


def test_refused_values():
    m = openstudio.model.Model()
    zone = openstudio.model.ThermalZone(m)
    building, choice = m.getBuilding(), "Relocatable"
    schedule = "Daylighting Controls Availability Schedule Name"
    assert not A.set_value(openstudio, building, choice, "true")
    assert A.set_value(openstudio, building, choice, "nonsense") == "OpenStudio refused it"
    assert A.set_value(openstudio, zone, schedule, "nothing") == "there is no nothing"
    assert A.set_value(openstudio, zone, "Colour", "1") == "there is no such field"
    bores = openstudio.model.GroundHeatExchangerVertical(m)
    before = len(bores.gFunctions())
    assert A.set_value(openstudio, bores, TABLE, "1, 2, 3") and len(bores.gFunctions()) == before


# --- in Blender ------------------------------------------------------------------------------


def choose(scene, kind, name):  # noqa: F811
    chosen = scene.zonal_inspector
    chosen.type = kind
    chosen.object = name


def node(scene, kind="GroundHeatExchangerVertical"):  # noqa: F811
    return next(n for n in scene.zonal.hvac_tree.nodes if getattr(n, "hvac_type", "") == kind)


def test_surface_space_and_building(scene, clean_scene, export):  # noqa: F811
    add = clean_scene.ops.scene.zonal_field_add
    choose(scene, "Surface", "Surface 1")
    assert add(field="View Factor to Ground") == {"FINISHED"}
    fields = clean_scene.data.objects["Surface 1"].zonal.own_fields
    assert fields[0].value == "0.37"  # of the imported file
    assert add(field="View Factor to Ground") == {"CANCELLED"} and len(fields) == 1
    fields[0].value = "0.5"
    choose(scene, "Space", "Space 1")
    add(field="Design Specification Outdoor Air Object Name")
    clean_scene.data.collections["Space 1"].zonal.own_fields[0].value = "Much Air"
    choose(scene, "Building", "Building")
    from zonal.blender.panels import inspector

    item = inspector.ensure_item(scene, "Building", scene.zonal_inspector.object)
    add(field="Standards Number of Stories")
    item.own_fields[0].value = "3"
    m = export()
    assert surface(m, "Surface 1").viewFactortoGround().get() == 0.5
    space = m.getSpaceByName("Space 1").get()
    assert not space.isDesignSpecificationOutdoorAirDefaulted()
    assert space.designSpecificationOutdoorAir().get().nameString() == "Much Air"
    assert m.getBuilding().standardsNumberOfStories().get() == 3


def test_table_of_a_node(scene, clean_scene, export):  # noqa: F811
    n = node(scene)
    names = {"tree": n.id_data.name, "node": n.name}
    assert clean_scene.ops.scene.zonal_field_add(field=TABLE, **names) == {"FINISHED"}
    item = n.own_fields[0]
    assert A.table(item.value) == ["-10", "1.5", "0", "9"]
    assert clean_scene.ops.scene.zonal_field_paste(index=0, text="-8 1\n-4 2\n0 3", **names) == {"FINISHED"}
    assert item.value == "-8, 1; -4, 2; 0, 3"
    with pytest.raises(RuntimeError, match="No table"):
        clean_scene.ops.scene.zonal_field_paste(index=0, text="hello", **names)
    group = next(g for _t, g in n.field_groups())
    group.numberofBoreHoles = 20
    m = export()
    bores = m.getGroundHeatExchangerVerticals()[0]
    assert [(g.lnValue(), g.gValue()) for g in bores.gFunctions()] == [(-8, 1), (-4, 2), (0, 3)]
    assert "g-functions are still" not in messages()
    assert clean_scene.ops.scene.zonal_field_remove(index=0, **names) == {"FINISHED"}
    assert len(export().getGroundHeatExchangerVerticals()[0].gFunctions()) == 2
    assert "Number of Bore Holes changed, but the g-functions are still those of in.osm" in messages()


def test_wrong_value_is_reported(scene, clean_scene, export):  # noqa: F811
    choose(scene, "Surface", "Surface 1")
    clean_scene.ops.scene.zonal_field_add(field="View Factor to Ground")
    clean_scene.data.objects["Surface 1"].zonal.own_fields[0].value = "7"
    assert surface(export(), "Surface 1").viewFactortoGround().get() == pytest.approx(0.37)
    assert "Surface 1: View Factor to Ground = 7: OpenStudio refused it" in messages()


def test_drawing(scene, clean_scene):  # noqa: F811
    from zonal.blender.data import own_fields

    layout = MagicMock()
    layout.panel.return_value = (layout, layout)
    layout.column.return_value = layout.row.return_value = layout
    n = node(scene)
    own_fields.draw(layout, own_fields.node_owner(n), n)
    clean_scene.ops.scene.zonal_field_add(tree=n.id_data.name, node=n.name, field=TABLE)
    n.own_fields[0].value = "1, 2, 3"
    own_fields.draw(layout, own_fields.node_owner(n), n)
    text = str(layout.mock_calls)
    assert "zonal_field_paste" in text and "a group is not complete" in text and "All Fields (1)" in text
    own_fields.draw(layout, None)


def test_suggestions(scene, clean_scene):  # noqa: F811
    from zonal.blender.data import own_fields

    context = clean_scene.context
    offered = lambda kind, name: own_fields._search(SimpleNamespace(type=kind, name=name), context, "")
    assert {x.lower() for x in offered("OS_Building", "Relocatable")} == {"true", "false"}
    assert offered("OS_Space", "Design Specification Outdoor Air Object Name") == offered(
        "OS_SpaceType", "Design Specification Outdoor Air Object Name"
    )
    assert offered("OS_Surface", "View Factor to Ground") == []


def test_kept_by_scripts(scene, clean_scene):  # noqa: F811
    from zonal.blender.panels import scripts

    choose(scene, "Surface", "Surface 1")
    clean_scene.ops.scene.zonal_field_add(field="View Factor to Ground")
    context = clean_scene.context
    src = scripts._scene_model(context)
    scripts.replace_scene(SimpleNamespace(report=lambda *_a: None), context, src, src.model, "Script")
    assert [f.value for f in clean_scene.data.objects["Surface 1"].zonal.own_fields] == ["0.37"]


def test_copied_node_keeps_them(scene, clean_scene):  # noqa: F811
    from zonal.blender.data import own_fields

    n = node(scene)
    clean_scene.ops.scene.zonal_field_add(tree=n.id_data.name, node=n.name, field=TABLE)
    values = own_fields.collect(scene, {})
    assert [(v.where, v.name, v.type, v.field) for v in values] == [("node", n.uid, GROUND, TABLE)]
