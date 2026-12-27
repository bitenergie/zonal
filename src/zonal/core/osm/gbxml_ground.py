"""Ground or outdoors of the surfaces of a gbXML file, by their type in the file (no bpy).

OpenStudio goes by `exposedToSun` and by the direction a surface faces, not by its type: a slab on grade marked as
exposed to the sun comes in as Outdoors, a raised floor without the attribute as Ground.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from collections import Counter

from ..rooms.rebuild_core import _NS

GROUND = {"outsideBoundaryCondition": "Ground", "sunExposure": "NoSun", "windExposure": "NoWind"}
OUTDOORS = {"outsideBoundaryCondition": "Outdoors", "sunExposure": "SunExposed", "windExposure": "WindExposed"}
_WANTED = {
    **dict.fromkeys(("SlabOnGrade", "UndergroundSlab", "UndergroundWall"), GROUND),
    **dict.fromkeys(("RaisedFloor", "ExposedFloor", "Roof", "ExteriorWall"), OUTDOORS),
}


def correct_ground(path, objects: list) -> list:
    """Set Ground and Outdoors by the surface type in the file, in place; name the surfaces lost without a room.

    Surfaces with another boundary condition (matched or adiabatic) stay. An underground wall with windows or doors
    stays outdoors too: OpenStudio and EnergyPlus allow none on the ground.

    Args:
        path: The gbXML file.
        objects: The imported objects (see `osm_reader`).

    Returns:
        Messages.
    """
    types, homeless = {}, []
    for s in ET.parse(path).getroot().iter(f"{_NS}Surface"):
        types[s.get("id")] = s.get("surfaceType")
        if s.get("surfaceType") != "Shade" and not any(a.get("spaceIdRef") for a in s.findall(f"{_NS}AdjacentSpaceId")):
            homeless.append((s.get("id"), len(s.findall(f"{_NS}Opening"))))
    with_openings = {o["props"].get("surfaceName") for o in objects if o["kind"] == "subsurface"}
    count = Counter()
    for o in objects:
        want, props = _WANTED.get(types.get(o["name"])), o["props"]
        now = props.get("outsideBoundaryCondition")
        if o["kind"] != "surface" or want is None or now not in ("Ground", "Outdoors"):
            continue
        new = want["outsideBoundaryCondition"]
        if new == now:
            continue
        if want is GROUND and o["name"] in with_openings:
            count["open"] += 1
            continue
        props.update(want)
        count[new] += 1
    notes = []
    if count["Ground"]:
        notes.append(f"{count['Ground']} slab(s) or wall(s) on the ground by their type: set from Outdoors to Ground")
    if count["Outdoors"]:
        notes.append(f"{count['Outdoors']} exterior surface(s) by their type: set from Ground to Outdoors")
    if count["open"]:
        notes.append(f"{count['open']} underground surface(s) with windows or doors stay Outdoors")
    if names := [name for name, _ in homeless if name not in {o["name"] for o in objects}]:
        lost = sum(n for name, n in homeless if name in names)
        more = ", ..." if len(names) > 5 else ""
        notes.append(
            f"{len(names)} surface(s) belong to no room and were left out, with {lost} opening(s): "
            f"{', '.join(map(str, names[:5]))}{more}"
        )
    return notes
