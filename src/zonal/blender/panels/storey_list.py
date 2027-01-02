"""Storeys dropdown in the header of the 3D viewport: lock surface types, lock and hide building stories (bpy)."""

from __future__ import annotations

from typing import Any

import bpy
from bpy.app.translations import pgettext
from bpy.props import EnumProperty, StringProperty
from mathutils import Vector

from ...core import schema
from ...core.tools_core import AUX_COLLECTIONS
from ..data.surface_data import surface_type
from ..edit.surface_ops import _surface_type
from ..icons import ik
from .inspector import store_items
from .props import excluded_names, library_names

SURFACE_GROUPS = {  # surface type -> button of the top row
    "Wall": "WALL",
    "Floor": "FLOOR",
    "RoofCeiling": "ROOF",
    **{t: "DOOR" if "Door" in t else "WINDOW" for t in schema.SUBSURFACE_TYPES},
    **dict.fromkeys(schema.SHADING_TYPES, "SHADING"),
}


def type_objects(context) -> dict[str, list]:
    """Button of the top row -> its surfaces in the active view layer, in one pass as for `storey_objects`."""
    cols = (bpy.data.collections.get(n) for n in AUX_COLLECTIONS)
    loose = {ob.name for col in cols if col is not None for ob in col.objects}
    found: dict[str, list] = {group: [] for group in SURFACE_GROUPS.values()}
    for ob in context.view_layer.objects:
        if ob.type != "MESH" or ob.name in loose:
            continue
        kind = surface_type(ob)
        if not kind and len(ob.data.polygons) == 1:  # the export classifies it by its tilt
            kind = _surface_type(ob, ob.data.polygons[0])
        if group := SURFACE_GROUPS.get(kind):
            found[group].append(ob)
    return found


def storey_objects(context) -> dict[str, list]:
    """Building story of every space -> its objects in the active view layer, with the shading kept elsewhere.

    One pass for all storeys, as the open dropdown calls it on every redraw (`members_of` would scan per storey).
    """
    scene = context.scene
    names: dict[str, str] = {}  # object -> story
    for col in scene.collection.children_recursive:
        if (story := col.zonal.buildingStory) and col.name not in AUX_COLLECTIONS:
            for ob in col.objects:
                names.setdefault(ob.name, story)
    for ob in scene.collection.objects:  # objects outside any space keep the attribute themselves
        if isinstance(story := ob.get("buildingStoryName"), str) and story:
            names.setdefault(ob.name, story)
    found: dict[str, list] = {story: [] for story in names.values()}
    for ob in context.view_layer.objects:
        story = names.get(ob.name)
        if not story and (space := ob.zonal.shadingSpace) is not None and surface_type(ob) == "SpaceShading":
            story = space.zonal.buildingStory
        if story:
            found.setdefault(story, []).append(ob)
    return found


def _level(objects) -> float:
    """Lowest point of the meshes (approximate for tilted objects), to sort the storeys."""
    # Blender does not update `matrix_world` of objects that are hidden when the file is opened
    return min(
        (
            ((ob.matrix_world if ob.parent else ob.matrix_basis) @ Vector(ob.bound_box[0])).z
            for ob in objects
            if ob.type == "MESH" and ob.data.vertices
        ),
        default=float("-inf"),
    )


def storeys(context) -> list[tuple[str, list]]:
    """Every building story with its objects, the highest first; those without objects at the end."""
    found = storey_objects(context)
    scene = context.scene
    # not `category_names`: it looks up the space of every object collection (0.13 s with 400 spaces)
    unused = {*library_names(scene, "story"), *(i.name for i in store_items(scene, "BuildingStory"))}
    names = {*found, *unused.difference(excluded_names(scene, "story"))}
    return sorted(((n, found.get(n, [])) for n in sorted(names)), key=lambda s: _level(s[1]), reverse=True)


def is_selectable(objects) -> bool:
    """Whether at least one of the objects can be selected in the viewport."""
    return any(not ob.hide_select for ob in objects)


def is_shown(objects) -> bool:
    """Whether at least one of the objects is not hidden in the active view layer."""
    return any(not ob.hide_get() for ob in objects)


def toggle_selectable(objects) -> None:
    """Lock the objects if any can be selected, else unlock all."""
    lock = is_selectable(objects)
    for ob in objects:
        if lock and ob.select_get():
            ob.select_set(False)
        ob.hide_select = lock


class _StoreyToggle:
    """Shared logic of the two buttons of a storey."""

    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        """Only in object mode."""
        return context.mode == "OBJECT"

    def execute(self, context):
        """Switch all objects of the storey."""
        objects = storey_objects(context).get(self.name)
        if not objects:
            self.report({"WARNING"}, "No objects belong to it")
            return {"CANCELLED"}
        self.toggle(objects)
        return {"FINISHED"}


class OBJECT_OT_zonal_storey_selectable(_StoreyToggle, bpy.types.Operator):
    """Lock or unlock the selection of a storey."""

    bl_idname = "object.zonal_storey_selectable"
    bl_label = "Storey Selectable"
    bl_description = "Allow or prevent selecting the objects of this storey in the viewport"

    name: StringProperty(options={"HIDDEN"})

    def toggle(self, objects):
        """Lock or unlock the objects."""
        toggle_selectable(objects)


class OBJECT_OT_zonal_storey_visible(_StoreyToggle, bpy.types.Operator):
    """Hide or show a storey."""

    bl_idname = "object.zonal_storey_visible"
    bl_label = "Storey Visible"
    bl_description = "Show or hide the objects of this storey in the viewport. Hidden storeys are still exported"

    name: StringProperty(options={"HIDDEN"})

    def toggle(self, objects):
        """Hide the objects if any is shown, else show all."""
        hide = is_shown(objects)
        for ob in objects:
            ob.hide_set(hide)


class OBJECT_OT_zonal_type_selectable(bpy.types.Operator):
    """Lock or unlock the selection of all surfaces of a type."""

    bl_idname = "object.zonal_type_selectable"
    bl_label = "Surface Type Selectable"
    bl_options = {"REGISTER", "UNDO"}

    group: EnumProperty(
        name="Surface Type",
        items=[
            ("WALL", "Walls", "Allow or prevent selecting walls in the viewport"),
            ("FLOOR", "Floors", "Allow or prevent selecting floors in the viewport"),
            ("ROOF", "Roofs and Ceilings", "Allow or prevent selecting roofs and ceilings in the viewport"),
            ("WINDOW", "Windows", "Allow or prevent selecting windows, skylights and daylight tubes in the viewport"),
            ("DOOR", "Doors", "Allow or prevent selecting doors, glass doors and overhead doors in the viewport"),
            ("SHADING", "Shading", "Allow or prevent selecting site, building and space shading in the viewport"),
        ],
        options={"HIDDEN"},
    )

    @classmethod
    def poll(cls, context):
        """Only in object mode."""
        return context.mode == "OBJECT"

    @classmethod
    def description(cls, context, properties):
        """One text per type."""
        return pgettext(properties.bl_rna.properties["group"].enum_items[properties.group].description)

    def execute(self, context):
        """Switch all surfaces of the type."""
        objects = type_objects(context)[self.group]
        if not objects:
            self.report({"WARNING"}, "No surfaces of this type in the model")
            return {"CANCELLED"}
        toggle_selectable(objects)
        return {"FINISHED"}


class VIEW3D_PT_zonal_storeys(bpy.types.Panel):
    """The list of storeys, opened from the viewport header."""

    bl_idname = "VIEW3D_PT_zonal_storeys"
    bl_label = "Storeys"
    bl_description = "Lock surface types, lock or hide the building stories of the model"
    bl_space_type, bl_region_type = "VIEW_3D", "HEADER"
    bl_ui_units_x = 11

    def draw(self, context):
        """A button per surface type (pressed = selectable), then a row per storey: name, selectable, visible."""
        lay = self.layout
        types = lay.row(align=True)
        for group, objects in type_objects(context).items():
            cell = types.row(align=True)
            cell.enabled = bool(objects)
            cell.operator(
                OBJECT_OT_zonal_type_selectable.bl_idname,
                text="",
                depress=bool(objects) and is_selectable(objects),
                **ik(f"type_{group.lower()}", "RESTRICT_SELECT_OFF"),
            ).group = group
        lay.label(text="Storeys")
        rows = storeys(context)
        if not rows:
            lay.label(text="No building stories in the model", icon="INFO")
            return
        col = lay.column(align=True)
        for name, objects in rows:
            row = col.row(align=True)
            row.enabled = bool(objects)
            row.label(text=name, translate=False)
            on = is_selectable(objects) or not objects
            icon = "RESTRICT_SELECT_OFF" if on else "RESTRICT_SELECT_ON"
            row.operator(OBJECT_OT_zonal_storey_selectable.bl_idname, text="", icon=icon, emboss=False).name = name
            icon = "HIDE_OFF" if is_shown(objects) or not objects else "HIDE_ON"
            row.operator(OBJECT_OT_zonal_storey_visible.bl_idname, text="", icon=icon, emboss=False).name = name


def draw_header(layout, context):
    """The dropdown in the viewport header; its buttons work in object mode only."""
    # the panel is missing if another add-on kept a reference to `_draw_xform` after `unregister`
    if context.mode == "OBJECT" and hasattr(bpy.types, VIEW3D_PT_zonal_storeys.bl_idname):
        layout.popover(VIEW3D_PT_zonal_storeys.bl_idname, text="Storeys", **ik("inspector_hierarchy", "OUTLINER"))


_blender_draw_xform: Any = None  # Blender's own function while the dropdown is registered


def _draw_xform(layout, context):
    """Blender's transform settings (orientation, pivot, snapping, proportional editing), then the dropdown."""
    _blender_draw_xform(layout, context)
    draw_header(layout, context)


CLASSES = (
    OBJECT_OT_zonal_storey_selectable,
    OBJECT_OT_zonal_storey_visible,
    OBJECT_OT_zonal_type_selectable,
    VIEW3D_PT_zonal_storeys,
)


def register():
    """Register the classes and add the dropdown to the viewport header.

    `VIEW3D_HT_header.append` can only add to the right end, so the function that draws the centre is wrapped.
    """
    global _blender_draw_xform
    for c in CLASSES:
        bpy.utils.register_class(c)
    header = bpy.types.VIEW3D_HT_header
    if header.draw_xform_template is not _draw_xform:
        _blender_draw_xform = header.draw_xform_template
        header.draw_xform_template = staticmethod(_draw_xform)


def unregister():
    """Undo `register`."""
    header = bpy.types.VIEW3D_HT_header
    if header.draw_xform_template is _draw_xform:  # else another add-on wrapped it later: leave its function in place
        header.draw_xform_template = staticmethod(_blender_draw_xform)
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
