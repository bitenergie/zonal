"""Rooms with several floor or ceiling heights (core/rooms/stepped_rooms.py) in Rebuild Rooms."""

import itertools
import math

import pytest

from test_rebuild_core import box, shell
from zonal.core.rooms import rebuild_core as rb
from zonal.core.rooms import room_faces
from zonal.core.rooms.exterior_shell import extract, measure
from zonal.core.rooms.footprint import footprint
from zonal.core.rooms.model_check import Surface, check
from zonal.core.rooms.stepped_rooms import drop_doubles, steps
from zonal.core.rooms.wall_align import stitch


def flat(x0, y0, x1, y1, z, up):
    corners = [(x, y, z) for x, y in box(x0, y0, x1, y1)]
    return corners if up else corners[::-1]


def wall(a, b, z0, z1):
    return [(*a, z0), (*b, z0), (*b, z1), (*a, z1)]


def stepped(x=0.0, low=0.0, high=5.0, middle=3.0, end=8.0):
    """Shell 8 m x 4 m: up to `middle` high in front of x + 4, from `low` to `high` behind."""
    m, e = x + 4, x + end
    faces = [
        flat(x, 0, m, 4, 0, False),
        flat(m, 0, e, 4, low, False),
        flat(x, 0, m, 4, middle, True),
        flat(m, 0, e, 4, high, True),
        wall((x, 0), (m, 0), 0, middle),
        wall((m, 0), (e, 0), low, high),
        wall((e, 0), (e, 4), low, high),
        wall((e, 4), (m, 4), low, high),
        wall((m, 4), (x, 4), 0, middle),
        wall((x, 4), (x, 0), 0, middle),
        wall((m, 4), (m, 0), middle, high),
    ]
    if low:
        faces.append(wall((m, 0), (m, 4), 0, low) if low > 0 else wall((m, 4), (m, 0), low, 0))
    return faces


def built(shells, **kw):
    rooms, skipped = rb.rebuild(shells, **kw)
    assert not skipped
    return {r.name: r for r in rooms}


def volume(room):
    found = measure([f for _, f in room.faces])
    assert found["open"] == 0
    return found["volume"]  # positive: normals point out


def test_two_ceiling_heights():
    room = built({"a": stepped()})["a"]
    assert sorted((p.z0, p.z1) for p in room.parts) == [(0, 3), (0, 5)]
    assert volume(room) == pytest.approx(48 + 80)
    assert [kind for kind, _ in room.faces].count("floor") == 1  # level floors stay in one piece
    assert (room.z0, room.z1, room.area) == (0, 5, 32)


@pytest.mark.parametrize(("low", "size"), [(-1.0, 48 + 96), (1.0, 48 + 64)])
def test_two_floor_heights(low, size):
    room = built({"a": stepped(low=low)})["a"]
    assert volume(room) == pytest.approx(size)
    assert sorted({f[0][2] for kind, f in room.faces if kind == "floor"}) == sorted([0, low])


def test_a_simple_room_stays_one_block():
    room = built({"a": shell(box(0, 0, 4, 3))})["a"]
    assert not room.parts and len(room.faces) == 6


@pytest.mark.parametrize("high", [3.2, 3.25])
def test_a_small_difference_is_no_step(high):
    assert not built({"a": stepped(high=high)})["a"].parts


def test_ceiling_missing_over_one_part():
    faces = stepped()
    del faces[2]
    block = footprint(faces)
    parts = steps(faces, block[:3] if not isinstance(block, str) else None)
    assert len(parts) in (0, 2)  # never a part without a height
    assert all(high - low >= 0.5 for _, low, high in parts)


def test_neighbours_of_both_parts_share_the_walls():
    """The part next to a wall must not hide the neighbour 40 cm away."""
    rooms = built({"a": stepped(), "b": shell(box(8.4, 0, 12, 4), 0, 5), "c": shell(box(-4, 0, -0.4, 4))})
    ends = {round(p[0], 3) for lp in rooms["a"].loops for p in lp}
    assert max(ends) == min(round(p[0], 3) for p in rooms["b"].loops[0])
    assert min(ends) == max(round(p[0], 3) for p in rooms["c"].loops[0])
    assert volume(rooms["a"]) > 0


def test_fallback_is_one_block(monkeypatch):
    from zonal.core.rooms import rebuild_core

    monkeypatch.setattr(rebuild_core, "united", lambda parts, tol: ([], []))
    room = built({"a": stepped()})["a"]
    assert not room.parts and volume(room) > 0


def test_exterior_shell_keeps_the_step():
    rooms, _ = rb.rebuild({"a": stepped()})
    found = measure(extract(rooms, {}, 0.45, 15.0).polygons())
    assert found["open"] == 0 and found["volume"] == pytest.approx(128, rel=1e-3)


def test_check_compares_heights_at_each_place():
    """A room above the low part of a stepped room does not overlap it."""
    a = [Surface(f"a{i}", "a", f) for i, f in enumerate(stepped())]
    b = [Surface(f"b{i}", "b", f) for i, f in enumerate(shell(box(0, 0, 4, 4), 3, 5))]
    assert "OVERLAP" not in {f.kind for f in check([*a, *b])}
    c = [Surface(f"c{i}", "c", f) for i, f in enumerate(shell(box(4, 0, 8, 4), 3, 5))]
    assert "OVERLAP" in {f.kind for f in check([*a, *c])}


def test_short_facets_of_a_curved_wall_stay():
    """Closing up the parts may not drop them where nothing has moved."""
    arc = [(8 + 1.5 * math.sin(math.pi * k / 12), 2 - 2 * math.cos(math.pi * k / 12)) for k in range(13)]
    faces = [f for i, f in enumerate(stepped()) if i not in (1, 3, 6)]
    outline = [(4, 0), *[(round(x, 4), round(y, 4)) for x, y in arc], (4, 4)]
    faces += [[(*p, 0) for p in reversed(outline)], [(*p, 5) for p in outline]]
    faces += [wall(a, b, 0, 5) for a, b in itertools.pairwise(outline[1:-1])]
    room = built({"a": faces})["a"]
    assert room.parts and sum(p[0] > 8.01 for p in room.loops[0]) == 11


def test_stitch_looks_past_the_part_next_door():
    """The high part has the low one at its wall and the corridor 40 cm away; both parts follow the corridor."""
    corridor = rb.Room("corridor", [box(4.4, -10, 8, 14)], 3, 6)
    low, high = rb.Room("a", [box(4, 0, 8, 4)], 0, 3), rb.Room("a", [box(0, 0, 4, 4)], 0, 6)
    stitch([corridor, low, high], 0.5)
    assert max(p[0] for p in high.loops[0]) == pytest.approx(4.4)
    assert min(p[0] for p in low.loops[0]) == pytest.approx(4.4)


def gallery(low=2.8):
    """A gallery beside a high hall (x 4 to 8) whose shell also has the upper part of the hall."""
    return stepped(x=0.0, low=low, high=5.0, middle=5.0)


def test_part_inside_another_room_is_left_out():
    shells = {"gallery": gallery(), "hall": shell(box(4, 0, 8, 4), 0, 5.2)}
    rooms = built(shells)
    room = rooms["gallery"]
    assert room.dropped == [("hall", pytest.approx(16))] and room.area == pytest.approx(16)
    assert max(p[0] for lp in room.loops for p in lp) == pytest.approx(4)
    assert volume(room) == pytest.approx(16 * room.z1) and volume(rooms["hall"]) == pytest.approx(16 * 5.2)


def test_part_partly_inside_another_room_stays():
    room = built({"gallery": gallery(), "hall": shell(box(6, 0, 12, 4), 0, 5.2)})["gallery"]
    assert not room.dropped and len(room.parts) == 2


def test_part_inside_a_hole_is_no_double():
    ring = rb.Room("ring", [box(0, 0, 12, 12), box(4, 4, 8, 8)[::-1]], 0, 5)
    inner, side = rb.Room("a", [box(4.1, 4.1, 7.9, 7.9)], 0, 3), rb.Room("a", [box(20, 0, 24, 4)], 0, 3)
    rooms, dropped = drop_doubles({"a": [inner, side]}, [ring, inner, side])
    assert not dropped and len(rooms) == 3
    solid = rb.Room("ring", [box(0, 0, 12, 12)], 0, 5)
    rooms, dropped = drop_doubles({"a": [inner, side]}, [solid, inner, side])
    assert list(dropped) == ["a"] and inner not in rooms


def _under_a_shed_roof():
    """10 x 6 m, the roof rises from 6 to 7 m; from x = 6 on the floor lies at 3 m, above another room."""
    roof = lambda x: 6 + x / 10
    return [
        [(0, 0, 0), (0, 6, 0), (6, 6, 0), (6, 0, 0)],
        [(6, 0, 3), (6, 6, 3), (10, 6, 3), (10, 0, 3)],
        [(6, 0, 0), (6, 6, 0), (6, 6, 3), (6, 0, 3)],
        [(0, 0, roof(0)), (10, 0, roof(10)), (10, 6, roof(10)), (0, 6, roof(0))],
        [(0, 0, 0), (6, 0, 0), (6, 0, 3), (10, 0, 3), (10, 0, roof(10)), (0, 0, roof(0))],
        [(0, 6, 0), (0, 6, roof(0)), (10, 6, roof(10)), (10, 6, 3), (6, 6, 3), (6, 6, 0)],
        [(0, 0, 0), (0, 0, roof(0)), (0, 6, roof(0)), (0, 6, 0)],
        [(10, 0, 3), (10, 6, 3), (10, 6, roof(10)), (10, 0, roof(10))],
    ]


def test_floor_steps_under_a_sloped_roof():
    from zonal.core.rooms import rebuild_core as rb
    from zonal.core.rooms.exterior_shell import extract  # noqa: F401  (imports the module the parts are used by)
    from zonal.core.rooms.stepped_rooms import floor_area

    below = [
        [(6.2, 0, 0), (6.2, 6, 0), (10, 6, 0), (10, 0, 0)],
        [(6.2, 0, 2.8), (10, 0, 2.8), (10, 6, 2.8), (6.2, 6, 2.8)],
        [(6.2, 0, 0), (10, 0, 0), (10, 0, 2.8), (6.2, 0, 2.8)],
        [(10, 0, 0), (10, 6, 0), (10, 6, 2.8), (10, 0, 2.8)],
        [(10, 6, 0), (6.2, 6, 0), (6.2, 6, 2.8), (10, 6, 2.8)],
        [(6.2, 6, 0), (6.2, 0, 0), (6.2, 0, 2.8), (6.2, 6, 2.8)],
    ]
    rooms, skipped = rb.rebuild({"hall": _under_a_shed_roof(), "below": below})
    assert not skipped
    hall, low = next(r for r in rooms if r.name == "hall"), next(r for r in rooms if r.name == "below")
    assert len(hall.parts) == 2 and room_faces.is_closed(hall.faces)
    assert {round(p[2], 3) for kind, f in hall.faces if kind == "floor" for p in f} == {0.0, 3.0}
    assert abs(floor_area(hall.faces) - 60) < 1e-3
    # the ceiling below meets the raised floor, the walls between them one line
    assert {round(p[2], 3) for kind, f in low.faces if kind == "ceiling" for p in f} == {3.0}
    step = [f for kind, f in hall.faces if kind == "wall" and max(p[2] for p in f) <= 3.0 + 1e-6]
    edge = min(p[0] for lp in low.loops for p in lp)
    assert step and all(abs(p[0] - edge) < 1e-6 for f in step for p in f)


def test_floor_of_a_sloped_room_ignores_a_crumb_below():
    from zonal.core.rooms import rebuild_core as rb

    faces = [
        [(0, 0, 3), (0, 6, 3), (10, 6, 3), (10, 0, 3)],
        [(0, 0, 1), (0, 0.3, 1), (0.3, 0.3, 1), (0.3, 0, 1)],
        [(0, 0, 6), (10, 0, 7), (10, 6, 7), (0, 6, 6)],
    ]
    rooms, _ = rb.rebuild({"attic": faces})
    assert rooms[0].z0 == 3.0 and not rooms[0].parts
