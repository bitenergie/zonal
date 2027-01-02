"""Placement maths of the daylighting objects (no bpy, no module level openstudio import).

Daylighting controls, illuminance maps and glare sensors travel between Blender, the builder and the reader as plain
dicts (scene extra ``daylighting``, `osm_reader.read_model` key of the same name)::

    {"type": Inspector type, "name", "space", "matrix": 4x4 world matrix (metres, no scale),
     "size": [x length, y length] (illuminance maps only), "fields": {Inspector field key: value}}

OpenStudio stores them relative to their space: a position and the angles psi (X), theta (Y) and phi (Z), applied as
``Rz(phi) @ Ry(theta) @ Rx(psi)``. The local +Y axis is the view direction.
"""

from __future__ import annotations

import math

import numpy as np

TYPES = ("DaylightingControl", "IlluminanceMap", "GlareSensor")
MAP = "IlluminanceMap"
# ThermalZone field -> type of the object it links to
ZONE_LINKS = {
    "primaryDaylightingControl": "DaylightingControl",
    "secondaryDaylightingControl": "DaylightingControl",
    "illuminanceMap": MAP,
}
ZONE_FRACTIONS = ("primaryDaylightingFraction", "secondaryDaylightingFraction")
SENSOR_HEIGHT = 0.762  # m: 30 inches, the SketchUp plugin's default distance from the clicked surface


def pose_matrix(position, angles) -> np.ndarray:
    """4x4 matrix of an object at `position` turned by `angles` = (psi, theta, phi) in degrees."""
    cx, cy, cz = (math.cos(math.radians(a)) for a in angles)
    sx, sy, sz = (math.sin(math.radians(a)) for a in angles)
    m = np.eye(4)
    m[:3, :3] = (
        (cz * cy, cz * sy * sx - sz * cx, cz * sy * cx + sz * sx),
        (sz * cy, sz * sy * sx + cz * cx, sz * sy * cx - cz * sx),
        (-sy, cy * sx, cy * cx),
    )
    m[:3, 3] = position
    return m


def matrix_pose(matrix) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    """Inverse of `pose_matrix`: (position, (psi, theta, phi) in degrees) of a rotation + translation matrix."""
    m = np.asarray(matrix, dtype=float)
    sy = -float(np.clip(m[2, 0], -1.0, 1.0))
    theta = math.asin(sy)
    if abs(sy) < 1.0 - 1e-9:
        psi = math.atan2(m[2, 1], m[2, 2])
        phi = math.atan2(m[1, 0], m[0, 0])
    else:  # looking straight up / down the Y rotation: only psi -/+ phi is defined, keep phi = 0
        psi = math.atan2(sy * m[0, 1], m[1, 1])
        phi = 0.0
    x, y, z = (float(v) for v in m[:3, 3])
    return (x, y, z), (math.degrees(psi) + 0.0, math.degrees(theta) + 0.0, math.degrees(phi) + 0.0)


def transformation_matrix(transformation) -> np.ndarray:
    """An OpenStudio `Transformation` (rotation + translation) as a 4x4 matrix."""
    import openstudio

    def point(x, y, z):
        p = transformation * openstudio.Point3d(x, y, z)
        return np.array((p.x(), p.y(), p.z()))

    origin = point(0.0, 0.0, 0.0)
    m = np.eye(4)
    for k, axis in enumerate(((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))):
        m[:3, k] = point(*axis) - origin
    m[:3, 3] = origin
    return m


def local_pose(obj, type_name: str):
    """(position, (psi, theta, phi)) of a model daylighting object, relative to its space."""
    prefix = (
        "originXCoordinate originYCoordinate originZCoordinate"
        if type_name == MAP
        else ("positionXCoordinate positionYCoordinate positionZCoordinate")
    )
    position = tuple(getattr(obj, name)() for name in prefix.split())
    angles = (obj.psiRotationAroundXAxis(), obj.thetaRotationAroundYAxis(), obj.phiRotationAroundZAxis())
    return position, angles


def set_local_pose(obj, type_name: str, position, angles) -> None:
    """Write position and rotation of a model daylighting object (relative to its space)."""
    stem = "Origin" if type_name == MAP else "Position"
    for axis, value in zip("XYZ", position, strict=True):
        getattr(obj, f"set{stem}{axis}Coordinate")(float(value))
    obj.setPsiRotationAroundXAxis(float(angles[0]))
    obj.setThetaRotationAroundYAxis(float(angles[1]))
    obj.setPhiRotationAroundZAxis(float(angles[2]))
