"""The air between building elements on a voxel grid (numpy only).

Used by `element_spaces_core`: the bounding solids are voxelised (surface voxels plus the voxels whose centre lies
inside a solid), small gaps are closed morphologically, the empty voxels are split into 6-connected regions and the
region reaching the border of the grid is the exterior. Voxels only decide the *topology* (which rooms exist and
what is next to what); the exact geometry comes from the element planes (`element_spaces_cells`).

Arrays are indexed ``[x, y, z]``. Labels: -1 solid, 0 exterior, 1.. rooms.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

SOLID = -1
EXTERIOR = 0
_CHUNK = 2_000_000  # candidate points handled at once
_JITTER = (0.3719, 0.2831, 0.4127)  # grid origin shift (voxels): keeps element faces off the voxel boundaries


@dataclass
class Grid:
    """A regular voxel grid.

    Attributes:
        origin: Corner (m) of voxel (0, 0, 0).
        size: Edge length (m) of a voxel.
        shape: Number of voxels along x, y, z.
    """

    origin: np.ndarray
    size: float
    shape: tuple

    @property
    def voxel_volume(self) -> float:
        """Volume (m3) of one voxel."""
        return self.size**3

    def centres(self, flat) -> np.ndarray:
        """Centre points of voxels given by flat indices."""
        ijk = np.stack(np.unravel_index(np.asarray(flat), self.shape), axis=-1)
        return self.origin + (ijk + 0.5) * self.size

    def lookup(self, array: np.ndarray, points, outside=0):
        """Values of `array` at the voxels containing `points` (`outside` beyond the grid)."""
        p = np.asarray(points, dtype=float).reshape(-1, 3)
        ijk = np.floor((p - self.origin) / self.size).astype(np.int64)
        ok = np.all((ijk >= 0) & (ijk < np.array(self.shape)), axis=1)
        out = np.full(len(p), outside, dtype=array.dtype)
        i = ijk[ok]
        out[ok] = array[i[:, 0], i[:, 1], i[:, 2]]
        return out


def make_grid(lo, hi, size: float, pad: float, max_voxels: int) -> Grid:
    """A grid around the box `lo`..`hi` with a margin of `pad` metres, coarsened to at most `max_voxels` voxels."""
    lo, hi = np.asarray(lo, dtype=float), np.asarray(hi, dtype=float)
    while True:
        margin = max(pad, 4 * size)
        origin = lo - margin - np.array(_JITTER) * size
        shape = tuple(int(n) for n in np.ceil((hi + margin - origin) / size).astype(np.int64) + 1)
        total = math.prod(shape)
        if total <= max_voxels:
            return Grid(origin, float(size), shape)
        size *= max((total / max_voxels) ** (1 / 3), 1.02)


# --- voxelisation ---------------------------------------------------------------------------


def _ragged(counts: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """For groups of the given sizes: (group index of every item, position of the item inside its group)."""
    group = np.repeat(np.arange(len(counts)), counts)
    start = np.cumsum(counts) - counts
    return group, np.arange(int(counts.sum())) - start[group]


def _bisect(tri: np.ndarray, longest: float) -> np.ndarray:
    """Triangles (n, 3, 3) split at the middle of their longest edge until no edge exceeds `longest`."""
    done = []
    while len(tri):
        edges = np.linalg.norm(tri - np.roll(tri, -1, axis=1), axis=2)  # edge k runs from corner k to k + 1
        k = np.argmax(edges, axis=1)
        big = edges[np.arange(len(tri)), k] > longest
        done.append(tri[~big])
        tri, k = tri[big], k[big]
        if not len(tri):
            break
        rows = np.arange(len(tri))
        a, b, c = tri[rows, k], tri[rows, (k + 1) % 3], tri[rows, (k + 2) % 3]
        m = (a + b) / 2
        tri = np.concatenate((np.stack((a, m, c), axis=1), np.stack((m, b, c), axis=1)))
    return np.concatenate(done) if done else np.zeros((0, 3, 3))


def surface_voxels(grid: Grid, triangles: np.ndarray) -> np.ndarray:
    """Flat indices of the voxels touched by triangles (n, 3, 3), found by sampling every half voxel."""
    spacing = 0.45 * grid.size
    tri = _bisect(np.asarray(triangles, dtype=float), 8 * spacing)
    if not len(tri):
        return np.zeros(0, dtype=np.int64)
    longest = np.linalg.norm(tri - np.roll(tri, -1, axis=1), axis=2).max(axis=1)
    steps = np.maximum(np.ceil(longest / spacing).astype(np.int64), 1)
    shape = np.array(grid.shape)
    found = []
    for n in np.unique(steps):
        i, j = np.meshgrid(np.arange(n + 1), np.arange(n + 1), indexing="ij")
        keep = i + j <= n
        w = np.stack((n - i[keep] - j[keep], i[keep], j[keep]), axis=1) / n
        group = tri[steps == n]
        per = max(_CHUNK // len(w), 1)
        for s in range(0, len(group), per):
            pts = np.einsum("pk,tkd->tpd", w, group[s : s + per]).reshape(-1, 3)
            ijk = np.floor((pts - grid.origin) / grid.size).astype(np.int64)
            ijk = ijk[np.all((ijk >= 0) & (ijk < shape), axis=1)]
            found.append(np.unique(np.ravel_multi_index(ijk.T, grid.shape)))
    return np.unique(np.concatenate(found))


def inside_voxels(grid: Grid, triangles: np.ndarray) -> np.ndarray:
    """Flat indices of the voxels whose centre lies inside the closed mesh `triangles` (n, 3, 3).

    A vertical line through every voxel column is intersected with the triangles and the crossings are paired.
    Columns with an odd number of crossings (the mesh is open there) are left empty.
    """
    tri = np.asarray(triangles, dtype=float)
    empty = np.zeros(0, dtype=np.int64)
    if not len(tri):
        return empty
    h = grid.size
    # column centres in voxel units, nudged so that they do not run exactly along triangle edges
    xy = (tri[:, :, :2] - grid.origin[:2]) / h - 0.5 - np.array((1.3e-5, 2.9e-5))
    lo = np.maximum(np.ceil(xy.min(axis=1)).astype(np.int64), 0)
    hi = np.minimum(np.floor(xy.max(axis=1)).astype(np.int64), np.array(grid.shape[:2]) - 1)
    a, e1, e2 = xy[:, 0], xy[:, 1] - xy[:, 0], xy[:, 2] - xy[:, 0]
    det = e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0]
    size = np.maximum(hi - lo + 1, 0)
    count = np.where(np.abs(det) > 1e-9, size[:, 0] * size[:, 1], 0)
    if not count.sum():
        return empty
    t, k = _ragged(count)
    cx = lo[t, 0] + k // size[t, 1]
    cy = lo[t, 1] + k % size[t, 1]
    px, py = cx - a[t, 0], cy - a[t, 1]
    u = (px * e2[t, 1] - py * e2[t, 0]) / det[t]
    v = (e1[t, 0] * py - e1[t, 1] * px) / det[t]
    hit = (u >= 0) & (v >= 0) & (u + v <= 1)
    if not hit.any():
        return empty
    t, u, v, cx, cy = t[hit], u[hit], v[hit], cx[hit], cy[hit]
    z = tri[t, 0, 2] + u * (tri[t, 1, 2] - tri[t, 0, 2]) + v * (tri[t, 2, 2] - tri[t, 0, 2])
    z = (z - grid.origin[2]) / h - 0.5
    column = cx * grid.shape[1] + cy
    order = np.lexsort((z, column))
    column, z = column[order], z[order]
    values, start, crossings = np.unique(column, return_index=True, return_counts=True)
    even = crossings % 2 == 0
    start, crossings, values = start[even], crossings[even], values[even]
    if not len(values):
        return empty
    g, pos = _ragged(crossings // 2)
    first = start[g] + 2 * pos
    k0 = np.maximum(np.ceil(z[first]).astype(np.int64), 0)
    k1 = np.minimum(np.floor(z[first + 1]).astype(np.int64), grid.shape[2] - 1)
    n = np.maximum(k1 - k0 + 1, 0)
    g2, pos2 = _ragged(n)
    return values[g][g2] * grid.shape[2] + k0[g2] + pos2


# --- morphology -----------------------------------------------------------------------------


def dilate(mask: np.ndarray, radius: int) -> np.ndarray:
    """Binary dilation with a cube of edge ``2 * radius + 1`` (outside the array counts as empty)."""
    out = mask.copy()
    for axis in range(mask.ndim):
        done = 0
        while done < radius:
            step = min(done + 1, radius - done)
            src = out.copy()
            front = [slice(None)] * mask.ndim
            back = [slice(None)] * mask.ndim
            front[axis], back[axis] = slice(step, None), slice(None, -step)
            out[tuple(front)] |= src[tuple(back)]
            out[tuple(back)] |= src[tuple(front)]
            done += step
    return out


def erode(mask: np.ndarray, radius: int) -> np.ndarray:
    """Binary erosion with a cube (outside the array counts as full)."""
    return ~dilate(~mask, radius)


def close(solid: np.ndarray, radius: int) -> np.ndarray:
    """Morphological closing: gaps in the solid up to ``2 * radius`` voxels wide are filled."""
    if radius <= 0:
        return solid
    return erode(dilate(solid, radius), radius) | solid


# --- connected regions ------------------------------------------------------------------------


def _merge_pairs(count: int, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Root of every node of a graph with `count` nodes and edges (a, b): pointer jumping union-find."""
    parent = np.arange(count)
    while len(a):
        pa, pb = parent[a], parent[b]
        differ = pa != pb
        if not differ.any():
            break
        a, b, pa, pb = a[differ], b[differ], pa[differ], pb[differ]
        np.minimum.at(parent, np.maximum(pa, pb), np.minimum(pa, pb))
        while True:
            jumped = parent[parent]
            if np.array_equal(jumped, parent):
                break
            parent = jumped
    return parent


def components(mask: np.ndarray) -> tuple[np.ndarray, int]:
    """6-connected components of the True voxels: (labels with -1 elsewhere, number of components)."""
    start = mask.copy()
    start[..., 1:] &= ~mask[..., :-1]
    run = (np.cumsum(start.ravel(), dtype=np.int32) - 1).reshape(mask.shape)
    n_runs = int(start.sum())
    labels = np.full(mask.shape, -1, dtype=np.int32)
    if not n_runs:
        return labels, 0
    pairs_a, pairs_b = [], []
    for axis in range(mask.ndim - 1):
        low = [slice(None)] * mask.ndim
        high = [slice(None)] * mask.ndim
        low[axis], high[axis] = slice(None, -1), slice(1, None)
        low, high = tuple(low), tuple(high)
        # two runs that overlap do so first where one of them starts
        m = mask[low] & mask[high] & (start[low] | start[high])
        pairs_a.append(run[low][m])
        pairs_b.append(run[high][m])
    root = _merge_pairs(n_runs, np.concatenate(pairs_a), np.concatenate(pairs_b))
    _ids, compact = np.unique(root, return_inverse=True)
    labels[mask] = compact.astype(np.int32)[run[mask]]
    return labels, len(_ids)


def _on_border(labels: np.ndarray) -> np.ndarray:
    """The component labels present on the faces of the grid."""
    faces = [labels.take(i, axis=a).ravel() for a in range(3) for i in (0, -1)]
    values = np.unique(np.concatenate(faces))
    return values[values >= 0]


def bounding_boxes(labels: np.ndarray, count: int) -> tuple[np.ndarray, np.ndarray]:
    """Per label 0..count-1 the lowest and highest voxel index (count, 3)."""
    lo = np.full((count, 3), np.iinfo(np.int64).max)
    hi = np.full((count, 3), -1)
    index = np.nonzero(labels >= 0)
    values = labels[index]
    for axis in range(3):
        np.minimum.at(lo[:, axis], values, index[axis])
        np.maximum.at(hi[:, axis], values, index[axis])
    return lo, hi


@dataclass
class Region:
    """One enclosed region of air.

    Attributes:
        label: Value in the label grid.
        voxels: Number of voxels.
        volume: Volume in m3 (of the voxels).
        centre: A point (m) inside the region.
        lo: Lower corner (m) of its bounding box.
        hi: Upper corner (m).
    """

    label: int
    voxels: int
    volume: float
    centre: np.ndarray
    lo: np.ndarray
    hi: np.ndarray


def _region(grid: Grid, mask_crop: np.ndarray, offset, label: int) -> Region:
    """The `Region` of a cropped mask whose first voxel is at index `offset`."""
    idx = np.argwhere(mask_crop)
    mean = idx.mean(axis=0)
    nearest = idx[np.argmin(((idx - mean) ** 2).sum(axis=1))]
    return Region(
        label,
        len(idx),
        len(idx) * grid.voxel_volume,
        grid.origin + (nearest + offset + 0.5) * grid.size,
        grid.origin + (idx.min(axis=0) + offset) * grid.size,
        grid.origin + (idx.max(axis=0) + offset + 1) * grid.size,
    )


def find_rooms(
    grid: Grid, solid: np.ndarray, min_volume: float, min_width: float
) -> tuple[np.ndarray, list[Region], list, list]:
    """Flood fill the empty voxels.

    Args:
        grid: The voxel grid.
        solid: Occupied voxels (after closing).
        min_volume: Smaller enclosed regions are not rooms (m3).
        min_width: Regions nowhere wider than this (m) are not rooms.

    Returns:
        ``(labels, rooms, small, narrow)``: the label grid (-1 solid *and* rejected regions, 0 exterior, 1.. rooms),
        the rooms as `Region`s and the rejected regions that were too small / too narrow.
    """
    comp, n = components(~solid)
    labels = np.full(solid.shape, SOLID, dtype=np.int32)
    rooms, small, narrow = [], [], []
    if not n:
        return labels, rooms, small, narrow
    sizes = np.bincount(comp[comp >= 0], minlength=n)
    outside = _on_border(comp)
    lo, hi = bounding_boxes(comp, n)
    value = np.full(n, SOLID, dtype=np.int32)
    value[outside] = EXTERIOR
    # a cube of edge 2k+1 voxels fits wherever the region is wider than the minimum
    k = max(round(min_width / grid.size) - 1, 0) // 2
    candidates = [c for c in range(n) if value[c] == SOLID and sizes[c] * grid.voxel_volume >= min(min_volume, 0.05)]
    for c in sorted(candidates, key=lambda c: (lo[c][2], lo[c][1], lo[c][0])):
        box = tuple(slice(lo[c][a], hi[c][a] + 1) for a in range(3))
        crop = comp[box] == c
        label = len(rooms) + 1
        region = _region(grid, crop, lo[c], label)
        if region.volume < min_volume:
            small.append(region)
        elif k and not erode(np.pad(crop, k + 1), k).any():
            narrow.append(region)
        else:
            value[c] = label
            rooms.append(region)
    inside = comp >= 0
    labels[inside] = value[comp[inside]]
    return labels, rooms, small, narrow


# --- growing the labels into the solid ------------------------------------------------------


def grow(labels: np.ndarray, allowed: np.ndarray, steps: int) -> np.ndarray:
    """Spread the labels (>= 0) breadth first into the voxels of `allowed` that are still -1, at most `steps` voxels.

    Where two labels arrive together the one with the higher value (a room rather than the exterior) wins.
    """
    pad = np.pad(labels, 1, constant_values=-2)
    free = np.pad(allowed, 1, constant_values=False) & (pad == SOLID)
    flat, free = pad.ravel(), free.ravel()
    offsets = (pad.shape[1] * pad.shape[2], pad.shape[2], 1)
    labelled = pad >= 0
    near = np.zeros_like(labelled)
    for axis in range(3):
        near |= np.roll(labelled, 1, axis) | np.roll(labelled, -1, axis)
    front = np.flatnonzero(free & near.ravel())
    for _ in range(steps):
        if not len(front):
            break
        best = np.full(len(front), -1, dtype=flat.dtype)
        for off in offsets:
            np.maximum(best, flat[front - off], out=best)
            np.maximum(best, flat[front + off], out=best)
        ok = best >= 0
        done = front[ok]
        flat[done] = best[ok]
        free[done] = False
        nxt = np.concatenate([done + s * off for off in offsets for s in (-1, 1)]) if len(done) else done
        front = np.unique(nxt[free[nxt]])
    return pad[1:-1, 1:-1, 1:-1].copy()


def interface_band(labels: np.ndarray, width: int) -> np.ndarray:
    """Voxels within `width` voxels of a change of label."""
    edge = np.zeros(labels.shape, dtype=bool)
    for axis in range(3):
        low = [slice(None)] * 3
        high = [slice(None)] * 3
        low[axis], high[axis] = slice(None, -1), slice(1, None)
        differ = labels[tuple(low)] != labels[tuple(high)]
        edge[tuple(low)] |= differ
        edge[tuple(high)] |= differ
    return dilate(edge, width)


# --- leaks ------------------------------------------------------------------------------------


def shortest_path(passable: np.ndarray, sources: np.ndarray, targets: np.ndarray) -> list[int]:
    """Flat indices of a shortest 6-connected path through `passable` from `sources` to `targets` ([] if none)."""
    shape = tuple(s + 2 for s in passable.shape)
    free = np.pad(passable, 1, constant_values=False).ravel()
    goal = np.pad(targets, 1, constant_values=False).ravel()
    parent = np.full(free.size, -1, dtype=np.int64)
    front = np.flatnonzero(np.pad(sources & passable, 1, constant_values=False).ravel())
    parent[front] = front
    free[front] = False
    offsets = (shape[1] * shape[2], shape[2], 1)
    end = -1
    while len(front):
        found = front[goal[front]]
        if len(found):
            end = int(found[0])
            break
        reached = []
        for off in offsets:
            for step in (-off, off):
                nxt = front + step
                ok = free[nxt]
                nxt = nxt[ok]
                parent[nxt] = front[ok]
                free[nxt] = False
                reached.append(nxt)
        front = np.concatenate(reached)
    if end < 0:
        return []
    path = [end]
    while parent[path[-1]] != path[-1]:
        path.append(int(parent[path[-1]]))
    ijk = np.stack(np.unravel_index(np.array(path[::-1]), shape), axis=-1) - 1
    return np.atleast_1d(np.ravel_multi_index(ijk.T, passable.shape)).tolist()


@dataclass
class Leak:
    """A place where a larger closing radius finds a room that the chosen one does not.

    Attributes:
        kind: "outside" (the region is connected to the exterior) or "merged" (part of another room).
        region: The region found with the large radius.
        rooms: Labels of the rooms of the normal run involved ("merged": the room containing it).
        path: Polyline (m) from the region through the gap.
        gap: A point of the path inside the gap.
    """

    kind: str
    region: Region
    rooms: list
    path: list
    gap: tuple


def _polyline(grid: Grid, flat: list) -> list[tuple]:
    """The corner points of a voxel path."""
    if not flat:
        return []
    p = np.stack(np.unravel_index(np.array(flat), grid.shape), axis=-1)
    d = np.diff(p, axis=0)
    corner = np.ones(len(p), dtype=bool)
    if len(d) > 1:
        corner[1:-1] = np.any(d[1:] != d[:-1], axis=1)
    # staircases give a corner at every voxel: keep every third one
    ids = np.flatnonzero(corner)
    if len(ids) > 12:
        ids = np.unique(np.concatenate((ids[::3], ids[-1:])))
    return [tuple(float(c) for c in grid.origin + (p[i] + 0.5) * grid.size) for i in ids]


def find_leaks(
    grid: Grid, solid: np.ndarray, labels: np.ndarray, radius: int, min_volume: float, min_width: float
) -> list[Leak]:
    """Rooms that only exist when gaps up to ``2 * radius`` voxels are closed.

    Args:
        grid: The voxel grid.
        solid: Occupied voxels without closing.
        labels: Label grid of the normal run.
        radius: Closing radius (voxels) of the probing run.
        min_volume: Minimum room volume (m3).
        min_width: Minimum room width (m).

    Returns:
        A list of `Leak`s.
    """
    wide = close(solid, radius)
    probe, rooms, _small, _narrow = find_rooms(grid, wide, min_volume, min_width)
    out: list[Leak] = []
    passable = labels >= 0
    hosts: dict[int, list] = {}
    for room in rooms:
        box = tuple(
            slice(
                round((room.lo[a] - grid.origin[a]) / grid.size),
                round((room.hi[a] - grid.origin[a]) / grid.size),
            )
            for a in range(3)
        )
        mask = probe[box] == room.label
        inner = labels[box][mask]
        counts = np.bincount(inner[inner >= 0]) if (inner >= 0).any() else np.zeros(1, dtype=int)
        main = int(np.argmax(counts))
        if counts[main] * grid.voxel_volume < 0.5 * room.volume:
            continue
        if main != EXTERIOR:
            hosts.setdefault(main, []).append((room, box, mask))
            continue
        # a real room has something above it, a notch or an open yard has not
        columns = np.argwhere(mask.any(axis=2))
        top = mask.shape[2] - 1 - np.argmax(mask[:, :, ::-1], axis=2)
        above = solid[box[0], box[1], :]
        z = np.arange(grid.shape[2])
        i, j = columns[:, 0], columns[:, 1]
        covered = (above[i, j] & (z[None, :] > (top[i, j] + box[2].start)[:, None])).any(axis=1)
        if covered.mean() < 0.8:
            continue
        sources = np.zeros(grid.shape, dtype=bool)
        sources[box] = mask & (labels[box] == EXTERIOR)
        centre = np.zeros(grid.shape, dtype=bool)
        ijk = tuple(np.floor((room.centre - grid.origin) / grid.size).astype(int))
        centre[ijk] = True
        start = centre if (centre & passable).any() else sources
        path = shortest_path(labels == EXTERIOR, start, (probe == EXTERIOR))
        out.append(_leak("outside", grid, room, [], path, wide))
    for label, found in hosts.items():
        if len(found) < 2:
            continue
        found.sort(key=lambda t: -t[0].volume)
        first = np.zeros(grid.shape, dtype=bool)
        first[found[0][1]] = found[0][2]
        for room, box, mask in found[1:]:
            other = np.zeros(grid.shape, dtype=bool)
            other[box] = mask
            path = shortest_path(labels == label, other, first)
            out.append(_leak("merged", grid, room, [label], path, wide))
    return out


def _leak(kind, grid, room, rooms, flat, wide) -> Leak:
    """A `Leak` from a voxel path; the gap is the middle of the stretch that the wide closing fills."""
    filled = wide.ravel()
    blocked = [i for i in flat if filled[i]]
    gap = grid.centres(blocked[len(blocked) // 2]) if blocked else room.centre
    return Leak(kind, room, rooms, _polyline(grid, flat), tuple(float(c) for c in gap))
