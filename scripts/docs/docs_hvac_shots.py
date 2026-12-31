"""Pictures of the HVAC editor for docs/manual/hvac/, written to docs/img/hvac/<name>.webp.

Starts a *GUI* Blender, which quits when done. Set BLENDER_USER_RESOURCES to an empty scratch directory so the real
profile is never touched (and TEMP too). Keep the mouse off the window:

    BLENDER_USER_RESOURCES=<empty dir> blender --factory-startup --enable-event-simulate \
        --window-geometry 0 0 1700 1000 <any.blend> --python scripts/docs/docs_hvac_shots.py [-- name ...]

Opening a .blend file skips the splash screen. Names after `--` limit the run to those pictures. The systems are those
of the tests (tests/hvac_factory.py). `results` needs the simulation of the video `hvac-7`, see docs_workflow_videos.py.
"""

import sys
import tempfile
import traceback
from dataclasses import replace
from pathlib import Path

import bpy
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts" / "docs"), str(ROOT / "tests")]

import docs_modeling_shots as base  # (registers the add-on)

import hvac_factory as systems
from zonal.blender.data import session
from zonal.blender.hvac import curves, results
from zonal.blender.hvac.ops import arrange_tree, insert
from zonal.blender.hvac.tree import TREE
from zonal.blender.panels.inspector import ensure_item
from zonal.core.hvac.catalog import types
from zonal.core.hvac.spec import CurveSpec

OUT = ROOT / "docs" / "img" / "hvac"
RESULTS = Path(r"C:\Users\Public\zonal-demo\hvac\run\eplusout.sql")
ROOMS = ("Office 1", "Office 2", "Hall")
WINDOW = bpy.context.window_manager.windows[0]


def editor():
    """The HVAC editor, which fills the window."""
    return next(a for a in WINDOW.screen.areas if a.ui_type == TREE)


def over():
    """Context override for the editor."""
    a = editor()
    main = next(r for r in a.regions if r.type == "WINDOW")
    return bpy.context.temp_override(window=WINDOW, screen=WINDOW.screen, area=a, region=main)


def rooms():
    """Three rooms with a zone and a heating setpoint each."""
    base.clear()
    for i, name in enumerate(ROOMS):
        base.room(name, (i * 5, 0, 0), (i * 5 + 5, 4, 3))
        bpy.data.collections[name].zonal.thermalZone = name
        zone = ensure_item(bpy.context.scene, "ThermalZone", name)
        ensure_item(bpy.context.scene, "ScheduleConstant", "Heating Setpoint").scheduleValue = 20.0
        zone.heatingSetpoint = "Heating Setpoint"


def draw(spec, keep=lambda uid: True, zones=ROOMS):
    """Put a system, or some of its nodes, into the empty tree; it serves the rooms."""
    nodes = tuple(replace(n, zones=zones if n.zones else ()) for n in spec.nodes if keep(n.uid))
    links = tuple(k for k in spec.links if keep(k.source) and keep(k.target))
    tree = bpy.context.scene.zonal.hvac_tree
    for n in list(tree.nodes):
        tree.nodes.remove(n)
    insert(tree, replace(spec, nodes=nodes, links=links))
    return tree


def show(spec, name, **options):
    """Draw a system and save the picture."""
    yield from tidy(draw(spec, **options))
    yield from save(name)


def tidy(tree):
    """Arrange with the drawn heights, zoom to all nodes."""
    for n in tree.nodes:
        n.select = True
    for _ in range(2):  # heights are known after drawing, which needs the nodes in view
        with over():
            bpy.ops.node.view_all()
        yield 0.6
        arrange_tree(tree)
        yield 0.4
    with over():
        bpy.ops.node.view_all()
    yield 0.6
    for n in tree.nodes:
        n.select = False
    tree.nodes.active = None
    yield 0.4


def save(name):
    """The part of the editor with the nodes."""
    path = Path(tempfile.mkdtemp(prefix="zonal_hvac_")) / f"{name}.png"
    with over():
        bpy.ops.screen.screenshot_area(filepath=str(path))
    img = bpy.data.images.load(str(path))
    w, h = img.size
    px = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(px)
    area = editor()
    main = next(r for r in area.regions if r.type == "WINDOW")
    unit = bpy.context.preferences.system.ui_scale
    corners = []
    for n in bpy.context.scene.zonal.hvac_tree.nodes:
        x, y = n.location_absolute * unit
        for point in ((x, y), (x + n.dimensions.x, y - n.dimensions.y)):
            corners.append(main.view2d.view_to_region(*point, clip=False))
    left, bottom = np.min(corners, axis=0) - 24 + (main.x - area.x, main.y - area.y)
    right, top = np.max(corners, axis=0) + 24 + (main.x - area.x, main.y - area.y)
    write(px.reshape(h, w, 4)[max(0, int(bottom)) : int(top), max(0, int(left)) : int(right)], name)
    yield 0.1


def write(px, name):
    """Write pixels as a picture of the manual."""
    out = bpy.data.images.new(name, px.shape[1], px.shape[0], alpha=False)
    out.pixels.foreach_set(np.ascontiguousarray(px).ravel())
    OUT.mkdir(parents=True, exist_ok=True)
    out.filepath_raw, out.file_format = str(OUT / f"{name}.webp"), "WEBP"
    out.save(quality=88)
    print("saved", name, px.shape[1::-1])


def one_boiler():
    """The heating loop of the videos."""
    return systems.build(
        {k: v for k, v in systems.HEATING.items() if k not in ("b2", "mix")},
        "pump > b1 > sp > loop.supply",
        "coil.water > loop.demand",
        "coil.part > base.heatingCoil",
        "rooms > base",
        zones={"rooms": ROOMS},
        fields={"loop": {"SizingPlant.designLoopExitTemperature": 60.0}},
    )


def heating():
    """The chains of a heating loop."""
    yield from show(one_boiler(), "heating-loop")


def parallel():
    """Two boilers side by side, joined by a Mixer."""
    yield from show(systems.heating(), "parallel", keep=lambda uid: uid not in ("coil", "base", "rooms"))


def air():
    """An air loop with outdoor air and terminals."""
    yield from show(systems.vav(), "air-loop")


def check():
    """Marks of Check System on the nodes."""
    tree = draw(one_boiler(), keep=lambda uid: uid not in ("pump", "rooms", "sp"))
    boiler, loop = (next(n for n in tree.nodes if n.hvac_type == t) for t in ("BoilerHotWater", "PlantLoop"))
    tree.links.new(boiler.socket("water", output=True), loop.socket("supply"))
    with over():
        bpy.ops.node.zonal_hvac_check()
    yield from tidy(tree)
    yield from save("check")
    session.state().hvac_checked = ""


def operation():
    """An operation scheme with two ranges."""
    spec = systems.build(
        {**systems.HEATING, "scheme": "PlantEquipmentOperationHeatingLoad"},
        *systems.HEATING_CHAINS,
        "scheme > loop.controls",
        zones={"rooms": ROOMS},
        ranges={"scheme": [(5000, ["b1"]), (None, ["b1", "b2"])]},
    )
    yield from show(spec, "operation", keep=lambda uid: uid not in ("coil", "base", "rooms"))


def result():
    """Results of the simulated heating loop on its nodes; they are found by the names of the nodes."""
    if not RESULTS.is_file():
        print("skipped: no", RESULTS)
        return
    bpy.context.scene.zonal_results.sql_path = str(RESULTS)
    results.load(str(RESULTS))
    yield from show(one_boiler(), "results")
    results.clear()


def curve():
    """The panel Performance Curves with the graph of a default curve of a chiller."""
    tree, chiller = bpy.context.scene.zonal.hvac_tree, types()["ChillerElectricEIR"]
    f = chiller.field("coolingCapacityFunctionOfTemperature")
    curves.add_curve(tree, CurveSpec("Chiller Capacity", f.curve, dict(f.curve_values)))
    tree.zonal_curve_index = 0
    area = editor()
    area.spaces.active.show_region_ui = True
    yield 0.6
    region = next(r for r in area.regions if r.type == "UI")
    region.active_panel_category = "Node"
    yield 0.6
    path = Path(tempfile.mkdtemp(prefix="zonal_hvac_")) / "curve.png"
    with over():
        bpy.ops.screen.screenshot_area(filepath=str(path))
    img = bpy.data.images.load(str(path))
    w, h = img.size
    px = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(px)
    px = px.reshape(h, w, 4)[:, region.x - area.x :]
    panel = np.flatnonzero(px[:, 14, :3].max(axis=1) > 0.15)  # rows of the panel, the graph editor behind it is darker
    write(px[max(0, panel[0] - 8) : panel[-1] + 8], "curve")
    area.spaces.active.show_region_ui = False
    tree.zonal_curves.clear()
    yield 0.1


def reset():
    """The heating curve on its node."""
    tree = draw(one_boiler(), keep=lambda uid: uid == "sp")
    tree.nodes.clear()
    node = tree.nodes.new("ZonalHvacSetpointManagerOutdoorAirReset")
    v = node.values
    v.outdoorLowTemperature, v.setpointatOutdoorLowTemperature = -10, 60
    v.outdoorHighTemperature, v.setpointatOutdoorHighTemperature = 15, 30
    yield from tidy(tree)
    yield from save("reset")


GROUPS = {
    "heating": heating,
    "parallel": parallel,
    "air": air,
    "check": check,
    "operation": operation,
    "result": result,
    "curve": curve,
    "reset": reset,
}


def shots():
    """Generator taking every picture."""
    prefs = bpy.context.preferences
    prefs.view.show_tooltips, prefs.view.ui_scale = False, 1.0
    ui = base.UI()
    with ui.ov():
        bpy.ops.screen.screen_full_area(use_hide_panels=False)
    yield 1.0
    rooms()
    with ui.ov():
        bpy.ops.scene.zonal_hvac_new()
    WINDOW.screen.areas[0].ui_type = TREE
    yield 0.5
    space = editor().spaces.active
    space.node_tree = bpy.context.scene.zonal.hvac_tree
    space.show_region_ui = space.show_region_toolbar = False
    for name, group in GROUPS.items():
        if not base.ONLY or name in base.ONLY:
            yield from group()
    print("HVAC SHOTS DONE")


def step(gen=shots()):
    """Timer callback driving the generator."""
    try:
        return next(gen)
    except StopIteration:
        pass
    except Exception:
        traceback.print_exc()
    bpy.ops.wm.quit_blender()
    return None


if __name__ == "__main__":
    bpy.app.timers.register(step, first_interval=2.0, persistent=True)
