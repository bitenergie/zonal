"""Find out what is wrong with the rooms of a model, without changing anything (no bpy).

The model is read as a graph: room - surfaces - openings, and surface - surface of the neighbour. Every check tests one
kind of connection: each floor point needs a roof above it (and the reverse), each floor edge a wall, each opening on
an interior surface a partner. Plan areas are compared, so sloped roofs and leaning walls are no problem.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field

import numpy as np

from ..osm.gbxml_same_room import _in_polygon, _normal, _samples
from .limits import GAP

_LEVEL = 0.3  # m: horizontal faces closer in height are one
_ON = 0.02  # m: a wall this close stands on the floor edge
_SHARE = 0.02  # of the floor area or outline: less is not reported
_MIN_AREA = 0.25  # m2
_MIN_LENGTH = 0.3  # m


@dataclass
class Surface:
    """A surface, or an opening with its `parent`. `adjacent` is the name of the partner on the other side."""

    name: str
    space: str
    polygon: list
    adjacent: str = ""
    parent: str = ""
    same_room: bool = False  # adiabatic since the gbXML file names one room on both sides

    def __post_init__(self):
        self.points = np.asarray(self.polygon, dtype=float)
        self.normal, self.area = _normal(self.points)
        self.low, self.high = self.points.min(axis=0), self.points.max(axis=0)
        self.flat = abs(self.normal[2]) > 0.25  # floor, ceiling or roof

    def heights(self, plan):
        """Height of its plane at plan points."""
        p, n = self.points[0], self.normal
        return p[2] - (plan - p[:2]) @ n[:2] / n[2]

    def covers(self, plan):
        """Which plan points it covers."""
        return _in_polygon(plan, self.points[:, :2])


_ERRORS = {"NO_LEVEL", "ROOF_MISSING", "FLOOR_MISSING", "WALL_MISSING", "DOUBLED", "OVERLAP", "OPENING_WALL"}
FROM_FILE = {"FLOOR_AREA", "SAME_ROOM"}  # found by comparing with the imported gbXML file


@dataclass
class Finding:
    """A problem: `kind` (see `KINDS`), its room, size (m2 or m, 0 = none), objects to look at, cause and other room.

    `severity` is "ERROR", "WARNING" or "INFO" (no fault); `message` a text from the builder or OpenStudio.
    """

    kind: str
    space: str
    size: float = 0.0
    objects: list = field(default_factory=list)
    cause: str = ""  # "SHELL" | "NEIGHBOUR" | "UNKNOWN": where a missing surface is
    other: str = ""
    severity: str = ""
    message: str = ""

    def __post_init__(self):
        if not self.severity:  # the same room on both sides: a decision for the user, the room is closed
            self.severity = "ERROR" if self.kind in _ERRORS else "INFO" if self.kind == "SAME_ROOM" else "WARNING"


# in the order of the list: what closes a room first
KINDS = {
    "MULTI_FACE": "",
    "NO_LEVEL": "",
    "ROOF_MISSING": "m²",
    "FLOOR_MISSING": "m²",
    "WALL_MISSING": "m",
    "FLOOR_GAPS": "m",
    "WALL_OFFSET": "m",
    "WRONG_SIDE": "m²",
    "DOUBLED": "m²",
    "OVERLAP": "m²",
    "FLOOR_AREA": "m²",
    "UNMATCHED": "m²",
    "PARTNER": "m²",
    "OPENING_PARTNER": "m²",
    "OPENING_WALL": "m²",
    "SAME_ROOM": "m²",
}


def _grid(surfaces):
    """``(plan points spread over the surfaces, area per point)``."""
    low = np.min([s.low[:2] for s in surfaces], axis=0)
    size = np.max([s.high[:2] for s in surfaces], axis=0) - low
    step = float(np.clip(math.sqrt(max(size[0] * size[1], 1e-6) / 1500), 0.1, 0.5))
    axes = [np.arange(step * (0.5 + 1e-3 * (i + 1)), max(size[i], step), step) for i in (0, 1)]
    return low + np.stack(np.meshgrid(*axes), axis=-1).reshape(-1, 2), step * step


def _reached(surfaces, plan, height: float, reach: float):
    """Which plan points have one of the surfaces within `reach` of a height."""
    out = np.zeros(len(plan), dtype=bool)
    low, high = plan.min(axis=0), plan.max(axis=0)
    for s in surfaces:
        if (s.low[:2] <= high).all() and (s.high[:2] >= low).all():
            out |= s.covers(plan) & (np.abs(s.heights(plan) - height) <= reach)
    return out


def _edges(floors):
    """``(points on the outline of the floors, length per point, direction out)``."""
    points, ways, lengths = [], [], []
    for s in floors:
        plan = s.points[:, :2]
        for a, b in zip(plan, np.roll(plan, -1, axis=0)):
            length = float(np.linalg.norm(b - a))
            if length < 1e-3:
                continue
            n = max(1, int(length / 0.25))
            points.append(a + ((np.arange(n) + 0.5) / n)[:, None] * (b - a))
            ways.append(np.tile([-(b - a)[1] / length, (b - a)[0] / length], (n, 1)))
            lengths.append(np.full(n, length / n))
    points, ways, lengths = np.concatenate(points), np.concatenate(ways), np.concatenate(lengths)
    left, right = (np.any([s.covers(points + side * _ON * ways) for s in floors], axis=0) for side in (1, -1))
    use = left != right
    return points[use], lengths[use], np.where(left[:, None], -ways, ways)[use]


def _wall_distances(walls, points, out_ways):
    """Distance of points on floor edges from each wall along the edge (points x walls), infinite for other walls."""
    out = np.full((len(points), len(walls)), np.inf)
    for i, w in enumerate(walls):
        plan = w.points[:, :2]
        along = plan @ np.asarray([-w.normal[1], w.normal[0]])
        a, b = plan[along.argmin()], plan[along.argmax()]
        t = np.clip((points - a) @ (b - a) / max(float((b - a) @ (b - a)), 1e-12), 0.0, 1.0)
        along = np.abs(out_ways @ w.normal[:2]) > 0.7  # not the wall around the corner
        out[along, i] = np.linalg.norm(points - a - t[:, None] * (b - a), axis=1)[along]
    return out


def _check_room(space, surfaces, others, shell, gap: float):
    """``(findings, plan points of the room, bottom, top)``; `others` are the flat surfaces of the other rooms."""
    flat, walls = [s for s in surfaces if s.flat], [s for s in surfaces if not s.flat]
    if not flat:
        return [Finding("NO_LEVEL", space, 0.0, [s.name for s in surfaces])], None, 0.0, 0.0
    found = []
    plan, unit = _grid(flat)
    heights = np.full((len(flat), len(plan)), np.nan)
    for i, s in enumerate(flat):
        inside = s.covers(plan)
        heights[i, inside] = s.heights(plan[inside])
    ends = [z for s in (walls or flat) for z in (s.low[2], s.high[2])]
    bottom, top = min(ends), max(ends)
    middle = (bottom + top) / 2
    low = np.where(np.isnan(heights), np.inf, heights).min(axis=0)
    high = np.where(np.isnan(heights), -np.inf, heights).max(axis=0)
    has = np.isfinite(low)
    both = has & (high - low > _LEVEL)
    only_floor, only_roof = has & ~both & (low <= middle), has & ~both & (low > middle)
    area = unit * max((both | only_floor).sum(), (both | only_roof).sum())

    for kind, missing, z in (("ROOF_MISSING", only_floor, top), ("FLOOR_MISSING", only_roof, bottom)):
        size = unit * missing.sum()
        if size <= max(_MIN_AREA, _SHARE * area):
            continue
        cause = "UNKNOWN"
        if shell and _reached(shell, plan[missing], z, 1.0).mean() > 0.5:
            cause = "SHELL"
        elif _reached(others, plan[missing], z, 1.0).mean() > 0.5:
            cause = "NEIGHBOUR"
        names = [s.name for i, s in enumerate(flat) if (~np.isnan(heights[i]) & missing).any()]
        found.append(Finding(kind, space, size, names, cause))

    wrong, floors = [], []
    for i, s in enumerate(flat):
        at = ~np.isnan(heights[i])
        if not at.any():
            continue
        is_low = np.where(both, heights[i] - low < 0.05, only_floor)[at].mean() > 0.5
        is_high = np.where(both, high - heights[i] < 0.05, only_roof)[at].mean() > 0.5
        if is_low and not is_high:
            floors.append(s)
        if is_low != is_high and (s.normal[2] > 0) != is_high:
            wrong.append(s)
    if (size := sum(s.area for s in wrong)) > _MIN_AREA:
        found.append(Finding("WRONG_SIDE", space, size, [s.name for s in wrong]))

    floors = floors or flat
    points, lengths, out = _edges(floors)
    if len(points):
        distances = _wall_distances(walls, points, out) if walls else np.full((len(points), 1), np.inf)
        nearest = distances.min(axis=1)
        crack = np.zeros(len(points), dtype=bool)
        for t in np.arange(0.05, gap + 0.01, 0.1):
            crack |= np.any([s.covers(points + t * out) for s in floors], axis=0)
        crack &= nearest > _ON
        limit = max(_MIN_LENGTH, _SHARE * lengths.sum())
        names = [s.name for s in floors]
        if (size := lengths[crack].sum() / 2) > limit:
            found.append(Finding("FLOOR_GAPS", space, size, names))
        beside = ~crack & (nearest > _ON) & (nearest <= gap)
        if (size := lengths[beside].sum()) > limit:
            near = sorted({walls[i].name for i in distances[beside].argmin(axis=1)})
            found.append(Finding("WALL_OFFSET", space, size, near))
        if (size := lengths[~crack & (nearest > gap)].sum()) > limit:
            found.append(Finding("WALL_MISSING", space, size, names))
    use = both | only_floor | only_roof
    return found, (plan[use], unit), bottom, top


def _doubled(space, surfaces) -> list:
    """Surfaces of one room lying on each other, whichever way they face."""
    size, names = 0.0, set()
    normals = np.asarray([s.normal for s in surfaces])
    low, high = (np.asarray([getattr(s, k) for s in surfaces]) for k in ("low", "high"))
    first = np.asarray([s.points[0] for s in surfaces])
    for i, s in enumerate(surfaces):
        near = (np.abs(normals @ s.normal) > 0.999) & (np.abs((first - first[i]) @ s.normal) <= _ON)
        near &= (np.maximum(low, low[i]) - np.minimum(high, high[i]) <= _ON).all(axis=1)
        for j in np.nonzero(near)[0]:
            if j > i and (shared := _shared(s, surfaces[j])) > 0.05:
                size += shared
                names |= {s.name, surfaces[j].name}
    return [Finding("DOUBLED", space, size, sorted(names))] if size > _MIN_AREA else []


def _shared(s, other) -> float:
    """Area two parallel surfaces have in common, seen along the normal of the smaller one."""
    small, large = sorted((s, other), key=lambda x: x.area)
    samples = _samples(small.points, small.normal)
    axes = [k for k in range(3) if k != int(np.argmax(np.abs(small.normal)))]
    moved = samples + ((large.points[0] - samples) @ small.normal)[:, None] * small.normal
    return small.area * _in_polygon(moved[:, axes], large.points[:, axes]).mean()


def _spans(flat, points, bottom: float, top: float):
    """``(low, high)``, arrays of intervals x points: where a room is over plan points (NaN: nowhere).

    A room with steps has other heights at each place; with a floor or ceiling missing, its ends are used.
    """
    heights = np.full((len(flat) + len(flat) % 2, len(points)), np.nan)
    for i, s in enumerate(flat):
        inside = s.covers(points)
        heights[i, inside] = s.heights(points[inside])
    heights.sort(axis=0)  # NaN last
    count = (~np.isnan(heights)).sum(axis=0)
    low, high = heights[0::2].copy(), heights[1::2].copy()
    odd = np.nonzero(count % 2)[0]
    first, last = heights[0, odd], heights[count[odd] - 1, odd]
    low[:, odd] = high[:, odd] = np.nan
    single, upper = count[odd] == 1, first > (bottom + top) / 2
    low[0, odd] = np.where(single & upper, bottom, first)
    high[0, odd] = np.where(single & ~upper, top, last)
    return low, high


def _apart(own, shell, reach: float) -> float:
    """Plan area that only the room or only its shell covers, without strips up to `reach` wide along the walls."""
    plan, unit = _grid([*own, *shell])
    ways = [(math.cos(k * math.pi / 4), math.sin(k * math.pi / 4)) for k in range(8)]
    size = 0.0
    for these, others in ((own, shell), (shell, own)):
        left = plan[np.any([s.covers(plan) for s in these], axis=0)]
        for way in ((0.0, 0.0), *(np.multiply(w, d) for d in (reach / 2, reach) for w in ways)):
            if len(left):
                left = left[~np.any([s.covers(left + way) for s in others], axis=0)]
        size += unit * len(left)
    return size


def _overlaps(plans, rooms) -> list:
    """Rooms that take up the same place."""
    found, names = [], list(plans)
    boxes = {n: (p.min(axis=0), p.max(axis=0)) for n, ((p, _), _, _) in plans.items()}
    for i, a in enumerate(names):
        (points, unit), z0, z1 = plans[a]
        for b in names[i + 1 :]:
            _, other0, other1 = plans[b]
            if min(z1, other1) - max(z0, other0) < 0.5:
                continue
            if (boxes[a][0] > boxes[b][1]).any() or (boxes[b][0] > boxes[a][1]).any():
                continue
            flat = [s for s in rooms[b] if s.flat]
            low_a, high_a = _spans([s for s in rooms[a] if s.flat], points, z0, z1)
            low_b, high_b = _spans(flat, points, other0, other1)
            common = np.minimum(high_a[:, None], high_b[None]) - np.maximum(low_a[:, None], low_b[None])
            size = unit * (np.where(common > 0, common, 0.0).sum(axis=(0, 1)) >= 0.5).sum()
            if size > 1.0:
                names_ab = [s.name for r in (a, b) for s in rooms[r]]
                found.append(Finding("OVERLAP", a, size, names_ab, other=b))
    return found


def _contacts(surfaces, by_name, gap: float) -> list:
    """Surfaces of two rooms facing each other that are not matched, and matches that do not fit."""
    found: dict[tuple, list] = defaultdict(lambda: [0.0, set()])
    normals = np.asarray([s.normal for s in surfaces])
    low, high = (np.asarray([getattr(s, k) for s in surfaces]) for k in ("low", "high"))
    first = np.asarray([s.points[0] for s in surfaces])
    alone = np.asarray([s.adjacent not in by_name for s in surfaces])
    out = []
    for i, s in enumerate(surfaces):
        if not alone[i]:
            other = by_name[s.adjacent]
            fits = other.adjacent == s.name and abs(s.area - other.area) <= max(0.05, 0.05 * s.area)
            if not fits and (s.name < other.name or other.adjacent != s.name):
                out.append(Finding("PARTNER", s.space, s.area, [s.name, other.name], other=other.space))
            continue
        away = (first - first[i]) @ s.normal
        near = alone & (normals @ s.normal < -0.98) & (away >= -_ON) & (away <= gap)
        near &= (np.maximum(low, low[i]) - np.minimum(high, high[i]) <= gap).all(axis=1)
        for j in np.nonzero(near)[0]:
            other = surfaces[j]
            if j == i or other.space == s.space:
                continue
            size = _shared(s, other)
            if size > _MIN_AREA:
                pair = found[tuple(sorted((s.space, other.space)))]
                pair[0] += size / 2  # met from both sides
                pair[1] |= {s.name, other.name}
    return out + [Finding("UNMATCHED", a, size, sorted(names), other=b) for (a, b), (size, names) in found.items()]


def _check_openings(openings, by_name) -> list:
    """Openings without wall, partner or place."""
    found, names, used = [], {o.name: o for o in openings}, defaultdict(list)
    for o in openings:
        wall = by_name.get(o.parent)
        if wall is None:
            found.append(Finding("OPENING_WALL", o.space, o.area, [o.name]))
            continue
        used[wall.name].append(o)
        if (o.low < wall.low - _ON).any() or (o.high > wall.high + _ON).any():
            found.append(Finding("OPENING_WALL", o.space, o.area, [o.name, wall.name]))
        partner = names.get(o.adjacent)
        if (wall.adjacent in by_name) != (partner is not None) or (partner and partner.adjacent != o.name):
            found.append(Finding("OPENING_PARTNER", o.space, o.area, [o.name]))
    for name, own in used.items():
        if (size := sum(o.area for o in own)) > 1.001 * by_name[name].area + 1e-4 and len(own) > 1:
            found.append(Finding("OPENING_WALL", by_name[name].space, size, [name, *(o.name for o in own)]))
    return found


def check(surfaces, openings=(), shells: dict | None = None, gap: float = GAP) -> list:
    """All problems of a model, sorted by kind and size.

    Args:
        surfaces: Floors, walls, ceilings and roofs (`Surface`, metres).
        openings: Windows and doors.
        shells: ``{space: {"faces": polygons, "area": stated floor area}}`` of an imported gbXML file; the area
            is only used without level faces.
        gap: Distances up to this are wall thickness, not a missing surface.
    """
    surfaces = [s for s in surfaces if s.area > 1e-6]
    openings, shells = [o for o in openings if o.area > 1e-6], shells or {}
    rooms = defaultdict(list)
    for s in surfaces:
        rooms[s.space].append(s)
    flat = [s for s in surfaces if s.flat]
    found, plans = [], {}
    for space, own in rooms.items():
        shell = shells.get(space)
        faces = [Surface("", space, f) for f in shell["faces"] if len(f) > 2] if shell else []
        others = [s for s in flat if s.space != space]
        faces = [f for f in faces if f.flat and f.area > 1e-6]
        problems, plan, bottom, top = _check_room(space, own, others, faces, gap)
        found += problems + _doubled(space, own)
        if plan is None or not len(plan[0]):
            continue
        plans[space] = plan, bottom, top
        stated, area = (shell or {}).get("area") or 0.0, plan[1] * len(plan[0])
        if faces:  # the stated area may count several floors one above the other, or next to nothing for a shaft
            apart, stated = _apart([s for s in own if s.flat], faces, gap + 0.1), area
        else:
            apart = abs(area - stated) if stated else 0.0
        if apart > max(1.0, 0.1 * stated):
            found.append(Finding("FLOOR_AREA", space, apart, [s.name for s in own if s.flat]))
        if same := [s for s in own if s.same_room]:
            found.append(Finding("SAME_ROOM", space, sum(s.area for s in same), [s.name for s in same]))
    by_name = {s.name: s for s in surfaces}
    found += _overlaps(plans, rooms)
    if surfaces:
        found += _contacts(surfaces, by_name, gap)
    found += _check_openings(openings, by_name)
    order = list(KINDS)
    for f in found:
        f.size = float(f.size)
    return sorted(found, key=lambda f: (order.index(f.kind), -f.size, f.space))
