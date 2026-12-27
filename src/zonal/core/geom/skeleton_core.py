"""Hipped roofs from a footprint via the straight skeleton (wraps the vendored bpypolyskel; needs mathutils)."""

from __future__ import annotations

import functools
import math

from .mesh2d_core import line_intersection, polygon_area_xy, positive_boundary, split_pinched


class RoofError(Exception):
    """The straight skeleton could not be computed for a footprint."""


def offset_polygon(poly, distance: float):
    """Offset a counter-clockwise XY polygon outward (miter joins); 3D points, z kept. Negative = inward."""
    if distance == 0:
        return list(poly)
    n = len(poly)
    lines = []
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        ln = math.hypot(b[0] - a[0], b[1] - a[1])
        if ln == 0:
            continue
        nx, ny = (b[1] - a[1]) / ln, -(b[0] - a[0]) / ln  # outward = right of a CCW edge
        lines.append(((a[0] + nx * distance, a[1] + ny * distance), (b[0] + nx * distance, b[1] + ny * distance)))
    out = []
    for prev, cur in zip(lines[-1:] + lines[:-1], lines):
        hit = line_intersection(prev[0], prev[1], cur[0], cur[1])
        p = hit[0] if hit else cur[0]
        out.append((p[0], p[1], poly[0][2]))
    return out


def drop_collinear(poly, tol: float = 1e-6):
    """Remove vertices lying on the straight line between their neighbours (the skeleton needs real corners)."""
    pts = list(poly)
    changed = True
    while changed and len(pts) > 3:
        changed = False
        for i in range(len(pts)):
            a, b, c = pts[i - 1], pts[i], pts[(i + 1) % len(pts)]
            cross = (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
            if abs(cross) <= tol * max(1.0, math.hypot(c[0] - a[0], c[1] - a[1])):
                del pts[i]
                changed = True
                break
    return pts


def _weld(verts, faces, tol: float = 1e-5):
    """Merge vertices that coincide in XY (so at any pitch) and clean up the faces.

    Where many skeleton arcs meet in one point (a rounded apse) bpypolyskel returns that node several times, so faces
    repeat a point and can collapse to fewer than three. Faces pinched at a point are split, empty ones dropped.
    """
    unique: list = []
    index = []
    for v in verts:
        k = next((i for i, u in enumerate(unique) if math.dist(u[:2], v[:2]) <= tol), len(unique))
        if k == len(unique):
            unique.append(tuple(v))
        index.append(k)
    return unique, [loop for f in faces for loop in split_pinched([index[i] for i in f])]


def eaves_outline(poly, overhang: float):
    """``(outline, pockets)`` of a counter-clockwise footprint with the eaves moved outward.

    Where the overhang closes a narrow notch the moved edges cross: the crossed parts are cut off, and a notch that
    is closed only at its mouth leaves a pocket (a new hole).
    """
    loops = positive_boundary(offset_polygon(poly, overhang))
    outer = [loop for loop in loops if polygon_area_xy(loop) > 1e-8]
    if len(outer) != 1:
        raise RoofError("the overhang leaves no single outline")
    return outer[0], [loop for loop in loops if polygon_area_xy(loop) < -1e-8]


@functools.lru_cache(maxsize=32)
def _skeleton(outline: tuple, holes: tuple, overhang: float):
    """Roof with a 45 degree pitch: pitch and height only scale its z, so dragging them reuses the skeleton."""
    import mathutils

    from .bpypolyskel import polygonize

    poly = drop_collinear(outline)
    if polygon_area_xy(poly) < 0:
        poly.reverse()
    hs = []
    for h in holes:
        h = drop_collinear(h)
        if polygon_area_xy(h) > 0:
            h.reverse()  # holes run clockwise
        hs.append(h)
    if overhang:
        poly, pockets = eaves_outline(poly, overhang)
        poly = drop_collinear(poly)
        hs += [drop_collinear(h) for h in pockets]
    verts = [mathutils.Vector(p) for p in poly]
    info = []
    for h in hs:
        info.append((len(verts), len(h)))
        verts += [mathutils.Vector(p) for p in h]
    try:
        faces = polygonize(verts, 0, len(poly), info or None, tan=1.0)
    except Exception as e:
        raise RoofError(str(e) or type(e).__name__) from e
    return _weld(verts, faces)


def roof_faces(outline, holes=(), pitch_deg: float = 30.0, height: float = 0.0, overhang: float = 0.0):
    """Faces of a hipped roof over a horizontal footprint.

    `outline` / `holes` are lists of 3D points with the same z (any winding). With `height` > 0 the highest skeleton
    node reaches that height above the eaves, else the roof has the pitch `pitch_deg`. `overhang` moves the eaves
    outward. Returns ``(verts, faces)``: 3D tuples and index lists, counter-clockwise seen from above (normals up).
    Raises `RoofError` if the skeleton fails.
    """
    verts, faces = _skeleton(tuple(map(tuple, outline)), tuple(tuple(map(tuple, h)) for h in holes), overhang)
    z = outline[0][2]
    scale = height / max(v[2] - z for v in verts) if height > 0 else math.tan(math.radians(pitch_deg))
    return [(v[0], v[1], z + (v[2] - z) * scale) for v in verts], [list(f) for f in faces]
