"""Outline maths of the cleanup commands (core/geom/cleanup_core.py)."""

import pytest

from zonal.core.geom import cleanup_core as cc


def dedupe(loop):
    """The outline without repeated vertices."""
    out = []
    for p in loop:
        q = (round(p[0], 4), round(p[1], 4))
        if q not in out:
            out.append(q)
    return out


def test_bowtie_keeps_the_largest_part():
    new = cc.largest_part([(0, 0), (4, 4), (4, 0), (0, 2)])
    assert sorted(dedupe(new)) == [(1.3333, 1.3333), (4, 0), (4, 4)]


def test_simple_outline_is_unchanged():
    loop = [(0, 0), (4, 0), (4, 3), (0, 3)]
    assert cc.largest_part(loop) == loop
    assert cc.remove_short(loop, 0.5) == (loop, 0)


def test_corner_notch_becomes_a_corner():
    loop = [(0, 0), (4, 0), (4, 2.8), (3.8, 2.8), (3.8, 3), (0, 3)]
    new, n = cc.remove_short(loop, 0.5)
    assert n == 2
    assert dedupe(new) == [(0, 0), (4, 0), (4, 3), (0, 3)]


def test_notch_in_a_wall_becomes_straight():
    loop = [(0, 0), (2, 0), (2, 0.2), (2.2, 0.2), (2.2, 0), (4, 0), (4, 3), (0, 3)]
    new, n = cc.remove_short(loop, 0.5)
    assert n == 3
    assert dedupe(new) == [(0, 0), (2.1, 0), (4, 0), (4, 3), (0, 3)]


def test_step_moves_the_inner_wall_out():
    loop = [(0, 0), (4, 0), (4, 2), (3.8, 2), (3.8, 4), (0, 4)]
    new, n = cc.remove_short(loop, 0.5)
    assert n == 1
    assert dedupe(new) == [(0, 0), (4, 0), (4, 2), (4, 4), (0, 4)]


@pytest.mark.parametrize("depth", [0.1, -0.1])
@pytest.mark.parametrize("reverse", [False, True])
def test_wide_u_shape_is_projected_onto_the_walls_beside_it(depth, reverse):
    loop = [(0, 0), (1.5, 0), (1.5, depth), (2.5, depth), (2.5, 0), (4, 0), (4, 3), (0, 3)]
    if reverse:
        loop.reverse()
    new, n = cc.remove_short(loop, 0.2)
    assert n == 2
    assert sorted(dedupe(new)) == sorted([(0, 0), (1.5, 0), (2.5, 0), (4, 0), (4, 3), (0, 3)])


def test_narrow_slot_is_closed():
    loop = [(0, 0), (2, 0), (2, 1), (2.1, 1), (2.1, 0), (4, 0), (4, 3), (0, 3)]
    new, n = cc.remove_short(loop, 0.2)
    assert n
    assert all(y in (0, 3) for _x, y in new)


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize(
    "loop, expected",
    [
        (  # slot
            [(0, 0), (2, 0), (2, 1), (2.1, 1), (2.1, 0.6), (4, 0.6), (4, 3), (0, 3)],
            [(0, 0), (2, 0), (2, 0.6), (4, 0.6), (4, 3), (0, 3)],
        ),
        (  # fin
            [(0, 0), (4, 0), (4, 3), (2.1, 3), (2.1, 4), (2, 4), (2, 3.5), (0, 3.5)],
            [(0, 0), (4, 0), (4, 3), (2.1, 3), (2.1, 3.5), (0, 3.5)],
        ),
        (  # sliver at a corner
            [(0, 0), (4, 0), (4, 3), (3.9, 3), (3.9, 1), (0, 1)],
            [(0, 0), (4, 0), (4, 1), (0, 1)],
        ),
    ],
)
def test_u_turn_with_unequal_sides_keeps_the_longer_one(loop, expected, reverse):
    new, n = cc.remove_short(loop[::-1] if reverse else loop, 0.2)
    assert n == 2
    points = dedupe([(round(x, 6), round(y, 6)) for x, y in new])
    assert sorted(set(points)) == sorted(expected)


def test_collinear_pieces_count_as_one_segment():
    loop = [(i * 0.1, 0) for i in range(20)] + [(2, 0), (2, 2), (0, 2)]
    assert cc.remove_short(loop, 0.5) == (loop, 0)


def test_all_short_outline_is_unchanged():
    loop = [(0, 0), (0.1, 0), (0.1, 0.1), (0, 0.1)]
    assert cc.remove_short(loop, 0.5) == (loop, 0)


def test_keyhole_splits_into_outline_and_hole():
    pts = [(0, 0), (4, 0), (4, 4), (0, 4), (0, 0), (1, 1), (1, 2), (2, 2), (2, 1), (1, 1)]
    outer, hole = cc.keyhole_loops(pts)
    assert sorted(pts[i] for i in outer) == [(0, 0), (0, 4), (4, 0), (4, 4)]
    assert sorted(pts[i] for i in hole) == [(1, 1), (1, 2), (2, 1), (2, 2)]
