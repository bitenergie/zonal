"""Add a ready-made HVAC system for some zones to the tree (imports bpy)."""

from __future__ import annotations

import textwrap
import uuid

import bpy
from bpy.props import EnumProperty

from ...core.hvac import ready_made
from ...i18n import pgettext
from .. import preferences
from . import zones as Z
from .check import shown_tree
from .ops import insert

SELECTED = "SELECTED"
MANY = 10  # air loops of a system with one per zone, above which the dialog warns

_items: list[tuple] = []  # Blender needs the strings of a dynamic enum to stay alive


def _sources(self, context):
    """The selection, then what *Fill Zones* offers."""
    _items[:] = [
        (SELECTED, pgettext("Selected Rooms"), pgettext("The zones of what is selected in the 3D view")),
        *Z.source_items(context.scene),
    ]
    return _items


def zones_from(context, source: str) -> list[str]:
    """The zones a source stands for."""
    if source == SELECTED:
        return Z.selected_zones(context)
    return Z.zones_from(context.scene, source, shown_tree(context))


class NODE_OT_zonal_hvac_ready_made(bpy.types.Operator):
    """Add one of the usual systems, complete with its loops."""

    bl_idname = "node.zonal_hvac_ready_made"
    bl_label = "Add Ready-Made System"
    bl_description = (
        "Add a complete HVAC system for a choice of zones: the ten system types of ASHRAE 90.1 Appendix G and four "
        "with an outdoor air system. Everything can be changed afterwards"
    )
    bl_options = {"REGISTER", "UNDO"}

    system: EnumProperty(
        name="System",
        items=[(str(s.number), s.label, s.note, s.number) for s in ready_made.SYSTEMS],
        default="7",
    )
    source: EnumProperty(name="Zones", items=_sources)

    def invoke(self, context, event):
        """Ask for the system; the selected rooms come first if there are any."""
        self.source = SELECTED if Z.selected_zones(context) else Z.FREE
        return context.window_manager.invoke_props_dialog(self, width=420)

    def draw(self, context):
        """The two choices and what they lead to."""
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False
        system = ready_made.BY_NUMBER[int(self.system)]
        layout.prop(self, "system")
        col = layout.column(align=True)
        for line in textwrap.wrap(pgettext(system.note), 60):
            col.label(text=line, translate=False)
        layout.prop(self, "source")
        count = len(zones_from(context, self.source))
        row = layout.row()
        row.alert = not count
        row.label(text=f"{count} {pgettext('Zones')}", icon="HOME", translate=False)
        if system.per_zone and count > MANY:
            layout.label(text="Every zone gets an air loop of its own", icon="ERROR")

    def execute(self, context):
        """Let OpenStudio make the system and draw it below what is there."""
        zones = zones_from(context, self.source)
        if not zones:
            self.report({"WARNING"}, "No zones found")
            return {"CANCELLED"}
        try:
            preferences.load_openstudio()
            import openstudio

            spec = ready_made.make(openstudio, int(self.system), zones, f"{uuid.uuid4().hex[:8]}-")
        except Exception as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        tree = shown_tree(context)
        if tree is None:
            bpy.ops.scene.zonal_hvac_new()
            tree = context.scene.zonal.hvac_tree
        insert(tree, spec)
        self.report({"INFO"}, f"{ready_made.BY_NUMBER[int(self.system)].label}: {len(zones)} zone(s)")
        return {"FINISHED"}


def register():
    """Register the operator."""
    bpy.utils.register_class(NODE_OT_zonal_hvac_ready_made)


def unregister():
    """Undo `register`."""
    bpy.utils.unregister_class(NODE_OT_zonal_hvac_ready_made)
