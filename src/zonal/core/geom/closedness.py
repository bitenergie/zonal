"""Whether polygons enclose a volume (pure python and numpy, no bpy).

The test of OpenStudio and EnergyPlus: every edge has to be used twice, where a corner lying on the edge of another
polygon divides that edge (T-junctions are fine). It only checks, it repairs nothing.
"""

from __future__ import annotations

import itertools
import math
from collections import Counter, defaultdict

import numpy as np

from .geometry import loop_sides

_NEAR = list(itertools.product((-1, 0, 1), repeat=3))


def _welded(polygons, tol: float) -> tuple[list, list]:
    """``(points, polygons as point indices)``; a corner belongs to the first point within `tol`."""
    points: list = []
    ids: dict = {}
    cells: dict = defaultdict(list)
    for p in (tuple(p) for polygon in polygons for p in polygon):
        if p in ids:
            continue
        x, y, z = (math.floor(c / tol) for c in p)
        near = [k for i, j, m in _NEAR for k in cells.get((x + i, y + j, z + m), ()) if math.dist(points[k], p) <= tol]
        if near:
            ids[p] = min(near)
        else:
            ids[p] = len(points)
            cells[x, y, z].append(len(points))
            points.append(p)
    return points, [[ids[tuple(p)] for p in polygon] for polygon in polygons]


def edge_uses(polygons, tol: float = 0.01) -> tuple[list, Counter]:
    """``(points, {(i, k): number of polygons using the edge between two points})``, edges divided at T-junctions."""
    points, rings = _welded(polygons, tol)
    links = Counter((min(e), max(e)) for ring in rings for e in loop_sides(ring) if e[0] != e[1])
    places = np.asarray(points, dtype=np.float64)
    uses: Counter = Counter()
    for (a, b), n in links.items():
        u, away = places[b] - places[a], places - places[a]
        t = away @ u / (u @ u)
        on = (t > 0) & (t < 1)
        on[on] = ((away[on] - t[on, None] * u) ** 2).sum(axis=1) <= tol * tol
        on[[a, b]] = False
        between = np.nonzero(on)[0]
        for x, y in itertools.pairwise([a, *between[np.argsort(t[between])].tolist(), b]):
            uses[min(x, y), max(x, y)] += n
    return points, uses


def open_length(polygons, tol: float = 0.01) -> float:
    """Length of the edges that do not meet another one; 0 for closed polygons."""
    points, uses = edge_uses(polygons, tol)
    return sum(math.dist(points[a], points[b]) for (a, b), n in uses.items() if n % 2)
