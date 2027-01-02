"""Outline maths of the geometry cleanup commands (pure python, no bpy).

A loop is a list of ``(x, y)`` points without a repeated end point. The functions that change an outline return one
new position per input vertex, so that everything standing on the outline (walls, roof) can follow it: vertices
that end up on the same position collapse.
"""

from __future__ import annotations

import itertools
import math

from .mesh2d_core import (
    _param,
    _VertexIndex,
    faces_from_segments,
    line_intersection,
    split_pinched,
    split_points,
)
from .tools_geometry import _seg_dist, area2d

PARALLEL = math.sin(math.radians(5.0))  # neighbour walls closer to parallel than this do not form a corner


def keyhole_loops(points, tol: float = 1e-3) -> list:
    """Split an outline that touches itself (a hole connected by a slit) into simple loops of point indices.

    The biggest loop (the outline) comes first. A simple outline gives one loop.
    """
    index = _VertexIndex(tol)
    first: dict = {}
    cycle = []
    for i, p in enumerate(points):
        k = index.get((p[0], p[1]))
        first.setdefault(k, i)
        if not cycle or cycle[-1] != k:
            cycle.append(k)
    loops = [[first[k] for k in loop] for loop in split_pinched(cycle)]
    loops.sort(key=lambda lp: -abs(area2d([tuple(points[i][:2]) for i in lp])))
    return loops


def largest_part(loop, tol: float = 1e-3) -> list:
    """New vertex positions that keep only the largest part of a self-intersecting outline.

    Vertices outside the largest part move to the intersection point where the outline leaves it.
    """
    n = len(loop)
    segs = [((*loop[i], 0.0), (*loop[(i + 1) % n], 0.0)) for i in range(n)]
    verts, cells, _ = faces_from_segments(segs, tol)
    if not cells:
        return list(loop)
    polys = [[(verts[i][0], verts[i][1]) for i in cell] for cell in cells]
    best = max(polys, key=lambda p: abs(area2d(p)))

    def corner(p):
        """The corner of the largest part at `p`, None if there is none."""
        return next((q for q in best if math.dist(p, q) <= 2 * tol), None)

    def on_border(p):
        """Whether `p` lies on the boundary of the largest part."""
        return any(_seg_dist(p, a, b) <= 2 * tol for a, b in zip(best, best[1:] + best[:1]))

    # the outline with the intersection points inserted; `source` = index of the input vertex, else None
    nodes: list = []
    for i, ((a, b), splits) in enumerate(zip(segs, split_points(segs, tol))):
        inner = sorted((t, p) for p in splits if tol < (t := _param(p, a, b)) * math.dist(a, b) < math.dist(a, b) - tol)
        nodes.append((loop[i], i))
        nodes += [(p, None) for _, p in inner]
    start = next((k for k, (p, _) in enumerate(nodes) if corner(p)), None)
    if start is None:
        return list(loop)
    out, anchor = list(loop), None
    for p, source in nodes[start:] + nodes[:start]:
        anchor = corner(p) or anchor
        if source is not None and not on_border(p):
            out[source] = anchor
    return out


def _corners(loop, tol: float) -> list:
    """Indices of the vertices where the outline changes direction."""
    keep = list(range(len(loop)))
    changed = True
    while changed and len(keep) > 3:
        changed = False
        for k, i in enumerate(keep):
            a, b, c = loop[keep[k - 1]], loop[i], loop[keep[(k + 1) % len(keep)]]
            if _seg_dist(b, a, c) <= tol:
                del keep[k]
                changed = True
                break
    return keep


def _cross(u, v) -> float:
    """2D cross product."""
    return u[0] * v[1] - u[1] * v[0]


def _direction(seg):
    """Unit vector of a segment."""
    (a, b), length = seg, math.dist(*seg)
    return ((b[0] - a[0]) / length, (b[1] - a[1]) / length)


def _parallel(a, b) -> bool:
    """Whether two segments are (anti)parallel."""
    return abs(_cross(_direction(a), _direction(b))) <= PARALLEL


def _offset(line, p) -> float:
    """Signed distance of `p` from the line through a segment (positive on its right)."""
    d = _direction(line)
    return _cross((p[0] - line[0][0], p[1] - line[0][1]), d)


def _heading(a, b) -> float:
    """Cosine of the angle between two segments."""
    return sum(x * y for x, y in zip(_direction(a), _direction(b)))


def _project(line, p):
    """Foot of `p` on the line through a segment."""
    a, b = line
    t = _param(p, a, b)
    return (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))


def remove_short(loop, distance: float, tol: float = 1e-3):
    """Remove the wall segments shorter than `distance`: ``(new vertex positions, number of segments removed)``.

    A U-shaped notch or bump not deeper than `distance` is projected onto the walls beside it, a narrower slot is
    closed. If the walls beside a slot or fin are not in line, its shorter side goes and the longer one is trimmed.
    A step between two parallel walls disappears by moving the inner wall out to the line of the outer one.
    Other neighbours of a short segment are lengthened until they meet in a corner. Collinear vertices do not end a
    segment. Outlines with fewer than 3 long segments are unchanged.
    """
    out = list(loop)
    corners = _corners(loop, tol)
    m = len(corners)
    ends = [(loop[corners[k]], loop[corners[(k + 1) % m]]) for k in range(m)]
    long = [k for k in range(m) if math.dist(*ends[k]) >= distance]
    if len(long) < 3 or len(long) == m:
        return out, 0
    ccw = 1 if area2d([tuple(p[:2]) for p in loop]) > 0 else -1

    def adjacent(i, j) -> bool:
        """Whether no short segment lies between the segments i and j."""
        return (j - i) % m == 1

    def collinear(i, j) -> bool:
        """Whether two segments run along the same line in the same direction."""
        a, b = ends[i], ends[j]
        return _parallel(a, b) and abs(_offset(a, b[0])) <= tol and _heading(a, b) > 0

    # narrow slots and fins (the two long sides of a U with a short bottom): both sides are removed when the walls
    # beside them are in line, else only the shorter one and the longer one is trimmed
    k = 0
    while k < len(long) and len(long) >= 4:
        a, i, j, b = (long[(k + d) % len(long)] for d in range(4))
        k += 1
        if adjacent(i, j) or not _parallel(ends[i], ends[j]) or _heading(ends[i], ends[j]) > 0:
            continue
        if collinear(a, b):
            drop = (i, j) if len(long) >= 5 else ()
        elif abs(_offset(ends[i], ends[j][0])) < distance:
            short, keep, beside = (i, j, a) if math.dist(*ends[i]) < math.dist(*ends[j]) else (j, i, b)
            drop = () if _parallel(ends[keep], ends[beside]) else (short,)
        else:
            continue
        if drop:
            long = [s for s in long if s not in drop]
            k = 0

    lines = {k: ends[k] for k in long}  # the line each long segment ends up on
    pairs = list(zip(long, long[1:] + long[:1]))
    # U shapes: the bottom is projected onto the walls on both sides of it
    for (i, k), (_, j) in zip(pairs, pairs[1:] + pairs[:1]):
        if adjacent(i, k) or adjacent(k, j) or not collinear(i, j):
            continue
        if _parallel(ends[i], ends[k]) and abs(_offset(ends[i], ends[k][0])) < distance:
            lines[k] = lines[i]
    # steps: the inner one of two parallel walls moves out to the outer one
    for i, j in pairs:
        if adjacent(i, j) or not _parallel(lines[i], lines[j]):
            continue
        if _heading(lines[i], lines[j]) < 0:
            continue
        step = ccw * _offset(lines[i], lines[j][0])
        if tol < step < distance:
            lines[i] = lines[j]
        elif -distance < step < -tol:
            lines[j] = lines[i]

    n, moved = len(loop), {}  # moved: corner -> new position
    removed = 0
    for i, j in pairs:
        first, last = (i + 1) % m, j  # the corners from the end of segment i to the start of segment j
        if adjacent(i, j) and lines[i] == ends[i] and lines[j] == ends[j]:
            continue
        (a, b), (c, d) = lines[i], lines[j]
        if not _parallel(lines[i], lines[j]):
            target = line_intersection(a, b, c, d)[0]
        else:
            p, q = loop[corners[first]], loop[corners[last]]
            target = ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)
            if abs(_offset(lines[i], c)) <= tol:
                target = _project(lines[i], target)
        removed += (j - i) % m - 1
        k = first
        while True:
            moved[k] = target
            if k == last:
                break
            v = (corners[k] + 1) % n
            while v != corners[(k + 1) % m]:  # collinear vertices on a removed segment
                out[v] = target
                v = (v + 1) % n
            k = (k + 1) % m
    for k, p in moved.items():
        out[corners[k]] = p
    for k in long:  # collinear vertices stay on their segment when it moved
        p, q = out[corners[k]], out[corners[(k + 1) % m]]
        v = (corners[k] + 1) % n
        while v != corners[(k + 1) % m] and math.dist(p, q) > tol:
            if k in moved or (k + 1) % m in moved:
                t = min(1.0, max(0.0, _param(loop[v], p, q)))
                out[v] = (p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1]))
            v = (v + 1) % n
    return out, removed


def changed(loop, new, tol: float = 1e-3) -> bool:
    """Whether any vertex moved."""
    return any(math.dist(p, q) > tol for p, q in itertools.zip_longest(loop, new))
