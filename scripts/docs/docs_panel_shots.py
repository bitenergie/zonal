"""Pictures of single sidebar panels for docs/manual/, cropped to the panel (docs/img/panel-*.png).

Starts a *GUI* Blender, which quits when done. Set BLENDER_USER_RESOURCES to an empty scratch directory so the real
profile is never touched (and TEMP too). Events are simulated to widen the sidebar, so keep the mouse off the window:

    BLENDER_USER_RESOURCES=<empty dir> blender --factory-startup --enable-event-simulate \
        --window-geometry 0 0 1700 1400 <any.blend> --python scripts/docs/docs_panel_shots.py [-- name ...]

Opening a .blend file skips the splash screen. Names after `--` (without "panel-") limit the run to those pictures.
The preferences need the installed add-on: `docs_workflow_videos.py` has `preferences_shot()` for the video recorder.
"""

import sys
import tempfile
import traceback
from pathlib import Path

import bpy
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "docs"))

import docs_modeling_shots as base  # (registers the add-on)
from docs_script_shots import ALTER, set_space, setup, widen_sidebar

OUT = ROOT / "docs" / "img"
P = "VIEW3D_PT_zonal_"
MODELING = ("matching", "loose", "spaces", "shading", "cleanup", "daylighting")
# picture: (panel, open sub panels, sub panel the picture starts at, if any)
SHOTS = {
    "modeling": ("modeling", [*(f"modeling_{s}" for s in MODELING), "model_check"], ""),
    "modeling-surface": ("modeling", ["modeling_matching"], "sub"),
    "modeling-subsurface": ("modeling", ["modeling_loose"], "sub"),
    "modeling-spaces": ("modeling", ["modeling_spaces"], "sub"),
    "modeling-shading": ("modeling", ["modeling_shading"], "sub"),
    "properties": ("properties", ["properties_space", "properties_zone", "properties_boundary"], ""),
    "rendering": ("render", ["render_colors"], ""),
    "library": ("library", ["library_list"], ""),
    "search": ("search", [f"search_{s}" for s in ("boundary", "orientation", "geometry", "options", "run")], ""),
    "inspector-surface": ("inspector", ["inspector_props"], ""),
    "inspector-type": ("inspector", ["inspector_props"], ""),
    "scripts": ("script_tools", ["scripts", "scripts_variables", "scripts_run", "scripts_io", "scripts_help"], ""),
    "results": ("results", [], ""),
    "hvac": ("hvac", [], ""),
}
SUB_TOP = 81  # height of the Modeling header and the Info Tool above the first sub panel


def panel(ui, name):
    """Show only the panels of one picture."""
    top, subs, _ = SHOTS[name]
    ids = [P + s for s in (top, *subs)]
    ui.panels(*ids)
    for clone in reversed(list(base.CLONES)):
        if clone.bl_idname.rsplit("_", 1)[0].removesuffix("_data") not in ids:
            bpy.utils.unregister_class(clone)
            base.CLONES.remove(clone)


def grab(ui, name):
    """Save the sidebar down to the end of the panel."""
    path = Path(tempfile.mkdtemp(prefix="zonal_panel_")) / f"{name}.png"
    with ui.ov():
        bpy.ops.screen.screenshot_area(filepath=str(path))
    img = bpy.data.images.load(str(path))
    w, h = img.size
    px = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(px)
    bar = next(r for r in ui.area.regions if r.type == "UI")
    x, y = bar.x - ui.area.x, bar.y - ui.area.y
    px = px.reshape(h, w, 4)[y : y + bar.height, x : x + bar.width][::-1]  # top row first
    body = px[:, 8:-60, :3]
    used = np.nonzero((np.abs(body - body[-3, 5]) > 0.012).any(axis=(1, 2)))[0]
    end = min(len(px), int(used[-1]) + 10)
    px = px[SUB_TOP if SHOTS[name][2] else 0 : end]
    res = bpy.data.images.new(name, px.shape[1], px.shape[0], alpha=False)
    res.pixels.foreach_set(np.ascontiguousarray(px[::-1]).ravel())
    res.filepath_raw = str(OUT / f"panel-{name}.png")
    res.file_format = "PNG"
    res.save()
    print("saved", name, px.shape[1::-1])


def model():
    """Two rooms with a window, a template and one zone per room."""
    scene = bpy.context.scene
    bpy.ops.scene.zonal_load_template("EXEC_DEFAULT", use_default=True)
    office = base.room("Office", (0, 0, 0), (5, 4, 3))
    base.room("Corridor", (5, 0, 0), (9, 4, 3))
    base.window(1.2, 3.6, 0.9, 2.3)
    bpy.ops.object.zonal_project_loose(scope="ALL")
    bpy.ops.object.zonal_match_surfaces(mode="MATCH", scope="ALL")
    for name in ("Office", "Corridor"):
        set_space(name, thermalZone=f"{name} Zone", buildingStory="Ground Floor")
    scene.zonal_library_category = "spacetype"
    return office["south"]


def shots():
    """Generator taking every picture."""
    bpy.context.preferences.system.use_region_overlap = False
    bpy.context.preferences.view.show_tooltips = False
    bpy.context.preferences.view.ui_scale = 1.25
    ui = base.UI()
    with ui.ov():
        bpy.ops.screen.screen_full_area(use_hide_panels=False)
    yield 1.0
    ui.space.show_region_ui = True
    ui.space.shading.type = "SOLID"
    base.clear()
    wall = model()
    ui.panels()
    yield 1.0
    yield from widen_sidebar(ui, 90)
    ui.colors("SURFACE_TYPE")
    setup(ALTER, "Add Overhangs by Projection Factor", projection_factor=0.5)
    inspector = bpy.context.scene.zonal_inspector
    for name in SHOTS:
        if base.ONLY and name not in base.ONLY:
            continue
        base.select(wall)
        if name.startswith("inspector"):
            inspector.picker = "TYPE" if name.endswith("type") else "HIERARCHY"
            inspector.type, inspector.object = "Surface", wall.name
        panel(ui, name)
        for _ in range(3):  # the tab exists only after a redraw, lists fill later
            yield 0.6
            bar = next(r for r in ui.area.regions if r.type == "UI")
            for clone in base.CLONES:
                if "in_tab" in vars(clone) and not getattr(clone, "bl_parent_id", ""):
                    bar.active_panel_category = clone.bl_category
            ui.area.tag_redraw()
        yield 0.6
        grab(ui, name)
    print("PANEL SHOTS DONE")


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


if __name__ == "__main__":
    bpy.app.timers.register(step, first_interval=2.0, persistent=True)
