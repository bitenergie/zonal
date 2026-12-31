"""Import operators: .osm, gbXML, IDF, SDD and glTF; `build_scene` makes the objects (imports bpy)."""

from __future__ import annotations

from pathlib import Path

import bpy
from bpy.props import BoolProperty, StringProperty
from bpy_extras.io_utils import ImportHelper

from .. import preferences
from ..data import kept as kept_data
from ..data import surface_data
from ..data.displace import sync_subsurface_displace
from ..hvac import ops as hvac_ops

KIND_TYPES = {  # kind of an imported object -> OpenStudio type
    "surface": "OS_Surface",
    "subsurface": "OS_SubSurface",
    "shading": "OS_ShadingSurface",
    "partition": "OS_InteriorPartitionSurface",
}


def run_read(osm_path: str, fmt: str = "osm", hvac: bool = False, keep: bool = False) -> dict:
    """Read a model file of format `fmt` ("osm", "gbxml", "idf" or "sdd") into plain scene data.

    With `hvac` the systems of an .osm file are read, too; with `keep` what OpenStudio loses of an .idf.
    """
    preferences.load_openstudio()
    from ...core.osm.osm_reader import read_gbxml, read_idf, read_osm, read_sdd

    if fmt == "osm":
        return read_osm(osm_path, hvac)
    if fmt == "idf":
        return read_idf(osm_path, keep)
    return {"gbxml": read_gbxml, "sdd": read_sdd}[fmt](osm_path)


def center_import(data: dict) -> None:
    """Move an imported model that is far away to the origin (see the preferences), noted as a warning in `data`."""
    from ...core.osm.osm_reader import center_far_model

    p = preferences.prefs()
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
    renamed: dict[str, dict[str, str]] = {}  # OpenStudio type -> name in the file -> name Blender gave it
    space_values: dict[str, dict[str, str]] = {}
    zone_loops: dict[str, str] = {}
    from ..panels.inspector import SPACE_ATTR_FIELD as SPACE_FIELD_OF_KEY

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
        if ob.name != item["name"]:
            renamed.setdefault(KIND_TYPES[item["kind"]], {})[item["name"]] = ob.name
        own: dict = {}
        zone = item["props"].get("thermalZoneName")
        for k, v in item["props"].items():
            if k == "airLoopHVACNames" and zone:  # air loops serve the zone: stored once on the zone
                from ...core import schema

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
    renamed["OS_Space"] = {space: col.name for space, col in cols.items() if col.name != space}
    data["names"] = renamed
    if zone_loops:
        from ..panels.inspector import ensure_item

        for zone, loops in zone_loops.items():
            ensure_item(context.scene, "ThermalZone", zone).airLoops = loops
    from ..edit.rebuild import store_shell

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
    from ..panels import daylighting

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
    import_hvac = False
    keep_unknown = False

    apply_unit_scale: BoolProperty(
        name="Apply Unit Scale",
        default=True,
        description="Divide coordinates (metres) by the scene's Unit Scale, the inverse of the export option",
    )

    def execute(self, context):
        """Read the file and create its mesh objects in the scene."""
        src = Path(self.filepath)
        try:
            data = run_read(str(src), self.fmt, self.import_hvac, self.keep_unknown)
            center_import(data)
            kept = kept_data.start(context.scene, data, src.name) if self.keep_unknown and "text" in data else None
            data["warnings"] = [
                *data.get("warnings", []),
                *hvac_ops.imported(context.scene, data, src.stem),
            ]
            scale = 1.0 / (context.scene.unit_settings.scale_length or 1.0) if self.apply_unit_scale else 1.0
            counts = build_scene(context, data, scale, src.stem)
            if kept is not None:
                data["warnings"] += kept_data.finish(context, kept, data)
        except Exception as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        preferences.report_messages(self, data.get("warnings", []))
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
    import_hvac: BoolProperty(
        name="Import HVAC",
        default=True,
        description="Draw the air loops, plant loops and zone equipment of the model in the HVAC editor. "
        "Components the editor does not know are listed as warnings",
    )
    keep_unknown: BoolProperty(
        name="Keep Unknown Values",
        default=True,
        description="Keep what Zonal has no fields for, such as loads, schedules, settings and unknown components, "
        "and put it back into the model on export",
    )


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
    keep_unknown: BoolProperty(
        name="Keep Unknown Values",
        default=True,
        description="Keep what Zonal has no fields for, such as loads, schedules, settings and unknown components, "
        "and put it back into the model on export",
    )

    def draw(self, context):
        """The options, and what is lost on the way."""
        self.layout.prop(self, "apply_unit_scale")
        self.layout.prop(self, "keep_unknown")
        if self.keep_unknown:
            self.layout.label(text="HVAC systems only come back in an .idf export", icon="INFO")
        else:
            self.layout.label(text="HVAC systems are not imported", icon="INFO")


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
    from ...core import schema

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
        from ...core.osm.gltf_reader import read_gltf

        src = Path(self.filepath)
        try:
            data = gltf_items(read_gltf(src))
            center_import(data)
            scale = 1.0 / (context.scene.unit_settings.scale_length or 1.0) if self.apply_unit_scale else 1.0
            counts = build_scene(context, data, scale, src.stem)
        except Exception as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        preferences.report_messages(self, data["warnings"])
        self.report(
            {"INFO"}, f"Imported {src.name}: " + (", ".join(f"{n} {k}" for k, n in counts.items()) or "nothing")
        )
        return {"FINISHED"}


CLASSES = (
    IMPORT_SCENE_OT_openstudio_osm,
    IMPORT_SCENE_OT_openstudio_gbxml,
    IMPORT_SCENE_OT_openstudio_idf,
    IMPORT_SCENE_OT_openstudio_sdd,
    IMPORT_SCENE_OT_openstudio_gltf,
)


def register():
    """Register the classes."""
    for c in CLASSES:
        bpy.utils.register_class(c)


def unregister():
    """Unregister the classes."""
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
