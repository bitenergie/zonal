"""Edge cases of the IFC boundary pipeline on hand-made `Boundary` objects (no IFC file needed)."""

import numpy as np
import pytest

from zonal.user_scripts.ifc import boundary_core as C

UP = np.array([0.0, 0.0, 1.0])


def square(x=0.0, y=0.0, z=0.0, size=1.0):
    """A square in the XY plane, normal +Z."""
    return C.loop([(x, y, z), (x + size, y, z), (x + size, y + size, z), (x, y + size, z)])


def cube(size=4.0):
    """The six outward faces of a cube at the origin."""
    s = size
    low, high = square(0, 0, 0, s), square(0, 0, s, s)
    sides = []
    for i in range(4):
        j = (i + 1) % 4
        sides.append(C.loop([low[i], low[j], high[j], high[i]]))
    return [low[::-1], high, *sides]


def boundary(ident, space=None, outer=None, **kw):
    space = space or C.Space(1, "S")
    kw.setdefault("normal", UP)
    return C.Boundary(ident, space, square() if outer is None else outer, **kw)


def test_log_lists_each_id_once_and_cuts_long_lists():
    log = C.Log()
    log.add("plain message")
    for i in (1, 1, 2, 3):
        log.note("seen", i)
    assert list(log.messages(shown=2)) == [("WARNING", "plain message"), ("INFO", "4 x seen: #1, #2, ...")]
    assert log.count("seen") == 4 and log.count("plain") == 1


def test_degenerate_polygons():
    line = C.loop([(0, 0, 0), (1, 0, 0), (2, 0, 0)])
    assert np.allclose(C.centroid(line), (1, 0, 0))
    assert np.allclose(C.unit_normal(line), 0)
    point = C.loop([(0, 0, 0)] * 3)
    assert C.minimum_width(point, UP) == 0.0


def test_point_in_solid():
    assert C.point_in_solid(np.array([2.0, 2.0, 2.0]), cube())
    assert not C.point_in_solid(np.array([9.0, 2.0, 2.0]), cube())


@pytest.mark.parametrize("flipped", [False, True])
def test_normal_without_a_parallel_space_face_points_out_of_the_solid(flipped):
    space = C.Space(1, "S", faces=cube())
    tilted = C.loop([(1, 0, 3), (3, 0, 3), (3, 2, 5), (1, 2, 5)])  # 45 degrees, cutting a top edge
    b = boundary(7, space, tilted[::-1] if flipped else tilted, normal=None)
    log = C.Log()
    C.fit_to_spaces([b], log)
    assert b.normal[2] > 0.5 and C.unit_normal(b.outer) @ b.normal > 0.99
    assert log.count("normal taken from the space solid") == 1


def test_file_links_that_cannot_be_used_are_ignored():
    log = C.Log()
    other = boundary(1, C.Space(2, "T"))
    orphan = boundary(2, parent_id=1)
    own = boundary(3, corresponding_id=3)
    C.apply_file_links([other, orphan, own], log)
    assert orphan.parent is None and log.count("another space or not parallel") == 1
    assert own.external == "EXTERNAL_FIRE" and own.partner is None


def test_a_hosted_boundary_cannot_be_a_host():
    space = C.Space(1, "S")
    window = C.Element(9, "window")
    wall = boundary(1, space)
    outer = boundary(2, space, element=window, parent_id=1)
    inner = boundary(3, space, element=window, parent_id=2)
    C.apply_file_links([wall, outer, inner], C.Log())
    assert outer.parent is wall and inner.parent is wall


def test_removing_a_boundary_undoes_its_relations():
    a, b, child = boundary(1), boundary(2), boundary(3)
    C.link(a, b)
    C.attach(child, a)
    items = [a, b, child]
    C.remove(a, items)
    assert items == [b, child] and b.partner is None and child.parent is None


def test_clean_drops_slivers_and_reports_boundaries_without_element():
    log = C.Log()
    tiny = boundary(1, outer=square(size=1e-4))
    two_points = boundary(2, outer=C.loop([(0, 0, 0), (1, 0, 0)]))
    virtual = boundary(3, element=C.Element(5, "virtual"))
    bare = boundary(4)
    assert C.clean([tiny, two_points, virtual, bare], log) == [virtual, bare]
    assert virtual.virtual is True
    assert log.count("too small") == 2 and log.count("without building element") == 1


def test_union_of_separate_squares_is_refused():
    frame = C.Frame(UP, (0.0, 0.0, 0.0))
    assert C._union(frame, [boundary(1), boundary(2, outer=square(x=5))]) is None
    outline, holes = C._union(frame, [boundary(1), boundary(2, outer=square(x=1))])
    assert C.area(outline) == pytest.approx(2.0) and holes == []


def test_shell_volume_of_nothing():
    assert C.shell_volume([]) == 0.0


# --- holes, sub surfaces and pairs


def rect(x0, y0, x1, y1, z=0.0):
    return C.loop([(x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y1, z)])


@pytest.mark.parametrize("below, cuts, filled", [(0.0, 1, 0), (1.0, 0, 1)])
def test_hole_is_cut_only_if_a_surface_lies_in_it(below, cuts, filled):
    space, log = C.Space(1, "S"), C.Log()
    hole = rect(1, 1, 2, 2)
    base = boundary(1, space, rect(0, 0, 4, 4), inner=[hole])
    upright = boundary(2, space, normal=np.array([1.0, 0.0, 0.0]))
    other = boundary(3, space, rect(1, 1, 2, 2, z=-below))
    found = C._cut_loops(base, [base, upright, other], log)
    assert len(found) == cuts and log.count("hole without a boundary") == filled


def test_hole_of_a_hosted_boundary_is_not_cut_twice():
    base, window = boundary(1, outer=rect(0, 0, 4, 4), inner=[rect(1, 1, 2, 2)]), boundary(2, outer=rect(1, 1, 2, 2))
    C.attach(window, base)
    assert C._cut_loops(base, [base], C.Log()) == []


def test_sub_surface_wound_the_other_way_is_turned():
    (fitted,) = C.fit_sub_surface(rect(1, 1, 2, 2)[::-1], rect(0, 0, 4, 4), UP)
    assert C.unit_normal(fitted) @ UP > 0.99 and C.area(fitted) == pytest.approx(1.0, rel=0.05)


def test_hosted_polygons_follow_the_normal_of_their_host():
    wall, window = boundary(1, outer=rect(0, 0, 4, 4)), boundary(2, outer=rect(1, 1, 2, 2)[::-1], normal=-UP)
    C.attach(window, wall)
    C.make_hosted_coplanar([wall, window], C.Log())
    assert C.unit_normal(window.outer) @ UP > 0.99 and window.normal @ UP > 0.99


def pair(outer=None, twin=None):
    """Two boundaries of two spaces facing each other, 0.2 m apart."""
    outer = rect(0, 0, 4, 4) if outer is None else outer
    twin = rect(0, 0, 4, 4, z=0.2) if twin is None else twin
    a, b = C.Space(1, "A"), C.Space(2, "B")
    wall = C.Element(5, "slab", thickness=0.2)
    one = boundary(1, a, outer, element=wall, surface_type="RoofCeiling")
    two = boundary(2, b, twin[::-1], element=wall, normal=-UP, surface_type="Floor")
    C.link(one, two)
    return one, two


def test_curtain_walls_of_a_pair_get_paired_windows():
    one, two = pair()
    one.element = two.element = C.Element(5, "curtain")
    items = [one, two]
    C.curtain_walls(items, C.Log())
    windows = [b for b in items if b.fake == "window"]
    assert len(windows) == 2 and windows[0].partner is windows[1] and windows[1].partner is windows[0]


def skylight(ident, host, outer):
    b = boundary(ident, host.space, outer, element=C.Element(9, "window"), normal=host.normal, surface_type="Skylight")
    C.attach(b, host)
    b.hosted = True
    return b


def test_one_sided_sub_surface_gets_a_partner():
    one, two = pair()
    log = C.Log()
    found = C.output([one, two, skylight(3, one, rect(1, 1, 2, 2))], log)
    subs = {s.name: s for s in found if s.parent}
    assert len(subs) == 2 and log.count("mirrored onto the other side") == 1
    assert all(subs[s.other].other == s.name for s in subs.values())
    assert {s.space.name for s in subs.values()} == {"A", "B"}


def test_sub_surface_without_room_on_the_other_side_is_left_out():
    one, two = pair()
    small, large = skylight(3, one, rect(1, 1, 2, 2)), skylight(4, two, rect(0.5, 0.5, 3.5, 3.5, z=0.2)[::-1])
    log = C.Log()
    found = C.output([one, two, small, large], log)
    subs = {s.name: s for s in found if s.parent}
    assert log.count("has no room on the other side") >= 1
    assert all(subs[s.other].other == s.name for s in subs.values())


def test_piece_without_counterpart_is_adiabatic():
    one, two = pair(twin=rect(0, 0, 4, 4, z=0.2))
    one.cuts = [rect(1.5, 0, 2.5, 4)]  # cut into two strips
    log = C.Log()
    found = C.output([one, two], log)
    assert sorted(s.condition for s in found) == ["Adiabatic", "Surface", "Surface"]
    assert log.count("without counterpart made adiabatic") == 1


def test_window_on_the_ground_is_reported():
    wall = boundary(1, outer=rect(0, 0, 4, 4), underground=True, surface_type="Wall")
    log = C.Log()
    C.output([wall, skylight(2, wall, rect(1, 1, 2, 2))], log)
    assert log.count("sub surface on a Ground surface") == 1


def test_nothing_to_work_on():
    assert C.find_closest_edges([]) == {}
    line = (np.array([0.0, 0.0]), np.array([1.0, 0.0]))
    assert C.polygon_from_lines([line, line], np.array([[0.0, 0.0], [1.0, 0.0]])) is None
