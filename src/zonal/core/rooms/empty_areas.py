"""Find and fill the areas of a storey that no room covers (pure python, used by Rebuild Rooms).

Works in plan on the aligned room outlines: an area enclosed by the rooms of a storey is a missing room, unless
it is large, windows look into it and no room lies above (a courtyard). Areas open to the outside cannot be told from the shape of
the building.
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field

from ..geom.geometry import polygon_centroid
from ..geom.mesh2d_core import faces_from_segments, inside_xy
from ..geom.tools_geometry import _interior_point, _seg_dist, area2d, boolean_split_2d

_TOL = 0.012  # m: as the thinnest surface OpenStudio accepts
_STEP = 0.3  # m: rooms sharing less height are on different storeys
_LOW = 0.5  # m: lower spaces are not made


@dataclass
class Filling:
    """What the search has to know, and what it found.

    `windows` are polygons, `others` are rooms (name -> face polygons) that stay as they are but take up space,
    `taken` are names a new room must not get, `courtyard` is the area (m2) from which windows can make a courtyard.
    `notes` are messages for the user, `sources` the rooms around each new room.
    """

    windows: list = field(default_factory=list)
    others: dict = field(default_factory=dict)
    taken: set = field(default_factory=set)
    name: str = "Empty Area"
    courtyard: float = 15.0
    notes: list = field(default_factory=list)
    sources: dict = field(default_factory=dict)


@dataclass
class _Area:
    """An uncovered area: the outer loop counter-clockwise, rooms standing free inside it clockwise."""

    loops: list
    size: float

    def contains(self, p, margin: float = 0.0) -> bool:
        """Whether a plan point is inside, at least `margin` from the outline."""
        if sum(inside_xy(p, lp) for lp in self.loops) % 2 == 0:
            return False
        return not margin or all(_seg_dist(p, a, b) > margin for a, b in self.edges())

    def edges(self) -> list:
        """The sides of all loops."""
        return [e for lp in self.loops for e in _sides(lp)]


def _sides(loop) -> list:
    """The edges of a closed loop."""
    return list(zip(loop, loop[1:] + loop[:1]))


def _share(area: _Area, pieces) -> float:
    """Length of the outline of an area that runs along the plan polygons of a room."""
    sides = [s for piece in pieces for s in _sides(piece)]
    total = 0.0
    for a, b in area.edges():
        n = max(1, math.ceil(math.dist(a, b)))  # sampled: the two sides can be split differently
        for k in range(n):
            t = (k + 0.5) / n
            p = (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
            if any(_seg_dist(p, c, d) <= 2 * _TOL for c, d in sides):
                total += math.dist(a, b) / n
    return total


def _survey(items):
    """``(uncovered enclosed areas, {pair of rooms: overlapping area})`` of ``[(room, plan polygons)]``."""
    from .rebuild_core import _odd_loops, _oriented

    plans = [(k, p, (*map(min, zip(*p)), *map(max, zip(*p)))) for k, (_, ps) in enumerate(items) for p in ps]
    segments = [((*a, 0.0), (*b, 0.0)) for _, p, _ in plans for a, b in _sides(p)]
    if not segments:
        return [], Counter()
    verts, cells, _ = faces_from_segments(segments, _TOL)
    covered, doubled = [], Counter()
    for cell in cells:
        poly = [(verts[i][0], verts[i][1]) for i in cell]
        size = abs(area2d(poly))
        if size <= 1e-4:
            continue
        x, y = point = _interior_point(poly)
        owners = sorted({k for k, p, b in plans if b[0] <= x <= b[2] and b[1] <= y <= b[3] and inside_xy(point, p)})
        if owners:
            covered += [((*a, 0.0), (*b, 0.0)) for a, b in _sides(poly)]
        for i, k in enumerate(owners):
            for other in owners[i + 1 :]:
                doubled[k, other] += size
    loops = _oriented(_odd_loops(covered, _TOL), 1e-3)
    holes = [lp for lp in loops if area2d(lp) < 0]
    areas = []
    for hole in holes:
        inner = [lp for lp in loops if 0 < area2d(lp) < -area2d(hole) and inside_xy(_interior_point(lp), hole)]
        # only what stands in this hole itself, not in a hole of a room inside it
        nested = [h for h in holes if -area2d(h) < -area2d(hole) and inside_xy(_interior_point(h), hole)]
        inner = [
            lp for lp in inner if not any(-area2d(h) > area2d(lp) and inside_xy(_interior_point(lp), h) for h in nested)
        ]
        areas.append(_Area([hole[::-1], *(lp[::-1] for lp in inner)], -area2d(hole) - sum(map(area2d, inner))))
    return areas, doubled


def _looks_in(window, area: _Area, z0: float, z1: float, reach: float) -> bool:
    """Whether a window lies in a wall around the area."""
    x, y, z = polygon_centroid(window)
    if not z0 < z < z1:
        return False
    a, b = max(((p, q) for p in window for q in window), key=lambda pq: math.dist(pq[0][:2], pq[1][:2]))
    width = math.dist(a[:2], b[:2])
    if width < 1e-6:
        return False
    for c, d in area.edges():
        length = math.dist(c, d)
        cos = abs((b[0] - a[0]) * (d[0] - c[0]) + (b[1] - a[1]) * (d[1] - c[1])) / (width * length)
        if cos > 0.98 and _seg_dist((x, y), c, d) <= reach:
            return True
    return False


def fill_empty_areas(rooms: list, filling: Filling, gap: float, min_area: float) -> None:
    """Add a room to `rooms` for every enclosed area without one; narrow and small areas go to a neighbour.

    Args:
        rooms: Aligned rooms (`rebuild_core.Room`), changed in place.
        filling: Input and results, see `Filling`.
        gap: Areas narrower than this are left over wall thickness.
        min_area: Smaller areas are joined to a neighbour as well.
    """
    from .rebuild_core import Room, flat_pieces, footprint

    filling.notes.clear()
    filling.sources.clear()
    fixed, unclear = [], []
    for name, faces in filling.others.items():
        found = footprint(faces)
        if isinstance(found, str):
            unclear.append((name, faces))
        else:
            fixed.append(Room(name, *found[:3], roofs=found[3]))
    keep = {id(r) for r in fixed}
    plans = {id(r): flat_pieces(r.loops) for r in rooms + fixed}
    taken, doubled = {*filling.taken, *filling.others, *(r.name for r in rooms)}, {}
    courtyards: list = []
    number = 0
    for level in sorted({r.z0 for r in rooms}):
        tops: Counter = Counter()
        for r in rooms:
            if r.z0 == level:
                tops[round(r.z1, 3)] += sum(map(area2d, r.loops))
        top = tops.most_common(1)[0][0]
        here = [r for r in rooms + fixed if min(r.z1, top) - max(r.z0, level) > min(_STEP, 0.5 * (top - level))]
        areas, overlaps = _survey([(r, plans[id(r)]) for r in here])
        for (i, k), size in overlaps.items():
            a, b = here[i], here[k]
            if a.name == b.name or keep & {id(a), id(b)}:
                continue  # stays as it is, which is not the outline used here
            if size >= max(min_area, 0.5) and min(a.z1, b.z1) - max(a.z0, b.z0) > _STEP:
                pair = tuple(sorted((a.name, b.name)))
                doubled[pair] = max(size, doubled.get(pair, 0.0))
        for area in areas:
            shares = {id(r): _share(area, plans[id(r)]) for r in here}
            around = sorted((r for r in here if shares[id(r)] > 0.05), key=lambda r: -shares[id(r)])
            length = sum(math.dist(a, b) for a, b in area.edges())
            if 2 * area.size <= gap * length or area.size < min_area:
                host = next((r for r in around if r.z0 == level and id(r) not in keep and r.z1 <= top + _STEP), None)
                if host and not any(id(r) in keep for r in around):
                    _join(host, area, plans)
                continue
            if sum(shares[id(r)] for r in around if abs(r.z0 - level) <= _STEP) < 0.5 * length:
                continue  # a landing or a shaft starting between two storeys, not a storey
            place = f"near {around[0].name}, {area.size:.1f} m²"
            flat: Counter = Counter()
            for r in around:
                if not r.roofs and r.z1 - level >= _LOW:
                    flat[r.z1] += shares[id(r)]
            if not flat:
                filling.notes.append(f"Empty area not filled ({place}): under a sloped roof")
                continue
            z1 = flat.most_common(1)[0][0]
            above = [r.z0 for r in rooms + fixed if level + _STEP < r.z0 < z1 and _meets(area, plans[id(r)])]
            z1 = min([z1, *above])
            if z1 - level < _LOW:
                continue
            inside = next(
                (
                    name
                    for name, faces in unclear
                    if min(max(p[2] for f in faces for p in f), z1) - max(min(p[2] for f in faces for p in f), level)
                    > _STEP
                    and (any(area.contains(p[:2], gap) for f in faces for p in f) or _around(faces, area))
                ),
                None,
            )
            if inside:
                filling.notes.append(f"Empty area not filled ({place}): the place of {inside}")
                continue
            if (
                area.size >= filling.courtyard
                and any(_looks_in(w, area, level, z1, gap + 0.05) for w in filling.windows)
                and 0.5 * area.size
                > max(
                    (
                        sum(_common(area, plans[id(r)]) for r in rooms + fixed if abs(r.z0 - z) <= _STEP)
                        for z in {r.z0 for r in rooms + fixed if r.z0 >= z1 - _STEP and r.name not in filling.sources}
                    ),
                    default=0.0,
                )
            ):
                courtyards.append((area, place))
                continue
            number += 1
            while f"{filling.name} {number}" in taken:
                number += 1
            room = Room(f"{filling.name} {number}", area.loops, level, z1, area.size)
            taken.add(room.name)
            rooms.append(room)
            plans[id(room)] = flat_pieces(room.loops)
            filling.sources[room.name] = list(dict.fromkeys(r.name for r in around))
    # windows on one storey make the whole height a courtyard, except where it is too small for one
    known = [a for a, _ in courtyards]
    made = [r for r in rooms if r.name in filling.sources and r.area >= filling.courtyard]
    grown = True
    while grown:
        grown = False
        for room in [r for r in made if any(_meets(a, plans[id(r)]) for a in known)]:
            made.remove(room)
            rooms[:] = [r for r in rooms if r is not room]
            around = filling.sources.pop(room.name)
            area = _Area(room.loops, room.area)
            known.append(area)
            courtyards.append((area, f"near {around[0]}, {area.size:.1f} m²"))
            grown = True
    filling.notes += [f"Empty area not filled ({place}): windows face it, a courtyard?" for _, place in courtyards]
    filling.notes += _overlap_notes(doubled)


def _overlap_notes(doubled: dict) -> list:
    """Messages about overlapping rooms, one for all partners of a room that overlaps many."""
    notes, left = [], dict(doubled)
    while left:
        count = Counter(name for pair in left for name in pair)
        name, n = max(count.items(), key=lambda kv: (kv[1], sum(s for pair, s in left.items() if kv[0] in pair)))
        if n < 3:
            break
        size = sum(left.pop(pair) for pair in [p for p in left if name in p])
        notes.append(f"{name} overlaps {n} other rooms by {size:.1f} m² in total")
    return notes + [f"{a} and {b} overlap by {size:.1f} m²" for (a, b), size in sorted(left.items())]


def _common(area: _Area, pieces) -> float:
    """Size of the part of the area that plan polygons cover."""
    total = 0.0
    for piece in pieces:
        found = boolean_split_2d(area.loops[0], piece)
        if found:
            total += sum(abs(area2d(p)) for p in found[0] if area.contains(_interior_point(p)))
    return total


def _meets(area: _Area, pieces) -> bool:
    """Whether plan polygons cover a part of the area (more than a shared side)."""
    return _common(area, pieces) > 0.1


def _around(faces, area: _Area) -> bool:
    """Whether a room without a usable outline has its middle in the area."""
    points = {tuple(p[:2]) for f in faces for p in f}
    return area.contains(tuple(sum(c) / len(points) for c in zip(*points)))


def _join(host, area: _Area, plans: dict) -> None:
    """Add a left over area to the outline of a room, if the outline stays one piece."""
    from .rebuild_core import _odd_loops, _oriented, flat_pieces
    from .wall_align import _simplify

    edges = [((*a, 0.0), (*b, 0.0)) for lp in [*host.loops, *area.loops] for a, b in _sides(lp)]
    loops = [s for lp in _oriented(_odd_loops(edges, _TOL)) if (s := _simplify(lp, _TOL))]
    before, after = sum(map(area2d, host.loops)), sum(map(area2d, loops))
    if abs(after - before - area.size) <= 0.05 * area.size + 0.02 and len(loops) <= len(host.loops):
        host.loops = loops
        plans[id(host)] = flat_pieces(loops)
