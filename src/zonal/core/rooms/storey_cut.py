"""Cutting spaces into storeys: levels, and the outline of a space at a level (pure maths, lengths in metres)."""

from __future__ import annotations

import math

from ..geom.mesh2d_core import faces_from_segments
from ..geom.tools_geometry import boolean_split_2d
from .rebuild_core import _odd_loops, _oriented, flat_pieces

_EPS = 2e-3  # a level is looked at this far above and below: vertices this close count as on it
_MIN_AREA = 0.01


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
