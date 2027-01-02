"""Windows and doors of an IFC file as sub surfaces on the base surfaces of the scene model.

Each IfcWindow / IfcDoor is outlined by the opening it fills (else by its own geometry), projected onto the nearest
parallel base surface on each side of the host and clipped to it. Sub surfaces on adjacent surfaces are mirrored and
linked, none overlaps an existing one (so running the script again adds nothing). The unclipped outlines can also be
added as loose geometry, to check the result or to project them by hand.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

import numpy as np

from ...core.geom import geometry as G
from ...core.geom import tools_geometry as TG
from ...core.scripts_core import ArgDef, register
from ...core.tools_core import LOOSE_COLLECTION, unique_name
from . import geom
from .layers import (
    GLAZED_TYPES,
    Materials,
    door_type,
    sub_surface_construction,
    u_value,
)
from .source import IfcData, IfcScript, clean_name

BORDER = 0.01  # m: sub surfaces are kept this far inside their base surface
PARALLEL = 0.94  # |cos| between the surface normal and the direction through the host
MIN_SIZE = 0.05  # m: narrower pieces are dropped
OVERLAP_AREA = 1e-4  # m2: more than this counts as overlapping
_FIXED_PANELS = (None, "FIXEDCASEMENT", "NOTDEFINED", "USERDEFINED", "OTHEROPERATION")


@dataclass
class Opening:
    """One hole to model.

    Attributes:
        element: The window, door or unfilled opening element.
        name: Sub surface name.
        verts: Vertices (world metres) of the geometry that outlines it.
        faces: Planar faces of the opening solid ([] when the element's own geometry is used).
        axes: Unit vectors that can be the direction through the host.
        reach: How far (m) from the geometry a base surface may be.
    """

    element: object
    name: str
    verts: np.ndarray
    faces: list
    axes: list
    reach: float


@dataclass
class Base:
    """A base surface of the model in building coordinates."""

    obj: object
    name: str
    points: list
    normal: np.ndarray
    transform: object


# --- IFC side --------------------------------------------------------------------------


def _list(value) -> list:
    """An inverse attribute as a list."""
    if value is None:
        return []
    return list(value) if isinstance(value, (list, tuple)) else [value]


def normal_directions(verts: np.ndarray, tris: np.ndarray) -> list:
    """[(area, unit normal)] of a mesh, parallel and opposite triangles added up, largest area first."""
    corners = verts[tris]
    cross = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    area = np.linalg.norm(cross, axis=1) / 2
    cross, area = cross[area > 1e-12], area[area > 1e-12]
    if not len(area):
        return []
    normals = cross / (2 * area[:, None])
    free = np.ones(len(area), dtype=bool)
    out = []
    for i in np.argsort(-area):
        if free[i]:
            same = free & (np.abs(normals @ normals[i]) > 0.985)
            free &= ~same
            out.append((float(area[same].sum()), normals[i]))
    return sorted(out, key=lambda x: -x[0])


def silhouette_area(verts: np.ndarray, axis) -> float:
    """Area of the convex outline of the vertices seen along `axis`."""
    u, v = TG.basis(tuple(axis))
    hull = convex_hull(np.column_stack((verts @ u, verts @ v)))
    return abs(TG.area2d(hull)) if len(hull) > 2 else 0.0


def through_axes(verts: np.ndarray, tris: np.ndarray, host: tuple | None = None) -> list:
    """The directions an opening of this shape can go through its host.

    These are the face normals along which the opening looks (nearly) largest: its width times height, not a reveal.
    When the main face direction of the host mesh is one of them, only that one is returned.
    """
    directions = [n for _a, n in normal_directions(verts, tris)[:8]]
    if not directions:
        return []
    seen = [silhouette_area(verts, n) for n in directions]
    axes = [n for n, a in zip(directions, seen) if a >= 0.7 * max(seen)]
    if host is not None and (main := normal_directions(*host)):
        agreeing = [n for n in axes if abs(float(n @ main[0][1])) > PARALLEL]
        if agreeing:
            return agreeing[:1]
    return axes


class _Reader:
    """Openings of a file, with the host geometry cached."""

    def __init__(self, data: IfcData):
        self.data = data
        self.materials = Materials(data)
        self._hosts: dict[int, tuple | None] = {}

    def mesh(self, element):
        """(vertices, triangles) of an element, None without usable geometry."""
        try:
            return geom.element_triangles(self.data, element)
        except ValueError:
            return None

    def host_of(self, opening):
        """The element an opening voids, None if unknown."""
        for rel in _list(getattr(opening, "VoidsElements", None)):
            return rel.RelatingBuildingElement
        return None

    def host_mesh(self, host):
        """The (cached) mesh of a host element, None without usable geometry."""
        if host.id() not in self._hosts:
            self._hosts[host.id()] = self.mesh(host)
        return self._hosts[host.id()]

    def read(self, element, opening) -> Opening | None:
        """The `Opening` of an element filling `opening` (both may be the same, unfilled, element)."""
        mesh, from_opening = (None if opening is None else self.mesh(opening)), True
        if mesh is None:
            mesh, from_opening = self.mesh(element), False
        if mesh is None:
            return None
        verts, tris = mesh
        host = None if opening is None else self.host_of(opening)
        host_mesh, thickness = None, 0.0
        if host is not None:
            host_mesh = self.host_mesh(host)
            thickness = self.materials.thickness(host)
        axes = through_axes(verts, tris, host_mesh)
        if not axes:
            return None
        faces = []
        if from_opening:
            if geom.signed_volume(verts, tris) < 0:
                tris = tris[:, ::-1]
            faces = G.faces_from_triangles([tuple(p) for p in verts.tolist()], tris.ravel().tolist())
        reach = max(0.15, min(thickness, 1.0)) if thickness else 0.5
        name = self.data.element_names.get(element.id()) or clean_name(element.Name) or f"Opening {element.id()}"
        return Opening(element, name, verts, faces, axes, reach)

    def unfilled(self) -> list:
        """IfcOpeningElements through a wall, slab or roof that nothing fills (recesses excluded)."""
        out = []
        for o in self.data.by_type("IfcOpeningElement"):
            host = self.host_of(o)
            if o.HasFillings or host is None:
                continue
            if not any(host.is_a(c) for c in ("IfcWall", "IfcSlab", "IfcRoof")):
                continue
            kind = getattr(o, "PredefinedType", None) or o.ObjectType or ""
            if "recess" in str(kind).lower():
                continue
            mesh = self.mesh(o)
            if mesh is None:
                continue
            thickness = self.materials.thickness(host)
            if thickness:  # a niche does not go through
                axes = through_axes(*mesh, self.host_mesh(host))
                if axes and np.ptp(mesh[0] @ axes[0]) < 0.9 * thickness:
                    continue
            out.append(o)
        return out


def operable(data: IfcData, window) -> bool:
    """Whether any IfcWindowPanelProperties of the window (or its type) describes an opening panel."""
    element_type = data.element_type(window)
    definitions: list = list(getattr(element_type, "HasPropertySets", None) or ())
    definitions += [
        getattr(rel, "RelatingPropertyDefinition", None) for rel in getattr(window, "IsDefinedBy", ()) or ()
    ]
    return any(
        d is not None and d.is_a("IfcWindowPanelProperties") and d.OperationType not in _FIXED_PANELS
        for d in definitions
    )


def sub_surface_type(data: IfcData, element, on_roof: bool, window_choice: str = "AUTO") -> str:
    """The OpenStudio sub surface type of an element."""
    element_type = data.element_type(element)
    objects = [o for o in (element, element_type) if o is not None]
    if element.is_a("IfcWindow"):
        kinds = {getattr(o, "PredefinedType", None) for o in objects}
        if on_roof or kinds & {"SKYLIGHT", "LIGHTDOME"}:
            return "Skylight"
        if window_choice != "AUTO":
            return window_choice
        return "OperableWindow" if operable(data, element) else "FixedWindow"
    if element.is_a("IfcDoor"):
        return door_type(data, element)
    return "Door"


# --- geometry --------------------------------------------------------------------------


def convex_hull(points) -> list:
    """Counter-clockwise convex hull of 2D points (monotone chain)."""
    pts = sorted({(round(float(x), 6), round(float(y), 6)) for x, y in points})
    if len(pts) < 3:
        return pts

    def half(seq):
        """One side of the hull, without its last point."""
        out = []
        for p in seq:
            while len(out) > 1 and (
                (out[-1][0] - out[-2][0]) * (p[1] - out[-2][1]) - (out[-1][1] - out[-2][1]) * (p[0] - out[-2][0])
                <= 1e-12
            ):
                out.pop()
            out.append(p)
        return out[:-1]

    return half(pts) + half(pts[::-1])


def intersect2d(a, b, tol: float = 1e-4) -> list:
    """The faces of the planar graph of two 2D polygons that lie inside both of them."""
    low_a, high_a = np.min(a, axis=0), np.max(a, axis=0)
    low_b, high_b = np.min(b, axis=0), np.max(b, axis=0)
    if np.any(high_a <= low_b) or np.any(high_b <= low_a):
        return []
    segments = [s for p in (a, b) for s in zip(p, p[1:] + p[:1])]
    verts, edges = TG.node_segments(segments, tol)
    largest = min(abs(TG.area2d(a)), abs(TG.area2d(b))) + tol
    out = []
    for face in TG.bounded_faces(verts, edges):
        if abs(TG.area2d(face)) > largest:
            continue  # the surrounding face of a loop nested in the other one (holes are not represented)
        inner = TG.interior_point(face)
        if TG.point_in_polygon_2d(inner, a) and TG.point_in_polygon_2d(inner, b):
            out.append(face)
    return out


def overlap_area(a, b) -> float:
    """Area shared by two 2D polygons."""
    return sum(abs(TG.area2d(f)) for f in intersect2d(a, b))


def clip(outline, surface) -> list | None:
    """The largest connected part of `outline` inside the coplanar `surface` (3D loops), None if there is none."""
    o, u, v, _n = geom.frame(surface)
    pieces = intersect2d(TG.to2d(outline, o, u, v), TG.to2d(surface, o, u, v))
    if not pieces:
        return None
    lifted = [[tuple(o[i] + x * u[i] + y * v[i] for i in range(3)) for x, y in p] for p in pieces]
    merged = geom.union_coplanar(lifted)
    found = merged[0] if merged is not None else max(lifted, key=G.polygon_area)
    found = G.simplify(found)
    return found if len(found) >= 3 else None


def outline_on(opening: Opening, base: Base) -> list | None:
    """The outline of an opening projected onto the plane of a base surface, wound like the surface."""
    n, o = base.normal, np.array(base.points[0])
    _o, u, v, _n = geom.frame(base.points)

    def flat(points):
        """Points projected onto the surface plane."""
        p = np.asarray(points, dtype=float)
        return [tuple(q) for q in (p - np.outer((p - o) @ n, n)).tolist()]

    hull2d = convex_hull(TG.to2d(flat(opening.verts), tuple(o), u, v))
    if len(hull2d) < 3:
        return None
    hull = [tuple(o[i] + x * u[i] + y * v[i] for i in range(3)) for x, y in hull2d]
    front = [flat(f) for f in opening.faces if np.dot(G.polygon_normal_unit(f), n) > 0.9]
    merged = geom.union_coplanar(front) if front else None
    if merged is not None and G.polygon_area(merged[0]) >= 0.8 * G.polygon_area(hull):
        return merged[0]
    return hull


def loose_outline(opening: Opening, base: Base | None) -> list | None:
    """The whole outline of an opening on the plane of `base`, without a surface on its own mid plane."""
    if base is None:
        n = np.asarray(opening.axes[0], dtype=float)
        centre = (opening.verts.min(axis=0) + opening.verts.max(axis=0)) / 2
        u, v = (np.array(a) for a in TG.basis(tuple(n)))
        base = Base(None, "", [tuple(p.tolist()) for p in (centre, centre + u, centre + u + v)], n, None)
    return outline_on(opening, base)


def quadrilateral(poly, normal) -> list:
    """A horizontal / vertical rectangle with the area of `poly`, centred in its bounding box.

    EnergyPlus accepts sub surfaces with three or four vertices only.
    """
    n = np.asarray(normal, dtype=float)
    h = np.cross((0.0, 0.0, 1.0), n)
    h = h / np.linalg.norm(h) if np.linalg.norm(h) > 1e-6 else np.array([1.0, 0.0, 0.0])
    w = np.cross(n, h)
    p = np.array(poly) - poly[0]
    a, b = p @ h, p @ w
    ca, cb = (a.min() + a.max()) / 2, (b.min() + b.max()) / 2
    box = np.ptp(a) * np.ptp(b)
    k = float(np.sqrt(G.polygon_area(poly) / box)) / 2 if box > 0 else 0.5
    da, db = np.ptp(a) * k, np.ptp(b) * k
    return [
        tuple((np.array(poly[0]) + (ca + i * da) * h + (cb + j * db) * w).tolist())
        for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))
    ]


def base_surfaces(model) -> list[Base]:
    """The base surfaces of the model's spaces, in building coordinates."""
    out = []
    for space in sorted(model.getSpaces(), key=lambda s: s.nameString()):
        tr = space.transformation()
        for s in sorted(space.surfaces(), key=lambda s: s.nameString()):
            points = [(p.x(), p.y(), p.z()) for p in tr * s.vertices()]
            n = np.array(G.polygon_normal_unit(points))
            if len(points) >= 3 and np.linalg.norm(n) > 0.5:
                out.append(Base(s, s.nameString(), points, n, tr))
    return out


class _Placer:
    """Puts openings onto the base surfaces of one model."""

    def __init__(self, model, min_area: float):
        self.model = model
        self.min_area = min_area
        self.bases = base_surfaces(model)
        self.by_handle = {str(b.obj.handle()): b for b in self.bases}
        self.normals = np.array([b.normal for b in self.bases]).reshape(-1, 3)
        self.offsets = np.array([b.normal @ b.points[0] for b in self.bases])
        self.low = np.array([np.min(b.points, axis=0) for b in self.bases]).reshape(-1, 3)
        self.high = np.array([np.max(b.points, axis=0) for b in self.bases]).reshape(-1, 3)
        self.subs: dict[str, list] = {}  # surface handle -> world polygons of its sub surfaces
        for key, b in self.by_handle.items():
            self.subs[key] = [
                [(p.x(), p.y(), p.z()) for p in b.transform * ss.vertices()] for ss in b.obj.subSurfaces()
            ]
        self.reshaped = 0
        self.trimmed = 0

    def candidates(self, opening: Opening) -> list[Base]:
        """Parallel surfaces within reach of the opening, nearest first."""
        if not self.bases:
            return []
        lo, hi = opening.verts.min(axis=0), opening.verts.max(axis=0)
        near = np.all((self.high >= lo - opening.reach) & (self.low <= hi + opening.reach), axis=1)
        near &= np.any(np.abs(self.normals @ np.array(opening.axes).T) > PARALLEL, axis=1)
        found = []
        centre = (lo + hi) / 2
        for k in np.nonzero(near)[0]:
            s = opening.verts @ self.normals[k] - self.offsets[k]
            if s.min() <= opening.reach and s.max() >= -opening.reach:
                found.append((abs(float(centre @ self.normals[k] - self.offsets[k])), int(k)))
        return [self.bases[k] for _d, k in sorted(found)]

    def usable(self, poly, base: Base) -> bool:
        """Whether a polygon is big enough and inside the surface."""
        if len(poly) < 3 or G.polygon_area(poly) < self.min_area:
            return False
        o, u, v, _n = geom.frame(base.points)
        flat = np.array(TG.to2d(poly, o, u, v))
        edges = np.roll(flat, -1, axis=0) - flat
        length = np.linalg.norm(edges, axis=1)
        width = min(np.ptp(flat @ np.array([-e[1], e[0]]) / ln) for e, ln in zip(edges, length) if ln > 1e-9)
        return width >= MIN_SIZE and all(G.point_in_polygon(p, base.points, base.normal, 1e-4) for p in poly)

    def polygon(self, opening: Opening, base: Base, partner: Base | None) -> list | None:
        """The sub surface polygon on `base` (also fitting its adjacent surface `partner`), None if none fits."""
        outline = outline_on(opening, base)
        poly = None if outline is None else clip(outline, base.points)
        targets = [base]
        if poly is not None and partner is not None:
            other = G.project_to_plane(poly, partner.points[0], tuple(partner.normal))
            other = clip(other[::-1], partner.points)
            poly = None if other is None else G.project_to_plane(other[::-1], base.points[0], tuple(base.normal))
            targets.append(partner)
        if poly is None:
            return None
        if len(poly) > 4:
            poly = quadrilateral(poly, base.normal)
            self.reshaped += 1
        for target in targets:
            moved = geom.inset_within(
                G.project_to_plane(poly, target.points[0], tuple(target.normal)), target.points, BORDER
            )
            poly = G.project_to_plane(moved, base.points[0], tuple(base.normal))
        if np.dot(G.polygon_normal_unit(poly), base.normal) < 0:
            poly = poly[::-1]
        for target in targets:
            placed = G.project_to_plane(poly, target.points[0], tuple(target.normal))
            if not self.usable(placed, target):
                return None
        if G.polygon_area(poly) >= 0.999 * G.polygon_area(base.points):
            return None
        return poly

    def clash(self, poly, base: Base) -> float:
        """The largest share of `poly` already covered by a sub surface of `base`."""
        o, u, v, _n = geom.frame(base.points)
        a = TG.to2d(poly, o, u, v)
        worst = 0.0
        for other in self.subs[str(base.obj.handle())]:
            shared = overlap_area(a, TG.to2d(other, o, u, v))
            if shared > OVERLAP_AREA:
                worst = max(worst, shared / abs(TG.area2d(a)))
        return worst

    def add(self, poly, base: Base, name: str):
        """Create the sub surface on `base`, None if OpenStudio refuses it."""
        import openstudio

        points = openstudio.Point3dVector([openstudio.Point3d(*p) for p in poly])
        try:
            ss = openstudio.model.SubSurface(base.transform.inverse() * points, self.model)
        except Exception:  # the bindings raise SystemError for a polygon without a plane
            return None
        ss.setName(name)
        if not ss.setSurface(base.obj):
            ss.remove()
            return None
        self.subs[str(base.obj.handle())].append(list(poly))
        return ss

    def place(self, opening: Opening) -> tuple[list, int, int]:
        """Where an opening goes.

        One surface (or adjacent pair) is taken per side of the host and per part of the opening: a farther surface
        covering the same part is ignored. A new outline overlapping a sub surface partly is trimmed if enough remains.

        Returns:
            (placements, number already there, number overlapping another sub surface); a placement is
            [(base, polygon)] with one entry, or two for adjacent surfaces.
        """
        placements, present, overlapping, done, covered = [], 0, 0, set(), []
        for base in self.candidates(opening):
            key = str(base.obj.handle())
            if key in done:
                continue
            adjacent = base.obj.adjacentSurface()
            partner = self.by_handle.get(str(adjacent.get().handle())) if adjacent.is_initialized() else None
            if partner is not None and partner.obj.handle() == base.obj.handle():
                partner = None
            poly = self.polygon(opening, base, partner)
            if poly is None:
                continue
            k = int(np.argmax([abs(float(base.normal @ a)) for a in opening.axes]))
            side = float(np.sign(base.normal @ opening.axes[k]))
            sides = {(k, side)} if partner is None else {(k, side), (k, -side)}
            u, v = TG.basis(tuple(opening.axes[k]))
            flat = TG.to2d(poly, (0.0, 0.0, 0.0), u, v)  # seen along the axis, to compare the surfaces of one side
            if any(s in sides and overlap_area(flat, other) > 0.2 * abs(TG.area2d(flat)) for s, other in covered):
                continue
            covered += [(s, flat) for s in sides]
            done.add(key)
            targets = [base]
            if partner is not None:
                done.add(str(partner.obj.handle()))
                targets.append(partner)
            if max(self.clash(self.on(poly, base, b), b) for b in targets) > 0.5:
                present += 1
                continue
            for target in targets:
                poly = None if poly is None else self.trim(poly, base, target)
            if poly is None:
                overlapping += 1
                continue
            placements.append([(b, self.on(poly, base, b)) for b in targets])
        return placements, present, overlapping

    @staticmethod
    def on(poly, base: Base, target: Base) -> list:
        """The polygon of `base` as it lies on `target` (mirrored on the adjacent surface)."""
        if target is base:
            return poly
        return G.project_to_plane(poly[::-1], target.points[0], tuple(target.normal))

    def trim(self, poly, base: Base, target: Base) -> list | None:
        """`poly` (on `base`) shortened until it overlaps no sub surface of `target`.

        Only rectangles are trimmed; None if that is not possible or less than half of it remains.
        """
        if not self.clash(self.on(poly, base, target), target):
            return poly
        n = base.normal
        h = np.cross((0.0, 0.0, 1.0), n)
        h = h / np.linalg.norm(h) if np.linalg.norm(h) > 1e-6 else np.array([1.0, 0.0, 0.0])
        axes = np.array([h, np.cross(n, h)])
        origin = np.array(base.points[0])

        def box(points):
            """[low, high] corners along the two in-plane axes."""
            q = (np.array(points) - origin) @ axes.T
            return np.array([q.min(axis=0), q.max(axis=0)])

        current = box(poly)
        size = np.prod(current[1] - current[0])
        if G.polygon_area(poly) < 0.99 * size:
            return None
        remaining = current
        for other in self.subs[str(target.obj.handle())]:
            b = box(other)
            if np.any(remaining[1] <= b[0] + 1e-6) or np.any(remaining[0] >= b[1] - 1e-6):
                continue
            cuts = []
            for axis in (0, 1):
                for end, value in ((1, b[0, axis] - BORDER), (0, b[1, axis] + BORDER)):
                    cut = remaining.copy()
                    cut[end, axis] = value
                    if cut[1, axis] - cut[0, axis] >= MIN_SIZE:
                        cuts.append(cut)
            if not cuts:
                return None
            remaining = max(cuts, key=lambda c: np.prod(c[1] - c[0]))
        if np.prod(remaining[1] - remaining[0]) < 0.5 * size:
            return None
        (a0, b0), (a1, b1) = remaining
        new = [
            tuple((origin + a * axes[0] + b * axes[1]).tolist()) for a, b in ((a0, b0), (a1, b0), (a1, b1), (a0, b1))
        ]
        new = G.project_to_plane(new, base.points[0], tuple(n))
        if np.dot(G.polygon_normal_unit(new), n) < 0:
            new = new[::-1]
        placed = self.on(new, base, target)
        if self.clash(placed, target) or not self.usable(placed, target):
            return None
        self.trimmed += 1
        return new


def _listed(names, limit: int = 5) -> str:
    """The first names, comma separated."""
    names = list(dict.fromkeys(names))
    return ", ".join(names[:limit]) + (f" and {len(names) - limit} more" if len(names) > limit else "")


@register
class WindowsAndDoors(IfcScript):
    """Sub surfaces from the IFC windows and doors."""

    name = "Windows and Doors"
    description = (
        "Add the IFC windows and doors as sub surfaces on the nearest parallel surfaces of the model, linked across "
        "adjacent surfaces. Existing sub surfaces are kept, nothing is added twice."
    )

    def own_args(self, model):
        """What to create and how."""
        return [
            ArgDef("windows", "Windows", "bool", True),
            ArgDef("doors", "Doors", "bool", True),
            ArgDef(
                "unfilled",
                "Unfilled Openings",
                "bool",
                False,
                description="Openings through walls and slabs without a window or door, as doors",
            ),
            ArgDef(
                "window_type",
                "Window Type",
                "choice",
                default="AUTO",
                choices=(("AUTO", "From IFC"), ("FixedWindow", "Fixed"), ("OperableWindow", "Operable")),
            ),
            ArgDef(
                "constructions",
                "U-value Constructions",
                "bool",
                True,
                description="Give glazed sub surfaces the construction 'Window U=...' of the IFC U-value",
            ),
            ArgDef("min_area", "Minimum Area (m2)", "float", 0.05),
            ArgDef(
                "loose",
                "Loose Geometry",
                "bool",
                True,
                description="Also add every outline to the Loose Geometry collection (never exported)",
            ),
        ]

    def run_ifc(self, model, data: IfcData, args, ctx):
        """Place every window and door on the model."""
        placer = _Placer(model, max(args["min_area"], 1e-4))
        if not placer.bases:
            ctx.error("The model has no surfaces: run the IFC 'Spaces' or 'Space Boundaries' script first")
            return False
        reader = _Reader(data)
        items = []
        for wanted, ifc_class in ((args["windows"], "IfcWindow"), (args["doors"], "IfcDoor")):
            if wanted:
                for element in sorted(data.by_type(ifc_class), key=lambda e: e.id()):
                    fills = _list(getattr(element, "FillsVoids", None))
                    items.append((element, fills[0].RelatingOpeningElement if fills else None))
        if args["unfilled"]:
            items += [(o, o) for o in reader.unfilled()]
        if not items:
            ctx.not_applicable("The IFC file has no windows or doors")
            return True
        created, present, missing, unreadable, overlapping, refused, no_u, ground = Counter(), 0, [], [], [], [], [], []
        loose_names: set[str] = set()
        for count, (element, hole) in enumerate(items):
            ctx.progress(count / len(items), "Windows and doors")
            opening = reader.read(element, hole)
            if opening is None:
                unreadable.append(element.Name or f"#{element.id()}")
                continue
            if args["loose"]:
                outline = loose_outline(opening, next(iter(placer.candidates(opening)), None))
                if outline is not None:
                    # suffixed: the sub surface object keeps the plain name
                    name = unique_name(f"{opening.name} Loose", loose_names)
                    loose_names.add(name)
                    ctx.line_sets.append(
                        {
                            "name": name,
                            "collection": LOOSE_COLLECTION,
                            "points": outline,
                            "faces": [list(range(len(outline)))],
                        }
                    )
            placements, there, clashes = placer.place(opening)
            present += there
            if clashes:
                overlapping.append(opening.name)
            elif not placements and not there:
                missing.append(opening.name)
            for sides in placements:
                on_roof = any(b.obj.surfaceType() == "RoofCeiling" and abs(b.normal[2]) > 0.17 for b, _p in sides)
                kind = sub_surface_type(data, element, on_roof, args["window_type"])
                made = []
                for target, shape in sides:
                    ss = placer.add(shape, target, opening.name)
                    if ss is None or not ss.setSubSurfaceType(kind):
                        refused.append(opening.name)
                        continue
                    made.append(ss)
                    created[kind] += 1
                    if target.obj.outsideBoundaryCondition().startswith(("Ground", "Foundation")):
                        ground.append(opening.name)
                    if args["constructions"]:
                        if kind in GLAZED_TYPES and u_value(data, element) is None:
                            no_u.append(opening.name)
                        name = sub_surface_construction(reader.materials, element, kind, target.normal)
                        self.apply_construction(model, ss, name)
                if len(made) == 2 and not made[0].setAdjacentSubSurface(made[1]):
                    ctx.warning(f"'{opening.name}': could not link the sub surfaces of the adjacent surfaces")
        total = sum(created.values())
        ctx.info(
            f"{total} sub surface(s) created"
            + (f" ({', '.join(f'{n} {k}' for k, n in sorted(created.items()))})" if total else "")
        )
        if loose_names:
            ctx.info(f"{len(loose_names)} outline(s) for the collection '{LOOSE_COLLECTION}'")
        if present:
            ctx.info(f"{present} placement(s) skipped: a sub surface is already there")
        if placer.trimmed:
            ctx.info(f"{placer.trimmed} outline(s) trimmed so that they do not overlap another sub surface")
        if placer.reshaped:
            ctx.info(f"{placer.reshaped} outline(s) with more than 4 vertices replaced by rectangles of equal area")
        for names, text in (
            (missing, "no parallel surface at the opening"),
            (unreadable, "no usable geometry"),
            (overlapping, "overlaps another sub surface, skipped"),
            (refused, "rejected by OpenStudio"),
            (ground, "placed on a surface in ground contact (EnergyPlus will reject it)"),
            (no_u, "no U-value, construction 'Window' used"),
        ):
            if names:
                ctx.warning(f"{len(set(names))} element(s) {text}: {_listed(names)}")
        return True

    @staticmethod
    def apply_construction(model, sub_surface, name: str):
        """Assign the construction `name`, creating an empty placeholder when the model has none."""
        import openstudio

        found = model.getConstructionByName(name)
        if found.is_initialized():
            construction = found.get()
        else:
            construction = openstudio.model.Construction(model)
            construction.setName(name)
        sub_surface.setConstruction(construction)
