"""Volume of a room from its surfaces (no bpy, no openstudio).

EnergyPlus finds the volume of a zone only if neighbouring surfaces share all their corners. In rooms where a corner
lies on the edge of the next wall it falls back on estimates, and in the end on 10 m3.
"""

from __future__ import annotations

import numpy as np

_AGREE = 0.02  # share by which the three results of a closed room may differ


def closed_volume(polygons) -> float | None:
    """Volume enclosed by polygons with their normals pointing out, None if they do not close the room.

    The volume follows from the x, the y or the z parts of the surfaces alone. All three agree only if nothing is
    missing or doubled: without floor and ceiling the z parts give nothing.
    """
    corners = [np.asarray(p, dtype=float) for p in polygons]
    if len(corners) < 4:
        return None
    middle = np.concatenate(corners).mean(axis=0)
    volumes = np.zeros(3)
    for p in corners:
        p = p - middle
        a, b, c = p[0], p[1:-1], p[2:]
        volumes += ((a + b + c) / 3 * np.cross(b - a, c - a) / 2).sum(axis=0)
    volume = float(volumes.mean())
    return volume if volume > 0 and np.ptp(volumes) <= _AGREE * volume else None
