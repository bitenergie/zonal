"""Export operators: .osm, gbXML, IDF, SDD and glTF, and Open in OpenStudioApplication (imports bpy)."""

from __future__ import annotations

import os
from pathlib import Path

import bpy
from bpy.app.handlers import persistent
from bpy.props import BoolProperty, PointerProperty, StringProperty
from bpy_extras.io_utils import ExportHelper

from ...core.osm.osm_builder import OPTIONAL_TEMPLATE_TYPES, TEMPLATE_TYPES, BuildOptions, BuildReport
from .. import preferences
from ..data import surface_data
from ..data.displace import DISPLACE_NAME, sync_subsurface_displace
from ..data.extra_texts import extra_texts
from ..data.kept import kept_files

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
    from ...core.tools_core import AUX_COLLECTIONS
    from ..edit.surface_ops import _space_of
    from ..panels.inspector import get_item, get_space_attr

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
    from ..panels.props import (  # lazy: props imports this module
        excluded_pairs,
        extra_template_paths,
        template_osm_path,
    )

    sc = context.scene
    template = sc.zonal.template_path
    template = template_osm_path(bpy.path.abspath(template)) if template else ""
    p = preferences.prefs()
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
        hvac_results="" if sc.zonal.hvac_frequency == "NEVER" else sc.zonal.hvac_frequency,
        overrides=overrides,
        excluded=excluded_pairs(sc),
        kept=kept_files(sc),
        extra=extra_texts(sc),
        template_osm=template,
        extra_templates=[
            (template_osm_path(bpy.path.abspath(path)), [*TEMPLATE_TYPES, *OPTIONAL_TEMPLATE_TYPES])
            for path in extra_template_paths(sc)
        ],
    )


def scene_faces(context, overrides: dict, scale: float, *, sync: bool = True):
    """The scene as faces for `osm_builder`, read directly from the Blender meshes (no glTF file).

    `sync=False` leaves the scene as it is (see `data.scene.displace_muted`).
    """
    from ..data.scene import collect_scene
    from ..hvac.snapshot import export_hvac
    from ..panels.inspector import export_json  # lazy: blender_inspector imports blender_props

    store, hvac = export_json(context.scene), export_hvac(context.scene)
    return collect_scene(context, overrides, scale=scale, store_json=store, hvac_json=hvac, sync=sync)


def add_measures(op, context, opts: BuildOptions, out: Path) -> None:
    """Add the measures of the list *Run on Export*, unless the preferences switch scripts and measures off."""
    from ..panels import measures, scripts  # lazy: the panels import this module

    if not any(i.use for i in context.scene.zonal_export_measures):
        return
    if scripts.scripts_disabled():
        op.report({"WARNING"}, "Exported without the measures: they are disabled in the add-on preferences")
        return
    preferences.load_openstudio()
    opts.measures = measures.export_measures(context, out)


def run_build(context, osm_path: str, overrides: dict, opts: BuildOptions, fmt: str = "osm") -> BuildReport:
    """Write the scene as .osm (or gbXML) with the OpenStudio API; the faces come straight from the meshes."""
    preferences.load_openstudio()
    from ...core.osm.model_writer import (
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


OPTION_KEYS = ("apply_unit_scale", "create_constructions", "match_surfaces", "pixel_shadows")
_remembered: dict[int, dict] = {}  # Scene.session_uid -> its `ZonalLastExport` values, as undo takes them back


class ZonalLastExport(bpy.types.PropertyGroup):
    """The last export of the scene, repeated by the dialog after saving (`save_export`)."""

    format: StringProperty()  # as in `run_build`; "" = never exported
    filepath: StringProperty(subtype="FILE_PATH", options={"PATH_SUPPORTS_BLEND_RELATIVE"})
    apply_unit_scale: BoolProperty(default=True)
    create_constructions: BoolProperty(default=True)
    match_surfaces: BoolProperty()
    pixel_shadows: BoolProperty(default=True)


def remember_export(scene, op, path: Path, fmt: str) -> None:
    """Store format, file and options of an export on the scene.

    A path below the folder of the .blend is stored relative to it, so it survives moving the project. *Selection Only*
    exports are not remembered: the selection of a later repeat is another one, and exporting everything instead would
    overwrite the partial file.
    """
    if op.use_selection or not scene.is_editable:
        return
    blend = bpy.data.filepath
    inside = blend and path.is_relative_to(Path(blend).parent)
    values = {"format": fmt, "filepath": bpy.path.relpath(str(path)) if inside else str(path)}
    values |= {key: getattr(op, key) for key in OPTION_KEYS}
    _remembered[scene.session_uid] = values
    for key, value in values.items():
        setattr(scene.zonal_export, key, value)


def update_remembered(scene, filepath: str) -> None:
    """Follow a changed path of the last export, so undo does not bring the old one back."""
    if values := _remembered.get(scene.session_uid):
        values["filepath"] = filepath


@persistent
def _undo_post(_scene=None):
    """Keep the last export: its file exists whatever is undone."""
    for scene in bpy.data.scenes:
        for key, value in _remembered.get(scene.session_uid, {}).items():
            if getattr(scene.zonal_export, key) != value:
                setattr(scene.zonal_export, key, value)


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
        out = Path(os.path.abspath(bpy.path.abspath(self.filepath)))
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
            add_measures(self, context, opts, out)
            report = run_build(context, str(out), overrides, opts, self.writer_format())
        except Exception as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        remember_export(context.scene, self, out, self.writer_format())
        preferences.report_messages(self, report.warnings)
        self.report({"INFO"}, f"Wrote {out.name}: {report.summary()}")
        if opts.measures is not None and opts.measures.done:
            self.report({"INFO"}, f"Measures: {', '.join(opts.measures.done)}")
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

        p = preferences.prefs()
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
            add_measures(self, context, opts, out)
            report = run_build(context, str(out), overrides, opts)
            subprocess.Popen([str(exe), str(out)], cwd=str(exe.parent))
        except Exception as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        preferences.report_messages(self, report.warnings)
        self.report({"INFO"}, f"Opened {out} in OpenStudioApplication")
        return {"FINISHED"}


def export_gltf_objects(context, filepath: str, names) -> None:
    """Standalone glTF export of the named objects; the Inspector store and the HVAC systems travel as scene extras."""
    from ..hvac.snapshot import export_hvac
    from ..panels.inspector import export_json  # lazy: blender_inspector imports blender_props

    keep = [o for o in context.view_layer.objects if o.select_get()]
    active = context.view_layer.objects.active
    for o in context.view_layer.objects:
        o.select_set(o.name in names)
    extras = {"zonalModel": export_json(context.scene), "zonalHvac": export_hvac(context.scene)}
    for key, text in extras.items():
        if text:
            context.scene[key] = text
    # the glTF has no collections: write the space (and its attributes) on every surface for the file only
    from ..edit.surface_ops import space_collection
    from ..panels.inspector import SPACE_ATTR_FIELD, get_item, get_space_attr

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
        for key in extras:
            if key in context.scene:
                del context.scene[key]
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


CLASSES = (
    ZonalLastExport,
    EXPORT_SCENE_OT_openstudio_osm,
    EXPORT_SCENE_OT_openstudio_gbxml,
    EXPORT_SCENE_OT_openstudio_idf,
    EXPORT_SCENE_OT_openstudio_sdd,
    SCENE_OT_zonal_open_in_app,
    EXPORT_SCENE_OT_openstudio_gltf,
)


def register():
    """Register the classes, the scene property and the undo handler."""
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.Scene.zonal_export = PointerProperty(type=ZonalLastExport)
    for handlers in (bpy.app.handlers.undo_post, bpy.app.handlers.redo_post):
        if _undo_post not in handlers:
            handlers.append(_undo_post)


def unregister():
    """Undo `register`."""
    for handlers in (bpy.app.handlers.undo_post, bpy.app.handlers.redo_post):
        if _undo_post in handlers:
            handlers.remove(_undo_post)
    del bpy.types.Scene.zonal_export
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
