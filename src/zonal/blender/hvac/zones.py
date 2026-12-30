"""Thermal Zones node and 3D view: take zones from the selection, select their rooms (imports bpy)."""

from __future__ import annotations

import time

import bpy
from bpy.props import BoolProperty, EnumProperty

from ...core.hvac import sockets as S
from ...core.hvac.reader import natural
from ...i18n import pgettext
from ..edit.surface_ops import _space_of, _surface_type, is_loose
from . import nodes as N
from .tree import NodeOperator

FREE, STOREY = "FREE", "STOREY:"
AREA_AGE = 3.0  # seconds a floor area on a node may be old

_areas: dict[str, tuple] = {}  # uid of the node -> (zones, time, area)
_items: list[tuple] = []  # Blender needs the strings of a dynamic enum to stay alive


def zones_of_spaces(scene) -> dict[str, str]:
    """Space -> its thermal zone; a space without one stands for the zone the export makes of it."""
    from ..panels.inspector import space_collection_of, space_names

    return {n: space_collection_of(scene, n).zonal.thermalZone or n for n in space_names(scene)}


def by_name(names) -> list[str]:
    """Sorted like people count: Room 2 before Room 10."""
    return sorted(set(names), key=natural)


def selected_zones(context) -> list[str]:
    """Zones of the objects selected in the 3D view: object -> its space -> the zone of the space."""
    selected = [o for o in context.view_layer.objects if o.select_get() and not is_loose(o)]
    spaces = {s for o in selected if (s := _space_of(o))}
    zones = zones_of_spaces(context.scene)
    return by_name(zones[s] for s in spaces if s in zones)


def zones_from(scene, source: str, tree, node=None) -> list[str]:
    """Zones of an entry of `source_items`; those of `node` count as free."""
    from ..panels.inspector import space_collection_of

    zones = zones_of_spaces(scene)
    if source == FREE:
        others = [n for n in tree.nodes if n != node and getattr(n, "hvac_type", "") == S.THERMAL_ZONES] if tree else []
        taken = {z.name for n in others for z in n.zones}
        return by_name(zone for space, zone in zones.items() if not {zone, space} & taken)
    storey = source.removeprefix(STOREY)
    return by_name(z for s, z in zones.items() if space_collection_of(scene, s).zonal.buildingStory == storey)


def rooms_of(scene, zones) -> list[str]:
    """The spaces of zones that are given by their own name or by that of a space."""
    zones = set(zones)
    return [space for space, zone in zones_of_spaces(scene).items() if zone in zones or space in zones]


def floor_area(node) -> float:
    """Floor area of the rooms of a node in m². Drawing asks for it all the time, so it may be some seconds old."""
    zones = tuple(z.name for z in node.zones)
    known = _areas.get(node.uid)
    if known and known[0] == zones and time.monotonic() - known[1] < AREA_AGE:
        return known[2]
    scene = bpy.context.scene
    area = 0.0
    for space in rooms_of(scene, zones):
        for ob in bpy.data.collections[space].objects:
            if ob.type != "MESH" or not ob.data.polygons or ob.users_collection[0].name != space:
                continue
            if _surface_type(ob, ob.data.polygons[0]) == "Floor":
                scale = ob.matrix_world.to_scale()
                area += sum(p.area for p in ob.data.polygons) * abs(scale.x * scale.y)
    area *= (scene.unit_settings.scale_length or 1.0) ** 2
    _areas[node.uid] = (zones, time.monotonic(), area)
    return area


class _ZonesOperator(NodeOperator):
    """An operator on a Thermal Zones node."""

    def zones_node(self):
        """The node, None if it is gone or another one."""
        node = self.target()
        return node if node and node.hvac_type == S.THERMAL_ZONES else None


class NODE_OT_zonal_hvac_grab(_ZonesOperator, bpy.types.Operator):
    """Take the zones of the objects selected in the 3D view."""

    bl_idname = "node.zonal_hvac_grab"
    bl_label = "Grab Selection"
    bl_description = (
        "Take the thermal zones of what is selected in the 3D view: rooms or single surfaces of them. "
        "Shift+click adds them to the list"
    )
    bl_options = {"REGISTER", "UNDO"}

    extend: BoolProperty(name="Extend", description="Keep the zones of the list", options={"SKIP_SAVE"})

    def invoke(self, context, event):
        """Shift keeps the list."""
        self.extend = event.shift
        return self.execute(context)

    def execute(self, context):
        """Replace or extend the list."""
        node = self.zones_node()
        if node is None:
            return {"CANCELLED"}
        found = selected_zones(context)
        if not found:
            self.report({"WARNING"}, "Select rooms or their surfaces in the 3D view first")
            return {"CANCELLED"}
        old = [z.name for z in node.zones if z.name] if self.extend else []
        N.set_zones(node, [*old, *found])
        self.report({"INFO"}, f"{len(node.zones)} zone(s)")
        return {"FINISHED"}


class NODE_OT_zonal_hvac_rooms(_ZonesOperator, bpy.types.Operator):
    """Select the rooms of the node in the 3D view."""

    bl_idname = "node.zonal_hvac_rooms"
    bl_label = "Select Rooms"
    bl_description = "Select the rooms of these zones in the 3D view. Shift+click adds to the selection"
    bl_options = {"REGISTER", "UNDO"}

    extend: BoolProperty(name="Extend", description="Keep the current selection", options={"SKIP_SAVE"})

    @classmethod
    def poll(cls, context):
        """Only in object mode."""
        return context.mode == "OBJECT"

    def invoke(self, context, event):
        """Shift keeps the current selection."""
        self.extend = event.shift
        return self.execute(context)

    def execute(self, context):
        """Select the visible objects of the rooms."""
        node = self.zones_node()
        if node is None:
            return {"CANCELLED"}
        rooms = rooms_of(context.scene, [z.name for z in node.zones])
        objects = [o for r in rooms for o in bpy.data.collections[r].objects if o.type == "MESH" and o.visible_get()]
        if not objects:
            self.report({"WARNING"}, "No visible rooms belong to these zones")
            return {"CANCELLED"}
        if not self.extend:
            for ob in context.view_layer.objects:
                if ob.select_get():
                    ob.select_set(False)
        for ob in objects:
            ob.select_set(True)
        context.view_layer.objects.active = objects[0]
        return {"FINISHED"}


def source_items(scene) -> list[tuple]:
    """Enum items: all free zones, and those of each building storey."""
    from ..panels.inspector import space_collection_of, space_names

    storeys = by_name(s for n in space_names(scene) if (s := space_collection_of(scene, n).zonal.buildingStory))
    return [
        (
            FREE,
            pgettext("All Zones Without a System"),
            pgettext("The zones no other Thermal Zones node of this tree has"),
        ),  # Blender does not translate the items of a function
        *((f"{STOREY}{s}", s, "") for s in storeys),
    ]


def _fill_items(self, context):
    """`source_items`, kept alive."""
    _items[:] = source_items(context.scene)
    return _items


class NODE_OT_zonal_hvac_fill(_ZonesOperator, bpy.types.Operator):
    """Fill the list with the zones of a storey or all that are left."""

    bl_idname = "node.zonal_hvac_fill"
    bl_label = "Fill Zones"
    bl_description = "Replace the list by the zones of a building story, or by all that have no system yet"
    bl_options = {"REGISTER", "UNDO"}

    source: EnumProperty(name="Zones", items=_fill_items)

    def execute(self, context):
        """Replace the list."""
        node = self.zones_node()
        if node is None:
            return {"CANCELLED"}
        found = zones_from(context.scene, self.source, node.id_data, node)
        if not found:
            self.report({"WARNING"}, "No zones found")
            return {"CANCELLED"}
        N.set_zones(node, found)
        self.report({"INFO"}, f"{len(node.zones)} zone(s)")
        return {"FINISHED"}


def draw_zones(node, layout):
    """Number of zones, their floor area and the buttons to pick them, on the node itself."""
    text = f"{len(node.zones)} {pgettext('Zones')}"
    if node.zones and (area := floor_area(node)):
        text += f", {area:.0f} m²"
    row = layout.row()
    row.alert = not node.zones
    row.label(text=text, icon="HOME", translate=False)
    row = layout.row(align=True)
    buttons = [
        row.operator("node.zonal_hvac_grab", icon="EYEDROPPER"),
        row.operator("node.zonal_hvac_rooms", text="", icon="RESTRICT_SELECT_OFF"),
        row.operator_menu_enum("node.zonal_hvac_fill", "source", text="", icon="DOWNARROW_HLT"),
    ]
    for op in buttons:
        op.tree, op.node = node.id_data.name, node.name


CLASSES = (NODE_OT_zonal_hvac_grab, NODE_OT_zonal_hvac_rooms, NODE_OT_zonal_hvac_fill)


def register():
    """Register the operators."""
    for c in CLASSES:
        bpy.utils.register_class(c)


def unregister():
    """Undo `register`."""
    _areas.clear()
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
