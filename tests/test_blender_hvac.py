"""HVAC editor in Blender: nodes, snapshot, menus, export."""

from itertools import pairwise
from types import SimpleNamespace

import pytest

from conftest import requires_bpy
from hvac_factory import EACH_FAN, HEATING, dual, heating, plenums, vav, vrf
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

    assert len(N.NODE_CLASSES) == 124
    for name in N.NODE_CLASSES:
        node = add(tree, name)
        sockets = S.sockets(name)
        schedules = [i for i, x in S.schedule_inputs(name).items() if x.main]
        assert [s.identifier for s in node.inputs] == [s.key for s in sockets.inputs] + schedules
        assert [s.identifier for s in node.outputs] == [s.key for s in sockets.outputs]
        assert [s.is_multi_input for s in node.inputs] == [s.multi for s in sockets.inputs] + [False] * len(schedules)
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


@pytest.mark.parametrize("make", [heating, vav, plenums, dual, lambda: dual(**EACH_FAN, fields={"air": {}})])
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


def test_zone_list_rows_can_be_clicked(tree, addon):
    """A field with `search` in a row takes the click, so rows are labels and the field is below the list."""
    from zonal.blender.hvac import nodes as N

    node = add(tree, S.THERMAL_ZONES)
    N.set_zones(node, ["A", "B"])
    row, below = Layout(), Layout()
    N.ZONAL_UL_hvac_zones.draw_item(None, addon.context, row, node, node.zones[1], 0, node, "zone_index", 1)
    assert row.log == [("label", "B")]
    N.draw_zone_list(node, below)
    assert ("prop", "name") in below.log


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
        if name in ("row", "column", "split", "box", "grid_flow"):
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
            name, node.name = node.name, f"{node.bl_label}.001"
            assert node.draw_label().startswith(node.name)
            node.name = name
        layout = Layout()
        N.HvacNode.draw_buttons(node, addon.context, layout)
        main = sum(len(t.main) for t, _ in node.field_groups())
        assert len(node.main_fields()) == main
        N.HvacNode.draw_buttons_ext(node, addon.context, layout)
        shown = sum(len(t.fields) for t, _ in node.field_groups())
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

    assert all(menu.__name__.isidentifier() for menu in menus.CLASSES)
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


# --- zones from the 3D view -------------------------------------------------------------------


@pytest.fixture
def rooms(tree, addon):
    """Three rooms on two storeys; Hall has no zone of its own."""
    made = {n: room(addon, n, z) for n, z in (("Room 10", "Zone 10"), ("Room 2", "Zone 2"), ("Hall", ""))}
    for name, storey in (("Room 10", "Top"), ("Room 2", "Ground"), ("Hall", "Ground")):
        addon.data.collections[name].zonal.buildingStory = storey
    addon.context.view_layer.update()
    return made


def names_of(node):
    return [z.name for z in node.zones]


def pick(bpy, *objects):
    for ob in bpy.context.view_layer.objects:
        ob.select_set(ob in objects)


def test_grab_selection(tree, rooms, addon):
    node = add(tree, S.THERMAL_ZONES)
    grab = addon.ops.node.zonal_hvac_grab
    where = {"tree": tree.name, "node": node.name}
    pick(addon)
    assert grab(**where) == {"CANCELLED"}
    pick(addon, rooms["Room 10"], rooms["Room 2"])
    assert grab(**where) == {"FINISHED"} and names_of(node) == ["Zone 2", "Zone 10"]
    pick(addon, rooms["Hall"])
    assert grab(**where, extend=True) == {"FINISHED"} and names_of(node) == ["Zone 2", "Zone 10", "Hall"]
    grab(**where)
    assert names_of(node) == ["Hall"]
    pick(addon)  # stored, not live
    assert names_of(node) == ["Hall"]


def test_select_rooms_and_floor_area(tree, rooms, addon):
    from zonal.blender.hvac.nodes import set_zones
    from zonal.blender.hvac.zones import floor_area

    node = add(tree, S.THERMAL_ZONES)
    set_zones(node, ["Zone 2", "Hall", "Gone"])
    pick(addon, rooms["Room 10"])
    where = {"tree": tree.name, "node": node.name}
    assert addon.ops.node.zonal_hvac_rooms(**where) == {"FINISHED"}
    assert {o.name for o in addon.context.selected_objects} == {"Room 2 Floor", "Hall Floor"}
    assert floor_area(node) == pytest.approx(40)
    set_zones(node, ["Gone"])
    assert addon.ops.node.zonal_hvac_rooms(**where) == {"CANCELLED"} and floor_area(node) == 0


def test_fill_zones(tree, rooms, addon):
    first, second = add(tree, S.THERMAL_ZONES), add(tree, S.THERMAL_ZONES)
    fill = addon.ops.node.zonal_hvac_fill
    assert fill(tree=tree.name, node=first.name, source="STOREY:Ground") == {"FINISHED"}
    assert names_of(first) == ["Hall", "Zone 2"]
    assert fill(tree=tree.name, node=second.name, source="FREE") == {"FINISHED"}
    assert names_of(second) == ["Zone 10"]
    third = add(tree, S.THERMAL_ZONES)
    assert fill(tree=tree.name, node=third.name, source="FREE") == {"CANCELLED"}


# --- checks -----------------------------------------------------------------------------------


def codes(bpy):
    return [i.code for i in bpy.context.window_manager.zonal.hvac_issues]


def test_check_system(tree, addon, tmp_path):
    from test_ddy import NAMES, new_day
    from zonal.blender.hvac import nodes as N
    from zonal.blender.hvac.snapshot import write_tree
    from zonal.blender.panels.inspector import ensure_item

    bpy = addon
    scene = bpy.context.scene
    room(bpy, "R1", "Room 1")
    write_tree(heating(), tree)
    assert bpy.ops.node.zonal_hvac_check() == {"FINISHED"}
    assert codes(bpy) == ["NO_DESIGN_DAYS", "UNKNOWN_ZONE", "NO_THERMOSTAT"]  # errors first
    ensure_item(scene, "ThermalZone", "Room 1").heatingSetpoint = "Heat"
    room(bpy, "Room 2")
    ensure_item(scene, "ThermalZone", "Room 2").heatingSetpoint = "Heat"
    path = tmp_path / "a.ddy"
    path.write_text("".join(new_day(n) for n in NAMES), encoding="utf-8")
    ensure_item(scene, "WeatherFile", "Weather File").ddyPath = str(path)
    bpy.ops.node.zonal_hvac_check()
    assert codes(bpy) == []

    # after the first check every change is checked again, and the node tells its problem
    loop = next(n for n in tree.nodes if n.hvac_type == "PlantLoop")
    tree.nodes.remove(next(n for n in tree.nodes if n.hvac_type == "PumpVariableSpeed"))
    settle()
    assert codes(bpy) == ["NO_PUMP"]
    layout = Layout()
    N.HvacNode.draw_buttons(loop, bpy.context, layout)
    assert ("label", "has no pump") in layout.log
    bpy.context.window_manager.zonal.hvac_index = 0
    assert [n for n in tree.nodes if n.select] == [loop] and tree.nodes.active == loop


def test_check_follows_the_scene(tree, addon, tmp_path):
    """What is solved outside of the node editor leaves the list too, with or without a weather file."""
    from test_ddy import NAMES, new_day
    from zonal.blender.hvac import check as K
    from zonal.blender.hvac.snapshot import write_tree
    from zonal.blender.panels.inspector import ensure_item

    bpy = addon
    scene, state = bpy.context.scene, bpy.context.window_manager.zonal

    def scene_settles():
        bpy.context.view_layer.update()
        assert bpy.app.timers.is_registered(K.recheck_scene)
        bpy.app.timers.unregister(K.recheck_scene)
        K.recheck_scene()

    room(bpy, "R1", "Room 1")
    room(bpy, "R2", "Room 2")
    write_tree(heating(), tree)
    settle()
    bpy.ops.node.zonal_hvac_check()
    assert codes(bpy) == ["NO_DESIGN_DAYS", "NO_THERMOSTAT"]
    for name in ("Room 1", "Room 2"):
        ensure_item(scene, "ThermalZone", name).heatingSetpoint = "Heat"
    scene_settles()
    assert codes(bpy) == ["NO_DESIGN_DAYS"]
    state.hvac_index = 0
    bpy.data.objects["R1 Floor"].location.z = 1
    scene_settles()
    assert state.hvac_index == 0  # nothing new: the chosen line stays

    path = tmp_path / "a.ddy"
    path.write_text("".join(new_day(n) for n in NAMES), encoding="utf-8")
    weather = ensure_item(scene, "WeatherFile", "Weather File")
    weather.ddyPath = str(path)
    scene_settles()
    assert codes(bpy) == []
    weather.ddyPath = ""
    scene_settles()
    assert codes(bpy) == ["NO_DESIGN_DAYS"]

    K._file_opened()
    assert (codes(bpy), state.hvac_checked) == ([], "")


def test_zone_size_factor_and_design_days_reach_the_file(tree, addon, tmp_path):
    import openstudio

    from test_ddy import NAMES, new_day
    from zonal.blender.hvac.snapshot import write_tree
    from zonal.blender.panels.inspector import ensure_item

    for i in (1, 2):
        room(addon, f"R{i}", f"Room {i}")
    write_tree(heating(), tree)
    (tmp_path / "town.ddy").write_text("".join(new_day(n) for n in NAMES), encoding="utf-8")
    epw = tmp_path / "town.epw"
    epw.write_text("LOCATION,Town,-,CHE,TMY,1,47.5,8.5,1,400\n", encoding="utf-8")
    item = ensure_item(addon.context.scene, "WeatherFile", "Weather File")
    item.epwPath = str(epw)
    assert item.ddyPath == str(tmp_path / "town.ddy")  # found next to the weather file
    next(n for n in tree.nodes if n.hvac_type == S.THERMAL_ZONES).SizingZone.zoneHeatingSizingFactor = 1.3
    path = tmp_path / "out.osm"
    addon.ops.export_scene.openstudio_osm(filepath=str(path), use_selection=False)
    m = openstudio.osversion.VersionTranslator().loadModel(openstudio.path(str(path))).get()
    assert len(m.getDesignDays()) == 2
    assert {z.sizingZone().zoneHeatingSizingFactor().get() for z in m.getThermalZones()} == {1.3}


def test_arrange(tree):
    from zonal.blender.hvac.ops import arrange_tree
    from zonal.blender.hvac.snapshot import write_tree

    write_tree(vav(), tree)
    arrange_tree(tree)
    for x in tree.links:
        assert x.from_node.location.x + x.from_node.width < x.to_node.location.x


# --- ready-made systems and import ------------------------------------------------------------


def of_type(tree, name):
    return [n for n in tree.nodes if getattr(n, "hvac_type", "") == name]


def overlapping(tree):
    from zonal.blender.hvac.ops import node_height

    boxes = [(n.name, *n.location_absolute, n.width, node_height(n)) for n in tree.nodes]
    return [
        (a, b)
        for i, (a, ax, ay, aw, ah) in enumerate(boxes)
        for b, bx, by, bw, bh in boxes[:i]
        if ax < bx + bw and bx < ax + aw and ay > by - bh and by > ay - ah
    ]


def test_ready_made_system(tree, rooms, addon):
    pytest.importorskip("openstudio")
    ready = addon.ops.node.zonal_hvac_ready_made
    pick(addon)
    assert ready(system="7", source="SELECTED") == {"CANCELLED"} and not tree.nodes
    pick(addon, rooms["Room 10"], rooms["Hall"])
    assert ready(system="7", source="SELECTED") == {"FINISHED"}
    settle()
    (zones,) = of_type(tree, S.THERMAL_ZONES)
    assert names_of(zones) == ["Hall", "Zone 10"]
    assert codes(addon) == [] and topology.analyse(read(tree)).issues == []
    first = set(tree.nodes)
    # the rest gets another one, below the first
    assert ready(system="3", source="FREE") == {"FINISHED"}
    new = set(tree.nodes) - first
    assert {n for n in tree.nodes if n.select} == new
    assert max(n.location.y for n in new) < min(n.location.y for n in first)
    assert names_of(next(n for n in new if n.hvac_type == S.THERMAL_ZONES)) == ["Zone 2"]
    assert not overlapping(tree)
    assert ready(system="3", source="FREE") == {"CANCELLED"}
    assert len({n.uid for n in tree.nodes}) == len(tree.nodes)


def read(tree):
    from zonal.blender.hvac.snapshot import read_tree

    return read_tree(tree)


def test_ready_made_systems_with_outdoor_air_loop(tree, rooms, addon):
    pytest.importorskip("openstudio")
    for system in ("11", "12", "13", "14"):
        tree.nodes.clear()
        assert addon.ops.node.zonal_hvac_ready_made(system=system, source="FREE") == {"FINISHED"}
        settle()
        assert codes(addon) == [] and topology.analyse(read(tree)).issues == []
        assert len(of_type(tree, "AirLoopHVAC")) == 1 and not overlapping(tree)


def test_ready_made_system_makes_the_tree(clean_scene):
    pytest.importorskip("openstudio")
    room(clean_scene, "Room", "Zone")
    assert clean_scene.ops.node.zonal_hvac_ready_made(system="2", source="FREE") == {"FINISHED"}
    tree = clean_scene.context.scene.zonal.hvac_tree
    assert len(of_type(tree, "ZoneHVACPackagedTerminalHeatPump")) == 1


@pytest.fixture
def model_file(tree, rooms, addon, tmp_path):
    """An exported model with a VAV system and a component the editor does not know."""
    openstudio = pytest.importorskip("openstudio")
    pick(addon)
    addon.ops.node.zonal_hvac_ready_made(system="7", source="FREE")
    path = tmp_path / "Office.osm"
    addon.ops.export_scene.openstudio_osm(filepath=str(path), use_selection=False)
    m = openstudio.osversion.VersionTranslator().loadModel(openstudio.path(str(path))).get()
    loop = m.getAirLoopHVACs()[0]
    openstudio.model.Duct(m).addToNode(loop.supplyOutletNode())
    schedule = openstudio.model.ScheduleRuleset(m, 60.0)
    schedule.setName("Heating Water")
    limits = openstudio.model.ScheduleTypeLimits(m)
    limits.setUnitType("Temperature")
    schedule.setScheduleTypeLimits(limits)
    hot = next(p for p in m.getPlantLoops() if p.nameString() == "Hot Water Loop")
    manager = hot.supplyOutletNode().setpointManagers()[0].to_SetpointManagerScheduled().get()
    assert manager.setSchedule(schedule)
    m.save(openstudio.path(str(path)), True)
    return path


def test_import_hvac(tree, model_file, addon, tmp_path):
    import openstudio

    from zonal.blender import preferences

    expected = read(tree)
    for t in list(addon.data.node_groups):
        addon.data.node_groups.remove(t)
    for col in list(addon.data.collections):
        addon.data.batch_remove([*col.objects])
        addon.data.collections.remove(col)
    assert addon.ops.import_scene.openstudio_osm(filepath=str(model_file)) == {"FINISHED"}
    scene = addon.context.scene
    found = scene.zonal.hvac_tree
    assert found.name == "Office" and found.use_fake_user and not overlapping(found)
    settle()
    assert sorted(n.type for n in read(found).nodes) == sorted(n.type for n in expected.nodes)
    messages = "\n".join(preferences.LAST_MESSAGES)
    assert "Duct has no node, kept for the export: Duct" in messages
    assert "add the file as a template" not in messages  # its schedules are kept
    out = tmp_path / "again.osm"
    assert addon.ops.export_scene.openstudio_osm(filepath=str(out), use_selection=False) == {"FINISHED"}
    assert not [m for m in preferences.LAST_MESSAGES if "ignored" in m]
    m = openstudio.osversion.VersionTranslator().loadModel(openstudio.path(str(out))).get()
    assert len(m.getAirLoopHVACs()) == 1 and len(m.getPlantLoops()) == 3
    assert len(m.getAirTerminalSingleDuctVAVReheats()) == 2  # Hall has no zone in the file
    # a second import is a variant
    addon.ops.import_scene.openstudio_osm(filepath=str(model_file))
    assert scene.zonal.hvac_tree == found and len(addon.data.node_groups) == 2
    assert any("was added as a variant" in m for m in preferences.LAST_MESSAGES)
    addon.ops.import_scene.openstudio_osm(filepath=str(model_file), import_hvac=False)
    assert len(addon.data.node_groups) == 2


# --- performance curves

EFFICIENCY = "normalizedBoilerEfficiencyCurve"


def curve_of(tree, name):
    from zonal.blender.hvac.curves import read_curves

    return next(c for c in read_curves(tree) if c.name == name)


@pytest.mark.parametrize("t", C.curve_types().values(), ids=C.curve_types())
def test_curve_round_trip(tree, t):
    from zonal.blender.hvac.snapshot import read_tree, write_tree

    values = {f.key: 0.0 if f.auto else 0.125 * (i + 3) for i, f in enumerate(t.fields)}
    values = {k: v for k, v in values.items() if t.field(k).auto or v != t.field(k).default_value}
    curves = (X.CurveSpec("Own", t.name, values), X.CurveSpec("New", t.name))
    spec = X.HvacSpec((X.NodeSpec("a", "BoilerHotWater", fields={EFFICIENCY: "Own"}),), (), curves)
    write_tree(spec, tree)
    again = read_tree(tree)
    assert again.curves == curves
    assert again.nodes[0].fields == {EFFICIENCY: "Own"}


def test_curves_are_merged(tree):
    """Adding the same system twice gives its curves once; another curve of the same name gets a number."""
    from zonal.blender.hvac.snapshot import read_tree, write_tree

    def spec(uid, factor):
        curves = (X.CurveSpec("Load", "CurveLinear", {"coefficient1Constant": factor}),)
        return X.HvacSpec((X.NodeSpec(uid, "BoilerHotWater", fields={EFFICIENCY: "Load"}),), (), curves)

    for uid, factor in (("a", 0.5), ("b", 0.5), ("c", 0.25)):
        write_tree(spec(uid, factor), tree)
    again = read_tree(tree)
    assert [c.name for c in again.curves] == ["Load", "Load 1"]
    assert [n.fields[EFFICIENCY] for n in again.nodes] == ["Load", "Load", "Load 1"]


def test_button_of_a_curve_field(tree, clean_scene):
    edit = clean_scene.ops.node.zonal_hvac_curve
    coil, boiler = add(tree, "CoilCoolingDXSingleSpeed", label="Compressor"), add(tree, "BoilerHotWater")
    key = "totalCoolingCapacityFunctionOfTemperatureCurve"
    f = C.types()["CoilCoolingDXSingleSpeed"].field(key)
    edit(tree=tree.name, node=coil.name, field=key)
    name = getattr(coil.values, key)
    assert name == "Total Cooling Capacity Function of Temperature - Compressor"
    assert curve_of(tree, name) == X.CurveSpec(name, f.curve, dict(f.curve_values))
    edit(tree=tree.name, node=boiler.name, field=EFFICIENCY)
    efficiency = curve_of(tree, getattr(boiler.values, EFFICIENCY))
    assert efficiency.type == "CurveQuadratic" and efficiency.values["coefficient1Constant"] == 1.0
    assert boiler.values.efficiencyCurveTemperatureEvaluationVariable == "LeavingBoiler"
    assert tree.zonal_curve_index == 1
    edit(tree=tree.name, node=coil.name, field=key)  # now it only chooses the curve
    assert len(tree.zonal_curves) == 2 and tree.zonal_curve_index == 0
    outdoor = add(tree, "AirLoopHVACOutdoorAirSystem")
    edit(tree=tree.name, node=outdoor.name, field="ControllerOutdoorAir.electronicEnthalpyLimitCurve")
    assert outdoor.ControllerOutdoorAir.electronicEnthalpyLimitCurve in tree.zonal_curves


def test_every_curve_field_has_a_start(tree):
    from zonal.blender.hvac import curves as V
    from zonal.blender.hvac import nodes as N

    for name in N.NODE_CLASSES:
        node = add(tree, name)
        for t, _group in node.field_groups():
            for f in (f for f in t.fields if f.ref == "curve"):
                spec = V.first_curve(node, t, f)
                assert spec.type in f.curves
                assert set(spec.values) <= {x.key for x in C.curve_types()[spec.type].fields}


def test_rename_copy_and_remove_a_curve(tree, clean_scene):
    change = clean_scene.ops.node.zonal_hvac_curve_list
    boilers = [add(tree, "BoilerHotWater") for _ in range(2)]
    change(tree=tree.name, action="ADD")
    change(tree=tree.name, action="ADD")
    first, second = tree.zonal_curves
    assert (first.title, second.title) == ("Curve", "Curve 1")
    for b in boilers:
        setattr(b.values, EFFICIENCY, "Curve")
    second.title = "Curve"
    assert second.title == "Curve 2"
    first.title = "Part Load"
    assert [getattr(b.values, EFFICIENCY) for b in boilers] == ["Part Load"] * 2
    first.CurveQuadratic.coefficient2x = 0.5
    tree.zonal_curve_index = 0
    change(tree=tree.name, action="COPY")
    assert curve_of(tree, "Part Load 1").values == {"coefficient2x": 0.5}
    tree.zonal_curve_index = 0
    change(tree=tree.name, action="REMOVE")
    assert [getattr(b.values, EFFICIENCY) for b in boilers] == ["", ""]
    assert [c.name for c in tree.zonal_curves] == ["Curve 2", "Part Load 1"]


def test_another_kind_keeps_the_curve(tree):
    from zonal.blender.hvac.curves import add_curve

    values = {"coefficient1Constant": 0.5, "coefficient3xPOW2": 0.25, "maximumCurveOutput": 0.0}
    curve = add_curve(tree, X.CurveSpec("Own", "CurveQuadratic", values))
    curve.kind = "CurveCubic"
    assert curve_of(tree, "Own").values == {**values, "coefficient4xPOW3": 0.0}
    curve.kind = "CurveBiquadratic"
    assert curve_of(tree, "Own").values == values


def test_panel_of_curves(tree, addon):
    from zonal.blender.hvac import curves as V

    for t in C.curve_types().values():
        curve = V.add_curve(tree, X.CurveSpec("Own", t.name))
        layout = Layout()
        V.draw_curve(layout, curve)
        drawn = [text for kind, text in layout.log if kind in ("prop", "label")]
        assert {f.label for f in t.fields} <= {str(x) for x in drawn}


def test_curve_problems_are_shown(tree):
    from zonal.blender.hvac.check import check
    from zonal.blender.hvac.curves import add_curve

    boiler = add(tree, "BoilerHotWater")
    setattr(boiler.values, EFFICIENCY, "Lost")
    assert "UNKNOWN_CURVE" in [i.code for i in check(tree)]
    add_curve(tree, X.CurveSpec("Lost", "CurveLinear"))
    assert "UNKNOWN_CURVE" not in [i.code for i in check(tree)]


# --- operation of the loops

HEATING_LOAD, DRY_BULB = "PlantEquipmentOperationHeatingLoad", "PlantEquipmentOperationOutdoorDryBulb"


@pytest.fixture
def operated(tree):
    """The heating system with an operation scheme."""
    from zonal.blender.hvac.snapshot import write_tree

    write_tree(heating(), tree)
    scheme, loop = add(tree, HEATING_LOAD), next(n for n in tree.nodes if n.hvac_type == "PlantLoop")
    link(tree, scheme, "control", loop, "controls")
    return tree, scheme


def by_uid(tree):
    return {n.uid: n for n in tree.nodes}


def test_ranges_round_trip(tree):
    from zonal.blender.hvac.snapshot import read_tree, write_tree

    ranges = (X.RangeSpec(5000.0, ("b", "a")), X.RangeSpec(None, ("a",)))
    spec = X.HvacSpec((X.NodeSpec("s", HEATING_LOAD, ranges=ranges), X.NodeSpec("d", DRY_BULB)))
    write_tree(spec, tree)
    found = {n.uid: n.ranges for n in read_tree(tree).nodes}
    assert found == {"s": ranges, "d": (X.RangeSpec(),)}
    write_tree(X.HvacSpec((X.NodeSpec("e", DRY_BULB, ranges=(X.RangeSpec(5.0, ("a",)),)),)), tree)
    assert read_tree(tree).nodes[-1].ranges == (X.RangeSpec(5.0, ("a",)), X.RangeSpec())


def test_equipment_of_a_scheme(operated, clean_scene):
    from zonal.blender.hvac import schemes as R

    tree, scheme = operated
    ops, where = clean_scene.ops.node, {"tree": tree.name, "node": scheme.name}
    assert {n.uid for n in R.candidates(scheme)} == {"b1", "b2"}
    ops.zonal_hvac_range_add(**where, range=0, equipment="ALL")
    assert {e.uid for e in scheme.ranges[0].equipment} == {"b1", "b2"}
    first = scheme.ranges[0].equipment[1].uid
    ops.zonal_hvac_range_edit(**where, range=0, index=1)
    assert scheme.ranges[0].equipment[0].uid == first
    ops.zonal_hvac_range(**where)
    ops.zonal_hvac_range(**where)
    assert [r.limit for r in R.read_ranges(scheme)] == [10000.0, 20000.0, None]
    assert all(len(r.equipment) == 2 for r in scheme.ranges)
    ops.zonal_hvac_range_edit(**where, range=0, index=1, remove=True)
    assert [len(r.equipment) for r in scheme.ranges] == [1, 2, 2]
    ops.zonal_hvac_range(**where, range=2)
    assert [r.limit for r in R.read_ranges(scheme)] == [10000.0, None]
    ops.zonal_hvac_range(**where, range=0)
    ops.zonal_hvac_range(**where, range=0)  # one always stays
    assert [r.limit for r in R.read_ranges(scheme)] == [None]


def test_equipment_behind_a_reroute(operated):
    from zonal.blender.hvac import schemes as R

    tree, scheme = operated
    boiler = by_uid(tree)["b1"]
    target = boiler.outputs[0].links[0].to_socket
    tree.links.remove(boiler.outputs[0].links[0])
    dot = tree.nodes.new("NodeReroute")
    tree.links.new(boiler.outputs[0], dot.inputs[0])
    tree.links.new(dot.outputs[0], target)
    assert {n.uid for n in R.candidates(scheme)} == {"b1", "b2"}


def test_scheme_follows_a_copied_tree(operated):
    """A variant is a copy of the tree, where all nodes get new identifiers."""
    from zonal.blender.hvac.snapshot import read_tree

    tree, scheme = operated
    scheme.ranges[0].equipment.add().uid = "b2"
    scheme.ranges[0].equipment.add().uid = "b1"
    for _ in range(2):  # a copy of the copy too
        tree = tree.copy()
        settle()
        spec = read_tree(tree)
        assert {u for n in spec.nodes for r in n.ranges for u in r.equipment} == {
            n.uid for n in spec.nodes if n.type == "BoilerHotWater"
        }
        assert [i.code for i in topology.analyse(spec).issues] == []


def test_older_files_get_the_controls(tree):
    loop = add(tree, "AirLoopHVAC")
    loop.inputs.remove(loop.socket("controls"))
    settle()
    assert loop.socket("controls").is_multi_input and len(loop.inputs) == 4


def test_older_files_get_the_part_output(tree):
    """The coil could not be built in before."""
    coil = add(tree, "CoilCoolingDXTwoSpeed")
    coil.outputs.remove(coil.socket("part", output=True))
    settle()
    assert coil.socket("part", output=True).hide and not coil.socket("air", output=True).hide


def test_ranges_are_drawn(operated):
    from zonal.blender.hvac import schemes as R

    tree, scheme = operated
    by_uid(tree)["b1"].label = "Old Boiler"
    R.write_ranges(scheme, (X.RangeSpec(5000.0, ("b1", "gone")), X.RangeSpec()))
    layout = Layout()
    R.draw_ranges(scheme, layout)
    drawn = [text for _kind, text in layout.log]
    assert "1. Old Boiler" in drawn and "2. Removed Node" in drawn and "Nothing runs" in drawn
    assert "Above" in drawn and "Up to (W)" in drawn


def test_unitary_system(tree):
    """The plug buttons add the parts as built-in components; an empty slot is no mistake."""
    import bpy

    from zonal.blender.hvac import nodes as N
    from zonal.blender.hvac.snapshot import read_tree

    unit = add(tree, "AirLoopHVACUnitarySystem")
    assert N.required("AirLoopHVACUnitarySystem") == ()
    for slot in ("supplyFan", "coolingCoil"):
        bpy.ops.node.zonal_hvac_partner(tree=tree.name, node=unit.name, socket=slot)
        part = unit.socket(slot).links[0].from_node
        assert part.outputs["Part"].is_linked and not part.outputs["Part"].hide
    assert part.hidden_sockets() == {"air"}
    unit.values.controlType = "SetPoint"
    found = topology.analyse(read_tree(tree))
    assert set(found.parts[unit.uid]) == {"supplyFan", "coolingCoil"}
    assert [i.code for i in found.issues] == ["NOT_IN_LOOP"]


def test_vrf_system(tree):
    """An indoor unit asks for its outdoor unit, which the plug button adds; one outdoor unit serves several."""
    import bpy

    from zonal.blender.hvac import nodes as N
    from zonal.blender.hvac.snapshot import read_tree

    unit, more = add(tree, S.INDOOR_UNIT), add(tree, S.INDOOR_UNIT)
    assert [s.key for s in N.required(S.INDOOR_UNIT)] == ["zones", S.REFRIGERANT]
    bpy.ops.node.zonal_hvac_partner(tree=tree.name, node=unit.name, socket=S.REFRIGERANT)
    outdoor = unit.socket(S.REFRIGERANT).links[0].from_node
    assert outdoor.hvac_type == "AirConditionerVariableRefrigerantFlow"
    link(tree, outdoor, S.REFRIGERANT, more, S.REFRIGERANT)
    found = topology.analyse(read_tree(tree))
    assert set(found.indoor[outdoor.uid]) == {unit.uid, more.uid}
    assert {i.code for i in found.issues} == {"NO_ZONES"}


def test_radiant_floor_checks_the_constructions(tree, clean_scene):
    """Floors tell their construction or have an unknown one from a set; the ceiling below counts too."""
    from zonal.blender.data.surface_data import set_value
    from zonal.blender.hvac.check import check
    from zonal.blender.hvac.check import facts as facts_of
    from zonal.blender.hvac.snapshot import read_tree
    from zonal.blender.panels.inspector import ensure_item

    bpy = clean_scene
    scene = bpy.context.scene
    a, b = room(bpy, "A"), room(bpy, "B", "Zone B")
    zones, electric = add(tree, S.THERMAL_ZONES), add(tree, "ZoneHVACLowTemperatureRadiantElectric")
    for name in ("A", "Zone B"):
        zones.zones.add().name = name
    link(tree, zones, "zones", electric, "zones")
    facts = lambda: facts_of(scene, read_tree(tree))
    lost = lambda: [i.values["zone"] for i in check(tree) if i.code == "NO_HEAT_SOURCE"]
    bpy.ops.node.zonal_hvac_check()
    assert lost() == ["A, Zone B"]  # no construction in the file has a heat source
    ensure_item(scene, "Construction", "Heated").sourceAfterLayer = 1
    ensure_item(scene, "Construction", "Plain")
    assert facts().heated == {} and lost() == []  # they may come from a construction set
    set_value(a, "constructionName", "Heated")
    set_value(b, "constructionName", "Plain")
    assert facts().heated == {"A": (("Floor", "A Floor"),), "B": (), "Zone B": ()}
    assert facts_of(scene, X.HvacSpec()).heated is None and lost() == ["Zone B"]
    set_value(b, "outsideBoundaryConditionObjectName", a.name)
    assert facts().heated["B"] == (("Floor", "A Floor"),)
    assert "HEATED_TWICE" in [i.code for i in check(tree)]


def test_radiant_floor_with_a_construction_set(tree, clean_scene):
    """Only a model can follow the sets: the button builds one, and later checks remember it."""
    from zonal.blender.hvac.check import check
    from zonal.blender.panels.inspector import ensure_item

    bpy = clean_scene
    scene = bpy.context.scene
    room(bpy, "A", "Zone A")
    room(bpy, "B", "Zone B")
    zones, electric = add(tree, S.THERMAL_ZONES), add(tree, "ZoneHVACLowTemperatureRadiantElectric")
    for name in ("Zone A", "Zone B"):
        zones.zones.add().name = name
    link(tree, zones, "zones", electric, "zones")
    ensure_item(scene, "StandardOpaqueMaterial", "Concrete")
    heated = ensure_item(scene, "Construction", "Heated")
    heated.layer1 = heated.layer2 = "Concrete"
    heated.sourceAfterLayer = 1
    ensure_item(scene, "Construction", "Plain").layer1 = "Concrete"
    for space, construction in (("A", "Heated"), ("B", "Plain")):
        ensure_item(scene, "DefaultSurfaceConstructions", f"{space} Floors").floorConstruction = construction
        chosen = ensure_item(scene, "DefaultConstructionSet", f"{space} Set")
        chosen.exteriorSurfaces = chosen.interiorSurfaces = chosen.groundContactSurfaces = f"{space} Floors"
        bpy.data.collections[space].zonal.defaultConstructionSet = f"{space} Set"
    lost = lambda: [i.values["zone"] for i in check(tree) if i.code == "NO_HEAT_SOURCE"]
    assert lost() == []  # nothing is known yet
    bpy.ops.node.zonal_hvac_check()
    assert lost() == ["Zone B"]


def test_schedules_of_a_fan(tree, clean_scene, tmp_path):
    """Values of the Inspector and those of a template."""
    import openstudio

    from zonal.blender.hvac.check import check
    from zonal.blender.hvac.snapshot import write_tree
    from zonal.blender.panels.inspector import ensure_item

    bpy = clean_scene
    scene = bpy.context.scene
    fields = {"i": {"supplyAirFanOperatingModeSchedule": "Fan"}}
    write_tree(vrf(parts={"supplyAirFan": "FanConstantVolume"}, fields=fields), tree)
    wrong = lambda: "FAN_SWITCHES_OFF" in [i.code for i in check(tree)]
    assert not wrong()  # nobody knows the schedule
    schedule = ensure_item(scene, "ScheduleConstant", "Fan")
    assert wrong()
    schedule.scheduleValue = 1.0
    assert not wrong()
    template = tmp_path / "template.osm"
    model = openstudio.model.Model()
    ruleset = openstudio.model.ScheduleRuleset(model, 1.0)
    ruleset.setName("Shifts")
    openstudio.model.ScheduleRule(ruleset).daySchedule().addValue(openstudio.Time(0, 24, 0, 0), 0.0)
    model.save(openstudio.toPath(str(template)), True)
    scene.zonal.template_path = str(template)
    unit = next(n for n in tree.nodes if n.hvac_type == "ZoneHVACTerminalUnitVariableRefrigerantFlow")
    unit.values.supplyAirFanOperatingModeSchedule = "Shifts"
    assert not wrong()  # only the button looks into templates
    bpy.ops.node.zonal_hvac_check()
    assert wrong()


def test_radiant_schedules_tell_what_an_empty_field_means():
    from zonal.core.hvac import overrides as O

    for name, key in O.THERMOSTAT:
        assert C.types()[name].field(key).constant is not None
    coil = C.types()["CoilHeatingLowTempRadiantConstFlow"]
    assert [f.constant for f in coil.fields] == [40, 25, 21, 19]
    assert C.types()["SetpointManagerScheduled"].field("schedule").constant is None


def test_air_loop_with_two_ducts(tree):
    """The second input exists only with two ducts, and a new hot duct is designed for hot air."""
    loop = add(tree, "AirLoopHVAC")
    supply, second = loop.socket("supply"), loop.socket("second_supply")
    assert (supply.name, second.hide) == ("Supply", True)
    assert loop.partner("demand") == "AirTerminalSingleDuctVAVReheat"
    loop.ducts = "DUAL"
    assert (supply.name, second.name, second.hide) == ("Supply, Hot", "Supply, Cold", False)
    assert loop.partner("demand") == "AirTerminalDualDuctVAV"
    assert loop.SizingSystem.centralHeatingDesignSupplyAirTemperature == 40.0
    coil = add(tree, "CoilCoolingDXSingleSpeed")
    link(tree, coil, "air", loop, "second_supply")
    loop.ducts = "SINGLE"
    assert second.hide and not tree.links and supply.name == "Supply"
    loop.SizingSystem.centralHeatingDesignSupplyAirTemperature = 35.0
    loop.ducts = "DUAL"
    assert loop.SizingSystem.centralHeatingDesignSupplyAirTemperature == 35.0


def test_old_air_loops_and_terminals_get_the_new_inputs(tree):
    loop, box = add(tree, "AirLoopHVAC"), add(tree, "AirTerminalSingleDuctVAVReheat")
    loop.inputs.remove(loop.socket("second_supply"))
    box.inputs.remove(box.socket("supply_plenum"))
    settle()
    from zonal.blender.hvac.tree import changed

    changed(tree)
    settle()
    assert loop.socket("second_supply").hide and not box.socket("supply_plenum").hide


def test_muted_plenum_lets_the_air_through(tree):
    from zonal.blender.hvac.snapshot import read_tree, write_tree

    write_tree(plenums(), tree)
    for node in tree.nodes:
        if "Plenum" in node.hvac_type:
            node.mute = True
    t = topology.analyse(read_tree(tree))
    assert t.plenums == {"vav": (None, None)} and {i.code for i in t.issues} == {"UNUSED_ZONES"}


def test_energy_recovery_ventilator(tree):
    """Heat recovery can be built in, and an empty limit of the economizer is not 0 °C."""
    import bpy

    from zonal.blender.hvac import nodes as N
    from zonal.blender.hvac.snapshot import read_tree

    unit = add(tree, "ZoneHVACEnergyRecoveryVentilator")
    assert [s.key for s in N.required(unit.hvac_type)] == ["zones"]
    bpy.ops.node.zonal_hvac_partner(tree=tree.name, node=unit.name, socket="heatExchanger")
    recovery = unit.socket("heatExchanger").links[0].from_node
    assert recovery.use == N.BUILT_IN and recovery.hidden_sockets() == {S.OUTDOOR_AIR, S.RELIEF_AIR}
    assert [s.identifier for s in recovery.outputs if not s.hide] == ["part"]
    assert [i.code for i in topology.analyse(read_tree(tree)).issues] == ["NO_ZONES"]
    limits = unit.ZoneHVACEnergyRecoveryVentilatorController
    limits.temperatureLowLimit_auto, limits.temperatureLowLimit = False, 0.0
    fields = next(n for n in read_tree(tree).nodes if n.uid == unit.uid).fields
    assert fields == {"ZoneHVACEnergyRecoveryVentilatorController.temperatureLowLimit": 0.0}


def test_unit_ventilator_needs_no_coil(tree):
    from zonal.blender.hvac import nodes as N

    assert [s.key for s in N.required("ZoneHVACUnitVentilator")] == ["zones"]
    assert N.partners("ZoneHVACUnitVentilator")["heatingCoil"] == "CoilHeatingWater"


# --- results


@pytest.fixture
def heated_rooms(tree, tmp_path):
    """The heating system on the tree, and a file with its results."""
    from hvac_sql import HEATING_SERIES, NAMES, make_sql
    from zonal.blender.hvac.snapshot import write_tree

    write_tree(heating(), tree)
    settle()
    nodes = {n.uid: n for n in tree.nodes}
    for uid, name in NAMES.items():
        nodes[uid].label = name
    nodes["b2"].values.fuelType = "Electricity"
    return nodes, make_sql(tmp_path / "eplusout.sql", HEATING_SERIES, [("FIRST", "Design Size Capacity", 5000, "W")])


def test_results_on_the_nodes(clean_scene, tree, heated_rooms):
    from zonal.blender.hvac import results as H

    nodes, path = heated_rooms
    scene = clean_scene.context.scene
    s = scene.zonal_results
    assert H.of_node(scene, nodes["b1"]) is None
    H.load(path)
    assert H.loaded(scene) is None  # the scene names another file
    s.sql_path = path
    show = lambda uid, mode: dict(H.lines(scene, H.loaded(scene), H.of_node(scene, nodes[uid]), mode, uid))
    assert show("b1", "PERIOD")["Heating"] == "max. 2 kW, 3 kWh"
    assert show("base", "PERIOD") == {"Heating": "max. 900 W, 2.3 kWh"}
    s.hvac_show = "FRAME"
    for frame, value in ((-5, "2 kW"), (1, "2 kW"), (2, "0 W"), (3, "1 kW"), (50, "1 kW")):
        scene.frame_set(frame)
        assert show("b1", "FRAME")["Heating"] == value
    # the panel animates daily values of another variable: one frame is a day
    s.variables.add().name = "Surface Inside Face Temperature"
    assert H.step_of_frame(scene, H.loaded(scene)) == 2
    s.variables.clear()
    # another name: no results; the same as another node: a hint
    nodes["b1"].label = "Renamed"
    H.forget()
    assert H.of_node(scene, nodes["b1"]) is None
    nodes["b1"].label = "Second"
    H.forget()
    assert H.of_node(scene, nodes["b1"]).twice
    # a variant shows nothing
    scene.zonal.hvac_tree = None
    assert H.of_node(scene, nodes["b2"]) is None
    H._file_opened()
    assert H.loaded(scene) is None


def test_results_are_drawn(clean_scene, tree, heated_rooms):
    from unittest.mock import MagicMock

    from zonal.blender.hvac import results as H

    nodes, path = heated_rooms
    scene = clean_scene.context.scene
    scene.zonal_results.sql_path = path
    context = SimpleNamespace(
        scene=scene, active_node=nodes["b1"], space_data=SimpleNamespace(tree_type=tree.bl_idname)
    )

    def texts(draw, *args):
        """All texts a function draws."""
        found = []
        layout = MagicMock()
        layout.label.side_effect = lambda text="", **_kw: found.append(text)
        for part in ("row", "column", "box", "split"):
            getattr(layout, part).return_value = layout
        layout.panel.return_value = (layout, layout)
        draw(*(layout if a is ... else a for a in args))
        return found

    assert texts(H.draw_node, nodes["b1"], ...) == []
    H.load(path)
    assert "max. 2 kW, 3 kWh" in texts(H.draw_node, nodes["b1"], ...)
    assert {"First", "Values", "Capacity", "5 kW"} <= set(texts(H.draw_active, ..., scene, nodes["b1"]))
    assert {"Room 1", "Room 2", "max. 800 W, 1.2 kWh"} <= set(texts(H.draw_active, ..., scene, nodes["base"]))
    scene.zonal_results.hvac_show = "FRAME"
    assert texts(H.draw_settings, ..., context) == ["01-01  01:00"]
    scene.zonal_results.hvac_show = "NOTHING"
    assert texts(H.draw_node, nodes["b1"], ...) == []
    assert H.NODE_PT_zonal_hvac_results.poll(context)
    panel = SimpleNamespace(layout=MagicMock())
    panel.layout.panel.return_value = (panel.layout, None)  # closed
    H.NODE_PT_zonal_hvac_results.draw(panel, context)
    assert "scene.zonal_results_load" in str(panel.layout.mock_calls)
    assert texts(H.draw_active, ..., scene, None) == []
    scene.zonal_results.hvac_show = "PERIOD"
    label, nodes["b1"].label = nodes["b1"].label, nodes["b2"].label
    H.forget()
    H.load(path)
    for draw, args in ((H.draw_node, (nodes["b1"], ...)), (H.draw_active, (..., scene, nodes["b1"]))):
        assert "Another node has the same name" in texts(draw, *args)
    nodes["b1"].label = label
    H._loaded.series.clear()
    assert "No results of the systems in the file" in texts(H.draw_settings, ..., context)
    H._loaded.times.clear()
    assert H.lines(scene, H._loaded, None, "PERIOD") == []
    H.forget()
    scene.zonal_results.sql_path = ""
    assert H.loaded(scene) is None and texts(H.draw_settings, ..., context) == []


def test_numbers_of_nodes_get_into_the_names(tree):
    from zonal.blender.hvac.snapshot import named_tree, read_tree

    first, second, third = (add(tree, "PumpVariableSpeed") for _ in range(3))
    third.label = "Mine"
    names = {n.uid: n.name for n in named_tree(tree).nodes}
    assert names[first.uid] == "" and names[third.uid] == "Mine"
    assert names[second.uid] == f"{C.object_name(X.NodeSpec('', 'PumpVariableSpeed'))} 1"
    assert {n.name for n in read_tree(tree).nodes} == {"", "Mine"}


def test_export_asks_for_results(clean_scene, tree, tmp_path):
    from zonal.blender.hvac import results as H
    from zonal.blender.io.exporters import build_options

    scene = clean_scene.context.scene
    options = lambda: build_options(clean_scene.context, {}, scale=1.0).hvac_results
    assert options() == "Hourly"
    scene.zonal.hvac_frequency = "NEVER"
    assert options() == ""
    # the results of the last export are found
    assert H.suggested_file(scene) == ""
    scene.zonal_export.filepath = str(tmp_path / "house.osm")
    assert H.suggested_file(scene) == ""
    sql = tmp_path / "house" / "run" / "eplusout.sql"
    sql.parent.mkdir(parents=True)
    sql.touch()
    assert H.suggested_file(scene) == str(sql)


# --- schedule nodes ---------------------------------------------------------------------------

SETPOINT = "schedule.schedule"
AVAILABLE = "schedule.availabilitySchedule"


def schedule_node(tree, name=""):
    node = tree.nodes.new("ZonalHvacSchedule")
    node.schedule = name
    return node


def fields_of(tree, node):
    from zonal.blender.hvac.snapshot import read_tree

    return next(n.fields for n in read_tree(tree).nodes if n.uid == node.uid)


def test_every_schedule_input_can_be_linked(tree):
    """Blender keeps the identifiers, and each one leads to its own field."""
    from zonal.blender.hvac import nodes as N
    from zonal.blender.hvac import schedules as H

    source = schedule_node(tree, "Shifts")
    for name in N.NODE_CLASSES:
        slots = S.schedule_inputs(name)
        if not slots:
            continue
        node = add(tree, name)
        for identifier, slot in slots.items():
            socket = H.add_socket(node, slot)
            assert socket.identifier == identifier
            tree.links.new(source.outputs[0], socket)
        assert H.linked(node) == {s.key: "Shifts" for s in slots.values()}
        assert all(C.field_of(name, s.key) == s.field for s in slots.values())


def test_linked_schedule_reaches_the_specification(tree):
    from zonal.blender.hvac.snapshot import read_tree, rename

    setpoint, source = add(tree, "SetpointManagerScheduled"), schedule_node(tree, "Hot Water")
    setpoint.values.schedule = "Typed"
    reroute = tree.nodes.new("NodeReroute")
    tree.links.new(source.outputs[0], reroute.inputs[0])
    tree.links.new(reroute.outputs[0], setpoint.socket(SETPOINT))
    spec = read_tree(tree)
    assert [n.uid for n in spec.nodes] == [setpoint.uid] and spec.links == ()
    assert fields_of(tree, setpoint)["schedule"] == "Hot Water"
    rename("schedule", "Hot Water", "HW")
    assert source.schedule == "HW" and fields_of(tree, setpoint)["schedule"] == "HW"
    setpoint.hide = True
    assert setpoint.draw_label().endswith(": HW")
    source.mute = True  # as if it was not there
    assert fields_of(tree, setpoint)["schedule"] == "Typed"


def test_wrong_links_of_a_schedule_are_left_out(tree):
    from zonal.blender.hvac.snapshot import read_tree

    loop, source = add(tree, "PlantLoop"), schedule_node(tree, "Shifts")
    tree.links.new(source.outputs[0], loop.socket("controls"))
    assert read_tree(tree).links == ()


def test_plug_button_of_a_schedule_field(tree, addon):
    fans = [add(tree, "FanConstantVolume") for _ in range(3)]

    def press(fan):
        assert addon.ops.node.zonal_hvac_schedule_link(tree=tree.name, node=fan.name, socket=AVAILABLE) == {"FINISHED"}

    def sources():
        return [n for n in tree.nodes if n.bl_idname == "ZonalHvacSchedule"]

    fans[0].values.availabilitySchedule = fans[1].values.availabilitySchedule = "Shifts"
    press(fans[0])
    press(fans[1])  # the same schedule: the same node
    (source,) = sources()
    assert source.schedule == "Shifts" and len(source.outputs[0].links) == 2
    for n in tree.nodes:
        n.select = n == source
    press(fans[2])  # empty: the selected node
    assert fields_of(tree, fans[2])["availabilitySchedule"] == "Shifts" and len(sources()) == 1
    press(fans[2])
    assert fans[2].socket(AVAILABLE) is None and fans[2].values.availabilitySchedule == "Shifts"
    settle()


def test_new_schedule_and_copy(tree, addon):
    from zonal.blender.panels.inspector import get_item

    scene = addon.context.scene
    setpoint, fan = add(tree, "SetpointManagerScheduled"), add(tree, "FanConstantVolume")
    addon.ops.node.zonal_hvac_schedule_link(tree=tree.name, node=setpoint.name, socket=SETPOINT)
    addon.ops.node.zonal_hvac_schedule_link(tree=tree.name, node=fan.name, socket=AVAILABLE)
    values = []
    for node in (setpoint, fan):
        source = next(iter(node.inputs[len(node.inputs) - 1].links)).from_node
        for n in tree.nodes:
            n.select = False
        addon.ops.node.zonal_hvac_schedule(tree=tree.name, node=source.name, action="NEW")
        values.append(get_item(scene, "ScheduleConstant", source.schedule).scheduleValue)
    assert values[0] == 20.0
    first = source.schedule
    addon.ops.node.zonal_hvac_schedule(tree=tree.name, node=source.name, action="COPY")
    assert source.schedule == f"{first} Copy" and get_item(scene, "ScheduleConstant", first)


def test_schedule_node_is_drawn(tree, addon):
    from zonal.blender.hvac import schedules as H
    from zonal.blender.panels.inspector import ensure_item

    scene = addon.context.scene
    node = schedule_node(tree)

    def texts(draw):
        layout = Layout()
        draw(node, addon.context, layout)
        return [t for _k, t in layout.log]

    draw, sidebar = H.ZonalHvacSchedule.draw_buttons, H.ZonalHvacSchedule.draw_buttons_ext
    assert "Schedule not found" not in texts(draw)
    node.schedule = "Gone"
    assert "Schedule not found" in texts(draw) and "Schedule not found" in texts(sidebar)
    node.schedule = "Always On Discrete"
    assert "Schedule of the library" in texts(draw)
    item = ensure_item(scene, "ScheduleConstant", "Occ")
    item.rules.add().name = "Night"
    node.schedule = "Occ"
    assert any(str(t).startswith("Night: ") for t in texts(draw))
    assert any(str(t).startswith("Weekdays") for t in texts(sidebar))


def test_buttons_change_the_schedule_of_the_node(tree, addon):
    """Not the one the Inspector shows, also when the operator is repeated."""
    from zonal.blender.panels.inspector import ensure_item

    scene = addon.context.scene
    for name in ("Shown", "Of Node"):
        ensure_item(scene, "ScheduleConstant", name)
    scene.zonal_inspector.type, scene.zonal_inspector.object = "ScheduleConstant", "Shown"
    items = scene.zonal.schedule_constant
    with addon.context.temp_override(zonal_schedule=items["Of Node"]):
        addon.ops.scene.zonal_rule_add()
    assert (len(items["Shown"].rules), len(items["Of Node"].rules)) == (0, 1)
    addon.ops.scene.zonal_rule_add(schedule="Of Node")  # what Adjust Last Operation does
    assert (len(items["Shown"].rules), len(items["Of Node"].rules)) == (0, 2)
    addon.ops.scene.zonal_rule_add()
    assert len(items["Shown"].rules) == 1


def test_arrange_with_schedules(tree):
    from zonal.blender.hvac.ops import arrange_tree
    from zonal.blender.hvac.snapshot import write_tree

    write_tree(vav(), tree)
    source = schedule_node(tree, "Shifts")
    schedule_node(tree, "Unused")
    for n in list(tree.nodes):
        if getattr(n, "hvac_type", "") == "SetpointManagerScheduled":
            tree.links.new(source.outputs[0], n.socket(SETPOINT))
    assert source.outputs[0].links
    arrange_tree(tree)
    for x in tree.links:
        assert x.from_node.location.x + x.from_node.width < x.to_node.location.x
    assert overlapping(tree) == []


def test_older_files_get_the_schedule_inputs(tree):
    setpoint = add(tree, "SetpointManagerScheduled")
    setpoint.inputs.remove(setpoint.socket(SETPOINT))
    settle()
    assert setpoint.socket(SETPOINT)


# --- panels, dialogs and buttons whose node is gone


def drawn(draw, *args, **self_values):
    """The log of a panel's or dialog's `draw`."""
    layout = Layout()
    draw(SimpleNamespace(layout=layout, **self_values), *args)
    return layout.log


def test_panels_are_drawn(tree, addon):
    from zonal.blender.hvac import panel as P
    from zonal.blender.hvac.snapshot import write_tree
    from zonal.blender.hvac.tree import TREE

    context = addon.context
    write_tree(heating(), tree)

    def sidebar():
        return [t for _k, t in drawn(P.VIEW3D_PT_zonal_hvac.draw, context)]

    assert "No problems found" not in sidebar()  # not checked yet
    addon.ops.node.zonal_hvac_check()
    state = context.window_manager.zonal
    state.hvac_index = 0
    message = state.hvac_issues[0].message
    assert message.split()[0] in " ".join(map(str, sidebar()))
    state.hvac_issues.clear()
    assert "No problems found" in sidebar()

    variant = tree.copy()
    for shown, note in ((tree, False), (variant, True)):
        space = SimpleNamespace(tree_type=TREE, node_tree=shown, type="NODE_EDITOR")
        editor = SimpleNamespace(
            space_data=space, scene=context.scene, window_manager=context.window_manager, region=None
        )
        assert P.NODE_PT_zonal_hvac.poll(editor)
        assert (("label", "This tree is a variant") in drawn(P.NODE_PT_zonal_hvac.draw, editor)) == note
    assert not P.NODE_PT_zonal_hvac.poll(SimpleNamespace(space_data=SimpleNamespace(tree_type="ShaderNodeTree")))


def test_problem_row_is_drawn(addon):
    from zonal.blender.hvac.check import ZONAL_UL_hvac_issues

    layout, item = Layout(), SimpleNamespace(message="has no pump", severity="ERROR")
    ZONAL_UL_hvac_issues.draw_item(None, None, layout, None, item, None, None, "", 0)
    assert layout.log == [("label", "has no pump")]


def test_add_and_swap_menus(addon):
    from zonal.blender.hvac import menus
    from zonal.blender.hvac.tree import TREE

    def entries(draw, tree_type):
        layout, nodes = Layout(), []
        fake = SimpleNamespace(layout=layout, node_operator=lambda _layout, name, **k: nodes.append(name))
        draw(fake, SimpleNamespace(space_data=SimpleNamespace(tree_type=tree_type)))
        return [k for k, _t in layout.log], nodes

    for draw in (menus.draw_add, menus.draw_swap):
        assert entries(draw, "ShaderNodeTree") == ([], [])  # the menus belong to all node editors
    kinds, nodes = entries(menus.draw_add, TREE)
    assert kinds.count("menu") == len(menus.ADD) and "operator" in kinds
    assert nodes == ["ZonalHvacSchedule", "NodeFrame", "NodeReroute"]
    assert entries(menus.draw_swap, TREE) == (["menu"] * len(menus.SWAP), [])


def test_ready_made_dialog(tree, rooms, addon):
    from zonal.blender.hvac import ready_made as R

    Dialog = R.NODE_OT_zonal_hvac_ready_made
    shown = SimpleNamespace(
        scene=addon.context.scene,
        space_data=None,
        view_layer=addon.context.view_layer,
        window_manager=SimpleNamespace(invoke_props_dialog=lambda *a, **k: {"RUNNING_MODAL"}),
    )
    dialog = SimpleNamespace(source="", system="7")
    pick(addon)
    assert Dialog.invoke(dialog, shown, None) == {"RUNNING_MODAL"} and dialog.source == R.Z.FREE
    pick(addon, rooms["Hall"])
    Dialog.invoke(dialog, shown, None)
    assert dialog.source == R.SELECTED
    assert ("label", "1 Zones") in drawn(Dialog.draw, shown, **vars(dialog))


def test_ready_made_dialog_warns_of_many_air_loops(tree, addon, monkeypatch):
    from zonal.blender.hvac import ready_made as R

    monkeypatch.setattr(R, "zones_from", lambda context, source: ["Z"] * (R.MANY + 1))
    warning = ("label", "Every zone gets an air loop of its own")
    for system in R.ready_made.SYSTEMS:
        log = drawn(R.NODE_OT_zonal_hvac_ready_made.draw, addon.context, system=str(system.number), source="ALL")
        assert (warning in log) == bool(system.per_zone), system.label


def test_ready_made_system_tells_why_it_failed(tree, rooms, addon, monkeypatch):
    from zonal.blender.hvac import ready_made as R

    def fail(*_args):
        raise RuntimeError("no such system")

    monkeypatch.setattr(R.ready_made, "make", fail)
    with pytest.raises(RuntimeError, match="no such system"):
        addon.ops.node.zonal_hvac_ready_made(system="7", source="FREE")
    assert not tree.nodes


def test_sockets_are_drawn(tree, addon):
    def texts(node, socket):
        layout = Layout()
        type(socket).draw(socket, addon.context, layout, node, socket.name)
        return layout.log

    terminal, zones = add(tree, "AirTerminalSingleDuctVAVReheat"), add(tree, S.THERMAL_ZONES)
    empty = terminal.socket("zones")
    assert [k for k, _t in texts(terminal, empty)] == ["label", "operator"]  # an empty input offers its partner
    addon.ops.node.zonal_hvac_partner(tree=tree.name, node=terminal.name, socket="zones")
    assert [k for k, _t in texts(terminal, terminal.socket("zones"))] == ["label"]
    assert all([k for k, _t in texts(zones, s)] == ["label"] for s in zones.outputs)

    loop, sources = add(tree, "PlantLoop"), [add(tree, HEATING_LOAD) for _ in range(2)]
    for n in sources:
        link(tree, n, "control", loop, "controls")
    controls = loop.socket("controls")
    assert texts(loop, controls) == [("label", f"{controls.name} (2)")]


def test_schedule_socket_is_drawn(tree, addon):
    setpoint, source = add(tree, "SetpointManagerScheduled"), schedule_node(tree, "Hot Water")

    def log():
        socket, layout = setpoint.socket(SETPOINT), Layout()
        type(socket).draw(socket, addon.context, layout, setpoint, socket.name)
        return layout.log

    assert "operator" in [k for k, _t in log()]  # the field itself, with its plug button
    tree.links.new(source.outputs[0], setpoint.socket(SETPOINT))
    assert [k for k, _t in log()] == ["label"]


def test_linked_schedule_field_tells_the_name(tree, addon):
    from zonal.blender.hvac import schedules as H

    setpoint, source = add(tree, "SetpointManagerScheduled"), schedule_node(tree, "Hot Water")
    tree.links.new(source.outputs[0], setpoint.socket(SETPOINT))
    layout = Layout()
    H.draw_slot(layout, setpoint, H.slot_of(setpoint, SETPOINT))
    assert ("label", "Hot Water") in layout.log and "prop" not in [k for k, _t in layout.log]
    source.hide = True
    assert source.draw_label() == "Schedule: Hot Water"
    source.hide = False
    assert source.draw_label() == "Schedule"


def test_start_value_of_a_schedule_without_links(tree):
    from zonal.blender.hvac.schedules import start_value

    assert start_value(schedule_node(tree)) == 1.0


def test_buttons_describe_themselves(addon):
    from zonal.blender.hvac.curves import NODE_OT_zonal_hvac_curve_list as Curves
    from zonal.blender.hvac.schedules import NODE_OT_zonal_hvac_schedule as Schedules

    for op, actions in ((Curves, ("ADD", "COPY", "REMOVE")), (Schedules, ("NEW", "COPY"))):
        texts = {op.description(None, SimpleNamespace(action=a)) for a in actions}
        assert len(texts) == len(actions) and all(texts)


def test_buttons_of_removed_nodes_do_nothing(tree, addon):
    """A redraw may come late: the button still names a node that was removed meanwhile."""
    ops, gone = addon.ops.node, {"tree": tree.name, "node": "Gone"}
    boiler = add(tree, "BoilerHotWater")
    zones = add(tree, S.THERMAL_ZONES)
    for result in (
        ops.zonal_hvac_partner(**gone, socket="zones"),
        ops.zonal_hvac_zone(**gone),
        ops.zonal_hvac_zone(tree=tree.name, node=boiler.name),
        ops.zonal_hvac_zone(tree=tree.name, node=zones.name, remove=True),  # no line to remove
        ops.zonal_hvac_range(**gone),
        ops.zonal_hvac_range_add(**gone),
        ops.zonal_hvac_range_edit(**gone),
        ops.zonal_hvac_curve(**gone, field=EFFICIENCY),
        ops.zonal_hvac_curve(tree=tree.name, node=boiler.name, field="nominalCapacity"),
        ops.zonal_hvac_curve_list(tree="Gone", action="ADD"),
        ops.zonal_hvac_curve_list(tree=tree.name, action="REMOVE"),  # no curve to remove
        ops.zonal_hvac_schedule(**gone, action="NEW"),
        ops.zonal_hvac_schedule_link(**gone, socket=AVAILABLE),
    ):
        assert result == {"CANCELLED"}
    assert set(tree.nodes) == {boiler, zones} and not len(tree.zonal_curves) and not len(zones.zones)


def test_curve_list_panel(tree, addon, monkeypatch):
    from zonal.blender.hvac import curves as V
    from zonal.blender.hvac.tree import TREE

    (Panel,) = [c for c in vars(V).values() if getattr(c, "bl_label", "") == "Performance Curves"]
    space = SimpleNamespace(tree_type=TREE, node_tree=None)
    monkeypatch.setattr(V.curve_graph, "width_of", lambda region: 15.0)  # without a window the UI scale is 0
    context = SimpleNamespace(space_data=space, region=None)
    assert not Panel.poll(context)
    space.node_tree = tree
    assert Panel.poll(context)
    assert [k for k, _t in drawn(Panel.draw, context)] == ["template_list"] + ["operator"] * 3
    curve = V.add_curve(tree, X.CurveSpec("Own", "CurveLinear"))
    tree.zonal_curve_index = 0
    assert len(drawn(Panel.draw, context)) > 4
    curve.title = ""  # an empty name is refused
    assert curve.title == "Own"


def test_menu_offers_the_equipment_of_a_scheme(operated):
    from zonal.blender.hvac.schemes import ALL
    from zonal.blender.hvac.schemes import NODE_OT_zonal_hvac_range_add as Add

    tree, scheme = operated
    offered = []

    def popup_menu(draw, title):
        def operator(_idname, **_k):
            offered.append(SimpleNamespace())
            return offered[-1]

        draw(SimpleNamespace(layout=SimpleNamespace(operator=operator)), None)

    context = SimpleNamespace(window_manager=SimpleNamespace(popup_menu=popup_menu))
    op = SimpleNamespace(
        bl_idname=Add.bl_idname,
        tree=tree.name,
        node=scheme.name,
        range=0,
        equipment="",
        target=lambda: scheme,
        execute=lambda _context: {"FINISHED"},
        report=lambda *a: None,
    )
    assert Add.invoke(op, context, None) == {"INTERFACE"}
    assert offered[0].equipment == ALL and {o.equipment for o in offered[1:]} == {"b1", "b2"}
    assert all((o.tree, o.node, o.range) == (tree.name, scheme.name, 0) for o in offered)
    scheme.ranges[0].equipment.add().uid = "b1"
    offered.clear()
    Add.invoke(op, context, None)
    assert [o.equipment for o in offered] == ["b2"]  # "All" only makes sense for several
    scheme.ranges[0].equipment.add().uid = "b2"
    assert Add.invoke(op, context, None) == {"CANCELLED"}
    op.equipment = "b1"  # chosen in the menu
    assert Add.invoke(op, context, None) == {"FINISHED"}


def test_open_the_editor(tree, addon, monkeypatch):
    from zonal.blender.hvac import ops as O
    from zonal.blender.hvac.tree import TREE

    Edit = O.SCENE_OT_zonal_hvac_edit

    class Area:  # equal only to itself, as in Blender
        def __init__(self, kind):
            self.ui_type, self.spaces = kind, SimpleNamespace(active=SimpleNamespace(node_tree=None))

    view = Area("VIEW_3D")
    areas = [view]
    context = SimpleNamespace(
        area=view, scene=addon.context.scene, window=SimpleNamespace(screen=SimpleNamespace(areas=areas))
    )
    op = SimpleNamespace(report=lambda *a: None)
    assert Edit.poll(context) and not Edit.poll(SimpleNamespace(area=None))

    split = []
    fake = SimpleNamespace(ops=SimpleNamespace(screen=SimpleNamespace(area_split=lambda **k: split.append(k))))
    monkeypatch.setattr(O, "bpy", fake)
    assert Edit.execute(op, context) == {"CANCELLED"} and len(split) == 1  # too small to be divided
    fake.ops.screen.area_split = lambda **k: areas.append(Area("VIEW_3D"))
    assert Edit.execute(op, context) == {"FINISHED"}
    assert areas[1].ui_type == TREE and areas[1].spaces.active.node_tree == tree
    assert Edit.execute(op, context) == {"FINISHED"} and len(areas) == 2  # the open editor is used


def test_muted_links_do_not_count(tree):
    from zonal.blender.hvac.tree import sources

    fan, source = add(tree, "SetpointManagerScheduled"), schedule_node(tree, "S")
    wire = tree.links.new(source.outputs[0], fan.socket(SETPOINT))
    assert sources(fan.socket(SETPOINT)) == [(source, source.outputs[0].identifier)]
    wire.is_muted = True
    assert sources(fan.socket(SETPOINT)) == []
