"""Closed polygons and their shared edges (core/geom/closedness.py)."""

import pytest

from test_rebuild_core import box, shell
from zonal.core.geom.closedness import edge_uses, open_length


def test_every_edge_of_a_closed_room_is_used_twice():
    points, uses = edge_uses(shell(box(0, 0, 4, 3), 0, 3))
    assert len(points) == 8 and len(uses) == 12 and set(uses.values()) == {2}


def test_the_edges_of_a_missing_face_are_open():
    faces = shell(box(0, 0, 4, 3), 0, 3)
    assert open_length(faces) == 0
    assert open_length(faces[1:]) == pytest.approx(14)
    assert open_length([]) == 0


def test_a_corner_on_the_edge_of_another_face_divides_it():
    wall = [(0, 0, 0), (4, 0, 0), (4, 0, 3), (0, 0, 3)]
    floors = [[(0, 0, 0), (1, 0, 0), (1, -2, 0), (0, -2, 0)], [(1, 0, 0), (4, 0, 0), (4, -2, 0), (1, -2, 0)]]
    points, uses = edge_uses([wall, *floors])
    shared = {tuple(sorted((points[a], points[b]))) for (a, b), n in uses.items() if n == 2}
    assert shared == {((0, 0, 0), (1, 0, 0)), ((1, 0, 0), (4, 0, 0)), ((1, -2, 0), (1, 0, 0))}


def test_corners_closer_than_the_tolerance_are_one():
    faces = shell(box(0, 0, 4, 3), 0, 3)
    faces[0] = [(x + 0.004, y, z) for x, y, z in faces[0]]
    assert open_length(faces, 0.01) == 0
    assert open_length(faces, 0.001) > 0
