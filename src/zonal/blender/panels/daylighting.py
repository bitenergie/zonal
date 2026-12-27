"""Daylighting controls, illuminance maps and glare sensors: Empties in Blender (imports bpy).

The space of an Empty is its collection, its fields are `Object.zonal_<type>` (see `inspector`) and the thermal zones
point to their controls and map. The size of an illuminance map is the X / Y scale of its Empty, which sits in the map's
origin corner. The local +Y axis of a control or glare sensor is its view direction.
"""

from __future__ import annotations

import bpy
import gpu
from bpy.props import EnumProperty
from gpu_extras.batch import batch_for_shader
from mathutils import Matrix, Vector
from mathutils.geometry import tessellate_polygon

from ...core.geom.geometry import point_in_polygon
from ...core.inspector import inspector_schema as S
from ...core.osm import daylighting as core
from ...core.tools_core import unique_name
from ..edit.surface_ops import _space_of, _surface_type, _world_polygon, is_loose
from ..icons import ik
from .inspector import empty_kind, empty_props, ensure_item, field_values, get_item

LABELS = {
    "DaylightingControl": "Daylighting Control",
    "IlluminanceMap": "Illuminance Map",
    "GlareSensor": "Glare Sensor",
}
ICONS = {"DaylightingControl": "LIGHT_SUN", "IlluminanceMap": "MESH_GRID", "GlareSensor": "HIDE_OFF"}
MAP_INSET = 0.5  # m: distance of a map added to a space from the floor's bounding box
ARROW = 0.5  # m: length of the view direction arrow


def _kind_prop():
    """The `kind` property of the create operators."""
    return EnumProperty(
        name="Type",
        items=[  # literals, so that i18n_extract finds the names
            ("DaylightingControl", "Daylighting Control", ""),
            ("IlluminanceMap", "Illuminance Map", ""),
            ("GlareSensor", "Glare Sensor", ""),
        ],
    )


def _unit(scene) -> float:
    """Metres per Blender unit."""
    return scene.unit_settings.scale_length or 1.0


def objects(scene) -> list:
    """The daylighting Empties of the scene."""
    return [o for o in scene.objects if empty_kind(o)]


# --- export / import ------------------------------------------------------------------


def collect(scene, overrides: dict, *, scale: float) -> list[dict]:
    """The daylighting objects as the builder takes them (scene extra ``daylighting``).

    Objects in a space that has surfaces which are not exported ("Selection Only") stay out.
    """
    found = objects(scene)
    if not found:
        return []
    exported = {_space_of(bpy.data.objects[n]) for n in overrides}
    meshed = {_space_of(o) for o in scene.objects if o.type == "MESH" and not is_loose(o)}
    out = []
    for ob in found:
        space = _space_of(ob)
        if space in meshed and space not in exported:
            continue
        tname = ob.zonal_kind
        loc, rot, size = ob.matrix_world.decompose()
        matrix = Matrix.LocRotScale(loc * scale, rot, None)
        item = empty_props(ob)
        d = {
            "type": tname,
            "name": ob.name,
            "space": space,
            "matrix": [list(row) for row in matrix],
            "fields": S.export_fields(tname, field_values(item, S.TYPES[tname])),
        }
        if tname == core.MAP:
            d["size"] = [round(abs(size[0]) * scale, 5), round(abs(size[1]) * scale, 5)]
        out.append(d)
    return out


def new_empty(scene, kind: str, name: str, collection):
    """A daylighting Empty of type `kind` linked into `collection`."""
    ob = bpy.data.objects.new(name, None)
    ob.zonal_kind = kind
    unit = _unit(scene)
    if kind == core.MAP:  # the display is scaled with the map's size
        ob.empty_display_type, ob.empty_display_size = "PLAIN_AXES", 0.1
    else:
        ob.empty_display_type, ob.empty_display_size = "SPHERE", 0.1 / unit
    collection.objects.link(ob)
    return ob


def create(context, data: dict, cols: dict, root, scale: float) -> int:
    """Empties and zone links of `osm_reader.read_model` data; returns the number of objects.

    Args:
        context: Blender context.
        data: Model data with the keys ``daylighting`` and ``zoneDaylighting``.
        cols: Space name -> collection (missing spaces are added).
        root: Parent of added space collections.
        scale: Metres to Blender units.
    """
    made: dict[tuple[str, str], bpy.types.Object] = {}
    for d in data.get("daylighting") or []:
        tname = d["type"]
        col = cols.get(d["space"])
        if col is None:
            col = cols[d["space"]] = bpy.data.collections.new(d["space"])
            root.children.link(col)
        ob = new_empty(context.scene, tname, d["name"], col)
        position, angles = core.matrix_pose(d["matrix"])
        ob.location = Vector(position) * scale
        ob.rotation_euler = Vector(angles) * (3.141592653589793 / 180.0)  # XYZ Euler = Rz @ Ry @ Rx, as OpenStudio
        if tname == core.MAP:
            ob.scale = (d["size"][0] * scale, d["size"][1] * scale, 1.0)
        item = empty_props(ob)
        for key, value in (d.get("fields") or {}).items():
            try:
                setattr(item, key, value)
            except (AttributeError, TypeError, ValueError):
                pass
        made[tname, d["name"]] = ob
    for zone, links in (data.get("zoneDaylighting") or {}).items():
        item = ensure_item(context.scene, "ThermalZone", zone)
        for key, tname in core.ZONE_LINKS.items():
            if (ob := made.get((tname, links.get(key)))) is not None:
                setattr(item, key, ob)
        for key in core.ZONE_FRACTIONS:
            if key in links:
                setattr(item, key, links[key])
    return len(made)


# --- creating -------------------------------------------------------------------------


def zone_of_space(scene, space: str) -> str:
    """The thermal zone of the space, "" if it has none."""
    item = get_item(scene, "Space", space)
    return item.thermalZone if item is not None else ""


def assign_to_zone(scene, ob) -> str:
    """Give a new control / map to the zone of its space if the zone has a free place (as the SketchUp plug-in does).

    Returns:
        A message saying what happened, "" for glare sensors.
    """
    kind = ob.zonal_kind
    keys = [key for key, t in core.ZONE_LINKS.items() if t == kind]
    if not keys:
        return ""
    zone = zone_of_space(scene, _space_of(ob))
    if not zone:
        return f"{ob.name}: its space has no thermal zone, assign it to one later"
    item = ensure_item(scene, "ThermalZone", zone)
    for key in keys:
        current = getattr(item, key)
        if current is None or not current.users_collection:
            setattr(item, key, ob)
            return f"{ob.name}: assigned to {zone} ({S.ALL_FIELDS[key].label})"
    return f"{ob.name}: {zone} has no free place, not assigned"


def add_object(scene, kind: str, location, collection):
    """A new daylighting Empty at `location` (Blender units), with a free name."""
    name = unique_name(LABELS[kind], {o.name for o in bpy.data.objects})
    ob = new_empty(scene, kind, name, collection)
    ob.location = location
    if kind == core.MAP:
        ob.scale = (1.0 / _unit(scene), 1.0 / _unit(scene), 1.0)
    return ob


def _space_collection(ob):
    """The collection that makes `ob` part of its space, None outside any space."""
    name = _space_of(ob)
    return bpy.data.collections.get(name) if name else None


def place_on_surface(scene, kind: str, surface, point, normal):
    """A new object 30 inches off `surface` at `point`, against its outward `normal` (into the space).

    Returns:
        (object, message), or (None, why nothing was created).
    """
    col = None if surface is None or surface.type != "MESH" or is_loose(surface) else _space_collection(surface)
    if col is None:
        return None, "Click a surface of a space"
    location = Vector(point) - Vector(normal).normalized() * (core.SENSOR_HEIGHT / _unit(scene))
    ob = add_object(scene, kind, location, col)
    return ob, assign_to_zone(scene, ob) or f"Added {ob.name} to {col.name}"


def _floors(scene, space: str) -> list[list[Vector]]:
    """World polygons of the floor surfaces of a space."""
    out = []
    for ob in scene.objects:
        if ob.type != "MESH" or is_loose(ob) or _space_of(ob) != space:
            continue
        out.extend(
            [Vector(p) for p in _world_polygon(ob, poly)]
            for poly in ob.data.polygons
            if _surface_type(ob, poly) == "Floor"
        )
    return out


def _area_centroid(poly) -> tuple[float, Vector]:
    """(area, centroid) of a horizontal polygon, by triangles."""
    total, weighted = 0.0, Vector()
    for tri in tessellate_polygon([poly]):
        a, b, c = (poly[i] for i in tri)
        area = (b - a).cross(c - a).length / 2
        total += area
        weighted += (a + b + c) / 3 * area
    return total, weighted / total if total else poly[0].copy()


def floor_point(poly) -> Vector:
    """The centroid of a floor polygon; for concave floors that miss it, the middle of the largest triangle."""
    _area, centre = _area_centroid(poly)
    pts = [tuple(p) for p in poly]
    if point_in_polygon((centre.x, centre.y, poly[0].z), pts, (0.0, 0.0, 1.0), 1e-6):
        return centre
    tri = max(tessellate_polygon([poly]), key=lambda t: (poly[t[1]] - poly[t[0]]).cross(poly[t[2]] - poly[t[0]]).length)
    return sum((poly[i] for i in tri), Vector()) / 3


def add_to_space(scene, kind: str, space: str):
    """A new object over the floor of `space` (a map covers its bounding box), None if it has no floor."""
    floors = _floors(scene, space)
    col = bpy.data.collections.get(space)
    if not floors or col is None:
        return None
    unit = _unit(scene)
    largest = max(floors, key=lambda p: _area_centroid(p)[0])
    height = core.SENSOR_HEIGHT / unit
    if kind != core.MAP:
        return add_object(scene, kind, floor_point(largest) + Vector((0, 0, height)), col)
    pts = [p for poly in floors for p in poly]
    low = Vector((min(p.x for p in pts), min(p.y for p in pts), largest[0].z))
    size = Vector((max(p.x for p in pts) - low.x, max(p.y for p in pts) - low.y))
    inset = MAP_INSET / unit
    if min(size) <= 4 * inset:  # small rooms: a tenth of the shorter side
        inset = min(size) / 10
    ob = add_object(scene, kind, low + Vector((inset, inset, height)), col)
    ob.scale = (size.x - 2 * inset, size.y - 2 * inset, 1.0)
    return ob


class SCENE_OT_zonal_add_daylighting(bpy.types.Operator):
    """Add a daylighting object over the floor of every selected space."""

    bl_idname = "scene.zonal_add_daylighting"
    bl_label = "Add to Selected Spaces"
    bl_description = "Add the object 30 inches above the floor of every space with a selected surface"
    bl_options = {"REGISTER", "UNDO"}

    kind: _kind_prop()

    def execute(self, context):
        """Create one object per selected space and report the zone assignments."""
        scene = context.scene
        spaces = sorted({_space_of(o) for o in context.selected_objects if o.type == "MESH" and not is_loose(o)} - {""})
        if not spaces:
            self.report({"ERROR"}, "Select a surface of each space first")
            return {"CANCELLED"}
        made = 0
        for space in spaces:
            ob = add_to_space(scene, self.kind, space)
            if ob is None:
                self.report({"WARNING"}, f"{space}: no floor surface")
                continue
            made += 1
            if message := assign_to_zone(scene, ob):
                self.report({"INFO"}, message)
        self.report({"INFO"}, f"Added {made} object(s)")
        return {"FINISHED"} if made else {"CANCELLED"}


def _window_region(context):
    """The viewport region of the area the operator runs in (buttons live in the sidebar region)."""
    return next(r for r in context.area.regions if r.type == "WINDOW")


class VIEW3D_OT_zonal_place_daylighting(bpy.types.Operator):
    """Place a daylighting object by clicking a surface."""

    bl_idname = "view3d.zonal_place_daylighting"
    bl_label = "Place Daylighting Object"
    bl_description = "Click a surface: the object is placed 30 inches off it, inside the surface's space"
    bl_options = {"REGISTER", "UNDO"}

    kind: _kind_prop()

    @classmethod
    def poll(cls, context):
        """Only in a 3D viewport."""
        return context.area is not None and context.area.type == "VIEW_3D"

    def invoke(self, context, event):
        """Wait for a click."""
        context.workspace.status_text_set(f"{LABELS[self.kind]}: click a surface of a space | Esc / RMB cancel")
        context.window.cursor_modal_set("CROSSHAIR")
        context.window_manager.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def _end(self, context):
        """Restore the cursor and the status text."""
        context.window.cursor_modal_restore()
        context.workspace.status_text_set(None)

    def modal(self, context, event):
        """Place on the left click, pass navigation through, leave on Esc."""
        if event.type in {"MOUSEMOVE", "MIDDLEMOUSE", "WHEELUPMOUSE", "WHEELDOWNMOUSE", "TRACKPADPAN"} or (
            event.type.startswith(("TRACKPADZOOM", "NDOF", "NUMPAD")) and event.type != "NUMPAD_ENTER"
        ):
            return {"PASS_THROUGH"}
        if event.type in {"ESC", "RIGHTMOUSE"} and event.value == "PRESS":
            self._end(context)
            return {"CANCELLED"}
        if event.type != "LEFTMOUSE" or event.value != "PRESS":
            return {"RUNNING_MODAL"}
        region = _window_region(context)
        x, y = event.mouse_x - region.x, event.mouse_y - region.y
        if not (0 <= x < region.width and 0 <= y < region.height):
            self._end(context)
            return {"CANCELLED", "PASS_THROUGH"}
        with context.temp_override(region=region):
            ob, message = self._click(bpy.context, event, x, y)
        if ob is None:
            self.report({"WARNING"}, message)
            return {"RUNNING_MODAL"}
        for o in context.selected_objects:
            o.select_set(False)
        ob.select_set(True)
        context.view_layer.objects.active = ob
        self.report({"INFO"}, message)
        self._end(context)
        return {"FINISHED"}

    def _click(self, context, event, x: float, y: float):
        """Snap the clicked point like the drawing tools do and place the object there."""
        from types import SimpleNamespace

        from ..edit.draw_tool import _HoverState, _pick_point, _pick_ray

        mouse = SimpleNamespace(mouse_region_x=x, mouse_region_y=y, ctrl=event.ctrl)
        origin, direction, _co = _pick_ray(self, context, mouse)
        hit, _loc, normal, _index, surface, _m = context.scene.ray_cast(context.view_layer.depsgraph, origin, direction)
        if not hit:
            return None, "Click a surface of a space"
        point, _closed = _pick_point(_HoverState(), context, mouse)
        return place_on_surface(context.scene, self.kind, surface.original, point, normal)


# --- overlay --------------------------------------------------------------------------

COLORS = {
    "primary": (1.0, 0.85, 0.1, 1.0),
    "secondary": (1.0, 0.45, 0.1, 1.0),
    "unassigned": (0.7, 0.7, 0.7, 1.0),
    core.MAP: (0.2, 0.8, 1.0, 1.0),
    "GlareSensor": (0.9, 0.35, 0.9, 1.0),
}


def map_lines(ob) -> tuple[list, list]:
    """(outline and grid line segments, data points) of an illuminance map in world coordinates."""
    mw, item = ob.matrix_world, empty_props(ob)
    nx, ny = max(item.numberofXGridPoints, 2), max(item.numberofYGridPoints, 2)
    xs, ys = [i / (nx - 1) for i in range(nx)], [j / (ny - 1) for j in range(ny)]
    lines = []
    for x in (0.0, 1.0):
        lines += [mw @ Vector((x, 0.0, 0.0)), mw @ Vector((x, 1.0, 0.0))]
    for y in (0.0, 1.0):
        lines += [mw @ Vector((0.0, y, 0.0)), mw @ Vector((1.0, y, 0.0))]
    return lines, [mw @ Vector((x, y, 0.0)) for x in xs for y in ys]


def arrow_lines(ob, length: float) -> list:
    """Line segments of the view direction arrow (local +Y)."""
    loc, rot, _size = ob.matrix_world.decompose()
    tip = loc + rot @ Vector((0.0, length, 0.0))
    head = [loc + rot @ Vector((side * length * 0.12, length * 0.75, 0.0)) for side in (-1, 1)]
    return [loc, tip, tip, head[0], tip, head[1]]


def _draw_overlay():
    """Draw handler: the grid of the illuminance maps and the view direction of controls and glare sensors."""
    context = bpy.context
    space = context.space_data
    if space is None or not space.overlay.show_overlays:
        return
    found = [o for o in objects(context.scene) if o.visible_get()]
    if not found:
        return
    from ..edit.draw_tool import _uniform_shader

    shader = _uniform_shader()
    if shader is None:
        return
    zones = context.scene.zonal.thermal_zone
    primary = {z.primaryDaylightingControl for z in zones}
    secondary = {z.secondaryDaylightingControl for z in zones}
    length = ARROW / _unit(context.scene)
    shader.bind()
    gpu.state.point_size_set(6.0)
    for ob in found:
        kind = ob.zonal_kind
        if kind == "DaylightingControl":
            key = "primary" if ob in primary else "secondary" if ob in secondary else "unassigned"
        else:
            key = kind
        shader.uniform_float("color", COLORS[key])
        if kind == core.MAP:
            lines, points = map_lines(ob)
            batch_for_shader(shader, "POINTS", {"pos": points}).draw(shader)
        else:
            lines = arrow_lines(ob, length)
        batch_for_shader(shader, "LINES", {"pos": lines}).draw(shader)


class VIEW3D_PT_zonal_modeling_daylighting(bpy.types.Panel):
    """Create daylighting objects."""

    bl_space_type, bl_region_type, bl_category = "VIEW_3D", "UI", "Zonal"
    bl_label = "Daylighting"
    bl_idname = "VIEW3D_PT_zonal_modeling_daylighting"
    bl_parent_id = "VIEW3D_PT_zonal_modeling"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        """Per type: place by clicking, or add to the selected spaces."""
        col = self.layout.column(align=True)
        for kind, label in LABELS.items():
            row = col.row(align=True)
            op = row.operator("view3d.zonal_place_daylighting", text=label, **ik(f"model_{kind.lower()}", ICONS[kind]))
            op.kind = kind
            row.operator("scene.zonal_add_daylighting", text="", icon="ADD").kind = kind
        col.label(text="+ adds to the selected spaces", icon="INFO")


CLASSES = (SCENE_OT_zonal_add_daylighting, VIEW3D_OT_zonal_place_daylighting, VIEW3D_PT_zonal_modeling_daylighting)

_handle: list = []


def register():
    """Register the classes and the overlay."""
    for c in CLASSES:
        bpy.utils.register_class(c)
    _handle.append(bpy.types.SpaceView3D.draw_handler_add(_draw_overlay, (), "WINDOW", "POST_VIEW"))


def unregister():
    """Undo `register`."""
    for h in _handle:
        bpy.types.SpaceView3D.draw_handler_remove(h, "WINDOW")
    _handle.clear()
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
