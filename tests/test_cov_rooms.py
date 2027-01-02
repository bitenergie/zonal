"""Damaged and unusual room shells in core/rooms: what is missing is guessed or said, never built wrongly."""

import math

import numpy as np
import pytest

from test_rebuild_core import box, gable, shell
from test_stepped_rooms import _under_a_shed_roof, flat, stepped, wall
from zonal.core.rooms import outlines, room_faces
from zonal.core.rooms import rebuild_core as rb
from zonal.core.rooms import stepped_rooms as sr
from zonal.core.rooms.exterior_shell import _Room, extract, measure
from zonal.core.rooms.footprint import footprint


def strip(columns, hits=None):
    """A plan of 2 x 2 m cells in a row with these columns (None = unknown)."""
    cells = [box(2 * i, 0, 2 * i + 2, 2) for i in range(len(columns))]
    plan = sr._Plan([e for c in cells for e in sr.loop_sides(c)])
    order = [next(i for i, c in enumerate(cells) if sr.inside_xy(p, c)) for p in plan.inner]
    known = [columns[i] for i in order]
    plan.columns = [c or () for c in known]
    return plan, known, [(hits or {}).get(i, []) for i in order], order


def by_cell(plan, order):
    return [plan.columns[order.index(i)] for i in range(len(order))]


# --- heights over one point


def test_between_faces_at_one_point():
    assert sr._between([(0, False), (3, True)]) == ((0, 3),)
    assert sr._between([(0, True), (3, False)]) == ((0, 3),)  # inside out: every second part is inside
    assert sr._between([(0, True), (3, True), (5, False)]) is None
    assert sr._between([(0, False), (0.001, True)]) == ()  # two faces at one height only divide
    assert sr._between([]) == ()


def test_hull_over_one_point():
    assert sr._hull([]) == () and sr._hull([(1, True)]) is None
    assert sr._hull([(0, False), (2, True), (5, True)]) == ((0, 5),)


def test_missing_columns_are_taken_from_the_side_with_the_same_floor():
    low, high = ((0, 3),), ((1, 5),)
    plan, known, hits, order = strip([low, None, high], {1: [(1, False)]})
    sr._guess(plan, known, hits)
    assert by_cell(plan, order) == [low, high, high]


def test_missing_columns_spread_from_cell_to_cell():
    plan, known, hits, order = strip([((0, 3),), None, None])
    sr._guess(plan, known, hits)
    assert by_cell(plan, order) == [((0, 3),)] * 3
    plan, known, hits, order = strip([None, None])
    sr._guess(plan, known, hits)
    assert by_cell(plan, order) == [(), ()]  # nothing to go by


def test_intervals():
    assert sr._joined([(3, 5), (0, 3), (7, 8)]) == ((0, 5), (7, 8))
    assert sr._minus([(0, 10)], [(-2, 0), (2, 4), (12, 13)]) == [(0, 2), (4, 10)]


def test_straight_edges_are_joined_but_not_at_corners():
    a, b, c, d = (0, 0), (1, 0), (2, 0), (3, 0)
    assert sr._straight([(a, b), (b, c), (c, d)], set(), 1e-3) == [(a, d)]
    assert sr._straight([(a, b), (b, c), (c, d)], {c}, 1e-3) == [(a, c), (c, d)]


def test_holes_go_to_the_outline_around_them():
    ring, hole, other = box(0, 0, 10, 10), box(4, 4, 6, 6)[::-1], box(20, 0, 24, 4)
    assert sr._separate([ring, hole, other]) == [[other], [ring, hole]]


# --- whole rooms


def test_stated_volume_rules_steps_out():
    assert len(sr.steps(stepped(), None, 128.0)) == 2
    assert sr.steps(stepped(), None, 1000.0) == []
    assert sr.steps(stepped(), ([box(0, 0, 8, 4)], 0, 5), better=1.0) == []  # the block is good enough


def test_shell_without_ceilings_has_no_steps():
    faces = [f for i, f in enumerate(stepped(low=1.0)) if i not in (2, 3)] + [flat(0, 0, 1, 1, 3, True)]
    assert sr.steps(faces, None) == []


def test_samples_ignore_slivers():
    points, normals, areas = sr._samples([[(0, 0, 0), (0.01, 0, 0), (0.01, 0.01, 0)]])
    assert points.shape == normals.shape == (0, 3) and not len(areas)


def test_floor_steps_need_trusted_data():
    hall = _under_a_shed_roof()
    _, z0, z1, roofs = footprint(hall)
    block = ([box(0, 0, 10, 6)], z0, z1)
    found = sr.floor_steps(hall, block, roofs)
    assert sorted(z for _, z in found) == [0, 3]
    true = 6 * 6 * 6.3 + 4 * 6 * 3.8
    assert len(sr.floor_steps(hall, block, roofs, volume=true)) == 2
    assert sr.floor_steps(hall, block, roofs, volume=10 * 6 * 6.5) == []  # that is the block
    assert sr.floor_steps(hall[1:], block, roofs) == []  # most of the floor is missing
    upside_down = [f[::-1] for f in hall]
    assert sr.raised_floors(hall, 0) == {3} and sr.raised_floors(upside_down, 0) == set()


def test_common_area_with_other_rooms():
    parts = [([box(0, 0, 4, 4)], 0, 3)]
    others = [rb.Room("b", [box(3, 0, 8, 4)], 0, 3), rb.Room("above", [box(0, 0, 4, 4)], 3, 6)]
    assert sr.overlap(parts, others) == pytest.approx(4)


def test_reasons_for_leaving_a_room_out():
    assert footprint(shell(box(0, 0, 4, 3), 0, 0.3)) == "too low"
    assert footprint(gable(), area=1000.0) == "incomplete floor and ceiling"


def test_small_holes_and_outlines_are_dropped():
    room, hole = box(0, 0, 4, 4), box(1, 1, 1.5, 1.5)[::-1]
    assert len(outlines.clean_loops([room, hole], 1e-3, 1.0, 0.05)) == 1
    assert len(outlines.clean_loops([room, hole], 1e-3, 0.1, 0.05)) == 2
    assert outlines.clean_loops([box(0, 0, 0.2, 0.2)], 1e-3, 1.0, 0.0) == []


def test_floor_beside_the_known_floors_is_the_nearest():
    room = rb.Room("a", [box(0, 0, 8, 4)], 0, 5)
    room.floors = [([box(0, 0, 4, 4)], 0.0), ([box(4, 0, 8, 4)], 1.0)]
    assert [room_faces._floor_at(room, p) for p in ((1, 1), (5, 1), (8.1, 1))] == [0.0, 1.0, 1.0]


@pytest.mark.parametrize("slope", [1.0, -1.0])
def test_wall_between_crossing_roofs_is_a_triangle(slope):
    """Two roof planes that cross above an edge: each side only gets the part where it is higher."""
    level, tilted = (0.0, 0.0, 3.0), (slope, 0.0, 3.0 - 2 * slope)  # equal at x = 2
    ((kind, face),) = room_faces._wall({}, (0, 0), (4, 0), tilted, level, 0.0, 1e-3)
    assert kind == "wall" and len(face) == 3
    assert {p[0] for p in face} == ({2, 4} if slope > 0 else {0, 2})
    assert max(p[2] for p in face) == 5 and min(p[2] for p in face) == 3


def test_closed_faces():
    faces = [("", f) for f in shell(box(0, 0, 4, 3))]
    assert room_faces.is_closed([]) and room_faces.is_closed(faces) and not room_faces.is_closed(faces[1:])
    twice = [(k, [f[0], *f]) for k, f in faces]  # a repeated corner changes nothing
    assert room_faces.is_closed(twice)


def test_move_that_the_points_do_not_tell():
    points = [(0, 0, 0), (5, 0, 0), (0, 5, 0), (0, 0, 5), (5, 5, 0), (5, 5, 5)]
    turned = [(-y, x, z) for x, y, z in points]
    turn, _shift = rb.find_move(list(zip(points, turned)), 0.01)
    assert np.allclose(turn @ (1, 0, 0), (0, 1, 0))
    assert rb.find_move(list(zip(points, turned))[1:4], 0.01) is None  # too few
    random = np.random.default_rng(1).uniform(-9, 9, (6, 3))
    assert rb.find_move(list(zip(points, map(tuple, random))), 0.01) is None


# --- exterior shell


def test_measure_counts_open_edges():
    assert measure([])["faces"] == 0
    found = measure(shell(box(0, 0, 4, 3))[1:])
    assert found["open"] == pytest.approx(14)


def test_leftover_walls_are_noted():
    rooms, _ = rb.rebuild({"a": shell(box(0, 0, 4, 3))})
    found = extract(rooms, {"rest": [wall((4, 0), (8, 0), 0, 3)]})
    assert found.notes == ["rest: not in the exterior shell, no floor or ceiling"]
    assert measure([[found.verts[i] for i in f] for f in found.faces])["volume"] == pytest.approx(36)


def test_roof_beyond_its_outline_goes_on():
    roofs = [(box(0, 0, 2, 4), (0.5, 0.0, 3.0)), (box(2, 0, 4, 4), (-0.5, 0.0, 5.0))]
    room = _Room(rb.Room("a", [box(0, 0, 5, 4)], 0, 5, roofs=roofs))
    assert room.interval((1, 1))[0][1] == roofs[0][1]
    assert room.interval((4.5, 1))[0][1] == roofs[1][1]  # the nearest roof
    assert room.interval((9, 9)) == []
    assert math.isclose(sr.height_at(roofs[1][1], (4.5, 1)), 2.75)
