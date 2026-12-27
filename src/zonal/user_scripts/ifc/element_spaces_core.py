"""Rooms from building element meshes (numpy only, no ifcopenshell, no openstudio).

1. `element_spaces_voxels`: the enclosed air regions of the voxelised elements are the rooms; a wider closing radius
   finds the places where a room leaks.
2. `element_spaces_cells`: the element planes cut space into convex cells that take the voxel labels; the faces
   between different labels are the room surfaces, exactly on the element planes.
3. `core.geom.volume_core` (the cell detection of Create Spaces From Mesh) checks that those surfaces enclose one volume
   per room.

Then openings are projected onto the surfaces, and surfaces get the element they run through.
"""

from __future__ import annotations

import itertools
import math
from collections import Counter
from collections.abc import Callable, Collection
from dataclasses import dataclass, field

import numpy as np

from ...core.geom import geometry as G
from ...core.geom import tools_geometry as TG
from ...core.geom.volume_core import split_into_cells
from . import element_spaces_cells as cells
from . import element_spaces_voxels as vox
from .geom import inset_within

# kinds of bounding elements, the later ones own a voxel shared with an earlier one
KINDS = ("virtual", "proxy", "column", "filling", "curtain", "wall", "slab", "roof")
MAX_SAMPLES = 1_200_000  # voxels steering the cuts
VERIFY_LIMIT = 8000  # more polygons than this: the volume_core check is skipped
SUB_MARGIN = 0.01  # m between a sub surface and the border of its surface
MIN_SUB_AREA = 0.05  # m2
SLIVER = 0.012  # m: surfaces are only checked to close up to this size (EnergyPlus merges vertices within 1 cm)


@dataclass
class Element:
    """A bounding element.

    Attributes:
        key: Any identifier (the IFC entity id).
        kind: One of `KINDS`.
        verts: Vertices (n, 3) in metres.
        tris: Triangles (m, 3).
        planes: Whether it offers planes (False for the solids that only close an opening).
        within: ``(normal, lowest, highest)``: only the part between these two planes is solid.
    """

    key: int
    kind: str
    verts: np.ndarray
    tris: np.ndarray
    planes: bool = True
    within: tuple | None = None


def barrier(host: Element, verts: np.ndarray, tris: np.ndarray) -> Element:
    """The solid closing an opening of `host`: the opening (or filling) cut down to the thickness of the host.

    Opening solids often reach far beyond the wall they cut.
    """
    pairs = cells.paired_faces(cells.element_faces(host.verts, host.tris))
    within = None
    if pairs:
        normal = max(pairs, key=lambda p: min(p[1].area, p[2].area))[1].normal
        along = host.verts @ normal
        within = (normal, float(along.min()), float(along.max()))
    return Element(host.key, host.kind, verts, tris, planes=False, within=within)


# --- detailed elements as boxes ----------------------------------------------------------------

DETAIL_KINDS = ("proxy", "column", "filling", "curtain")  # kinds that may be replaced by a box
DETAIL_VERTS = 128  # more vertices than this: detailed
BOX_FIT = 0.75  # the mesh has to fill this share of its box
MIN_BOX = 0.01  # m: thinnest box
# triangles of a box whose corner k is (k >> 2 & 1, k >> 1 & 1, k & 1) in its axes, outward for a right handed frame
_BOX_TRIS = np.array(
    [
        t
        for q in ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3))
        for t in ((q[0], q[1], q[2]), (q[0], q[2], q[3]))
    ],
    dtype=np.int64,
)


def mesh_volume(verts: np.ndarray, tris: np.ndarray) -> float:
    """Enclosed volume of a closed triangle mesh (either winding; meaningless for open meshes)."""
    p = np.asarray(verts, dtype=float)[np.asarray(tris, dtype=np.int64)]
    if not len(p):
        return 0.0
    p = p - p.reshape(-1, 3).mean(axis=0)
    return abs(float(np.einsum("ij,ij->i", p[:, 0], np.cross(p[:, 1], p[:, 2])).sum()) / 6.0)


def _box_axes(verts: np.ndarray, tris: np.ndarray) -> np.ndarray:
    """Right handed axes (rows) of an oriented box: the normals of the largest faces (like the exterior shell
    extractor of IfcOpenShell), else the principal directions of the vertices."""
    faces = cells.element_faces(verts, tris)
    a = faces[0].normal if faces else np.array((0.0, 0.0, 1.0))
    b = next((f.normal for f in faces[1:] if abs(float(f.normal @ a)) < 0.2), None)
    if b is None:
        q = verts - verts.mean(axis=0)
        q = q - np.outer(q @ a, a)
        _w, vectors = np.linalg.eigh(q.T @ q)
        b = vectors[:, -1]
    b = b - (b @ a) * a
    if np.linalg.norm(b) < 1e-9:
        b = np.cross(a, (1.0, 0.0, 0.0) if abs(a[0]) < 0.9 else (0.0, 1.0, 0.0))
    b = b / np.linalg.norm(b)
    return np.array((a, b, np.cross(a, b)))


def oriented_box(verts: np.ndarray, tris: np.ndarray, min_thickness: float = MIN_BOX):
    """``(verts (8, 3), tris (12, 3), volume)``: the smaller of the oriented and the axis aligned bounding box."""
    v = np.asarray(verts, dtype=float)
    best = None
    for axes in (_box_axes(v, np.asarray(tris)), np.eye(3)):
        local = v @ axes.T
        lo, hi = local.min(axis=0), local.max(axis=0)
        grow = np.maximum(min_thickness - (hi - lo), 0.0) / 2
        lo, hi = lo - grow, hi + grow
        volume = float(np.prod(hi - lo))
        if best is None or volume < best[2] * 0.999:
            corners = np.array([[(hi if k >> s & 1 else lo)[a] for a, s in ((0, 2), (1, 1), (2, 0))] for k in range(8)])
            best = (corners @ axes, _BOX_TRIS.copy(), volume)
    return best


def box_stand_in(element: Element) -> Element | None:
    """A box in place of a detailed element (many vertices) that fills most of its box, None to keep it.

    Furniture like proxies, round or profiled columns, mullions and detailed doors and windows slow the voxels
    down and offer no useful planes. The solids closing openings (``planes=False``) are boxed regardless of the
    fit: they only seal the opening and are cut to the wall thickness anyway.
    """
    if len(element.verts) <= DETAIL_VERTS or element.kind == "virtual":
        return None
    if element.planes and element.kind not in DETAIL_KINDS:
        return None
    verts, tris, volume = oriented_box(element.verts, element.tris)
    if element.planes and mesh_volume(element.verts, element.tris) < BOX_FIT * volume:
        return None
    return Element(element.key, element.kind, verts, tris, element.planes, element.within)


def simplify_elements(elements: list) -> tuple[list, int]:
    """``(elements with detailed ones boxed, number boxed)``."""
    out, boxed = [], 0
    for e in elements:
        box = box_stand_in(e)
        boxed += box is not None
        out.append(box or e)
    return out, boxed


# --- exterior elements -------------------------------------------------------------------------

EXTERIOR_SHARE = 0.15  # an element with this share of its voxels next to the outside air is exterior


def exterior_exposure(elements: list, owner: np.ndarray, labels: np.ndarray, radius: int) -> dict:
    """Element key -> share of its voxels that touch the outside air (the flood fill's exterior region).

    The voxel counterpart of the exterior element detection of the voxelization toolkit: an exterior wall has
    one side in the outside air (about a third to a half of its voxels), a floor slab only its edge.

    Args:
        elements: The voxelised elements (`owner` indexes them); entries with the same key are summed.
        owner: Element index per voxel, -1 for none.
        labels: Room labels of the closed grid (0 = exterior).
        radius: Closing radius: the outside air may stop this many voxels short of an element.
    """
    band = vox.dilate(labels == vox.EXTERIOR, radius + 1).ravel()
    flat = owner.ravel()
    mine = flat >= 0
    total = np.bincount(flat[mine], minlength=len(elements))
    exposed = np.bincount(flat[mine & band], minlength=len(elements))
    sums: dict = {}
    for i, e in enumerate(elements):
        t, x = sums.get(e.key, (0, 0))
        sums[e.key] = (t + int(total[i]), x + int(exposed[i]))
    return {k: x / t for k, (t, x) in sums.items() if t}


def exterior_keys(result, share: float = EXTERIOR_SHARE) -> set:
    """Keys of the elements `reconstruct` found at the outside."""
    return {k for k, f in result.exposure.items() if f >= share}


@dataclass
class Opening:
    """A window or door to turn into sub surfaces.

    Attributes:
        key: Identifier of the filling element.
        kind: "window" or "door".
        verts: Vertices (n, 3) of the opening (or filling) solid.
        host: Key of the element it voids, None if unknown.
    """

    key: int
    kind: str
    verts: np.ndarray
    host: int | None = None


@dataclass
class Options:
    """Settings of `reconstruct`; lengths in metres, volumes in m3."""

    mid: bool = True  # mid surfaces, else the inner faces
    voxel: float = 0.1
    max_voxels: int = 100_000_000
    gap: float = 0.05  # gaps this wide are sealed
    leak_gap: float = 1.5  # look for leaks through gaps up to this width (0: off)
    min_volume: float = 1.0
    min_width: float = 0.4
    snap: float = 0.03  # planes closer than this are one plane
    simplify: bool = True  # detailed proxies, columns, curtain parts and fillings become boxes
    split: bool = True  # buildings far apart get a grid each (one grid around all of them is mostly empty air)
    approximate: bool = False
    verify: bool = True


@dataclass
class Room:
    """One room.

    Attributes:
        label: Number in the voxel labels (1..).
        region: Its air region.
        voxel_volume: Volume of the voxels assigned to it (walls included up to the middle in mid mode).
        volume: Volume enclosed by its surfaces.
        status: "ok", "check" (volume differs from the voxels, or approximated) or "failed" (no closed shell).
        notes: What is wrong with it.
    """

    label: int
    region: vox.Region
    voxel_volume: float = 0.0
    volume: float = 0.0
    status: str = "ok"
    notes: list = field(default_factory=list)

    @property
    def floor_level(self) -> float:
        """Lowest point of its air."""
        return float(self.region.lo[2])


@dataclass
class Surface:
    """One planar surface of a room.

    Attributes:
        room: Room label.
        polygon: Vertex loop, counter-clockwise seen from outside the room.
        side: What is behind it: "room" (shared surface), "exterior", "interior" (a room across a wall that is not
            shared: inner faces mode, or a failed room) or "solid".
        other: Label of the room behind it, 0 if none.
        partner: Index of the coincident surface of that room, None.
        element: Key of the element it runs through, None.
        virtual: That element is an IfcVirtualElement.
        approximate: Its plane was not taken from an element.
    """

    room: int
    polygon: list
    side: str = "exterior"
    other: int = 0
    partner: int | None = None
    element: int | None = None
    virtual: bool = False
    approximate: bool = False

    @property
    def normal(self) -> np.ndarray:
        """Unit normal pointing out of the room."""
        return np.array(G.polygon_normal_unit(self.polygon))


@dataclass
class SubSurface:
    """A window or door piece on `surfaces[parent]`, mirrored by `subs[partner]` on a shared surface."""

    parent: int
    polygon: list
    key: int
    kind: str
    partner: int | None = None


@dataclass
class Result:
    """What `reconstruct` found."""

    rooms: list = field(default_factory=list)
    surfaces: list = field(default_factory=list)
    leaks: list = field(default_factory=list)
    small: list = field(default_factory=list)  # rejected regions
    narrow: list = field(default_factory=list)
    eaten: list = field(default_factory=list)  # rooms the gap closing destroyed
    warnings: list = field(default_factory=list)
    stats: dict = field(default_factory=dict)
    grid: vox.Grid | None = None
    air: np.ndarray | None = None  # room labels of the air voxels
    host_normals: dict = field(default_factory=dict)  # element key -> normal of its largest mid surface
    exposure: dict = field(default_factory=dict)  # element key -> share of its voxels at the outside air


def point_text(p) -> str:
    """A point for a message."""
    return "({:.1f}, {:.1f}, {:.1f})".format(*p)


# --- voxels --------------------------------------------------------------------------------


def _voxelise(elements, options: Options):
    """(grid, owner element index per voxel or -1, voxels whose centre is inside a solid)."""
    lo = np.min([e.verts.min(axis=0) for e in elements], axis=0)
    hi = np.max([e.verts.max(axis=0) for e in elements], axis=0)
    pad = max(options.gap, options.leak_gap) + 4 * options.voxel
    grid = vox.make_grid(lo, hi, options.voxel, pad, options.max_voxels)
    owner = np.full(grid.shape, -1, dtype=np.int32)
    centre = np.zeros(grid.shape, dtype=bool)
    # barriers first: where they coincide with an element, that element owns the voxel
    order = sorted(range(len(elements)), key=lambda i: (elements[i].planes, KINDS.index(elements[i].kind)))
    for i in order:
        e = elements[i]
        triangles = e.verts[e.tris]
        shell = _cut(grid, vox.surface_voxels(grid, triangles), e.within)
        owner.ravel()[shell] = i
        if e.kind != "virtual":
            inside = _cut(grid, vox.inside_voxels(grid, triangles), e.within)
            owner.ravel()[inside] = i
            centre.ravel()[inside] = True
    return grid, owner, centre


def _cut(grid, flat: np.ndarray, within) -> np.ndarray:
    """The voxels (flat indices) whose centre lies between the planes of `within`."""
    if within is None or not len(flat):
        return flat
    normal, lo, hi = within
    along = grid.centres(flat) @ normal
    return flat[(along >= lo - 0.5 * grid.size) & (along <= hi + 0.5 * grid.size)]


def _radius(width: float, size: float) -> int:
    """Closing radius in voxels that seals gaps of `width` metres."""
    return max(math.ceil(width / (2 * size) - 1e-6), 0)


def _eaten(grid, solid, labels, options) -> list:
    """Rooms that exist without gap closing but are mostly filled by it."""
    _labels, rooms, _small, _narrow = vox.find_rooms(grid, solid, options.min_volume, options.min_width)
    out = []
    for room in rooms:
        mine = _labels == room.label
        if np.count_nonzero(labels[mine] == vox.SOLID) > 0.5 * room.voxels:
            out.append(room)
    return out


# --- surfaces ------------------------------------------------------------------------------


def surface_points(polygon, count: int = 64) -> np.ndarray:
    """Deterministic sample points spread over a planar polygon."""
    p = np.asarray(polygon, dtype=float)
    o, u, v = p[0], *(np.array(a) for a in TG.basis(G.polygon_normal_unit(polygon)))
    q = np.stack(((p - o) @ u, (p - o) @ v), axis=1)
    lo, hi = q.min(axis=0), q.max(axis=0)
    n = math.ceil(math.sqrt(count))
    gx, gy = np.meshgrid(*(lo[a] + (np.arange(n) + 0.5) / n * (hi[a] - lo[a]) for a in range(2)))
    pts = np.stack((gx.ravel(), gy.ravel()), axis=1)
    inside = np.zeros(len(pts), dtype=bool)
    for a, b in zip(q, np.roll(q, -1, axis=0)):
        if a[1] == b[1]:
            continue
        crosses = (a[1] > pts[:, 1]) != (b[1] > pts[:, 1])
        x = a[0] + (pts[:, 1] - a[1]) / (b[1] - a[1]) * (b[0] - a[0])
        inside ^= crosses & (pts[:, 0] < x)
    pts = pts[inside]
    if not len(pts):
        pts = np.array([TG.interior_point([tuple(x) for x in q])])
    return o + pts[:, :1] * u + pts[:, 1:] * v


def _behind(surface: Surface, grid, air, solid) -> tuple[str, int]:
    """What lies across the wall of a surface: ("exterior" | "interior" | "solid", room label)."""
    points = surface_points(surface.polygon, 36)
    n = surface.normal
    found = np.full(len(points), -1)
    steps = np.arange(0.5 * grid.size, cells.MAX_THICKNESS + 0.5, 0.5 * grid.size)
    for step in steps:
        q = points + n * step
        values = grid.lookup(air, q, 0)
        blocked = grid.lookup(solid, q, False)
        new = (found < 0) & ~blocked & (values != surface.room) & (values >= 0)
        found[new] = values[new]
    hits = found[found >= 0]
    if not len(hits):
        return "solid", 0
    values, counts = np.unique(hits, return_counts=True)
    label = int(values[np.argmax(counts)])
    return ("interior", label) if label else ("exterior", 0)


def _owner_of(surface: Surface, grid, owner, mid: bool) -> int:
    """Index of the element a surface runs through (mid) or lies on (inner faces), -1 if none."""
    points = surface_points(surface.polygon)
    n = surface.normal
    offsets = (0.0, 0.7, -0.7, 1.5, -1.5) if mid else (0.5, 1.2, 2.0)
    found = np.full(len(points), -1, dtype=np.int32)
    for k in offsets:
        values = grid.lookup(owner, points + n * (k * grid.size), -1)
        found = np.where(found < 0, values, found)
    found = found[found >= 0]
    if len(found) < 0.2 * len(points):
        return -1
    return int(np.bincount(found).argmax())


def _verify(result: Result, surfaces: list) -> dict:
    """Compare the rooms with the cells `volume_core.split_into_cells` finds in their surfaces."""
    unique = [s for i, s in enumerate(surfaces) if s.partner is None or s.partner > i]
    if len(unique) > VERIFY_LIMIT:
        return {"verified": None}
    points = [p for s in unique for p in s.polygon]
    faces, at = [], 0
    for s in unique:
        faces.append(list(range(at, at + len(s.polygon))))
        at += len(s.polygon)
    found = [c for c in split_into_cells(points, faces, 2e-3, keep_open=False)]
    volumes = [cells.shell_check(c["polys"])[1] for c in found]
    centres = [np.mean([p for poly in c["polys"] for p in poly], axis=0) for c in found]
    missing = []
    free = set(range(len(found)))
    for room in result.rooms:
        if room.status == "failed":
            continue
        mine = np.mean([p for s in surfaces if s.room == room.label for p in s.polygon], axis=0)
        fits = [k for k in free if abs(volumes[k] - room.volume) <= 0.02 * room.volume + 0.05]
        if fits:
            free.remove(min(fits, key=lambda k: float(np.linalg.norm(centres[k] - mine))))
        else:
            missing.append(room.label)
    for room in result.rooms:
        if room.label in missing:
            room.status = "check"
            room.notes.append("the cell detection does not find this room as one closed volume")
    rooms = sum(r.status != "failed" for r in result.rooms)
    return {"verified": rooms - len(missing), "cells": len(found), "unmatched": missing}


def reconstruct_group(
    elements: list, options: Options, progress: Callable[[float, str], None] = lambda fraction, text: None
) -> Result:
    """Find the rooms enclosed by `elements` (one connected group) and their surfaces.

    Args:
        elements: `Element`s; their meshes may overlap, intersect or be open.
        options: See `Options`.
        progress: Called with a fraction and a text.
    """
    result = Result()
    if not elements:
        result.warnings.append("No bounding elements")
        return result
    boxed = 0
    if options.simplify:
        elements, boxed = simplify_elements(elements)
    progress(0.05, "voxels")
    grid, owner, centre = _voxelise(elements, options)
    result.grid = grid
    if grid.size > options.voxel * 1.001:
        result.warnings.append(
            f"The model is too large for {options.voxel:.3f} m voxels (limit {options.max_voxels / 1e6:.0f} million "
            f"voxels): {grid.size:.3f} m used. Raise Max Voxels (about {math.prod(grid.shape) * 40 / 2**30:.1f} GB "
            f"memory at {options.max_voxels / 1e6:.0f} million) for finer rooms"
        )
    solid = owner >= 0
    radius = _radius(options.gap, grid.size)
    closed = vox.close(solid, radius)
    progress(0.2, "flood fill")
    labels, rooms, small, narrow = vox.find_rooms(grid, closed, options.min_volume, options.min_width)
    result.small, result.narrow, result.air = small, narrow, labels
    result.stats = {
        "voxel": grid.size,
        "voxels": math.prod(grid.shape),
        "closing": radius,
        "flood": len(rooms),
        "boxed": boxed,
    }
    result.exposure = exterior_exposure(elements, owner, labels, radius)
    if radius:
        result.eaten = _eaten(grid, solid, labels, options)
    wide = _radius(options.leak_gap, grid.size)
    if wide > radius:
        progress(0.3, "leaks")
        result.leaks = vox.find_leaks(grid, solid, labels, wide, options.min_volume, options.min_width)
    if not rooms:
        return result

    progress(0.4, "planes")
    candidates = []
    for e in elements:
        if not e.planes:
            continue
        faces = cells.element_faces(e.verts, e.tris)
        made = cells.element_candidates(faces, options.mid, e.kind == "virtual")
        candidates += made
        if made and made[0].tier == 1:
            result.host_normals[e.key] = max((c for c in made if c.tier == 1), key=lambda c: c.weight).normal
    planes = cells.Planes(candidates, options.snap)

    # voxel labels: rooms back into what closing and the surface voxels took, then (mid) into the elements
    final = vox.grow(labels, ~centre, radius + 2)
    if options.mid:
        final = vox.grow(final, np.ones(final.shape, dtype=bool), int(cells.MAX_THICKNESS / grid.size) + 1)
    final[final < 0] = vox.EXTERIOR
    air = labels >= 0
    solid_weight = 0.35 if options.mid else 1.0
    index = np.flatnonzero(vox.interface_band(final, 3))
    factor = 1.0
    if len(index) > MAX_SAMPLES:
        factor = len(index) / MAX_SAMPLES
        index = np.sort(np.random.default_rng(0).choice(index, MAX_SAMPLES, replace=False))
    is_air = air.ravel()[index]
    weights = np.where(is_air, 1.0, solid_weight) * grid.voxel_volume * factor

    def label_at(points):
        """Labels, weights and air flags of arbitrary points."""
        inside = grid.lookup(air, points, True)
        return grid.lookup(final, points, 0), np.where(inside, 1.0, solid_weight), inside

    progress(0.5, "cells")
    settings = cells.Settings(voxel=grid.size, approximate=options.approximate)
    lo = grid.origin + 0.5 * grid.size
    hi = grid.origin + (np.array(grid.shape) - 0.5) * grid.size
    leaves, truncated = cells.partition(
        planes, lo, hi, grid.centres(index), final.ravel()[index], weights, is_air, label_at, settings
    )
    if truncated:
        result.warnings.append("Too many cells: some rooms are not fully separated")
    progress(0.75, "surfaces")
    links = cells.contacts(planes, leaves)
    detached = cells.remove_fragments(leaves, links, options.min_volume)
    bounds = cells.boundaries(planes, leaves, links)
    result.stats.update(planes=len(planes), cells=len(leaves), approximate_planes=len(planes.approximate))

    sizes = np.bincount(final.ravel(), minlength=len(rooms) + 1)
    surfaces: list[Surface] = []
    for region in rooms:
        r = region.label
        room = Room(r, region, voxel_volume=float(sizes[r]) * grid.voxel_volume)
        mine = []
        for b in bounds:
            if r == b.below:
                mine.append(Surface(r, b.polygon, other=b.above, approximate=b.approximate))
            elif r == b.above:
                mine.append(Surface(r, b.polygon[::-1], other=b.below, approximate=b.approximate))
        is_closed, room.volume = cells.shell_check([s.polygon for s in mine], SLIVER)
        ratio = room.volume / max(room.voxel_volume, 1e-9)
        mixed = sum(v for leaf in leaves if leaf.label == r for v in leaf.mixed.values())
        lost = sum(leaf.mixed.get(r, 0.0) for leaf in leaves if leaf.label != r)
        if not mine or not is_closed or room.volume <= 0 or not 0.5 <= ratio <= 2.0:
            room.status = "failed"
            room.notes.append(
                "its elements give no plane that separates it"
                if not mine
                else "its surfaces do not close"
                if not is_closed
                else f"the planes give {room.volume:.1f} m3 where the voxels give {room.voxel_volume:.1f} m3"
            )
        else:
            if not 0.85 <= ratio <= 1.18:
                room.status = "check"
                room.notes.append(f"volume {room.volume:.1f} m3, voxels {room.voxel_volume:.1f} m3")
            if max(mixed, lost) > max(0.5, 0.05 * room.voxel_volume):
                room.status = "check"
                room.notes.append(
                    f"{max(mixed, lost):.1f} m3 could not be separated from a neighbour by element planes"
                )
            if any(s.approximate for s in mine):
                room.status = "check"
                room.notes.append("has surfaces approximated from voxels")
        if any(label == r for label, _v in detached):
            room.status = "failed" if room.status == "failed" else "check"
            room.notes.append("consists of separate parts")
        result.rooms.append(room)
        if room.status != "failed":
            surfaces += mine

    good = {r.label for r in result.rooms if r.status != "failed"}
    by_key: dict = {}
    for i, s in enumerate(surfaces):
        if s.other and s.other in good:
            by_key[s.room, s.other, _loop_key(s.polygon)] = i
    for i, s in enumerate(surfaces):
        if s.other and s.other in good:
            s.side = "room"
            s.partner = by_key.get((s.other, s.room, _loop_key(s.polygon)))
        elif s.other:
            s.side = "interior"
        elif not options.mid:
            s.side, s.other = _behind(s, grid, labels, closed)
        if s.partner is not None and s.partner < i:  # both sides of a shared surface belong to one element
            s.element, s.virtual = surfaces[s.partner].element, surfaces[s.partner].virtual
            continue
        k = _owner_of(s, grid, owner, options.mid)
        if k >= 0:
            s.element = elements[k].key
            s.virtual = elements[k].kind == "virtual"
    result.surfaces = surfaces
    if options.verify and surfaces:
        progress(0.85, "check")
        result.stats.update(_verify(result, surfaces))
    return result


GROUP_CELL = 4.0  # m: elements sharing a cell of this size are joined (so groups are at least this far apart)


def split_groups(elements: list, margin: float) -> list[list]:
    """Group the elements into clusters whose boxes (grown by `margin`) touch, largest first.

    Separate buildings land in separate groups; every group gets a grid of its own. Elements are put into the cells
    of a coarse grid their grown box covers, and elements sharing a cell are joined (union find), so this is linear
    in the number of elements however many overlap.
    """
    n = len(elements)
    if n < 2:
        return [list(elements)] if n else []
    lo = np.array([e.verts.min(axis=0) for e in elements]) - margin
    hi = np.array([e.verts.max(axis=0) for e in elements]) + margin
    first = np.floor(lo / GROUP_CELL).astype(np.int64)
    last = np.floor(hi / GROUP_CELL).astype(np.int64)
    parent = list(range(n))

    def find(i: int) -> int:
        """Root of the set of `i` (with path halving)."""
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    owner: dict = {}
    for i in range(n):
        for cell in itertools.product(*(range(a, b + 1) for a, b in zip(first[i], last[i]))):
            j = owner.setdefault(cell, i)
            if j != i:
                parent[find(i)] = find(j)
    groups: dict = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(elements[i])
    return sorted(groups.values(), key=len, reverse=True)


_SUMMED = ("voxels", "flood", "boxed", "planes", "cells", "approximate_planes")


def merge_results(parts: list) -> Result:
    """One `Result` from the results of separate groups: labels, surface partners and statistics are renumbered."""
    out = Result()
    label_at = surface_at = 0
    verified: list = []
    for r in parts:
        top = max((room.label for room in r.rooms), default=0)
        for room in r.rooms:
            room.label += label_at
            room.region.label += label_at
        for sf in r.surfaces:
            sf.room += label_at
            if sf.other:
                sf.other += label_at
            if sf.partner is not None:
                sf.partner += surface_at
        for leak in r.leaks:
            leak.rooms = [k + label_at for k in leak.rooms]
        out.rooms += r.rooms
        out.surfaces += r.surfaces
        out.leaks += r.leaks
        out.small += r.small
        out.narrow += r.narrow
        out.eaten += r.eaten
        out.warnings += [w for w in r.warnings if w not in out.warnings]
        out.host_normals.update(r.host_normals)
        for key, share in r.exposure.items():
            out.exposure[key] = max(share, out.exposure.get(key, 0.0))
        for key in _SUMMED:
            if key in r.stats:
                out.stats[key] = out.stats.get(key, 0) + r.stats[key]
        out.stats["voxel"] = max(out.stats.get("voxel", 0.0), r.stats.get("voxel", 0.0))
        out.stats["closing"] = max(out.stats.get("closing", 0), r.stats.get("closing", 0))
        if "verified" in r.stats:
            verified.append(r.stats["verified"])
        label_at += top
        surface_at += len(r.surfaces)
    if verified:
        out.stats["verified"] = None if None in verified else sum(verified)
    out.stats["groups"] = len(parts)
    return out


def reconstruct(
    elements: list, options: Options, progress: Callable[[float, str], None] = lambda fraction, text: None
) -> Result:
    """Find the rooms enclosed by `elements` and their surfaces, one group of connected elements at a time.

    Args:
        elements: `Element`s; their meshes may overlap, intersect or be open.
        options: See `Options`.
        progress: Called with a fraction and a text.
    """
    if not elements:
        return reconstruct_group(elements, options, progress)
    margin = max(options.gap, options.leak_gap) + 4 * options.voxel
    groups = split_groups(elements, margin) if options.split else [list(elements)]
    if len(groups) == 1:
        return reconstruct_group(groups[0], options, progress)
    total = sum(len(g) for g in groups)
    done = 0
    parts = []
    for k, group in enumerate(groups, 1):
        start = done / total
        share = len(group) / total
        parts.append(
            reconstruct_group(
                group,
                options,
                lambda fraction, text, start=start, share=share, k=k: progress(
                    start + fraction * share, f"{text} (group {k} of {len(groups)})"
                ),
            )
        )
        done += len(group)
    return merge_results(parts)


def _loop_key(polygon) -> tuple:
    """The vertex set of a polygon, to find its mirror image."""
    return tuple(sorted(tuple(round(c, 5) for c in p) for p in polygon))


# --- openings ------------------------------------------------------------------------------


def convex_hull(points: np.ndarray) -> list[tuple]:
    """Counter-clockwise convex hull of 2D points (monotone chain)."""
    pts = sorted({(round(float(x), 5), round(float(y), 5)) for x, y in points})
    if len(pts) < 3:
        return pts

    def half(seq):
        """One half of the hull."""
        out: list = []
        for p in seq:
            while (
                len(out) > 1
                and ((out[-1][0] - out[-2][0]) * (p[1] - out[-2][1]) - (out[-1][1] - out[-2][1]) * (p[0] - out[-2][0]))
                <= 1e-9
            ):
                out.pop()
            out.append(p)
        return out[:-1]

    return half(pts) + half(pts[::-1])


def _outline(points: np.ndarray) -> list[tuple]:
    """A rectangle (u horizontal) for the 2D vertices of an opening.

    EnergyPlus accepts sub surfaces with three or four vertices. Round or arched outlines become the rectangle of the
    same proportions and the area of their convex hull.
    """
    hull = convex_hull(points)
    if len(hull) < 3:
        return []
    lo, hi = points.min(axis=0), points.max(axis=0)
    box = float(np.prod(hi - lo))
    if box <= 0:
        return []
    scale = min(math.sqrt(abs(TG.area2d(hull)) / box), 1.0)
    if scale > 0.98:
        scale = 1.0
    middle, half = (lo + hi) / 2, (hi - lo) / 2 * scale
    (x0, y0), (x1, y1) = middle - half, middle + half
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def ear_clip(polygon: list) -> list[tuple]:
    """Index triangles of a simple counter-clockwise 2D polygon."""
    ids, out = list(range(len(polygon))), []

    def turn(a, b, c):
        """Twice the signed area of the triangle."""
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    while len(ids) > 3:
        for k, j in enumerate(ids):
            i, m = ids[k - 1], ids[(k + 1) % len(ids)]
            a, b, c = polygon[i], polygon[j], polygon[m]
            if turn(a, b, c) <= 1e-12:
                continue
            if any(
                min(turn(a, b, polygon[o]), turn(b, c, polygon[o]), turn(c, a, polygon[o])) >= -1e-12
                for o in ids
                if o not in (i, j, m)
            ):
                continue
            out.append((i, j, m))
            ids.pop(k)
            break
        else:
            break
    return [*out, tuple(ids[:3])]


def split_fenestration(polygon: list) -> list[list]:
    """A sub surface as polygons of at most four vertices (EnergyPlus' limit)."""
    if len(polygon) <= 4:
        return [polygon]
    n = G.polygon_normal_unit(polygon)
    u, v = TG.basis(n)
    flat = TG.to2d(polygon, polygon[0], u, v)
    if TG.is_convex(flat):
        parts = [[polygon[0], *polygon[i : i + 3]] for i in range(1, len(polygon) - 1, 2)]
    else:
        parts = [[polygon[i] for i in tri] for tri in ear_clip(flat)]
    return [p for p in parts if G.polygon_area(p) > 1e-3]


def _project(verts: np.ndarray, surface: Surface):
    """The pieces of the surface covered by the opening's outline on its plane."""
    n = surface.normal
    o = np.asarray(surface.polygon[0], dtype=float)
    up = np.array((0.0, 0.0, 1.0)) if abs(n[2]) < 0.99 else np.array((0.0, 1.0, 0.0))
    u = np.cross(up, n)
    u /= np.linalg.norm(u)
    v = np.cross(n, u)
    outline = _outline(np.stack(((verts - o) @ u, (verts - o) @ v), axis=1))
    if not outline:
        return []
    own = np.asarray(surface.polygon, dtype=float) - o
    own = np.stack((own @ u, own @ v), axis=1)
    if np.any(own.max(axis=0) <= np.min(outline, axis=0)) or np.any(own.min(axis=0) >= np.max(outline, axis=0)):
        return []  # apart: the boolean split is not needed
    facing = [tuple(o + a * u + b * v) for a, b in outline][::-1]
    res = TG.split_overlap(surface.polygon, facing, 1e-3, MIN_SUB_AREA / 5)
    return res["and_a"] if res else []


def place_openings(
    result: Result, openings: list, excluded: Collection[int] = (), interior: bool = True
) -> tuple[list, dict]:
    """Project each opening onto the nearest surfaces parallel to it.

    Args:
        result: The reconstruction.
        openings: `Opening`s.
        excluded: Indices of surfaces that cannot have sub surfaces (ground contact).
        interior: Also make the sub surfaces between two rooms (on both sides).

    Returns:
        ``(sub surfaces, {reason: [keys]})`` of the openings that could not be placed.
    """
    subs: list[SubSurface] = []
    missed: dict = {}
    surfaces = result.surfaces
    if not surfaces:
        return subs, {"no surface": [o.key for o in openings]} if openings else {}
    normals = np.array([s.normal for s in surfaces])
    points = np.array([s.polygon[0] for s in surfaces])
    lows = np.array([np.min(s.polygon, axis=0) for s in surfaces])
    highs = np.array([np.max(s.polygon, axis=0) for s in surfaces])
    taken: dict = {}
    for opening in openings:
        v = np.asarray(opening.verts, dtype=float)
        centre = (v.min(axis=0) + v.max(axis=0)) / 2
        near = np.all(lows <= v.max(axis=0) + 0.9, axis=1) & np.all(highs >= v.min(axis=0) - 0.9, axis=1)
        if not near.any():
            missed.setdefault("no surface nearby", []).append(opening.key)
            continue
        extents = np.ptp(v @ normals.T, axis=0)
        t = result.host_normals.get(opening.host)
        if t is None:
            ids = np.nonzero(near)[0]
            t = normals[ids[np.argmin(extents[ids])]]
        distance = np.abs(np.einsum("ij,ij->i", centre - points, normals))
        near &= (np.abs(normals @ t) > 0.95) & (distance <= extents / 2 + 0.6)
        hits = []
        for i in np.nonzero(near)[0].tolist():
            pieces = _project(v, surfaces[i])
            pieces = [p for p in pieces if G.polygon_area(p) >= MIN_SUB_AREA]
            if pieces:
                hits.append((float(distance[i]), i, pieces))
        if not hits:
            missed.setdefault("no parallel surface at its place", []).append(opening.key)
            continue
        closest = min(h[0] for h in hits)
        # the nearest plane of every room; a second wall further away is not meant
        per_room: dict = {}
        for d, i, _p in hits:
            per_room[surfaces[i].room] = min(d, per_room.get(surfaces[i].room, d))
        hits = [h for h in hits if h[0] <= per_room[surfaces[h[1]].room] + 0.02 and h[0] <= closest + 0.35]
        made, reasons = 0, set()
        for _d, i, pieces in sorted(hits, key=lambda h: h[1]):
            s = surfaces[i]
            if i in excluded:
                reasons.add("on a surface in ground contact")
                continue
            if s.side == "interior" or s.side == "solid":
                reasons.add("between rooms that share no surface")
                continue
            if s.side == "room":
                if not interior:
                    reasons.add("interior openings left out")
                    continue
                if s.partner is None or s.partner < i:
                    continue
            for piece in pieces:
                polygon = inset_within(piece, s.polygon, SUB_MARGIN)
                if G.polygon_area(polygon) < MIN_SUB_AREA or not _fits(polygon, s.polygon):
                    reasons.add("does not fit inside its surface")
                    continue
                if any(_overlap(polygon, other) for other in taken.get(i, ())):
                    reasons.add("overlaps another opening")
                    continue
                taken.setdefault(i, []).append(polygon)
                for part in split_fenestration(polygon):
                    subs.append(SubSurface(i, part, opening.key, opening.kind))
                    made += 1
                    if s.partner is not None:
                        first = len(subs) - 1
                        subs.append(SubSurface(s.partner, part[::-1], opening.key, opening.kind, partner=first))
                        subs[first].partner = first + 1
        if not made:
            reason = min(reasons) if reasons else "no parallel surface at its place"
            missed.setdefault(reason, []).append(opening.key)
    return subs, missed


def _fits(polygon, surface) -> bool:
    """Whether a sub surface lies inside its surface."""
    n = G.polygon_normal_unit(surface)
    if len(polygon) < 3 or not G.polygon_is_valid(polygon, 1e-4):
        return False
    middles = [tuple((np.array(a) + b) / 2) for a, b in zip(polygon, polygon[1:] + polygon[:1])]
    return all(G.point_in_polygon(p, surface, n, 2e-3) for p in [*polygon, *middles])


def _overlap(a, b) -> bool:
    """Whether two sub surfaces on the same surface overlap."""
    res = TG.split_overlap(a, b[::-1], 1e-3, 1e-3)
    return bool(res and res["and_a"])


# --- ground and storeys ----------------------------------------------------------------------


def terrain_height(triangles: np.ndarray, x: float, y: float):
    """Highest point of a terrain mesh (n, 3, 3) above or below (x, y), None if it does not reach there."""
    a = triangles[:, 0, :2]
    e1, e2 = triangles[:, 1, :2] - a, triangles[:, 2, :2] - a
    det = e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0]
    ok = np.abs(det) > 1e-9
    if not ok.any():
        return None
    p = np.array((x, y)) - a[ok]
    u = (p[:, 0] * e2[ok, 1] - p[:, 1] * e2[ok, 0]) / det[ok]
    w = (e1[ok, 0] * p[:, 1] - e1[ok, 1] * p[:, 0]) / det[ok]
    hit = (u >= -1e-9) & (w >= -1e-9) & (u + w <= 1 + 1e-9)
    if not hit.any():
        return None
    tri = triangles[ok][hit]
    z = tri[:, 0, 2] + u[hit] * (tri[:, 1, 2] - tri[:, 0, 2]) + w[hit] * (tri[:, 2, 2] - tri[:, 0, 2])
    return float(z.max())


def in_ground(polygon, ground_at) -> bool:
    """Whether an exterior surface is in contact with the ground; `ground_at(x, y)` is the ground height."""
    p = np.asarray(polygon, dtype=float)
    centre = p.mean(axis=0)
    level = ground_at(float(centre[0]), float(centre[1]))
    if level is None:
        return False
    nz = G.polygon_normal_unit(polygon)[2]
    if nz < -0.707:  # floors: the mid plane of a slab on grade lies about at ground level
        return bool(centre[2] <= level + 0.3)
    if nz > 0.707:
        return bool(p[:, 2].max() <= level - 0.05)
    return bool(centre[2] < level - 0.05 or p[:, 2].max() <= level + 0.15)


def assign_storeys(floors: list, elevations: list, tolerance: float = 0.8) -> list[int]:
    """Per floor height the index of the highest storey not above it (+ `tolerance`), the lowest one otherwise."""
    order = np.argsort(elevations)
    out = []
    for z in floors:
        below = [i for i in order if elevations[i] <= z + tolerance]
        out.append(int(below[-1] if below else order[0]))
    return out


def cluster_levels(floors: list, tolerance: float = 1.0) -> list[int]:
    """Per floor height a level index, lowest first; a level spans at most `tolerance`."""
    levels: list[float] = []
    for z in sorted(floors):
        if not levels or z - levels[-1] > tolerance:
            levels.append(z)
    return [max(i for i, level in enumerate(levels) if level <= z + 1e-9) for z in floors]


def summarize(result: Result) -> dict:
    """Counts for the report."""
    status = Counter(r.status for r in result.rooms)
    sides = Counter(s.side for s in result.surfaces)
    return {
        "rooms": len(result.rooms),
        **{k: status.get(k, 0) for k in ("ok", "check", "failed")},
        "surfaces": len(result.surfaces),
        "pairs": sum(s.partner is not None for s in result.surfaces) // 2,
        "exterior": sides.get("exterior", 0),
        "leaks": sum(leak.kind == "outside" for leak in result.leaks),
        "merged": sum(leak.kind == "merged" for leak in result.leaks),
    }
