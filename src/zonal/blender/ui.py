"""Blender operators, panels and preferences (imports bpy)."""

from __future__ import annotations

from pathlib import Path

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty, StringProperty
from bpy_extras.io_utils import ExportHelper, ImportHelper

from ..core.osm.osm_builder import OPTIONAL_TEMPLATE_TYPES, TEMPLATE_TYPES, BuildOptions, BuildReport
from .data import surface_data
from .icons import PanelIcon, ik

ADDON_ID = __package__.rsplit(".", 1)[0]  # "zonal" or "bl_ext.<repo>.zonal"


def prefs():
    """The add-on preferences, None when the add-on is not installed as one (e.g. in tests)."""
    try:
        return bpy.context.preferences.addons[ADDON_ID].preferences
    except (KeyError, AttributeError):
        return None


LAST_MESSAGES: list[str] = []  # every warning of the last export / import ("Show Errors and Warnings")
REPORT_BANNER_MAX = 10


def report_messages(op, warnings) -> None:
    """Remember all warnings of an export / import and show the first few as status bar messages."""
    LAST_MESSAGES[:] = [str(w) for w in warnings]
    p = prefs()
    if p is not None and not p.show_warnings:
        return
    limit = p.warning_banner_max if p is not None else REPORT_BANNER_MAX
    for w in LAST_MESSAGES[:limit]:
        op.report({"WARNING"}, w)
    if len(LAST_MESSAGES) > limit:
        op.report({"WARNING"}, f"{len(LAST_MESSAGES) - limit} more: File > Show Errors and Warnings")


class SCENE_OT_zonal_show_warnings(bpy.types.Operator):
    """List every warning of the last OpenStudio export / import."""

    bl_idname = "scene.zonal_show_warnings"
    bl_label = "Show Errors and Warnings"
    bl_description = (
        "List every warning of the last OpenStudio export / import (also written to the text 'Zonal Report')"
    )

    def invoke(self, context, event):
        """Write the warnings to the text 'Zonal Report' and open the dialog."""
        text = bpy.data.texts.get("Zonal Report") or bpy.data.texts.new("Zonal Report")
        text.clear()
        text.write("\n".join(LAST_MESSAGES) if LAST_MESSAGES else "No warnings.")
        return context.window_manager.invoke_props_dialog(self, width=520)

    def execute(self, context):
        """Nothing to do: the dialog only shows information."""
        return {"FINISHED"}

    def draw(self, context):
        """Draw the first twenty warnings."""
        col = self.layout.column(align=True)
        if not LAST_MESSAGES:
            col.label(text="No warnings in the last export / import.", icon="CHECKMARK")
            return
        col.label(text=f"{len(LAST_MESSAGES)} warning(s):", icon="ERROR")
        for w in LAST_MESSAGES[:20]:
            col.label(text=w if len(w) < 90 else w[:87] + "...")
        if len(LAST_MESSAGES) > 20:
            col.label(text="... see the text 'Zonal Report'")


def _on_unit_system(self, context):
    """Switch the current scene's display units (the stored geometry stays in metres)."""
    us = context.scene.unit_settings
    if self.unit_system == "IP":
        us.system, us.length_unit = "IMPERIAL", "FEET"
    else:
        us.system, us.length_unit = "METRIC", "METERS"


def _on_path_changed(self, context):
    """Forget the cached backend status when the OpenStudio path changes."""
    global _status
    _status = None


class ZonalPreferences(bpy.types.AddonPreferences):
    """Preferences of the Zonal add-on."""

    bl_idname = ADDON_ID

    openstudio_path: StringProperty(
        name="OpenStudio Install",
        subtype="DIR_PATH",
        update=_on_path_changed,
        description="Only needed when the extension was installed without the bundled wheel: an OpenStudio install "
        "folder (contains Python/openstudio.py and bin/) whose Python version matches Blender's",
    )

    openstudio_app_path: StringProperty(
        name="OpenStudio Application",
        subtype="FILE_PATH",
        default="",
        description="OpenStudioApp executable used by 'Open in OpenStudioApplication' "
        "(e.g. C:\\openstudioapplication-<version>\\bin\\OpenStudioApp.exe)",
    )

    show_warnings: BoolProperty(
        name="Show Warnings After Export / Import",
        default=True,
        description="Report the translation warnings (first ten) in the status bar. "
        "All of them stay available through 'Show Errors and Warnings'",
    )
    new_zone_for_space: BoolProperty(
        name="New Thermal Zone for Each New Space",
        default=True,
        description="Every space gets a thermal zone named like it: default of 'Create Spaces From Diagram', "
        "and on export for spaces that have none",
    )
    center_far_imports: BoolProperty(
        name="Center Far Away Imports",
        default=True,
        description="Import: move a model whose center is more than 1000 m from the origin to the origin (in plan, "
        "heights are kept). Turn off to keep the coordinates of the file, e.g. to import several files of one site",
    )
    auto_refresh_render: BoolProperty(
        name="Auto-Update Render Mode",
        default=True,
        description="While a render mode (colour by surface type, zone, ...) is on, re-colour the viewport "
        "automatically after every scene change. Turn off for very large scenes",
    )
    warning_banner_max: IntProperty(
        name="Warnings Shown in Status Bar",
        default=REPORT_BANNER_MAX,
        min=1,
        max=100,
        description="How many translation warnings are reported after an export / import (the rest stay in 'Show Errors and Warnings')",
    )
    snap_radius_px: FloatProperty(
        name="Snap Radius",
        default=14.0,
        min=2.0,
        max=60.0,
        subtype="PIXEL",
        description="Draw tools: pixel distance within which the cursor snaps to a vertex, midpoint or edge",
    )
    snap_max_edges: IntProperty(
        name="Snap Edge Budget",
        default=400_000,
        min=1000,
        description="Draw tools: maximum number of scene edges cached for snapping (objects beyond it are not snapped to)",
    )
    displace_offset: FloatProperty(
        name="Sub Surface Offset",
        default=0.08,
        min=0.0,
        unit="LENGTH",
        description="Viewport-only offset of sub surfaces along their normal (avoids z-fighting with the host surface). "
        "Applies to sub surfaces created or changed afterwards",
    )
    plane_fix_tol: FloatProperty(
        name="Out-of-Plane Tolerance",
        default=1e-4,
        min=0.0,
        precision=5,
        unit="LENGTH",
        description="Export: vertices further than this (metres) from the best-fit plane are projected onto it",
    )
    plane_warn_dist: FloatProperty(
        name="Out-of-Plane Warning Distance",
        default=0.0254,
        min=0.0,
        precision=4,
        unit="LENGTH",
        description="Export: projecting a vertex further than this (metres) is reported as a warning",
    )
    sub_plane_dist: FloatProperty(
        name="Sub Surface Plane Distance",
        default=0.05,
        min=0.0,
        precision=4,
        unit="LENGTH",
        description="Export: a sub surface within this distance (metres) of its base surface plane still belongs to it",
    )
    sub_parallel: FloatProperty(
        name="Sub Surface Parallel Limit",
        default=0.98,
        min=0.0,
        max=1.0,
        description="Export: minimum |cos| between sub surface and base surface normals for the relaxed parent search",
    )
    disable_user_scripts: BoolProperty(
        name="Disable OpenStudio Scripts",
        default=False,
        description="Hide the Scripts panel's Run button (the scripts change the model)",
    )
    unit_system: EnumProperty(
        name="Unit System",
        items=[("SI", "SI", "Metric display units"), ("IP", "IP", "Imperial display units (feet, inches)")],
        default="SI",
        update=_on_unit_system,
        description="Display units of the current scene. Exported models are always SI",
    )

    def draw(self, context):
        """Draw the preferences, with collapsible groups for draw tools and geometry repair."""
        self.layout.use_property_split = True
        self.layout.use_property_decorate = False
        self.layout.label(text="Zonal", **ik("logo"))
        self.layout.prop(self, "openstudio_path")
        self.layout.prop(self, "openstudio_app_path")
        self.layout.prop(self, "unit_system")
        self.layout.prop(self, "show_warnings")
        self.layout.prop(self, "new_zone_for_space")
        self.layout.prop(self, "center_far_imports")
        self.layout.prop(self, "auto_refresh_render")
        self.layout.prop(self, "warning_banner_max")
        self.layout.prop(self, "disable_user_scripts")
        header, body = self.layout.panel("zonal_prefs_draw", default_closed=True)
        header.label(text="Draw Tools")
        if body is not None:
            for key in ("snap_radius_px", "snap_max_edges", "displace_offset"):
                body.prop(self, key)
        header, body = self.layout.panel("zonal_prefs_repair", default_closed=True)
        header.label(text="Geometry Repair on Export")
        if body is not None:
            for key in ("plane_fix_tol", "plane_warn_dist", "sub_plane_dist", "sub_parallel"):
                body.prop(self, key)
        ok, msg = backend_status()
        self.layout.label(text=msg, icon="CHECKMARK" if ok else "ERROR")


# --- openstudio discovery ------------------------------------------------------------

_status: tuple[bool, str] | None = None  # cached: panels redraw constantly


def load_openstudio():
    """The `openstudio` module: bundled wheel first, else the install set in the preferences."""
    from ..core.osm import openstudio_env

    p = prefs()
    return openstudio_env.load(bpy.path.abspath(p.openstudio_path) if p and p.openstudio_path else "")


def backend_status() -> tuple[bool, str]:
    """Whether OpenStudio can be loaded, with its version or the error message (cached)."""
    global _status
    if _status is None:
        try:
            _status = True, f"OpenStudio {load_openstudio().openStudioLongVersion()}"
        except ImportError as e:
            _status = False, str(e)
    return _status


# --- export --------------------------------------------------------------------------


SPACE_ATTR_KEYS = (  # properties of the Space (one value per space), not of a single surface
    "spaceTypeName",
    "buildingStoryName",
    "buildingUnitName",
    "constructionSetName",
    "thermalZoneName",
)
ZONE_ATTR_KEYS = ("airLoopHVACNames",)  # properties of the Thermal Zone: one value per zone (all its spaces)
FORCED_KEY = "!space"  # overrides[name][FORCED_KEY] = {extra: value} that beat the object's own extras (None drops it)


def default_space_overrides(objects) -> dict[str, dict]:
    """Per mesh object: its extras overrides. The space of a surface is its (original) collection.

    Space attributes (`SPACE_ATTR_KEYS`) live on the Space (Inspector store) and air loops (`ZONE_ATTR_KEYS`) on the
    thermal zone's store item: per-surface values of an object that belongs to a space are dropped (forced to None).
    Only objects without any space keep their own values.
    """
    from ..core.tools_core import AUX_COLLECTIONS
    from .edit.surface_ops import _space_of
    from .panels.inspector import get_item, get_space_attr

    scene = bpy.context.scene
    root = scene.collection
    out: dict[str, dict] = {}
    for ob in objects:
        if ob.type != "MESH":
            continue
        users = ob.users_collection
        if any(c.name in AUX_COLLECTIONS for c in users):
            continue
        cols = [c for c in users if c != root]
        forced: dict = {}
        if _space_of(ob):
            forced.update(dict.fromkeys((*SPACE_ATTR_KEYS, *ZONE_ATTR_KEYS)))
        own = ob.get("spaceName")
        if cols and own != cols[0].name and surface_data.surface_type(ob) != "SpaceShading":
            # the collection IS the space of a surface; a stale `spaceName` property must not move it
            forced["spaceName"] = cols[0].name
        zitem = get_item(scene, "ThermalZone", get_space_attr(scene, ob, "thermalZoneName"))
        loops = [n.strip() for n in (getattr(zitem, "airLoops", "") or "").split(",") if n.strip()]
        if loops:  # air loops serve the thermal zone: every surface of the zone gets the zone's value
            forced["airLoopHVACNames"] = {str(i): n for i, n in enumerate(loops)}
        out[ob.name] = {FORCED_KEY: forced} if forced else {}
    return out


DISPLACE_NAME = "Zonal Displace"
DISPLACE_OFFSET = 0.08  # scene units along the normal; avoids z-fighting between sub surface and host


def sync_subsurface_displace(ob) -> None:
    """Sub surfaces get a viewport-only Displace modifier (small normal offset); other objects lose ours."""
    if ob.type != "MESH":
        return
    from ..core import schema

    mod = ob.modifiers.get(DISPLACE_NAME)
    if surface_data.surface_type(ob) in schema.SUBSURFACE_TYPES:
        if mod is None:
            mod = ob.modifiers.new(DISPLACE_NAME, "DISPLACE")
            mod.mid_level = 0.0
            p = prefs()
            mod.strength = p.displace_offset if p is not None else DISPLACE_OFFSET
            mod.direction = "NORMAL"
            mod.show_render = False
    elif mod is not None:
        ob.modifiers.remove(mod)


def export_gltf(context, filepath: str, use_selection: bool):
    """Blender's glTF exporter with the OpenStudio-friendly options (standalone glTF export)."""
    # the offset is a viewing aid only: switch our modifiers off while the exporter applies the others
    muted = []
    for ob in context.scene.objects:
        sync_subsurface_displace(ob)
        mod = ob.modifiers.get(DISPLACE_NAME) if ob.type == "MESH" else None
        if mod is not None and mod.show_viewport:
            mod.show_viewport = False
            muted.append(mod)
    try:
        return _export_gltf(context, filepath, use_selection)
    finally:
        for mod in muted:
            mod.show_viewport = True


def _export_gltf(context, filepath: str, use_selection: bool):
    """Run Blender's glTF exporter as GLB with custom properties and without materials, cameras or animation."""
    kwargs = dict(
        filepath=filepath,
        export_format="GLB",
        export_extras=True,
        export_yup=False,
        use_selection=use_selection,
        export_apply=True,
        export_cameras=False,
        export_lights=False,
        export_materials="NONE",
        export_normals=False,
        export_texcoords=False,
        export_animations=False,
        export_skins=False,
        export_morph=False,
    )
    # tolerate option renames between Blender releases
    props = bpy.ops.export_scene.gltf.get_rna_type().properties  # ty: ignore[missing-argument]
    kwargs = {k: v for k, v in kwargs.items() if k in props}
    return bpy.ops.export_scene.gltf(**kwargs)


def export_targets(context, use_selection: bool) -> dict[str, dict]:
    """{object name: default extras} of the objects that count for an export (loose geometry is excluded)."""
    objs = list(context.selected_objects if use_selection else context.scene.objects)
    return default_space_overrides(objs)


def build_options(
    context: bpy.types.Context,
    overrides: dict,
    *,
    scale: float,
    create_constructions: bool = True,
    match_surfaces: bool = False,
    pixel_shadows: bool = True,
) -> BuildOptions:
    """`BuildOptions` from the scene's template settings, the preferences and the operator options.

    Args:
        context: Blender context.
        overrides: Object name -> default extras.
        scale: Blender units to metres.
        create_constructions: Create placeholder constructions.
        match_surfaces: Match coincident surfaces after the build.
        pixel_shadows: Let EnergyPlus calculate shadows by PixelCounting.
    """
    from .panels.props import excluded_pairs, extra_template_paths, template_osm_path  # lazy: props imports this module

    sc = context.scene
    template = sc.zonal.template_path
    template = template_osm_path(bpy.path.abspath(template)) if template else ""
    p = prefs()
    tolerances = (
        {k: getattr(p, k) for k in ("plane_fix_tol", "plane_warn_dist", "sub_plane_dist", "sub_parallel")}
        if p is not None
        else {}
    )
    return BuildOptions(
        **tolerances,
        new_zone_for_space=bool(p is not None and p.new_zone_for_space),
        y_up=False,
        scale=scale,
        create_constructions=create_constructions,
        match_surfaces=match_surfaces,
        pixel_shadows=pixel_shadows,
        overrides=overrides,
        excluded=excluded_pairs(sc),
        template_osm=template,
        extra_templates=[
            (template_osm_path(bpy.path.abspath(path)), [*TEMPLATE_TYPES, *OPTIONAL_TEMPLATE_TYPES])
            for path in extra_template_paths(sc)
        ],
    )


def scene_faces(context, overrides: dict, scale: float):
    """The scene as faces for `osm_builder`, read directly from the Blender meshes (no glTF file)."""
    from .data.scene import collect_scene
    from .panels.inspector import export_json  # lazy: blender_inspector imports blender_props

    return collect_scene(context, overrides, scale=scale, store_json=export_json(context.scene))


def run_build(context, osm_path: str, overrides: dict, opts: BuildOptions, fmt: str = "osm") -> BuildReport:
    """Write the scene as .osm (or gbXML) with the OpenStudio API; the faces come straight from the meshes."""
    load_openstudio()
    from ..core.osm.osm_builder import (
        scene_to_gbxml,
        scene_to_idf,
        scene_to_idf_untranslated,
        scene_to_osm,
        scene_to_sdd,
    )

    faces = scene_faces(context, overrides, opts.scale)
    writer = {
        "gbxml": scene_to_gbxml,
        "idf": scene_to_idf,
        "idf_untranslated": scene_to_idf_untranslated,
        "sdd": scene_to_sdd,
    }.get(fmt, scene_to_osm)
    return writer(faces, osm_path, opts)


class _ExportOptions:
    """Options and pipeline shared by the .osm and gbXML exporters (`fmt` selects the writer)."""

    fmt = "osm"

    use_selection: BoolProperty(name="Selection Only", default=False)
    apply_unit_scale: BoolProperty(
        name="Apply Unit Scale",
        default=True,
        description="Multiply coordinates by the scene's Unit Scale so that 1 Blender unit = Unit Scale metres",
    )
    create_constructions: BoolProperty(
        name="Placeholder Constructions",
        default=True,
        description="Create empty constructions for every constructionName found",
    )
    match_surfaces: BoolProperty(
        name="Match Surfaces", default=False, description="Link coincident surfaces of different spaces"
    )
    pixel_shadows: BoolProperty(
        name="Accurate Shadows",
        default=True,
        description="Let EnergyPlus calculate shadows on the graphics card (PixelCounting). The default method "
        "misses many shadows of L-shaped roofs and walls. Not used if a shading surface has a transmittance schedule",
    )

    def writer_format(self) -> str:
        """Output format passed to the build; subclasses may derive it from their options."""
        return self.fmt

    def execute(self, context):
        """Build the OpenStudio model from the scene and write it to the chosen file."""
        out = Path(self.filepath)
        try:
            overrides = export_targets(context, self.use_selection)
            if not overrides:
                self.report({"ERROR"}, "No mesh objects to export")
                return {"CANCELLED"}
            scale = context.scene.unit_settings.scale_length if self.apply_unit_scale else 1.0
            opts = build_options(
                context,
                overrides,
                scale=scale,
                create_constructions=self.create_constructions,
                match_surfaces=self.match_surfaces,
                pixel_shadows=self.pixel_shadows,
            )
            report = run_build(context, str(out), overrides, opts, self.writer_format())
        except Exception as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        report_messages(self, report.warnings)
        self.report({"INFO"}, f"Wrote {out.name}: {report.summary()}")
        return {"FINISHED"}


class EXPORT_SCENE_OT_openstudio_osm(_ExportOptions, bpy.types.Operator, ExportHelper):
    """Export mesh objects as an OpenStudio model."""

    bl_idname = "export_scene.openstudio_osm"
    bl_label = "Export OpenStudio Model (.osm)"
    bl_description = (
        "Export mesh objects as OpenStudio surfaces (direct, with the OpenStudio API), "
        "using the OpenStudio custom properties"
    )
    filename_ext = ".osm"
    filter_glob: StringProperty(default="*.osm", options={"HIDDEN"})


class EXPORT_SCENE_OT_openstudio_gbxml(_ExportOptions, bpy.types.Operator, ExportHelper):
    """Export mesh objects as gbXML."""

    bl_idname = "export_scene.openstudio_gbxml"
    bl_label = "Export gbXML (.xml)"
    bl_description = (
        "Export mesh objects as a gbXML file: the OpenStudio model is built first, "
        "then written with OpenStudio's gbXML translator"
    )
    filename_ext = ".xml"
    filter_glob: StringProperty(default="*.xml;*.gbxml", options={"HIDDEN"})
    fmt = "gbxml"


class EXPORT_SCENE_OT_openstudio_idf(_ExportOptions, bpy.types.Operator, ExportHelper):
    """Export mesh objects as an EnergyPlus IDF."""

    bl_idname = "export_scene.openstudio_idf"
    bl_label = "Export EnergyPlus IDF (.idf)"
    bl_description = (
        "Export mesh objects as an EnergyPlus .idf: the OpenStudio model is built first, "
        "then written with OpenStudio's EnergyPlus forward translator"
    )
    filename_ext = ".idf"
    filter_glob: StringProperty(default="*.idf", options={"HIDDEN"})
    fmt = "idf"
    untranslated: BoolProperty(
        name="Untranslated",
        default=False,
        description="Write the OpenStudio (OS:) objects as IDF text without the EnergyPlus translation",
    )

    def writer_format(self) -> str:
        """ "idf", or "idf_untranslated" for OpenStudio objects written as IDF text."""
        return "idf_untranslated" if self.untranslated else "idf"


class EXPORT_SCENE_OT_openstudio_sdd(_ExportOptions, bpy.types.Operator, ExportHelper):
    """Export mesh objects as an SDD file."""

    bl_idname = "export_scene.openstudio_sdd"
    bl_label = "Export SDD (.xml)"
    bl_description = (
        "Export mesh objects as a California Simulation Data Dictionary file: the OpenStudio model is built "
        "first, then written with OpenStudio's SDD translator"
    )
    filename_ext = ".xml"
    filter_glob: StringProperty(default="*.xml;*.sdd", options={"HIDDEN"})
    fmt = "sdd"


class SCENE_OT_zonal_open_in_app(bpy.types.Operator):
    """Export the scene and open it in the OpenStudio Application."""

    bl_idname = "scene.zonal_open_in_app"
    bl_label = "Open in OpenStudioApplication"
    bl_description = (
        "Export the scene as an .osm (next to the .blend file, or in the temp folder when it is "
        "unsaved) and open it in the OpenStudio Application"
    )

    def execute(self, context):
        """Write the .osm and start the application set in the preferences."""
        import subprocess
        import tempfile

        p = prefs()
        exe = Path(bpy.path.abspath(p.openstudio_app_path)) if p and p.openstudio_app_path else None
        if exe is None or not exe.is_file():
            self.report({"ERROR"}, "Set the OpenStudioApplication executable in the add-on preferences")
            return {"CANCELLED"}
        try:
            overrides = export_targets(context, False)
            if not overrides:
                self.report({"ERROR"}, "No mesh objects to export")
                return {"CANCELLED"}
            blend = Path(bpy.data.filepath) if bpy.data.filepath else None
            folder = blend.parent if blend else Path(tempfile.gettempdir()) / "zonal"
            folder.mkdir(parents=True, exist_ok=True)
            out = folder / f"{blend.stem if blend else 'untitled'}.osm"
            opts = build_options(context, overrides, scale=context.scene.unit_settings.scale_length)
            report = run_build(context, str(out), overrides, opts)
            subprocess.Popen([str(exe), str(out)], cwd=str(exe.parent))
        except Exception as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        report_messages(self, report.warnings)
        self.report({"INFO"}, f"Opened {out} in OpenStudioApplication")
        return {"FINISHED"}


def export_gltf_objects(context, filepath: str, names) -> None:
    """Standalone glTF export of the named objects; the Inspector store travels as the scene extra `zonalModel`."""
    from .panels.inspector import export_json  # lazy: blender_inspector imports blender_props

    keep = [o for o in context.view_layer.objects if o.select_get()]
    active = context.view_layer.objects.active
    for o in context.view_layer.objects:
        o.select_set(o.name in names)
    store = export_json(context.scene)
    if store:
        context.scene["zonalModel"] = store
    # the glTF has no collections: write the space (and its attributes) on every surface for the file only
    from .edit.surface_ops import space_collection
    from .panels.inspector import SPACE_ATTR_FIELD, get_item, get_space_attr

    temp: list[tuple] = []
    for n in names:
        ob = bpy.data.objects.get(n)
        if ob is None:
            continue
        vals = surface_data.extras(ob)  # Object.zonal: Blender's glTF exporter only writes custom properties
        vals.update(names[n].get(FORCED_KEY, {}) if isinstance(names, dict) else {})
        space = space_collection(ob)
        if space and surface_data.surface_type(ob) != "SpaceShading":
            vals["spaceName"] = space
        for key in SPACE_ATTR_FIELD:
            if v := get_space_attr(context.scene, ob, key):
                vals[key] = v
        zitem = get_item(context.scene, "ThermalZone", vals.get("thermalZoneName") or "")
        loops = [n.strip() for n in (getattr(zitem, "airLoops", "") or "").split(",") if n.strip()]
        if loops:  # air loops belong to the thermal zone
            vals["airLoopHVACNames"] = {str(i): n for i, n in enumerate(loops)}
        for k, v in vals.items():
            for idb in (
                (ob, ob.data) if v is None and ob.data is not None else (ob,)
            ):  # None: hide a stale value on the object and mesh
                old = idb.get(k)
                temp.append((idb, k, old.to_dict() if hasattr(old, "to_dict") else old))
                if v is None:
                    idb.pop(k, None)
                else:
                    idb[k] = v
    try:
        export_gltf(context, filepath, True)
    finally:
        for ob, k, old in reversed(temp):
            if old is None:
                if k in ob:
                    del ob[k]
            else:
                ob[k] = old
        if "zonalModel" in context.scene:
            del context.scene["zonalModel"]
        for o in context.view_layer.objects:
            o.select_set(o in keep)
        context.view_layer.objects.active = active


class EXPORT_SCENE_OT_openstudio_gltf(bpy.types.Operator, ExportHelper):
    """Export a glTF with the OpenStudio custom properties."""

    bl_idname = "export_scene.openstudio_gltf"
    bl_label = "Export OpenStudio glTF (.glb)"
    bl_description = (
        "Standalone glTF export (Blender's glTF exporter) with the OpenStudio custom properties as "
        "extras. The .osm / gbXML exporters do not use it"
    )
    filename_ext = ".glb"
    filter_glob: StringProperty(default="*.glb", options={"HIDDEN"})
    use_selection: BoolProperty(name="Selection Only", default=False)

    def execute(self, context):
        """Export the selected or all mesh objects as GLB."""
        try:
            names = export_targets(context, self.use_selection)
            if not names:
                self.report({"ERROR"}, "No mesh objects to export")
                return {"CANCELLED"}
            export_gltf_objects(context, self.filepath, names)
        except Exception as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        self.report({"INFO"}, f"Wrote {Path(self.filepath).name}")
        return {"FINISHED"}


# --- import --------------------------------------------------------------------------


def run_read(osm_path: str, fmt: str = "osm") -> dict:
    """Read a model file of format `fmt` ("osm", "gbxml", "idf" or "sdd") into plain scene data."""
    load_openstudio()
    from ..core.osm.osm_reader import read_gbxml, read_idf, read_osm, read_sdd

    return {"gbxml": read_gbxml, "idf": read_idf, "sdd": read_sdd}.get(fmt, read_osm)(osm_path)


def center_import(data: dict) -> None:
    """Move an imported model that is far away to the origin (see the preferences), noted as a warning in `data`."""
    from ..core.osm.osm_reader import center_far_model

    p = prefs()
    if p is not None and not p.center_far_imports:
        return
    if offset := center_far_model(data):
        x, y = offset
        data["warnings"].insert(0, f"Model is far from the origin: moved by ({-x:.0f}, {-y:.0f}) m")


def _scene_collections(scene) -> dict:
    """Collection -> parent collection, for every collection of the scene."""
    parents, todo = {}, [scene.collection]
    while todo:
        parent = todo.pop()
        for child in parent.children:
            if child not in parents:
                parents[child] = parent
                todo.append(child)
    return parents


def build_scene(
    context: bpy.types.Context, data: dict, scale: float, collection_name: str, previous: dict | None = None
) -> dict[str, int]:
    """Create one mesh object (a single polygon face) per model surface, one collection per space.

    Args:
        context: Blender context.
        data: Scene data of `osm_reader.read_model`.
        scale: Metres to Blender units.
        collection_name: Name of the new collection holding the space collections.
        previous: Object name -> collection of the (already removed) objects the data replaces. The scene is then
            updated in place: existing collections are reused, no top collection is added and new spaces go next to
            the replaced ones.
    """
    cols: dict[str, bpy.types.Collection] = {}
    if previous:
        parents = _scene_collections(context.scene)
        cols = {c.name: c for c in parents}
        siblings = [parents[c] for c in previous.values() if c in parents]
        root = max(siblings, key=siblings.count) if siblings else context.scene.collection
    else:
        root = bpy.data.collections.new(collection_name)
        context.scene.collection.children.link(root)
    counts: dict[str, int] = {}
    created: dict[str, bpy.types.Object] = {}  # surface name in the file -> object (Blender may rename it)
    pending: list[tuple] = []  # (object, its own extras)
    space_values: dict[str, dict[str, str]] = {}
    zone_loops: dict[str, str] = {}
    from .panels.inspector import SPACE_ATTR_FIELD as SPACE_FIELD_OF_KEY

    for item in data["objects"]:
        poly = item["polygon"]
        if len(poly) < 3:
            continue
        label = item["space"] or {"shading": "Shading"}.get(item["kind"], "Unassigned")
        # an object without a space (shading, ...) stays in the collection it was in
        target = None if item["space"] or not previous else previous.get(item["name"])
        if target is None:
            if label not in cols:
                cols[label] = bpy.data.collections.new(label)
                root.children.link(cols[label])
            target = cols[label]
        mesh = bpy.data.meshes.new(item["name"])
        mesh.from_pydata([tuple(c * scale for c in p) for p in poly], [], [tuple(range(len(poly)))])
        mesh.update()
        ob = bpy.data.objects.new(item["name"], mesh)
        target.objects.link(ob)
        created[item["name"]] = ob
        own: dict = {}
        zone = item["props"].get("thermalZoneName")
        for k, v in item["props"].items():
            if k == "airLoopHVACNames" and zone:  # air loops serve the zone: stored once on the zone
                from ..core import schema

                names = schema.indexed(v)
                if names:
                    zone_loops.setdefault(zone, ", ".join(names))
            elif k in SPACE_FIELD_OF_KEY and item["space"]:  # space values live on the space, once
                space_values.setdefault(item["space"], {}).setdefault(SPACE_FIELD_OF_KEY[k], v)
            elif k == "spaceName" and item["kind"] != "shading":  # the collection is the space
                continue
            else:
                own[k] = cols.get(v, v) if k == "spaceName" else v  # a shaded space: its collection
        pending.append((ob, own))
        counts[item["kind"]] = counts.get(item["kind"], 0) + 1
    for ob, own in pending:  # after every object exists: adjacent / parent surfaces are object pointers
        for k, v in surface_data.apply_extras(ob, own, created).items():
            ob[k] = v.name if isinstance(v, bpy.types.ID) else v
        sync_subsurface_displace(ob)
    if zone_loops:
        from .panels.inspector import ensure_item

        for zone, loops in zone_loops.items():
            ensure_item(context.scene, "ThermalZone", zone).airLoops = loops
    from .edit.rebuild import store_shell

    for space, shell in data.get("shells", {}).items():  # "Rebuild Rooms"
        if space in cols:
            faces = [[[c * scale for c in p] for p in f] for f in shell["faces"]]
            store_shell(cols[space], faces, shell["area"] * scale**2, shell["volume"] * scale**3)
    for space, fields in space_values.items():
        # the collection itself (its name may have got a ".001" suffix); a space's values live on it
        col = cols.get(space)
        if col is not None:
            for field, v in fields.items():
                setattr(col.zonal, field, v)
    from .panels import daylighting

    if n := daylighting.create(context, data, cols, root, scale):
        counts["daylighting"] = n
    context.scene["northAxis"] = float(data.get("northAxis") or 0.0)
    if data.get("shadingControls"):  # definitions travel as a scene property; sub surfaces refer to them by name
        context.scene["shadingControls"] = data["shadingControls"]
    elif "shadingControls" in context.scene:
        del context.scene["shadingControls"]
    return counts


class _ImportOptions:
    """Options and import logic shared by the OpenStudio based import operators."""

    fmt = "osm"

    apply_unit_scale: BoolProperty(
        name="Apply Unit Scale",
        default=True,
        description="Divide coordinates (metres) by the scene's Unit Scale, the inverse of the export option",
    )

    def execute(self, context):
        """Read the file and create its mesh objects in the scene."""
        src = Path(self.filepath)
        try:
            data = run_read(str(src), self.fmt)
            center_import(data)
            scale = 1.0 / (context.scene.unit_settings.scale_length or 1.0) if self.apply_unit_scale else 1.0
            counts = build_scene(context, data, scale, src.stem)
        except Exception as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        report_messages(self, data.get("warnings", []))
        self.report(
            {"INFO"}, f"Imported {src.name}: " + (", ".join(f"{n} {k}" for k, n in counts.items()) or "nothing")
        )
        return {"FINISHED"}


class IMPORT_SCENE_OT_openstudio_osm(_ImportOptions, bpy.types.Operator, ImportHelper):
    """Import an OpenStudio model."""

    bl_idname = "import_scene.openstudio_osm"
    bl_label = "Import OpenStudio Model (.osm)"
    bl_description = (
        "Import the surfaces, sub surfaces and shading of an OpenStudio model as mesh objects "
        "(one collection per space) carrying the OpenStudio custom properties"
    )
    bl_options = {"REGISTER", "UNDO"}
    filename_ext = ".osm"
    filter_glob: StringProperty(default="*.osm", options={"HIDDEN"})


class IMPORT_SCENE_OT_openstudio_gbxml(_ImportOptions, bpy.types.Operator, ImportHelper):
    """Import a gbXML file."""

    bl_idname = "import_scene.openstudio_gbxml"
    bl_label = "Import gbXML (.xml)"
    bl_description = (
        "Import a gbXML file (through OpenStudio's gbXML translator) as mesh objects, "
        "one collection per space, carrying the OpenStudio custom properties"
    )
    bl_options = {"REGISTER", "UNDO"}
    filename_ext = ".xml"
    filter_glob: StringProperty(default="*.xml;*.gbxml", options={"HIDDEN"})
    fmt = "gbxml"


class IMPORT_SCENE_OT_openstudio_idf(_ImportOptions, bpy.types.Operator, ImportHelper):
    """Import an EnergyPlus IDF."""

    bl_idname = "import_scene.openstudio_idf"
    bl_label = "Import EnergyPlus IDF (.idf)"
    bl_description = (
        "Import an EnergyPlus .idf (through OpenStudio's reverse translator) as mesh objects, "
        "one collection per space, carrying the OpenStudio custom properties"
    )
    bl_options = {"REGISTER", "UNDO"}
    filename_ext = ".idf"
    filter_glob: StringProperty(default="*.idf", options={"HIDDEN"})
    fmt = "idf"


class IMPORT_SCENE_OT_openstudio_sdd(_ImportOptions, bpy.types.Operator, ImportHelper):
    """Import an SDD file."""

    bl_idname = "import_scene.openstudio_sdd"
    bl_label = "Import SDD (.xml)"
    bl_description = (
        "Import a California Simulation Data Dictionary file (through OpenStudio's SDD translator) as mesh objects, "
        "one collection per space, carrying the OpenStudio custom properties"
    )
    bl_options = {"REGISTER", "UNDO"}
    filename_ext = ".xml"
    filter_glob: StringProperty(default="*.xml;*.sdd", options={"HIDDEN"})
    fmt = "sdd"


def gltf_items(scene) -> dict:
    """GltfScene (faces + extras) -> the dict `build_scene` takes (same shape as `osm_reader.read_model`)."""
    from ..core import schema

    objects = []
    for f in scene.faces:
        stype = f.extras.get("surfaceType", "")
        kind = (
            "subsurface"
            if stype in schema.SUBSURFACE_TYPES
            else "shading"
            if stype in schema.SHADING_TYPES
            else "partition"
            if stype == schema.PARTITION_TYPE
            else "surface"
        )
        objects.append(
            {
                "name": f.name,
                "kind": kind,
                "space": str(f.extras.get("spaceName") or ""),
                "polygon": f.polygon,
                "props": dict(f.extras),
            }
        )
    return {"northAxis": float(scene.scene_extras.get("northAxis") or 0.0), "warnings": [], "objects": objects}


class IMPORT_SCENE_OT_openstudio_gltf(bpy.types.Operator, ImportHelper):
    """Import an OpenStudio glTF."""

    bl_idname = "import_scene.openstudio_gltf"
    bl_label = "Import OpenStudio glTF (.glb/.gltf)"
    bl_description = (
        "Standalone glTF import: planar faces of the glTF (e.g. from OpenStudio's glTF translator) "
        "become mesh objects carrying the OpenStudio `extras` as custom properties"
    )
    bl_options = {"REGISTER", "UNDO"}
    filename_ext = ".glb"
    filter_glob: StringProperty(default="*.glb;*.gltf", options={"HIDDEN"})
    apply_unit_scale: BoolProperty(
        name="Apply Unit Scale",
        default=True,
        description="Divide coordinates (metres) by the scene's Unit Scale, the inverse of the export option",
    )

    def execute(self, context):
        """Read the glTF and create its faces as mesh objects."""
        from ..core.osm.gltf_reader import read_gltf

        src = Path(self.filepath)
        try:
            data = gltf_items(read_gltf(src))
            center_import(data)
            scale = 1.0 / (context.scene.unit_settings.scale_length or 1.0) if self.apply_unit_scale else 1.0
            counts = build_scene(context, data, scale, src.stem)
        except Exception as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        report_messages(self, data["warnings"])
        self.report(
            {"INFO"}, f"Imported {src.name}: " + (", ".join(f"{n} {k}" for k, n in counts.items()) or "nothing")
        )
        return {"FINISHED"}


# --- properties panel ----------------------------------------------------------------

OBJECT_FIELDS = (
    ("surfaceType", "Surface Type"),
    ("spaceName", "Space"),
    ("thermalZoneName", "Thermal Zone"),
    ("spaceTypeName", "Space Type"),
    ("buildingStoryName", "Building Story"),
    ("buildingUnitName", "Building Unit"),
    ("constructionName", "Construction"),
    ("constructionSetName", "Construction Set"),
    ("outsideBoundaryCondition", "Boundary Condition"),
    ("outsideBoundaryConditionObjectName", "Adjacent Object"),
    ("sunExposure", "Sun Exposure"),
    ("windExposure", "Wind Exposure"),
    ("surfaceName", "Parent Surface (sub surfaces)"),
)


class OBJECT_OT_zonal_set_prop(bpy.types.Operator):
    """Set an OpenStudio property on the selected objects."""

    bl_idname = "object.zonal_set_prop"
    bl_label = "Set OpenStudio Property"
    bl_options = {"REGISTER", "UNDO"}
    key: StringProperty()
    value: StringProperty()

    def execute(self, context):
        """Set the property where it is stored: the collection, the space store or the object."""
        from .panels.inspector import SPACE_ATTR_FIELD, set_space_attr
        from .panels.props import assign_space

        for ob in context.selected_objects or [context.object]:
            if not ob or ob.type != "MESH":
                continue
            if self.key == "spaceName" and self.value:  # the space of a surface is its collection
                assign_space(ob, self.value)
            elif self.key in SPACE_ATTR_FIELD:  # one value for the whole space
                set_space_attr(context.scene, ob, self.key, self.value)
            elif not surface_data.set_value(ob, self.key, self.value):
                ob[self.key] = self.value  # not an Object.zonal field: a plain extra
        return {"FINISHED"}


class OBJECT_PT_zonal(PanelIcon, bpy.types.Panel):
    """OpenStudio properties of the active mesh object."""

    zonal_icon = "panel_zonal"
    bl_label = "Zonal"
    bl_space_type, bl_region_type, bl_context = "PROPERTIES", "WINDOW", "object"

    @classmethod
    def poll(cls, context):
        """Only for mesh objects."""
        return context.object is not None and context.object.type == "MESH"

    def draw(self, context):
        """Draw the object's property fields."""
        from .panels.props import draw_object_fields

        draw_object_fields(self.layout, context, context.object)


class SCENE_PT_zonal(PanelIcon, bpy.types.Panel):
    """Import, export and tools of the add-on."""

    zonal_icon = "panel_zonal"
    bl_label = "Zonal"
    bl_space_type, bl_region_type, bl_context = "PROPERTIES", "WINDOW", "scene"

    def draw(self, context):
        """Draw the export / import buttons and the tools group."""
        self.layout.use_property_split = True
        self.layout.use_property_decorate = False
        col = self.layout.column()
        ok, msg = backend_status()
        if not ok:  # the version line is gone; still surface a missing backend
            col.label(text=msg, icon="ERROR")
            col.separator()
        main = col.row(align=True)
        main.scale_y = 1.3
        main.operator("export_scene.openstudio_osm", text="Export .osm", **ik("file_export", "EXPORT"))
        main.menu("SCENE_MT_zonal_export", text="", icon="DOWNARROW_HLT")
        row = col.row(align=True)
        row.operator("import_scene.openstudio_osm", text="Import .osm", **ik("file_import", "IMPORT"))
        row.menu("SCENE_MT_zonal_import", text="", icon="DOWNARROW_HLT")
        header, body = self.layout.panel("zonal_scene_tools", default_closed=True)
        header.label(text="Tools")
        if body is not None:
            body.operator("scene.zonal_open_in_app", **ik("open_app", "WINDOW"))
            body.operator("scene.zonal_show_warnings", **ik("show_warnings", "ERROR"))


_FORMATS = (
    ("osm", "OpenStudio Model (.osm)"),
    ("gbxml", "gbXML (.xml)"),
    ("idf", "EnergyPlus (.idf)"),
    ("sdd", "SDD (.xml)"),
    ("gltf", "OpenStudio glTF"),
)


class SCENE_MT_zonal_import(bpy.types.Menu):
    """Import a file in one of the supported formats."""

    bl_label = "Import"

    def draw(self, context):
        """One entry per format."""
        for key, label in _FORMATS:
            self.layout.operator(f"import_scene.openstudio_{key}", text=label, **ik("file_import", "IMPORT"))


class SCENE_MT_zonal_export(bpy.types.Menu):
    """Export the scene in one of the supported formats."""

    bl_label = "Export"

    def draw(self, context):
        """One entry per format."""
        for key, label in _FORMATS:
            self.layout.operator(f"export_scene.openstudio_{key}", text=label, **ik("file_export", "EXPORT"))


class SCENE_OT_zonal_init_props(bpy.types.Operator):
    """Add the OpenStudio custom properties to the scene."""

    bl_idname = "scene.zonal_init_props"
    bl_label = "Add OpenStudio scene properties"

    def execute(self, context):
        """Set the north axis to 0."""
        context.scene["northAxis"] = 0.0
        return {"FINISHED"}


def menu_func(self, context):
    """File > Export entry for .osm."""
    self.layout.operator(EXPORT_SCENE_OT_openstudio_osm.bl_idname, text="OpenStudio Model (.osm)")


def menu_func_import(self, context):
    """File > Import entry for .osm."""
    self.layout.operator(IMPORT_SCENE_OT_openstudio_osm.bl_idname, text="OpenStudio Model (.osm)")


def menu_func_gltf(self, context):
    """File > Export entry for glTF."""
    self.layout.operator(EXPORT_SCENE_OT_openstudio_gltf.bl_idname, text="OpenStudio glTF (.glb)")


def menu_func_import_gltf(self, context):
    """File > Import entry for glTF."""
    self.layout.operator(IMPORT_SCENE_OT_openstudio_gltf.bl_idname, text="OpenStudio glTF (.glb/.gltf)")


def menu_func_gbxml(self, context):
    """File > Export entry for gbXML."""
    self.layout.operator(EXPORT_SCENE_OT_openstudio_gbxml.bl_idname, text="gbXML (.xml) via OpenStudio")


def menu_func_import_gbxml(self, context):
    """File > Import entry for gbXML."""
    self.layout.operator(IMPORT_SCENE_OT_openstudio_gbxml.bl_idname, text="gbXML (.xml) via OpenStudio")


def menu_func_sdd(self, context):
    """File > Export entry for SDD."""
    self.layout.operator(EXPORT_SCENE_OT_openstudio_sdd.bl_idname, text="SDD (.xml) via OpenStudio")


def menu_func_import_sdd(self, context):
    """File > Import entry for SDD."""
    self.layout.operator(IMPORT_SCENE_OT_openstudio_sdd.bl_idname, text="SDD (.xml) via OpenStudio")


def menu_func_idf(self, context):
    """File > Export entry for IDF."""
    self.layout.operator(EXPORT_SCENE_OT_openstudio_idf.bl_idname, text="EnergyPlus IDF (.idf) via OpenStudio")


def menu_func_import_idf(self, context):
    """File > Import entry for IDF."""
    self.layout.operator(IMPORT_SCENE_OT_openstudio_idf.bl_idname, text="EnergyPlus IDF (.idf) via OpenStudio")


CLASSES = (
    ZonalPreferences,
    SCENE_MT_zonal_import,
    SCENE_MT_zonal_export,
    EXPORT_SCENE_OT_openstudio_osm,
    IMPORT_SCENE_OT_openstudio_osm,
    EXPORT_SCENE_OT_openstudio_gbxml,
    IMPORT_SCENE_OT_openstudio_gbxml,
    EXPORT_SCENE_OT_openstudio_idf,
    IMPORT_SCENE_OT_openstudio_idf,
    EXPORT_SCENE_OT_openstudio_sdd,
    IMPORT_SCENE_OT_openstudio_sdd,
    SCENE_OT_zonal_open_in_app,
    SCENE_OT_zonal_show_warnings,
    EXPORT_SCENE_OT_openstudio_gltf,
    IMPORT_SCENE_OT_openstudio_gltf,
    OBJECT_OT_zonal_set_prop,
    OBJECT_PT_zonal,
    SCENE_OT_zonal_init_props,
    SCENE_PT_zonal,
)


def register():
    """Register the UI classes, the File menu entries and the modeling tools."""
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.TOPBAR_MT_file_export.append(menu_func)
    bpy.types.TOPBAR_MT_file_export.append(menu_func_gbxml)
    bpy.types.TOPBAR_MT_file_export.append(menu_func_idf)
    bpy.types.TOPBAR_MT_file_import.append(menu_func_import_idf)
    bpy.types.TOPBAR_MT_file_export.append(menu_func_gltf)
    bpy.types.TOPBAR_MT_file_import.append(menu_func_import_gltf)
    bpy.types.TOPBAR_MT_file_import.append(menu_func_import)
    bpy.types.TOPBAR_MT_file_import.append(menu_func_import_gbxml)
    bpy.types.TOPBAR_MT_file_export.append(menu_func_sdd)
    bpy.types.TOPBAR_MT_file_import.append(menu_func_import_sdd)
    from . import tools as blender_tools  # lazy: blender_tools imports this module

    blender_tools.register()


def unregister():
    """Undo `register` and free the custom icons."""
    from . import tools as blender_tools

    blender_tools.unregister()
    bpy.types.TOPBAR_MT_file_import.remove(menu_func_import_sdd)
    bpy.types.TOPBAR_MT_file_export.remove(menu_func_sdd)
    bpy.types.TOPBAR_MT_file_import.remove(menu_func_import_gltf)
    bpy.types.TOPBAR_MT_file_export.remove(menu_func_gltf)
    bpy.types.TOPBAR_MT_file_import.remove(menu_func_import_idf)
    bpy.types.TOPBAR_MT_file_export.remove(menu_func_idf)
    bpy.types.TOPBAR_MT_file_import.remove(menu_func_import_gbxml)
    bpy.types.TOPBAR_MT_file_import.remove(menu_func_import)
    bpy.types.TOPBAR_MT_file_export.remove(menu_func_gbxml)
    bpy.types.TOPBAR_MT_file_export.remove(menu_func)
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
    from . import icons as blender_icons

    blender_icons.unregister()
