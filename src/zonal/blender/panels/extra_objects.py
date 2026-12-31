"""Panel Extra Objects: texts with OpenStudio and EnergyPlus objects the export adds (imports bpy)."""

from __future__ import annotations

from pathlib import Path

import bpy
from bpy.props import BoolProperty, IntProperty, PointerProperty, StringProperty
from bpy_extras.io_utils import ImportHelper

from ...core.osm import extra_objects
from ...i18n import pgettext
from ..icons import ik
from ..preferences import load_openstudio
from ..tabs import ZonalTab

SHOWN = 6  # problems of one text in the panel
HINT = "! OpenStudio (OS:...) or EnergyPlus objects, as in an .osm or .idf file\n"


def refresh(scene, item) -> None:
    """Read a text again: contents, problems and the names for the library."""
    from .props import sync_library_from_templates

    if item.text is not None:
        found = extra_objects.read(load_openstudio(), [(item.text.name, item.text.as_string())])
        item.summary = extra_objects.summary(found)
        item.problems = "\n".join(p.removeprefix(f"{item.text.name}: ") for p in found.problems)
    else:
        item.summary = item.problems = ""
    sync_library_from_templates(scene)


def _changed(self, context):
    """Another text was chosen."""
    try:
        refresh(self.id_data, self)
    except Exception as e:  # OpenStudio cannot be loaded
        self.problems = str(e)


class ZonalExtraText(bpy.types.PropertyGroup):
    """A text whose objects the export adds."""

    use: BoolProperty(name="Use", description="Add the objects of this text on export", default=True)
    text: PointerProperty(
        name="Text",
        type=bpy.types.Text,
        description="Text with OpenStudio or EnergyPlus objects",
        update=_changed,
    )
    summary: StringProperty()
    problems: StringProperty()


def _add(op, context, name: str, content: str):
    """Make a text and list it."""
    text = bpy.data.texts.new(name)
    text.write(content)
    text.cursor_set(0)
    item = context.scene.zonal.extra.add()
    item.text = text
    if item.summary:
        op.report({"INFO"}, f"{text.name}: {item.summary}")
    return {"FINISHED"}


class SCENE_OT_zonal_extra_paste(bpy.types.Operator):
    """Add the objects in the clipboard."""

    bl_idname = "scene.zonal_extra_paste"
    bl_label = "Paste Objects"
    bl_description = "Add the OpenStudio or EnergyPlus objects in the clipboard, as copied from an .osm or .idf file"
    bl_options = {"REGISTER", "UNDO"}

    text: StringProperty(options={"HIDDEN", "SKIP_SAVE"})

    def execute(self, context):
        """Make a text of the clipboard."""
        text = self.text or context.window_manager.clipboard
        if not extra_objects.has_objects(text):
            self.report({"ERROR"}, "No OpenStudio or EnergyPlus objects in the clipboard")
            return {"CANCELLED"}
        return _add(self, context, "Extra Objects", text)


class SCENE_OT_zonal_extra_new(bpy.types.Operator):
    """Add an empty text."""

    bl_idname = "scene.zonal_extra_new"
    bl_label = "New Text"
    bl_description = "Add an empty text to write objects into"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        """Make the text and show it."""
        _add(self, context, "Extra Objects", HINT)
        show(context, context.scene.zonal.extra[-1].text)
        return {"FINISHED"}


class SCENE_OT_zonal_extra_open(bpy.types.Operator, ImportHelper):
    """Add the objects of a file."""

    bl_idname = "scene.zonal_extra_open"
    bl_label = "Open Objects"
    bl_description = "Add all objects of a text file. The file is copied into the .blend and not read again"
    bl_options = {"REGISTER", "UNDO"}

    filter_glob: StringProperty(default="*.idf;*.osm;*.txt;*.inc", options={"HIDDEN"})

    def execute(self, context):
        """Make a text of the file."""
        path = Path(bpy.path.abspath(self.filepath))
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        if not extra_objects.has_objects(text):
            self.report({"ERROR"}, "No OpenStudio or EnergyPlus objects in the file")
            return {"CANCELLED"}
        return _add(self, context, path.name, text)


class _Entry:
    """An operator for one text of the list."""

    bl_options = {"REGISTER", "UNDO"}

    index: IntProperty(options={"HIDDEN", "SKIP_SAVE"})

    def item(self, context):
        """The entry, None if it is gone."""
        extra = context.scene.zonal.extra
        return extra[self.index] if 0 <= self.index < len(extra) else None


class SCENE_OT_zonal_extra_remove(_Entry, bpy.types.Operator):
    """Take a text out of the list."""

    bl_idname = "scene.zonal_extra_remove"
    bl_label = "Remove Objects"
    bl_description = "Do not add these objects any more. The text itself stays in the Text Editor"

    def execute(self, context):
        """Remove the entry."""
        if self.item(context) is None:
            return {"CANCELLED"}
        context.scene.zonal.extra.remove(self.index)
        return {"FINISHED"}


class SCENE_OT_zonal_extra_check(_Entry, bpy.types.Operator):
    """Read a text again."""

    bl_idname = "scene.zonal_extra_check"
    bl_label = "Check Objects"
    bl_description = "Read the text again after a change: list its objects and problems, and its names in the library"

    def execute(self, context):
        """Read it."""
        item = self.item(context)
        if item is None or item.text is None:
            return {"CANCELLED"}
        try:
            refresh(context.scene, item)
        except Exception as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        return {"FINISHED"}


def show(context, text) -> None:
    """Show a text in an open Text Editor, else in a new window."""
    if bpy.app.background or context.window is None:
        return
    areas = [a for w in context.window_manager.windows for a in w.screen.areas]
    area = next((a for a in areas if a.type == "TEXT_EDITOR"), None)
    if area is None:
        bpy.ops.wm.window_new()
        area = context.window_manager.windows[-1].screen.areas[0]
        area.type = "TEXT_EDITOR"
    area.spaces.active.text = text


class SCENE_OT_zonal_extra_edit(_Entry, bpy.types.Operator):
    """Show a text."""

    bl_idname = "scene.zonal_extra_edit"
    bl_label = "Edit Objects"
    bl_description = "Show the text in the Text Editor"
    bl_options = {"REGISTER"}

    def execute(self, context):
        """Show it."""
        item = self.item(context)
        if item is None or item.text is None:
            return {"CANCELLED"}
        show(context, item.text)
        return {"FINISHED"}


class VIEW3D_PT_zonal_extra_objects(ZonalTab, bpy.types.Panel):
    """The texts and what is in them."""

    bl_label = "Extra Objects"
    bl_idname = "VIEW3D_PT_zonal_extra_objects"
    bl_parent_id = "VIEW3D_PT_zonal_library"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        """Draw the buttons and one block per text."""
        lay, extra = self.layout, context.scene.zonal.extra
        row = lay.row(align=True)
        row.operator("scene.zonal_extra_paste", text="Paste", icon="PASTEDOWN")
        row.operator("scene.zonal_extra_open", text="Open…", icon="FILEBROWSER")
        row.operator("scene.zonal_extra_new", text="New", icon="ADD")
        for i, item in enumerate(extra):
            col = lay.column(align=True)
            row = col.row(align=True)
            row.prop(item, "use", text="")
            row.prop(item, "text", text="")
            if item.text is not None:
                row.operator("scene.zonal_extra_edit", text="", icon="GREASEPENCIL").index = i
                row.operator("scene.zonal_extra_check", text="", icon="FILE_REFRESH").index = i
            row.operator("scene.zonal_extra_remove", text="", **ik("template_clear", "X")).index = i
            sub = col.column(align=True)
            sub.active = item.use
            if item.summary:
                sub.label(text=item.summary, translate=False)
            problems = item.problems.splitlines()
            for text in problems[:SHOWN]:
                sub.label(text=text, icon="ERROR", translate=False)
            if len(problems) > SHOWN:
                sub.label(text=f"{len(problems) - SHOWN} {pgettext('more problems')}", translate=False)


CLASSES = (
    ZonalExtraText,
    SCENE_OT_zonal_extra_paste,
    SCENE_OT_zonal_extra_new,
    SCENE_OT_zonal_extra_open,
    SCENE_OT_zonal_extra_remove,
    SCENE_OT_zonal_extra_check,
    SCENE_OT_zonal_extra_edit,
    VIEW3D_PT_zonal_extra_objects,
)


def register():
    """Register the classes; `Scene.zonal.extra` belongs to the Inspector's store."""
    for c in CLASSES:
        bpy.utils.register_class(c)


def unregister():
    """Undo `register`."""
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
