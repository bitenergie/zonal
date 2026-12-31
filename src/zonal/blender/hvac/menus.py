"""Add and Swap menu of the HVAC editor: one sub menu per group (imports bpy)."""

from __future__ import annotations

import bpy
from bl_ui.node_add_menu import AddNodeMenu, SwapNodeMenu

from . import nodes as N
from .schedules import NODE as SCHEDULE_NODE
from .tree import TREE


def _menu(group: str, base: type, kind: str) -> type:
    """The menu of a group for adding or swapping nodes."""

    def draw(self, context):
        """One entry per node type."""
        for cls in N.NODE_CLASSES.values():
            if cls.hvac_group == group:
                self.node_operator(self.layout, cls.bl_idname, translate=False)

    name = f"NODE_MT_zonal_hvac_{kind}_{group.lower().replace(' ', '_')}"
    return type(name, (base,), {"bl_idname": name, "bl_label": group, "__doc__": f"{group}.", "draw": draw})


ADD = tuple(_menu(g, AddNodeMenu, "add") for g in N.GROUPS)
SWAP = tuple(_menu(g, SwapNodeMenu, "swap") for g in N.GROUPS)
CLASSES = (*ADD, *SWAP)


def _draw(layout, context, menus):
    """The sub menus of the groups, and Blender's menu for frames and reroutes."""
    if context.space_data.tree_type != TREE:
        return
    for menu, (_colour, icon) in zip(menus, N.GROUPS.values()):
        layout.menu(menu.bl_idname, icon=icon)


def draw_add(self, context):
    """Entries of the Add menu."""
    if context.space_data.tree_type == TREE:
        self.layout.operator_context = "INVOKE_DEFAULT"
        self.layout.operator("node.zonal_hvac_ready_made", text="Ready-Made System...", icon="PRESET")
        self.layout.separator()
    _draw(self.layout, context, ADD)
    if context.space_data.tree_type == TREE:
        self.node_operator(self.layout, SCHEDULE_NODE)
        self.layout.separator()
        for idname in ("NodeFrame", "NodeReroute"):
            self.node_operator(self.layout, idname)


def draw_swap(self, context):
    """Entries of the Swap menu."""
    _draw(self.layout, context, SWAP)


def register():
    """Register the menus and add them to those of Blender."""
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.NODE_MT_add.append(draw_add)
    bpy.types.NODE_MT_swap.append(draw_swap)


def unregister():
    """Undo `register`."""
    bpy.types.NODE_MT_swap.remove(draw_swap)
    bpy.types.NODE_MT_add.remove(draw_add)
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
