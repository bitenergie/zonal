"""Walls that are below ground only in their lower part (pure python, no bpy)."""

from __future__ import annotations

import math

from ..geom.geometry import polygon_normal_unit
from ..geom.tools_geometry import cut_polygon_by_polygon

_FACING = 0.9  # cosine of the largest angle between a wall and the ground wall it replaces
_COVERED = 0.5  # share of the length of a wall that ground walls must have


def split_at_ground(wall, grounds, reach: float, least: float):
    """``(pieces below ground, pieces above)`` of a wall, None if it is not in both or not known.

    The ground ends where the ground walls (polygons) next to it end; `wall` may be up to `reach` away from them.
    Parts lower than `least`, such as the slab above a basement, are not cut off.
    """
    n = polygon_normal_unit(wall)
    size = math.hypot(n[0], n[1])
    if size < 0.9:
        return None
    along = (-n[1] / size, n[0] / size)
    places = [p[0] * along[0] + p[1] * along[1] for p in wall]
    start, end = min(places), max(places)
    beside: dict = {}  # top of the ground walls -> the length they share with the wall
    for ground in grounds:
        m = polygon_normal_unit(ground)
        if n[0] * m[0] + n[1] * m[1] < _FACING or abs(sum(m[i] * (wall[0][i] - ground[0][i]) for i in (0, 1))) > reach:
            continue
        own = [p[0] * along[0] + p[1] * along[1] for p in ground]
        shared = min(end, max(own)) - max(start, min(own))
        if shared > 0:
            top = round(max(p[2] for p in ground), 3)
            beside[top] = beside.get(top, 0.0) + shared
    if not beside or sum(beside.values()) < _COVERED * (end - start):
        return None
    level = max(beside, key=lambda z: (beside[z], z))
    low, high = min(p[2] for p in wall), max(p[2] for p in wall)
    if high - level < least:
        return None
    if level - low < least:
        return [], [wall]
    far = 10 * (high - low + end - start)
    x, y = wall[0][:2]
    ground = [
        (x - far, y - far, level),
        (x + far, y - far, level),
        (x + far, y + far, level),
        (x - far, y + far, level),
    ]
    pieces = cut_polygon_by_polygon(wall, ground)
    below = [p for p in pieces if sum(c[2] for c in p) / len(p) < level]
    return below, [p for p in pieces if p not in below]
