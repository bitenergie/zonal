"""The room of Rebuild Rooms and its faces: prisms, or walls under the roof faces (pure python, no bpy).

Faces are lists of ``(x, y, z)`` with their normals pointing out of the room.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from ..geom.closedness import open_length
from ..geom.geometry import loop_sides, polygon_normal
from ..geom.mesh2d_core import _components, faces_from_segments, flat_segments, inside_xy, node_segments
from ..geom.tools_geometry import _interior_point, _seg_dist, area2d, seg_foot
from .limits import FLAT, ON, WALL
from .outlines import flat_pieces, odd_loops, oriented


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


def normal_z(face) -> float:
    """Z component of the unit normal of a polygon."""
    n = polygon_normal(face)
    length = math.hypot(*n)
    return n[2] / length if length else 0.0


def is_level(face) -> bool:
    """Whether a face is horizontal."""
    return max(p[2] for p in face) - min(p[2] for p in face) <= FLAT


def is_boxy(faces) -> bool:
    """Whether all faces are level or vertical."""
    return all(is_level(f) or abs(normal_z(f)) < WALL for f in faces)


def roof_plane(face):
    """``(a, b, c)`` of the plane z = a x + b y + c through a face that is not vertical."""
    n = polygon_normal(face)
    centre = [sum(p[i] for p in face) / len(face) for i in range(3)]
    a, b = -n[0] / n[2], -n[1] / n[2]
    return a, b, centre[2] - a * centre[0] - b * centre[1]


def height_at(plane, p) -> float:
    """Height of the plane z = a x + b y + c at a plan point."""
    return plane[0] * p[0] + plane[1] * p[1] + plane[2]


def is_sliver(face, width: float = 0.01) -> bool:
    """Whether a face is thinner than OpenStudio's tolerance: it refuses to create such a surface."""
    return math.hypot(*polygon_normal(face)) < width * sum(math.dist(a, b) for a, b in loop_sides(face))


def is_closed(faces, tol: float = 0.01) -> bool:
    """Whether the ``(kind, polygon)`` faces of a room enclose it, apart from 5 cm of open edges."""
    return open_length([face for _, face in faces], tol) <= 0.05


def prism_faces(room, tol: float) -> list:
    """Floor, ceiling and walls of a room, all normals pointing out."""
    faces = []
    for piece in flat_pieces(room.loops, tol):
        faces.append(("floor", [(*p, room.z0) for p in reversed(piece)]))
        faces.append(("ceiling", [(*p, room.z1) for p in piece]))
    for loop in room.loops:
        for a, b in loop_sides(loop):
            faces.append(("wall", [(*a, room.z0), (*b, room.z0), (*b, room.z1), (*a, room.z1)]))
    return faces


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
            out.append(((*p, 0.0), (*seg_foot(p, a, b), 0.0)))
    return out


def _strip_cuts(room, strips) -> list:
    """Cuts from the roof corners through the strips between the old roofs and the outline.

    A strip can run along several roofs; cut at their corners, each part goes on with its own one.
    """
    touched = {(round(x, 2), round(y, 2)) for poly in strips for x, y in poly}
    sides = [(a, b) for lp in room.loops for a, b in loop_sides(lp)]
    out = []
    for p in sorted({p for roof, _ in room.roofs for p in roof if (round(p[0], 2), round(p[1], 2)) in touched}):
        a, b = min(sides, key=lambda e: _seg_dist(p, *e))
        out.append(((p[0], p[1], 0.0), (*seg_foot(p, a, b), 0.0)))
    return out


def _cells(room, tol: float) -> list:
    """``[(plan polygon, roof plane, floor height)]``: the floor divided at the roof edges and its steps."""
    segments = flat_segments(
        [*room.loops, *(poly for poly, _ in room.roofs), *(lp for lps, _ in room.floors for lp in lps)]
    )
    verts, cells, skipped = faces_from_segments(segments, max(tol, ON))
    for _ in range(3):  # islands can be nested
        if not skipped or not (links := _links(segments, max(tol, ON))):
            break
        segments += links
        verts, cells, skipped = faces_from_segments(segments, max(tol, ON))
    if len({plane for _, plane in room.roofs}) > 1:
        strips = [[verts[i][:2] for i in cell] for cell in cells]
        strips = [q for q in strips if not any(inside_xy(_interior_point(q), roof) for roof, _ in room.roofs)]
        if strips:
            segments += _strip_cuts(room, strips)
            verts, cells, skipped = faces_from_segments(segments, max(tol, ON))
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
        same = next((q for q in planes if all(abs(height_at(q, p) - height_at(plane, p)) <= FLAT for p in poly)), None)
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
    return min(room.floors, key=lambda f: min(_seg_dist(point, a, b) for lp in f[0] for a, b in loop_sides(lp)))[1]


def roofed_faces(room, tol: float) -> list:
    """Floor, ceilings and walls of a room under sloped roofs, all normals pointing out."""
    cells = _cells(room, tol)
    at: dict = {}  # plan point -> the heights the planes give there
    for poly, plane, z0 in cells:
        for p in poly:
            here = at.setdefault(p, {})
            here[plane] = max(z0, height_at(plane, p), here.get(plane, z0))
    for heights in at.values():  # planes meeting in a ridge: one height
        last = None
        for plane, z in sorted(heights.items(), key=lambda kv: kv[1]):
            if last is not None and z - last <= FLAT:
                heights[plane] = last
            else:
                last = heights[plane] = room.z0 if z - room.z0 <= FLAT else z

    def merged(polys):
        """The loops around adjoining cells."""
        edges = flat_segments(polys)
        return oriented(odd_loops(edges, 1e-4), 1e-6)  # small regions too, else walls appear beside them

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
    owner = {(a, b): key for key, loops in regions.items() for lp in loops for a, b in loop_sides(lp)}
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
    return at.get(p, {}).get(plane, height_at(plane, p))


def _runs(loop, owner, corners, tol: float) -> list:
    """The edges of a region loop, joined where they are collinear, keep their neighbour and split no other face."""
    edges = list(loop_sides(loop))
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
