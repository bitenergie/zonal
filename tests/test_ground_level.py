"""Walls partly below ground (core/rooms/ground_level.py)."""

import pytest

from zonal.core.geom.geometry import polygon_area, polygon_normal_unit
from zonal.core.rooms.ground_level import split_at_ground


def wall(z0, z1, x0=0.0, x1=6.0, y=0.0):
    return [(x0, y, z0), (x1, y, z0), (x1, y, z1), (x0, y, z1)]


def split(face, *grounds):
    return split_at_ground(face, grounds, 0.5, 0.5)


def test_wall_is_cut_where_the_ground_wall_ends():
    face = wall(-3, 3)
    below, above = split(face, wall(-3, 0, y=0.3))
    assert [polygon_area(p) for p in (*below, *above)] == pytest.approx([18, 18])
    assert max(p[2] for p in below[0]) == min(p[2] for p in above[0]) == 0
    assert all(polygon_normal_unit(p) == pytest.approx(polygon_normal_unit(face)) for p in (*below, *above))


@pytest.mark.parametrize(
    "ground",
    [
        wall(-3, 2.8),  # only the slab is above
        wall(-3, 0, y=2),  # another wall
        wall(-3, 0)[::-1],  # faces the other way
        wall(-3, 0, x1=2),  # a third of the length
        wall(-3, 0, x0=7, x1=12),  # beside it
    ],
)
def test_wall_stays_whole(ground):
    assert split(wall(-3, 3), ground) is None


def test_wall_above_the_ground():
    face = wall(0, 3)
    assert split(face, wall(-3, 0)) == ([], [face])


def test_most_of_the_length_decides():
    below, _ = split(wall(-3, 3), wall(-3, 0, x1=4), wall(-3, 1, x0=4))
    assert max(p[2] for p in below[0]) == 0
