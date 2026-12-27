"""IFC geometry as numpy polygons: curves, boundary surfaces, element solids and 2D polygon helpers.

Polygons are lists of (x, y, z) tuples without a repeated closing point, as in `core.geom.geometry`.
Functions taking IFC curve / surface entities read raw attributes (project units); `surface_faces` and the
element functions return metres.
"""

from __future__ import annotations

import itertools
import math

import numpy as np

from ...core.geom import geometry as G
from ...core.geom import tools_geometry as TG
from .source import IfcData, placement_matrix

ARC_STEP = math.radians(15)  # arcs are sampled into segments no longer than this angle


# --- placements ------------------------------------------------------------------------


def transform(points, matrix) -> list[tuple]:
    """Points (2D or 3D) moved by a 4x4 matrix."""
    if not len(points):
        return []
    p = np.zeros((len(points), 3))
    arr = np.asarray(points, dtype=float)
    p[:, : arr.shape[1]] = arr
    m = np.asarray(matrix, dtype=float)
    return [tuple(v) for v in (p @ m[:3, :3].T + m[:3, 3]).tolist()]


def axis_matrix(data: IfcData, placement) -> np.ndarray:
    """4x4 matrix (project units) of an IfcAxis2Placement2D/3D, identity for None."""
    return placement_matrix(data.ifc, placement)


# --- curves ----------------------------------------------------------------------------


def _arc(a, b, c) -> list[np.ndarray]:
    """Samples of the circular arc from `a` through `b` to `c` (2D or 3D), end points included."""
    a, b, c = (np.asarray(p, dtype=float) for p in (a, b, c))
    ab, ac = b - a, c - a
    d00, d01, d11 = ab @ ab, ab @ ac, ac @ ac
    den = 2 * (d00 * d11 - d01 * d01)
    if abs(den) < 1e-12 * max(d00 * d11, 1e-12):
        return [a, b, c]  # collinear
    s = (d11 * (d00 - d01)) / den
    t = (d00 * (d11 - d01)) / den
    centre = a + s * ab + t * ac
    u = a - centre
    radius = np.linalg.norm(u)
    u = u / radius
    # second in-plane axis, pointing from `a` towards `b`
    v = (b - centre) - ((b - centre) @ u) * u
    if np.linalg.norm(v) < 1e-12:
        v = -((c - centre) - ((c - centre) @ u) * u)
    v = v / np.linalg.norm(v)

    def angle(p):
        """Angle of `p` in the (u, v) frame, in [0, 2 pi)."""
        return math.atan2((p - centre) @ v, (p - centre) @ u) % (2 * math.pi)

    end = angle(c)
    if end < angle(b):
        end += 2 * math.pi
    n = max(2, math.ceil(end / ARC_STEP))
    return [centre + radius * (math.cos(end * i / n) * u + math.sin(end * i / n) * v) for i in range(n + 1)]


def _trimmed(data: IfcData, curve) -> list[np.ndarray]:
    """Samples of an IfcTrimmedCurve over a line or a circle."""
    basis = curve.BasisCurve
    sense = curve.SenseAgreement is not False

    def pick(trims):
        """(point, parameter) of one trim, either may be None."""
        point = param = None
        for t in trims:
            if hasattr(t, "is_a") and t.is_a("IfcCartesianPoint"):
                point = np.array(t.Coordinates, dtype=float)
            else:
                param = float(getattr(t, "wrappedValue", t))
        if curve.MasterRepresentation == "PARAMETER" and param is not None:
            point = None
        return point, param

    (p1, t1), (p2, t2) = pick(curve.Trim1), pick(curve.Trim2)
    if basis.is_a("IfcLine"):
        start = np.array(basis.Pnt.Coordinates, dtype=float)
        direction = np.array(basis.Dir.Orientation.DirectionRatios, dtype=float)
        direction = direction / np.linalg.norm(direction) * float(basis.Dir.Magnitude)
        return [p if p is not None else start + t * direction for p, t in ((p1, t1), (p2, t2))]
    if basis.is_a("IfcCircle"):
        m = axis_matrix(data, basis.Position)
        r = float(basis.Radius)
        angle_unit = data.ifc.util.unit.calculate_unit_scale(data.file, "PLANEANGLEUNIT")
        dim = len(basis.Position.Location.Coordinates)

        def angle(point, param):
            """Trim angle in radians."""
            if point is None:
                return param * angle_unit
            local = np.linalg.inv(m) @ np.array([*point, *([0.0] * (3 - len(point))), 1.0])
            return math.atan2(local[1], local[0])

        a1, a2 = angle(p1, t1), angle(p2, t2)
        span = (a2 - a1) % (2 * math.pi) if sense else -((a1 - a2) % (2 * math.pi))
        if abs(span) < 1e-9:
            span = 2 * math.pi if sense else -2 * math.pi
        n = max(2, math.ceil(abs(span) / ARC_STEP))
        out = []
        for i in range(n + 1):
            a = a1 + span * i / n
            q = m @ np.array([r * math.cos(a), r * math.sin(a), 0.0, 1.0])
            out.append(q[:dim])
        return out
    raise ValueError(f"trimmed {basis.is_a()} is not supported")


def _curve(data: IfcData, curve) -> list[np.ndarray]:
    """Samples along a bounded curve, end point included."""
    if curve.is_a("IfcPolyline"):
        return [np.array(p.Coordinates, dtype=float) for p in curve.Points]
    if curve.is_a("IfcIndexedPolyCurve"):
        coords = np.array(curve.Points.CoordList, dtype=float)
        if not curve.Segments:
            return list(coords)
        out: list[np.ndarray] = []
        for segment in curve.Segments:
            ids = [i - 1 for i in segment.wrappedValue]
            if segment.is_a("IfcArcIndex"):
                pts = _arc(*coords[ids])
            else:
                pts = list(coords[ids])
            out += pts[1:] if out else pts
        return out
    if curve.is_a("IfcCompositeCurve"):
        out = []
        for segment in curve.Segments:
            pts = _curve(data, segment.ParentCurve)
            if segment.SameSense is False:
                pts = pts[::-1]
            if out and np.linalg.norm(out[-1] - pts[0]) < 1e-6:
                pts = pts[1:]
            out += pts
        return out
    if curve.is_a("IfcTrimmedCurve"):
        return _trimmed(data, curve)
    if curve.is_a("IfcCircle"):
        m = axis_matrix(data, curve.Position)
        r, dim = float(curve.Radius), len(curve.Position.Location.Coordinates)
        n = math.ceil(2 * math.pi / ARC_STEP)
        return [
            (m @ [r * math.cos(2 * math.pi * i / n), r * math.sin(2 * math.pi * i / n), 0.0, 1.0])[:dim]
            for i in range(n + 1)
        ]
    raise ValueError(f"curve {curve.is_a()} is not supported")


def curve_points(data: IfcData, curve) -> list[tuple]:
    """Vertices (project units, 2D or 3D) along a curve; a closed curve repeats its first point at the end.

    Raises:
        ValueError: Unsupported curve class.
    """
    return [tuple(float(c) for c in p) for p in _curve(data, curve)]


def loop_points(data: IfcData, curve) -> list[tuple]:
    """Vertices of a closed curve without the repeated closing point and without coincident neighbours."""
    out: list[tuple] = []
    for p in curve_points(data, curve):
        if not out or math.dist(out[-1], p) > 1e-6:
            out.append(p)
    if len(out) > 1 and math.dist(out[0], out[-1]) <= 1e-6:
        out.pop()
    return out


# --- boundary surfaces ------------------------------------------------------------------


def surface_faces(data: IfcData, surface) -> list[tuple[list, list]]:
    """A connection geometry surface as faces ``[(outer loop, [inner loops])]`` in metres, in the surface's frame
    (for space boundaries: the local coordinates of the space).

    Handles IfcCurveBoundedPlane, IfcSurfaceOfLinearExtrusion (curved walls: one face per profile segment) and
    falls back to ifcopenshell's tessellation for anything else.

    Raises:
        ValueError: No polygon can be made of the surface.
    """
    scale = data.scale
    try:
        if surface.is_a("IfcCurveBoundedPlane"):
            m = axis_matrix(data, surface.BasisSurface.Position)

            def loop(curve):
                """One boundary curve in the surface frame, metres."""
                return [tuple(c * scale for c in p) for p in transform(loop_points(data, curve), m)]

            outer = loop(surface.OuterBoundary)
            inner = [loop(c) for c in (surface.InnerBoundaries or ())]
            if len(outer) >= 3:
                return [(outer, [i for i in inner if len(i) >= 3])]
        elif surface.is_a("IfcSurfaceOfLinearExtrusion"):
            m = axis_matrix(data, surface.Position)
            profile = curve_points(data, surface.SweptCurve.Curve)
            direction = np.array(surface.ExtrudedDirection.DirectionRatios, dtype=float)
            direction = direction / np.linalg.norm(direction) * float(surface.Depth)
            faces = []
            for a, b in itertools.pairwise(profile):
                a3, b3 = np.zeros(3), np.zeros(3)
                a3[: len(a)], b3[: len(b)] = a, b
                quad = transform([a3, b3, b3 + direction, a3 + direction], m)
                faces.append(([tuple(c * scale for c in p) for p in quad], []))
            if faces:
                return faces
    except (ValueError, RuntimeError, AttributeError):
        pass
    try:
        shape = data.ifc.geom.create_shape(data.ifc.geom.settings(), surface)
        geometry = getattr(shape, "geometry", shape)
        polys = G.faces_from_triangles(_triples(geometry.verts), list(geometry.faces))
    except Exception as e:
        raise ValueError(f"cannot read the surface {surface.is_a()}: {e}") from e
    if not polys:
        raise ValueError(f"cannot read the surface {surface.is_a()}")
    return [(p, []) for p in polys]


# --- element solids ---------------------------------------------------------------------


def _triples(flat) -> list[tuple]:
    """A flat coordinate list as (x, y, z) tuples."""
    return [tuple(flat[i : i + 3]) for i in range(0, len(flat), 3)]


def element_triangles(data: IfcData, element) -> tuple[np.ndarray, np.ndarray]:
    """(vertices (n, 3) in world metres, triangle indices (m, 3)) of an element's body.

    Raises:
        ValueError: The element has no geometry ifcopenshell can process.
    """
    if getattr(element, "Representation", None) is None:
        raise ValueError(f"{element.is_a()} #{element.id()} has no geometry")
    try:
        shape = data.ifc.geom.create_shape(data.geom_settings, element)
        v = np.array(shape.geometry.verts, dtype=float).reshape(-1, 3) - data.site_offset
        t = np.array(shape.geometry.faces, dtype=np.int64).reshape(-1, 3)
    except Exception as e:
        raise ValueError(f"{element.is_a()} #{element.id()}: {e}") from e
    if not len(t):
        raise ValueError(f"{element.is_a()} #{element.id()} has empty geometry")
    return v, t


def signed_volume(verts: np.ndarray, tris: np.ndarray) -> float:
    """Volume of a closed triangle mesh, negative when its faces point inwards."""
    c = verts.mean(axis=0)
    a, b, d = (verts[tris[:, i]] - c for i in range(3))
    return float(np.einsum("ij,ij->i", a, np.cross(b, d)).sum() / 6.0)


def solid_faces(data: IfcData, element) -> list[list[tuple]]:
    """Planar polygons of an element's solid, normals pointing out of it (holes in a face are dropped).

    Raises:
        ValueError: See `element_triangles`.
    """
    verts, tris = element_triangles(data, element)
    if signed_volume(verts, tris) < 0:
        tris = tris[:, ::-1]
    return G.faces_from_triangles([tuple(p) for p in verts.tolist()], tris.ravel().tolist())


def face_distance(data: IfcData, element) -> float:
    """Distance (m) between the two largest opposite faces of an element's body, 0 if there is none.

    The thickness of a slab or roof, also a sloped one, whose bounding box says nothing.
    """
    try:
        verts, tris = element_triangles(data, element)
    except (ValueError, RuntimeError):
        return 0.0
    a, b, c = (verts[tris[:, i]] for i in range(3))
    cross = np.cross(b - a, c - a)
    area = np.linalg.norm(cross, axis=1)
    keep = area > 1e-9
    if not keep.any():
        return 0.0
    normals = cross[keep] / area[keep, None]
    offsets = np.einsum("ij,ij->i", normals, a[keep])
    key = np.round(np.column_stack((normals, offsets)), 3)
    _planes, first, group = np.unique(key, axis=0, return_index=True, return_inverse=True)
    totals = np.bincount(group.ravel(), weights=area[keep])
    big = int(np.argmax(totals))
    opposite = np.flatnonzero(normals[first] @ normals[first[big]] < -0.999)
    if not len(opposite):
        return 0.0
    other = opposite[int(np.argmax(totals[opposite]))]
    return abs(float(offsets[first[big]] + offsets[first[other]]))


# --- polygon helpers --------------------------------------------------------------------


def frame(poly) -> tuple[tuple, tuple, tuple, tuple]:
    """(origin, u, v, normal) of the plane of a polygon."""
    n = G.polygon_normal_unit(poly)
    u, v = TG.basis(n)
    return tuple(poly[0]), u, v, n


def union_coplanar(polys, tol: float = 1e-3) -> tuple[list, list[list]] | None:
    """Union of coplanar polygons as (outer loop, [hole loops]), wound like the first polygon.

    Returns None when the union is not one connected region (the polygons cannot be merged).
    """
    if not polys:
        return None
    o, u, v, _n = frame(polys[0])
    flat = []
    for p in polys:
        q = TG.to2d(p, o, u, v)
        flat.append(q if TG.area2d(q) > 0 else q[::-1])
    segments = [s for q in flat for s in zip(q, q[1:] + q[:1])]
    verts, edges = TG.node_segments(segments, tol)
    kept = [
        face
        for face in TG.bounded_faces(verts, edges)
        if any(TG.point_in_polygon_2d(TG.interior_point(face), q) for q in flat)
    ]
    index = {p: i for i, p in enumerate(verts)}
    directed: set[tuple[int, int]] = set()
    for face in kept:
        ids = [index[p] for p in face]
        for a, b in zip(ids, ids[1:] + ids[:1]):
            if (b, a) in directed:
                directed.remove((b, a))
            else:
                directed.add((a, b))
    follow: dict[int, int] = {}
    for a, b in directed:
        if a in follow:
            return None  # regions touching in a point only
        follow[a] = b
    outers, holes = [], []
    while follow:
        start = next(iter(follow))
        loop, cur = [start], follow.pop(start)
        while cur != start:
            if cur not in follow:
                return None
            loop.append(cur)
            cur = follow.pop(cur)
        pts = [verts[i] for i in loop]
        (outers if TG.area2d(pts) > 0 else holes).append(pts)
    if len(outers) != 1:
        return None

    def lift(pts):
        """Plane coordinates back to a simplified 3D loop."""
        return G.simplify(
            [tuple(o[i] + a * u[i] + b * v[i] for i in range(3)) for a, b in pts],
            tol,
        )

    return lift(outers[0]), [lift(h) for h in holes]


def inset_within(sub, parent, margin: float = 0.01) -> list[tuple]:
    """`sub` with every vertex at least `margin` inside the outline of the coplanar `parent` polygon.

    OpenStudio sub surfaces reaching their base surface's border (doors, full height windows, curtain walls) are
    rejected or split the wall, so they are pulled in. Vertices already far enough inside are unchanged.
    """
    o, u, v, _n = frame(parent)
    outline = TG.to2d(parent, o, u, v)
    if TG.area2d(outline) < 0:
        outline = outline[::-1]
    points = [np.array(p) for p in TG.to2d(sub, o, u, v)]
    heights = [np.dot(np.subtract(p, o), _n) for p in sub]
    for _ in range(3):  # corners need one push per touching edge
        for a, b in zip(outline, outline[1:] + outline[:1]):
            a, b = np.array(a), np.array(b)
            edge = b - a
            length = np.linalg.norm(edge)
            if length < 1e-9:
                continue
            edge /= length
            inward = np.array([-edge[1], edge[0]])
            for i, p in enumerate(points):
                along = (p - a) @ edge
                across = (p - a) @ inward
                if -margin <= along <= length + margin and -margin < across < margin:
                    points[i] = p + (margin - across) * inward
    return [tuple(o[i] + q[0] * u[i] + q[1] * v[i] + h * _n[i] for i in range(3)) for q, h in zip(points, heights)]
