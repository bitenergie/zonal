"""Scripts panel: run the ported OpenStudio user scripts from a Blender sidebar panel (imports bpy).

Category dropdown -> script dropdown (only when the category has several) -> the script's variables -> Run.
The script runs on an OpenStudio model built from the scene (or loaded from an .osm file); the result either replaces
the OpenStudio objects in the scene or is saved as a new .osm. Logic lives in the bpy-free `scripts_core`.
"""

from __future__ import annotations

import json
import re
import textwrap
from pathlib import Path
from types import SimpleNamespace

import bpy
from bpy.app.handlers import persistent
from bpy.props import (
    BoolProperty,
    CollectionProperty,
    EnumProperty,
    FloatProperty,
    IntProperty,
    PointerProperty,
    StringProperty,
)

from ...core import scripts_core as sc
from .. import project_files
from ..icons import PanelIcon, ik
from ..tabs import ZonalTab
from ..widgets import BUTTON_SCALE, field, field_row, split_column

_items_cache: dict = {}  # Blender keeps only a pointer to enum item lists: hold them here


# --- enum item callbacks ---------------------------------------------------------------------


def _category_items(self, context):
    """Enum items of the script categories, kept referenced for Blender."""
    items = [(c, c, "") for c in sc.categories()]
    _items_cache["cat"] = items
    return items


def _script_items(self, context):
    """Enum items of the scripts in the chosen category."""
    items = [(n, n, (sc.get(self.category, n) or sc.UserScript()).description) for n in sc.scripts(self.category)]
    _items_cache[f"script:{self.category}"] = items
    return items


def _choice_items(self, context):
    """Enum items of a choice argument, stored as JSON on the argument."""
    try:
        raw = json.loads(self.choices_json or "[]")
    except ValueError:
        raw = []
    items = [(i, label, "") for i, label in raw] or [(sc.NONE_ID, "<none>", "")]
    _items_cache[f"choice:{self.key}:{self.choices_json}"] = items
    return items


# --- property groups -------------------------------------------------------------------------


class ZonalScriptArg(bpy.types.PropertyGroup):
    """One script variable as shown in the panel, with one value property per type."""

    key: StringProperty()
    label: StringProperty()
    type: StringProperty()
    float_value: FloatProperty(precision=3)
    int_value: IntProperty()
    bool_value: BoolProperty()
    string_value: StringProperty()
    path_value: StringProperty(subtype="FILE_PATH")
    enum_value: EnumProperty(items=_choice_items)
    choices_json: StringProperty()
    ext: StringProperty()
    read: BoolProperty()
    # measures only (measures.py)
    source_type: StringProperty()
    required: BoolProperty()
    model_dependent: BoolProperty()

    def value(self):
        """The value in the form the script expects."""
        t = self.type
        if t == "float":
            return self.float_value
        if t == "int":
            return self.int_value
        if t == "bool":
            return self.bool_value
        if t == "string":
            return self.string_value
        if t == "path":
            return bpy.path.abspath(self.path_value) if self.path_value else ""
        return "" if self.enum_value == sc.NONE_ID else self.enum_value

    def set_value(self, v):
        """Store a value in the property matching the type; unknown choices are ignored."""
        t = self.type
        if t == "float":
            self.float_value = float(v)
        elif t == "int":
            self.int_value = int(v)
        elif t == "bool":
            self.bool_value = bool(v)
        elif t == "string":
            self.string_value = str(v)
        elif t == "path":
            v = str(v)
            if v.startswith("//") and not bpy.data.filepath:  # blend relative paths need a saved file
                v = v[2:]
            self.path_value = v
        else:
            ids = [i for i, _ in json.loads(self.choices_json or "[]")]
            v = sc.NONE_ID if v == "" else v
            if v in ids:
                self.enum_value = v


def choices_text(choices) -> str:
    """The (id, label) pairs of a choice argument as JSON; Blender's enums need a non-empty id."""
    return json.dumps([[i or sc.NONE_ID, label] for i, label in choices])


def current_script(s):
    """The script selected in the panel, None if there is none."""
    return sc.get(s.category, s.script)


def rebuild_args(s, model=None, keep=False):
    """Re-create the variable list for the selected script (`keep`: carry over the values already entered)."""
    script = current_script(s)
    old = {a.key: a.value() for a in s.args} if keep else {}
    s.args.clear()
    if script is None:
        return
    for d in script.arguments(model):
        a = s.args.add()
        a.key, a.label, a.type, a.ext, a.read = d.key, d.label, d.type, d.ext, d.read
        a.name = d.key
        if d.type == "choice":
            a.choices_json = choices_text(d.choices)
        a.set_value(old.get(d.key, d.default))


def _on_category(self, context):
    """Update callback: pick a script of the new category and rebuild its variables."""
    names = sc.scripts(self.category)
    if names and self.script not in names:
        self.script = names[0]
    rebuild_args(self)
    self.status = ""


def _on_script(self, context):
    """Update callback: rebuild the variables."""
    rebuild_args(self)
    self.status = ""


_UPDATE_TIP = (
    "Replace the scene's OpenStudio objects with the changed model (custom property data that is not "
    "part of an OpenStudio model, e.g. Inspector entries, is not carried over)"
)


class ZonalScriptsSettings(bpy.types.PropertyGroup):
    """State of the Scripts panel."""

    category: EnumProperty(name="Folder", description="Script folder", items=_category_items, update=_on_category)
    script: EnumProperty(name="Script", description="Script to run", items=_script_items, update=_on_script)
    args: CollectionProperty(type=ZonalScriptArg)
    source: EnumProperty(
        name="Input",
        description="Model the script runs on",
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
            ("SCENE", "Update Scene", _UPDATE_TIP),
            ("FILE", "Save as .osm", "Write the changed model to a new .osm file and leave the scene untouched"),
        ],
        default="SCENE",
    )
    output_path: StringProperty(
        name="Output .osm", subtype="FILE_PATH", options={"PATH_SUPPORTS_BLEND_RELATIVE"}, default="//script_result.osm"
    )
    ifc_path: StringProperty(
        name="IFC File",
        description="IFC file (.ifc, .ifczip) the IFC scripts read; empty: the project open in Bonsai",
        subtype="FILE_PATH",
        options={"PATH_SUPPORTS_BLEND_RELATIVE"},
    )
    status: StringProperty()


# --- model plumbing --------------------------------------------------------------------------


class Source(SimpleNamespace):
    """The model a script runs on: `model`, `replace_objs` (scene objects it was built from), `handles` / `spaces`
    (selected surfaces as model handles, selected spaces as names), `space_of` (scene object name -> space) and
    `report` (the `BuildReport`, only for a model built from the scene)."""

    report = None


def _scene_model(context):
    """`Source` for the OpenStudio objects of the scene (built directly from the meshes, no glTF)."""
    from ...core.osm.osm_builder import build_model
    from ..io.exporters import build_options, default_space_overrides, scene_faces
    from ..preferences import load_openstudio

    load_openstudio()
    scene = context.scene
    overrides = default_space_overrides(list(scene.objects))
    if not overrides:
        raise RuntimeError("No mesh objects in the scene")
    selected = {o.name for o in context.selected_objects if o.name in overrides}
    from ..edit.surface_ops import _space_of

    space_of = {n: _space_of(bpy.data.objects[n]) for n in overrides}
    scale = scene.unit_settings.scale_length
    opts = build_options(context, overrides, scale=scale)
    faces = scene_faces(context, overrides, scale)
    model, report = build_model(faces, opts)
    handles = {h for h, ob in report.sources.items() if ob in selected}
    sel_spaces = sc.fully_selected_spaces(space_of, selected)
    # the daylighting objects in the model come back with the re-import: replace them too
    spaces = set(space_of.values())
    daylight = [d["name"] for d in faces.scene_extras.get("daylighting") or [] if d["space"] in spaces]
    return Source(
        model=model,
        replace_objs=[*overrides, *daylight],
        handles=handles,
        spaces=sel_spaces,
        space_of=space_of,
        report=report,
    )


def _load_model(path: str):
    """Load an .osm file as an OpenStudio model.

    Raises:
        RuntimeError: The file is not a loadable model.
    """
    import openstudio

    loaded = openstudio.osversion.VersionTranslator().loadModel(openstudio.path(path))
    if not loaded.is_initialized():
        raise RuntimeError(f"could not load '{path}' as an OpenStudio model")
    return loaded.get()


def _input_model(context, script):
    """The model a script runs on: from the file, an empty one, or built from the scene.

    Raises:
        RuntimeError: The input does not suit the script or cannot be read.
    """
    s = context.scene.zonal_scripts
    from ..preferences import load_openstudio

    load_openstudio()
    if s.source == "FILE":
        if script.viewport or script.uses_selection:
            raise RuntimeError("This script acts on the objects of the scene: set Input to Scene")
        path = bpy.path.abspath(s.input_path)
        if not path or not Path(path).is_file():
            raise RuntimeError("Choose an existing .osm file as input")
        return Source(model=_load_model(path), replace_objs=[], handles=set(), spaces=set(), space_of={})
    if script.creates_geometry or not script.reads_scene:  # these add to the scene / do not need it
        import openstudio

        return Source(model=openstudio.model.Model(), replace_objs=[], handles=set(), spaces=set(), space_of={})
    return _scene_model(context)


def _surface_names(model, handles) -> set[str]:
    """Current names of the surfaces with these handles (those the script removed are left out)."""
    return {s.nameString() for s in model.getPlanarSurfaces() if str(s.handle()) in handles}


def _select(context, objects):
    """Select the objects (the first becomes active if there is no active object)."""
    context.view_layer.update()  # newly linked objects are not listed before
    for ob in objects:
        if ob.name in context.view_layer.objects:
            ob.select_set(True)
    if objects and context.view_layer.objects.active is None:
        context.view_layer.objects.active = objects[0]


def _apply_visibility(context, ctx, space_of):
    """Show / hide the scene objects of spaces, and build the requested view layers."""
    scene, objs = context.scene, bpy.data.objects

    def visit(vl, state):
        """Show or hide the objects of one view layer; a `state` of None leaves an object alone."""
        for name, space in space_of.items():
            ob = objs.get(name)
            shown = state(space)
            if ob is not None and ob.name in vl.objects and shown is not None:
                ob.hide_set(not shown, view_layer=vl)

    visit(context.view_layer, lambda sp: True if sp in ctx.show_spaces else (False if sp in ctx.hide_spaces else None))
    for lname, visible in ctx.view_layers.items():
        vl = scene.view_layers.get(lname) or scene.view_layers.new(lname)
        visit(vl, lambda sp, visible=visible: sp in visible)


def _save_template(context, model, script=None, extra_name=None):
    """The model's space types / construction sets / constructions become the scene template.

    With `script.template_extra` (or an `extra_name`, the name of a script that ran as part of another one) they are
    saved next to it and added to the extra template files instead, so the main template stays as it is. The names
    are listed in the library by the update of the path properties.
    """
    import openstudio

    from .props import add_extra_template, extra_template_paths, sync_library_from_templates

    label = extra_name or (script.name if script is not None and script.template_extra else None)
    suffix = re.sub(r"\W+", "_", label.lower()).strip("_") if label else "template"
    if bpy.data.filepath:
        blend = Path(bpy.data.filepath)
        path = blend.with_name(f"{blend.stem}_{suffix}.osm")
    else:
        path = project_files.unsaved_file(context.scene, f"zonal_{suffix}.osm")
    if not model.save(openstudio.path(str(path)), True):
        raise RuntimeError(f"could not write '{path}'")
    scene = context.scene
    if label:
        if any(project_files.same_file(bpy.path.abspath(p), str(path)) for p in extra_template_paths(scene)):
            sync_library_from_templates(scene)  # the file was written again: list its new names
        else:
            add_extra_template(scene, str(path))  # lists its names in the library
    else:
        scene.zonal.template_path = str(path)  # lists its names in the library
    return path


def _add_line_sets(context, line_sets):
    """Create one mesh object per line set (plain meshes, no OpenStudio data).

    They go into a new "IFC Plan" collection, or into the collection a line set names ("collection"), which is reused;
    an object already in such a named collection is kept and not added again.

    Returns:
        The number of objects created.
    """
    cols, made = {}, 0
    scale = 1.0 / (context.scene.unit_settings.scale_length or 1.0)
    for ls in line_sets:
        wanted = ls.get("collection")
        col = cols.get(wanted)
        if col is None:
            col = bpy.data.collections.get(wanted) if wanted else None
            if col is None:
                col = bpy.data.collections.new(wanted or "IFC Plan")
                context.scene.collection.children.link(col)
            cols[wanted] = col
        if wanted and ls["name"] in col.objects:
            continue
        mesh = bpy.data.meshes.new(ls["name"])
        points = [tuple(c * scale for c in p) for p in ls["points"]]
        mesh.from_pydata(points, [tuple(e) for e in ls.get("edges", ())], [tuple(f) for f in ls.get("faces", ())])
        mesh.update()
        col.objects.link(bpy.data.objects.new(ls["name"], mesh))
        made += 1
    return made


def _inspector_hand_offs(context, ctx):
    """Copy the weather file and building defaults a script asked for into the Inspector."""
    from ...core.inspector import inspector_schema as S
    from .inspector import _weather_item, ensure_item

    if ctx.weather_file:
        _weather_item(context.scene).epwPath = ctx.weather_file
    if ctx.site:
        item = _weather_item(context.scene)
        for key, value in ctx.site.items():
            setattr(item, key, value)
    if ctx.building_defaults:
        item = ensure_item(context.scene, "Building", S.BUILDING_NAME)
        for key, value in ctx.building_defaults.items():
            setattr(item, key, value)


def replace_scene(op, context, src, model, name, adds=False, keep=False) -> dict[str, int]:
    """Remove the objects `src` was built from and import the changed model in their place.

    Args:
        op: The running operator, for warnings.
        context: Blender context.
        src: The `Source` of the run.
        model: The changed model.
        name: Name of the new collection when nothing is replaced.
        adds: The geometry is only added: keep the scene wide data of what is already there.
        keep: Keep what Zonal has no fields for, also if nothing was kept before.

    Returns:
        The number of created objects per kind.
    """
    from ...core.osm.osm_reader import read_model
    from ..data import kept, own_fields
    from ..io.importers import build_scene

    selected = _surface_names(model, src.handles)  # to select the same surfaces again afterwards
    data = read_model(model)
    scale = 1.0 / (context.scene.unit_settings.scale_length or 1.0)
    for w in data.get("warnings", [])[:5]:
        op.report({"WARNING"}, w)
    previous, cols = {}, set()  # where the replaced objects are, so the result goes back there
    own = {}  # their values of *All Fields*
    for n in src.replace_objs:
        ob = bpy.data.objects.get(n)
        if ob is not None:
            cols.update(ob.users_collection)
            if ob.users_collection:
                previous[n] = ob.users_collection[0]
            if any(found := own_fields.remember(ob)):
                own[n] = found
            bpy.data.objects.remove(ob, do_unlink=True)
    before = set(context.scene.objects)
    scene = context.scene
    keep = {k: scene[k] for k in ("northAxis", "shadingControls") if adds and k in scene}
    keep = {k: v.to_dict() if hasattr(v, "to_dict") else v for k, v in keep.items()}
    counts = build_scene(context, data, scale, name, previous)
    for n, fields in own.items():
        if (ob := bpy.data.objects.get(n)) is not None:
            own_fields.restore(ob, fields)
    master = context.scene.collection
    for c in cols:  # collections the result no longer uses (removed or renamed spaces)
        if c != master and not c.objects and not c.children:
            bpy.data.collections.remove(c)
    if "northAxis" in keep and not data.get("northAxis"):
        scene["northAxis"] = keep["northAxis"]
    if "shadingControls" in keep:
        scene["shadingControls"] = {**keep["shadingControls"], **(data.get("shadingControls") or {})}
    if keep or (src.report is not None and scene.zonal.kept):
        for w in kept.replace(context, model, data, src.report, name):
            op.report({"WARNING"}, w)
    _select(context, [o for o in context.scene.objects if o not in before and o.name in selected])
    return counts


class SCENE_OT_zonal_scripts_refresh(bpy.types.Operator):
    """Rebuild the variable list of the script."""

    bl_idname = "scene.zonal_scripts_refresh"
    bl_label = "Refresh Variables"
    bl_description = "Rebuild the variable list; model dependent choices are read from the current input model"

    def execute(self, context):
        """Rebuild the variables, keeping entered values."""
        s = context.scene.zonal_scripts
        script = current_script(s)
        model = None
        if script is not None and script.model_dependent:
            try:
                model = _input_model(context, script).model
            except Exception as e:
                self.report({"WARNING"}, f"Could not read the model: {e}")
        rebuild_args(s, model, keep=True)
        return {"FINISHED"}


def _redraw_all(context):
    """Refresh the viewport and sidebar panels (Inspector, selection, results) after a script run."""
    try:
        context.view_layer.update()
        for win in context.window_manager.windows:
            for area in win.screen.areas:
                area.tag_redraw()
    except Exception:
        pass


class SCENE_OT_zonal_run_script(bpy.types.Operator):
    """Run the selected OpenStudio script."""

    bl_idname = "scene.zonal_run_script"
    bl_label = "Run Script"
    bl_description = "Run the selected OpenStudio script on the model"
    bl_options = {"REGISTER", "UNDO"}

    def invoke(self, context, event):
        """Ask for confirmation first if the script has a confirm message."""
        script = current_script(context.scene.zonal_scripts)
        if script is not None and script.confirm_message:
            msg = script.confirm_message + " Continue?"
            try:
                return context.window_manager.invoke_confirm(self, event, title=script.name, message=msg)
            except TypeError:
                try:
                    return context.window_manager.invoke_confirm(self, event)
                except Exception:
                    return context.window_manager.invoke_props_dialog(self)
        return self.execute(context)

    def execute(self, context):
        """Run the script unless scripts are disabled in the preferences."""
        from ..preferences import prefs

        p = prefs()
        if p is not None and p.disable_user_scripts:
            self.report({"ERROR"}, "OpenStudio scripts are disabled in the add-on preferences")
            return {"CANCELLED"}
        try:
            return self._run(context)
        finally:
            _redraw_all(context)

    def _run(self, context):
        """Run the script on its input model and bring the result back to the scene or an .osm file."""
        s = context.scene.zonal_scripts
        script = current_script(s)
        if script is None:
            self.report({"ERROR"}, "No script selected")
            return {"CANCELLED"}
        wm = context.window_manager
        try:
            src = _input_model(context, script)
        except Exception as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        model = src.model
        args = {a.key: a.value() for a in s.args}
        if script.uses_ifc:
            args["ifc_path"] = bpy.path.abspath(s.ifc_path) if s.ifc_path else ""
        wm.progress_begin(0, 100)
        ctx = sc.ScriptContext(
            selected_spaces=src.spaces,
            progress=lambda f, _t: wm.progress_update(int(f * 100)),
            selected_handles=src.handles,
        )
        try:
            ok = script.execute(model, args, ctx)
        finally:
            wm.progress_end()
        for m in ctx.messages[:15]:
            self.report({m.level}, m.text)
        if len(ctx.messages) > 15:
            self.report({"INFO"}, f"... {len(ctx.messages) - 15} more messages")
        if not ok:
            s.status = "Failed"
            return {"CANCELLED"}
        if n_lines := _add_line_sets(context, ctx.line_sets):
            s.status = f"{script.name}: {n_lines} plan object(s)"
        if script.viewport:
            _apply_visibility(context, ctx, src.space_of)
            s.status = f"{script.name}: done"
            return {"FINISHED"}
        if not script.modifies_model:
            if not ctx.line_sets:
                s.status = f"{script.name}: done"
            return {"FINISHED"}
        if s.output == "FILE":
            import openstudio

            out = bpy.path.abspath(s.output_path)
            if not out or not model.save(openstudio.path(out), True):
                self.report({"ERROR"}, f"Could not write '{out}'")
                return {"CANCELLED"}
            s.status = f"{script.name}: wrote {Path(out).name}"
            self.report({"INFO"}, s.status)
            return {"FINISHED"}
        # update the scene
        notes = []
        try:
            if script.produces_template:
                notes.append(f"template {_save_template(context, model, script).name}")
            for label, extra_model in ctx.extra_templates:
                notes.append(f"template {_save_template(context, extra_model, extra_name=label).name}")
            _inspector_hand_offs(context, ctx)
            if ctx.weather_file:
                notes.append("weather file")
            if ctx.site:
                notes.append("site location")
        except Exception as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        if not script.edits_geometry:
            s.status = f"{script.name}: " + (", ".join(notes) or "done")
            self.report({"INFO"}, s.status)
            return {"FINISHED"}
        counts = replace_scene(self, context, src, model, script.name, adds=script.creates_geometry)
        s.status = f"{script.name}: " + (", ".join(f"{n} {k}" for k, n in counts.items()) or "no geometry")
        self.report({"INFO"}, s.status)
        return {"FINISHED"}


# --- UI --------------------------------------------------------------------------------------


def _draw_arg(layout, a):
    """Draw the input widget of a script variable."""
    if a.type == "bool":
        layout.prop(a, "bool_value", text=a.label)
        return
    prop = {"float": "float_value", "int": "int_value", "string": "string_value", "path": "path_value"}.get(
        a.type, "enum_value"
    )
    field(layout, a, prop, a.label)


def scripts_disabled() -> bool:
    """Whether the preferences switch scripts and measures off."""
    from ..preferences import prefs

    return prefs() is not None and prefs().disable_user_scripts


class VIEW3D_PT_zonal_script_tools(PanelIcon, ZonalTab, bpy.types.Panel):
    """Parent of the scripts and measures panels."""

    zonal_icon = "panel_scripts"
    bl_label = "Scripts"
    bl_idname = "VIEW3D_PT_zonal_script_tools"
    tab_key = "scripts"
    bl_options = {"DEFAULT_CLOSED"}

    def draw_header(self, context):
        """Draw the panel icon."""
        self.layout.label(**ik("panel_scripts", "SCRIPT"))

    def draw(self, context):
        """Only a note when scripts are disabled: the content is in the sub panels."""
        if scripts_disabled():
            self.layout.label(text="Scripts are disabled in the add-on preferences", icon="LOCKED")


class VIEW3D_PT_zonal_scripts(ZonalTab, bpy.types.Panel):
    """Run OpenStudio scripts on the model."""

    bl_label = "Classic Scripts"
    bl_idname = "VIEW3D_PT_zonal_scripts"
    bl_parent_id = "VIEW3D_PT_zonal_script_tools"

    @classmethod
    def poll(cls, context):
        """Not while scripts are disabled."""
        return not scripts_disabled()

    def draw(self, context):
        """Draw the category and script selectors."""
        s, lay = context.scene.zonal_scripts, self.layout
        lay.use_property_split = False
        lay.use_property_decorate = False
        script = current_script(s)
        col = split_column(lay)
        field(col, s, "category", "Category")
        if len(sc.scripts(s.category)) > 1:
            field(col, s, "script", "Script")
        if script is None:
            lay.label(text="No scripts available", icon="ERROR")
        elif script.uses_ifc:
            field_row(col, "IFC File").prop(s, "ifc_path", text="", placeholder="Bonsai project")


class _ScriptsSub(ZonalTab):
    """Shared settings of the Scripts sub panels."""

    bl_parent_id = "VIEW3D_PT_zonal_scripts"

    @classmethod
    def _script(cls, context):
        """The selected script, None while scripts are disabled."""
        return None if scripts_disabled() else current_script(context.scene.zonal_scripts)

    def _begin(self, context):
        """Set up the layout.
        Returns:
            The panel settings and the selected script.
        """
        self.layout.use_property_split = False
        self.layout.use_property_decorate = False
        return context.scene.zonal_scripts, current_script(context.scene.zonal_scripts)


class VIEW3D_PT_zonal_scripts_variables(_ScriptsSub, bpy.types.Panel):
    """Variables of the selected script."""

    bl_label = "Variables"
    bl_idname = "VIEW3D_PT_zonal_scripts_variables"
    bl_options = {"HEADER_LAYOUT_EXPAND"}

    @classmethod
    def poll(cls, context):
        """Only for scripts with variables."""
        s = context.scene.zonal_scripts
        script = cls._script(context)
        return script is not None and bool(s.args or script.arguments(None))

    def draw_header(self, context):
        """Refresh button for model dependent variables."""
        s, script = self._begin(context)
        if script is not None and s.args and script.model_dependent:
            row = self.layout.row(align=True)
            row.alignment = "RIGHT"
            row.scale_x = 1.5
            row.operator("scene.zonal_scripts_refresh", text="", **ik("refresh", "FILE_REFRESH"))

    def draw(self, context):
        """Draw the variables, or a button to load them."""
        s, _script = self._begin(context)
        if not s.args:
            self.layout.operator("scene.zonal_scripts_refresh", text="Load Variables", **ik("refresh", "FILE_REFRESH"))
            return
        col = split_column(self.layout)
        for a in s.args:
            _draw_arg(col, a)


class VIEW3D_PT_zonal_scripts_run(_ScriptsSub, bpy.types.Panel):
    """Headerless last section: status + Run."""

    bl_label = "Run"
    bl_idname = "VIEW3D_PT_zonal_scripts_run"
    bl_options = {"HIDE_HEADER"}

    @classmethod
    def poll(cls, context):
        """Only while a script is available."""
        return cls._script(context) is not None

    def draw(self, context):
        """Draw the status and the Run button."""
        s, _script = self._begin(context)
        if s.status:
            self.layout.label(text=s.status)
        row = self.layout.row()
        row.scale_y = BUTTON_SCALE
        row.operator("scene.zonal_run_script", text="Run", **ik("script_run", "PLAY"))


class VIEW3D_PT_zonal_scripts_io(_ScriptsSub, bpy.types.Panel):
    """Input and output of the script."""

    bl_label = "Input / Output"
    bl_idname = "VIEW3D_PT_zonal_scripts_io"

    @classmethod
    def poll(cls, context):
        """Not for visualization scripts."""
        script = cls._script(context)
        return script is not None and not script.viewport

    def draw(self, context):
        """Draw the input and output choices."""
        s, script = self._begin(context)
        col = split_column(self.layout)
        field(col, s, "source", "Input")
        if s.source == "FILE":
            field_row(col, "").prop(s, "input_path", text="")
        if script.modifies_model:
            field(col, s, "output", "Output")
            if s.output == "FILE":
                field_row(col, "").prop(s, "output_path", text="")


class VIEW3D_PT_zonal_scripts_help(_ScriptsSub, bpy.types.Panel):
    """Description of the selected script."""

    bl_label = "Help"
    bl_idname = "VIEW3D_PT_zonal_scripts_help"
    bl_options = {"DEFAULT_CLOSED"}

    @classmethod
    def poll(cls, context):
        """Only if there is something to explain."""
        script = cls._script(context)
        return script is not None and bool(script.description or script.uses_selection or script.viewport)

    def draw(self, context):
        """Draw the wrapped description and notes."""
        _s, script = self._begin(context)
        lay = self.layout
        if script.description:
            col = lay.column(align=True)
            width = getattr(getattr(context, "region", None), "width", 0) or 320
            for line in textwrap.wrap(script.description, max(24, int(width / 7.5))):
                col.label(text=line)
        if script.uses_selection:
            lay.label(text="Acts on the selected surfaces / spaces", icon="RESTRICT_SELECT_OFF")
        if script.viewport:
            lay.label(text="Shows / hides the scene's objects", icon="HIDE_OFF")


# --- registration ----------------------------------------------------------------------------

CLASSES = (
    ZonalScriptArg,
    ZonalScriptsSettings,
    SCENE_OT_zonal_scripts_refresh,
    SCENE_OT_zonal_run_script,
    VIEW3D_PT_zonal_script_tools,
    VIEW3D_PT_zonal_scripts,
    VIEW3D_PT_zonal_scripts_variables,
    VIEW3D_PT_zonal_scripts_run,
    VIEW3D_PT_zonal_scripts_io,
    VIEW3D_PT_zonal_scripts_help,
)


def _init_scenes():
    """Build the variable lists of scenes that have a script but none yet."""
    for scene in bpy.data.scenes:
        s = scene.zonal_scripts
        if s.script and not s.args:
            rebuild_args(s)


@persistent
def _load_post(_dummy=None):
    """Initialise the scenes shortly after a file load."""
    bpy.app.timers.register(_init_scenes, first_interval=0.1)


def register():
    """Register the classes, the scene property and the load handler."""
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.Scene.zonal_scripts = PointerProperty(type=ZonalScriptsSettings)
    if _load_post not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(_load_post)
    bpy.app.timers.register(_init_scenes, first_interval=0.5)


def unregister():
    """Undo `register`."""
    if _load_post in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_load_post)
    if bpy.app.timers.is_registered(_init_scenes):
        bpy.app.timers.unregister(_init_scenes)
    del bpy.types.Scene.zonal_scripts
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
