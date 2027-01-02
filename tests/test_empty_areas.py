"""Tests for core/rooms/empty_areas.py (pure python)."""

import pytest

from test_rebuild_core import box, shell
from zonal.core.geom.mesh2d_core import faces_from_segments
from zonal.core.geom.tools_geometry import area2d
from zonal.core.rooms import outlines, room_faces
from zonal.core.rooms import rebuild_core as rb
from zonal.core.rooms.empty_areas import Filling


def ring(z0=0.0, z1=3.0, x=(4, 6), y=(4, 6), prefix=""):
    """Four rooms around the hole x, y in a 10 x 10 storey."""
    return {
        prefix + "south": shell(box(0, 0, 10, y[0]), z0, z1),
        prefix + "north": shell(box(0, y[1], 10, 10), z0, z1),
        prefix + "west": shell(box(0, y[0], x[0], y[1]), z0, z1),
        prefix + "east": shell(box(x[1], y[0], 10, y[1]), z0, z1),
    }


def fill(shells, **known):
    filling = Filling(**known)
    rooms, skipped = rb.rebuild(shells, filling=filling)
    assert all(room_faces.is_closed(r.faces) for r in rooms)
    return {r.name: r for r in rooms}, filling, skipped


def window(x, z=1.0):
    return [(x, 4.5, z), (x, 5.5, z), (x, 5.5, z + 1), (x, 4.5, z + 1)]


def test_hole_between_rooms_becomes_a_room():
    rooms, filling, _ = fill(ring())
    new = rooms["Empty Area 1"]
    assert outlines.area_of(new.loops) == pytest.approx(4.0) and (new.z0, new.z1) == (0.0, 3.0)
    assert set(filling.sources["Empty Area 1"]) == {"north", "south", "east", "west"}
    assert not filling.notes


def test_nothing_is_added_without_filling():
    rooms, _ = rb.rebuild(ring())
    assert len(rooms) == 4


def narrow():
    """A gap of 0.46 m, just too wide for the alignment."""
    outlines = [(0, 0, 10, 4), (0, 4, 2, 10), (8, 4, 10, 10), (2, 4.46, 8, 10)]
    return {f"r{i}": shell(box(*outline)) for i, outline in enumerate(outlines)}


@pytest.mark.parametrize("shells", [ring(x=(4, 4.9), y=(4, 4.9)), narrow()])
def test_small_and_narrow_areas_go_to_a_neighbour(shells):
    rooms, _, _ = fill(shells)
    assert len(rooms) == 4
    assert sum(outlines.area_of(r.loops) for r in rooms.values()) == pytest.approx(100.0, abs=0.1)


def test_open_side_is_not_filled():
    shells = ring()
    del shells["east"]
    assert len(fill(shells)[0]) == 3


def test_courtyard_stays_open_on_all_storeys():
    shells = ring() | ring(3.0, 6.0, prefix="upper ")
    # only the upper storey has a window
    rooms, filling, _ = fill(shells, windows=[window(4, 4.0)], courtyard=4.0)
    assert len(rooms) == 8
    assert len(filling.notes) == 2 and all("courtyard" in n for n in filling.notes)


def test_area_smaller_than_a_courtyard_is_filled_despite_windows():
    shells = ring() | ring(3.0, 6.0, prefix="upper ")
    rooms, filling, _ = fill(shells, windows=[window(4), window(4, 4.0)])
    assert {"Empty Area 1", "Empty Area 2"} < set(rooms) and not filling.notes
    large = ring(x=(3, 7), y=(3, 7))  # 16 m²
    assert len(fill(large, windows=[window(3)])[0]) == 4
    assert len(fill(large, windows=[window(3)], courtyard=17.0)[0]) == 5
    assert len(fill(large)[0]) == 5  # no window: a missing room


def test_small_area_over_a_courtyard_is_filled():
    shells = ring(x=(3, 7), y=(3, 7)) | ring(3.0, 6.0, x=(3, 6.5), y=(3, 6.5), prefix="upper ")  # 16 m² below 12 m²
    rooms, filling, _ = fill(shells, windows=[window(3)])
    assert rooms["Empty Area 1"].z0 == 3.0 and len(rooms) == 9
    assert len(filling.notes) == 1 and "16.0 m²" in filling.notes[0]


def test_window_under_a_room_above_is_no_courtyard():
    shells = ring() | {"above": shell(box(0, 0, 10, 10), 3.0, 6.0)}
    assert "Empty Area 1" in fill(shells, windows=[window(4)], courtyard=0.0)[0]


def test_double_height_room_fills_the_upper_storey():
    shells = ring() | ring(3.0, 6.0, prefix="upper ") | {"hall": shell(box(4, 4, 6, 6), 0.0, 6.0)}
    assert len(fill(shells)[0]) == 9


def test_place_of_other_rooms_is_not_filled():
    middle = shell(box(4, 4, 6, 6))
    assert len(fill(ring(), others={"middle": middle})[0]) == 4
    no_outline = middle[2:4]  # two walls: no outline, but something is there
    rooms, filling, _ = fill(ring(), others={"middle": no_outline})
    assert len(rooms) == 4 and "middle" in filling.notes[0]


def test_free_standing_room_is_left_out_of_the_new_one():
    rooms, _, _ = fill(ring(x=(2, 8), y=(2, 8)) | {"core": shell(box(4, 4, 6, 6))})
    assert outlines.area_of(rooms["Empty Area 1"].loops) == pytest.approx(32.0)


def test_taken_names_are_skipped():
    assert "Empty Area 2" in fill(ring(), taken={"Empty Area 1"})[0]


def test_overlapping_rooms_are_reported():
    shells = {"a": shell(box(0, 0, 6, 5)), "b": shell(box(4, 0, 10, 5))}
    assert fill(shells)[1].notes == ["a and b overlap by 10.0 m²"]
    crossing = {f"r{i}": shell(box(3 * i, -2, 3 * i + 2, 7)) for i in range(3)}
    notes = fill({"long": shell(box(0, 0, 9, 5)), **crossing})[1].notes
    assert notes == ["long overlaps 3 other rooms by 30.0 m² in total"]


def test_cells_have_no_backwards_copy():
    """A loop hanging on a single edge inside another one."""
    loops = [box(0, 0, 10, 10), box(4, 4, 6, 6)]
    segments = [((*a, 0.0), (*b, 0.0)) for lp in loops for a, b in zip(lp, lp[1:] + lp[:1])]
    verts, cells, _ = faces_from_segments([*segments, ((0, 0, 0), (4, 4, 0))])
    assert all(area2d([verts[i][:2] for i in c]) > 0 for c in cells)
