"""Space Boundaries: OpenStudio geometry from the IfcRelSpaceBoundary of an IFC model.

Reading part of the port of BIMxBEM's `ifc_importer.py` (LGPL-3.0, https://github.com/CyrilWaechter/BIMxBEM); the
processing is in `boundary_core`. The IFC file is only read: sites far from the origin are handled by
`IfcData.site_offset` instead of editing their placement (`workaround_site_coordinates`).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from ...core.osm.gltf_reader import Face
from ...core.scripts_core import ArgDef, register
from . import boundary_core as core
from . import geom
from .layers import (
    AIR_WALL,
    GLAZED_TYPES,
    Materials,
    door_type,
    glazing_name,
    sub_surface_construction,
    u_value,
)
from .source import IfcData, IfcScript, build_faces


def level_of(boundary) -> int:
    """2 for a second level boundary, else 1.

    IFC4 has subclasses; IFC2X3 files (and some IFC4 ones) only say so in `Name` ("2ndLevel", sometimes with a
    suffix such as "2ndLevel.009") or `Description` ("2a" / "2b").
    """
    if boundary.is_a("IfcRelSpaceBoundary2ndLevel"):
        return 2
    name = (boundary.Name or "").strip().lower()
    description = (boundary.Description or "").strip().lower()
    return 2 if name.startswith("2ndlevel") or description in ("2a", "2b") else 1


def select_boundaries(data: IfcData, log: core.Log) -> list:
    """The boundaries to use: per space the second level ones, else (with a warning) the others.

    Shading boundaries and those of external spatial elements are left out.
    """
    by_space: dict[int, list] = {}
    for b in data.by_type("IfcRelSpaceBoundary"):
        if (b.Name or "").strip().lower().startswith("shade"):
            log.note("shading boundary left to the Shading script", b.id())
            continue
        space = b.RelatingSpace
        if space is None or not space.is_a("IfcSpace"):
            log.note("boundary of something else than a space ignored", b.id())
            continue
        by_space.setdefault(space.id(), []).append(b)
    out = []
    for space_id in sorted(by_space):
        found = sorted(by_space[space_id], key=lambda b: b.id())
        second = [b for b in found if level_of(b) == 2]
        if not second:
            log.add("space has no 2nd level boundaries, its 1st level boundaries are used", space_id)
            out += found
            continue
        if len(second) < len(found):
            log.note("1st level boundary ignored (the space has 2nd level ones)", space_id)
        out += second
    missing = [s.id() for s in data.by_type("IfcSpace") if s.id() not in by_space]
    if missing and by_space:
        for space_id in missing:
            log.add("space without any boundary (the Spaces script can create it from its solid)", space_id)
    return out


def element_kind(data: IfcData, element) -> str:
    """The `boundary_core.Element.kind` of an IFC element."""
    for ifc_class, kind in (
        ("IfcWindow", "window"),
        ("IfcDoor", "door"),
        ("IfcOpeningElement", "opening"),
        ("IfcCurtainWall", "curtain"),
        ("IfcWall", "wall"),
        ("IfcSlab", "slab"),
        ("IfcRoof", "roof"),
        ("IfcVirtualElement", "virtual"),
    ):
        if element.is_a(ifc_class):
            return kind
    if element.is_a("IfcPlate"):
        parent = data.parent(element)
        if parent is not None and parent.is_a("IfcCurtainWall"):
            return "curtain"
    return "other"


def _voided_elements(opening) -> list:
    """The elements an opening voids (the inverse is a single entity or a tuple, by schema and version)."""
    rels = getattr(opening, "VoidsElements", None) or ()
    if not isinstance(rels, (list, tuple)):
        rels = (rels,)
    return [r.RelatingBuildingElement for r in rels if r.RelatingBuildingElement is not None]


def host_elements(data: IfcData, element) -> list:
    """The elements a window / door / opening sits in, with their aggregate parent and parts."""
    if element.is_a("IfcOpeningElement"):
        openings = [element]
    else:
        openings = [r.RelatingOpeningElement for r in getattr(element, "FillsVoids", ()) or ()]
    hosts = []
    for opening in openings:
        for host in _voided_elements(opening):
            hosts.append(host)
            parent = data.ifc.util.element.get_aggregate(host)
            if parent is not None and parent.is_a("IfcElement"):
                hosts.append(parent)
            for rel in getattr(host, "IsDecomposedBy", ()) or ():
                hosts += list(rel.RelatedObjects)
    return list({h.id(): h for h in hosts}.values())


class Reader:
    """Turns the entities of one file into the dataclasses of `boundary_core`."""

    def __init__(self, data: IfcData, log: core.Log, materials: Materials | None = None):
        """Prepare the caches."""
        self.data = data
        self.log = log
        self.materials = materials or Materials(data)
        self.elements: dict[int, core.Element] = {}
        self.entities: dict[int, object] = {}  # element key -> IFC entity
        self.spaces: dict[int, core.Space] = {}

    def element(self, entity) -> core.Element | None:
        """The `Element` of an IFC element (its hosts are read too)."""
        if entity is None:
            return None
        key = entity.id()
        if key in self.elements:
            return self.elements[key]
        data = self.data
        kind = element_kind(data, entity)
        made = core.Element(key, kind, data.element_names.get(key, entity.Name or ""))
        self.elements[key] = made
        self.entities[key] = entity
        made.fills = bool(getattr(entity, "FillsVoids", None))
        if made.fills or kind in ("window", "door", "opening"):
            hosts = host_elements(data, entity)
            made.hosts = frozenset(h.id() for h in hosts)
            for host in hosts:
                self.element(host)
        if kind not in ("opening", "virtual"):
            try:
                made.thickness = self.materials.thickness(entity)
                assembly = self.materials.assembly(entity)
                if assembly is not None:
                    made.layers = tuple(
                        core.LayerInfo(x.thickness, x.name, x.category, x.priority, x.ventilated)
                        for x in assembly.layers
                    )
                    made.direction = self.materials.stacking_direction(entity)
            except Exception as e:  # a broken material association must not stop the geometry
                self.log.add(f"thickness or layers of an element cannot be read ({type(e).__name__})", key)
            if not made.thickness and kind in ("wall", "slab", "roof"):
                self.log.add("element without a known thickness (it stays on the space face)", key)
        made.u_value = u_value(data, entity)
        return made

    def space(self, entity) -> core.Space:
        """The `Space` of an IfcSpace."""
        key = entity.id()
        if key not in self.spaces:
            data = self.data
            try:
                faces = [core.loop(f) for f in geom.solid_faces(data, entity)]
            except ValueError:
                faces = []
            storey = data.storey_of(entity)
            story = data.storey_names.get(storey.id(), "") if storey is not None else ""
            self.spaces[key] = core.Space(key, data.space_names[key], faces, story)
        return self.spaces[key]

    def boundary(self, entity) -> list[core.Boundary]:
        """The faces of one IfcRelSpaceBoundary ([] with a message when it has no usable surface)."""
        number = entity.id()
        connection = entity.ConnectionGeometry
        if connection is None:
            self.log.add("boundary without ConnectionGeometry ignored", number)
            return []
        surface = getattr(connection, "SurfaceOnRelatingElement", None)
        if surface is None:
            self.log.add("boundary whose connection geometry is not a surface ignored", number)
            return []
        try:
            faces = geom.surface_faces(self.data, surface)
        except (ValueError, ZeroDivisionError) as e:
            self.log.add(f"boundary surface cannot be read, ignored ({surface.is_a()}: {type(e).__name__})", number)
            return []
        space = self.space(entity.RelatingSpace)
        matrix = self.data.placement(entity.RelatingSpace)  # geometry is relative to the space
        element = self.element(entity.RelatedBuildingElement)
        virtual = entity.PhysicalOrVirtualBoundary == "VIRTUAL" or (element is not None and element.kind == "virtual")
        parent = getattr(entity, "ParentBoundary", None)
        corresponding = getattr(entity, "CorrespondingBoundary", None)
        out = []
        for k, (outer, inner) in enumerate(faces):
            out.append(
                core.Boundary(
                    number,
                    space,
                    core.loop(geom.transform(outer, matrix)),
                    [core.loop(geom.transform(h, matrix)) for h in inner],
                    element,
                    entity.InternalOrExternalBoundary or "NOTDEFINED",
                    virtual,
                    parent.id() if parent is not None else None,
                    corresponding.id() if corresponding is not None else None,
                    k,
                )
            )
        return out

    def ground(self) -> core.Ground:
        """The ground from the site geometry; without any, a plane at the height of the site placement."""
        triangles, levels = [], []
        for site in self.data.by_type("IfcSite"):
            levels.append(float(self.data.placement(site)[2, 3]))
            if site.Representation is None:
                continue
            try:
                verts, tris = geom.element_triangles(self.data, site)
            except ValueError:
                self.log.note("site geometry cannot be tessellated, the site level is the ground", site.id())
                continue
            triangles.append(verts[tris])
        return core.Ground(
            np.concatenate(triangles) if triangles else None,
            float(min(levels)) if levels else 0.0,
        )


@dataclass
class Conversion:
    """The result of `convert`.

    Attributes:
        surfaces: The surfaces and sub surfaces.
        log: The messages.
        reader: The reader (spaces, elements, materials).
        boundaries: Number of boundary entities used.
    """

    surfaces: list[core.OutSurface]
    log: core.Log
    reader: Reader
    boundaries: int


def convert(
    data: IfcData, options: core.Options | None = None, progress: Callable[[float, str], None] | None = None
) -> Conversion:
    """Read the boundaries of a file and process them.

    Args:
        data: The file.
        options: Choices of the run.
        progress: Callback receiving a fraction and a text.
    """
    log = core.Log()
    entities = select_boundaries(data, log)
    reader = Reader(data, log)
    boundaries = []
    for i, entity in enumerate(entities):
        if progress and i % 200 == 0:
            progress(0.2 * i / len(entities), "reading space boundaries")
        boundaries += reader.boundary(entity)
    options = options or core.Options()
    ground = reader.ground() if options.earth and boundaries else None
    surfaces = core.process(boundaries, reader.elements, ground, options, log, progress)
    return Conversion(surfaces, log, reader, len(entities))


def construction_name(conversion: Conversion, surface: core.OutSurface) -> str:
    """Construction of a surface: the air wall, a window by U value, else the element's layers seen from outside.

    The two sides of a pair across a void use the thicker of their two elements.
    """
    boundary = surface.boundary
    if surface.air_wall:
        return AIR_WALL
    if boundary.virtual:
        return ""
    element = boundary.element
    partner = boundary.partner
    if not surface.parent and boundary.void and partner is not None and partner.element is not None:
        # across a void both sides take the thicker element (the slab, not the suspended ceiling), so that EnergyPlus
        # gets the same construction reversed on the two sides
        candidates = [x for x in (element, partner.element) if x is not None]
        element = max(candidates, key=lambda x: (x.thickness, x.kind in ("slab", "roof", "wall"), x.key))
    entity = None if element is None else conversion.reader.entities.get(element.key)
    if entity is None:
        return glazing_name(None) if surface.type in GLAZED_TYPES else ""
    normal = core.unit_normal(surface.polygon)
    materials = conversion.reader.materials
    if surface.parent:
        return sub_surface_construction(materials, entity, sub_type(conversion, surface), normal)
    return materials.os_construction_name(entity, normal)


def sub_type(conversion: Conversion, surface: core.OutSurface) -> str:
    """The surface type, doors told apart by their element (glass, overhead)."""
    element = surface.boundary.element
    if surface.type != "Door" or element is None:
        return surface.type
    return door_type(conversion.reader.data, conversion.reader.entities.get(element.key))


def to_faces(conversion: Conversion, thermal_zones: bool = True) -> list[Face]:
    """The surfaces as export faces with their extras (see `source.build_faces`)."""
    faces = []
    for s in conversion.surfaces:
        extras = {"spaceName": s.space.name, "surfaceType": sub_type(conversion, s)}
        if s.space.story:
            extras["buildingStoryName"] = s.space.story
        if thermal_zones:
            extras["thermalZoneName"] = s.space.name
        if name := construction_name(conversion, s):
            extras["constructionName"] = name
        if s.air_wall:
            extras["airWall"] = True
        if s.parent:
            extras["surfaceName"] = s.parent
            extras["subSurfaceName"] = s.name
        else:
            extras["outsideBoundaryCondition"] = s.condition
        if s.other:
            extras["outsideBoundaryConditionObjectName"] = s.other
        faces.append(Face(s.name, list(s.polygon), extras, s.name))
    return faces


@register
class SpaceBoundaries(IfcScript):
    """Create spaces and surfaces from the space boundaries of an IFC model."""

    name = "Space Boundaries"
    description = (
        "Surfaces from the (2nd level) space boundaries of the IFC model: hosted windows and doors, adjacency, "
        "ground contact and the chosen position (inside face, middle, core, outside face) of the walls and slabs"
    )
    creates_geometry = True
    with_templates = True
    reads_scene = False

    def own_args(self, model) -> list[ArgDef]:
        """Position choices and processing options."""
        return [
            ArgDef(
                "preset",
                "Position Preset",
                "choice",
                default="CUSTOM",
                choices=(("CUSTOM", "Custom"), (core.SIA, "SIA 380")),
                description="SIA: outer face of exterior elements, middle of interior walls, top of interior slabs",
            ),
            ArgDef(
                "exterior",
                "Exterior Surfaces At",
                "choice",
                default="INSIDE",
                choices=core.POSITIONS,
                description="Position of surfaces without a space behind them (custom preset)",
            ),
            ArgDef(
                "interior",
                "Interior Surfaces At",
                "choice",
                default="INSIDE",
                choices=core.POSITIONS,
                description="Position of surfaces between two spaces (custom preset)",
            ),
            ArgDef("merge", "Merge Split Boundaries", "bool", True),
            ArgDef("earth", "Detect Ground Contact", "bool", True),
            ArgDef("zones", "Thermal Zone per Space", "bool", True),
        ]

    def run_ifc(self, model, data: IfcData, args, ctx) -> bool:
        """Convert the boundaries and build the geometry."""
        sia = args["preset"] == core.SIA
        options = core.Options(
            exterior=core.SIA if sia else args["exterior"],
            interior=core.SIA if sia else args["interior"],
            merge=bool(args["merge"]),
            earth=bool(args["earth"]),
        )
        conversion = convert(data, options, ctx.progress)
        for level, text in conversion.log.messages():
            (ctx.warning if level == "WARNING" else ctx.info)(text)
        if not conversion.surfaces:
            ctx.error(
                "no usable space boundaries in this IFC file: use the 'Spaces' script to create the geometry from "
                "the IfcSpace solids, or export the model with 2nd level space boundaries"
            )
            return False
        ctx.progress(0.85, "creating OpenStudio surfaces")
        build_faces(model, to_faces(conversion, bool(args["zones"])), ctx, data.north_axis)
        spaces = {s.space.key for s in conversion.surfaces}
        ctx.info(
            f"{conversion.boundaries} space boundaries -> {len(conversion.surfaces)} surfaces in {len(spaces)} spaces"
        )
        ctx.progress(1.0, "done")
        return True
