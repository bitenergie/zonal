"""Bring back the gbXML surfaces that OpenStudio drops because both sides name the same room (no bpy).

Revit writes them for open sides of a room (often `Air`), for slabs within a room and for walls standing free in it.
The room shell tells these apart: on the boundary of the room one side is outside the shell. Only those close the
room, so only those are returned; a surface with the room on both sides would be no boundary. Where another room lies
directly behind one, `match_neighbours` connects the two.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from collections import Counter, defaultdict

import numpy as np

from ..geom.geometry import polygon_area
from ..geom.tools_geometry import split_overlap
from ..rooms.rebuild_core import _NS, _UNITS

SAME_ROOM_KEY = "gbxmlSameRoom"  # custom property: surface type in the file, for "Check Model"
_STEPS = (0.05, 0.2, 0.4)  # m: a shell ends at the inner face of a wall, the surface can lie in its middle
_NEAR = 0.3  # m: a parallel surface closer than this is the same one
_MIN_AREA = 0.01  # m2
_POINTS = 12  # tested per surface
_LEAN = np.asarray([0.0137, 0.0071, 1.0])  # the ray leans a little, so it does not run along walls
_GAP = 0.45  # m: thickest wall or slab between two rooms
_MIN_SHARED = 0.25  # m2: smaller contacts stay unmatched
_MIN_WIDTH = 0.1  # m: the same for narrow ones
_THIN = 0.012  # m: OpenStudio refuses thinner surfaces, left over strips like that are dropped
_WHOLE = 0.97  # share of a surface from which it is matched without splitting it
_OWN_PROPS = ("surfaceType", "constructionName", "outsideBoundaryConditionObjectName", "surfaceName", "subSurfaceName")


def _normal(points):
    """``(unit normal, area)`` of a polygon given as an array."""
    q = points - points[0]
    n = np.cross(q, np.roll(q, -1, axis=0)).sum(axis=0) / 2
    area = float(np.linalg.norm(n))
    return (n / area if area > 1e-12 else n), area


def _in_polygon(points, polygon):
    """Which 2D points lie in a polygon (even-odd)."""
    a, b = polygon, np.roll(polygon, -1, axis=0)
    x, y = points[:, 0, None], points[:, 1, None]
    rise = np.where(a[:, 1] == b[:, 1], 1.0, b[:, 1] - a[:, 1])
    cross = ((a[:, 1] > y) != (b[:, 1] > y)) & (x < a[:, 0] + (y - a[:, 1]) / rise * (b[:, 0] - a[:, 0]))
    return cross.sum(axis=1) % 2 == 1


class _Faces:
    """Polygons that lines are cut with."""

    def __init__(self, polygons, normals=None):
        rings = [np.asarray(p, dtype=float) for p in polygons]
        self.points = np.concatenate(rings)
        self.next = np.concatenate([np.roll(r, -1, axis=0) for r in rings])
        self.sizes: np.ndarray = np.asarray([len(r) for r in rings])
        self.first = np.concatenate([[0], np.cumsum(self.sizes)[:-1]])
        self.normals = np.asarray([_normal(r)[0] for r in rings] if normals is None else normals)
        self.level = (self.normals * self.points[self.first]).sum(axis=1)

    def cut(self, points, way):
        """Lines through points lying close together, along `way`.

        Returns:
            ``(faces, distances, slope)``: indices of the faces met, distances per point and face (NaN without a hit),
            cosine between `way` and the normal of each face.
        """
        k = int(np.argmax(np.abs(way)))
        axes, shift = [i for i in range(3) if i != k], np.delete(way, k) / way[k]
        flat = points[:, axes] - points[:, k, None] * shift
        a = self.points[:, axes] - self.points[:, k, None] * shift
        slope = self.normals @ way
        low, high = np.minimum.reduceat(a, self.first), np.maximum.reduceat(a, self.first)
        near = (low <= flat.max(axis=0)).all(axis=1) & (high >= flat.min(axis=0)).all(axis=1) & (np.abs(slope) > 1e-3)
        faces = np.nonzero(near)[0]
        if not len(faces):
            return faces, np.empty((len(points), 0)), slope[faces]
        used = np.repeat(near, self.sizes)
        b = self.next[used][:, axes] - self.next[used][:, k, None] * shift
        (ax, ay), (bx, by) = a[used].T, b.T
        x, y = flat[:, 0, None], flat[:, 1, None]
        cross = ((ay > y) != (by > y)) & (x < ax + (y - ay) / np.where(ay == by, 1.0, by - ay) * (bx - ax))
        first = np.concatenate([[0], np.cumsum(self.sizes[faces])[:-1]])
        hit = np.add.reduceat(cross, first, axis=1, dtype=int) % 2 == 1
        away = (self.level[faces] - points @ self.normals[faces].T) / slope[faces]
        return faces, np.where(hit, away, np.nan), slope[faces]

    def contains(self, points):
        """Which of the points, lying close together, are inside the closed surface (even-odd)."""
        return (self.cut(points, _LEAN)[1] > 0).sum(axis=1) % 2 == 1

    def sides(self, samples, normal):
        """Whether the closed surface lies in front of and behind samples of a surface."""
        steps = np.asarray([*_STEPS, *(-t for t in _STEPS)])
        inside = self.contains((samples + steps[:, None, None] * normal).reshape(-1, 3)).reshape(len(steps), -1)
        return tuple(bool(half.any(axis=0).mean() > 0.5) for half in np.split(inside, 2))


def _samples(points, normal):
    """Points spread over a polygon."""
    k = int(np.argmax(np.abs(normal)))
    axes = [i for i in range(3) if i != k]
    flat = points[:, axes]
    low, size = flat.min(axis=0), np.ptp(flat, axis=0)
    for n in (6, 12, 40):  # finer for thin and slanted ones
        ratio = np.sqrt(max(size[0], 1e-6) / max(size[1], 1e-6))
        counts = [int(np.clip(round(c), 1, n * 8)) for c in (n * ratio, n / ratio)]
        grid = np.stack(np.meshgrid(*[(np.arange(c) + 0.503) / c for c in counts]), axis=-1).reshape(-1, 2)
        inner = low + grid * size
        inner = inner[_in_polygon(inner, flat)]
        if len(inner) >= _POINTS // 2:
            break
    if not len(inner):
        inner = flat.mean(axis=0)[None]
    inner = inner[np.linspace(0, len(inner) - 1, min(_POINTS, len(inner))).round().astype(int)]
    out = np.empty((len(inner), 3))
    out[:, axes] = inner
    out[:, k] = points[0, k] - (inner - points[0, axes]) @ normal[axes] / normal[k]
    return out


def _boundary(solid, kept, candidates) -> list:
    """The candidates that close the room together with the surfaces it has.

    Along any line the room is entered and left in turn. A candidate followed by a surface facing the same way is a
    slab or wall within the room, not its boundary.

    Args:
        solid: The room shell.
        kept: Polygons (arrays) of the surfaces of the room.
        candidates: ``(..., polygon, outward normal, samples)``.
    """
    normals = []
    for p in kept:  # some files have them inside out
        n, area = _normal(p)
        front, back = solid.sides(_samples(p, n), n) if area > _MIN_AREA else (False, True)
        normals.append(-n if front and not back else n)
    left = list(candidates)
    while left:
        faces = _Faces([*kept, *(c[-3] for c in left)], [*normals, *(c[-2] for c in left)])
        wrong, by_kept = [], []
        for i, (*_, normal, samples) in enumerate(left, len(kept)):
            found, away, slope = faces.cut(samples, normal)
            away[:, found == i] = np.nan
            double = ((np.abs(away) < _NEAR) & (np.abs(slope) > 0.98) & (found < len(kept))).any(axis=1)
            bad, kept_bad = double.copy(), double
            for side in (1, -1):
                ahead = np.where(away * side > 0, away * side, np.inf)
                if ahead.shape[1]:
                    nearest = ahead.argmin(axis=1)
                    same = np.isfinite(ahead.min(axis=1)) & (slope[nearest] > 0)
                    bad = bad | same
                    kept_bad = kept_bad | (same & (found[nearest] < len(kept)))
            if bad.mean() > 0.5:
                wrong.append(i - len(kept))
            if kept_bad.mean() > 0.5:
                by_kept.append(i - len(kept))
        if not wrong:
            break
        # two candidates can be in each other's way: the smaller one goes
        out = by_kept or [min(wrong, key=lambda i: _normal(left[i][-3])[1])]
        left = [c for i, c in enumerate(left) if i not in set(out)]
    return left


def _read(path) -> dict:
    """``{space id: [(surface id, type, points in m, number of openings)]}`` of the surfaces with one room twice."""
    root = ET.parse(path).getroot()
    unit = _UNITS.get(root.get("lengthUnit"), 1.0)
    found = defaultdict(list)
    for s in root.iter(f"{_NS}Surface"):
        rooms = [a.get("spaceIdRef") for a in s.findall(f"{_NS}AdjacentSpaceId")]
        loop = s.find(f"{_NS}PlanarGeometry/{_NS}PolyLoop")
        if len(rooms) == 2 and rooms[0] == rooms[1] and loop is not None:
            points = np.asarray([[float(c.text) for c in p] for p in loop], dtype=float) * unit
            if points.ndim == 2 and len(points) > 2:
                found[rooms[0]].append((s.get("id"), s.get("surfaceType"), points, len(s.findall(f"{_NS}Opening"))))
    return found


def same_room_surfaces(path, shells: dict, objects: list) -> tuple[list, list]:
    """Surfaces with one room on both sides that close that room, as adiabatic surfaces.

    Args:
        path: The gbXML file.
        shells: `rebuild_core.gbxml_shells` of the file.
        objects: The imported objects (see `osm_reader`): what is there already is not added again.

    Returns:
        ``(objects to add, messages)``.
    """
    names = {o["name"] for o in objects}
    kept, base = defaultdict(list), {}
    for o in objects:
        if o["kind"] == "surface":
            kept[o["space"]].append(np.asarray(o["polygon"], dtype=float))
            base.setdefault(o["space"], {k: v for k, v in o["props"].items() if k not in _OWN_PROPS})
    added, count, openings = [], Counter(), 0
    for space, surfaces in _read(path).items():
        if space not in shells:
            count["unclear"] += len(surfaces)
            continue
        solid, candidates = _Faces(shells[space]["faces"]), []
        for name, kind, points, n_openings in surfaces:
            normal, area = _normal(points)
            if area < _MIN_AREA or name in names:
                continue
            samples = _samples(points, normal)
            front, back = solid.sides(samples, normal)
            if front == back:
                count["inside" if front else "unclear"] += 1
                continue
            if front:  # the normal has to point out of the room
                points, normal = points[::-1], -normal
            candidates.append((name, kind, n_openings, points, normal, samples))
        found = _boundary(solid, kept[space], candidates) if candidates else []
        count["inside"] += len(candidates) - len(found)
        for name, kind, n_openings, points, normal, _ in found:
            names.add(name)
            openings += n_openings
            surface_type = "RoofCeiling" if normal[2] > 0.5 else "Floor" if normal[2] < -0.5 else "Wall"
            props = {
                **base.get(space, {"spaceName": space}),
                "surfaceType": surface_type,
                "outsideBoundaryCondition": "Adiabatic",
                "sunExposure": "NoSun",
                "windExposure": "NoWind",
                SAME_ROOM_KEY: kind or "",
            }
            added.append({"name": name, "kind": "surface", "space": space, "polygon": points.tolist(), "props": props})
    notes = []
    if added:
        notes.append(
            f"{len(added)} surface(s) have the same room on both sides in the file: imported as Adiabatic, "
            "listed by Check Model with Compare With Imported gbXML"
        )
    if openings:
        notes.append(f"{openings} opening(s) in these surfaces were left out")
    if count["inside"]:
        notes.append(f"{count['inside']} surface(s) inside a room, not on its boundary, were left out")
    if count["unclear"]:
        notes.append(f"{count['unclear']} surface(s) with the same room on both sides lie away from it: left out")
    return added, notes


def _onto(polygon, point, normal, way):
    """A polygon moved along `way` onto a plane."""
    q = np.asarray(polygon, dtype=float)
    return (q + ((point - q) @ normal / (way @ normal))[:, None] * way).tolist()


def _width(polygon) -> float:
    """Mean width of a narrow polygon."""
    q = np.asarray(polygon, dtype=float)
    return 2 * polygon_area(polygon) / float(np.linalg.norm(q - np.roll(q, -1, axis=0), axis=1).sum())


def is_worth_a_piece(polygon) -> bool:
    """Whether a left over piece (m) is more than a crumb or a strip OpenStudio refuses."""
    return polygon_area(polygon) >= _MIN_AREA and _width(polygon) >= _THIN


def _contacts(surfaces, new, deepest: float = 0.02) -> list:
    """``[(distance, i, k)]`` of surfaces of two rooms facing each other across a wall or slab, nearest first.

    The rooms may also overlap by `deepest`.
    """
    points = [np.asarray(o["polygon"], dtype=float) for o in surfaces]
    normals = np.asarray([_normal(p)[0] for p in points])
    first = np.asarray([p[0] for p in points])
    low, high = np.asarray([p.min(axis=0) for p in points]), np.asarray([p.max(axis=0) for p in points])
    found = []
    for i in np.nonzero(new)[0]:
        away = (first - first[i]) @ normals[i]
        near = (normals @ normals[i] < -0.9995) & (away >= -deepest) & (away <= _GAP)
        near &= (np.maximum(low, low[i]) - np.minimum(high, high[i]) <= _GAP).all(axis=1)
        found += [
            (round(abs(float(away[k])), 4), int(i), int(k))
            for k in np.nonzero(near)[0]
            if surfaces[k]["space"] != surfaces[i]["space"] and not (new[k] and k < i)
        ]
    return sorted(found)


def pair_across(surfaces: list, new: list, deepest: float = 0.02, allowed=None) -> tuple[list, dict]:
    """Pairs of surfaces facing each other across a wall or slab; those that overlap in part are split, each in its
    own plane.

    Args:
        surfaces: ``{"space", "polygon"}`` in m.
        new: Per surface, whether a partner is wanted for it; one of each pair is such a surface.
        deepest: How far the two rooms may overlap.
        allowed: ``(space of the first, space of the second) -> bool``; all rooms by default.

    Returns:
        ``([(i, its piece, k, its piece)], {i: pieces without a partner})``.
    """
    planes = [(p[0], _normal(p)[0]) for p in (np.asarray(o["polygon"], dtype=float) for o in surfaces)]
    left, pairs = {}, []
    for _, i, k in _contacts(surfaces, new, deepest):
        if allowed is not None and not allowed(surfaces[i]["space"], surfaces[k]["space"]):
            continue
        todo = [
            (a, b)
            for a in left.setdefault(i, [surfaces[i]["polygon"]])
            for b in left.setdefault(k, [surfaces[k]["polygon"]])
        ]
        way = planes[i][1]
        while todo:
            a, b = todo.pop()
            if a not in left[i] or b not in left[k]:
                continue
            res = split_overlap(a, _onto(b, *planes[i], way), 2e-3)
            shared = (
                [n for n, q in enumerate(res["and_a"]) if polygon_area(q) >= _MIN_SHARED and _width(q) >= _MIN_WIDTH]
                if res
                else []
            )
            if not shared:
                continue
            both = sum(map(polygon_area, res["and_a"]))
            whole_a, whole_b = (len(shared) == 1 and both >= _WHOLE * polygon_area(q) for q in (a, b))
            if whole_a or whole_b:  # EnergyPlus stops if a pair differs in its number of corners
                n = shared[0]
                if len(a if whole_a else res["and_a"][n]) != len(b if whole_b else res["and_b"][n]):
                    whole_a = whole_b = False
            own = [a] if whole_a else res["and_a"]
            other = [b] if whole_b else [_onto(q, *planes[k], way) for q in res["and_b"]]
            if whole_a or whole_b:
                shared_a, shared_b = [0] if whole_a else shared, [0] if whole_b else shared
            else:
                shared_a = shared_b = shared
            pairs += [(i, own[m], k, other[n]) for m, n in zip(shared_a, shared_b)]
            left[i].remove(a)
            left[k].remove(b)
            if not whole_a:
                left[i] += res["a_only"] + [q for n, q in enumerate(own) if n not in shared]
            if not whole_b:
                left[k] += [_onto(q, *planes[k], way) for q in res["b_only"]]
                left[k] += [q for n, q in enumerate(other) if n not in shared]
            todo = [(p, q) for p in left[i] for q in left[k]]
    return pairs, left


def match_neighbours(objects: list) -> list:
    """Match the surfaces of `same_room_surfaces` with those of a room behind them, across the wall or slab.

    The partner is another such surface or one the file calls outdoors. Surfaces that overlap in part are split, each in
    its own plane, so the rooms stay as closed as they were. Surfaces with openings are left alone.

    Args:
        objects: The imported objects with the added ones; changed in place.

    Returns:
        Messages for the user.
    """
    hosts = {o["props"].get("surfaceName") for o in objects if o["kind"] == "subsurface"}
    surfaces = [
        o
        for o in objects
        if o["kind"] == "surface"
        and o["space"]
        and o["name"] not in hosts
        and (SAME_ROOM_KEY in o["props"] or o["props"].get("outsideBoundaryCondition") == "Outdoors")
    ]
    new = [SAME_ROOM_KEY in o["props"] for o in surfaces]
    if not any(new):
        return []
    pairs, left = pair_across(surfaces, new)
    if not pairs:
        return []
    names, used = {o["name"] for o in objects}, set()

    def piece(i, polygon, **props):
        """The surface itself for its first piece, a copy with a new name for the others."""
        o = surfaces[i]
        if i in used:
            number = 2
            while f"{o['name']} {number}" in names:
                number += 1
            o = {**o, "name": f"{o['name']} {number}", "props": dict(original[i])}
            names.add(o["name"])
            objects.append(o)
        used.add(i)
        o["polygon"] = [list(map(float, p)) for p in polygon]
        o["props"].update(props)
        return o

    original = {i: dict(surfaces[i]["props"]) for i in left}
    area = 0.0
    for i, a, k, b in pairs:
        one, two = (
            piece(n, q, outsideBoundaryCondition="Surface", sunExposure="NoSun", windExposure="NoWind")
            for n, q in ((i, a), (k, b))
        )
        for o, partner in ((one, two), (two, one)):
            o["props"]["outsideBoundaryConditionObjectName"] = partner["name"]
            o["props"].pop("constructionName", None)  # as in Surface Matching: the interior default
            o["props"].pop(SAME_ROOM_KEY, None)
        area += polygon_area(a)
    for n in {n for i, _, k, _ in pairs for n in (i, k)}:
        for q in left[n]:
            if is_worth_a_piece(q):
                piece(n, q)
    return [f"These surfaces were matched with the room behind them in {len(pairs)} place(s) ({area:.0f} m²)"]
