"""Outlines of rooms in plan: uniting, cleaning and dividing them (pure python and numpy, no bpy).

An outline is a list of loops of ``(x, y)``, the outer one first and counter-clockwise, holes clockwise.
"""

from __future__ import annotations

import itertools
import math
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict

import numpy as np

from ..geom import cleanup_core as cc
from ..geom.geometry import loop_sides
from ..geom.mesh2d_core import (
    _components,
    _VertexIndex,
    faces_from_graph,
    faces_from_segments,
    flat_segments,
    inside_xy,
    node_segments,
    ray_hit,
    split_pinched,
    split_points,
)
from ..geom.tools_geometry import _interior_point, _seg_dist, area2d
from .limits import MIN_AREA, ON, THIN


def area_of(loops) -> float:
    """Floor area of an outline (holes are clockwise, so they subtract)."""
    return sum(area2d(lp) for lp in loops)


def simplify_loop(loop, tol: float) -> list:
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


def straighten(loop, tol: float = 0.15) -> list:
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


def odd_loops(segments, tol: float) -> list:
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


def oriented(loops, smallest: float = MIN_AREA) -> list:
    """Outer loops counter-clockwise, holes clockwise, biggest first (holes told apart by nesting depth)."""
    loops = sorted((lp for lp in loops if abs(area2d(lp)) >= smallest), key=lambda lp: -abs(area2d(lp)))
    out = []
    for i, lp in enumerate(loops):
        point = _interior_point(lp)
        hole = sum(inside_xy(point, other) for other in loops[:i]) % 2
        out.append(lp[::-1] if (area2d(lp) < 0) != bool(hole) else lp)
    return out


def union_outline(faces, tol: float) -> list:
    """Outline of the area covered by the faces seen from above (they may overlap)."""
    plans = [[(p[0], p[1]) for p in f] for f in faces]
    plans = [p for p in plans if abs(area2d(p)) > 0.01]
    segments = flat_segments(plans)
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
            edges += flat_segments([poly])
    return oriented(odd_loops(edges, tol))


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
        for a, b in loop_sides(loop):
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


def clean_loops(loops, tol: float, hole_area: float, segment: float) -> list:
    """Small holes, short segments and self-intersections of one outline."""

    def cleaned(loop):
        """The outline without short segments and with only its largest part."""
        if loop and segment:
            loop = simplify_loop(cc.remove_short(loop, segment, tol)[0], tol)
        return simplify_loop(cc.largest_part(loop, tol), tol) if loop else loop

    out = []
    for i, loop in enumerate(loops):
        if i and abs(area2d(loop)) < hole_area:
            continue
        whole = simplify_loop(loop, tol)
        size, loop = abs(area2d(whole)) if whole else 0.0, cleaned(whole)
        away = abs(abs(area2d(loop)) - size) if loop else size
        short = sum(math.dist(a, b) < segment for a, b in loop_sides(whole))
        if away > 0.05 * size and len(whole) > 12 and short > len(whole) / 2:
            # a round wall drawn as small steps: without the steps little is left of it, so make it smooth first
            smooth = cleaned(straighten(whole, 0.75 * segment))
            if smooth and abs(abs(area2d(smooth)) - size) < away:
                loop = smooth
        if loop and abs(area2d(loop)) >= MIN_AREA:
            out.append(loop)
        elif not i:
            return []
    return oriented(out)


def unfold(loops, tol: float) -> list:
    """Outline without walls lying on each other: a narrow niche or bridge has closed, or two parts have met."""
    kept = [lp for lp in loops if area2d(lp) < 0 or not _on_floor(lp, loops)]
    edges = flat_segments(kept)
    found = oriented(odd_loops(edges, max(tol, ON)))
    if not found or (len(kept) == len(loops) and _perimeter(loops) - _perimeter(found) <= 0.05):
        return loops
    return [lp for lp in (simplify_loop(m, max(tol, THIN)) for m in found) if lp] or loops


def _on_floor(loop, loops) -> bool:
    """Whether a loop lies on the floor of larger ones, not in one of their holes."""
    point, size = _interior_point(loop), abs(area2d(loop))
    around = [o for o in loops if o is not loop and abs(area2d(o)) > size and inside_xy(point, o)]
    return sum(1 if area2d(o) > 0 else -1 for o in around) > 0


def _perimeter(loops) -> float:
    return sum(math.dist(a, b) for lp in loops for a, b in loop_sides(lp))


def node_loops(rooms, tol: float):
    """Insert into every outline the corners of all other outlines that lie on it, so walls split alike."""
    index = _VertexIndex(tol)
    for room in rooms:
        room.loops = [[index.pts[index.get(p)] for p in loop] for loop in room.loops]
    xs = sorted(index.pts)
    keys = [p[0] for p in xs]

    for room in rooms:
        loops = []
        for loop in room.loops:
            out = []
            for a, b in loop_sides(loop):
                out.append(a)
                near = xs[bisect_left(keys, min(a[0], b[0]) - tol) : bisect_right(keys, max(a[0], b[0]) + tol)]
                on = [p for p in near if _seg_dist(p, a, b) <= tol and math.dist(p, a) > tol and math.dist(p, b) > tol]
                out += sorted(on, key=lambda p: math.dist(a, p))
            loops.append(out)
        room.loops = loops


def divide_plan(edges):
    """``(points, cells)`` of the plan divided at the edges; every enclosed part is a cell without holes."""
    segments = [((*a, 0.0), (*b, 0.0)) for a, b in dict.fromkeys(edges) if a != b]
    verts, links = node_segments(segments, THIN)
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
            verts, links = node_segments(segs + bridges, THIN)
            pts = [(p[0], p[1]) for p in verts]
            links = {(min(u, v), max(u, v)) for u, v, *_ in links if u != v}
    cells, _ = faces_from_graph(pts, links)
    return pts, cells


def points_inside(points, polygon):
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
