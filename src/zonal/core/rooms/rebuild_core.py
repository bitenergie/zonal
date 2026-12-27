"""Rebuild rooms with vertical walls that coincide (pure python, no bpy): prisms, or walls under the roof faces.

A room is described by its floor outline and two heights. The outlines of all rooms are aligned together: walls
closer than the gap distance end up on one line, so that neighbouring rooms share their walls and corners.
Faces are lists of ``(x, y, z)``; an outline is a list of loops of ``(x, y)``, the outer one first and
counter-clockwise, holes clockwise.
"""

from __future__ import annotations

import itertools
import math
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass, field

import numpy as np

from ..geom import cleanup_core as cc
from ..geom.mesh2d_core import (
    _components,
    _VertexIndex,
    faces_from_segments,
    inside_xy,
    node_segments,
    ray_hit,
    split_pinched,
    split_points,
)
from ..geom.tools_geometry import _interior_point, _seg_dist, area2d
from .empty_areas import Filling, fill_empty_areas
from .wall_align import _WALL, _is_sliver, _simplify, align, area_of, snap_walls, stitch

_NS = "{http://www.gbxml.org/schema}"
_UNITS = {"Meters": 1.0, "Feet": 0.3048, "Inches": 0.0254, "Centimeters": 0.01, "Millimeters": 0.001}
_FLAT = 0.02  # m: vertices closer in height are on one level
_MIN_AREA = 0.1  # m2: smaller outlines are dropped
_THIN = 0.012  # m: OpenStudio refuses thinner surfaces, so smaller jogs of an outline are removed


@dataclass
class Room:
    """Outline loops, floor height and top height. `area` is the floor area of the source.

    A room under a sloped roof has `roofs` = ``[(plan polygon, (a, b, c))]`` with the roof planes z = a x + b y + c;
    any other room is a prism, or made of `parts` with different heights (rooms of the same name, see `stepped_rooms`).
    """

    name: str
    loops: list
    z0: float
    z1: float
    area: float = 0.0
    roofs: list = field(default_factory=list)
    faces: list = field(default_factory=list)  # ("floor" | "ceiling" | "wall", polygon), set by `rebuild`
    parts: list = field(default_factory=list)
    floors: list = field(default_factory=list)  # [(outline loops, height)] if a room with `roofs` has several
    dropped: list = field(default_factory=list)  # [(other room, area)] of parts left out: they were inside that room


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


def find_move(pairs, tol: float):
    """How a model was moved since its import: ``(3x3 rotation, shift)`` or None if the points do not tell.

    `pairs` are ``(point then, point now)``; edited surfaces are outvoted as long as most of them moved together.
    """
    if not pairs:
        return None
    then, now = (np.asarray([p[i] for p in pairs], dtype=np.float64) for i in (0, 1))
    shift = np.median(now - then, axis=0)
    if np.mean(np.linalg.norm(now - then - shift, axis=1) <= tol) >= 0.5:
        return np.eye(3), shift
    if len(pairs) < 4:
        return None
    use = np.ones(len(pairs), dtype=bool)
    for _ in range(3):  # rigid fit, again without the points that fit badly
        a, b = then[use].mean(axis=0), now[use].mean(axis=0)
        u, _, vt = np.linalg.svd((then[use] - a).T @ (now[use] - b))
        turn = vt.T @ np.diag([1.0, 1.0, np.sign(np.linalg.det(vt.T @ u.T))]) @ u.T
        away = np.linalg.norm((then - a) @ turn.T + b - now, axis=1)
        if np.mean(away <= tol) >= 0.8:
            return turn, b - turn @ a
        use = away <= np.median(away)
    return None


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

    # between leaning walls floor and ceiling differ: the floor counts, also if it is a little above the lowest point
    if any(0.02 < abs(_normal_z(f)) < _WALL for f in faces):
        floor = _union([f for f in level if f[0][2] - z0 <= 0.3 and _normal_z(f) < 0], max(tol, 0.005))
        if area >= 0.5 and abs(area_of(floor) - area) <= 0.02 * area and fits(floor, z1 - z0):
            return floor, z0, z1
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


def _clean_loops(loops, tol: float, hole_area: float, segment: float) -> list:
    """Small holes, short segments and self-intersections of one outline."""

    def cleaned(loop):
        """The outline without short segments and with only its largest part."""
        if loop and segment:
            loop = _simplify(cc.remove_short(loop, segment, tol)[0], tol)
        return _simplify(cc.largest_part(loop, tol), tol) if loop else loop

    out = []
    for i, loop in enumerate(loops):
        if i and abs(area2d(loop)) < hole_area:
            continue
        whole = _simplify(loop, tol)
        size, loop = abs(area2d(whole)) if whole else 0.0, cleaned(whole)
        away = abs(abs(area2d(loop)) - size) if loop else size
        short = sum(math.dist(a, b) < segment for a, b in zip(whole, whole[1:] + whole[:1]))
        if away > 0.05 * size and len(whole) > 12 and short > len(whole) / 2:
            # a round wall drawn as small steps: without the steps little is left of it, so make it smooth first
            smooth = cleaned(_straighten(whole, 0.75 * segment))
            if smooth and abs(abs(area2d(smooth)) - size) < away:
                loop = smooth
        if loop and abs(area2d(loop)) >= _MIN_AREA:
            out.append(loop)
        elif not i:
            return []
    return _oriented(out)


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


def _links(segments, tol: float) -> list:
    """Segments from loops that touch no other one to the nearest line around them.

    `faces_from_segments` skips a cell with such an island in it: the strip around the old roof, once a room has grown
    on all sides, or a roof around a courtyard.
    """
    verts, edges = node_segments(segments, tol)
    group = _components({(u, v) for u, v, _ in edges})
    members: dict = {}
    for v, g in group.items():
        members.setdefault(g, []).append(verts[v][:2])
    largest = max(members, key=lambda g: math.prod(max(c) - min(c) for c in zip(*members[g])))
    lines = [(group[u], verts[u][:2], verts[v][:2]) for u, v, _ in edges]
    out = []
    for g, points in members.items():
        if g == largest:
            continue
        for p in points:
            a, b = min(((a, b) for own, a, b in lines if own != g), key=lambda e: _seg_dist(p, *e))
            dx, dy = b[0] - a[0], b[1] - a[1]
            t = min(max(((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy), 0.0), 1.0)
            out.append(((*p, 0.0), (a[0] + t * dx, a[1] + t * dy, 0.0)))
    return out


def _strip_cuts(room, strips) -> list:
    """Cuts from the roof corners through the strips between the old roofs and the outline.

    A strip can run along several roofs; cut at their corners, each part goes on with its own one.
    """
    touched = {(round(x, 2), round(y, 2)) for poly in strips for x, y in poly}
    sides = [(a, b) for lp in room.loops for a, b in zip(lp, lp[1:] + lp[:1])]
    out = []
    for p in sorted({p for roof, _ in room.roofs for p in roof if (round(p[0], 2), round(p[1], 2)) in touched}):
        a, b = min(sides, key=lambda e: _seg_dist(p, *e))
        dx, dy = b[0] - a[0], b[1] - a[1]
        t = min(max(((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy), 0.0), 1.0)
        out.append(((p[0], p[1], 0.0), (a[0] + t * dx, a[1] + t * dy, 0.0)))
    return out


def _cells(room, tol: float) -> list:
    """``[(plan polygon, roof plane, floor height)]``: the floor divided at the roof edges and its steps."""
    segments = [((*a, 0.0), (*b, 0.0)) for lp in room.loops for a, b in zip(lp, lp[1:] + lp[:1])]
    segments += [((*a, 0.0), (*b, 0.0)) for poly, _ in room.roofs for a, b in zip(poly, poly[1:] + poly[:1])]
    segments += [((*a, 0.0), (*b, 0.0)) for lps, _ in room.floors for lp in lps for a, b in zip(lp, lp[1:] + lp[:1])]
    verts, cells, skipped = faces_from_segments(segments, max(tol, 0.005))
    for _ in range(3):  # islands can be nested
        if not skipped or not (links := _links(segments, max(tol, 0.005))):
            break
        segments += links
        verts, cells, skipped = faces_from_segments(segments, max(tol, 0.005))
    if len({plane for _, plane in room.roofs}) > 1:
        strips = [[verts[i][:2] for i in cell] for cell in cells]
        strips = [q for q in strips if not any(inside_xy(_interior_point(q), roof) for roof, _ in room.roofs)]
        if strips:
            segments += _strip_cuts(room, strips)
            verts, cells, skipped = faces_from_segments(segments, max(tol, 0.005))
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
        out.append((poly, same or plane, _floor_at(room, point)))
    return out


def _floor_at(room, point) -> float:
    """Height of the floor at a plan point."""
    if not room.floors:
        return room.z0
    for loops, z in room.floors:
        if sum(inside_xy(point, lp) for lp in loops) % 2:
            return z
    return min(
        room.floors, key=lambda f: min(_seg_dist(point, a, b) for lp in f[0] for a, b in zip(lp, lp[1:] + lp[:1]))
    )[1]


def _roofed(room, tol: float) -> list:
    """Floor, ceilings and walls of a room under sloped roofs, all normals pointing out."""
    cells = _cells(room, tol)
    at: dict = {}  # plan point -> the heights the planes give there
    for poly, plane, z0 in cells:
        for p in poly:
            here = at.setdefault(p, {})
            here[plane] = max(z0, _at(plane, p), here.get(plane, z0))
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
    faces = []
    for z in sorted({z for *_, z in cells}):
        for piece in flat_pieces(merged([q for q, _, own in cells if own == z]), tol):
            faces.append(("floor", [point(p, z) for p in reversed(piece)]))
    for plane in sorted({pl for _, pl, _ in cells}):
        for piece in flat_pieces(merged([q for q, pl, _ in cells if pl == plane]), tol):
            faces.append(("ceiling", [point(p, _height(at, p, plane)) for p in piece]))
    regions = {
        key: merged([q for q, *own in cells if tuple(own) == key]) for key in sorted({(p, z) for _, p, z in cells})
    }
    owner = {(a, b): key for key, loops in regions.items() for lp in loops for a, b in zip(lp, lp[1:] + lp[:1])}
    for (plane, z), loops in regions.items():
        for loop in loops:
            for a, b in _runs(loop, owner, corners, tol):
                other, beyond = owner.get((b, a)) or _facing(owner, a, b, tol) or (None, z)
                if beyond > z:  # a step up: the wall below the higher floor
                    faces.append(("wall", [point(a, z), point(b, z), point(b, beyond), point(a, beyond)]))
                faces += _wall(at, a, b, plane, other, max(z, beyond), tol)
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


def _is_closed(faces, tol: float = 0.01) -> bool:
    """Whether every edge of the faces meets another one (edges may be split differently on the two sides)."""
    corners = np.asarray([p for _, face in faces for p in face], dtype=np.float64)
    if not len(corners):
        return True
    index = np.full(len(corners), -1)  # corner -> the first one at the same place
    for k in range(len(corners)):
        if index[k] < 0:
            index[(index < 0) & (((corners - corners[k]) ** 2).sum(axis=1) <= tol * tol)] = k
    own = np.unique(index)
    points = corners[own]
    ids = np.searchsorted(own, index).tolist()
    uses: Counter = Counter()
    start = 0
    for _, face in faces:
        ring = ids[start : start + len(face)]
        start += len(face)
        for a, b in zip(ring, ring[1:] + ring[:1]):
            if a == b:
                continue
            u = points[b] - points[a]
            away = points - points[a]
            t = away @ u / (u @ u)
            on = (t > 0) & (t < 1) & (((away - t[:, None] * u) ** 2).sum(axis=1) <= tol * tol)
            on[[a, b]] = False
            between = np.nonzero(on)[0]
            chain = [a, *between[np.argsort(t[between])].tolist(), b]
            for x, y in itertools.pairwise(chain):
                uses[min(x, y), max(x, y)] += 1
    return sum(math.dist(points[a], points[b]) for (a, b), n in uses.items() if n % 2) <= 0.05


def _is_boxy(faces) -> bool:
    """Whether all faces are level or vertical."""
    return all(_is_level(f) or abs(_normal_z(f)) < _WALL for f in faces)


def _levels(values, tol: float) -> list:
    """Cluster heights: the lowest of every group closer than `tol`."""
    out: list = []
    for v in sorted(values):
        if not out or v - out[-1] > tol:
            out.append(v)
    return out


def _unfold(loops, tol: float) -> list:
    """Outline without walls lying on each other: a narrow niche or bridge has closed, or two parts have met."""
    kept = [lp for lp in loops if area2d(lp) < 0 or not _on_floor(lp, loops)]
    edges = [((*a, 0.0), (*b, 0.0)) for lp in kept for a, b in zip(lp, lp[1:] + lp[:1])]
    found = _oriented(_odd_loops(edges, max(tol, 0.005)))
    if not found or (len(kept) == len(loops) and _perimeter(loops) - _perimeter(found) <= 0.05):
        return loops
    return [lp for lp in (_simplify(m, max(tol, _THIN)) for m in found) if lp] or loops


def _on_floor(loop, loops) -> bool:
    """Whether a loop lies on the floor of larger ones, not in one of their holes."""
    point, size = _interior_point(loop), abs(area2d(loop))
    around = [o for o in loops if o is not loop and abs(area2d(o)) > size and inside_xy(point, o)]
    return sum(1 if area2d(o) > 0 else -1 for o in around) > 0


def _perimeter(loops) -> float:
    return sum(math.dist(a, b) for lp in loops for a, b in zip(lp, lp[1:] + lp[:1]))


def _join_ceilings(rooms, levels) -> None:
    """Give ceilings closer than `_FLAT` one height, the most common one or that of a storey.

    Otherwise matching cuts strips of a few millimetres off the walls, which EnergyPlus calls degenerate.
    """
    count = Counter(r.z1 for r in rooms if not r.roofs)
    count.update(c for r in rooms for _, (a, b, c) in r.roofs if not a and not b)
    joined: dict = {}
    for z in sorted(count, key=lambda v: (v not in levels, -count[v], v)):
        joined[z] = next((v for v in joined.values() if abs(v - z) <= _FLAT), z)
    for r in rooms:
        if not r.roofs:
            r.z1 = joined[r.z1]
        r.roofs = [(p, (a, b, c if a or b else joined[c])) for p, (a, b, c) in r.roofs]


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
    filling: Filling | None = None,
    blocks: frozenset = frozenset(),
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
        filling: Also make rooms for the enclosed areas of a storey without one; takes the results.
        blocks: Rooms with one floor and one ceiling height, even if their shell has steps.
    """
    from .stepped_rooms import _BETTER, drop_doubles, floor_steps, overlap, raised_floors, steps, united

    rooms, skipped, stepped = [], {}, {}

    def divided(name, better: float = _BETTER) -> list:
        """The parts of a room with steps and level ceilings."""
        return [
            Room(name, loops, z0, z1, area_of(outline))
            for outline, z0, z1 in steps(shells[name], block, (volumes or {}).get(name, 0.0), gap, better)
            if (loops := _clean_loops(outline, tol, hole_area, segment))
        ]

    for name, faces in shells.items():
        found = footprint(faces, tol, (areas or {}).get(name, 0.0), (volumes or {}).get(name, 0.0))
        block = None if isinstance(found, str) else found[:3]
        if name not in blocks and (block is None or not found[3]) and _is_boxy(faces):
            parts = divided(name)
            if len(parts) > 1:
                stepped[name] = parts
                rooms += parts
                continue
        if isinstance(found, str):
            skipped[name] = found
            continue
        loops, z0, z1, roofs = found
        if roofs and name not in blocks:
            raised = raised_floors(faces, z0)
            above = [
                (poly, plane)
                for poly, plane in roofs
                if not any(all(abs(_at(plane, p) - z) <= _FLAT for p in poly) for z in raised)
            ]
            parts = [
                Room(name, own, z, z1, area_of(outline), list(above))
                for outline, z in floor_steps(faces, block, above, (volumes or {}).get(name, 0.0), gap)
                if (own := _clean_loops(outline, tol, hole_area, segment))
            ]
            if len(parts) > 1:
                stepped[name] = parts
                rooms += parts
                continue
            z0, roofs = (parts[0].z0, above) if parts else (z0, roofs)
        area = area_of(loops)
        loops = _clean_loops(loops, tol, hole_area, segment)
        if loops:
            rooms.append(Room(name, loops, z0, z1, area, roofs))
        else:
            skipped[name] = "outline too small"
    for room in [r for r in rooms if r.name not in stepped and r.name not in blocks and not r.roofs]:
        # steps that are not certain count if the room would run into another one without them
        block, others = (room.loops, room.z0, room.z1), [r for r in rooms if r is not room and not r.roofs]
        if len({round(f[0][2], 1) for f in shells[room.name] if _is_level(f)}) < 3:
            continue
        if (common := overlap([block], others, tol)) <= 1.0:
            continue
        parts = divided(room.name, 0.0)
        if len(parts) > 1 and overlap([(p.loops, p.z0, p.z1) for p in parts], others, tol) <= 0.5 * common:
            stepped[room.name] = parts
            rooms = [r for r in rooms if r is not room] + parts
    rooms, dropped = drop_doubles(stepped, rooms, tol)
    lowest = [min(p.z0 for p in parts) for parts in stepped.values()]
    levels = _levels([r.z0 for r in rooms if r.name not in stepped] + lowest, 0.3)
    for z in sorted({p.z0 for parts in stepped.values() for p in parts}):  # steps do not move the storeys
        if all(abs(z - v) > 0.3 for v in levels):
            levels.append(z)
    for room in rooms:
        if room.name in stepped:
            room.z0 = min(levels, key=lambda v: abs(v - room.z0))
        else:
            room.z0 = max(v for v in levels if v <= room.z0 + tol)
        above = [v for v in levels if v > room.z0 and abs(v - room.z1) <= gap]
        if above and not room.roofs:  # close the slab gap under the next storey
            room.z1 = min(above, key=lambda v: abs(v - room.z1))
    for room in rooms:
        for i, (poly, (a, b, c)) in enumerate(room.roofs):
            above = [v for v in levels if v > room.z0 and abs(v - c) <= gap]
            if not a and not b and above:
                room.roofs[i] = (poly, (0.0, 0.0, min(above, key=lambda v: abs(v - c))))
    _join_ceilings(rooms, levels)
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
    left = {r.name for r in rooms if r.loops}
    skipped.update((r.name, "collapsed while aligning") for r in rooms if r.name not in left)
    rooms = [r for r in rooms if r.loops]
    stitch(rooms, gap + 0.05, keep)
    for room in rooms:
        room.loops = _unfold(room.loops, tol)
    if filling is not None:
        others = filling.others
        filling.others = {**others, **{n: shells[n] for n in skipped}}
        fill_empty_areas(rooms, filling, gap, hole_area)
        filling.others = others
    plain = {id(r): r.loops for r in rooms}
    _node_loops(rooms, max(tol, _THIN))
    for name, planned in stepped.items():
        parts = [r for r in rooms if r.name == name]
        if not parts:
            continue
        loops, faces = united(parts, tol)
        if not loops or not _is_closed(faces):
            return rebuild(shells, gap, hole_area, segment, tol, areas, volumes, walls, keep, filling, blocks | {name})
        size = sum(p.area for p in planned)
        room = Room(name, loops, min(p.z0 for p in parts), max(p.z1 for p in parts), size, faces=faces, parts=parts)
        room.dropped = dropped.get(name, [])
        own = {id(p) for p in parts}
        rooms = [r for r in rooms if id(r) not in own] + [room]
    for room in rooms:
        if room.parts:
            room.faces = [(kind, face) for kind, face in room.faces if not _is_sliver(face)]
            continue
        faces = _roofed(room, tol) if room.roofs else _prism(room, tol)
        if room.roofs and not _is_closed(faces):  # the corners of the neighbours can open a sloped roof
            nodes, room.loops = room.loops, plain[id(room)]
            faces = _roofed(room, tol)
            if not _is_closed(faces):
                room.loops = nodes
        room.faces = [(kind, face) for kind, face in faces if not _is_sliver(face)]
    for room in [r for r in rooms if r.roofs and r.name in keep and not _is_closed(r.faces)]:
        skipped[room.name] = "roof too complex"
        rooms.remove(room)
    if opened := {r.name for r in rooms if not _is_closed(r.faces)} - keep:
        # moving onto walls or neighbours must not open a room
        return rebuild(shells, gap, hole_area, segment, tol, areas, volumes, walls, keep | opened, filling, blocks)
    return rooms, skipped
