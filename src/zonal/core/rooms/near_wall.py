"""Place for a window or door that has lost its wall (pure python, no bpy)."""

from __future__ import annotations

import math

from ..geom.geometry import polygon_area, polygon_centroid, polygon_normal_unit
from ..geom.tools_geometry import project_polygon

_UPRIGHT = 0.2  # faces with a larger normal z are no walls
_STEP = 0.1  # m: distance of the places tried along a wall


def _direction(poly):
    """Plan direction a wall or opening faces, None for floors and roofs."""
    n = polygon_normal_unit(poly)
    size = math.hypot(n[0], n[1])
    return (n[0] / size, n[1] / size) if size and abs(n[2]) <= _UPRIGHT else None


def _frame(poly, facing, origin):
    """``(along the wall, up the wall)`` of the corners as seen from `origin`; lengths stay as they are."""
    nz = polygon_normal_unit(poly)[2]
    lean = math.sqrt(1 - nz * nz)
    return [((p[1] - origin[1]) * facing[0] - (p[0] - origin[0]) * facing[1], (p[2] - origin[2]) / lean) for p in poly]


def _box(points):
    return (*map(min, zip(*points)), *map(max, zip(*points)))


def nearest_place(opening, walls, reach: float, turn: float = 30.0, scale: float = 1.0):
    """``(index of the wall, new polygon, distance, degrees turned)`` or None.

    The opening keeps its size and moves at most `reach` onto a wall that faces at most `turn` degrees elsewhere,
    completely inside it and clear of the openings already there.

    Args:
        opening: Polygon of the window or door.
        walls: ``[(polygon, [polygons of its openings])]``.
        reach: Largest distance of the centre.
        turn: Largest angle in plan.
        scale: Metres per unit.
    """
    facing, centre = _direction(opening), polygon_centroid(opening)
    if facing is None:
        return None
    shape, area, clear = _frame(opening, facing, centre), polygon_area(opening), 0.02 / scale
    x0, y0, x1, y1 = _box(shape)
    best = None
    for i, (wall, taken) in enumerate(walls):
        way = _direction(wall)
        if way is None:
            continue
        angle = math.degrees(math.acos(max(-1.0, min(1.0, way[0] * facing[0] + way[1] * facing[1]))))
        if angle > turn:
            continue
        n = polygon_normal_unit(wall)
        origin = wall[0]
        lean = math.sqrt(1 - n[2] * n[2])
        up = (-n[2] * way[0], -n[2] * way[1], lean)
        low_s, low_t, high_s, high_t = _box(_frame(wall, way, origin))
        s_range = (low_s + clear - x0, high_s - clear - x1)
        t_range = (low_t + clear - y0, high_t - clear - y1)
        if s_range[0] > s_range[1] or t_range[0] > t_range[1]:
            continue  # too large for this wall
        # the point of the wall across from the centre
        s, t = (centre[1] - origin[1]) * way[0] - (centre[0] - origin[0]) * way[1], (centre[2] - origin[2]) / lean
        t = min(max(t, t_range[0]), t_range[1])
        near = min(max(s, s_range[0]), s_range[1])
        count = int(reach * scale / _STEP) + 1
        places = [near, *s_range, *(near + k * _STEP / scale for k in range(-count, count + 1))]
        boxes = [_box(_frame(o, way, origin)) for o in taken]

        def point(a, b, way=way, up=up, origin=origin):
            """World point at the place (a, b) of the wall."""
            return (origin[0] - a * way[1] + b * up[0], origin[1] + a * way[0] + b * up[1], origin[2] + b * up[2])

        for a in sorted((a for a in places if s_range[0] <= a <= s_range[1]), key=lambda a: abs(a - s)):
            distance = math.dist(point(a, t), centre)
            if distance > reach or (best is not None and distance >= best[2]):
                break  # the places after this one are farther away
            if any(
                a + x0 < b[2] + clear and a + x1 > b[0] - clear and t + y0 < b[3] + clear and t + y1 > b[1] - clear
                for b in boxes
            ):
                continue
            placed = [point(a + x, t + y) for x, y in shape]
            part = project_polygon(placed, wall, 1e-3 / scale)
            if part is not None and polygon_area(part) >= (1 - 1e-4) * area:
                best = (i, placed, distance, angle)
                break
    return best
