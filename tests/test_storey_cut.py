"""Tests for core/rooms/storey_cut.py (pure python)."""

import pytest

from test_rebuild_core import box, shell
from zonal.core.geom.tools_geometry import area2d
from zonal.core.rooms.storey_cut import cut_levels, level_pieces, storey_index, storey_name


def test_levels_with_another_ground_floor_height():
    assert cut_levels(0, 13, 0, 3) == [3, 6, 9, 12]
    assert cut_levels(0, 13, 0, 3, margin=1.5) == [3, 6, 9]
    assert cut_levels(0, 10, 0, 3, ground=4) == [4, 7]
    assert cut_levels(-6, 3, 0, 3) == [-3, 0]
    assert [storey_index(z, 0, 3, 4) for z in (-0.1, 0, 3.9, 4, 7)] == [-1, 0, 0, 1, 2]
    assert [storey_name(k) for k in (-1, 0, 1)] == ["Basement 1", "Story 1", "Story 2"]


def test_level_pieces_of_a_prism_and_an_open_shell():
    faces = shell(box(0, 0, 4, 3), 0, 6)
    (piece,) = level_pieces(faces, 3.0)
    assert area2d(piece) == pytest.approx(12)
    walls = [f for f in faces if len({p[2] for p in f}) > 1]
    assert level_pieces([f for f in faces if f is not walls[0]], 3.0) is None


def test_level_pieces_only_where_the_space_goes_on_above():
    """A podium up to the level with a tower on it, whose walls are one surface each."""
    podium, tower = shell(box(4, 0, 8, 3), 0, 3), shell(box(0, 0, 4, 3), 0, 6)
    inner = [f for f in podium if {p[0] for p in f} == {4}]
    faces = [f for f in podium if f not in inner]
    for f in tower:
        faces.append([(x, y, max(z, 3)) for x, y, z in f] if {p[0] for p in f} == {4} else f)
    (piece,) = level_pieces(faces, 3.0)
    assert area2d(piece) == pytest.approx(12) and max(p[0] for p in piece) == pytest.approx(4)


def test_level_pieces_around_a_courtyard():
    hole = box(1, 1, 2, 2)
    faces = shell(box(0, 0, 4, 3), 0, 6) + [f[::-1] for f in shell(hole, 0, 6)]
    pieces = level_pieces(faces, 3.0)
    assert len(pieces) == 2 and sum(map(area2d, pieces)) == pytest.approx(11)


def test_next_storey():
    from zonal.core.rooms.storey_cut import next_storey

    assert next_storey("Level 1", {"Level 1"}) == "Level 2"
    assert next_storey("Story 1", {"Story 1", "Story 2"}) == "Story 3"
    assert next_storey("Ground", {"Ground"}) == "Ground 2"
    assert next_storey("", set()) == "Story 1"
