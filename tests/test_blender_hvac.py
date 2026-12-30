"""HVAC editor in Blender: nodes, snapshot, menus, export."""

from itertools import pairwise
from types import SimpleNamespace

import pytest

from conftest import requires_bpy
from hvac_factory import HEATING, heating, vav
from zonal.core.hvac import catalog as C
from zonal.core.hvac import sockets as S
from zonal.core.hvac import spec as X
from zonal.core.hvac import topology

pytestmark = requires_bpy


@pytest.fixture
def tree(clean_scene):
    from zonal.blender.hvac.tree import TREE

    clean_scene.ops.scene.zonal_hvac_new()
    t = clean_scene.context.scene.zonal.hvac_tree
    assert t.bl_idname == TREE and t.use_fake_user
    return t


def add(tree, name, **values):
    from zonal.blender.hvac.nodes import idname

    node = tree.nodes.new(idname(name))
    for k, v in values.items():
        setattr(node, k, v)
    return node


def link(tree, a, out, b, into):
    return tree.links.new(a.socket(out, output=True), b.socket(into))


def settle():
    """Run what the timer does in a window."""
    from zonal.blender.hvac import tree as T

    for _ in range(4):
        if T.run_listeners() is None:
            return
    raise AssertionError("the listeners change the tree again and again")


def room(bpy, name, zone=""):
    """A space with a floor."""
    col = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(col)
    me = bpy.data.meshes.new(f"{name} Floor")
    x = 10 * len(bpy.data.collections)
    me.from_pydata([(x, 0, 0), (x, 4, 0), (x + 5, 4, 0), (x + 5, 0, 0)], [], [(0, 1, 2, 3)])
    ob = bpy.data.objects.new(me.name, me)
    col.objects.link(ob)
    col.zonal.thermalZone = zone
    return ob


def test_every_node_can_be_added(tree):
    from zonal.blender.hvac import nodes as N

    assert len(N.NODE_CLASSES) == 35
    for name in N.NODE_CLASSES:
        node = add(tree, name)
        sockets = S.sockets(name)
        assert [s.identifier for s in node.inputs] == [s.key for s in sockets.inputs]
        assert [s.identifier for s in node.outputs] == [s.key for s in sockets.outputs]
        assert [s.is_multi_input for s in node.inputs] == [s.multi for s in sockets.inputs]
        assert N.read_group(node.values, C.types()[name]) == {} if name in C.types() else True
        for t, group in node.field_groups():
            assert N.read_group(group, t) == {}, t.name
    assert len({n.uid for n in tree.nodes}) == len(tree.nodes)


def test_every_field_round_trips(tree):
    """A changed value of each field reaches the specification and comes back."""
    from zonal.blender.hvac import nodes as N
    from zonal.core.inspector import inspector_schema as K

    for name in N.NODE_CLASSES:
        node = add(tree, name)
        for t, group in node.field_groups():
            values = {}
            for f in t.fields:
                if f.kind == K.AUTOCALC:
                    values[f.key] = min(1.25, f.max or 2.0) if f.auto else X.AUTOSIZE
                elif f.kind == K.FLOAT:
                    low = f.min if f.min is not None else 0
                    high = f.max if f.max is not None else low + 10
                    values[f.key] = N.rounded(low + (high - low) * 0.37)
                elif f.kind == K.INT:
                    values[f.key] = f.default_value + 1
                elif f.kind == K.BOOL:
                    values[f.key] = not f.default_value
                elif f.kind == K.ENUM:
                    values[f.key] = next((c for c in f.choices if c != f.default), None)
                else:
                    values[f.key] = "Something"
            values = {k: v for k, v in values.items() if v is not None}
            N.write_group(group, t, values)
            assert N.read_group(group, t) == values, t.name


@pytest.mark.parametrize("make", [heating, vav])
def test_tree_and_specification_are_the_same(tree, make):
    from zonal.blender.hvac.snapshot import read_tree, write_tree

    spec = make()
    changed = {
        "loop": {"SizingPlant.designLoopExitTemperature": 70.0, "SizingPlant.loopType": "Condenser"},
        "b1": {"nominalCapacity": 45000.0, "fuelType": "Propane"},
        "rooms": {"SizingZone.zoneHeatingSizingFactor": 1.3},
        "sp": {"schedule": "Hot Water"},
    }
    nodes = tuple(
        X.NodeSpec(n.uid, n.type, n.uid.title(), changed.get(n.uid, {}), n.zones, (i * 10.0, -5.0))
        for i, n in enumerate(spec.nodes)
    )
    spec = X.HvacSpec(nodes, spec.links)
    assert write_tree(spec, tree) == []
    again = read_tree(tree)
    assert again.nodes == spec.nodes
    assert set(again.links) == set(spec.links)
    assert X.loads(X.dumps(again)) == again


def test_unknown_type_is_named(tree):
    from zonal.blender.hvac.snapshot import write_tree

    assert write_tree(X.HvacSpec((X.NodeSpec("a", "FluxCapacitor"),)), tree) == ["FluxCapacitor"]


def test_partners(tree, addon):
    """Every plug button adds a node with a valid link that the checks accept."""
    from zonal.blender.hvac import nodes as N
    from zonal.blender.hvac.snapshot import read_tree

    count = 0
    for name in N.NODE_CLASSES:
        for key in N.partners(name):
            node = add(tree, name)
            result = addon.ops.node.zonal_hvac_partner(tree=tree.name, node=node.name, socket=key)
            assert result == {"FINISHED"}
            (x,) = node.socket(key).links
            assert x.is_valid and not x.from_socket.hide
            assert x.from_node.location.x < node.location.x
            count += 1
    assert count == sum(len(N.partners(n)) for n in N.NODE_CLASSES) > 15
    codes = {i.code for i in topology.analyse(read_tree(tree)).issues}
    assert not codes & {"INVALID_LINK", "WRONG_PART", "WRONG_MEDIUM"}


def test_partners_do_not_lie_on_each_other(tree, addon):
    node = add(tree, "ZoneHVACFourPipeFanCoil")
    for s in node.inputs:
        addon.ops.node.zonal_hvac_partner(tree=tree.name, node=node.name, socket=s.identifier)
    heights = sorted(n.location.y for n in tree.nodes if n != node)
    assert len(heights) == 4 and all(b - a > 80 for a, b in pairwise(heights))


def test_switching_the_use_leaves_no_hidden_link(tree):
    coil, fan, host = (
        add(tree, "CoilHeatingWater"),
        add(tree, "FanVariableVolume"),
        add(tree, "AirTerminalSingleDuctVAVReheat"),
    )
    loop = add(tree, "PlantLoop")
    link(tree, coil, "air", fan, "air")
    link(tree, coil, "water", loop, "demand")
    coil.use = "PART"
    assert [x.to_node.name for x in tree.links] == [loop.name]
    assert coil.socket("air").hide and not coil.socket("part", output=True).hide
    link(tree, coil, "part", host, "reheatCoil")
    coil.use = "STREAM"
    assert not host.socket("reheatCoil").is_linked
    assert [x.to_node.name for x in tree.links] == [loop.name]

    setpoint = add(tree, "SetpointManagerScheduled")
    assert setpoint.socket("air").hide and not setpoint.socket("water").hide
    setpoint.medium = "AIR"
    assert setpoint.socket("water").hide and not setpoint.socket("air").hide


def test_order_reroute_and_mute(tree):
    from zonal.blender.hvac.snapshot import read_tree

    loop = add(tree, "PlantLoop")
    pumps = [add(tree, "PumpConstantSpeed", label=f"P{i}") for i in range(3)]
    for p in reversed(pumps):  # the newest link is on top
        link(tree, p, "water", loop, "supply")
    names = {p.uid: p.label for p in pumps}
    order = {x.order: names[x.source] for x in read_tree(tree).links}
    assert order == {0: "P0", 1: "P1", 2: "P2"}

    boiler, pipe = add(tree, "BoilerHotWater"), add(tree, "PipeAdiabatic")
    reroute = tree.nodes.new("NodeReroute")
    demand = loop.socket("demand")
    tree.links.new(boiler.socket("water", output=True), pipe.socket("water"))
    tree.links.new(pipe.socket("water", output=True), reroute.inputs[0])
    tree.links.new(reroute.outputs[0], demand)

    def into_demand():
        return [x.source for x in read_tree(tree).links if x.input == "demand"]

    assert into_demand() == [pipe.uid]
    pipe.mute = True
    assert into_demand() == [boiler.uid]
    assert pipe.uid not in {n.uid for n in read_tree(tree).nodes}


def test_copies_get_their_own_uid(tree, addon):
    from zonal.blender.hvac.snapshot import read_tree

    a, b = add(tree, "BoilerHotWater"), add(tree, "BoilerHotWater")
    b.uid = a.uid
    assert len({n.uid for n in read_tree(tree).nodes}) == 2  # even before the timer ran
    settle()
    assert a.uid != b.uid
    old = b.uid
    b.copy(a)
    assert b.uid != old


def test_chiller_and_tower_size_their_loops(tree):
    chilled, condenser = add(tree, "PlantLoop"), add(tree, "PlantLoop")
    chiller, tower = add(tree, "ChillerElectricEIR"), add(tree, "CoolingTowerSingleSpeed")
    link(tree, chiller, "supply_water", chilled, "supply")
    link(tree, chiller, "demand_water", condenser, "demand")
    link(tree, tower, "water", condenser, "supply")
    settle()
    assert (chilled.SizingPlant.loopType, condenser.SizingPlant.loopType) == ("Cooling", "Condenser")
    assert chilled.SizingPlant.designLoopExitTemperature == pytest.approx(7.22)
    assert condenser.SizingPlant.loopDesignTemperatureDifference == pytest.approx(5.6)

    own = add(tree, "PlantLoop")
    own.SizingPlant.loopType = "Heating"  # chosen by the user
    link(tree, add(tree, "DistrictCooling"), "water", own, "supply")
    settle()
    assert own.SizingPlant.loopType == "Heating"


def test_first_tree_becomes_active_and_survives(clean_scene, tmp_path):
    from zonal.blender.hvac.snapshot import read_tree, write_tree
    from zonal.blender.hvac.tree import TREE

    bpy = clean_scene
    first = bpy.data.node_groups.new("By Header", TREE)
    variant = bpy.data.node_groups.new("Variant", TREE)
    write_tree(heating(), first)
    write_tree(vav(), variant)
    before = read_tree(first)
    from zonal.blender.hvac.upkeep import adopt

    adopt(first)
    adopt(variant)
    assert bpy.context.scene.zonal.hvac_tree == first
    path = str(tmp_path / "a.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    assert bpy.context.scene.zonal.hvac_tree.name == "By Header"
    assert read_tree(bpy.data.node_groups["By Header"]) == before
    assert "Variant" in bpy.data.node_groups


def test_zones_can_be_added_and_removed(tree, addon):
    node = add(tree, S.THERMAL_ZONES)
    for name in ("A", "B"):
        addon.ops.node.zonal_hvac_zone(tree=tree.name, node=node.name)
        node.zones[node.zone_index].name = name
    addon.ops.node.zonal_hvac_zone(tree=tree.name, node=node.name, remove=True)
    assert [z.name for z in node.zones] == ["A"] and node.zone_index == 0


def test_renaming_follows(tree, addon):
    scene = addon.context.scene
    room(addon, "Office", "Zone 1")
    room(addon, "Hall")
    from zonal.blender.panels.inspector import ensure_item

    ensure_item(scene, "ThermalZone", "Zone 1")
    ensure_item(scene, "ScheduleConstant", "Hot Water")
    rooms, setpoint = add(tree, S.THERMAL_ZONES), add(tree, "SetpointManagerScheduled")
    single = add(tree, "SetpointManagerSingleZoneReheat")
    from zonal.blender.hvac.nodes import set_zones

    set_zones(rooms, ["Zone 1", "Hall"])  # a zone by its name and one by its space
    setpoint.values.schedule = "Hot Water"
    single.values.controlZone = "Zone 1"
    insp = scene.zonal_inspector
    for kind, old, new in (
        ("ThermalZone", "Zone 1", "West"),
        ("ScheduleConstant", "Hot Water", "HW"),
        ("Space", "Hall", "Lobby"),
    ):
        insp.type = kind
        insp.object = old
        insp.name = new
    assert [z.name for z in rooms.zones] == ["West", "Lobby"]
    assert setpoint.values.schedule == "HW" and single.values.controlZone == "West"


def test_export_contains_the_loops(tree, addon, tmp_path):
    import openstudio

    from zonal.blender.hvac.snapshot import write_tree

    for i in (1, 2):
        room(addon, f"R{i}", f"Room {i}")
    write_tree(heating(), tree)
    addon.context.scene["zonalHvac"] = "stale"
    path = tmp_path / "out.osm"
    assert addon.ops.export_scene.openstudio_osm(filepath=str(path), use_selection=False) == {"FINISHED"}
    m = openstudio.osversion.VersionTranslator().loadModel(openstudio.path(str(path))).get()
    (loop,) = m.getPlantLoops()
    assert len(loop.supplyComponents(openstudio.IddObjectType("OS:Boiler:HotWater"))) == 2
    assert len(m.getZoneHVACBaseboardConvectiveWaters()) == 2
    assert len(m.getThermalZones()) == 2


def test_scripts_leave_the_tree_alone(tree, addon):
    """A script replaces the whole scene by the changed model; the systems are not part of that."""
    from zonal.blender.hvac.snapshot import read_tree, write_tree

    bpy = addon
    settings = bpy.context.scene.zonal_scripts
    settings.category, settings.script = "Create Standard Building Shapes", "Set L-Shape Floor Plan"
    settings.output = "SCENE"
    assert bpy.ops.scene.zonal_run_script() == {"FINISHED"}, settings.status
    write_tree(heating(), tree)
    before = read_tree(tree)
    from zonal.user_scripts.alter.model_edits import CATEGORY

    settings.category, settings.script = CATEGORY, "Cleanup Origins"
    count = len(bpy.context.scene.objects)
    assert bpy.ops.scene.zonal_run_script() == {"FINISHED"}, settings.status
    assert len(bpy.context.scene.objects) == count > 0
    assert bpy.context.scene.zonal.hvac_tree == tree and read_tree(tree) == before


class Layout:
    """Records the texts of a drawing."""

    def __init__(self, log=None):
        self.log = [] if log is None else log

    def __getattr__(self, name):
        if name in ("row", "column", "split", "box"):
            return lambda *a, **k: Layout(self.log)
        if name == "panel":
            return lambda *a, **k: (Layout(self.log), Layout(self.log))

        def note(*args, **kw):
            self.log.append((name, kw.get("text", args[1] if name == "prop" else "")))
            return SimpleNamespace()

        return note


def test_every_node_can_be_drawn(tree, addon):
    from zonal.blender.hvac import nodes as N

    for name in N.NODE_CLASSES:
        node = add(tree, name)
        for hide in (False, True):
            node.hide = hide
            assert node.draw_label().startswith(node.bl_label)
        layout = Layout()
        N.HvacNode.draw_buttons(node, addon.context, layout)
        main = sum(len(t.main) for t, _ in node.field_groups())
        assert len(node.main_fields()) == main
        N.HvacNode.draw_buttons_ext(node, addon.context, layout)
        shown = sum(N.shown(f) for t, _ in node.field_groups() for f in t.fields)
        drawn = {text for kind, text in layout.log if kind in ("prop", "label")}
        assert shown == 0 or drawn


def test_missing_inputs_are_named(tree, addon):
    from zonal.blender.hvac import nodes as N

    node = add(tree, "AirTerminalSingleDuctVAVReheat")

    def missing():
        layout = Layout()
        N.HvacNode.draw_buttons(node, addon.context, layout)
        return [t for k, t in layout.log if k == "label" and str(t).startswith("Missing")]

    assert missing() == ["Missing: Zones, Reheat Coil"]
    addon.ops.node.zonal_hvac_partner(tree=tree.name, node=node.name, socket="zones")
    assert missing() == ["Missing: Reheat Coil"]


def test_menus_offer_every_node(tree):
    from zonal.blender.hvac import menus
    from zonal.blender.hvac import nodes as N

    for kinds in (menus.ADD, menus.SWAP):
        found = []
        for menu in kinds:
            fake = SimpleNamespace(layout=None, node_operator=lambda layout, name, found=found, **k: found.append(name))
            menu.draw(fake, None)
        assert sorted(found) == sorted(c.bl_idname for c in N.NODE_CLASSES.values())


def test_names_of_the_factory_are_nodes():
    """The systems of the tests only use types the editor has."""
    from zonal.blender.hvac import nodes as N

    assert set(HEATING.values()) <= set(N.NODE_CLASSES)
