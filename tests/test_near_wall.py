"""Places for windows without a wall (core/rooms/near_wall.py)."""

import math

import pytest

from zonal.core.geom.geometry import polygon_area, polygon_normal_unit
from zonal.core.rooms.near_wall import nearest_place

WALL = [(0, 0, 0), (6, 0, 0), (6, 0, 3), (0, 0, 3)]  # faces -y


def window(angle=0.0, lean=0.0, x=3.0, y=-1.5, w=1.0, h=1.5):
    """Window with its foot at (x, y, 1), turned in plan and leaning (degrees)."""
    a, b = math.radians(angle), math.radians(lean)
    along, up = (math.cos(a), math.sin(a), 0), (-math.sin(a) * math.sin(b), math.cos(a) * math.sin(b), math.cos(b))
    corners = [(-w / 2, 0), (w / 2, 0), (w / 2, h), (-w / 2, h)]
    return [tuple(o + s * along[i] + t * up[i] for i, o in enumerate((x, y, 1.0))) for s, t in corners]


def test_turned_and_leaning_window_keeps_its_size():
    opening = window(angle=25, lean=10)
    i, placed, distance, angle = nearest_place(opening, [(WALL, [])], 2.0)
    assert i == 0 and angle == pytest.approx(25) and 1.0 < distance <= 2.0
    assert all(p[1] == pytest.approx(0) for p in placed)
    assert polygon_area(placed) == pytest.approx(polygon_area(opening))
    assert polygon_normal_unit(placed) == pytest.approx((0, -1, 0))
    assert min(p[2] for p in placed) == pytest.approx(1.0, abs=0.05)


@pytest.mark.parametrize(
    "opening", [window(angle=35), window(angle=180), window(y=-2.1), window(w=6.5), window(h=3.2), window(x=9)]
)
def test_no_place(opening):
    """Turned too far, facing the other way, too far away, too wide, too high, beside the wall."""
    assert nearest_place(opening, [(WALL, [])], 2.0) is None


def test_window_moves_inside_the_wall():
    _, placed, *_ = nearest_place(window(x=6.2), [(WALL, [])], 2.0)
    assert max(p[0] for p in placed) == pytest.approx(5.98)


def test_window_stays_clear_of_others():
    there = [(2.4, 0, 1), (3.4, 0, 1), (3.4, 0, 2.5), (2.4, 0, 2.5)]
    _, placed, *_ = nearest_place(window(), [(WALL, [there])], 2.0)
    assert min(p[0] for p in placed) > 3.4
    full = [(0.1, 0, 0.1), (5.9, 0, 0.1), (5.9, 0, 2.9), (0.1, 0, 2.9)]
    assert nearest_place(window(), [(WALL, [full])], 2.0) is None


def test_nearest_wall_wins_and_a_notch_is_avoided():
    far = [(x, 1, z) for x, _, z in WALL]
    assert nearest_place(window(), [(far, []), (WALL, [])], 3.0)[0] == 1
    notched = [(0, 0, 0), (2.8, 0, 0), (2.8, 0, 2.9), (3.2, 0, 2.9), (3.2, 0, 0), (6, 0, 0), (6, 0, 3), (0, 0, 3)]
    _, placed, *_ = nearest_place(window(), [(notched, [])], 2.0)
    xs = [p[0] for p in placed]
    assert max(xs) <= 2.8 or min(xs) >= 3.2


def test_other_units():
    k = 1000.0
    wall, opening = ([tuple(c * k for c in p) for p in poly] for poly in (WALL, window(angle=20)))
    _, placed, distance, _ = nearest_place(opening, [(wall, [])], 2.0 * k, scale=1 / k)
    assert polygon_area(placed) == pytest.approx(1.5 * k * k) and distance < 2.0 * k
