"""Geometry for surface matching and loose-geometry projection (numpy, ``mathutils`` CDT; no openstudio)."""

from __future__ import annotations

import itertools
import math

import numpy as np

from .geometry import (
    cross,
    dot,
    norm,
    point_in_polygon,
    polygon_area,
    polygon_centroid,
    polygon_is_valid,
    polygon_normal_unit,
    simplify,
    sub,
    unit,
)

# --- draw tool snapping / axis constraints ---------------------------------------------

WORLD_AXES = {"X": (1.0, 0.0, 0.0), "Y": (0.0, 1.0, 0.0), "Z": (0.0, 0.0, 1.0)}


def axis_in_plane(axis, normal, eps: float = 1e-3):
    """World axis projected onto the drawing plane as a unit vector, or None if (almost) perpendicular to it."""
    d = WORLD_AXES[axis]
    k = dot(d, normal)
    v = (d[0] - normal[0] * k, d[1] - normal[1] * k, d[2] - normal[2] * k)
    return unit(v) if norm(v) > eps else None


def _along(ref, direction, t):
    """The point `ref + direction * t`."""
    return (ref[0] + direction[0] * t, ref[1] + direction[1] * t, ref[2] + direction[2] * t)


def constrain_to_direction(p, ref, direction):
    """Closest point to p on the line through ref along the unit vector direction."""
    return _along(ref, direction, dot(sub(p, ref), direction))


def nearest_axis_direction(p, ref, normal):
    """In-plane world-axis direction best aligned with the move ref -> p (None if no axis lies in the plane)."""
    d = sub(p, ref)
    best, best_s = None, -1.0
    for a in WORLD_AXES:
        u = axis_in_plane(a, normal)
        if u is not None and abs(dot(d, u)) > best_s:
            best, best_s = u, abs(dot(d, u))
    return best


def snap_scalar(x: float, step: float) -> float:
    """Round `x` to a multiple of `step`; unchanged if `step` is not positive."""
    return round(x / step) * step if step > 0 else x


def snap_to_grid(p, step: float, plane_point, normal, ref=None, direction=None):
    """Snap p to a grid of `step`, keeping it on the drawing plane.

    With ref/direction (axis lock) the distance from ref along direction is snapped; otherwise the world
    coordinates are rounded and the result is projected back onto the plane (exact for axis-aligned planes).
    """
    if step <= 0:
        return tuple(p)
    if ref is not None and direction is not None:
        return _along(ref, direction, snap_scalar(dot(sub(p, ref), direction), step))
    q = (snap_scalar(p[0], step), snap_scalar(p[1], step), snap_scalar(p[2], step))
    k = dot(sub(q, plane_point), normal)
    return (q[0] - normal[0] * k, q[1] - normal[1] * k, q[2] - normal[2] * k)


# --- surface matching ------------------------------------------------------------------


class OverlapIndex:
    """Vectorised broad phase for "which polygons could overlap this one with the opposite orientation".

    Stores per polygon its unit normal, a point on its plane and its bounding box in numpy arrays, so one
    query is a few array operations over all polygons instead of a Python loop with polygon maths per pair.
    Ids are handed out in insertion order; polygons can be removed again. ``candidates`` is a conservative
    superset: facing normals (``dot <= -0.999``), plane distance and bounding boxes within a few ``tol``.
    """

    def __init__(self, tol: float = 1e-3, capacity: int = 64):
        """Create an empty index.

        Args:
            tol: Distance tolerance of the overlap test.
            capacity: Initial number of slots; the arrays grow as needed.
        """
        self.tol = tol
        self.size = 0
        self._n = np.zeros((capacity, 3))
        self._p0 = np.zeros((capacity, 3))
        self._lo = np.zeros((capacity, 3))
        self._hi = np.zeros((capacity, 3))
        self._alive = np.zeros(capacity, dtype=bool)

    def add(self, poly) -> int:
        """Add a polygon and return its index."""
        if self.size == len(self._n):
            grow = len(self._n)
            for name in ("_n", "_p0", "_lo", "_hi"):
                arr = getattr(self, name)
                setattr(self, name, np.concatenate((arr, np.zeros((grow, 3)))))
            self._alive = np.concatenate((self._alive, np.zeros(grow, dtype=bool)))
        i = self.size
        pts = np.asarray(poly, dtype=np.float64)
        self._n[i] = polygon_normal_unit(poly)
        self._p0[i] = pts[0]
        self._lo[i] = pts.min(axis=0)
        self._hi[i] = pts.max(axis=0)
        self._alive[i] = True
        self.size += 1
        return i

    def remove(self, i: int) -> None:
        """Exclude the polygon at index `i` from later queries."""
        self._alive[i] = False

    def candidates(self, i: int, after: int | None = None):
        """Ids of live polygons (greater than ``after``, default ``i``) that may face and overlap polygon ``i``."""
        lo = i + 1 if after is None else after + 1
        s = slice(lo, self.size)
        n, tol = self._n[s], 3.0 * self.tol
        m = self._alive[s] & (n @ self._n[i] <= -0.999)
        m &= np.abs((self._p0[s] - self._p0[i]) @ self._n[i]) <= tol
        m &= np.all(self._lo[s] <= self._hi[i] + tol, axis=1) & np.all(self._hi[s] >= self._lo[i] - tol, axis=1)
        return np.nonzero(m)[0] + lo


def match_surfaces(items, tol: float = 1e-3, area_rtol: float = 0.01):
    """Pair coincident surfaces of different spaces.

    items: iterable of (key, polygon, space). Two surfaces match when they lie in the same plane with
    opposite normals, have the same area and the same vertex set (within ``tol``). Each surface is used once.
    Returns a list of (key_a, key_b).
    """
    # reduce collinear/coincident points first so an extra vertex on an edge does not prevent a match
    prep = []
    index = OverlapIndex(tol)
    for k, p, s in items:
        if len(p) >= 3 and polygon_is_valid(p, tol):
            p = simplify(p, tol)
            prep.append((k, p, s, polygon_normal_unit(p), polygon_area(p), polygon_centroid(p)))
            index.add(p)
    pairs, used = [], set()
    for i, (ka, pa, sa, na, aa, ca) in enumerate(prep):
        if ka in used:
            continue
        for j in index.candidates(i):
            kb, pb, sb, nb, ab, cb = prep[j]
            if kb in used or sa == sb or dot(na, nb) > -0.999:
                continue
            if abs(dot(na, sub(cb, ca))) > tol or abs(aa - ab) > area_rtol * max(aa, ab):
                continue
            if all(any(norm(sub(p, q)) <= tol for q in pa) for p in pb) and all(
                any(norm(sub(p, q)) <= tol for q in pb) for p in pa
            ):
                pairs.append((ka, kb))
                used.update((ka, kb))
                break
    return pairs


# --- projecting loose geometry ---------------------------------------------------------


def basis(n):
    """Two unit vectors spanning the plane with normal `n`, with u x v = n."""
    a = (1.0, 0.0, 0.0) if abs(n[0]) < 0.9 else (0.0, 1.0, 0.0)
    u = unit(cross(n, a))
    return u, cross(n, u)  # u x v == n


def to2d(poly, o, u, v):
    """Coordinates of 3D points in the plane frame with origin `o` and axes `u`, `v`."""
    return [(dot(sub(p, o), u), dot(sub(p, o), v)) for p in poly]


def _to3d(poly, o, u, v):
    """Inverse of `to2d`: plane coordinates back to 3D points."""
    return [(o[0] + a * u[0] + b * v[0], o[1] + a * u[1] + b * v[1], o[2] + a * u[2] + b * v[2]) for a, b in poly]


def area2d(p):
    """Signed area of a 2D polygon, positive when counter-clockwise."""
    return 0.5 * sum(a[0] * b[1] - a[1] * b[0] for a, b in zip(p, p[1:] + p[:1]))


def is_convex(p, eps=1e-9) -> bool:
    """Whether a counter-clockwise 2D polygon is convex."""
    n = len(p)
    for i in range(n):
        a, b, c = p[i], p[(i + 1) % n], p[(i + 2) % n]
        if (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0]) < -eps:
            return False
    return True


def _clip_convex(subject, clip, eps=1e-9):
    """Sutherland-Hodgman; both polygons 2D counter-clockwise, `clip` convex."""
    out = subject
    for i, a in enumerate(clip):
        b = clip[(i + 1) % len(clip)]
        if not out:
            break

        def side(p, a=a, b=b):
            """Signed side of point `p` relative to the line a -> b (positive on the left)."""
            return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])

        inp, out = out, []
        for j, p in enumerate(inp):
            q = inp[(j + 1) % len(inp)]
            sp, sq = side(p), side(q)
            if sp >= -eps:
                out.append(p)
            if (sp >= -eps) != (sq >= -eps):
                t = sp / (sp - sq)
                out.append((p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])))
    return out


def project_polygon(loose, host, tol: float = 1e-3, min_area: float = 1e-6):
    """Project a loose polygon onto a host surface polygon.

    Returns the part of ``loose`` lying on ``host`` (3D, wound like the host so its normal points the same
    way), or None when it is not in the host's plane or does not overlap. If a concave host divides it, the
    largest part is returned.
    """
    if len(loose) < 3 or not polygon_is_valid(host, tol) or not polygon_is_valid(loose, tol):
        return None
    nh = polygon_normal_unit(host)
    if abs(dot(polygon_normal_unit(loose), nh)) < 0.999:
        return None
    o = polygon_centroid(host)
    if any(abs(dot(nh, sub(p, o))) > tol for p in loose):
        return None
    u, v = basis(nh)
    h2, l2 = to2d(host, o, u, v), to2d(loose, o, u, v)
    if area2d(l2) < 0:  # host is counter-clockwise about its own normal; wind the loose polygon alike
        l2.reverse()
    if is_convex(h2):
        res = _clip_convex(l2, h2)
    else:
        h3 = [(q[0], q[1], 0.0) for q in h2]
        low, high = ([f(p[i] for p in l2) + d for i in (0, 1)] for f, d in ((min, tol), (max, -tol)))
        # an edge of the host may run through the polygon, though all corners are inside (a notch)
        crossed = any(
            all(min(a[i], b[i]) < high[i] and max(a[i], b[i]) > low[i] for i in (0, 1))
            for a, b in zip(h2, h2[1:] + h2[:1])
        )
        res = l2 if all(point_in_polygon((p[0], p[1], 0.0), h3, (0, 0, 1), tol) for p in l2) else None
        if res is None:
            parts = boolean_split_2d(l2, h2, tol, min_area)
            res = max(parts[0], key=lambda p: abs(area2d(p)), default=[]) if parts else []
        elif crossed:
            parts = boolean_split_2d(l2, h2, tol, min_area)
            if parts is None:  # it fills a notch: all corners are on the edge, nothing is inside
                res = []
            elif parts[1]:
                res = max(parts[0], key=lambda p: abs(area2d(p)), default=[])
        elif not _pip2d(_interior_point(l2), h2):
            res = []  # the same with a notch exactly as large
    if len(res) < 3 or abs(area2d(res)) < min_area:
        return None
    return _to3d(res, o, u, v)


def auto_subsurface_type(projected, host, host_type: str, default: str = "FixedWindow", tol: float = 1e-3) -> str:
    """Sub surface type for ``projected`` (the part of a loose polygon on ``host``):
    Skylight on a roof, Door when it touches the bottom edge of a wall, else ``default``."""
    if host_type == "RoofCeiling":
        return "Skylight"
    if host_type == "Wall" and min(p[2] for p in projected) <= min(p[2] for p in host) + tol:
        return "Door"
    return default


# --- 2D boolean split (and / A not B / B not A, like Clipper2) -------------------------------


def _seg_dist(p, a, b) -> float:
    """Distance of a 2D point from the segment a-b."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    l2 = dx * dx + dy * dy
    t = 0.0 if l2 == 0 else min(1.0, max(0.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2))
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def seg_foot(p, a, b) -> tuple:
    """The point of the 2D segment a-b closest to `p`."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    l2 = dx * dx + dy * dy
    t = 0.0 if l2 == 0 else min(max(((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2, 0.0), 1.0)
    return (a[0] + t * dx, a[1] + t * dy)


def _seg_cross(a, b, c, d):
    """Intersection point of the 2D segments a-b and c-d, None if they are parallel or do not meet."""
    rx, ry, sx, sy = b[0] - a[0], b[1] - a[1], d[0] - c[0], d[1] - c[1]
    den = rx * sy - ry * sx
    if abs(den) < 1e-12:
        return None
    qx, qy = c[0] - a[0], c[1] - a[1]
    t, u = (qx * sy - qy * sx) / den, (qx * ry - qy * rx) / den
    if 0 <= t <= 1 and 0 <= u <= 1:
        return (a[0] + t * rx, a[1] + t * ry)
    return None


def _node(segs, tol):
    """Split segments at all mutual intersections / touching points; returns (vertices, edge set)."""
    splits = [[] for _ in segs]
    for i, (a, b) in enumerate(segs):
        x0, x1 = min(a[0], b[0]) - tol, max(a[0], b[0]) + tol
        y0, y1 = min(a[1], b[1]) - tol, max(a[1], b[1]) + tol
        for j in range(i + 1, len(segs)):
            c, d = segs[j]
            if (
                max(c[0], d[0]) < x0 or min(c[0], d[0]) > x1 or max(c[1], d[1]) < y0 or min(c[1], d[1]) > y1
            ):  # too far apart
                continue
            splits[i] += [p for p in (c, d) if _seg_dist(p, a, b) <= tol]
            splits[j] += [p for p in (a, b) if _seg_dist(p, c, d) <= tol]
            x = _seg_cross(a, b, c, d)
            if x:
                splits[i].append(x)
                splits[j].append(x)
    verts: list = []

    def vid(p):
        """Index of the vertex at `p`, adding it if no vertex lies within `tol`."""
        for k, q in enumerate(verts):
            if math.hypot(p[0] - q[0], p[1] - q[1]) <= tol:
                return k
        verts.append(p)
        return len(verts) - 1

    edges = set()
    for (a, b), sp in zip(segs, splits):
        dx, dy = b[0] - a[0], b[1] - a[1]
        ids = []
        for p in sorted([a, b] + sp, key=lambda p: (p[0] - a[0]) * dx + (p[1] - a[1]) * dy):
            k = vid(p)
            if not ids or ids[-1] != k:
                ids.append(k)
        edges.update((min(u, v), max(u, v)) for u, v in itertools.pairwise(ids))
    return verts, edges


def _cycles(verts, edges):
    """All face cycles (vertex indices) of a planar straight-line graph: counter-clockwise around a bounded face,
    clockwise around the outside of each connected part."""
    out: dict = {}
    for u, v in edges:
        out.setdefault(u, []).append(v)
        out.setdefault(v, []).append(u)
    for u, lst in out.items():
        lst.sort(key=lambda v, u=u: math.atan2(verts[v][1] - verts[u][1], verts[v][0] - verts[u][0]))
    seen, cycles = set(), []
    for u, nbrs in out.items():
        for v in nbrs:
            if (u, v) in seen:
                continue
            cyc, a, b = [], u, v
            while (a, b) not in seen:
                seen.add((a, b))
                cyc.append(a)
                lst = out[b]
                a, b = b, lst[lst.index(a) - 1]
            cycles.append(cyc)
    return cycles


def _bounded_faces(verts, edges):
    """Counter-clockwise face cycles (as point lists) of a planar straight-line graph."""
    faces = ([verts[k] for k in cyc] for cyc in _cycles(verts, edges))
    return [pts for pts in faces if area2d(pts) > 0]


def _pip2d(p, poly) -> bool:
    """Even-odd point-in-polygon test in 2D."""
    inside = False
    for a, b in zip(poly, poly[1:] + poly[:1]):
        if (a[1] > p[1]) != (b[1] > p[1]) and p[0] < a[0] + (p[1] - a[1]) / (b[1] - a[1]) * (b[0] - a[0]):
            inside = not inside
    return inside


def _interior_point(poly):
    """A point strictly inside a 2D polygon, taken from its widest horizontal scanline segment."""
    ys = sorted({p[1] for p in poly})
    _gap, y = max(((ys[i + 1] - ys[i], (ys[i] + ys[i + 1]) / 2) for i in range(len(ys) - 1)), default=(0, ys[0]))
    xs = sorted(
        a[0] + (y - a[1]) / (b[1] - a[1]) * (b[0] - a[0])
        for a, b in zip(poly, poly[1:] + poly[:1])
        if (a[1] > y) != (b[1] > y)
    )
    pairs = [(xs[i + 1] - xs[i], (xs[i] + xs[i + 1]) / 2) for i in range(0, len(xs) - 1, 2)]
    if not pairs:  # a sliver too flat to cross the scanline
        return (sum(p[0] for p in poly) / len(poly), y)
    return (max(pairs)[1], y)


# public names of the planar graph helpers (used by the IFC scripts)
node_segments = _node
bounded_faces = _bounded_faces
point_in_polygon_2d = _pip2d
interior_point = _interior_point


def _drop_collinear(poly, tol):
    """Remove collinear vertices from a 2D polygon."""
    return [(p[0], p[1]) for p in simplify([(x, y, 0.0) for x, y in poly], tol)]


def _slits(inner, outer):
    """Horizontal cuts from the left/right-most vertex of `inner` to the boundary of `outer`, so a polygon
    lying completely inside another does not leave the overlay disconnected."""
    out = []
    for p, sign in ((min(inner), -1), (max(inner), 1)):
        hits = []
        for c, d in zip(outer, outer[1:] + outer[:1]):
            if (c[1] - p[1]) * (d[1] - p[1]) <= 0 and c[1] != d[1]:
                x = c[0] + (p[1] - c[1]) / (d[1] - c[1]) * (d[0] - c[0])
                if (x - p[0]) * sign > 0:
                    hits.append(x)
        if hits:
            out.append((p, ((min if sign > 0 else max)(hits), p[1])))
    return out


def _on_boundary(p, poly, tol) -> bool:
    """Whether a point lies within `tol` of the polygon outline."""
    return min(_seg_dist(p, c, d) for c, d in zip(poly, poly[1:] + poly[:1])) <= tol


def _contained(inner, outer, tol) -> bool:
    """Every vertex and edge midpoint of `inner` is inside `outer` or on its boundary."""
    pts = list(inner) + [((p[0] + q[0]) / 2, (p[1] + q[1]) / 2) for p, q in zip(inner, inner[1:] + inner[:1])]
    return all(_pip2d(p, outer) or _on_boundary(p, outer, tol) for p in pts)


def _pinched(face, tol) -> bool:
    """True when the outline touches itself (a vertex visited twice), e.g. a vertex of the inner polygon on an
    edge of the outer one."""
    seen = []
    for p in face:
        if any(math.hypot(p[0] - q[0], p[1] - q[1]) <= tol for q in seen):
            return True
        seen.append(p)
    return False


def _touches_itself(face, tol) -> bool:
    """True when a vertex lies on an edge it does not belong to, e.g. two parts joined by a zero width corridor."""
    n = len(face)
    return any(
        _seg_dist(face[i], face[j], face[(j + 1) % n]) <= tol
        for i in range(n)
        for j in range(n)
        if j not in (i, i - 1) and (i or j != n - 1)
    )


def _conserves(res, a, b, tol) -> bool:
    """Whether the shared parts and the remainders add up to each of the two polygons."""
    for ring, only in ((a, res[1]), (b, res[2])):
        slack = tol * sum(math.dist(p, q) for p, q in zip(ring, ring[1:] + ring[:1]))
        if abs(sum(abs(area2d(f)) for f in res[0] + only) - abs(area2d(ring))) > slack:
            return False
    return True


_FALLBACK = object()


def _boolean_split_cdt(a, b, tol, min_area):
    """Overlay via Blender's constrained Delaunay triangulation (C++): it nodes the outlines and reports which
    input polygons contain each output region (``[0, 1]`` = A and B, ``[0]`` = A not B, ``[1]`` = B not A).
    Returns ``_FALLBACK`` when a region has a hole or touches itself, or the regions do not add up to the input
    polygons: the slit based fallback handles those."""
    from mathutils import Vector
    from mathutils.geometry import delaunay_2d_cdt

    na = len(a)
    verts, _e, faces, _ov, _oe, owners = delaunay_2d_cdt(
        [Vector(p) for p in (*a, *b)], [], [list(range(na)), list(range(na, na + len(b)))], 4, tol
    )
    res: tuple = ([], [], [])
    regions = []
    for face, own in zip(faces, owners):
        pts = [(verts[i][0], verts[i][1]) for i in face]
        if area2d(pts) < 0:
            pts.reverse()
        if not own or area2d(pts) < min_area:
            continue
        pts = _drop_collinear(pts, tol)
        if len(pts) < 3 or _pinched(pts, tol) or _touches_itself(pts, tol):
            return _FALLBACK
        regions.append(pts)
        res[0 if len(own) == 2 else 1 if own[0] == 0 else 2].append(pts)
    # a region lying inside another one leaves a hole that this output cannot express
    inner = [_interior_point(r) for r in regions]
    if any(i != j and _pip2d(inner[j], regions[i]) for i in range(len(regions)) for j in range(len(regions))):
        return _FALLBACK
    if not _conserves(res, a, b, tol):
        return _FALLBACK
    return res if res[0] else None


def boolean_split_2d(a, b, tol: float = 1e-3, min_area: float = 1e-6):
    """Overlay two simple counter-clockwise polygons: returns (and, a_not_b, b_not_a), each a list of
    counter-clockwise polygons, or None when they do not overlap. Vertices lying on the other polygon's edges
    are handled. Holes cannot be represented, so a polygon enclosing the other (or touching it from the inside
    at isolated points) is returned as several pieces."""
    try:
        res = _boolean_split_cdt(a, b, tol, min_area)
    except ImportError:  # no bpy: use the pure Python overlay
        res = _FALLBACK
    return _boolean_split_py(a, b, tol, min_area) if res is _FALLBACK else res


def _boolean_split_py(a, b, tol: float = 1e-3, min_area: float = 1e-6):
    """Pure Python overlay (O(s^2) noding), used for nested / pinched polygons and without bpy."""
    base = list(zip(a, a[1:] + a[:1])) + list(zip(b, b[1:] + b[:1]))
    nested = [(i, o) for i, o in ((b, a), (a, b)) if _contained(i, o, tol)]
    for with_slits in (False, True):
        segs = list(base)
        if with_slits:
            for inner, outer in nested:
                segs += [s for s in _slits(inner, outer) if not _on_boundary(s[0], outer, tol)]
        verts, edges = _node(segs, tol)
        res: tuple = ([], [], [])
        pinched = False
        for face in _bounded_faces(verts, edges):
            if area2d(face) < min_area:
                continue
            q = _interior_point(face)
            in_a, in_b = _pip2d(q, a), _pip2d(q, b)
            if in_a or in_b:
                res[0 if in_a and in_b else 1 if in_a else 2].append(_drop_collinear(face, tol))
                pinched = pinched or _pinched(face, tol)
        # a contained polygon strictly inside the other leaves a hole: that always needs the cuts
        strict = any(all(_pip2d(p, o) and not _on_boundary(p, o, tol) for p in i) for i, o in nested)
        if with_slits or not (pinched or strict):
            return res if res[0] else None
    return None


def split_overlap(pa, pb, tol: float = 1e-3, min_area: float = 1e-6):
    """Boolean split of two coplanar, oppositely oriented 3D polygons.

    Returns None when they do not overlap, else a dict with ``and_a``/``and_b`` (the shared region, wound like
    A resp. B, same order so ``and_a[k]`` faces ``and_b[k]``), ``a_only`` and ``b_only`` (the remainders).
    """
    if len(pa) < 3 or len(pb) < 3:
        return None
    # cheap rejects first (orientation, plane); the validity checks simplify both polygons and are far costlier
    na, nb = polygon_normal_unit(pa), polygon_normal_unit(pb)
    if dot(na, nb) > -0.999:
        return None
    if not polygon_is_valid(pa, tol) or not polygon_is_valid(pb, tol):
        return None
    o = polygon_centroid(pa)
    if any(abs(dot(na, sub(p, o))) > tol for p in pb):
        return None
    u, v = basis(na)
    a2, b2 = to2d(pa, o, u, v), to2d(pb, o, u, v)
    b2.reverse()  # B's normal is opposite: make it counter-clockwise in A's frame
    if area2d(a2) <= 0 or area2d(b2) <= 0:
        return None
    res = boolean_split_2d(a2, b2, tol, min_area)
    if res is None:
        return None

    both, a_only, b_only = res
    return {
        "and_a": [_to3d(p, o, u, v) for p in both],
        "and_b": [_to3d(p, o, u, v)[::-1] for p in both],
        "a_only": [_to3d(p, o, u, v) for p in a_only],
        "b_only": [_to3d(p, o, u, v)[::-1] for p in b_only],
    }


# --- intersect: cut a polygon where another polygon passes completely through it -------------------------


def _plane_of(poly):
    """Plane of a polygon as (unit normal, offset along the normal)."""
    n = polygon_normal_unit(poly)
    return n, dot(n, poly[0])


def cut_polygon_by_polygon(p, q, tol: float = 1e-3, min_area: float = 1e-6):
    """Split planar polygon ``p`` where the plane of polygon ``q`` cuts it AND ``q`` covers the whole cut.

    This is SketchUp's "intersect": an edge only divides a face when it runs from boundary to boundary, so a
    chord of ``p`` is only used where ``q`` spans all of it (a slab passing through a wall). Parallel polygons,
    partial overlaps and touching polygons leave ``p`` alone. Returns the list of pieces (``[p]`` if no cut).
    """
    p = [tuple(map(float, x)) for x in p]
    np_, _dp = _plane_of(p)
    nq, dq = _plane_of(q)
    if norm(cross(np_, nq)) < 1e-6:
        return [p]
    side = [dot(nq, x) - dq > tol for x in p]
    if all(side) or not any(side):
        return [p]
    d = unit(cross(np_, nq))
    # signed distance to q's plane for every vertex; crossings are inserted into a copy of the outline
    verts, crossings = [], []  # crossings: (t along the cut line, index in verts)
    n = len(p)
    for i in range(n):
        a, b = p[i], p[(i + 1) % n]
        verts.append(a)
        if side[i] != side[(i + 1) % n]:
            sa, sb = dot(nq, a) - dq, dot(nq, b) - dq
            k = sa / (sa - sb)
            x = (a[0] + k * (b[0] - a[0]), a[1] + k * (b[1] - a[1]), a[2] + k * (b[2] - a[2]))
            verts.append(x)
            crossings.append((dot(x, d), len(verts) - 1))
    crossings.sort()
    for c in range(0, len(crossings) - 1, 2):  # consecutive crossing pairs bound the inside of the polygon
        (t1, i1), (t2, i2) = crossings[c], crossings[c + 1]
        x1, x2 = verts[i1], verts[i2]
        if t2 - t1 <= tol:
            continue
        samples = [tuple(x1[j] + f * (x2[j] - x1[j]) for j in range(3)) for f in (0.0, 0.25, 0.5, 0.75, 1.0)]
        if not all(point_in_polygon(s, q, nq, tol) for s in samples):
            continue
        lo, hi = sorted((i1, i2))
        a_part = verts[lo : hi + 1]
        b_part = verts[hi:] + verts[: lo + 1]
        pieces = [simplify(a_part), simplify(b_part)]
        if any(len(x) < 3 or polygon_area(x) <= min_area for x in pieces):
            continue
        out = []
        for piece in pieces:  # further chords of a concave polygon are found again on the pieces
            out += cut_polygon_by_polygon(piece, q, tol, min_area)
        return out
    return [p]


def _plane_spans(poly, n, d0, d, tol):
    """Intervals along the direction `d` where the plane (unit normal `n`, offset `d0`) meets a polygon.

    An edge lying in the plane counts from either side, so a wall that ends at a roof meets it too."""
    s = [dot(n, x) - d0 for x in poly]
    spans = []
    for level in (tol, -tol):
        ts = []
        for i, a in enumerate(poly):
            j = (i + 1) % len(poly)
            if (s[i] > level) != (s[j] > level):
                k = min(1.0, max(0.0, s[i] / (s[i] - s[j])))
                ta, tb = dot(a, d), dot(poly[j], d)
                ts.append(ta + k * (tb - ta))
        ts.sort()
        spans += [x for x in zip(ts[::2], ts[1::2]) if x not in spans]
    return spans


def _without_bridges(verts, edges):
    """The edges with a different face on each side: loose ends and links between loops divide nothing."""
    face = {}
    for k, cyc in enumerate(_cycles(verts, edges)):
        face.update(((a, b), k) for a, b in zip(cyc, cyc[1:] + cyc[:1]))
    return {(a, b) for a, b in edges if face[a, b] != face[b, a]}


def _nearest_slit(p, sign, segs, tol):
    """Horizontal segment from `p` to the nearest of `segs` on its left (`sign` -1) or right (1), else None."""
    hits = []
    for c, d in segs:
        if (c[1] - p[1]) * (d[1] - p[1]) <= 0 and c[1] != d[1]:
            x = c[0] + (p[1] - c[1]) / (d[1] - c[1]) * (d[0] - c[0])
            if (x - p[0]) * sign > tol:
                hits.append(x)
    return (p, ((min if sign > 0 else max)(hits), p[1])) if hits else None


def _pinched_loop(cyc, verts):
    """(vertex, loop) of a hole that touches the outline of its face in one vertex, else None."""
    last = {}
    for i, k in enumerate(cyc):
        if k in last:
            for loop in (cyc[last[k] : i], cyc[i:] + cyc[: last[k]]):
                if area2d([verts[m] for m in loop]) < 0:
                    return k, loop
        last[k] = i
    return None


def _open_holes(verts, edges, tol):
    """Cuts from the holes of a planar graph to their surroundings, so that every face has one simple outline."""
    segs = [(verts[a], verts[b]) for a, b in edges]
    cycles = _cycles(verts, edges)
    outer = sorted(
        (c for c in cycles if area2d([verts[k] for k in c]) < 0), key=lambda c: area2d([verts[k] for k in c])
    )
    cuts = []
    for cyc in outer[1:]:  # the first one runs around the whole polygon, the others around separate loops
        pts = [verts[k] for k in cyc]
        cuts += [_nearest_slit(min(pts), -1, segs, tol), _nearest_slit(max(pts), 1, segs, tol)]
    if not cuts:
        for cyc in cycles:
            hit = _pinched_loop(cyc, verts) if area2d([verts[k] for k in cyc]) > 0 else None
            if hit:
                pts = [verts[k] for k in hit[1]]
                left = min(pts) != verts[hit[0]]
                cuts.append(_nearest_slit(min(pts) if left else max(pts), -1 if left else 1, segs, tol))
    return [c for c in cuts if c]


def cut_polygon_by_polygons(p, others, tol: float = 1e-3, min_area: float = 1e-6):
    """Split planar polygon ``p`` along the lines where the polygons ``others`` pass through or end at it.

    The lines count together: the walls of a shaft cut their outline out of a roof, and the two sides of a
    gable roof cut a wall along a bent line, though none of them spans ``p`` alone. Lines that enclose nothing
    are ignored. Holes cannot be represented, so the part around an enclosed piece is divided by extra cuts.
    Returns the pieces wound like ``p``, largest first (``[p]`` if there is no cut).
    """
    p = [tuple(map(float, x)) for x in p]
    n, d0 = _plane_of(p)
    if n == (0.0, 0.0, 0.0):
        return [p]
    # frame along the longest edge: the extra cuts then run parallel to it
    u = unit(max((sub(b, a) for a, b in zip(p, p[1:] + p[:1])), key=norm))
    u = unit(sub(u, tuple(dot(u, n) * c for c in n)))
    v = cross(n, u)
    o = p[0]
    ring = to2d(p, o, u, v)
    border = list(zip(ring, ring[1:] + ring[:1]))
    segs = []
    for q in others:
        nq, dq = _plane_of(q)
        line = cross(n, nq)
        s2 = dot(line, line)  # squared sine of the angle between the planes
        if s2 < 1e-12:
            continue
        d, c = unit(line), dot(n, nq)
        spans = _plane_spans(p, nq, dq, d, tol)
        if not spans:
            continue
        ka, kb = (d0 - dq * c) / s2, (dq - d0 * c) / s2
        base = tuple(ka * x + kb * y for x, y in zip(n, nq))  # the point of the line with parameter 0
        for lo, hi in itertools.product(spans, _plane_spans(q, n, d0, d, tol)):
            t1, t2 = max(lo[0], hi[0]), min(lo[1], hi[1])
            if t2 - t1 <= tol:
                continue
            a, b = to2d([_along(base, d, t1), _along(base, d, t2)], o, u, v)
            if not any(_seg_dist(a, *e) <= tol and _seg_dist(b, *e) <= tol for e in border):
                segs.append((a, b))
    if not segs:
        return [p]
    verts, edges = _node(border + segs, tol)
    edges = _without_bridges(verts, edges)
    for _ in range(len(verts)):  # each round opens at least one hole
        cuts = _open_holes(verts, edges, tol)
        if not cuts:
            break
        verts, edges = _node([(verts[a], verts[b]) for a, b in edges] + cuts, tol)
    pieces = [f for f in _bounded_faces(verts, edges) if area2d(f) > min_area]
    pieces = [f for f in (_drop_collinear(f, tol) for f in pieces) if len(f) > 2 and area2d(f) > min_area]
    if len(pieces) < 2:
        return [p]
    pieces.sort(key=area2d, reverse=True)

    def point(x):
        """The 3D point; corners of `p` keep their exact place."""
        k = min(range(len(ring)), key=lambda i: math.dist(x, ring[i]))
        return p[k] if math.dist(x, ring[k]) <= tol else _to3d([x], o, u, v)[0]

    return [[point(x) for x in f] for f in pieces]
