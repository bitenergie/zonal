"""Pictures of the home page: the feature pictures ("See it in action") and the showcase buildings.

Clean pictures of Blender's 3D viewport, without menus and panels, saved as docs/img/showcase/<name>.webp. Every
model is made by the add-on's own commands. Starts a *GUI* Blender, which quits when done; set BLENDER_USER_RESOURCES
to an empty scratch directory so the real profile is never touched (and TEMP too):

    BLENDER_USER_RESOURCES=<empty dir> blender --factory-startup --enable-event-simulate \
        --window-geometry 0 0 1700 1000 <any.blend> --python scripts/docs/docs_showcase.py [-- name ...]

Opening a .blend file skips the splash screen. Names after `--` limit the run to those pictures. Input files:

- `AC20-Institute-Var-2.ifc` (KIT, Institute for Automation and Applied Informatics) in the demo folder
- ZONAL_GBXML: `ARCH_ASHRAE Headquarters r16_detached.xml` of the gbXML sample files (headquarters, cleanup)
- ZONAL_SQL: the results of docs_showcase_sim.py for the exported institute (results). Set ZONAL_OSM to a path to
  export that model during the "institute" picture.
"""

import math
import os
import sys
import tempfile
import traceback
from pathlib import Path

import bpy
import numpy as np
from mathutils import Euler, Vector

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "docs"))

import docs_modeling_shots as base  # (registers the add-on)
import docs_script_shots as scripts
from docs_modeling_shots import clear, select

OUT = ROOT / "docs" / "img" / "showcase"
IFC_FILE = scripts.INSTITUTE
SHAPES = "Create Standard Building Shapes"


# ---- viewport -------------------------------------------------------------------------


def clean(ui):
    """Only the model on Blender's dark grid: no header, panels, texts or outlines."""
    s = ui.space
    s.show_region_ui = s.show_region_header = s.show_region_tool_header = s.show_region_toolbar = False
    s.show_gizmo = False
    o = s.overlay
    o.show_text = o.show_cursor = o.show_object_origins = o.show_relationship_lines = False
    o.show_outline_selected = o.show_stats = False
    o.show_wireframes, o.wireframe_threshold, o.wireframe_opacity = True, 1.0, 0.35
    s.shading.type = "SOLID"
    s.shading.show_shadows = s.shading.show_cavity = False  # shadows flicker on thin walls
    s.lens, s.clip_end = 50, 2000


def meshes(kind=None):
    """The surface objects, optionally of one surface type."""
    return [o for o in scripts.meshes() if kind is None or o.zonal.surfaceType == kind]


def frame_all(ui, tilt, turn, zoom=1.0, target=None):
    """Turn the view and fit the visible model; zoom < 1 is closer."""
    bpy.context.view_layer.update()
    r3d = ui.space.region_3d
    r3d.view_perspective = "PERSP"
    rot = Euler((math.radians(tilt), 0, math.radians(turn)), "XYZ").to_quaternion()
    points = [o.matrix_world @ Vector(c) for o in meshes() if o.visible_get() for c in o.bound_box]
    low, high = (Vector([f(p[i] for p in points) for i in range(3)]) for f in (min, max))
    if target:  # a place inside the model, as fractions of its size
        centre = Vector([a + (b - a) * f for a, b, f in zip(low, high, target)])
    else:
        centre = (low + high) / 2
    half_x = 36 / ui.space.lens  # half width of the view at distance 1
    half_y = half_x * min(ui.region.height / ui.region.width, 9 / 16)
    for _ in range(8 if not target else 1):  # fit, then centre the picture of the model
        local = [rot.inverted() @ (p - centre) for p in points]
        distance = max(max(abs(p.x) / half_x, abs(p.y) / half_y) + p.z for p in local)
        if not target:
            xs, ys = ([p[i] / (distance - p.z) for p in local] for i in (0, 1))
            centre += rot @ Vector(((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, 0)) * distance * 0.8
    r3d.view_rotation, r3d.view_location, r3d.view_distance = rot, centre, distance * zoom


def grab(ui):
    """The viewport as a (height, width, 4) array, cropped to 16:9."""
    for _ in range(4):
        ui.area.tag_redraw()
        yield 0.4
    tmp = Path(tempfile.mkdtemp(prefix="zonal_show_")) / "shot.png"
    with ui.ov():
        bpy.ops.screen.screenshot_area(filepath=str(tmp))
    img = bpy.data.images.load(str(tmp))
    w, h = img.size
    px = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(px)
    bpy.data.images.remove(img)
    px = px.reshape(h, w, 4)[8:-8, 8:-8]  # the area's rounded corners
    h, w = px.shape[:2]
    height, width = min(h, w * 9 // 16), min(w, h * 16 // 9)
    y, x = (h - height) // 2, (w - width) // 2
    return px[y : y + height, x : x + width]


def save(name, px):
    """Write an array as WebP."""
    h, w = px.shape[:2]
    img = bpy.data.images.new(name, w, h)
    img.pixels.foreach_set(np.ascontiguousarray(px).ravel())
    img.filepath_raw, img.file_format = str(OUT / f"{name}.webp"), "WEBP"
    img.save(quality=92)
    bpy.data.images.remove(img)
    print("saved", name, w, h, flush=True)


def strips(parts, line=4):
    """Pictures of one camera next to each other: each shows its own part of the view, with a white line between."""
    out = parts[0].copy()
    w = out.shape[1]
    edges = [round(i * w / len(parts)) for i in range(len(parts) + 1)]
    for part, x0, x1 in zip(parts, edges, edges[1:]):
        out[:, x0:x1] = part[:, x0:x1]
        if x0:
            out[:, x0 - line // 2 : x0 + line // 2] = 1.0
    return out


def side_by_side(left, right, line=4):
    """The middle halves of two pictures next to each other."""
    w = left.shape[1]
    out = np.concatenate([left[:, w // 4 : w // 4 + w // 2], right[:, w // 4 : w // 4 + w // 2]], axis=1)
    out[:, w // 2 - line // 2 : w // 2 + line // 2] = 1.0
    return out


# ---- models ---------------------------------------------------------------------------


def institute():
    """The IFC office building after Rebuild Rooms: exterior surfaces at the outer face, interior walls at mid wall."""
    clear()
    scripts.setup("IFC", "Space Boundaries", preset="SIA")
    bpy.context.scene.zonal_scripts.ifc_path = str(IFC_FILE)
    scripts.run()
    rebuild()
    for o in meshes():
        if scripts.normal_z(o) > 0.5 and o.zonal.outsideBoundaryCondition == "DEFAULT":  # a new roof
            o.zonal.outsideBoundaryCondition = "Outdoors"
    select()


def open_storey(above, tilt, turn):
    """Open the model at a storey height and show one side of each matched pair: both lie in one plane and flicker."""
    scripts.open_top(above)
    scripts.hide_twins(tilt, turn)
    for o in meshes():
        if o.zonal.outsideBoundaryCondition == "Surface" and scripts.normal_z(o) > 0.5:  # the floor above it stays
            o.hide_set(True)


def generated(shape, wwr, overhang=0.0, blocks=(), **params):
    """A building of the shape scripts with matching, windows, overhangs, zones and neighbours."""
    clear()
    params = {"floor_to_floor_height": 3.6, "plenum_height": 0.0, "perimeter_zone_depth": 4.5, **params}
    scripts.setup(SHAPES, shape, **params)
    scripts.run()
    select()
    bpy.ops.object.zonal_match_surfaces(mode="MATCH", scope="ALL")
    select(*meshes("Wall"))
    scripts.setup(scripts.ALTER, "Set Window to Wall Ratio", wwr=wwr, offset=0.9)
    scripts.run()
    if overhang:
        select(*meshes("FixedWindow"))
        scripts.setup(scripts.ALTER, "Add Overhangs by Projection Factor", projection_factor=overhang)
        scripts.run()
    select()
    scripts.setup(scripts.ALTER, "Add New Thermal Zone For Spaces With No Thermal Zone")
    scripts.run()
    for i, (low, high) in enumerate(blocks):
        block = base.box(f"Neighbour {i}", low, high)
        select(block)
        bpy.ops.object.zonal_separate_faces()
        select(*[o for o in meshes() if o.name.startswith(f"Neighbour {i}")])
        bpy.ops.object.zonal_set_shading(group="SiteShading")
    select()


def rebuild():
    """Rebuild Rooms on the whole model."""
    for o in meshes():
        o.hide_set(False)
    select(*meshes())
    print("  rebuild:", bpy.ops.object.zonal_rebuild_rooms(scope="ALL"))
    bpy.context.view_layer.update()


def hide_ceilings(tilt, turn):
    """Open the model from above, for the camera of `frame_all`."""
    low = min((o.matrix_world @ Vector(c)).z for o in meshes() for c in o.bound_box)
    scripts.hide_roofs(low + 0.5)
    scripts.hide_twins(tilt, turn)
    select()


def headquarters():
    """The gbXML sample file; False when it is not there."""
    path = os.environ.get("ZONAL_GBXML")
    if not path:
        print("skipped: set ZONAL_GBXML")
        return False
    clear()
    bpy.ops.import_scene.openstudio_gbxml(filepath=path)
    bpy.context.view_layer.update()
    select()
    return True


# ---- features -------------------------------------------------------------------------


def feature_ifc(ui):
    """Left the IFC elements, right the energy model made from them."""
    institute()
    frame_all(ui, 66, 28, 1.2)
    ui.colors("SURFACE_TYPE")
    after = yield from grab(ui)
    clear()
    scripts._ifc_preview(str(IFC_FILE))
    ui.space.overlay.show_wireframes = False
    ui.colors("OFF")
    before = yield from grab(ui)
    save("feature-ifc", strips([before, after]))


def feature_cleanup(ui):
    """Left the imported rooms with gaps, right the result of Rebuild Rooms, seen from the same place."""
    if not headquarters():
        return
    pictures = []
    for after in (False, True):
        if after:
            rebuild()
        hide_ceilings(40, 25)
        ui.colors("SURFACE_TYPE")
        if not after:
            frame_all(ui, 40, 25, 0.5, target=(0.78, 0.35, 0.3))
        pictures.append((yield from grab(ui)))
    save("feature-cleanup", side_by_side(*pictures))


def feature_daylighting(ui):
    """Illuminance maps, daylighting controls and glare sensors in the rooms of one storey."""
    institute()
    open_storey(6.0, 42, 24)
    floors = [o for o in meshes("Floor") if o.visible_get() and abs(scripts.height(o) - 3.0) < 0.2]
    for kind in ("IlluminanceMap", "DaylightingControl", "GlareSensor"):
        select(*floors)
        bpy.ops.scene.zonal_add_daylighting(kind=kind)
    for o in bpy.data.objects:  # the control and the sensor are both added in the middle
        if o.type == "EMPTY" and o.zonal_kind == "GlareSensor":
            o.location.x += 0.8
    select()
    ui.colors("SURFACE_TYPE")
    frame_all(ui, 42, 24, 0.5, target=(0.55, 0.4, 0.6))
    save("feature-daylighting", (yield from grab(ui)))


def feature_results(ui):
    """Zone temperatures of a warm afternoon as a heatmap with labels."""
    path = os.environ.get("ZONAL_SQL")
    if not path:
        print("skipped: set ZONAL_SQL")
        return
    institute()
    s = bpy.context.scene.zonal_results
    s.sql_path = path
    bpy.ops.scene.zonal_results_load()
    s.active = [v.name for v in s.variables].index("Zone Mean Air Temperature")
    s.frames_per_step, s.text_size, s.label_offset = 1.0, 0.9, 0.3
    s.manual_range, s.range_min, s.range_max = True, 24.0, 32.0
    view = bpy.context.scene.view_settings
    view.view_transform = "Standard"  # the colours of the heatmap as they are
    for col in bpy.data.collections:  # the zone of a space is named after it on export
        if col.objects and not col.zonal.thermalZone:
            col.zonal.thermalZone = f"{col.name} Thermal Zone"
    print(bpy.ops.scene.zonal_results_apply(), s.status)
    bpy.context.scene.frame_set(137)
    open_storey(6.0, 42, 24)
    label = bpy.data.materials["Zonal Result Label"].node_tree  # white by default: too faint on yellow
    next(n for n in label.nodes if n.type == "EMISSION").inputs["Color"].default_value = (0.01, 0.01, 0.01, 1)
    ui.space.shading.type = "MATERIAL"
    ui.space.shading.use_scene_lights = ui.space.shading.use_scene_world = False
    frame_all(ui, 42, 24, 1.04)
    yield 6.0  # shaders compile
    save("feature-results", (yield from grab(ui)))
    bpy.ops.scene.zonal_results_clear()
    bpy.context.scene.frame_set(1)


def feature_matching(ui):
    """Boundary conditions of one storey: interior walls are matched in pairs."""
    institute()
    open_storey(9.0, 44, -28)
    ui.colors("BOUNDARY")
    frame_all(ui, 44, -28, 1.05)
    save("feature-matching", (yield from grab(ui)))


def feature_modes(ui):
    """One view in four render modes."""
    institute()
    frame_all(ui, 64, -30, 1.08)
    pictures = []
    for mode in ("SURFACE_TYPE", "BOUNDARY", "STORY", "ZONE"):
        if mode == "ZONE":
            select()
            scripts.setup(scripts.ALTER, "Add New Thermal Zone For Spaces With No Thermal Zone")
            scripts.run()
        ui.colors(mode)
        pictures.append((yield from grab(ui)))
    save("feature-modes", strips(pictures))


# ---- showcase -------------------------------------------------------------------------


def show_institute(ui):
    institute()
    if os.environ.get("ZONAL_OSM"):
        scripts.setup("IFC", "Constructions")  # the layers, for the simulation
        scripts.run()
        bpy.ops.export_scene.openstudio_osm(filepath=os.environ["ZONAL_OSM"])
    ui.colors("SURFACE_TYPE")
    frame_all(ui, 68, 32, 1.08)
    save("institute", (yield from grab(ui)))


def show_headquarters(ui):
    if headquarters():
        rebuild()
        hide_ceilings(42, 25)
        ui.colors("SURFACE_TYPE")
        frame_all(ui, 42, 25, 1.05)
        save("headquarters", (yield from grab(ui)))


def show_courtyard(ui):
    generated(
        "Set Courtyard Floor Plan", 0.35, 0.4,
        length=54.0, width=38.0, courtyard_length=24.0, courtyard_width=12.0, num_floors=4,
    )  # fmt: skip
    ui.colors("SURFACE_TYPE")
    frame_all(ui, 55, -38, 1.08)
    save("courtyard", (yield from grab(ui)))


def show_u_shape(ui):
    generated(
        "Set U-Shape Floor Plan", 0.4, 0.5, [((-26, 6, 0), (-14, 30, 12)), ((62, 0, 0), (74, 20, 18))],
        length=48.0, left_width=36.0, right_width=36.0, left_end_length=14.0, right_end_length=14.0,
        left_end_offset=24.0, num_floors=4,
    )  # fmt: skip
    ui.colors("BOUNDARY")
    frame_all(ui, 60, 150, 1.08)
    save("u-shape", (yield from grab(ui)))


def show_h_shape(ui):
    generated(
        "Set H-Shape Floor Plan", 0.35,
        length=52.0, left_width=36.0, center_width=12.0, right_width=36.0, left_end_length=16.0,
        right_end_length=16.0, left_upper_end_offset=12.0, right_upper_end_offset=12.0, num_floors=3,
    )  # fmt: skip
    ui.colors("ZONE")
    frame_all(ui, 52, -35, 1.08)
    save("h-shape", (yield from grab(ui)))


def show_tower(ui):
    generated(
        "Set Rectangular Floor Plan", 0.45, 0.3,
        [((-30, 2, 0), (-16, 18, 22)), ((40, -4, 0), (56, 16, 14)), ((4, 34, 0), (30, 48, 9))],
        length=26.0, width=18.0, num_floors=12,
    )  # fmt: skip
    ui.colors("SURFACE_TYPE")
    frame_all(ui, 66, -48, 1.08)
    save("tower", (yield from grab(ui)))


SHOTS = (
    feature_ifc,
    feature_cleanup,
    feature_daylighting,
    feature_results,
    feature_matching,
    feature_modes,
    show_institute,
    show_headquarters,
    show_courtyard,
    show_u_shape,
    show_h_shape,
    show_tower,
)


def shots():
    """Generator taking every picture."""
    OUT.mkdir(parents=True, exist_ok=True)
    ui = base.UI()
    with ui.ov():
        bpy.ops.screen.screen_full_area(use_hide_panels=False)
    yield 1.0
    failed = []
    for shot in SHOTS:
        if base.ONLY and shot.__name__ not in base.ONLY:
            continue
        print("==", shot.__name__, flush=True)
        clean(ui)
        try:
            yield from shot(ui)
        except Exception:
            traceback.print_exc()
            failed.append(shot.__name__)
    print("SHOWCASE DONE, failed:", failed)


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
