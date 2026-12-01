"""Interactive OpenStudio properties: dropdown fields, name library with +/- buttons, .osm templates (imports bpy).

The values still live in plain object custom properties (what the exporter reads); the `zonal_*` properties
registered on `bpy.types.Object` are proxies that read/write those custom properties, which gives search
dropdowns and enum menus instead of free text fields.
"""

from __future__ import annotations

from pathlib import Path

import bpy
from bpy.props import BoolProperty, CollectionProperty, EnumProperty, IntProperty, StringProperty

from ..core import inspector_schema, schema
from ..core.tools_core import (
    LIBRARY_CATEGORIES,
    decode_excluded,
    decode_extra_templates,
    encode_excluded,
    encode_extra_templates,
    scan_osm_names,
    unique_name,
)
from .icons import PanelIcon, ik
from .widgets import field, field_row, split_column

DEFAULT_TEMPLATE = Path(__file__).parent.parent / "templates" / "MinimalTemplate.osm"

BOUNDARY_CONDITIONS = ("Outdoors", "Ground", "Surface", "Adiabatic", "Foundation")
SUN_EXPOSURE = ("SunExposed", "NoSun")
WIND_EXPOSURE = ("WindExposed", "NoWind")

# enum fields: key -> (label, choices)
ENUM_FIELDS = {
    "surfaceType": ("Surface Type", schema.ALL_SURFACE_TYPES),
    "outsideBoundaryCondition": ("Boundary Condition", BOUNDARY_CONDITIONS),
    "sunExposure": ("Sun Exposure", SUN_EXPOSURE),
    "windExposure": ("Wind Exposure", WIND_EXPOSURE),
}
# library-backed fields shown with a dropdown and +/-:  key -> category
LIBRARY_FIELDS = {key: cat for cat, (key, _label) in LIBRARY_CATEGORIES.items()}
LABELS = {key: label for _cat, (key, label) in LIBRARY_CATEGORIES.items()}
LABELS.update(
    {
        "spaceName": "Space",
        "outsideBoundaryConditionObjectName": "Adjacent Surface",
        "surfaceName": "Parent Surface",
        "transmittanceScheduleName": "Transmittance Schedule",
    }
)
SCHEDULE_FIELDS = ("transmittanceScheduleName",)  # object fields naming a schedule
ZONE_PROXY_KEYS = ("idealAirLoads", *inspector_schema.ZONE_SETPOINTS)
PICKABLE_FIELDS = ("surfaceName", "outsideBoundaryConditionObjectName")  # fields naming another surface
SPACE = "space"  # pseudo library category: spaces are collections
# kinds of the Library list: the per-object categories plus resources that only the Inspector refers to
RESOURCE_KINDS = {"schedule": "Schedule", "scheduleset": "Schedule Set"}
LIBRARY_KINDS = {**{c: label for c, (_k, label) in LIBRARY_CATEGORIES.items()}, **RESOURCE_KINDS}
# kinds an added template file contributes (the main template contributes every kind)
ADDED_FILE_KINDS = ("spacetype", "cset", "construction", *RESOURCE_KINDS)


def prop_name(key: str) -> str:
    """Name of the proxy property that edits the custom property `key`."""
    return f"zonal_{key}"


# --- library -------------------------------------------------------------------------


class ZonalLibraryItem(bpy.types.PropertyGroup):
    """One name of the scene's name library and its category."""

    name: StringProperty()
    category: StringProperty()


def library_names(scene, category: str) -> list[str]:
    """Library names of a category."""
    return [i.name for i in scene.zonal_library if i.category == category]


def used_names(scene, category: str) -> set[str]:
    """Names of this kind that objects refer to through their custom properties (e.g. imported stories / zones)."""
    entry = LIBRARY_CATEGORIES.get(category)
    if entry is None:
        return set()
    key = entry[0]
    names = {v for ob in scene.objects if ob.type == "MESH" and isinstance(v := ob.get(key), str) and v}
    from .inspector import SPACE_ATTR_FIELD

    field = SPACE_ATTR_FIELD.get(key)
    if field:  # values set on the spaces (Inspector store)
        names.update(v for i in getattr(scene, "zonal_model", ()) if i.type == "Space" and (v := getattr(i, field, "")))
    return names


def excluded_names(scene, category: str) -> list[str]:
    """Names of a category the user removed: hidden from the dropdowns and skipped by the export."""
    return sorted(n for c, n in decode_excluded(getattr(scene, "zonal_excluded", "")) if c == category)


def set_excluded(scene, category: str, name: str, excluded: bool):
    """Add or remove a (category, name) pair of the exclusion list."""
    pairs = decode_excluded(scene.zonal_excluded)
    if ((category, name) in pairs) != excluded:
        pairs ^= {(category, name)}
        scene.zonal_excluded = encode_excluded(pairs)


def exclude_name(scene, category: str, name: str):
    """Remove a name: library entry and Inspector object are deleted and the export skips it (templates included)."""
    lib = scene.zonal_library
    for i in reversed(range(len(lib))):
        if lib[i].category == category and lib[i].name == name:
            lib.remove(i)
    tname = inspector_schema.type_for_category(category)
    store = getattr(scene, "zonal_model", None)
    if tname and store is not None:
        for i in reversed(range(len(store))):
            if store[i].type == tname and store[i].name == name:
                store.remove(i)
    set_excluded(scene, category, name, True)


def category_names(scene, category: str) -> list[str]:
    """Every name of a kind: library / template, names on objects and Inspector items, without the removed ones."""
    if category == "material":  # layer dropdown: all material kinds
        return sorted({n for c in inspector_schema.MATERIAL_CATEGORIES for n in category_names(scene, c)})
    names = set(library_names(scene, category)) | used_names(scene, category)
    tname = inspector_schema.type_for_category(category)
    if tname:
        names.update(i.name for i in getattr(scene, "zonal_model", ()) if i.type == tname)
    return sorted(names.difference(excluded_names(scene, category)))


def library_add(scene, category: str, name: str) -> bool:
    """Add a name to the library (a removed name comes back); False if it is empty or already there."""
    if name:
        set_excluded(scene, category, name, False)
    if not name or name in library_names(scene, category):
        return False
    item = scene.zonal_library.add()
    item.name, item.category = name, category
    return True


def load_library_names(scene, names: dict, categories=None) -> int:
    """Add the scanned template names (of `categories`, default all) to the library; returns the number added."""
    lib = scene.zonal_library
    for i in reversed(range(len(lib))):
        if "!" in lib[i].name:  # names saved with their IDF comment by earlier versions
            lib.remove(i)
    have = {(i.category, i.name) for i in lib} | decode_excluded(scene.zonal_excluded)
    added = 0
    for cat in names if categories is None else categories:
        for n in names.get(cat, ()):
            if (cat, n) not in have:
                item = lib.add()
                item.name, item.category = n, cat
                added += 1
    return added


def _mesh_object_names(self, context, edit_text):
    """Names of the mesh objects, for search fields."""
    return [o.name for o in context.scene.objects if o.type == "MESH"]


def _collection_names(self, context, edit_text):
    """Names of the collections, for search fields."""
    return [c.name for c in bpy.data.collections]


def _library_search(cat: str):
    """Search callback suggesting the names of a library category."""

    def search(self, context, edit_text):
        """Suggest the names of the category."""
        return category_names(context.scene, cat)

    return search


def assign_space(ob, name: str):
    """Make `ob` belong to the space `name`: its collection is created if needed and is the only one it is in."""
    col = bpy.data.collections.get(name)
    if col is None:
        col = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(col)
    moving = [ob]
    if ob.type == "MESH" and ob.get("surfaceType") not in schema.SUBSURFACE_TYPES:  # sub surfaces follow their parent
        moving += [
            o
            for o in bpy.data.objects
            if o.type == "MESH" and o.get("surfaceName") == ob.name and o.get("surfaceType") in schema.SUBSURFACE_TYPES
        ]
    for o in moving:
        if o.get("surfaceType") == "SpaceShading" and "spaceName" in o:
            o["spaceName"] = col.name  # the property wins over the collection on export
        if o.name not in col.objects:
            col.objects.link(o)
        for c in list(o.users_collection):
            if c is not col:
                c.objects.unlink(o)


def _make_string_prop(key: str):
    """String proxy property for the custom property `key`.

    Space names and space attributes are redirected to the collection and the space store; an empty value deletes the
    custom property.
    """

    def get(self):
        """Read the value from where it is stored."""
        from .inspector import SPACE_ATTR_FIELD, get_space_attr  # lazy: inspector imports this module

        if key == "spaceName" and self.type == "MESH":
            from .surface_ops import _space_of

            own = self.get(key)
            if self.get("surfaceType") == "SpaceShading" and isinstance(own, str) and own:
                return own

            return _space_of(self)
        if key in SPACE_ATTR_FIELD:  # a space property: one value for the whole space
            return get_space_attr(bpy.context.scene, self, key)
        v = self.get(key)
        return v if isinstance(v, str) else ""

    def set_(self, value):
        """Write the value to where it is stored."""
        from .inspector import SPACE_ATTR_FIELD, set_space_attr

        used = LIBRARY_FIELDS.get(key) or ("schedule" if key in SCHEDULE_FIELDS else None)
        if used and value:  # assigning a removed name brings it back
            set_excluded(bpy.context.scene, used, value, False)
        if key == "spaceName" and self.type == "MESH":
            if value:  # the space of a surface is its collection
                assign_space(self, value)
        elif key in SPACE_ATTR_FIELD:
            set_space_attr(bpy.context.scene, self, key, value)
        elif value:
            self[key] = value
        elif key in self:
            del self[key]

    cat = LIBRARY_FIELDS.get(key)
    if cat:
        search = _library_search(cat)
    elif key == "spaceName":
        search = _collection_names
    elif key in SCHEDULE_FIELDS:
        search = _library_search("schedule")
    else:
        search = _mesh_object_names
    return StringProperty(name=LABELS[key], get=get, set=set_, search=search, search_options={"SUGGESTION"})


def _make_enum_prop(key: str):
    """Enum proxy property for the custom property `key`, with a first entry meaning "not set"."""
    label, choices = ENUM_FIELDS[key]
    items = [("DEFAULT", "Default" if key != "surfaceType" else "(auto from tilt)", "")] + [(c, c, "") for c in choices]
    values = [""] + list(choices)

    def get(self):
        """Index of the stored value, 0 if unset or unknown."""
        v = self.get(key)
        return values.index(v) if v in values else 0

    def set_(self, idx):
        """Store the chosen value, or delete the property for the first entry."""
        if idx <= 0:
            if key in self:
                del self[key]
        else:
            self[key] = values[idx]
        if key == "surfaceType":
            from .ui import sync_subsurface_displace

            sync_subsurface_displace(self)

    return EnumProperty(name=label, items=items, get=get, set=set_)


# --- operators -----------------------------------------------------------------------


def _targets(context):
    """The selected mesh objects, else the active mesh object."""
    objs = [o for o in context.selected_objects if o.type == "MESH"]
    return objs or ([context.object] if context.object and context.object.type == "MESH" else [])


def _select_library_item(scene, category: str, name: str = ""):
    """Make `name` (default: the first entry of the category) the active item of the Library list."""
    for i, item in enumerate(scene.zonal_library):
        if item.category == category and (not name or item.name == name):
            scene.zonal_library_index = i
            return


class OBJECT_OT_zonal_lib_add(bpy.types.Operator):
    """Create a new named object and assign it to the selection."""

    bl_idname = "object.zonal_lib_add"
    bl_label = "New"
    bl_description = "Create a new named object (zone, space type, construction...) and assign it to the selection"
    bl_options = {"REGISTER", "UNDO"}

    category: StringProperty(options={"HIDDEN"})
    key: StringProperty(options={"HIDDEN", "SKIP_SAVE"})  # object property receiving a new resource ("" = none)
    name: StringProperty(name="Name")
    assign: BoolProperty(default=True, options={"HIDDEN", "SKIP_SAVE"})  # False: only create (Library list)

    def invoke(self, context, event):
        """Propose a free name and ask for confirmation."""
        if self.category == SPACE:
            self.name = unique_name("Space", {c.name for c in bpy.data.collections})
        else:
            self.name = unique_name(LIBRARY_KINDS[self.category], category_names(context.scene, self.category))
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        """Create the space, resource or library name and assign it to the selection."""
        if not self.name:
            return {"CANCELLED"}
        if self.category == SPACE:  # a space is a collection; the selection moves into it
            for ob in _targets(context):
                assign_space(ob, self.name)
            if bpy.data.collections.get(self.name) is None:
                bpy.context.scene.collection.children.link(bpy.data.collections.new(self.name))
            return {"FINISHED"}
        from .inspector import SPACE_ATTR_FIELD, ensure_item, set_space_attr

        library_add(context.scene, self.category, self.name)
        if not self.assign:  # an Inspector object, so the export contains it even while nothing uses it
            ensure_item(context.scene, inspector_schema.type_for_category(self.category), self.name)
            _select_library_item(context.scene, self.category, self.name)
            return {"FINISHED"}
        if self.category in RESOURCE_KINDS:  # not a surface property: a new Inspector object
            ensure_item(context.scene, inspector_schema.type_for_category(self.category), self.name)
            if self.key:
                for ob in _targets(context):
                    ob[self.key] = self.name
            return {"FINISHED"}
        key = LIBRARY_CATEGORIES[self.category][0]
        for ob in _targets(context):
            if key in SPACE_ATTR_FIELD:
                set_space_attr(context.scene, ob, key, self.name)
            else:
                ob[key] = self.name
        return {"FINISHED"}


class OBJECT_OT_zonal_lib_clear(bpy.types.Operator):
    """Remove a property from the selected objects."""

    bl_idname = "object.zonal_lib_clear"
    bl_label = "Clear"
    bl_description = "Remove this property from the selected objects"
    bl_options = {"REGISTER", "UNDO"}

    key: StringProperty(options={"HIDDEN"})

    def execute(self, context):
        """Clear the property on the objects or on their space."""
        from .inspector import SPACE_ATTR_FIELD, set_space_attr

        for ob in _targets(context):
            if self.key in SPACE_ATTR_FIELD:
                set_space_attr(context.scene, ob, self.key, "")
            elif self.key == "spaceName":
                continue  # a surface always has its collection as space
            elif self.key in ob:
                del ob[self.key]
        return {"FINISHED"}


class SCENE_OT_zonal_lib_remove(bpy.types.Operator):
    """Remove this name; the export skips it."""

    bl_idname = "scene.zonal_lib_remove"
    bl_label = "Remove from Library"
    bl_description = (
        "Remove this name: it leaves the dropdowns and the export skips it, also when a template file contains it. "
        "It can be restored below the list"
    )
    bl_options = {"REGISTER", "UNDO"}

    category: StringProperty(options={"HIDDEN"})
    name: StringProperty(options={"HIDDEN"})

    def execute(self, context):
        """Exclude the name and select the next entry of the category."""
        scene = context.scene
        if self.name not in category_names(scene, self.category):
            return {"FINISHED"}  # nothing to remove
        at = scene.zonal_library_index
        used = self.name in used_names(scene, self.category)
        exclude_name(scene, self.category, self.name)
        same = [i for i, item in enumerate(scene.zonal_library) if item.category == self.category]
        if same:
            scene.zonal_library_index = next((i for i in same if i >= at), same[-1])
        if used:
            self.report({"WARNING"}, f"'{self.name}' is still assigned: the export ignores these assignments")
        return {"FINISHED"}


class SCENE_OT_zonal_lib_restore(bpy.types.Operator):
    """Bring a removed name back."""

    bl_idname = "scene.zonal_lib_restore"
    bl_label = "Restore"
    bl_description = "Bring this removed name back: it is listed and exported again"
    bl_options = {"REGISTER", "UNDO"}

    category: StringProperty(options={"HIDDEN"})
    name: StringProperty(options={"HIDDEN"})

    def execute(self, context):
        """Take the name off the exclusion list and list it again."""
        library_add(context.scene, self.category, self.name)
        _select_library_item(context.scene, self.category, self.name)
        return {"FINISHED"}


class SCENE_OT_zonal_lib_sync(bpy.types.Operator):
    """List the names that only objects or the model use."""

    bl_idname = "scene.zonal_lib_sync"
    bl_label = "List Names from Objects"
    bl_description = "Add the names used by objects or the Inspector to the list, so they can be selected and removed"
    bl_options = {"REGISTER", "UNDO"}

    category: StringProperty(options={"HIDDEN"})

    def execute(self, context):
        """Add every missing name of the category to the library."""
        for name in category_names(context.scene, self.category):
            library_add(context.scene, self.category, name)
        return {"FINISHED"}


def template_source(path: Path) -> tuple[Path, list[str]]:
    """The .osm to read for a template file: an .idf is translated first (cached in the temp dir).

    Returns (osm path, translator warnings).
    """
    import hashlib
    import tempfile

    if path.suffix.lower() != ".idf":
        return path, []
    from ..core.osm_reader import idf_to_osm_file
    from .ui import load_openstudio

    load_openstudio()
    key = hashlib.md5(f"{path.resolve()}|{path.stat().st_mtime_ns}".encode()).hexdigest()[:10]
    out = Path(bpy.app.tempdir or tempfile.gettempdir()) / f"{path.stem}_{key}.osm"
    return out, ([] if out.exists() else idf_to_osm_file(path, out))


def template_osm_path(path: str) -> str:
    """The .osm to load right now for the stored template path (an edited .idf is translated again).

    A file that cannot be translated is returned unchanged, so the build reports it as not loadable.
    """
    try:
        return str(template_source(Path(path))[0])
    except (OSError, RuntimeError):
        return path


_sources_cache: dict = {"key": None, "sources": {}}


def library_sources(scene) -> dict[tuple[str, str], str]:
    """(category, name) -> name of the template file the export takes that object from; cached per path+mtime.

    The first file wins like in the build: the main template, then the added files in order.
    """
    files = [(scene.zonal_template_path, None)] if scene.zonal_template_path else []
    files += [(p, ADDED_FILE_KINDS) for p in decode_extra_templates(scene.zonal_extra_templates)]
    key = []
    for stored, kinds in files:
        path = bpy.path.abspath(stored)
        try:
            key.append((path, Path(path).stat().st_mtime_ns, kinds))
        except OSError:
            continue  # a missing file contributes nothing
    if _sources_cache["key"] != key:
        sources: dict[tuple[str, str], str] = {}
        for path, _mtime, kinds in key:
            try:
                text = Path(template_osm_path(path)).read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            for cat, names in scan_osm_names(text).items():
                if kinds is None or cat in kinds:
                    for name in names:
                        sources.setdefault((cat, name), Path(path).name)
        _sources_cache.update(key=key, sources=sources)
    return _sources_cache["sources"]


def sync_library_from_templates(scene) -> int:
    """List the names of every template file (main: all kinds, added files: `ADDED_FILE_KINDS`) in the library.

    Runs whenever a template path changes (`_on_templates`), whoever sets it: the buttons, a script or a dev script.
    The Library list, the dropdowns and the Inspector type counts all read the library, so they follow the files.
    Names already listed or removed by the user are left alone. Returns the number of names added.
    """
    files = [(scene.zonal_template_path, None)] if scene.zonal_template_path else []
    files += [(p, ADDED_FILE_KINDS) for p in decode_extra_templates(scene.zonal_extra_templates)]
    added = 0
    for stored, kinds in files:
        try:
            osm = Path(template_osm_path(bpy.path.abspath(stored)))
            names = scan_osm_names(osm.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue  # a missing file contributes nothing
        added += load_library_names(scene, names, kinds)
    try:  # the Inspector type counts are cached for a few seconds
        from . import inspector

        inspector._type_items_state["items"] = []
    except (ImportError, AttributeError):
        pass
    return added


def _on_templates(self, context):
    """Property update of the template paths."""
    sync_library_from_templates(self)


class SCENE_OT_zonal_load_template(bpy.types.Operator):
    """Set the main template file."""

    bl_idname = "scene.zonal_load_template"
    bl_label = "Load Template (.osm)"
    bl_description = (
        "Use an .osm as main template. Its names fill the dropdowns now; the file is read again and copied "
        "into the model when you export (.osm, gbXML, IDF, SDD) or run a script on the scene. The scene is not changed"
    )
    bl_options = {"REGISTER", "UNDO"}

    filepath: StringProperty(subtype="FILE_PATH")
    filter_glob: StringProperty(default="*.osm;*.idf", options={"HIDDEN"})
    use_default: BoolProperty(default=False, options={"HIDDEN"})

    def invoke(self, context, event):
        """Load the bundled template directly, otherwise open the file browser."""
        if self.use_default:
            return self.execute(context)
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        """Read the template's names into the library and remember its path."""
        path = DEFAULT_TEMPLATE if self.use_default else Path(bpy.path.abspath(self.filepath))
        try:
            osm, _warnings = template_source(path)
            names = scan_osm_names(osm.read_text(encoding="utf-8", errors="replace"))
        except (OSError, RuntimeError) as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        added = load_library_names(context.scene, names)
        context.scene.zonal_template_path = str(path)
        self.report({"INFO"}, f"Template {path.name}: {added} names added to the library")
        return {"FINISHED"}


class SCENE_OT_zonal_clear_template(bpy.types.Operator):
    """Stop using the template."""

    bl_idname = "scene.zonal_clear_template"
    bl_label = "Clear Template"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        """Forget the template path."""
        context.scene.zonal_template_path = ""
        return {"FINISHED"}


class SCENE_OT_zonal_import_resources(bpy.types.Operator):
    """Add an .osm / .idf file as a further template."""

    bl_idname = "scene.zonal_import_resources"
    bl_label = "Add Template File"
    bl_description = (
        "Add the space types, construction sets, constructions and schedules of an .osm / .idf file. Their names "
        "fill the dropdowns now; the objects are copied into the model when you export (.osm, gbXML, IDF, SDD) "
        "or run a script on the scene. Several files can be added"
    )
    bl_options = {"REGISTER", "UNDO"}

    filepath: StringProperty(subtype="FILE_PATH")
    filter_glob: StringProperty(default="*.osm;*.idf", options={"HIDDEN"})

    def invoke(self, context, event):
        """Open the file browser."""
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        """Add the file to the extra templates and its names to the library."""
        try:
            path = Path(bpy.path.abspath(self.filepath))
            osm, _warnings = template_source(path)
            names = scan_osm_names(osm.read_text(encoding="utf-8", errors="replace"))
        except (OSError, RuntimeError) as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        added = load_library_names(context.scene, names, ADDED_FILE_KINDS)
        entries = decode_extra_templates(context.scene.zonal_extra_templates)
        entries.append(str(path))
        context.scene.zonal_extra_templates = encode_extra_templates(entries)
        self.report({"INFO"}, f"{Path(self.filepath).name}: {added} names added to the library")
        return {"FINISHED"}


class SCENE_OT_zonal_reveal_template(bpy.types.Operator):
    """Show a template file in the file browser of the system."""

    bl_idname = "scene.zonal_reveal_template"
    bl_label = "Show Template File"
    bl_options = {"INTERNAL"}

    path: StringProperty(options={"HIDDEN", "SKIP_SAVE"})

    @classmethod
    def description(cls, context, properties):
        """The tooltip: the absolute path of the file (and a hint on the click)."""
        path = bpy.path.abspath(properties.path)
        return f"{path}\nClick to open the folder"

    def execute(self, context):
        """Open the folder of the file."""
        folder = Path(bpy.path.abspath(self.path)).parent
        if not folder.is_dir():
            self.report({"ERROR"}, f"Folder not found: {folder}")
            return {"CANCELLED"}
        bpy.ops.wm.path_open(filepath=str(folder))
        return {"FINISHED"}


class SCENE_OT_zonal_remove_extra_template(bpy.types.Operator):
    """Stop importing resources from this file."""

    bl_idname = "scene.zonal_remove_extra_template"
    bl_label = "Remove Imported Resources"
    bl_options = {"REGISTER", "UNDO"}

    index: bpy.props.IntProperty()

    def execute(self, context):
        """Remove the entry from the extra templates."""
        entries = decode_extra_templates(context.scene.zonal_extra_templates)
        if 0 <= self.index < len(entries):
            del entries[self.index]
        context.scene.zonal_extra_templates = encode_extra_templates(entries)
        return {"FINISHED"}


# --- drawing -------------------------------------------------------------------------


def _field(col, ob, key):
    """Draw a surface or space property with its new, pick and clear buttons."""
    cat = SPACE if key == "spaceName" else "schedule" if key in SCHEDULE_FIELDS else LIBRARY_FIELDS.get(key)
    pn = prop_name(key)
    row = field_row(col, ob.bl_rna.properties[pn].name)
    row.prop(ob, pn, text="")
    if cat:
        op = row.operator("object.zonal_lib_add", text="", **ik("lib_add", "ADD"))
        op.category = cat
        if key in SCHEDULE_FIELDS:
            op.key = key
    if key in PICKABLE_FIELDS:
        row.operator("object.zonal_pick_object", text="", **ik("pick_object", "EYEDROPPER")).key = key
    if key not in ENUM_FIELDS and key != "spaceName":
        row.operator("object.zonal_lib_clear", text="", **ik("lib_clear", "REMOVE")).key = key


def is_shading(ob) -> bool:
    """Whether the object is a shading surface."""
    return ob.get("surfaceType") in schema.SHADING_TYPES


def draw_surface_fields(layout, context, ob):
    """Draw the surface type and construction of an object, plus the fields of sub surfaces and shading surfaces."""
    col = split_column(layout)
    field(col, ob, prop_name("surfaceType"))
    if ob.get("surfaceType") in schema.SUBSURFACE_TYPES:
        _field(col, ob, "surfaceName")
    if ob.get("surfaceType") == "SpaceShading":
        _field(col, ob, "spaceName")
    _field(col, ob, "constructionName")
    if is_shading(ob):
        _field(col, ob, "transmittanceScheduleName")


def draw_space_fields(layout, context, ob):
    """Draw the space of an object and the attributes of that space."""
    col = split_column(layout)
    from .surface_ops import space_collection

    _field(col, ob, "spaceName")
    if space_collection(ob):
        col.label(text="Values below belong to the whole space", icon="INFO")
    else:
        col.label(text="Not in a space collection (default 'Space 1')", icon="ERROR")
    for key in ("thermalZoneName", "spaceTypeName", "buildingStoryName", "buildingUnitName", "constructionSetName"):
        _field(col, ob, key)


def zone_prop_name(key: str) -> str:
    """Name of the proxy property that edits the zone setpoint `key`."""
    return f"zonal_zone_{key}"


def _zone_item(ob, create: bool):
    """The ThermalZone store item of the zone `ob`'s space belongs to (None: no zone / not created yet)."""
    from .inspector import ensure_item, get_item, get_space_attr

    zone = get_space_attr(bpy.context.scene, ob, "thermalZoneName") if ob.type == "MESH" else ""
    if not zone:
        return None
    return (ensure_item if create else get_item)(bpy.context.scene, "ThermalZone", zone)


def _make_zone_prop(fd: inspector_schema.FieldDef):
    """Object proxy of a ThermalZone field: reads / writes the zone of the object's space.

    Being an Object property, Alt+click (or Alt+Enter) applies a value to every selected object, i.e. to each
    one's own zone, exactly like the Space fields.
    """
    key = fd.key

    def get(self):
        """Value of the object's thermal zone, or the field default."""
        item = _zone_item(self, False)
        return getattr(item, key) if item is not None else fd.default_value

    def set_(self, value):
        """Store the value on the object's thermal zone."""
        item = _zone_item(self, True)
        if item is not None:
            setattr(item, key, value)

    if fd.kind == inspector_schema.BOOL:
        return BoolProperty(name=fd.label, get=get, set=set_)

    def search(self, context, edit_text):
        """Suggest names of the referenced category."""
        return category_names(context.scene, fd.ref)

    return StringProperty(name=fd.label, get=get, set=set_, search=search, search_options={"SUGGESTION"})


ZONE_FIELDS = tuple(fd for fd in inspector_schema.TYPES["ThermalZone"].fields if fd.key in ZONE_PROXY_KEYS)


def draw_zone_fields(layout, context, ob):
    """HVAC of the thermal zone the object's space belongs to: ideal air loads + the four setpoint schedules."""
    from .inspector import get_space_attr

    col = split_column(layout)
    zone = get_space_attr(context.scene, ob, "thermalZoneName")
    if not zone:
        col.label(text="Set a Thermal Zone in the Space panel", icon="INFO")
        return
    col.label(text=f"Values below belong to zone '{zone}'", icon="INFO")
    field(col, ob, zone_prop_name("idealAirLoads"))
    col.separator()
    for key in inspector_schema.ZONE_SETPOINTS:
        row = field(col, ob, zone_prop_name(key))
        row.operator("object.zonal_zone_add", text="", **ik("lib_add", "ADD")).key = key
        row.operator("object.zonal_zone_clear", text="", **ik("lib_clear", "REMOVE")).key = key


def pick_target(context, event):
    """The surface object under the mouse in whichever 3D viewport it is over (None: none / not a surface)."""
    from bpy_extras import view3d_utils

    from .surface_ops import is_loose

    mx, my = event.mouse_x, event.mouse_y
    for area in context.window.screen.areas:
        if area.type != "VIEW_3D" or not (area.x <= mx < area.x + area.width and area.y <= my < area.y + area.height):
            continue
        region = next((r for r in area.regions if r.type == "WINDOW"), None)
        if region is None or not (
            region.x <= mx < region.x + region.width and region.y <= my < region.y + region.height
        ):
            return None
        rv3d = area.spaces.active.region_3d
        co = (mx - region.x, my - region.y)
        origin = view3d_utils.region_2d_to_origin_3d(region, rv3d, co)
        direction = view3d_utils.region_2d_to_vector_3d(region, rv3d, co)
        hit, _loc, _nrm, _idx, ob, _m = context.scene.ray_cast(context.view_layer.depsgraph, origin, direction)
        ob = ob.original if hit and ob is not None else None
        return ob if ob is not None and ob.type == "MESH" and not is_loose(ob) else None
    return None


class OBJECT_OT_zonal_pick_object(bpy.types.Operator):
    """Pick a surface for this field by clicking it in the viewport."""

    bl_idname = "object.zonal_pick_object"
    bl_label = "Pick Surface"
    bl_description = (
        "Eyedropper: click a surface in the 3D viewport to use it for this field (Esc / right click cancels)"
    )
    bl_options = {"REGISTER", "UNDO"}

    key: StringProperty(options={"HIDDEN"})

    @classmethod
    def poll(cls, context):
        """Needs an active mesh object."""
        return context.object is not None and context.object.type == "MESH"

    def invoke(self, context, event):
        """Show the eyedropper cursor and wait for a click."""
        self.target = context.object.name
        context.window.cursor_modal_set("EYEDROPPER")
        context.workspace.status_text_set("Click a surface to pick it   |   Esc / RMB: cancel")
        context.window_manager.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def _finish(self, context):
        """Restore the cursor and the status bar."""
        context.window.cursor_modal_restore()
        context.workspace.status_text_set(None)

    def modal(self, context, event):
        """Take the clicked surface as the value; Esc or right click cancels."""
        if event.type in {"ESC", "RIGHTMOUSE"}:
            self._finish(context)
            return {"CANCELLED"}
        if event.type == "LEFTMOUSE" and event.value == "PRESS":
            picked = pick_target(context, event)
            if picked is None:
                return {"RUNNING_MODAL"}
            self._finish(context)
            ob = bpy.data.objects.get(self.target)
            if ob is None or picked is ob:
                self.report({"WARNING"}, "Pick a different surface")
                return {"CANCELLED"}
            setattr(ob, prop_name(self.key), picked.name)
            context.area.tag_redraw()
            return {"FINISHED"}
        return {"RUNNING_MODAL"}


class OBJECT_OT_zonal_zone_add(bpy.types.Operator):
    """Create a constant schedule and use it as this zone setpoint."""

    bl_idname = "object.zonal_zone_add"
    bl_label = "New Schedule"
    bl_description = "Create a new constant schedule and use it as this setpoint of the zones of the selected objects"
    bl_options = {"REGISTER", "UNDO"}

    key: StringProperty(options={"HIDDEN"})
    name: StringProperty(name="Name")

    def invoke(self, context, event):
        """Propose a free schedule name and ask for confirmation."""
        label = inspector_schema.ZONE_SETPOINTS[self.key][0].removesuffix(" Schedule")
        self.name = unique_name(label, category_names(context.scene, "schedule"))
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        """Create the schedule and assign it to the zones of the selected objects."""
        from .inspector import ensure_item

        if not self.name or self.key not in inspector_schema.ZONE_SETPOINTS:
            return {"CANCELLED"}
        ensure_item(context.scene, "ScheduleConstant", self.name)
        for ob in _targets(context):
            setattr(ob, zone_prop_name(self.key), self.name)
        return {"FINISHED"}


class OBJECT_OT_zonal_zone_clear(bpy.types.Operator):
    """Remove this setpoint schedule from the zones."""

    bl_idname = "object.zonal_zone_clear"
    bl_label = "Clear"
    bl_description = "Remove this setpoint schedule from the zones of the selected objects"
    bl_options = {"REGISTER", "UNDO"}

    key: StringProperty(options={"HIDDEN"})

    def execute(self, context):
        """Clear the setpoint on the zones of the selected objects."""
        if self.key not in inspector_schema.ZONE_SETPOINTS:
            return {"CANCELLED"}
        for ob in _targets(context):
            if _zone_item(ob, False) is not None:
                setattr(ob, zone_prop_name(self.key), "")
        return {"FINISHED"}


def draw_boundary_fields(layout, context, ob):
    """Draw boundary condition, adjacent surface and sun / wind exposure."""
    col = split_column(layout)
    field(col, ob, prop_name("outsideBoundaryCondition"))
    if ob.get("outsideBoundaryCondition") == "Surface":
        _field(col, ob, "outsideBoundaryConditionObjectName")
    field(col, ob, prop_name("sunExposure"))
    field(col, ob, prop_name("windExposure"))


def draw_object_fields(layout, context, ob):
    """Editor for the OpenStudio properties of `ob` in one flat layout (Properties editor)."""
    draw_surface_fields(layout, context, ob)
    if is_shading(ob):  # no zone, space attributes or boundary condition
        return
    for idname, label, drawer in (
        ("zonal_obj_space", "Space", draw_space_fields),
        ("zonal_obj_zone", "Thermal Zone", draw_zone_fields),
        ("zonal_obj_boundary", "Boundary", draw_boundary_fields),
    ):
        header, body = layout.panel(idname, default_closed=False)
        header.label(text=label)
        if body is not None:
            drawer(body, context, ob)


class _SidebarPanel:
    """Location of the panels in the Zonal sidebar tab."""

    bl_space_type, bl_region_type, bl_category = "VIEW_3D", "UI", "Zonal"


class VIEW3D_PT_zonal_properties(PanelIcon, _SidebarPanel, bpy.types.Panel):
    """OpenStudio properties of the active object."""

    zonal_icon = "panel_properties"
    bl_label = "Properties"
    bl_idname = "VIEW3D_PT_zonal_properties"

    @classmethod
    def poll(cls, context):
        """Only for mesh objects."""
        return context.object is not None and context.object.type == "MESH"

    def draw(self, context):
        """Draw the surface fields."""
        draw_surface_fields(self.layout, context, context.object)


class _PropertiesSub(_SidebarPanel):
    """Shared settings of the sub panels of the Properties panel."""

    bl_parent_id = "VIEW3D_PT_zonal_properties"

    @classmethod
    def poll(cls, context):
        """Only for mesh objects that are not shading surfaces."""
        ob = context.object
        return ob is not None and ob.type == "MESH" and not is_shading(ob)


class VIEW3D_PT_zonal_properties_space(_PropertiesSub, bpy.types.Panel):
    """Space of the active object."""

    bl_label = "Space"
    bl_idname = "VIEW3D_PT_zonal_properties_space"

    def draw(self, context):
        """Draw the space fields."""
        draw_space_fields(self.layout, context, context.object)


class VIEW3D_PT_zonal_properties_zone(_PropertiesSub, bpy.types.Panel):
    """Thermal zone setpoints of the active object."""

    bl_label = "Thermal Zone"
    bl_idname = "VIEW3D_PT_zonal_properties_zone"

    def draw(self, context):
        """Draw the zone fields."""
        draw_zone_fields(self.layout, context, context.object)


class VIEW3D_PT_zonal_properties_boundary(_PropertiesSub, bpy.types.Panel):
    """Boundary condition of the active object."""

    bl_label = "Boundary"
    bl_idname = "VIEW3D_PT_zonal_properties_boundary"

    def draw(self, context):
        """Draw the boundary fields."""
        draw_boundary_fields(self.layout, context, context.object)


class VIEW3D_PT_zonal_library(PanelIcon, _SidebarPanel, bpy.types.Panel):
    """Templates and the name library."""

    zonal_icon = "panel_library"
    bl_label = "Template & Library"
    bl_idname = "VIEW3D_PT_zonal_library"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        """Draw the template buttons and the imported files."""
        sc, lay = context.scene, self.layout
        lay.use_property_split = False
        lay.use_property_decorate = False

        extras = decode_extra_templates(sc.zonal_extra_templates)
        lay.label(text="Template")
        row = lay.row(align=True)
        row.operator(
            "scene.zonal_load_template", text="Default", **ik("template_load", "FILE_BLEND")
        ).use_default = True
        row.operator("scene.zonal_import_resources", text="Add .osm…", **ik("template_load", "FILEBROWSER"))
        if sc.zonal_template_path:
            row = lay.row(align=True)
            op = row.operator(
                "scene.zonal_reveal_template", text=Path(sc.zonal_template_path).name, icon="CHECKMARK", emboss=False
            )
            op.path = sc.zonal_template_path
            row.operator("scene.zonal_clear_template", text="", **ik("template_clear", "X"))
        for i, path in enumerate(extras):
            row = lay.row(align=True)
            row.operator(
                "scene.zonal_reveal_template", text=Path(path).name, icon="CHECKMARK", emboss=False
            ).path = path
            row.operator("scene.zonal_remove_extra_template", text="", **ik("template_clear", "X")).index = i


class SCENE_OT_zonal_lib_inspect(bpy.types.Operator):
    """Show the library entry in the OpenStudio Inspector."""

    bl_idname = "scene.zonal_lib_inspect"
    bl_label = "Show in Inspector"
    bl_description = "Show the properties of the selected library entry in the OpenStudio Inspector panel"
    bl_options = {"REGISTER", "UNDO"}

    category: StringProperty(options={"HIDDEN"})
    name: StringProperty(options={"HIDDEN"})

    def execute(self, context):
        """Point the Inspector at the entry."""
        insp = context.scene.zonal_inspector
        tname = inspector_schema.type_for_category(self.category)
        if not tname or not self.name:
            return {"CANCELLED"}
        insp.picker = "TYPE"
        insp.type = tname
        insp.object = self.name
        self.report({"INFO"}, f"{self.name}: see the OpenStudio Inspector panel")
        return {"FINISHED"}


class ZONAL_UL_library(bpy.types.UIList):
    """Library items of the category chosen in `scene.zonal_library_category` (built-in filter + sort by name)."""

    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        """Draw an editable library name and the template file it comes from ("scene": from none)."""
        split = layout.split(factor=0.6)
        split.prop(item, "name", text="", emboss=False, icon="DOT")
        source = split.row()
        source.alignment = "RIGHT"
        source.active = False
        source.label(text=library_sources(context.scene).get((item.category, item.name), "scene"))

    def filter_items(self, context, data, propname):
        """Show only the chosen kind, applying the name filter and sorting."""
        items = getattr(data, propname)
        cat = context.scene.zonal_library_category
        flt = [self.bitflag_filter_item if i.category == cat else 0 for i in items]
        if self.filter_name:
            needle = self.filter_name.lower()
            flt = [f if f and needle in i.name.lower() else 0 for f, i in zip(flt, items, strict=True)]
        order = bpy.types.UI_UL_list.sort_items_by_name(items, "name") if self.use_filter_sort_alpha else []
        return flt, order


class VIEW3D_PT_zonal_library_list(_SidebarPanel, bpy.types.Panel):
    """Names available in the dropdowns."""

    bl_label = "Library"
    bl_idname = "VIEW3D_PT_zonal_library_list"
    bl_parent_id = "VIEW3D_PT_zonal_library"

    def draw(self, context):
        """Draw the kind selector, the list and its buttons."""
        sc, lay = context.scene, self.layout
        lay.use_property_decorate = False
        cat = sc.zonal_library_category
        field(lay, sc, "zonal_library_category", "Kind")
        row = lay.row()
        row.template_list("ZONAL_UL_library", "", sc, "zonal_library", sc, "zonal_library_index", rows=4)
        side = row.column(align=True)
        op = side.operator("object.zonal_lib_add", text="", **ik("lib_add", "ADD"))
        op.category, op.assign = cat, False
        active = [i for i in sc.zonal_library if i.category == cat]
        idx = sc.zonal_library_index
        if 0 <= idx < len(sc.zonal_library) and sc.zonal_library[idx].category == cat:
            op = side.operator("scene.zonal_lib_remove", text="", **ik("lib_remove", "REMOVE"))
            op.category, op.name = cat, sc.zonal_library[idx].name
            op = side.operator("scene.zonal_lib_inspect", text="", icon="VIEWZOOM")
            op.category, op.name = cat, sc.zonal_library[idx].name
        extra = len(set(category_names(sc, cat)) - {i.name for i in active})
        if extra > 0:
            lay.operator("scene.zonal_lib_sync", text=f"List {extra} more from objects / model").category = cat
        removed = excluded_names(sc, cat)
        if removed:
            header, body = lay.panel("zonal_library_removed", default_closed=True)
            header.label(text=f"Removed, not exported ({len(removed)})")
            if body is not None:
                col = body.column(align=True)
                for name in removed:
                    row = col.row(align=True)
                    row.label(text=name)
                    op = row.operator("scene.zonal_lib_restore", text="", icon="LOOP_BACK")
                    op.category, op.name = cat, name


# --- registration --------------------------------------------------------------------

CLASSES = (
    ZonalLibraryItem,
    OBJECT_OT_zonal_lib_add,
    OBJECT_OT_zonal_lib_clear,
    OBJECT_OT_zonal_pick_object,
    OBJECT_OT_zonal_zone_add,
    OBJECT_OT_zonal_zone_clear,
    SCENE_OT_zonal_lib_remove,
    SCENE_OT_zonal_lib_restore,
    SCENE_OT_zonal_lib_sync,
    SCENE_OT_zonal_lib_inspect,
    SCENE_OT_zonal_load_template,
    SCENE_OT_zonal_clear_template,
    SCENE_OT_zonal_import_resources,
    SCENE_OT_zonal_reveal_template,
    SCENE_OT_zonal_remove_extra_template,
    VIEW3D_PT_zonal_properties,
    VIEW3D_PT_zonal_properties_space,
    VIEW3D_PT_zonal_properties_zone,
    VIEW3D_PT_zonal_properties_boundary,
    VIEW3D_PT_zonal_library,
    ZONAL_UL_library,
    VIEW3D_PT_zonal_library_list,
)

_STRING_KEYS = (
    *LIBRARY_FIELDS,
    *SCHEDULE_FIELDS,
    "spaceName",
    "outsideBoundaryConditionObjectName",
    "surfaceName",
)


def register():
    """Register the classes, the scene properties and the object proxy properties."""
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.Scene.zonal_library = CollectionProperty(type=ZonalLibraryItem)
    bpy.types.Scene.zonal_library_category = EnumProperty(
        name="Kind",
        items=[(c, label, "") for c, label in LIBRARY_KINDS.items()],
        update=lambda self, _context: _select_library_item(self, self.zonal_library_category),
    )
    bpy.types.Scene.zonal_library_index = IntProperty()
    bpy.types.Scene.zonal_template_path = StringProperty(
        name="Template",
        description="Main template file, read when you export or run a script on the scene",
        subtype="FILE_PATH",
        update=_on_templates,
    )
    bpy.types.Scene.zonal_extra_templates = StringProperty(  # JSON, see tools_core
        name="Imported Resources",
        description="More template files, read when you export or run a script on the scene",
        default="",
        update=_on_templates,
    )
    bpy.types.Scene.zonal_excluded = StringProperty(  # JSON, see tools_core
        name="Removed Names", description="Names removed from the library: the export skips them", default=""
    )
    for key in _STRING_KEYS:
        setattr(bpy.types.Object, prop_name(key), _make_string_prop(key))
    for key in ENUM_FIELDS:
        setattr(bpy.types.Object, prop_name(key), _make_enum_prop(key))
    for fd in ZONE_FIELDS:
        setattr(bpy.types.Object, zone_prop_name(fd.key), _make_zone_prop(fd))


def unregister():
    """Remove the properties and unregister the classes."""
    for key in _STRING_KEYS + tuple(ENUM_FIELDS):
        delattr(bpy.types.Object, prop_name(key))
    for fd in ZONE_FIELDS:
        delattr(bpy.types.Object, zone_prop_name(fd.key))
    del bpy.types.Scene.zonal_library_index
    del bpy.types.Scene.zonal_library_category
    del bpy.types.Scene.zonal_template_path
    del bpy.types.Scene.zonal_extra_templates
    del bpy.types.Scene.zonal_excluded
    del bpy.types.Scene.zonal_library
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
