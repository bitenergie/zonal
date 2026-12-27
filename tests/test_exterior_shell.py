"""Exterior shell: union of rooms in vertical columns."""

import pytest

from zonal.core.rooms.exterior_shell import envelope, extract, measure
from zonal.core.rooms.rebuild_core import rebuild


def prism(outline, z0=0.0, z1=3.0):
    faces = [[(*p, z0) for p in reversed(outline)], [(*p, z1) for p in outline]]
    return faces + [[(*a, z0), (*b, z0), (*b, z1), (*a, z1)] for a, b in zip(outline, outline[1:] + outline[:1])]


def box(x0, y0, x1, y1, z0=0.0, z1=3.0):
    return prism([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], z0, z1)


def gable(x0, y0, x1, y1, eaves=3.0, ridge=5.0):
    """A room under a gable roof, ridge along x."""
    m = (y0 + y1) / 2
    return [
        [(x0, y1, 0), (x1, y1, 0), (x1, y0, 0), (x0, y0, 0)],
        [(x0, y0, eaves), (x1, y0, eaves), (x1, m, ridge), (x0, m, ridge)],
        [(x0, m, ridge), (x1, m, ridge), (x1, y1, eaves), (x0, y1, eaves)],
        [(x0, y0, 0), (x1, y0, 0), (x1, y0, eaves), (x0, y0, eaves)],
        [(x1, y1, 0), (x0, y1, 0), (x0, y1, eaves), (x1, y1, eaves)],
        [(x1, y0, 0), (x1, y1, 0), (x1, y1, eaves), (x1, m, ridge), (x1, y0, eaves)],
        [(x0, y1, 0), (x0, y0, 0), (x0, y0, eaves), (x0, m, ridge), (x0, y1, eaves)],
    ]


def run(shells, gap=0.45, courtyard=15.0):
    rooms, skipped = rebuild(shells, gap)
    return extract(rooms, {n: shells[n] for n in skipped}, gap, courtyard)


def check(shell, volume, faces=None, crowded=0.0):
    found = measure(shell.polygons())
    assert found["open"] == 0 and found["crowded"] == pytest.approx(crowded)
    assert found["volume"] == pytest.approx(volume, rel=1e-3)  # positive: normals point out
    if faces is not None:
        assert found["faces"] == faces
    directed = [e for f in shell.faces for e in zip(f, f[1:] + f[:1])]
    if not crowded:
        assert len(set(directed)) == len(directed) and all((b, a) in set(directed) for a, b in directed)


def test_two_rooms_with_a_gap_are_one_box():
    check(run({"a": box(0, 0, 4, 3), "b": box(4.3, 0, 8, 3)}), 72, 6)


def test_rooms_of_different_height():
    check(run({"a": box(0, 0, 4, 3), "b": box(4, 0, 8, 3, 0, 5)}), 36 + 60, 8)


def test_slab_gap_is_closed():
    check(run({"a": box(0, 0, 4, 3), "b": box(0, 0, 4, 3, 3.3, 6)}), 72, 6)


def test_l_shape():
    outline = [(0, 0), (6, 0), (6, 3), (3, 3), (3, 6), (0, 6)]
    check(run({"a": prism(outline), "b": box(3, 3, 6, 6)}), 108, 6)
    check(run({"a": prism(outline)}), 81, 8)


def ring(z1=3.0):
    return {
        "s": box(0, 0, 10, 4, 0, z1),
        "n": box(0, 6, 10, 10, 0, z1),
        "w": box(0, 4, 4, 6, 0, z1),
        "e": box(6, 4, 10, 6, 0, z1),
    }


def test_courtyard_stays_open_and_cavity_is_filled():
    check(run(ring(), courtyard=3), 288)
    lid, base = box(0, 0, 10, 10, 3, 6), box(0, 0, 10, 10, -3, 0)
    check(run({**ring(), "lid": lid}, courtyard=3), 288 + 300)
    check(run({**ring(), "lid": lid, "base": base}), 900, 6)


def test_small_holes_are_filled_and_courtyards_are_not():
    check(run(ring()), 300, 6)  # 4 m2
    big = {k: [[(2 * x, 2 * y, z) for x, y, z in f] for f in faces] for k, faces in ring().items()}
    check(run(big), 1200 - 48)  # 16 m2
    check(run(big, courtyard=17), 1200, 6)


def test_small_hole_of_an_upper_storey():
    upper = {k: [[(x, y, z + 3) for x, y, z in f] for f in faces] for k, faces in ring().items()}
    check(run({"base": box(0, 0, 10, 10), **upper}), 600, 6)
    check(run({"base": box(0, 0, 10, 10), **upper}, courtyard=3), 588)


def test_slit_open_at_the_edge_is_filled():
    # one room with a slit of 30 cm that is part of its outline
    outline = [(0, 0), (4, 0), (4, 5), (4.3, 5), (4.3, 0), (8, 0), (8, 8), (0, 8)]
    rooms, _ = rebuild({"a": prism(outline)}, 0.1)
    check(extract(rooms), 192, 6)
    check(extract(rooms, gap=0.2), 192 - 0.3 * 5 * 3, 10)  # wider than the gap distance
    lower, _ = rebuild({"b": box(0, 0, 8, 8, -3, 0)}, 0.1)
    check(extract(rooms + lower), 384, 6)


def test_wedge_open_by_a_few_centimetres_is_filled():
    outline = [(0, 0), (4, 0), (4.1, 6), (4.2, 6), (4.06, 0), (8, 0), (8, 8), (0, 8)]
    rooms, _ = rebuild({"a": prism(outline)}, 0.01, segment=0.0)
    check(extract(rooms), 192, 6)


def test_wide_niche_stays():
    outline = [(0, 0), (3, 0), (3, 2), (5, 2), (5, 0), (8, 0), (8, 8), (0, 8)]
    check(run({"a": prism(outline)}), 192 - 12, 10)


def test_hole_in_a_sloped_roof_follows_it():
    rooms, _ = rebuild({"a": gable(0, 0, 8, 6)})
    a = rooms[0]
    a.loops = [*a.loops, [(3, 1), (3, 2), (4, 2), (4, 1)]]
    check(extract(rooms), 8 * 24, 7)


def test_small_storey_standing_free_on_a_larger_one():
    check(run({"a": box(0, 0, 10, 10), "b": box(4, 4, 6, 6, 3, 6)}), 312)


def test_gable_roof():
    check(run({"a": gable(0, 0, 8, 6), "b": gable(8, 0, 12, 6)}), 12 * (18 + 6), 7)


def test_roofs_that_cross():
    # a flat room of 4 m cuts through the slopes of a gable next to it and of one it overlaps
    check(run({"a": gable(0, 0, 8, 6), "b": box(8, 0, 12, 6, 0, 4)}), 8 * 24 + 4 * 24)
    # over y: the higher of roof (3 .. 5 .. 3) and 4 m, where both rooms are
    rooms, _ = rebuild({"a": gable(0, 0, 8, 6)})
    more, _ = rebuild({"b": box(2, 0, 6, 6, 0, 4)})
    check(extract(rooms + more), 4 * 24 + 4 * (24 + 1.5))


def test_skipped_room_is_used_as_it_is():
    ramp = [
        [(4, 3, 0), (8, 3, 0.2), (8, 0, 0.2), (4, 0, 0)],
        [(4, 0, 3), (8, 0, 3), (8, 3, 3), (4, 3, 3)],
        [(4, 0, 0), (8, 0, 0.2), (8, 0, 3), (4, 0, 3)],
        [(8, 3, 0.2), (4, 3, 0), (4, 3, 3), (8, 3, 3)],
        [(8, 0, 0.2), (8, 3, 0.2), (8, 3, 3), (8, 0, 3)],
        [(4, 3, 0), (4, 0, 0), (4, 0, 3), (4, 3, 3)],
    ]
    shells = {"a": box(0, 0, 3.8, 3), "ramp": ramp}
    assert "ramp" in rebuild(shells)[1]
    check(run(shells), 3.8 * 9 + 4.2 * 9 - 4.2 * 3 * 0.1)  # the ramp moves onto the wall 20 cm away


def test_open_room_is_left_out_with_a_note():
    shell = run(
        {"a": box(0, 0, 4, 3), "open": [[(9, 0, 0), (12, 0, 0.2), (12, 3, 0.2), (9, 3, 0)], *box(9, 0, 12, 3)[2:]]}
    )
    check(shell, 36, 6)
    assert any(n.startswith("open:") for n in shell.notes)


def test_storeys_without_ceilings_in_one_shell():
    outer = box(0, 0, 4, 3, 0, 9)
    floors = [[(x, y, z) for x, y in ((0, 0), (0, 3), (4, 3), (4, 0))] for z in (3, 6)]
    check(extract([], {"a": outer + floors}), 108, 6)


def test_detached_and_touching_buildings():
    check(run({"a": box(0, 0, 4, 3), "b": box(20, 0, 24, 3)}), 72, 12)
    check(run({"a": box(0, 0, 4, 3), "b": box(4, 3, 8, 6)}), 72, 12, crowded=3.0)  # one common vertical edge


def test_no_rooms():
    assert extract([]).faces == []


def test_envelope_drops_shared_walls():
    rooms, _ = rebuild({"a": box(0, 0, 4, 3), "b": box(4, 0, 8, 3, 0, 5)})
    found = measure(envelope(rooms))
    assert found["open"] == 0 and found["volume"] == pytest.approx(96)
