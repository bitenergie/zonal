"""Ranges of the operation schemes: which boilers or chillers run at which load or weather (imports bpy).

The ranges are on the node (`node.ranges`, from low to high, the last one has no limit). Equipment is kept by the uid
of its node, so it can be renamed.
"""

from __future__ import annotations

import bpy
from bpy.props import BoolProperty, CollectionProperty, FloatProperty, IntProperty, StringProperty

from ...core.hvac import catalog as C
from ...core.hvac import sockets as S
from ...core.hvac.spec import RangeSpec, rounded
from ...core.hvac.topology import IDLE
from ...i18n import pgettext
from .tree import NodeOperator, changed

ALL = "ALL"  # choice of the menu that adds everything
STEPS = {"W": (10000.0, 10000.0), "°C": (10.0, 5.0), "%": (50.0, 10.0)}  # unit -> (first limit, distance to the next)


def _touched(self, context):
    """Update callback of the limits."""
    changed(self.id_data)


class ZonalHvacEquipment(bpy.types.PropertyGroup):
    """One component of a range."""

    uid: StringProperty(options={"HIDDEN"})


class ZonalHvacRange(bpy.types.PropertyGroup):
    """One range of an operation scheme."""

    limit: FloatProperty(name="Up to", description="Upper limit of the range", precision=1, update=_touched)
    equipment: CollectionProperty(type=ZonalHvacEquipment)


def unit(node) -> str:
    """Unit of the limits."""
    return C.types()[node.hvac_type].unit


def read_ranges(node) -> tuple[RangeSpec, ...]:
    """The ranges of a node for the specification; the last one is open."""
    last = len(node.ranges) - 1
    return tuple(
        RangeSpec(None if i == last else rounded(r.limit), tuple(e.uid for e in r.equipment))
        for i, r in enumerate(node.ranges)
    )


def write_ranges(node, ranges):
    """Replace the ranges of a node. One that ends at a limit is followed by an open one without equipment."""
    ranges = list(ranges)
    if not ranges or ranges[-1].limit is not None:
        ranges.append(RangeSpec())
    node.ranges.clear()
    for r in ranges:
        item = node.ranges.add()
        item.limit = r.limit or 0.0
        for uid in r.equipment:
            item.equipment.add().uid = uid


def candidates(node) -> list:
    """Nodes a scheme can switch: the equipment on the supply side of its loop."""
    found, todo = {}, [link.to_node for s in node.outputs for link in s.links]
    loop = next((n for n in map(_real, todo) if getattr(n, "hvac_type", "") == "PlantLoop"), None)
    todo = [loop.socket(S.SUPPLY)] if loop else []
    while todo:
        for link in sorted(todo.pop().links, key=lambda x: -x.multi_input_sort_id):
            source = link.from_node
            if source.name in found:
                continue
            found[source.name] = source
            key = link.from_socket.identifier  # a stream enters and leaves with the same key
            todo += [s for s in source.inputs if s.identifier == key or source.bl_idname == "NodeReroute"]
    types = C.types()
    return [
        n
        for n in found.values()
        if (t := types.get(getattr(n, "hvac_type", ""))) and t.role != C.SETPOINT and not n.hvac_type.startswith(IDLE)
    ]


def _real(node):
    """The node behind reroutes."""
    seen = set()
    while node.bl_idname == "NodeReroute" and node.name not in seen and node.outputs[0].links:
        seen.add(node.name)
        node = node.outputs[0].links[0].to_node
    return node


def choices(node, index: int) -> list:
    """Equipment that is not in a range yet."""
    there = {e.uid for e in node.ranges[index].equipment}
    return [n for n in candidates(node) if n.uid not in there]


class NODE_OT_zonal_hvac_range(NodeOperator, bpy.types.Operator):
    """Add or remove a range of an operation scheme."""

    bl_idname = "node.zonal_hvac_range"
    bl_label = "Add or Remove Range"
    bl_description = "Add a range above the last one, or remove this one"
    bl_options = {"REGISTER", "UNDO"}

    range: IntProperty(default=-1, options={"HIDDEN", "SKIP_SAVE"})

    def execute(self, context):
        """Without a number a range is added: it starts with the equipment of the one below."""
        node = self.target()
        if node is None or not hasattr(node, "ranges"):
            return {"CANCELLED"}
        ranges = list(read_ranges(node))
        if self.range < 0:
            first, step = STEPS[unit(node)]
            limit = rounded(node.ranges[-2].limit) + step if len(ranges) > 1 else first
            below = ranges[-1].equipment if ranges else ()
            ranges[-1:] = [RangeSpec(min(limit, C.types()[node.hvac_type].limits[1]), below), RangeSpec(None, below)]
        elif self.range < len(ranges) > 1:
            ranges.pop(self.range)
            ranges[-1] = RangeSpec(None, ranges[-1].equipment)
        else:
            return {"CANCELLED"}
        write_ranges(node, ranges)
        changed(node.id_data)
        return {"FINISHED"}


class NODE_OT_zonal_hvac_range_add(NodeOperator, bpy.types.Operator):
    """Add equipment to a range."""

    bl_idname = "node.zonal_hvac_range_add"
    bl_label = "Add Equipment"
    bl_description = "Add equipment from the supply side of the loop to this range. The first in the list has priority"
    bl_options = {"REGISTER", "UNDO"}

    range: IntProperty(options={"HIDDEN", "SKIP_SAVE"})
    equipment: StringProperty(options={"HIDDEN", "SKIP_SAVE"})

    def invoke(self, context, event):
        """Offer the equipment in a menu; a dynamic enum would not know the node yet."""
        if self.equipment:  # chosen in that menu
            return self.execute(context)
        node, index = self.target(), self.range
        nodes = choices(node, index) if node and index < len(node.ranges) else []
        if not nodes:
            self.report({"INFO"}, "No more equipment on the supply side of the loop")
            return {"CANCELLED"}
        entries = [(n.uid, n.title()) for n in nodes]
        if len(entries) > 1:
            entries.insert(0, (ALL, pgettext("All Equipment")))
        where = self.tree, self.node, index

        def draw(menu, context):
            for uid, title in entries:
                op = menu.layout.operator(self.bl_idname, text=title, translate=False)
                op.tree, op.node, op.range = where
                op.equipment = uid

        context.window_manager.popup_menu(draw, title=pgettext("Add Equipment"))
        return {"INTERFACE"}

    def execute(self, context):
        """Append one component or all."""
        node = self.target()
        if node is None or not self.range < len(node.ranges):
            return {"CANCELLED"}
        chosen = [n.uid for n in choices(node, self.range) if self.equipment in (ALL, n.uid)]
        for uid in chosen:
            node.ranges[self.range].equipment.add().uid = uid
        changed(node.id_data)
        return {"FINISHED"} if chosen else {"CANCELLED"}


class NODE_OT_zonal_hvac_range_edit(NodeOperator, bpy.types.Operator):
    """Move or remove equipment of a range."""

    bl_idname = "node.zonal_hvac_range_edit"
    bl_label = "Move or Remove Equipment"
    bl_description = "Move the equipment up, so it gets priority, or remove it from the range"
    bl_options = {"REGISTER", "UNDO"}

    range: IntProperty(options={"HIDDEN", "SKIP_SAVE"})
    index: IntProperty(options={"HIDDEN", "SKIP_SAVE"})
    remove: BoolProperty(options={"HIDDEN", "SKIP_SAVE"})

    def execute(self, context):
        """Change the list."""
        node = self.target()
        if node is None or not self.range < len(node.ranges):
            return {"CANCELLED"}
        equipment = node.ranges[self.range].equipment
        if not self.index < len(equipment):
            return {"CANCELLED"}
        if self.remove:
            equipment.remove(self.index)
        elif self.index:
            equipment.move(self.index, self.index - 1)
        changed(node.id_data)
        return {"FINISHED"}


def draw_ranges(node, layout):
    """A box for every range: its limit, its equipment by priority, and a menu to add some."""
    titles = {n.uid: n.title() for n in node.id_data.nodes if hasattr(n, "hvac_type")}
    last = len(node.ranges) - 1

    def button(row, idname, icon, **values):
        op = row.operator(idname, text="", icon=icon, emboss=False)
        op.tree, op.node = node.id_data.name, node.name
        for k, v in values.items():
            setattr(op, k, v)

    for i, r in enumerate(node.ranges):
        col = layout.box().column(align=True)
        row = col.row(align=True)
        if i < last:
            row.prop(r, "limit", text=f"{pgettext('Up to')} ({unit(node)})", translate=False)
        else:
            row.label(text=pgettext("Above") if last else pgettext("Always"), translate=False)
        if last:
            button(row, "node.zonal_hvac_range", "X", range=i)
        for j, e in enumerate(r.equipment):
            row = col.row(align=True)
            row.alert = e.uid not in titles
            row.label(text=f"{j + 1}. {titles.get(e.uid) or pgettext('Removed Node')}", translate=False)
            if j:
                button(row, "node.zonal_hvac_range_edit", "TRIA_UP", range=i, index=j)
            button(row, "node.zonal_hvac_range_edit", "REMOVE", range=i, index=j, remove=True)
        if not r.equipment:
            col.label(text="Nothing runs", icon="INFO")
        op = col.operator("node.zonal_hvac_range_add", text="Add Equipment", icon="ADD")
        op.tree, op.node, op.range = node.id_data.name, node.name, i
    op = layout.operator("node.zonal_hvac_range", text="Add Range", icon="ADD")
    op.tree, op.node = node.id_data.name, node.name


def follow_copies(tree):
    """Copied nodes get new identifiers: point the ranges of a copied tree to the copies."""
    nodes = [n for n in tree.nodes if hasattr(n, "hvac_type")]
    there = {n.uid for n in nodes}
    copies = {n.origin: n.uid for n in nodes if n.origin}
    for n in nodes:
        for r in getattr(n, "ranges", ()):
            for e in r.equipment:
                if e.uid not in there and e.uid in copies:
                    e.uid = copies[e.uid]


CLASSES = (NODE_OT_zonal_hvac_range, NODE_OT_zonal_hvac_range_add, NODE_OT_zonal_hvac_range_edit)


def register():
    """Register the commands; the property groups come with the nodes."""
    for c in CLASSES:
        bpy.utils.register_class(c)


def unregister():
    """Undo `register`."""
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
