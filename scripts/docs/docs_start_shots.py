"""The window overview for docs/get-started.md, taken from a *running* Blender (with Zonal installed and enabled).

    exec(open(r"<repo>/scripts/docs/docs_start_shots.py").read(), {"ZONAL_ROOT": r"<repo>"})

Runs as a timer and writes the window as PNG + meta.json (region rectangles) to <repo>/.cache/start_shots.
scripts/docs/process_start_shots.py numbers the areas and saves docs/img/start/00-overview.webp.
Poll .cache/start_shots/status.txt for DONE / ERROR. The scene of that Blender is cleared.
"""

import json
import math
import traceback
from pathlib import Path

import bpy
from mathutils import Euler, Vector

OUT = Path(ZONAL_ROOT) / ".cache" / "start_shots"
OUT.mkdir(parents=True, exist_ok=True)
win = bpy.context.window_manager.windows[0]
screen, scene = win.screen, bpy.context.scene
area3d = next(a for a in screen.areas if a.type == "VIEW_3D")
props_area = next(a for a in screen.areas if a.type == "PROPERTIES")
space = area3d.spaces.active
r3d = space.region_3d
view_prefs, system_prefs = bpy.context.preferences.view, bpy.context.preferences.system
ORIGINAL = view_prefs.ui_scale, system_prefs.use_region_overlap


def log(text):
    """Write the status file."""
    (OUT / "status.txt").write_text(text, encoding="utf-8")


def rects():
    """Positions and sizes of the window, its areas and regions."""
    out = []
    for a in screen.areas:
        out.append(
            {
                "type": a.type,
                "x": a.x,
                "y": a.y,
                "w": a.width,
                "h": a.height,
                "regions": {r.type: [r.x, r.y, r.width, r.height] for r in a.regions},
            }
        )
    return {"win": [win.width, win.height], "areas": out}


def cam(az, elev=60.0, dist=14.0, loc=(0.0, 0.0, 1.5)):
    """Point the viewport camera."""
    r3d.view_perspective = "PERSP"
    r3d.view_location = Vector(loc)
    r3d.view_distance = dist
    r3d.view_rotation = Euler((math.radians(elev), 0, math.radians(az)), "XYZ").to_quaternion()


def restore():
    """Put the preferences back."""
    view_prefs.ui_scale, system_prefs.use_region_overlap = ORIGINAL


def overview():
    """Show the factory scene with the Zonal tab open and capture the window."""
    system_prefs.use_region_overlap = False  # opaque sidebar
    view_prefs.ui_scale = 1.25
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob)
    for col in list(bpy.data.collections):
        bpy.data.collections.remove(col)
    space.shading.type, space.shading.color_type = "SOLID", "MATERIAL"
    space.overlay.show_overlays = space.overlay.show_floor = True
    space.show_region_header = space.show_region_tool_header = space.show_region_toolbar = True
    props_area.spaces.active.context = "SCENE"
    try:
        import ctypes

        ctypes.windll.user32.SetCursorPos(1200, 700)
    except Exception:
        pass
    yield 1.0

    base = bpy.data.collections.new("Collection")
    scene.collection.children.link(base)
    bpy.context.view_layer.active_layer_collection = bpy.context.view_layer.layer_collection.children["Collection"]
    bpy.ops.mesh.primitive_cube_add(size=2, location=(0, 0, 0))
    bpy.context.object.name = "Cube"
    bpy.ops.object.light_add(type="POINT", location=(4.08, 1.0, 5.9))
    bpy.context.object.name = "Light"
    bpy.ops.object.camera_add(location=(7.36, -6.93, 4.96), rotation=(math.radians(63.6), 0, math.radians(46.7)))
    bpy.context.object.name = "Camera"
    cam(46.7, 63.6, 17.0, (0, 0, 0))
    for ob in scene.objects:
        ob.select_set(False)
    space.show_region_ui = True
    area3d.tag_redraw()
    yield 0.5
    next(r for r in area3d.regions if r.type == "UI").active_panel_category = "Zonal"
    for _ in range(3):  # the icons load over several redraws
        for a in screen.areas:
            a.tag_redraw()
        yield 0.5
    with bpy.context.temp_override(window=win, screen=screen):
        bpy.ops.screen.screenshot(filepath=str(OUT / "00-overview.png"))
    (OUT / "meta.json").write_text(json.dumps({"00-overview": {"kind": "window", **rects()}}, indent=1))
    restore()
    log("DONE")


def step(gen=overview()):
    """Timer callback driving the capture; restores the preferences if it fails."""
    try:
        return next(gen)
    except StopIteration:
        return None
    except Exception:
        log("ERROR\n" + traceback.format_exc())
        restore()
        return None


log("started")
bpy.app.timers.register(step, first_interval=0.5)
