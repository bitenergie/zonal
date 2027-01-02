"""Rebuild rooms with vertical walls that coincide (pure python, no bpy): prisms, or walls under the roof faces.

A room is described by its floor outline and two heights. The outlines of all rooms are aligned together: walls
closer than the gap distance end up on one line, so that neighbouring rooms share their walls and corners.
Faces are lists of ``(x, y, z)``; an outline is a list of loops of ``(x, y)``, the outer one first and
counter-clockwise, holes clockwise.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass, replace

import numpy as np

from ..geom import cleanup_core as cc
from ..geom.mesh2d_core import flat_segments
from .empty_areas import Filling, fill_empty_areas
from .footprint import footprint
from .limits import FLAT, GAP, HOLE, ON, SEGMENT, STEP, THIN
from .outlines import area_of, clean_loops, node_loops, odd_loops, oriented, simplify_loop, unfold
from .room_faces import Room, height_at, is_boxy, is_closed, is_level, is_sliver, prism_faces, roofed_faces
from .stepped_rooms import BETTER, drop_doubles, floor_steps, overlap, raised_floors, steps, united
from .wall_align import align, snap_walls, stitch

_NS = "{http://www.gbxml.org/schema}"
_UNITS = {"Meters": 1.0, "Feet": 0.3048, "Inches": 0.0254, "Centimeters": 0.01, "Millimeters": 0.001}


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


# --- the steps of Rebuild Rooms ----------------------------------------------------------------------


@dataclass(frozen=True)
class _Options:
    """The arguments of `rebuild`."""

    gap: float
    hole_area: float
    segment: float
    tol: float
    areas: dict
    volumes: dict
    walls: list
    keep: frozenset
    filling: Filling | None
    blocks: frozenset
    aligned: frozenset

    def clean(self, loops) -> list:
        """An outline without small holes, short segments and self-intersections."""
        return clean_loops(loops, self.tol, self.hole_area, self.segment)


def _level_parts(name, faces, block, o: _Options, better: float = BETTER) -> list:
    """The parts of a room with steps and level ceilings."""
    return [
        Room(name, loops, z0, z1, area_of(outline))
        for outline, z0, z1 in steps(faces, block, o.volumes.get(name, 0.0), o.gap, better)
        if (loops := o.clean(outline))
    ]


def _roofed_parts(name, faces, found, o: _Options) -> tuple:
    """``(parts, roofs)`` of a room under sloped roofs, one part for each height of its floor."""
    _, z0, z1, roofs = found
    raised = raised_floors(faces, z0)
    above = [
        (poly, plane)
        for poly, plane in roofs
        if not any(all(abs(height_at(plane, p) - z) <= FLAT for p in poly) for z in raised)
    ]
    parts = [
        Room(name, loops, z, z1, area_of(outline), list(above))
        for outline, z in floor_steps(faces, found[:3], above, o.volumes.get(name, 0.0), o.gap)
        if (loops := o.clean(outline))
    ]
    return parts, above


def _read_rooms(shells, o: _Options) -> tuple:
    """``(rooms, {name: its parts} of rooms with steps, {name: why not rebuilt})`` with cleaned outlines."""
    rooms, stepped, skipped = [], {}, {}
    for name, faces in shells.items():
        found = footprint(faces, o.tol, o.areas.get(name, 0.0), o.volumes.get(name, 0.0))
        usable = not isinstance(found, str)
        parts = []
        if name not in o.blocks:
            if (not usable or not found[3]) and is_boxy(faces):
                parts = _level_parts(name, faces, found[:3] if usable else None, o)
            elif usable and found[3]:
                parts, above = _roofed_parts(name, faces, found, o)
                if len(parts) == 1:
                    found = (found[0], parts[0].z0, found[2], above)
        if len(parts) > 1:
            stepped[name] = parts
            rooms += parts
        elif not usable:
            skipped[name] = found
        elif loops := o.clean(found[0]):
            rooms.append(Room(name, loops, *found[1:3], area_of(found[0]), found[3]))
        else:
            skipped[name] = "outline too small"
    return rooms, stepped, skipped


def _divide_clashing(rooms, stepped, shells, o: _Options) -> list:
    """Divide rooms at steps that are not certain if they would run into another room without them."""
    for room in [r for r in rooms if r.name not in stepped and r.name not in o.blocks and not r.roofs]:
        faces = shells[room.name]
        if len({round(f[0][2], 1) for f in faces if is_level(f)}) < 3:
            continue
        block, others = (room.loops, room.z0, room.z1), [r for r in rooms if r is not room and not r.roofs]
        if (common := overlap([block], others, o.tol)) <= 1.0:
            continue
        parts = _level_parts(room.name, faces, block, o, 0.0)
        if len(parts) > 1 and overlap([(p.loops, p.z0, p.z1) for p in parts], others, o.tol) <= 0.5 * common:
            stepped[room.name] = parts
            rooms = [r for r in rooms if r is not room] + parts
    return rooms


def _levels(values, tol: float) -> list:
    """Cluster heights: the lowest of every group closer than `tol`."""
    out: list = []
    for v in sorted(values):
        if not out or v - out[-1] > tol:
            out.append(v)
    return out


def _join_ceilings(rooms, levels) -> None:
    """Give ceilings closer than `FLAT` one height, the most common one or that of a storey.

    Otherwise matching cuts strips of a few millimetres off the walls, which EnergyPlus calls degenerate.
    """
    count = Counter(r.z1 for r in rooms if not r.roofs)
    count.update(c for r in rooms for _, (a, b, c) in r.roofs if not a and not b)
    joined: dict = {}
    for z in sorted(count, key=lambda v: (v not in levels, -count[v], v)):
        joined[z] = next((v for v in joined.values() if abs(v - z) <= FLAT), z)
    for r in rooms:
        if not r.roofs:
            r.z1 = joined[r.z1]
        r.roofs = [(p, (a, b, c if a or b else joined[c])) for p, (a, b, c) in r.roofs]


def _storey_levels(rooms, stepped) -> list:
    """The floor heights of the building."""
    lowest = [min(p.z0 for p in parts) for parts in stepped.values()]
    levels = _levels([r.z0 for r in rooms if r.name not in stepped] + lowest, STEP)
    for z in sorted({p.z0 for parts in stepped.values() for p in parts}):  # steps do not move the storeys
        if all(abs(z - v) > STEP for v in levels):
            levels.append(z)
    return levels


def _set_heights(rooms, stepped, levels, o: _Options) -> None:
    """Put the floors on the levels and close the slab gaps under the next storey."""

    def next_floor(z: float, z0: float) -> float:
        """The floor above a ceiling at `z` if it is within the gap distance, else `z`."""
        above = [v for v in levels if v > z0 and abs(v - z) <= o.gap]
        return min(above, key=lambda v: abs(v - z), default=z)

    for room in rooms:
        if room.name in stepped:
            room.z0 = min(levels, key=lambda v: abs(v - room.z0))
        else:
            room.z0 = max(v for v in levels if v <= room.z0 + o.tol)
        if not room.roofs:
            room.z1 = next_floor(room.z1, room.z0)
        room.roofs = [(poly, (a, b, c if a or b else next_floor(c, room.z0))) for poly, (a, b, c) in room.roofs]
    _join_ceilings(rooms, levels)


def _cleaned_again(room, tol: float) -> list:
    """The outline of a room without what moving its walls has made: crossings, doubled and collinear sides."""
    loops = [simplify_loop(cc.largest_part(lp, tol), tol) if lp else [] for lp in room.loops]
    if not loops or not loops[0]:
        return []
    merged = oriented(odd_loops(flat_segments(loops), max(tol, ON)))
    return [lp for lp in (simplify_loop(m, max(tol, THIN)) for m in merged) if lp]


def _align_outlines(rooms, skipped, o: _Options) -> tuple:
    """Put the walls of all rooms onto common lines: the original walls, then each other.

    Returns ``(rooms left, whether walls of `aligned` rooms were held)``.
    """
    reach = o.gap + 0.05
    if o.walls:
        snap_walls(rooms, o.walls, reach, o.keep)
        for room in rooms:
            room.loops = o.clean(room.loops) or room.loops
    held = align(rooms, o.gap, o.tol, o.aligned)
    for room in rooms:
        room.loops = _cleaned_again(room, o.tol)
    left = {r.name for r in rooms if r.loops}
    skipped.update((r.name, "collapsed while aligning") for r in rooms if r.name not in left)
    rooms = [r for r in rooms if r.loops]
    # outlines read from the shells again touch before they are in place: those walls may still have to move
    stitch(rooms, reach, o.keep, frozenset() if o.walls else o.aligned)
    for room in rooms:
        room.loops = unfold(room.loops, o.tol)
    return rooms, held


def _fill(rooms, skipped, shells, o: _Options) -> None:
    """Make rooms for the empty areas; rooms that cannot be rebuilt take up space too."""
    filling = o.filling
    others = filling.others
    filling.others = {**others, **{n: shells[n] for n in skipped}}
    fill_empty_areas(rooms, filling, o.gap, o.hole_area)
    filling.others = others


def _join_parts(rooms, stepped, dropped, tol: float) -> tuple:
    """``(rooms, None)`` with the parts of each room joined, or the name of a room that is not closed then."""
    for name, planned in stepped.items():
        parts = [r for r in rooms if r.name == name]
        if not parts:
            continue
        loops, faces = united(parts, tol)
        if not loops or not is_closed(faces):
            return rooms, name
        size = sum(p.area for p in planned)
        room = Room(name, loops, min(p.z0 for p in parts), max(p.z1 for p in parts), size, faces=faces, parts=parts)
        room.dropped = dropped.get(name, [])
        own = {id(p) for p in parts}
        rooms = [r for r in rooms if id(r) not in own] + [room]
    return rooms, None


def _make_faces(room, plain, tol: float) -> None:
    """Set the faces of a room. `plain` is its outline without the corners of its neighbours."""
    if room.parts:
        faces = room.faces
    elif not room.roofs:
        faces = prism_faces(room, tol)
    else:
        faces = roofed_faces(room, tol)
        if not is_closed(faces):  # the corners of the neighbours can open a sloped roof
            nodes, room.loops = room.loops, plain
            faces = roofed_faces(room, tol)
            if not is_closed(faces):
                room.loops = nodes
    room.faces = [(kind, face) for kind, face in faces if not is_sliver(face)]


def _attempt(shells, o: _Options) -> tuple:
    """``(rooms, skipped, None)``, or as the last item the options to try again with: a room did not stay closed.

    The order matters. What is wrong in one room comes before its neighbours are looked at, rooms that are there
    twice go before walls attract each other, heights are settled before walls move. Moving walls makes new short and
    collinear sides, so outlines are cleaned again after it, and only then get the corners of their neighbours.
    """
    rooms, stepped, skipped = _read_rooms(shells, o)
    rooms = _divide_clashing(rooms, stepped, shells, o)
    rooms, dropped = drop_doubles(stepped, rooms, o.tol)
    _set_heights(rooms, stepped, _storey_levels(rooms, stepped), o)
    rooms, held = _align_outlines(rooms, skipped, o)
    if o.filling is not None:
        _fill(rooms, skipped, shells, o)
    plain = {id(r): r.loops for r in rooms}
    node_loops(rooms, max(o.tol, THIN))

    rooms, broken = _join_parts(rooms, stepped, dropped, o.tol)
    if broken is not None:
        return rooms, skipped, replace(o, blocks=o.blocks | {broken})
    for room in rooms:
        _make_faces(room, plain.get(id(room)), o.tol)
    opened = {r.name for r in rooms if not is_closed(r.faces)}
    for room in [r for r in rooms if r.roofs and r.name in opened & o.keep]:
        if held:  # no room may be lost by holding walls
            return rooms, skipped, replace(o, aligned=frozenset())
        skipped[room.name] = "roof too complex"
        rooms.remove(room)
    if opened - o.keep:  # moving onto walls or neighbours must not open a room
        return rooms, skipped, replace(o, keep=o.keep | opened)
    return rooms, skipped, None


def rebuild(
    shells: dict,
    gap: float = GAP,
    hole_area: float = HOLE,
    segment: float = SEGMENT,
    tol: float = 1e-3,
    areas: dict | None = None,
    volumes: dict | None = None,
    walls: list | None = None,
    keep: frozenset = frozenset(),
    filling: Filling | None = None,
    blocks: frozenset = frozenset(),
    aligned: frozenset = frozenset(),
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
        aligned: Rooms made by an earlier run with at least this `gap`: walls they share stay where they are.
    """
    options = _Options(
        gap,
        hole_area,
        segment,
        tol,
        areas or {},
        volumes or {},
        walls or [],
        frozenset(keep),
        filling,
        blocks,
        frozenset(aligned),
    )
    while True:  # each round treats at least one more room with care, so this ends
        rooms, skipped, again = _attempt(shells, options)
        if again is None:
            return rooms, skipped
        options = again
