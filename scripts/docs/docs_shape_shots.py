"""Screenshots of the shape generators for docs/manual/scripts/building-shapes.md.

Every generator runs with its default variables, is coloured by the Surface Type render mode and captured from the
3D viewport to docs/img/shapes/<shape>.webp. Starts a *GUI* Blender, which quits when done. Set
BLENDER_USER_RESOURCES to an empty scratch directory so the real profile is never touched:

    BLENDER_USER_RESOURCES=<empty dir> blender --factory-startup <any.blend> --python scripts/docs/docs_shape_shots.py

Opening a .blend file skips the splash screen, which would otherwise cover the viewport.
"""

import math
import os
import sys
import tempfile
import traceback
from pathlib import Path

import bpy
import numpy as np
from mathutils import Euler

if not os.environ.get("BLENDER_USER_RESOURCES"):
    raise SystemExit("Set BLENDER_USER_RESOURCES to an empty scratch directory")

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs" / "img" / "shapes"
sys.path.insert(0, str(ROOT / "src"))
sys.path.append(str(ROOT / ".venv" / "Lib" / "site-packages"))  # openstudio bindings (same CPython ABI)

SHAPES = {
    "courtyard": "Set Courtyard Floor Plan",
    "h-shape": "Set H-Shape Floor Plan",
    "l-shape": "Set L-Shape Floor Plan",
    "rectangle": "Set Rectangular Floor Plan",
    "t-shape": "Set T-Shape Floor Plan",
    "u-shape": "Set U-Shape Floor Plan",
}
WIDTH = 900  # pixels of the saved image


def save_cropped(shot: Path, target: Path):
    """Crop the screenshot to the model plus a margin, scale it to WIDTH and save it as WebP."""
    img = bpy.data.images.load(str(shot))
    w, h = img.size
    px = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(px)
    px = px.reshape(h, w, 4)
    edge, pad = 60, 30  # the area's border holds Blender's region tabs: never part of the picture
    px = px[edge:-edge, edge:-edge]
    ys, xs = np.nonzero((np.abs(px[..., :3] - px[0, 0, :3]) > 0.02).any(axis=2))
    if ys.min() == 0 or xs.min() == 0 or ys.max() == px.shape[0] - 1 or xs.max() == px.shape[1] - 1:
        raise RuntimeError(f"{target.stem}: the model is cut off, zoom out")
    px = px[max(ys.min() - pad, 0) : ys.max() + pad, max(xs.min() - pad, 0) : xs.max() + pad]
    out = bpy.data.images.new(target.stem, px.shape[1], px.shape[0], alpha=False)
    out.pixels.foreach_set(np.ascontiguousarray(px).ravel())
    out.scale(WIDTH, round(px.shape[0] * WIDTH / px.shape[1]))
    out.filepath_raw = str(target)
    out.file_format = "WEBP"
    out.save()
    bpy.data.images.remove(out)
    bpy.data.images.remove(img)


def shots():
    """Generator building and capturing every shape."""
    import zonal

    zonal.register()
    bpy.context.preferences.system.use_region_overlap = False
    bpy.context.preferences.view.show_tooltips = False
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == "VIEW_3D")
    region = next(r for r in area.regions if r.type == "WINDOW")
    space = area.spaces.active
    scene = bpy.context.scene

    def ov():
        return bpy.context.temp_override(window=win, screen=win.screen, area=area, region=region)

    with ov():
        bpy.ops.screen.screen_full_area()  # the viewport alone, for a large image
    yield 1.0
    area = next(a for a in win.screen.areas if a.type == "VIEW_3D")
    region = next(r for r in area.regions if r.type == "WINDOW")
    space = area.spaces.active

    space.show_region_ui = False
    space.show_region_toolbar = False
    space.show_region_header = False
    space.show_region_tool_header = False
    space.show_gizmo = False
    space.overlay.show_overlays = False
    space.shading.type = "SOLID"
    space.shading.light = "STUDIO"
    space.shading.show_object_outline = True  # separates the surfaces of one colour
    space.shading.background_type = "VIEWPORT"
    space.shading.background_color = (0.93, 0.94, 0.96)
    OUT.mkdir(parents=True, exist_ok=True)

    for key, name in SHAPES.items():
        for ob in list(bpy.data.objects):
            bpy.data.objects.remove(ob)
        for col in list(bpy.data.collections):
            bpy.data.collections.remove(col)
        st = scene.zonal_scripts
        st.category, st.script = "Create Standard Building Shapes", name
        st.source, st.output = "SCENE", "SCENE"
        bpy.ops.scene.zonal_run_script("EXEC_DEFAULT")
        meshes = [o for o in scene.objects if o.type == "MESH"]
        print(key, len(meshes), "surfaces:", st.status)
        if not meshes:
            raise RuntimeError(f"{name} created nothing")
        for ob in scene.objects:
            ob.select_set(False)
        r3d = space.region_3d
        r3d.view_perspective = "PERSP"
        r3d.view_rotation = Euler((math.radians(50), 0, math.radians(-30)), "XYZ").to_quaternion()
        with ov():
            bpy.ops.view3d.view_all()
            bpy.ops.view3d.zonal_render_mode(mode="SURFACE_TYPE")
        space.shading.color_type = "OBJECT"
        r3d.view_distance *= 1.6  # view_all cuts off wide shapes; the margin is cropped away again
        area.tag_redraw()
        yield 1.5
        shot = Path(tempfile.mkdtemp(prefix="zonal_shape_")) / f"{key}.png"
        with ov():
            bpy.ops.screen.screenshot_area(filepath=str(shot))
        save_cropped(shot, OUT / f"{key}.webp")
        print("saved", OUT / f"{key}.webp")
        yield 0.3
    print("SHAPE SHOTS OK")


def step(gen=shots()):
    """Timer callback driving the capture generator."""
    try:
        return next(gen)
    except StopIteration:
        pass
    except Exception:
        traceback.print_exc()
    bpy.ops.wm.quit_blender()
    return None


bpy.app.timers.register(step, first_interval=2.0)
