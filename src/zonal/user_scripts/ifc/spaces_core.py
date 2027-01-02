"""Space shells for the IFC Spaces script (numpy, no ifcopenshell, no openstudio).

A space is a list of `Face`s (planar polygons with holes, normals pointing out of the space). The faces of
different spaces that look at each other across a wall or slab are found, moved onto a common plane (walls: the
middle of the gap, ceilings: the floor above) and finally split into hole free polygons and matched in pairs.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from ...core.geom import geometry as G
from ...core.geom import tools_geometry as TG

EPS = 1e-3  # m: faces closer than this are coincident
MIN_OVERLAP = 0.01  # m2: smaller overlaps do not make two faces neighbours
HORIZONTAL = 0.707  # |nz| above this: a floor or a ceiling / roof, else a wall
MATCH_TOL = 2e-3  # m: plane distance / vertex merge tolerance of the surface matching
MIN_AREA = 1e-3  # m2: smaller pieces are dropped
MIN_WIDTH = 0.015  # m: narrower pieces (2 * area / perimeter) are dropped: OpenStudio merges vertices this close


@dataclass
class Face:
    """One planar face of a space.

    Attributes:
        space: Index of the space.
        outer: Outline, counter-clockwise seen from outside the space.
        holes: Inner loops (wound the other way).
    """

    space: int
    outer: list
    holes: list = field(default_factory=list)

    @property
    def loops(self) -> list:
        """The outline followed by the holes."""
        return [self.outer, *self.holes]

    @property
    def normal(self) -> np.ndarray:
        """Unit normal pointing out of the space."""
        return np.array(G.polygon_normal_unit(self.outer))

    @property
    def area(self) -> float:
        """Area without the holes."""
        return G.polygon_area(self.outer) - sum(G.polygon_area(h) for h in self.holes)


@dataclass
class Piece:
    """One surface to create.

    Attributes:
        space: Index of the space.
        polygon: Hole free outline, counter-clockwise seen from outside.
        partner: Index of the coincident piece of another space, None if there is none.
    """

    space: int
    polygon: list
    partner: int | None = None


@dataclass
class Plan:
    """What `plan_offsets` found.

    Attributes:
        offsets: Per face the distance (m) it has to move along its normal.
        facing: Face index pairs (of different spaces) that look at each other across a gap (> `EPS`).
        mismatched: Face index pairs that cannot both be moved onto one plane.
    """

    offsets: np.ndarray
    facing: list = field(default_factory=list)
    mismatched: list = field(default_factory=list)


# --- shells ----------------------------------------------------------------------------------


def shell_faces(space: int, verts: np.ndarray, tris: np.ndarray) -> list[Face]:
    """The planar faces, holes kept, of a triangle mesh whose triangles point outwards."""
    points, remap = G.weld([tuple(p) for p in np.asarray(verts, dtype=float).tolist()], 1e-4)
    welded = [t for t in (tuple(remap[i] for i in tri) for tri in np.asarray(tris).tolist()) if len(set(t)) == 3]
    out = []
    for cluster in G.cluster_coplanar(points, welded, ntol=1e-5, dtol=1e-3):
        total = np.zeros(3)
        for a, b, c in cluster:
            total += np.cross(np.subtract(points[b], points[a]), np.subtract(points[c], points[a]))
        outers, holes = [], []
        for loop in G.boundary_loops(cluster):
            poly = G.simplify([points[i] for i in loop])
            if len(poly) < 3 or G.polygon_area(poly) <= 1e-6:
                continue
            (outers if np.dot(G.polygon_normal(poly), total) > 0 else holes).append(poly)
        faces = [Face(space, p) for p in sorted(outers, key=G.polygon_area, reverse=True)]
        for hole in holes:
            if not faces:
                break
            n = faces[0].normal
            mid = tuple((np.array(hole[0]) + np.array(hole[1])) / 2)
            home = next((f for f in faces if G.point_in_polygon(mid, f.outer, tuple(n), 1e-4)), faces[0])
            home.holes.append(hole)
        out += faces
    return out


def open_edges(verts: np.ndarray, tris: np.ndarray) -> int:
    """Number of triangle edges without an opposite partner (0 for a closed shell)."""
    _points, remap = G.weld([tuple(p) for p in np.asarray(verts, dtype=float).tolist()], 1e-4)
    t = np.asarray(remap)[np.asarray(tris)]
    t = t[(t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 0] != t[:, 2])]
    if not len(t):
        return 0
    edges = np.concatenate((t[:, (0, 1)], t[:, (1, 2)], t[:, (2, 0)]))
    n = int(edges.max()) + 1
    forward, counts = np.unique(edges[:, 0] * n + edges[:, 1], return_counts=True)
    backward, back_counts = np.unique(edges[:, 1] * n + edges[:, 0], return_counts=True)
    if np.array_equal(forward, backward):
        return int(np.abs(counts - back_counts).sum())
    return len(np.setdiff1d(forward, backward))


def volume(faces) -> float:
    """Enclosed volume of the faces of one closed shell."""
    return sum(float(np.dot(loop[0], G.polygon_normal(loop))) for f in faces for loop in f.loops) / 6.0


# --- neighbours and offsets ------------------------------------------------------------------


def _overlap(face_poly, other, normal) -> list:
    """Pieces of `face_poly` covered by `other` (facing it) projected along `normal`."""
    o = np.asarray(face_poly[0], dtype=float)
    q = np.asarray(other, dtype=float)
    projected = [tuple(p) for p in (q - np.outer((q - o) @ normal, normal)).tolist()]
    res = TG.split_overlap(face_poly, projected, EPS, MIN_AREA)
    return res["and_a"] if res else []


def _facing_pairs(faces, max_wall_gap: float, max_slab_gap: float) -> list[tuple]:
    """(gap, -area, i, j) of the faces of different spaces looking at each other with nothing in between.

    `i` is a wall or a ceiling / roof; walls appear once (i < j), a ceiling pairs with the floor above it.
    """
    n = len(faces)
    if not n:
        return []
    normals = np.array([f.normal for f in faces])
    origin = np.array([f.outer[0] for f in faces], dtype=float)
    lo = np.array([np.min(f.outer, axis=0) for f in faces])
    hi = np.array([np.max(f.outer, axis=0) for f in faces])
    space = np.array([f.space for f in faces])
    area = np.array([f.area for f in faces])
    wall = np.abs(normals[:, 2]) < HORIZONTAL
    ceiling = normals[:, 2] >= HORIZONTAL
    reach = max(max_wall_gap, max_slab_gap)

    seen: dict[int, list] = {}  # face -> [(gap, other face, covered pieces)], faces of its own space included

    def neighbours(i):
        """All faces opposite face `i` within reach, nearest first."""
        if i not in seen:
            limit = max_slab_gap if ceiling[i] else max_wall_gap if wall[i] else reach
            gap = (origin - origin[i]) @ normals[i]
            mask = (normals @ normals[i] < -0.999) & (gap >= -EPS) & (gap <= limit + EPS)
            mask &= np.all(lo <= hi[i] + limit + EPS, axis=1) & np.all(hi >= lo[i] - limit - EPS, axis=1)
            found = []
            for j in np.nonzero(mask)[0].tolist():
                pieces = _overlap(faces[i].outer, faces[j].outer, normals[i])
                if pieces and sum(map(G.polygon_area, pieces)) >= min(MIN_OVERLAP, 0.5 * area[i]):
                    found.append((float(gap[j]), j, pieces))
            seen[i] = sorted(found, key=lambda x: (x[0], x[1]))
        return seen[i]

    def occluded(i, j, gap, pieces):
        """Whether another face lies between `i` and `j` where they overlap."""
        for near, k, _p in neighbours(i):
            if near >= gap - EPS:
                return False
            if k != j:
                covered = sum(
                    G.polygon_area(p) for piece in pieces for p in _overlap(piece, faces[k].outer, normals[i])
                )
                if covered >= MIN_OVERLAP:
                    return True
        return False

    out = []
    for i in np.nonzero(wall | ceiling)[0].tolist():
        for gap, j, pieces in neighbours(i):
            if space[j] == space[i] or (wall[i] and wall[j] and j < i) or occluded(i, j, gap, pieces):
                continue
            out.append((gap, -sum(map(G.polygon_area, pieces)), i, j))
    return out


def plan_offsets(faces, max_wall_gap: float = 0.6, max_slab_gap: float = 0.6) -> Plan:
    """Move distances that make facing faces coincide.

    Walls meet in the middle of the gap, a ceiling is raised to the floor above it (floors never move). The pairs
    are handled from the narrowest gap up: a wall facing neighbours behind walls of different thickness is placed
    in the middle of the thinnest one and the others come to that plane.
    """
    t = np.full(len(faces), np.nan)
    plan = Plan(t)
    for gap, _area, i, j in sorted(_facing_pairs(faces, max_wall_gap, max_slab_gap)):
        gap = 0.0 if gap < EPS else gap
        if gap:
            plan.facing.append((i, j))
        if abs(faces[i].normal[2]) >= HORIZONTAL:  # ceiling (i) and floor (j)
            if np.isnan(t[i]):
                t[i] = gap
            elif abs(t[i] - gap) > EPS:
                plan.mismatched.append((i, j))
            t[j] = 0.0
            continue
        if np.isnan(t[i]) and np.isnan(t[j]):
            t[i] = t[j] = gap / 2
        elif np.isnan(t[i]) or np.isnan(t[j]):
            known, new = (j, i) if np.isnan(t[i]) else (i, j)
            rest = gap - t[known]
            if rest >= -EPS:
                t[new] = max(rest, 0.0)
            else:
                plan.mismatched.append((i, j))
        elif abs(t[i] + t[j] - gap) > EPS:
            plan.mismatched.append((i, j))
    t[np.isnan(t)] = 0.0
    return plan


def _self_intersecting(loops, normal) -> bool:
    """Whether any two non adjacent edges of the loops properly cross."""
    u, v = TG.basis(tuple(normal))
    segments = []
    for loop in loops:
        q = np.array(TG.to2d(loop, loop[0], u, v)) + [np.dot(loop[0], u), np.dot(loop[0], v)]
        segments.append(np.stack((q, np.roll(q, -1, axis=0)), axis=1))
    s = np.concatenate(segments)
    a, b = s[:, 0], s[:, 1]

    def side(p):
        """Side of the points `p[j]` relative to the segments i, as a matrix (i, j)."""
        d = b - a
        r = p[None, :, :] - a[:, None, :]
        c = d[:, None, 0] * r[:, :, 1] - d[:, None, 1] * r[:, :, 0]
        return np.where(np.abs(c) < 1e-9, 0, np.sign(c))

    sa, sb = side(a), side(b)
    cross = sa * sb < 0
    return bool(np.any(cross & cross.T))


def _collapsed(loop) -> bool:
    """Whether a loop has (almost) no area left."""
    if len(loop) < 3:
        return True
    perimeter = sum(G.norm(G.sub(b, a)) for a, b in zip(loop, loop[1:] + loop[:1]))
    return perimeter <= 0 or 2 * G.polygon_area(loop) / perimeter < EPS


def move_faces(faces, offsets) -> tuple[list[Face], float] | None:
    """The faces of ONE space with every face moved `offsets` along its normal.

    New corners are the least squares intersection of the moved planes of all faces meeting there, then each face is
    projected onto its own moved plane so it stays planar. Faces left without area are dropped.

    Returns:
        (faces, largest correction of that projection in metres), or None when the offsets do not fit the shape
        (a face would turn over or cross itself).
    """
    if not np.any(np.abs(offsets) > 1e-9):
        return list(faces), 0.0
    every = [tuple(p) for f in faces for loop in f.loops for p in loop]
    corners, remap = G.weld(every, 1e-4)
    c = np.array(corners, dtype=float)
    normals = np.array([f.normal for f in faces])
    incident = np.zeros((len(c), len(faces)), dtype=bool)
    for k, f in enumerate(faces):
        a = np.concatenate([np.array(loop) for loop in f.loops])
        b = np.concatenate([np.roll(np.array(loop), -1, axis=0) for loop in f.loops])
        ab = b - a
        along = np.clip(np.einsum("vej,ej->ve", c[:, None] - a, ab) / np.maximum((ab**2).sum(1), 1e-12), 0, 1)
        near = np.linalg.norm(c[:, None] - a - along[:, :, None] * ab, axis=2)
        incident[:, k] = near.min(axis=1) <= 2e-4  # also faces the corner lies on the edge of (T junctions)
    moved = c.copy()
    for i in range(len(c)):
        rows = np.nonzero(incident[i])[0]
        if np.any(np.abs(offsets[rows]) > 1e-9):
            moved[i] += np.linalg.lstsq(normals[rows], offsets[rows], rcond=0.02)[0]
    worst, out, k = 0.0, [], 0
    for fi, f in enumerate(faces):
        n = normals[fi]
        level = np.dot(n, f.outer[0]) + offsets[fi]
        loops = []
        for loop in f.loops:
            q = moved[remap[k : k + len(loop)]]
            k += len(loop)
            error = q @ n - level
            worst = max(worst, float(np.abs(error).max()))
            q = q - np.outer(error, n)
            loops.append(G.simplify([tuple(p) for p in q.tolist()]))
        if _collapsed(loops[0]):  # e.g. the sides of a niche that now lies in the plane of its wall
            continue
        loops = [loops[0], *(h for h in loops[1:] if not _collapsed(h))]
        new = Face(f.space, loops[0], loops[1:])
        if new.area <= 0 or np.dot(new.normal, n) < 0.99 or _self_intersecting(loops, n):
            return None
        out.append(new)
    if volume(faces) > 0 and volume(out) <= 0:
        return None
    return out, worst


# --- hole free polygons and matching ---------------------------------------------------------


def split_holes(face: Face) -> list[list]:
    """The face as polygons without holes (cut left and right of every hole)."""
    if not face.holes:
        return [face.outer]
    n = tuple(face.normal)
    o = face.outer[0]
    u, v = TG.basis(n)
    loops = [TG.to2d(loop, o, u, v) for loop in face.loops]
    edges = [(a, b) for loop in loops for a, b in zip(loop, loop[1:] + loop[:1])]
    segments = list(edges)
    for hole in loops[1:]:
        for p, sign in ((min(hole), -1), (max(hole), 1)):
            hits = []
            for a, b in edges:
                if (a[1] - p[1]) * (b[1] - p[1]) <= 0 and abs(a[1] - b[1]) > 1e-12:
                    x = a[0] + (p[1] - a[1]) / (b[1] - a[1]) * (b[0] - a[0])
                    if (x - p[0]) * sign > 1e-6:
                        hits.append(x)
            if hits:
                segments.append((p, ((min if sign > 0 else max)(hits), p[1])))
    verts, graph = TG.node_segments(segments, 1e-5)
    out = []
    for poly in TG.bounded_faces(verts, graph):
        if TG.area2d(poly) <= 1e-6:
            continue
        q = TG.interior_point(poly)
        if TG.point_in_polygon_2d(q, loops[0]) and not any(TG.point_in_polygon_2d(q, h) for h in loops[1:]):
            out.append(G.simplify([tuple(o[i] + a * u[i] + b * v[i] for i in range(3)) for a, b in poly]))
    return out


def usable(poly) -> bool:
    """Whether a polygon is large and wide enough to become a surface."""
    if len(poly) < 3:
        return False
    area = G.polygon_area(poly)
    perimeter = sum(G.norm(G.sub(b, a)) for a, b in zip(poly, poly[1:] + poly[:1]))
    return area >= MIN_AREA and 2 * area / perimeter >= MIN_WIDTH


def match_pieces(polygons: list[tuple[int, list]], tol: float = MATCH_TOL) -> list[Piece]:
    """Pair the coincident parts of facing polygons of different spaces.

    Args:
        polygons: (space index, hole free polygon) pairs.
        tol: Plane distance and vertex tolerance.

    Returns:
        The pieces after splitting at the borders of the overlaps; paired pieces name each other.
    """
    pieces: list[Piece | None] = []
    index = TG.OverlapIndex(tol)

    def add(space, poly) -> int:
        """Store one piece."""
        pieces.append(Piece(space, poly))
        index.add(poly)
        return len(pieces) - 1

    for space, poly in polygons:
        add(space, poly)
    i = 0
    while i < len(pieces):
        a = pieces[i]
        if a is not None and a.partner is None:
            for j in index.candidates(i).tolist():
                b = pieces[j]
                if b.space == a.space or b.partner is not None:
                    continue
                res = TG.split_overlap(a.polygon, b.polygon, tol, MIN_AREA)
                if res is None:
                    continue
                shared = [(p, q) for p, q in zip(res["and_a"], res["and_b"]) if usable(p)]
                if not shared:
                    continue
                for k in (i, j):
                    index.remove(k)
                    pieces[k] = None
                for p, q in shared:
                    ia, ib = add(a.space, p), add(b.space, q)
                    pieces[ia].partner, pieces[ib].partner = ib, ia
                    index.remove(ia)
                    index.remove(ib)
                for space, rest in ((a.space, res["a_only"]), (b.space, res["b_only"])):
                    for p in rest:
                        if usable(p):
                            add(space, p)
                break
        i += 1
    keep = [k for k, p in enumerate(pieces) if p is not None]
    new = {old: k for k, old in enumerate(keep)}
    out = [p for p in pieces if p is not None]
    for p in out:
        if p.partner is not None:
            p.partner = new[p.partner]
    return out
