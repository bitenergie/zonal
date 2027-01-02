"""Exact room geometry from element planes (numpy only).

The element planes (mid planes of walls and slabs, or their faces) cut the model's bounding box into convex cells:
a binary space partition, in which every cut is the plane that best separates the voxel labels inside the cell
(`element_spaces_voxels`). Each final cell takes the majority label, and the faces between cells of different
labels are the room surfaces. Joints close by construction, neighbouring rooms share coincident surfaces and the
voxels never contribute a coordinate (except to `approximate` unresolved places with axis aligned planes, on
request).
"""

from __future__ import annotations

import itertools
import math
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

import numpy as np

from ...core.geom import geometry as G
from ...core.geom import tools_geometry as TG

PARALLEL = math.cos(math.radians(0.5))  # normals closer than this belong to the same plane
DIRECTION_SNAP = math.cos(math.radians(2.0))  # small faces this close in direction are turned parallel
CUT_EPS = 0.004  # m: a plane has to reach this far to both sides of a cell to cut it
MERGE_TOL = 1.5e-3  # m: vertex tolerance when joining the pieces of a surface
MAX_THICKNESS = 1.2  # m: opposite faces further apart are not the two sides of one element
PLATE_RATIO = 1.3  # the paired faces must be wider than this times their distance
MIN_FACE = 0.02  # m2: smaller element faces give no plane
_CANONICAL = np.array((0.5377, 0.6189, 0.5721))  # a normal is flipped to point to this side


# --- element faces and planes -----------------------------------------------------------------


@dataclass
class FaceGroup:
    """The triangles of one element lying in one plane and facing the same way."""

    normal: np.ndarray
    offset: float
    area: float
    centre: np.ndarray
    lo: np.ndarray
    hi: np.ndarray


def element_faces(verts: np.ndarray, tris: np.ndarray) -> list[FaceGroup]:
    """The planar faces of a triangle mesh (outward normals for a consistently wound solid), largest first."""
    v = np.asarray(verts, dtype=float)
    t = np.asarray(tris, dtype=np.int64)
    if not len(t):
        return []
    p = v[t]
    cross = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    length = np.linalg.norm(cross, axis=1)
    ok = length > 1e-8
    p, cross, length = p[ok], cross[ok], length[ok]
    if not len(p):
        return []
    centre = v.mean(axis=0)
    if np.einsum("ij,ij->i", p[:, 0] - centre, cross).sum() < 0:
        cross = -cross  # inward wound mesh
    normals = cross / length[:, None]
    areas = length / 2
    free = np.argsort(-areas, kind="stable")
    out = []
    while len(free):
        n = normals[free[0]]
        d = float(p[free[0]].mean(axis=0) @ n)
        same = normals[free] @ n > 0.9998
        same[same] = np.all(np.abs(p[free[same]] @ n - d) < 3e-3, axis=1)
        same[0] = True
        ids, free = free[same], free[~same]
        pts = p[ids].reshape(-1, 3)
        weight = areas[ids]
        mid = (p[ids].mean(axis=1) * weight[:, None]).sum(axis=0) / weight.sum()
        out.append(FaceGroup(n, float(mid @ n), float(weight.sum()), mid, pts.min(axis=0), pts.max(axis=0)))
    out.sort(key=lambda f: -f.area)
    return out


def paired_faces(faces: list[FaceGroup], max_thickness: float = MAX_THICKNESS) -> list[tuple]:
    """(thickness, face, opposite face) of the plate like parts of an element: its mid surfaces."""
    if len(faces) < 2:
        return []
    normals = np.array([f.normal for f in faces])
    offsets = np.array([f.offset for f in faces])
    areas = np.array([f.area for f in faces])
    lo = np.array([f.lo for f in faces])
    hi = np.array([f.hi for f in faces])
    seen: set = set()
    out = []
    for i, face in enumerate(faces):
        if face.area < MIN_FACE:
            break
        thickness = face.offset + offsets
        near = (normals @ face.normal < -0.998) & (thickness > 2e-3) & (thickness <= max_thickness)
        # the two faces lie in front of each other
        near &= np.all(lo <= face.hi + max_thickness, axis=1) & np.all(hi >= face.lo - max_thickness, axis=1)
        near &= np.sqrt(np.minimum(areas, face.area)) >= PLATE_RATIO * np.maximum(thickness, 0)
        ids = np.nonzero(near)[0]
        if not len(ids):
            continue
        j = int(ids[np.argmin(thickness[ids])])
        if (min(i, j), max(i, j)) not in seen:
            seen.add((min(i, j), max(i, j)))
            out.append((float(thickness[j]), face, faces[j]))
    return out


@dataclass
class Candidate:
    """A plane an element offers.

    Attributes:
        normal: Unit normal.
        point: A point of the plane (the middle of the face).
        weight: Face area, larger planes win when two are snapped together.
        lo: Bounding box of the face(s) it stands for.
        hi: Upper corner.
        tier: 1 preferred (mid planes), 2 fallback (element faces).
    """

    normal: np.ndarray
    point: np.ndarray
    weight: float
    lo: np.ndarray
    hi: np.ndarray
    tier: int = 1


def element_candidates(faces: list[FaceGroup], mid: bool, surface_only: bool = False) -> list[Candidate]:
    """The planes of one element.

    Args:
        faces: Its planar faces.
        mid: Mid planes of the paired faces first and the faces as fallback; else only the faces.
        surface_only: A virtual element: its faces are the planes.
    """
    out = []
    if mid and not surface_only:
        for thickness, a, b in paired_faces(faces):
            shift = thickness / 2
            small = a if a.area <= b.area else b
            point = small.centre - small.normal * shift
            out.append(Candidate(a.normal, point, small.area, np.minimum(a.lo, b.lo), np.maximum(a.hi, b.hi), 1))
    tier = 2 if mid and not surface_only else 1
    out += [Candidate(f.normal, f.centre, f.area, f.lo, f.hi, tier) for f in faces if f.area >= MIN_FACE]
    return out


def snap_directions(
    normals: np.ndarray, extents: np.ndarray, order: np.ndarray, snap: float
) -> tuple[np.ndarray, np.ndarray]:
    """Group nearly parallel normals into shared directions.

    A normal joins the direction of a heavier one when they are within `PARALLEL`, or within `DIRECTION_SNAP` as
    long as turning its face about its centre moves the face ends by at most `snap`. The direction is that of the
    heaviest member, so large walls keep their exact plane and small ones are aligned to them.

    Args:
        normals: Unit normals (n, 3), already turned to the canonical side.
        extents: Size (m) of the face each normal stands for.
        order: Indices from heaviest to lightest.
        snap: Distance tolerance (m).

    Returns:
        ``(directions (k, 3), direction index per normal)``.
    """
    dirs = np.zeros((max(len(normals), 1), 3))
    of = np.full(len(normals), -1, dtype=np.int64)
    count = 0
    for i in order:
        if count:
            cos = np.clip(dirs[:count] @ normals[i], -1.0, 1.0)
            sin = np.sqrt(1.0 - cos * cos)
            ok = (cos > PARALLEL) | ((cos > DIRECTION_SNAP) & (0.5 * extents[i] * sin <= snap))
            if ok.any():
                of[i] = int(np.argmax(np.where(ok, cos, -2.0)))
                continue
        dirs[count] = normals[i]
        of[i] = count
        count += 1
    return dirs[:count], of


def cluster_offsets(
    offsets: np.ndarray, weights: np.ndarray, tiers: np.ndarray, order: np.ndarray, snap: float
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Cluster the offsets of parallel planes and place each cluster at the weighted mean of its best tier.

    Seeds are taken from heaviest to lightest (best tier first) where no earlier seed lies within `snap`; every
    offset then joins its nearest seed. So no cluster drifts along a chain of close planes, and the result does not
    depend on which of two near planes comes first.

    Returns:
        ``(cluster offsets, cluster tiers, cluster index per offset)``.
    """
    seeds: list = []
    for i in order:
        if not seeds or np.min(np.abs(offsets[seeds] - offsets[i])) > snap:
            seeds.append(int(i))
    seed_at = offsets[seeds]
    of = np.argmin(np.abs(offsets[:, None] - seed_at[None, :]), axis=1)
    out, best = np.zeros(len(seeds)), np.zeros(len(seeds), dtype=np.int64)
    for k in range(len(seeds)):
        members = of == k
        best[k] = tiers[members].min()
        top = members & (tiers == best[k])
        out[k] = float(np.average(offsets[top], weights=np.maximum(weights[top], 1e-9)))
    return out, best, of


class Planes:
    """The distinct planes ``normal . x = offset`` with the element extents that support them."""

    def __init__(self, candidates: list[Candidate], snap: float):
        """Merge candidates that are (nearly) coplanar: (nearly) the same direction and closer than `snap` metres.

        Like the plane clustering of IfcOpenShell's exterior shell extractor: nearly parallel faces first share one
        direction (`snap_directions`), then the parallel planes are clustered by offset (`cluster_offsets`) and
        averaged. Mid planes (tier 1) win over element faces (tier 2).
        """
        normals = np.array([c.normal for c in candidates], dtype=float).reshape(-1, 3)
        flip = normals @ _CANONICAL < 0
        normals[flip] *= -1
        points = np.array([c.point for c in candidates], dtype=float).reshape(-1, 3)
        weights = np.array([c.weight for c in candidates], dtype=float)
        tiers = np.array([c.tier for c in candidates], dtype=np.int64)
        boxes_lo = np.array([c.lo for c in candidates], dtype=float).reshape(-1, 3)
        boxes_hi = np.array([c.hi for c in candidates], dtype=float).reshape(-1, 3)
        order = np.lexsort((-weights, tiers))  # best tier, then heaviest
        dirs, dir_of = snap_directions(normals, np.linalg.norm(boxes_hi - boxes_lo, axis=1), order, snap)
        rank = np.empty(len(order), dtype=np.int64)
        rank[order] = np.arange(len(order))
        plane_normals, plane_offsets, plane_tiers = [], [], []
        owner = np.zeros(len(candidates), dtype=np.int64)
        for d in range(len(dirs)):
            ids = np.nonzero(dir_of == d)[0]
            offsets = points[ids] @ dirs[d]
            local = np.argsort(rank[ids], kind="stable")  # the global order inside the direction
            at, best, of = cluster_offsets(offsets, weights[ids], tiers[ids], local, snap)
            owner[ids] = len(plane_offsets) + of
            plane_normals += [dirs[d]] * len(at)
            plane_offsets += at.tolist()
            plane_tiers += best.tolist()
        self.normals = np.array(plane_normals, dtype=float).reshape(-1, 3)
        self.offsets = np.array(plane_offsets, dtype=float)
        self.tiers = np.array(plane_tiers, dtype=np.int64)
        self.approximate: set = set()
        self._lo = boxes_lo
        self._hi = boxes_hi
        self._owner = owner

    def __len__(self) -> int:
        """Number of planes."""
        return len(self.offsets)

    def near(self, lo, hi, margin: float) -> np.ndarray:
        """Boolean mask of the planes with a supporting element within `margin` of the box `lo`..`hi`."""
        out = np.zeros(len(self), dtype=bool)
        m = np.all(self._lo <= hi + margin, axis=1) & np.all(self._hi >= lo - margin, axis=1)
        owners = self._owner[: len(m)][m]
        out[owners] = True
        return out

    def add_approximate(self, normal, offset) -> int:
        """Add a plane that is not taken from an element and return its index."""
        self.normals = np.vstack((self.normals, normal))
        self.offsets = np.append(self.offsets, offset)
        self.tiers = np.append(self.tiers, 3)
        k = len(self.offsets) - 1
        self.approximate.add(k)
        return k


# --- convex cells -----------------------------------------------------------------------------


def _box_faces(lo, hi) -> list:
    """The six faces ``(plane id -1, side 0, corners)`` of a box."""
    x0, y0, z0 = lo
    x1, y1, z1 = hi
    c = np.array(
        [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0), (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
    )
    ids = ((0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7))
    return [(-1, 0, c[list(f)]) for f in ids]


def split_cell(faces: list, plane: int, normal: np.ndarray, offset: float) -> tuple[list, list]:
    """The parts (below, above) of a convex cell cut by a plane; a face is ``(plane id, side of the cell, corners)``.

    The side is +1 when the cell lies where ``normal . x > offset``.
    """
    below, above, cut = [], [], []
    for pid, side, poly in faces:
        s = poly @ normal - offset
        on = np.abs(s) <= 1e-7
        cut.extend(poly[on])
        if np.all(s <= 1e-7):
            if not on.all():
                below.append((pid, side, poly))
            continue
        if np.all(s >= -1e-7):
            above.append((pid, side, poly))
            continue
        low, high = [], []
        for i in range(len(poly)):
            j = (i + 1) % len(poly)
            if s[i] <= 1e-7:
                low.append(poly[i])
            if s[i] >= -1e-7:
                high.append(poly[i])
            if (s[i] < -1e-7 and s[j] > 1e-7) or (s[i] > 1e-7 and s[j] < -1e-7):
                x = poly[i] + (poly[j] - poly[i]) * (s[i] / (s[i] - s[j]))
                low.append(x)
                high.append(x)
                cut.append(x)
        if len(low) >= 3:
            below.append((pid, side, np.array(low)))
        if len(high) >= 3:
            above.append((pid, side, np.array(high)))
    if len(cut) >= 3:
        pts = np.array(cut)
        _u, first = np.unique(np.round(pts, 6), axis=0, return_index=True)
        pts = pts[first]
        if len(pts) >= 3:
            u, v = (np.array(a) for a in TG.basis(tuple(normal)))
            rel = pts - pts.mean(axis=0)
            pts = pts[np.argsort(np.arctan2(rel @ v, rel @ u))]
            below.append((plane, -1, pts))
            above.append((plane, 1, pts))
    return below, above


def cell_volume(faces: list) -> float:
    """Volume of a convex cell."""
    centre = np.concatenate([f[2] for f in faces]).mean(axis=0)
    total = 0.0
    for _pid, _side, poly in faces:
        rel = poly - centre
        cross = np.cross(rel[1:-1] - rel[0], rel[2:] - rel[0]).sum(axis=0)
        total += abs(float(rel[0] @ cross)) / 6.0
    return total


@dataclass
class Leaf:
    """A final cell of the partition."""

    faces: list
    label: int
    volume: float
    mixed: dict = field(default_factory=dict)  # other room label -> volume of its air inside this cell


@dataclass
class Settings:
    """Parameters of the partition.

    Attributes:
        voxel: Voxel size (m).
        min_gain: Smallest improvement (m3 of voxels on the right side) that justifies a cut.
        margin: Elements up to this far (m) from a cell may cut it; further planes only if none of those helps.
        solid_weight: Weight of a solid voxel compared with an air voxel.
        approximate: Cut with axis aligned planes where no element plane separates two rooms.
        max_cells: Upper limit of cells.
    """

    voxel: float = 0.1
    min_gain: float = 0.02
    margin: float = 1.0
    solid_weight: float = 0.35
    approximate: bool = False
    max_cells: int = 60000


class _Partition:
    """Recursive cutting of the bounding box, steered by labelled sample points."""

    def __init__(self, planes: Planes, points, labels, weights, air, settings: Settings, label_at):
        self.planes, self.P, self.lab, self.w, self.air = planes, points, labels, weights, air
        self.s = settings
        self.label_at = label_at
        self.rng = np.random.default_rng(0)
        self.truncated = False

    def _gains(self, ids, inv, weight, n_labels, plane_ids) -> np.ndarray:
        """Reduction of the weighted Gini impurity for each plane."""
        N = self.planes.normals[plane_ids]
        side = (self.P[ids] @ N.T - self.planes.offsets[plane_ids] > 0).astype(np.float32)
        onehot = np.zeros((len(ids), n_labels), dtype=np.float32)
        onehot[np.arange(len(ids)), inv] = weight
        above = (onehot.T @ side).astype(float)
        total = onehot.sum(axis=0).astype(float)[:, None]
        below = np.maximum(total - above, 0)

        def impurity(x):
            """Weighted Gini impurity of each column."""
            t = x.sum(axis=0)
            return t - (x * x).sum(axis=0) / np.maximum(t, 1e-12)

        return impurity(total)[0] - impurity(above) - impurity(below)

    def _sample(self, idx, limit: int = 1500):
        """At most `limit` samples per label with their weights scaled up, so that small regions are not lost."""
        labels = self.lab[idx]
        values, inv = np.unique(labels, return_inverse=True)
        ids, kinds, weights = [], [], []
        for k in range(len(values)):
            mine = idx[inv == k]
            factor = 1.0
            if len(mine) > limit:
                factor = len(mine) / limit
                mine = mine[self.rng.choice(len(mine), limit, replace=False)]
            ids.append(mine)
            kinds.append(np.full(len(mine), k))
            weights.append(self.w[mine] * factor)
        return np.concatenate(ids), np.concatenate(kinds), np.concatenate(weights), len(values)

    def _best(self, idx, crossing, local, tiers):
        """The best plane of the given tiers (nearby elements first) and its gain, (None, 0) if none helps."""
        ids, inv, weight, n = self._sample(idx)
        if n < 2:
            return None, 0.0
        for pool in (crossing & local, crossing & ~local):
            plane_ids = np.nonzero(pool & np.isin(self.planes.tiers, tiers))[0]
            if not len(plane_ids):
                continue
            gains = np.concatenate(
                [self._gains(ids, inv, weight, n, plane_ids[s : s + 256]) for s in range(0, len(plane_ids), 256)]
            )
            k = int(np.argmax(gains))
            if gains[k] > self.s.min_gain:
                return int(plane_ids[k]), float(gains[k])
        return None, 0.0

    def _impurity(self, idx) -> float:
        """Weighted Gini impurity of the samples."""
        if not len(idx):
            return 0.0
        _values, inv = np.unique(self.lab[idx], return_inverse=True)
        t = np.bincount(inv, self.w[idx])
        return float(t.sum() - (t * t).sum() / t.sum())

    def _choose(self, idx, corners) -> int | None:
        """The plane to cut a cell with, None to keep it."""
        if self._impurity(idx) <= self.s.min_gain:
            return None
        lo, hi = corners.min(axis=0), corners.max(axis=0)
        s = corners @ self.planes.normals.T - self.planes.offsets
        crossing = (s.min(axis=0) < -CUT_EPS) & (s.max(axis=0) > CUT_EPS)
        local = self.planes.near(lo, hi, self.s.margin)
        plane, _gain = self._best(idx, crossing, local, (1,))
        if plane is not None:
            return plane
        air = idx[self.air[idx]]
        impurity = self._impurity(air)
        if impurity <= self.s.min_gain:
            return None
        plane, gain = self._best(air, crossing, local, (2,))
        if gain < 0.05 * impurity:
            plane = None  # a face that hardly separates anything only cuts off slivers
        if plane is None and impurity > 0.3:
            # no single plane lowers the impurity (rooms arranged cross-wise): cut through the middle of the air
            plane = self._through_air(air, np.nonzero(crossing & local)[0])
        if plane is None and self.s.approximate and impurity > 0.3:
            plane = self._axis_plane(air, lo, hi)
        return plane

    def _through_air(self, air, plane_ids) -> int | None:
        """Of the planes with at least a fifth of the air on either side, the one with most air close by."""
        if not len(plane_ids):
            return None
        d = self.P[air] @ self.planes.normals[plane_ids].T - self.planes.offsets[plane_ids]
        above = (d > 0).mean(axis=0)
        count = (np.abs(d) < 3 * self.s.voxel).sum(axis=0) * (np.minimum(above, 1 - above) > 0.2)
        k = int(np.argmax(count))
        return int(plane_ids[k]) if count[k] > 0 else None

    def _axis_plane(self, air, lo, hi) -> int | None:
        """A new axis aligned plane on a voxel boundary that separates the air labels best."""
        ids, inv, weight, n = self._sample(air)
        if n < 2:
            return None
        best = (self.s.min_gain, None, 0.0)
        for axis in range(3):
            x = self.P[ids, axis]
            cuts = np.arange(lo[axis] + self.s.voxel, hi[axis] - self.s.voxel / 2, self.s.voxel)
            if not len(cuts):
                continue
            above = np.stack([np.bincount(inv, weight * (x > c), minlength=n) for c in cuts], axis=1)
            total = np.bincount(inv, weight, minlength=n)[:, None]
            below = total - above

            def impurity(m):
                """Weighted Gini impurity of each column."""
                t = m.sum(axis=0)
                return t - (m * m).sum(axis=0) / np.maximum(t, 1e-12)

            gains = impurity(total)[0] - impurity(above) - impurity(below)
            k = int(np.argmax(gains))
            if gains[k] > best[0]:
                best = (float(gains[k]), axis, float(cuts[k]))
        if best[1] is None:
            return None
        return self.planes.add_approximate(np.eye(3)[best[1]], best[2])

    def _label(self, faces, idx) -> tuple[int, dict]:
        """Majority label of a cell and the air volume of other rooms inside it."""
        corners = np.unique(np.concatenate([f[2] for f in faces]), axis=0)
        # random convex combinations of the corners always lie inside the cell
        k = min(len(corners), 6)
        pick = self.rng.integers(len(corners), size=(600, k))
        w = self.rng.exponential(size=(600, k))
        pts = np.einsum("pk,pkd->pd", w / w.sum(axis=1)[:, None], corners[pick])
        volume = cell_volume(faces)
        label, weight, air = self.label_at(pts)
        values, inv = np.unique(label, return_inverse=True)
        score = np.bincount(inv, weight)
        main = int(values[np.argmax(score)])
        mixed = {}
        for value in np.unique(label[air]):
            if value != main and value > 0:
                share = float(np.mean(air & (label == value))) * volume
                if share > self.s.min_gain:
                    mixed[int(value)] = share
        return main, mixed

    def run(self, lo, hi) -> list[Leaf]:
        """Cut the box and label the cells."""
        leaves = []
        stack = [(_box_faces(lo, hi), np.arange(len(self.P)))]
        while stack:
            faces, idx = stack.pop()
            corners = np.concatenate([f[2] for f in faces])
            plane = None
            if len(leaves) + len(stack) < self.s.max_cells:
                plane = self._choose(idx, corners)
            else:
                self.truncated = True
            if plane is not None:
                n, d = self.planes.normals[plane], self.planes.offsets[plane]
                parts = split_cell(faces, plane, n, d)
                above = self.P[idx] @ n - d > 0
                if len(parts[0]) >= 4 and len(parts[1]) >= 4:
                    stack.append((parts[0], idx[~above]))
                    stack.append((parts[1], idx[above]))
                    continue
            label, mixed = self._label(faces, idx)
            if any(f[0] < 0 for f in faces):
                label = 0  # a cell at the border of the box is outside: no room reaches it
            leaves.append(Leaf(faces, label, cell_volume(faces), mixed))
        return leaves


def partition(
    planes: Planes,
    lo: Sequence[float],
    hi: Sequence[float],
    points: np.ndarray,
    labels: np.ndarray,
    weights: np.ndarray,
    air: np.ndarray,
    label_at: Callable,
    settings: Settings,
) -> tuple[list, bool]:
    """Cut the box `lo`..`hi` into labelled convex cells.

    Args:
        planes: The candidate planes.
        lo: Lower corner of the box.
        hi: Upper corner.
        points: Sample points (m, 3).
        labels: Their labels (0 exterior, 1.. rooms).
        weights: Their weights in m3.
        air: Which samples are air (not grown into the solid).
        label_at: ``points -> (labels, weights, is_air)`` used to label a finished cell.
        settings: See `Settings`.

    Returns:
        ``(leaves, truncated)``.
    """
    p = _Partition(planes, points, labels, weights, air, settings, label_at)
    leaves = p.run(np.asarray(lo, dtype=float), np.asarray(hi, dtype=float))
    return leaves, p.truncated


# --- adjacency and surfaces -------------------------------------------------------------------


def _clip(subject: list, clip: list) -> list:
    """Intersection of two convex counter-clockwise 2D polygons (Sutherland-Hodgman)."""
    out = subject
    for (ax, ay), (bx, by) in zip(clip, clip[1:] + clip[:1]):
        if not out:
            break
        ex, ey = bx - ax, by - ay
        length = math.hypot(ex, ey)
        if length < 1e-9:
            continue
        s = [(ex * (y - ay) - ey * (x - ax)) / length for x, y in out]
        new = []
        for i, p in enumerate(out):
            j = (i + 1) % len(out)
            if s[i] >= -1e-7:
                new.append(p)
            if (s[i] > 1e-7 and s[j] < -1e-7) or (s[i] < -1e-7 and s[j] > 1e-7):
                t = s[i] / (s[i] - s[j])
                q = out[j]
                new.append((p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])))
        out = new
    return out


def _frame(planes: Planes, k: int):
    """(origin, u, v, normal) of plane `k`."""
    n = planes.normals[k]
    u, v = (np.array(a) for a in TG.basis(tuple(n)))
    return n * planes.offsets[k], u, v, n


@dataclass
class Contact:
    """Where two cells touch: leaf `below` (negative side) and `above` of plane `plane`, a 2D polygon in its frame."""

    plane: int
    below: int
    above: int
    polygon: list
    area: float


def contacts(planes: Planes, leaves: list[Leaf]) -> list[Contact]:
    """All pairs of cells sharing a part of a face."""
    sides: dict = defaultdict(lambda: ([], []))
    for i, leaf in enumerate(leaves):
        for pid, side, poly in leaf.faces:
            if pid >= 0:
                sides[pid][side > 0].append((i, poly))
    out = []
    for k, (below, above) in sides.items():
        if not below or not above:
            continue
        o, u, v, _n = _frame(planes, k)

        def flat(items, o=o, u=u, v=v):
            """The faces as counter-clockwise 2D polygons and their bounding boxes."""
            polys, boxes = [], []
            for leaf, poly in items:
                q = np.stack(((poly - o) @ u, (poly - o) @ v), axis=1)
                x, y = q[:, 0], q[:, 1]
                if np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)) < 0:
                    q = q[::-1]
                polys.append((leaf, [tuple(p) for p in q.tolist()]))
                boxes.append((*q.min(axis=0), *q.max(axis=0)))
            return polys, np.array(boxes)

        a, box_a = flat(below)
        b, box_b = flat(above)
        for i, (leaf_a, pa) in enumerate(a):
            x0, y0, x1, y1 = box_a[i]
            hit = (box_b[:, 0] < x1) & (box_b[:, 2] > x0) & (box_b[:, 1] < y1) & (box_b[:, 3] > y0)
            for j in np.nonzero(hit)[0]:
                leaf_b, pb = b[j]
                common = _clip(pa, pb)
                if len(common) < 3:
                    continue
                area = TG.area2d(common)
                if area > 1e-6:
                    out.append(Contact(k, leaf_a, leaf_b, common, area))
    return out


def remove_fragments(leaves: list[Leaf], links: list[Contact], min_volume: float) -> list[tuple[int, float]]:
    """Give small detached parts of a room to the neighbouring label sharing most face area.

    Returns:
        (label, volume) of the large parts that stay detached from the biggest part of their room.
    """
    parent = list(range(len(leaves)))

    def find(x):
        """Root of cell `x`."""
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for c in links:
        if c.area > 1e-3 and leaves[c.below].label == leaves[c.above].label:
            parent[find(c.below)] = find(c.above)
    parts: dict = defaultdict(list)
    for i, leaf in enumerate(leaves):
        if leaf.label > 0:
            parts[leaf.label, find(i)].append(i)
    biggest: dict = {}
    for (label, root), ids in parts.items():
        volume = sum(leaves[i].volume for i in ids)
        if volume > biggest.get(label, (0, None))[0]:
            biggest[label] = (volume, root)
    neighbours: dict = defaultdict(list)
    for c in links:
        neighbours[c.below].append((c.above, c.area))
        neighbours[c.above].append((c.below, c.area))
    detached = []
    for (label, root), ids in parts.items():
        if root == biggest[label][1]:
            continue
        volume = sum(leaves[i].volume for i in ids)
        if volume >= min_volume:
            detached.append((label, volume))
            continue
        shared: dict = defaultdict(float)
        for i in ids:
            for j, area in neighbours[i]:
                if leaves[j].label != label:
                    shared[leaves[j].label] += area
        new = max(shared, key=shared.__getitem__) if shared else 0
        for i in ids:
            leaves[i].label = new
    return detached


@dataclass
class Boundary:
    """One planar surface between two labels.

    Attributes:
        plane: Plane index.
        below: Label on the negative side of the plane.
        above: Label on the positive side.
        polygon: Hole free 3D polygon, counter-clockwise seen from the positive side.
        approximate: The plane does not come from an element.
    """

    plane: int
    below: int
    above: int
    polygon: list
    approximate: bool = False


def _loops(pieces: list) -> tuple[list, list] | None:
    """Outline loops (outer, holes) of a set of non overlapping counter-clockwise 2D polygons."""
    points = np.array([p for poly in pieces for p in poly])
    keys = np.round(points / MERGE_TOL).astype(np.int64)
    # points rounding to neighbouring keys are merged as well
    order = np.lexsort((keys[:, 1], keys[:, 0]))
    vertex = np.empty(len(points), dtype=np.int64)
    found: dict = {}
    unique: list = []
    for i in order:
        kx, ky = int(keys[i, 0]), int(keys[i, 1])
        hit = None
        for dx in (0, -1, 1):
            for dy in (0, -1, 1):
                j = found.get((kx + dx, ky + dy))
                if j is not None and math.dist(unique[j], points[i]) <= MERGE_TOL:
                    hit = j
                    break
            if hit is not None:
                break
        if hit is None:
            hit = len(unique)
            unique.append(tuple(points[i]))
            found[kx, ky] = hit
        vertex[i] = hit
    U = np.array(unique)
    edges: dict = defaultdict(int)
    at = 0
    for poly in pieces:
        ids = vertex[at : at + len(poly)].tolist()
        at += len(poly)
        for a, b in zip(ids, ids[1:] + ids[:1]):
            if a == b:
                continue
            d = U[b] - U[a]
            length2 = float(d @ d)
            lo, hi = np.minimum(U[a], U[b]) - MERGE_TOL, np.maximum(U[a], U[b]) + MERGE_TOL
            near = np.nonzero(np.all((U >= lo) & (U <= hi), axis=1))[0]
            near = near[(near != a) & (near != b)]
            chain = [a, b]
            if len(near):  # vertices of other pieces lying on this edge split it
                t = (U[near] - U[a]) @ d / length2
                off = np.linalg.norm(U[near] - U[a] - t[:, None] * d, axis=1)
                on = (off <= MERGE_TOL) & (t > 0) & (t < 1)
                chain = [a, *near[on][np.argsort(t[on])].tolist(), b]
            for p, q in itertools.pairwise(chain):
                if edges.get((q, p), 0) > 0:
                    edges[q, p] -= 1
                else:
                    edges[p, q] += 1
    follow: dict = defaultdict(list)
    for (a, b), n in edges.items():
        follow[a] += [b] * n
    outers, holes = [], []
    while any(follow.values()):
        start = next(a for a, bs in follow.items() if bs)
        loop = [start]
        current = follow[start].pop()
        while current != start:
            loop.append(current)
            options = follow.get(current)
            if not options:
                return None
            if len(options) == 1:
                current = options.pop()
                continue
            back = U[loop[-2]] - U[current]
            base = math.atan2(back[1], back[0])

            def turn(b, base=base, here=U[current]):
                """Clockwise angle from the incoming edge: the smallest keeps touching loops apart."""
                d = U[b] - here
                return (base - math.atan2(d[1], d[0])) % (2 * math.pi) or 2 * math.pi

            choice = min(options, key=turn)
            options.remove(choice)
            current = choice
        pts = [(float(U[i][0]), float(U[i][1])) for i in loop]
        pts = _straighten(pts)
        if len(pts) < 3 or abs(TG.area2d(pts)) < 1e-5:
            continue
        (outers if TG.area2d(pts) > 0 else holes).append(pts)
    return outers, holes


def _straighten(pts: list) -> list:
    """A 2D loop without collinear vertices."""
    return [(p[0], p[1]) for p in G.simplify([(x, y, 0.0) for x, y in pts], MERGE_TOL)]


def _half(pieces: list, x: float, sign: int) -> list:
    """The parts of convex pieces on one side of the line u = `x`."""
    far = 1e5
    box = (
        [(x, -far), (far, -far), (far, far), (x, far)] if sign > 0 else [(-far, -far), (x, -far), (x, far), (-far, far)]
    )
    out = [_clip(p, box) for p in pieces]
    return [p for p in out if len(p) >= 3 and TG.area2d(p) > 1e-7]


def merge_pieces(pieces: list, depth: int = 0) -> list[list]:
    """Hole free polygons covering the union of convex counter-clockwise 2D pieces."""
    if not pieces:
        return []
    loops = _loops(pieces)
    if loops is None:
        return [_straighten(p) for p in pieces]
    outers, holes = loops
    if not holes and all(len(set(p)) == len(p) for p in outers):
        return outers
    if depth > 12:
        return [_straighten(p) for p in pieces]
    # cut through a hole (or the repeated vertex) and merge both sides on their own
    if holes:
        hole = max(holes, key=lambda h: abs(TG.area2d(h)))
        xs = [p[0] for p in hole]
        x = (min(xs) + max(xs)) / 2
    else:
        pinched = next(p for p in outers if len(set(p)) != len(p))
        x = next(q for q in pinched if pinched.count(q) > 1)[0]
    left, right = _half(pieces, x, -1), _half(pieces, x, 1)
    if not left or not right:
        return [_straighten(p) for p in pieces]
    return merge_pieces(left, depth + 1) + merge_pieces(right, depth + 1)


def boundaries(planes: Planes, leaves: list[Leaf], links: list[Contact]) -> list[Boundary]:
    """The surfaces between cells of different labels, joined per plane and label pair."""
    groups: dict = defaultdict(list)
    for c in links:
        a, b = leaves[c.below].label, leaves[c.above].label
        if a != b:
            groups[c.plane, a, b].append(c.polygon)
    out = []
    for (k, a, b), pieces in sorted(groups.items()):
        o, u, v, _n = _frame(planes, k)
        for poly in merge_pieces(pieces):
            if len(poly) < 3 or TG.area2d(poly) < 1e-4:
                continue
            pts = [tuple(float(c) for c in o + p[0] * u + p[1] * v) for p in poly]
            out.append(Boundary(k, a, b, pts, k in planes.approximate))
    return out


def shell_check(polygons: list, tol: float = 2e-3) -> tuple[bool, float]:
    """(closed, signed volume) of outward facing polygons, T junctions allowed."""
    if len(polygons) < 4:
        return False, 0.0
    flat = [p for poly in polygons for p in poly]
    points, remap = G.weld(flat, tol)
    P = np.array(points)
    edges: dict = defaultdict(int)
    at, volume = 0, 0.0
    origin = P.mean(axis=0)
    for poly in polygons:
        ids = remap[at : at + len(poly)]
        at += len(poly)
        q = np.array(poly) - origin
        volume += float(q[0] @ np.cross(q[1:-1] - q[0], q[2:] - q[0]).sum(axis=0)) / 6.0
        for a, b in zip(ids, ids[1:] + ids[:1]):
            if a == b:
                continue
            d = P[b] - P[a]
            near = np.nonzero(
                np.all((P >= np.minimum(P[a], P[b]) - tol) & (P <= np.maximum(P[a], P[b]) + tol), axis=1)
            )[0]
            near = near[(near != a) & (near != b)]
            t = (P[near] - P[a]) @ d / float(d @ d)
            on = (np.linalg.norm(P[near] - P[a] - t[:, None] * d, axis=1) <= tol) & (t > 0) & (t < 1)
            chain = [a, *near[on][np.argsort(t[on])].tolist(), b]
            for s, e in itertools.pairwise(chain):
                edges[min(s, e), max(s, e)] += 1 if s < e else -1
    return not any(edges.values()), volume
