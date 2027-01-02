"""Pure tests for core/geom/mesh2d_core.py and core/geom/skeleton_core.py (the skeleton needs mathutils from the bpy wheel)."""

import math

import pytest

from zonal.core.geom import mesh2d_core as m


def seg(a, b):
    return (a + (0.0,), b + (0.0,))


def test_node_crossing_t_and_overlap():
    verts, edges = m.node_segments([seg((0, 0), (10, 0)), seg((5, -5), (5, 5))])  # cross
    assert len(verts) == 5 and len(edges) == 4
    verts, edges = m.node_segments([seg((0, 0), (10, 0)), seg((5, 0), (5, 5))])  # T
    assert len(verts) == 4 and len(edges) == 3
    verts, edges = m.node_segments([seg((0, 0), (6, 0)), seg((4, 0), (10, 0))])  # collinear overlap
    assert sorted(v[0] for v in verts) == [0, 4, 6, 10] and len(edges) == 3


def test_node_interpolates_z():
    verts, _ = m.node_segments([((0, 0, 0), (10, 0, 10)), ((5, -1, 0), (5, 1, 0))])
    assert any(abs(v[0] - 5) < 1e-9 and abs(v[2] - 5) < 1e-9 for v in verts)


def test_faces_adjacent_squares_and_dangling():
    s = [
        seg((0, 0), (10, 0)),
        seg((10, 0), (20, 0)),
        seg((20, 0), (20, 10)),
        seg((20, 10), (10, 10)),
        seg((10, 10), (0, 10)),
        seg((0, 10), (0, 0)),
        seg((10, -3), (10, 13)),  # divider crossing both long sides (the ends dangle)
    ]
    verts, faces, skipped = m.faces_from_segments(s)
    assert len(faces) == 2 and skipped == 0
    assert all(abs(m.polygon_area_xy([verts[i] for i in f]) - 100) < 1e-6 for f in faces)


def test_faces_overlapping_squares_make_three_cells():
    def sq(x0, y0, x1, y1):
        p = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        return [seg(p[i], p[(i + 1) % 4]) for i in range(4)]

    verts, faces, _ = m.faces_from_segments(sq(0, 0, 10, 10) + sq(5, 5, 15, 15))
    assert sorted(round(m.polygon_area_xy([verts[i] for i in f])) for f in faces) == [25, 75, 75]


def test_faces_island_skips_enclosing_cell():
    def sq(x0, y0, x1, y1):
        p = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        return [seg(p[i], p[(i + 1) % 4]) for i in range(4)]

    _, faces, skipped = m.faces_from_segments(sq(0, 0, 10, 10) + sq(3, 3, 6, 6))
    assert len(faces) == 1 and skipped == 1


def test_trims():
    e = seg((0, 0), (4, 0))
    cutter = seg((10, -5), (10, 5))
    assert m.trim_to(e, cutter) == (1, (10.0, 0.0, 0.0))  # extended to the cutter
    assert m.trim_to(seg((0, 0), (14, 0)), cutter) == (1, (10.0, 0.0, 0.0))  # trimmed back
    assert m.trim_to(e, seg((10, 2), (10, 5))) == (1, (10.0, 0.0, 0.0))  # beyond the end of the cutter
    assert m.trim_to(e, seg((10, 1), (20, 1.05))) is None  # nearly parallel, meets far away
    assert m.trim_to(e, seg((0, 3), (5, 3))) is None  # parallel
    (i1, p1), (i2, p2) = m.corner_trim(seg((0, 0), (4, 0)), seg((6, 2), (6, 9)))
    assert (i1, i2) == (1, 0) and p1[:2] == p2[:2] == (6.0, 0.0)


def test_span_on():
    cutter = seg((0, 0), (4, 0))
    assert m.span_on(seg((9, 0), (6, 0)), cutter) == (6, 9)
    assert m.span_on(seg((6, 1), (9, 1)), cutter) is None
    assert m.span_on(cutter, seg((1, 1), (1, 1))) is None


def test_reach_hits():
    assert m.reach_hits([(0, 4), (6, 9)], [5]) == ([(0, 5), (5, 9)], [0], [(0, 1, 5)])  # gap closed
    assert m.reach_hits([(0, 4), (6, 9)], [2, 7]) == ([(0, 4), (6, 9)], [0, 1], [])  # on the pieces
    assert m.reach_hits([(0, 4), (6, 9)], [-1, 12, 11]) == ([(-1, 4), (6, 12)], [0, 1, 1], [])  # outside


def test_center_edges():
    out = m.center_edges([seg((0, 0), (10, 0)), seg((3, 2), (14, 2))])
    assert len(out) == 1
    (p, q) = out[0]
    assert (p[1], q[1]) == (1.0, 1.0) and sorted((p[0], q[0])) == [3.0, 10.0]


def test_center_edges_three_parallel_use_nearest_partner():
    out = m.center_edges([seg((0, 0), (10, 0)), seg((0, 2), (10, 2)), seg((0, 4), (10, 4))])
    assert sorted(round(p[1], 6) for p, _ in out) == [1.0, 3.0]
    assert m.center_edges([seg((0, 0), (10, 0)), seg((0, 9), (10, 9))], max_distance=5) == []


def test_ray_hit_and_open_ends():
    segs = [seg((10, -5), (10, 5)), seg((20, -5), (20, 5))]
    d, k, u = m.ray_hit((0, 0, 0), (1, 0), segs, 50)
    assert (round(d, 6), k) == (10.0, 0) and abs(u - 0.5) < 1e-9
    assert m.ray_hit((0, 0, 0), (1, 0), segs, 5) is None
    assert m.open_ends([(0, 1), (1, 2), (2, 3), (3, 1)]) == {0: 1}


def test_hip_roof_rectangle():
    pytest.importorskip("mathutils")
    from zonal.core.geom.skeleton_core import offset_polygon, roof_faces

    rect = [(0, 0, 3.0), (10, 0, 3.0), (10, 6, 3.0), (0, 6, 3.0)]
    verts, faces = roof_faces(rect, pitch_deg=45)
    assert len(faces) == 4
    assert abs(max(v[2] for v in verts) - (3.0 + 3.0)) < 1e-6  # ridge = half width * tan(45)
    verts, faces = roof_faces(rect, height=2.0)
    assert abs(max(v[2] for v in verts) - 5.0) < 1e-6
    big = offset_polygon(rect, 1.0)
    assert (big[0][0], big[0][1], big[2][0], big[2][1]) == (-1.0, -1.0, 11.0, 7.0)
    verts, faces = roof_faces(rect, overhang=1.0, pitch_deg=30)
    assert len(faces) == 4 and min(v[0] for v in verts) == -1.0


def test_hip_roof_l_shape_and_hole():
    pytest.importorskip("mathutils")
    from zonal.core.geom.skeleton_core import roof_faces

    ell = [(0, 0, 0), (10, 0, 0), (10, 4, 0), (4, 4, 0), (4, 10, 0), (0, 10, 0)]
    _, faces = roof_faces(ell, pitch_deg=30)
    assert len(faces) == 6
    outer = [(0, 0, 0), (20, 0, 0), (20, 20, 0), (0, 20, 0)]
    hole = [(8, 8, 0), (12, 8, 0), (12, 12, 0), (8, 12, 0)]
    _, faces = roof_faces(outer, [hole], pitch_deg=30)
    assert len(faces) == 8


def test_hip_roof_rounded_apse_has_no_degenerate_faces():
    """All arcs of the apse meet in one point: the skeleton returns it several times."""
    pytest.importorskip("mathutils")
    from zonal.core.geom.skeleton_core import roof_faces

    apse = [(62, -2.5), (62, -1), (55, -1), (55, 12.6667), (44, 12.6667), (44, 26.3333), (55, 26.3333), (55, 40)]
    apse += [(99, 40), (99, 32), (103, 32), (103, 24), (76, 24), (76, -1), (69, -1), (69, -2.5), (68.8807, -3.4059)]
    apse += [(68.5311, -4.25), (67.9749, -4.9749), (67.25, -5.5311), (66.4059, -5.8807), (65.5, -6)]
    apse += [(64.5941, -5.8807), (63.75, -5.5311), (63.0251, -4.9749), (62.4689, -4.25), (62.1193, -3.4059)]
    for overhang in (0.0, 0.34):
        verts, faces = roof_faces([(x, y, 0.0) for x, y in apse], pitch_deg=37.44, overhang=overhang)
        assert all(len(f) >= 3 and len(set(f)) == len(f) for f in faces)
        assert all(math.dist(a, b) > 1e-5 for i, a in enumerate(verts) for b in verts[i + 1 :])


def test_positive_boundary_cuts_crossed_offset():
    from zonal.core.geom.skeleton_core import eaves_outline

    u = [(0, 0, 2.0), (10, 0, 2.0), (10, 8, 2.0), (6, 8, 2.0), (6, 3, 2.0), (5, 3, 2.0), (5, 8, 2.0), (0, 8, 2.0)]
    outline, pockets = eaves_outline(u, 1.0)  # the 1 m notch closes
    assert not pockets and abs(m.polygon_area_xy(outline) - 12 * 10) < 1e-6
    assert {p[2] for p in outline} == {2.0}
    # a notch with a narrow mouth and a wide inside: closing the mouth leaves a pocket
    bottle = [(0, 0, 0), (12, 0, 0), (12, 10, 0), (6.5, 10, 0), (6.5, 8, 0), (9, 8, 0), (9, 3, 0), (3, 3, 0)]
    bottle += [(3, 8, 0), (5.5, 8, 0), (5.5, 10, 0), (0, 10, 0)]
    outline, pockets = eaves_outline(bottle, 0.75)
    assert abs(m.polygon_area_xy(outline) - 13.5 * 11.5) < 1e-6
    assert [round(m.polygon_area_xy(p), 6) for p in pockets] == [-4.5 * 3.5]


def test_hip_roof_overhang_closes_notch_and_reuses_skeleton():
    pytest.importorskip("mathutils")
    from zonal.core.geom import skeleton_core as sk

    u = [(0, 0, 0), (10, 0, 0), (10, 8, 0), (6, 8, 0), (6, 3, 0), (5, 3, 0), (5, 8, 0), (0, 8, 0)]
    sk._skeleton.cache_clear()
    verts, faces = sk.roof_faces(u, pitch_deg=45, overhang=1.0)
    assert len(faces) == 4 and abs(max(v[2] for v in verts) - 5.0) < 1e-6  # one 12 x 10 hip roof
    high, same = sk.roof_faces(u, height=2.0, overhang=1.0)
    assert same == faces and abs(max(v[2] for v in high) - 2.0) < 1e-6
    assert sk._skeleton.cache_info().hits == 1


def test_split_pinched_cell_and_collinear_ray():
    assert m.split_pinched([0, 1, 2, 3, 1, 4, 5]) == [[1, 2, 3], [0, 1, 4, 5]]
    assert m.split_pinched([0, 1, 2]) == [[0, 1, 2]]
    # bridging a gap between collinear edges: the ray hits the near end of the next edge
    segs = [seg((6, 0), (10, 0))]
    d, k, u = m.ray_hit((4, 0, 0), (1, 0), segs, 5)
    assert (round(d, 6), k, u) == (2.0, 0, 0.0)
    assert m.ray_hit((4, 0, 0), (1, 0), [seg((6, 1), (10, 1))], 5) is None  # parallel but not on the line


def test_faces_figure_eight_pinch():
    """Two squares touching at one corner give two faces, not an invalid self-touching one."""

    def sq(x0, y0, x1, y1):
        p = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        return [seg(p[i], p[(i + 1) % 4]) for i in range(4)]

    verts, faces, _ = m.faces_from_segments(sq(0, 0, 5, 5) + sq(5, 5, 10, 10))
    assert len(faces) == 2 and all(len(set(f)) == len(f) for f in faces)


BAY = [(0, 0), (8, 0), (8, -1.5), (12, -1.5), (12, 0), (20, 0), (20, 10), (0, 10)]
ROOFS = {  # footprint, holes
    "bay": (BAY, []),
    "bays on three sides": (
        [(0, 0), (4, 0), (4, -0.5), (7, -0.5), (7, 0), (10, 0), (10, -1.5), (14, -1.5), (14, 0), (16.79, 0)]
        + [(16.79, -2.26), (20.54, -2.26), (20.54, 0), (23.12, 0), (23.12, 5.5), (22.23, 5.5), (22.23, 12.76)]
        + [(23.12, 12.76), (23.12, 19.36), (22.12, 19.36), (22.12, 21.36), (15.12, 21.36), (15.12, 19.36)]
        + [(10.12, 19.36), (10.12, 16.86), (4.12, 16.86), (4.12, 19.36), (0, 19.36)],
        [],
    ),
    "bays beside the corner": (
        [
            (0.0, 0.0),
            (23.4124, 0.0),
            (23.4124, 19.5184),
            (20.9428, 19.5184),
            (20.9428, 20.8699),
            (19.7117, 20.8699),
            (19.7117, 19.5184),
            (7.4124, 19.5184),
            (7.4124, 22.0184),
            (0.4124, 22.0184),
            (0.4124, 19.5184),
            (0.0, 19.5184),
        ],
        [],
    ),
    "wings that never meet": (  # raised a TypeError in the original bpypolyskel
        [(0, -2), (16.129, -2), (16.129, 12), (11.872, 12), (11.872, 3), (5.285, 3), (5.285, 11), (3.517, 11)]
        + [(3.517, 5), (0, 5)],
        [],
    ),
    "wings of four depths": (
        [(0, -2), (4, -2), (4, -3), (7.69, -3), (7.69, 0), (13.69, 0), (13.69, -2), (22.27, -2), (22.27, 3)]
        + [(13.69, 3), (13.69, 10), (7.69, 10), (7.69, 5), (4, 5), (4, 6), (0, 6)],
        [],
    ),
    "star": (
        [(4.765, 7.345), (-0.486, 11.29), (-7.683, -0.455), (-4.243, -1.951), (-12.17, -4.175), (0.441, -10.732)]
        + [(3.129, -8.989), (3.783, -5.494), (3.807, -9.426)],
        [],
    ),
    "thin triangle": ([(3.381, 3.329), (1.734, 8.758), (2.479, -9.25)], []),
    "courtyard": (
        [(0, 0), (24, 0), (24, 18), (0, 18)],
        [[(5.98, 2.8), (5.98, 4.63), (14.62, 4.63), (14.62, 2.8)]],
    ),
}


def check_roof(footprint, holes=()):
    """Roof at 45 degrees; every face must look up, lie on the plane of its eaves edge, and all cover the footprint."""
    from zonal.core.geom.skeleton_core import roof_faces

    verts, faces = roof_faces([(*p, 0.0) for p in footprint], [[(*p, 0.0) for p in h] for h in holes], pitch_deg=45)
    loops = [[verts[i] for i in f] for f in faces]
    areas = [m.polygon_area_xy(loop) for loop in loops]
    assert min(areas) > 0
    covered = abs(m.polygon_area_xy(footprint)) - sum(abs(m.polygon_area_xy(h)) for h in holes)
    assert sum(areas) == pytest.approx(covered, rel=1e-4)
    for loop in loops:
        eaves = [(a, b) for a, b in zip(loop, loop[1:] + loop[:1]) if a[2] == b[2] == 0 and math.dist(a, b) > 1e-6]
        assert eaves, "face without an eaves edge"
        (ax, ay, _), (bx, by, _) = eaves[0]
        length = math.hypot(bx - ax, by - ay)
        for x, y, z in loop:  # at 45 degrees the height is the distance from the eaves
            assert ((bx - ax) * (y - ay) - (by - ay) * (x - ax)) / length == pytest.approx(z, abs=0.05)
    return verts, faces


@pytest.mark.parametrize("name", ROOFS)
def test_hip_roof_shapes(name):
    pytest.importorskip("mathutils")
    check_roof(*ROOFS[name])


@pytest.mark.parametrize("start", range(len(BAY)))
def test_hip_roof_with_a_bay_does_not_depend_on_the_first_corner(start):
    """The original bpypolyskel added a stray ridge point when the outline began inside the bay."""
    pytest.importorskip("mathutils")
    verts, _ = check_roof(BAY[start:] + BAY[:start])
    nodes = sorted(tuple(round(c, 3) + 0.0 for c in v) for v in verts if v[2] > 1e-6)
    assert nodes == [(5, 5, 5), (10, 0.5, 2), (10, 2, 2), (15, 5, 5)]


@pytest.mark.parametrize(("radius", "segments", "length"), [(3.987, 7, 9.601), (5.058, 6, 19.272), (2.9, 9, 21.37)])
def test_hip_roof_apse_covers_its_footprint(radius, segments, length):
    """Many edges meet in one point; the last of these raised an error in the original bpypolyskel."""
    pytest.importorskip("mathutils")
    from zonal.core.geom.skeleton_core import roof_faces

    arc = [math.pi * (1 + i / segments) for i in range(segments + 1)]
    apse = [(radius * math.cos(a), radius * math.sin(a), 0.0) for a in arc]
    apse += [(radius, length, 0.0), (-radius, length, 0.0)]
    verts, faces = roof_faces(apse, pitch_deg=45)
    areas = [m.polygon_area_xy([verts[i] for i in f]) for f in faces]
    assert min(areas) > 0 and sum(areas) == pytest.approx(m.polygon_area_xy(apse), rel=1e-3)


def test_offset_polygon_edge_cases():
    from zonal.core.geom.skeleton_core import offset_polygon

    square = [(0, 0, 2), (4, 0, 2), (4, 4, 2), (0, 4, 2)]
    assert offset_polygon(square, 0) == square
    doubled = offset_polygon([square[0], *square], 1)  # the edge without length is left out
    assert doubled == offset_polygon(square, 1)
    assert set(doubled) == {(-1, -1, 2), (5, -1, 2), (5, 5, 2), (-1, 5, 2)}


def test_roof_errors(monkeypatch):
    pytest.importorskip("mathutils")
    from zonal.core.geom import bpypolyskel
    from zonal.core.geom import skeleton_core as sk

    square = [(0, 0, 0), (4, 0, 0), (4, 4, 0), (0, 4, 0)]
    two_rooms = [
        (0, 0),
        (4, 0),
        (4, 1.5),
        (6, 1.5),
        (6, 0),
        (10, 0),
        (10, 4),
        (6, 4),
        (6, 2.5),
        (4, 2.5),
        (4, 4),
        (0, 4),
    ]
    two_rooms = [(*p, 0) for p in two_rooms]
    with pytest.raises(sk.RoofError, match="no single outline"):
        sk.eaves_outline(two_rooms, -1)  # eaves moved inward cut it at the narrow passage

    def broken(*_args, **_kw):
        raise ZeroDivisionError

    monkeypatch.setattr(bpypolyskel, "polygonize", broken)
    sk._skeleton.cache_clear()
    with pytest.raises(sk.RoofError, match="ZeroDivisionError"):  # an error without a text gives its type
        sk.roof_faces(square)
