"""Close gaps in floors, ceilings and roofs (pure python): their edges move onto the walls, which stay.

A piece that stops short of the walls of its room (or overshoots them) is widened to them; two pieces of one
plane with a strip between them meet halfway.
"""

from __future__ import annotations

import math

from ..geom.geometry import loop_sides, polygon_normal
from ..geom.geometry import unit as unit_vector
from ..geom.tools_geometry import area2d, boolean_split_2d
from .limits import GAP, ON, STEP, THIN, WALL
from .outlines import simplify_loop
from .wall_align import line_corners

_PARALLEL = math.cos(math.radians(5))


def _segment(a, b):
    """``(direction, length)`` of a plan segment."""
    length = math.dist(a, b)
    return ((b[0] - a[0]) / length, (b[1] - a[1]) / length), length


def _beside(edge, a, b):
    """Signed distance of the segment a-b from a piece edge (positive: outwards), or None if it is not beside it."""
    (ux, uy), length = edge["dir"], edge["length"]
    (vx, vy), _ = _segment(a, b)
    if abs(ux * vx + uy * vy) < _PARALLEL:
        return None
    ax, ay = edge["a"]
    ends = [((p[0] - ax) * ux + (p[1] - ay) * uy, (p[0] - ax) * uy - (p[1] - ay) * ux) for p in (a, b)]
    low, high = sorted(ends)
    start, end = max(0.0, low[0]), min(length, high[0])
    if end - start <= min(0.1, 0.5 * length):
        return None
    t = ((start + end) / 2 - low[0]) / (high[0] - low[0])
    return low[1] + t * (high[1] - low[1])


def _edges(ring) -> list:
    """Edge records of a counter-clockwise plan ring."""
    out = []
    for a, b in loop_sides(ring):
        d, length = _segment(a, b)
        offset = a[0] * -d[1] + a[1] * d[0]
        out.append({"a": a, "b": b, "dir": d, "length": length, "line": ((-d[1], d[0]), offset, None)})
    return out


def _target(edge, walls, others, gap: float):
    """The line an edge of a piece moves to, or None: a wall next to it, else halfway to a facing piece.

    A wall beyond the facing piece does not count: the edge would cross that piece.
    """
    facing = None
    for other in others:
        if edge["dir"][0] * other["dir"][0] + edge["dir"][1] * other["dir"][1] > -_PARALLEL:
            continue
        away = _beside(edge, other["a"], other["b"])
        if away is not None and -ON <= away <= gap and (facing is None or away < facing):
            facing = away
    best = None
    for a, b in walls:
        away = _beside(edge, a, b)
        if away is None or abs(away) > gap or (facing is not None and away > facing + ON):
            continue
        if best is None or abs(away) < abs(best):
            best = away
    if best is None and facing is not None:
        best = facing / 2
    if best is None or abs(best) <= ON:
        return None
    (nx, ny), offset, _ = edge["line"]
    return (nx, ny), offset - best, None  # the normal of a ccw edge points inwards


def _plane(poly):
    """``(normal, offset)`` of a face."""
    n = unit_vector(polygon_normal(poly))
    return n, sum(n[i] * poly[0][i] for i in range(3))


def _widened(poly, walls, others, gap: float):
    """The face with its edges moved, or None if it stays as it is."""
    normal, offset = _plane(poly)
    ring = _ring(poly)
    flipped = area2d([(p[0], p[1]) for p in poly]) < 0
    edges = _edges(ring)
    moved = False
    for edge in edges:
        if line := _target(edge, walls, others, gap):
            edge["line"], moved = line, True
    if not moved:
        return None
    for i, edge in enumerate(edges):  # edges on one line share a key, so their corner stays where it is
        (nx, ny), c, _ = edge["line"]
        edge["line"] = ((nx, ny), c, (round(math.atan2(ny, nx), 3), round(c, 2)))
    out = simplify_loop(line_corners(edges, gap), THIN)
    before, after = area2d(ring), area2d(out) if out else 0.0
    if not 0.9 * before <= after <= 1.6 * before:
        return None
    if flipped:
        out.reverse()
    return [(x, y, (offset - normal[0] * x - normal[1] * y) / normal[2]) for x, y in out]


def _trimmed(ring, others):
    """The counter-clockwise ring without what the other rings cover, or None if that leaves no single piece."""
    for other in others:
        res = boolean_split_2d(ring, other)
        if res is None or sum(abs(area2d(r)) for r in res[0]) <= 1e-4:
            continue
        if len(res[1]) != 1:
            return None
        ring = res[1][0]
    return ring


def _ring(poly) -> list:
    """Counter-clockwise plan ring of a face, without repeated points (coordinates far from the origin round)."""
    ring = [(p[0], p[1]) for i, p in enumerate(poly) if math.dist(p[:2], poly[i - 1][:2]) > 1e-6]
    return ring if area2d(ring) >= 0 else ring[::-1]


def close_roof_gaps(rooms: dict, gap: float = GAP, only=None) -> dict:
    """Widen floors, ceilings and roofs to the walls of their room.

    Args:
        rooms: Room name -> its surface polygons, normals pointing out of the room.
        gap: Gaps up to this width are closed.
        only: Rooms to work on; all if None.

    Returns:
        Room name -> {index of a face: its new polygon} for the faces that changed.
    """
    result: dict = {}
    for name, faces in rooms.items():
        if only is not None and name not in only:
            continue
        walls, pieces = [], []
        for i, f in enumerate(faces):
            n, offset = _plane(f)
            if n == (0.0, 0.0, 0.0):
                continue
            if abs(n[2]) <= WALL:
                ordered = sorted(f, key=lambda p: p[1] * n[0] - p[0] * n[1])
                a, b = ordered[0][:2], ordered[-1][:2]
                if math.dist(a, b) > 0.05:
                    walls.append((a, b, min(p[2] for p in f), max(p[2] for p in f)))
            elif len(_ring(f)) >= 3:
                pieces.append((i, f, n, offset, _edges(_ring(f))))
        rings = {i: _ring(f) for i, f, *_ in pieces}  # as they are now, widened ones included
        for i, f, n, offset, _ in pieces:
            low, high = min(p[2] for p in f), max(p[2] for p in f)
            beside = [(a, b) for a, b, z0, z1 in walls if z0 - STEP <= high and z1 + STEP >= low]
            level = [
                (j, found)
                for j, _, m, d, found in pieces
                if j != i and abs(d - offset) <= 0.02 and sum(n[k] * m[k] for k in range(3)) > 0.999
            ]
            new = _widened(f, beside, [e for _, found in level for e in found], gap)
            if not new:
                continue
            ring = _trimmed(_ring(new), [rings[j] for j, _ in level])
            if ring is None or area2d(ring) <= area2d(rings[i]) + 1e-4:
                continue
            rings[i] = ring
            if area2d([(p[0], p[1]) for p in f]) < 0:
                ring = ring[::-1]
            result.setdefault(name, {})[i] = [(x, y, (offset - n[0] * x - n[1] * y) / n[2]) for x, y in ring]
    return result
