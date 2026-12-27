"""Surfaces of a gbXML file that face into their room, and floors and ceilings called the other (no bpy).

For a level surface two mistakes look alike: a real floor turned inside out, and a ceiling called a floor. The export takes the type for
true and turns the surface over, which is right for the first and gives the room a second floor in the second case.
The room shell tells them apart. Where it does not (it is open or far from the surface), nothing is changed.

A wall has no such second sign, so more is asked of the shell: nothing of the room up to 1 m behind the wall (narrow
piers), and for a wall between two rooms both sides have to be wrong (one alone means that the rooms overlap).
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from collections import defaultdict

import numpy as np

from .gbxml_same_room import _LEAN, _MIN_AREA, _STEPS, _Faces, _normal, _samples
from .rebuild_core import _NS

_LEVEL = 0.5  # vertical part of the normal from which a surface has to be a floor or a ceiling
OUTDOORS = {"outsideBoundaryCondition": "Outdoors", "sunExposure": "SunExposed", "windExposure": "WindExposed"}


def _inside(solid: _Faces, points):
    """Which points are inside, both upwards and downwards: below an open shell one of the two is wrong."""
    away = solid.cut(points, _LEAN)[1]
    return ((away > 0).sum(axis=1) % 2 == 1) & ((away < 0).sum(axis=1) % 2 == 1)


def _outwards(solid: _Faces, points, normal, behind=_STEPS):
    """1 if the normal points out of the room, -1 if into it, 0 if the shell does not tell."""
    samples = _samples(points, normal)
    steps = np.asarray([*_STEPS, *(-t for t in behind)])
    inside = _inside(solid, (samples + steps[:, None, None] * normal).reshape(-1, 3)).reshape(len(steps), -1)
    front, back = (half.any(axis=0).mean() for half in np.split(inside, [len(_STEPS)]))
    return 0 if (front > 0.5) == (back > 0.5) else 1 if back > 0.5 else -1


def _roofs(path) -> set:
    """Ids of the surfaces a gbXML file calls a roof."""
    return {s.get("id") for s in ET.parse(path).getroot().iter(f"{_NS}Surface") if s.get("surfaceType") == "Roof"}


def _turn(surface, normal, openings) -> None:
    """Reverse a surface and those of its openings that face the same way."""
    surface["polygon"] = surface["polygon"][::-1]
    for sub in openings[surface["name"]]:
        if _normal(np.asarray(sub["polygon"], dtype=float))[0] @ normal > 0:
            sub["polygon"] = sub["polygon"][::-1]


def correct_facing(path, shells: dict, objects: list) -> list:
    """Turn surfaces that face into their room, correct the type of other floors and ceilings, in place.

    OpenStudio takes a roof that faces down for one on the ground: turned over, it is outdoors.

    Args:
        path: The gbXML file.
        shells: `rebuild_core.gbxml_shells` of the file.
        objects: The imported objects (see `osm_reader`).

    Returns:
        Messages.
    """
    openings = defaultdict(list)
    for o in objects:
        if o["kind"] == "subsurface":
            openings[o["props"].get("surfaceName")].append(o)
    solids, turned, renamed, roofs, walls = {}, 0, 0, None, {}
    for o in objects:
        kind, space = o["props"].get("surfaceType"), o["space"]
        if o["kind"] != "surface" or space not in shells:
            continue
        points = np.asarray(o["polygon"], dtype=float)
        normal, area = _normal(points)
        wall = abs(normal[2]) < _LEVEL
        if area < _MIN_AREA or not wall and (kind == "Wall" or (kind == "Floor") == (normal[2] < 0)):
            continue
        if space not in solids:
            solids[space] = _Faces(shells[space]["faces"])
        if wall:
            if _outwards(solids[space], points, normal, (*_STEPS, 1.0)) < 0:
                walls[o["name"]] = o, normal
            continue
        way = _outwards(solids[space], points, normal)
        if way > 0:
            o["props"]["surfaceType"] = "RoofCeiling" if normal[2] > 0 else "Floor"
            renamed += 1
        elif way < 0:
            _turn(o, normal, openings)
            turned += 1
            if kind == "RoofCeiling" and o["props"].get("outsideBoundaryCondition") == "Ground":
                roofs = _roofs(path) if roofs is None else roofs
                if o["name"] in roofs:
                    o["props"].update(OUTDOORS)
    walls = [w for w in walls.values() if w[0]["props"].get("outsideBoundaryConditionObjectName") in (None, "", *walls)]
    for wall in walls:
        _turn(*wall, openings)
    notes = []
    if walls:
        notes.append(f"{len(walls)} wall(s) faced into their room: turned over")
    if turned:
        notes.append(f"{turned} floor(s) or ceiling(s) faced into their room: turned over")
    if renamed:
        notes.append(f"{renamed} ceiling(s) called floor in the file, or the reverse: type corrected")
    return notes
