"""Script "Spaces from Building Elements": an energy model from walls, slabs, roofs, doors and windows alone.

For IFC files without IfcSpace and space boundaries. The rooms are the air the building elements enclose
(`element_spaces_core`); this module reads the elements, and gives the rooms their IFC meaning back: names, storeys,
boundary conditions, constructions, windows and doors. What cannot be reconstructed is reported and shown as lines.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

import numpy as np

from ...core.osm.gltf_reader import Face
from ...core.scripts_core import ArgDef, register
from . import element_spaces_cells as cells
from . import element_spaces_core as core
from .centre_lines import property_external
from .layers import Materials, door_type, glazing_name, sub_surface_construction
from .source import IfcData, IfcScript, build_faces

# IFC class -> kind of bounding element
BOUNDING = {
    "IfcWall": "wall",
    "IfcSlab": "slab",
    "IfcRoof": "roof",
    "IfcCurtainWall": "curtain",
    "IfcColumn": "column",
    "IfcPlate": "curtain",
    "IfcVirtualElement": "virtual",
}
PARTS = ("IfcBuildingElementPart", "IfcMember", "IfcPlate", "IfcBeam")  # bounding as parts of a bounding element
FILLINGS = {"IfcWindow": "window", "IfcDoor": "door"}
_TYPES = {"RoofCeiling": "Roof", "Floor": "Floor", "Wall": "Wall"}
_SUB_LABEL = {"FixedWindow": "Window", "Skylight": "Skylight", "Door": "Door"}


@dataclass
class Model:
    """The building elements of an IFC file, ready for `element_spaces_core`."""

    elements: list = field(default_factory=list)
    openings: list = field(default_factory=list)
    terrain: np.ndarray | None = None
    ignored: dict = field(default_factory=dict)  # IFC class -> count
    proxies: list = field(default_factory=list)  # names of proxies used as bounding elements
    failed: list = field(default_factory=list)  # names of elements without usable geometry
    unfilled: int = 0  # openings without window or door


def tessellate(data: IfcData, products: list, subtract_openings: bool = False) -> dict:
    """Entity id -> (vertices, triangles) in world metres of the products that have geometry."""
    products = [p for p in products if getattr(p, "Representation", None) is not None]
    if not products:
        return {}
    geom = data.ifc.geom
    settings = geom.settings()
    settings.set("use-world-coords", True)
    settings.set("weld-vertices", True)
    settings.set("disable-opening-subtractions", not subtract_openings)
    out: dict = {}

    def keep(key, geometry):
        """Store one triangulation."""
        v = np.array(geometry.verts, dtype=float).reshape(-1, 3) - data.site_offset
        t = np.array(geometry.faces, dtype=np.int64).reshape(-1, 3)
        if len(t):
            out[key] = (v, t)

    iterator = geom.iterator(settings, data.file, min(os.cpu_count() or 1, 4), include=products)
    if iterator.initialize():
        while True:
            shape = iterator.get()
            keep(shape.id, shape.geometry)
            if not iterator.next():
                break
    for p in products:  # whatever the iterator left out (e.g. surface representations)
        if p.id() not in out:
            try:
                keep(p.id(), geom.create_shape(settings, p).geometry)
            except Exception:
                continue
    return out


def element_kind(data: IfcData, element) -> str:
    """Kind of a bounding element, "proxy?" if the geometry has to decide, "" if the element bounds nothing."""
    for cls, kind in BOUNDING.items():
        if element.is_a(cls):
            break
    else:
        kind = ""
    parent = element
    for _ in range(5):
        parent = data.ifc.util.element.get_aggregate(parent)
        if parent is None:
            break
        if parent.is_a("IfcCurtainWall"):
            return "curtain"
        if not kind and element.is_a() in PARTS:
            kind = next((k for cls, k in BOUNDING.items() if parent.is_a(cls)), "")
    if kind:
        return kind
    if element.is_a("IfcBuildingElementProxy"):
        return "proxy?"
    if element.is_a() in FILLINGS or element.is_a().startswith(tuple(FILLINGS)):
        # a window or door that voids nothing closes its place itself
        return "" if getattr(element, "FillsVoids", None) else "filling"
    return ""


def plate_like(verts, tris) -> bool:
    """Whether a mesh looks like a piece of wall or slab: two large faces close together."""
    faces = cells.element_faces(verts, tris)
    return any(t <= 0.6 and min(a.area, b.area) >= 1.5 for t, a, b in cells.paired_faces(faces, 0.6))


def _first(value):
    """The first item of an inverse attribute (a tuple in ifcopenshell), None if empty."""
    if isinstance(value, (tuple, list)):
        return value[0] if value else None
    return value


def _host(opening):
    """The element an opening voids, None if unknown."""
    void = _first(getattr(opening, "VoidsElements", None))
    return getattr(void, "RelatingBuildingElement", None)


def read_model(data: IfcData) -> Model:
    """Sort the elements of the file into bounding elements, openings and ignored ones and tessellate them."""
    out = Model()
    wanted, kinds = [], {}
    fillings, openings = [], []
    for element in data.by_type("IfcElement"):
        if element.is_a("IfcOpeningElement"):
            openings.append(element)
            continue
        if element.is_a("IfcFeatureElement"):
            continue
        if element.is_a("IfcDoor") or element.is_a("IfcWindow"):
            fillings.append(element)
        kind = element_kind(data, element)
        if kind:
            wanted.append(element)
            kinds[element.id()] = kind
        elif not (element.is_a("IfcDoor") or element.is_a("IfcWindow")):
            out.ignored[element.is_a()] = out.ignored.get(element.is_a(), 0) + 1
    meshes = tessellate(data, wanted)
    for element in wanted:
        key, kind = element.id(), kinds[element.id()]
        if key not in meshes:
            # an assembly (roof, curtain wall) has its geometry in its parts
            if not getattr(element, "IsDecomposedBy", None):
                out.failed.append(data.element_names[key])
            continue
        verts, tris = meshes[key]
        if kind == "proxy?":
            if not plate_like(verts, tris):
                out.ignored[element.is_a()] = out.ignored.get(element.is_a(), 0) + 1
                continue
            kind = "proxy"
            out.proxies.append(data.element_names[key])
        out.elements.append(core.Element(key, kind, verts, tris))

    pairs = []
    for element in fillings:
        rel = _first(getattr(element, "FillsVoids", None))
        opening = rel.RelatingOpeningElement if rel is not None else None
        voided = _host(opening) if opening is not None else None
        host = voided.id() if voided is not None else None
        shared = opening is not None and len(getattr(opening, "HasFillings", ()) or ()) > 1
        pairs.append((element, None if shared else opening, host))
    out.unfilled = sum(not getattr(o, "HasFillings", None) for o in openings)
    hosts = {e.key: e for e in out.elements}
    for element in data.by_type("IfcWall") + data.by_type("IfcSlab") + data.by_type("IfcRoof"):
        for part in (p for rel in getattr(element, "IsDecomposedBy", ()) or () for p in rel.RelatedObjects):
            if part.id() in hosts:  # openings of an assembly cut its parts
                hosts.setdefault(element.id(), hosts[part.id()])
    shapes = tessellate(data, openings)
    own = tessellate(data, [e for e, o, _h in pairs if o is None or o.id() not in shapes])
    # Bodies may come with their openings already cut (tessellations): every opening of a bounding element is closed
    for opening in openings:
        voided = _host(opening)
        host = hosts.get(voided.id()) if voided is not None else None
        if host is not None and opening.id() in shapes:
            out.elements.append(core.barrier(host, *shapes[opening.id()]))
    for element, opening, host in pairs:
        mesh = shapes.get(opening.id()) if opening is not None else None
        mesh = mesh or own.get(element.id())
        if (opening is None or opening.id() not in shapes) and host in hosts and mesh is not None:
            out.elements.append(core.barrier(hosts[host], *mesh))
        if mesh is None:
            out.failed.append(data.element_names[element.id()])
            continue
        kind = "door" if element.is_a("IfcDoor") else "window"
        out.openings.append(core.Opening(element.id(), kind, mesh[0], host))

    terrain = [mesh for mesh in tessellate(data, data.by_type("IfcSite")).values()]
    if terrain:
        out.terrain = np.concatenate([v[t] for v, t in terrain])
    return out


def _listed(names, limit: int = 8) -> str:
    """The first names, comma separated, and how many more there are."""
    more = f" and {len(names) - limit} more" if len(names) > limit else ""
    return ", ".join(str(n) for n in names[:limit]) + more


def _cross(name: str, centre, size: float = 0.4) -> dict:
    """A line set marking a point."""
    c = np.asarray(centre, dtype=float)
    points = [tuple(float(x) for x in c + s * size * np.eye(3)[a]) for a in range(3) for s in (-1, 1)]
    return {"name": name, "points": points, "edges": [(0, 1), (2, 3), (4, 5)], "faces": []}


@register
class IfcElementSpaces(IfcScript):
    """Create spaces from the air enclosed by the walls, slabs and roofs."""

    name = "Spaces from Building Elements"
    description = (
        "One space per room enclosed by walls, slabs and roofs, for files without IfcSpace or space boundaries; "
        "leaks and unresolved rooms are reported and shown as lines"
    )
    creates_geometry = True
    with_templates = True

    def own_args(self, model) -> list[ArgDef]:
        """Surface position, tolerances, ground, zones and openings."""
        return [
            ArgDef(
                "position",
                "Surface Position",
                "choice",
                default="MID",
                choices=(("MID", "Mid wall (shared surfaces)"), ("INSIDE", "Inner faces (net floor area)")),
                description="Mid surfaces connect neighbouring rooms; inner faces leave them unconnected (adiabatic)",
            ),
            ArgDef("voxel", "Voxel Size (m)", "float", 0.1, description="Resolution of the room search, 0.05 - 0.1"),
            ArgDef(
                "max_voxels",
                "Max Voxels (millions)",
                "float",
                100.0,
                description="Memory limit of the voxel grid (about 40 MB per million voxels); a larger model gets "
                "coarser voxels than the voxel size above",
            ),
            ArgDef("gap", "Gap Tolerance (m)", "float", 0.05, description="Gaps this wide between elements are sealed"),
            ArgDef(
                "leak_gap",
                "Leak Search Width (m)",
                "float",
                1.5,
                description="Report rooms that would exist if gaps up to this width were closed (0: off)",
            ),
            ArgDef("min_volume", "Min Room Volume (m3)", "float", 1.0, description="Smaller cavities are not rooms"),
            ArgDef("min_width", "Min Room Width (m)", "float", 0.4, description="Narrower cavities are not rooms"),
            ArgDef("snap", "Plane Snap Distance (m)", "float", 0.03, description="Planes this close become one"),
            ArgDef(
                "ground",
                "Ground",
                "choice",
                default="AUTO",
                choices=(("AUTO", "Site terrain / ground floor"), ("HEIGHT", "At the given height"), ("NONE", "None")),
                description="Which exterior surfaces get the boundary condition Ground",
            ),
            ArgDef("ground_level", "Ground Height (m)", "float", 0.0),
            ArgDef("zones", "Thermal Zone per Space", "bool", True),
            ArgDef("interior_openings", "Interior Windows and Doors", "bool", True),
            ArgDef("curtain_windows", "Curtain Walls as Windows", "bool", True),
            ArgDef(
                "simplify",
                "Box Detailed Elements",
                "bool",
                True,
                description="Detailed proxies, columns, mullions, doors and windows become their bounding box",
            ),
            ArgDef(
                "approximate",
                "Approximate Unresolved Walls",
                "bool",
                False,
                description="Where no element plane separates two rooms, cut along the voxels (surfaces marked)",
            ),
        ]

    def options(self, args) -> core.Options:
        """The reconstruction settings of the arguments.

        Raises:
            ValueError: A size is out of range.
        """
        if not 0.02 <= args["voxel"] <= 0.5:
            raise ValueError("the voxel size has to be between 0.02 and 0.5 m")
        if not 5 <= args["max_voxels"] <= 500:
            raise ValueError("the voxel limit has to be between 5 and 500 million")
        return core.Options(
            mid=args["position"] == "MID",
            voxel=float(args["voxel"]),
            max_voxels=int(float(args["max_voxels"]) * 1e6),
            gap=max(float(args["gap"]), 0.0),
            leak_gap=max(float(args["leak_gap"]), 0.0),
            min_volume=max(float(args["min_volume"]), 0.1),
            min_width=max(float(args["min_width"]), 0.0),
            snap=max(float(args["snap"]), 0.001),
            simplify=bool(args["simplify"]),
            approximate=bool(args["approximate"]),
        )

    def run_ifc(self, model, data, args, ctx) -> bool:
        """Read the elements, find the rooms and build the surfaces."""
        options = self.options(args)
        ctx.progress(0.0, "elements")
        source = read_model(data)
        self._report_elements(source, ctx)
        if not source.elements:
            ctx.error("The file has no wall, slab, roof or other bounding element with geometry")
            return False
        result = core.reconstruct(source.elements, options, ctx.progress)
        self._report_rooms(data, result, options, ctx)
        self._report_exterior(data, source, result, ctx)
        if not result.surfaces:
            ctx.error("No room could be built: see the warnings (leaks, gaps, missing floor or roof)")
            return False
        ctx.progress(0.9, "building")
        faces = self._faces(model, data, source, result, args, ctx)
        report = build_faces(model, faces, ctx, north_axis=data.north_axis)
        s = core.summarize(result)
        ctx.info(
            f"{s['rooms'] - s['failed']} spaces from {s['rooms']} enclosed regions, {report.surfaces} surfaces "
            f"({s['pairs']} matched pairs), {report.sub_surfaces} sub surfaces"
        )
        return report.surfaces > 0

    # --- report --------------------------------------------------------------------------
    def _report_elements(self, source: Model, ctx):
        """What was used and what was left out."""
        kinds: dict = {}
        for e in source.elements:
            if e.planes:
                kinds[e.kind] = kinds.get(e.kind, 0) + 1
        ctx.info("Bounding elements: " + ", ".join(f"{n} {k}" for k, n in sorted(kinds.items())))
        if source.ignored:
            ctx.info("Ignored: " + ", ".join(f"{n} {k[3:]}" for k, n in sorted(source.ignored.items())))
        if source.proxies:
            ctx.info(f"Wall like proxies used as bounding elements: {_listed(source.proxies)}")
        if source.failed:
            ctx.warning(f"{len(source.failed)} elements without usable geometry: {_listed(source.failed)}")
        if source.unfilled:
            ctx.info(f"{source.unfilled} openings without window or door (also floor openings) are treated as closed")

    def _report_rooms(self, data, result: core.Result, options: core.Options, ctx):
        """Warnings and line sets for everything that is missing or doubtful."""
        for text in result.warnings:
            ctx.warning(text)
        if result.small or result.narrow:
            ctx.info(
                f"Cavities that are no rooms: {len(result.small)} below {options.min_volume:.1f} m3, "
                f"{len(result.narrow)} narrower than {options.min_width:.2f} m"
            )
        for region in result.eaten:
            ctx.warning(
                f"The gap tolerance of {options.gap:.2f} m fills a narrow room of {region.volume:.1f} m3 at "
                f"{core.point_text(region.centre)}: lower it"
            )
            ctx.line_sets.append(_cross("IFC closed room", region.centre))
        for k, leak in enumerate(result.leaks, 1):
            where = f"{leak.region.volume:.1f} m3 around {core.point_text(leak.region.centre)}"
            fix = "add a wall, floor or IfcVirtualElement there or raise the gap tolerance"
            if leak.kind == "outside":
                ctx.warning(
                    f"Leak {k}: {where} is open to the outside through a gap near {core.point_text(leak.gap)} "
                    f"and is missing from the model: {fix}"
                )
            else:
                ctx.warning(
                    f"Leak {k}: {where} is joined to a neighbour through an opening narrower than "
                    f"{options.leak_gap:.2f} m near {core.point_text(leak.gap)}; if these are two rooms, {fix}"
                )
            if len(leak.path) > 1:
                edges = [(i, i + 1) for i in range(len(leak.path) - 1)]
                ctx.line_sets.append({"name": f"IFC leak {k}", "points": leak.path, "edges": edges, "faces": []})
            ctx.line_sets.append(_cross(f"IFC leak {k} gap", leak.gap))
        for room in result.rooms:
            if room.status == "ok":
                continue
            text = f"Room at {core.point_text(room.region.centre)}: {'; '.join(room.notes)}"
            ctx.warning(text + (" - left out" if room.status == "failed" else " - check it"))
            ctx.line_sets.append(_cross(f"IFC {room.status} room {room.label}", room.region.centre))
        stats = result.stats
        ctx.info(
            f"Voxels {stats.get('voxel', 0):.3f} m ({stats.get('voxels', 0) / 1e6:.1f} million), "
            f"{stats.get('flood', 0)} enclosed regions, {stats.get('planes', 0)} planes"
        )
        if stats.get("boxed"):
            ctx.info(f"{stats['boxed']} detailed elements were replaced by their bounding box")
        if stats.get("verified") is not None:
            total = sum(r.status != "failed" for r in result.rooms)
            ctx.info(f"Cell detection confirms {stats['verified']} of {total} rooms as closed volumes")
        if not result.rooms:
            ctx.warning("No enclosed region: the building envelope is open (see the leaks) or has no floor or roof")

    def _report_exterior(self, data, source: Model, result: core.Result, ctx):
        """The elements at the outside air, and the walls whose IsExternal property says otherwise."""
        outside = core.exterior_keys(result)
        kinds: dict = {}
        for e in source.elements:
            if e.planes and e.key in outside:
                kinds.setdefault(e.kind, set()).add(e.key)
        if kinds:
            ctx.info("Exterior elements: " + ", ".join(f"{len(k)} {kind}" for kind, k in sorted(kinds.items())))
        claimed, missed = [], []
        for e in source.elements:
            if not e.planes or e.kind != "wall" or e.key not in result.exposure:
                continue
            element = data.file.by_id(e.key)
            if not element.is_a("IfcWall"):
                continue
            flag = property_external(data, element)
            if flag is True and e.key not in outside:
                claimed.append(data.element_names[e.key])
            elif flag is False and e.key in outside:
                missed.append(data.element_names[e.key])
        if claimed:
            ctx.warning(f"{len(claimed)} walls with IsExternal = True do not touch the outside air: {_listed(claimed)}")
        if missed:
            ctx.warning(f"{len(missed)} walls with IsExternal = False touch the outside air: {_listed(missed)}")

    # --- faces ---------------------------------------------------------------------------
    def _names(self, model, data, result, source) -> tuple[dict, dict]:
        """(room label -> space name, room label -> story name)."""
        rooms = [r for r in result.rooms if r.status != "failed"]
        floors = [r.floor_level for r in rooms]
        storeys = data.by_type("IfcBuildingStorey")
        if storeys:
            heights = [float(data.placement(s)[2, 3]) for s in storeys]
            levels = core.assign_storeys(floors, heights)
            stories = [data.storey_names[storeys[i].id()] for i in levels]
        else:
            levels = core.cluster_levels(floors)
            heights = list(levels)
            stories = [f"Story {i + 1}" for i in levels]
        order = sorted(
            range(len(rooms)),
            key=lambda i: (heights[levels[i]], *(round(float(rooms[i].region.centre[a]), 1) for a in (1, 0))),
        )
        taken = {s.nameString().lower() for s in model.getSpaces()}
        names, story_of, count = {}, {}, {}
        for i in order:
            story = stories[i]
            while True:
                count[story] = count.get(story, 0) + 1
                name = f"{story} Room {count[story]}"
                if name.lower() not in taken:
                    break
            names[rooms[i].label], story_of[rooms[i].label] = name, story
        return names, story_of

    def _ground(self, data, source, args):
        """``(x, y) -> ground height`` or None for no ground contact."""
        if args["ground"] == "NONE":
            return None
        if args["ground"] == "HEIGHT":
            level = float(args["ground_level"])
            return lambda x, y: level
        heights = [float(data.placement(s)[2, 3]) for s in data.by_type("IfcBuildingStorey")]
        level = min(heights, key=abs) if heights else 0.0
        if source.terrain is None:
            return lambda x, y: level

        def at(x, y):
            """Terrain height, the ground floor level where the terrain does not reach."""
            z = core.terrain_height(source.terrain, x, y)
            return level if z is None else z

        return at

    def _faces(self, model, data, source, result, args, ctx) -> list[Face]:
        """The surfaces and sub surfaces with their export properties."""
        names, stories = self._names(model, data, result, source)
        materials = Materials(data)
        ground_at = self._ground(data, source, args)
        surfaces = result.surfaces
        types, face_names, count = [], [], {}
        grounded = set()
        for i, s in enumerate(surfaces):
            nz = s.normal[2]
            kind = "RoofCeiling" if nz > 0.707 else "Floor" if nz < -0.707 else "Wall"
            types.append(kind)
            space = names[s.room]
            count[space, kind] = count.get((space, kind), 0) + 1
            suffix = " (approx)" if s.approximate else ""
            face_names.append(f"{space} {_TYPES[kind]} {count[space, kind]}{suffix}")
            if ground_at and s.side in ("exterior", "solid") and core.in_ground(s.polygon, ground_at):
                grounded.add(i)
        faces, elements = [], {}
        adiabatic = 0
        for i, s in enumerate(surfaces):
            extras = {
                "spaceName": names[s.room],
                "surfaceType": types[i],
                "buildingStoryName": stories[s.room],
            }
            if args["zones"]:
                extras["thermalZoneName"] = f"{names[s.room]} Zone"  # spaces and zones share one namespace
            if s.partner is not None:
                extras["outsideBoundaryCondition"] = "Surface"
                extras["outsideBoundaryConditionObjectName"] = face_names[s.partner]
            elif i in grounded:
                extras["outsideBoundaryCondition"] = "Ground"
            elif s.side == "exterior":
                extras["outsideBoundaryCondition"] = "Outdoors"
            else:
                extras["outsideBoundaryCondition"] = "Adiabatic"
                adiabatic += 1
            if s.element is None and s.partner is not None:
                extras.update(airWall=True, constructionName="Air Boundary")  # two rooms touch without an element
            if s.element is not None:
                element = elements.setdefault(s.element, data.file.by_id(s.element))
                if s.virtual:
                    if s.partner is not None:
                        extras.update(airWall=True, constructionName="Air Boundary")
                else:
                    name = materials.os_construction_name(element, s.normal)
                    if not name and s.partner is not None:
                        name = element.is_a()[3:]  # EnergyPlus needs a construction between two rooms
                    if name:
                        extras["constructionName"] = name
            faces.append(Face(face_names[i], s.polygon, extras, node_name=face_names[i]))
        if adiabatic:
            ctx.warning(
                f"{adiabatic} surfaces towards rooms that share no surface with them (or into solid) are Adiabatic"
            )
        faces += self._openings(data, source, result, args, ctx, materials, face_names, types, grounded)
        return faces

    def _openings(self, data, source, result, args, ctx, materials, face_names, types, grounded) -> list[Face]:
        """Windows, doors and curtain wall glazing."""
        subs, missed = core.place_openings(result, source.openings, grounded, args["interior_openings"])
        for reason, keys in sorted(missed.items()):
            names = [data.element_names[k] for k in keys]
            report = ctx.info if reason == "interior openings left out" else ctx.warning
            report(f"{len(keys)} windows / doors not placed, {reason}: {_listed(names)}")
        names, count = [], {}
        for sub in subs:
            base = data.element_names[sub.key]
            count[base] = count.get(base, 0) + 1
            names.append(base if count[base] == 1 else f"{base} {count[base]}")
        faces = []
        for i, sub in enumerate(subs):
            element = data.file.by_id(sub.key)
            surface = result.surfaces[sub.parent]
            if sub.kind == "door":
                kind = door_type(data, element)
            else:
                skylight = types[sub.parent] == "RoofCeiling" and surface.side == "exterior"
                kind = "Skylight" if skylight else "FixedWindow"
            construction = sub_surface_construction(materials, element, kind, surface.normal)
            extras = {"surfaceType": kind, "surfaceName": face_names[sub.parent], "subSurfaceName": names[i]}
            if construction:
                extras["constructionName"] = construction
            if sub.partner is not None:
                extras["outsideBoundaryConditionObjectName"] = names[sub.partner]
            faces.append(Face(names[i], sub.polygon, extras, node_name=names[i]))
        if args["curtain_windows"]:
            faces += self._curtain_windows(data, source, result, subs, face_names, types, grounded)
        return faces

    def _curtain_windows(self, data, source, result, subs, face_names, types, grounded) -> list[Face]:
        """A window covering every exterior wall of a curtain wall."""
        curtain = {e.key for e in source.elements if e.kind == "curtain"}
        used = {s.parent for s in subs}
        faces = []
        for i, s in enumerate(result.surfaces):
            if s.element not in curtain or s.side != "exterior" or types[i] != "Wall" or i in used or i in grounded:
                continue
            polygon = core.inset_within(s.polygon, s.polygon, core.SUB_MARGIN)
            if not core.G.polygon_is_valid(polygon, 1e-4):
                continue
            for k, part in enumerate(core.split_fenestration(polygon), 1):
                name = f"{face_names[i]} Glazing {k}"
                extras = {
                    "surfaceType": "FixedWindow",
                    "surfaceName": face_names[i],
                    "subSurfaceName": name,
                    "constructionName": glazing_name(None),
                }
                faces.append(Face(name, part, extras, node_name=name))
        return faces
