"""HVAC panels in the sidebar of the 3D view and of the node editor (imports bpy)."""

from __future__ import annotations

import bpy

from ..panels.inspector import draw_design_days, get_item
from ..tabs import ZonalTab
from ..widgets import PRIMARY_SCALE
from .check import draw_check
from .tree import TREE


def weather_item(scene):
    """The weather file of the Inspector, None until it is set."""
    return get_item(scene, "WeatherFile", "Weather File")


def draw_tree_choice(layout, context):
    """The tree that is exported, with buttons for a new one."""
    layout.label(text="Exported System")
    layout.template_ID(context.scene.zonal, "hvac_tree", new="scene.zonal_hvac_new")


def draw_frequency(layout, context):
    """How often EnergyPlus reports the results of the systems."""
    row = layout.split(factor=0.4)
    row.label(text="Results")
    row.prop(context.scene.zonal, "hvac_frequency", text="")


class VIEW3D_PT_zonal_hvac(ZonalTab, bpy.types.Panel):
    """HVAC systems of the building."""

    bl_idname = "VIEW3D_PT_zonal_hvac"
    bl_label = "HVAC Systems"
    tab_key = "hvac"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        """Choose the tree and open the editor."""
        layout = self.layout
        draw_tree_choice(layout.column(), context)
        layout.operator("node.zonal_hvac_ready_made", text="Ready-Made System...", icon="PRESET")
        row = layout.row()
        row.scale_y = PRIMARY_SCALE
        row.operator("scene.zonal_hvac_edit", icon="NODETREE")
        draw_check(layout, context)
        draw_frequency(layout, context)
        draw_design_days(layout, weather_item(context.scene))


class NODE_PT_zonal_hvac(bpy.types.Panel):
    """The same choice next to the graph."""

    bl_space_type, bl_region_type, bl_category = "NODE_EDITOR", "UI", "Zonal"
    bl_idname = "NODE_PT_zonal_hvac"
    bl_label = "HVAC Systems"

    @classmethod
    def poll(cls, context):
        """Only in the HVAC editor."""
        return context.space_data.tree_type == TREE

    def draw(self, context):
        """Tell which tree is exported."""
        layout = self.layout
        draw_tree_choice(layout.column(), context)
        tree = context.space_data.node_tree
        if tree and tree != context.scene.zonal.hvac_tree:
            layout.label(text="This tree is a variant", icon="INFO")
        layout.operator("node.zonal_hvac_ready_made", text="Ready-Made System...", icon="PRESET")
        layout.operator("node.zonal_hvac_arrange", icon="ALIGN_JUSTIFY")
        draw_check(layout, context)
        draw_frequency(layout, context)


CLASSES = (VIEW3D_PT_zonal_hvac, NODE_PT_zonal_hvac)


def register():
    """Register the panels."""
    for c in CLASSES:
        bpy.utils.register_class(c)


def unregister():
    """Undo `register`."""
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
