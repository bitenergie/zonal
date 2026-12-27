"""Rooms with several floor or ceiling heights for Rebuild Rooms (pure python, no bpy).

`steps` divides the shell of such a room in plan into parts with one floor and one ceiling height. The parts are
aligned with all other rooms like rooms of their own; `united` then joins them to one closed room again.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict

import numpy as np

from ..geom.mesh2d_core import inside_xy
from ..geom.tools_geometry import _interior_point, _seg_dist, area2d, boolean_split_2d
from .exterior_shell import _divide, _inside, _sides
from .rebuild_core import _FLAT, Room, _at, _is_level, _normal_z, _odd_loops, _oriented, _roofed, flat_pieces

_STEP = 0.3  # m: smaller differences in height are no step
_LOW = 0.5  # m: lower parts are left out
_SMALL = 1.0  # m2: smaller parts go to the part beside them
_GUESSED = 0.5  # share of the plan whose floor or ceiling may be missing in the shell
_BETTER = 0.05  # how much more of the shell the parts must have than one block
_UNKNOWN = 0.2  # share of the plan of a room under a sloped roof whose floor may be missing in the shell
_LEAST = 0.7  # share of the shell the parts must have where one block is not possible
_SMALLEST, _LARGEST = 0.75, 1.3  # of the stated volume
_DOUBLE = 0.85  # share of a part inside another room that makes it a duplicate


class _Plan:
    """The plan divided at edges into cells; `columns` has the ``(low, high)`` intervals over each cell."""

    def __init__(self, edges):
        self.pts, self.cells = _divide(edges)
        self.polys = [[self.pts[i] for i in cell] for cell in self.cells]
        self.inner = [_interior_point(p) for p in self.polys]
        self.size = [abs(area2d(p)) for p in self.polys]
        side = {e: k for k, cell in enumerate(self.cells) for e in _sides(cell)}
        self.edges = [(a, b, k, side.get((b, a), -1)) for (a, b), k in side.items()]
        self.beside = defaultdict(list)  # cell -> [(other cell, length of the common side)]
        self.around = defaultdict(list)  # the same with -1 for the outside, as (length, other cell)
        for a, b, k, other in self.edges:
            length = math.dist(self.pts[a], self.pts[b])
            self.around[k].append((length, other))
            if other >= 0 and other != k:
                self.beside[k].append((other, length))
        self.columns: list = [()] * len(self.cells)

    def outline(self, cells) -> list:
        """The loops around some of the cells."""
        edges = [((*a, 0.0), (*b, 0.0)) for k in cells for a, b in _sides(self.polys[k])]
        return _oriented(_odd_loops(edges, 1e-4), 1e-6)

    def absorb(self, small, gap: float) -> None:
        """Give connected cells with one column the column beside them if they are small or narrower than `gap`."""
        groups = {min(g): g for g in self.groups()}
        of = {k: i for i, g in groups.items() for k in g}
        size = {i: sum(self.size[k] for k in g) for i, g in groups.items()}
        minor = {i for i, g in groups.items() if self._is_minor(g, small, gap)}
        for _ in range(len(self.cells)):
            for i in sorted(minor, key=lambda i: (size[i], i)):
                border: Counter = Counter()
                for k in groups[i]:
                    for other, length in self.beside[k]:
                        if of[other] != i and self.columns[other]:
                            border[self.columns[other]] += length
                if border:
                    break
            else:
                return
            column = max(border, key=lambda c: (border[c], c))
            merged = {i} | {of[o] for k in groups[i] for o, _ in self.beside[k] if self.columns[o] == column}
            for k in groups[i]:
                self.columns[k] = column
            cells = [k for m in merged for k in groups.pop(m)]
            minor -= merged
            i = min(merged)
            groups[i], size[i] = cells, sum(self.size[k] for k in cells)
            of.update(dict.fromkeys(cells, i))
            if self._is_minor(cells, small, gap):
                minor.add(i)

    def _is_minor(self, group, small: float, gap: float) -> bool:
        """Whether a group of cells is no part of its own."""
        size, own = sum(self.size[k] for k in group), set(group)
        around = [(length, o) for k in group for length, o in self.around[k] if o not in own]
        if self.columns[group[0]] == () and any(o < 0 for _, o in around):
            return False  # outside
        return size < small or 2 * size <= gap * sum(length for length, _ in around)

    def groups(self) -> list:
        """Connected cells with the same column."""
        out, seen = [], set()
        for start in range(len(self.cells)):
            if start in seen:
                continue
            seen.add(start)
            group, todo = [], [start]
            while todo:
                k = todo.pop()
                group.append(k)
                for other, _ in self.beside[k]:
                    if other not in seen and self.columns[other] == self.columns[start]:
                        seen.add(other)
                        todo.append(other)
            out.append(group)
        return out

    def volume(self) -> float:
        """Sum over all cells."""
        return sum(size * (high - low) for size, column in zip(self.size, self.columns) for low, high in column)


# --- dividing a shell --------------------------------------------------------------------------------


def _between(hits) -> tuple | None:
    """Intervals between the floors and ceilings ``[(height, faces up)]`` over a point, None if one is missing."""
    levels: list = []
    for z, up in sorted(hits):
        if levels and z - levels[-1][0] <= _FLAT:
            levels[-1][1].append(up)
        else:
            levels.append((z, [up]))
    levels = [(z, ups[0]) for z, ups in levels if len(ups) % 2]  # two faces at one height divide the room, no more
    if not levels:
        return ()
    if levels[0][1] or not levels[-1][1]:  # the normals do not fit: every second part is inside
        zs = [z for z, _ in levels]
        return None if len(zs) % 2 else tuple(zip(zs[::2], zs[1::2]))
    out, start = [], None
    for (z, up), after in zip(levels, [*levels[1:], (0.0, False)]):
        start = z if start is None else start
        if up and not after[1]:
            out.append((start, z))
            start = None
    return tuple(out)


def _hull(hits) -> tuple | None:
    """From the lowest to the highest face over a point: shells that also have the levels inside a room."""
    zs = [z for z, _ in hits]
    if not zs:
        return ()
    return ((min(zs), max(zs)),) if max(zs) - min(zs) > _FLAT else None


def _guess(plan, known, hits) -> None:
    """Columns for the cells with a face missing: that of the longest side whose floor or ceiling is the one there."""
    todo = {k for k, column in enumerate(known) if column is None}
    while todo:
        best = None
        for k in sorted(todo):
            border: Counter = Counter()
            for other, length in plan.beside[k]:
                if other not in todo and plan.columns[other]:
                    column = plan.columns[other]
                    same = any(abs(z - h) <= _FLAT for pair in column for z in pair for h, _ in hits[k])
                    border[same, column] += length
            for (same, column), length in border.items():
                if best is None or (same, length) > best[:2]:
                    best = (same, length, k, column)
        if best is None:
            return
        plan.columns[best[2]] = best[3]
        todo.discard(best[2])


def _flatten(plan) -> None:
    """Heights that differ by less than a step become the one with the most area; low intervals go."""
    for end in (0, 1):
        share: Counter = Counter()
        for size, column in zip(plan.size, plan.columns):
            for pair in column:
                share[pair[end]] += size
        to: dict = {}
        for z in sorted(share, key=lambda z: (-share[z], z)):
            to[z] = next((v for v in dict.fromkeys(to.values()) if abs(v - z) <= _STEP), z)
        plan.columns = [
            tuple((to[p[0]], p[1]) if not end else (p[0], to[p[1]]) for p in column) for column in plan.columns
        ]
    plan.columns = [tuple(p for p in column if p[1] - p[0] >= _LOW) for column in plan.columns]


def _samples(faces):
    """``(points, normals, areas)``: points spread over the shell faces, each with its share of the area."""
    points, normals, areas = [], [], []
    for face in faces:
        f = np.asarray(face, dtype=np.float64)
        normal = np.cross(f - f[0], np.roll(f, -1, axis=0) - f[0]).sum(axis=0)
        size = np.linalg.norm(normal) / 2
        if size < 0.01:
            continue
        normal /= 2 * size
        # plane coordinates: along the longest side, and across it
        u = max((np.roll(f, -1, axis=0) - f), key=lambda d: float(d @ d))
        u = u / np.linalg.norm(u)
        v = np.cross(normal, u)
        flat = np.column_stack([(f - f[0]) @ u, (f - f[0]) @ v])
        low, high = flat.min(axis=0), flat.max(axis=0)
        n = np.clip(np.ceil((high - low) / 0.75), 1, 40).astype(int)
        grid = np.stack(np.meshgrid(*((np.arange(k) + 0.5) / k for k in n)), axis=-1).reshape(-1, 2)
        grid = low + grid * (high - low)
        grid = grid[_inside(grid, flat)]
        if len(grid):
            points.append(f[0] + grid[:, :1] * u + grid[:, 1:] * v)
            normals.append(np.repeat(normal[None], len(grid), axis=0))
            areas.append(np.full(len(grid), size / len(grid)))
    if not points:
        return np.zeros((0, 3)), np.zeros((0, 3)), np.zeros(0)
    return np.concatenate(points), np.concatenate(normals), np.concatenate(areas)


def _likeness(parts, samples, reach: float = 0.1) -> float:
    """Share of the shell that is a surface of the parts: inside on one side, outside on the other."""
    points, normals, areas = samples
    inside = []
    for side in (reach, -reach):
        q = points + side * normals
        solid = np.zeros(len(q), dtype=bool)
        for loops, low, high in parts:
            here = (q[:, 2] > low) & (q[:, 2] < high)
            over = np.zeros(int(here.sum()), dtype=bool)
            for loop in loops:
                over ^= _inside(q[here, :2], loop)
            solid[here] |= over
        inside.append(solid)
    return float(areas[inside[0] != inside[1]].sum() / (areas.sum() or 1.0))


def steps(faces, block, volume: float = 0.0, gap: float = 0.45, better: float = _BETTER) -> list:
    """``[(outline loops, floor height, ceiling height)]`` of a room with steps, empty if one block is as good.

    Args:
        faces: The room shell; only shells of level and vertical faces are divided.
        block: The room as one block in the same form, None if that is not possible.
        volume: Stated volume (0 = unknown), a rough check: Revit states it without slabs and walls.
        gap: Narrower parts go to the part beside them.
        better: How much more of the shell the parts must have than the block.
    """
    level = [f for f in faces if _is_level(f)]
    if len({round(f[0][2], 1) for f in level}) < 3:
        return []
    plates = [([(p[0], p[1]) for p in f], f[0][2], _normal_z(f) > 0) for f in level]
    plates = [p for p in plates if abs(area2d(p[0])) > 0.01]
    boxes = [(*map(min, zip(*p)), *map(max, zip(*p))) for p, *_ in plates]
    samples = _samples(faces)
    best = (_likeness([block], samples) + better if block else _LEAST, [])
    if best[0] >= 1.0:
        return []
    plan = _Plan([e for p, *_ in plates for e in _sides(p)])
    hits = []
    for x, y in plan.inner:
        near = [q for q, b in zip(plates, boxes) if b[0] <= x <= b[2] and b[1] <= y <= b[3]]
        hits.append([(z, up) for p, z, up in near if inside_xy((x, y), p)])
    covered = sum(size for size, h in zip(plan.size, hits) if h)
    for read in (_between, _hull):
        known = [read(h) for h in hits]
        if sum(size for size, column in zip(plan.size, known) if column is None) > _GUESSED * covered:
            continue
        plan.columns = [column or () for column in known]
        _guess(plan, known, hits)
        _flatten(plan)
        plan.absorb(_SMALL, gap)
        if volume and not _SMALLEST * volume <= plan.volume() <= _LARGEST * volume:
            continue
        found = []
        for column in sorted({pair for c in plan.columns for pair in c}):
            cells = [k for k, c in enumerate(plan.columns) if column in c]
            found += [(loops, *column) for loops in _separate(plan.outline(cells)) if area2d(loops[0]) >= _SMALL]
        if len(found) > 1 and (like := _likeness(found, samples)) > best[0]:
            best = (like, found)
    return best[1]


def raised_floors(faces, z0: float) -> set:
    """Heights of level faces above the lowest floor that face down, if the normals of the shell can be trusted."""
    level = [(f[0][2], _normal_z(f)) for f in faces if _is_level(f)]
    if any(n > 0 for z, n in level if z - z0 <= _FLAT) or any(_normal_z(f) < -0.2 for f in faces if not _is_level(f)):
        return set()
    return {z for z, n in level if n < 0 and z - z0 > _STEP}


def floor_steps(faces, block, roofs, volume: float = 0.0, gap: float = 0.45) -> list:
    """``[(outline loops, floor height)]`` of a room under a sloped roof, one entry for each height of its floor.

    Args:
        faces: The room shell.
        block: ``(outline loops, z0, z1)``: the room with its floor at the lowest point.
        roofs: See `Room.roofs`, without the `raised_floors`.
        volume: Stated volume (0 = unknown): the parts must come closer to it than the block.
        gap: Narrower parts go to the part beside them.

    Returns:
        An empty list if the floor lies at the height of the block, or is not known well enough.
    """
    loops, z0, _ = block
    plates = [([(p[0], p[1]) for p in f], f[0][2]) for f in faces if _is_level(f)]
    plates = [p for p in plates if abs(area2d(p[0])) > 0.01]
    if max((z for _, z in plates), default=z0) - z0 <= _STEP:
        return []
    sure = raised_floors(faces, z0)
    plan = _Plan([e for p, _ in plates for e in _sides(p)] + [e for lp in loops for e in _sides(lp)])
    tops, known, hits = [], [], []
    for point in plan.inner:
        inside = sum(inside_xy(point, lp) for lp in loops) % 2
        here = [z for p, z in plates if inside_xy(point, p)] if inside else []
        over = [_at(plane, point) for p, plane in roofs if inside_xy(point, p)] if inside else []
        tops.append(max(over, default=None))
        hits.append([(z, False) for z in here])
        floor = min(here, default=None)
        fits = floor is not None and (max(over) - floor >= _LOW if over else floor in sure)  # a roof can have gaps
        known.append(((floor, math.inf),) if fits else None if inside else ())
    inner = sum(size for size, column in zip(plan.size, known) if column != ())
    if sum(size for size, column in zip(plan.size, known) if column is None) > _UNKNOWN * inner:
        return []
    plan.columns = [column or () for column in known]
    _guess(plan, known, hits)
    _flatten(plan)
    plan.absorb(_SMALL, gap)
    heights = sorted({column[0][0] for column in plan.columns if column})
    if not heights or heights == [z0]:
        return []
    if volume:
        cells = [(s, t, c[0][0]) for s, t, c in zip(plan.size, tops, plan.columns) if c and t is not None]
        parts, whole = (
            sum(s * max(t - z, 0.0) for s, t, z in ((s, t, f(z)) for s, t, z in cells)) for f in (float, lambda _: z0)
        )
        if abs(parts - volume) > abs(whole - volume):
            return []
    return [
        (own, z)
        for z in heights
        for own in _separate(plan.outline([k for k, c in enumerate(plan.columns) if c and c[0][0] == z]))
        if area2d(own[0]) >= _SMALL
    ]


def overlap(parts, others, tol: float = 1e-3) -> float:
    """Plan area ``[(outline loops, z0, z1)]`` have in common with other rooms, over a height of at least `_LOW`."""

    def box(loops):
        xs, ys = zip(*loops[0])
        return min(xs), min(ys), max(xs), max(ys)

    total, boxes = 0.0, [(o, box(o.loops)) for o in others]
    for loops, z0, z1 in parts:
        x0, y0, x1, y1 = box(loops)
        for o, (a0, b0, a1, b1) in boxes:
            if min(z1, o.z1) - max(z0, o.z0) >= _LOW and x0 < a1 and a0 < x1 and y0 < b1 and b0 < y1:
                total += _shared_area(loops, o.loops, tol)
    return total


def _separate(loops) -> list:
    """One list of loops per outer loop, with its holes."""
    outers = sorted((lp for lp in loops if area2d(lp) > 0), key=area2d)
    out = [[lp] for lp in outers]
    for hole in (lp for lp in loops if area2d(lp) < 0):
        point = _interior_point(hole)
        for own in out:
            if area2d(own[0]) > -area2d(hole) and inside_xy(point, own[0]):
                own.append(hole)
                break
    return out


def _shared_area(a, b, tol: float) -> float:
    """Area two outlines (loops, holes clockwise) have in common."""
    total = 0.0
    for p in a:
        for q in b:
            sizes = area2d(p), area2d(q)
            found = boolean_split_2d(p if sizes[0] > 0 else p[::-1], q if sizes[1] > 0 else q[::-1], tol)
            if found:
                total += math.copysign(sum(abs(area2d(x)) for x in found[0]), sizes[0] * sizes[1])
    return total


def drop_doubles(stepped, rooms, tol: float = 1e-3) -> tuple:
    """``(rooms left, {room: [(other room, area)]})`` without the parts that lie inside another room.

    Some files count the air space of a high room twice: also as a part of the gallery beside it. `stepped` (name ->
    parts) loses these parts too; a room always keeps one.
    """
    dropped: dict = {}
    for name, parts in stepped.items():
        for part in [p for p in parts if not p.roofs]:
            height = part.z1 - part.z0
            size = sum(area2d(lp) for lp in part.loops)
            for other in rooms:
                common = min(part.z1, other.z1) - max(part.z0, other.z0)
                if other.name == name or other.roofs or common < _DOUBLE * height or len(parts) < 2:
                    continue
                if _shared_area(part.loops, other.loops, tol) * common >= _DOUBLE * size * height:
                    parts.remove(part)
                    rooms = [r for r in rooms if r is not part]
                    dropped.setdefault(name, []).append((other.name, size))
                    break
    return rooms, dropped


# --- joining the parts -------------------------------------------------------------------------------


def _joined(intervals) -> tuple:
    """Intervals in order, those that touch or overlap as one."""
    out: list = []
    for low, high in sorted(intervals):
        if out and low - out[-1][1] <= _FLAT:
            out[-1] = (out[-1][0], max(high, out[-1][1]))
        else:
            out.append((low, high))
    return tuple(out)


def _minus(column, other) -> list:
    """The parts of the intervals of a column that another column does not have."""
    out = []
    for low, high in column:
        z = low
        for a, b in other:
            if b <= z or a >= high:
                continue
            if a - z > 1e-6:
                out.append((z, a))
            z = max(z, b)
        if high - z > 1e-6:
            out.append((z, high))
    return out


def united(parts, tol: float = 1e-3) -> tuple:
    """``(outline loops, faces)`` of the room made of aligned parts; faces as in `Room.faces`, normals out."""
    plan = _Plan([e for part in parts for lp in part.loops for e in _sides(lp)])
    for k, point in enumerate(plan.inner):
        over = [p for p in parts if sum(inside_xy(point, lp) for lp in p.loops) % 2]
        plan.columns[k] = _joined([(p.z0, p.z1) for p in over])
    plan.absorb(0.05, 0.03)  # slivers between parts whose outlines were simplified differently
    outline = plan.outline([k for k, column in enumerate(plan.columns) if column])
    if parts[0].roofs:
        heights = sorted({column[0][0] for column in plan.columns if column})
        cells = {z: [k for k, c in enumerate(plan.columns) if c and c[0][0] == z] for z in heights}
        low = min(parts, key=lambda p: p.z0)
        room = Room(low.name, outline, low.z0, low.z1, roofs=low.roofs)
        room.floors = [(plan.outline(ks), z) for z, ks in cells.items()]
        return outline, _roofed(room, tol)
    faces = []
    for end, kind in ((0, "floor"), (1, "ceiling")):
        for z in sorted({pair[end] for column in plan.columns for pair in column}):
            cells = [k for k, column in enumerate(plan.columns) if any(pair[end] == z for pair in column)]
            for piece in flat_pieces(plan.outline(cells), tol):
                faces.append((kind, [(*p, z) for p in (piece if end else reversed(piece))]))
    corners = {p for part in parts for lp in part.loops for p in lp}
    walls = defaultdict(list)
    for a, b, k, other in plan.edges:
        for pair in _minus(plan.columns[k], plan.columns[other] if other >= 0 else ()):
            walls[pair].append((plan.pts[a], plan.pts[b]))
    for (low, high), edges in walls.items():
        for a, b in _straight(edges, corners, tol):
            faces.append(("wall", [(*a, low), (*b, low), (*b, high), (*a, high)]))
    return outline, faces


def _straight(edges, corners, tol: float) -> list:
    """Directed edges, joined where they go on straight; not at the corners, where other walls meet them."""
    ends = Counter(p for e in edges for p in e)
    after = {a: b for a, b in edges}
    before = {b: a for a, b in edges}

    def goes_on(p) -> bool:
        """Whether the edges before and after a point are one."""
        return (
            ends[p] == 2
            and p in after
            and p in before
            and p not in corners
            and _seg_dist(p, before[p], after[p]) <= tol
        )

    out = []
    for a, b in edges:
        if goes_on(a):
            continue
        for _ in range(len(edges)):
            if not goes_on(b):
                break
            b = after[b]
        out.append((a, b))
    return out


def floor_area(faces) -> float:
    """Area of the floors of a room."""
    return sum(abs(area2d([(p[0], p[1]) for p in f])) for kind, f in faces if kind == "floor")
