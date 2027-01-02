"""The floor outline, the heights and the roof planes of a room, read from its shell (pure python, no bpy)."""

from __future__ import annotations

from ..geom import cleanup_core as cc
from ..geom.geometry import loop_sides
from .limits import FLAT, LOW, ON, STEP, WALL
from .outlines import area_of, odd_loops, oriented, simplify_loop, straighten, union_outline
from .room_faces import is_level, normal_z, roof_plane

_EVEN = 0.1  # a roof with no more height difference is a level ceiling: its planes are too alike to meet in clean edges


def _outline_at(faces, z: float, tol: float) -> list:
    """Outline loops of the level faces at the height `z`."""
    segments = [(a, b) for f in faces if abs(f[0][2] - z) <= FLAT for a, b in loop_sides(f)]
    return oriented(odd_loops(segments, max(tol, ON))) if segments else []


def _cut_outline(faces, z: float) -> list:
    """Outline loops of a horizontal cut through the walls."""
    cuts = []
    for f in faces:
        hits = [
            (a[0] + (b[0] - a[0]) * (z - a[2]) / (b[2] - a[2]), a[1] + (b[1] - a[1]) * (z - a[2]) / (b[2] - a[2]), z)
            for a, b in loop_sides(f)
            if (a[2] > z) != (b[2] > z)
        ]
        if len(hits) == 2:
            cuts.append(tuple(hits))
    return oriented(odd_loops(cuts, 0.02))


def _level_outline(faces, z0: float, z1: float, tol: float, area: float, volume: float):
    """``(outline loops, floor height, ceiling height)`` of a room with level floor and ceiling, or why there is none.

    The outline of the floor or ceiling faces between the lowest and the highest point. If that does not fit the
    stated values (a plenum or a shaft in the shell, missing faces), the pair of levels that does.
    """
    level = [f for f in faces if is_level(f)]
    loops = max((_outline_at(level, z, tol) for z in (z0, z1)), key=area_of)
    loops = loops or _cut_outline(faces, (z0 + z1) / 2 + 1e-4)

    if area < 0.5:  # nothing stated to check against (wall cavities)
        volume = 0.0

    def fits(found, height, least=0.9):
        """Whether a prism has at least the stated area and the stated volume (unknown values fit)."""
        size = area_of(found)
        return bool(found) and size >= least * area and (not volume or abs(size * height - volume) <= 0.15 * volume)

    # between leaning walls floor and ceiling differ: the floor counts, also if it is a little above the lowest point
    if any(0.02 < abs(normal_z(f)) < WALL for f in faces):
        floor = union_outline([f for f in level if f[0][2] - z0 <= STEP and normal_z(f) < 0], max(tol, ON))
        if area >= 0.5 and abs(area_of(floor) - area) <= 0.02 * area and fits(floor, z1 - z0):
            return floor, z0, z1
    if fits(loops, z1 - z0):
        return loops, z0, z1
    heights = sorted({round(z, 2) for z in [*(f[0][2] for f in level), z0, z1]})
    candidates = []
    for i, low in enumerate(heights):
        for high in heights[i + 1 :]:
            if high - low >= LOW:
                here = [f for f in level if min(abs(f[0][2] - low), abs(f[0][2] - high)) <= FLAT]
                outlines = (
                    _outline_at(here, low, tol),
                    _outline_at(here, high, tol),
                    union_outline(here, max(tol, ON)),
                )
                candidates += [(found, low, high) for found in outlines if found]
    union = union_outline(level, max(tol, ON))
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


def footprint(faces, tol: float = 1e-3, area: float = 0.0, volume: float = 0.0):
    """``(outline loops, z0, z1, roofs)`` of a room shell, or a string saying why it cannot be rebuilt.

    `area` and `volume` are the values stated for the room (0 = unknown); an outline that fits neither is rejected.
    `roofs` is empty for a room with a level or nearly level ceiling, see `Room`.
    """
    zs = [p[2] for f in faces for p in f]
    z0, z1 = min(zs), max(zs)
    if z1 - z0 < LOW:
        return "too low"
    tilted = [f for f in faces if not is_level(f) and abs(normal_z(f)) >= WALL]
    if not tilted:
        found = _level_outline(faces, z0, z1, tol, area, volume)
        if isinstance(found, str):
            return "no floor area" if area < 0.5 and volume < 2.0 else found
        return *found, []
    if any(max(p[2] for p in f) - z0 < STEP for f in tilted):
        return "sloped floor"
    covering = [f for f in faces if abs(normal_z(f)) >= WALL]
    loops = union_outline(covering, max(tol, ON))
    if not loops:
        return "no closed floor outline"
    if area_of(loops) < 0.9 * area:
        return "incomplete floor and ceiling"
    roofs = []
    for f in covering:
        if sum(p[2] for p in f) / len(f) - z0 > STEP:
            plan = [(p[0], p[1]) for p in f]
            keep = cc.keyhole_loops(plan)  # the openings in a roof (cut in by a slit) do not shape it
            outline = simplify_loop([plan[i] for i in keep[0]], ON) if keep else []
            if outline:
                roofs.append((straighten(outline) if len(outline) > 12 else outline, roof_plane(f)))
    if not roofs:
        return "no ceiling"
    lowest = min(a * x + b * y + c for outline, (a, b, c) in roofs for x, y in outline)
    return loops, z0, z1, roofs if z1 - lowest > _EVEN else []  # from z1: walls can rise above the roof
