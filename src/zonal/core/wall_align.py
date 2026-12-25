"""Wall alignment (pure python): put the walls of neighbouring rooms onto common lines.

Used by Rebuild Rooms on room outlines: `align`, `snap_walls`, `stitch`.
"""

from __future__ import annotations

import heapq
import math

from .geometry import polygon_normal
from .geometry import unit as unit_vector
from .tools_geometry import area2d

_ANGLE = math.radians(3.0)  # walls within this angle share a direction
_WALL = 0.2  # faces with a smaller normal z are walls, also when they lean a little


def area_of(loops) -> float:
    """Floor area of an outline (holes are clockwise, so they subtract)."""
    return sum(area2d(lp) for lp in loops)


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


def _is_sliver(face, width: float = 0.01) -> bool:
    """Whether a face is thinner than OpenStudio's tolerance: it refuses to create such a surface."""
    area = [0.0, 0.0, 0.0]
    for a, b in zip(face, face[1:] + face[:1]):
        area[0] += (a[1] - b[1]) * (a[2] + b[2])
        area[1] += (a[2] - b[2]) * (a[0] + b[0])
        area[2] += (a[0] - b[0]) * (a[1] + b[1])
    return math.hypot(*area) < width * sum(math.dist(a, b) for a, b in zip(face, face[1:] + face[:1]))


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
    """Where the walls of a group go: on the fixed walls, else between the two sides, else on the longest wall."""
    if fixed := [e for e in group if e.get("fixed")]:
        return sum(e["offset"] * e["length"] for e in fixed) / sum(e["length"] for e in fixed)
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


def _assign_lines(edges, gap: float, tol: float):
    """Give every wall edge its new line ``(normal, offset, key)`` in ``edge["line"]``."""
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


def align(rooms, gap: float, tol: float = 1e-3):
    """Move the walls of all rooms onto common lines: those closer than `gap` coincide. Changes `rooms`."""
    edges = _edges(rooms, tol)
    if not edges:
        return
    _assign_lines(edges, gap, tol)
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
