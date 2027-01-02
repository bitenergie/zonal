"""Where the IFC data comes from, and the schema / unit / naming helpers all IFC scripts share.

The IFC file is only ever read: nothing here (or in the scripts) modifies it, which matters for the Bonsai source
where the file object is the one the user is editing.
"""

from __future__ import annotations

import os
from functools import cached_property

import numpy as np

from ...core.scripts_core import ArgDef, UserScript

CATEGORY = "IFC"
FAR_AWAY = 1000.0  # m: a site placed further from the origin than this holds world coordinates
_NEEDS_IFCOPENSHELL = "ifcopenshell is not available: install and enable the Bonsai add-on (it brings ifcopenshell)"


class IfcSourceError(RuntimeError):
    """The IFC data cannot be obtained; the message tells the user what to do."""


def require_ifcopenshell():
    """The `ifcopenshell` module, with the sub modules the scripts use.

    Raises:
        IfcSourceError: ifcopenshell is not installed.
    """
    try:
        import ifcopenshell
        import ifcopenshell.geom
        import ifcopenshell.util.element
        import ifcopenshell.util.placement
        import ifcopenshell.util.unit
    except ImportError as e:
        raise IfcSourceError(_NEEDS_IFCOPENSHELL) from e
    return ifcopenshell


def placement_matrix(ifc, placement) -> np.ndarray:
    """4x4 matrix (project units) of an IfcObjectPlacement or IfcAxis2Placement, identity for None.

    ifcopenshell 0.9.1 merged `get_local_placement` / `get_axis2placement` into `get_placement`
    (same result in file units); older versions (e.g. 0.9.0 on PyPI) only have the two old ones.
    """
    if placement is None:
        return np.eye(4)
    util = ifc.util.placement
    if hasattr(util, "get_placement"):
        m = util.get_placement(placement)
    elif placement.is_a("IfcObjectPlacement"):
        m = util.get_local_placement(placement)
    else:
        m = util.get_axis2placement(placement)
    return np.array(m, dtype=float)


def bonsai_file():
    """(IFC file, path) of the project open in Bonsai.

    Raises:
        IfcSourceError: Bonsai is not enabled or has no project loaded.
    """
    try:
        from bonsai import tool  # ty: ignore[import-not-found]
    except ImportError as e:
        raise IfcSourceError("Bonsai is not installed or not enabled: choose an IFC file instead") from e
    f = tool.Ifc.get()
    if f is None:
        raise IfcSourceError("Bonsai has no IFC project loaded: open one, or choose an IFC file")
    try:
        path = tool.Ifc.get_path() or ""
    except Exception:
        path = ""
    return f, path


def open_file(path: str):
    """(IFC file, path) of an .ifc / .ifczip file.

    Raises:
        IfcSourceError: No such file, or ifcopenshell cannot read it (e.g. .ifcXML, which it does not support).
    """
    ifcopenshell = require_ifcopenshell()
    if not path or not os.path.isfile(path):
        raise IfcSourceError("Choose an existing IFC file (.ifc or .ifczip)")
    try:
        f = ifcopenshell.open(path)
    except Exception as e:
        raise IfcSourceError(f"could not read '{os.path.basename(path)}': {e}") from e
    if f is None:
        raise IfcSourceError(f"could not read '{os.path.basename(path)}'")
    return f, path


def clean_name(text) -> str:
    """A name usable for an OpenStudio object: no line breaks, none of the IDF separators `,;!`."""
    s = "".join(" " if c in ",;!\r\n\t" else c for c in str(text or ""))
    return " ".join(s.split())


def unique_names(entities, base) -> dict[int, str]:
    """Entity id -> unique name, from `base(entity)`; clashes get " 2", " 3", ... in order of entity id."""
    out: dict[int, str] = {}
    taken: set[str] = set()
    for e in sorted(entities, key=lambda e: e.id()):
        name = clean_name(base(e)) or f"{e.is_a()[3:]} {e.id()}"
        candidate, k = name, 1
        while candidate.lower() in taken:  # OpenStudio names are case insensitive
            k += 1
            candidate = f"{name} {k}"
        taken.add(candidate.lower())
        out[e.id()] = candidate
    return out


class IfcData:
    """One IFC file with everything the scripts ask of it, independent of the schema version.

    Attributes:
        file: The `ifcopenshell.file`.
        path: Its path, "" if unknown.
        schema: "IFC2X3", "IFC4" or "IFC4X3".
        scale: Project length unit in metres (multiply raw attribute lengths by it).
    """

    def __init__(self, file, path: str = ""):
        """Wrap an open IFC file."""
        ifcopenshell = require_ifcopenshell()
        self.ifc = ifcopenshell
        self.file = file
        self.path = path
        raw = str(file.schema).upper()
        self.schema = "IFC4X3" if raw.startswith("IFC4X3") else "IFC2X3" if raw.startswith("IFC2X") else "IFC4"
        self.scale = float(ifcopenshell.util.unit.calculate_unit_scale(file))
        self._geom_settings = None

    # --- schema independent access -------------------------------------------------------
    def by_type(self, ifc_class: str) -> list:
        """All entities of a class (sub classes included); [] when the file's schema has no such class."""
        try:
            return list(self.file.by_type(ifc_class))
        except RuntimeError:
            return []

    def element_type(self, element):
        """The type object of an element, None if it has none."""
        return self.ifc.util.element.get_type(element)

    def psets(self, element) -> dict:
        """Property and quantity sets of an element, inherited ones from its type included ({set: {name: value}})."""
        try:
            return self.ifc.util.element.get_psets(element)
        except Exception:
            return {}

    def prop(self, element, pset: str, name: str, default=None):
        """One property value, `default` if missing."""
        value = self.psets(element).get(pset, {}).get(name)
        return default if value is None else value

    def find_prop(self, element, name: str, default=None):
        """The first property called `name` in any property set of the element."""
        for values in self.psets(element).values():
            if values.get(name) is not None:
                return values[name]
        return default

    # --- spatial structure ---------------------------------------------------------------
    def parent(self, element):
        """The spatial / aggregating parent of an element, None at the top."""
        util = self.ifc.util.element
        try:
            return util.get_aggregate(element) or util.get_container(element)
        except Exception:
            return None

    def storey_of(self, element):
        """The IfcBuildingStorey above the element, None if there is none."""
        seen = set()
        node = element
        while node is not None and node.id() not in seen:
            seen.add(node.id())
            if node.is_a("IfcBuildingStorey"):
                return node
            node = self.parent(node)
        return None

    # --- names shared by every script (so separate runs refer to the same objects) ---------
    @cached_property
    def space_names(self) -> dict[int, str]:
        """IfcSpace id -> OpenStudio space name ("<Name> <LongName>")."""
        return unique_names(
            self.by_type("IfcSpace"),
            lambda s: " ".join(dict.fromkeys(x for x in (s.Name, getattr(s, "LongName", None)) if x)),
        )

    @cached_property
    def storey_names(self) -> dict[int, str]:
        """IfcBuildingStorey id -> OpenStudio building story name."""
        return unique_names(self.by_type("IfcBuildingStorey"), lambda s: s.Name or getattr(s, "LongName", None))

    @cached_property
    def element_names(self) -> dict[int, str]:
        """IfcElement id -> unique element name."""
        return unique_names(self.by_type("IfcElement"), lambda e: e.Name)

    # --- placement -----------------------------------------------------------------------
    @cached_property
    def site_offset(self) -> np.ndarray:
        """Translation (m) to subtract from world coordinates.

        Some tools (e.g. Revit) put national grid coordinates into the IfcSite placement. A site further than
        `FAR_AWAY` from the origin is moved back to it; otherwise the offset is zero.
        """
        for site in self.by_type("IfcSite"):
            if site.ObjectPlacement is None:
                continue
            at = placement_matrix(self.ifc, site.ObjectPlacement)[:3, 3] * self.scale
            if np.linalg.norm(at) > FAR_AWAY:
                return np.array(at, dtype=float)
        return np.zeros(3)

    def placement(self, product) -> np.ndarray:
        """4x4 local-to-world matrix of a product in metres (site offset removed)."""
        obj = getattr(product, "ObjectPlacement", None)
        m = placement_matrix(self.ifc, obj)
        m[:3, 3] = m[:3, 3] * self.scale - self.site_offset
        return m

    @property
    def geom_settings(self):
        """ifcopenshell geometry settings: triangulated, world coordinates, welded vertices (output in metres)."""
        if self._geom_settings is None:
            s = self.ifc.geom.settings()
            s.set("use-world-coords", True)
            s.set("weld-vertices", True)
            self._geom_settings = s
        return self._geom_settings

    @property
    def north_axis(self) -> float:
        """OpenStudio north axis (degrees clockwise from true north to the model's +Y axis), 0 if not given."""
        for ctx in self.by_type("IfcGeometricRepresentationContext"):
            north = getattr(ctx, "TrueNorth", None)
            if north is None:
                continue
            x, y = north.DirectionRatios[0], north.DirectionRatios[1]
            # TrueNorth is the direction of north in model coordinates, atan2(x, y) its angle clockwise from +Y
            angle = float(np.degrees(np.arctan2(x, y)))
            value = (-angle) % 360.0
            return 0.0 if min(value, 360.0 - value) < 1e-6 else value
        return 0.0

    @property
    def application(self) -> str:
        """Authoring application(s) of the file."""
        names = [
            f"{a.ApplicationFullName} {a.Version}".strip()
            for a in self.by_type("IfcApplication")
            if a.ApplicationFullName
        ]
        return ", ".join(dict.fromkeys(names))


class IfcScript(UserScript):
    """Base of the IFC scripts: hands `run_ifc` an `IfcData`.

    The IFC data is the file in the argument "ifc_path" (set at the top of the Scripts panel, not a script variable),
    without one the project open in Bonsai. Subclasses set the usual class attributes, add their variables in
    `own_args` and implement `run_ifc`.
    """

    category = CATEGORY
    uses_ifc = True
    with_templates = False  # offers "Create Materials / Constructions" first (scripts that make spaces refer to them)

    def arguments(self, model) -> list[ArgDef]:
        """The script's own variables, plus the template options of the scripts that make spaces."""
        args = self.own_args(model)
        if self.with_templates:
            args += [
                ArgDef(
                    "make_materials",
                    "Create Materials First",
                    "bool",
                    False,
                    description="Run the Materials script too: its .osm is added to the extra template files",
                ),
                ArgDef(
                    "make_constructions",
                    "Create Constructions First",
                    "bool",
                    False,
                    description="Run the Constructions script too: its .osm is added to the extra template files, "
                    "the surfaces refer to the constructions by name",
                ),
            ]
        return args

    def make_templates(self, data: IfcData, args, ctx):
        """Run the Materials / Constructions scripts as chosen and hand their models to the host as extra templates."""
        import openstudio

        from . import constructions, materials

        for key, script in (
            ("make_materials", materials.ImportMaterials),
            ("make_constructions", constructions.ImportConstructions),
        ):
            if not args.get(key):
                continue
            script = script()
            model = openstudio.model.Model()
            try:
                ok = script.run_ifc(model, data, args, ctx)
            except Exception as e:  # the main script can still run without them
                ctx.warning(f"{script.name}: {e}")
                continue
            if ok:
                ctx.extra_templates.append((script.name, model))

    def own_args(self, model) -> list[ArgDef]:
        """The variables of the script."""
        return []

    def load(self, args) -> IfcData:
        """The IFC data of the file "ifc_path", without one of the Bonsai project.

        Raises:
            IfcSourceError: See `bonsai_file` / `open_file`.
        """
        require_ifcopenshell()
        path = args.get("ifc_path")
        f, path = open_file(path) if path else bonsai_file()
        return IfcData(f, path)

    def run(self, model, args, ctx) -> bool:
        """Load the IFC data and run the script on it."""
        try:
            data = self.load(args)
        except IfcSourceError as e:
            ctx.error(str(e))
            return False
        if any(data.site_offset):
            x, y, z = data.site_offset
            ctx.info(f"Site is far from the origin: geometry moved by ({-x:.1f}, {-y:.1f}, {-z:.1f}) m")
        if self.with_templates:
            ctx.progress(0.0, "materials and constructions")
            self.make_templates(data, args, ctx)
        return self.run_ifc(model, data, args, ctx)

    def run_ifc(self, model, data: IfcData, args, ctx) -> bool:  # pragma: no cover - interface
        """Do the work; see `UserScript.run`."""
        raise NotImplementedError


def build_faces(model, faces, ctx, north_axis: float = 0.0, **options) -> object:
    """Create OpenStudio geometry in `model` from `gltf_reader.Face`s through the regular export builder.

    Face extras use the export keys: spaceName, surfaceType, outsideBoundaryCondition,
    outsideBoundaryConditionObjectName, surfaceName (parent of a sub surface), subSurfaceName, shadingName,
    constructionName, airWall, thermalZoneName, buildingStoryName. Face names must be unique. The builder repairs
    geometry and checks adjacency; its warnings are passed to `ctx`.

    Returns:
        The `osm_builder.BuildReport`.
    """
    from ...core.osm.gltf_reader import GltfScene
    from ...core.osm.osm_builder import BuildOptions, build_model

    scene = GltfScene(faces=list(faces), scene_extras={"northAxis": north_axis})
    _model, report = build_model(scene, BuildOptions(base_model=model, y_up=False, **options))
    for w in report.warnings:
        ctx.warning(w)
    ctx.info(report.summary())
    return report
