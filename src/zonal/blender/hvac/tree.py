"""Node tree and sockets of the HVAC editor (imports bpy).

The identifiers of the tree, the nodes and the sockets are part of saved files: never rename them.
"""

from __future__ import annotations

from collections.abc import Callable

import bpy
from bpy.props import StringProperty

from ...core.hvac import sockets as S

TREE = "ZonalHvacTree"
SOCKETS = {
    S.AIR: "ZonalSocketAir",
    S.WATER: "ZonalSocketWater",
    S.ZONES: "ZonalSocketZones",
    S.PART: "ZonalSocketPart",
    S.CONTROL: "ZonalSocketControl",
    S.REFRIGERANT: "ZonalSocketRefrigerant",
    S.SCHEDULE: "ZonalSocketSchedule",
}
COLOURS = {
    S.AIR: (0.45, 0.8, 0.95, 1.0),
    S.WATER: (0.1, 0.3, 0.9, 1.0),
    S.ZONES: (0.3, 0.75, 0.35, 1.0),
    S.PART: (0.6, 0.6, 0.6, 1.0),
    S.CONTROL: (0.9, 0.6, 0.15, 1.0),
    S.REFRIGERANT: (0.75, 0.35, 0.8, 1.0),
    S.SCHEDULE: (0.95, 0.9, 0.4, 1.0),
}
DELAY = 0.05  # seconds until the listeners run

_changed: set[str] = set()  # names of the trees that changed since the listeners ran
LISTENERS: list[Callable] = []  # called with every changed tree, outside of Blender's own update


def is_hvac(tree) -> bool:
    """Whether a node tree is one of ours."""
    return tree is not None and tree.bl_idname == TREE


def trees() -> list:
    """All HVAC trees of the file, variants included."""
    return [t for t in bpy.data.node_groups if is_hvac(t)]


def sources(socket, seen=()) -> list[tuple]:
    """``(node, output key)`` an input is linked to, top first; through reroutes and muted nodes to the real one."""
    out = []
    for link in sorted(socket.links, key=lambda x: -x.multi_input_sort_id):
        node, key = link.from_node, link.from_socket.identifier
        if link.is_muted or node.name in seen:
            continue
        if node.bl_idname == "NodeReroute":
            out += sources(node.inputs[0], (*seen, node.name))
        elif node.mute:  # as if the component was not there
            same = next((s for s in node.inputs if s.identifier == key), None)
            out += sources(same, (*seen, node.name)) if same else []
        else:
            out.append((node, key))
    return out


def changed(tree):
    """Note that a tree changed. Blender allows no changes during its update, so the listeners run a little later."""
    _changed.add(tree.name)
    if not bpy.app.timers.is_registered(run_listeners):
        bpy.app.timers.register(run_listeners, first_interval=DELAY)


def run_listeners():
    """Tell the listeners about the changed trees; what they change themselves is told in a next round."""
    names = list(_changed)
    _changed.clear()
    for name in names:
        tree = bpy.data.node_groups.get(name)
        if is_hvac(tree):
            for listener in LISTENERS:
                listener(tree)
    return DELAY if _changed else None


class ZonalHvacTree(bpy.types.NodeTree):
    """HVAC systems of the building"""

    bl_idname = TREE
    bl_label = "Zonal HVAC"
    bl_icon = "MOD_FLUIDSIM"

    def update(self):
        """Called by Blender after nodes or links changed."""
        changed(self)


class NodeOperator:
    """An operator on one node: buttons on nodes know neither the active node nor, in tests, the editor."""

    tree: StringProperty(options={"HIDDEN", "SKIP_SAVE"})
    node: StringProperty(options={"HIDDEN", "SKIP_SAVE"})

    def target(self):
        """The node, None if it is gone."""
        tree = bpy.data.node_groups.get(self.tree)
        return tree.nodes.get(self.node) if is_hvac(tree) else None


def _socket_class(medium: str) -> type:
    """The socket class of a medium; only equal classes can be linked."""

    def draw(self, context, layout, node, text):
        """Draw the name, the number of links and the plug button of an empty input."""
        if medium == S.SCHEDULE:
            from .schedules import draw_socket  # lazy: it needs the sockets

            draw_socket(self, layout, node, text)
            return
        if self.is_multi_input and len(self.links) > 1:
            text = f"{text} ({len(self.links)})"
        if self.is_output or self.is_linked or not getattr(node, "partner", None) or not node.partner(self.identifier):
            layout.label(text=text, translate=False)
        else:
            row = layout.row(align=True)
            row.label(text=text, translate=False)
            op = row.operator("node.zonal_hvac_partner", text="", icon="PLUGIN", emboss=False)
            op.tree, op.node, op.socket = self.id_data.name, node.name, self.identifier

    attrs = {
        "__doc__": f"Socket of the HVAC editor: {medium}",
        "bl_idname": SOCKETS[medium],
        "bl_label": medium.title(),
        "draw": draw,
        "draw_color_simple": classmethod(lambda cls: COLOURS[medium]),
    }
    return type(SOCKETS[medium], (bpy.types.NodeSocket,), attrs)


CLASSES = (*(_socket_class(m) for m in SOCKETS), ZonalHvacTree)


def register():
    """Register the sockets and the tree."""
    for c in CLASSES:
        bpy.utils.register_class(c)


def unregister():
    """Undo `register`."""
    if bpy.app.timers.is_registered(run_listeners):
        bpy.app.timers.unregister(run_listeners)
    _changed.clear()
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
