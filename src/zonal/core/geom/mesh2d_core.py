"""2D line-work algorithms of the Mesh Tools panel (pure python, no bpy).

Points are 3D tuples ``(x, y, z)``; all tests use the XY projection, z is interpolated along the source edge.
"""

from __future__ import annotations

import itertools
import math

from .tools_geometry import _bounded_faces, _seg_cross, _seg_dist, area2d


def _xy(p):
    """The XY part of a point."""
    return (p[0], p[1])


def _lerp(a, b, t):
    """Point at parameter `t` of the segment a-b (3D)."""
    return tuple(a[i] + t * (b[i] - a[i]) for i in range(3))


def _param(p, a, b) -> float:
    """Parameter of the XY projection of `p` on the segment a-b (0 at a, 1 at b)."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    l2 = dx * dx + dy * dy
    return 0.0 if l2 == 0 else ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2


# --- noding ----------------------------------------------------------------------------------------


class _VertexIndex:
    """Grid hash that merges points closer than `tol`."""

    def __init__(self, tol: float):
        self.tol = tol
        self.cell: dict = {}
        self.pts: list = []

    def get(self, p) -> int:
        """Index of the vertex within `tol` of `p`; a new vertex is added if there is none."""
        t = self.tol
        cx, cy = math.floor(p[0] / t), math.floor(p[1] / t)
        for i in (cx - 1, cx, cx + 1):
            for j in (cy - 1, cy, cy + 1):
                for k in self.cell.get((i, j), ()):
                    q = self.pts[k]
                    if math.hypot(p[0] - q[0], p[1] - q[1]) <= t:
                        return k
        self.pts.append(p)
        self.cell.setdefault((cx, cy), []).append(len(self.pts) - 1)
        return len(self.pts) - 1


def split_points(segs, tol: float = 1e-3):
    """Per segment the XY points where other segments cross, touch or overlap it (unsorted, may repeat)."""
    n = len(segs)
    xs = [(min(a[0], b[0]) - tol, max(a[0], b[0]) + tol) for a, b in segs]
    ys = [(min(a[1], b[1]) - tol, max(a[1], b[1]) + tol) for a, b in segs]
    order = sorted(range(n), key=lambda i: xs[i][0])
    splits: list = [[] for _ in range(n)]
    for oi, i in enumerate(order):
        a, b = _xy(segs[i][0]), _xy(segs[i][1])
        for j in order[oi + 1 :]:
            if xs[j][0] > xs[i][1]:
                break  # sorted by min x: nothing further can overlap
            if ys[j][0] > ys[i][1] or ys[i][0] > ys[j][1]:
                continue
            c, d = _xy(segs[j][0]), _xy(segs[j][1])
            splits[i] += [p for p in (c, d) if _seg_dist(p, a, b) <= tol]
            splits[j] += [p for p in (a, b) if _seg_dist(p, c, d) <= tol]
            x = _seg_cross(a, b, c, d)
            if x:
                splits[i].append(x)
                splits[j].append(x)
    return splits


def split_params(seg, points, tol: float = 1e-3):
    """Sorted parameters (0..1, ends excluded) of `points` on a 3D segment, merging those closer than `tol`."""
    a, b = seg
    length = math.hypot(b[0] - a[0], b[1] - a[1])
    out: list = []
    for t in sorted(_param(p, a, b) for p in points):
        if t * length <= tol or (1 - t) * length <= tol or (out and (t - out[-1]) * length <= tol):
            continue
        out.append(t)
    return out


def node_segments(segs, tol: float = 1e-3):
    """Split 3D segments at all mutual crossings, T touches and collinear overlaps.

    Returns ``(verts, edges)``: `verts` are 3D points (z interpolated along the first segment that produced them),
    `edges` a list of ``(u, v, src)`` without duplicates (overlapping parts are merged; `src` = index of a segment).
    """
    splits = split_points(segs, tol)
    vx = _VertexIndex(tol)
    zs: dict = {}
    edges: dict = {}
    for i, (a3, b3) in enumerate(segs):
        a, b = _xy(a3), _xy(b3)
        dx, dy = b[0] - a[0], b[1] - a[1]
        ids = []
        for p in sorted([a, b] + splits[i], key=lambda p: (p[0] - a[0]) * dx + (p[1] - a[1]) * dy):
            k = vx.get(p)
            if k not in zs:
                zs[k] = _lerp(a3, b3, min(1.0, max(0.0, _param(p, a, b))))[2]
            if not ids or ids[-1] != k:
                ids.append(k)
        for u, v in itertools.pairwise(ids):
            edges.setdefault((min(u, v), max(u, v)), i)
    verts = [(p[0], p[1], zs[k]) for k, p in enumerate(vx.pts)]
    return verts, [(u, v, s) for (u, v), s in edges.items()]


# --- faces from edges ------------------------------------------------------------------------------


def _prune_dangling(edges):
    """Remove edges that end in a vertex of valence 1 (repeatedly)."""
    edges = set(edges)
    while True:
        deg: dict = {}
        for u, v in edges:
            deg[u] = deg.get(u, 0) + 1
            deg[v] = deg.get(v, 0) + 1
        dead = {e for e in edges if deg[e[0]] == 1 or deg[e[1]] == 1}
        if not dead:
            return edges
        edges -= dead


def _components(edges):
    """Vertex -> component id of the edge graph."""
    parent: dict = {}

    def find(x):
        """Union-find root with path halving."""
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for u, v in edges:
        parent[find(u)] = find(v)
    return {x: find(x) for x in list(parent)}


def faces_from_segments(segs, tol: float = 1e-3):
    """Minimal closed cells of a set of 3D segments: ``(verts, faces, skipped)``.

    `faces` are counter-clockwise (seen from +Z) vertex index lists without overlap; dangling edges are ignored.
    A cell that surrounds a separate loop (island) would overlap it, so it is skipped and counted in `skipped`.
    """
    verts, edges = node_segments(segs, tol)
    faces, skipped = faces_from_graph([_xy(p) for p in verts], [(u, v) for u, v, _ in edges])
    return verts, faces, skipped


def faces_from_graph(xy, edges):
    """Minimal closed cells of a planar graph: ``(faces, skipped)`` (see `faces_from_segments`).

    `xy` are distinct 2D points, `edges` index pairs that must not cross each other.
    """
    graph = _prune_dangling({(min(u, v), max(u, v)) for u, v in edges if u != v})
    if not graph:
        return [], 0
    ids = {p: i for i, p in enumerate(xy)}  # _bounded_faces returns points: map them back to indices
    cells = [[ids[p] for p in f] for f in _bounded_faces(xy, graph)]
    comp = _components(graph)
    islands = len(set(comp.values())) > 1
    faces, skipped = [], 0
    for cell in [part for whole in cells for part in split_pinched(whole)]:
        poly = [xy[i] for i in cell]
        if area2d(poly) <= 0:
            continue  # the back of a loop hanging on a single edge; the loop itself is a cell of its own
        mine = comp[cell[0]]
        if islands and any(comp[v] != mine and inside_xy(xy[v], poly) for v in comp):
            skipped += 1
            continue
        faces.append(cell)
    return faces, skipped


def split_pinched(cell):
    """Split a vertex cycle that visits a vertex twice (a cell pinched at a corner) into simple cycles."""
    out, stack = [], []
    pos: dict = {}
    for v in cell:
        if v in pos:
            k = pos[v]
            loop = stack[k:]
            for u in loop[1:]:
                del pos[u]
            del stack[k + 1 :]
            if len(loop) >= 3:
                out.append(loop)
        else:
            pos[v] = len(stack)
            stack.append(v)
    if len(stack) >= 3:
        out.append(stack)
    return out


def _winding(p, poly) -> int:
    """How often the closed polygon runs counter-clockwise around `p` (2D)."""
    n = 0
    for a, b in zip(poly, poly[1:] + poly[:1]):
        side = (b[0] - a[0]) * (p[1] - a[1]) - (p[0] - a[0]) * (b[1] - a[1])
        if a[1] <= p[1] < b[1] and side > 0:
            n += 1
        elif b[1] <= p[1] < a[1] and side < 0:
            n -= 1
    return n


def positive_boundary(poly, tol: float = 1e-6):
    """Boundary loops of the area a self-crossing polygon runs counter-clockwise around (XY; z of the first point).

    Cleans up an offset outline: outer loops come back counter-clockwise, enclosed pockets clockwise. Loops that
    run the wrong way round or lie inside the area are dropped.
    """
    segs = list(zip(poly, poly[1:] + poly[:1]))
    vx = _VertexIndex(tol)
    pieces: dict = {}
    for (a, b), splits in zip(segs, split_points(segs, tol)):
        a, b = _xy(a), _xy(b)
        dx, dy = b[0] - a[0], b[1] - a[1]
        pts = sorted([a, b] + splits, key=lambda p: (p[0] - a[0]) * dx + (p[1] - a[1]) * dy)
        for u, v in itertools.pairwise([vx.get(p) for p in pts]):
            if u != v:
                pieces[u, v] = None
    out: dict = {}
    for u, v in pieces:
        a, b = vx.pts[u], vx.pts[v]
        step = 10 * tol / math.dist(a, b)
        nx, ny = (b[1] - a[1]) * step, -(b[0] - a[0]) * step  # to the right
        mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        if _winding((mx + nx, my + ny), poly) <= 0 < _winding((mx - nx, my - ny), poly):
            out.setdefault(u, []).append(v)

    def turn(u, v, w):
        """Signed angle between the edges u-v and v-w."""
        (ax, ay), (bx, by), (cx, cy) = vx.pts[u], vx.pts[v], vx.pts[w]
        return math.atan2((bx - ax) * (cy - by) - (by - ay) * (cx - bx), (bx - ax) * (cx - bx) + (by - ay) * (cy - by))

    loops = []
    while out:
        start = prev = next(iter(out))
        cur = out[start].pop()
        loop = [start]
        while cur != start and out.get(cur):
            loop.append(cur)
            nxt = max(out[cur], key=lambda w: turn(prev, cur, w))  # keep the area tight on the left
            out[cur].remove(nxt)
            prev, cur = cur, nxt
        out = {k: v for k, v in out.items() if v}
        if cur == start:
            loops += [[(*vx.pts[i], poly[0][2]) for i in c] for c in split_pinched(loop)]
    return loops


def inside_xy(p, poly) -> bool:
    """Even-odd point in polygon test (2D)."""
    inside = False
    for a, b in zip(poly, poly[1:] + poly[:1]):
        if (a[1] > p[1]) != (b[1] > p[1]) and p[0] < a[0] + (p[1] - a[1]) / (b[1] - a[1]) * (b[0] - a[0]):
            inside = not inside
    return inside


def polygon_area_xy(poly) -> float:
    """Signed XY area of a 3D polygon (positive = counter-clockwise seen from +Z)."""
    return area2d([_xy(p) for p in poly])


# --- trimming --------------------------------------------------------------------------------------


def line_intersection(a, b, c, d):
    """Intersection of the infinite XY lines a-b and c-d as ``(point, t, u)`` (parameters on a-b / c-d), or None."""
    rx, ry, sx, sy = b[0] - a[0], b[1] - a[1], d[0] - c[0], d[1] - c[1]
    den = rx * sy - ry * sx
    if abs(den) < 1e-12 * max(1.0, math.hypot(rx, ry) * math.hypot(sx, sy)):
        return None
    qx, qy = c[0] - a[0], c[1] - a[1]
    t, u = (qx * sy - qy * sx) / den, (qx * ry - qy * rx) / den
    return (a[0] + t * rx, a[1] + t * ry), t, u


NEAR_PARALLEL = math.sin(math.radians(1.0))


def trim_to(edge, cutter, tol: float = 1e-3):
    """T trim: move the end of `edge` nearest to the line of `cutter` onto it.

    The hit may lie beyond the ends of the cutter. Returns ``(end, point)`` with end 0 / 1 = the endpoint of `edge`
    to move and `point` its new 3D position (z kept); None if parallel. Lines less than a degree apart only count
    where they meet on the cutter itself (within `tol`), as they could otherwise meet far away.
    """
    hit = line_intersection(edge[0], edge[1], cutter[0], cutter[1])
    if hit is None:
        return None
    p, t, u = hit
    rx, ry, sx, sy = (f(s) for s in (edge, cutter) for f in (lambda s: s[1][0] - s[0][0], lambda s: s[1][1] - s[0][1]))
    length = math.hypot(sx, sy)
    if abs(rx * sy - ry * sx) < NEAR_PARALLEL * math.hypot(rx, ry) * length and not (
        -tol <= u * length <= length + tol
    ):
        return None
    end = 0 if abs(t) < abs(t - 1) else 1
    return end, (p[0], p[1], edge[end][2])


def span_on(edge, cutter, tol: float = 1e-3):
    """``(low, high)`` of `edge` in metres along the line of `cutter`; None if it is not on that line (within `tol`)."""
    (ax, ay), (bx, by) = _xy(cutter[0]), _xy(cutter[1])
    length = math.hypot(bx - ax, by - ay)
    if length == 0:
        return None
    dx, dy = (bx - ax) / length, (by - ay) / length
    if any(abs((p[0] - ax) * dy - (p[1] - ay) * dx) > tol for p in edge):
        return None
    low, high = sorted((p[0] - ax) * dx + (p[1] - ay) * dy for p in edge)
    return (low, high) if high - low > tol else None


def reach_hits(spans, hits, tol: float = 1e-3):
    """Extend the pieces of one line so that every hit lies on a piece.

    `spans` are the ``(low, high)`` of the pieces, `hits` positions on the same line. A hit inside a piece changes
    nothing. In a gap both neighbours are extended until they meet at the last hit of the gap; outside all pieces the
    outermost one is extended. Returns ``(new spans, owner per hit, joints)``: owner = index of the piece the hit is
    on, joints = ``(owner, other, position)`` for each pair of pieces that meet in a gap.
    """
    owners: list = [None] * len(hits)
    gaps: dict = {}
    for i, h in enumerate(hits):
        inside = next((k for k, (lo, hi) in enumerate(spans) if lo + tol < h < hi - tol), None)
        if inside is not None:
            owners[i] = inside
            continue
        left = max((k for k, s in enumerate(spans) if s[1] <= h + tol), key=lambda k: spans[k][1], default=None)
        right = min((k for k, s in enumerate(spans) if s[0] >= h - tol), key=lambda k: spans[k][0], default=None)
        owners[i] = right if left is None else left
        gaps.setdefault((left, right), []).append(h)
    new = [list(s) for s in spans]
    joints = []
    for (left, right), hs in gaps.items():
        at = min(hs) if left is None else max(hs)
        if left is not None and abs(at - spans[left][1]) > tol:
            new[left][1] = at
        if right is not None and abs(at - spans[right][0]) > tol:
            new[right][0] = at
        if left is not None and right is not None:
            joints.append((left, right, at))
    return [tuple(s) for s in new], owners, joints


def corner_trim(e1, e2):
    """L trim: the common corner of two edges. Returns ``((end1, p1), (end2, p2))`` or None if parallel."""
    hit = line_intersection(e1[0], e1[1], e2[0], e2[1])
    if hit is None:
        return None
    p, t, u = hit
    end1, end2 = (0 if abs(t) < abs(t - 1) else 1), (0 if abs(u) < abs(u - 1) else 1)
    return (end1, (p[0], p[1], e1[end1][2])), (end2, (p[0], p[1], e2[end2][2]))


# --- centre edges ----------------------------------------------------------------------------------


def center_edges(segs, tol: float = 1e-3, max_distance: float = 0.0, angle_tol: float = 1.0):
    """New segments halfway between parallel edges, over the length where they overlap.

    `segs` are 3D segments; two edges are parallel within `angle_tol` degrees; edges closer than `tol` (coincident)
    or, if `max_distance` > 0, farther apart than that are ignored. A pair is skipped when a third parallel edge lies
    between the two over the overlap (the nearest partner wins). Duplicate results are merged.
    Returns ``[(p, q), ...]`` of 3D points.
    """
    sin_tol = math.sin(math.radians(angle_tol))
    info: list = []  # direction of each segment, None if it is too short
    for a, b in segs:
        dx, dy = b[0] - a[0], b[1] - a[1]
        ln = math.hypot(dx, dy)
        info.append((dx / ln, dy / ln) if ln > tol else None)
    found = []
    n = len(segs)
    for i in range(n):
        if info[i] is None:
            continue
        di = info[i]
        nx, ny = -di[1], di[0]
        for j in range(i + 1, n):
            if info[j] is None or abs(di[0] * info[j][1] - di[1] * info[j][0]) > sin_tol:
                continue
            (a, b), (c, d) = segs[i], segs[j]
            sa, sb = sorted((a[0] * di[0] + a[1] * di[1], b[0] * di[0] + b[1] * di[1]))
            sc, sd = sorted((c[0] * di[0] + c[1] * di[1], d[0] * di[0] + d[1] * di[1]))
            lo, hi = max(sa, sc), min(sb, sd)
            if hi - lo <= tol:
                continue
            off = (c[0] - a[0]) * nx + (c[1] - a[1]) * ny  # signed distance of j from the line of i
            if abs(off) <= tol or (max_distance > 0 and abs(off) > max_distance):
                continue
            found.append((i, j, lo, hi, off))
    out: list = []
    for i, j, lo, hi, off in found:
        di = info[i]
        nx, ny = -di[1], di[0]
        blocked = False
        for k in range(n):
            if k in (i, j) or info[k] is None or abs(di[0] * info[k][1] - di[1] * info[k][0]) > sin_tol:
                continue
            c, d = segs[k]
            sc, sd = sorted((c[0] * di[0] + c[1] * di[1], d[0] * di[0] + d[1] * di[1]))
            ok = (c[0] - segs[i][0][0]) * nx + (c[1] - segs[i][0][1]) * ny
            if min(hi, sd) - max(lo, sc) > tol and tol < abs(ok) and (0 < ok / off < 1 and abs(ok) < abs(off) - tol):
                blocked = True
                break
        if blocked:
            continue
        pts = []
        for s in (lo, hi):
            ends = []
            for a, b in (segs[i], segs[j]):
                sa, sb = a[0] * di[0] + a[1] * di[1], b[0] * di[0] + b[1] * di[1]
                ends.append(_lerp(a, b, (s - sa) / (sb - sa)))
            pts.append(tuple((ends[0][m] + ends[1][m]) / 2 for m in range(3)))
        if not any(_same(pts, q, tol) for q in out):
            out.append(tuple(pts))
    return out


def _same(pts, other, tol) -> bool:
    """Whether two segments coincide (either direction)."""
    d = lambda p, q: math.hypot(p[0] - q[0], p[1] - q[1])
    return (d(pts[0], other[0]) <= tol and d(pts[1], other[1]) <= tol) or (
        d(pts[0], other[1]) <= tol and d(pts[1], other[0]) <= tol
    )


# --- extending open edges --------------------------------------------------------------------------


def ray_hit(origin, direction, segs, max_length: float, tol: float = 1e-3, skip=()):
    """First hit of the XY ray with the segments within `max_length`: ``(distance, index, u)`` or None.

    `u` is the parameter of the hit on the segment; segments whose index is in `skip` and parallel ones are ignored.
    """
    best = None
    ox, oy = origin[0], origin[1]
    far = (ox + direction[0] * max_length, oy + direction[1] * max_length)
    for k, (c, d) in enumerate(segs):
        if k in skip:
            continue
        hit = line_intersection((ox, oy), far, c, d)
        if hit is None:
            # collinear with the ray: the nearest end of the segment ahead is the hit
            ahead = [
                (dist, u)
                for u, q in ((0.0, c), (1.0, d))
                for dist in [(q[0] - ox) * direction[0] + (q[1] - oy) * direction[1]]
                if tol < dist <= max_length + tol
                and abs((q[0] - ox) * direction[1] - (q[1] - oy) * direction[0]) <= tol
            ]
            if ahead:
                dist, u = min(ahead)
                if best is None or dist < best[0]:
                    best = (dist, k, u)
            continue
        _, t, u = hit
        ln = math.hypot(d[0] - c[0], d[1] - c[1])
        if ln == 0 or not (-tol / ln <= u <= 1 + tol / ln):
            continue
        dist = t * max_length
        if tol < dist <= max_length + tol and (best is None or dist < best[0]):
            best = (dist, k, min(1.0, max(0.0, u)))
    return best


def open_ends(edges):
    """Vertices with exactly one edge: ``{vertex: other end}`` for a list of ``(u, v)``."""
    nb: dict = {}
    for u, v in edges:
        nb.setdefault(u, []).append(v)
        nb.setdefault(v, []).append(u)
    return {u: n[0] for u, n in nb.items() if len(n) == 1}
