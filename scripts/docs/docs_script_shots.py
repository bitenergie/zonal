"""Before / after screenshots of the Scripts panel for docs/manual/scripts/, each with a small example model.

The whole 3D viewport is captured with the Scripts panel open into docs/img/scripts/<name>-1.webp (before) and
-2.webp (after). Scripts whose change does not show in the scene have no pictures. Starts a *GUI* Blender, which quits
when done. The IFC shots use ifcopenshell of the uv venv and `AC20-Institute-Var-2.ifc` (KIT) in the demo folder; only
the one for Shading uses the small building of tests/ifc_factory.py, because that file has no shading devices. Set
BLENDER_USER_RESOURCES to an empty scratch directory so the real profile is never touched (and TEMP too). Events
are simulated to widen the sidebar, so keep the mouse off the window:

    BLENDER_USER_RESOURCES=<empty dir> blender --factory-startup --enable-event-simulate \
        --window-geometry 0 0 1700 1000 <any.blend> --python scripts/docs/docs_script_shots.py [-- name ...]

Opening a .blend file skips the splash screen. Names after `--` limit the run to those shot groups.
"""

import math
import os
import sys
import tempfile
import traceback
from pathlib import Path

import bpy
from mathutils import Euler, Vector

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "docs"))
sys.path.append(str(ROOT / "tests"))

import docs_modeling_shots as base  # (registers the add-on)
from docs_modeling_shots import clear, face, room, select, window

base.OUT = OUT = ROOT / "docs" / "img" / "scripts"
# a neutral folder: its path is visible in the pictures
TMP = Path(os.environ.get("PUBLIC", tempfile.gettempdir())) / "zonal-demo"
TMP.mkdir(exist_ok=True)
INSTITUTE = TMP / "AC20-Institute-Var-2.ifc"  # KIT, Institute for Automation and Applied Informatics

SCRIPTS = "VIEW3D_PT_zonal_scripts"
PANELS = ("VIEW3D_PT_zonal_script_tools", SCRIPTS, f"{SCRIPTS}_variables", f"{SCRIPTS}_run")
LEGEND = ("VIEW3D_PT_zonal_render", "VIEW3D_PT_zonal_render_colors")
ALTER = "Alter or Add Model Elements"
VIZ = "Visualization"
IFC = "IFC"


# ---- helpers --------------------------------------------------------------------------


def meshes():
    """All surface objects."""
    return [o for o in bpy.context.scene.objects if o.type == "MESH"]


def normal_z(ob):
    """Z of the world normal of a one-face object."""
    return (ob.matrix_world.to_3x3() @ ob.data.polygons[0].normal).normalized().z


def height(ob):
    """World height of the object's highest vertex."""
    return max((ob.matrix_world @ v.co).z for v in ob.data.vertices)


def lowest(ob):
    """World height of the object's lowest vertex."""
    return min((ob.matrix_world @ v.co).z for v in ob.data.vertices)


def open_top(above):
    """Hide everything above a storey height, and the ceilings of the storey below it, to see its rooms."""
    bpy.context.view_layer.update()
    for o in meshes():
        low = lowest(o)
        ceiling = bool(o.data.polygons) and normal_z(o) > 0.5
        o.hide_set(low > above - 0.4 or (ceiling and low > above - 1.0))


def hide_twins(tilt, turn):
    """Of each matched wall pair hide the one that faces away from the camera: both lie in one plane and flicker."""
    to_camera = Euler((math.radians(tilt), 0, math.radians(turn)), "XYZ").to_matrix() @ Vector((0, 0, 1))
    for o in meshes():
        if o.zonal.outsideBoundaryCondition != "Surface" or abs(normal_z(o)) > 0.5:
            continue
        if (o.matrix_world.to_3x3() @ o.data.polygons[0].normal).dot(to_camera) < 0:
            o.hide_set(True)


def hide_roofs(above=1.0):
    """Hide ceilings and roofs, to see inside the rooms."""
    bpy.context.view_layer.update()
    for o in meshes():
        if normal_z(o) > 0.9 and height(o) > above:
            o.hide_set(True)


def setup(category, script, **values):
    """Choose a script in the panel and enter its variables."""
    s = bpy.context.scene.zonal_scripts
    s.category = category
    s.script = script
    bpy.context.view_layer.update()
    bpy.ops.scene.zonal_scripts_refresh()
    args = {a.key: a for a in s.args}
    for key, value in values.items():
        args[key].set_value(value)
        got = args[key].value()
        if (abs(got - value) > 1e-4) if isinstance(value, float) else (got != value):
            raise RuntimeError(f"{script}: cannot set {key} to {value!r}")
    s.status = ""
    return s


def run():
    """Run the chosen script."""
    s = bpy.context.scene.zonal_scripts
    result = bpy.ops.scene.zonal_run_script("EXEC_DEFAULT")
    bpy.context.view_layer.update()
    print("  status:", s.script, result, s.status)
    if "FINISHED" not in result:
        raise RuntimeError(f"{s.script} failed")


def shot(ui, name, view, mode, *, legend=False, panels=PANELS):
    """One picture: panels, camera and colours."""
    ui.panels(*panels, *(LEGEND if legend else ()))
    ui.view(*view[:2], tilt=view[2], turn=view[3])
    ui.colors(mode)
    yield from ui.shot(name)


def pair(ui, name, view, mode, *, select_first=(), prepare=None, finish=None, roofs=False, **kw):
    """Before / after shots around the chosen script. `prepare` / `finish` adjust the view before each picture."""
    if not roofs:
        hide_roofs()
    if prepare:
        prepare()
    select(*select_first)
    yield from shot(ui, f"{name}-1", view, mode, **kw)
    for o in bpy.context.view_layer.objects:
        o.hide_set(False)
    select(*select_first)
    run()
    if not roofs:
        hide_roofs()
    if finish:
        finish()
    yield from shot(ui, f"{name}-2", view, mode, **kw)


def rooms(*specs):
    """Spaces from (name, x0, y0, x1, y1[, z0])."""
    out = []
    for name, x0, y0, x1, y1, *z in specs:
        z0 = z[0] if z else 0.0
        out.append(room(name, (x0, y0, z0), (x1, y1, z0 + 3.0)))
    return out


def three_rooms():
    """Three rooms in a row."""
    return rooms(("Office", 0, 0, 4, 4), ("Meeting", 4, 0, 8, 4), ("Storage", 8, 0, 12, 4))


def set_key(ob, key, value):
    """Set an OpenStudio property of a surface object."""
    from zonal.blender.data import surface_data

    surface_data.set_value(ob, key, value)


def set_space(name, **fields):
    """Set attributes of a space."""
    col = bpy.data.collections[name]
    for key, value in fields.items():
        setattr(col.zonal, key, value)


ROW_VIEW = ((6, 2, 0.5), 22, 45, 20)
ROOM_VIEW = ((3, 2, 1.0), 15, 62, 28)
OPEN_VIEW = ((3, 2.5, 0.5), 15, 45, 25)
TWO_VIEW = ((4.5, 3, 0.8), 18, 42, -40)


def settle():
    """Round trip the scene once through a script that changes nothing: every surface then has explicit values, so
    that the before picture differs from the after picture only by what the script does."""
    setup(ALTER, "Remove Unused ThermalZones")
    run()


def widen_sidebar(ui, pixels=160):
    """Drag the sidebar's edge, so that script names and legends are not cut off."""
    bar = next(r for r in ui.area.regions if r.type == "UI")
    x, y = bar.x + 1, bar.y + bar.height // 2
    for kind, value, at in (
        ("MOUSEMOVE", "NOTHING", x),
        ("LEFTMOUSE", "PRESS", x),
        ("MOUSEMOVE", "NOTHING", x - pixels // 2),
        ("MOUSEMOVE", "NOTHING", x - pixels),
        ("LEFTMOUSE", "RELEASE", x - pixels),
    ):
        ui.win.event_simulate(type=kind, value=value, x=at, y=y)
        yield 0.3


# ---- alter or add model elements -------------------------------------------------------


def add_zones(ui):
    three_rooms()
    setup(ALTER, "Add New Thermal Zone For Spaces With No Thermal Zone")
    yield from pair(ui, "add-zones", ROW_VIEW, "ZONE", legend=True)


def rename_zones(ui):
    three_rooms()
    for i, name in enumerate(("Office", "Meeting", "Storage"), 1):
        set_space(name, thermalZone=f"Zone {i}")
    setup(ALTER, "Rename Thermal Zones Based On Space Names")
    yield from pair(ui, "rename-zones", ROW_VIEW, "ZONE", legend=True)


def assign_stories(ui):
    for z, level in ((0.0, "Ground"), (3.0, "First"), (6.0, "Second")):
        rooms((f"{level} West", 0, 0, 5, 5, z), (f"{level} East", 5, 0, 10, 5, z))
    setup(ALTER, "Assign Building Stories")
    yield from pair(ui, "building-stories", ((5, 2.5, 4), 30, 72, 30), "STORY", legend=True, roofs=True)


def overhangs(ui):
    r = room("Office", (0, 0, 0), (7, 4, 3))
    window(0.8, 2.8, 0.9, 2.3)
    window(4.0, 6.2, 0.9, 2.3)
    bpy.ops.object.zonal_project_loose(scope="ALL")
    for ob in list(bpy.data.collections["Zonal - Loose Geometry"].objects):
        bpy.data.objects.remove(ob)
    windows = [o for o in bpy.data.collections["Office"].objects if o not in r.values()]
    setup(ALTER, "Add Overhangs by Projection Factor")
    yield from pair(ui, "overhangs", ((3.5, 1, 1.4), 16, 70, 28), "SURFACE_TYPE", select_first=windows, roofs=True)


def window_ratio(ui):
    r = room("Office", (0, 0, 0), (6, 4, 3))
    setup(ALTER, "Set Window to Wall Ratio")
    yield from pair(ui, "window-ratio", ROOM_VIEW, "SURFACE_TYPE", select_first=[r["south"], r["east"]], roofs=True)


def shading_type(ui):
    room("Office", (0, 0, 0), (5, 4, 3))
    screen = face("Screen", [(6, 0, 2.5), (9, 0, 2.5), (9, 4, 2.5), (6, 4, 2.5)])
    select(screen)
    bpy.ops.object.zonal_set_shading(group="BuildingShading")
    setup(ALTER, "Change Shading Type", shading_type="Site")
    yield from pair(
        ui,
        "shading-type",
        ((4, 1.5, 1.3), 18, 52, 25),
        "SURFACE_TYPE",
        select_first=[screen],
        finish=select,
        roofs=True,
        legend=True,
    )


def intersect_geometry(ui):
    base.two_rooms()
    for o in meshes():
        o.hide_set(False)
    settle()
    setup(ALTER, "Intersect Space Geometry")
    yield from pair(ui, "intersect-space", TWO_VIEW, "BOUNDARY", legend=True)


def adiabatic(ui):
    room("Office", (0, 0, 0), (6, 4, 3))
    settle()
    walls = [o for o in meshes() if _faces(o, (0, -1, 0)) or _faces(o, (1, 0, 0))]
    setup(ALTER, "Make Selected Surfaces Adiabatic and Assign a Construction")
    yield from pair(ui, "adiabatic", ROOM_VIEW, "BOUNDARY", select_first=walls, finish=select, roofs=True, legend=True)


def constructions(ui):
    bpy.ops.scene.zonal_load_template("EXEC_DEFAULT", use_default=True)
    room("Office", (0, 0, 0), (6, 4, 3))
    settle()
    from zonal.blender.panels.props import library_names

    names = library_names(bpy.context.scene, "construction")
    hard = [n for n in names if "wall" not in n.lower()] or names
    set_key(next(o for o in meshes() if _faces(o, (0, -1, 0))), "constructionName", hard[0])
    set_key(next(o for o in meshes() if _faces(o, (1, 0, 0))), "constructionName", hard[-1])
    setup(ALTER, "Remove Hard Assigned Constructions")
    yield from pair(ui, "hard-constructions", ROOM_VIEW, "CONSTRUCTION", legend=True, roofs=True)


def partition_height(ui):
    r = room("Office", (0, 0, 0), (6, 4, 3))
    screen = face("Screen", [(3, 0.8, 0), (3, 3.2, 0), (3, 3.2, 1.2), (3, 0.8, 1.2)], "Office")
    select(screen)
    bpy.ops.object.zonal_set_partition()
    setup(ALTER, "Set Interior Partition Height Above Floor", height=2.2)

    def front():
        next(o for o in meshes() if _faces(o, (0, -1, 0))).hide_set(True)

    yield from pair(ui, "partition-height", ((3, 2, 1), 13, 68, 30), "SURFACE_TYPE", prepare=front, finish=front)


def _faces(ob, direction):
    """True for the surface whose normal points to `direction`."""
    n = (ob.matrix_world.to_3x3() @ ob.data.polygons[0].normal).normalized()
    return all(abs(a - b) < 0.1 for a, b in zip(n, direction))


def move_to_space(ui):
    """One space made of two rooms: the surfaces of the second one become their own space."""
    a, b = rooms(("Building", 0, 0, 5, 4), ("Annex", 5.0, 0, 9, 4))
    annex = bpy.data.collections["Annex"]
    building = bpy.data.collections["Building"]
    part = [o for o in b.values()]
    for o in part:
        annex.objects.unlink(o)
        building.objects.link(o)
    bpy.data.collections.remove(annex)
    set_space("Building", thermalZone="Zone 1")
    bpy.data.objects.remove(a["east"])
    bpy.data.objects.remove(b["west"])
    part = [o for k, o in b.items() if k != "west"]
    setup(ALTER, "Move Selected Surfaces to New Space")
    yield from pair(ui, "new-space", ((4.5, 2, 0.5), 18, 45, 20), "ZONE", select_first=part, legend=True)


def _export_file(*selected):
    """Export the selected spaces with the export script and return the file."""
    path = str(TMP / "ExportedSpaces.osm")
    setup(ALTER, "Export Selected Spaces to a new External Model", save_path=path)
    select(*selected)
    run()
    return path


def export_spaces(ui):
    office, meeting, _storage = three_rooms()
    part = [*office.values(), *meeting.values()]
    path = str(TMP / "ExportedSpaces.osm")
    setup(ALTER, "Export Selected Spaces to a new External Model", save_path=path)
    hide_roofs()
    select(*(o for o in part if not o.hide_get()))
    yield from shot(ui, "export-spaces-1", ROW_VIEW, "SURFACE_TYPE")
    for o in part:
        o.hide_set(False)  # hidden objects cannot be selected
    select(*part)
    run()
    clear()
    bpy.ops.import_scene.openstudio_osm(filepath=path)
    hide_roofs()
    select()
    yield from shot(ui, "export-spaces-2", ROW_VIEW, "SURFACE_TYPE")


def merge_spaces(ui):
    _office, meeting, storage = three_rooms()
    path = _export_file(*meeting.values(), *storage.values())
    for name in ("Meeting", "Storage"):
        col = bpy.data.collections[name]
        for ob in list(col.objects):
            bpy.data.objects.remove(ob)
        bpy.data.collections.remove(col)
    setup(ALTER, "Merge Spaces From External File", import_path=path)
    yield from pair(ui, "merge-spaces", ROW_VIEW, "SURFACE_TYPE")


# ---- reports --------------------------------------------------------------------------


def diagnostic(ui):
    """A wall that exists twice, the copy with a wrong type. It is drawn in front, else the wall hides it."""
    room("Office", (0, 0, 0), (6, 4, 3))
    copy = face("Wall Copy", [(0, 4, 0), (0, 4, 3), (6, 4, 3), (6, 4, 0)][::-1], "Office")
    set_key(copy, "surfaceType", "RoofCeiling")
    copy.show_in_front = True
    setup("Reports", "OSM Diagnostic Script", remove_errors=True, remove_warnings=True)
    yield from pair(ui, "diagnostic", OPEN_VIEW, "SURFACE_TYPE", legend=True)


# ---- templates ----------------------------------------------------


def wizard(ui):
    """The names the wizard adds to the library of the scene."""
    room("Office", (0, 0, 0), (5, 4, 3))
    setup("On Demand Template Generators", "Space Type and Construction Set Wizard", buildingType="PrimarySchool")
    bpy.context.scene.zonal_library_category = "spacetype"
    panels = (*PANELS, "VIEW3D_PT_zonal_library", "VIEW3D_PT_zonal_library_list")
    hide_roofs()
    select()
    yield from shot(ui, "wizard-1", OPEN_VIEW, "SURFACE_TYPE", panels=panels)
    run()
    hide_roofs()
    select()
    library = bpy.context.scene.zonal_library  # scroll the list to the new names
    bpy.context.scene.zonal_library_index = max(i for i, e in enumerate(library) if "PrimarySchool" in e.name)
    yield from shot(ui, "wizard-2", OPEN_VIEW, "SURFACE_TYPE", panels=panels)


# ---- visualization --------------------------------------------------------------------


def _six_rooms():
    bpy.ops.scene.zonal_clear_template()  # names left by the wizard
    bpy.ops.scene.zonal_load_template("EXEC_DEFAULT", use_default=True)
    from zonal.blender.panels.props import library_names

    types = library_names(bpy.context.scene, "spacetype")
    office = next((t for t in types if "office" in t.lower()), types[0])
    other = next(t for t in types if t != office)
    for z, level in ((0.0, "Ground"), (3.4, "First")):
        rooms(
            (f"{level} Office", 0, 0, 4, 4, z),
            (f"{level} Meeting", 4, 0, 8, 4, z),
            (f"{level} Storage", 8, 0, 12, 4, z),
        )
        set_space(f"{level} Office", spaceType=office, thermalZone="Zone Offices", buildingStory=level)
        set_space(f"{level} Meeting", spaceType=other, thermalZone="Zone Offices", buildingStory=level)
        set_space(f"{level} Storage", spaceType=other, thermalZone="Zone Storage", buildingStory=level)
    return office


STACK_VIEW = ((6, 2, 2.5), 27, 70, 28)


def find_space_type(ui):
    office = _six_rooms()
    setup(VIZ, "Find Spaces By Space Type", space_type_name=office)
    yield from pair(ui, "find-space-type", STACK_VIEW, "SPACE_TYPE", roofs=True, legend=True)


def find_zone(ui):
    _six_rooms()
    setup(VIZ, "Find Spaces By Thermal Zone", thermal_zone_name="Zone Storage")
    yield from pair(ui, "find-zone", STACK_VIEW, "ZONE", roofs=True, legend=True)


def building_area(ui):
    from zonal.blender.panels.inspector import ensure_item

    _six_rooms()
    for level in ("Ground", "First"):
        ensure_item(bpy.context.scene, "Space", f"{level} Storage").partOfTotalFloorArea = False
    setup(VIZ, "Hide Spaces Included In Building Area")
    yield from pair(ui, "building-area", STACK_VIEW, "SURFACE_TYPE", roofs=True)


def manifold(ui):
    _office, meeting, _storage = three_rooms()
    bpy.data.objects.remove(meeting["south"])
    setup(VIZ, "Hide Manifold Solid Spaces")
    yield from pair(ui, "manifold", ((6, 2, 1), 22, 60, 20), "SURFACE_TYPE", roofs=True)


def story_layers(ui):
    _six_rooms()
    setup(VIZ, "Make View Layer For Each Building Story Floorplan")
    select()
    yield from shot(ui, "story-layers-1", STACK_VIEW, "SURFACE_TYPE")
    run()
    scene = bpy.context.scene
    layer = next(v for v in scene.view_layers if v.name not in ("ViewLayer", "OS - All Stories"))
    ground = next((v for v in scene.view_layers if "Ground" in v.name), layer)
    ui.win.view_layer = ground
    yield 0.5
    hide_roofs()
    select()
    yield from shot(ui, "story-layers-2", STACK_VIEW, "SURFACE_TYPE")
    ui.win.view_layer = scene.view_layers[0]
    for v in list(scene.view_layers)[1:]:
        scene.view_layers.remove(v)


# ---- IFC ------------------------------------------------------------------------------


def _ifc_preview(path, classes=("IfcWall", "IfcSlab", "IfcColumn", "IfcWindow", "IfcDoor")):
    """The IFC elements as plain meshes, to show what a script reads."""
    import ifcopenshell
    import ifcopenshell.geom

    model = ifcopenshell.open(path)
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    col = bpy.data.collections.new("IFC Preview")
    bpy.context.scene.collection.children.link(col)
    for cls in classes:
        for element in model.by_type(cls):
            if not element.Representation:
                continue
            geo = ifcopenshell.geom.create_shape(settings, element).geometry
            v, f = geo.verts, geo.faces
            me = bpy.data.meshes.new(element.Name)
            me.from_pydata([v[i : i + 3] for i in range(0, len(v), 3)], [], [f[i : i + 3] for i in range(0, len(f), 3)])
            me.update()
            ob = bpy.data.objects.new(f"IFC {element.Name}", me)
            col.objects.link(ob)
    return col


def _remove_preview():
    col = bpy.data.collections.get("IFC Preview")
    if col:
        for ob in list(col.objects):
            bpy.data.objects.remove(ob)
        bpy.data.collections.remove(col)


INSTITUTE_VIEW = ((21, 8, 3.5), 50, 60, 30)


def _ifc_setup(script):
    """Choose an IFC script and the example file."""
    setup(IFC, script)
    bpy.context.scene.zonal_scripts.ifc_path = str(INSTITUTE)


def _ifc_geometry(ui, name, script, *, cut=None):
    """Before: the IFC elements; after: the model the script makes from them, opened at the height `cut`."""
    _ifc_preview(str(INSTITUTE))
    _ifc_setup(script)
    select()
    yield from shot(ui, f"{name}-1", INSTITUTE_VIEW, "OFF")
    _remove_preview()
    run()
    if cut:
        open_top(cut)
        hide_twins(*INSTITUTE_VIEW[2:])
    select()
    yield from shot(ui, f"{name}-2", INSTITUTE_VIEW, "SURFACE_TYPE")


def ifc_boundaries(ui):
    yield from _ifc_geometry(ui, "ifc-boundaries", "Space Boundaries")


def ifc_spaces(ui):
    yield from _ifc_geometry(ui, "ifc-spaces", "Spaces", cut=6.0)


def ifc_elements(ui):
    yield from _ifc_geometry(ui, "ifc-elements", "Spaces from Building Elements", cut=6.0)


def ifc_centre_lines(ui):
    """One storey (the ground floor) from above."""
    view = ((21, 8, 0), 52, 0, 0)
    _ifc_preview(str(INSTITUTE))
    bpy.context.view_layer.update()
    for o in meshes():
        o.hide_set(not (-0.5 < lowest(o) < 2.0 and height(o) < 3.5))
    _ifc_setup("Wall Centre Lines")
    select()
    yield from shot(ui, "ifc-centre-lines-1", view, "OFF")
    _remove_preview()
    run()
    for o in meshes():
        o.hide_set(abs(lowest(o)) > 0.5)
    select(*[o for o in meshes() if not o.hide_get()])  # the thin lines show up when selected
    yield from shot(ui, "ifc-centre-lines-2", view, "OFF")


def _ifc_on_spaces(ui, name, script, mode, *, legend=False, clear_fields={}):  # noqa: B006
    """Scripts that complete the scene model made by Spaces."""
    _ifc_setup("Spaces")
    run()
    for col in bpy.data.collections:
        for field, value in clear_fields.items():
            setattr(col.zonal, field, value)
    _ifc_setup(script)
    yield from pair(ui, name, INSTITUTE_VIEW, mode, legend=legend, roofs=True)


def ifc_storeys(ui):
    # Spaces already assigns the storey: take it away to show what this script adds
    yield from _ifc_on_spaces(
        ui, "ifc-storeys", "Storeys, Zones and Site", "STORY", legend=True, clear_fields={"buildingStory": ""}
    )


def ifc_windows(ui):
    yield from _ifc_on_spaces(ui, "ifc-windows", "Windows and Doors", "SURFACE_TYPE")


def ifc_shading(ui):
    from ifc_factory import IfcFactory

    factory = IfcFactory("IFC4").build(boundaries=False)
    place = factory.local((0.6, -1.3, 2.2), parent=factory.storey_place)
    rep = factory.representation([factory.box(0, 0, 0, 2.0, 0.985, 0.08)])
    canopy = factory.product("IfcShadingDevice", "Canopy", place, [rep])
    factory.contain(factory.root("IfcBuildingStorey", "Ground 2", ObjectPlacement=factory.storey_place), [canopy])
    path = factory.write(TMP / "house_shading.ifc")
    setup(IFC, "Spaces")
    bpy.context.scene.zonal_scripts.ifc_path = path
    run()
    setup(IFC, "Shading")
    bpy.context.scene.zonal_scripts.ifc_path = path
    yield from pair(ui, "ifc-shading", ((3.5, 1, 1), 17, 62, 22), "SURFACE_TYPE", roofs=True)


GROUPS = (
    add_zones,
    rename_zones,
    assign_stories,
    overhangs,
    window_ratio,
    shading_type,
    intersect_geometry,
    adiabatic,
    constructions,
    partition_height,
    move_to_space,
    export_spaces,
    merge_spaces,
    diagnostic,
    wizard,
    find_space_type,
    find_zone,
    building_area,
    manifold,
    story_layers,
    ifc_boundaries,
    ifc_spaces,
    ifc_elements,
    ifc_centre_lines,
    ifc_storeys,
    ifc_windows,
    ifc_shading,
)


def shots():
    """Generator building every example and capturing it."""
    OUT.mkdir(parents=True, exist_ok=True)
    bpy.context.preferences.system.use_region_overlap = False
    bpy.context.preferences.view.show_tooltips = False
    ui = base.UI()
    with ui.ov():
        bpy.ops.screen.screen_full_area(use_hide_panels=False)
    yield 1.0
    ui.space.show_region_ui = True
    ui.space.shading.type = "SOLID"
    ui.panels(*PANELS)
    yield 1.0
    yield from widen_sidebar(ui)
    failed = []
    for group in GROUPS:
        if base.ONLY and group.__name__ not in base.ONLY:
            continue
        print("==", group.__name__, flush=True)
        clear()
        for key in ("shadingControls", "northAxis"):
            bpy.context.scene.pop(key, None)
        ui.tool("builtin.select_box")
        yield 0.3
        try:
            yield from group(ui)
        except Exception:
            traceback.print_exc()
            failed.append(group.__name__)
    print("SCRIPT SHOTS DONE, failed:", failed)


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


if __name__ == "__main__":  # docs_panel_shots.py imports the helpers
    bpy.app.timers.register(step, first_interval=2.0, persistent=True)
