"""Scenes and clips for the videos of docs/workflows/, run inside scripts/docs/docs_video_recorder.py.

A command file for the recorder loads this and records the named clips:

    exec(open(r"<repo>/scripts/docs/docs_workflow_videos.py").read())
    def task():
        yield from record("zero-1", "zero-2")

Every clip builds its own start scene (not recorded), so clips can be re-recorded alone and in any order. The
click positions belong to a 1600x900 window at UI scale 1.2. Demo files (DXF, image, gbXML, OBJ) come from
scripts/docs/docs_workflow_assets.py and are expected in ASSETS, like the IFC file of the `ifc-*` clips. The `ifc-*` clips need Bonsai enabled,
all others need it disabled (it replaces the toolbar and the Properties editor).

The `hvac-*` clips need WEATHER with its .ddy in ASSETS, and one Blender session for each clip. `hvac-7` exports hvac.osm.
Simulate it before `hvac-8`, with this <ASSETS>/hvac/workflow.osw and `openstudio run -w workflow.osw` in its folder:

    {"seed_file": "../hvac.osm", "weather_file": "../USA_CO_Golden-NREL.724666_TMY3.epw", "steps": []}

Encode with: python scripts/docs/encode_start_videos.py <work dir> --out docs/img/workflows
"""

import math
from itertools import pairwise
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector

# The recorder's helpers (move, click, key, ...) are globals of the namespace this file is executed in.

# a neutral folder: its path is visible in the videos
ASSETS = Path(r"C:\Users\Public\zonal-demo")
CLIPS = {}
_PANELS = globals().get("_PANELS") or {"n": 0, "base": [], "clones": []}  # survives a reload


def settled():
    """No frame may show a private folder, bookmarks or drives.

    A new file browser has no parameters for a moment and draws the last folder with its side list, so
    nothing is captured until it is clean.
    """
    while _clean_browsers():
        yield 0.2


def _clean_browsers():
    """Point every file browser at the demo folder and hide its side list; True while one was not ready."""
    dirty = False
    for a in win().screen.areas:
        if a.type != "FILE_BROWSER":
            continue
        space, params = a.spaces.active, a.spaces.active.params
        if params and not space.show_region_toolbar and params.directory.decode().startswith(str(ASSETS)):
            continue
        dirty = True
        space.show_region_toolbar = False
        if params:
            params.directory = str(ASSETS).encode() + b"\\"
        a.tag_redraw()
    return dirty


_record_start = globals().get("_record_start") or start


def start(name):
    """The recorder's start(); a sidebar that was never drawn before can only now switch to the Zonal tab."""
    if area().spaces.active.show_region_ui:
        tab()
    _record_start(name)


def clip(name):
    """Register a clip generator under its video name."""

    def add(fn):
        CLIPS[name] = fn
        return fn

    return add


def record(*names):
    """Record the named clips one after the other."""
    for name in names:
        yield from settle()
        yield from tidy_popover()
        yield 7.5  # Screencast Keys forgets the previous keys by the clock
        yield from CLIPS[name]()
        if S["clip"]:
            stop()


def settle():
    """Leave edit mode, close popups and forget the last keys."""
    yield from wait(0.1)
    if any(a.type == "FILE_BROWSER" for a in win().screen.areas):  # left over from a failed take
        with over("WINDOW", "FILE_BROWSER"):
            bpy.ops.file.cancel()
        yield from wait(0.5)
    if bpy.context.view_layer.objects.active and bpy.context.view_layer.objects.active.mode != "OBJECT":
        with over():
            bpy.ops.object.mode_set(mode="OBJECT")
    if win().screen.show_fullscreen:
        with over():
            bpy.ops.screen.back_to_previous()
    move_to(800, 450)
    for _ in range(2):  # close any open menu or popup
        event("ESC")
        event("ESC", "RELEASE")
        yield from wait(0.2)


def move_to(x, y):
    """Put the pointer somewhere without recording."""
    S["x"], S["y"] = x, y
    event("MOUSEMOVE", "NOTHING")


# ---- sidebar and view -----------------------------------------------------------------


def panels(*open_ids, sidebar=True):
    """Show the Zonal tabs with only the named panels expanded (fresh clones forget the old state).

    They appear in the tab that shows the first of them (see `tab`), also those that no tab shows by default (Rendering).
    """
    if not _PANELS["base"]:
        import importlib

        ui, tabs = (importlib.import_module(f"bl_ext.user_default.zonal.blender.{m}") for m in ("ui", "tabs"))
        _PANELS["base"] = [*tabs.sidebar_panels(ui.MODULES), *tabs._twins]
    shown = [c for c in _PANELS["base"] if c.tab_key and c.__name__.removesuffix("_data") in open_ids and c.in_tab()]
    _PANELS["tab"] = shown[0].bl_category if shown else "Zonal"
    for c in reversed(_PANELS["clones"] or _PANELS["base"]):
        bpy.utils.unregister_class(c)
    _PANELS["clones"] = []
    _PANELS["n"] += 1
    n = _PANELS["n"]
    for c in _PANELS["base"]:
        options = set(getattr(c, "bl_options", set())) - {"DEFAULT_CLOSED"}
        wanted = c.__name__.removesuffix("_data") in open_ids
        if not wanted:
            options.add("DEFAULT_CLOSED")
        attrs = {"bl_idname": f"{c.__name__}_{n}", "bl_options": options}
        if getattr(c, "bl_parent_id", ""):
            attrs["bl_parent_id"] = f"{c.bl_parent_id.rsplit('_', 0)[0]}_{n}"
        if wanted and c.bl_category == _PANELS["tab"]:
            attrs["in_tab"] = classmethod(lambda cls: True)
        twin = type(f"{c.__name__}_{n}", (c,), attrs)
        bpy.utils.register_class(twin)
        _PANELS["clones"].append(twin)
    space = area().spaces.active
    space.show_region_ui = sidebar
    area().tag_redraw()


def tab(name=None):
    """Select a sidebar tab, by default the one with the panels opened last."""
    try:
        region("UI").active_panel_category = name or _PANELS.get("tab", "Zonal")
    except Exception:
        pass
    area().tag_redraw()


def view(target=(0, 0, 0), distance=15.0, tilt=58.0, turn=35.0, ortho=False):
    """Point the viewport camera."""
    r3d = area().spaces.active.region_3d
    r3d.view_perspective = "ORTHO" if ortho else "PERSP"
    r3d.view_location = Vector(target)
    r3d.view_distance = distance
    r3d.view_rotation = Euler((math.radians(tilt), 0, math.radians(turn)), "XYZ").to_quaternion()
    area().tag_redraw()


def colors(mode="OFF"):
    """A Rendering panel mode, or "OFF"."""
    space = area().spaces.active
    with over():
        bpy.ops.view3d.zonal_render_mode(mode="OFF")
        if mode != "OFF":
            bpy.ops.view3d.zonal_render_mode(mode=mode)
    space.shading.color_type = "MATERIAL" if mode == "OFF" else "OBJECT"


def fresh(*open_ids, sidebar=True, template=False):
    """An empty scene with the sidebar in a known state."""
    p = bpy.context.preferences
    p.view.filebrowser_display_type = "SCREEN"
    p.view.show_tooltips = False
    p.system.use_region_overlap = False
    if area().spaces.active.shading.color_type != "MATERIAL":  # a mode of an earlier clip
        colors("OFF")
    area().spaces.active.show_region_hud = False  # no leftover "Adjust Last Operation" box
    shading = area().spaces.active.shading
    shading.type, shading.show_xray = "SOLID", False
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob)
    for col in list(bpy.data.collections):
        bpy.data.collections.remove(col)
    for items in (bpy.data.meshes, bpy.data.images):
        for it in list(items):
            if not it.users:
                items.remove(it)
    with over():
        bpy.ops.wm.tool_set_by_id(name="builtin.select_box")
        bpy.ops.scene.zonal_clear_template()
        bpy.context.scene.zonal_library.clear()
        for name in ("zonal_library_category", "zonal_match_scope"):
            bpy.context.scene.property_unset(name)
        if template:
            bpy.ops.scene.zonal_load_template("EXEC_DEFAULT", use_default=True)
    bpy.context.scene.cursor.location = (0, 0, 0)
    panels(*open_ids, sidebar=sidebar)


# ---- example geometry -----------------------------------------------------------------


def collection(name):
    """A collection (= space) of this name, made the active one."""
    col = bpy.data.collections.get(name)
    if col is None:
        col = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(col)
    layer = bpy.context.view_layer
    layer.active_layer_collection = layer.layer_collection.children[name]
    return col


def select(*obs):
    """Select exactly these objects, the first one active."""
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    for o in obs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = obs[0] if obs else None


def mesh(name, polygons, space=None):
    """One mesh object from world polygons; equal points become one vertex."""
    points: dict = {}
    faces = [[points.setdefault(tuple(p), len(points)) for p in poly] for poly in polygons]
    me = bpy.data.meshes.new(name)
    me.from_pydata(list(points), [], faces)
    me.update()
    ob = bpy.data.objects.new(name, me)
    (collection(space) if space else bpy.context.scene.collection).objects.link(ob)
    return ob


def box(name, lo, hi, space=None):
    """A box as one mesh object."""
    bm = bmesh.new()
    size = [b - a for a, b in zip(lo, hi)]
    mid = [(a + b) / 2 for a, b in zip(lo, hi)]
    bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation(mid) @ Matrix.Diagonal((*size, 1.0)))
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    (collection(space) if space else bpy.context.scene.collection).objects.link(ob)
    return ob


def room(name, lo, hi):
    """A space: a box split into one object per surface."""
    ob = box(name, lo, hi, name)
    select(ob)
    with over():
        bpy.ops.object.zonal_separate_faces()
    bpy.context.view_layer.update()
    out = list(bpy.data.collections[name].objects)
    select()
    return out


def normal(ob):
    """World normal of an object's first face."""
    return ob.matrix_world.to_3x3() @ ob.data.polygons[0].normal


def height(ob):
    """World height of the middle of an object."""
    return sum((ob.matrix_world @ v.co).z for v in ob.data.vertices) / len(ob.data.vertices)


def surfaces():
    """All mesh objects."""
    return [o for o in bpy.data.objects if o.type == "MESH"]


def hide_roofs(above=0.5):
    """Hide the upward facing surfaces so the rooms can be seen from above."""
    for o in surfaces():
        if normal(o).z > 0.9 and height(o) > above:
            o.hide_set(True)


# ---- recorded actions -----------------------------------------------------------------


def tidy_popover():
    """Collapse the long sections of the Viewport Shading popover once per session, so that Zonal is in sight."""
    if _PANELS.get("popover") or "bl_ext.user_default.bonsai" in bpy.context.preferences.addons:
        return
    yield from click(*SHADING_POPOVER, after=0.8)
    for y in (573, 310, 122):  # Options, Color, Lighting
        yield from click(1160, y, after=0.5)
    _PANELS["popover"] = True
    yield from settle()


def render_modes(*modes, after=1.8):
    """Viewport Shading popover: click render modes, then leave it."""
    yield from click(*SHADING_POPOVER, after=0.8)
    for mode in modes:
        yield from click(*MODES[mode], after=after)
    yield from move(760, 500)
    yield from wait(0.6)


def look(co, **kw):
    """Click a 3D point in the viewport."""
    yield from click(*project(co), **kw)


def point(co, seconds=None):
    """Glide to a 3D point in the viewport."""
    yield from move(*project(co), seconds)


def orbit(dx=-220, dy=20, seconds=1.6, start_at=(760, 500)):
    """Turn the view with the middle button."""
    yield from move(*start_at)
    yield from drag(start_at[0] + dx, start_at[1] + dy, seconds=seconds)


# ---- shared clicks --------------------------------------------------------------------


def side(pos):
    """A sidebar position in object mode: the Properties panel appears above the others once a mesh is active."""
    ob = bpy.context.view_layer.objects.active
    return pos[0], pos[1] + (32 if ob and ob.type == "MESH" else 0)


# Buttons of the Zonal sidebar with the named sub-panel open (and only that one inside its parent panel).
SPACES = ("VIEW3D_PT_zonal_modeling", "VIEW3D_PT_zonal_modeling_spaces")
SURFACE = ("VIEW3D_PT_zonal_modeling", "VIEW3D_PT_zonal_modeling_matching")
SHADING = ("VIEW3D_PT_zonal_modeling", "VIEW3D_PT_zonal_modeling_shading")
LOOSE = ("VIEW3D_PT_zonal_modeling", "VIEW3D_PT_zonal_modeling_loose")
CLEANUP = ("VIEW3D_PT_zonal_modeling", "VIEW3D_PT_zonal_modeling_cleanup")
MESH2D = ("VIEW3D_PT_zonal_mesh_tools", "VIEW3D_PT_zonal_mesh_2d")
FROM_DIAGRAM, FROM_MESH, SET_ATTRIBUTES = (1065, 278), (1200, 278), (1065, 328)
SCOPE_ALL, MATCH, INTERSECT = (1229, 217), (1064, 247), (1131, 271)
SITE_SHADING = (1064, 308)
PROJECT_ALL, TO_LOOSE = (1200, 247), (1131, 272)
REBUILD, ALIGN, ROOF_GAPS, SELF_INTERSECT = (1064, 368), (1064, 393), (1064, 419), (1064, 444)
JOIN, SHORT, HOLES = (1200, 393), (1200, 419), (1200, 444)
SHADING_POPOVER = (1290, 46)  # arrow at the right end of the viewport header
# render modes in its section Zonal, the sections above collapsed (see `tidy_popover`)
MODES = {"SURFACE_TYPE": (1226, 251), "BOUNDARY": (1368, 251), "ZONE": (1226, 302), "SPACE_TYPE": (1368, 302)}
DIAGRAM_FLOORS, DIAGRAM_OK, MESH_OK = (1178, 217), (1012, 309), (1147, 339)
ATTRIBUTES_TYPE, ATTRIBUTES_OK = (1179, 149), (1013, 328)
MENU_DELAY = 1.0


def rest(seconds=1.6):
    """Hold the result at the end of a clip."""
    move_to(S["x"], S["y"])
    yield from wait(seconds)


def browse(filename=None, confirm=None, directory=None):
    """Point the open file browser to the demo folder (not a recorded action)."""
    space = area("FILE_BROWSER").spaces.active
    space.params.directory = str(directory or ASSETS).encode() + b"\\"
    if filename:
        space.params.filename = filename
    area("FILE_BROWSER").tag_redraw()
    yield from wait(1.0)


# ---- preferences (a picture) ----------------------------------------------------------


def preferences_shot(path):
    """Picture of the Zonal preferences for docs/manual/preferences.md. Run it last: it rearranges the window.

    Cropped below the add-on's file path, which shows the user name.
    """
    prefs = bpy.context.preferences
    yield from settle()
    with over():
        if bpy.types.WM_OT_sk_screencast_keys.is_running():
            bpy.ops.wm.sk_screencast_keys("INVOKE_DEFAULT")  # the operator toggles: off
        bpy.ops.screen.area_split(direction="VERTICAL", factor=0.76)
    page = max((a for a in win().screen.areas if a.type == "VIEW_3D"), key=lambda a: a.width)
    page.ui_type = "PREFERENCES"
    prefs.view.ui_scale = 1.0
    prefs.active_section = "ADDONS"
    bpy.context.window_manager.addon_search = "Zonal"
    yield 1.0
    top = win().height - page.y - page.height
    yield from click(page.x + 245, top + 624, after=0.8)  # Sidebar Panels
    yield from move(page.x + 500, top + 500)
    yield from wheel("WHEELDOWNMOUSE", 20, 0.05)
    yield 0.5
    capture(path)
    x0, y0, x1, y1 = 172, 140, 988, 803  # the Zonal box
    img = bpy.data.images.load(str(path), check_existing=False)
    w, h = img.size
    px = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(px)
    cut = px.reshape(h, w, 4)[h - y1 : h - y0, x0:x1]
    bpy.data.images.remove(img)
    out = bpy.data.images.new("preferences", x1 - x0, y1 - y0)
    out.pixels.foreach_set(cut.ravel())
    out.filepath_raw, out.file_format = str(path), "PNG"
    out.save()
    bpy.data.images.remove(out)


# ---- get started (docs/get-started.md) ------------------------------------------------

# Record these first in a session, in order: the Add and Apply menus reopen at the entry used last.
PROPERTY_SECTIONS = tuple(f"VIEW3D_PT_zonal_properties_{s}" for s in ("space", "zone", "boundary"))
ITEM_TAB, ZONAL_TAB_BELOW_ITEM = (1298, 122), (1298, 368)  # Item exists while an object is active
SEPARATE_FACES = (1064, 295)
FIRST_PANEL, SECOND_PANEL = (1068, 110), (1068, 142)
SELECT_TOOL = (33, 123)
START_VIEW = dict(target=(0, 0, 1.5), distance=17.0, tilt=62.0, turn=30.0)


def cube_room(name, lo, hi, faces=True):
    """A room made as on the page: a cube in a collection, optionally split into its faces."""
    ob = box("Cube", lo, hi, name)
    select(ob)
    if faces:
        with over():
            bpy.ops.object.zonal_separate_faces()
        select()
    return ob


def first_room(window=False, zone=False):
    """The office of the first steps."""
    cube_room("Office", (-2.5, -2, 0), (2.5, 2, 3))
    if window:
        select(mesh("Window", [[(-1.2, -2, 1.0), (1.2, -2, 1.0), (1.2, -2, 2.2), (-1.2, -2, 2.2)]]))
        with over():
            bpy.ops.object.zonal_to_loose()
            bpy.ops.object.zonal_project_loose(scope="ALL")
        for o in list(bpy.data.collections["Zonal - Loose Geometry"].objects):
            bpy.data.objects.remove(o)
        bpy.data.collections.remove(bpy.data.collections["Zonal - Loose Geometry"])
    if zone:
        bpy.data.collections["Office"].zonal.thermalZone = "Office Zone"
    bpy.context.view_layer.update()
    collection("Office")
    select()


def wheel(kind, turns, pause=0.15):
    """Turn the mouse wheel."""
    for _ in range(turns):
        event(kind)
        yield from wait(pause)


def dimensions(x, y, z):
    """Item tab: type the dimensions."""
    yield from click(1100, 488, after=0.5)
    yield from type_text(f"{x}\t{y}\t{z}", 0.25)
    yield from wait(0.4)
    yield from key("RET", after=0.8)


@clip("01")
def start_clean():
    """Delete the default collection and open the Zonal tab."""
    fresh(sidebar=False)
    collection("Collection")
    with over():
        bpy.ops.mesh.primitive_cube_add(size=2)
        bpy.ops.object.light_add(type="POINT", location=(4, 1, 6))
        bpy.ops.object.camera_add(location=(7.4, -6.9, 5), rotation=(1.11, 0, 0.82))
    select()
    view((0, 0, 0), 18)
    area().spaces.active.show_region_ui = True
    yield from wait(0.5)
    tab("View")
    yield from wait(0.5)
    area().spaces.active.show_region_ui = False
    yield from wait(0.5)
    start("01")
    yield from wait(0.8)
    yield from click(1425, 99, button="RIGHTMOUSE", after=1.0)
    yield from click(1217, 248, after=1.2)  # Delete Hierarchy
    yield from move(660, 420)
    yield from key("N", unicode="n", after=1.0)
    yield from click(*ZONAL_TAB, after=1.0)
    yield from rest()


@clip("02")
def start_template():
    """Load the template and look into the library."""
    fresh()
    view((0, 0, 0), 18)
    yield from wait(0.6)
    start("02")
    yield from wait(0.5)
    yield from click(*DATA_TAB, after=1.0)
    yield from click(*FIRST_PANEL, after=1.0)
    yield from click(1074, 174, after=1.5)  # Default
    yield from click(1048, 240, after=1.0)  # Library
    yield from click(1182, 275, after=1.0)  # Kind
    yield from click(1160, 432, after=1.5)  # Construction Set
    yield from rest()


@clip("03")
def start_space():
    """A new collection named Office."""
    fresh(template=True)
    view((0, 0, 0), 18)
    yield from wait(0.6)
    start("03")
    yield from wait(0.6)
    yield from click(1450, 130, button="RIGHTMOUSE", after=1.0)
    yield from click(1363, 127, after=1.2)  # New Collection
    yield from double_click(1433, 99, after=0.8)
    yield from key("A", ctrl=True, after=0.4)
    yield from type_text("Office", 0.15)
    yield from wait(0.5)
    yield from key("RET", after=0.8)
    yield from click(1420, 99, after=1.0)
    yield from rest()


@clip("04")
def start_cube():
    """Add a cube, give it its size and apply the scale."""
    fresh(template=True)
    collection("Office")
    view((0, 0, 0), 18)
    yield from wait(0.6)
    start("04")
    yield from move(560, 330)
    yield from wait(0.6)
    yield from key("A", shift=True, after=1.0)
    yield from move(443, 360)  # Mesh
    yield from wait(0.7)
    yield from move(630, 362)
    yield from click(658, 382, after=1.2)  # Cube
    yield from click(*ITEM_TAB, after=0.8)
    yield from dimensions(5, 4, 3)
    yield from click(1100, 217, after=0.5)  # Location Z
    yield from type_text("1.5", 0.2)
    yield from key("RET", after=1.0)
    yield from move(640, 560)
    yield from key("HOME", after=1.8)
    yield from wheel("WHEELDOWNMOUSE", 6)
    yield from wait(0.5)
    yield from key("A", ctrl=True, after=1.0)
    yield from click(492, 568, after=1.0)  # Scale
    yield from rest()


@clip("05")
def start_separate():
    """Separate Faces."""
    fresh(SURFACE[1], template=True)
    select(cube_room("Office", (-2.5, -2, 0), (2.5, 2, 3), faces=False))
    view(**START_VIEW)
    yield from wait(0.6)
    _PANELS["tab"] = "Item"
    start("05")
    yield from wait(0.6)
    yield from click(*ZONAL_TAB_BELOW_ITEM, after=0.8)
    yield from click(*SECOND_PANEL, after=1.0)  # Modeling
    yield from click(*side(SEPARATE_FACES), after=2.0)
    for co in ((1.0, -2, 1.5), (0.5, 0, 3), (2.5, 0.3, 1.2)):
        yield from look(co, after=1.0)
    yield from rest()


@clip("06")
def start_window():
    """Draw a window with the Draw Rectangle tool."""
    fresh(*SURFACE, template=True)
    first_room()
    view(**START_VIEW)
    tab()
    yield from wait(0.6)
    start("06")
    yield from move(430, 640)
    yield from drag(540, 640, seconds=1.4, after=0.6)
    yield from wheel("WHEELUPMOUSE", 3, 0.2)
    yield from wait(0.5)
    yield from draw_rectangle_tool()
    a, b = project((-1.2, -2, 1.0)), project((1.2, -2, 2.2))
    yield from click(*a, after=0.8)
    yield from move(*b, 1.2)
    yield from wait(0.6)
    yield from click(*b, after=1.5)
    yield from rest()


@clip("07")
def start_properties():
    """Thermal zone and construction set of the space."""
    fresh(*SURFACE, *PROPERTY_SECTIONS, template=True)
    first_room(window=True)
    view((0, 0, 1.5), 14, 72, 14)
    tab()
    with over():
        bpy.ops.wm.tool_set_by_id(name="zonal.draw_rectangle")
    yield from wait(0.6)
    start("07")
    yield from wait(0.4)
    yield from click(*SELECT_TOOL, after=0.8)
    yield from look((-1.8, -2, 2.4), after=1.0)
    yield from click(*SECOND_PANEL, after=0.6)  # close Modeling
    yield from click(*FIRST_PANEL, after=1.0)  # open Properties
    yield from click(1232, 410, after=1.2)  # add a thermal zone
    yield from click(1340, 375, after=0.5)
    yield from key("A", ctrl=True, after=0.3)
    yield from type_text("Office Zone", 0.12)
    yield from key("RET", after=0.8)
    yield from click(1179, 409, after=1.5)  # OK
    yield from click(1140, 505, after=1.0)  # Construction Set
    yield from type_text("CZ4", 0.2)
    yield from key("DOWN_ARROW", after=0.6)
    yield from key("RET", after=1.0)
    yield from rest()


@clip("08")
def start_colours():
    """The render modes in the Viewport Shading popover."""
    fresh(template=True)
    first_room(window=True, zone=True)
    view((0, 0, 1.5), 15, 65, 20)
    tab()
    yield from wait(0.6)
    start("08")
    yield from wait(0.4)
    yield from move(640, 700)
    yield from key("A", alt=True, after=0.8)
    yield from render_modes("SURFACE_TYPE", "BOUNDARY", "ZONE", "SURFACE_TYPE", after=2.0)
    yield from rest()


@clip("09")
def start_second_space():
    """A second room and the shared wall."""
    fresh(*SURFACE, template=True)
    first_room(window=True, zone=True)
    view((0, 1.5, 1.5), 19, 62, 30)
    colors("SURFACE_TYPE")
    tab()
    yield from wait(0.6)
    start("09")
    yield from wait(0.4)
    yield from move(1450, 110)
    yield from wheel("WHEELUPMOUSE", 8, 0.12)  # to the top of the Outliner
    yield from click(1420, 75, button="RIGHTMOUSE", after=1.0)  # Scene Collection
    yield from click(1318, 72, after=0.8)  # New Collection, its name is edited at once
    yield from move(1400, 90)  # the text field takes keys only after a redraw
    yield from wait(1.0)
    yield from key("A", ctrl=True, after=0.3)
    yield from type_text("Corridor", 0.1)
    yield from key("RET", after=0.8)
    yield from move(560, 330)
    yield from key("A", shift=True, after=0.8)
    yield from move(630, 332)
    yield from click(658, 352, after=1.0)  # Mesh > Cube, where the menu was left
    yield from click(*ITEM_TAB, after=0.6)
    yield from dimensions(5, 2, 3)
    yield from click(1100, 193, after=0.4)  # Location Y, then Z
    yield from type_text("3\t1.5", 0.2)
    yield from key("RET", after=0.8)
    yield from move(640, 640)
    yield from key("A", ctrl=True, after=0.8)
    yield from click(492, 568, after=1.0)
    yield from click(*ZONAL_TAB_BELOW_ITEM, after=0.8)
    yield from click(*side(SEPARATE_FACES), after=1.5)
    yield from click(*side(SCOPE_ALL), after=0.6)
    yield from click(*side(MATCH), after=1.8)
    yield from render_modes("BOUNDARY")
    yield from move(330, 700)
    yield from key("H", unicode="h", after=1.0)
    yield from drag(930, 700, seconds=2.0, after=1.5)
    yield from key("H", alt=True, after=1.0)
    yield from drag(440, 700, seconds=1.6, after=1.0)
    yield from rest()


@clip("10")
def start_export():
    """Export from the Scene tab of the Properties editor."""
    fresh(*SURFACE, template=True)
    (ASSETS / "two-rooms.osm").unlink(missing_ok=True)
    first_room(window=True, zone=True)
    cube_room("Corridor", (-2.5, 2, 0), (2.5, 4, 3))
    with over():
        bpy.ops.object.zonal_match_surfaces(mode="MATCH", scope="ALL")
    select(bpy.data.collections["Office"].objects[0])
    view((0, 1.5, 1.5), 19, 62, 30)
    colors("BOUNDARY")
    tab()
    yield from wait(0.6)
    start("10")
    yield from wait(0.5)
    yield from click(1333, 352, after=1.0)  # Scene
    yield from export("two-rooms.osm")
    yield from rest()


# ---- from zero or a picture -----------------------------------------------------------

# The plan of scripts/docs/docs_workflow_assets.py, centred on the origin like the picture: rooms as (x0, y0, x1, y1).
ROOMS = [(-5, -3.5, 1, 0), (-5, 0, 1, 3.5), (1, -3.5, 5, 3.5)]
TOP = dict(target=(0, 0, 0), distance=21.0, tilt=0.0, turn=0.0, ortho=True)
HOUSE = dict(target=(0, 0, 1), distance=24.0, tilt=52.0, turn=32.0)
ZONAL_TAB, DATA_TAB = (1298, 316), (1298, 390)


def picture():
    """The floor plan picture as a reference image, to scale."""
    ob = bpy.data.objects.new("floor-plan", None)
    ob.empty_display_type = "IMAGE"
    ob.data = bpy.data.images.load(str(ASSETS / "floor-plan.png"), check_existing=True)
    ob.empty_display_size = 12.0
    ob.location = (0, 0, -0.01)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def plan_faces():
    """The three rooms of the plan as faces of one mesh."""
    a = [(-5, -3.5), (1, -3.5), (1, 0), (-5, 0)]
    b = [(-5, 0), (1, 0), (1, 3.5), (-5, 3.5)]
    c = [(1, -3.5), (5, -3.5), (5, 3.5), (1, 3.5), (1, 0)]
    return mesh("Plan", [[(x, y, 0) for x, y in f] for f in (a, b, c)])


def building():
    """The extruded plan: three spaces."""
    ob = plan_faces()
    select(ob)
    with over():
        bpy.ops.object.zonal_spaces_from_diagram(num_floors=1, floor_height=3.0)
    for o in list(bpy.data.objects):
        if o.name == "Plan":
            bpy.data.objects.remove(o)
    bpy.context.view_layer.update()
    select()


def add(x, y, search):
    """Shift+A over (x, y), type the entry's name and confirm (menu positions depend on what was used last)."""
    yield from move(x, y)
    yield from key("A", unicode="A", shift=True, after=MENU_DELAY)
    yield from type_text(search, 0.15)
    yield from wait(0.8)
    yield from key("RET", after=1.0)


def knife(*points):
    """Cut along plan points with the Knife tool."""
    yield from key("K", unicode="k", after=0.5)
    for x, y in points:
        yield from look((x, y, 0), after=0.4)
    yield from key("RET", after=1.0)


def draw_rectangle_tool():
    """Pick Draw Rectangle from the toolbar's flyout."""
    yield from move(33, 475)
    yield from wait(0.2)
    S["button"] = "LEFTMOUSE"
    event("LEFTMOUSE", "PRESS")
    yield 1.0  # the flyout opens after a hold
    yield from wait(0.5)
    yield from move(162, 785, 0.7)
    event("LEFTMOUSE", "RELEASE")
    S["button"] = None
    yield from wait(0.8)


def rectangle(a, b):
    """Two clicks of the Draw Rectangle tool."""
    yield from look(a, after=0.4)
    yield from point(b, 0.9)
    yield from wait(0.3)
    yield from look(b, after=1.0)


@clip("zero-1")
def zero_start():
    """Delete the default scene, open the Zonal tab and load the template."""
    fresh("VIEW3D_PT_zonal_library", sidebar=False)
    collection("Collection")
    with over():
        bpy.ops.mesh.primitive_cube_add(size=2)
        bpy.ops.object.light_add(type="POINT", location=(4, 1, 6))
        bpy.ops.object.camera_add(location=(7.4, -6.9, 5), rotation=(1.11, 0, 0.82))
    select()
    view((0, 0, 0), 18)
    area().spaces.active.show_region_ui = True
    yield from wait(0.5)
    tab("View")  # clicking the tab that is already active would close the sidebar
    yield from wait(0.5)
    area().spaces.active.show_region_ui = False
    yield from wait(0.5)
    start("zero-1")
    yield from wait(0.8)
    yield from move(640, 430)
    yield from key("A", unicode="a", after=1.0)
    yield from key("X", unicode="x", after=MENU_DELAY)
    yield from key("RET", after=1.2)
    yield from key("N", unicode="n", after=1.0)
    yield from click(*DATA_TAB, after=0.8)
    yield from click(1074, 174, after=1.5)  # Default
    yield from rest()


@clip("zero-2")
def zero_picture():
    """Top view, add the reference image and scale it."""
    fresh(sidebar=False)
    view((0, 0, 0), 22, 55, 30)
    yield from wait(0.5)
    start("zero-2")
    yield from move(640, 430)
    yield from key("NUMPAD_7", after=1.0)
    yield from add(640, 430, "reference")
    yield from browse()
    yield from double_click(350, 120, after=1.5)
    yield from move(900, 430)
    yield from key("S", unicode="s", after=0.6)
    yield from type_text("2.4", 0.35)
    yield from key("RET", after=1.2)
    yield from rest()


@clip("zero-3")
def zero_draw():
    """Draw the outline as a plane and cut it into rooms with the Knife."""
    fresh(sidebar=False)
    picture().hide_select = True
    view(**TOP)
    yield from wait(0.5)
    start("zero-3")
    yield from add(640, 430, "plane")
    for axis, factor in (("X", "5"), ("Y", "3.5")):  # the 2 x 2 m plane to the 10 x 7 m outline
        yield from key("S", unicode="s", after=0.4)
        yield from key(axis, unicode=axis.lower(), after=0.4)
        yield from type_text(factor, 0.25)
        yield from key("RET", after=0.8)
    yield from key("TAB", after=1.0)
    yield from key("Z", alt=True, after=1.0)  # X-ray: see the picture through the face
    yield from knife((1, -3.5), (1, 3.5))
    yield from knife((-5, 0), (1, 0))
    yield from rest()


@clip("zero-4")
def zero_spaces():
    """Extrude the room faces into spaces."""
    fresh(*SPACES)
    ob = plan_faces()
    select(ob)
    view(**TOP)
    tab()
    yield from wait(0.6)
    start("zero-4")
    yield from wait(0.5)
    yield from click(*side(FROM_DIAGRAM), after=1.5)
    yield from click(*DIAGRAM_OK, after=1.8)  # OK in the dialog
    yield from orbit(-170, -110, start_at=(700, 560))
    yield from rest()


@clip("zero-5")
def zero_windows():
    """Draw windows and a door with the Draw Rectangle tool."""
    fresh(*LOOSE)
    building()
    view((0, -1, 1.2), 19, 72, 24)
    tab()
    colors("SURFACE_TYPE")
    yield from wait(0.6)
    start("zero-5")
    yield from draw_rectangle_tool()
    yield from rectangle((-4.2, -3.5, 0.9), (-2.4, -3.5, 2.3))
    yield from rectangle((-0.9, -3.5, 2.1), (0.2, -3.5, 0.04))  # start on the wall, end at its foot
    yield from rectangle((2.0, -3.5, 0.9), (4.0, -3.5, 2.3))
    yield from rest()


@clip("zero-6")
def zero_shading():
    """Model a neighbour and set it as site shading."""
    fresh(*SHADING)
    building()
    view((0, -3, 1), 32, 55, 30)
    tab()
    colors("SURFACE_TYPE")
    yield from wait(0.6)
    start("zero-6")
    yield from add(400, 560, "cube")
    yield from key("S", unicode="s", after=0.4)
    yield from type_text("2.5", 0.25)
    yield from key("RET", after=0.8)
    for axis, distance in (("Y", "-10"), ("Z", "2.5")):
        yield from key("G", unicode="g", after=0.4)
        yield from key(axis, unicode=axis.lower(), after=0.4)
        yield from type_text(distance, 0.25)
        yield from key("RET", after=0.8)
    yield from click(*side(SITE_SHADING), after=1.8)
    yield from rest()


@clip("zero-7")
def zero_export():
    """Match the walls, check the boundary conditions and export."""
    fresh(*SURFACE)
    (ASSETS / "house.osm").unlink(missing_ok=True)
    building()
    view(**HOUSE)
    tab()
    yield from wait(0.6)
    start("zero-7")
    yield from click(*side(SCOPE_ALL))
    yield from click(*side(MATCH), after=1.8)
    yield from render_modes("BOUNDARY")
    yield from orbit()
    yield from click(1470, 715, after=1.2)  # Scene ‣ Zonal ‣ Export .osm
    yield from browse(filename="house.osm")
    yield from wait(0.6)
    yield from click(1353, 850, after=2.0)
    yield from rest()


# ---- from a 2D drawing ----------------------------------------------------------------

FILE_MENU, IMPORT = (48, 15), (88, 386)
IMPORT_OBJ, IMPORT_GBXML, IMPORT_DXF = (383, 457), (408, 769), (380, 817)
# edit mode, with the Properties panel above
L_TRIM, CENTER_EDGE, MAKE_FACES, EXTEND_EDGES = (1200, 272), (1144, 297), (1144, 321), (1144, 345)
DRAWING = dict(target=(5, 3.5, 0), distance=21.0, tilt=0.0, turn=0.0, ortho=True)  # the DXF starts at (0, 0)


def import_file(item, filename):
    """File > Import > ..., pick the demo file and confirm."""
    yield from click(*FILE_MENU, after=0.8)
    yield from move(*IMPORT)
    yield from wait(0.8)
    yield from move(300, 386)  # into the submenu without crossing other entries
    yield from click(*item, after=1.0)
    yield from browse()
    yield from click(350, 120, after=0.6)
    yield from click(1353, 850, after=2.0)  # the confirm button


def drawing(*open_ids, centre=False, faces=False):
    """The imported DXF as a mesh in edit mode, optionally already cleaned."""
    fresh(*open_ids)
    with over():
        bpy.ops.import_scene.dxf(directory=str(ASSETS) + "\\", files=[{"name": "floor-plan.dxf"}])
    ob = bpy.data.objects[0]
    select(ob)
    with over():
        bpy.ops.object.convert(target="MESH")
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_mode(type="EDGE")
        bpy.ops.mesh.select_all(action="SELECT")
        if centre or faces:
            bpy.ops.mesh.zonal_center_edges(max_distance=0.35, delete_originals=True)
        bpy.ops.ed.undo_push(message="Drawing")  # F9 repeats a command from the last undo step
    view(**DRAWING)
    tab()


@clip("drawing-1")
def drawing_import():
    """Import the DXF and convert the curve to a mesh."""
    fresh(sidebar=False)
    view(**DRAWING)
    yield from wait(0.5)
    start("drawing-1")
    yield from import_file(IMPORT_DXF, "floor-plan.dxf")
    yield from move(640, 430)
    yield from key("A", unicode="a", after=1.0)
    yield from key("F3", after=1.0)  # search: Object > Convert > Mesh
    yield from type_text("mesh", 0.2)
    yield from wait(1.2)
    yield from key("RET", after=1.5)
    yield from rest()


# the rooms of the plan in the DXF's coordinates, after cleaning
CAD_ROOMS = [
    [(0, 0), (6, 0), (6, 3.5), (0, 3.5)],
    [(0, 3.5), (6, 3.5), (6, 7), (0, 7)],
    [(6, 0), (10, 0), (10, 7), (6, 7), (6, 3.5)],
]


def cad_building(floors=1):
    """The spaces extruded from the cleaned drawing."""
    ob = mesh("Plan", [[(x, y, 0) for x, y in f] for f in CAD_ROOMS])
    select(ob)
    with over():
        bpy.ops.object.zonal_spaces_from_diagram(num_floors=floors, floor_height=3.0)
    for o in list(bpy.data.objects):
        if o.name == "Plan":
            bpy.data.objects.remove(o)
    bpy.context.view_layer.update()
    select()


def export(name):
    """Scene > Zonal > Export .osm into the demo folder."""
    yield from click(1470, 715, after=1.2)
    yield from browse(filename=name)
    yield from wait(0.6)
    yield from click(1353, 850, after=2.0)


@clip("drawing-2")
def drawing_centre():
    """One centre line per wall."""
    drawing(*MESH2D)
    yield from wait(0.6)
    start("drawing-2")
    yield from wait(0.8)
    yield from click(*CENTER_EDGE, after=1.2)
    yield from move(700, 420)
    yield from key("F9", after=1.0)
    yield from click(953, 500, after=0.4)  # Max Distance
    yield from type_text("0.35\n", 0.25)
    yield from wait(0.8)
    yield from click(857, 552, after=1.5)  # Delete Originals
    yield from move(640, 260)
    yield from rest()


@clip("drawing-3")
def drawing_faces():
    """Close the corners with L-Trim and fill the rooms."""
    drawing(*MESH2D, centre=True)
    with over():
        bpy.ops.mesh.select_all(action="DESELECT")
    yield from wait(0.6)
    start("drawing-3")
    yield from move(640, 430)
    yield from key("A", unicode="a", after=0.8)
    yield from click(*EXTEND_EDGES, after=1.5)  # the inner walls reach the outer ones
    yield from move(640, 620)
    yield from key("A", alt=True, after=0.8)
    corners = [((3, 0), (0, 2)), ((8, 0), (10, 2)), ((8, 7), (10, 5)), ((3, 7), (0, 5))]
    for a, b in corners:
        yield from look((*a, 0), after=0.3)
        yield from look((*b, 0), after=0.3, shift=True)
        yield from click(*L_TRIM, after=0.8)
    yield from move(640, 430)
    yield from key("A", unicode="a", after=0.8)
    yield from click(*MAKE_FACES, after=1.5)
    yield from key("THREE", unicode="3", after=1.0)  # face select mode shows the rooms
    yield from rest()


@clip("drawing-4")
def drawing_extrude():
    """Extrude the rooms into two storeys of spaces."""
    fresh(*SPACES)
    ob = mesh("Plan", [[(x, y, 0) for x, y in f] for f in CAD_ROOMS])
    select(ob)
    view(**DRAWING)
    tab()
    yield from wait(0.6)
    start("drawing-4")
    yield from wait(0.5)
    yield from click(*side(FROM_DIAGRAM), after=1.5)
    yield from click(*DIAGRAM_FLOORS, after=0.5)  # Number of Floors
    yield from type_text("2\n", 0.3)
    yield from wait(0.8)
    yield from click(*DIAGRAM_OK, after=1.8)
    yield from orbit(-170, -110, start_at=(700, 560))
    yield from rest()


@clip("drawing-5")
def drawing_match():
    """Intersect and match the whole model."""
    fresh(*SURFACE)
    cad_building(2)
    hide_roofs(above=5)
    view((5, 3.5, 3), 29, 58, 32)
    tab()
    yield from wait(0.6)
    start("drawing-5")
    yield from click(*side(SCOPE_ALL))
    yield from click(*side(INTERSECT), after=1.5)
    yield from click(*side(MATCH), after=1.8)
    yield from render_modes("BOUNDARY")
    yield from orbit()
    yield from rest()


@clip("drawing-6")
def drawing_windows():
    """Project the window rectangles of the drawing onto the walls."""
    fresh(*LOOSE)
    cad_building()
    rects = []
    for x0, x1, z0, z1 in ((1.0, 2.6, 0.9, 2.3), (3.4, 4.6, 0.0, 2.1), (7.0, 9.0, 0.9, 2.3)):
        frame_points = [(x0, -1.2, z0), (x1, -1.2, z0), (x1, -1.2, z1), (x0, -1.2, z1)]
        rects.append(mesh("Window", [[(x, 0.0, z) for x, _, z in frame_points]]))
    select(*rects)
    view((5, 1, 1.3), 20, 72, 22)
    tab()
    colors("SURFACE_TYPE")
    yield from wait(0.6)
    start("drawing-6")
    yield from wait(1.0)
    yield from click(*side(TO_LOOSE), after=1.5)
    yield from click(*side(PROJECT_ALL), after=1.8)
    yield from move(640, 300)
    yield from key("A", alt=True, after=1.0)
    yield from rest()


@clip("drawing-7")
def drawing_attributes():
    """Set the space attributes and export."""
    fresh(*SPACES, template=True)
    (ASSETS / "drawing.osm").unlink(missing_ok=True)
    cad_building()
    with over():
        bpy.ops.object.zonal_match_surfaces(mode="MATCH", scope="ALL")
    hide_roofs()
    select()
    view((5, 3.5, 0.5), 22, 45, 20)
    tab()
    yield from wait(0.6)
    start("drawing-7")
    yield from move(640, 430)
    yield from key("A", unicode="a", after=0.8)
    yield from click(*side(SET_ATTRIBUTES), after=1.2)
    yield from click(*ATTRIBUTES_TYPE, after=0.8)  # Space Type
    yield from type_text("ClosedOffice", 0.15)
    yield from wait(0.6)
    yield from key("DOWN_ARROW", after=0.6)
    yield from key("RET", after=0.8)
    yield from click(*ATTRIBUTES_OK, after=1.5)  # OK
    colors("SPACE_TYPE")
    yield from wait(1.5)
    yield from export("drawing.osm")
    yield from rest()


# ---- from a 3D model ------------------------------------------------------------------


def demo_gbxml(name, build):
    """Write the scene of `build` as gbXML into the demo folder (not a recorded action)."""
    fresh()
    build()
    with over():
        bpy.ops.export_scene.openstudio_gbxml(filepath=str(ASSETS / name))


def offices():
    """Three rooms that share walls, with windows: what a good gbXML file holds."""
    for name, x0, x1 in (("Office", 0, 5), ("Meeting", 5, 9), ("Archive", 9, 12)):
        room(name, (x0, 0, 0), (x1, 4, 3))
    for x0, x1 in ((1.2, 3.8), (6.0, 8.0), (9.8, 11.2)):
        ob = mesh("Window", [[(x0, 0, 0.9), (x1, 0, 0.9), (x1, 0, 2.3), (x0, 0, 2.3)]])
        select(ob)
        with over():
            bpy.ops.object.zonal_to_loose()
    with over():
        bpy.ops.object.zonal_project_loose(scope="ALL")
        bpy.ops.object.zonal_match_surfaces(mode="MATCH", scope="ALL")
    for o in list(bpy.data.collections["Zonal - Loose Geometry"].objects):
        bpy.data.objects.remove(o)


BLOCK = dict(target=(6, 2, 1), distance=27.0, tilt=58.0, turn=30.0)


@clip("model-1")
def model_gbxml():
    """Import a gbXML file."""
    demo_gbxml("offices.xml", offices)
    (ASSETS / "gaps.xml").unlink(missing_ok=True)  # written again by its clip; the first file is picked
    fresh(sidebar=False)
    view(**BLOCK)
    yield from wait(0.5)
    start("model-1")
    yield from import_file(IMPORT_GBXML, "offices.xml")
    yield from orbit()
    yield from rest()


@clip("model-2")
def model_check():
    """Check the imported model with the Rendering modes."""
    demo_gbxml("offices.xml", offices)
    fresh()
    with over():
        bpy.ops.import_scene.openstudio_gbxml(filepath=str(ASSETS / "offices.xml"))
    select()
    view(**BLOCK)
    tab()
    yield from wait(0.6)
    start("model-2")
    yield from wait(0.8)
    yield from render_modes("SURFACE_TYPE", "BOUNDARY", "ZONE")
    yield from orbit()
    yield from rest()


@clip("model-3")
def model_obj():
    """Import a plain mesh and apply its transforms."""
    fresh(sidebar=False)
    view((4.5, 2, 0), 24, 55, 30)
    yield from wait(0.5)
    start("model-3")
    yield from import_file(IMPORT_OBJ, "building.obj")
    yield from move(640, 430)
    yield from key("A", unicode="a", after=1.0)
    yield from key("A", ctrl=True, after=MENU_DELAY)
    yield from type_text("all", 0.2)
    yield from wait(1.0)
    yield from key("RET", after=1.5)
    yield from rest()


@clip("model-4")
def model_spaces():
    """One space per enclosed volume of the mesh."""
    fresh(*SPACES)
    with over():
        bpy.ops.wm.obj_import(filepath=str(ASSETS / "building.obj"))
    ob = bpy.context.view_layer.objects.active
    select(ob)
    view((4.5, 2, 1), 22, 55, 30)
    tab()
    yield from wait(0.6)
    start("model-4")
    yield from wait(0.5)
    yield from click(*side(FROM_MESH), after=1.8)
    yield from click(*MESH_OK, after=1.8)  # OK in the dialog
    colors("SURFACE_TYPE")
    yield from wait(1.0)
    yield from orbit()
    yield from rest()


# ---- cleanup --------------------------------------------------------------------------


def plan(outline):
    """A floor polygon."""
    return [(x, y, 0.0) for x, y in outline]


def walls(outline, top=3.0):
    """The walls standing on a counter-clockwise outline."""
    return [[(*a, 0.0), (*b, 0.0), (*b, top), (*a, top)] for a, b in zip(outline, outline[1:] + outline[:1])]


def open_room(outline):
    """A room without ceiling, so the inside shows: floor and walls in one mesh."""
    return mesh("Room", [plan(outline)[::-1], *walls(outline)])


def tidy(name, shown, button, result=None):
    """A clip of one Cleanup command: look, select everything, press the button, look again."""
    tab()
    yield from wait(0.6)
    start(name)
    yield from wait(1.5)
    yield from move(640, 430)
    yield from key("A", unicode="a", after=1.0)
    yield from click(*side(button), after=1.5)
    if result:
        result()
    yield from move(640, 620)
    yield from key("A", alt=True, after=1.0)
    yield from orbit(-200, -10, start_at=(760, 620))
    yield from rest(2.0)


def shown_without_roofs(mode):
    """Colour the surfaces and take the roofs off."""
    bpy.context.view_layer.update()
    hide_roofs()
    colors(mode)


def imported_rooms(name, build):
    """Rooms as they arrive from a gbXML file, roofs hidden."""
    demo_gbxml(name, build)
    fresh(*CLEANUP)
    with over():
        bpy.ops.import_scene.openstudio_gbxml(filepath=str(ASSETS / name))
    select()


def gap_rooms():
    """Two rooms with 30 cm of wall thickness left open between them."""
    room("Office", (0, 0, 0), (5, 4, 3))
    room("Corridor", (5.35, 0, 0), (9, 4, 3))


def offset_rooms():
    """Two rooms with a gap and walls that do not line up."""
    room("Office", (0, 0, 0), (5, 4, 3))
    room("Meeting", (5.35, 0.3, 0), (9, 4, 3))


@clip("gaps-1")
def gaps_rebuild():
    """Rebuild Rooms closes the gaps of an imported model."""
    imported_rooms("gaps.xml", gap_rooms)
    shown_without_roofs("BOUNDARY")
    view((4.5, 2, 0.5), 17, 40, 20)
    yield from tidy("gaps-1", "BOUNDARY", REBUILD, lambda: shown_without_roofs("BOUNDARY"))


@clip("gaps-2")
def gaps_align():
    """Align Walls moves offset walls onto one line."""
    fresh(*CLEANUP)
    offset_rooms()
    shown_without_roofs("BOUNDARY")
    view((4.5, 2, 0.5), 17, 25, 0)
    yield from tidy("gaps-2", "BOUNDARY", ALIGN, lambda: shown_without_roofs("BOUNDARY"))


@clip("roofs-1")
def roofs_short():
    """A roof that stops short of two walls."""
    fresh(*CLEANUP)
    roof = next(o for o in room("Office", (0, 0, 0), (6, 5, 3)) if normal(o).z > 0.9)
    for v in roof.data.vertices:
        co = roof.matrix_world @ v.co
        co.x, co.y = min(co.x, 5.6), min(co.y, 4.65)
        v.co = roof.matrix_world.inverted() @ co
    colors("SURFACE_TYPE")
    view((3, 2.5, 2), 16, 30, 20)
    yield from tidy("roofs-1", "SURFACE_TYPE", ROOF_GAPS)


@clip("roofs-2")
def roofs_strip():
    """A strip left open between two roof pieces."""
    fresh(*CLEANUP)
    west = next(o for o in room("Office", (0, 0, 0), (6, 5, 3)) if normal(o).z > 0.9)
    east = west.copy()
    east.data = west.data.copy()
    bpy.data.collections["Office"].objects.link(east)
    bpy.context.view_layer.update()
    for ob, limit in ((west, lambda x: min(x, 2.8)), (east, lambda x: max(x, 3.2))):
        inverse = ob.matrix_world.inverted()
        for v in ob.data.vertices:
            co = ob.matrix_world @ v.co
            co.x = limit(co.x)
            v.co = inverse @ co
    colors("SURFACE_TYPE")
    view((3, 2.5, 2), 16, 30, 20)
    yield from tidy("roofs-2", "SURFACE_TYPE", ROOF_GAPS)


@clip("details-1")
def details_holes():
    """A column standing in a room."""
    fresh(*CLEANUP)
    out = [(0, 0), (6, 0), (6, 5), (0, 5)]
    hole = [(2.7, 2.2), (3.3, 2.2), (3.3, 2.8), (2.7, 2.8)]
    floor = [plan([out[i], out[(i + 1) % 4], hole[(i + 1) % 4], hole[i]]) for i in range(4)]
    mesh("Room", [*floor, *walls(out), *walls(hole[::-1])])
    view((3, 2.5, 0.5), 16, 40, 25)
    yield from tidy("details-1", "OFF", HOLES)


@clip("details-2")
def details_segments():
    """A notch around a column in a wall."""
    fresh(*CLEANUP)
    open_room([(0, 0), (6, 0), (6, 5), (3.6, 5), (3.6, 4.82), (2.8, 4.82), (2.8, 5), (0, 5)])
    view((3, 2.5, 0.5), 16, 25, 0)
    yield from tidy("details-2", "OFF", SHORT)


@clip("details-3")
def details_crossing():
    """Walls that cross each other."""
    fresh(*CLEANUP)
    open_room([(0, 0), (6, 0), (6, 4), (3.6, 4), (2.4, 5.2), (3.6, 5.2), (2.4, 4), (0, 4)])
    view((3, 2.6, 0.8), 18, 35, 15)
    yield from tidy("details-3", "OFF", SELF_INTERSECT)


@clip("mesh-1")
def mesh_join():
    """Triangulated faces become one face per wall."""
    fresh(*CLEANUP)
    with over():
        bpy.ops.wm.obj_import(filepath=str(ASSETS / "triangulated.obj"))
    ob = bpy.context.view_layer.objects.active
    select(ob)
    with over():
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    view((3, 2.5, 1), 19, 55, 30)
    tab()
    yield from wait(0.6)
    start("mesh-1")
    yield from move(640, 430)
    yield from key("TAB", after=2.0)  # show the triangles
    yield from key("TAB", after=0.8)
    yield from click(*side(JOIN), after=1.5)
    yield from move(640, 430)
    yield from key("TAB", after=2.0)
    yield from orbit()
    yield from rest()


@clip("mesh-2")
def mesh_spaces():
    """The cleaned mesh becomes a space."""
    fresh(*SPACES)
    with over():
        bpy.ops.wm.obj_import(filepath=str(ASSETS / "triangulated.obj"))
    ob = bpy.context.view_layer.objects.active
    select(ob)
    with over():
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
        bpy.ops.object.zonal_join_coplanar()
    view((3, 2.5, 1), 19, 55, 30)
    tab()
    yield from wait(0.6)
    start("mesh-2")
    yield from wait(0.8)
    yield from click(*side(FROM_MESH), after=1.8)
    yield from click(*MESH_OK, after=1.8)
    colors("SURFACE_TYPE")
    yield from wait(1.0)
    yield from orbit()
    yield from rest()


# ---- from IFC (Bonsai enabled) --------------------------------------------------------

SCRIPTS = (
    "VIEW3D_PT_zonal_script_tools",
    "VIEW3D_PT_zonal_scripts",
    "VIEW3D_PT_zonal_scripts_run",
    "VIEW3D_PT_zonal_scripts_variables",
    "VIEW3D_PT_zonal_scripts_io",
)
CATEGORY, SCRIPT, IFC_FIELD = (1199, 271), (1199, 295), (1175, 319)
# script: (its entry in the open Script list, height of Run below its variables)
PICK = {
    "Check Report": (322, 433),
    "Constructions": (348, 362),
    "Space Boundaries": (426, 601),
    "Spaces": (452, 601),
    "Spaces from Building Elements": (478, 693),  # after scrolling down
    "Storeys, Zones and Site": (504, 530),
    "Windows and Doors": (556, 577),
}
IFC_FILE = ASSETS / "AC20-Institute-Var-2.ifc"  # KIT, Institute for Automation and Applied Informatics
INSTITUTE = dict(target=(21, 8, 3.5), distance=54.0, tilt=62.0, turn=30.0)


def ifc_scene(script="Check Report"):
    """The Scripts panel set to the IFC folder and the demo file."""
    fresh(*SCRIPTS)
    settings = bpy.context.scene.zonal_scripts
    settings.category = "IFC"
    settings.script = script
    settings.ifc_path = str(IFC_FILE)
    view(**INSTITUTE)
    tab()


def run_script(name, after=2.0, choose=True, scroll=False):
    """Choose a script in the list and press Run."""
    entry, run = PICK[name]
    if choose:
        yield from click(*SCRIPT, after=1.0)
        yield from click(1184, entry, after=1.0)
    if scroll:
        yield from move(1100, 600)
        yield from wheel("WHEELDOWNMOUSE", 12, 0.07)
        yield from wait(0.5)
    yield from click(1150, run, after=after)


@clip("ifc-1")
def ifc_file():
    """Pick the IFC folder and name the file."""
    ifc_scene()
    settings = bpy.context.scene.zonal_scripts
    settings.ifc_path = ""
    settings.category = "Reports"
    yield from wait(0.6)
    start("ifc-1")
    yield from wait(0.8)
    yield from click(*CATEGORY, after=1.0)
    yield from key("I", unicode="i", after=1.2)
    yield from click(*IFC_FIELD, after=0.6)
    yield from type_text(str(IFC_FILE) + "\n", 0.05)
    yield from rest()


@clip("ifc-2")
def ifc_report():
    """Run Check Report."""
    ifc_scene()
    yield from wait(0.6)
    start("ifc-2")
    yield from wait(0.8)
    yield from run_script("Check Report", after=3.0, choose=False)
    yield from rest()


@clip("ifc-3")
def ifc_constructions():
    """Run Constructions."""
    ifc_scene()
    yield from wait(0.6)
    start("ifc-3")
    yield from run_script("Constructions", after=3.0)
    yield from rest()


@clip("ifc-4")
def ifc_boundaries():
    """Build the geometry from the space boundaries."""
    ifc_scene()
    yield from wait(0.6)
    start("ifc-4")
    yield from run_script("Space Boundaries", after=2.5)
    colors("SURFACE_TYPE")
    yield from wait(1.0)
    yield from orbit(150, 0)  # the window is in the south wall
    yield from rest()


@clip("ifc-5")
def ifc_spaces():
    """Spaces, then stories and zones, then windows."""
    ifc_scene()
    yield from wait(0.6)
    start("ifc-5")
    yield from run_script("Spaces", after=2.0)
    yield from run_script("Storeys, Zones and Site", after=2.0)
    yield from run_script("Windows and Doors", after=2.0)
    colors("SURFACE_TYPE")
    yield from wait(1.0)
    yield from orbit(150, 0)  # the window is in the south wall
    yield from rest()


@clip("ifc-6")
def ifc_elements():
    """Find the rooms from walls and slabs."""
    ifc_scene()
    yield from wait(0.6)
    start("ifc-6")
    yield from run_script("Spaces from Building Elements", after=3.0, scroll=True)
    colors("SURFACE_TYPE")
    yield from wait(1.0)
    yield from orbit(150, 0)  # the window is in the south wall
    yield from rest()


# ---- HVAC systems ---------------------------------------------------------------------

# Each `hvac-*` clip needs a Blender of its own: Blender 5.3 crashes when `panels` registers the panels again after an
# area was closed. They can be recorded at the same time, each with its own work directory.
HVAC = "VIEW3D_PT_zonal_hvac"
HVAC_TREE = "ZonalHvacTree"
HVAC_ROOMS = ("Office 1", "Office 2", "Hall")


def nodes_area():
    """The HVAC editor."""
    return next((a for a in win().screen.areas if a.ui_type == HVAC_TREE), None)


def over_nodes():
    """Context override for the HVAC editor."""
    a = nodes_area()
    main = next(r for r in a.regions if r.type == "WINDOW")
    return bpy.context.temp_override(window=win(), screen=win().screen, area=a, region=main)


def hvac_tree():
    """The exported tree."""
    return bpy.context.scene.zonal.hvac_tree


def node(kind):
    """The first node of a type."""
    return next(n for n in hvac_tree().nodes if getattr(n, "hvac_type", "") == kind)


def put(kind, x, y):
    """A node of a start scene."""
    n = hvac_tree().nodes.new("ZonalHvac" + kind)
    n.location, n.select = (x, y), False
    return n


def connect(a, output, b, socket):
    """A link of a start scene."""
    hvac_tree().links.new(b.socket(socket), a.socket(output, output=True))


def hvac_scene(*ids, share=None, graph=None, zoned=True):
    """The house with named rooms; `share`: part of the height for the HVAC editor, `graph`: middle and width it shows."""
    fresh(*ids, sidebar=bool(ids), template=True)
    building()
    for i, name in enumerate(HVAC_ROOMS, 1):
        col = bpy.data.collections[f"Story 1 Space {i}"]
        for ob in col.objects:
            ob.name = ob.name.replace(col.name, name)
        col.name = name
    view(**HOUSE)
    if zoned:
        with over():
            bpy.ops.scene.zonal_zone_per_space()
        select(*surfaces())
        with over():
            bpy.ops.object.zonal_zone_add("EXEC_DEFAULT", key="heatingSetpoint", name="Heating Setpoint")
        select()
    tab()
    if share is None:
        return
    with over():
        bpy.ops.scene.zonal_hvac_new()
    view3d, before = area(), set(win().screen.areas)
    with over():
        bpy.ops.screen.area_split(direction="HORIZONTAL", factor=share)
    yield from wait(0.3)
    new = next(a for a in win().screen.areas if a not in before)
    min((new, view3d), key=lambda a: a.y).ui_type = HVAC_TREE
    yield from wait(0.3)
    space = nodes_area().spaces.active
    space.node_tree, space.show_region_ui, space.show_region_toolbar = hvac_tree(), False, False
    yield from wait(0.4)
    if graph:
        yield from show_graph(*graph)


def show_graph(x, y, width):
    """Zoom the HVAC editor: centre and width of what it shows, in the units of the graph."""
    tree = hvac_tree()
    marks = [tree.nodes.new("NodeReroute") for _ in range(2)]
    for n in tree.nodes:
        n.select = n in marks
    for sign, mark in zip((-1, 1), marks):  # view_selected leaves a wide margin
        mark.location = (x + sign * width * 0.45, y)
    yield from wait(0.4)
    for _ in range(2):
        with over_nodes():
            bpy.ops.node.view_selected()
        yield from wait(0.5)
    for mark in marks:
        tree.nodes.remove(mark)


def at(x, y):
    """Screenshot coordinates of a place in the graph."""
    main = next(r for r in nodes_area().regions if r.type == "WINDOW")
    unit = bpy.context.preferences.system.ui_scale
    px, py = main.view2d.view_to_region(x * unit, y * unit, clip=False)
    return main.x + px, win().height - main.y - py


def socket_at(n, key, output=False, plug=False):
    """Where a socket of a drawn node is, or the button beside it: outputs are at the top, inputs at the bottom."""
    shown = [s.identifier for s in (n.outputs if output else n.inputs) if not s.hide]
    i = shown.index(key)
    x, y = n.location_absolute
    if output:
        return at(x + n.width, y - 29 - 21.5 * i)
    bottom = y - n.dimensions.y / bpy.context.preferences.system.ui_scale
    return at(x + (n.width - 23 if plug else 0), bottom + 18 + 21.5 * (len(shown) - 1 - i))


def link(a, output, b, socket):
    """Drag a link from an output to an input."""
    yield from move(*socket_at(a, output, output=True))
    yield from wait(0.3)
    yield from drag(*socket_at(b, socket), button="LEFTMOUSE", seconds=1.0, after=0.8)


def plug(n, key):
    """Click the button that adds the usual partner of an input."""
    yield from click(*socket_at(n, key, plug=True), after=1.2)


def add_node(x, y, search):
    """Shift+A in the HVAC editor: type the name, confirm, and put the node down with its corner there."""
    yield from add(*at(x, y), search)
    px, py = at(*hvac_tree().nodes.active.location)  # near the edges Blender shifts it
    tx, ty = at(x, y)
    yield from move(S["x"] + tx - px, S["y"] + ty - py, 0.3)
    yield from click(after=0.8)


def supply_side():
    """Pump, boiler and setpoint of the heating loop, linked."""
    loop = put("PlantLoop", 0, 0)
    loop.SizingPlant.designLoopExitTemperature = 60.0
    chain = [
        put("PumpVariableSpeed", -1080, 0),
        put("BoilerHotWater", -720, 0),
        put("SetpointManagerScheduled", -360, 0),
    ]
    for a, b in pairwise(chain):
        connect(a, "water", b, "water")
    connect(chain[-1], "water", loop, "supply")


def demand_side(zones=()):
    """Radiators for the zones."""
    unit, coil = put("ZoneHVACBaseboardConvectiveWater", 0, -250), put("CoilHeatingWaterBaseboard", -360, -250)
    rooms = put("ThermalZones", -360, -420)
    connect(coil, "part", unit, "heatingCoil")
    connect(coil, "water", node("PlantLoop"), "demand")
    connect(rooms, "zones", unit, "zones")
    for name in zones:
        rooms.zones.add().name = name


def radiators(zones=HVAC_ROOMS):
    """The whole system of the page."""
    supply_side()
    demand_side(zones)


HVAC_NEW, HVAC_READY, HVAC_OPEN = (1170, 237), (1131, 265), (1131, 299)
ARRANGE, CHECK_SYSTEM, RESULTS_BROWSE = (1142, 417), (1142, 446), (1231, 519)
NODE_TAB_ZONAL = (1298, 480)
WHOLE_GRAPH = (-390, -240, 1500)
WEATHER = "USA_CO_Golden-NREL.724666_TMY3.epw"  # with its .ddy in ASSETS, from the EnergyPlus weather files
CONFIRM = (1353, 850)  # of the file browser


@clip("hvac-1")
def hvac_zones():
    """One zone per room, and a heating setpoint for all."""
    inspector = ("VIEW3D_PT_zonal_inspector", "VIEW3D_PT_zonal_inspector_props")
    zone = ("VIEW3D_PT_zonal_properties", "VIEW3D_PT_zonal_properties_zone")
    yield from hvac_scene(*zone, *SPACES, *inspector, zoned=False)
    bpy.context.scene.zonal_inspector.picker = "TYPE"
    bpy.context.scene.zonal_inspector.type = "ScheduleConstant"
    select(bpy.data.objects["Office 1 Roof"])
    yield from wait(0.5)
    start("hvac-1")
    yield from wait(0.5)
    yield from move(500, 600)
    yield from key("A", unicode="a", after=1.0)
    yield from click(1205, 686, after=1.5)  # Zone per Space
    yield from click(1230, 356, after=1.2)  # new Heating Setpoint
    yield from key("RET", after=1.2)
    yield from click(1048, 467, after=1.0)  # close Modeling: the Inspector moves up
    yield from click(1010, 588, after=0.8)  # choose the schedule
    yield from type_text("heating setpoint", 0.12)
    yield from wait(0.6)
    yield from key("RET", after=1.0)
    yield from double_click(1190, 717)
    yield from key("A", ctrl=True, after=0.2)
    yield from type_text("20", 0.2)
    yield from key("RET", after=1.0)
    yield from rest()


@clip("hvac-2")
def hvac_new():
    """An empty tree in the editor."""
    yield from hvac_scene(HVAC)
    yield from wait(0.5)
    start("hvac-2")
    yield from wait(0.5)
    yield from click(*HVAC_NEW, after=1.2)
    yield from click(*HVAC_OPEN, after=1.8)
    yield from move(520, 640)
    yield from rest()


@clip("hvac-3")
def hvac_supply():
    """The chain of the supply side, from the loop backwards."""
    yield from hvac_scene(share=0.72, graph=WHOLE_GRAPH)
    start("hvac-3")
    yield from wait(0.5)
    yield from add_node(0, 0, "plant loop")
    loop = node("PlantLoop")
    x, y = loop.location
    yield from double_click(*at(x + 130, y - 97))
    yield from key("A", ctrl=True, after=0.2)
    yield from type_text("60", 0.2)
    yield from key("RET", after=0.8)
    previous, socket = loop, "supply"
    for x, search, kind in (
        (-360, "setpoint, scheduled", "SetpointManagerScheduled"),
        (-720, "boiler", "BoilerHotWater"),
        (-1080, "pump, variable", "PumpVariableSpeed"),
    ):
        yield from add_node(x, 0, search)
        new = node(kind)
        yield from link(new, "water", previous, socket)
        previous, socket = new, "water"
    yield from key("HOME", after=1.2)
    yield from rest()


@clip("hvac-4")
def hvac_demand():
    """Radiators with the plug buttons."""
    yield from hvac_scene(share=0.72, graph=WHOLE_GRAPH)
    supply_side()
    yield from wait(0.5)
    start("hvac-4")
    yield from wait(0.5)
    yield from add_node(0, -250, "baseboard, water")
    unit = node("ZoneHVACBaseboardConvectiveWater")
    yield from plug(unit, "heatingCoil")
    yield from link(node("CoilHeatingWaterBaseboard"), "water", node("PlantLoop"), "demand")
    yield from plug(unit, "zones")
    yield from rest()


@clip("hvac-5")
def hvac_grab():
    """Take the zones from the 3D view."""
    yield from hvac_scene(share=0.6, graph=(-190, -390, 1000))
    radiators(())
    view((0, 0, 1), 20, 50, 32)
    yield from wait(0.5)
    start("hvac-5")
    yield from wait(0.5)
    yield from move(560, 220)
    yield from key("A", unicode="a", after=1.2)
    x, y = node("ThermalZones").location
    yield from click(*at(x + 85, y - 84), after=1.8)
    yield from rest()


@clip("hvac-6")
def hvac_check():
    """Arrange the nodes and check the system."""
    yield from hvac_scene(share=0.72, graph=(-300, -240, 1700))
    radiators()
    node("BoilerHotWater").location.y -= 180
    node("ThermalZones").location = (-900, -330)
    yield from wait(0.5)
    start("hvac-6")
    yield from move(500, 600)
    yield from key("N", unicode="n", after=1.0)
    yield from click(*NODE_TAB_ZONAL, after=1.0)
    yield from click(*ARRANGE, after=1.2)
    yield from move(500, 700)
    yield from key("HOME", after=1.5)
    yield from click(*CHECK_SYSTEM, after=1.5)
    yield from click(1120, 482, after=1.5)  # the first problem
    yield from rest()


@clip("hvac-7")
def hvac_export():
    """Weather file with its design days, then the export."""
    (ASSETS / "hvac.osm").unlink(missing_ok=True)
    yield from hvac_scene("VIEW3D_PT_zonal_inspector", "VIEW3D_PT_zonal_inspector_props")
    bpy.context.scene.zonal_inspector.type = "WeatherFile"
    with over():
        bpy.ops.scene.zonal_hvac_new()
    radiators()
    set_heating(20.0)
    yield from wait(0.6)
    start("hvac-7")
    yield from wait(0.5)
    yield from click(1256, 449, after=1.2)
    yield from browse(filename=WEATHER)
    yield from wait(0.6)
    yield from click(*CONFIRM, after=2.0)
    yield from click(1470, 715, after=1.2)  # Scene ‣ Zonal ‣ Export .osm
    yield from browse(filename="hvac.osm")
    yield from wait(0.6)
    yield from click(*CONFIRM, after=2.5)
    yield from rest()


def set_heating(value):
    """Value of the setpoint `hvac_scene` makes."""
    next(s for s in bpy.context.scene.zonal.schedule_constant if s.name == "Heating Setpoint").scheduleValue = value


@clip("hvac-8")
def hvac_results():
    """Results on the nodes. `hvac-7` exports the model; simulate it in between (see the top of this file)."""
    yield from hvac_scene(share=0.76)
    radiators()
    for kind in ("ZoneHVACBaseboardConvectiveWater", "CoilHeatingWaterBaseboard", "ThermalZones"):
        node(kind).location.y -= 130  # the results make the nodes higher
    node("ThermalZones").location.y -= 50
    nodes_area().spaces.active.show_region_ui = True
    yield from wait(0.6)
    side_bar = next(r for r in nodes_area().regions if r.type == "UI")
    side_bar.active_panel_category = "Zonal"
    yield from show_graph(-390, -330, 1500)
    bpy.context.scene.zonal_export.filepath = str(ASSETS / "hvac.osm")
    yield from wait(0.6)
    start("hvac-8")
    yield from wait(0.5)
    yield from click(*RESULTS_BROWSE, after=1.2)
    yield from browse(filename="eplusout.sql", directory=ASSETS / "hvac" / "run")
    yield from wait(0.6)
    yield from click(*CONFIRM, after=2.5)
    x, y = node("BoilerHotWater").location
    yield from click(*at(x + 120, y - 10), after=2.0)
    yield from rest()


@clip("hvac-9")
def hvac_ready_made():
    """A ready-made system for all rooms."""
    yield from hvac_scene(HVAC)
    yield from wait(0.5)
    start("hvac-9")
    yield from move(500, 500)
    yield from key("A", unicode="a", after=1.0)
    yield from click(*HVAC_READY, after=1.2)
    yield from key("RET", after=2.0)
    yield from click(*HVAC_OPEN, after=1.8)
    yield from move(500, 660)
    yield from key("SPACE", ctrl=True, after=1.2)
    yield from key("N", unicode="n", after=0.8)
    yield from key("HOME", after=1.5)
    yield from rest()
