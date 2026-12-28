"""Modeling panels of the Zonal sidebar tab (imports bpy)."""

from __future__ import annotations

import bpy
from bpy.props import EnumProperty

from ..icons import PanelIcon, ik
from ..widgets import button_grid, field_row


class SCENE_OT_zonal_zone_per_space(bpy.types.Operator):
    """Give every space its own thermal zone."""

    bl_idname = "scene.zonal_zone_per_space"
    bl_label = "Zone per Space"
    bl_description = "Give every space its own thermal zone (named like the space)"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        """Name each space's zone after the space, on the objects and in the Inspector store."""
        from ..edit.surface_ops import is_loose
        from .inspector import get_item
        from .results import _space_of

        scene = context.scene
        spaces = {sp for ob in scene.objects if ob.type == "MESH" and not is_loose(ob) and (sp := _space_of(ob))}
        for sp in spaces:  # the zone is a space attribute: stored on the space
            item = get_item(scene, "Space", sp)
            if item is not None:
                item.thermalZone = sp
        self.report({"INFO"}, f"{len(spaces)} space(s): one thermal zone each")
        return {"FINISHED"}


class _ZonalPanel:
    """Location of the panels in the Zonal sidebar tab."""

    bl_space_type, bl_region_type, bl_category = "VIEW_3D", "UI", "Zonal"


class VIEW3D_PT_zonal_modeling(PanelIcon, _ZonalPanel, bpy.types.Panel):
    """Geometry modeling tools."""

    zonal_icon = "panel_modeling"
    bl_label = "Modeling"
    bl_idname = "VIEW3D_PT_zonal_modeling"

    def draw(self, context):
        """Draw the Info Tool button."""
        self.layout.operator("view3d.zonal_info_tool", **ik("model_info", "INFO"))


class VIEW3D_PT_zonal_modeling_matching(_ZonalPanel, bpy.types.Panel):
    """Surface matching, separating and joining faces."""

    bl_label = "Surface"
    bl_idname = "VIEW3D_PT_zonal_modeling_matching"
    bl_parent_id = "VIEW3D_PT_zonal_modeling"

    def draw(self, context):
        """Draw the match scope, the matching modes, Separate Faces and Join Faces."""
        lay, sc = self.layout, context.scene
        field_row(lay, "Scope").prop(sc, "zonal_match_scope", expand=True)
        col = lay.column(align=True)
        grid = button_grid(col)
        for parent, mode, label in (
            (grid, "MATCH", "Match"),
            (grid, "UNMATCH", "Unmatch"),
            (col, "INTERSECT", "Intersect"),
        ):
            op = parent.operator("object.zonal_match_surfaces", text=label)
            op.mode, op.scope = mode, sc.zonal_match_scope
        col.operator("object.zonal_separate_faces", **ik("model_separate_faces", "MOD_EXPLODE"))
        row = lay.row(align=True)
        row.operator("object.zonal_separate_faces", **ik("model_separate_faces", "MOD_EXPLODE"))
        row.operator("object.zonal_join_faces", icon="AUTOMERGE_ON")


class VIEW3D_PT_zonal_modeling_loose(_ZonalPanel, bpy.types.Panel):
    """Loose geometry and sub surface projection."""

    bl_label = "Subsurface"
    bl_idname = "VIEW3D_PT_zonal_modeling_loose"
    bl_parent_id = "VIEW3D_PT_zonal_modeling"

    def draw(self, context):
        """Draw the loose geometry operators."""
        col = self.layout.column(align=True)
        grid = button_grid(col)
        op = grid.operator(
            "object.zonal_project_loose", text="Project Selected", **ik("model_project_loose", "MOD_SHRINKWRAP")
        )
        op.scope = "SELECTED"
        op = grid.operator(
            "object.zonal_project_loose", text="Project All", **ik("model_project_loose", "MOD_SHRINKWRAP")
        )
        op.scope = "ALL"
        col.operator("object.zonal_to_loose", **ik("model_to_loose", "MESH_PLANE"))


CLASSES = (
    SCENE_OT_zonal_zone_per_space,
    VIEW3D_PT_zonal_modeling,
    VIEW3D_PT_zonal_modeling_matching,
    VIEW3D_PT_zonal_modeling_loose,
)


def register():
    """Register the classes and the match scope."""
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.Scene.zonal_match_scope = EnumProperty(
        name="Scope",
        items=[("SELECTED", "Selection", "Pairs with at least one selected surface"), ("ALL", "Entire Model", "")],
        default="SELECTED",
    )


def unregister():
    """Undo `register`."""
    del bpy.types.Scene.zonal_match_scope
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
