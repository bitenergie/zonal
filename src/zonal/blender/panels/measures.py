"""Measures panel: run OpenStudio measures from a Blender sidebar panel (imports bpy).

Category dropdown -> measure dropdown -> arguments -> Run. The OpenStudio CLI runs the measure on the model of the scene
(or an .osm file); the result is saved as an .osm, optionally opened in a second Blender, or replaces the objects of the
active file after a backup. Finding and running measures is in the bpy-free `measures_core`.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import textwrap
import zlib
from datetime import datetime
from pathlib import Path

import bpy
from bpy.props import BoolProperty, CollectionProperty, EnumProperty, IntProperty, PointerProperty, StringProperty

from ...core import measures_core as mc
from ...core import scripts_core as sc
from ...core.export_measures import ExportMeasures, Step
from ...i18n import pgettext
from .. import preferences
from ..icons import ik
from ..tabs import ZonalTab
from ..widgets import BUTTON_SCALE, field, field_row, split_column
from . import scripts

ALL = "ALL"
LOG_TEXT = "Zonal Measure Log"
_items_cache: dict = {}  # Blender keeps only a pointer to enum item lists: hold them here
_found: list[mc.Measure] | None = None  # None: not searched yet


# --- the measures on disk --------------------------------------------------------------------


def forget_measures():
    """Search again the next time the panel is drawn."""
    global _found
    _found = None


def measure_folders() -> list[Path]:
    """The folder of the preferences, then the folders of the OpenStudio Application."""
    p = preferences.prefs()
    own = [Path(bpy.path.abspath(p.measures_folder))] if p is not None and p.measures_folder else []
    return own + mc.default_folders()


def all_measures() -> list[mc.Measure]:
    """The measures found on disk; searches on the first call."""
    global _found
    if _found is None:
        preferences.load_openstudio()
        _found = mc.find_measures(measure_folders())
    return _found


def _search_soon():
    """Timer: search outside of drawing, then show the result."""
    try:
        all_measures()
    except Exception as e:
        global _found
        _found = []
        print(f"Zonal: cannot list the measures: {e}")
    for win in bpy.context.window_manager.windows:
        for area in win.screen.areas:
            area.tag_redraw()


def _number(key: str) -> int:
    """A stable enum number: measures come and go, and a .blend stores the number."""
    return (zlib.crc32(key.encode()) & 0x7FFFFFFF) or 1


def _category_items(self, context):
    """Enum items of the measure categories."""
    names = sorted({m.category for m in _found or []})
    items = [(ALL, "All", "Every measure", 0), *((n, n, "", _number(n)) for n in names)]
    _items_cache["category"] = items
    return items


def _measure_items(self, context):
    """Enum items of the measures in the chosen category."""
    category = self.category
    items = [("NONE", "Choose a measure", "", 0)]
    items += [(m.uid, m.title, m.description, _number(m.uid)) for m in _found or [] if category in (ALL, m.category)]
    _items_cache["measure"] = items
    return items


def current_measure(s) -> mc.Measure | None:
    """The measure selected in the panel or listed for the export."""
    return next((m for m in _found or [] if m.uid == s.measure), None)


# --- settings --------------------------------------------------------------------------------


def set_arguments(s, args: list[mc.MeasureArg], keep: bool = False):
    """Fill the argument list (`keep`: carry over the values already entered)."""
    old = {a.key: a.value() for a in s.args} if keep else {}
    s.args.clear()
    for a, d in zip(args, mc.arg_defs(args), strict=True):
        item = s.args.add()
        item.name = item.key = d.key
        item.label, item.type = d.label, d.type
        item.required, item.model_dependent, item.source_type = a.required, a.model_dependent, a.type
        if d.type == "choice":
            item.choices_json = scripts.choices_text(d.choices)
        item.set_value(d.default)
        if d.key in old:
            try:
                item.set_value(old[d.key])
            except (TypeError, ValueError):  # the argument has another type now
                pass


def _on_category(self, context):
    """Update callback: drop a measure of another category."""
    m = current_measure(self)
    if m is None or self.category not in (ALL, m.category):
        self.measure = "NONE"


def _on_measure(self, context):
    """Update callback: list the arguments of the new measure."""
    m = current_measure(self)
    set_arguments(self, m.args if m is not None else [])
    self.status = ""


class ZonalMeasuresSettings(bpy.types.PropertyGroup):
    """State of the Measures panel."""

    category: EnumProperty(name="Category", description="Kind of measure", items=_category_items, update=_on_category)
    measure: EnumProperty(name="Measure", description="Measure to run", items=_measure_items, update=_on_measure)
    args: CollectionProperty(type=scripts.ZonalScriptArg)
    source: EnumProperty(
        name="Input",
        description="Model the measure runs on",
        items=[
            ("SCENE", "Scene", "Build the model from the OpenStudio objects of this scene"),
            ("FILE", "OSM File", "Load an existing .osm file"),
        ],
        default="SCENE",
    )
    input_path: StringProperty(name="Input .osm", subtype="FILE_PATH", options={"PATH_SUPPORTS_BLEND_RELATIVE"})
    output: EnumProperty(
        name="Result",
        description="What happens with the changed model",
        items=[
            ("FILE", "Save as .osm", "Write the changed model to a new .osm file and leave the scene untouched"),
            (
                "SCENE",
                "Update Active File",
                "Replace the scene's OpenStudio objects with the changed model. HVAC systems are not imported",
            ),
        ],
        default="FILE",
    )
    output_path: StringProperty(
        name="Output .osm",
        subtype="FILE_PATH",
        options={"PATH_SUPPORTS_BLEND_RELATIVE"},
        description="File to write; empty: a new file next to the .blend, named after the measure",
    )
    open_window: BoolProperty(
        name="Open in New Blender",
        description="Start a second Blender with the changed model. This one stays as it is",
    )
    status: StringProperty()


# --- running ---------------------------------------------------------------------------------


def _cli() -> Path:
    """The OpenStudio CLI of the linked application."""
    p = preferences.prefs()
    app = bpy.path.abspath(p.openstudio_app_path) if p is not None and p.openstudio_app_path else ""
    cli = mc.cli_path(app)
    if cli is None:
        raise RuntimeError(
            "Measures run in the OpenStudio Application: set its executable in the add-on preferences"
            if not app
            else f"No OpenStudio CLI found next to '{app}'"
        )
    return cli


def _work_folder(name: str) -> Path:
    """Folder `name` next to the .blend, or in the temp folder while the file is unsaved."""
    base = Path(bpy.data.filepath).parent if bpy.data.filepath else Path(tempfile.gettempdir()) / "zonal"
    return base / name if name else base


def _stem() -> str:
    return Path(bpy.data.filepath).stem if bpy.data.filepath else "untitled"


def _source(context, s):
    """The input model with the scene objects it was built from, and the folders its weather file may be in."""
    if s.source == "SCENE":
        return scripts._scene_model(context), [_work_folder("")]
    preferences.load_openstudio()
    path = Path(bpy.path.abspath(s.input_path)) if s.input_path else None
    if path is None or not path.is_file():
        raise RuntimeError("Choose an existing .osm file as input")
    src = scripts.Source(
        model=scripts._load_model(str(path)), replace_objs=[], handles=set(), spaces=set(), space_of={}
    )
    return src, [path.parent, path.parent / path.stem, path.parent / path.stem / "files"]


def save_backup() -> Path | None:
    """Copy of the active file as it is now, None when the preferences turn backups off."""
    p = preferences.prefs()
    if p is not None and not p.backup_active_file:
        return None
    folder = _work_folder("zonal_backups")
    folder.mkdir(parents=True, exist_ok=True)
    path = mc.backup_path(folder, _stem())
    bpy.ops.wm.save_as_mainfile(filepath=str(path), copy=True, check_existing=False)
    if not path.is_file():
        raise RuntimeError(f"could not write the backup '{path}'")
    mc.prune_backups(folder, _stem(), p.backup_keep if p is not None else 5)
    return path


# runs in the new Blender: an empty file with the model, which is also the template (constructions, schedules, ...)
_NEW_BLENDER = """
import bpy
bpy.ops.wm.read_homefile(use_empty=True)
bpy.ops.import_scene.openstudio_osm(filepath={path!r})
bpy.context.scene.zonal.template_path = {path!r}
"""


def export_measures(context, out: Path) -> ExportMeasures | None:
    """The measures of the list for an export to `out`, None without any.

    Only measures in the folders of the user run: a .blend of someone else cannot bring its own.

    Raises:
        RuntimeError: A measure is not found.
    """
    items = [i for i in context.scene.zonal_export_measures if i.use]
    if not items:
        return None
    all_measures()
    steps = []
    for item in items:
        measure = current_measure(item)
        if measure is None:
            raise RuntimeError(
                f"The measure '{item.title}' is not in your measure folders: install it or switch it off"
            )
        steps.append(Step(measure, [_core_arg(a) for a in item.args], {a.key: a.value() for a in item.args}))
    return ExportMeasures(_cli(), steps, [_work_folder(""), out.parent], out.parent / f"{out.stem}_measures")


def open_in_new_blender(path: Path):
    """Start a separate Blender process that imports the .osm."""
    subprocess.Popen([bpy.app.binary_path, "--python-expr", _NEW_BLENDER.format(path=str(path))])


class SCENE_OT_zonal_measures_search(bpy.types.Operator):
    """Search the measure folders again."""

    bl_idname = "scene.zonal_measures_search"
    bl_label = "Reload Measures"
    bl_description = "Search the measure folders again (OpenStudio/Measures, BCL and the folder in the preferences)"

    def execute(self, context):
        """List the measures on disk."""
        forget_measures()
        try:
            n = len(all_measures())
        except ImportError as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        self.report({"INFO"}, f"{n} measures found")
        return {"FINISHED"}


class SCENE_OT_zonal_measure_arguments(bpy.types.Operator):
    """Read the arguments for the current model."""

    bl_idname = "scene.zonal_measure_arguments"
    bl_label = "Refresh Arguments"
    bl_description = "Let the measure list its arguments for the input model, e.g. the constructions to choose from"

    index: IntProperty(default=-1, options={"HIDDEN", "SKIP_SAVE"})  # of the list for the export, else the panel

    def execute(self, context):
        """Ask the OpenStudio CLI for the arguments, keeping entered values."""
        listed, panel = context.scene.zonal_export_measures, context.scene.zonal_measures
        s = listed[self.index] if 0 <= self.index < len(listed) else panel
        try:
            all_measures()
            m = current_measure(s)
            if scripts.scripts_disabled() or m is None:
                raise RuntimeError("No measure selected")
            cli = _cli()
            src = _source(context, s)[0] if s == panel else scripts._scene_model(context)
            with tempfile.TemporaryDirectory(prefix="zonal_measure_", ignore_cleanup_errors=True) as work:
                args = mc.compute_arguments(cli, m, src.model, Path(work))
        except Exception as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        set_arguments(s, args, keep=True)
        return {"FINISHED"}


class SCENE_OT_zonal_run_measure(bpy.types.Operator):
    """Run the selected OpenStudio measure."""

    bl_idname = "scene.zonal_run_measure"
    bl_label = "Run Measure"
    bl_description = "Run the selected OpenStudio measure on the model (Esc cancels)"
    bl_options = {"REGISTER", "UNDO"}

    def invoke(self, context, event):
        """Start the measure and keep Blender responsive while it runs."""
        if not self._start(context):
            return {"CANCELLED"}
        wm = context.window_manager
        self._timer = wm.event_timer_add(0.2, window=context.window)
        wm.modal_handler_add(self)
        context.workspace.status_text_set("Running the measure (Esc: cancel)")
        return {"RUNNING_MODAL"}

    def modal(self, context, event):
        """Wait for the CLI; the scene cannot be edited meanwhile, as the result may replace it."""
        if event.type == "ESC" and event.value == "PRESS":
            self._run.cancel()
            self._end_modal(context)
            self._clean_up()
            context.scene.zonal_measures.status = "Cancelled"
            return {"CANCELLED"}
        if event.type != "TIMER" or self._run.running():
            return {"RUNNING_MODAL"}
        self._end_modal(context)
        return self._finish(context)

    def execute(self, context):
        """Run the measure and wait for it."""
        return self._finish(context) if self._start(context) else {"CANCELLED"}

    def cancel(self, context):
        """Blender ends the operator (e.g. on quitting): stop the CLI."""
        self._run.cancel()
        self._end_modal(context)
        self._clean_up()

    def _end_modal(self, context):
        context.window_manager.event_timer_remove(self._timer)
        context.workspace.status_text_set(None)

    def _clean_up(self):
        shutil.rmtree(self._work, ignore_errors=True)

    def _start(self, context) -> bool:
        """Build the input model and start the CLI."""
        s = context.scene.zonal_measures
        self._work = Path(tempfile.mkdtemp(prefix="zonal_measure_"))
        try:
            if scripts.scripts_disabled():
                raise RuntimeError("OpenStudio scripts are disabled in the add-on preferences")
            all_measures()
            self._measure = current_measure(s)
            if self._measure is None:
                raise RuntimeError("No measure selected")
            if self._measure.kind != mc.MODEL:
                raise RuntimeError("This measure only runs with an export")
            cli = _cli()
            if s.output == "FILE" and s.source == "FILE" and s.output_path and _same_file(s.input_path, s.output_path):
                raise RuntimeError("The output file is the input file: choose another name")
            self._source, folders = _source(context, s)
            model = self._source.model
            values = {a.key: a.value() for a in s.args}
            arguments = mc.run_values([_core_arg(a) for a in s.args], values, model)
            # systems the scene itself describes (air loop names) come back with the import
            self._hvac = mc.hvac_count(model) if s.source == "SCENE" else 0
            self._weather = mc.WeatherGuard(model, folders)
            self._run = mc.MeasureRun(cli, self._measure, model, arguments, self._work)
        except Exception as e:
            self._clean_up()
            self.report({"ERROR"}, str(e))
            s.status = "Failed"
            return False
        if self._weather.missing:
            self.report({"WARNING"}, f"Weather file not found, running without it: {self._weather.missing}")
        s.status = "Running…"
        return True

    def _finish(self, context):
        """Report the messages of the measure and bring its result to a file or the scene."""
        s = context.scene.zonal_measures
        try:
            result = self._run.result()
            self._write_log(result)
            for level, text in result.messages[:15]:
                self.report({level}, text)
            title = self._measure.title
            if result.status == "Fail":
                raise RuntimeError(f"{title} failed, see the text '{LOG_TEXT}'")
            if result.status == "NA":
                s.status = f"{title}: not applicable, nothing changed"
                self.report({"WARNING"}, s.status)
                return {"CANCELLED"}
            self._keep_files()
            model = scripts._load_model(str(result.osm))
            new_weather = self._weather.restore(model)
            s.status = self._to_file(s, model) if s.output == "FILE" else self._to_scene(context, model, new_weather)
            self.report({"INFO"}, s.status)
            return {"FINISHED"}
        except Exception as e:
            s.status = "Failed"
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        finally:
            self._clean_up()
            scripts._redraw_all(context)

    def _keep_files(self):
        """Save the files the measure wrote, which would be deleted with the work folder."""
        stamp = datetime.now().strftime(mc.STAMP)
        try:
            kept = mc.keep_files(self._work, _work_folder("zonal_measures") / f"{_stem()}_{self._measure.name}_{stamp}")
        except OSError as e:  # e.g. a full disk: the changed model is still worth having
            self.report({"WARNING"}, f"Could not keep the files of the measure: {e}")
            return
        if kept is not None:
            self.report({"INFO"}, f"Files of the measure: {kept}")

    def _write_log(self, result):
        """Keep messages and CLI output in a text of the file."""
        text = bpy.data.texts.get(LOG_TEXT) or bpy.data.texts.new(LOG_TEXT)
        text.clear()
        lines = [f"{self._measure.title}: {result.status}", str(self._measure.folder), ""]
        lines += [f"{level}: {t}" for level, t in result.messages]
        text.write("\n".join([*lines, "", result.log]))

    def _to_file(self, s, model) -> str:
        """Save the changed model, open it in a second Blender if asked to; returns the status text."""
        if s.output_path:
            path = Path(bpy.path.abspath(s.output_path)).with_suffix(".osm")
        else:
            path = mc.free_path(_work_folder("") / f"{_stem()}_{self._measure.name}.osm")
        _save_model(model, path)
        if s.open_window:
            open_in_new_blender(path)
        return f"{self._measure.title}: wrote {path.name}"

    def _to_scene(self, context, model, new_weather: bool) -> str:
        """Back up the file, then replace the objects of the scene; returns the status text."""
        if backup := save_backup():
            self.report({"INFO"}, f"Backup: {backup}")
        # The scene stores geometry and names only. The whole result is kept as a file, and is the template from now
        # on: that brings its constructions and schedules back on export. New name each time, for undo and the backups.
        stamp = datetime.now().strftime(mc.STAMP)
        kept = mc.free_path(_work_folder("zonal_measures") / f"{_stem()}_{self._measure.name}_{stamp}.osm")
        _save_model(model, kept)
        if new_weather:
            scripts._inspector_hand_offs(context, _weather_hand_off(mc.weather_path(model)))
        context.scene.zonal.template_path = str(kept)
        counts = scripts.replace_scene(self, context, self._source, model, self._measure.title, keep=True)
        if mc.hvac_count(model) > self._hvac:
            self.report({"WARNING"}, f"HVAC systems are not part of the scene, they are only in {kept}")
        return f"{self._measure.title}: " + (", ".join(f"{n} {k}" for k, n in counts.items()) or "no geometry")


def _core_arg(a) -> mc.MeasureArg:
    """The argument definition behind a panel value."""
    return mc.MeasureArg(a.key, a.label, a.source_type, None, a.required, a.model_dependent)


def _same_file(a: str, b: str) -> bool:
    return Path(bpy.path.abspath(a)).resolve() == Path(bpy.path.abspath(b)).with_suffix(".osm").resolve()


def _save_model(model, path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    mc.save_model(model, path)


def _weather_hand_off(path: str) -> sc.ScriptContext:
    """The weather file a measure chose, in the form scripts hand it to the Inspector."""
    ctx = sc.ScriptContext()
    ctx.weather_file = path
    return ctx


# --- UI --------------------------------------------------------------------------------------


class VIEW3D_PT_zonal_measures(ZonalTab, bpy.types.Panel):
    """Run OpenStudio measures on the model."""

    bl_label = "Measures"
    bl_idname = "VIEW3D_PT_zonal_measures"
    bl_parent_id = "VIEW3D_PT_zonal_script_tools"
    bl_options = {"DEFAULT_CLOSED"}

    @classmethod
    def poll(cls, context):
        """Not while scripts are disabled."""
        return not scripts.scripts_disabled()

    def draw(self, context):
        """Draw the category and measure selectors; the first time, search the folders."""
        s, lay = context.scene.zonal_measures, self.layout
        if _found is None:
            lay.label(text="Searching for measures…")
            if not bpy.app.timers.is_registered(_search_soon):
                bpy.app.timers.register(_search_soon, first_interval=0.05)
            return
        col = split_column(lay)
        row = field_row(col, "Category")
        row.prop(s, "category", text="")
        row.operator("scene.zonal_measures_search", text="", **ik("refresh", "FILE_REFRESH"))
        field(col, s, "measure", "Measure")
        if not _found:
            lay.label(text="No measures found", icon="INFO")
        p = preferences.prefs()
        if p is not None and not p.openstudio_app_path:
            lay.label(text="Set the OpenStudio Application in the preferences", icon="ERROR")


class _MeasuresSub(ZonalTab):
    """Shared settings of the Measures sub panels."""

    bl_parent_id = "VIEW3D_PT_zonal_measures"

    @classmethod
    def poll(cls, context):
        """Only while a measure is selected."""
        return _found is not None and current_measure(context.scene.zonal_measures) is not None


class VIEW3D_PT_zonal_measures_arguments(_MeasuresSub, bpy.types.Panel):
    """Arguments of the selected measure."""

    bl_label = "Arguments"
    bl_idname = "VIEW3D_PT_zonal_measures_arguments"
    bl_options = {"HEADER_LAYOUT_EXPAND"}

    def draw_header(self, context):
        """Refresh button for the arguments."""
        row = self.layout.row(align=True)
        row.alignment = "RIGHT"
        row.scale_x = 1.5
        row.operator("scene.zonal_measure_arguments", text="", **ik("refresh", "FILE_REFRESH"))

    def draw(self, context):
        """Draw the arguments."""
        s = context.scene.zonal_measures
        if not s.args:
            self.layout.label(text="No arguments")
            return
        col = split_column(self.layout)
        for a in s.args:
            scripts._draw_arg(col, a)
        if any(a.model_dependent and a.type == "choice" and a.value() == "" for a in s.args):
            self.layout.label(text="Refresh to list the objects of the model", icon="INFO")


class VIEW3D_PT_zonal_measures_io(_MeasuresSub, bpy.types.Panel):
    """Input and output of the measure."""

    bl_label = "Input / Output"
    bl_idname = "VIEW3D_PT_zonal_measures_io"

    @classmethod
    def poll(cls, context):
        """Only for measures that run by themselves."""
        return super().poll(context) and current_measure(context.scene.zonal_measures).kind == mc.MODEL

    def draw(self, context):
        """Draw the input and output choices."""
        s = context.scene.zonal_measures
        col = split_column(self.layout)
        field(col, s, "source", "Input")
        if s.source == "FILE":
            field_row(col, "").prop(s, "input_path", text="")
        field(col, s, "output", "Output")
        if s.output == "FILE":
            field_row(col, "").prop(s, "output_path", text="", placeholder="New file next to the .blend")
            field_row(col, "").prop(s, "open_window")
            return
        self.layout.label(text="HVAC systems are not imported", icon="ERROR")
        p = preferences.prefs()
        if p is not None:
            self.layout.prop(p, "backup_active_file")


class VIEW3D_PT_zonal_measures_run(_MeasuresSub, bpy.types.Panel):
    """Headerless section: status + Run."""

    bl_label = "Run"
    bl_idname = "VIEW3D_PT_zonal_measures_run"
    bl_options = {"HIDE_HEADER"}

    def draw(self, context):
        """Draw the status and the Run button."""
        s = context.scene.zonal_measures
        if s.status:
            self.layout.label(text=s.status)
        alone = current_measure(s).kind == mc.MODEL
        if not alone:
            self.layout.label(text="This measure only runs with an export", icon="INFO")
        row = self.layout.row()
        row.scale_y = BUTTON_SCALE
        if alone:
            row.operator("scene.zonal_run_measure", text="Run", **ik("script_run", "PLAY"))
        row.operator("scene.zonal_export_measure_add", text="Add to Export", icon="ADD")


class ZonalExportMeasure(bpy.types.PropertyGroup):
    """A measure that runs with every export."""

    use: BoolProperty(name="Use", description="Run this measure with every export", default=True)
    show: BoolProperty(name="Show Arguments", description="Show the arguments of this measure")
    title: StringProperty()
    measure: StringProperty()  # uid
    args: CollectionProperty(type=scripts.ZonalScriptArg)


class SCENE_OT_zonal_export_measure_add(bpy.types.Operator):
    """Add the selected measure to the export."""

    bl_idname = "scene.zonal_export_measure_add"
    bl_label = "Add to Export"
    bl_description = "Run this measure with every export, with the arguments as they are now. The scene does not change"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        """Copy the measure and its arguments to the list."""
        s = context.scene.zonal_measures
        m = current_measure(s)
        if m is None:
            self.report({"ERROR"}, "No measure selected")
            return {"CANCELLED"}
        item = context.scene.zonal_export_measures.add()
        item.title, item.measure = m.title, m.uid
        for a in s.args:
            new = item.args.add()
            for key in ("name", "key", "label", "type", "choices_json", "source_type", "required", "model_dependent"):
                setattr(new, key, getattr(a, key))
            if a.type == "path":
                new.path_value = a.path_value  # relative as it is
            else:
                new.set_value(a.value())
        self.report({"INFO"}, f"{m.title}: runs with every export")
        return {"FINISHED"}


class SCENE_OT_zonal_export_measure_edit(bpy.types.Operator):
    """Remove or move a measure of the export."""

    bl_idname = "scene.zonal_export_measure_edit"
    bl_label = "Edit Measures of the Export"
    bl_options = {"REGISTER", "UNDO"}

    index: IntProperty(options={"HIDDEN", "SKIP_SAVE"})
    action: EnumProperty(
        items=[("REMOVE", "Remove", ""), ("UP", "Move Up", ""), ("DOWN", "Move Down", "")],
        options={"HIDDEN", "SKIP_SAVE"},
    )

    @classmethod
    def description(cls, context, properties):
        """One text per action."""
        if properties.action == "REMOVE":
            return pgettext("Do not run this measure with the export any more")
        return pgettext("Change the order: every measure works on the result of the one before")

    def execute(self, context):
        """Change the list."""
        items = context.scene.zonal_export_measures
        target = self.index + {"UP": -1, "DOWN": 1}.get(self.action, 0)
        if not (0 <= self.index < len(items) and 0 <= target < len(items)):
            return {"CANCELLED"}
        if self.action == "REMOVE":
            items.remove(self.index)
        else:
            items.move(self.index, target)
        return {"FINISHED"}


class VIEW3D_PT_zonal_export_measures(ZonalTab, bpy.types.Panel):
    """The measures that run with every export."""

    bl_label = "Run on Export"
    bl_idname = "VIEW3D_PT_zonal_export_measures"
    bl_parent_id = "VIEW3D_PT_zonal_measures"

    @classmethod
    def poll(cls, context):
        """Only with measures in the list."""
        return bool(context.scene.zonal_export_measures)

    def draw(self, context):
        """Draw one block per measure."""
        items = context.scene.zonal_export_measures
        for i, item in enumerate(items):
            col = self.layout.column(align=True)
            row = col.row(align=True)
            row.prop(item, "show", text="", icon="DOWNARROW_HLT" if item.show else "RIGHTARROW", emboss=False)
            row.prop(item, "use", text="")
            row.label(text=item.title, translate=False)
            if len(items) > 1:
                for action, icon in (("UP", "TRIA_UP"), ("DOWN", "TRIA_DOWN")):
                    op = row.operator("scene.zonal_export_measure_edit", text="", icon=icon)
                    op.index, op.action = i, action
            op = row.operator("scene.zonal_export_measure_edit", text="", **ik("template_clear", "X"))
            op.index, op.action = i, "REMOVE"
            measure = current_measure(item)
            if _found is not None and measure is None:
                col.label(text="Not in your measure folders", icon="ERROR")
            elif measure is not None and measure.kind != mc.MODEL:
                note = "For .osm and .idf only" if measure.kind == mc.ENERGYPLUS else "For .osm only"
                col.label(text=note, icon="INFO")
            if item.show:
                self._draw_args(col, i, item)

    def _draw_args(self, layout, index: int, item):
        col = split_column(layout)
        for a in item.args:
            scripts._draw_arg(col, a)
        if not item.args:
            col.label(text="No arguments")
        elif any(a.model_dependent for a in item.args):
            op = layout.operator("scene.zonal_measure_arguments", **ik("refresh", "FILE_REFRESH"))
            op.index = index


class VIEW3D_PT_zonal_measures_help(_MeasuresSub, bpy.types.Panel):
    """Description of the selected measure."""

    bl_label = "Help"
    bl_idname = "VIEW3D_PT_zonal_measures_help"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        """Draw the wrapped description and the folder of the measure."""
        m = current_measure(context.scene.zonal_measures)
        col = self.layout.column(align=True)
        width = getattr(getattr(context, "region", None), "width", 0) or 320
        for line in textwrap.wrap(m.description, max(24, int(width / 7.5))):
            col.label(text=line, translate=False)
        self.layout.operator("wm.path_open", text="Open Folder", icon="FILE_FOLDER").filepath = str(m.folder)


CLASSES = (
    ZonalMeasuresSettings,
    ZonalExportMeasure,
    SCENE_OT_zonal_export_measure_add,
    SCENE_OT_zonal_export_measure_edit,
    SCENE_OT_zonal_measures_search,
    SCENE_OT_zonal_measure_arguments,
    SCENE_OT_zonal_run_measure,
    VIEW3D_PT_zonal_measures,
    VIEW3D_PT_zonal_measures_arguments,
    VIEW3D_PT_zonal_measures_run,
    VIEW3D_PT_zonal_measures_io,
    VIEW3D_PT_zonal_measures_help,
    VIEW3D_PT_zonal_export_measures,
)


def register():
    """Register the classes and the scene property (after `scripts`, whose argument type it uses)."""
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.Scene.zonal_measures = PointerProperty(type=ZonalMeasuresSettings)
    bpy.types.Scene.zonal_export_measures = CollectionProperty(type=ZonalExportMeasure)


def unregister():
    """Undo `register`."""
    if bpy.app.timers.is_registered(_search_soon):
        bpy.app.timers.unregister(_search_soon)
    del bpy.types.Scene.zonal_export_measures
    del bpy.types.Scene.zonal_measures
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
