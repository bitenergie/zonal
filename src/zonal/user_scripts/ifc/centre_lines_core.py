"""2D wall lines for the "Wall Centre Lines" script (numpy, no ifcopenshell, no openstudio).

A `Wall` is its reference polyline in plan plus the positions of its faces, measured to the left of that polyline.
The chosen lines of all walls of a storey are extended or trimmed to each other at corners and T junctions,
collinear pieces are merged, on demand parallel lines close to each other are united, line ends that stay open can be extended to the next line (to split large open
areas) and, on demand, the closed loops are traced into room faces, which do not overlap (`connect_islands`).
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass

import numpy as np

from ...core.geom import tools_geometry as TG

PARALLEL = 0.25  # sine of the angle below which two walls count as parallel
MERGE_TOL = 5e-3  # m: lines closer than this are one
MIN_ROOM = 0.25  # m2: smaller loops are no rooms
MIN_WIDTH = 0.3  # m: narrower loops (2 * area / perimeter) are gaps between walls
MIN_STUB = 0.3  # m: shorter open ends are leftovers of a junction and are not extended


@dataclass
class Wall:
    """One wall in plan.

    Attributes:
        axis: (n, 2) reference polyline in metres, directed so that its left side is the wall's local +Y.
        lo: Face 1, the distance of the lower face to the left of the axis (negative: right of it).
        hi: Face 2, the distance of the upper face (>= lo).
        core: Position of the middle of the load bearing layer.
        exterior: Whether the wall separates the building from the outside.
        inside: For exterior walls, the face towards the rooms: -1 face 1, +1 face 2.
        name: For messages.
    """

    axis: np.ndarray
    lo: float
    hi: float
    core: float = 0.0
    exterior: bool = False
    inside: int = -1
    name: str = ""

    @property
    def thickness(self) -> float:
        """Distance between the faces."""
        return self.hi - self.lo

    def positions(self, exterior: str, interior: str) -> list[float]:
        """Offsets of the lines to draw, for the position choices of exterior and interior walls."""
        mid = (self.lo + self.hi) / 2
        choice = exterior if self.exterior else interior
        inner, outer = (self.hi, self.lo) if self.inside > 0 else (self.lo, self.hi)
        table = {
            "INSIDE": [inner],
            "OUTSIDE": [outer],
            "MID": [mid],
            "CORE": [self.core],
            "AXIS": [0.0],
            "FACE1": [self.lo],
            "FACE2": [self.hi],
            "BOTH": [self.lo, self.hi] if self.thickness > MERGE_TOL else [mid],
        }
        return table[choice]


def left(direction) -> np.ndarray:
    """The unit vector to the left of a direction."""
    d = np.asarray(direction, dtype=float)
    d = d / np.linalg.norm(d)
    return np.array((-d[1], d[0]))


def offset_polyline(points, distance: float) -> np.ndarray:
    """A polyline moved `distance` to its left, corners mitred."""
    p = np.asarray(points, dtype=float)
    normals = [left(b - a) for a, b in itertools.pairwise(p)]
    out = [p[0] + distance * normals[0]]
    for i in range(1, len(p) - 1):
        a, b = normals[i - 1], normals[i]
        out.append(p[i] + distance * (a + b) / max(1.0 + float(a @ b), 0.2))
    out.append(p[-1] + distance * normals[-1])
    return np.array(out)


def footprint(wall: Wall) -> np.ndarray:
    """Outline of the wall body in plan."""
    return np.concatenate((offset_polyline(wall.axis, wall.lo), offset_polyline(wall.axis, wall.hi)[::-1]))


def _end(points, end: int) -> tuple[np.ndarray, np.ndarray, float]:
    """(end point, outward unit direction, length of the end segment) of a polyline; `end` is 0 or 1."""
    p, q = (points[0], points[1]) if end == 0 else (points[-1], points[-2])
    d = p - q
    length = float(np.linalg.norm(d))
    return p, d / length, length


def _end_section(wall: Wall, end: int) -> tuple[np.ndarray, np.ndarray]:
    """The segment across the wall body at one end."""
    p, d, _length = _end(wall.axis, end)
    n = left(d if end else -d)
    return p + n * wall.lo, p + n * wall.hi


def _point_segments(p, a, b) -> np.ndarray:
    """Distances of one point from the segments a[i]-b[i]."""
    ab = b - a
    t = np.clip(((p - a) * ab).sum(1) / np.maximum((ab**2).sum(1), 1e-18), 0, 1)
    return np.linalg.norm(p - a - t[:, None] * ab, axis=1)


def _point_segments_many(points, a, b) -> np.ndarray:
    """Distances of many points from one segment a-b."""
    ab = b - a
    t = np.clip((points - a) @ ab / max(float(ab @ ab), 1e-18), 0, 1)
    return np.linalg.norm(points - a - t[:, None] * ab, axis=1)


def segment_polygon_distance(a, b, polygon) -> float:
    """Distance between a segment and a (filled) polygon in 2D."""
    p = np.asarray(polygon, dtype=float)
    q = np.roll(p, -1, axis=0)
    if TG.point_in_polygon_2d(tuple(a), [tuple(v) for v in p.tolist()]):
        return 0.0
    d = b - a
    e = q - p
    den = d[0] * e[:, 1] - d[1] * e[:, 0]
    r = p - a
    ok = np.abs(den) > 1e-12
    safe = np.where(ok, den, 1.0)
    s = (r[:, 0] * e[:, 1] - r[:, 1] * e[:, 0]) / safe
    t = (r[:, 0] * d[1] - r[:, 1] * d[0]) / safe
    if np.any(ok & (s >= 0) & (s <= 1) & (t >= 0) & (t <= 1)):
        return 0.0
    ends = min(_point_segments(a, p, q).min(), _point_segments(b, p, q).min())
    return float(min(ends, _point_segments(p, np.tile(a, (len(p), 1)), np.tile(b, (len(p), 1))).min()))


def neighbours(walls, margin: float) -> list[list[list[int]]]:
    """For every wall and end the other walls whose body is within `margin` of it there."""
    feet = [footprint(w) for w in walls]
    lo = np.array([f.min(0) for f in feet]).reshape(-1, 2)
    hi = np.array([f.max(0) for f in feet]).reshape(-1, 2)
    sections = [[_end_section(w, e) for e in (0, 1)] for w in walls]
    out = []
    for i, w in enumerate(walls):
        near = np.nonzero(np.all(lo <= hi[i] + margin, axis=1) & np.all(hi >= lo[i] - margin, axis=1))[0]
        ends = []
        for e in (0, 1):
            found = []
            for j in near.tolist():
                if j == i:
                    continue
                v = walls[j]
                touching = segment_polygon_distance(*sections[i][e], feet[j]) <= margin
                if not touching:  # or the other wall ends against this one, next to this end
                    p = w.axis[0 if e == 0 else -1]
                    reach = w.thickness + v.thickness + margin
                    touching = any(
                        np.linalg.norm((a + b) / 2 - p) <= reach and segment_polygon_distance(a, b, feet[i]) <= margin
                        for a, b in sections[j]
                    )
                if touching:
                    found.append(j)
            ends.append(found)
        out.append(ends)
    return out


def join(walls: list[Wall], exterior: str, interior: str, margin: float = 0.1) -> list[tuple[np.ndarray, np.ndarray]]:
    """The lines of the walls at the chosen positions, extended / trimmed to meet each other.

    Args:
        walls: The walls of one storey.
        exterior: Position of exterior walls: INSIDE, MID, CORE, OUTSIDE or AXIS.
        interior: Position of interior walls: MID, CORE, AXIS, FACE1, FACE2 or BOTH.
        margin: How far (m) wall bodies may be apart, and ends beyond the wall thickness, and still be joined.

    Returns:
        Segments (start, end), collinear ones merged.
    """
    lines = [[offset_polyline(w.axis, d) for d in w.positions(exterior, interior)] for w in walls]
    near = neighbours(walls, margin)
    moves: dict[tuple, np.ndarray] = {}  # (wall, line, end) -> new end point
    targets: list[tuple] = []  # (wall, line, segment, point) that some end was joined to
    extra: list[tuple] = []  # connectors between parallel pieces
    connected: set = set()  # (line, wall, wall) pairs that have their connector

    for i, w in enumerate(walls):
        for k, line in enumerate(lines[i]):
            for e in (0, 1):
                p, d, length = _end(line, e)
                hits, continuations = [], []
                corner = w.axis[0 if e == 0 else -1]
                for j in near[i][e]:
                    v = walls[j]
                    ends = [_end(v.axis, f) for f in (0, 1)]
                    found = []
                    for m, other in enumerate(lines[j]):
                        for s_index, (a, b) in enumerate(itertools.pairwise(other)):
                            ab = b - a
                            size = float(np.linalg.norm(ab))
                            if size < 1e-6:
                                continue
                            u = ab / size
                            sine = d[0] * u[1] - d[1] * u[0]
                            if abs(sine) < PARALLEL:
                                continue
                            reach = (w.thickness + v.thickness) / abs(sine) + margin
                            r = a - p
                            s = (r[0] * u[1] - r[1] * u[0]) / sine
                            t = (r[0] * d[1] - r[1] * d[0]) / sine
                            before = reach if s_index == 0 else 0.05
                            after = reach if s_index == len(other) - 2 else 0.05
                            if abs(s) <= reach and s > 0.01 - length and -before <= t <= size + after:
                                found.append((float(s), j, m, s_index))
                    reach = w.thickness + v.thickness + margin
                    if not found:
                        if any(
                            float(d @ dq) < -0.9
                            and abs(float((q - p) @ d)) <= reach
                            and abs(float((q - p) @ left(d))) <= reach
                            for q, dq, _length in ends
                        ):
                            continuations.append(j)
                        continue
                    # the first face met; on the outer line of a corner of two walls with two lines, the far one
                    outer = False
                    if len(lines[i]) > 1:
                        here = [x for x in ends if np.linalg.norm(x[0] - corner) <= reach]
                        outer = bool(here) and float((p - corner) @ -here[0][1]) < 0
                    hits.append(max(found) if outer else min(found))
                first = [h for h in hits if walls[h[1]].exterior] if w.exterior else hits
                carried_on = [j for j in continuations if walls[j].exterior == w.exterior]
                if not first and not carried_on:
                    first = hits
                if first:
                    s, j, m, s_index = min(first, key=lambda h: abs(h[0]))
                    point = p + s * d
                    moves[i, k, e] = point
                    targets.append((j, m, s_index, point))
                    continue
                for j in carried_on:  # the wall goes on: connect the two lines, with a step if they are offset
                    key = (k, min(i, j), max(i, j))
                    if key in connected:
                        continue
                    connected.add(key)
                    q = min((x for other in lines[j] for x in (other[0], other[-1])), key=lambda x: math.dist(x, p))
                    foot = p + float((q - p) @ d) * d
                    extra += [(p, foot), (foot, q)]

    segments = []
    for i in range(len(walls)):
        for k, line in enumerate(lines[i]):
            new = line.copy()
            for e, index in ((0, 0), (1, -1)):
                if (i, k, e) in moves:
                    new[index] = moves[i, k, e]
            lines[i][k] = new
            segments += list(itertools.pairwise(new))
    # a line that was aimed at may stop short of the junction (its own end was joined elsewhere)
    for j, m, s_index, point in targets:
        a, b = lines[j][m][s_index], lines[j][m][s_index + 1]
        ab = b - a
        t = float((point - a) @ ab / max(ab @ ab, 1e-18))
        if t < 0:
            segments.append((point, a))
        elif t > 1:
            segments.append((b, point))
    return merge_collinear(segments + extra)


def merge_collinear(segments, tol: float = MERGE_TOL) -> list[tuple[np.ndarray, np.ndarray]]:
    """Segments with collinear, overlapping or touching ones united; shorter than `tol` are dropped."""
    items = []
    for a, b in segments:
        a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
        if np.linalg.norm(b - a) > tol:
            items.append((a, b))
    items.sort(key=lambda s: -np.linalg.norm(s[1] - s[0]))  # long segments define the lines
    groups: list = []  # [origin, direction, intervals]
    origins, directions = np.zeros((len(items), 2)), np.zeros((len(items), 2))
    for a, b in items:
        n = len(groups)
        if n:
            ra, rb, u = a - origins[:n], b - origins[:n], directions[:n]
            off = np.maximum(
                np.abs(ra[:, 0] * u[:, 1] - ra[:, 1] * u[:, 0]), np.abs(rb[:, 0] * u[:, 1] - rb[:, 1] * u[:, 0])
            )
            match = np.nonzero(off <= tol)[0]
        else:
            match = ()
        if len(match):
            o, u, intervals = groups[match[0]]
        else:
            o, u, intervals = a, (b - a) / np.linalg.norm(b - a), []
            origins[n], directions[n] = o, u
            groups.append((o, u, intervals))
        intervals.append(sorted((float((a - o) @ u), float((b - o) @ u))))
    out = []
    for o, u, intervals in groups:
        intervals.sort()
        start, stop = intervals[0]
        for a, b in intervals[1:]:
            if a <= stop + tol:
                stop = max(stop, b)
            else:
                out.append((o + start * u, o + stop * u))
                start, stop = a, b
        out.append((o + start * u, o + stop * u))
    return out


def graph(segments, tol: float = MERGE_TOL) -> tuple[list[tuple], list[tuple[int, int]]]:
    """(vertices, edges) of the segments split at every crossing and junction."""
    verts, edges = TG.node_segments([(tuple(map(float, a)), tuple(map(float, b))) for a, b in segments], tol)
    return verts, sorted(edges)


def dissolve_parallel(
    segments: list[tuple[np.ndarray, np.ndarray]], distance: float
) -> list[tuple[np.ndarray, np.ndarray]]:
    """Segments with nearly parallel lines closer than `distance` moved onto the longest of them.

    Removes the strips between walls that were drawn side by side, e.g. one wall per material layer. Whatever ends
    on a moved line moves with it, so the lines stay connected.

    Args:
        segments: Lines as from `join`.
        distance: Largest distance (m) between two lines that become one, 0: nothing is changed.

    Returns:
        Segments, collinear ones merged.
    """
    segments = merge_collinear(segments)
    if distance <= 0 or not segments:
        return segments
    a = np.array([s[0] for s in segments])
    b = np.array([s[1] for s in segments])
    length = np.linalg.norm(b - a, axis=1)
    u = (b - a) / length[:, None]
    verts, edges = graph(segments)
    original = np.asarray(verts, dtype=float)
    points = original.copy()
    moved = np.zeros(len(segments), dtype=bool)
    # longest first: a line that was moved takes no others along, so lines cannot creep across a room
    for i in np.argsort(-length, kind="stable"):
        if moved[i]:
            continue
        n = np.array((-u[i, 1], u[i, 0]))
        start, stop = (a - a[i]) @ u[i], (b - a[i]) @ u[i]
        close = (
            (np.abs(u @ n) < PARALLEL)
            & (np.abs((a - a[i]) @ n) <= distance)
            & (np.abs((b - a[i]) @ n) <= distance)
            & (np.maximum(start, stop) >= -distance)
            & (np.minimum(start, stop) <= length[i] + distance)
            & (length <= length[i])
            & ~moved
        )
        close[i] = False
        for j in np.nonzero(close)[0]:
            on = _point_segments_many(original, a[j], b[j]) <= MERGE_TOL
            points[on] -= ((points[on] - a[i]) @ n)[:, None] * n
            moved[j] = True
    return merge_collinear([(points[i], points[j]) for i, j in edges])


def _open_ends(points, edges) -> tuple[list[int], np.ndarray]:
    """(vertex indices, outward unit directions) from where lines that end in the open can be extended.

    A short hook at the end of a line is passed over: the extension starts at the corner before it. Short leftovers
    that stick out of a junction are left out.
    """
    adjacency: list[list[int]] = [[] for _ in range(len(points))]
    for a, b in edges:
        adjacency[a].append(b)
        adjacency[b].append(a)
    ends, directions = [], []
    for tip, linked in enumerate(adjacency):
        if len(linked) != 1:
            continue
        end, far, hook = tip, linked[0], 0.0
        while True:
            before = end
            u = points[end] - points[far]
            u = u / np.linalg.norm(u)
            while len(adjacency[far]) == 2:  # back to the junction or corner where the straight run starts
                step = next(n for n in adjacency[far] if n != before)
                d = points[far] - points[step]
                if float(d @ u) < 0.999 * np.linalg.norm(d):
                    break
                before, far = far, step
            run = points[end] - points[far]
            length = float(np.linalg.norm(run))
            if length >= MIN_STUB:
                ends.append(end)
                directions.append(run / length)
                break
            hook += length
            if len(adjacency[far]) != 2 or hook >= MIN_STUB:
                break
            end, far = far, next(n for n in adjacency[far] if n != before)
    return ends, np.array(directions).reshape(-1, 2)


def _ray_hits(p, d, a, b, snap: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Where rays meet segments, broadcasting rays (origin p, unit direction d) against segments a-b.

    Returns:
        (distance to the crossing, distance to the nearest segment end passed within `snap`, that segment end),
        distances are inf where there is none.
    """
    ab, r = b - a, a - p
    den = d[..., 0] * ab[..., 1] - d[..., 1] * ab[..., 0]
    size = np.linalg.norm(ab, axis=-1)
    ok = np.abs(den) > 1e-9 * size
    safe = np.where(ok, den, 1.0)
    s = (r[..., 0] * ab[..., 1] - r[..., 1] * ab[..., 0]) / safe
    t = (r[..., 0] * d[..., 1] - r[..., 1] * d[..., 0]) / safe
    slack = MERGE_TOL / np.maximum(size, MERGE_TOL)
    cross = np.where(ok & (s > MERGE_TOL) & (t >= -slack) & (t <= 1 + slack), s, np.inf)
    distances, points = [], []
    for q in (a, b):
        v = q - p
        along = (v * d).sum(-1)
        across = np.abs(v[..., 0] * d[..., 1] - v[..., 1] * d[..., 0])
        near = (along > MERGE_TOL) & (across <= snap) & (along > across)
        distances.append(np.where(near, along, np.inf))
        points.append(np.broadcast_to(q, v.shape))
    first = distances[0] <= distances[1]
    return cross, np.where(first, *distances), np.where(first[..., None], *points)


def extend_open_ends(
    verts: list[tuple], edges: list[tuple[int, int]], max_length: float, snap: float = MIN_WIDTH
) -> list[tuple]:
    """New segments that carry every open line end straight on to the next line, to split open areas.

    The shortest extension is made first and later ones also stop on it. An end that passes another line's end
    within `snap` goes there, with a step. An end is left open when nothing lies within `max_length` ahead.

    Args:
        verts: Vertices of the line graph (see `graph`).
        edges: Its edges.
        max_length: Longest extension (m).
        snap: How far (m) beside an extension another line end still catches it.

    Returns:
        Segments (start, end) to add to the graph.
    """
    points = np.asarray(verts, dtype=float).reshape(-1, 2)
    ends, d = _open_ends(points, edges)
    if not ends or max_length <= 0:
        return []
    p = points[ends]
    index = np.array(edges)
    a, b = points[index[:, 0]], points[index[:, 1]]
    cross = np.full(len(ends), np.inf)
    near = np.full(len(ends), np.inf)
    target = np.zeros((len(ends), 2))
    for i in range(len(ends)):
        c, n, q = _ray_hits(p[i], d[i], a, b, snap)
        k = int(np.argmin(n))
        cross[i], near[i], target[i] = c.min(), n[k], q[k]
    pending = np.ones(len(ends), dtype=bool)
    out: list[tuple] = []
    while True:
        # a line end passed before the first crossing wins over that crossing
        snapped = near < cross - MERGE_TOL
        length = np.where(pending, np.where(snapped, near, cross), np.inf)
        i = int(np.argmin(length))
        if not length[i] <= max_length:
            return out
        pending[i] = False
        foot = p[i] + length[i] * d[i]
        new = [(p[i], foot)]
        if snapped[i] and np.linalg.norm(target[i] - foot) > MERGE_TOL:
            new.append((foot, target[i].copy()))
        for start, stop in new:
            out.append((start, stop))
            pending &= _point_segments_many(p, start, stop) > MERGE_TOL  # ends that were reached are closed
            c, n, q = _ray_hits(p, d, start, stop, snap)
            cross = np.minimum(cross, c)
            closer = n < near
            near[closer], target[closer] = n[closer], q[closer]


def _bridges(count: int, edges) -> set:
    """Edges whose removal disconnects the graph (dangling ends and links between separate loops)."""
    adjacency: list[list] = [[] for _ in range(count)]
    for k, (a, b) in enumerate(edges):
        adjacency[a].append((b, k))
        adjacency[b].append((a, k))
    seen, low = [-1] * count, [0] * count
    out, clock = set(), 0
    for root in range(count):
        if seen[root] >= 0:
            continue
        seen[root] = low[root] = clock
        clock += 1
        stack = [(root, -1, iter(adjacency[root]))]
        while stack:
            node, via, rest = stack[-1]
            step = next(rest, None)
            if step is None:
                stack.pop()
                if stack:
                    parent = stack[-1][0]
                    low[parent] = min(low[parent], low[node])
                    if low[node] > seen[parent]:
                        out.add(edges[via])
                continue
            nxt, k = step
            if k == via:
                continue
            if seen[nxt] < 0:
                seen[nxt] = low[nxt] = clock
                clock += 1
                stack.append((nxt, k, iter(adjacency[nxt])))
            else:
                low[node] = min(low[node], seen[nxt])
    return out


def _loop_edges(verts, edges) -> list[tuple[int, int]]:
    """The edges that are part of a closed loop."""
    cut = _bridges(len(verts), edges)
    return [e for e in edges if e not in cut]


def _components(count: int, edges) -> list[int]:
    """A label per vertex, the same for vertices connected by the edges."""
    parent = list(range(count))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for a, b in edges:
        parent[root(a)] = root(b)
    return [root(i) for i in range(count)]


def _island_links(verts, edges, walls) -> list[tuple]:
    """Two straight segments, in opposite directions, outwards from every block of rooms lying inside a room."""
    looped = _loop_edges(verts, edges)
    label = _components(len(verts), looped)
    faces = room_faces(verts, edges, walls)
    polygons = [[verts[i] for i in f] for f in faces]
    islands = []
    for part in sorted({label[f[0]] for f in faces}):
        probe = next(verts[f[0]] for f in faces if label[f[0]] == part)
        if any(label[f[0]] != part and TG.point_in_polygon_2d(probe, q) for f, q in zip(faces, polygons)):
            islands.append(part)
    points = np.asarray(verts, dtype=float).reshape(-1, 2)
    index = np.array(looped).reshape(-1, 2)
    owner = np.array([label[a] for a, _b in looped])
    out: list[tuple] = []
    for part in islands:
        own = index[owner == part]
        members = points[np.unique(own)]
        spans = points[own[:, 1]] - points[own[:, 0]]
        longest = spans[np.argmax(np.linalg.norm(spans, axis=1))]
        u = longest / np.linalg.norm(longest)
        other = index[owner != part]
        a = np.concatenate((points[other[:, 0]], np.array([s[0] for s in out]).reshape(-1, 2)))
        b = np.concatenate((points[other[:, 1]], np.array([s[1] for s in out]).reshape(-1, 2)))
        pairs = [[_outward(members, d, a, b) for d in (axis, -axis)] for axis in (u, left(u))]
        best = min(pairs, key=lambda pair: pair[0][0] + pair[1][0])
        out += [segment for length, segment in best if math.isfinite(length)]
    return out


def _outward(members, d, a, b) -> tuple[float, tuple]:
    """(length, segment) from the vertex of a block furthest along `d`, straight on to the segments a-b."""
    # a ray from the furthest vertex cannot meet its own block again
    along = members @ d
    furthest = members[along >= along.max() - MERGE_TOL]
    start = furthest[np.argmax(furthest @ left(d))]
    cross, near, _target = _ray_hits(start, d, a, b, MERGE_TOL)
    length = float(min(cross.min(), near.min()))
    return length, (start, start + length * d)


def _pinch_links(verts, edges, walls) -> list[tuple]:
    """One segment for every room face with a block of rooms hanging into it by a single corner."""
    points = np.asarray(verts, dtype=float).reshape(-1, 2)
    looped = _loop_edges(verts, edges)
    out: list[tuple] = []
    for face in room_faces(verts, edges, walls):
        seen: dict[int, int] = {}
        for j, v in enumerate(face):
            if v not in seen:
                seen[v] = j
                continue
            i = seen[v]
            parts = (face[i:j], face[j:] + face[:i])
            hole = next((part for part in parts if TG.area2d([verts[k] for k in part]) < 0), None)
            if hole is None:
                continue
            ring = {frozenset(pair) for pair in zip(hole, hole[1:] + hole[:1])}
            other = np.array([e for e in looped if frozenset(e) not in ring])
            a = np.concatenate((points[other[:, 0]], np.array([s[0] for s in out]).reshape(-1, 2)))
            b = np.concatenate((points[other[:, 1]], np.array([s[1] for s in out]).reshape(-1, 2)))
            members = points[hole]
            spans = np.roll(members, -1, axis=0) - members
            longest = spans[np.argmax(np.linalg.norm(spans, axis=1))]
            u = longest / np.linalg.norm(longest)
            rays = [_outward(members, d, a, b) for d in (u, -u, left(u), -left(u))]
            # the ray must leave from another corner than the one that already holds the block
            rays = [r for r in rays if math.isfinite(r[0]) and np.linalg.norm(r[1][0] - points[v]) > MERGE_TOL]
            if rays:
                out.append(min(rays, key=lambda r: r[0])[1])
            break
    return out


def connect_islands(
    verts: list[tuple], edges: list[tuple[int, int]], walls: list[Wall]
) -> tuple[list[tuple], list[tuple[int, int]], int]:
    """Link every block of rooms that lies inside another room to its surroundings, so that no room faces overlap.

    A room face has no holes: two links cut the surrounding room into faces that go around the block. A block that
    touches its surroundings at one corner gets one link.

    Args:
        verts: Vertices of the line graph (see `graph`).
        edges: Its edges.
        walls: The walls of the storey, as for `room_faces`.

    Returns:
        (vertices, edges) of the linked graph and the number of links added.
    """
    links = 0
    for _ in range(8):  # blocks that were first linked to each other need another round
        new = _island_links(verts, edges, walls) or _pinch_links(verts, edges, walls)
        if not new:
            break
        links += len(new)
        verts, edges = graph([(verts[a], verts[b]) for a, b in edges] + new)
    return verts, edges, links


def room_faces(verts, edges, walls) -> list[list[int]]:
    """Closed loops of the line graph as counter-clockwise vertex index lists, wall strips left out."""
    loops = TG.bounded_faces(verts, _loop_edges(verts, edges))
    index = {p: i for i, p in enumerate(verts)}
    feet = [[tuple(p) for p in footprint(w).tolist()] for w in walls if w.thickness > 0]
    thickest = max((w.thickness for w in walls), default=0.0)
    out = []
    for loop in loops:
        area = TG.area2d(loop)
        perimeter = sum(math.dist(a, b) for a, b in zip(loop, loop[1:] + loop[:1]))
        if area < MIN_ROOM or 2 * area / perimeter < MIN_WIDTH:
            continue
        if 2 * area / perimeter <= 1.2 * thickest:  # narrow: inside a wall when the middle lies in one
            middle = TG.interior_point(loop)
            if any(TG.point_in_polygon_2d(middle, f) for f in feet):
                continue
        out.append([index[p] for p in loop])
    return out
