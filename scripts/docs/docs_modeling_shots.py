"""Screenshots of every modeling tool for docs/manual/modeling/, each with a small example model.

The whole 3D viewport is captured as the user sees it (header, toolbar, overlays, Zonal sidebar) into
docs/img/modeling/<name>.webp. Starts a *GUI* Blender, which quits when done. Draw Rectangle and Info Tool are
driven with simulated mouse events. Set BLENDER_USER_RESOURCES to an empty scratch directory so the real profile
is never touched (and TEMP too, to keep Blender's quit.blend). rebuild_example needs ZONAL_GBXML, the
`ARCH_ASHRAE Headquarters r16_detached.xml` of the gbXML sample files:

    BLENDER_USER_RESOURCES=<empty dir> blender --factory-startup --enable-event-simulate \
        --window-geometry 0 0 1700 1000 <any.blend> --python scripts/docs/docs_modeling_shots.py [-- name ...]

Opening a .blend file skips the splash screen. Names after `--` limit the run to those shot groups.
"""

import math
import os
import sys
import tempfile
import traceback
from pathlib import Path

import bmesh
import bpy
from bpy_extras import view3d_utils
from mathutils import Euler, Matrix, Vector

if not os.environ.get("BLENDER_USER_RESOURCES"):
    raise SystemExit("Set BLENDER_USER_RESOURCES to an empty scratch directory")

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs" / "img" / "modeling"
sys.path.insert(0, str(ROOT / "src"))
sys.path.append(str(ROOT / ".venv" / "Lib" / "site-packages"))  # openstudio bindings (same CPython ABI)

ONLY = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
PANELS: list = []  # the add-on's sidebar panels, in registration order
CLONES: list = []
_register_class = bpy.utils.register_class


def _record(cls):
    """Register a class and remember the 3D viewport panels."""
    _register_class(cls)
    if not issubclass(cls, bpy.types.Panel) or cls.bl_space_type != "VIEW_3D":
        return
    if getattr(cls, "bl_category", "") in ("Zonal", "Zonal Data"):
        PANELS.append(cls)


bpy.utils.register_class = _record
import zonal

zonal.register()
bpy.utils.register_class = _register_class


class UI:
    """The window and 3D viewport the shots are taken from."""

    def __init__(self):
        self.win = bpy.context.window_manager.windows[0]
        self.n = 0

    @property
    def area(self):
        return next(a for a in self.win.screen.areas if a.type == "VIEW_3D")

    @property
    def region(self):
        return next(r for r in self.area.regions if r.type == "WINDOW")

    @property
    def space(self):
        return self.area.spaces.active

    def ov(self):
        return bpy.context.temp_override(window=self.win, screen=self.win.screen, area=self.area, region=self.region)

    def panels(self, *open_ids):
        """Show the add-on's sidebar with only the named panels expanded (fresh clones forget the old state).

        They appear in the tab that shows the first of them, also those that no tab shows by default (Rendering).
        """
        shown = [c for c in PANELS if c.tab_key and c.bl_idname.removesuffix("_data") in open_ids and c.in_tab()]
        tab = shown[0].bl_category if shown else "Zonal"
        for c in reversed(CLONES or PANELS):
            bpy.utils.unregister_class(c)
        CLONES.clear()
        self.n += 1
        for c in PANELS:
            options = set(getattr(c, "bl_options", set())) - {"DEFAULT_CLOSED"}
            wanted = c.bl_idname.removesuffix("_data") in open_ids
            if not wanted:
                options.add("DEFAULT_CLOSED")
            attrs = {"bl_idname": f"{c.bl_idname}_{self.n}", "bl_options": options}
            if getattr(c, "bl_parent_id", ""):
                attrs["bl_parent_id"] = f"{c.bl_parent_id}_{self.n}"
            if wanted and c.bl_category == tab:
                attrs["in_tab"] = classmethod(lambda cls: True)
            clone = type(f"{c.__name__}_{self.n}", (c,), attrs)
            bpy.utils.register_class(clone)
            CLONES.append(clone)
        self.area.tag_redraw()
        bar = next(r for r in self.area.regions if r.type == "UI")
        try:
            bar.active_panel_category = tab
        except Exception:  # the category exists only after the first redraw
            pass

    def view(self, target, distance, tilt=58, turn=35):
        r3d = self.space.region_3d
        r3d.view_perspective = "PERSP"
        r3d.view_location = target
        r3d.view_distance = distance
        r3d.view_rotation = Euler((math.radians(tilt), 0, math.radians(turn)), "XYZ").to_quaternion()

    def colors(self, mode):
        """Apply a Rendering panel mode, or "OFF" for Blender's own colours."""
        with self.ov():
            bpy.ops.view3d.zonal_render_mode(mode="OFF")
            if mode != "OFF":
                bpy.ops.view3d.zonal_render_mode(mode=mode)
        self.space.shading.color_type = "MATERIAL" if mode == "OFF" else "OBJECT"

    def tool(self, name):
        with self.ov():
            bpy.ops.wm.tool_set_by_id(name=name)

    def pixel(self, point):
        """Window coordinates of a world point."""
        region = self.region
        p = view3d_utils.location_3d_to_region_2d(region, self.space.region_3d, Vector(point))
        return int(region.x + p.x), int(region.y + p.y)

    def mouse(self, point, click=False):
        """Move the mouse over a world point, optionally clicking there (yields between the events)."""
        x, y = self.pixel(point)
        self.win.event_simulate(type="MOUSEMOVE", value="NOTHING", x=x, y=y)
        yield 0.4
        if click:
            for value in ("PRESS", "RELEASE"):
                self.win.event_simulate(type="LEFTMOUSE", value=value, x=x, y=y)
                yield 0.4

    def shot(self, name):
        for _ in range(4):  # the sidebar icons load over several redraws
            self.area.tag_redraw()
            yield 0.4
        tmp = Path(tempfile.mkdtemp(prefix="zonal_model_")) / f"{name}.png"
        with self.ov():
            res = bpy.ops.screen.screenshot_area(filepath=str(tmp))
        if "FINISHED" not in res:
            raise RuntimeError(f"{name}: screenshot failed")
        img = bpy.data.images.load(str(tmp))
        img.pixels[0]  # loads the file: save() needs the data
        img.filepath_raw = str(OUT / f"{name}.webp")
        img.file_format = "WEBP"
        img.save()
        bpy.data.images.remove(img)
        print("saved", name)


# ---- example models -------------------------------------------------------------------


def clear():
    """Empty scene."""
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob)
    for col in list(bpy.data.collections):
        bpy.data.collections.remove(col)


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


def face(name, points, space=None):
    """A one-face mesh object."""
    me = bpy.data.meshes.new(name)
    me.from_pydata(points, [], [list(range(len(points)))])
    me.update()
    ob = bpy.data.objects.new(name, me)
    (collection(space) if space else bpy.context.scene.collection).objects.link(ob)
    return ob


def box_mesh(bm, lo, hi):
    """Add a box from corner `lo` to corner `hi` to a bmesh."""
    size = [b - a for a, b in zip(lo, hi)]
    mid = [(a + b) / 2 for a, b in zip(lo, hi)]
    bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation(mid) @ Matrix.Diagonal((*size, 1.0)))


def box(name, lo, hi, space=None):
    """A box as one mesh object."""
    bm = bmesh.new()
    box_mesh(bm, lo, hi)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    (collection(space) if space else bpy.context.scene.collection).objects.link(ob)
    return ob


def room(name, lo, hi):
    """A space: a box split into one object per surface. Returns {"south": ob, ..., "floor": ob, "roof": ob}."""
    ob = box(name, lo, hi, name)
    select(ob)
    bpy.ops.object.zonal_separate_faces()
    out = {}
    for o in bpy.data.collections[name].objects:
        n = o.data.polygons[0].normal
        key = {(0, -1, 0): "south", (0, 1, 0): "north", (1, 0, 0): "east", (-1, 0, 0): "west", (0, 0, 1): "roof"}
        out[key.get(tuple(round(c) for c in n), "floor")] = o
    select()
    return out


def window(x0, x1, z0, z1, y=0.0, name="Rectangle"):
    """A loose rectangle on a south wall."""
    ob = face(name, [(x0, y, z0), (x1, y, z0), (x1, y, z1), (x0, y, z1)])
    select(ob)
    bpy.ops.object.zonal_to_loose()
    ob.show_in_front = True
    return ob


def two_rooms():
    """Two offset rooms sharing part of a wall, roofs hidden to see inside."""
    a = room("Office", (0, 0, 0), (5, 4, 3))
    b = room("Corridor", (5, 2, 0), (9, 6, 3))
    for r in (a, b):
        r["roof"].hide_set(True)
    return a, b


# ---- shots ----------------------------------------------------------------------------

MODELING = "VIEW3D_PT_zonal_modeling"
MATCHING = "VIEW3D_PT_zonal_modeling_matching"
LOOSE = "VIEW3D_PT_zonal_modeling_loose"
SPACES = "VIEW3D_PT_zonal_modeling_spaces"
SHADING = "VIEW3D_PT_zonal_modeling_shading"
DAYLIGHT = "VIEW3D_PT_zonal_modeling_daylighting"


def draw_rectangle(ui):
    room("Office", (0, 0, 0), (5, 4, 3))
    ui.panels(MODELING)
    ui.colors("SURFACE_TYPE")
    ui.view((2.5, 1.5, 1.3), 13, tilt=70, turn=28)
    ui.tool("zonal.draw_rectangle")
    yield 1.0
    yield from ui.mouse((1.2, 0, 0.9), click=True)
    yield from ui.mouse((3.6, 0, 2.3))
    yield from ui.shot("draw-rectangle-1")
    yield from ui.mouse((3.6, 0, 2.3), click=True)
    yield 0.5
    select()
    yield from ui.shot("draw-rectangle-2")
    ui.tool("builtin.select_box")


def info_tool(ui):
    room("Office", (0, 0, 0), (5, 4, 3))
    window(1.2, 3.6, 0.9, 2.3)
    bpy.ops.object.zonal_project_loose(scope="ALL")
    for ob in list(bpy.data.collections["Zonal - Loose Geometry"].objects):
        bpy.data.objects.remove(ob)
    select()
    ui.panels(MODELING)
    ui.colors("SURFACE_TYPE")
    ui.view((2.5, 1.5, 1.3), 13, tilt=70, turn=28)
    yield 1.0
    with ui.ov():
        bpy.ops.view3d.zonal_info_tool("INVOKE_DEFAULT")
    yield 0.4
    yield from ui.mouse((2.4, 0, 1.6))
    yield from ui.shot("info-tool")
    ui.win.event_simulate(type="ESC", value="PRESS")
    yield 0.4


def separate_faces(ui):
    cube = box("Office", (0, 0, 0), (5, 4, 3), "Office")
    select(cube)
    ui.panels(MODELING, MATCHING)
    ui.colors("SURFACE_TYPE")
    ui.view((2.5, 2, 1.2), 15)
    yield from ui.shot("separate-faces-1")
    bpy.ops.object.zonal_separate_faces()
    wall = next(o for o in bpy.data.objects if o.data.polygons[0].normal.y < -0.9)
    ui.colors("SURFACE_TYPE")
    select(wall)
    yield from ui.shot("separate-faces-2")


def match(ui):
    a, _b = two_rooms()
    select(a["east"])
    ui.panels(MODELING, MATCHING)
    bpy.context.scene.zonal_match_scope = "ALL"
    ui.colors("BOUNDARY")
    ui.view((4.5, 3, 0.8), 17, tilt=42, turn=-50)
    yield from ui.shot("match-1")
    bpy.ops.object.zonal_match_surfaces(mode="MATCH", scope="ALL")
    for o in bpy.data.objects:  # pieces split off a hidden roof stay hidden
        if o.data.polygons[0].normal.z > 0.9 and o.data.vertices[0].co.z + o.location.z > 1:
            o.hide_set(True)
    ui.colors("BOUNDARY")
    select(a["east"])
    yield from ui.shot("match-2")


def intersect(ui):
    a, _b = two_rooms()
    select(a["east"])
    ui.panels(MODELING, MATCHING)
    bpy.context.scene.zonal_match_scope = "ALL"
    ui.colors("SURFACE_TYPE")
    ui.view((4.5, 3, 0.8), 17, tilt=42, turn=-50)
    yield from ui.shot("intersect-1")
    bpy.ops.object.zonal_match_surfaces(mode="INTERSECT", scope="ALL")
    ui.colors("SURFACE_TYPE")
    select(a["east"])
    yield from ui.shot("intersect-2")


def project(ui):
    room("Office", (0, 0, 0), (6, 4, 3))
    loose = [window(0.6, 2.2, 0.9, 2.3), window(2.8, 3.8, 0.0, 2.1), window(4.4, 5.5, 0.9, 2.3)]
    select(*loose)
    ui.panels(MODELING, LOOSE)
    ui.colors("SURFACE_TYPE")
    ui.view((3, 1.5, 1.3), 14, tilt=70, turn=25)
    yield from ui.shot("project-1")
    bpy.ops.object.zonal_project_loose(scope="ALL", surface_type="AUTO")
    for ob in loose:
        ob.hide_set(True)
    ui.colors("SURFACE_TYPE")
    select()
    yield from ui.shot("project-2")


def spaces_diagram(ui):
    plan = [
        face(f"Plan {i}", [(x0, y0, 0), (x1, y0, 0), (x1, y1, 0), (x0, y1, 0)])
        for i, (x0, y0, x1, y1) in enumerate(((0, 0, 5, 4), (5, 0, 9, 4), (0, 4, 9, 6)), 1)
    ]
    select(*plan)
    ui.panels(MODELING, SPACES)
    ui.colors("OFF")
    ui.view((4.5, 3, 1), 21, tilt=48, turn=30)
    yield from ui.shot("spaces-diagram-1")
    bpy.ops.object.zonal_spaces_from_diagram(num_floors=2, floor_height=3.0)
    top = [o for o in bpy.data.objects if o.data.polygons[0].normal.z > 0.9 and _height(o) > 5]
    for o in top:
        o.hide_set(True)
    select(next(o for o in bpy.data.objects if o not in top))  # keeps the panel's buttons enabled
    ui.colors("SURFACE_TYPE")
    yield from ui.shot("spaces-diagram-2")


def _height(ob):
    """World height of an object's first vertex."""
    return (ob.matrix_world @ ob.data.vertices[0].co).z


def spaces_mesh(ui):
    bm = bmesh.new()
    box_mesh(bm, (0, 0, 0), (5, 4, 3))
    box_mesh(bm, (5, 0, 0), (9, 3, 3))
    me = bpy.data.meshes.new("Building")
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new("Building", me)
    bpy.context.scene.collection.objects.link(ob)
    select(ob)
    ui.panels(MODELING, SPACES)
    ui.colors("OFF")
    ui.view((4.5, 2, 1), 17, tilt=48, turn=30)
    yield from ui.shot("spaces-mesh-1")
    bpy.ops.object.zonal_spaces_from_mesh()
    bpy.context.view_layer.update()
    for o in bpy.data.objects:
        if o.data.polygons[0].normal.z > 0.9 and _height(o) > 2:
            o.hide_set(True)
    select(next(o for o in bpy.data.objects if not o.hide_get()))
    ui.colors("SURFACE_TYPE")
    yield from ui.shot("spaces-mesh-2")


def _three_rooms():
    rooms = [room(n, (x, 0, 0), (x + 4, 4, 3)) for n, x in (("Office", 0), ("Meeting", 4.5), ("Storage", 9))]
    for r in rooms:
        r["roof"].hide_set(True)
    return rooms


def attributes(ui):
    bpy.ops.scene.zonal_load_template("EXEC_DEFAULT", use_default=True)
    office, meeting, _storage = _three_rooms()
    types = [t.name for t in bpy.context.scene.zonal.space_type]
    ui.panels(MODELING, SPACES)
    select(office["floor"], meeting["floor"])
    ui.colors("SPACE_TYPE")
    ui.view((6.5, 2, 0.5), 21, tilt=45, turn=20)
    yield from ui.shot("attributes-1")
    name = next((t for t in types if "office" in t.lower()), types[0] if types else "Office")
    bpy.ops.object.zonal_set_space_attributes(space_type=name)
    ui.colors("SPACE_TYPE")
    yield from ui.shot("attributes-2")


def zone_per_space(ui):
    rooms = _three_rooms()
    ui.panels(MODELING, SPACES)
    select(*(r["floor"] for r in rooms))
    ui.colors("ZONE")
    ui.view((6.5, 2, 0.5), 21, tilt=45, turn=20)
    yield from ui.shot("zone-per-space-1")
    with ui.ov():
        bpy.ops.scene.zonal_zone_per_space()
    ui.colors("ZONE")
    yield from ui.shot("zone-per-space-2")


def shading(ui):
    room("Office", (0, 0, 0), (5, 4, 3))
    overhang = face("Overhang", [(0, -1.2, 2.6), (5, -1.2, 2.6), (5, 0, 2.6), (0, 0, 2.6)])
    tree = box("Neighbour", (7.5, -2, 0), (9.5, 2, 4.5))
    select(overhang)
    ui.panels(MODELING, SHADING)
    ui.colors("SURFACE_TYPE")
    ui.view((4, 0.5, 1.5), 20, tilt=62, turn=25)
    select(overhang, tree)
    yield from ui.shot("shading-1")
    select(overhang)
    bpy.ops.object.zonal_set_shading(group="BuildingShading")
    select(tree)
    bpy.ops.object.zonal_set_shading(group="SiteShading")
    select(overhang, tree)
    ui.colors("SURFACE_TYPE")
    yield from ui.shot("shading-2")


def partition(ui):
    r = room("Office", (0, 0, 0), (6, 4, 3))
    r["roof"].hide_set(True)
    screen = face("Screen", [(3, 0.8, 0), (3, 3.2, 0), (3, 3.2, 1.8), (3, 0.8, 1.8)], "Office")
    select(screen)
    ui.panels(MODELING, SHADING)
    ui.colors("SURFACE_TYPE")
    ui.view((3, 2, 0.8), 14, tilt=45, turn=35)
    yield from ui.shot("partition-1")
    bpy.ops.object.zonal_set_partition()
    ui.colors("SURFACE_TYPE")
    yield from ui.shot("partition-2")


def daylighting(ui):
    r = room("Office", (0, 0, 0), (6, 5, 3))
    r["roof"].hide_set(True)
    select(r["floor"])
    ui.panels(MODELING, DAYLIGHT)
    ui.colors("SURFACE_TYPE")
    ui.view((3, 2.5, 0.5), 16, tilt=42, turn=30)
    yield from ui.shot("daylighting-1")
    for kind in ("IlluminanceMap", "DaylightingControl", "GlareSensor"):
        select(r["floor"])
        bpy.ops.scene.zonal_add_daylighting(kind=kind)
    for o in bpy.data.objects:  # the control and the sensor are both added in the middle
        if o.type == "EMPTY" and o.zonal_kind == "GlareSensor":
            o.location.x += 1.5
    select(r["floor"])
    yield from ui.shot("daylighting-2")


# ---- cleanup --------------------------------------------------------------------------

CLEANUP = "VIEW3D_PT_zonal_modeling_cleanup"
MESH = "VIEW3D_PT_zonal_mesh_tools"
MESH_CLEANUP = "VIEW3D_PT_zonal_mesh_cleanup"


def mesh(name, polygons):
    """One mesh object from world polygons; equal points become one vertex."""
    points: dict = {}
    faces = [[points.setdefault(tuple(p), len(points)) for p in poly] for poly in polygons]
    me = bpy.data.meshes.new(name)
    me.from_pydata(list(points), [], faces)
    me.update()
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def plan(outline, z=0.0):
    """A floor polygon."""
    return [(x, y, z) for x, y in outline]


def walls(outline, height=3.0):
    """The walls standing on a counter-clockwise outline."""
    return [[(*a, 0.0), (*b, 0.0), (*b, height), (*a, height)] for a, b in zip(outline, outline[1:] + outline[:1])]


def room_mesh(outline):
    """A room without ceiling (so the inside shows): floor and walls."""
    return mesh("Room", [plan(outline)[::-1], *walls(outline)])


def column_room(x0, y0, x1, y1):
    """A 6 x 5 m room with a column from (x0, y0) to (x1, y1): floor around the hole, walls and column walls."""
    out = [(0, 0), (6, 0), (6, 5), (0, 5)]
    hole = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    floor = [plan([out[i], out[(i + 1) % 4], hole[(i + 1) % 4], hole[i]]) for i in range(4)]
    return mesh("Room", [*floor, *walls(out), *walls(hole[::-1])])


def cleanup_shots(ui, name, ob, operator, *, view, shading="SOLID", **options):
    """Edit-mode before / after shots of one cleanup command on the whole mesh."""
    select(ob)
    ui.panels(MESH, MESH_CLEANUP)
    ui.colors("OFF")
    ui.space.shading.type = shading
    ui.view(*view[:2], tilt=view[2], turn=view[3])
    with ui.ov():
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_mode(type="VERT")
        bpy.ops.mesh.select_all(action="DESELECT")
    yield from ui.shot(f"{name}-1")
    with ui.ov():
        getattr(bpy.ops.object, operator)(**options)
        bpy.ops.mesh.select_all(action="DESELECT")
    yield from ui.shot(f"{name}-2")
    with ui.ov():
        bpy.ops.object.mode_set(mode="OBJECT")
    ui.space.shading.type = "SOLID"
    bpy.data.objects.remove(ob)
    bpy.context.view_layer.update()


ROOM_VIEW = ((3, 2.5, 0.5), 15, 40, 25)
PLAN_VIEW = ((3, 2.5, 0), 13, 0, 0)


def cleanup_holes(ui):
    yield from cleanup_shots(ui, "holes-column", column_room(2.7, 2.2, 3.3, 2.8), "zonal_remove_holes", view=ROOM_VIEW)
    out = [(0, 0), (6, 0), (6, 5), (0, 5)]
    hole = [(4, 3.4), (5, 3.4), (5, 4.2), (4, 4.2)]
    ring = [plan([out[i], out[(i + 1) % 4], hole[(i + 1) % 4], hole[i]]) for i in range(4)]
    yield from cleanup_shots(ui, "holes-plan", mesh("Plan", ring), "zonal_remove_holes", view=PLAN_VIEW)


def cleanup_join(ui):
    tris = []
    out = [(0, 0), (3, 0), (6, 0), (6, 5), (3, 5), (0, 5)]
    for quad in (plan([out[0], out[1], out[4], out[5]])[::-1], plan([out[1], out[2], out[3], out[4]])[::-1]):
        tris += [[quad[0], quad[1], quad[2]], [quad[0], quad[2], quad[3]]]
    for a, b, c, d in walls(out):
        tris += [[a, b, c], [a, c, d]]
    yield from cleanup_shots(ui, "join-triangles", mesh("Room", tris), "zonal_join_coplanar", view=ROOM_VIEW)
    outline = [(0, 0), (1.5, 0), (3, 0), (4.5, 0), (6, 0), (6, 2.5), (6, 5), (2, 5), (0, 5), (0, 1.5)]
    yield from cleanup_shots(ui, "join-vertices", mesh("Plan", [plan(outline)]), "zonal_join_coplanar", view=PLAN_VIEW)


def cleanup_intersections(ui):
    # the outline crosses itself and leaves a small loop on the north side
    crossed = [(0, 0), (6, 0), (6, 4), (3.6, 4), (2.4, 5.2), (3.6, 5.2), (2.4, 4), (0, 4)]
    yield from cleanup_shots(
        ui,
        "intersections-plan",
        mesh("Plan", [plan(crossed)]),
        "zonal_remove_self_intersections",
        view=((3, 2.6, 0), 13, 0, 0),
        shading="WIREFRAME",  # Blender fills a crossed face with black triangles
    )
    yield from cleanup_shots(
        ui,
        "intersections-room",
        room_mesh(crossed),
        "zonal_remove_self_intersections",
        view=((3, 2.6, 0.8), 17, 35, 15),
    )


def cleanup_segments(ui):
    cases = {
        # a notch around a column standing in a wall
        "segments-notch": [(0, 0), (6, 0), (6, 5), (3.6, 5), (3.6, 4.82), (2.8, 4.82), (2.8, 5), (0, 5)],
        # a small step between two parallel walls
        "segments-step": [(0, 0), (6, 0), (6, 5), (3, 5), (3, 4.82), (0, 4.82)],
        # a cut-off corner
        "segments-corner": [(0, 0), (6, 0), (6, 4.87), (5.87, 5), (0, 5)],
        # a narrow slot
        "segments-slot": [(0, 0), (6, 0), (6, 5), (3.1, 5), (3.1, 3), (2.92, 3), (2.92, 5), (0, 5)],
    }
    for name, outline in cases.items():
        view = (3, 2.5, 0.5), 15, 22, 0
        if name == "segments-corner":  # close up: the segment is only 0.18 m long
            view = (5.3, 4.5, 3), 6, 15, 0
        yield from cleanup_shots(ui, name, room_mesh(outline), "zonal_remove_short_segments", view=view)


def _surfaces():
    """All surface objects of the scene."""
    return [o for o in bpy.data.objects if o.type == "MESH"]


def _hide_roofs():
    for o in _surfaces():
        if o.data.polygons[0].normal.z > 0.9 and _height(o) > 2:
            o.hide_set(True)


def _room_shots(ui, name, operator, mode, view, hide=True):
    """Object-mode before / after shots of a command on all surfaces."""
    ui.panels(MODELING, CLEANUP)
    bpy.context.view_layer.update()
    ui.view(*view[:2], tilt=view[2], turn=view[3])
    if hide:
        _hide_roofs()
    ui.colors(mode)
    select(*(o for o in _surfaces() if not o.hide_get()))
    yield from ui.shot(f"{name}-1")
    for o in _surfaces():
        o.hide_set(False)
    select(*_surfaces())
    with ui.ov():
        getattr(bpy.ops.object, operator)(scope="ALL", **({"source": "SURFACES"} if "rebuild" in operator else {}))
    bpy.context.view_layer.update()
    if hide:
        _hide_roofs()
    ui.colors(mode)
    select(*(o for o in _surfaces() if not o.hide_get()))
    yield from ui.shot(f"{name}-2")


def rebuild_rooms(ui):
    room("Office", (0, 0, 0), (5, 4, 3))
    room("Corridor", (5.3, 0, 0), (9, 4, 3))
    yield from _room_shots(ui, "rebuild-gap", "zonal_rebuild_rooms", "BOUNDARY", ((4.5, 2, 0.5), 16, 40, 20))


def align_walls(ui):
    room("Office", (0, 0, 0), (5, 4, 3))
    room("Meeting", (5.3, 0.25, 0), (9, 4, 3))
    yield from _room_shots(ui, "align-walls", "zonal_align_walls", "BOUNDARY", ((4.5, 2, 0.5), 16, 25, 0))


def roof_gaps(ui):
    r = room("Office", (0, 0, 0), (6, 5, 3))
    for v in r["roof"].data.vertices:  # the roof stops short of two walls
        p = r["roof"].matrix_world @ v.co
        p.x, p.y = min(p.x, 5.6), min(p.y, 4.65)
        v.co = r["roof"].matrix_world.inverted() @ p
    yield from _room_shots(
        ui, "roof-gaps", "zonal_close_roof_gaps", "SURFACE_TYPE", ((3, 2.5, 2), 14, 25, 15), hide=False
    )


def roof_strip(ui):
    r = room("Office", (0, 0, 0), (6, 5, 3))
    west = r["roof"]
    east = west.copy()
    east.data = west.data.copy()
    bpy.data.collections["Office"].objects.link(east)
    for ob, limit in ((west, lambda x: min(x, 2.8)), (east, lambda x: max(x, 3.2))):  # a 0.4 m strip stays open
        to_local = ob.matrix_basis.inverted()
        for v in ob.data.vertices:
            p = ob.matrix_basis @ v.co
            p.x = limit(p.x)
            v.co = to_local @ p
    yield from _room_shots(
        ui, "roof-strip", "zonal_close_roof_gaps", "SURFACE_TYPE", ((3, 2.5, 2), 14, 25, 15), hide=False
    )


def rebuild_example(ui):
    """Rebuild Rooms on a whole gbXML file (a sample file), ceilings and roofs hidden."""
    path = os.environ.get("ZONAL_GBXML")
    if not path:
        print("rebuild_example skipped: set ZONAL_GBXML to a gbXML file")
        return
    name = os.environ.get("ZONAL_SHOT", "rebuild-example")
    bpy.ops.import_scene.openstudio_gbxml(filepath=path)
    bpy.context.view_layer.update()
    points = [o.matrix_world @ v.co for o in _surfaces() for v in o.data.vertices]
    low, high = (Vector([f(p[i] for p in points) for i in range(3)]) for f in (min, max))
    ui.panels(MODELING, CLEANUP)
    ui.view((low + high) / 2, (high - low).length * 0.85, tilt=38, turn=25)
    for after in (False, True):
        if after:
            for o in _surfaces():
                o.hide_set(False)
            select(*_surfaces())
            with ui.ov():
                bpy.ops.object.zonal_rebuild_rooms(scope="ALL")
            bpy.context.view_layer.update()
        for o in _surfaces():
            if (o.matrix_world.to_3x3() @ o.data.polygons[0].normal).z > 0.9 and _height(o) > low.z + 0.5:
                o.hide_set(True)
        ui.colors("SURFACE_TYPE")
        select(next(o for o in _surfaces() if not o.hide_get()))  # keeps the panel's buttons enabled
        for _ in range(8):  # sidebar icons load slowly after a large import
            ui.area.tag_redraw()
            yield 1.0
        yield from ui.shot(f"{name}-{2 if after else 1}")


GROUPS = (
    info_tool,
    separate_faces,
    match,
    intersect,
    project,
    spaces_diagram,
    spaces_mesh,
    attributes,
    zone_per_space,
    shading,
    partition,
    daylighting,
    cleanup_holes,
    cleanup_join,
    cleanup_intersections,
    cleanup_segments,
    rebuild_rooms,
    align_walls,
    roof_gaps,
    roof_strip,
    rebuild_example,
    draw_rectangle,  # last: its "Adjust Last Operation" box stays in the viewport
)


def shots():
    """Generator building every example and capturing it."""
    OUT.mkdir(parents=True, exist_ok=True)
    bpy.context.preferences.system.use_region_overlap = False
    bpy.context.preferences.view.show_tooltips = False
    ui = UI()
    with ui.ov():
        bpy.ops.screen.screen_full_area(use_hide_panels=False)
    yield 1.0
    ui.space.show_region_ui = True
    ui.space.shading.type = "SOLID"
    yield 1.0
    for group in GROUPS:
        if ONLY and group.__name__ not in ONLY:
            continue
        print("==", group.__name__)
        clear()
        ui.tool("builtin.select_box")
        yield 0.3
        yield from group(ui)
    print("MODELING SHOTS OK")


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


if __name__ == "__main__":  # docs_script_shots.py imports the helpers
    bpy.app.timers.register(step, first_interval=2.0, persistent=True)
