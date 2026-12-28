"""Ask for an export after the .blend was saved (imports bpy)."""

from __future__ import annotations

import os

import bpy
from bpy.app.handlers import persistent
from bpy.props import BoolProperty, EnumProperty, StringProperty

from .. import preferences
from .exporters import OPTION_KEYS, _ExportOptions

EXTENSIONS = {  # allowed file extensions per format, the default first
    "osm": (".osm",),
    "gbxml": (".xml", ".gbxml"),
    "idf": (".idf",),
    "sdd": (".xml", ".sdd"),
}
SDD_MARK = "_sdd"  # gbXML and SDD are both .xml: keeps their files apart

_pending: tuple[str, str] | None = None  # saved .blend and scene the timer asks for
_dialog = None  # the last dialog; a freed operator raises ReferenceError


def path_for_format(path: str, fmt: str) -> str:
    """`path` with the extension of `fmt`; an SDD file also gets `SDD_MARK`, and other formats lose it."""
    stem, ext = os.path.splitext(path)
    ext = ext.lower()
    if not any(ext in known for known in EXTENSIONS.values()):
        stem, ext = path, ""  # a dot in the name, no extension
    if ext in EXTENSIONS["sdd"]:
        stem = stem.removesuffix(SDD_MARK)
    if fmt == "sdd":
        stem += SDD_MARK
    return stem + EXTENSIONS[fmt][0]


def _checked_path(path: str, fmt: str) -> str:
    """`path` as typed by the user, with an extension that fits `fmt`."""
    if not bpy.path.basename(path) or os.path.splitext(path)[1].lower() in EXTENSIONS[fmt]:
        return path
    return path_for_format(path, fmt)


def _on_format(self, context):
    """Adapt the file name to the chosen format."""
    if bpy.path.basename(self.filepath):
        self.filepath = path_for_format(self.filepath, self.format)


class SCENE_OT_zonal_export_after_save(_ExportOptions, bpy.types.Operator):
    """Dialog after saving: format and file of the export, with the options of the last one."""

    bl_idname = "scene.zonal_export_after_save"
    bl_label = "Export Model?"
    bl_description = "Export the scene to the format and file of the last export, or to a new one"
    bl_options = {"INTERNAL"}

    format: EnumProperty(
        name="Format",
        items=[
            ("osm", "OpenStudio Model (.osm)", ""),
            ("gbxml", "gbXML (.xml)", ""),
            ("idf", "EnergyPlus (.idf)", ""),
            ("sdd", "SDD (.xml)", ""),
        ],
        update=_on_format,
    )
    filepath: StringProperty(name="File", subtype="FILE_PATH", options={"PATH_SUPPORTS_BLEND_RELATIVE"})
    untranslated: BoolProperty(options={"HIDDEN"})

    def writer_format(self) -> str:
        """The chosen format; an IDF stays untranslated if the last one was."""
        return "idf_untranslated" if self.format == "idf" and self.untranslated else self.format

    def invoke(self, context, event):
        """Fill in the last export of the scene, else a file next to the .blend, and open the dialog."""
        global _dialog
        last = context.scene.zonal_export
        self.format = last.format.partition("_")[0] or "osm"
        self.untranslated = last.format == "idf_untranslated"
        for key in OPTION_KEYS:
            setattr(self, key, getattr(last, key))
        self.filepath = last.filepath
        if not last.filepath or not os.path.isdir(os.path.dirname(bpy.path.abspath(last.filepath))):
            stem = os.path.splitext(bpy.path.basename(bpy.data.filepath))[0] or "untitled"
            self.filepath = path_for_format(f"//{stem}.osm", self.format)
        _dialog = self
        return context.window_manager.invoke_props_dialog(self, width=420, confirm_text="Export")

    def check(self, context):
        """Correct the extension after an edit and redraw the note about an existing file."""
        path = _checked_path(self.filepath, self.format)
        if path != self.filepath:
            self.filepath = path
        return True

    def draw(self, context):
        """Format, file and a note if the file exists."""
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False
        layout.prop(self, "format")
        layout.prop(self, "filepath")
        if os.path.isfile(bpy.path.abspath(_checked_path(self.filepath, self.format))):
            layout.label(text="This file exists and will be overwritten", icon="ERROR")

    def execute(self, context):
        """Export like the File menu does."""
        if not bpy.path.basename(self.filepath):
            self.report({"ERROR"}, "Enter a file name")
            return {"CANCELLED"}
        self.filepath = _checked_path(self.filepath, self.format)
        return super().execute(context)


def _interactive() -> bool:
    return not bpy.app.background


def _same_file(a: str, b: str) -> bool:
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def _dialog_open() -> bool:
    try:
        return _dialog is not None and bool(_dialog.bl_idname)
    except ReferenceError:  # Blender has freed the operator: the dialog is closed
        return False


def _ask():
    """Timer: open the dialog in a window that still shows the saved scene."""
    global _pending
    pending, _pending = _pending, None
    if pending is None or _dialog_open():
        return
    path, scene = pending
    if not bpy.data.filepath or not _same_file(path, bpy.data.filepath):
        return
    for window in bpy.context.window_manager.windows:
        if window.scene.name == scene and not window.screen.is_temporary:
            with bpy.context.temp_override(window=window):
                bpy.ops.scene.zonal_export_after_save("INVOKE_DEFAULT")
            return


@persistent
def _save_post(path, _dummy=None):
    """Ask for an export shortly after a save: a handler cannot open a dialog itself.

    `path` is the written file. For a copy (*Save Copy*, the backups of the measures) it is not the open file.
    """
    global _pending
    p = preferences.prefs()
    if p is None or not p.ask_export_after_save or not _interactive() or not _same_file(path, bpy.data.filepath):
        return
    scene = bpy.context.scene
    if not any(ob.type == "MESH" for ob in scene.objects):
        return
    _pending = path, scene.name
    if not bpy.app.timers.is_registered(_ask):
        bpy.app.timers.register(_ask, first_interval=0.1)


def register():
    """Register the dialog and the save handler."""
    bpy.utils.register_class(SCENE_OT_zonal_export_after_save)
    if _save_post not in bpy.app.handlers.save_post:
        bpy.app.handlers.save_post.append(_save_post)


def unregister():
    """Undo `register` and drop a waiting question."""
    global _pending, _dialog
    if _save_post in bpy.app.handlers.save_post:
        bpy.app.handlers.save_post.remove(_save_post)
    if bpy.app.timers.is_registered(_ask):
        bpy.app.timers.unregister(_ask)
    _pending = _dialog = None
    bpy.utils.unregister_class(SCENE_OT_zonal_export_after_save)
