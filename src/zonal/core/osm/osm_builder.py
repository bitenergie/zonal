"""Build an OpenStudio model (.osm) from a glTF carrying OpenStudio `extras`.

This is the inverse of `openstudio::gltf::GltfForwardTranslator`. It needs the
`openstudio` python bindings (bundled wheel or an OpenStudio install, see `openstudio_env`).
"""

from __future__ import annotations

import math
import re
import shutil
import tempfile
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC
from pathlib import Path

import numpy as np

from .. import schema
from ..export_measures import ExportMeasures, set_workflow_steps
from ..geom.geometry import (
    best_fit_plane,
    dot,
    fill_notches,
    inset,
    keep_off,
    max_plane_distance,
    point_in_polygon,
    polygon_area,
    polygon_normal_unit,
    project_to_plane,
    seg_dist3,
    simplify,
    sub,
)
from ..hvac import compiler as hvac_compiler
from ..hvac import reader as hvac_reader
from ..hvac import spec as hvac_spec
from ..inspector import inspector_schema, schedule_rules
from ..measures_core import ENERGYPLUS, REPORTING
from . import all_fields, daylighting, ddy, extra_objects, heat_source, kept_idf
from .gltf_reader import Face, GltfScene, read_gltf
from .kept import GROUND_HEAT_EXCHANGER, Keeper, KeptFile, unpacked
from .room_volume import closed_volume

MIN_AREA = 1e-6  # m2: smaller polygons are degenerate
FULL_MARGIN = 0.01  # share of its area an opening loses when it fills its whole surface
EDGE_GAP = 0.001  # m: distance of exterior openings to the edge of their surface
JOIN_DIST = 0.01  # m: EnergyPlus joins corners this close
PAIR_TOL = 0.01  # m: corners this close to the outline of the matched surface are left out if it lacks them


def collapses(pts) -> bool:
    """Whether fewer than 3 corners are left once EnergyPlus has joined those closer than `JOIN_DIST`."""
    left = []
    for p in pts:
        if not left or math.dist(p, left[-1]) > JOIN_DIST:
            left.append(p)
    while len(left) > 1 and math.dist(left[0], left[-1]) <= JOIN_DIST:
        left.pop()
    return len(left) < 3


@dataclass
class BuildOptions:
    """Settings of a model build.

    Attributes:
        y_up: Whether the input is Y-up; None detects it from the glTF generator.
        scale: Input units to metres.
        default_space_name: Space of faces that name none.
        create_constructions: Create placeholder (layer-less) constructions for construction names.
        match_surfaces: Run `Space.matchSurfaces` on coincident surfaces.
        bulk_surfaces: From this many base surfaces on, create them (and their spaces) by loading OSM text:
            OpenStudio's per-object creation and naming get slower with every object (quadratic).
        new_zone_for_space: Give spaces left without a thermal zone one of their own.
        pixel_shadows: Let EnergyPlus calculate shadows by PixelCounting, see `set_shadow_method`.
        hvac_results: How often EnergyPlus reports the results of the HVAC systems, "" = never.
        overrides: Node name -> default extras.
        template_osm: Main .osm template whose resources (space types, constructions, ...) seed the model.
        excluded: (library category, name) pairs that are removed from the templates and never created.
        kept: Imported models: what Zonal does not know of them is put back (`kept`).
        extra: Name and content of the texts with objects of the user (`extra_objects`).
    """

    y_up: bool | None = None  # None: auto-detect from glTF generator
    scale: float = 1.0  # glTF units -> metres
    default_space_name: str = "Space 1"
    create_constructions: bool = True  # placeholder (layer-less) constructions by name
    match_surfaces: bool = False  # run Space.matchSurfaces on coincident surfaces
    bulk_surfaces: int = 1500  # this many base surfaces or more are loaded from OSM text (0: always)
    new_zone_for_space: bool = False  # the plugin's "New Zone for Space": spaces left without a thermal zone get one
    pixel_shadows: bool = True  # shadows by PixelCounting instead of PolygonClipping
    hvac_results: str = ""  # "Hourly", "Daily" or "Monthly"
    overrides: dict = field(default_factory=dict)  # node name -> default extras
    kept: list[KeptFile] = field(default_factory=list)  # imported models with what Zonal cannot represent
    extra: list[tuple[str, str]] = field(default_factory=list)  # texts with OpenStudio and EnergyPlus objects
    template_osm: str = ""  # .osm whose templates (space types, constructions...) seed the model
    template_types: list[str] = field(default_factory=lambda: list(TEMPLATE_TYPES))
    # more resource files (.osm), each with its own categories: [(path, ["Construction", "Schedule"]), ...]
    extra_templates: list[tuple[str, list[str]]] = field(default_factory=list)
    # geometry repair tolerances (add-on preferences); defaults are the module constants below
    plane_fix_tol: float = 1e-4
    plane_warn_dist: float = 0.0254
    sub_plane_dist: float = 0.05
    sub_parallel: float = 0.98
    base_model: object = None  # build into this model instead of a new one (templates are then ignored)
    excluded: set[tuple[str, str]] = field(default_factory=set)  # names the user removed from the library
    measures: ExportMeasures | None = None  # run by the `scene_to_*` functions, never by `build_model`


# template categories that can be taken over from `template_osm` (OpenStudio class names)
TEMPLATE_TYPES = ("SpaceType", "DefaultConstructionSet", "Construction")
# "Schedule" additionally keeps schedules nothing refers to (otherwise unreferenced template schedules are pruned);
# it is only ever requested explicitly (the SketchUp plugin's "Import Schedules")
OPTIONAL_TEMPLATE_TYPES = ("Schedule",)
_CLASS_GETTERS = {
    "SpaceType": ("getSpaceTypes",),
    "DefaultConstructionSet": ("getDefaultConstructionSets",),
    "Construction": ("getConstructions", "getConstructionWithInternalSources", "getConstructionAirBoundarys"),
    "Schedule": ("getScheduleRulesets", "getScheduleConstants", "getScheduleCompacts"),
}


@dataclass
class BuildReport:
    """Counts of the created surfaces and the warnings collected while building a model."""

    surfaces: int = 0
    sub_surfaces: int = 0
    shading_surfaces: int = 0
    partitions: int = 0
    hvac: int = 0  # HVAC loops and components
    warnings: list[str] = field(default_factory=list)
    hvac_warnings: list[str] = field(default_factory=list)  # those of `warnings` about HVAC systems
    sources: dict[str, str] = field(default_factory=dict)  # handle of a created surface -> node it came from
    hvac_nodes: dict[str, tuple] = field(default_factory=dict)  # handle of a component -> (its node, zone or None)
    hvac_unknown: list[str] = field(default_factory=list)  # handles of the kept components without a node
    hvac_schedules: list[str] | None = None  # names of the schedules the nodes refer to
    energyplus: list[extra_objects.Extra] = field(default_factory=list)  # added by the user, for an .idf
    kept_idf: list[KeptFile] = field(default_factory=list)  # imported .idf files with what OpenStudio lost

    def summary(self) -> str:
        """One line with the object counts and the number of warnings."""
        return (
            f"{self.surfaces} surfaces, {self.sub_surfaces} sub surfaces, "
            f"{self.shading_surfaces} shading surfaces, {self.partitions} partitions, "
            f"{f'{self.hvac} HVAC components, ' if self.hvac else ''}"
            f"{len(self.warnings)} warnings"
        )


def _s(extras: dict, key: str) -> str:
    """The string value of `extras[key]`, "" if missing or not a string."""
    v = extras.get(key)
    return v if isinstance(v, str) else ""


def _idd(name: str):
    """The OpenStudio `IddObjectType` of that name."""
    import openstudio

    return openstudio.IddObjectType(name)


def _auto_type(poly) -> str:
    """Surface type guessed from the tilt: "RoofCeiling", "Floor" or "Wall"."""
    n = polygon_normal_unit(poly)
    if n[2] > 0.707:
        return "RoofCeiling"
    if n[2] < -0.707:
        return "Floor"
    return "Wall"


class _Builder:
    """Builds one OpenStudio model from a `GltfScene`.

    Named resources (spaces, zones, constructions, ...) are created on first use and cached by (kind, name). References
    that need every surface to exist (adjacency, shading controls) are collected and resolved at the end of `run`.
    """

    def __init__(self, scene: GltfScene, opts: BuildOptions):
        """Import OpenStudio and start from the template model, or an empty one."""
        import openstudio
        from openstudio import model as osm

        self.os, self.osm = openstudio, osm
        self.scene, self.opts = scene, opts
        self.report = BuildReport()
        self.keepers: list[Keeper] = []
        self.kept_schedules: set[str] = set()  # never pruned
        self.model = opts.base_model or self.load_template() or osm.Model()
        if opts.base_model is None:
            self.load_kept()
        self.extras = self.load_extras()
        self.cache: dict[tuple[str, str], object] = {}
        self.surfaces: dict[str, object] = {}  # by name
        self.surface_polys: dict[str, tuple] = {}  # name -> (poly, normal, space name)
        self._surface_cache = None  # numpy view of surface_polys, see _surface_index
        self.sub_surfaces: dict[str, object] = {}
        self.sub_polys: dict[str, list] = {}  # parent surface name -> sub surface polygons
        self.shading_groups: dict[tuple, object] = {}
        self.pending_shading: list[tuple[object, str]] = []
        self.partition_groups: dict[str, object] = {}
        self.pending_adjacent: list[tuple[str, str, str]] = []  # (kind, name, other)
        self.metadata = {}  # (iddObjectType, name) -> metadata dict
        self.bulk: dict[str, tuple] = {}  # base surface name -> (polygon, space name, surface) made from OSM text
        self.strips: set[str] = set()  # surfaces left out because EnergyPlus would collapse them
        self.bulk_skipped: set[str] = set()  # base surfaces `sanitize` rejected while preparing the text
        self.bulk_spaces: dict[str, object] = {}  # space name -> space made from OSM text
        self.bulk_subs: dict[str, object] = {}  # sub surface face name -> sub surface made from OSM text
        self.sub_prep: dict[int, tuple | None] = {}  # id of a sub surface face -> (parent, polygon), see below
        self.sub_outlines: dict[int, list] = {}  # id of a sub surface face made smaller -> its original polygon
        self.skipped_names: set[tuple[str, str]] = set()  # excluded names something referred to (warned once)
        self.hvac: hvac_spec.HvacSpec | None = None
        self.hvac_made: dict[tuple, object] = {}  # (node, zone) -> object
        self.hvac_zones: set[str] = set()  # zones with an air terminal of `hvac`
        self.drop_excluded()

    # -- helpers -----------------------------------------------------------------
    def warn(self, msg: str):
        """Add a warning to the report."""
        self.report.warnings.append(msg)

    def warn_hvac(self, msg: str):
        """Add a warning about an HVAC system."""
        self.warn(msg)
        self.report.hvac_warnings.append(msg)

    @property
    def has_template(self) -> bool:
        """Whether a main or an extra template was given, or an imported model is kept."""
        return bool(self.opts.template_osm or self.opts.extra_templates or self.keepers or self.extras)

    def load_kept(self):
        """Start with the constructions, schedules, settings... of the imported models."""
        taken = set()
        self.report.kept_idf = [kept for kept in self.opts.kept if kept.idf]
        for kept in self.opts.kept:
            try:
                keeper = Keeper(self.os, kept, self.warn, taken)
                keeper.seed(self.model)
                self.keepers.append(keeper)
            except Exception as e:
                self.warn(f"{kept.name}: its unknown values are left out: {e}")
        self.kept_schedules = {o.name for k in self.keepers for o in k.objects.values() if "Schedule" in o.type}

    def load_extras(self) -> extra_objects.ModelExtras | None:
        """Read the texts of the user; what others can name goes into the model now."""
        if not self.opts.extra:
            return None
        found = extra_objects.read(self.os, self.opts.extra)
        for problem in found.problems:
            self.warn(problem)
        self.report.energyplus = found.energyplus
        extras = extra_objects.ModelExtras(self.os, found.model, self.warn)
        self.run_extras(extras, "seed")
        return extras

    def run_extras(self, extras: extra_objects.ModelExtras, step: str):
        """One step of the objects of the user; an error never stops the build."""
        try:
            getattr(extras, step)(self.model)
        except Exception as e:
            self.warn(f"Extra objects are left out: {e}")

    def run_kept(self, step: str, *args):
        """One step of every imported model; an error costs only its unknown values."""
        for keeper in self.keepers:
            try:
                getattr(keeper, step)(self.model, *args)
            except Exception as e:
                self.warn(f"{keeper.kept.name}: unknown values are left out: {e}")

    def drop_excluded(self):
        """Remove the excluded resources that came with the templates."""
        for cat, name in sorted(self.opts.excluded):
            for kind in (cat, "airwall") if cat == "construction" else (cat,):
                obj = self.lookup(kind, name)
                if obj is not None:
                    obj.remove()

    def is_excluded(self, kind: str, name: str) -> bool:
        """Whether the user removed this name; the first reference to it adds a warning."""
        key = ("construction" if kind == "airwall" else kind, name)
        if key not in self.opts.excluded:
            return False
        if key not in self.skipped_names:
            self.skipped_names.add(key)
            self.warn(f"{key[0]} '{name}' is removed from the library: not exported, references to it are ignored")
        return True

    @property
    def keep_schedules(self) -> bool:
        """True when a template asked for all its schedules (they are then never pruned)."""
        return "Schedule" in self.opts.template_types or any("Schedule" in t for _p, t in self.opts.extra_templates)

    def load_template(self):
        """The main template (stripped to the wanted resources) plus the resources of the extra templates."""
        m = self.load_main_template()
        if not self.opts.extra_templates:
            return m
        if m is None:
            m = self.osm.Model()
        for path, types in self.opts.extra_templates:
            self.merge_template(m, path, types)
        return m

    def merge_template(self, dst, path, types):
        """Copy the chosen resource categories of the .osm `path` into `dst` (clone keeps materials, schedules...).

        Objects whose name already exists in `dst` are skipped, so the first file wins (and nothing is duplicated).
        """
        src = self.os.osversion.VersionTranslator().loadModel(self.os.path(str(path)))
        if not src.is_initialized():
            self.warn(f"template '{path}' could not be loaded")
            return
        src, taken = src.get(), {}
        for cat in types:
            for getter_name in _CLASS_GETTERS.get(cat, ()):
                getter = getattr(src, getter_name, None)
                if getter is None:
                    continue
                for o in getter():
                    key = (o.iddObject().type().valueName(), o.nameString())
                    if key not in taken and not self._exists(dst, key):
                        o.clone(dst)
                        taken[key] = True

    @staticmethod
    def _exists(model, key) -> bool:
        """Whether `model` already has an object with the (idd type, name) of `key`."""
        return any(o.nameString() == key[1] for o in model.getObjectsByType(_idd(key[0])))

    def load_main_template(self):
        """Clone the template model and strip everything but the wanted template resources.

        Cloning the whole model (instead of single objects) keeps schedule/material references intact.
        """
        path = self.opts.template_osm
        if not path:
            return None
        src = self.os.osversion.VersionTranslator().loadModel(self.os.path(str(path)))
        if not src.is_initialized():
            self.warn(f"template '{path}' could not be loaded")
            return None
        m = src.get().clone(True).to_Model()
        keep = set(self.opts.template_types)
        drop = [
            "Space",
            "ThermalZone",
            "BuildingStory",
            "BuildingUnit",
            "ShadingSurfaceGroup",
            "ShadingControl",  # the scene has the definitions: a second one would get the name "... 1"
            "AirLoopHVAC",
            "PlantLoop",
            "AirConditionerVariableRefrigerantFlow",  # survives its loops and zones
        ]
        drop += [t for t in TEMPLATE_TYPES if t not in keep]
        if "Construction" not in keep:
            drop.append("ConstructionWithInternalSource")
        if "DefaultConstructionSet" not in keep:
            drop.append("DefaultScheduleSet")
        for cls in drop:
            getter = getattr(m, f"get{cls}s", None) or getattr(m, f"get{cls}es", None)
            for o in list(getter()) if getter else []:
                o.remove()
        return m

    def prune_schedules(self):
        """Drop template schedules nothing refers to (after the Inspector store had its chance to reference them)."""
        if not self.has_template or self.keep_schedules:
            return
        own = {o["name"] for o in self.store if o["type"] == "ScheduleConstant"}  # made / edited in the Inspector
        own |= self.kept_schedules | (self.extras.names if self.extras else set())
        for getter in (self.model.getScheduleRulesets, self.model.getScheduleConstants):
            for o in list(getter()):
                if o.directUseCount() == 0 and o.nameString() not in own:
                    o.remove()

    def pts(self, poly):
        """The polygon as an OpenStudio `Point3dVector`."""
        return self.os.Point3dVector([self.os.Point3d(*p) for p in poly])

    def color(self, text: str):
        """A new `RenderingColor` from "#RRGGBB" text, None if the text cannot be parsed."""
        try:
            text = text.lstrip("#")
            r, g, b = (int(text[i : i + 2], 16) for i in (0, 2, 4))
        except (ValueError, IndexError):
            return None
        c = self.osm.RenderingColor(self.model)
        c.setRenderingRedValue(r)
        c.setRenderingGreenValue(g)
        c.setRenderingBlueValue(b)
        return c

    def named(self, kind: str, name: str, factory):
        """Get-or-create a named ModelObject (None for an empty or excluded name)."""
        if not name or self.is_excluded(kind, name):
            return None
        key = (kind, name)
        if key not in self.cache:
            obj = self.lookup(kind, name)
            if obj is None:
                obj = factory()
                obj.setName(name)
            self.cache[key] = obj
            md = self.metadata.get(key)
            if md:
                self.apply_metadata(kind, obj, md)
        return self.cache[key]

    _CLASS_OF = {
        "spacetype": "SpaceType",
        "cset": "DefaultConstructionSet",
        "construction": "Construction",
        "airwall": "ConstructionAirBoundary",
        "scheduleset": "DefaultScheduleSet",
        "defsurf": "DefaultSurfaceConstructions",
        "defsubsurf": "DefaultSubSurfaceConstructions",
        "opaquemat": "StandardOpaqueMaterial",
        "masslessmat": "MasslessOpaqueMaterial",
        "airgap": "AirGap",
        "glazing": "SimpleGlazing",
        "shade": "Shade",
    }

    def lookup(self, kind: str, name: str):
        """Existing template object of this kind/name (only resource kinds can come from a template)."""
        cls = self._CLASS_OF.get(kind)
        if not (self.has_template or self.opts.base_model):
            return None
        if kind == "schedule":  # a template schedule may be a ruleset, compact...
            found = self.model.getScheduleByName(name)
            return found.get() if found.is_initialized() else None
        if not cls:
            return None
        found = getattr(self.model, f"get{cls}ByName")(name)
        if kind == "construction" and not found.is_initialized():
            found = self.model.getConstructionWithInternalSourceByName(name)
        return found.get() if found.is_initialized() else None

    def apply_metadata(self, kind, obj, md):
        """Apply colour, multiplier and story heights from the scene's `modelObjectMetaData` to `obj`."""
        col = self.color(md.get("color", "")) if md.get("color") else None
        try:
            if kind == "story":
                if col:
                    obj.setRenderingColor(col)
                if md.get("nominal_z_coordinate") is not None:
                    obj.setNominalZCoordinate(float(md["nominal_z_coordinate"]))
                h = float(md.get("nominal_floorCeiling_Height") or 0)
                if h > 0:
                    obj.setNominalFloortoCeilingHeight(h)
            elif kind in ("zone", "spacetype", "unit"):
                if col:
                    obj.setRenderingColor(col)
                if kind == "zone" and int(md.get("multiplier") or 0) > 0:
                    obj.setMultiplier(int(md["multiplier"]))
        except Exception as e:
            self.warn(f"metadata for {kind} '{md.get('name')}': {e}")

    # -- get-or-create per object kind ---------------------------------------------
    def story(self, n):
        """The BuildingStory called `n`, created if needed."""
        return self.named("story", n, lambda: self.osm.BuildingStory(self.model))

    def zone(self, n):
        """The ThermalZone called `n`, created if needed."""
        return self.named("zone", n, lambda: self.osm.ThermalZone(self.model))

    def spacetype(self, n):
        """The SpaceType called `n`, created if needed."""
        return self.named("spacetype", n, lambda: self.osm.SpaceType(self.model))

    def unit(self, n):
        """The BuildingUnit called `n`, created if needed."""
        return self.named("unit", n, lambda: self.osm.BuildingUnit(self.model))

    def cset(self, n):
        """The DefaultConstructionSet called `n`, created if needed."""
        return self.named("cset", n, lambda: self.osm.DefaultConstructionSet(self.model))

    def airloop(self, n):
        """The AirLoopHVAC called `n`, created if needed."""
        return self.named("airloop", n, lambda: self.osm.AirLoopHVAC(self.model))

    def scheduleset(self, n):
        """The DefaultScheduleSet called `n`, created if needed."""
        return self.named("scheduleset", n, lambda: self.osm.DefaultScheduleSet(self.model))

    def schedule(self, n):
        """The ScheduleConstant called `n`, created if needed."""
        return self.named("schedule", n, lambda: self.osm.ScheduleConstant(self.model))

    def opaquemat(self, n):
        """The StandardOpaqueMaterial called `n`, created if needed."""
        return self.named("opaquemat", n, lambda: self.osm.StandardOpaqueMaterial(self.model))

    def masslessmat(self, n):
        """The MasslessOpaqueMaterial called `n`, created if needed."""
        return self.named("masslessmat", n, lambda: self.osm.MasslessOpaqueMaterial(self.model))

    def airgap(self, n):
        """The AirGap material called `n`, created if needed."""
        return self.named("airgap", n, lambda: self.osm.AirGap(self.model))

    def glazing(self, n):
        """The SimpleGlazing material called `n`, created if needed."""
        return self.named("glazing", n, lambda: self.osm.SimpleGlazing(self.model))

    def shade(self, n):
        """The Shade material called `n`, created if needed."""
        return self.named("shade", n, lambda: self.osm.Shade(self.model))

    def defsurf(self, n):
        """The DefaultSurfaceConstructions called `n`, created if needed."""
        return self.named("defsurf", n, lambda: self.osm.DefaultSurfaceConstructions(self.model))

    def defsubsurf(self, n):
        """The DefaultSubSurfaceConstructions called `n`, created if needed."""
        return self.named("defsubsurf", n, lambda: self.osm.DefaultSubSurfaceConstructions(self.model))

    # -- Inspector store (scene extras "zonalModel", see inspector_schema) ---------------------
    def resolve_ref(self, cat: str, name: str):
        """The model object a reference field points at (created when it is a plain named resource)."""
        if not name:
            return None
        if cat == "construction":
            return self.construction(name, "")
        if cat in ("schedule", "material"):  # may be template objects or ones the store just created
            found = getattr(self.model, "getScheduleByName" if cat == "schedule" else "getMaterialByName")(name)
            return found.get() if found.is_initialized() else None
        make = getattr(self, cat, None)  # zone / spacetype / story / unit / cset / scheduleset / defsurf / defsubsurf
        return make(name) if make else None

    def apply_fields(self, obj, tdef, fields: dict, label: str):
        """Apply stored Inspector values to a model object through the setters of its `TypeDef`.

        References are resolved by name and colours parsed first; values that cannot be applied add a warning.

        Args:
            obj: The OpenStudio object.
            tdef: Inspector type of the object.
            fields: Field key -> stored value.
            label: Object description used in warnings.
        """
        for fd in tdef.fields:
            if not fd.setter or fd.key not in fields:
                continue
            value = fields[fd.key]
            try:
                if fd.kind == inspector_schema.REF:
                    value = self.resolve_ref(fd.ref, str(value))
                    if value is None:
                        self.warn(f"{label}: {fd.label} '{fields[fd.key]}' not found")
                        continue
                elif fd.kind == inspector_schema.COLOR:
                    value = self.color(str(value))
                    if value is None:
                        self.warn(f"{label}: {fd.label} '{fields[fd.key]}' is not a #RRGGBB colour")
                        continue
                elif fd.kind in (inspector_schema.FLOAT, inspector_schema.AUTOCALC):
                    value = float(value)
                elif fd.kind == inspector_schema.INT:
                    value = int(value)
                elif fd.kind == inspector_schema.BOOL:
                    value = bool(value)
                else:
                    value = str(value)
                if getattr(obj, fd.setter)(value) is False:
                    self.warn(f"{label}: could not set {fd.label} to {fields[fd.key]!r}")
            except Exception as e:
                self.warn(f"{label}: {fd.label}: {e}")

    def apply_store_resources(self):
        """Zones, stories, space types, construction sets...: before the geometry so surfaces find them."""
        order = (
            "schedule",
            "opaquemat",
            "masslessmat",
            "airgap",
            "glazing",
            "shade",
            "construction",
            "defsurf",
            "defsubsurf",
            "scheduleset",
            "cset",
            "spacetype",
            "story",
            "unit",
            "zone",
        )
        for cat in order:
            tname = inspector_schema.type_for_category(cat)
            for o in self.store:
                if o["type"] == tname:
                    fields = o.get("fields") or {}
                    if cat == "schedule":
                        self.apply_store_schedule(o["name"], fields)
                        continue
                    if cat == "construction":
                        obj = self.named("construction", o["name"], lambda: self.osm.Construction(self.model))
                    else:
                        obj = getattr(self, cat)(o["name"])
                    if obj is not None:
                        fields, label = o.get("fields") or {}, f"{tname} '{o['name']}'"
                        self.apply_fields(obj, inspector_schema.TYPES[tname], fields, label)
                        if cat == "construction":
                            self.apply_layers(obj, fields, label)
                        if cat == "zone":
                            loops = [n.strip() for n in str(fields.get("airLoops") or "").split(",") if n.strip()]
                            self.attach_air_loops(obj, o["name"], loops)
                            self.apply_zone_hvac(obj, fields, label)

    def apply_store_schedule(self, name: str, fields: dict):
        """A new constant / rule based schedule, or the new value of a template constant. Other template schedules
        (rulesets, compact...) are exported unchanged."""
        rules = schedule_rules.loads(fields.get("rules"))
        days = schedule_rules.loads_days(fields.get("dayProfiles"))
        tables = any(k != "limits" for k in days)
        existing = self.lookup("schedule", name)
        if existing is None and (rules or tables):
            default = float(fields.get("scheduleValue") or 0.0)
            self.named("schedule", name, lambda: self.rules_schedule(default, rules, days))
            return
        obj = self.schedule(name)
        if obj is None:
            return
        label = f"ScheduleConstant '{name}'"
        if existing is not None:
            constant = existing.to_ScheduleConstant()
            if rules or tables or (fields and not constant.is_initialized()):
                self.warn(f"{label}: the template already has this schedule, Inspector rules / values ignored")
            if not constant.is_initialized():
                return
            obj = constant.get()
        elif limits := self.type_limits(days.get("limits")):
            obj.setScheduleTypeLimits(limits)
        self.apply_fields(obj, inspector_schema.TYPES["ScheduleConstant"], fields, label)

    def apply_zone_hvac(self, tz, fields: dict, label: str):
        """Ideal air loads and the four setpoint schedules of a thermal zone.

        Heating / cooling go to a dual setpoint thermostat, humidifying / dehumidifying to a humidistat; the owner
        object is only created when at least one of its schedules is set.
        """
        owners: dict = {}
        for key, (fd_label, owner, setter) in inspector_schema.ZONE_SETPOINTS.items():
            name = str(fields.get(key) or "")
            if not name:
                continue
            sched = self.resolve_ref("schedule", name)
            if sched is None:
                self.warn(f"{label}: {fd_label} '{name}' not found")
                continue
            if owner not in owners:
                if owner == "thermostat":
                    obj = self.osm.ThermostatSetpointDualSetpoint(self.model)
                    obj.setName(f"{tz.nameString()} Thermostat")
                    tz.setThermostatSetpointDualSetpoint(obj)
                else:
                    obj = self.osm.ZoneControlHumidistat(self.model)
                    obj.setName(f"{tz.nameString()} Humidistat")
                    tz.setZoneControlHumidistat(obj)
                owners[owner] = obj
            try:
                if getattr(owners[owner], setter)(sched) is False:
                    self.warn(f"{label}: {fd_label} '{name}' was rejected")
            except Exception as e:
                self.warn(f"{label}: {fd_label}: {e}")
        if fields.get("idealAirLoads"):
            try:
                if not tz.setUseIdealAirLoads(True):
                    self.warn(f"{label}: could not enable ideal air loads")
            except Exception as e:
                self.warn(f"{label}: ideal air loads: {e}")

    def _time(self, hours: float):
        """Decimal hours as an OpenStudio `Time`."""
        h = int(hours)
        m = round((hours - h) * 60)
        if m == 60:
            h, m = h + 1, 0
        return self.os.Time(0, h, m)

    def type_limits(self, data):
        """The ScheduleTypeLimits of that name (created from the stored data when the model has none)."""
        if not data or not data.get("name"):
            return None
        found = self.model.getScheduleTypeLimitsByName(data["name"])
        if found.is_initialized():
            return found.get()
        limits = self.osm.ScheduleTypeLimits(self.model)
        limits.setName(data["name"])
        for key, setter in (("lower", "setLowerLimitValue"), ("upper", "setUpperLimitValue")):
            if data.get(key) is not None:
                getattr(limits, setter)(float(data[key]))
        if data.get("numeric"):
            limits.setNumericType(data["numeric"])
        if data.get("unit"):
            limits.setUnitType(data["unit"])
        return limits

    def _fill_day(self, day, points):
        """Replace the values of a day schedule with the (until hour, value) points."""
        day.clearValues()
        for until, value in schedule_rules.normalize_profile(points):
            day.addValue(self._time(until), value)

    def rules_schedule(self, default: float, rules, days: dict | None = None):
        """A ScheduleRuleset: default day (time table or the constant `default`), the design / custom days and one
        ScheduleRule per rule calendar entry (list order = priority)."""
        days = days or {}
        rs = self.osm.ScheduleRuleset(self.model)
        limits = self.type_limits(days.get("limits"))
        if limits:
            rs.setScheduleTypeLimits(limits)
        self._fill_day(rs.defaultDaySchedule(), days.get("default") or [(24.0, default)])
        for key, (_label, part) in schedule_rules.EXTRA_DAYS.items():
            if days.get(key):
                day = self.osm.ScheduleDay(self.model)
                if limits:
                    day.setScheduleTypeLimits(limits)
                self._fill_day(day, days[key])
                getattr(rs, f"set{part}Schedule")(day)  # clones it
                day.remove()
        apply = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
        for rule in reversed(rules):  # a new ScheduleRule gets index 0 (highest priority): create the lowest first
            apps = schedule_rules.applications(rule)
            for i, app in enumerate(apps):
                sr = self.osm.ScheduleRule(rs)
                sr.setName(rule.name if len(apps) == 1 else f"{rule.name} {i + 1}")
                if limits:
                    sr.daySchedule().setScheduleTypeLimits(limits)
                self._fill_day(sr.daySchedule(), schedule_rules.segments(rule, default))
                for day, on in zip(apply, app["weekdays"], strict=True):
                    getattr(sr, f"setApply{day}")(bool(on))
                if app["dates"]:
                    for m, d in app["dates"]:
                        sr.addSpecificDate(self.os.Date(self.os.MonthOfYear(m), d))
                elif app["start"]:
                    sr.setStartDate(self.os.Date(self.os.MonthOfYear(app["start"][0]), app["start"][1]))
                    sr.setEndDate(self.os.Date(self.os.MonthOfYear(app["end"][0]), app["end"][1]))
        return rs

    def apply_layers(self, construction, fields: dict, label: str):
        """``layer1`` (outside) .. ``layerN``: the materials in order (empty slots are skipped).

        With a heat source between two of them the construction becomes one of another class, with the same name.
        """
        layers = []
        for i in range(1, inspector_schema.MAX_LAYERS + 1):
            name = str(fields.get(f"layer{i}") or "")
            if not name:
                continue
            m = self.resolve_ref("material", name)
            if m is None:
                self.warn(f"{label}: layer {i} material '{name}' not found")
            else:
                layers.append(m)
        name, source = construction.nameString(), int(fields.get("sourceAfterLayer") or 0)
        heated = heat_source.with_source(self.osm, self.model, layers, fields) if source else None
        if source and heated is None:
            self.warn(f"{label}: there is no place for a heat source after layer {source} of {len(layers)}, left out")
        made = heated
        if layers and made is None and hasattr(construction, "sourcePresentAfterLayerNumber"):  # from the template
            made = self.osm.Construction(self.model)
        if made is not None:
            heat_source.take_place(construction, made)
            self.cache["construction", name] = construction = made
        if layers and heated is None and not construction.setLayers(self.osm.MaterialVector(layers)):
            self.warn(f"{label}: could not set the layers")

    def apply_store_spaces(self):
        """Building and Spaces: after the geometry, the store wins over the per-surface extras."""
        for o in self.store:
            f, label = o.get("fields") or {}, f"{o['type']} '{o['name']}'"
            if o["type"] == "Building":
                b = self.model.getBuilding()
                self.apply_fields(b, inspector_schema.TYPES["Building"], f, label)
            elif o["type"] == "WeatherFile":
                self.apply_weather_file(f, label)
            elif o["type"] == "Space":
                sp = self.named("space", o["name"], lambda: self.osm.Space(self.model))
                self.apply_fields(sp, inspector_schema.TYPES["Space"], f, label)
                self.apply_space_transform(sp, f, label)

    def ensure_simulation_objects(self):
        """Create the unique simulation objects a model saved by the OpenStudio app has (and nothing more).

        The GUI's weather/run-period/simulation tabs expect them; ``get*`` creates a missing one with
        defaults and returns the existing one (e.g. from a template) otherwise.
        """
        for getter in (
            "getSite",
            "getYearDescription",
            "getClimateZones",
            "getFacility",
            "getSimulationControl",
            "getSizingParameters",
            "getTimestep",
            "getShadowCalculation",
            "getHeatBalanceAlgorithm",
            "getLifeCycleCostParameters",
        ):
            try:
                getattr(self.model, getter)()
            except Exception as e:
                self.warn(f"{getter}: {e}")

    def set_shadow_method(self):
        """Switch EnergyPlus to PixelCounting: PolygonClipping misses many shadows of concave surfaces.

        PixelCounting takes shading surfaces as opaque, so models with a transmittance schedule keep the default, like
        models whose template sets another method. Without a graphics card EnergyPlus itself falls back to the default.
        """
        if any(s.transmittanceSchedule().is_initialized() for s in self.model.getShadingSurfaces()):
            return
        shadows = self.model.getShadowCalculation()
        if shadows.shadingCalculationMethod() == "PolygonClipping":
            shadows.setShadingCalculationMethod("PixelCounting")

    def apply_weather_file(self, f: dict, label: str):
        """The .epw (if any) sets location and data; explicit fields then override single values."""
        epw = f.get("epwPath")
        if epw:
            try:
                if not self.osm.WeatherFile.setWeatherFile(
                    self.model, self.os.EpwFile(self.os.path(str(epw)))
                ).is_initialized():
                    self.warn(f"{label}: could not use '{epw}'")
            except Exception as e:
                self.warn(f"{label}: {epw}: {e}")
        if f.get("ddyPath"):
            self.apply_design_days(str(f["ddyPath"]), bool(f.get("allDesignDays")), label)
        wf = self.model.getWeatherFile()
        self.apply_fields(wf, inspector_schema.TYPES["WeatherFile"], f, label)
        self.sync_site(wf, label)

    def apply_design_days(self, path: str, everything: bool, label: str):
        """Take the design days of a .ddy file instead of those of the template."""
        days = ddy.chosen(ddy.read(path), everything)
        if not days:
            self.warn(f"{label}: no design days found in '{path}'")
            return
        for value in ddy.add_to_model(self.osm, self.model, days):
            self.warn(f"{label}: design day value not accepted: {value}")

    def sync_site(self, wf, label: str):
        """The Site follows the weather file location (the plugin writes city / lat / lon / time zone / elevation).

        OpenStudio's WeatherFile setters leave the Site object untouched, so it would stay at 0 / 0 otherwise.
        """
        site = self.model.getSite()
        try:
            if wf.city():
                site.setName(wf.city())
            for getter, setter, index in (
                ("latitude", "setLatitude", 6),  # the field indices of OS:WeatherFile
                ("longitude", "setLongitude", 7),
                ("timeZone", "setTimeZone", 8),
                ("elevation", "setElevation", 9),
            ):
                # the getters of an empty field abort / return garbage: only copy what is set
                if not wf.getString(index, True, True).is_initialized():
                    continue
                if not getattr(site, setter)(float(getattr(wf, getter)())):
                    self.warn(f"{label}: could not set the Site {getter}")
        except Exception as e:
            self.warn(f"{label}: Site: {e}")

    def apply_space_transform(self, sp, f: dict, label: str):
        """Set the space origin / relative north without moving the geometry (vertices are space-relative)."""
        keys = ("relativeNorth", "xOrigin", "yOrigin", "zOrigin")
        if not any(k in f for k in keys):
            return
        try:
            members = [(s, self.os.Transformation()) for s in sp.surfaces()]
            members += [(ss, self.os.Transformation()) for s in sp.surfaces() for ss in s.subSurfaces()]
            for g in sp.shadingSurfaceGroups():
                members += [(sh, g.transformation()) for sh in g.shadingSurfaces()]
            for g in sp.interiorPartitionSurfaceGroups():
                members += [(p, g.transformation()) for p in g.interiorPartitionSurfaces()]
            # The builder never sets an origin before this point, so the old transformation is the identity.
            # (Don't call sp.transformation() before the setters: OpenStudio caches the first value it returns.)
            world = [(o, tg, tg * o.vertices()) for o, tg in members]
            sp.setDirectionofRelativeNorth(float(f.get("relativeNorth", 0.0)))
            sp.setXOrigin(float(f.get("xOrigin", 0.0)))
            sp.setYOrigin(float(f.get("yOrigin", 0.0)))
            sp.setZOrigin(float(f.get("zOrigin", 0.0)))
            new = sp.transformation()
            for o, tg, verts in world:
                o.setVertices((new * tg).inverse() * verts)
        except Exception as e:
            self.warn(f"{label}: origin / relative north: {e}")

    def construction(self, name, material):
        """The construction called `name`, created as a placeholder if allowed.

        An "AirWall" material gives a `ConstructionAirBoundary`. Returns None for an empty name, or when there is
        neither a template nor `create_constructions` and the name is unknown.
        """
        if not name or not (
            self.opts.create_constructions or self.has_template or ("construction", name) in self.cache
        ):
            return None
        if material == "AirWall" or ("airwall", name) in self.cache or self.lookup("airwall", name) is not None:
            # A template's Construction:AirBoundary is not found by getConstructionByName; without this check a
            # layerless Construction with the same name is created (E+: "Missing required property 'outside_layer'").
            return self.named("airwall", name, lambda: self.osm.ConstructionAirBoundary(self.model))
        return self.named("construction", name, lambda: self.osm.Construction(self.model))

    def space(self, name: str, extras: dict):
        """The Space called `name`.

        A new space gets its space type, story, unit, construction set, thermal zone and air loops from `extras`; the
        extras of later calls are ignored.
        """
        key = ("space", name)
        existing = key in self.cache
        if not existing and name in self.bulk_spaces:
            sp = self.cache[key] = self.bulk_spaces[name]
            if md := self.metadata.get(key):
                self.apply_metadata("space", sp, md)
        else:
            sp = self.named("space", name, lambda: self.osm.Space(self.model))
        if existing:
            return sp
        if (st := self.spacetype(_s(extras, "spaceTypeName"))) is not None:
            sp.setSpaceType(st)
        if (bs := self.story(_s(extras, "buildingStoryName"))) is not None:
            sp.setBuildingStory(bs)
        if (bu := self.unit(_s(extras, "buildingUnitName"))) is not None:
            sp.setBuildingUnit(bu)
        if (cs := self.cset(_s(extras, "constructionSetName"))) is not None:
            sp.setDefaultConstructionSet(cs)
        tzn = _s(extras, "thermalZoneName")
        if tzn and (tz := self.zone(tzn)) is not None:
            sp.setThermalZone(tz)
            self.attach_air_loops(tz, tzn, schema.indexed(extras.get("airLoopHVACNames")))
        return sp

    def finalize_zones(self):
        """The plugin's Space / ThermalZone initialisation, once the store has had its say.

        With ``new_zone_for_space`` every space without a thermal zone gets one named like it; every thermal
        zone without a rendering colour gets one (OpenStudio picks a default), as in ThermalZone.check_model_object.
        """
        if self.opts.new_zone_for_space:
            for sp in self.model.getSpaces():
                if not sp.thermalZone().is_initialized():
                    tz = self.osm.ThermalZone(self.model)
                    tz.setName(sp.nameString())  # OpenStudio makes a clashing name unique
                    sp.setThermalZone(tz)
        for tz in self.model.getThermalZones():
            if not tz.renderingColor().is_initialized():
                tz.setRenderingColor(self.osm.RenderingColor(self.model))
        self.set_zone_volumes()

    def set_zone_volumes(self):
        """Enter the volume of every zone whose rooms are closed: EnergyPlus often fails to find it (`room_volume`).

        Values set by the user win. For a room that is open, the volume stated in the gbXML file (scene extra
        `statedVolumes`) is used, with a warning; without one the zone is left to EnergyPlus.
        """
        stated, used = self.scene.scene_extras.get("statedVolumes") or {}, []
        for tz in self.model.getThermalZones():
            spaces = tz.spaces()
            if not spaces or not tz.isVolumeDefaulted():
                continue
            total, open_rooms = 0.0, []
            for sp in spaces:
                if not sp.isVolumeDefaulted():
                    volume = sp.volume()
                else:
                    volume = closed_volume([[(v.x(), v.y(), v.z()) for v in s.vertices()] for s in sp.surfaces()])
                if volume is None:
                    volume = stated.get(sp.nameString())
                    open_rooms.append(sp.nameString())
                if not volume:
                    break
                total += volume
            else:
                tz.setVolume(total)
                used += open_rooms
        if used:
            self.warn(
                f"{len(used)} space(s) are not closed, their volume was taken from the gbXML file: "
                f"{', '.join(used[:5])}{', ...' if len(used) > 5 else ''}. See Check Model"
            )

    # -- daylighting (scene extra "daylighting", see `daylighting`) --------------------------------
    def apply_daylighting(self):
        """Daylighting controls, illuminance maps and glare sensors, then the thermal zones that use them."""
        made: dict[tuple[str, str], object] = {}
        for d in self.scene.scene_extras.get("daylighting") or []:
            tname, name = d.get("type"), d.get("name")
            if tname not in daylighting.TYPES or not name:
                continue
            space = self.space_by_name(d.get("space") or "")
            if space is None:
                self.warn(f"{name}: its space '{d.get('space') or ''}' has no surfaces, skipped")
                continue
            try:
                obj = getattr(self.osm, tname)(self.model)
                obj.setName(name)
                obj.setSpace(space)
                to_space = np.linalg.inv(daylighting.transformation_matrix(space.transformation()))
                pose = daylighting.matrix_pose(to_space @ np.array(d["matrix"], dtype=float))
                daylighting.set_local_pose(obj, tname, *pose)
                if tname == daylighting.MAP:
                    obj.setXLength(float(d["size"][0]))
                    obj.setYLength(float(d["size"][1]))
            except Exception as e:
                self.warn(f"{name}: {e}")
                continue
            self.apply_fields(obj, inspector_schema.TYPES[tname], d.get("fields") or {}, f"{tname} '{name}'")
            made[tname, name] = obj
        self.apply_zone_daylighting(made)

    def space_by_name(self, name: str):
        """The existing Space called `name`, None if there is none."""
        if sp := self.cache.get(("space", name)):
            return sp
        found = self.model.getSpaceByName(name)
        return found.get() if found.is_initialized() else None

    def apply_zone_daylighting(self, made: dict):
        """Link the thermal zones of the Inspector store to their controls and map (with the control fractions)."""
        used: set = set()
        for o in self.store:
            if o["type"] != "ThermalZone":
                continue
            fields = o.get("fields") or {}
            if not any(k in fields for k in (*daylighting.ZONE_LINKS, *daylighting.ZONE_FRACTIONS)):
                continue
            tz = self.zone(o["name"])
            if tz is None:
                continue
            label = f"ThermalZone '{o['name']}'"
            for key, tname in daylighting.ZONE_LINKS.items():
                name = str(fields.get(key) or "")
                if not name:
                    continue
                obj = made.get((tname, name))
                if obj is None:
                    self.warn(f"{label}: {tname} '{name}' is not exported, not linked")
                    continue
                if (tname, name) in used:
                    self.warn(f"{label}: {tname} '{name}' is already in use, linked again")
                used.add((tname, name))
                zone = obj.space().get().thermalZone()
                if not zone.is_initialized() or zone.get().handle() != tz.handle():
                    self.warn(f"{label}: {tname} '{name}' is in a space of another zone")
                getattr(tz, f"set{key[0].upper()}{key[1:]}")(obj)
            for key, setter in zip(
                daylighting.ZONE_FRACTIONS,
                (
                    "setFractionofZoneControlledbyPrimaryDaylightingControl",
                    "setFractionofZoneControlledbySecondaryDaylightingControl",
                ),
                strict=True,
            ):
                if key in fields and not getattr(tz, setter)(float(fields[key])):
                    self.warn(f"{label}: could not set the daylighting fraction {fields[key]!r}")
        for tname, name in made:
            if tname != "GlareSensor" and (tname, name) not in used:
                self.warn(f"{name}: not assigned to a thermal zone, EnergyPlus ignores it")

    def attach_air_loops(self, tz, tzn: str, names):
        """Air loops serve a thermal zone: add a branch for the zone to each named loop (once per loop + zone)."""
        if tzn in self.hvac_zones:
            if len(names) and ("hvac-zone", tzn) not in self.cache:
                self.cache["hvac-zone", tzn] = True
                self.warn(f"{tzn}: air loops {', '.join(names)} ignored, the zone is part of an HVAC system")
            return
        for ln in names:
            loop = self.airloop(ln)
            key = ("airloop-zone", f"{ln}|{tzn}")
            if loop is not None and key not in self.cache:
                self.cache[key] = True
                loop.addBranchForZone(tz)

    # -- HVAC systems (scene extra "zonalHvac", see `core/hvac`) ------------------------------------
    def read_hvac(self, text):
        """Read the systems early: zones they serve get no empty air loops from their text field."""
        if not text:
            return
        try:
            self.hvac = hvac_spec.loads(text)
        except hvac_spec.SpecError as e:
            self.warn_hvac(f"HVAC systems left out: {e}")
            return
        self.hvac_zones = hvac_compiler.served_by_air(self.hvac)

    def apply_hvac(self):
        """Build the systems; loading many surfaces replaces the model, so nothing may be kept from before."""
        if self.hvac and self.hvac.nodes:
            find = lambda name: self.resolve_ref("schedule", name)
            self.report.hvac = hvac_compiler.compile_spec(
                self.os, self.model, self.hvac, self.warn_hvac, find, self.opts.hvac_results, self.hvac_made
            )

    def apply_own_fields(self, values: list[all_fields.Value]):
        """The values of *All Fields*: they win over all others."""

        def find(v: all_fields.Value) -> list:
            """The components of a node, or the surfaces of a mesh object."""
            if v.where == "node":
                made = [o for (uid, _zone), o in self.hvac_made.items() if uid == v.name]
                return [x for o in made if (x := all_fields.of_component(self.os, o, v.type)) is not None]
            handles = [self.os.toUUID(h) for h, name in self.report.sources.items() if name == v.name]
            found = [o.get() for h in handles if (o := self.model.getObject(h)).is_initialized()]
            return [o for o in found if o.iddObject().type().valueName() == v.type]

        all_fields.apply(self.os, self.model, values, find, self.warn)
        tables = {v.name for v in values if v.where == "node" and v.type == GROUND_HEAT_EXCHANGER and "," in v.field}
        self.run_kept("warn_bores", tables)

    # -- main --------------------------------------------------------------------
    def run(self) -> BuildReport:
        """Build the whole model and return the report.

        The order matters: base surfaces, then sub surfaces, shading and partitions, then everything that refers to
        other surfaces by name.
        """
        typed = []
        for f in self.scene.faces:
            t = _s(f.extras, "surfaceType")
            if t not in schema.ALL_SURFACE_TYPES:
                t = _auto_type(f.polygon)
            elif t in schema.BASE_SURFACE_TYPES and f.node_face_count > 1:
                t = _auto_type(f.polygon)  # one mesh, many faces: classify each face by tilt
            typed.append((f, t))
        self.load_surfaces(
            [(f, t) for f, t in typed if t in schema.BASE_SURFACE_TYPES],
            [(f, t) for f, t in typed if t in schema.SUBSURFACE_TYPES],
        )
        sc = self.scene.scene_extras
        iddmap = {
            "OS:BuildingStory": "story",
            "OS:ThermalZone": "zone",
            "OS:SpaceType": "spacetype",
            "OS:BuildingUnit": "unit",
            "OS:DefaultConstructionSet": "cset",
            "OS:AirLoopHVAC": "airloop",
            "OS:Space": "space",
        }
        for md in schema.indexed(sc.get("modelObjectMetaData")):
            kind = iddmap.get(md.get("iddObjectType"))
            if kind and md.get("name"):
                self.metadata[(kind, md["name"])] = md
                # create eagerly so objects without geometry survive
                {
                    "story": self.story,
                    "zone": self.zone,
                    "spacetype": self.spacetype,
                    "unit": self.unit,
                    "cset": self.cset,
                    "airloop": self.airloop,
                }.get(kind, lambda n: None)(md["name"])
        for name in schema.indexed(sc.get("buildingStoryNames")):
            self.story(name)
        self.store = inspector_schema.loads_model(sc.get("zonalModel"))
        self.read_hvac(sc.get("zonalHvac"))
        self.apply_store_resources()
        self.model.getWeatherFile()  # singleton: creates an empty OS:WeatherFile unless the template has one
        self.model.getRunPeriod()  # singleton: OpenStudio's weather/simulation setup fails without an OS:RunPeriod
        self.ensure_simulation_objects()
        building = self.model.getBuilding()
        try:
            building.setNorthAxis(float(sc.get("northAxis") or 0.0))
        except Exception as e:
            self.warn(f"northAxis: {e}")

        for f, t in typed:
            if t in schema.BASE_SURFACE_TYPES:
                self.add_surface(f, t)
        if not self.sub_prep:
            self.prepare_sub_surfaces([f for f, t in typed if t in schema.SUBSURFACE_TYPES])
        for f, t in typed:
            if t in schema.SUBSURFACE_TYPES:
                self.add_sub_surface(f, t)
        self.fill_parent_notches()
        self.apply_shading_controls()
        for f, t in typed:
            if t in schema.SHADING_TYPES:
                self.add_shading(f, t)
            elif t == schema.PARTITION_TYPE:
                self.add_partition(f)
        self.resolve_adjacency()
        self.apply_store_spaces()
        self.run_kept("early")  # a zone that has a volume or a colour keeps it
        self.finalize_zones()
        self.apply_daylighting()  # needs the space transformations and every zone
        if self.opts.match_surfaces:
            spaces = self.model.getSpaces()
            try:
                self.osm.matchSurfaces(self.osm.SpaceVector(spaces)) if hasattr(self.osm, "matchSurfaces") else [
                    a.matchSurfaces(b) for i, a in enumerate(spaces) for b in spaces[i + 1 :]
                ]
            except Exception as e:
                self.warn(f"matchSurfaces: {e}")
        self.fill_missing_constructions()
        heat_source.match_partners(self.osm, self.model)
        # Needs every zone and construction; ideal air loads set later would remove the systems again
        self.apply_hvac()
        self.run_kept("late", self.hvac_made)
        if self.extras:
            self.run_extras(self.extras, "late")
        self.apply_own_fields(all_fields.loads(sc.get(all_fields.EXTRA)))
        if self.hvac:
            self.report.hvac_nodes = {str(o.handle()): key for key, o in self.hvac_made.items()}
            self.report.hvac_schedules = hvac_reader.schedules_of(self.hvac)
        self.report.hvac_unknown = [k.handles[h] for k in self.keepers for h in k.kept.unknown if h in k.handles]
        if self.opts.pixel_shadows:
            self.set_shadow_method()
        self.prune_schedules()
        return self.report

    def _record_source(self, obj, f: Face):
        """Remember which node a model surface came from (its name may differ, e.g. `subSurfaceName`)."""
        self.report.sources[str(obj.handle())] = f.node_name or f.name

    # -- geometry repair (the checks of the SketchUp plugin's check_model_object) -----------------
    def sanitize(self, poly, name: str):
        """Drop duplicate / collinear vertices and project out-of-plane vertices onto the best-fit plane.

        Returns None (with a warning) when no valid polygon is left (fewer than 3 vertices / no area).
        """
        pts = simplify([tuple(p) for p in poly])
        if len(pts) < 3:
            self.warn(f"{name}: fewer than 3 distinct vertices, skipped")
            return None
        centroid, n = best_fit_plane(pts)
        if n == (0.0, 0.0, 0.0) or polygon_area(pts) < MIN_AREA:
            # nearly collinear points have a normal but no area: OpenStudio's constructors refuse such a polygon,
            # the OSM text loader does not
            self.warn(f"{name}: degenerate polygon (no area), skipped")
            return None
        if collapses(pts):
            self.strips.add(name)
            self.warn(f"{name}: less than 1 cm wide, EnergyPlus cannot use it, skipped")
            return None
        worst = max_plane_distance(pts, centroid, n)
        if worst > self.opts.plane_fix_tol:
            if worst > self.opts.plane_warn_dist:
                self.warn(f"{name}: vertices were {worst:.3f} m out of plane, projected onto the best-fit plane")
            pts = project_to_plane(pts, centroid, n)
        return pts

    def load_surfaces(self, base: list, subs: list):
        """Create the spaces, base surfaces and sub surfaces of a large model from OSM text, not one object at a time.

        OpenStudio's `Surface(...)` and `setName` scan the objects already in the model, so 40,000 surfaces take about
        an hour; loading the same objects from text takes about a minute. The text is the current model plus one
        `OS:Space` per space name, one `OS:Surface` per base face and one `OS:SubSurface` per window / door that passed
        `prepare_sub_surface` (name, type, space or parent, vertices); everything else is set
        through the API afterwards (`add_surface`). The loaded model replaces the contents of `self.model` (the caller's model object is
        retargeted, so it is filled in place; objects it handed out earlier are stale), so this has to run before the builder holds any object of it. Does nothing (the objects are created one by one) for small
        models, names that cannot be written as text and spaces that exist already (sub surfaces whose names clash are
        created one by one).
        """
        import tempfile
        import uuid

        if not base or len(base) < (self.opts.bulk_surfaces or 0):
            return
        unsafe = set(",;!\n\r")
        names = [f.name for f, _t in base]
        if len(set(names)) != len(names) or any(unsafe & set(n) for n in names):
            return
        taken = {sp.nameString() for sp in self.model.getSpaces()}
        space_names = [_s(f.extras, "spaceName") or self.opts.default_space_name for f, _t in base]
        if any(n in taken or unsafe & set(n) for n in space_names):
            return
        mark = len(self.report.warnings)
        records, handles, skipped = [], {}, set()
        for (f, t), spname in zip(base, space_names):
            poly = self.sanitize(f.polygon, f.name)
            if poly is None:
                skipped.add(f.name)
                continue
            records.append((f, t, self.orient(poly, t, f.name), spname))
            handles.setdefault(spname, f"{{{uuid.uuid4()}}}")
        handle_of = {f.name: f"{{{uuid.uuid4()}}}" for f, _t, _p, _n in records}
        for f, _t, poly, spname in records:  # the sub surface checks look surfaces up by name
            self.surface_polys[f.name] = (poly, polygon_normal_unit(poly), spname)
        self._surface_cache = None
        prepared = []
        # OpenStudio removes the sub surfaces of a surface that becomes Adiabatic or Ground: these are created one by
        # one after `add_surface` has set the boundary condition
        late = {f.name for f, _t in base if _s(f.extras, "outsideBoundaryCondition") not in ("", "Outdoors", "Surface")}
        self.prepare_sub_surfaces([f for f, _t in subs])
        for f, t in subs:
            result = self.sub_prep[id(f)]
            if result is not None and result[0] not in late:
                prepared.append((f, t, *result, _s(f.extras, "subSurfaceName") or f.name))
        taken_names = {f.name for f, _t, _p, _n in records}
        sub_names = [name for *_x, name in prepared]
        sub_text = (
            len(set(sub_names)) == len(sub_names)
            and not taken_names & set(sub_names)
            and not any(unsafe & set(n) for n in sub_names)
        )
        blocks = [f"OS:Space,\n  {h},\n  {n};\n" for n, h in handles.items()]
        for f, t, poly, spname in records:
            vertices = ",\n".join("  " + ", ".join(repr(float(c)) for c in p) for p in poly)
            head = f"OS:Surface,\n  {handle_of[f.name]},\n  {f.name},\n  {t},\n  ,\n  {handles[spname]},\n"
            blocks.append(head + f"  Outdoors,\n  ,\n  SunExposed,\n  WindExposed,\n  ,\n  ,\n{vertices};\n")
        for f, t, parent, poly, name in prepared if sub_text else ():
            vertices = ",\n".join("  " + ", ".join(repr(float(c)) for c in p) for p in poly)
            head = f"OS:SubSurface,\n  {{{uuid.uuid4()}}},\n  {name},\n  {t},\n  ,\n  {handle_of[parent]},\n"
            blocks.append(head + f"  ,\n  ,\n  ,\n  ,\n  ,\n{vertices};\n")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bulk.osm"
            loaded = None
            if self.model.save(self.os.path(str(path)), True):
                path.write_text(path.read_text(encoding="utf-8") + "\n" + "\n".join(blocks), encoding="utf-8")
                loaded = self.os.osversion.VersionTranslator().loadModel(self.os.path(str(path)))
        if loaded is not None and loaded.is_initialized():
            loaded = loaded.get()
            surfaces = {s.nameString(): s for s in loaded.getSurfaces()}
            spaces = {sp.nameString(): sp for sp in loaded.getSpaces()}
            windows = {s.nameString() for s in loaded.getSubSurfaces()}
            if (
                all(f.name in surfaces for f, _t, _p, _n in records)
                and all(n in spaces for n in handles)
                and (not sub_text or all(name in windows for *_x, name in prepared))
            ):
                # Retarget the caller's model proxy at the loaded model (what SWIG's own `__init__` does): the caller
                # keeps its object and sees the new contents. `Model.swap` leaves the objects pointing at the old
                # workspace (relations like `surface.space()` crash), and every insert method is quadratic too.
                self.model.this = loaded.this
                # objects of the old contents are stale: fetch the new ones
                surfaces = {s.nameString(): s for s in self.model.getSurfaces()}
                spaces = {sp.nameString(): sp for sp in self.model.getSpaces()}
                self.bulk_spaces = {n: spaces[n] for n in handles}
                self.bulk_skipped = skipped
                self.bulk = {f.name: (poly, spname, surfaces[f.name]) for f, _t, poly, spname in records}
                if sub_text:
                    by_name = {s.nameString(): s for s in self.model.getSubSurfaces()}
                    self.bulk_subs = {f.name: by_name[name] for f, _t, _parent, _poly, name in prepared}
                return
        del self.report.warnings[mark:]  # the one by one path repeats the geometry checks
        self.surface_polys.clear()
        self._surface_cache = None
        self.sub_prep.clear()
        self.sub_outlines.clear()
        self.warn("surfaces could not be loaded from OSM text, created one by one instead")

    def orient(self, poly, surface_type: str, name: str):
        """Floors must face down and roofs / ceilings up: reverse an upside-down polygon (with a warning)."""
        nz = polygon_normal_unit(poly)[2]
        if (surface_type == "Floor" and nz > 1e-6) or (surface_type == "RoofCeiling" and nz < -1e-6):
            self.warn(f"{name}: {surface_type} surface was upside-down, fixed")
            return poly[::-1]
        return poly

    def add_surface(self, f: Face, t: str):
        """Create a base surface (wall, floor, roof/ceiling) of type `t` from a face."""
        ex = f.extras
        if f.name in self.bulk_skipped:
            return
        if f.name in self.bulk:
            poly, spname, s = self.bulk[f.name]
            self.space(spname, ex)
        else:
            poly = self.sanitize(f.polygon, f.name)
            if poly is None:
                return
            poly = self.orient(poly, t, f.name)
            spname = _s(ex, "spaceName") or self.opts.default_space_name
            space = self.space(spname, ex)
            try:
                s = self.osm.Surface(self.pts(poly), self.model)
            except Exception:  # OpenStudio refuses slivers about 1 cm wide, e.g. left over by surface matching
                self.warn(f"{f.name}: too thin for OpenStudio, skipped")
                return
            s.setName(f.name)
            s.setSpace(space)
            s.setSurfaceType(t)
        self.apply_construction(s, ex)
        bc = _s(ex, "outsideBoundaryCondition")
        other = _s(ex, "outsideBoundaryConditionObjectName")
        if bc == "Surface":
            if other:
                self.pending_adjacent.append(("surface", f.name, other))
            else:
                s.assignDefaultBoundaryCondition()
        elif bc:
            if not s.setOutsideBoundaryCondition(bc):
                self.warn(f"{f.name}: invalid boundary condition '{bc}'")
                s.assignDefaultBoundaryCondition()
        else:
            s.assignDefaultBoundaryCondition()
        if _s(ex, "sunExposure"):
            s.setSunExposure(_s(ex, "sunExposure"))
        if _s(ex, "windExposure"):
            s.setWindExposure(_s(ex, "windExposure"))
        self.surfaces[f.name] = s
        self.surface_polys[f.name] = (poly, polygon_normal_unit(poly), spname)
        self.report.surfaces += 1
        self._record_source(s, f)

    def apply_construction(self, obj, ex):
        """Assign the construction (or air wall) named in the extras to a surface."""
        c = self.construction(
            _s(ex, "constructionName"), _s(ex, "constructionMaterialName") or ("AirWall" if ex.get("airWall") else "")
        )
        if c is not None and not obj.setConstruction(c):
            self.warn(f"{obj.nameString()}: could not set construction '{_s(ex, 'constructionName')}'")

    def conform_to_parent(self, poly, parent: str, name: str):
        """Make a sub surface polygon agree with its base surface: face the same way, lie in its plane.

        Only acts on a polygon that is nearly parallel to / close to the parent plane (like the plugin's
        "inside-out" and "not in the same plane" fixes); anything else is returned unchanged.
        """
        ppoly, pn, _sp = self.surface_polys[parent]
        n = polygon_normal_unit(poly)
        c = dot(n, pn)
        if abs(c) < self.opts.sub_parallel:
            return poly
        dist = max(abs(dot(pn, sub(p, ppoly[0]))) for p in poly)
        if dist > self.opts.sub_plane_dist:
            return poly
        if c < 0:
            self.warn(f"sub surface '{name}': inside-out (normal opposes its base surface), fixed")
            poly = poly[::-1]
        if dist > self.opts.plane_fix_tol:
            if dist > self.opts.plane_warn_dist:
                self.warn(f"sub surface '{name}': not in the plane of '{parent}' ({dist:.3f} m), projected onto it")
            poly = project_to_plane(poly, ppoly[0], pn)
        return poly

    def locate_parent(self, poly, ex, name: str = ""):
        """(base surface name | None, sub surface polygon fixed to lie in / face like that surface).

        Order: the ``surfaceName`` extra, a strict geometric match (same plane and facing, inside the base
        polygon), then a relaxed one (flipped and / or slightly off the plane, inside after projection).
        """
        pname = _s(ex, "surfaceName")
        if pname in self.surface_polys:
            return pname, self.conform_to_parent(poly, pname, name)
        names, normals, offsets = self._surface_index()
        if not names:
            return None, poly
        n = np.array(polygon_normal_unit(poly))
        pts = np.array(poly).reshape(-1, 3)
        # vectorised normal + plane prefilter; the exact point-in-polygon test only runs on the survivors
        cos = normals @ n
        dist = np.abs(pts @ normals.T - offsets).max(axis=0)  # worst vertex distance to each base plane
        strict = (cos > 0.999) & (np.abs(offsets - normals @ pts[0]) < 1e-3)
        for k in np.nonzero(strict)[0].tolist():
            bpoly, pn, _sp = self.surface_polys[names[k]]
            if all(point_in_polygon(p, bpoly, pn, 1e-3) for p in poly):
                return names[k], poly
        relaxed = (np.abs(cos) >= self.opts.sub_parallel) & (dist <= self.opts.sub_plane_dist) & ~strict
        best = None
        for k in np.nonzero(relaxed)[0].tolist():
            bpoly, pn, _sp = self.surface_polys[names[k]]
            proj = project_to_plane(poly, bpoly[0], pn)
            if all(point_in_polygon(p, bpoly, pn, 1e-3) for p in proj) and (best is None or dist[k] < best[0]):
                best = (float(dist[k]), names[k])
        if best is None:
            return None, poly
        return best[1], self.conform_to_parent(poly, best[1], name)

    def contained(self, poly, parent: str, tol: float = 1e-3) -> bool:
        """All sub surface vertices lie in (or on the border of) the base surface (the plug-in's "not contained" check)."""
        bpoly, pn, _sp = self.surface_polys[parent]
        return all(point_in_polygon(p, bpoly, pn, tol) for p in poly)

    def dividing(self, poly, tol: float = 1e-3) -> list[str]:
        """Base surfaces a sub surface cuts through (the plug-in's "divides its base surface" check), [] if it does not.

        A strip window running from edge to edge splits its wall into two meshes (two base surfaces): it touches
        (an edge of) each of them but is contained by none. At least two coplanar base surfaces must hold two or
        more of its vertices on or inside their outline.
        """
        names, normals, offsets = self._surface_index()
        if len(names) < 2:
            return []
        n = np.array(polygon_normal_unit(poly))
        coplanar = (np.abs(normals @ n) > 0.999) & (np.abs(offsets - normals @ np.array(poly[0])) < tol * 10)
        hit = []
        for k in np.nonzero(coplanar)[0].tolist():
            bpoly, pn, _sp = self.surface_polys[names[k]]
            if sum(point_in_polygon(p, bpoly, pn, tol) for p in poly) >= 2:
                hit.append(names[k])
        return hit if len(hit) >= 2 else []

    def _surface_index(self):
        """(names, unit normals, plane offsets) of all base surfaces in insertion order, rebuilt when it grew."""
        if self._surface_cache is None or len(self._surface_cache[0]) != len(self.surface_polys):
            names = list(self.surface_polys)
            normals = np.array([self.surface_polys[k][1] for k in names]).reshape(-1, 3)
            firsts = np.array([self.surface_polys[k][0][0] for k in names]).reshape(-1, 3)
            self._surface_cache = (names, normals, np.einsum("ij,ij->i", normals, firsts))
        return self._surface_cache

    def prepare_sub_surface(self, f: Face):
        """``(base surface name, polygon)`` of a sub surface after the geometry checks, None (with a warning) to skip it.

        Faces without a parent, not contained by it or dividing it are skipped.
        """
        ex = f.extras
        poly = self.sanitize(f.polygon, f.name)
        if poly is None:
            return None
        parent, poly = self.locate_parent(poly, ex, f.name)
        if parent is not None:
            poly = self.sanitize(poly, f.name)  # conforming to the parent can collapse a sliver
            if poly is None:
                return None
        if parent is not None and not self.contained(poly, parent):
            # an explicit surfaceName is trusted for the plane, but the plugin still demands containment
            cut = self.dividing(poly)
            self.warn(
                f"sub surface '{f.name}': divides its base surface ({', '.join(cut)}), skipped"
                if cut
                else f"sub surface '{f.name}': not contained by its base surface '{parent}', skipped"
            )
            return None
        if parent is None:
            cut = self.dividing(poly)
            self.warn(
                f"sub surface '{f.name}': divides its base surface ({', '.join(cut)}), skipped"
                if cut
                else f"sub surface '{f.name}': no parent surface found, skipped"
            )
            return None
        return parent, poly

    def prepare_sub_surfaces(self, faces: list):
        """Fill `sub_prep` for all sub surfaces and make those smaller that leave nothing of their base surface.

        EnergyPlus needs some area around the openings, but Revit's gbXML gives every window a piece of wall of its
        own size. One or more openings that fill their surface lose about 1 % of their area along the edges; their
        partners on the other side too, so that pairs stay equal.
        """
        on = {}
        for f in faces:
            result = self.sub_prep[id(f)] = self.prepare_sub_surface(f)
            if result is not None:
                on.setdefault(result[0], []).append(f)
        full, by_name = [], {f.name: f for f in faces}
        for parent, own in on.items():
            room = polygon_area(self.surface_polys[parent][0])
            areas = [polygon_area(p[1]) for f in own if (p := self.sub_prep[id(f)])]  # all of `own` have one
            if 0.999 * room <= sum(areas) <= 1.001 * room:
                full += own
                continue
            for f, area in zip(own, areas):  # others lie in front of it: smaller edges do not help
                if area >= 0.999 * room:
                    self.warn(f"sub surface '{f.name}': same size as its base surface '{parent}', skipped")
                    self.sub_prep[id(f)] = None
        partners = [by_name.get(_s(f.extras, "outsideBoundaryConditionObjectName")) for f in full]
        smaller = {id(f): f for f in [*full, *partners] if f is not None and self.sub_prep[id(f)] is not None}
        for key, f in smaller.items():
            if (prepared := self.sub_prep[key]) is None:
                continue
            parent, poly = prepared
            edges = sum(math.dist(a, b) for a, b in zip(poly, [*poly[1:], poly[0]]))
            less = inset(poly, FULL_MARGIN * polygon_area(poly) / edges)
            if not self.contained(less, parent) or not 0.9 < polygon_area(less) / polygon_area(poly) < 1.0:
                self.warn(f"sub surface '{f.name}': same size as its base surface '{parent}', skipped")
                self.sub_prep[key] = None
                continue
            self.sub_outlines[key] = poly
            self.sub_prep[key] = (parent, less)
        if made := [f.name for f in smaller.values() if id(f) in self.sub_outlines]:
            self.warn(
                f"{len(made)} window(s) or door(s) filled their whole surface and were made {FULL_MARGIN:.0%} "
                f"smaller: {', '.join(made[:5])}{', ...' if len(made) > 5 else ''}"
            )

        # EnergyPlus rounds when it checks whether a wall surrounds its window: one on the edge may count as outside
        paired = {_s(f.extras, "outsideBoundaryConditionObjectName") for f in faces}
        for f in faces:
            if (prepared := self.sub_prep[id(f)]) is None or f.name in paired:
                continue
            if _s(f.extras, "outsideBoundaryConditionObjectName"):
                continue
            parent, poly = prepared
            less = keep_off(poly, self.surface_polys[parent][0], EDGE_GAP)
            if less != poly and self.contained(less, parent):
                self.sub_outlines.setdefault(id(f), poly)
                self.sub_prep[id(f)] = (parent, less)

    def add_sub_surface(self, f: Face, t: str):
        """Create a sub surface (window, door, ...) of type `t` on its base surface (see `prepare_sub_surfaces`)."""
        ex = f.extras
        prepared = self.sub_prep[id(f)]
        if prepared is None:
            return
        parent, poly = prepared
        if f.name in self.bulk_subs:
            ss = self.bulk_subs[f.name]
        else:
            try:
                ss = self.osm.SubSurface(self.pts(poly), self.model)
            except Exception as e:  # OpenStudio rejects some polygons the checks above let through
                self.warn(f"sub surface '{f.name}': OpenStudio rejected its vertices ({e}), skipped")
                return
            ss.setName(_s(ex, "subSurfaceName") or f.name)
            if not ss.setSurface(self.surfaces[parent]):
                self.warn(f"sub surface '{f.name}': could not attach to '{parent}'")
            ss.setSubSurfaceType(t)
        self.apply_construction(ss, ex)
        other = _s(ex, "outsideBoundaryConditionObjectName")
        if other:
            self.pending_adjacent.append(("sub", ss.nameString(), other))
        self.sub_surfaces[ss.nameString()] = ss
        if control := _s(ex, "shadingControlName"):
            self.pending_shading.append((ss, control))
        self.sub_polys.setdefault(parent, []).append(self.sub_outlines.get(id(f), poly))
        self.report.sub_surfaces += 1
        self._record_source(ss, f)

    def shading_control(self, name: str, defs: dict):
        """Get-or-create the ShadingControl `name` from its definition (scene extra `shadingControls`)."""
        key = ("shadingcontrol", name)
        if key in self.cache:
            return self.cache[key]
        d = defs.get(name)
        if not isinstance(d, dict):
            self.warn(f"shading control '{name}' has no definition, skipped")
            return None
        mat = d.get("material") or {}
        target = None
        if mat.get("kind") in ("Blind", "Shade", "Screen", "DaylightRedirectionDevice"):
            found = self.model.getShadingMaterialByName(mat.get("name", ""))
            target = found.get() if found.is_initialized() else getattr(self.osm, mat["kind"])(self.model)
            if not found.is_initialized() and mat.get("name"):
                target.setName(mat["name"])
        elif d.get("constructionName"):
            found = self.model.getConstructionByName(d["constructionName"])
            target = found.get() if found.is_initialized() else self.osm.Construction(self.model)
            if not found.is_initialized():
                target.setName(d["constructionName"])
        if target is None:
            self.warn(f"shading control '{name}' has neither material nor construction, skipped")
            return None
        ctl = self.osm.ShadingControl(target)
        ctl.setName(name)
        for setter, value in (
            ("setShadingType", d.get("shadingType")),
            ("setShadingControlType", d.get("shadingControlType")),
            ("setMultipleSurfaceControlType", d.get("multipleSurfaceControlType")),
            ("setTypeofSlatAngleControlforBlinds", d.get("slatAngleControl")),
            ("setSetpoint", d.get("setpoint")),
            ("setSetpoint2", d.get("setpoint2")),
            ("setGlareControlIsActive", d.get("glareControlIsActive")),
        ):
            if (
                value is not None
                and not getattr(ctl, setter)(value)
                and setter not in ("setSetpoint2", "setTypeofSlatAngleControlforBlinds")
            ):  # only apply to some types
                self.warn(f"shading control '{name}': {setter[3:]} '{value}' rejected")
        self.cache[key] = ctl
        return ctl

    def apply_shading_controls(self):
        """Create the shading controls of the scene and attach them to the sub surfaces that name them."""
        defs = self.scene.scene_extras.get("shadingControls") or {}
        setter = "setShadingControl" if hasattr(self.osm.SubSurface, "setShadingControl") else "addShadingControl"
        for name in defs:  # also controls no sub surface refers to (e.g. made by the Add Shading Controls script)
            self.shading_control(name, defs)
        for ss, name in self.pending_shading:
            ctl = self.shading_control(name, defs)
            if ctl is not None and not getattr(ss, setter)(ctl):
                self.warn(f"{ss.nameString()}: could not set shading control '{name}'")

    def fill_parent_notches(self):
        """Restore parent surface outlines that were notched around sub surfaces touching an edge."""
        for parent, polys in self.sub_polys.items():
            poly, _n, _sp = self.surface_polys[parent]
            full = fill_notches(poly, polys)
            if len(full) != len(poly) or any(a != b for a, b in zip(full, poly)):
                if self.surfaces[parent].setVertices(self.pts(full)):
                    self.surface_polys[parent] = (full, *self.surface_polys[parent][1:])
                else:
                    self.warn(f"{parent}: could not restore notch from sub surfaces")

    def add_shading(self, f: Face, t: str):
        """Create a shading surface of type `t`, in one group per shading type (and per space for space shading)."""
        ex = f.extras
        gtype = schema.SHADING_TYPES[t]
        spname = _s(ex, "spaceName") if gtype == "Space" else ""
        key = (gtype, spname)
        if key not in self.shading_groups:
            g = self.osm.ShadingSurfaceGroup(self.model)
            g.setShadingSurfaceType(gtype)
            g.setName(f"{gtype} Shading Group" + (f" {spname}" if spname else ""))
            if gtype == "Space":
                g.setSpace(self.space(spname or self.opts.default_space_name, ex))
            self.shading_groups[key] = g
        poly = self.sanitize(f.polygon, f.name)
        if poly is None:
            return
        sh = self.osm.ShadingSurface(self.pts(poly), self.model)
        sh.setName(_s(ex, "shadingName") or f.name)
        sh.setShadingSurfaceGroup(self.shading_groups[key])
        self.apply_construction(sh, ex)
        if schedule := _s(ex, "transmittanceScheduleName"):
            found = self.resolve_ref("schedule", schedule)
            if found is None:
                self.warn(f"{sh.nameString()}: transmittance schedule '{schedule}' not found")
            elif not sh.setTransmittanceSchedule(found):
                self.warn(f"{sh.nameString()}: could not set transmittance schedule '{schedule}'")
        self.report.shading_surfaces += 1
        self._record_source(sh, f)

    def add_partition(self, f: Face):
        """Create an interior partition surface in the partition group of its space."""
        ex = f.extras
        spname = _s(ex, "spaceName") or self.opts.default_space_name
        if spname not in self.partition_groups:
            g = self.osm.InteriorPartitionSurfaceGroup(self.model)
            g.setName(f"Partition Group {spname}")
            g.setSpace(self.space(spname, ex))
            self.partition_groups[spname] = g
        poly = self.sanitize(f.polygon, f.name)
        if poly is None:
            return
        p = self.osm.InteriorPartitionSurface(self.pts(poly), self.model)
        p.setName(f.name)
        p.setInteriorPartitionSurfaceGroup(self.partition_groups[spname])
        self.apply_construction(p, ex)
        self.report.partitions += 1
        self._record_source(p, f)

    _SURF_GETTERS = {"Wall": "wallConstruction", "Floor": "floorConstruction", "RoofCeiling": "roofCeilingConstruction"}
    _SUB_GETTERS = {
        "FixedWindow": "fixedWindowConstruction",
        "OperableWindow": "operableWindowConstruction",
        "Door": "doorConstruction",
        "GlassDoor": "glassDoorConstruction",
        "OverheadDoor": "overheadDoorConstruction",
        "Skylight": "skylightConstruction",
        "TubularDaylightDome": "tubularDaylightDomeConstruction",
        "TubularDaylightDiffuser": "tubularDaylightDiffuserConstruction",
    }

    def fill_missing_constructions(self):
        """EnergyPlus needs a construction on every (sub) surface ("Missing required property 'construction_name'").

        Surfaces without an explicit construction normally inherit one from the default construction set, but a set often
        has gaps (exterior floors, ground walls, adiabatic surfaces, doors...) and gbXML files may omit constructions.
        Those silently get the closest construction of the model's default construction sets (the building's set first);
        with sets present, what still cannot be resolved is reported as a warning.
        """
        sets = list(self.model.getDefaultConstructionSets())
        bset = self.model.getBuilding().defaultConstructionSet()
        if bset.is_initialized():
            sets.sort(key=lambda cs: cs.handle() != bset.get().handle())  # building's set first
        pools: dict[str, list] = {}

        def add(key, opt):
            """Collect the construction `opt`, if set, in the pool of `key`."""
            if opt.is_initialized():
                pools.setdefault(key, []).append(opt.get())

        for cs in sets:
            for grp in (
                cs.defaultExteriorSurfaceConstructions(),
                cs.defaultInteriorSurfaceConstructions(),
                cs.defaultGroundContactSurfaceConstructions(),
            ):
                if grp.is_initialized():
                    for key, getter in self._SURF_GETTERS.items():
                        add(key, getattr(grp.get(), getter)())
            add("Adiabatic", cs.adiabaticSurfaceConstruction())
            for grp in (cs.defaultExteriorSubSurfaceConstructions(), cs.defaultInteriorSubSurfaceConstructions()):
                if grp.is_initialized():
                    for key, getter in self._SUB_GETTERS.items():
                        add(key, getattr(grp.get(), getter)())

        def first(*keys):
            """The first construction of the first non-empty pool among `keys`, None if all are empty."""
            return next((pools[k][0] for k in keys if pools.get(k)), None)

        missing = []
        for s in self.model.getSurfaces():
            if s.construction().is_initialized():
                continue
            c = (
                first("Adiabatic", s.surfaceType())
                if s.outsideBoundaryCondition() == "Adiabatic"
                else first(s.surfaceType())
            )
            if c is None or not s.setConstruction(c):
                missing.append(s.nameString())
        for ss in self.model.getSubSurfaces():
            if ss.construction().is_initialized():
                continue
            t = ss.subSurfaceType()
            window = "Window" in t or t == "Skylight" or t.startswith("Tubular")
            c = first(t, "FixedWindow") if window else first(t, "Door", "GlassDoor")
            if c is None or not ss.setConstruction(c):
                missing.append(ss.nameString())
        if missing and sets:  # without any default set the layer-less / name-only mode is intended
            self.warn(
                f"{len(missing)} surface(s) have no construction and no default construction set provides one "
                f"(EnergyPlus will fail): {', '.join(missing[:5])}{', ...' if len(missing) > 5 else ''}. "
                f"Load a template or set a construction."
            )

    def resolve_adjacency(self):
        """Connect the collected adjacent (sub) surface pairs by name, then verify every pairing."""
        for kind, name, other in self.pending_adjacent:
            s = self.surfaces.get(name) if kind == "surface" and other in self.strips else None
            if s is not None and not s.subSurfaces():  # its default would be an exterior surface
                self.warn(f"{name}: adjacent surface '{other}' is less than 1 cm wide, set to Adiabatic")
                s.setOutsideBoundaryCondition("Adiabatic")
                continue
            a = (self.surfaces if kind == "surface" else self.sub_surfaces).get(name)
            b = (self.surfaces if kind == "surface" else self.sub_surfaces).get(other)
            if a is None or b is None:
                self.warn(f"{name}: adjacent object '{other}' not found")
                if kind == "surface" and a is not None:
                    a.assignDefaultBoundaryCondition()
                continue
            ok = a.setAdjacentSurface(b) if kind == "surface" else a.setAdjacentSubSurface(b)
            if not ok:
                self.warn(f"{name}: could not set adjacency to '{other}'")
        self.check_adjacency()

    def check_adjacency(self):
        """Every 'Surface' boundary needs a partner that points back (the plugin's check_model_object).

        A surface may be its own partner (story multipliers). Broken pairs, e.g. when a surface was matched
        to two others, are repaired where possible and otherwise reset to the default boundary condition.
        """
        for name, s in self.surfaces.items():
            adj = s.adjacentSurface()
            if not adj.is_initialized():
                if s.outsideBoundaryCondition() == "Surface":
                    self.warn(f"{name}: boundary 'Surface' without an adjacent surface, reset to default")
                    s.assignDefaultBoundaryCondition()
                    s.assignDefaultSunExposure()
                    s.assignDefaultWindExposure()
                continue
            other = adj.get()
            back = other.adjacentSurface()
            if not back.is_initialized() or back.get().handle() != s.handle():
                self.warn(f"{name}: adjacent surface '{other.nameString()}' does not point back, fixed")
                if not s.setAdjacentSurface(other):
                    s.resetAdjacentSurface()
                    s.assignDefaultBoundaryCondition()
            elif s.outsideBoundaryCondition() != "Surface":
                self.warn(f"{name}: has an adjacent surface but boundary '{s.outsideBoundaryCondition()}', fixed")
                s.setOutsideBoundaryCondition("Surface")
        for s in self.surfaces.values():
            adj = s.adjacentSurface()
            if adj.is_initialized():
                self.equal_corners(s, adj.get())
        self.check_sub_adjacency()

    def equal_corners(self, s, other):
        """Give a matched pair the same number of corners: EnergyPlus stops when they differ.

        `sanitize` simplifies each surface on its own, so a corner just beside a straight edge may stay on one side
        only. The side with more corners takes over the other outline, projected onto its own plane (the two surfaces
        may lie apart), when no corner is farther than `PAIR_TOL` from the other outline. Really different shapes
        (common in IFC files) stay as they are.
        """
        if len(s.vertices()) == len(other.vertices()):
            return
        more, fewer = (s, other) if len(s.vertices()) > len(other.vertices()) else (other, s)
        old = [(v.x(), v.y(), v.z()) for v in more.space().get().transformation() * more.vertices()]
        new = [(v.x(), v.y(), v.z()) for v in fewer.space().get().transformation() * fewer.vertices()]
        new = project_to_plane(new[::-1], *best_fit_plane(old))

        def near(points, ring):
            return all(min(seg_dist3(p, ring[i - 1], q) for i, q in enumerate(ring)) <= PAIR_TOL for p in points)

        if near(old, new) and near(new, old):
            more.setVertices(more.space().get().transformation().inverse() * self.pts(new))

    def check_sub_adjacency(self):
        """Every sub surface that names an adjacent sub surface needs one that points back (as in the SketchUp plug-in)."""
        for name, ss in self.sub_surfaces.items():
            adj = ss.adjacentSubSurface()
            if not adj.is_initialized():
                continue
            other = adj.get()
            back = other.adjacentSubSurface()
            if not back.is_initialized() or back.get().handle() != ss.handle():
                self.warn(f"{name}: adjacent sub surface '{other.nameString()}' does not point back, fixed")
                if not ss.setAdjacentSubSurface(other):
                    ss.resetAdjacentSubSurface()


def build_model(scene: GltfScene, opts: BuildOptions | None = None):
    """GltfScene -> (openstudio.model.Model, BuildReport)."""
    b = _Builder(scene, opts or BuildOptions())
    report = b.run()
    return b.model, report


def scene_to_osm(scene: GltfScene, osm_path, opts: BuildOptions | None = None) -> BuildReport:
    """Build the model from already collected faces (e.g. straight from Blender meshes) and save the .osm."""
    model, report = _final_model(scene, opts)
    _tell_energyplus(report)
    import openstudio

    _localize_weather_file(model, osm_path, report)
    if opts is not None and opts.measures is not None:
        opts.measures.add_to_workflow(Path(osm_path).resolve(), model)
    else:
        set_workflow_steps(Path(osm_path).resolve(), [])
    if not model.save(openstudio.path(str(osm_path)), True):
        raise RuntimeError(f"could not write {osm_path}")
    return report


def _final_model(scene: GltfScene, opts: BuildOptions | None) -> tuple:
    """`build_model`, then the measures of the export that change the model."""
    opts = opts or BuildOptions()
    model, report = build_model(scene, opts)
    if opts.measures is not None:
        model = opts.measures.change_model(model, report.warnings.append)
    return model, report


def _localize_weather_file(model, osm_path, report: BuildReport):
    """Copy the .epw to ``<osm dir>/files`` and reference it by file name, as the OpenStudio app does.

    The app resolves a weather file through the model's file paths (``<osm name>/files``, ...), so an absolute
    path to some other folder shows up as "not set" in its GUI.
    """

    osm_path = Path(osm_path)
    osw = osm_path.resolve().parent / osm_path.stem / "workflow.osw"
    try:
        wf = model.getWeatherFile()
        url = wf.url()
        src = Path(url.get()) if url.is_initialized() else None
        if src is None or not src.is_file():
            # the osw's weather_file replaces the model's weather file when the app opens it, so a stale one
            # (from an earlier export) must not survive
            _write_workflow(osw, osm_path.name, None)
            return
        # the OpenStudio app resolves it in <osm name>/files (its project folder), the CLI/measures in ./files
        base = osm_path.resolve().parent
        for files in (base / "files", base / osm_path.stem / "files"):
            files.mkdir(parents=True, exist_ok=True)
            dst = files / src.name
            if not (dst.exists() and dst.samefile(src)):
                shutil.copy2(src, dst)
        _write_workflow(osw, osm_path.name, src.name)
        o = wf.iddObject()
        idx = next(i for i in range(o.numFields()) if o.getField(i).get().name() == "Url")
        if not wf.setString(idx, src.name):
            raise RuntimeError("could not set the Url field")
    except Exception as e:
        report.warnings.append(f"weather file: could not copy next to the .osm ({e})")


def _write_workflow(osw_path, osm_name: str, epw_name: str | None):
    """``<osm name>/workflow.osw`` as the OpenStudio app writes it: it links the seed model and the weather file.

    Per the OSW spec a ``weather_file`` in the osw replaces the weather file of the seed model before
    measures run, so the osw must always agree with the model: ``epw_name`` is set, or (None) any stale
    ``weather_file`` is removed. An osw already written by the app is only updated; with no weather file
    and no existing osw nothing is written.
    """
    import json
    from datetime import datetime

    now = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    try:
        data = json.loads(osw_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        if epw_name is None:
            return
        data = {"created_at": now, "steps": []}
    data.update(seed_file=f"../{osm_name}", updated_at=now)
    if epw_name:
        data["weather_file"] = epw_name
    else:
        data.pop("weather_file", None)
    osw_path.parent.mkdir(parents=True, exist_ok=True)
    osw_path.write_text(json.dumps(data, indent=3), encoding="utf-8")


def _write_error(path, translator) -> RuntimeError:
    """The error of a translator that could not write its file."""
    errs = "; ".join(e.logMessage() for e in translator.errors())
    return RuntimeError(f"could not write {path}" + (f": {errs}" if errs else ""))


def write_gbxml(model, path) -> tuple:
    """Write a gbXML file; returns ``(translator with its log, None)``."""
    import openstudio

    ft = openstudio.gbxml.GbXMLForwardTranslator()
    if not ft.modelToGbXML(model, openstudio.path(str(path))):
        raise _write_error(path, ft)
    return ft, None


def _tell_energyplus(report: BuildReport) -> None:
    """Warn that a format has no place for the EnergyPlus objects of the user."""
    if n := len(report.energyplus):
        report.warnings.append(f"{n} added EnergyPlus object(s) are left out: only an EnergyPlus .idf can have them")
    for kept in report.kept_idf:
        if n := len(kept_idf.Loss.loads(unpacked(kept.idf)).objects):
            report.warnings.append(f"{kept.name}: {n} EnergyPlus objects are left out: only an .idf can have them")


def write_idf(model, path, report: BuildReport | None = None) -> tuple:
    """Write an EnergyPlus .idf; returns ``(translator with its log, EnergyPlus workspace)``.

    `report` is that of the build: its EnergyPlus objects are added, and it gets the warnings about them.
    """
    import openstudio

    ft = openstudio.energyplus.ForwardTranslator()
    workspace = ft.translateModel(model)
    file = workspace
    if report is not None and (report.energyplus or report.kept_idf):
        file, warn = workspace.toIdfFile(), report.warnings.append
        for kept in report.kept_idf:
            loss = kept_idf.Loss.loads(unpacked(kept.idf))
            renamed = {old: new for names in kept.names.values() for old, new in names.items()}
            kept_idf.put_back(openstudio, file, kept.name, loss, renamed, warn, kept_idf.setpoints(model))
        extra_objects.add_to_idf(openstudio, file, report.energyplus, warn)
    if not file.save(openstudio.path(str(path)), True):
        raise _write_error(path, ft)
    return ft, workspace


def write_sdd(model, path) -> tuple:
    """Write a California SDD (.xml); returns ``(translator with its log, None)``."""
    import openstudio

    # OpenStudio 3.11's SDD translator crashes (access violation) on an empty OS:ClimateZones, which the builder adds
    for cz in list(model.getObjectsByType(openstudio.IddObjectType("OS:ClimateZones"))):
        cz.remove()
    ft = openstudio.sdd.SddForwardTranslator()
    if not ft.modelToSDD(model, openstudio.path(str(path))):
        raise _write_error(path, ft)
    return ft, None


# the SDD translator says this of nearly every object that is no geometry; the log cuts a text off at a "[" in the name
LEFT_OUT = re.compile(
    r"Object of type '(OS:[\w:]+)'(?: and named '(?:[^']*$|(.*)'))?"
    r"(?:$| was not translated\.$| does not currently map into SDD format\.$)",
    re.DOTALL,
)


def translator_messages(translator) -> list[str]:
    """Errors and warnings of a translator that wrote its file.

    The SDD translator logs every object it has no place for, hundreds with a template: these are counted by type.
    """
    messages, left_out = [], Counter()
    for m in (*translator.errors(), *translator.warnings()):
        text = m.logMessage()
        if match := LEFT_OUT.match(text):
            left_out[match[1]] += 1
        else:
            messages.append(text)
    if left_out:
        counts = ", ".join(f"{n} {kind}" for kind, n in left_out.most_common())
        messages.append(f"{left_out.total()} object(s) are not in the file: {counts}")
    return messages


def _scene_to(write, scene: GltfScene, path, opts: BuildOptions | None) -> BuildReport:
    """Build the model like `scene_to_osm`, then write it with one of the `write_*` functions."""
    model, report = _final_model(scene, opts)
    measures, warn = opts.measures if opts is not None else None, report.warnings.append
    if write is write_idf:
        if measures is None:
            translator = write(model, path, report)[0]
        else:
            with tempfile.TemporaryDirectory(prefix="zonal_measure_", ignore_cleanup_errors=True) as folder:
                idf = Path(folder) / "in.idf"  # no file without the measures is left if one fails
                translator = write(model, idf, report)[0]
                measures.change_idf(idf, model, warn)
                shutil.copyfile(idf, path)
            measures.tell_left_out((REPORTING,), warn)
    else:
        _tell_energyplus(report)
        if measures is not None:
            measures.tell_left_out((ENERGYPLUS, REPORTING), warn)
        translator = write(model, path)[0]
    report.warnings.extend(translator_messages(translator))
    return report


def scene_to_gbxml(scene: GltfScene, gbxml_path, opts: BuildOptions | None = None) -> BuildReport:
    """Build the model like `scene_to_osm`, then write it with OpenStudio's gbXML forward translator."""
    return _scene_to(write_gbxml, scene, gbxml_path, opts)


def scene_to_idf(scene: GltfScene, idf_path, opts: BuildOptions | None = None) -> BuildReport:
    """Build the model like `scene_to_osm`, then write an EnergyPlus .idf with OpenStudio's forward translator."""
    return _scene_to(write_idf, scene, idf_path, opts)


def scene_to_idf_untranslated(scene: GltfScene, idf_path, opts: BuildOptions | None = None) -> BuildReport:
    """The model's OS: objects as an IDF text file, without the EnergyPlus translation (Export Untranslated Idf)."""
    model, report = _final_model(scene, opts)
    _tell_energyplus(report)
    if opts is not None and opts.measures is not None:
        opts.measures.tell_left_out((ENERGYPLUS, REPORTING), report.warnings.append)
    import openstudio

    if not model.toIdfFile().save(openstudio.path(str(idf_path)), True):
        raise RuntimeError(f"could not write {idf_path}")
    return report


def scene_to_sdd(scene: GltfScene, sdd_path, opts: BuildOptions | None = None) -> BuildReport:
    """Build the model like `scene_to_osm`, then write a California SDD (.xml) with OpenStudio's SDD translator."""
    return _scene_to(write_sdd, scene, sdd_path, opts)


def gltf_to_osm(gltf_path, osm_path, opts: BuildOptions | None = None) -> BuildReport:
    """Standalone glTF -> .osm conversion."""
    opts = opts or BuildOptions()
    scene = read_gltf(gltf_path, y_up=opts.y_up, scale=opts.scale, overrides=opts.overrides)
    return scene_to_osm(scene, osm_path, opts)


def gltf_to_gbxml(gltf_path, gbxml_path, opts: BuildOptions | None = None) -> BuildReport:
    """Standalone glTF -> gbXML conversion."""
    opts = opts or BuildOptions()
    scene = read_gltf(gltf_path, y_up=opts.y_up, scale=opts.scale, overrides=opts.overrides)
    return scene_to_gbxml(scene, gbxml_path, opts)
