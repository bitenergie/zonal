"""Commands of the HVAC editor (imports bpy)."""

from __future__ import annotations

import bpy
from bpy.props import BoolProperty, StringProperty

from ...core.hvac import sockets as S
from ...core.hvac.layout import arrange
from . import nodes as N
from .snapshot import node_uids, read_tree, write_tree
from .tree import TREE, changed, is_hvac
from .upkeep import adopt

GAP = 80  # between a node and the one its plug button adds


def node_height(node) -> float:
    """Height of a node; Blender only knows it after drawing, so it is estimated for new ones."""
    drawn = node.dimensions.y / (bpy.context.preferences.system.ui_scale or 1.0)
    sockets = sum(not s.hide for s in (*node.inputs, *node.outputs))
    return drawn or 60 + 22 * (sockets + len(node.main_fields()))


class NodeOperator:
    """An operator on one node: buttons on nodes know neither the active node nor, in tests, the editor."""

    tree: StringProperty(options={"HIDDEN", "SKIP_SAVE"})
    node: StringProperty(options={"HIDDEN", "SKIP_SAVE"})

    def target(self):
        """The node, None if it is gone."""
        tree = bpy.data.node_groups.get(self.tree)
        return tree.nodes.get(self.node) if is_hvac(tree) else None


class NODE_OT_zonal_hvac_partner(NodeOperator, bpy.types.Operator):
    """Add the node an input usually needs."""

    bl_idname = "node.zonal_hvac_partner"
    bl_label = "Add Linked Node"
    bl_description = "Add the node that is usually linked here"
    bl_options = {"REGISTER", "UNDO"}

    socket: StringProperty(options={"HIDDEN", "SKIP_SAVE"})

    def execute(self, context):
        """Add the partner left of the node, below what is there already, and link it."""
        node = self.target()
        name = node.partner(self.socket) if node else ""
        if not name:
            return {"CANCELLED"}
        tree, target = node.id_data, node.socket(self.socket)
        wanted = S.sockets(node.hvac_type).input(self.socket).medium
        new = tree.nodes.new(N.idname(name))
        if hasattr(new, "use"):
            new.use = N.BUILT_IN if wanted == S.PART else N.STREAM
        x, y = node.location_absolute
        left = x - new.width - GAP
        for other in tree.nodes:  # below the nodes in the way
            ox, oy = other.location_absolute
            if other != new and other != node and abs(ox - left) < new.width and oy - node_height(other) < y < oy + 200:
                y = min(y, oy - node_height(other) - 30)
        new.location = (left, y)
        output = next(s for s in S.sockets(name).outputs if s.medium == wanted)
        tree.links.new(new.socket(output.key, output=True), target)
        changed(tree)
        return {"FINISHED"}


class NODE_OT_zonal_hvac_zone(NodeOperator, bpy.types.Operator):
    """Add or remove a zone of a Thermal Zones node."""

    bl_idname = "node.zonal_hvac_zone"
    bl_label = "Add or Remove Zone"
    bl_description = "Add an empty line for a thermal zone, or remove the chosen one"
    bl_options = {"REGISTER", "UNDO"}

    remove: BoolProperty(options={"HIDDEN", "SKIP_SAVE"})

    def execute(self, context):
        """Change the list and keep a line chosen."""
        node = self.target()
        if node is None or node.hvac_type != S.THERMAL_ZONES:
            return {"CANCELLED"}
        if self.remove:
            if not 0 <= node.zone_index < len(node.zones):
                return {"CANCELLED"}
            node.zones.remove(node.zone_index)
            node.zone_index = max(0, min(node.zone_index, len(node.zones) - 1))
        else:
            node.zones.add()
            node.zone_index = len(node.zones) - 1
        changed(node.id_data)
        return {"FINISHED"}


def editor_areas(context) -> list:
    """The areas of the window that show the HVAC editor."""
    return [a for a in context.window.screen.areas if a.ui_type == TREE] if context.window else []


class SCENE_OT_zonal_hvac_new(bpy.types.Operator):
    """Start an empty HVAC tree."""

    bl_idname = "scene.zonal_hvac_new"
    bl_label = "New HVAC System"
    bl_description = "Start an empty node tree for HVAC systems and make it the one that is exported"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        """Create the tree and show it in the open editors."""
        tree = bpy.data.node_groups.new("HVAC", TREE)
        adopt(tree)
        context.scene.zonal.hvac_tree = tree
        for area in editor_areas(context):
            area.spaces.active.node_tree = tree
        return {"FINISHED"}


class SCENE_OT_zonal_hvac_edit(bpy.types.Operator):
    """Show the active tree in a node editor."""

    bl_idname = "scene.zonal_hvac_edit"
    bl_label = "Open HVAC Editor"
    bl_description = "Show the HVAC systems in a node editor below the 3D view"

    @classmethod
    def poll(cls, context):
        """There is a tree and a window."""
        return context.area is not None and context.scene.zonal.hvac_tree is not None

    def execute(self, context):
        """Use an open editor, else divide the area."""
        areas = editor_areas(context)
        if not areas:
            before = set(context.window.screen.areas)
            bpy.ops.screen.area_split(direction="HORIZONTAL", factor=0.5)
            areas = [a for a in context.window.screen.areas if a not in before]
            if not areas:
                self.report({"WARNING"}, "The area is too small to be divided")
                return {"CANCELLED"}
            areas[0].ui_type = TREE
        areas[0].spaces.active.node_tree = context.scene.zonal.hvac_tree
        return {"FINISHED"}


class NODE_OT_zonal_hvac_arrange(bpy.types.Operator):
    """Arrange the nodes of the tree."""

    bl_idname = "node.zonal_hvac_arrange"
    bl_label = "Arrange Nodes"
    bl_description = "Put every chain in a row that ends at its loop, supply above demand"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        """In the HVAC editor with a tree."""
        return is_hvac(getattr(context.space_data, "node_tree", None))

    def execute(self, context):
        """Move all nodes that are not muted; frames follow theirs."""
        arrange_tree(context.space_data.node_tree)
        return {"FINISHED"}


def arrange_tree(tree):
    """Give the nodes new places; reroutes are not needed any more in a clear graph, but stay where they are."""
    nodes = {uid: tree.nodes[name] for name, uid in node_uids(tree).items()}
    places = arrange(read_tree(tree), lambda uid: (nodes[uid].width, node_height(nodes[uid])))
    for uid, place in places.items():
        nodes[uid].location_absolute = place


def imported(scene, data: dict, name: str) -> list[str]:
    """Make a tree of the systems in the data of an import; call it before the objects are made.

    Zones that get their air from it lose the text with the names of their air loops, which the export would ignore.

    Returns:
        Messages for the user.
    """
    from ...core.hvac.compiler import served_by_air
    from ...core.hvac.reader import listed
    from ..panels.inspector import get_item, template_schedule

    reading = data.get("hvac")
    if reading is None:
        return []
    messages = reading.messages()
    if not reading.spec.nodes:
        return messages
    active = scene.zonal.hvac_tree
    tree = bpy.data.node_groups.new(name, TREE)
    adopt(tree)
    insert(tree, reading.spec)
    if active is not None:
        messages.append(f"HVAC: '{tree.name}' was added as a variant, '{active.name}' is still the exported system")
    served = served_by_air(reading.spec)
    for item in data["objects"]:
        if item["props"].get("thermalZoneName") in served:
            item["props"].pop("airLoopHVACNames", None)
    missing = [
        s
        for s in reading.schedules
        if get_item(scene, "ScheduleConstant", s) is None and template_schedule(scene, s) is None
    ]
    if missing:
        messages.append(f"HVAC: add the file as a template, the systems use its schedules: {listed(missing)}")
    return messages


def insert(tree, spec) -> list[str]:
    """Add a specification without places to a tree, arranged and selected, below the nodes that are there.

    Returns:
        The types that are unknown and left out.
    """
    old = [n for n in tree.nodes if n.bl_idname != "NodeFrame"]
    bottom = min((n.location_absolute.y - node_height(n) for n in old), default=None)
    right = max((n.location_absolute.x + n.width for n in old), default=0.0)
    unknown = write_tree(spec, tree)
    for n in tree.nodes:
        n.select = False
    nodes = {uid: tree.nodes[name] for name, uid in node_uids(tree).items() if tree.nodes[name] not in old}
    places = arrange(spec, lambda uid: (nodes[uid].width, node_height(nodes[uid])) if uid in nodes else (0, 0))
    edge = max((x + nodes[u].width for u, (x, _y) in places.items() if u in nodes), default=0.0)
    top = max((y for _x, y in places.values()), default=0.0)
    dx, dy = (right - edge, bottom - 2 * GAP - top) if old else (0.0, 0.0)
    for uid, (x, y) in places.items():
        if uid in nodes:
            nodes[uid].location, nodes[uid].select = (x + dx, y + dy), True
    changed(tree)
    return unknown


CLASSES = (
    NODE_OT_zonal_hvac_partner,
    NODE_OT_zonal_hvac_zone,
    NODE_OT_zonal_hvac_arrange,
    SCENE_OT_zonal_hvac_new,
    SCENE_OT_zonal_hvac_edit,
)


def register():
    """Register the operators."""
    for c in CLASSES:
        bpy.utils.register_class(c)


def unregister():
    """Undo `register`."""
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
