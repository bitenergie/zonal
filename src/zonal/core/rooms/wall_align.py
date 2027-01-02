"""Wall alignment (pure python): put the walls of neighbouring rooms onto common lines.

Used by Rebuild Rooms on room outlines (`align`, `snap_walls`, `stitch`) and by Align Walls on the existing
surfaces (`move_walls`).
"""

from __future__ import annotations

import heapq
import itertools
import math

import numpy as np

from ..geom.geometry import loop_sides, polygon_normal
from ..geom.geometry import unit as unit_vector
from ..geom.tools_geometry import _seg_dist, area2d
from .limits import GAP, LOW, ON, STEP, WALL
from .outlines import area_of, simplify_loop
from .room_faces import is_sliver

_ANGLE = math.radians(3.0)  # walls within this angle share a direction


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

    Joining them would flatten the room; shorter runs are notches, which may close. Settled walls on two lines stay
    there.
    """
    if _settled(a) and _settled(b):
        return True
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


def _settled(edges) -> list:
    """The edges that already lie on the wall of another room, see `_settle`."""
    return [e for e in edges if e.get("settled")]


def _settle(edges, gap: float, tol: float) -> bool:
    """Mark the walls that coincide with the wall of another room, both made by an earlier run. Whether there are any.

    Without it every further run moves walls again: the lines it made can lie within `gap` of each other. In rooms
    that were never aligned walls coincide by chance; holding those would lose walls between rooms.
    """
    edges = sorted((e for e in edges if e["aligned"]), key=lambda e: (e["d"], e["offset"]))
    narrow = []
    for i, e in enumerate(edges):
        for f in itertools.islice(edges, i + 1, None):
            width = f["offset"] - e["offset"]
            if f["d"] != e["d"] or width > 2 * gap:
                break
            if e["side"] == f["side"] or min(e["hi"], f["hi"]) - max(e["lo"], f["lo"]) <= 0.1:
                continue
            if e["room"] == f["room"]:
                narrow.append((e, f))
            elif width <= 2 * tol and min(e["z1"], f["z1"]) - max(e["z0"], f["z0"]) > STEP:
                e["settled"] = f["settled"] = True
    for e, f in narrow:  # the other wall could move onto the held one and flatten the room
        if e.get("settled") or f.get("settled"):
            e["settled"] = f["settled"] = True
    return bool(_settled(edges))


def _cluster(edges, gap: float, tol: float) -> list:
    """Groups of parallel edges not wider than `gap`: facing walls are joined first, closest ones first."""
    edges = sorted(edges, key=lambda e: e["offset"])
    groups: list = []
    for e in edges:  # settled walls on one line belong together from the start
        if groups and e.get("settled") and _settled(groups[-1]) and e["offset"] - groups[-1][0]["offset"] <= 2 * tol:
            groups[-1].append(e)
        else:
            groups.append([e])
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
    """Where the walls of a group go: on the fixed or settled walls, else between the two sides, else on the longest."""
    if fixed := [e for e in group if e.get("fixed")] or _settled(group):
        return sum(e["offset"] * e["length"] for e in fixed) / sum(e["length"] for e in fixed)
    sides = {}
    for side in (1, -1):
        mine = [e for e in group if e["side"] == side]
        if mine:
            sides[side] = sum(e["offset"] * e["length"] for e in mine) / sum(e["length"] for e in mine)
    if len(sides) == 2:
        return (sides[1] + sides[-1]) / 2
    return max(group, key=lambda e: e["length"])["offset"]


def _edges(rooms, tol: float, aligned=frozenset()) -> list:
    """One record per outline segment of every room."""
    edges = []
    for r, room in enumerate(rooms):
        own = {"room": r, "aligned": room.name in aligned, "z0": room.z0, "z1": room.z1}
        for k, loop in enumerate(room.loops):
            for i, (a, b) in enumerate(loop_sides(loop)):
                length = math.dist(a, b)
                if length > tol:
                    angle = math.atan2(b[1] - a[1], b[0] - a[0]) % math.pi
                    edges.append({**own, "loop": k, "i": i, "a": a, "b": b, "length": length, "angle": angle})
    return edges


def _assign_lines(edges, gap: float, tol: float) -> bool:
    """Give every wall edge its new line ``(normal, offset, key)`` in ``edge["line"]``. Whether walls were held."""
    lines = []
    for d, angle in enumerate(_directions(edges)):
        u = (math.cos(angle), math.sin(angle))
        n = (-u[1], u[0])
        mine = [e for e in edges if e["d"] == d]
        lines.append((n, mine))
        for e in mine:
            a, b = e["a"], e["b"]
            e["offset"] = (a[0] * n[0] + a[1] * n[1] + b[0] * n[0] + b[1] * n[1]) / 2
            e["lo"], e["hi"] = sorted((a[0] * u[0] + a[1] * u[1], b[0] * u[0] + b[1] * u[1]))
            # the room is on the left of the travel direction
            e["side"] = 1 if (-(b[1] - a[1]) * n[0] + (b[0] - a[0]) * n[1]) > 0 else -1
    held = _settle(edges, gap, tol)
    for d, (n, mine) in enumerate(lines):
        for c, group in enumerate(_cluster(mine, gap, tol)):
            position = _position(group)
            for e in group:
                e["line"] = (n, position, (d, c))
    return held


def align(rooms, gap: float, tol: float = 1e-3, aligned=frozenset()) -> bool:
    """Move the walls of all rooms onto common lines: those closer than `gap` coincide. Changes `rooms`.

    Walls that the rooms named in `aligned` share already stay where they are; returns whether there were any.
    """
    edges = _edges(rooms, tol, aligned)
    if not edges:
        return False
    held = _assign_lines(edges, gap, tol)
    by_loop: dict = {}
    for e in edges:
        by_loop.setdefault((e["room"], e["loop"]), []).append(e)
    for (r, k), loop_edges in by_loop.items():
        rooms[r].loops[k] = simplify_loop(line_corners(sorted(loop_edges, key=lambda e: e["i"]), gap), tol)
    return held


def _foot(p, line):
    """Foot of `p` on the line ``n . x = c``."""
    n, c, _ = line
    d = c - (p[0] * n[0] + p[1] * n[1])
    return (p[0] + d * n[0], p[1] + d * n[1])


def line_corners(edges, gap: float) -> list:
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


def _foot_line(poly, n) -> tuple:
    """Plan segment of a wall with the normal `n`. A leaning wall is taken at its foot, where the floor ends:
    its outermost corners can be one at the top and one at the foot, which gives a line askew."""
    ordered = sorted(poly, key=lambda p: p[1] * n[0] - p[0] * n[1])
    a, b = ordered[0][:2], ordered[-1][:2]
    if abs(n[2]) < 0.01:
        return a, b
    size = math.hypot(n[0], n[1])
    nx, ny = n[0] / size, n[1] / size
    foot = min(poly, key=lambda p: p[2])
    offset = foot[0] * nx + foot[1] * ny
    return tuple(
        (p[0] + (offset - p[0] * nx - p[1] * ny) * nx, p[1] + (offset - p[0] * nx - p[1] * ny) * ny) for p in (a, b)
    )


class _Walls:
    """Plan segments of the original walls, indexed by grid cell. Those of `shared` only count where they are met."""

    def __init__(self, walls, reach: float, shared=()):
        self.reach, self.segments, self.cells, self.shared = reach, [], {}, math.inf
        for poly in itertools.chain(walls, [None], shared):
            if poly is None:
                self.shared = len(self.segments)
                continue
            n = unit_vector(polygon_normal(poly))
            if n == (0.0, 0.0, 0.0) or abs(n[2]) > WALL:
                continue
            a, b = _foot_line(poly, n)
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
            if abs(d[0] * t[0] + d[1] * t[1]) < _TURN or min(high, z1) - max(low, z0) < LOW:
                continue
            x, y = p[0] - a[0], p[1] - a[1]
            away, along = abs(y * d[0] - x * d[1]), x * d[0] + y * d[1]
            if i >= self.shared and (away > 2e-3 or not 0 <= along <= length):
                continue
            if away <= best and -self.reach <= along <= length + self.reach:
                best, line = away, found
        return line


def _snap_loop(loop, walls: _Walls, z0: float, z1: float) -> list:
    """The outline with its sides moved onto the original walls next to them."""
    runs: list = []  # [first point, last point, line, is an original wall]
    for a, b in loop_sides(loop):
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
    out = line_corners([{"a": r[0], "b": r[1], "line": r[2]} for r in kept], walls.reach)
    return simplify_loop(out, 0.02)


def _crossings(loops) -> int:
    """How often sides of the outline cross each other (touching does not count)."""
    a = np.asarray([p for lp in loops for p in lp], dtype=float).reshape(-1, 2)
    b = np.asarray([p for lp in loops for p in lp[1:] + lp[:1]], dtype=float).reshape(-1, 2)
    d = b - a
    lengths = np.maximum(np.hypot(*d.T), 1e-9)

    def beside(p):
        """Distance of every point from the line of every side (rows: sides)."""
        return (d[:, None, 0] * (p[None, :, 1] - a[:, None, 1]) - d[:, None, 1] * (p[None, :, 0] - a[:, None, 0])) / (
            lengths[:, None]
        )

    s, e = beside(a), beside(b)
    apart = (np.minimum(s, e) < -0.02) & (np.maximum(s, e) > 0.02)
    return int((apart & apart.T).sum()) // 2


def _untwist(loop, area: float = 0.25):
    """The outline without small twists at its corners, where two sides cross and swap their order."""
    loop = list(loop)
    i = 0
    while i < len(loop) > 3:
        turned = loop[i:] + loop[:i]
        for steps in (2, 3):  # the side two or three further on
            if len(turned) < steps + 3:
                break
            (ax, ay), (bx, by), (cx, cy), (dx, dy) = *turned[:2], *turned[steps : steps + 2]
            ux, uy, vx, vy = bx - ax, by - ay, dx - cx, dy - cy
            det = ux * vy - uy * vx
            if abs(det) < 1e-9:
                continue
            s = ((cx - ax) * vy - (cy - ay) * vx) / det
            t = ((cx - ax) * uy - (cy - ay) * ux) / det
            if not (1e-6 < s < 1 - 1e-6 and 1e-6 < t < 1 - 1e-6):
                continue
            at = (ax + s * ux, ay + s * uy)
            if abs(area2d([at, *turned[1 : steps + 1]])) <= area:
                loop, i = [turned[0], at, *turned[steps + 1 :]], -1
                break
        i += 1
    return loop


def snap_walls(rooms, walls, reach: float, keep=frozenset()):
    """Move the outlines of `rooms` onto the original `walls` (polygons) within `reach`, which both rooms
    of a wall share; a room that would change its area much, or whose outline would cross itself (round walls,
    a courtyard close to a facade), keeps its outline."""
    index = _Walls(walls, reach)
    if not index.segments:
        return
    for room in rooms:
        if room.name in keep:
            continue
        loops = [_untwist(_snap_loop(lp, index, room.z0, room.z1)) for lp in room.loops]
        before, after = area_of(room.loops), area_of([lp for lp in loops if lp]) if loops[0] else 0.0
        if abs(after - before) <= 0.25 * before and _crossings(loops) <= _crossings(room.loops):
            room.loops = [lp for lp in loops if lp]


def _bounds(room) -> tuple:
    """``(low, high)`` corner of the outlines in plan."""
    return tuple(tuple(f(p[i] for lp in room.loops for p in lp) for i in (0, 1)) for f in (min, max))


def _touching(loops, walls, z0: float, z1: float) -> float:
    """Length of the outline that lies on `walls`."""
    index, length = _Walls(walls, 0.02), 0.0
    for a, b in (side for lp in loops for side in loop_sides(lp)):
        size = math.dist(a, b)
        if size < 1e-6:
            continue
        t, count = ((b[0] - a[0]) / size, (b[1] - a[1]) / size), max(math.ceil(size / _STEP), 1)
        for i in range(count):
            at = size * (i + 0.5) / count
            if index.near((a[0] + t[0] * at, a[1] + t[1] * at), t, z0, z1):
                length += size / count
    return length


def _stitch_to(room, others, reach: float, follow: bool = False, shared=()) -> None:
    """Move the sides of a room onto the walls of `others` within `reach`, unless it shrinks much.

    It may grow: closing both sides makes a narrow corridor half as wide again. With `follow` it moves only if
    more of its outline then lies on these walls. Sides that lie on a wall of the rooms `shared` stay there.
    """
    low, high = _bounds(room)

    def walls_of(rooms) -> list:
        """The walls of the rooms next to this one."""
        return [
            [(*a, other.z0), (*b, other.z0), (*b, other.z1), (*a, other.z1)]
            for other, olow, ohigh in rooms
            if min(other.z1, room.z1) - max(other.z0, room.z0) >= LOW
            and all(low[i] <= ohigh[i] + reach and high[i] >= olow[i] - reach for i in (0, 1))
            for lp in other.loops
            for a, b in loop_sides(lp)
        ]

    walls = walls_of(others)
    if not walls:
        return
    index = _Walls(walls, reach, walls_of(shared))
    loops = [lp for lp in (_snap_loop(lp, index, room.z0, room.z1) for lp in room.loops) if len(lp) > 2]
    before, after = area_of(room.loops), area_of(loops) if loops else 0.0
    if after >= 0.75 * before and (after <= 1.25 * before or _crossings(loops) <= _crossings(room.loops)):
        if (
            follow
            and _touching(loops, walls, room.z0, room.z1) < _touching(room.loops, walls, room.z0, room.z1) + _STEP
        ):
            return
        room.loops = loops


def stitch(rooms, reach: float, keep=frozenset(), aligned=frozenset()):
    """Move the sides of each room onto the neighbours within `reach`, largest room first: alignment alone
    leaves walls apart that run at slightly different angles.

    Rooms of the same name are parts of one room and have its turn. They look at the other rooms first: the part
    beside them is always closest and would hide the neighbour. Then they close up to each other. Rooms named in
    `aligned` keep the walls they share, also with one whose turn comes later."""
    rooms_of: dict = {}
    for room in rooms:
        rooms_of.setdefault(room.name, []).append(room)
    placed: list = []
    later = {name: [(p, *_bounds(p)) for p in parts] for name, parts in rooms_of.items() if name in aligned}
    for name, parts in sorted(rooms_of.items(), key=lambda item: -sum(area_of(p.loops) for p in item[1])):
        shared = [p for those in later.values() for p in those] if later.pop(name, None) else []
        if name not in keep:
            before = [p.loops for p in parts]
            for room in parts:
                _stitch_to(room, placed, reach, shared=shared)
            # only if one has moved: following the walls once more may drop short facets of a curved wall
            moved = len(parts) > 1 and before != [p.loops for p in parts]
            for room in parts if moved else ():
                own = [(p, *_bounds(p)) for p in parts if p is not room]
                _stitch_to(room, placed + own, reach, shared=shared)
        placed += [(p, *_bounds(p)) for p in parts]
    # A room beside two others above each other has closed up to the nearer one: the other one follows.
    for room in rooms:
        if room.name not in keep:
            _stitch_to(room, [(r, *_bounds(r)) for r in rooms if r is not room], reach, follow=True)


# --- existing surfaces ---------------------------------------------------------------------------------

_FACING = math.cos(math.radians(15))  # walls more askew than this are not joined


def _normal(poly):
    return unit_vector(polygon_normal(poly))


def _wall_edge(poly, normal):
    """Plan segment of a wall with the room on its left."""
    ordered = sorted(poly, key=lambda p: p[1] * normal[0] - p[0] * normal[1])
    return ordered[0][:2], ordered[-1][:2]


def _key(p) -> tuple:
    return round(p[0], 3), round(p[1], 3)


def _line_of(a, b):
    """``(normal, offset)`` of the line through two plan points; both directions of a wall give the same."""
    length = math.dist(a, b)
    x, y = (b[0] - a[0]) / length, (b[1] - a[1]) / length
    if x < -1e-9 or (abs(x) <= 1e-9 and y < 0):
        x, y = -x, -y
    return (-y, x), x * a[1] - y * a[0]


def _away(p, line) -> float:
    """Distance of a point from a line."""
    return abs(p[0] * line[0][0] + p[1] * line[0][1] - line[1])


class _Groups:
    """Walls that move together, and the one line they are on."""

    def __init__(self, edges, gap: float):
        self.edges, self.gap = edges, gap
        self.parent = list(range(len(edges)))
        self.members = {i: [i] for i in self.parent}

    def find(self, i: int) -> int:
        while self.parent[i] != i:
            self.parent[i] = self.parent[self.parent[i]]
            i = self.parent[i]
        return i

    def line(self, members) -> tuple:
        """The line of a group: on its fixed walls, else between its two sides, else on the longest wall."""
        walls = [self.edges[i] for i in members]
        fixed = [e for e in walls if e["fixed"]]
        longest = max(fixed or walls, key=lambda e: e["length"])
        normal, offset = longest["line"]
        if fixed:
            return normal, offset
        sides = []
        for side in (1, -1):
            mine = [e for e in walls if (e["out"][0] * normal[0] + e["out"][1] * normal[1]) * side > 0]
            if mine:
                middles = [(e, (e["a"][0] + e["b"][0]) / 2, (e["a"][1] + e["b"][1]) / 2) for e in mine]
                total = sum(e["length"] for e in mine)
                sides.append(sum((x * normal[0] + y * normal[1]) * e["length"] for e, x, y in middles) / total)
        return normal, sum(sides) / 2 if len(sides) == 2 else offset

    def join(self, i: int, j: int, limit: float) -> bool:
        """Put two groups on one line if every wall end is within `limit` of it."""
        a, b = self.find(i), self.find(j)
        if a == b:
            return True
        members = self.members[a] + self.members[b]
        line = self.line(members)
        if any(_away(p, line) > limit for m in members for p in (self.edges[m]["a"], self.edges[m]["b"])):
            return False
        self.parent[b] = a
        self.members[a] = members
        del self.members[b]
        return True


def _neighbours(edges, reach: float):
    """Pairs of walls whose surroundings touch."""
    cells: dict = {}
    for i, e in enumerate(edges):
        for cell in _Walls._cells(e["a"], e["b"], reach / 2):
            cells.setdefault(cell, []).append(i)
    return {pair for found in cells.values() for pair in itertools.combinations(found, 2)}


def _gap_between(e, f):
    """``(distance, common length)`` of two roughly parallel walls, or None."""
    (ux, uy), length = e["dir"], e["length"]
    if abs(ux * f["dir"][0] + uy * f["dir"][1]) < _FACING or min(e["z1"], f["z1"]) - max(e["z0"], f["z0"]) < STEP:
        return None
    a = e["a"]
    ends = [
        ((p[0] - a[0]) * ux + (p[1] - a[1]) * uy, (p[1] - a[1]) * ux - (p[0] - a[0]) * uy) for p in (f["a"], f["b"])
    ]
    low, high = sorted(ends)
    run = min(length, high[0]) - max(0.0, low[0])
    if run <= 0.1:
        return None
    # distance in the middle of the common part
    middle = (max(0.0, low[0]) + min(length, high[0])) / 2
    t = (middle - low[0]) / (high[0] - low[0])
    return abs(low[1] + t * (high[1] - low[1])), run


def _corner(p, lines):
    """Where a wall end goes: the crossing of the lines meeting there, else the foot on the line."""
    pairs = [(abs(a[0][0] * b[0][1] - a[0][1] * b[0][0]), a, b) for a, b in itertools.combinations(lines, 2)]
    det, a, b = max(pairs, key=lambda x: x[0], default=(0.0, None, None))
    if det > 0.05 and a is not None and b is not None:
        (n1, c1), (n2, c2) = a, b
        d = n1[0] * n2[1] - n1[1] * n2[0]
        return (c1 * n2[1] - c2 * n1[1]) / d, (n1[0] * c2 - n2[0] * c1) / d
    n, c = lines[0]
    away = p[0] * n[0] + p[1] * n[1] - c
    return p[0] - away * n[0], p[1] - away * n[1]


def _plan(edges, gap: float, banned: set):
    """The new line of every wall: walls of different rooms facing each other within `gap` share one."""
    groups = _Groups(edges, gap)
    near = sorted(_neighbours(edges, gap + ON))
    facing = []
    for i, j in near:
        e, f = edges[i], edges[j]
        if (found := _gap_between(e, f)) is None:
            continue
        away, run = found
        if e["room"] != f["room"] and away <= ON and abs(e["dir"][0] * f["dir"][1] - e["dir"][1] * f["dir"][0]) < 0.01:
            groups.join(i, j, 2 * ON)  # already one wall: they can only move together
        elif e["room"] != f["room"] and away <= gap and e["out"][0] * f["out"][0] + e["out"][1] * f["out"][1] < 0:
            facing.append((away, -run, i, j))
    base = [groups.find(i) for i in range(len(edges))]
    for _, _, i, j in sorted(facing):
        if i not in banned and j not in banned:
            groups.join(i, j, gap)
    lines = {root: groups.line(members) for root, members in groups.members.items()}
    return [lines[groups.find(i)] for i in range(len(edges))], base


def _carried(p, edges, new, reach: float = ON):
    """`p` moved along with the wall it lies on: between the new positions of the two wall ends."""
    best = None
    for a, b in edges:
        length = math.dist(a, b)
        t = max(0.0, min(1.0, ((p[0] - a[0]) * (b[0] - a[0]) + (p[1] - a[1]) * (b[1] - a[1])) / length**2))
        away = math.dist(p[:2], (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])))
        if away <= reach and (best is None or away < best[0]):
            best = (away, a, b, t)
    if best is None:
        return p[0], p[1]
    _, a, b, t = best
    u, v = new[_key(a)], new[_key(b)]
    return p[0] + (1 - t) * (u[0] - a[0]) + t * (v[0] - b[0]), p[1] + (1 - t) * (u[1] - a[1]) + t * (v[1] - b[1])


def _moved_face(poly, edges, new) -> list:
    """The face with its points carried along with the walls; sloped roofs keep their plane."""
    n = _normal(poly)
    sloped = WALL < abs(n[2]) < 0.999
    out = []
    for p in poly:
        x, y = _carried(p, edges, new)
        z = p[2] - (n[0] * (x - p[0]) + n[1] * (y - p[1])) / n[2] if sloped else p[2]
        if not out or math.dist(out[-1], (x, y, z)) > 1e-4:
            out.append((x, y, z))
    if len(out) > 1 and math.dist(out[0], out[-1]) <= 1e-4:
        out.pop()
    return out


def move_walls(rooms: dict, gap: float = GAP, fixed=frozenset(), tol: float = 1e-3):
    """Move the walls of existing room surfaces so that walls of neighbouring rooms coincide.

    Args:
        rooms: Room name -> its surface polygons, normals pointing out of the room.
        gap: Walls closer than this are joined.
        fixed: Rooms that stay; the others move onto their walls.
        tol: Points closer than this are the same.

    Returns:
        ``(faces, moves, skipped)``: for the rooms that changed, the new polygons (None for a surface that
        collapsed) and a function that carries any other point of the room's walls, e.g. a window corner, along;
        `skipped` are the rooms left as they are because their surfaces would not stay flat or their floor area
        would change much.
    """
    walls, edges = {name: [] for name in rooms}, []
    for name, faces in rooms.items():
        for f in faces:
            n = _normal(f)
            if abs(n[2]) > WALL:
                continue
            a, b = _wall_edge(f, n)
            length = math.dist(a, b)
            if length <= tol:
                continue
            walls[name].append((a, b))
            edges.append(
                {
                    "room": name,
                    "a": a,
                    "b": b,
                    "length": length,
                    "dir": ((b[0] - a[0]) / length, (b[1] - a[1]) / length),
                    "out": (n[0], n[1]),
                    "line": _line_of(a, b),
                    "fixed": name in fixed,
                    "z0": min(p[2] for p in f),
                    "z1": max(p[2] for p in f),
                }
            )
    if not edges:
        return {}, {}, set()

    # move whole lines; where a wall could not stay straight, give up the joins around it and try again
    banned: set = set()
    while True:
        targets, base = _plan(edges, gap, banned)
        at: dict = {}  # (room, wall end) -> walls meeting there
        for i, e in enumerate(edges):
            for end in (e["a"], e["b"]):
                at.setdefault((e["room"], _key(end)), (end, []))[1].append(i)
        for (name, _), (point, found) in at.items():  # a wall end next to the middle of another wall
            for i, e in enumerate(edges):
                if i not in found and e["room"] == name and _seg_dist(point, e["a"], e["b"]) <= ON:
                    found.append(i)
        new: dict = {name: {} for name in rooms}
        bad: set = set()
        for (name, key), (point, found) in at.items():
            moved = [i for i in found if targets[i] != edges[i]["line"]]
            fixed_here = edges[found[0]]["fixed"]
            q = (
                point
                if fixed_here or not moved
                else _corner(point, [targets[i] for i in sorted(found, key=lambda i: i not in moved)])
            )
            if math.dist(q, point) > 2 * gap or any(_away(q, targets[i]) > 0.002 for i in found if not fixed_here):
                bad.update(i for i in range(len(edges)) if base[i] in {base[k] for k in moved})
            new[name][key] = q
        if not bad - banned:
            break
        banned |= bad

    def area(name):
        return sum(abs(area2d([p[:2] for p in f])) for f in rooms[name] if _normal(f)[2] < -0.9)

    faces_out, moves, skipped = {}, {}, set()
    for name in sorted((n for n in rooms if n not in fixed), key=lambda n: -area(n)):
        faces = [_moved_face(f, walls[name], new[name]) for f in rooms[name]]
        good = True
        floor = 0.0
        for i, f in enumerate(faces):
            n = _normal(f) if len(f) >= 3 else (0.0, 0.0, 0.0)
            if n == (0.0, 0.0, 0.0) or is_sliver(f):
                # only what the move collapsed goes; a surface that was thin before stays as it is
                old = rooms[name][i]
                faces[i] = old if _normal(old) == (0.0, 0.0, 0.0) or is_sliver(old) else None
                continue
            if max(abs(sum(n[k] * (p[k] - f[0][k]) for k in range(3))) for p in f) > 0.01:
                good = False
            if n[2] < -0.9:
                floor += abs(area2d([p[:2] for p in f]))
        if not good or abs(floor - area(name)) > 0.25 * area(name):
            skipped.add(name)
            continue
        if any(
            f is None or any(math.dist(p, q) > 1e-4 for p, q in zip(f, o)) or len(f) != len(o)
            for f, o in zip(faces, rooms[name])
        ):
            faces_out[name] = faces
            moves[name] = lambda p, w=walls[name], m=new[name]: (*_carried(p, w, m, 0.05), p[2])
    if skipped:
        faces_out, moves, more = move_walls(rooms, gap, frozenset(fixed) | skipped, tol)
        return faces_out, moves, skipped | more
    return faces_out, moves, skipped
