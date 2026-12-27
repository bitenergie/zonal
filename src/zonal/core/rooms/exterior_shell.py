"""One closed shell around all rooms of a building, without its interior (pure python, no bpy).

Same purpose as IfcOpenShell's exterior-shell-extractor, which aligns the planes of all solids and unites them with
CGAL. Here `rebuild_core.rebuild` aligns the rooms, and the union is made of vertical columns: the plan is divided at
all outlines and roof edges, so over each cell the building is a list of height intervals between two planes.
Neighbouring columns share their plan edges and corner heights, which keeps the shell closed.
"""

from __future__ import annotations

import itertools
import math
from collections import Counter, defaultdict
from dataclasses import dataclass, field

import numpy as np

from ..geom import cleanup_core as cc
from ..geom.mesh2d_core import _components, faces_from_graph, inside_xy, node_segments, ray_hit
from ..geom.tools_geometry import OverlapIndex, _interior_point, _seg_dist, area2d, split_overlap
from .rebuild_core import _FLAT, _THIN, _at, _normal_z, _roof_plane, _straighten, flat_pieces
from .wall_align import _WALL

_ROUNDS = 4  # how often the plan is divided again where planes cross
_OPEN = 0.5  # rooms without floor or ceiling over a larger share of their area are left out
_TELL = 0.1  # a smaller share than this is not worth a message


@dataclass
class Shell:
    """Vertices, faces (vertex indices, normals out) and messages for the user."""

    verts: list = field(default_factory=list)
    faces: list = field(default_factory=list)
    notes: list = field(default_factory=list)

    def polygons(self) -> list:
        """The faces as point lists."""
        return [[self.verts[i] for i in f] for f in self.faces]


def _sides(loop):
    """The edges of a closed loop."""
    return zip(loop, loop[1:] + loop[:1])


def _inside(points, polygon):
    """Which plan points (an array) lie in a polygon (even-odd)."""
    a = np.asarray(polygon)
    b = np.roll(a, -1, axis=0)
    out = np.zeros(len(points), dtype=bool)
    near = np.nonzero(((points >= a.min(axis=0)) & (points <= a.max(axis=0))).all(axis=1))[0]
    rise = np.where(a[:, 1] == b[:, 1], 1.0, b[:, 1] - a[:, 1])
    for part in np.array_split(near, len(near) * len(a) // 1_000_000 + 1):
        x, y = points[part, 0, None], points[part, 1, None]
        cross = (a[:, 1] > y) != (b[:, 1] > y)
        cross &= x < a[:, 0] + (y - a[:, 1]) / rise * (b[:, 0] - a[:, 0])
        out[part] = cross.sum(axis=1) % 2 == 1
    return out


# --- the rooms as solids over plan polygons ----------------------------------------------------------


class _Room:
    """An aligned room: level floor, one or more roof planes."""

    def __init__(self, room):
        self.name, self.room = room.name, room
        self.plans = flat_pieces(room.loops)
        self.edges = [e for p in self.plans for e in _sides(p)]
        self.edges += [e for poly, _ in room.roofs for e in _sides(poly)]

    def intervals(self, points):
        """``(point index, intervals)`` for the points (an array) over the room."""
        over = np.zeros(len(points), dtype=bool)
        for plan in self.plans:
            over |= _inside(points, plan)
        level = [((0.0, 0.0, self.room.z0), (0.0, 0.0, self.room.z1))]
        for k in np.nonzero(over)[0].tolist():
            yield k, self.interval(tuple(points[k].tolist())) if self.room.roofs else level

    def interval(self, p):
        """``[(bottom plane, top plane)]`` at a plan point, empty beside the room."""
        room = self.room
        if not any(inside_xy(p, plan) for plan in self.plans):
            return []
        top = (0.0, 0.0, room.z1)
        if room.roofs:
            over = [plane for poly, plane in room.roofs if inside_xy(p, poly)]
            if over:
                top = max(over, key=lambda q: _at(q, p))
            else:  # beyond the old walls: go on with the nearest roof, as Rebuild Rooms does
                top = min(room.roofs, key=lambda r: min(_seg_dist(p, a, b) for a, b in _sides(r[0])))[1]
        return [((0.0, 0.0, room.z0), top)]


class _Loose:
    """A room that could not be rebuilt: whatever lies between its original floors and ceilings."""

    def __init__(self, name, faces, walls, reach: float):
        self.name = name
        self.plates = []
        for f in faces:
            if abs(_normal_z(f)) < _WALL:
                continue
            level = max(p[2] for p in f) - min(p[2] for p in f) <= _FLAT
            plane = (0.0, 0.0, sum(p[2] for p in f) / len(f)) if level else _roof_plane(f)
            plan = [(p[0], p[1]) for p in f]
            if len(plan) > 12 and len(cc.keyhole_loops(plan)) == 1:
                plan = _straighten(plan)  # as the roofs of Rebuild Rooms
            moved = [_onto(p, walls, reach) for p in plan]
            if abs(abs(area2d(moved)) - abs(area2d(plan))) <= 0.25 * abs(area2d(plan)):
                plan = moved
            self.plates.append((plan, plane, _normal_z(f) > 0))
        self.plans = [p for p, *_ in self.plates]
        self.boxes = np.asarray([(*map(min, zip(*p)), *map(max, zip(*p))) for p in self.plans]).reshape(-1, 4)
        self.edges = [e for p in self.plans for e in _sides(p)]

    def interval(self, p):
        """The parts of a vertical line inside the room, None where its shell is open."""
        x, y = p
        low_x, low_y, high_x, high_y = self.boxes.T
        near = np.nonzero((low_x <= x) & (low_y <= y) & (high_x >= x) & (high_y >= y))[0].tolist()
        return self._parts(p, [k for k in near if inside_xy(p, self.plans[k])])

    def intervals(self, points):
        """``(point index, intervals)`` for the points (an array) over the room."""
        hits = defaultdict(list)
        for i, plan in enumerate(self.plans):
            for k in np.nonzero(_inside(points, plan))[0].tolist():
                hits[k].append(i)
        for k, found in hits.items():
            yield k, self._parts(points[k].tolist(), found) or []

    def _parts(self, p, plates):
        """The intervals between the given floors and ceilings.

        Many shells of several storeys have the floors between them but not the ceilings: from a face pointing
        down to the last one pointing up before the next that points down all belongs to the room.
        """
        hit = [self.plates[k] for k in plates]
        found = sorted(((_at(q, p), q, up) for _, q, up in hit), key=lambda f: f[0])
        if not found:
            return []
        if found[0][2] or not found[-1][2]:  # the normals do not fit: every second part is inside
            planes = [q for _, q, _ in found]
            return None if len(planes) % 2 else list(zip(planes[::2], planes[1::2]))
        parts, start = [], None
        for (_, q, up), after in zip(found, [*found[1:], (0.0, None, False)]):
            start = q if start is None else start
            if up and not after[2]:
                parts.append((start, q))
                start = None
        return parts


def _onto(p, walls, reach: float):
    """A plan point moved onto the closest corner, else the closest side, of the aligned rooms within `reach`.

    `walls` is an array of ``(x0, y0, x1, y1)``.
    """
    if not len(walls):
        return p
    a, d = walls[:, :2], walls[:, 2:] - walls[:, :2]
    away = np.asarray(p) - a
    corner = np.hypot(*away.T)
    if corner.min() <= reach:
        return tuple(a[corner.argmin()].tolist())
    foot = a + np.clip((away * d).sum(axis=1) / (d * d).sum(axis=1), 0.0, 1.0)[:, None] * d
    side = np.hypot(*(foot - p).T)
    return tuple(foot[side.argmin()].tolist()) if side.min() <= reach else p


def _walls_beside(faces, rooms, reach: float):
    """Array of the sides of the aligned rooms next to a room and on its height."""
    low, high = (tuple(f(p[i] for q in faces for p in q) for i in range(3)) for f in (min, max))
    found = [
        (*a, *b)
        for room in rooms
        if min(high[2], room.z1) - max(low[2], room.z0) > 0.3
        for lp in room.loops
        for a, b in _sides(lp)
        if math.dist(a, b) > 1e-6
        and all(min(a[i], b[i]) <= high[i] + reach and max(a[i], b[i]) >= low[i] - reach for i in (0, 1))
    ]
    return np.asarray(found, dtype=np.float64).reshape(-1, 4)


# --- plan --------------------------------------------------------------------------------------------


def _divide(edges):
    """``(points, cells)`` of the plan divided at the edges; every enclosed part is a cell without holes."""
    segments = [((*a, 0.0), (*b, 0.0)) for a, b in dict.fromkeys(edges) if a != b]
    verts, links = node_segments(segments, _THIN)
    pts = [(p[0], p[1]) for p in verts]
    # outlines standing free inside others would be holes: connect them on two sides
    links = {(min(u, v), max(u, v)) for u, v, *_ in links if u != v}
    part = _components(links)
    if len(set(part.values())) > 1:
        members = defaultdict(list)
        for v, k in part.items():
            members[k].append(v)
        lines = sorted(links)
        segs = [((*pts[u], 0.0), (*pts[v], 0.0)) for u, v in lines]
        owner = defaultdict(set)
        for i, (u, _) in enumerate(lines):
            owner[part[u]].add(i)
        reach = 2 * max(max(p[i] for p in pts) - min(p[i] for p in pts) for i in (0, 1)) + 1.0
        bridges = []
        for k, mine in members.items():
            found = []
            for pick, way in ((min, -1.0), (max, 1.0)):
                start = pts[pick(mine, key=lambda v: pts[v])]
                hit = ray_hit(start, (way, 0.0), segs, reach, 1e-3, owner[k])
                if hit:
                    found.append(((*start, 0.0), (start[0] + way * hit[0], start[1], 0.0)))
            if len(found) == 2:
                bridges += found
        if bridges:
            verts, links = node_segments(segs + bridges, _THIN)
            pts = [(p[0], p[1]) for p in verts]
            links = {(min(u, v), max(u, v)) for u, v, *_ in links if u != v}
    cells, _ = faces_from_graph(pts, links)
    return pts, cells


class _Planes:
    """The planes z = a x + b y + c in use; those that hardly differ over a cell are one."""

    def __init__(self):
        self.all: list = []
        self._levels: dict = {}

    def get(self, plane, corners) -> int:
        """Id of a plane over a cell with these corners (an array of x, y, 1)."""
        level = plane[0] == plane[1] == 0.0
        if level and plane in self._levels:  # the same over every cell
            return self._levels[plane]
        found = self._find(plane, corners, level)
        if level:
            self._levels[plane] = found
        return found

    def _find(self, plane, corners, level: bool) -> int:
        """Id of the closest plane in use, else a new one."""
        if self.all:
            away = np.abs((np.asarray(self.all) - plane) @ corners.T).max(axis=1)
            for i in np.argsort(away, kind="stable").tolist():
                if away[i] > _FLAT:
                    break
                if level == (self.all[i][0] == self.all[i][1] == 0.0):
                    return i
        self.all.append(plane)
        return len(self.all) - 1


def _united(pairs, planes, point, gap: float) -> list:
    """Intervals over a plan point in order, those that overlap or are at most `gap` apart joined."""
    at = {i: _at(planes.all[i], point) for pair in pairs for i in pair}
    merged: list = []
    for b, t in sorted((p for p in pairs if p[0] != p[1] and at[p[1]] > at[p[0]]), key=lambda p: at[p[0]]):
        if merged and at[b] - at[merged[-1][1]] <= gap:
            if at[t] > at[merged[-1][1]]:
                merged[-1] = (merged[-1][0], t)
        else:
            merged.append((b, t))
    return merged


def _columns(solids, pts, cells, planes, gap: float):
    """``(intervals per cell, crossing lines, {solid index: [area, open area]})``.

    An interval is ``(bottom plane id, top plane id)``; the intervals of a cell are in order and do not touch.
    """
    boxes = np.asarray(
        [(*np.min(np.concatenate(s.plans), axis=0), *np.max(np.concatenate(s.plans), axis=0)) for s in solids]
    )
    columns, lines, sizes = [], [], defaultdict(lambda: [0.0, 0.0])
    for cell in cells:
        poly = [pts[i] for i in cell]
        x, y = point = _interior_point(poly)
        size = area2d(poly)
        corners = np.asarray([(*p, 1.0) for p in poly])
        found = []
        near = (boxes[:, 0] <= x) & (boxes[:, 1] <= y) & (boxes[:, 2] >= x) & (boxes[:, 3] >= y)
        for k in np.nonzero(near)[0].tolist():
            parts = solids[k].interval(point)
            if parts is None:
                sizes[k][0] += size
                sizes[k][1] += size
                continue
            if parts:
                sizes[k][0] += size
            found += [(planes.get(b, corners), planes.get(t, corners)) for b, t in parts]
        used = sorted({i for pair in found for i in pair})
        heights = {i: corners @ planes.all[i] for i in used}
        for i, j in itertools.combinations(used, 2):
            d = heights[i] - heights[j]
            if d.max() > _FLAT and d.min() < -_FLAT:
                lines += _crossing(poly, d.tolist())
        merged = _united(found, planes, point, gap)
        columns.append(merged)
    return columns, lines, sizes


def _crossing(poly, d) -> list:
    """The line where two planes cross inside a cell, from their height difference `d` at the corners."""
    hits = []
    for (p, dp), (q, dq) in _sides(list(zip(poly, d))):
        if (dp > 0) != (dq > 0):
            t = dp / (dp - dq)
            hits.append((p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])))
    hits.sort()
    return [(a, b) for a, b in zip(hits[::2], hits[1::2]) if math.dist(a, b) > _THIN]


# --- cavities ----------------------------------------------------------------------------------------

_SKY, _DEEP = 1e9, -1e9


def _slits(solids, gap: float) -> list:
    """Plan segments that close the ends of slits narrower than `gap` between two parts of the building."""
    sides = np.asarray(list(dict.fromkeys((*a, *b) for s in solids for a, b in s.edges if math.dist(a, b) > _THIN)))
    a, d = sides[:, :2], sides[:, 2:] - sides[:, :2]
    long = (d * d).sum(axis=1)
    found: dict = {}
    for p in dict.fromkeys(tuple(q) for q in a.tolist()):
        foot = a + np.clip(((np.asarray(p) - a) * d).sum(axis=1) / long, 0.0, 1.0)[:, None] * d
        away = np.hypot(*(foot - p).T)
        for k in np.nonzero((away > _THIN) & (away <= gap))[0].tolist():
            q = tuple(foot[k].tolist())
            found.setdefault(tuple(sorted((round(x, 2), round(y, 2)) for x, y in (p, q))), (p, q))
    if not found:
        return []
    # look beside the segments, as their ends often lie on a facade: before the start, behind the end, in the middle
    pairs = list(found.values())
    p, q = (np.asarray([pair[i] for pair in pairs]) for i in (0, 1))
    u = (q - p) / np.linalg.norm(q - p, axis=1)[:, None]
    n = np.column_stack([-u[:, 1], u[:, 0]]) * 0.03
    points = np.concatenate([x + side * n for side in (1, -1) for x in (p - 0.05 * u, q + 0.05 * u, (p + q) / 2)])
    heights: list = [[] for _ in points]
    for solid in solids:
        for k, parts in solid.intervals(points):
            heights[k] += [(_at(b, points[k]), _at(t, points[k])) for b, t in parts]

    def is_slit(before, behind, middle):
        """Whether the building is on both sides at a height where it is not in the middle."""
        if not before or not behind:
            return False
        zs = sorted({z for part in (before, behind, middle) for pair in part for z in pair})
        mids = [(z + w) / 2 for z, w in itertools.pairwise(zs) if w - z > _FLAT]
        first, second, gone = ([any(b < z < t for b, t in part) for z in mids] for part in (before, behind, middle))
        return any(x and y and not m for x, y, m in zip(first, second, gone))

    m = len(pairs)
    return [
        pair
        for i, pair in enumerate(pairs)
        if any(is_slit(heights[i + k * m], heights[i + (k + 1) * m], heights[i + (k + 2) * m]) for k in (0, 3))
    ]


def _fill_holes(pts, cells, columns, planes, edges, slits, gap: float, courtyard: float):
    """Fill what the building surrounds in plan, level by level: smaller than `courtyard`, or narrower than `gap`.

    A slit that is open at an end counts as surrounded (`slits`, see `_slits`).
    """
    grid = defaultdict(list)
    for a, b in slits:
        ranges = (range(math.floor(min(c) - 0.1), math.floor(max(c) + 0.1) + 1) for c in zip(a, b))
        for cell in itertools.product(*ranges):
            grid[cell].append((a, b))

    def closes(p, q):
        """Whether a plan edge lies on the end of a slit."""
        near = grid.get((math.floor(p[0]), math.floor(p[1])), ())
        return any(_seg_dist(p, a, b) <= 1.5 * _THIN and _seg_dist(q, a, b) <= 1.5 * _THIN for a, b in near)

    beside = defaultdict(list)  # cell -> (cell, length of the common side, whether it ends a slit)
    for u, v, left, right in edges:
        run, end = math.dist(pts[u], pts[v]), closes(pts[u], pts[v])
        beside[left].append((right, run, end))
        beside[right].append((left, run, end))
    inner = [_interior_point([pts[i] for i in cell]) for cell in cells]
    corners = [np.asarray([(*pts[i], 1.0) for i in cell]) for cell in cells]
    size = [area2d([pts[i] for i in cell]) for cell in cells]
    spans = [[(_at(planes.all[b], p), _at(planes.all[t], p), t) for b, t in c] for p, c in zip(inner, columns)]
    zs: list = []
    used = {(k, i) for k, c in enumerate(columns) for pair in c for i in pair}
    for z in sorted(float(z) for k, i in used for h in [corners[k] @ planes.all[i]] for z in (h.min(), h.max())):
        if not zs or z - zs[-1] > _FLAT:
            zs.append(z)
    new = defaultdict(list)
    for low, high in itertools.pairwise(zs):
        z = (low + high) / 2
        tops = [next((t for b, h, t in span if b < z < h), None) for span in spans]
        empty = {k for k, t in enumerate(tops) if t is None}
        while empty:
            group, todo = set(), [empty.pop()]
            border: Counter = Counter()
            length, outside = 0.0, False
            while todo:
                k = todo.pop()
                group.add(k)
                for other, run, end in beside[k]:
                    if other >= 0 and tops[other] is not None:
                        border[tops[other]] += run
                        length += run
                    elif end:
                        length += run
                    elif other < 0:
                        outside = True
                    elif other in empty:
                        empty.discard(other)
                        todo.append(other)
            total = sum(size[k] for k in group)
            if outside or not border or not (total < courtyard or 2 * total <= gap * length):
                continue
            roofs = [i for i in border if planes.all[i][0] or planes.all[i][1]]
            top = planes.all[max(roofs or border, key=lambda i: border[i])]
            for k in group:
                # beside a sloped roof the filling goes on with it, and not above it
                if not roofs or _at(top, inner[k]) > z:
                    new[k].append(((0.0, 0.0, low), top if roofs else (0.0, 0.0, high)))
    for k, parts in new.items():
        ids = [(planes.get(b, corners[k]), planes.get(t, corners[k])) for b, t in parts]
        columns[k] = _united(columns[k] + ids, planes, inner[k], gap)


def _fill_cavities(columns, heights, edges) -> int:
    """Join the intervals above and below every empty part that has no connection to the outside."""

    def empties(k):
        """The empty intervals of a cell as pairs of plane ids; None is open."""
        if k < 0 or not columns[k]:
            return [(None, None)]
        ends = [None, *(i for pair in columns[k] for i in pair), None]
        return list(zip(ends[::2], ends[1::2]))

    def z(i, v, open_end):
        return open_end if i is None else heights[v][i]

    links = defaultdict(list)
    for u, v, left, right in edges:
        for m, (b, t) in enumerate(empties(left)):
            for n, (c, s) in enumerate(empties(right)):
                room = [min(z(t, w, _SKY), z(s, w, _SKY)) - max(z(b, w, _DEEP), z(c, w, _DEEP)) for w in (u, v)]
                if max(room) > _FLAT:
                    links[left, m].append((right, n))
                    links[right, n].append((left, m))
    todo = [(-1, 0)] + [(k, m) for k, c in enumerate(columns) for m in (0, len(c))]
    seen = set(todo)
    while todo:
        for other in links[todo.pop()]:
            if other not in seen:
                seen.add(other)
                todo.append(other)
    filled = 0
    for k, column in enumerate(columns):
        out: list = []
        for m, pair in enumerate(column):
            if m and (k, m) not in seen:
                out[-1] = (out[-1][0], pair[1])
                filled += 1
            else:
                out.append(pair)
        columns[k] = out
    return filled


# --- faces -------------------------------------------------------------------------------------------


def _corner_heights(cells, columns, planes, pts) -> dict:
    """Plan point -> {plane id: height}; heights closer than 2 cm are one, so roofs meet in their ridge."""
    use = defaultdict(set)
    for cell, column in zip(cells, columns):
        ids = {i for pair in column for i in pair}
        for v in cell:
            use[v] |= ids
    out: dict = {}
    for v, ids in use.items():
        group: list = []
        out[v] = {}
        for z, i in [*sorted((_at(planes[i], pts[v]), i) for i in ids), (math.inf, -1)]:
            if group and z - group[0][0] > _FLAT:
                level = [h for h, k in group if planes[k][0] == planes[k][1] == 0.0]
                height = level[0] if level else group[0][0]
                out[v].update((k, height) for _, k in group)
                group = []
            group.append((z, i))
    return out


def _edge_walls(u, v, left, right, heights, pts):
    """``(points where planes cross on the edge, {(point, plane id): height}, wall polygons)`` of one plan edge.

    `left` and `right` are the columns on its two sides; polygon corners are ``(plan point, height)``.
    """
    ids = sorted({i for column in (left, right) for pair in column for i in pair})
    ends = {i: (heights[u][i], heights[v][i]) for i in ids}
    length = math.dist(pts[u], pts[v])
    cuts: list = []
    for i, j in itertools.combinations(ids, 2):
        du, dv = ends[i][0] - ends[j][0], ends[i][1] - ends[j][1]
        if du * dv < 0:
            cuts.append(du / (du - dv))
    ts: list = []
    for t in sorted(cuts):
        if (not ts or (t - ts[-1]) * length > 1e-3) and 1e-3 < t * length < length - 1e-3:
            ts.append(t)
    middle, rows = [], [{i: ends[i][0] for i in ids}]
    for t in ts:
        row: dict = {}
        last = None
        for z, i in sorted((ends[i][0] + t * (ends[i][1] - ends[i][0]), i) for i in ids):
            last = last if last is not None and z - last <= 5e-3 else z
            row[i] = last
        middle.append((pts[u][0] + t * (pts[v][0] - pts[u][0]), pts[u][1] + t * (pts[v][1] - pts[u][1])))
        rows.append(row)
    rows.append({i: ends[i][1] for i in ids})
    stops = [pts[u], *middle, pts[v]]
    walls = []
    for (p, low), (q, high) in itertools.pairwise(zip(stops, rows)):
        levels = sorted({(low[i], high[i]) for i in ids}, key=lambda z: (z[0] + z[1], z))

        def solid(column, bottom, top, low=low, high=high):
            """Whether a column fills the strip between two levels."""
            middle = sum(bottom) + sum(top)
            return any(2 * (low[b] + high[b]) < middle < 2 * (low[t] + high[t]) for b, t in column)

        for bottom, top in itertools.pairwise(levels):
            inside, beyond = solid(left, bottom, top), solid(right, bottom, top)
            if inside != beyond:
                wall = [(p, bottom[0]), (q, bottom[1]), (q, top[1]), (p, top[0])]
                wall = [c for k, c in enumerate(wall) if c != wall[k - 1]]
                walls.append(wall if inside else wall[::-1])
    return middle, rows[1:-1], walls


def _faces(pts, cells, columns, heights, edges):
    """``[(key, corners)]``: small faces that share all their edges; faces with one key may be joined."""
    inserted, faces = {}, []
    for u, v, left, right in edges:
        columns_here = [columns[k] if k >= 0 else [] for k in (left, right)]
        middle, rows, walls = _edge_walls(u, v, *columns_here, heights, pts)
        if middle:
            inserted[u, v] = list(zip(middle, rows))
            inserted[v, u] = inserted[u, v][::-1]
        faces += [("wall", w) for w in walls]
    for cell, column in zip(cells, columns):
        for pair in column:
            for plane, up in zip(pair, (False, True)):
                corners = []
                for u, v in _sides(cell):
                    corners.append((pts[u], heights[u][plane]))
                    corners += [(p, row[plane]) for p, row in inserted.get((u, v), ())]
                faces.append(((plane, up), corners if up else corners[::-1]))
    # vertical edges: every height used at a corner splits all faces there
    used = defaultdict(set)
    for _, face in faces:
        for p, z in face:
            used[p].add(z)
    out = []
    for key, face in faces:
        ring = []
        for (p, z), (q, w) in _sides(face):
            ring.append((p, z))
            if p == q:
                between = sorted(h for h in used[p] if min(z, w) < h < max(z, w))
                ring += [(p, h) for h in (between if z < w else between[::-1])]
        out.append((key, ring))
    return out


def _normal(points):
    """Newell normal (length = twice the area)."""
    a = np.asarray(points)
    a = a - a[0]
    return np.cross(a, np.roll(a, -1, axis=0)).sum(axis=0)


def _joined(rings, keys, verts) -> list:
    """Join neighbouring faces of one plane as long as the result is one loop: a face never gets a hole."""
    normals = [_normal([verts[i] for i in r]) for r in rings]
    units = [n / (np.linalg.norm(n) or 1.0) for n in normals]
    P = np.asarray(verts)
    owner = {e: k for k, ring in enumerate(rings) for e in _sides(ring)}
    twice = {e for e, n in Counter(e for ring in rings for e in _sides(ring)).items() if n > 1}

    def fits(i, k):
        """Whether face k continues face i."""
        if keys[i] != keys[k]:
            return False
        if keys[i] != "wall":
            return True
        return units[i] @ units[k] > 0.9999 and np.abs((P[rings[k]] - P[rings[i][0]]) @ units[i]).max() <= 2e-3

    alive = set(range(len(rings)))
    for i in sorted(alive, key=lambda k: -float(np.linalg.norm(normals[k]))):
        if i not in alive:
            continue
        after = dict(_sides(rings[i]))  # corner -> next corner of the growing face
        grown = True
        while grown:  # a face that would close a ring now may fit once others are in
            grown = False
            todo = list(after.items())
            while todo:
                a, b = todo.pop()
                k = owner.get((b, a), i)
                if after.get(a) == b and k != i and k in alive and fits(i, k) and _take(after, rings[k], twice):
                    alive.discard(k)
                    owner.update((e, i) for e in _sides(rings[k]))
                    todo += [e for e in _sides(rings[k]) if after.get(e[0]) == e[1]]
                    grown = True
        ring = [next(iter(after))]
        while (v := after[ring[-1]]) != ring[0]:
            ring.append(v)
        rings[i] = ring
    return [rings[k] for k in sorted(alive)]


def _take(after, ring, twice) -> bool:
    """Add a neighbouring face to a loop; not if that leaves a hole or if they touch at a further corner."""
    sides = list(_sides(ring))
    shared = [after.get(v) == u for u, v in sides]
    # one run of common edges: exactly one place where it ends
    if sum(a and not b for a, b in _sides(shared)) != 1:
        return False
    if any(m and ((u, v) in twice or (v, u) in twice) for m, (u, v) in zip(shared, sides)):
        return False
    if any(not m and not n and v in after for (m, n), (_, v) in zip(_sides(shared), sides)):
        return False
    for m, (_, v) in zip(shared, sides):
        if m:
            del after[v]
    after.update(e for m, e in zip(shared, sides) if not m)
    return True


def _without_collinear(rings, verts) -> list:
    """Drop corners that lie on a straight edge in every face that has them."""
    around = defaultdict(set)
    for ring in rings:
        for a, b in _sides(ring):
            around[a].add(b)
            around[b].add(a)
    drop = set()
    for v, others in around.items():
        if len(others) == 2 and not others & drop:
            p, (a, b) = np.asarray(verts[v]), (np.asarray(verts[k]) for k in others)
            d = b - a
            if np.linalg.norm(np.cross(p - a, d)) <= 1e-3 * np.linalg.norm(d) and (p - a) @ (b - p) > 0:
                drop.add(v)
    out = [[v for v in ring if v not in drop] for ring in rings]
    return out if all(len(r) >= 3 for r in out) else rings


def extract(rooms, leftover: dict | None = None, gap: float = 0.45, courtyard: float = 15.0) -> Shell:
    """The closed outer shell of a building.

    Args:
        rooms: Aligned rooms from `rebuild_core.rebuild`.
        leftover: Name -> face polygons of the rooms it skipped; used as they are where their shell is closed.
        gap: Slabs and gaps up to this width belong to the building.
        courtyard: Holes inside the building with less area than this are filled (m2).
    """
    shell = Shell()
    rooms = [part for room in rooms for part in room.parts or [room]]
    solids: list = [_Room(r) for r in rooms if r.loops]
    for name, faces in (leftover or {}).items():
        solid = _Loose(name, faces, _walls_beside(faces, rooms, gap), gap)
        if solid.plates:
            solids.append(solid)
        else:
            shell.notes.append(f"{name}: not in the exterior shell, no floor or ceiling")
    while solids:
        slits = _slits(solids, gap)
        edges, planes = [e for s in solids for e in s.edges] + slits, _Planes()
        for _ in range(_ROUNDS):
            pts, cells = _divide(edges)
            planes = _Planes()
            columns, lines, sizes = _columns(solids, pts, cells, planes, gap)
            if not lines:
                break
            edges = edges + lines
        broken = [k for k, (size, bad) in sizes.items() if bad > _OPEN * size]
        if not broken:
            break
        for k in broken:
            shell.notes.append(f"{solids[k].name}: not in the exterior shell, its surfaces are not closed")
        solids = [s for k, s in enumerate(solids) if k not in broken]
    if solids:
        for k, (size, bad) in sizes.items():
            if bad > _TELL * size:
                shell.notes.append(
                    f"{solids[k].name}: {bad:.1f} m² not in the exterior shell, no floor or ceiling there"
                )
    if not solids:
        return shell

    side = {e: k for k, cell in enumerate(cells) for e in _sides(cell)}
    edges = [(u, v, k, side.get((v, u), -1)) for (u, v), k in side.items() if u < v or (v, u) not in side]
    _fill_holes(pts, cells, columns, planes, edges, slits, gap, courtyard)
    heights = _corner_heights(cells, columns, planes.all, pts)
    _fill_cavities(columns, heights, edges)

    index: dict = {}
    rings, keys = [], []
    for key, face in _faces(pts, cells, columns, heights, edges):
        ring = [index.setdefault(c, len(index)) for c in face]
        rings.append(ring)
        keys.append(key)
    verts = [(*p, z) for p, z in index]
    if rings:
        rings = _without_collinear(_joined(rings, keys, verts), verts)
    names = {v: i for i, v in enumerate(dict.fromkeys(v for r in rings for v in r))}
    shell.verts = [verts[v] for v in names]
    shell.faces = [[names[v] for v in r] for r in rings]
    return shell


# --- measuring ---------------------------------------------------------------------------------------


def measure(polygons, tol: float = 0.01) -> dict:
    """Volume, area, length of open edges and of edges with more than two faces; works for any polygons."""
    out = {"faces": len(polygons), "verts": 0, "volume": 0.0, "area": 0.0, "open": 0.0, "crowded": 0.0}
    if not polygons:
        return out
    origin = np.mean([p for f in polygons for p in f], axis=0)
    for f in polygons:
        n = _normal(f)
        out["area"] += float(np.linalg.norm(n)) / 2
        out["volume"] += float((np.mean(f, axis=0) - origin) @ n) / 6
    ids: dict = {}
    cells: dict = defaultdict(list)
    points: list = []

    def get(p):
        """Index of the point within `tol`."""
        if p not in ids:
            c = tuple(math.floor(x / tol) for x in p)
            near = (k for d in itertools.product((-1, 0, 1), repeat=3) for k in cells[tuple(map(sum, zip(c, d)))])
            found = next((k for k in near if math.dist(points[k], p) <= tol), None)
            if found is None:
                found = len(points)
                points.append(p)
                cells[c].append(found)
            ids[p] = found
        return ids[p]

    links = Counter()
    for f in polygons:
        ring = [get(tuple(p)) for p in f]
        links.update((min(e), max(e)) for e in _sides(ring) if e[0] != e[1])
    P = np.asarray(points)
    uses: Counter = Counter()
    for (a, b), n in links.items():
        u, away = P[b] - P[a], P - P[a]
        t = away @ u / (u @ u)
        on = (t > 0) & (t < 1)
        on[on] = ((away[on] - t[on, None] * u) ** 2).sum(axis=1) <= tol * tol
        on[[a, b]] = False
        between = np.nonzero(on)[0]
        chain = [a, *between[np.argsort(t[between])].tolist(), b]
        for x, y in itertools.pairwise(chain):
            uses[min(x, y), max(x, y)] += n
    out["verts"] = len(points)
    for (a, b), n in uses.items():
        if n % 2:
            out["open"] += math.dist(points[a], points[b])
        elif n > 2:
            out["crowded"] += math.dist(points[a], points[b])
    return out


def envelope(rooms, tol: float = 2e-3) -> list:
    """The faces of rebuilt rooms without the parts two rooms share: what Rebuild Rooms leaves to the outside."""
    index = OverlapIndex(tol)
    work = {}
    for room in rooms:
        for _, face in room.faces:
            work[index.add(face)] = face, room.name
    i = 0
    while i < index.size:
        if i in work:
            face, name = work[i]
            for j in index.candidates(i, -1).tolist():
                other, owner = work[j]
                if owner == name or (found := split_overlap(face, other, tol)) is None:
                    continue
                for k in (i, j):
                    del work[k]
                    index.remove(k)
                for parts, who in ((found["a_only"], name), (found["b_only"], owner)):
                    for part in parts:
                        work[index.add(part)] = part, who
                break
        i += 1
    return [face for face, _ in work.values()]
