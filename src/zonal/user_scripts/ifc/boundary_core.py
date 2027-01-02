"""Processing of IFC space boundaries into OpenStudio-ready surfaces, on plain dataclasses and numpy.

Port of BIMxBEM's `boundaries.py` / the post processing of `ifc_importer.py` (LGPL-3.0,
https://github.com/CyrilWaechter/BIMxBEM). No ifcopenshell, openstudio or bpy: `boundaries.py` reads the IFC file into
`Space`, `Element`, `Boundary` and `Ground` objects, `process` returns `OutSurface`s.

Conventions: metres, Z up, world coordinates; vertex loops are (n, 3) arrays without a repeated closing point. After
`fit_to_spaces` every boundary loop is counter-clockwise about its normal, which points out of its space.

Steps of `process` (BIMxBEM function in brackets):
    1.  drop degenerate boundaries [`IsTooSmall`]
    2.  normal and translation onto the closest space face [`set_face_to_boundary_info`], repeated boundaries removed
    3.  parent / corresponding links of the file [`associate_parent_and_corresponding`]
    4.  corresponding boundaries guessed by area and position [`associate_corresponding_boundaries`]
    5.  hosts through the voided element, invalid hosted boundaries and their holes removed
        [`associate_inner_boundaries`, `remove_invalid_inner_wire`]
    6.  geometric host search, fake hosts [`ensure_hosted_element_are`, `create_fake_host`]
    7.  merge of over split coplanar boundaries [`merge_over_splitted_boundaries`]
    8.  second matching pass, pairs across a void (suspended ceiling / raised floor under the slab), thin virtual
        parasites removed; the rest is adiabatic with another space behind it, else reclassified external
    9.  curtain walls become a wall with a full size window [`handle_curtain_walls`]
    10. hosted boundaries made coplanar, notched hosts completed [`ensure_hosted_are_coplanar`], overlaps cut
    11. surface types [`set_leso_type`] and external earth [`ensure_external_earth_is_set`]
    12. closest edges [`find_closest_edges`], offset to the wanted position [`create_sia_ext_boundaries`,
        `create_sia_int_boundaries`], edges rejoined [`rejoin_boundaries`]
    13. paired surfaces mirrored, holes and openings cut out, sub surfaces fitted into their base surface
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np

from ...core.geom import tools_geometry as TG
from . import geom

POSITIONS = (
    ("INSIDE", "Inside face"),
    ("MID", "Mid"),
    ("CORE", "Core centre"),
    ("OUTSIDE", "Outside face"),
)
SLAB_POSITIONS = (("TOP", "Top face"), *POSITIONS)

MIN_AREA = 1e-4  # m2: smaller boundaries are ignored
DUPLICATE_MOVE = 0.05  # m: only boundaries moved further than this can repeat others
DUPLICATE_DEPTH = 0.15  # m: depth range in which they are compared
PARALLEL = 0.999  # |cos| above which two planes count as parallel (about 2.5 degrees)
COPLANAR = 2e-3  # m: plane distance of surfaces that may be merged
THIN = 0.1  # m: an unmatched internal virtual boundary narrower than this is a parasite
MAX_TRANSLATION = 1.0  # m: a boundary further from every parallel space face is left where it is
HOST_TOL = 0.05  # m: slack of the "too far from its host" and "touches its host" tests
EDGE_GAP = 1.0  # m: largest gap between an edge and the neighbour it is rejoined with
STEP = 0.05  # m: parallel neighbours further apart in depth are not joined with each other
JOIN_COS = 0.96  # an edge may turn by about 16 degrees while being rejoined [`is_valid_join`]
JOIN_REACH = 5.0  # m: a rejoined corner further than this from the original one is rejected
MAX_EXACT = 6  # convex sub surfaces with more corners are replaced by a rectangle of the same area
INSET = 0.01  # m: distance of sub surfaces from the border of their base surface
PAIR_PLANE = 0.02  # m: paired surfaces closer than this (and with vertices within `PAIR_VERTEX`) are mirrored
PAIR_VERTEX = 0.05
COINCIDE_REACH = 0.25  # m: paired positions further apart than this (or the thickness) are not merged
VOID_GAP = 1.5  # m: largest distance of two boundaries paired across a void (plenum of a suspended ceiling)
VOID_SHARE = 0.8  # share of both boundaries their overlap must cover to be paired across a void

_HOSTED_KINDS = ("window", "door", "opening")
_INSULATING = ("insul", "isol", "dämm", "daemm", "wool", "eps", "xps", "air", "cavity", "vent", "gap", "luft")


# --- data ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class LayerInfo:
    """One material layer of an element, in the order of the file."""

    thickness: float
    name: str = ""
    category: str = ""
    priority: int = -1
    ventilated: bool = False


@dataclass(eq=False)
class Element:
    """A building element bounding spaces.

    Attributes:
        key: Entity id.
        kind: "wall", "curtain", "slab", "roof", "window", "door", "opening", "virtual" or "other".
        thickness: Metres, 0 if unknown.
        layers: Material layers in file order.
        direction: World unit vector along which the layers follow each other, None if unknown.
        hosts: Keys of the elements this one (a filling or an opening) sits in.
        fills: Whether it fills an opening.
        u_value: Thermal transmittance (W/m2K) if the file gives one.
    """

    key: int
    kind: str = "other"
    name: str = ""
    thickness: float = 0.0
    layers: tuple = ()
    direction: np.ndarray | None = None
    hosts: frozenset = frozenset()
    fills: bool = False
    u_value: float | None = None


@dataclass(eq=False)
class Space:
    """A space: its name, story and the planar faces of its solid (normals pointing out)."""

    key: int
    name: str
    faces: list = field(default_factory=list)
    story: str = ""


@dataclass(eq=False)
class Boundary:
    """One face of a space boundary (curved connection surfaces give several with the same `id`).

    The first group of attributes comes from the file, the rest is filled by `process`.
    """

    id: int
    space: Space
    outer: np.ndarray
    inner: list = field(default_factory=list)
    element: Element | None = None
    external: str = "EXTERNAL"
    virtual: bool = False
    parent_id: int | None = None
    corresponding_id: int | None = None
    piece: int = 0
    # --- processing state
    normal: np.ndarray = None  # set by `process` before anything reads it
    parent: Boundary | None = None
    children: list = field(default_factory=list)
    partner: Boundary | None = None
    hosted: bool = False
    cuts: list = field(default_factory=list)  # loops of openings cut out of this surface
    offset_element: Element | None = None  # element whose thickness positions the surface, if not `element`
    moved: float = 0.0  # how far the boundary was moved onto its space face
    embedded: bool = False  # lies within a larger surface of its space: keeps its outline
    underground: bool = False
    reclassified: bool = False  # internal in the file, treated as external for lack of a counterpart
    void: bool = False  # paired across a void with a boundary of another element (see `match_across_voids`)
    inside: Boundary | None = None  # ParentBoundary of the file of a boundary that is not a sub surface
    fake: str = ""  # "host" or "window"
    surface_type: str = ""
    sources: list = field(default_factory=list)

    @property
    def kind(self) -> str:
        """Kind of the element, "virtual" or "" without one."""
        if self.element is not None:
            return self.element.kind
        return "virtual" if self.virtual else ""

    @property
    def area(self) -> float:
        """Area of the outer loop."""
        return area(self.outer)


@dataclass
class Ground:
    """The ground: terrain triangles (n, 3, 3) from the site geometry and / or a horizontal level."""

    triangles: np.ndarray | None = None
    level: float = 0.0


@dataclass
class Options:
    """Choices of a run.

    Attributes:
        exterior: Position of surfaces without a partner space: a key of `POSITIONS`.
        interior: Position of surfaces between spaces.
        slabs: Position of floors and ceilings between spaces: a key of `SLAB_POSITIONS`, None = `interior`.
        merge: Merge over split coplanar boundaries.
        earth: Detect boundaries against the ground.
    """

    exterior: str = "INSIDE"
    interior: str = "INSIDE"
    merge: bool = True
    earth: bool = True
    slabs: str | None = None


@dataclass(eq=False)
class OutSurface:
    """One resulting (sub) surface.

    Attributes:
        name: Unique name.
        space: Its `Space`.
        type: OpenStudio surface or sub surface type.
        polygon: Vertex loop, counter-clockwise seen from outside the space.
        boundary: The `Boundary` it comes from.
        condition: "Outdoors", "Ground", "Surface" or "Adiabatic" (base surfaces only).
        other: Name of the adjacent (sub) surface.
        parent: Name of the base surface of a sub surface.
        air_wall: Virtual surface between two spaces.
    """

    name: str
    space: Space
    type: str
    polygon: list
    boundary: Boundary
    condition: str = ""
    other: str = ""
    parent: str = ""
    air_wall: bool = False

    @property
    def element(self) -> Element | None:
        """The building element."""
        return self.boundary.element


class Log:
    """Collects per boundary messages by category, so a large file gives a short report."""

    def __init__(self):
        """Start empty."""
        self.entries: dict[tuple[str, str], list] = {}

    def add(self, text: str, item=None, level: str = "WARNING"):
        """Record `item` (an id) under the message `text`."""
        found = self.entries.setdefault((level, text), [])
        if item is not None:
            found.append(item)

    def note(self, text: str, item=None):
        """Record an information entry."""
        self.add(text, item, "INFO")

    def count(self, fragment: str) -> int:
        """Number of items recorded under messages containing `fragment`."""
        return sum(max(1, len(v)) for (_l, t), v in self.entries.items() if fragment in t)

    def messages(self, shown: int = 8):
        """(level, line) per category, with the count and the first ids."""
        for (level, text), items in self.entries.items():
            if not items:
                yield level, text
                continue
            ids = list(dict.fromkeys(items))
            names = ", ".join(f"#{i}" for i in ids[:shown]) + (", ..." if len(ids) > shown else "")
            yield level, f"{len(items)} x {text}: {names}"


# --- vector and polygon helpers -----------------------------------------------------------------


def loop(points) -> np.ndarray:
    """Points as a float (n, 3) array."""
    return np.asarray(points, dtype=float).reshape(-1, 3)


def newell(p: np.ndarray) -> np.ndarray:
    """Newell normal (length = twice the area)."""
    q = np.roll(p, -1, axis=0)
    c = p.mean(axis=0)
    return np.cross(p - c, q - c).sum(axis=0)


def area(p) -> float:
    """Area of a planar polygon."""
    return 0.5 * float(np.linalg.norm(newell(loop(p))))


def unit_normal(p) -> np.ndarray:
    """Unit normal of a polygon, zero if degenerate."""
    n = newell(loop(p))
    length = np.linalg.norm(n)
    return n / length if length > 1e-12 else np.zeros(3)


def centroid(p) -> np.ndarray:
    """Area weighted centroid."""
    p = loop(p)
    n = newell(p)
    c = p.mean(axis=0)
    a, b = p - c, np.roll(p, -1, axis=0) - c
    w = np.cross(a, b) @ n
    if abs(w.sum()) < 1e-18:
        return c
    return c + ((a + b) * w[:, None]).sum(axis=0) / (3 * w.sum())


def simplify(p, tol: float = 1e-4) -> np.ndarray:
    """Without coincident and collinear vertices."""
    pts = [np.asarray(x, dtype=float) for x in p]
    changed = True
    while changed and len(pts) > 3:
        changed = False
        for i in range(len(pts)):
            a, b, c = pts[i - 1], pts[i], pts[(i + 1) % len(pts)]
            ac = c - a
            length = np.linalg.norm(ac)
            d = np.linalg.norm(b - a) if length <= tol else np.linalg.norm(np.cross(b - a, ac)) / length
            if d <= tol:
                del pts[i]
                changed = True
                break
    return loop(pts)


class Frame:
    """A 2D coordinate system in a plane."""

    def __init__(self, normal, origin):
        """Axes u, v with u x v = normal."""
        self.n = np.asarray(normal, dtype=float)
        self.o = np.asarray(origin, dtype=float)
        u, v = TG.basis(tuple(self.n.tolist()))
        self.axes = np.array([u, v])

    def to2d(self, points) -> np.ndarray:
        """Plane coordinates (k, 2) of 3D points."""
        return (loop(points) - self.o) @ self.axes.T

    def to3d(self, points) -> np.ndarray:
        """3D points in the plane from plane coordinates."""
        return self.o + np.asarray(points, dtype=float).reshape(-1, 2) @ self.axes

    def project(self, points) -> np.ndarray:
        """Orthogonal projection onto the plane."""
        p = loop(points)
        return p - np.outer((p - self.o) @ self.n, self.n)


def frame_of(b: Boundary) -> Frame:
    """The frame of a boundary's plane."""
    return Frame(b.normal, centroid(b.outer))


def _tuples(a) -> list[tuple]:
    """An array as a list of float tuples (for the pure Python helpers)."""
    return [tuple(float(c) for c in p) for p in a]


def area2d(p: np.ndarray) -> float:
    """Signed area of a 2D polygon."""
    q = np.roll(p, -1, axis=0)
    return 0.5 * float((p[:, 0] * q[:, 1] - p[:, 1] * q[:, 0]).sum())


def inside2d(points: np.ndarray, poly: np.ndarray) -> np.ndarray:
    """Even-odd test of many 2D points against one polygon."""
    x, y = points[:, 0][:, None], points[:, 1][:, None]
    a, b = poly, np.roll(poly, -1, axis=0)
    crosses = (a[:, 1] > y) != (b[:, 1] > y)
    dy = np.where(b[:, 1] == a[:, 1], 1.0, b[:, 1] - a[:, 1])
    left = x < a[:, 0] + (y - a[:, 1]) / dy * (b[:, 0] - a[:, 0])
    return (crosses & left).sum(axis=1) % 2 == 1


def segment_distance(points: np.ndarray, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Distances (points, segments) of points to the segments a[i]-b[i]; 2D or 3D."""
    ab = b - a
    l2 = np.maximum((ab * ab).sum(axis=1), 1e-30)
    ap = points[:, None, :] - a[None, :, :]
    t = np.clip((ap * ab[None, :, :]).sum(axis=2) / l2, 0.0, 1.0)
    return np.linalg.norm(ap - t[:, :, None] * ab[None, :, :], axis=2)


def border_distance(points: np.ndarray, poly: np.ndarray) -> np.ndarray:
    """Distance of each point to the outline of a polygon."""
    return segment_distance(points, poly, np.roll(poly, -1, axis=0)).min(axis=1)


def _edges_cross(p: np.ndarray, q: np.ndarray, eps: float = 1e-9) -> bool:
    """Whether any edge of one 2D polygon properly crosses an edge of the other."""
    a, b = p[:, None, :], np.roll(p, -1, axis=0)[:, None, :]
    c, d = q[None, :, :], np.roll(q, -1, axis=0)[None, :, :]

    def side(o, e, x):
        """Cross product of (e - o) and (x - o)."""
        return (e[..., 0] - o[..., 0]) * (x[..., 1] - o[..., 1]) - (e[..., 1] - o[..., 1]) * (x[..., 0] - o[..., 0])

    return bool(((side(a, b, c) * side(a, b, d) < -eps) & (side(c, d, a) * side(c, d, b) < -eps)).any())


def distance2d(p: np.ndarray, q: np.ndarray) -> float:
    """Distance between two 2D polygons (0 when they overlap)."""
    if inside2d(p, q).any() or inside2d(q, p).any() or _edges_cross(p, q):
        return 0.0
    return float(min(border_distance(p, q).min(), border_distance(q, p).min()))


def point_polygon_distance(points: np.ndarray, poly: np.ndarray, normal: np.ndarray) -> np.ndarray:
    """Distance of 3D points to a planar polygon (area included)."""
    f = Frame(normal, poly[0])
    p2, q2 = f.to2d(points), f.to2d(poly)
    h = (points - f.o) @ f.n
    d = np.where(inside2d(p2, q2), 0.0, border_distance(p2, q2))
    return np.hypot(h, d)


def minimum_width(p, normal) -> float:
    """Smallest extent of a planar polygon over the directions perpendicular to its edges."""
    q = Frame(normal, p[0]).to2d(p)
    d = np.roll(q, -1, axis=0) - q
    length = np.linalg.norm(d, axis=1)
    d = d[length > 1e-9] / length[length > 1e-9][:, None]
    if not len(d):
        return 0.0
    across = np.stack((-d[:, 1], d[:, 0]), axis=1) @ q.T
    return float(np.ptp(across, axis=1).min())


def hausdorff(a: np.ndarray, b: np.ndarray) -> float:
    """Largest distance of a vertex of one polygon from the outline of the other."""
    return float(
        max(
            segment_distance(a, b, np.roll(b, -1, axis=0)).min(axis=1).max(),
            segment_distance(b, a, np.roll(a, -1, axis=0)).min(axis=1).max(),
        )
    )


def is_simple(p: np.ndarray) -> bool:
    """Whether a 2D polygon does not cross itself."""
    return len(p) >= 3 and not _edges_cross(p, p, 1e-10)


def split_polygon(outer: np.ndarray, cuts: list, normal: np.ndarray) -> list[np.ndarray]:
    """`outer` minus the `cuts` (coplanar loops) as polygons without holes.

    A cut strictly inside is connected to the surrounding outline by two horizontal slits, so the remainder falls into
    simple pieces.
    """
    f = Frame(normal, outer[0])
    base = _tuples(f.to2d(outer))
    holes = [_tuples(f.to2d(c)) for c in cuts]
    loops = [base, *holes]
    segments = [s for p in loops for s in zip(p, p[1:] + p[:1])]
    for k, hole in enumerate(holes, 1):
        others = [s for j, p in enumerate(loops) if j != k for s in zip(p, p[1:] + p[:1])]
        for point, sign in ((min(hole), -1), (max(hole), 1)):
            if not TG.point_in_polygon_2d(point, base):
                continue
            hits = []
            for c, d in others:
                if (c[1] - point[1]) * (d[1] - point[1]) <= 0 and c[1] != d[1]:
                    x = c[0] + (point[1] - c[1]) / (d[1] - c[1]) * (d[0] - c[0])
                    if (x - point[0]) * sign >= -1e-9:
                        hits.append(x)
            if hits:
                x = min(hits) if sign > 0 else max(hits)
                if abs(x - point[0]) > 1e-6:
                    segments.append((point, (x, point[1])))
    verts, edges = TG.node_segments(segments, 1e-4)
    pieces = []
    for face in TG.bounded_faces(verts, edges):
        if TG.area2d(face) < MIN_AREA:
            continue
        inner = TG.interior_point(face)
        if not TG.point_in_polygon_2d(inner, base) or any(TG.point_in_polygon_2d(inner, h) for h in holes):
            continue
        piece = simplify(f.to3d(face))
        if len(piece) >= 3 and area(piece) > MIN_AREA:
            pieces.append(piece)
    return pieces


def convex_parts(poly: np.ndarray, normal: np.ndarray, rect_tol: float = 0.02) -> list[np.ndarray]:
    """A polygon as parts with at most 4 vertices (EnergyPlus limit of sub surfaces).

    A nearly rectangular outline becomes its bounding rectangle and a convex one with more than `MAX_EXACT` corners
    (round windows) a rectangle of the same area; anything else is ear clipped and neighbouring triangles are merged
    into convex quadrilaterals. With `rect_tol` below zero no outline is replaced by a rectangle.
    """
    if len(poly) <= 4:
        return [poly]
    f = Frame(normal, poly[0])
    q = f.to2d(poly)
    total = abs(area2d(q))
    edges = np.roll(q, -1, axis=0) - q
    after = np.roll(edges, -1, axis=0)
    convex = bool((edges[:, 0] * after[:, 1] - edges[:, 1] * after[:, 0] >= -1e-9).all())
    boxes = []  # (box area, lower corner, upper corner, axes) for every edge direction
    for a, b in zip(q, np.roll(q, -1, axis=0)):
        d = b - a
        if np.linalg.norm(d) < 1e-9:
            continue
        d = d / np.linalg.norm(d)
        axes = np.array([d, [-d[1], d[0]]])
        r = q @ axes.T
        lo, hi = r.min(axis=0), r.max(axis=0)
        box = float(np.prod(hi - lo))
        if box > 0:
            boxes.append((box, lo, hi, axes))
    if boxes and rect_tol >= 0:
        box, lo, hi, axes = min(boxes, key=lambda x: x[0])
        exact = total / box > 1 - rect_tol
        if exact or (convex and len(q) > MAX_EXACT):
            corners = np.array([[lo[0], lo[1]], [hi[0], lo[1]], [hi[0], hi[1]], [lo[0], hi[1]]])
            if not exact:  # same area around the same centre
                middle = (axes @ f.to2d([centroid(poly)])[0]).reshape(1, 2)
                corners = middle + (corners - (lo + hi) / 2) * math.sqrt(total / box)
            return [f.to3d(corners @ axes)]

    def cross(a, b, c):
        """Twice the signed area of the triangle."""
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    ids = list(range(len(q)))
    parts: list[list[int]] = []
    while len(ids) > 3:
        for k in range(len(ids)):
            i, j, m = ids[k - 1], ids[k], ids[(k + 1) % len(ids)]
            if cross(q[i], q[j], q[m]) <= 1e-12:
                continue
            if any(
                min(cross(q[i], q[j], q[x]), cross(q[j], q[m], q[x]), cross(q[m], q[i], q[x])) >= -1e-12
                for x in ids
                if x not in (i, j, m)
            ):
                continue
            parts.append([i, j, m])
            ids.remove(j)
            break
        else:
            break
    parts.append(ids[:3])
    merged: list[list[int]] = []
    for tri in parts:
        for n, other in enumerate(merged):
            if len(other) != 3:
                continue
            shared = set(tri) & set(other)
            if len(shared) != 2:
                continue
            extra = next(x for x in tri if x not in shared)
            for k in range(3):
                if {other[k], other[(k + 1) % 3]} == shared:
                    quad = [*other[: k + 1], extra, *other[k + 1 :]]
                    if all(cross(q[quad[i - 2]], q[quad[i - 1]], q[quad[i]]) > 1e-9 for i in range(4)):
                        merged[n] = quad
                        break
            if len(merged[n]) == 4:
                break
        else:
            merged.append(tri)
    return [poly[p] for p in merged if area(poly[p]) > MIN_AREA]


# --- step 2: space faces ------------------------------------------------------------------------


def point_in_solid(point: np.ndarray, faces: list) -> bool:
    """Whether a point is inside the solid bounded by planar faces (ray casting along a skew direction)."""
    ray = np.array([0.5773, 0.5127, 0.6361])
    ray /= np.linalg.norm(ray)
    hits = 0
    for face in faces:
        n = unit_normal(face)
        den = float(n @ ray)
        if abs(den) < 1e-9:
            continue
        t = float((face[0] - point) @ n) / den
        if t <= 0:
            continue
        f = Frame(n, face[0])
        if inside2d(f.to2d([point + t * ray]), f.to2d(face))[0]:
            hits += 1
    return hits % 2 == 1


def fit_to_spaces(boundaries: list[Boundary], log: Log):
    """Give every boundary its outward normal and move it onto the closest parallel face of its space.

    Some tools (Revit) place boundaries away from the space solid. Without a parallel face the normal is oriented
    away from the inside of the solid.
    """
    cache: dict[int, list] = {}
    for b in boundaries:
        if b.space.key not in cache:
            faces = [loop(f) for f in b.space.faces]
            cache[b.space.key] = [(f, unit_normal(f), centroid(f)) for f in faces]
        faces = cache[b.space.key]
        n = unit_normal(b.outer)
        c = centroid(b.outer)
        best = None
        if faces:
            normals = np.array([f[1] for f in faces])
            parallel = np.nonzero(np.abs(normals @ n) > PARALLEL)[0]
            heights = [abs(float((faces[i][2] - c) @ faces[i][1])) for i in parallel]
            frame = Frame(n, c)
            own = frame.to2d(b.outer)
            for h, i in sorted(zip(heights, parallel.tolist())):
                if best is not None and h >= best[0]:
                    break
                d = math.hypot(h, distance2d(own, frame.to2d(faces[i][0])))
                if best is None or d < best[0]:
                    best = (d, i)
        shift = np.zeros(3)
        if best is not None:
            _face, fn, fc = faces[best[1]]
            outward = n if fn @ n > 0 else -n
            h = float((fc - c) @ fn)
            reach = max(MAX_TRANSLATION, (b.element.thickness if b.element else 0.0) + HOST_TOL)
            if abs(h) <= reach and best[0] <= reach + abs(h):
                shift = h * fn
                if abs(h) > 1e-3:
                    log.note("boundary moved onto its space face", b.id)
            else:
                log.add("no space face near the boundary, left where the file puts it", b.id)
        else:
            outward = n
            if faces:
                solid = [f[0] for f in faces]
                if point_in_solid(c + 0.02 * n, solid) and not point_in_solid(c - 0.02 * n, solid):
                    outward = -n
                log.note("no parallel space face, normal taken from the space solid", b.id)
            else:
                log.add("space without solid geometry, boundary normal taken from the file", b.id)
        if outward @ n < 0:
            b.outer = b.outer[::-1]
        b.normal = np.asarray(outward, dtype=float)
        b.moved = float(np.linalg.norm(shift))
        b.outer = b.outer + shift
        b.inner = [h[::-1] + shift if unit_normal(h) @ b.normal < 0 else h + shift for h in b.inner]


def _overlap(frame: Frame, own: np.ndarray, other: Boundary, facing: bool = False) -> float:
    """Area shared by a polygon given in `frame` coordinates and the projection of another boundary.

    `facing`: the other boundary looks the opposite way (its projection is reversed to stay counter-clockwise).
    """
    theirs = frame.to2d(other.outer)
    found = TG.boolean_split_2d(_tuples(own), _tuples(theirs[::-1] if facing else theirs), 1e-4)
    return sum(TG.area2d(p) for p in found[0]) if found else 0.0


def remove_repeated(boundaries: list[Boundary], log: Log):
    """Drop boundaries listed twice: the same space, element and outline, or a whole next to its parts."""
    seen: dict[tuple, list[Boundary]] = {}
    referenced = {b.corresponding_id for b in boundaries} | {b.parent_id for b in boundaries}

    def preference(b):
        """The copy kept: the one lying best, then a linked one, then an external one (it may touch the ground)."""
        linked = b.corresponding_id is not None or b.parent_id is not None or b.id in referenced
        return round(b.moved, 3), not linked, b.external in ("INTERNAL", "NOTDEFINED"), b.id, b.piece

    for b in sorted(boundaries, key=preference):
        key = (b.space.key, b.element.key if b.element else None, b.virtual)
        for first in seen.get(key, ()):
            if (
                first.id != b.id
                and _coplanar(first, b)
                and abs(first.area - b.area) <= 0.01 * first.area
                and hausdorff(first.outer, b.outer) <= COPLANAR
            ):
                drop = b
                # an internal copy another space actually faces is the right one after all: keep it, or the
                # boundary facing it would lose its partner
                mine, kept = preference(b), preference(first)
                if mine[:2] == kept[:2] and mine[2] and not kept[2] and facing_spaces(b, boundaries):
                    drop = first
                    seen[key][seen[key].index(first)] = b
                log.add("boundary listed twice, second one ignored", drop.id)
                remove(drop, boundaries)
                break
        else:
            seen.setdefault(key, []).append(b)
    for group in seen.values():
        for b in sorted(group, key=lambda b: -b.area):
            if b.hosted or b not in boundaries:
                continue
            parts = [o for o in group if o is not b and o in boundaries and o.area < b.area and _coplanar(b, o)]
            if len(parts) < 2 or sum(o.area for o in parts) < 0.95 * b.area:
                continue
            frame = frame_of(b)
            own = frame.to2d(b.outer)
            if sum(_overlap(frame, own, o) for o in parts) > 0.95 * b.area:
                log.add("boundary covering the same area as smaller ones ignored", b.id)
                remove(b, boundaries)


def remove_duplicates(boundaries: list[Boundary], log: Log):
    """Drop boundaries that, once moved onto their space face, repeat boundaries already lying there.

    Some files list for a space also the boundary of the other side of a wall; two surfaces on the same spot are
    invalid. A moved boundary counts as repeated when boundaries on, or just beside, its plane that did not have to be
    moved cover it. Hosted boundaries are left to the overlap handling of the sub surfaces.
    """
    resting: dict[int, list[Boundary]] = {}
    for b in boundaries:
        if b.moved <= DUPLICATE_MOVE and not b.hosted:
            resting.setdefault(b.space.key, []).append(b)
    for b in list(boundaries):
        if b.moved <= DUPLICATE_MOVE or b.hosted:
            continue
        frame = None
        covered = 0.0
        for other in resting.get(b.space.key, ()):
            depth = float((centroid(other.outer) - centroid(b.outer)) @ b.normal)
            if b.normal @ other.normal < PARALLEL or abs(depth) > DUPLICATE_DEPTH:
                continue
            if frame is None:
                frame = frame_of(b)
                own = frame.to2d(b.outer)
            covered += _overlap(frame, own, other)
        if covered > 0.9 * b.area:
            log.add("boundary repeating another one of its space ignored", b.id)
            remove(b, boundaries)


# --- steps 3, 4, 8: relations between boundaries ------------------------------------------------


def link(a: Boundary, b: Boundary):
    """Make two boundaries correspond."""
    a.partner, b.partner = b, a


def _closest(a: Boundary, pieces: list[Boundary]) -> Boundary:
    """The piece whose centroid is closest to that of `a`."""
    c = centroid(a.outer)
    return min(pieces, key=lambda p: float(np.linalg.norm(centroid(p.outer) - c)))


def attach(child: Boundary, host: Boundary):
    """Make `child` a hosted boundary of `host`."""
    child.parent = host
    child.hosted = True
    host.children.append(child)


def detach(child: Boundary):
    """Remove the host relation of a boundary."""
    if child.parent is not None and child in child.parent.children:
        child.parent.children.remove(child)
    child.parent = None


def apply_file_links(boundaries: list[Boundary], log: Log):
    """ParentBoundary and CorrespondingBoundary as given by IFC4 files."""
    by_id: dict[int, list[Boundary]] = {}
    for b in boundaries:
        by_id.setdefault(b.id, []).append(b)
    for b in boundaries:
        if b.parent_id is None or b.parent_id not in by_id or b.parent_id == b.id:
            continue
        pieces = [p for p in by_id[b.parent_id] if p.space is b.space and p.normal @ b.normal > 0.99]
        if not pieces:
            log.add("ParentBoundary of the file is in another space or not parallel, ignored", b.id)
            continue
        if b.kind in _HOSTED_KINDS:
            attach(b, _closest(b, pieces))
        else:
            b.inside = _closest(b, pieces)  # see `embed_inner_boundaries`
    for b in boundaries:  # a host cannot itself be hosted
        if b.parent is not None and b.parent.parent is not None:
            host = b.parent.parent
            detach(b)
            attach(b, host)
    for b in boundaries:
        if b.corresponding_id is None or b.partner is not None or b.corresponding_id not in by_id:
            continue
        if b.corresponding_id == b.id:
            b.external = "EXTERNAL_FIRE"  # its own counterpart: nothing is exchanged
            log.note("boundary corresponds to itself, made adiabatic", b.id)
            continue
        free = [p for p in by_id[b.corresponding_id] if p.partner is None]
        if free:
            other = _closest(b, free)
            link(b, other)
            b.external = other.external = "INTERNAL"


def _pool(b: Boundary):
    """Boundaries may only correspond within the same pool (the element, or the virtual ones)."""
    if b.virtual or b.element is None or b.element.kind == "virtual":
        return "virtual"
    return b.element.key


def match_corresponding(boundaries: list[Boundary], area_tolerance: float, lateral: float):
    """Pair unmatched boundaries facing each other across an element.

    Candidates share the element (virtual boundaries share one pool), look in opposite directions from two different
    spaces and have the same area; the closest pairs are taken first. External virtual boundaries are paired only
    when they coincide (some tools label them wrongly).
    """
    pools: dict = {}
    for b in boundaries:
        if b.partner is not None:
            continue
        virtual = _pool(b) == "virtual"
        if b.external in ("INTERNAL", "NOTDEFINED") or (virtual and b.external == "EXTERNAL"):
            pools.setdefault((_pool(b), b.hosted), []).append(b)
    for (key, _hosted), members in pools.items():
        if len(members) < 2:
            continue
        c = np.array([centroid(b.outer) for b in members])
        n = np.array([b.normal for b in members])
        a = np.array([b.area for b in members])
        candidates = []
        for i, b in enumerate(members):
            d = c[i + 1 :] - c[i]
            dist = np.linalg.norm(d, axis=1)
            gap = d @ b.normal
            side = np.linalg.norm(d - np.outer(gap, b.normal), axis=1)
            same = np.abs(1 - a[i] / a[i + 1 :]) <= area_tolerance
            t = b.element.thickness if b.element else 0.0
            ok = same & (n[i + 1 :] @ b.normal < -0.99) & (gap > -0.05) & (gap < max(t, 0.3) + 0.7) & (dist < 10)
            ok &= side <= lateral + t
            for k in np.nonzero(ok)[0].tolist():
                j = i + 1 + k
                other = members[j]
                if other.space is b.space:
                    continue
                mislabelled = key == "virtual" and "EXTERNAL" in (b.external, other.external)
                if mislabelled and (gap[k] > HOST_TOL or side[k] > 0.1):
                    continue
                candidates.append((float(dist[k]), i, j))
        for _d, i, j in sorted(candidates):
            x, y = members[i], members[j]
            if x.partner is None and y.partner is None:
                link(x, y)
                x.external = y.external = "INTERNAL"


class _Solids:
    """The space solids, with bounding boxes for a quick rejection, for point-in-space tests."""

    def __init__(self, boundaries: list[Boundary]):
        """Collect the spaces of the boundaries that have a solid."""
        spaces = {id(b.space): b.space for b in boundaries if b.space.faces}
        self.spaces = list(spaces.values())
        self.boxes = [
            (
                np.min([f.min(axis=0) for f in map(loop, s.faces)], axis=0),
                np.max([f.max(axis=0) for f in map(loop, s.faces)], axis=0),
            )
            for s in self.spaces
        ]

    def holding(self, point: np.ndarray, skip=()) -> Space | None:
        """A space (not in `skip`) whose solid contains the point, None if there is none."""
        for space, (low, high) in zip(self.spaces, self.boxes, strict=True):
            if any(space is x for x in skip) or (point < low - 1e-9).any() or (point > high + 1e-9).any():
                continue
            if point_in_solid(point, [loop(f) for f in space.faces]):
                return space
        return None


def _free_internal(boundaries: list[Boundary]) -> list[Boundary]:
    """Internal (or undefined) base boundaries without a partner."""
    return [
        b
        for b in boundaries
        if b.partner is None and not b.hosted and b.parent is None and b.external in ("INTERNAL", "NOTDEFINED")
    ]


def match_across_voids(boundaries: list[Boundary], log: Log):
    """Pair unmatched internal boundaries of different elements that face each other across a void.

    Revit and others bound the room below a suspended ceiling by the IfcCovering and the room above by the slab: the
    two boundaries have different elements and areas and lie a plenum apart, so `match_corresponding` cannot pair
    them. Candidates (physical only) look in opposite directions from two different spaces, lie at most `VOID_GAP`
    apart, overlap by `VOID_SHARE` of both and have no other space between them; the closest pairs are taken first.
    """
    free = [b for b in _free_internal(boundaries) if not b.virtual and b.element is not None]
    if len(free) < 2:
        return
    solids = _Solids(boundaries)
    candidates = []
    for i, a in enumerate(free):
        frame = own = None
        ca = centroid(a.outer)
        for j in range(i + 1, len(free)):
            b = free[j]
            if b.space is a.space or float(a.normal @ b.normal) > -PARALLEL:
                continue
            gap = float((centroid(b.outer) - ca) @ a.normal)
            if gap < -HOST_TOL or gap > VOID_GAP:
                continue
            if frame is None:
                frame = frame_of(a)
                own = frame.to2d(a.outer)
            shared = _overlap(frame, own, b, facing=True)
            if shared < VOID_SHARE * max(a.area, b.area):
                continue
            if gap > 2 * HOST_TOL and solids.holding(ca + a.normal * (gap / 2), (a.space, b.space)) is not None:
                continue
            candidates.append((gap, -shared, i, j))
    for _gap, _shared, i, j in sorted(candidates):
        a, b = free[i], free[j]
        if a.partner is None and b.partner is None:
            link(a, b)
            a.external = b.external = "INTERNAL"
            a.void = b.void = a.element.key != b.element.key
            log.note("boundaries of different elements paired across a void (e.g. suspended ceiling and slab)", a.id)


def space_behind(b: Boundary, solids: _Solids) -> Space | None:
    """Another space within the element thickness plus `VOID_GAP` behind a boundary, None if there is none."""
    reach = (b.element.thickness if b.element is not None else 0.0) + VOID_GAP
    c = centroid(b.outer)
    for d in np.arange(0.05, reach + 1e-9, 0.1):
        found = solids.holding(c + b.normal * d, (b.space,))
        if found is not None:
            return found
    return None


def remove(b: Boundary, boundaries: list[Boundary]):
    """Take a boundary out of the model, undoing its relations."""
    detach(b)
    if b.partner is not None:
        b.partner.partner = None
        b.partner = None
    for child in list(b.children):
        detach(child)
    boundaries.remove(b)


def resolve_unmatched(boundaries: list[Boundary], log: Log):
    """Unmatched internal boundaries: thin virtual ones are parasites; with another space behind them they are made
    adiabatic (that space's side is missing in the file), else they were misclassified and become external."""
    solids = _Solids(boundaries)
    removed: set[int] = set()
    for b in list(boundaries):
        if id(b) in removed:
            continue
        if b.partner is not None or b.external not in ("INTERNAL", "NOTDEFINED") or b.parent is not None:
            continue
        cut = b.embedded or b.offset_element is not None  # removing it would leave its host open
        if b.virtual and not cut and minimum_width(b.outer, b.normal) < THIN:
            log.add("thin internal virtual boundary without counterpart removed", b.id)
            remove(b, boundaries)
            continue
        if space_behind(b, solids) is not None:
            log.add(f"no corresponding boundary for an {b.external} one, another space is behind it: adiabatic", b.id)
            b.external = "EXTERNAL_FIRE"
            for child in list(b.children):  # they lead into the space behind; EnergyPlus refuses them anyway
                log.add("window / door of an adiabatic surface removed (EnergyPlus does not accept it)", child.id)
                removed.add(id(child))
                remove(child, boundaries)
            continue
        log.add(f"no corresponding boundary for an {b.external} one, nothing behind it: assumed EXTERNAL", b.id)
        b.external = "EXTERNAL"
        b.reclassified = True


# --- steps 5, 6: hosts --------------------------------------------------------------------------


def _hole_match(host: Boundary, child: Boundary) -> int | None:
    """Index of the hole of `host` that matches `child` in area and place, None if there is none."""
    c, a = centroid(child.outer), child.area
    reach = (host.element.thickness if host.element else 0.0) + 0.1
    for k, hole in enumerate(host.inner):
        if abs(area(hole) - a) <= max(0.01 * a, 1e-3) and np.linalg.norm(centroid(hole) - c) <= reach:
            return k
    return None


def _host_fit(host: Boundary, child: Boundary) -> tuple[bool, float, float]:
    """(child centroid inside the host outline, in plane gap, distance) of a parallel host candidate."""
    f = frame_of(host)
    q, c = f.to2d(host.outer), f.to2d(child.outer)
    h = float((centroid(child.outer) - f.o) @ f.n)
    contains = bool(inside2d(f.to2d([centroid(child.outer)]), q)[0])
    gap = distance2d(q, c)
    return contains, gap, math.hypot(h, gap)


def _too_far(host: Boundary, distance: float) -> bool:
    """Whether a hosted boundary is further from the host than the host is thick."""
    return distance - (host.element.thickness if host.element else 0.0) > HOST_TOL


def _best_host(child: Boundary, candidates: list[Boundary]):
    """The best of the parallel candidates as (host, contains or touches), None without a near enough one."""
    ranked = []
    for h in candidates:
        if h.normal @ child.normal < 0.99:
            continue
        contains, gap, distance = _host_fit(h, child)
        far = _too_far(h, distance)
        if far and not contains:
            continue
        hole = _hole_match(h, child) is not None
        key = (far, not hole, not contains, round(distance, 3), h.area, h.id)  # the tighter of equal hosts
        ranked.append((key, h, contains or gap <= HOST_TOL or hole))
    if not ranked:
        return None
    _key, host, fits = min(ranked, key=lambda x: x[0])
    return host, fits


def associate_hosts(boundaries: list[Boundary], log: Log):
    """Attach hosted boundaries to the boundary of the element their opening voids.

    A hosted boundary whose host element bounds the space, but not in its plane, is invalid (Revit makes them where a
    window touches another wall): it is removed together with the hole it left.
    """
    invalid = []
    for b in boundaries:
        if not b.hosted or b.parent is not None or b.element is None or not b.element.hosts:
            continue
        candidates = [
            h
            for h in boundaries
            if h.space is b.space
            and not h.hosted
            and not h.virtual
            and h.element is not None
            and h.element.key in b.element.hosts
        ]
        if not candidates:
            continue
        found = _best_host(b, candidates)
        if found is None:
            invalid.append(b)
        elif found[1]:
            attach(b, found[0])
    for b in invalid:
        log.add("invalid hosted boundary (not in the plane of its host element) removed", b.id)
        for h in boundaries:
            if h.space is not b.space or h.hosted or abs(h.normal @ b.normal) < PARALLEL:
                continue
            k = _hole_match(h, b)
            if k is not None:
                del h.inner[k]
                break
        remove(b, boundaries)


def _fake_host(b: Boundary, host_element: Element | None) -> Boundary:
    """A wall with the outline of an orphan hosted boundary (which is inset into it afterwards)."""
    return Boundary(
        b.id,
        b.space,
        b.outer.copy(),
        [],
        host_element,
        b.external,
        normal=b.normal.copy(),
        fake="host",
        piece=b.piece,
    )


def make_openings_virtual(b: Boundary, host: Boundary | None, log: Log):
    """An unfilled opening between two spaces is an air wall of its own, cut out of its host."""
    detach(b)
    b.hosted = False
    b.virtual = True
    if host is not None:
        host.cuts.append(b.outer.copy())
        b.offset_element = host.element
    log.note("unfilled opening between spaces made an air wall", b.id)


def guess_hosts(boundaries: list[Boundary], elements: dict[int, Element], log: Log):
    """Find a host for the remaining hosted boundaries by geometry, or make a fake one.

    Unfilled openings between spaces become air walls (see `make_openings_virtual`).
    """
    for b in list(boundaries):
        if not b.hosted:
            continue
        opening = b.kind == "opening" and b.external == "INTERNAL"
        if b.parent is None:
            candidates = [
                h
                for h in boundaries
                if h is not b
                and h.space is b.space
                and not h.hosted
                and not h.virtual
                and h.kind not in _HOSTED_KINDS
                and h.area >= b.area - 1e-3
            ]
            found = _best_host(b, candidates)
            if found is None or not found[1]:  # an open outside face may carry the door or window
                open_faces = [
                    h
                    for h in boundaries
                    if h.space is b.space
                    and h.virtual
                    and not h.hosted
                    and h.partner is None
                    and h.external != "INTERNAL"
                    and h.area >= b.area - 1e-3
                ]
                found = _best_host(b, open_faces) if open_faces else None
                if found is not None and found[1] and not _too_far(found[0], _host_fit(found[0], b)[2]):
                    found[0].virtual = False
            if found is not None and found[1] and not _too_far(found[0], _host_fit(found[0], b)[2]):
                attach(b, found[0])
                log.note("host of a hosted boundary found by geometry", b.id)
            elif not opening:
                keys = b.element.hosts if b.element else ()
                element = next((elements[k] for k in sorted(keys) if k in elements), None)
                host = _fake_host(b, element)
                boundaries.append(host)
                attach(b, host)
                log.add("no host found for a hosted boundary, a wall with its outline was made to hold it", b.id)
        if opening:
            make_openings_virtual(b, b.parent, log)
        elif b.kind == "opening":
            log.add("unfilled opening to the outside exported as a window", b.id)


def embed_inner_boundaries(boundaries: list[Boundary], log: Log):
    """Boundaries lying in another one that are no windows, doors or openings stay base surfaces.

    They have a ParentBoundary in the file or fill an opening (an infill wall, a column face): each is made coplanar with
    its host and cut out of it, so it keeps the type of its element. A virtual one becomes an air wall.
    """
    for b in boundaries:
        if b.hosted or b.fake:
            continue
        host = b.inside
        if host is None and b.element is not None and b.element.fills:
            others = [
                h
                for h in boundaries
                if h is not b
                and h.space is b.space
                and not h.hosted
                and not h.virtual
                and h.kind not in _HOSTED_KINDS
                and h.area > b.area + MIN_AREA
            ]
            named = [h for h in others if h.element is not None and h.element.key in b.element.hosts]
            found = _best_host(b, named or others)
            if found is not None and found[1] and not _too_far(found[0], _host_fit(found[0], b)[2]):
                host = found[0]
        if host is None or host not in boundaries or host.hosted:
            continue
        frame = frame_of(host)
        b.outer = frame.project(b.outer)
        b.normal = host.normal.copy()
        if unit_normal(b.outer) @ b.normal < 0:
            b.outer = b.outer[::-1]
        host.cuts.append(b.outer.copy())
        b.offset_element = host.element
        b.embedded = True
        log.note("inner boundary kept as a surface of its own, cut out of its host", b.id)


# --- step 7: merge ------------------------------------------------------------------------------


@dataclass(eq=False)
class _Union:
    """A proposed merge: the members (largest first), the merged outline and its holes."""

    members: list
    outer: np.ndarray
    holes: list


def _coplanar(a: Boundary, b: Boundary) -> bool:
    """Same direction and same plane."""
    away = float((centroid(b.outer) - centroid(a.outer)) @ a.normal)
    return float(a.normal @ b.normal) > PARALLEL and abs(away) < COPLANAR


def _union(frame: Frame, members: list[Boundary]):
    """(outline, holes) of the union of the members in `frame`, None if they are not one region."""
    found = geom.union_coplanar([_tuples(frame.project(m.outer)) for m in members])
    if found is None:
        return None
    outer, holes = loop(found[0]), [loop(h) for h in found[1] if len(h) >= 3]
    if len(outer) < 3:
        return None
    return outer, holes


def _proposals(groups: list[list[Boundary]]) -> list[_Union]:
    """Greedy unions of the coplanar members of each group, largest boundary first."""
    out = []
    for group in groups:
        rest = sorted(group, key=lambda b: -b.area)
        while len(rest) > 1:
            first = rest.pop(0)
            frame = frame_of(first)
            members, merged = [first], None
            grown = True
            while grown:
                grown = False
                for other in list(rest):
                    if not _coplanar(first, other):
                        continue
                    found = _union(frame, [*members, other])
                    if found is not None:
                        members.append(other)
                        rest.remove(other)
                        merged, grown = found, True
            if merged is not None:
                out.append(_Union(members, *merged))
    return out


def _consistent(proposals: list[_Union]) -> list[_Union]:
    """Drop proposals whose corresponding boundaries are not merged the same way (pairs must stay one to one)."""
    while True:
        sets = {frozenset(id(m) for m in p.members) for p in proposals}
        keep = []
        for p in proposals:
            partners = [m.partner for m in p.members]
            if all(x is None for x in partners) or (
                all(x is not None for x in partners) and frozenset(id(x) for x in partners) in sets
            ):
                keep.append(p)
        if len(keep) == len(proposals):
            return keep
        proposals = keep


def _apply(proposals: list[_Union], boundaries: list[Boundary], log: Log):
    """Merge the members of each proposal into its first one."""
    survivor = {id(m): p.members[0] for p in proposals for m in p.members}
    partners = {id(p.members[0]): p.members[0].partner for p in proposals}
    for p in proposals:
        base, others = p.members[0], p.members[1:]
        frame = frame_of(base)
        outlines = [frame.to2d(m.outer) for m in p.members]
        holes = list(p.holes)
        for k, m in enumerate(p.members):  # holes of a member that no other member covers
            for hole in m.inner:
                point = np.array([TG.interior_point(_tuples(frame.to2d(hole)))])
                if not any(inside2d(point, o)[0] for j, o in enumerate(outlines) if j != k):
                    holes.append(frame.project(hole))
        base.inner = holes
        base.outer = p.outer
        for m in others:
            base.cuts += m.cuts
            for child in list(m.children):
                detach(child)
                attach(child, base)
            detach(m)
            m.partner = None
            boundaries.remove(m)
        base.sources = [x for m in p.members for x in (m.sources or [m.id])]
        log.note("coplanar boundaries merged into one", base.id)
    for p in proposals:
        base = p.members[0]
        partner = partners[id(base)]
        if partner is not None:
            link(base, survivor.get(id(partner), partner))


def facing_spaces(b: Boundary, boundaries: list[Boundary]) -> frozenset:
    """The other spaces with a boundary of the same element (pool) in front of an unmatched internal boundary."""
    if b.partner is not None or b.external not in ("INTERNAL", "NOTDEFINED"):
        return frozenset()
    frame = None
    found = set()
    reach = max(b.element.thickness if b.element else 0.0, 0.3) + 0.7
    for other in boundaries:
        if other.space is b.space or other.normal @ b.normal > -0.99 or _pool(other) != _pool(b):
            continue
        gap = float((centroid(other.outer) - centroid(b.outer)) @ b.normal)
        if not -HOST_TOL < gap < reach:
            continue
        if frame is None:
            frame = frame_of(b)
            own = frame.to2d(b.outer)
        seen = frame.to2d(other.outer)[::-1]  # it faces the other way
        shared = TG.boolean_split_2d(_tuples(own), _tuples(seen), 1e-4)
        if shared and sum(TG.area2d(p) for p in shared[0]) > 0.5 * min(b.area, other.area):
            found.add(other.space.key)
    return frozenset(found)


def merge_split_boundaries(boundaries: list[Boundary], log: Log):
    """Merge coplanar boundaries of one element (same side, same space(s) in front), hosted ones included."""

    def groups(hosted: bool):
        """Merge candidates by space, element, side and neighbouring space."""
        found: dict = {}
        for b in boundaries:
            if b.hosted != hosted or b.fake or b.embedded:
                continue
            other = b.partner.space.key if b.partner else facing_spaces(b, boundaries)
            key = (b.space.key, _pool(b), b.element.key if b.element else None, b.external, b.virtual, other)
            found.setdefault(key, []).append(b)
        return [g for g in found.values() if len(g) > 1]

    walls = _consistent(_proposals(groups(False)))
    root = {id(m): p.members[0] for p in walls for m in p.members}
    windows = [
        p for p in _proposals(groups(True)) if len({id(root.get(id(m.parent), m.parent)) for m in p.members}) == 1
    ]
    windows = _consistent(windows)
    _apply(windows, boundaries, log)
    _apply(walls, boundaries, log)


# --- steps 9, 10: curtain walls and coplanar hosted boundaries ----------------------------------


def curtain_walls(boundaries: list[Boundary], log: Log):
    """A curtain wall boundary becomes a wall holding a window of (almost) its full size."""
    made = []
    for b in list(boundaries):
        if b.kind != "curtain" or b.hosted:
            continue
        b.inner = []  # Revit leaves a hole without an inner boundary
        if b.children:
            continue
        window = Boundary(
            b.id,
            b.space,
            loop(geom.inset_within(_tuples(b.outer), _tuples(b.outer), INSET)),
            element=b.element,
            external=b.external,
            normal=b.normal.copy(),
            fake="window",
            piece=b.piece,
        )
        attach(window, b)
        boundaries.append(window)
        made.append(window)
        log.note("curtain wall exported as a wall with a full size window", b.id)
    for w in made:
        other = w.parent.partner
        if w.partner is None and other is not None:
            twin = next((c for c in other.children if c.fake == "window"), None)
            if twin is not None:
                link(w, twin)


def make_hosted_coplanar(boundaries: list[Boundary], log: Log):
    """Project hosted boundaries onto their host and complete hosts notched around them (e.g. doors on the floor)."""
    for b in boundaries:
        if not b.children:
            continue
        frame = frame_of(b)
        for child in b.children:
            child.outer = frame.project(child.outer)
            child.normal = b.normal.copy()
            if unit_normal(child.outer) @ b.normal < 0:
                child.outer = child.outer[::-1]
            outline, own = frame.to2d(b.outer), frame.to2d(child.outer)
            mids = (own + np.roll(own, -1, axis=0)) / 2
            points = np.concatenate((own, mids))
            if (inside2d(points, outline) | (border_distance(points, outline) < 2e-3)).all():
                continue
            found = geom.union_coplanar([_tuples(b.outer), _tuples(child.outer)])
            if found is not None and len(found[0]) >= 3:
                b.outer = loop(found[0])
                b.inner += [loop(h) for h in found[1]]
                log.note("host outline completed around a hosted boundary touching its border", b.id)


def cut_overlaps(boundaries: list[Boundary], log: Log):
    """Where a surface lies within a larger one of the same space and plane, cut it out of the larger one.

    Surfaces with a partner on the other side are left whole.
    """
    spaces: dict[int, list[Boundary]] = {}
    for b in boundaries:
        if not b.hosted and b.offset_element is None:
            spaces.setdefault(b.space.key, []).append(b)
    for group in spaces.values():
        group = sorted(group, key=lambda b: (-b.area, b.id, b.piece))
        for i, big in enumerate(group):
            if big.partner is not None:
                continue  # cutting one side only would break the pair
            frame = None
            for small in group[i + 1 :]:
                if not _coplanar(big, small):
                    continue
                if frame is None:
                    frame = frame_of(big)
                    own = frame.to2d(big.outer)
                shared = _overlap(frame, own, small)
                if shared <= 0.01 or shared < 0.9 * small.area:
                    continue
                # nothing to do where the larger one already has a hole
                point = np.array([TG.interior_point(_tuples(frame.to2d(small.outer)))])
                if any(inside2d(point, frame.to2d(h))[0] for h in big.inner):
                    continue
                big.cuts.append(frame.project(small.outer))
                small.embedded = True
                log.add("overlapping surfaces: the smaller one cut out of the larger one", big.id)


# --- step 11: types and ground ------------------------------------------------------------------


def surface_type(b: Boundary) -> str:
    """OpenStudio surface / sub surface type from the element kind and the tilt (BIMxBEM's LesoType)."""
    nz = float(b.normal[2])
    if b.hosted:
        host = b.parent.normal if b.parent is not None else b.normal
        roof = host[2] > 0.5
        if b.kind in ("window", "curtain", "opening") or b.fake == "window":
            return "Skylight" if roof else "FixedWindow"
        return "Door"
    if b.kind in ("slab", "roof") or (b.fake == "host" and abs(nz) > 0.707):
        return "RoofCeiling" if nz > 0.05 else "Floor" if nz < -0.05 else "Wall"
    if b.kind == "curtain":
        return "Wall"
    return "RoofCeiling" if nz > 0.707 else "Floor" if nz < -0.707 else "Wall"


def closest_on_triangles(points: np.ndarray, triangles: np.ndarray) -> np.ndarray:
    """For every point the closest point on a triangle soup (m, 3, 3)."""
    a, b, c = triangles[:, 0], triangles[:, 1], triangles[:, 2]
    n = np.cross(b - a, c - a)
    length = np.linalg.norm(n, axis=1)
    n = n / np.where(length > 1e-12, length, 1.0)[:, None]
    out = []
    for p in points:
        foot = p - np.einsum("ij,ij->i", p - a, n)[:, None] * n
        inside = length > 1e-12
        for u, v in ((a, b), (b, c), (c, a)):
            inside &= np.einsum("ij,ij->i", np.cross(v - u, foot - u), n) >= 0
        candidates = [foot[inside]]
        for u, v in ((a, b), (b, c), (c, a)):
            d = v - u
            t = np.clip(np.einsum("ij,ij->i", p - u, d) / np.maximum((d * d).sum(axis=1), 1e-30), 0, 1)
            candidates.append(u + t[:, None] * d)
        every = np.concatenate(candidates)
        out.append(every[np.argmin(((every - p) ** 2).sum(axis=1))])
    return np.array(out)


def is_underground(b: Boundary, ground: Ground) -> bool:
    """Whether an external boundary touches the ground (floors up to 1.5 thicknesses above it, walls mostly below)."""
    pts = np.concatenate((b.outer, (b.outer + np.roll(b.outer, -1, axis=0)) / 2, centroid(b.outer)[None]))
    foot = None
    if ground.triangles is not None and len(ground.triangles):
        feet = closest_on_triangles(pts, ground.triangles)
        d = np.linalg.norm(pts - feet, axis=1)
        if d.min() < 50:
            k = int(np.argmin(d))
            point, foot = pts[k], feet[k]
    if foot is None:
        point = pts[int(np.argmin(np.abs(pts[:, 2] - ground.level)))]
        if pts[:, 2].min() <= ground.level <= pts[:, 2].max():
            point = np.array([point[0], point[1], ground.level])
        foot = np.array([point[0], point[1], ground.level])
    height = float(point[2] - foot[2])
    if height > 1.0:
        return False
    if b.surface_type == "Floor":
        t = b.element.thickness if b.element else 0.0
        return height - 1.5 * t <= 1e-3
    if b.surface_type == "Wall":
        middle = (b.outer[:, 2].min() + b.outer[:, 2].max()) / 2
        return bool(middle < foot[2] - 1e-3)
    return height < 1e-3


def detect_earth(boundaries: list[Boundary], ground: Ground, log: Log):
    """Mark external boundaries against the ground [`ensure_external_earth_is_set`]."""
    top = ground.level
    if ground.triangles is not None and len(ground.triangles):
        top = float(ground.triangles[:, :, 2].max())
    low: dict[int, float] = {}
    for b in boundaries:
        z = min((float(loop(f)[:, 2].min()) for f in b.space.faces), default=float(b.outer[:, 2].min()))
        low[b.space.key] = min(low.get(b.space.key, z), z)
    for b in boundaries:
        if b.external not in ("EXTERNAL", "NOTDEFINED") or b.hosted or b.virtual or b.children or b.partner:
            continue
        if b.reclassified and b.surface_type != "Floor":
            continue  # an interior ceiling or wall without counterpart is not buried
        if low[b.space.key] - top > 1.0:
            continue
        if is_underground(b, ground):
            b.underground = True
            log.note("external boundary against the ground", b.id)


# --- step 12: position and rejoin ---------------------------------------------------------------


@dataclass(frozen=True)
class Closest:
    """The neighbour an edge is rejoined with: a boundary and, when parallel, one of its edges (else -1)."""

    boundary: Boundary
    edge: int
    distance: float


def find_closest_edges(boundaries: list[Boundary]) -> dict[int, list]:
    """For every edge of the non hosted boundaries of one space the neighbour closing the shell there.

    Intersecting neighbours are judged by how close the edge is to the intersection line and the neighbour to it,
    parallel ones by the distance to their edges. Only neighbours that would turn the edge by less than about 16
    (parallel: 30) degrees count.

    Returns:
        `id(boundary)` -> one `Closest` (or None) per edge of its outer loop.
    """
    result: dict[int, list] = {}
    if not boundaries:
        return result
    normals = np.array([b.normal for b in boundaries])
    offsets = np.einsum("ij,ij->i", normals, np.array([centroid(b.outer) for b in boundaries]))
    lo = np.array([b.outer.min(axis=0) for b in boundaries])
    hi = np.array([b.outer.max(axis=0) for b in boundaries])
    for i, b in enumerate(boundaries):
        start, end = b.outer, np.roll(b.outer, -1, axis=0)
        vec = end - start
        length = np.linalg.norm(vec, axis=1)
        directions = vec / np.maximum(length, 1e-12)[:, None]
        best: list = [None] * len(start)
        near = np.all((lo <= hi[i] + EDGE_GAP) & (hi >= lo[i] - EDGE_GAP), axis=1)
        for j in np.nonzero(near)[0].tolist():
            if j == i:
                continue
            other = boundaries[j]
            dot = float(normals[i] @ normals[j])
            if dot <= -PARALLEL:
                continue
            if dot < PARALLEL:
                line = np.cross(normals[i], normals[j])
                norm = np.linalg.norm(line)
                line /= norm
                # a point on both planes
                point = np.linalg.solve(
                    np.array([normals[i], normals[j], line]),
                    np.array([offsets[i], offsets[j], line @ start[0]]),
                )
                turn = np.abs(directions @ line)
                ids = np.nonzero(turn >= JOIN_COS)[0]
                if not len(ids):
                    continue
                f = np.array([0.1, 0.5, 0.9])
                samples = start[ids][:, None, :] + f[None, :, None] * vec[ids][:, None, :]
                flat = samples.reshape(-1, 3)
                foot = point + np.outer((flat - point) @ line, line)
                d = np.linalg.norm(flat - foot, axis=1) + point_polygon_distance(foot, other.outer, other.normal)
                for k, value in zip(ids.tolist(), d.reshape(-1, 3).mean(axis=1).tolist()):
                    if value <= EDGE_GAP and (best[k] is None or value < best[k].distance):
                        best[k] = Closest(other, -1, value)
            else:
                if abs(offsets[i] - offsets[j]) > STEP:  # a step is closed by the surface between, not here
                    continue
                s2, e2 = other.outer, np.roll(other.outer, -1, axis=0)
                d2 = e2 - s2
                d2 /= np.maximum(np.linalg.norm(d2, axis=1), 1e-12)[:, None]
                mids = start + vec / 2
                distances = segment_distance(mids, s2, e2)
                # the edges must face each other: opposite directions, the neighbour not behind this edge
                outward = np.cross(directions, normals[i])
                ahead = np.einsum("kmj,kj->km", (s2 + e2)[None, :, :] / 2 - mids[:, None, :], outward)
                distances = np.where((directions @ d2.T < -0.866) & (ahead > -STEP), distances, np.inf)
                for k in range(len(start)):
                    m = int(np.argmin(distances[k]))
                    value = float(distances[k, m]) + 1e-4  # an intersecting neighbour wins a tie
                    if value <= EDGE_GAP and (best[k] is None or value < best[k].distance):
                        best[k] = Closest(other, m, value)
        result[id(b)] = best
    return result


def core_distance(element: Element, normal: np.ndarray) -> float:
    """Distance from the space face to the middle of the load bearing layer of an element.

    The core is the thickest layer of a "load bearing" category, else the one of highest priority, else the thickest
    one that is neither ventilated nor insulating. Half the thickness without layers or stacking direction.
    """
    layers = element.layers
    total = sum(x.thickness for x in layers)
    if total <= 0 or element.direction is None or abs(float(element.direction @ normal)) < 0.5:
        return element.thickness / 2
    solid = [i for i, x in enumerate(layers) if x.thickness > 0]
    bearing = [i for i in solid if "load" in layers[i].category.lower() and "non" not in layers[i].category.lower()]
    priorities = {layers[i].priority for i in solid}
    if bearing:
        pick = bearing
    elif len(priorities) > 1 and max(priorities) >= 0:
        pick = [i for i in solid if layers[i].priority == max(priorities)]
    else:
        pick = [
            i
            for i in solid
            if not layers[i].ventilated
            and not any(w in f"{layers[i].category} {layers[i].name}".lower() for w in _INSULATING)
        ] or solid
    core = max(pick, key=lambda i: layers[i].thickness)
    along = sum(x.thickness for x in layers[:core]) + layers[core].thickness / 2
    return along if element.direction @ normal > 0 else total - along


def position_of(b: Boundary, options: Options) -> str:
    """The key of `SLAB_POSITIONS` that applies to a boundary."""
    if b.partner is None:
        return options.exterior
    return (options.slabs or options.interior) if abs(b.normal[2]) > 0.707 else options.interior


def position_distance(b: Boundary, options: Options) -> float:
    """How far (m, outwards) the surface is moved from the space face."""
    element = b.offset_element or b.element
    if element is None or element.kind in ("virtual", "opening") or (b.virtual and b.offset_element is None):
        return 0.0
    mode = position_of(b, options)
    t = element.thickness
    if mode == "TOP":
        return 0.0 if b.normal[2] < 0 else t
    if mode == "MID":
        return t / 2
    if mode == "OUTSIDE":
        return t
    if mode == "CORE":
        return core_distance(element, b.normal)
    return 0.0


def offsets_of(boundaries: list[Boundary], options: Options) -> dict[int, float]:
    """`id(boundary)` -> offset; the two sides of an interior pair are made to meet for Mid, Core centre and Top."""
    out = {id(b): position_distance(b, options) for b in boundaries}
    done = set()
    for a in boundaries:
        b = a.partner
        if b is None or id(a) in done or id(b) not in out or a.normal @ b.normal > -PARALLEL:
            continue
        mode = position_of(a, options)
        if mode not in ("MID", "CORE", "TOP"):
            continue
        done |= {id(a), id(b)}
        pa = float(centroid(a.outer) @ a.normal)
        q = float(centroid(b.outer) @ a.normal)
        target_a, target_b = pa + out[id(a)], q - out[id(b)]
        t = max((x.thickness for x in (a.element, b.element) if x is not None), default=0.0)
        if q - pa < -HOST_TOL or abs(target_a - target_b) > max(COINCIDE_REACH, t) + HOST_TOL:
            continue
        if mode == "TOP":
            common = pa if a.normal[2] < 0 else q  # the floor surface stays on top of the slab
        else:
            common = (target_a + target_b) / 2
        out[id(a)], out[id(b)] = common - pa, q - common
    return out


def _intersect2d(p1, d1, p2, d2):
    """Intersection of two 2D lines given as point and unit direction, None if parallel."""
    den = d1[0] * d2[1] - d1[1] * d2[0]
    if abs(den) < 1e-3:
        return None
    t = ((p2[0] - p1[0]) * d2[1] - (p2[1] - p1[1]) * d2[0]) / den
    return p1 + t * d1


def polygon_from_lines(lines: list, original: np.ndarray) -> np.ndarray | None:
    """The 2D polygon whose edge `i` runs along `lines[i]`; `original` supplies the corners of parallel steps."""
    points = []
    for i, (p2, d2) in enumerate(lines):
        p1, d1 = lines[i - 1]
        x = _intersect2d(p1, d1, p2, d2)
        if x is not None and np.linalg.norm(x - original[i]) <= JOIN_REACH:
            points.append(x)
            continue
        collinear = x is None and abs((p2 - p1)[0] * d1[1] - (p2 - p1)[1] * d1[0]) < 1e-4
        if not collinear:  # a step: keep it by projecting the old corner onto both lines
            for p, d in ((p1, d1), (p2, d2)):
                points.append(p + ((original[i] - p) @ d) * d)
    if len(points) < 3:
        return None
    clean = simplify(np.c_[np.array(points), np.zeros(len(points))])[:, :2]
    return clean if len(clean) >= 3 else None


def rejoin(b: Boundary, moved: dict[int, np.ndarray], closest: list, log: Log) -> np.ndarray:
    """The outline of an offset boundary with every edge moved onto the line shared with its neighbour.

    Args:
        b: The boundary.
        moved: `id(boundary)` -> offset (not yet rejoined) outline of every boundary of the space.
        closest: Per edge neighbours of `b`, from `find_closest_edges`.
        log: Receives a warning when the result is not a valid polygon.
    """
    own = moved[id(b)]
    frame = Frame(b.normal, own[0])
    q = frame.to2d(own)
    nxt = np.roll(q, -1, axis=0)
    lines = []
    gaps = []
    for i, near in enumerate(closest):
        d = nxt[i] - q[i]
        d = d / max(np.linalg.norm(d), 1e-12)
        fallback = (q[i], d)
        line = None
        if near is not None and id(near.boundary) in moved:
            other, target = near.boundary, moved[id(near.boundary)]
            if near.edge < 0:
                n2 = np.array([other.normal @ frame.axes[0], other.normal @ frame.axes[1]])
                length = np.linalg.norm(n2)
                if length > 1e-6:
                    c = float((target[0] - frame.o) @ other.normal)
                    line = (n2 * c / length**2, np.array([-n2[1], n2[0]]) / length)
            else:
                e = frame.to2d([target[near.edge], target[(near.edge + 1) % len(target)]])
                d2 = e[1] - e[0]
                d2 = d2 / max(np.linalg.norm(d2), 1e-12)
                x = _intersect2d(q[i], d, e[0], d2)
                if x is None:  # parallel edges: the middle line
                    across = (e[0] - q[i]) - ((e[0] - q[i]) @ d) * d
                    line = (q[i] + across / 2, d)
                else:
                    bisector = d + d2 if d @ d2 > 0 else d - d2
                    line = (x, bisector / np.linalg.norm(bisector))
        if line is not None:
            mid = (q[i] + nxt[i]) / 2
            away = abs((mid - line[0])[0] * line[1][1] - (mid - line[0])[1] * line[1][0])
            if abs(line[1] @ d) <= JOIN_COS or away > JOIN_REACH:
                line = None
            else:
                gaps.append((near.distance, i, line))
        lines.append(fallback)
    if not gaps:
        return own

    def build(chosen):
        """The polygon with the chosen edges moved, None if that is not a sound polygon."""
        result = polygon_from_lines(chosen, q)
        if result is None or not is_simple(result) or not MIN_AREA < area2d(result) <= 5 * area2d(q) + 10:
            return None
        return result

    every = list(lines)
    for _d, i, line in gaps:
        every[i] = line
    result = build(every)
    if result is None:  # e.g. both long edges of a sliver meet the same neighbour: closest edges first
        log.note("some edges of a surface could not be rejoined", b.id)
        for _d, i, line in sorted(gaps, key=lambda g: g[:2]):
            trial = [*lines[:i], line, *lines[i + 1 :]]
            found = build(trial)
            if found is not None:
                lines, result = trial, found
    return own if result is None else frame.to3d(result)


def place(boundaries: list[Boundary], options: Options, log: Log):
    """Move every non hosted boundary to its position and close the shell of each space."""
    spaces: dict[int, list[Boundary]] = {}
    for b in boundaries:
        if not b.hosted:
            spaces.setdefault(b.space.key, []).append(b)
    offsets = offsets_of([b for group in spaces.values() for b in group], options)
    for group in spaces.values():
        # openings cut out of a host keep their outline: the host is what closes the shell
        solid = [b for b in group if b.offset_element is None]
        closest = find_closest_edges(solid)
        moved = {id(b): b.outer + offsets[id(b)] * b.normal for b in solid}
        # a surface cut out of a larger one stays as it is, but others may still be joined to it
        final = {id(b): moved[id(b)] if b.embedded else rejoin(b, moved, closest[id(b)], log) for b in solid}
        for b in solid:
            shift = offsets[id(b)] * b.normal
            b.outer = final[id(b)]
            b.inner = [h + shift for h in b.inner]
            b.cuts = [h + shift for h in b.cuts]
        for b in group:
            if b.offset_element is not None:
                b.outer = b.outer + offsets[id(b)] * b.normal


# --- step 13: output ----------------------------------------------------------------------------


def mirror_pairs(boundaries: list[Boundary], log: Log) -> set[int]:
    """Give the second surface of a pair the reversed vertices of the first when they (nearly) coincide.

    Returns:
        The ids (`id()`) of both sides of every mirrored pair.
    """
    mirrored: set[int] = set()
    seen: set[int] = set()
    for a in boundaries:
        b = a.partner
        if b is None or a.hosted or id(a) in seen:
            continue
        seen |= {id(a), id(b)}
        if (
            a.normal @ b.normal < -PARALLEL
            and abs(float((centroid(b.outer) - centroid(a.outer)) @ a.normal)) <= PAIR_PLANE
            and hausdorff(a.outer, b.outer) <= PAIR_VERTEX
            and len(a.cuts) == len(b.cuts)
        ):
            b.outer = a.outer[::-1].copy()
            b.inner = [h[::-1].copy() for h in a.inner]
            b.cuts = [h[::-1].copy() for h in a.cuts]
            mirrored |= {id(a), id(b)}
        else:
            if abs(a.area - b.area) > 0.05 * max(a.area, b.area):
                log.add("paired surfaces differ by more than 5 % in area (each side keeps its outline)", a.id)
    return mirrored


def _label(b: Boundary, kind: str, space: Space) -> str:
    """Readable base name of a surface."""
    if b.fake == "host":
        word = "Host"
    elif b.virtual:
        word = "Air " + {"RoofCeiling": "Ceiling", "Floor": "Floor", "Wall": "Wall"}.get(kind, kind)
    else:
        word = {"RoofCeiling": "Roof" if b.partner is None else "Ceiling", "FixedWindow": "Window"}.get(kind, kind)
    return f"{space.name} {word} {b.id}"


class _Names:
    """Unique names, case insensitive like OpenStudio's."""

    def __init__(self):
        """Start empty."""
        self.taken: set[str] = set()

    def __call__(self, base: str) -> str:
        """`base`, numbered if already used."""
        name, k = base, 1
        while name.lower() in self.taken:
            k += 1
            name = f"{base} - {k}"
        self.taken.add(name.lower())
        return name


def _cut_loops(b: Boundary, others: list[Boundary], log: Log) -> list:
    """Loops to cut out of a base surface: openings, and holes in which another surface of the space lies."""
    cuts = list(b.cuts)
    if not b.inner:
        return cuts
    frame = frame_of(b)
    hosted = [frame.to2d(c.outer) for c in b.children]
    for hole in b.inner:
        h = frame.to2d(hole)
        point = np.array([TG.interior_point(_tuples(h))])
        if any(inside2d(point, c)[0] for c in hosted):
            continue
        used = False
        for o in others:
            if o is b or abs(o.normal @ b.normal) < PARALLEL:
                continue
            if abs(float((centroid(o.outer) - frame.o) @ frame.n)) > 0.05:
                continue
            q = frame.to2d(o.outer)
            if inside2d(point, q)[0] or inside2d(np.array([TG.interior_point(_tuples(q))]), h)[0]:
                used = True
                break
        if used:
            cuts.append(frame.project(hole))
        elif not any(len(c) and distance2d(h, frame.to2d(c)) == 0 for c in b.cuts):
            log.add("hole without a boundary in it filled", b.id)
    return cuts


def fit_sub_surface(polygon: np.ndarray, parent: np.ndarray, normal: np.ndarray) -> list[np.ndarray]:
    """A hosted polygon clipped to its base surface, inset from its border and cut into parts of at most 4 corners."""
    frame = Frame(normal, parent[0])
    outline = frame.to2d(parent)
    own = frame.to2d(frame.project(polygon))
    if area2d(own) < 0:
        own = own[::-1]
    mids = (own + np.roll(own, -1, axis=0)) / 2
    points = np.concatenate((own, mids))
    contained = (inside2d(points, outline) | (border_distance(points, outline) < 1e-4)).all()
    if contained:
        shapes = [own]
    else:
        found = TG.boolean_split_2d(_tuples(own), _tuples(outline), 1e-4)
        shapes = [np.array(p) for p in found[0]] if found else []
    out = []
    for shape in shapes:
        if len(shape) < 3 or area2d(shape) <= 1e-3:
            continue
        pts = frame.to3d(shape)
        pts = loop(geom.inset_within(_tuples(pts), _tuples(parent), INSET))
        for _ in range(4):  # concave hosts: shrink until every corner is strictly inside
            q = frame.to2d(pts)
            if (inside2d(q, outline) & (border_distance(q, outline) > INSET / 4)).all():
                break
            c = pts.mean(axis=0)
            span = np.linalg.norm(pts - c, axis=1).max()
            pts = c + (pts - c) * max(0.5, 1 - 2 * INSET / max(span, 1e-3))
        else:
            continue
        pts = simplify(pts)
        if len(pts) >= 3 and area(pts) > 1e-3:
            parts = convex_parts(pts, normal)
            corners = frame.to2d(np.concatenate(parts))
            if not (inside2d(corners, outline) | (border_distance(corners, outline) < 1e-4)).all():
                parts = convex_parts(pts, normal, -1.0)  # the rectangle would stick out
            out += parts
    return out


def _condition(b: Boundary) -> str:
    """Boundary condition of an unpaired surface."""
    if b.underground or b.external in ("EXTERNAL_EARTH", "EXTERNAL_WATER"):
        return "Ground"
    if b.external == "EXTERNAL_FIRE":
        return "Adiabatic"
    return "Outdoors"


def output(boundaries: list[Boundary], log: Log) -> list[OutSurface]:
    """The surfaces and sub surfaces of the processed boundaries, paired and named."""
    mirrored = mirror_pairs(boundaries, log)
    names = _Names()
    spaces: dict[int, list[Boundary]] = {}
    for b in boundaries:
        if not b.hosted:
            spaces.setdefault(b.space.key, []).append(b)
    bases = sorted((b for g in spaces.values() for b in g), key=lambda b: (b.space.key, b.id, b.piece, bool(b.fake)))

    pieces: dict[int, list[np.ndarray]] = {}
    for b in bases:
        if id(b) in mirrored and id(b.partner) in pieces:
            pieces[id(b)] = [p[::-1] for p in pieces[id(b.partner)]]
            continue
        cuts = _cut_loops(b, spaces[b.space.key], log)
        pieces[id(b)] = split_polygon(b.outer, cuts, b.normal) if cuts else [b.outer]
        if not pieces[id(b)]:
            log.note("surface entirely taken by openings", b.id)

    surfaces: list[OutSurface] = []
    of: dict[int, list[OutSurface]] = {}
    for b in bases:
        kind = b.surface_type
        for piece in pieces[id(b)]:
            s = OutSurface(names(_label(b, kind, b.space)), b.space, kind, _tuples(piece), b, _condition(b))
            surfaces.append(s)
            of.setdefault(id(b), []).append(s)

    # pair the pieces of corresponding boundaries by position
    done: set[int] = set()
    for b in bases:
        other = b.partner
        if other is None or id(b) in done:
            continue
        done |= {id(b), id(other)}
        mine, theirs = of.get(id(b), []), of.get(id(other), [])
        single = len(mine) == len(theirs) == 1
        order = []
        for i, x in enumerate(mine):
            frame = Frame(unit_normal(x.polygon), x.polygon[0])
            own = frame.to2d(x.polygon)
            for j, y in enumerate(theirs):  # pieces facing each other: how much of the smaller one is covered
                seen = TG.boolean_split_2d(_tuples(own), _tuples(frame.to2d(y.polygon)[::-1]), 1e-4)
                shared = sum(TG.area2d(p) for p in seen[0]) if seen else 0.0
                share = shared / max(min(area(x.polygon), area(y.polygon)), MIN_AREA)
                if single or share > 0.5:
                    order.append((-shared, i, j))
        used_i, used_j = set(), set()
        for _shared, i, j in sorted(order):
            if i in used_i or j in used_j:
                continue
            used_i.add(i)
            used_j.add(j)
            x, y = mine[i], theirs[j]
            x.condition = y.condition = "Surface"
            x.other, y.other = y.name, x.name
            x.air_wall = y.air_wall = b.virtual or other.virtual
        for s in [x for i, x in enumerate(mine) if i not in used_i] + [
            y for j, y in enumerate(theirs) if j not in used_j
        ]:
            s.condition = "Adiabatic"
            log.add("part of a paired surface without counterpart made adiabatic", s.boundary.id)
    for s in surfaces:
        if s.boundary.virtual and s.condition != "Surface":
            log.add("virtual boundary without a space behind it exported as an ordinary surface", s.boundary.id)

    surfaces += _sub_surfaces(bases, of, mirrored, names, log)
    return surfaces


def _sub_surfaces(bases, of, mirrored, names, log) -> list[OutSurface]:
    """The sub surfaces of the base surfaces, with matching ones on both sides of interior pairs."""
    subs: list[OutSurface] = []
    on_base: dict[str, list[OutSurface]] = {}
    by_name = {s.name: s for group in of.values() for s in group}

    def create(child: Boundary, base: OutSurface, polygon) -> OutSurface:
        """A new sub surface of `base`."""
        s = OutSurface(
            names(_label(child, child.surface_type, base.space)),
            base.space,
            child.surface_type,
            _tuples(polygon),
            child,
            parent=base.name,
        )
        subs.append(s)
        on_base.setdefault(base.name, []).append(s)
        return s

    def free_parts(polygon: np.ndarray, base: OutSurface, normal) -> list[np.ndarray]:
        """The parts of a polygon not overlapping a sub surface already on the base surface."""
        frame = Frame(normal, base.polygon[0])
        parts = [polygon]
        for s in on_base.get(base.name, []):
            taken = loop(s.polygon)
            q = frame.to2d(taken)
            kept = []
            for part in parts:
                own = frame.to2d(part)
                c = own.mean(axis=0)
                shrunk = c + (own - c) * 0.995
                if not (_edges_cross(shrunk, q) or inside2d(shrunk, q).any() or inside2d(q, shrunk).any()):
                    kept.append(part)
                    continue
                for rest in split_polygon(part, [frame.project(taken)], normal):
                    kept += fit_sub_surface(rest, loop(base.polygon), normal)
            parts = kept
        return parts

    for b in bases:
        surfaces = of.get(id(b), [])
        for child in sorted(b.children, key=lambda c: (c.id, c.piece)):
            placed = False
            for base in surfaces:
                for part in fit_sub_surface(child.outer, loop(base.polygon), b.normal):
                    placed = True
                    free = free_parts(part, base, b.normal)
                    if len(free) != 1 or free[0] is not part:
                        log.add("overlapping sub surfaces trimmed", child.id)
                    for rest in free:
                        create(child, base, rest)
                    if len(child.outer) > MAX_EXACT and len(free) == 1 and len(free[0]) == 4:
                        log.note("outline with many corners replaced by a rectangle of the same area", child.id)
            if not placed:
                log.add("hosted boundary outside its host, skipped", child.id)

    # interior pairs need the same sub surfaces on both sides
    paired: set[str] = set()
    for s in list(subs):
        base = by_name[s.parent]
        if base.condition != "Surface" or s.name in paired or s not in subs:
            continue
        twin = by_name[base.other]
        wanted = centroid(s.polygon)
        candidates = [x for x in on_base.get(twin.name, []) if x.name not in paired]
        partner = s.boundary.partner
        candidates.sort(key=lambda x: (x.boundary is not partner, float(np.linalg.norm(centroid(x.polygon) - wanted))))
        reach = max(0.5, s.boundary.parent.element.thickness + 0.25 if s.boundary.parent.element else 0.5)
        other = None
        if candidates:
            x = candidates[0]
            offset = centroid(x.polygon) - wanted
            lateral = np.linalg.norm(offset - (offset @ s.boundary.normal) * s.boundary.normal)
            if lateral <= reach and abs(area(x.polygon) - area(s.polygon)) <= 0.2 * area(s.polygon):
                other = x
        if other is not None and id(base.boundary) in mirrored:
            other.polygon = s.polygon[::-1]
        if other is None:
            fitted = fit_sub_surface(loop(s.polygon)[::-1], loop(twin.polygon), twin.boundary.normal)
            if (
                len(fitted) == 1
                and area(fitted[0]) > 0.5 * area(s.polygon)
                and (
                    len(free_parts(fitted[0], twin, twin.boundary.normal)) == 1
                    and free_parts(fitted[0], twin, twin.boundary.normal)[0] is fitted[0]
                )
            ):
                polygon = s.polygon[::-1] if id(base.boundary) in mirrored else fitted[0]
                other = create(s.boundary, twin, polygon)
                log.note("sub surface mirrored onto the other side of an interior surface", s.boundary.id)
        if other is None:
            log.add("sub surface of an interior surface has no room on the other side, skipped", s.boundary.id)
            subs.remove(s)
            on_base[base.name].remove(s)
            continue
        s.other, other.other = other.name, s.name
        paired |= {s.name, other.name}
    for s in subs:
        condition = by_name[s.parent].condition
        if condition in ("Adiabatic", "Ground"):
            log.add(f"sub surface on a {condition} surface (EnergyPlus does not accept it)", s.boundary.id)
    return subs


# --- the whole pipeline -------------------------------------------------------------------------


def clean(boundaries: list[Boundary], log: Log) -> list[Boundary]:
    """Simplified copies of the loops; boundaries without area are dropped."""
    out = []
    for b in boundaries:
        outer = simplify(loop(b.outer)) if len(b.outer) >= 3 else loop(b.outer)
        if len(outer) < 3 or area(outer) < MIN_AREA:
            log.add("boundary too small, ignored", b.id)
            continue
        b.outer = outer
        b.inner = [h for h in (simplify(loop(x)) for x in b.inner) if len(h) >= 3 and area(h) >= MIN_AREA]
        if b.virtual is False and b.element is not None and b.element.kind == "virtual":
            b.virtual = True
        if b.element is None and not b.virtual:
            log.add("physical boundary without building element", b.id)
        out.append(b)
    return out


def check_coverage(boundaries: list[Boundary], log: Log):
    """Report spaces whose boundaries cover much less than the surface of their solid (the shell stays open)."""
    covered: dict[int, float] = {}
    for b in boundaries:
        if not b.hosted:
            covered[b.space.key] = covered.get(b.space.key, 0.0) + b.area
    spaces = {b.space.key: b.space for b in boundaries}
    for key, value in covered.items():
        total = sum(area(f) for f in spaces[key].faces)
        if total and value < 0.95 * total:
            log.add("space boundaries cover less than 95 % of the space surface (open shell)", key)


def process(
    boundaries: list[Boundary],
    elements: dict[int, Element] | None = None,
    ground: Ground | None = None,
    options: Options | None = None,
    log: Log | None = None,
    progress: Callable[[float, str], None] | None = None,
) -> list[OutSurface]:
    """Run all steps (see the module docstring) on freshly read boundaries, which are modified.

    Args:
        boundaries: The boundaries of all spaces.
        elements: Element key -> element, hosts included (used for fake hosts).
        ground: The ground, for the external earth detection.
        options: Choices of the run.
        log: Collects the messages.
        progress: Callback receiving a fraction and a text.

    Returns:
        The surfaces and sub surfaces.
    """
    options = options or Options()
    log = log or Log()
    ground = ground or Ground()
    elements = dict(elements or {})
    for b in boundaries:
        if b.element is not None:
            elements.setdefault(b.element.key, b.element)
    step = itertools.count()

    def report(text):
        """Advance the progress."""
        if progress:
            progress(0.2 + 0.6 * next(step) / 9, text)

    report("fitting boundaries to their spaces")
    items = clean(list(boundaries), log)
    fit_to_spaces(items, log)
    for b in items:
        b.hosted = b.kind in _HOSTED_KINDS
    remove_repeated(items, log)
    remove_duplicates(items, log)
    report("relating boundaries")
    apply_file_links(items, log)
    match_corresponding(items, 0.001, 1.0)
    report("hosted boundaries")
    associate_hosts(items, log)
    guess_hosts(items, elements, log)
    embed_inner_boundaries(items, log)
    match_corresponding(items, 0.05, 0.2)  # before merging: pieces facing different spaces must stay apart
    if options.merge:
        report("merging split boundaries")
        merge_split_boundaries(items, log)
    match_corresponding(items, 0.001, 1.0)
    match_corresponding(items, 0.05, 0.2)
    match_across_voids(items, log)
    resolve_unmatched(items, log)
    report("curtain walls and hosted boundaries")
    curtain_walls(items, log)
    make_hosted_coplanar(items, log)
    cut_overlaps(items, log)
    check_coverage(items, log)
    for b in items:
        b.surface_type = surface_type(b)
    if options.earth:
        report("ground contact")
        detect_earth(items, ground, log)
    report("positioning and rejoining")
    place(items, options, log)
    report("building surfaces")
    return output(items, log)


def shell_volume(surfaces: list[OutSurface]) -> float:
    """Volume enclosed by the base surfaces of one space (exact when the shell is closed)."""
    base = [loop(s.polygon) for s in surfaces if not s.parent]
    if not base:
        return 0.0
    origin = np.mean([centroid(p) for p in base], axis=0)
    return float(sum((centroid(p) - origin) @ newell(p) for p in base) / 6.0)
