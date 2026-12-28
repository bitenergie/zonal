"""Check Model: list what is wrong with the model and select it (imports bpy).

The checks of the rooms are in `core/rooms/model_check.py`, those of the file formats in `core/osm/format_check.py`.
"""

from __future__ import annotations

import json
import textwrap
from collections import defaultdict

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty

from ...core import schema
from ...core.osm import format_check
from ...core.osm.gbxml_same_room import SAME_ROOM_KEY
from ...core.rooms.model_check import FROM_FILE, KINDS, Finding, Surface, check
from ...i18n import pgettext
from ..data import session
from ..icons import ik
from ..widgets import PRIMARY_SCALE, field
from .surface_ops import _surface_type, _world_polygon, is_loose, space_collection

UNITS = {**KINDS, **format_check.KINDS}
SEVERITY_ICONS = {"ERROR": "CANCEL", "WARNING": "ERROR", "INFO": "INFO"}


def _check_for():
    """What to check for: property of the command and of the scene."""
    return EnumProperty(
        name="Check For",
        description="What the model has to be good for. A file format is checked by building the model in memory; "
        "no file is written",
        items=[
            ("BLENDER", "Blender Model", "Only the rooms as they are in Blender. Fast, and needs no OpenStudio"),
            ("OSM", "OpenStudio", "Also what the export repairs or leaves out, thermal zones and constructions"),
            ("IDF", "EnergyPlus", "Also what EnergyPlus needs to run, and messages of the EnergyPlus translator"),
            ("GBXML", "gbXML", "Also what a valid gbXML file needs, and messages of the gbXML translator"),
            ("SDD", "SDD", "Also what gets into an SDD file, and messages of the SDD translator"),
        ],
    )


def _compare():
    """Whether to compare with the imported file: property of the command and of the scene."""
    return BoolProperty(
        name="Compare With Imported gbXML",
        default=False,
        description="Also list where the rooms differ from the gbXML file they were imported from. "
        "Changes made since then count as differences too",
    )


def has_import_data(scene) -> bool:
    """Whether room shells or surfaces with the same room on both sides came with an imported gbXML file."""
    from .rebuild import SHELL_KEY

    return any(SHELL_KEY in c for c in scene.collection.children_recursive) or any(
        SAME_ROOM_KEY in o for o in scene.objects
    )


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


def _collect(context, compare: bool):
    """``(surfaces, openings, shells, unread)`` of the scene in metres.

    `unread` are the meshes with several faces, by space. Shells and the same room on both sides describe the imported
    gbXML file, not the scene: they only count with `compare`.
    """
    from .rebuild import _stored_shells

    scale = context.scene.unit_settings.scale_length or 1.0  # metres per Blender unit
    surfaces, openings, unread = [], [], defaultdict(list)
    for ob in context.scene.objects:
        if ob.type != "MESH" or is_loose(ob) or not ob.data.polygons:
            continue
        kind, space = _surface_type(ob, ob.data.polygons[0]), space_collection(ob)
        props = ob.zonal
        opening = kind in schema.SUBSURFACE_TYPES
        if not space or not (opening or kind in schema.BASE_SURFACE_TYPES):
            continue
        if len(ob.data.polygons) > 1:
            unread[space].append(ob.name)
            continue
        same_room = compare and SAME_ROOM_KEY in ob and props.outsideBoundaryCondition == "Adiabatic"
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
    stored = _stored_shells({s.space for s in surfaces}) if compare else {}
    shells = {
        name: {
            "faces": [[tuple(c * scale for c in p) for p in f] for f in shell["faces"]],
            "area": shell["area"] * scale**2,
        }
        for name, shell in stored.items()
    }
    return surfaces, openings, shells, unread


def _check_format(context, fmt: str, found) -> list:
    """Findings for a file format; the scene stays as it is."""
    from .. import preferences
    from ..io.exporters import build_options, export_targets, scene_faces

    try:
        preferences.load_openstudio()
        overrides = export_targets(context, False)
        opts = build_options(context, overrides, scale=context.scene.unit_settings.scale_length or 1.0)
        faces = scene_faces(context, overrides, opts.scale, sync=False)
    except Exception as e:  # without OpenStudio, or with a broken template
        return [Finding("BUILD_FAILED", "", severity="ERROR", message=str(e))]
    return format_check.check_format(faces, opts, fmt.lower(), found)


class OBJECT_OT_zonal_check_model(bpy.types.Operator):
    """List the problems of all rooms."""

    bl_idname = "object.zonal_check_model"
    bl_label = "Check Model"
    bl_description = (
        "List what is wrong with the rooms: missing floors, roofs and walls, gaps, overlaps, unmatched surfaces and "
        "openings, and what a file format makes of the model. Nothing is changed"
    )
    bl_options = {"REGISTER"}

    check_for: _check_for()
    compare: _compare()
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
        surfaces, openings, shells, unread = _collect(context, self.compare)
        if not surfaces and not unread:
            self.report({"WARNING"}, "No surfaces in spaces found")
            return {"CANCELLED"}
        found = check(surfaces, openings, shells, self.gap * (context.scene.unit_settings.scale_length or 1.0))
        # the missing part of such a room can be in the mesh that was not read
        found = [f for f in found if f.space not in unread or f.kind not in format_check.OPEN]
        found += [Finding("MULTI_FACE", space, 0.0, names) for space, names in unread.items()]
        if self.check_for != "BLENDER":
            found += _check_format(context, self.check_for, found)
        severities, kinds = list(SEVERITY_ICONS), list(UNITS)
        found.sort(key=lambda f: (severities.index(f.severity), kinds.index(f.kind), -f.size, f.space))
        st = session.state(context)
        st.finding_index = -1
        st.findings.clear()
        for f in found:
            row = st.findings.add()
            row.name, row.kind, row.size, row.other = f.space, f.kind, f.size, f.other
            row.cause, row.objects = f.cause or "NONE", json.dumps(f.objects)
            row.severity, row.message = f.severity, f.message
        rooms = {s.space for s in surfaces} | set(unread)
        st.checked_rooms = len(rooms)
        faults = [f for f in found if f.severity != "INFO"]
        st.clean_rooms = len(rooms - {f.space for f in faults} - {f.other for f in faults})
        st.findings_scene = context.scene.name
        self.report(
            {"WARNING" if found else "INFO"},
            f"{len(found)} problem(s); {st.clean_rooms} of {st.checked_rooms} rooms without problems",
        )
        return {"FINISHED"}


def _label(kind: str) -> tuple[str, str]:
    """Translated name and explanation of a kind of problem; those of the imported file are marked."""
    item = session.ZonalFinding.bl_rna.properties["kind"].enum_items[kind]
    return pgettext(item.name) + (" (gbXML)" if kind in FROM_FILE else ""), pgettext(item.description)


class ZONAL_UL_findings(bpy.types.UIList):
    """Problems found by the last check."""

    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        """Draw problem, room and size."""
        row = layout.row(align=True)
        split = row.split(factor=0.55, align=True)
        split.label(text=_label(item.kind)[0], translate=False, icon=SEVERITY_ICONS[item.severity])
        split = split.split(factor=0.6, align=True)
        if item.name:
            split.label(text=item.name, translate=False)
        else:
            split.label(text="Whole Model")
        size = split.row()
        size.alignment = "RIGHT"
        size.label(text=f"{item.size:.0f} {UNITS[item.kind]}" if item.size else "", translate=False)

    def filter_items(self, context, data, propname):
        """The filter field looks in the problem and the room."""
        rows = getattr(data, propname)
        text = self.filter_name.lower()
        if not text:
            return [], []
        show = [text in f"{_label(r.kind)[0]} {r.name} {r.other} {r.message}".lower() for r in rows]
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
        """Options, button, list and explanation of the chosen problem."""
        layout, scene = self.layout, context.scene
        field(layout, scene, "zonal_check_for")
        if has_import_data(scene):
            layout.prop(scene, "zonal_check_compare")
        row = layout.row()
        row.scale_y = PRIMARY_SCALE
        op = row.operator(OBJECT_OT_zonal_check_model.bl_idname, **ik("check_model", "CHECKMARK"))
        op.check_for, op.compare = scene.zonal_check_for, scene.zonal_check_compare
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
        if item.message:
            lines.append(item.message)
        width = max(24, int(getattr(context.region, "width", 300) / 7.5))
        col = layout.box().column(align=True)
        col.label(text=_label(item.kind)[0], translate=False)  # the list may cut it off
        size = f", {item.size:.1f} {UNITS[item.kind]}" if item.size else ""
        if item.name:
            col.label(text=f"{item.name}{size}", translate=False)
        else:
            col.label(text="Whole Model")
        if item.other:
            row = col.row()
            row.label(text="Other Room")
            row.label(text=item.other, translate=False)
        if item.kind in FROM_FILE:
            col.label(text="Compared with the imported gbXML file")
        for text in lines:
            for line in textwrap.wrap(text, width):
                col.label(text=line, translate=False)


CLASSES = (OBJECT_OT_zonal_check_model, ZONAL_UL_findings, VIEW3D_PT_zonal_model_check)


def register():
    """Register the command, list and panel (after the Modeling panel) and the options of the scene."""
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.Scene.zonal_check_for = _check_for()
    bpy.types.Scene.zonal_check_compare = _compare()


def unregister():
    """Unregister them again."""
    del bpy.types.Scene.zonal_check_for, bpy.types.Scene.zonal_check_compare
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
