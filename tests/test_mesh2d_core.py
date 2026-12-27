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
