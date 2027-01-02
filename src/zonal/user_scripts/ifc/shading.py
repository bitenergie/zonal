"""Shading surfaces from an IFC file: shading devices, "Shade" space boundaries and chosen context geometry.

Elements become the largest face of their solid (or all faces); "Shade" boundaries give their connection surface, as
BIMxBEM writes them. OpenStudio's site shading does not turn with the building's north axis, building shading does.
"""

from __future__ import annotations

import re

from ...core.geom import geometry as G
from ...core.scripts_core import ArgDef, register
from . import geom
from .source import IfcData, IfcScript, clean_name, unique_names
from .storeys_zones_site import has_true_north

_NAMED = re.compile(
    r"shading|sun[ _-]?(shade|screen|breaker)|brise|louv(er|re)|awning|jalousie|shutter|overhang|"
    r"sonnenschutz|raffstore|casquette|pare[ _-]?soleil|^shade",
    re.IGNORECASE,
)
_NOT_NAMED = ("IfcOpeningElement", "IfcVirtualElement", "IfcWindow", "IfcDoor", "IfcWall")
_NEVER = ("IfcOpeningElement", "IfcVirtualElement", "IfcFeatureElement")


def looks_like_shading(data: IfcData, element) -> bool:
    """Whether the name or type of an element says it is a shading element."""
    element_type = data.element_type(element)
    return any(
        _NAMED.search(str(getattr(o, a, None) or ""))
        for o in (element, element_type)
        if o is not None
        for a in ("Name", "ObjectType")
    )


def shade_boundaries(data: IfcData) -> list:
    """Space boundaries whose name starts with "shade" (any case)."""
    return sorted(
        (b for b in data.by_type("IfcRelSpaceBoundary") if (b.Name or "").strip().lower().startswith("shade")),
        key=lambda b: b.id(),
    )


def is_context(data: IfcData, element, own_buildings: set[int]) -> bool:
    """Whether an element stands on the site or belongs to a building without spaces (a neighbour)."""
    seen = set()
    node = element
    while node is not None and node.id() not in seen:
        seen.add(node.id())
        if node.is_a("IfcBuilding"):
            return bool(own_buildings) and node.id() not in own_buildings
        if node.is_a("IfcSite"):
            return True
        node = data.parent(node)
    return False


def buildings_with_spaces(data: IfcData) -> set[int]:
    """Ids of the IfcBuildings holding at least one IfcSpace."""
    out = set()
    for space in data.by_type("IfcSpace"):
        seen = set()
        node = space
        while node is not None and node.id() not in seen:
            seen.add(node.id())
            if node.is_a("IfcBuilding"):
                out.add(node.id())
                break
            node = data.parent(node)
    return out


def element_faces(data: IfcData, element, seen=None) -> list:
    """Planar faces of an element, of its aggregated parts if it has no geometry of its own.

    Raises:
        ValueError: Neither the element nor a part has usable geometry.
    """
    seen = set() if seen is None else seen
    seen.add(element.id())
    try:
        return geom.solid_faces(data, element)
    except ValueError:
        faces = []
        for rel in getattr(element, "IsDecomposedBy", ()) or ():
            for part in rel.RelatedObjects:
                if part.id() not in seen:
                    try:
                        faces += element_faces(data, part, seen)
                    except ValueError:
                        continue
        if not faces:
            raise
        return faces


def pick_faces(faces: list, largest: bool, min_area: float) -> list:
    """The largest face, or all faces, of at least `min_area` m2."""
    usable = [f for f in (G.simplify(f) for f in faces) if len(f) >= 3 and G.polygon_area(f) >= min_area]
    if largest and usable:
        return [max(usable, key=G.polygon_area)]
    return usable


@register
class Shading(IfcScript):
    """Shading surfaces from IFC."""

    name = "Shading"
    description = (
        "Shading surfaces from IfcShadingDevice, elements named like shading, space boundaries named 'Shade' and, "
        "if chosen, proxies, site / neighbour geometry or further classes."
    )
    creates_geometry = True

    def own_args(self, model):
        """Sources and geometry options."""
        return [
            ArgDef("devices", "Shading Devices", "bool", True, description="IfcShadingDevice (IFC4 and later)"),
            ArgDef(
                "named",
                "Elements Named Like Shading",
                "bool",
                True,
                description="Elements whose name or type reads like a shading element (the way to find them in IFC2X3)",
            ),
            ArgDef("boundaries", "'Shade' Space Boundaries", "bool", True),
            ArgDef("proxies", "All Building Element Proxies", "bool", False),
            ArgDef(
                "context",
                "Site and Neighbour Geometry",
                "bool",
                False,
                description="Elements on the site or in buildings without spaces (terrain excluded)",
            ),
            ArgDef(
                "classes",
                "Further IFC Classes",
                "string",
                "",
                description="Comma separated, e.g. 'IfcSlab, IfcColumn': all elements of these classes",
            ),
            ArgDef(
                "faces",
                "Faces",
                "choice",
                default="LARGEST",
                choices=(("LARGEST", "Largest Face per Element"), ("ALL", "All Faces")),
            ),
            ArgDef(
                "group",
                "Shading Type",
                "choice",
                default="AUTO",
                choices=(("AUTO", "By Location"), ("Building", "Building"), ("Site", "Site")),
            ),
            ArgDef("min_area", "Minimum Area (m2)", "float", 0.05),
        ]

    def elements(self, data: IfcData, args, ctx) -> dict:
        """Entity id -> element chosen by the arguments."""
        chosen = {}

        def take(items):
            """Collect elements once."""
            for e in items:
                chosen.setdefault(e.id(), e)

        if args["devices"]:
            take(data.by_type("IfcShadingDevice"))
        everything = data.by_type("IfcElement") if args["named"] or args["context"] else []
        if args["named"]:
            take(
                e
                for e in everything
                if not any(e.is_a(c) for c in (*_NOT_NAMED, "IfcFeatureElement")) and looks_like_shading(data, e)
            )
        if args["proxies"]:
            take(data.by_type("IfcBuildingElementProxy"))
        if args["context"]:
            own = buildings_with_spaces(data)
            take(
                e
                for e in everything
                if not any(e.is_a(c) for c in _NEVER)
                and getattr(e, "PredefinedType", None) != "TERRAIN"
                and is_context(data, e, own)
            )
        for name in (c.strip() for c in args["classes"].split(",")):
            if not name:
                continue
            found = data.by_type(name)
            if not found:
                ctx.warning(f"No entities of class '{name}' in this {data.schema} file")
            take(e for e in found if hasattr(e, "Representation") and not any(e.is_a(c) for c in _NEVER))
        return chosen

    def run_ifc(self, model, data: IfcData, args, ctx):
        """Create the shading surface groups."""
        import openstudio

        min_area = max(args["min_area"], 1e-4)
        largest = args["faces"] == "LARGEST"
        elements = self.elements(data, args, ctx)
        shapes: list[tuple[str, bool, list]] = []  # (name, on the site, polygons)
        own = buildings_with_spaces(data)
        failed, small = [], 0

        boundaries = shade_boundaries(data) if args["boundaries"] else []
        covered = set()
        names = unique_names(boundaries, lambda b: b.Name)
        for k, b in enumerate(boundaries):
            ctx.progress(k / max(len(boundaries), 1) / 2, "Shade boundaries")
            try:
                surface = b.ConnectionGeometry.SurfaceOnRelatingElement
                matrix = data.placement(b.RelatingSpace)
                faces = [geom.transform(outer, matrix) for outer, _inner in geom.surface_faces(data, surface)]
            except (ValueError, AttributeError) as e:
                failed.append(f"boundary #{b.id()} ({e})")
                continue
            element = b.RelatedBuildingElement
            if element is not None:
                covered.add(element.id())
            found = pick_faces(faces, False, min_area)
            if found:
                label = clean_name(element.Name) if element is not None else ""
                shapes.append((label or names[b.id()], False, found))
            else:
                small += 1

        todo = [e for i, e in sorted(elements.items()) if i not in covered]
        for k, element in enumerate(todo):
            ctx.progress(0.5 + k / len(todo) / 2, "Shading elements")
            try:
                faces = element_faces(data, element)
            except ValueError:
                failed.append(element.Name or f"{element.is_a()} #{element.id()}")
                continue
            found = pick_faces(faces, largest, min_area)
            if not found:
                small += 1
                continue
            label = data.element_names.get(element.id()) or clean_name(element.Name) or f"Shade {element.id()}"
            shapes.append((label, is_context(data, element, own), found))

        if failed:
            ctx.warning(f"{len(failed)} item(s) without usable geometry: {', '.join(map(str, failed[:5]))}")
        if small:
            ctx.info(f"{small} item(s) smaller than the minimum area skipped")
        if not shapes:
            ctx.not_applicable("No shading geometry found with these options")
            return True

        if has_true_north(data) and abs(model.getBuilding().northAxis()) < 1e-9:
            model.getBuilding().setNorthAxis(data.north_axis)  # the geometry is in the file's coordinates
        rotated = abs(model.getBuilding().northAxis()) > 1e-9
        groups = {}
        made, moved = 0, False
        for label, on_site, polys in shapes:
            kind = args["group"]
            if kind == "AUTO":
                kind = "Site" if on_site and not rotated else "Building"
                moved = moved or (on_site and rotated)
            if kind not in groups:
                groups[kind] = openstudio.model.ShadingSurfaceGroup(model)
                groups[kind].setShadingSurfaceType(kind)
                groups[kind].setName(f"IFC {kind} Shading")
            for poly in polys:
                points = openstudio.Point3dVector([openstudio.Point3d(*p) for p in poly])
                try:
                    surface = openstudio.model.ShadingSurface(points, model)
                except Exception as e:  # the bindings raise SystemError for a polygon without a plane
                    ctx.warning(f"{label}: {e}")
                    continue
                surface.setName(label)
                surface.setShadingSurfaceGroup(groups[kind])
                made += 1
        if moved:
            ctx.info("Site geometry added as building shading: site shading would not follow the north axis")
        if rotated and args["group"] == "Site":
            ctx.warning("Site shading ignores the building's north axis: it is only right for a north axis of 0")
        if made > 500:
            ctx.warning(f"{made} shading surfaces slow down the simulation: choose fewer sources or the largest faces")
        ctx.info(f"{made} shading surface(s) from {len(shapes)} item(s)")
        return True
