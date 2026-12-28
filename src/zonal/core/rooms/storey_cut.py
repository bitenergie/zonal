"""Cutting spaces into storeys or by a plane: levels, and the outline of a space at a level (pure maths, metres)."""

from __future__ import annotations

import math
import re

from ..geom.geometry import cross, dot
from ..geom.mesh2d_core import faces_from_segments
from ..geom.tools_geometry import _seg_cross, _seg_dist, area2d, basis, boolean_split_2d, point_in_polygon_2d
from .rebuild_core import _odd_loops, _oriented, flat_pieces

_EPS = 2e-3  # a level is looked at this far above and below: vertices this close count as on it
_MIN_AREA = 0.01


class CutFrame:
    """Coordinates for cuts across a direction: `u` and `v` lie in the cut, the level is measured along `normal`."""

    def __init__(self, normal=(0.0, 0.0, 1.0)):
        self.normal = tuple(normal)
        self.horizontal = abs(self.normal[2]) > 0.9999
        self.u = (1.0, 0.0, 0.0) if self.horizontal else basis(self.normal)[0]
        self.v = cross(self.normal, self.u)

    def local(self, p) -> tuple:
        """World point -> (u, v, level)."""
        return dot(p, self.u), dot(p, self.v), dot(p, self.normal)

    def world(self, p) -> tuple:
        """(u, v, level) -> world point."""
        return tuple(p[0] * a + p[1] * b + p[2] * c for a, b, c in zip(self.u, self.v, self.normal))


UP = CutFrame()


def level_z(k: int, base: float, height: float, ground: float = 0.0) -> float:
    """Height of the floor of storey `k` (0 = the one at `base`, whose height is `ground` if given)."""
    return base + k * height + (ground - height if ground > 0 and k > 0 else 0.0)


def storey_index(z: float, base: float, height: float, ground: float = 0.0) -> int:
    """The storey a height lies in: 0 for the lowest, negative below `base`."""
    first = ground if ground > 0 else height
    if z < base + first:
        return min(math.floor((z - base) / height), 0)
    return 1 + math.floor((z - base - first) / height)


def storey_name(k: int) -> str:
    """The building story of a storey index."""
    return f"Story {k + 1}" if k >= 0 else f"Basement {-k}"


def cut_levels(low: float, high: float, base: float, height: float, ground: float = 0.0, margin: float = 0.0) -> list:
    """The storey levels between `low` and `high` that leave at least `margin` below and above them."""
    margin = max(margin, _EPS)
    first = storey_index(low, base, height, ground)
    last = storey_index(high, base, height, ground) + 1
    levels = [level_z(k, base, height, ground) for k in range(first, last + 1)]
    return [z for z in levels if low + margin <= z <= high - margin]


def _section(faces, z: float, at: float) -> list:
    """Segments where the faces cross the height `at`, moved along the faces to the height `z`."""
    out = []
    for f in faces:
        hits = []
        for a, b in zip(f, f[1:] + f[:1]):
            if (a[2] > at) != (b[2] > at):
                t = min(max((z - a[2]) / (b[2] - a[2]), 0.0), 1.0)
                hits.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, 0.0))
        hits.sort()  # along the line of the cut: every second gap lies outside a concave face
        out += [(p, q) for p, q in zip(hits[::2], hits[1::2]) if math.dist(p, q) > 1e-6]
    return out


def level_pieces(faces, z: float, tol: float = 1e-3, cells: bool = False):
    """The area a space occupies both just below and just above the height `z`, as simple 2D polygons.

    None if the faces do not enclose it. With `cells`, faces with partitions between several volumes are accepted:
    every enclosed cell is a piece.
    """
    found = []
    for at in (z - _EPS, z + _EPS):
        segments = _section(faces, z, at)
        loops = _oriented(_odd_loops(segments, tol), _MIN_AREA) if segments else []
        pieces = flat_pieces(loops, tol)
        if segments and not pieces and cells:
            verts, polys, _ = faces_from_segments(segments, tol)
            pieces = [[(verts[i][0], verts[i][1]) for i in p] for p in polys]
        if segments and not pieces:
            return None
        found.append(pieces)
    below, above = found
    if sorted(map(sorted, below)) == sorted(map(sorted, above)):
        return below
    out = []
    for a in below:
        for b in above:
            both = boolean_split_2d(a, b, tol)
            out += both[0] if both else []
    return out


def reaches(faces, z: float, outline, pieces=None, tol: float = _EPS) -> bool:
    """Whether the polygon `outline` (2D, counter-clockwise, at the height `z`) meets a space or a mesh.

    With the `pieces` a space occupies there it must overlap them: a plane that ends at the wall of a neighbour does
    not reach into it. Without them, touching the section of the faces is enough.
    """
    if pieces is not None:
        overlaps = (boolean_split_2d(p, outline) for p in pieces)
        return any(sum(abs(area2d(q)) for q in both[0]) > _MIN_AREA for both in overlaps if both)
    ring = list(zip(outline, outline[1:] + outline[:1]))
    for at in (z - _EPS, z + _EPS):
        for p, q in _section(faces, z, at):
            a, b = p[:2], q[:2]
            if point_in_polygon_2d(a, outline) or point_in_polygon_2d(b, outline):
                return True
            for c, d in ring:
                if _seg_cross(a, b, c, d) or min(_seg_dist(a, c, d), _seg_dist(b, c, d), _seg_dist(c, a, b)) <= tol:
                    return True
    return False


def next_storey(name: str, used) -> str:
    """A building story name not in `used` that follows `name` ("Level 2" -> "Level 3")."""
    m = re.search(r"\d+$", name)
    stem, k = (name[: m.start()], int(m.group())) if m else (f"{name} " if name else "Story ", 1 if name else 0)
    while f"{stem}{k + 1}" in used:
        k += 1
    return f"{stem}{k + 1}"
