"""Check Model: list what is wrong with the rooms and select it (imports bpy); the checks are in `core/rooms/model_check.py`."""

from __future__ import annotations

import json
import textwrap

import bpy
from bpy.props import FloatProperty

from ...core import schema
from ...core.osm.gbxml_same_room import SAME_ROOM_KEY
from ...core.rooms.model_check import KINDS, Surface, check
from ...i18n import pgettext
from ..data import session
from ..icons import ik
from ..widgets import PRIMARY_SCALE
from .surface_ops import _surface_type, _world_polygon, is_loose, space_collection


def finding_picked(self, context):
    """Clicking a row selects the objects of the problem."""
    if context.mode != "OBJECT" or not 0 <= self.finding_index < len(self.findings):
        return
    for ob in context.selected_objects:
        ob.select_set(False)
    first = None
    for name in json.loads(self.findings[self.finding_index].objects):
        ob = context.scene.objects.get(name)
        if ob is not None and ob.visible_get():
            ob.select_set(True)
            first = first or ob
    if first is not None:
        context.view_layer.objects.active = first


def _collect(context):
    """``(surfaces, openings, shells)`` of the scene in metres."""
    from .rebuild import _stored_shells

    scale = context.scene.unit_settings.scale_length or 1.0  # metres per Blender unit
    surfaces, openings = [], []
    for ob in context.scene.objects:
        if ob.type != "MESH" or is_loose(ob) or len(ob.data.polygons) != 1:
            continue
        kind, space = _surface_type(ob, ob.data.polygons[0]), space_collection(ob)
        props = ob.zonal
        opening = kind in schema.SUBSURFACE_TYPES
        if not space or not (opening or kind in schema.BASE_SURFACE_TYPES):
            continue
        same_room = SAME_ROOM_KEY in ob and props.outsideBoundaryCondition == "Adiabatic"
        (openings if opening else surfaces).append(
            Surface(
                ob.name,
                space,
                [tuple(c * scale for c in p) for p in _world_polygon(ob, ob.data.polygons[0])],
                adjacent=props.adjacentSurface.name if props.adjacentSurface else "",
                parent=props.parentSurface.name if props.parentSurface else "",
                same_room=same_room,
            )
        )
    shells = {
        name: {
            "faces": [[tuple(c * scale for c in p) for p in f] for f in shell["faces"]],
            "area": shell["area"] * scale**2,
        }
        for name, shell in _stored_shells({s.space for s in surfaces}).items()
    }
    return surfaces, openings, shells


class OBJECT_OT_zonal_check_model(bpy.types.Operator):
    """List the problems of all rooms."""

    bl_idname = "object.zonal_check_model"
    bl_label = "Check Model"
    bl_description = (
        "List what is wrong with the rooms: missing floors, roofs and walls, gaps, overlaps, unmatched surfaces and "
        "openings. Nothing is changed"
    )
    bl_options = {"REGISTER"}

    gap: FloatProperty(
        name="Gap Distance",
        default=0.45,
        min=0.001,
        max=2.0,
        unit="LENGTH",
        description="Walls up to this distance from the floor edge count as beside it, not as missing. "
        "About the thickest wall",
    )

    @classmethod
    def poll(cls, context):
        """Object mode with something to check."""
        return context.mode == "OBJECT" and any(o.type == "MESH" for o in context.scene.objects)

    def execute(self, context):
        """Check and fill the list."""
        surfaces, openings, shells = _collect(context)
        if not surfaces:
            self.report({"WARNING"}, "No surfaces in spaces found")
            return {"CANCELLED"}
        found = check(surfaces, openings, shells, self.gap * (context.scene.unit_settings.scale_length or 1.0))
        st = session.state(context)
        st.finding_index = -1
        st.findings.clear()
        for f in found:
            row = st.findings.add()
            row.name, row.kind, row.size, row.other = f.space, f.kind, f.size, f.other
            row.cause, row.objects = f.cause or "NONE", json.dumps(f.objects)
        rooms = {s.space for s in surfaces}
        st.checked_rooms = len(rooms)
        faults = [f for f in found if f.kind != "SAME_ROOM"]  # a decision for the user, the room is closed
        st.clean_rooms = len(rooms - {f.space for f in faults} - {f.other for f in faults})
        st.findings_scene = context.scene.name
        self.report(
            {"WARNING" if found else "INFO"},
            f"{len(found)} problem(s); {st.clean_rooms} of {st.checked_rooms} rooms without problems",
        )
        return {"FINISHED"}


def _label(kind: str) -> tuple[str, str]:
    """Translated name and explanation of a kind of problem."""
    item = session.ZonalFinding.bl_rna.properties["kind"].enum_items[kind]
    return pgettext(item.name), pgettext(item.description)


class ZONAL_UL_findings(bpy.types.UIList):
    """Problems found by the last check."""

    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        """Draw problem, room and size."""
        row = layout.row(align=True)
        split = row.split(factor=0.42, align=True)
        split.label(text=_label(item.kind)[0], translate=False)
        split = split.split(factor=0.6, align=True)
        split.label(text=item.name, translate=False)
        size = split.row()
        size.alignment = "RIGHT"
        size.label(text=f"{item.size:.0f} {KINDS[item.kind]}" if item.size else "", translate=False)

    def filter_items(self, context, data, propname):
        """The filter field looks in the problem and the room."""
        rows = getattr(data, propname)
        text = self.filter_name.lower()
        if not text:
            return [], []
        show = [text in f"{_label(r.kind)[0]} {r.name} {r.other}".lower() for r in rows]
        return [self.bitflag_filter_item if s else 0 for s in show], []


class VIEW3D_PT_zonal_model_check(bpy.types.Panel):
    """Check Model and its results."""

    bl_idname = "VIEW3D_PT_zonal_model_check"
    bl_label = "Check Model"
    bl_space_type, bl_region_type, bl_category = "VIEW_3D", "UI", "Zonal"
    bl_parent_id = "VIEW3D_PT_zonal_modeling"

    @classmethod
    def poll(cls, context):
        """Object mode."""
        return context.mode == "OBJECT"

    def draw(self, context):
        """Button, list and explanation of the chosen problem."""
        layout = self.layout
        row = layout.row()
        row.scale_y = PRIMARY_SCALE
        row.operator(OBJECT_OT_zonal_check_model.bl_idname, **ik("check_model", "CHECKMARK"))
        st = session.state(context)
        if st.findings_scene != context.scene.name:
            return
        row = layout.split(factor=0.78)
        row.label(text="Rooms Without Problems", icon="INFO" if st.findings else "CHECKMARK")
        row.label(text=f"{st.clean_rooms} / {st.checked_rooms}", translate=False)
        if not st.findings:
            return
        layout.template_list("ZONAL_UL_findings", "", st, "findings", st, "finding_index", rows=8)
        if not 0 <= st.finding_index < len(st.findings):
            return
        item = st.findings[st.finding_index]
        lines = [_label(item.kind)[1]]
        if item.cause != "NONE":
            lines.append(pgettext(session.ZonalFinding.bl_rna.properties["cause"].enum_items[item.cause].name))
        width = max(24, int(getattr(context.region, "width", 300) / 7.5))
        col = layout.box().column(align=True)
        size = f", {item.size:.1f} {KINDS[item.kind]}" if item.size else ""
        col.label(text=f"{item.name}{size}", translate=False)
        if item.other:
            row = col.row()
            row.label(text="Other Room")
            row.label(text=item.other, translate=False)
        for text in lines:
            for line in textwrap.wrap(text, width):
                col.label(text=line, translate=False)


CLASSES = (OBJECT_OT_zonal_check_model, ZONAL_UL_findings, VIEW3D_PT_zonal_model_check)


def register():
    """Register the command, list and panel (after the Modeling panel)."""
    for c in CLASSES:
        bpy.utils.register_class(c)


def unregister():
    """Unregister them again."""
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
