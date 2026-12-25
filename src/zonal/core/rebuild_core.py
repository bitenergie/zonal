"""Rebuild rooms with vertical walls that coincide (pure python, no bpy): prisms, or walls under the roof faces.

A room is described by its floor outline and two heights. The outlines of all rooms are aligned together: walls
closer than the gap distance end up on one line, so that neighbouring rooms share their walls and corners.
Faces are lists of ``(x, y, z)``; an outline is a list of loops of ``(x, y)``, the outer one first and
counter-clockwise, holes clockwise.
"""

from __future__ import annotations

import heapq
import itertools
import math
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass, field

from . import cleanup_core as cc
from .geometry import polygon_normal
from .geometry import unit as unit_vector
from .mesh2d_core import (
    _VertexIndex,
    faces_from_segments,
    inside_xy,
    ray_hit,
    split_pinched,
    split_points,
)
from .tools_geometry import _interior_point, _seg_dist, area2d

_NS = "{http://www.gbxml.org/schema}"
_UNITS = {"Meters": 1.0, "Feet": 0.3048, "Inches": 0.0254, "Centimeters": 0.01, "Millimeters": 0.001}
_FLAT = 0.02  # m: vertices closer in height are on one level
_ANGLE = math.radians(3.0)  # walls within this angle share a direction
_MIN_AREA = 0.1  # m2: smaller outlines are dropped
_THIN = 0.012  # m: OpenStudio refuses thinner surfaces, so smaller jogs of an outline are removed
_WALL = 0.2  # faces with a smaller normal z are walls, also when they lean a little


@dataclass
class Room:
    """Outline loops, floor height and top height. `area` is the floor area of the source.

    A room under a sloped roof has `roofs` = ``[(plan polygon, (a, b, c))]`` with the roof planes z = a x + b y + c;
    any other room is a prism.
    """

    name: str
    loops: list
    z0: float
    z1: float
    area: float = 0.0
    roofs: list = field(default_factory=list)
    faces: list = field(default_factory=list)  # ("floor" | "ceiling" | "wall", polygon), set by `rebuild`


# --- reading ---------------------------------------------------------------------------------------


def gbxml_shells(path) -> dict:
    """``{space id: {"faces": [polygons], "area": m2, "volume": m3}}`` of a gbXML file (stated values, else 0).

    The faces are the ShellGeometry; the space id is the name of the imported space.
    """
    root = ET.parse(path).getroot()
    unit = _UNITS.get(root.get("lengthUnit"), 1.0)
    area_unit = {"SquareFeet": 0.3048**2, "SquareInches": 0.0254**2}.get(root.get("areaUnit"), 1.0)
    volume_unit = {"CubicFeet": 0.3048**3, "CubicInches": 0.0254**3}.get(root.get("volumeUnit"), 1.0)
    shells = {}
    for space in root.iter(f"{_NS}Space"):
        closed = space.find(f"{_NS}ShellGeometry/{_NS}ClosedShell")
        if closed is None:
            continue
        faces = [[tuple(float(c.text) * unit for c in p) for p in loop] for loop in closed.findall(f"{_NS}PolyLoop")]
        if faces:
            area = float(space.findtext(f"{_NS}Area") or 0) * area_unit
            volume = float(space.findtext(f"{_NS}Volume") or 0) * volume_unit
            shells[space.get("id")] = {"faces": faces, "area": area, "volume": volume}
    return shells


# --- one room --------------------------------------------------------------------------------------


def _normal_z(face) -> float:
    """Z component of the unit normal of a polygon."""
    n = [0.0, 0.0, 0.0]
    for a, b in zip(face, face[1:] + face[:1]):
        n[0] += (a[1] - b[1]) * (a[2] + b[2])
        n[1] += (a[2] - b[2]) * (a[0] + b[0])
        n[2] += (a[0] - b[0]) * (a[1] + b[1])
    length = math.hypot(*n)
    return n[2] / length if length else 0.0


def _odd_loops(segments, tol: float) -> list:
    """Closed loops of the edges that are used an odd number of times (the boundary of a face union)."""
    index = _VertexIndex(tol)
    uses: Counter = Counter()
    for (a, b), splits in zip(segments, split_points(segments, tol)):
        dx, dy = b[0] - a[0], b[1] - a[1]
        pts = sorted([a, b] + splits, key=lambda p: (p[0] - a[0]) * dx + (p[1] - a[1]) * dy)
        ids = [index.get((p[0], p[1])) for p in pts]
        for u, v in itertools.pairwise(ids):
            if u != v:
                uses[min(u, v), max(u, v)] += 1
    neighbours: dict = {}
    for (u, v), n in uses.items():
        if n % 2:
            neighbours.setdefault(u, []).append(v)
            neighbours.setdefault(v, []).append(u)
    if any(len(v) % 2 for v in neighbours.values()):
        return []  # the outline does not close
    loops = []
    while neighbours:
        start = v = next(iter(neighbours))
        cycle = [start]
        while True:
            u = neighbours[v].pop()
            neighbours[u].remove(v)
            for k in (u, v):
                if k in neighbours and not neighbours[k]:
                    del neighbours[k]
            if u == start:
                break
            cycle.append(u)
            v = u
        loops += [[index.pts[i] for i in part] for part in split_pinched(cycle)]
    return loops


def _oriented(loops, smallest: float = _MIN_AREA) -> list:
    """Outer loops counter-clockwise, holes clockwise, biggest first (holes told apart by nesting depth)."""
    loops = sorted((lp for lp in loops if abs(area2d(lp)) >= smallest), key=lambda lp: -abs(area2d(lp)))
    out = []
    for i, lp in enumerate(loops):
        point = _interior_point(lp)
        hole = sum(inside_xy(point, other) for other in loops[:i]) % 2
        out.append(lp[::-1] if (area2d(lp) < 0) != bool(hole) else lp)
    return out


def area_of(loops) -> float:
    """Floor area of an outline (holes are clockwise, so they subtract)."""
    return sum(area2d(lp) for lp in loops)


def _union(faces, tol: float) -> list:
    """Outline of the area covered by the faces seen from above (they may overlap)."""
    plans = [[(p[0], p[1]) for p in f] for f in faces]
    plans = [p for p in plans if abs(area2d(p)) > 0.01]
    segments = [((*a, 0.0), (*b, 0.0)) for p in plans for a, b in zip(p, p[1:] + p[:1])]
    if not segments:
        return []
    verts, cells, _ = faces_from_segments(segments, tol)
    boxes = [(*map(min, zip(*p)), *map(max, zip(*p))) for p in plans]
    edges = []
    for cell in cells:
        poly = [(verts[i][0], verts[i][1]) for i in cell]
        if abs(area2d(poly)) <= 1e-4:
            continue
        x, y = point = _interior_point(poly)
        if any(b[0] <= x <= b[2] and b[1] <= y <= b[3] and inside_xy(point, p) for p, b in zip(plans, boxes)):
            edges += [((*a, 0.0), (*b, 0.0)) for a, b in zip(poly, poly[1:] + poly[:1])]
    return _oriented(_odd_loops(edges, tol))


def _is_level(face) -> bool:
    """Whether a face is horizontal."""
    return max(p[2] for p in face) - min(p[2] for p in face) <= _FLAT


def _roof_plane(face):
    """``(a, b, c)`` of the plane z = a x + b y + c through a face that is not vertical."""
    n = [0.0, 0.0, 0.0]
    for a, b in zip(face, face[1:] + face[:1]):
        n[0] += (a[1] - b[1]) * (a[2] + b[2])
        n[1] += (a[2] - b[2]) * (a[0] + b[0])
        n[2] += (a[0] - b[0]) * (a[1] + b[1])
    centre = [sum(p[i] for p in face) / len(face) for i in range(3)]
    a, b = -n[0] / n[2], -n[1] / n[2]
    return a, b, centre[2] - a * centre[0] - b * centre[1]


def _outline_at(faces, z: float, tol: float) -> list:
    """Outline loops of the level faces at the height `z`."""
    segments = [(a, b) for f in faces if abs(f[0][2] - z) <= _FLAT for a, b in zip(f, f[1:] + f[:1])]
    return _oriented(_odd_loops(segments, max(tol, 0.005))) if segments else []


def _cut_outline(faces, z: float) -> list:
    """Outline loops of a horizontal cut through the walls."""
    cuts = []
    for f in faces:
        hits = [
            (a[0] + (b[0] - a[0]) * (z - a[2]) / (b[2] - a[2]), a[1] + (b[1] - a[1]) * (z - a[2]) / (b[2] - a[2]), z)
            for a, b in zip(f, f[1:] + f[:1])
            if (a[2] > z) != (b[2] > z)
        ]
        if len(hits) == 2:
            cuts.append(tuple(hits))
    return _oriented(_odd_loops(cuts, 0.02))


def _level_outline(faces, z0: float, z1: float, tol: float, area: float, volume: float):
    """``(outline loops, floor height, ceiling height)`` of a room with level floor and ceiling, or why there is none.

    The outline of the floor or ceiling faces between the lowest and the highest point. If that does not fit the
    stated values (a plenum or a shaft in the shell, missing faces), the pair of levels that does.
    """
    level = [f for f in faces if _is_level(f)]
    loops = max((_outline_at(level, z, tol) for z in (z0, z1)), key=area_of)
    loops = loops or _cut_outline(faces, (z0 + z1) / 2 + 1e-4)

    if area < 0.5:  # nothing stated to check against (wall cavities)
        volume = 0.0

    def fits(found, height, least=0.9):
        """Whether a prism has at least the stated area and the stated volume (unknown values fit)."""
        size = area_of(found)
        return bool(found) and size >= least * area and (not volume or abs(size * height - volume) <= 0.15 * volume)

    if fits(loops, z1 - z0):
        return loops, z0, z1
    heights = sorted({round(z, 2) for z in [*(f[0][2] for f in level), z0, z1]})
    candidates = []
    for i, low in enumerate(heights):
        for high in heights[i + 1 :]:
            if high - low >= 0.5:
                here = [f for f in level if min(abs(f[0][2] - low), abs(f[0][2] - high)) <= _FLAT]
                outlines = (_outline_at(here, low, tol), _outline_at(here, high, tol), _union(here, max(tol, 0.005)))
                candidates += [(found, low, high) for found in outlines if found]
    union = _union(level, max(tol, 0.005))
    if union:
        candidates.append((union, z0, z1))
    # second pass: the stated area may count several levels of one room, then the volume decides
    for least in (0.9, 0.45) if volume else (0.9,):
        found = [c for c in candidates if fits(c[0], c[2] - c[1], least)]
        if found:

            def error(c):
                """Distance from the stated volume, without one the taller the better."""
                height = c[2] - c[1]
                return abs(area_of(c[0]) * height - volume) if volume else -height

            return min(found, key=error)
    # without a fit: the shell as it is, but no plenum or shaft stacked into one much larger room
    plain = len(heights) == 2 or not volume or area_of(loops) * (z1 - z0) <= 1.5 * volume
    if loops and area_of(loops) >= 0.9 * area and plain:
        return loops, z0, z1
    return "incomplete floor and ceiling" if union or loops else "no closed floor outline"


def _straighten(loop, tol: float = 0.15) -> list:
    """Douglas-Peucker on a closed outline: diagonals drawn as small steps become straight."""
    far = max(range(len(loop)), key=lambda i: math.dist(loop[0], loop[i]))

    def reduce(points):
        """The points of an open line that are needed to stay within `tol`."""
        a, b = points[0], points[-1]
        k = max(range(1, len(points) - 1), key=lambda i: _seg_dist(points[i], a, b), default=0)
        if not k or _seg_dist(points[k], a, b) <= tol:
            return [a, b]
        return reduce(points[: k + 1])[:-1] + reduce(points[k:])

    out = reduce(loop[: far + 1])[:-1] + reduce([*loop[far:], loop[0]])[:-1]
    return out if len(out) >= 3 else loop


def footprint(faces, tol: float = 1e-3, area: float = 0.0, volume: float = 0.0):
    """``(outline loops, z0, z1, roofs)`` of a room shell, or a string saying why it cannot be rebuilt.

    `area` and `volume` are the values stated for the room (0 = unknown); an outline that fits neither is rejected.
    `roofs` is empty for a room with a level ceiling, see `Room`.
    """
    zs = [p[2] for f in faces for p in f]
    z0, z1 = min(zs), max(zs)
    if z1 - z0 < 0.5:
        return "too low"
    tilted = [f for f in faces if not _is_level(f) and abs(_normal_z(f)) >= _WALL]
    if not tilted:
        found = _level_outline(faces, z0, z1, tol, area, volume)
        if isinstance(found, str):
            return "no floor area" if area < 0.5 and volume < 2.0 else found
        return *found, []
    if any(max(p[2] for p in f) - z0 < 0.3 for f in tilted):
        return "sloped floor"
    covering = [f for f in faces if abs(_normal_z(f)) >= _WALL]
    loops = _union(covering, max(tol, 0.005))
    if not loops:
        return "no closed floor outline"
    if area_of(loops) < 0.9 * area:
        return "incomplete floor and ceiling"
    roofs = []
    for f in covering:
        if sum(p[2] for p in f) / len(f) - z0 > 0.3:
            plan = [(p[0], p[1]) for p in f]
            keep = cc.keyhole_loops(plan)  # the openings in a roof (cut in by a slit) do not shape it
            outline = _simplify([plan[i] for i in keep[0]], 0.005) if keep else []
            if outline:
                roofs.append((_straighten(outline) if len(outline) > 12 else outline, _roof_plane(f)))
    return (loops, z0, z1, roofs) if roofs else "no ceiling"


def _simplify(loop, tol: float) -> list:
    """Without repeated points, collinear points and zero width spikes."""
    out = list(loop)
    i = 0
    while i < len(out) and len(out) >= 3:
        a, b, c = out[i - 1], out[i], out[(i + 1) % len(out)]
        base = math.dist(a, c)
        if (
            math.dist(a, b) <= tol
            or base <= tol
            or abs((c[0] - a[0]) * (b[1] - a[1]) - (c[1] - a[1]) * (b[0] - a[0])) <= tol * base
        ):
            del out[i]
            i = max(i - 1, 0)
        else:
            i += 1
    return out if len(out) >= 3 else []


def _clean_loops(loops, tol: float, hole_area: float, segment: float) -> list:
    """Small holes, short segments and self-intersections of one outline."""
    out = []
    for i, loop in enumerate(loops):
        if i and abs(area2d(loop)) < hole_area:
            continue
        loop = _simplify(loop, tol)
        if loop and segment:
            loop = _simplify(cc.remove_short(loop, segment, tol)[0], tol)
        if loop:
            loop = _simplify(cc.largest_part(loop, tol), tol)
        if loop and abs(area2d(loop)) >= _MIN_AREA:
            out.append(loop)
        elif not i:
            return []
    return _oriented(out)


# --- alignment -------------------------------------------------------------------------------------


def _directions(edges) -> list:
    """Dominant wall directions (radians, 0..pi), and per edge the index of its direction in ``edge["d"]``."""
    directions: list = []
    left = sorted(edges, key=lambda e: -e["length"])
    while left:
        seed = left[0]["angle"]
        mine, rest = [], []
        for e in left:
            diff = (e["angle"] - seed + math.pi / 2) % math.pi - math.pi / 2
            (mine if abs(diff) <= _ANGLE else rest).append((e, diff) if abs(diff) <= _ANGLE else e)
        mean = seed + sum(e["length"] * d for e, d in mine) / sum(e["length"] for e, _ in mine)
        for e, _ in mine:
            e["d"] = len(directions)
        directions.append(mean)
        left = rest
    return directions


def _conflict(a, b, tol: float, run: float) -> bool:
    """Whether two wall groups hold opposite walls of one room facing each other over more than `run`.

    Joining them would flatten the room; shorter runs are notches, which may close.
    """
    for e in a:
        for f in b:
            if (
                e["room"] == f["room"]
                and e["side"] != f["side"]
                and abs(e["offset"] - f["offset"]) > tol
                and min(e["hi"], f["hi"]) - max(e["lo"], f["lo"]) > run
            ):
                return True
    return False


def _cluster(edges, gap: float, tol: float) -> list:
    """Groups of parallel edges not wider than `gap`: facing walls are joined first, closest ones first."""
    edges = sorted(edges, key=lambda e: e["offset"])
    groups = [[e] for e in edges]
    after = list(range(1, len(groups))) + [None]
    before = [None] + list(range(len(groups) - 1))
    version = [0] * len(groups)
    heap: list = []

    def push(i):
        """Queue joining the group i with the next one if that stays narrow enough."""
        j = after[i]
        if j is not None and (width := groups[j][-1]["offset"] - groups[i][0]["offset"]) <= gap:
            facing = len({e["side"] for e in groups[i]}) == 1 == len({e["side"] for e in groups[j]})
            facing = facing and groups[i][0]["side"] != groups[j][0]["side"]
            heapq.heappush(heap, (not facing, width, i, j, version[i], version[j]))

    for i in range(len(groups)):
        push(i)
    while heap:
        *_, i, j, vi, vj = heapq.heappop(heap)
        if version[i] != vi or version[j] != vj or _conflict(groups[i], groups[j], tol, 2 * gap):
            continue
        groups[i] = groups[i] + groups[j]
        version[i] += 1
        version[j] += 1
        groups[j] = []
        after[i] = after[j]
        if after[i] is not None:
            before[after[i]] = i
        push(i)
        if before[i] is not None:
            push(before[i])
    return [g for g in groups if g]


def _position(group) -> float:
    """Where the walls of a group go: between the two sides, else on the longest wall."""
    sides = {}
    for side in (1, -1):
        mine = [e for e in group if e["side"] == side]
        if mine:
            sides[side] = sum(e["offset"] * e["length"] for e in mine) / sum(e["length"] for e in mine)
    if len(sides) == 2:
        return (sides[1] + sides[-1]) / 2
    return max(group, key=lambda e: e["length"])["offset"]


def _edges(rooms, tol: float) -> list:
    """One record per outline segment of every room."""
    edges = []
    for r, room in enumerate(rooms):
        for k, loop in enumerate(room.loops):
            for i, (a, b) in enumerate(zip(loop, loop[1:] + loop[:1])):
                length = math.dist(a, b)
                if length > tol:
                    angle = math.atan2(b[1] - a[1], b[0] - a[0]) % math.pi
                    edges.append({"room": r, "loop": k, "i": i, "a": a, "b": b, "length": length, "angle": angle})
    return edges


def align(rooms, gap: float, tol: float = 1e-3):
    """Move the walls of all rooms onto common lines: those closer than `gap` coincide. Changes `rooms`."""
    edges = _edges(rooms, tol)
    if not edges:
        return
    directions = _directions(edges)
    for d, angle in enumerate(directions):
        u = (math.cos(angle), math.sin(angle))
        n = (-u[1], u[0])
        mine = [e for e in edges if e["d"] == d]
        for e in mine:
            a, b = e["a"], e["b"]
            e["offset"] = (a[0] * n[0] + a[1] * n[1] + b[0] * n[0] + b[1] * n[1]) / 2
            e["lo"], e["hi"] = sorted((a[0] * u[0] + a[1] * u[1], b[0] * u[0] + b[1] * u[1]))
            # the room is on the left of the travel direction
            e["side"] = 1 if (-(b[1] - a[1]) * n[0] + (b[0] - a[0]) * n[1]) > 0 else -1
        for c, group in enumerate(_cluster(mine, gap, tol)):
            position = _position(group)
            for e in group:
                e["line"] = (n, position, (d, c))
    by_loop: dict = {}
    for e in edges:
        by_loop.setdefault((e["room"], e["loop"]), []).append(e)
    for (r, k), loop_edges in by_loop.items():
        rooms[r].loops[k] = _simplify(_corners(sorted(loop_edges, key=lambda e: e["i"]), gap), tol)


def _foot(p, line):
    """Foot of `p` on the line ``n . x = c``."""
    n, c, _ = line
    d = c - (p[0] * n[0] + p[1] * n[1])
    return (p[0] + d * n[0], p[1] + d * n[1])


def _corners(edges, gap: float) -> list:
    """The outline made by the new lines of consecutive edges."""
    out = []
    for e, f in zip(edges[-1:] + edges[:-1], edges):
        (n1, c1, key1), (n2, c2, key2) = e["line"], f["line"]
        old = f["a"]
        if key1 == key2:
            out.append(_foot(old, f["line"]))
            continue
        det = n1[0] * n2[1] - n1[1] * n2[0]
        if abs(det) > 1e-6:
            p = ((c1 * n2[1] - c2 * n1[1]) / det, (n1[0] * c2 - n2[0] * c1) / det)
            if math.dist(p, old) <= 4 * gap:
                out.append(p)
                continue
        out += [_foot(old, e["line"]), _foot(old, f["line"])]  # (nearly) parallel: keep a short step
    return out


# --- original walls ----------------------------------------------------------------------------------

_CELL = 2.0  # grid cell of the wall index
_STEP = 0.25  # distance of the points that look for an original wall
_TURN = math.cos(math.radians(25))  # facets of a curved wall differ between neighbouring rooms


class _Walls:
    """Plan segments of the original walls, indexed by grid cell."""

    def __init__(self, walls, reach: float):
        self.reach, self.segments, self.cells = reach, [], {}
        for poly in walls:
            n = unit_vector(polygon_normal(poly))
            if n == (0.0, 0.0, 0.0) or abs(n[2]) > _WALL:
                continue
            ordered = sorted(poly, key=lambda p: p[1] * n[0] - p[0] * n[1])
            a, b = ordered[0][:2], ordered[-1][:2]
            length = math.dist(a, b)
            if length < 0.1:
                continue
            d = ((b[0] - a[0]) / length, (b[1] - a[1]) / length)
            if d[0] < -1e-9 or (abs(d[0]) <= 1e-9 and d[1] < 0):  # both sides of a wall give one line
                a, b, d = b, a, (-d[0], -d[1])
            normal = (-d[1], d[0])
            offset = normal[0] * a[0] + normal[1] * a[1]
            key = (round(math.atan2(d[1], d[0]), 2), round(offset, 1))
            zs = [p[2] for p in poly]
            i = len(self.segments)
            self.segments.append((a, d, length, (normal, offset, key), min(zs), max(zs)))
            for cell in self._cells(a, b, reach):
                self.cells.setdefault(cell, []).append(i)

    @staticmethod
    def _cells(a, b, pad: float):
        low, high = (tuple(f(a[i], b[i]) for i in (0, 1)) for f in (min, max))
        for x in range(math.floor((low[0] - pad) / _CELL), math.floor((high[0] + pad) / _CELL) + 1):
            for y in range(math.floor((low[1] - pad) / _CELL), math.floor((high[1] + pad) / _CELL) + 1):
                yield x, y

    def near(self, p, t, z0: float, z1: float):
        """Line of the closest wall that runs along the direction `t` next to `p`, within the room's height."""
        best, line = self.reach, None
        for i in self.cells.get((math.floor(p[0] / _CELL), math.floor(p[1] / _CELL)), ()):
            a, d, length, found, low, high = self.segments[i]
            if abs(d[0] * t[0] + d[1] * t[1]) < _TURN or min(high, z1) - max(low, z0) < 0.5:
                continue
            x, y = p[0] - a[0], p[1] - a[1]
            away = abs(y * d[0] - x * d[1])
            if away <= best and -self.reach <= x * d[0] + y * d[1] <= length + self.reach:
                best, line = away, found
        return line


def _snap_loop(loop, walls: _Walls, z0: float, z1: float) -> list:
    """The outline with its sides moved onto the original walls next to them."""
    runs = []  # [first point, last point, line, is an original wall]
    for a, b in zip(loop, loop[1:] + loop[:1]):
        length = math.dist(a, b)
        if length < 1e-6:
            continue
        t = ((b[0] - a[0]) / length, (b[1] - a[1]) / length)
        normal = (-t[1], t[0])
        offset = normal[0] * a[0] + normal[1] * a[1]
        own = (normal, offset, (round(math.atan2(t[1], t[0]) % math.pi, 2), round(a[0], 3), round(a[1], 3)))
        count = max(math.ceil(length / _STEP), 1)
        for i in range(count):
            p = (a[0] + (b[0] - a[0]) * (i + 0.5) / count, a[1] + (b[1] - a[1]) * (i + 0.5) / count)
            found = walls.near(p, t, z0, z1)
            line = found or own
            if runs and runs[-1][2][2] == line[2]:
                runs[-1][1] = p
            else:
                runs.append([p, p, line, found is not None])
    # drop the crumbs at corners, where the points are next to no wall or to a passing one
    kept = [r for r in runs if math.dist(r[0], r[1]) >= (_STEP if r[3] else walls.reach)]
    if len(kept) < 3 or not any(r[3] for r in kept):
        return loop
    out = _corners([{"a": r[0], "b": r[1], "line": r[2]} for r in kept], walls.reach)
    return _simplify(out, 0.02)


def snap_walls(rooms, walls, reach: float, keep=frozenset()):
    """Move the outlines of `rooms` onto the original `walls` (polygons) within `reach`, which both rooms
    of a wall share; a room that would change its area much keeps its outline."""
    index = _Walls(walls, reach)
    if not index.segments:
        return
    for room in rooms:
        if room.name in keep:
            continue
        loops = [_snap_loop(lp, index, room.z0, room.z1) for lp in room.loops]
        before, after = area_of(room.loops), area_of([lp for lp in loops if lp]) if loops[0] else 0.0
        if abs(after - before) <= 0.25 * before:
            room.loops = [lp for lp in loops if lp]


def stitch(rooms, reach: float, keep=frozenset()):
    """Move the sides of each room onto the neighbours within `reach`, largest room first: alignment alone
    leaves walls apart that run at slightly different angles."""
    placed = []
    for room in sorted(rooms, key=lambda r: -area_of(r.loops)):
        low, high = (tuple(f(p[i] for lp in room.loops for p in lp) for i in (0, 1)) for f in (min, max))
        walls = [
            [(*a, other.z0), (*b, other.z0), (*b, other.z1), (*a, other.z1)]
            for other, olow, ohigh in placed
            if min(other.z1, room.z1) - max(other.z0, room.z0) >= 0.5
            and all(low[i] <= ohigh[i] + reach and high[i] >= olow[i] - reach for i in (0, 1))
            for lp in other.loops
            for a, b in zip(lp, lp[1:] + lp[:1])
        ]
        if walls and room.name not in keep:
            index = _Walls(walls, reach)
            loops = [lp for lp in (_snap_loop(lp, index, room.z0, room.z1) for lp in room.loops) if len(lp) > 2]
            before = area_of(room.loops)
            if loops and abs(area_of(loops) - before) <= 0.25 * before:
                room.loops = loops
        placed.append((room, low, high))


# --- faces -----------------------------------------------------------------------------------------


def _node_loops(rooms, tol: float):
    """Insert into every outline the corners of all other outlines that lie on it, so walls split alike."""
    index = _VertexIndex(tol)
    for room in rooms:
        room.loops = [[index.pts[index.get(p)] for p in loop] for loop in room.loops]
    xs = sorted(index.pts)
    keys = [p[0] for p in xs]
    from bisect import bisect_left, bisect_right

    for room in rooms:
        loops = []
        for loop in room.loops:
            out = []
            for a, b in zip(loop, loop[1:] + loop[:1]):
                out.append(a)
                near = xs[bisect_left(keys, min(a[0], b[0]) - tol) : bisect_right(keys, max(a[0], b[0]) + tol)]
                on = [p for p in near if _seg_dist(p, a, b) <= tol and math.dist(p, a) > tol and math.dist(p, b) > tol]
                out += sorted(on, key=lambda p: math.dist(a, p))
            loops.append(out)
        room.loops = loops


def flat_pieces(loops, tol: float = 1e-3) -> list:
    """The floor of an outline as simple polygons: a part with a hole is cut in two."""
    outers = sorted((lp for lp in loops if area2d(lp) > 0), key=area2d)
    holes: list = [[] for _ in outers]
    for hole in (lp for lp in loops if area2d(lp) < 0):
        point = _interior_point(hole)
        for i, outer in enumerate(outers):
            if area2d(outer) > -area2d(hole) and inside_xy(point, outer):
                holes[i].append(hole)
                break
    pieces = []
    for outer, inner in zip(outers, holes):
        pieces += _cut_holes(outer, inner, tol) if inner else [outer]
    return pieces


def _cut_holes(outer, holes, tol: float) -> list:
    """Cells of an outline with holes, made simple by a cut from each side of every hole."""
    segs, owner = [], []
    for k, loop in enumerate([outer, *holes]):
        for a, b in zip(loop, loop[1:] + loop[:1]):
            segs.append(((*a, 0.0), (*b, 0.0)))
            owner.append(k)
    reach = 2 * max(math.dist(p, q) for p in outer for q in outer)
    for k, hole in enumerate(holes, 1):
        for start, direction in ((min(hole), (-1.0, 0.0)), (max(hole), (1.0, 0.0))):
            skip = {i for i, o in enumerate(owner) if o == k}
            hit = ray_hit(start, direction, segs, reach, tol, skip)
            if hit:
                end = (start[0] + direction[0] * hit[0], start[1] + direction[1] * hit[0], 0.0)
                segs.append(((*start, 0.0), end))
                owner.append(-1)
    verts, cells, _ = faces_from_segments(segs, tol)
    pieces = []
    for cell in cells:
        poly = [(verts[i][0], verts[i][1]) for i in cell]
        point = _interior_point(poly)
        if inside_xy(point, outer) and not any(inside_xy(point, h) for h in holes):
            pieces.append(poly)
    return pieces


def _prism(room, tol: float) -> list:
    """Floor, ceiling and walls of a room, all normals pointing out."""
    faces = []
    for piece in flat_pieces(room.loops, tol):
        faces.append(("floor", [(*p, room.z0) for p in reversed(piece)]))
        faces.append(("ceiling", [(*p, room.z1) for p in piece]))
    for loop in room.loops:
        for a, b in zip(loop, loop[1:] + loop[:1]):
            faces.append(("wall", [(*a, room.z0), (*b, room.z0), (*b, room.z1), (*a, room.z1)]))
    return faces


def _at(plane, p) -> float:
    """Height of the plane z = a x + b y + c at a plan point."""
    return plane[0] * p[0] + plane[1] * p[1] + plane[2]


def _cells(room, tol: float) -> list:
    """``[(plan polygon, roof plane)]``: the floor divided at the roof edges."""
    segments = [((*a, 0.0), (*b, 0.0)) for lp in room.loops for a, b in zip(lp, lp[1:] + lp[:1])]
    segments += [((*a, 0.0), (*b, 0.0)) for poly, _ in room.roofs for a, b in zip(poly, poly[1:] + poly[:1])]
    verts, cells, _ = faces_from_segments(segments, max(tol, 0.005))
    out, planes = [], []
    for cell in cells:
        poly = [(verts[i][0], verts[i][1]) for i in cell]
        if abs(area2d(poly)) < 1e-3:
            continue
        x, y = point = _interior_point(poly)
        if sum(inside_xy(point, lp) for lp in room.loops) % 2 == 0:
            continue
        over = [plane for roof, plane in room.roofs if inside_xy(point, roof)]
        if over:
            plane = max(over, key=lambda p: p[0] * x + p[1] * y + p[2])
        else:  # beyond the old walls: go on with the nearest roof
            plane = min(
                room.roofs, key=lambda r: min(_seg_dist(point, a, b) for a, b in zip(r[0], r[0][1:] + r[0][:1]))
            )[1]
        same = next((q for q in planes if all(abs(_at(q, p) - _at(plane, p)) <= 0.02 for p in poly)), None)
        if same is None:
            planes.append(plane)
        out.append((poly, same or plane))
    return out


def _roofed(room, tol: float) -> list:
    """Floor, ceilings and walls of a room under sloped roofs, all normals pointing out."""
    cells = _cells(room, tol)
    at: dict = {}  # plan point -> the heights the planes give there
    for poly, plane in cells:
        for p in poly:
            at.setdefault(p, {})[plane] = max(room.z0, plane[0] * p[0] + plane[1] * p[1] + plane[2])
    for heights in at.values():  # planes meeting in a ridge: one height
        last = None
        for plane, z in sorted(heights.items(), key=lambda kv: kv[1]):
            if last is not None and z - last <= 0.02:
                heights[plane] = last
            else:
                last = heights[plane] = room.z0 if z - room.z0 <= 0.02 else z

    def merged(polys):
        """The loops around adjoining cells."""
        edges = [((*a, 0.0), (*b, 0.0)) for q in polys for a, b in zip(q, q[1:] + q[:1])]
        return _oriented(_odd_loops(edges, 1e-4), 1e-6)  # small regions too, else walls appear beside them

    def point(p, z):
        return (p[0], p[1], z)

    corners = {p for lp in room.loops for p in lp}  # wall splits shared with the floor and the neighbour rooms
    floor = merged([q for q, _ in cells])
    faces = [("floor", [point(p, room.z0) for p in reversed(piece)]) for piece in flat_pieces(floor, tol)]
    regions = {plane: merged([q for q, pl in cells if pl == plane]) for plane in sorted({pl for _, pl in cells})}
    for plane, loops in regions.items():
        for piece in flat_pieces(loops, tol):
            faces.append(("ceiling", [point(p, _height(at, p, plane)) for p in piece]))
    owner = {(a, b): plane for plane, loops in regions.items() for lp in loops for a, b in zip(lp, lp[1:] + lp[:1])}
    for plane, loops in regions.items():
        for loop in loops:
            for run in _runs(loop, owner, corners, tol):
                a, b = run
                other = owner.get((b, a)) or _facing(owner, a, b, tol)
                faces += _wall(at, a, b, plane, other, room.z0, tol)
    return faces


def _height(at, p, plane) -> float:
    """Height of a roof plane at a plan point."""
    return at.get(p, {}).get(plane, plane[0] * p[0] + plane[1] * p[1] + plane[2])


def _runs(loop, owner, corners, tol: float) -> list:
    """The edges of a region loop, joined where they are collinear, keep their neighbour and split no other face."""
    edges = list(zip(loop, loop[1:] + loop[:1]))
    out = [edges[0]]
    for a, b in edges[1:]:
        start, end = out[-1]
        if a not in corners and _seg_dist(a, start, b) <= tol and owner.get((end, start)) == owner.get((b, a)):
            out[-1] = (start, b)
        else:
            out.append((a, b))
    return out


def _facing(owner, a, b, tol: float):
    """The plane of a region on the other side of the edge a-b when its edges are split differently."""
    middle = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    for (c, d), plane in owner.items():
        back = (d[0] - c[0]) * (b[0] - a[0]) + (d[1] - c[1]) * (b[1] - a[1]) < 0
        if back and _seg_dist(middle, c, d) <= tol:
            return plane
    return None


def _wall(at, a, b, plane, other, z0: float, tol: float) -> list:
    """The wall under the edge a-b of a region: down to the floor, or to the lower roof beyond it."""
    high_a, high_b = max(z0, _height(at, a, plane)), max(z0, _height(at, b, plane))
    low_a, low_b = (max(z0, _height(at, a, other)), max(z0, _height(at, b, other))) if other else (z0, z0)
    rise_a, rise_b = high_a - low_a, high_b - low_b
    if max(rise_a, rise_b) <= 1e-6:
        return []
    start, end = (a, low_a, high_a), (b, low_b, high_b)
    if min(rise_a, rise_b) < -1e-6:  # the planes cross: only the part where this side is higher
        t = rise_a / (rise_a - rise_b)
        p = (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
        z = high_a + t * (high_b - high_a)
        start, end = ((p, z, z), end) if rise_a < 0 else (start, (p, z, z))
    wall = [(*start[0], start[1]), (*end[0], end[1]), (*end[0], end[2]), (*start[0], start[2])]
    wall = [p for i, p in enumerate(wall) if math.dist(p, wall[i - 1]) > tol]
    return [("wall", wall)] if len(wall) >= 3 else []


def _is_sliver(face, width: float = 0.01) -> bool:
    """Whether a face is thinner than OpenStudio's tolerance: it refuses to create such a surface."""
    area = [0.0, 0.0, 0.0]
    for a, b in zip(face, face[1:] + face[:1]):
        area[0] += (a[1] - b[1]) * (a[2] + b[2])
        area[1] += (a[2] - b[2]) * (a[0] + b[0])
        area[2] += (a[0] - b[0]) * (a[1] + b[1])
    return math.hypot(*area) < width * sum(math.dist(a, b) for a, b in zip(face, face[1:] + face[:1]))


def _is_closed(faces, tol: float = 0.01) -> bool:
    """Whether every edge of the faces meets another one (edges may be split differently on the two sides)."""
    points: list = []
    rings = []
    for _, face in faces:
        ring = []
        for p in face:
            k = next((k for k, q in enumerate(points) if math.dist(p, q) <= tol), len(points))
            if k == len(points):
                points.append(p)
            ring.append(k)
        rings.append(ring)
    uses: Counter = Counter()
    for ring in rings:
        for a, b in zip(ring, ring[1:] + ring[:1]):
            if a == b:
                continue
            u = [points[b][i] - points[a][i] for i in range(3)]
            length = sum(x * x for x in u)
            on = []
            for k, p in enumerate(points):
                t = sum((p[i] - points[a][i]) * u[i] for i in range(3)) / length
                if 0 < t < 1 and k not in (a, b) and math.dist(p, [points[a][i] + t * u[i] for i in range(3)]) <= tol:
                    on.append((t, k))
            chain = [a, *[k for _, k in sorted(on)], b]
            for x, y in itertools.pairwise(chain):
                uses[min(x, y), max(x, y)] += 1
    return sum(math.dist(points[a], points[b]) for (a, b), n in uses.items() if n % 2) <= 0.05


def _levels(values, tol: float) -> list:
    """Cluster heights: the lowest of every group closer than `tol`."""
    out: list = []
    for v in sorted(values):
        if not out or v - out[-1] > tol:
            out.append(v)
    return out


def rebuild(
    shells: dict,
    gap: float = 0.45,
    hole_area: float = 1.0,
    segment: float = 0.2,
    tol: float = 1e-3,
    areas: dict | None = None,
    volumes: dict | None = None,
    walls: list | None = None,
    keep: frozenset = frozenset(),
):
    """Rebuild room shells: ``(rooms with faces, {name: why not rebuilt})``.

    Args:
        shells: Room name -> face polygons in metres.
        gap: Walls, and floors over ceilings, closer than this are joined.
        hole_area: Holes of a floor below this area are filled.
        segment: Outline segments shorter than this are removed.
        tol: Points closer than this are the same.
        areas: Room name -> stated floor area, to reject outlines that miss a part of the room.
        volumes: Room name -> stated volume, accepted instead of the area.
        walls: Wall polygons of the original surfaces; outlines next to one move onto it.
        keep: Rooms whose outline stays where it is, despite `walls`.
    """
    rooms, skipped = [], {}
    for name, faces in shells.items():
        found = footprint(faces, tol, (areas or {}).get(name, 0.0), (volumes or {}).get(name, 0.0))
        if isinstance(found, str):
            skipped[name] = found
            continue
        loops, z0, z1, roofs = found
        area = area_of(loops)
        loops = _clean_loops(loops, tol, hole_area, segment)
        if loops:
            rooms.append(Room(name, loops, z0, z1, area, roofs))
        else:
            skipped[name] = "outline too small"
    levels = _levels([r.z0 for r in rooms], 0.3)
    for room in rooms:
        room.z0 = max(v for v in levels if v <= room.z0 + tol)
        above = [v for v in levels if v > room.z0 and abs(v - room.z1) <= gap]
        if above and not room.roofs:  # close the slab gap under the next storey
            room.z1 = min(above, key=lambda v: abs(v - room.z1))
    for room in rooms:
        for i, (poly, (a, b, c)) in enumerate(room.roofs):
            above = [v for v in levels if v > room.z0 and abs(v - c) <= gap]
            if not a and not b and above:
                room.roofs[i] = (poly, (0.0, 0.0, min(above, key=lambda v: abs(v - c))))
    if walls:
        snap_walls(rooms, walls, gap + 0.05, keep)
        for room in rooms:
            room.loops = _clean_loops(room.loops, tol, hole_area, segment) or room.loops
    align(rooms, gap, tol)
    for room in rooms:
        loops = [_simplify(cc.largest_part(lp, tol), tol) if lp else [] for lp in room.loops]
        edges = [((*a, 0.0), (*b, 0.0)) for lp in loops if lp for a, b in zip(lp, lp[1:] + lp[:1])]
        merged = _oriented(_odd_loops(edges, max(tol, 0.005))) if loops and loops[0] else []
        room.loops = [lp for lp in (_simplify(m, max(tol, _THIN)) for m in merged) if lp]
    for room in [r for r in rooms if not r.loops]:
        skipped[room.name] = "collapsed while aligning"
        rooms.remove(room)
    stitch(rooms, gap + 0.05, keep)
    _node_loops(rooms, max(tol, _THIN))
    for room in rooms:
        faces = _roofed(room, tol) if room.roofs else _prism(room, tol)
        room.faces = [(kind, face) for kind, face in faces if not _is_sliver(face)]
    for room in [r for r in rooms if r.roofs and not _is_closed(r.faces)]:
        skipped[room.name] = "roof too complex"
        rooms.remove(room)
    if opened := {r.name for r in rooms if not _is_closed(r.faces)} - keep:
        # moving onto walls or neighbours must not open a room
        return rebuild(shells, gap, hole_area, segment, tol, areas, volumes, walls, keep | opened)
    return rooms, skipped
