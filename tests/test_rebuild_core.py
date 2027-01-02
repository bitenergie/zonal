"""Tests for core/rooms/rebuild_core.py (pure python)."""

import itertools

import pytest

from zonal.core.geom.geometry import polygon_normal_unit
from zonal.core.geom.tools_geometry import area2d, boolean_split_2d, interior_point
from zonal.core.rooms import outlines, room_faces
from zonal.core.rooms import rebuild_core as rb
from zonal.core.rooms.footprint import footprint
from zonal.core.rooms.roof_gaps import close_roof_gaps
from zonal.core.rooms.wall_align import _foot_line, _touching, move_walls, stitch


def shell(outline, z0=0.0, z1=3.0):
    """Faces of a prism over a counter-clockwise outline."""
    faces = [[(*p, z0) for p in reversed(outline)], [(*p, z1) for p in outline]]
    for a, b in zip(outline, outline[1:] + outline[:1]):
        faces.append([(*a, z0), (*b, z0), (*b, z1), (*a, z1)])
    return faces


def box(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def xs(room):
    return sorted({round(p[0], 3) for loop in room.loops for p in loop})


def test_gap_between_rooms_closes_at_midline():
    rooms, skipped = rb.rebuild({"a": shell(box(0, 0, 4, 3)), "b": shell(box(4.3, 0, 8, 3))})
    assert not skipped
    a, b = rooms
    assert xs(a) == [0, 4.15] and xs(b) == [4.15, 8]


def test_wide_gap_stays():
    rooms, _ = rb.rebuild({"a": shell(box(0, 0, 4, 3)), "b": shell(box(5, 0, 8, 3))})
    assert xs(rooms[0]) == [0, 4] and xs(rooms[1]) == [5, 8]


def test_rotated_rooms_share_corners():
    def turn(points):
        return [(0.8 * x - 0.6 * y, 0.6 * x + 0.8 * y) for x, y in points]

    rooms, _ = rb.rebuild({"a": shell(turn(box(0, 0, 4, 3))), "b": shell(turn(box(4.2, 0.1, 8, 3)))})
    corners = [{(round(x, 4), round(y, 4)) for x, y in r.loops[0]} for r in rooms]
    assert len(corners[0] & corners[1]) == 2


def test_narrow_room_is_not_flattened():
    rooms, skipped = rb.rebuild({"shaft": shell(box(0, 0, 0.3, 3))})
    assert not skipped and xs(rooms[0]) == [0, 0.3]


def test_column_notch_does_not_block_the_wall():
    notched = [(0, 0), (4, 0), (4, 1), (3.7, 1), (3.7, 1.3), (4, 1.3), (4, 3), (0, 3)]
    rooms, _ = rb.rebuild({"a": shell(notched), "b": shell(box(4.3, 0, 8, 3))})
    assert xs(rooms[0]) == [0, 4.15] and len(rooms[0].loops[0]) <= 5


def test_slab_gap_closes():
    rooms, _ = rb.rebuild({"low": shell(box(0, 0, 4, 3), 0, 2.7), "high": shell(box(0, 0, 4, 3), 3, 5.7)})
    assert rooms[0].z1 == 3


def test_outline_without_floor_comes_from_the_ceiling():
    faces = shell(box(0, 0, 4, 3))[1:]
    loops, z0, z1, roofs = footprint(faces)
    assert abs(outlines.area_of(loops) - 12) < 1e-9 and (z0, z1, roofs) == (0, 3, [])


def volume_of(faces):
    """Volume enclosed by outward facing polygons; wrong if the solid has a gap."""
    total = 0.0
    for _, f in faces:
        for b, c in itertools.pairwise(f[1:]):
            a = f[0]
            total += (
                a[0] * (b[1] * c[2] - b[2] * c[1])
                + a[1] * (b[2] * c[0] - b[0] * c[2])
                + a[2] * (b[0] * c[1] - b[1] * c[0])
            )
    return total / 6


def gable():
    """A 4 x 3 room, walls 3 m high, ridge at 4 m along x = 2."""
    faces = [[(0, 0, 0), (0, 3, 0), (4, 3, 0), (4, 0, 0)]]
    faces.append([(0, 0, 3), (2, 0, 4), (2, 3, 4), (0, 3, 3)])
    faces.append([(2, 0, 4), (4, 0, 3), (4, 3, 3), (2, 3, 4)])
    faces.append([(0, 0, 0), (4, 0, 0), (4, 0, 3), (2, 0, 4), (0, 0, 3)])
    faces.append([(4, 3, 0), (0, 3, 0), (0, 3, 3), (2, 3, 4), (4, 3, 3)])
    faces.append([(4, 0, 0), (4, 3, 0), (4, 3, 3), (4, 0, 3)])
    faces.append([(0, 3, 0), (0, 0, 0), (0, 0, 3), (0, 3, 3)])
    return faces


def test_sloped_roof_is_kept():
    rooms, skipped = rb.rebuild({"a": gable()})
    assert not skipped
    assert abs(volume_of(rooms[0].faces) - 42) < 1e-6
    assert max(p[2] for _, f in rooms[0].faces for p in f) == 4


def test_roof_follows_a_moved_wall():
    rooms, _ = rb.rebuild({"a": gable(), "b": shell(box(4.3, 0, 8, 3))})
    roofed = rooms[0]
    assert xs(roofed) == [0, 4.15]
    east = [p for kind, f in roofed.faces if kind == "wall" for p in f if abs(p[0] - 4.15) < 1e-6]
    assert abs(max(p[2] for p in east) - 2.925) < 1e-6  # the roof goes on down


def test_leaning_wall_is_made_vertical():
    faces = shell(box(0, 0, 4, 3))
    faces[2] = [(0, 0, 0), (4, 0, 0), (4, 0.05, 3), (0, 0.05, 3)]
    assert not rb.rebuild({"a": faces})[1]


def test_floor_with_hole_and_second_part():
    loops = [box(0, 0, 6, 6), box(2, 2, 4, 4)[::-1], box(10, 0, 12, 2)]
    pieces = outlines.flat_pieces(loops)
    assert len(pieces) == 3
    assert abs(sum(area2d(p) for p in pieces) - 36) < 1e-6


def test_gbxml_shells_in_metres(tmp_path):
    point = "<CartesianPoint><Coordinate>{}</Coordinate><Coordinate>0</Coordinate><Coordinate>0</Coordinate></CartesianPoint>"
    path = tmp_path / "a.xml"
    path.write_text(
        '<gbXML xmlns="http://www.gbxml.org/schema" lengthUnit="Feet"><Campus><Building><Space id="s1">'
        f"<ShellGeometry><ClosedShell><PolyLoop>{point.format(10)}</PolyLoop></ClosedShell></ShellGeometry>"
        "</Space></Building></Campus></gbXML>"
    )
    assert rb.gbxml_shells(path) == {"s1": {"faces": [[(3.048, 0.0, 0.0)]], "area": 0, "volume": 0}}


def test_tiny_jog_is_removed():
    """OpenStudio refuses surfaces thinner than a centimetre."""
    step = [(0, 0), (4, 0), (4, 3), (2, 3), (2, 3.008), (0, 3.008)]
    rooms, _ = rb.rebuild({"a": shell(step)}, gap=0.001, segment=0.0)
    assert not any(room_faces.is_sliver(f) for _, f in rooms[0].faces)
    assert len([f for kind, f in rooms[0].faces if kind == "wall"]) == 4
    assert room_faces.is_closed(rooms[0].faces)


def test_stated_volume_accepts_a_room_with_a_doubled_area():
    areas = {"a": 24.0}
    assert not rb.rebuild({"a": shell(box(0, 0, 4, 3))}, areas=areas, volumes={"a": 36.0})[1]


def test_incomplete_shell_is_not_rebuilt():
    assert rb.rebuild({"a": shell(box(0, 0, 4, 3))}, areas={"a": 30.0})[1] == {"a": "incomplete floor and ceiling"}


def test_shells_move_onto_the_shared_original_wall():
    # two rooms draw their shared slanted wall differently; the original surface is one
    a = [(0, 0), (4, 0), (4.6, 3), (0, 3)]
    b = [(4.3, 0), (8, 0), (8, 3), (4.5, 3)]
    wall = [(4.1, 0, 0), (4.7, 3, 0), (4.7, 3, 3), (4.1, 0, 3)]
    rooms, _ = rb.rebuild({"a": shell(a), "b": shell(b)}, walls=[wall])
    for room in rooms:
        on_wall = [p for p in room.loops[0] if abs((p[0] - 4.1) * 3 - p[1] * 0.6) < 0.03]
        assert len(on_wall) == 2, room.loops
        assert volume_of(room.faces) > 0


def test_original_walls_do_not_flatten_a_narrow_room():
    wall = [(0.15, 0, 0), (0.15, 3, 0), (0.15, 3, 3), (0.15, 0, 3)]
    rooms, _ = rb.rebuild({"shaft": shell(box(0, 0, 0.3, 3))}, walls=[wall])
    assert xs(rooms[0]) == [0, 0.3]


def test_interior_point_of_a_flat_sliver_does_not_fail():
    assert interior_point([(0, 0), (1, 0), (2, 0)]) == (1, 0)


def test_walls_at_slightly_different_angles_are_stitched():
    # 5 degrees apart: too much for one wall direction, so alignment leaves a gap
    a = [(0, 0), (4, 0), (4, 3), (0, 3)]
    b = [(4.1, 0), (8, 0), (8, 3), (4.36, 3)]
    rooms, _ = rb.rebuild({"a": shell(a), "b": shell(b)})
    first, second = ({(round(x, 2), round(y, 2)) for x, y in r.loops[0]} for r in rooms)
    assert len(first & second) == 2, (first, second)


def test_round_room_drawn_in_small_steps_keeps_its_area():
    cells = [int((25 - (0.15 * i + 0.075) ** 2) ** 0.5 / 0.15) * 0.15 for i in range(33)]  # quarter circle
    outline = [(0.0, 0.0), (0.0, cells[0])]
    for i, y in enumerate(cells):  # clockwise steps from the top to the right
        outline += [(0.15 * i, y), (0.15 * (i + 1), y)]
    outline = [p for i, p in enumerate(outline) if p != outline[i - 1]] + [(0.15 * len(cells), 0.0)]
    size = abs(area2d(outline))
    loops = outlines.clean_loops([outline[::-1]], 1e-3, 1.0, 0.2)
    assert area2d(loops[0]) == pytest.approx(size, rel=0.03) and len(loops[0]) < 40


def ys(room):
    return sorted({round(p[1], 3) for loop in room.loops for p in loop})


def test_narrow_corridor_closes_on_both_sides():
    south, corridor, north = box(0, -5, 10, -0.4), box(0, 0, 10, 1.5), box(0, 1.9, 10, 7)
    rooms = [rb.Room(n, [lp], 0.0, 3.0, 0.0) for n, lp in (("s", south), ("c", corridor), ("n", north))]
    stitch(rooms, 0.5)
    assert ys(rooms[1]) == [-0.4, 1.9]  # half as wide again


def test_lower_room_follows_a_neighbour_that_closed_up_to_the_upper_one():
    upper = rb.Room("upper", [box(0, -4, 10, 0)], 3.0, 6.0, 0.0)
    lower = rb.Room("lower", [box(0, -2.4, 10, -0.4)], 0.0, 3.0, 0.0)
    beside = rb.Room("beside", [box(0, 0, 10, 1.5)], 0.0, 6.0, 0.0)
    stitch([upper, lower, beside], 0.5)
    assert ys(lower) == [-2.4, 0.0] and ys(beside) == [0.0, 1.5] and ys(upper) == [-4.0, 0.0]


def test_length_of_an_outline_on_walls():
    wall = [(4, 0, 0), (4, 2, 0), (4, 2, 3), (4, 0, 3)]
    assert _touching([box(0, 0, 4, 4)], [wall], 0.0, 3.0) == pytest.approx(2.0)
    assert _touching([box(0, 0, 3.9, 4)], [wall], 0.0, 3.0) == 0.0
    assert _touching([box(0, 0, 4, 4)], [wall], 3.0, 6.0) == 0.0


def outward(outline):
    """A room as surfaces with their normals pointing out."""
    return shell(outline)


def test_move_walls_leaves_matching_rooms_alone():
    # a curved shared wall of two facets: nothing is open, so nothing moves
    a = [(0, 0), (4, 0), (4.3, 1.5), (4, 3), (0, 3)]
    b = [(4, 0), (8, 0), (8, 3), (4, 3), (4.3, 1.5)]
    faces, moves, skipped = move_walls({"a": outward(a), "b": outward(b)})
    assert not faces and not moves and not skipped


def test_move_walls_joins_an_askew_wall_as_a_whole():
    b = [(4.1, 0), (8, 0), (8, 3), (4.36, 3)]
    faces, _, skipped = move_walls({"a": outward(box(0, 0, 4, 3)), "b": outward(b)})
    assert not skipped
    points = {name: [(x, y) for f in faces.get(name, outward(box(0, 0, 4, 3))) for x, y, _ in f] for name in ("a", "b")}
    walls = [sorted({(round(x, 3), round(y, 3)) for x, y in points[n] if 3.5 < x < 5}) for n in ("a", "b")]
    assert walls[0] == walls[1] and len(walls[0]) == 2, walls


def test_move_walls_keeps_a_surface_that_was_thin_before():
    thin = [(0, 0, 1), (4, 0, 1), (4, 0, 1.005), (0, 0, 1.005)]
    faces, _, _ = move_walls({"a": [*outward(box(0, 0, 4, 3)), thin], "b": outward(box(4.3, 0, 8, 3))})
    assert faces["a"][-1] is not None


def test_roof_pieces_reach_the_walls_and_each_other():
    walls = shell(box(0, 0, 8, 4))[2:]
    left = [(0.2, 0.2, 3), (3.9, 0.2, 3), (3.9, 3.8, 3), (0.2, 3.8, 3)]
    right = [(4.1, 0.2, 3), (7.8, 0.2, 3), (7.8, 3.8, 3), (4.1, 3.8, 3)]
    found = close_roof_gaps({"a": [*walls, left, right]})["a"]
    spans = [sorted({(round(x, 3), round(y, 3)) for x, y, _ in found[len(walls) + i]}) for i in (0, 1)]
    assert spans[0] == [(0, 0), (0, 4), (4, 0), (4, 4)]
    assert spans[1] == [(4, 0), (4, 4), (8, 0), (8, 4)]


def test_sloped_roof_keeps_its_plane_and_a_full_floor_stays():
    walls = shell(box(0, 0, 4, 4))[2:]
    floor = shell(box(0, 0, 4, 4))[0]
    roof = [(0.3, 0.3, 3.3), (3.7, 0.3, 3.3), (3.7, 3.7, 6.7), (0.3, 3.7, 6.7)]
    found = close_roof_gaps({"a": [*walls, floor, roof]})["a"]
    assert list(found) == [len(walls) + 1]
    assert all(abs(z - (3 + y)) < 1e-9 for _, y, z in found[len(walls) + 1])


def test_roof_with_a_repeated_point_does_not_fail():
    walls = shell(box(0, 0, 4, 4))[2:]
    roof = [(0.2, 0.2, 3), (3.8, 0.2, 3), (3.8, 0.2, 3), (3.8, 3.8, 3), (0.2, 3.8, 3)]
    found = close_roof_gaps({"a": [*walls, roof]})["a"]
    assert {(round(x, 3), round(y, 3)) for x, y, _ in found[len(walls)]} == set(box(0, 0, 4, 4))


def test_split_keeps_the_area_of_both_polygons():
    # from a real gbXML model: Blender's triangulation joins two parts by a corridor or misjudges what is shared
    pytest.importorskip("bpy")
    cases = [
        (
            [
                (5.4264, -2.8102),
                (5.1220, -3.3373),
                (5.4022, -3.2571),
                (5.5004, -3.0872),
                (3.0911, 5.9307),
                (-1.7109, -2.3867),
                (-1.6998, -2.3901),
                (-3.5998, -5.6811),
                (-3.4244, -5.7824),
                (3.1693, 5.6381),
            ],
            [
                (5.5706, -6.8760),
                (7.3038, -3.8741),
                (7.1895, -3.8081),
                (7.2822, -3.6474),
                (5.5891, -2.9334),
                (5.4623, -3.1531),
                (5.5643, -6.8724),
            ],
        ),
        (
            [
                (4.4506, -3.6131),
                (-0.2099, 4.4592),
                (-4.9339, 1.7318),
                (-4.5448, 1.0578),
                (-4.6017, 1.0249),
                (-3.7901, -0.3807),
                (-3.3665, -0.1361),
                (-3.0417, -0.6986),
                (-1.2076, 0.3603),
                (1.9276, -5.0698),
            ],
            [
                (2.8817, -4.5190),
                (2.9215, -4.5880),
                (4.4905, -3.6821),
                (-0.1758, 4.4001),
                (-4.8998, 1.6727),
                (-4.5448, 1.0578),
                (-4.6017, 1.0249),
                (-3.7901, -0.3807),
                (-3.3665, -0.1361),
                (-3.0417, -0.6986),
                (-1.2076, 0.3603),
                (1.9276, -5.0698),
            ],
        ),
    ]
    for a, b in cases:
        res = boolean_split_2d(a, b)
        if res:
            for ring, only in ((a, res[1]), (b, res[2])):
                assert abs(sum(abs(area2d(f)) for f in res[0] + only) - area2d(ring)) < 0.05


@pytest.mark.parametrize(
    "roofs",
    [
        [(box(0, 0, 4, 3), (0.1, 0.0, 3.0))],
        [(box(0, 0, 2, 3), (0.5, 0.0, 3.0)), (box(2, 0, 4, 3), (-0.5, 0.0, 5.0))],
    ],
)
@pytest.mark.parametrize("grow", [-0.2, 0.0, 0.2])
def test_sloped_room_follows_its_outline_on_all_sides(roofs, grow):
    outline = box(-grow, -grow, 4 + grow, 3 + grow)
    faces = room_faces.roofed_faces(rb.Room("r", [outline], 0.0, 3.0, roofs=roofs), 1e-3)
    assert room_faces.is_closed(faces)
    walls = [p for kind, f in faces if kind == "wall" for p in f if p[2] == 0.0]
    assert {round(p[0], 3) for p in walls} >= {-grow, 4 + grow} and min(p[0] for p in walls) == pytest.approx(-grow)
    floor = sum(-area2d([p[:2] for p in f]) for kind, f in faces if kind == "floor")
    assert floor == pytest.approx((4 + 2 * grow) * (3 + 2 * grow))


def test_sloped_roof_around_a_courtyard():
    loops = [box(0, 0, 10, 10), box(4, 4, 6, 6)[::-1]]
    room = rb.Room("r", loops, 0.0, 3.0, roofs=[(box(0, 0, 10, 10), (0.1, 0.0, 3.0))])
    faces = room_faces.roofed_faces(room, 1e-3)
    assert room_faces.is_closed(faces)
    assert sum(-area2d([p[:2] for p in f]) for kind, f in faces if kind == "floor") == pytest.approx(96.0)


def test_leaning_wall_has_its_line_at_the_foot():
    """A trapezoid: its outermost corners are one at the foot and one at the top."""
    wall = [(0, 0, 0), (3, 0, 0), (4, 0.5, 3), (1, 0.5, 3)]
    a, b = _foot_line(wall, polygon_normal_unit(wall))
    assert a[1] == pytest.approx(0) and b[1] == pytest.approx(0)
    assert sorted((round(a[0], 3), round(b[0], 3))) == [0, 4]


def test_room_with_leaning_wall_takes_the_floor():
    """The floor is 5 cm above the lowest point, as in Revit files, and larger than the ceiling."""
    low, high = box(0, 0, 6, 5), box(0, 0.4, 6, 5)
    faces = [[(*p, 0.05) for p in reversed(low)], [(*p, 4.0) for p in high]]
    for i in range(4):
        j = (i + 1) % 4
        faces.append([(*low[i], 0.0), (*low[j], 0.0), (*high[j], 4.0), (*high[i], 4.0)])
    loops, *_ = footprint(faces, area=30.0)
    assert outlines.area_of(loops) == pytest.approx(30)


def test_ceilings_a_few_millimetres_apart_get_the_most_common_height():
    shells = {
        "a": shell(box(0, 0, 4, 4), 0, 3.0),
        "b": shell(box(4.2, 0, 8, 4), 0, 3.004),
        "c": shell(box(8.2, 0, 12, 4), 0, 3.004),
        "d": shell(box(12.2, 0, 16, 4), 0, 3.1),
    }
    rooms, skipped = rb.rebuild(shells)
    assert not skipped
    assert {r.name: r.z1 for r in rooms} == {"a": 3.004, "b": 3.004, "c": 3.004, "d": 3.1}
    assert max(p[2] for r in rooms if r.name == "a" for _, f in r.faces for p in f) == 3.004


def test_unfold_closed_bridge_and_parts_that_met():
    bridge = [(0, 0), (9, 0), (9, 3), (6, 3), (6, 0), (3, 0), (3, 3), (0, 3)]  # the part from x = 3 to 6 has closed
    assert sorted(outlines.area_of([lp]) for lp in outlines.unfold([bridge], 1e-3)) == [9, 9]
    met = [box(0, 0, 4, 3), box(4, 0, 6, 3)]
    assert [outlines.area_of([lp]) for lp in outlines.unfold(met, 1e-3)] == [18]
    inside = [box(0, 0, 4, 3), box(3, 0, 4, 2)]
    assert [outlines.area_of([lp]) for lp in outlines.unfold(inside, 1e-3)] == [12]
    courtyard = [box(0, 0, 9, 9), box(3, 3, 6, 6)[::-1]]
    assert outlines.unfold(courtyard, 1e-3) is courtyard
    island = [*courtyard, box(4, 4, 5, 5)]
    assert outlines.unfold(island, 1e-3) is island


def test_strip_around_a_gable_roof_follows_each_side():
    # ridge at y = 2, eaves at y = 0 and 4; the walls have moved out by 5 cm all around
    west, east = (0.0, 1.0, 3.0), (0.0, -1.0, 7.0)
    roofs = [(box(0, 0, 8, 2), west), (box(0, 2, 8, 4), east)]
    faces = room_faces.roofed_faces(rb.Room("r", [box(-0.05, -0.05, 8.05, 4.05)], 0.0, 5.0, roofs=roofs), 1e-3)
    assert room_faces.is_closed(faces)
    assert max(p[2] for _, f in faces for p in f) < 5.01
    for _, f in faces:
        for x, y, z in f:
            assert z < 1e-6 or abs(z - min(3 + y, 7 - y)) < 0.02


def test_crossings_of_an_outline():
    from zonal.core.rooms.wall_align import _crossings

    assert _crossings([box(0, 0, 4, 3)]) == 0
    assert _crossings([box(0, 0, 9, 9), box(3, 3, 6, 6)[::-1], box(9, 0, 12, 9)]) == 0
    assert _crossings([[(0, 0), (4, 3), (4, 0), (0, 3)]]) == 1


def test_untwist_cuts_off_small_twists_only():
    from zonal.core.rooms.wall_align import _crossings, _untwist

    square = box(0, 0, 4, 3)
    assert _untwist(square) == square
    twisted = [(0, 0), (4, 0), (4, 3.3), (4.3, 3), (0, 3)]  # the corner at (4, 3) is a small loop
    assert _crossings([twisted]) == 1
    cut = _untwist(twisted)
    assert _crossings([cut]) == 0 and abs(area2d(cut) - 12.0) < 0.05
    bow = [(0, 0), (4, 3), (4, 0), (0, 3)]
    assert _untwist(bow) == bow


def test_pairs_across_a_gap_have_the_same_number_of_corners():
    from zonal.core.osm.gbxml_same_room import pair_across

    wall = [(0, 0, 0), (0, 4, 0), (0, 4, 3), (0, 0, 3)]
    notched = [(0.2, 0, 0), (0.2, 0, 3), (0.2, 3.7, 3), (0.2, 3.7, 2.8), (0.2, 4, 2.8), (0.2, 4, 0)]
    for a, b in ((wall[::-1], notched[::-1]), (wall, notched)):  # facing each other: the normals point to the gap
        surfaces = [{"space": "a", "polygon": a}, {"space": "b", "polygon": b}]
        pairs, left = pair_across(surfaces, [True, False])
        if pairs:
            break
    ((i, one, k, two),) = pairs
    assert len(one) == len(two)
    assert {round(float(p[0]), 6) for p in one} == {0.0} and {round(float(p[0]), 6) for p in two} == {0.2}
    assert not pair_across(surfaces, [True, False], allowed=lambda a, b: False)[0]


def offset_pairs():
    """Two pairs of rooms one behind the other, whose shared walls are 0.3 m apart."""
    plans = {"a": (0, 0, 5, 4), "b": (5, 0, 10, 4), "c": (0, 4, 5.3, 8), "d": (5.3, 4, 10, 8)}
    return {name: shell(box(*plan)) for name, plan in plans.items()}


def test_walls_shared_by_rebuilt_rooms_stay():
    shells = offset_pairs()
    first, _ = rb.rebuild(shells)
    assert len({xs(r)[-1] for r in first if r.name in "ac"}) == 1  # never aligned: one line for all
    again, _ = rb.rebuild(shells, aligned=frozenset(shells))
    assert [rb.area_of(r.loops) for r in again] == pytest.approx([20, 20, 21.2, 18.8])


def test_a_gap_beside_rebuilt_rooms_still_closes():
    shells = offset_pairs() | {"e": shell(box(10.2, 0, 14, 8))}
    rooms, _ = rb.rebuild(shells, aligned=frozenset(shells))
    found = {r.name: r for r in rooms}
    edge = xs(found["e"])[0]
    assert xs(found["b"])[-1] == xs(found["d"])[-1] == edge
    assert rb.area_of(found["b"].loops) == pytest.approx((edge - 5) * 4, abs=1e-2)
    assert rb.area_of(found["d"].loops) == pytest.approx((edge - 5.3) * 4, abs=1e-2)


def test_narrow_rebuilt_room_beside_two_held_lines_is_not_flattened():
    shells = {
        "shaft": shell(box(5, 0, 5.39, 3)),
        "right": shell(box(5.39, -1, 9, 4)),
        "a": shell(box(0, 4, 5.38, 8)),
        "b": shell(box(5.38, 4, 9, 8)),
    }
    rooms, skipped = rb.rebuild(shells, aligned=frozenset(shells))
    assert not skipped and xs(next(r for r in rooms if r.name == "shaft")) == [5, 5.39]


def test_roof_that_fails_beside_held_walls_is_built_without_holding(monkeypatch):
    real, calls = rb.align, []

    def align(rooms, gap, tol, aligned):
        calls.append(aligned)
        return real(rooms, gap, tol, aligned)

    monkeypatch.setattr(rb, "align", align)
    closed = rb.is_closed
    monkeypatch.setattr(rb, "is_closed", lambda faces: closed(faces) and not calls[-1])
    shells = {"a": gable(), "b": gable()}
    shells["b"] = [[(x + 4, y, z) for x, y, z in f] for f in shells["b"]]
    rooms, skipped = rb.rebuild(shells, aligned=frozenset(shells))
    assert len(rooms) == 2 and not skipped
    assert calls[0] == frozenset(shells) and calls[-1] == frozenset()


def pitched(rise, parapet=0.0):
    """A 4 x 3 room with a roof rising by `rise` along x, in two planes; the walls can end above it."""
    steep, top = 0.9 * rise, 3 + rise
    faces = [[(0, 0, 0), (0, 3, 0), (4, 3, 0), (4, 0, 0)]]
    faces.append([(0, 0, 3), (0.4, 0, 3 + steep), (0.4, 3, 3 + steep), (0, 3, 3)])
    faces.append([(0.4, 0, 3 + steep), (4, 0, top), (4, 3, top), (0.4, 3, 3 + steep)])
    faces.append([(0, 0, 0), (4, 0, 0), (4, 0, top + parapet), (0.4, 0, 3 + steep), (0, 0, 3)])
    faces.append([(4, 3, 0), (0, 3, 0), (0, 3, 3), (0.4, 3, 3 + steep), (4, 3, top + parapet)])
    faces.append([(4, 0, 0), (4, 3, 0), (4, 3, top + parapet), (4, 0, top + parapet)])
    faces.append([(0, 3, 0), (0, 0, 0), (0, 0, 3), (0, 3, 3)])
    return faces


def test_nearly_flat_roof_becomes_a_level_ceiling():
    _, _, z1, roofs = footprint(pitched(0.099))
    assert roofs == [] and z1 == pytest.approx(3.099)


@pytest.mark.parametrize(("rise", "parapet"), [(0.2, 0.0), (0.099, 1.0)])
def test_roof_with_a_slope_or_below_a_parapet_is_kept(rise, parapet):
    assert len(footprint(pitched(rise, parapet))[3]) == 2
