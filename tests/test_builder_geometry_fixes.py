"""Geometry repairs in the builder (the SketchUp plugin's check_model_object rules)."""

import pytest

pytest.importorskip("openstudio")

from zonal.core.osm.gltf_reader import Face, GltfScene
from zonal.core.osm.osm_builder import BuildOptions, build_model

WALL = [(0, 0, 0), (10, 0, 0), (10, 0, 3), (0, 0, 3)]  # south wall, normal -y (outward)
WIN = [(2, 0, 1), (4, 0, 1), (4, 0, 2), (2, 0, 2)]
FLOOR = [(0, 0, 0), (0, 5, 0), (10, 5, 0), (10, 0, 0)]  # normal -z
ROOF = [(0, 0, 3), (10, 0, 3), (10, 5, 3), (0, 5, 3)]  # normal +z


def _face(name, poly, **extras):
    extras.setdefault("spaceName", "S")
    return Face(name, [tuple(map(float, p)) for p in poly], extras, name)


def run(*faces):
    return build_model(GltfScene(list(faces), {}, "t"), BuildOptions())


def nz(surface):
    n = surface.outwardNormal()
    return n.z()


def test_upside_down_floor_and_roof_are_flipped():
    m, rep = run(
        _face("F", FLOOR[::-1], surfaceType="Floor"),
        _face("R", ROOF[::-1], surfaceType="RoofCeiling"),
    )
    assert nz(m.getSurfaceByName("F").get()) < 0
    assert nz(m.getSurfaceByName("R").get()) > 0
    assert sum("upside-down" in w for w in rep.warnings) == 2


def test_correct_floor_is_untouched():
    m, rep = run(_face("F", FLOOR, surfaceType="Floor"))
    assert nz(m.getSurfaceByName("F").get()) < 0
    assert not any("upside-down" in w for w in rep.warnings)


def test_degenerate_surface_is_skipped():
    m, rep = run(
        _face("Line", [(0, 0, 0), (1, 0, 0), (2, 0, 0)], surfaceType="Wall"),
        _face("Wall", WALL, surfaceType="Wall"),
    )
    assert len(m.getSurfaces()) == 1
    assert any("Line" in w for w in rep.warnings)


def test_out_of_plane_vertex_is_projected():
    bent = [(0, 0, 0), (10, 0, 0), (10, 0.2, 3), (0, 0, 3)]
    m, rep = run(_face("W", bent, surfaceType="Wall"))
    assert any("out of plane" in w for w in rep.warnings)
    verts = list(m.getSurfaceByName("W").get().vertices())
    assert len(verts) == 4
    assert abs(m.getSurfaceByName("W").get().outwardNormal().y()) > 0.9  # still a wall facing -y / +y


def test_inside_out_window_is_flipped():
    m, rep = run(_face("W", WALL, surfaceType="Wall"), _face("Win", WIN[::-1], surfaceType="FixedWindow"))
    assert len(m.getSubSurfaces()) == 1
    ss = m.getSubSurfaces()[0]
    assert ss.outwardNormal().y() < 0  # same direction as the wall
    assert any("inside-out" in w for w in rep.warnings)


def test_slightly_off_plane_window_is_projected():
    off = [(x, 0.02, z) for x, _y, z in WIN]
    m, rep = run(_face("W", WALL, surfaceType="Wall"), _face("Win", off, surfaceType="FixedWindow"))
    assert len(m.getSubSurfaces()) == 1
    assert all(abs(v.y()) < 1e-6 for v in m.getSubSurfaces()[0].vertices())


def test_window_far_from_wall_is_still_skipped():
    far = [(x, 1.0, z) for x, _y, z in WIN]
    m, rep = run(_face("W", WALL, surfaceType="Wall"), _face("Win", far, surfaceType="FixedWindow"))
    assert len(m.getSubSurfaces()) == 0
    assert any("no parent surface" in w for w in rep.warnings)


def test_window_equal_to_wall_is_made_smaller():
    """Revit's gbXML gives every window a piece of wall of its own size."""
    m, rep = run(_face("W", WALL, surfaceType="Wall"), _face("Win", WALL, surfaceType="FixedWindow"))
    (win,), (wall,) = m.getSubSurfaces(), m.getSurfaces()
    assert 0.985 < win.grossArea() / wall.grossArea() < 0.995
    assert any("filled their whole surface" in w for w in rep.warnings)


def test_windows_that_fill_a_wall_together_are_made_smaller():
    (x0, y, z0), (x1, _, z1) = (tuple(map(f, zip(*WALL))) for f in (min, max))
    mid = (x0 + x1) / 2
    left, right = ([(a, y, z0), (b, y, z0), (b, y, z1), (a, y, z1)] for a, b in ((x0, mid), (mid, x1)))
    m, _rep = run(
        _face("W", WALL, surfaceType="Wall"),
        _face("L", left, surfaceType="FixedWindow"),
        _face("R", right, surfaceType="FixedWindow"),
    )
    assert len(m.getSubSurfaces()) == 2
    assert 0.985 < sum(s.grossArea() for s in m.getSubSurfaces()) / m.getSurfaces()[0].grossArea() < 0.995


def test_window_equal_to_a_concave_wall_stays_inside():
    from zonal.core.geom.geometry import inset, polygon_area

    around_a_door = [(0, 0, 0), (1, 0, 0), (1, 0, 2), (2, 0, 2), (2, 0, 0), (3, 0, 0), (3, 0, 3), (0, 0, 3)]
    m, _rep = run(_face("W", around_a_door, surfaceType="Wall"), _face("Win", around_a_door, surfaceType="FixedWindow"))
    (win,) = m.getSubSurfaces()
    assert 0.985 < win.grossArea() / polygon_area(around_a_door) < 0.995
    xs = {round(v.x(), 2) for v in win.vertices()}
    assert len(win.vertices()) == 8 and max(xs) <= 3 and min(xs) >= 0
    assert inset(around_a_door, 0.1)[2] == pytest.approx((0.9, 0, 2.1))  # away from the door


def test_matched_pair_stays_consistent():
    a = _face("A", WALL, surfaceType="Wall", outsideBoundaryCondition="Surface", outsideBoundaryConditionObjectName="B")
    b = _face(
        "B",
        WALL[::-1],
        surfaceType="Wall",
        spaceName="T",
        outsideBoundaryCondition="Surface",
        outsideBoundaryConditionObjectName="A",
    )
    m, rep = run(a, b)
    sa, sb = m.getSurfaceByName("A").get(), m.getSurfaceByName("B").get()
    assert sa.adjacentSurface().get().handle() == sb.handle()
    assert sb.adjacentSurface().get().handle() == sa.handle()
    assert not any("point back" in w for w in rep.warnings)


def _pair(b_outline, y=0.0):
    a = _face("A", WALL, surfaceType="Wall", outsideBoundaryCondition="Surface", outsideBoundaryConditionObjectName="B")
    win = _face("AW", WIN, surfaceType="FixedWindow", surfaceName="A")
    b = _face(
        "B",
        [(x, y, z) for x, _y, z in b_outline[::-1]],
        surfaceType="Wall",
        spaceName="T",
        outsideBoundaryCondition="Surface",
        outsideBoundaryConditionObjectName="A",
    )
    m, _rep = run(a, win, b)
    sa, sb = m.getSurfaceByName("A").get(), m.getSurfaceByName("B").get()
    assert sa.adjacentSurface().get().handle() == sb.handle() and sb.adjacentSurface().get().handle() == sa.handle()
    assert len(sa.subSurfaces()) == 1
    return sa, sb


@pytest.mark.parametrize("y", [0.0, 0.2])
def test_matched_pair_gets_the_same_number_of_corners(y):
    # a corner 0.6 mm off the straight edge survives on one side only; EnergyPlus stops at such a pair
    sa, sb = _pair([*WALL[:2], (10, 0, 3), (4, 0, 3.0006), (0, 0, 3)], y)
    assert len(sa.vertices()) == len(sb.vertices()) == 4
    assert {round(v.y(), 6) for v in sb.vertices()} == {y}  # stays in its own plane
    assert sb.outwardNormal().y() > 0.99 and sb.grossArea() == pytest.approx(30)


def test_matched_pair_of_different_shapes_stays():
    sa, sb = _pair([*WALL[:2], (10, 0, 3), (4, 0, 2.5), (0, 0, 3)])
    assert (len(sa.vertices()), len(sb.vertices())) == (4, 5)


def test_one_sided_boundary_is_reset():
    # the partner exists but is also matched to somebody else: the pair is repaired / reset, never left dangling
    a = _face("A", WALL, surfaceType="Wall", outsideBoundaryCondition="Surface", outsideBoundaryConditionObjectName="B")
    b = _face("B", WALL[::-1], surfaceType="Wall", spaceName="T")
    m, _rep = run(a, b)
    sa = m.getSurfaceByName("A").get()
    if sa.outsideBoundaryCondition() == "Surface":
        assert sa.adjacentSurface().is_initialized()


# --- plugin parity: zones, colours, site, sub surface adjacency -------------------------------------
def test_new_zone_for_space_and_zone_colours():
    scene = GltfScene([_face("W", WALL, surfaceType="Wall")], {}, "t")
    m, _ = build_model(scene, BuildOptions())
    assert not m.getSpaces()[0].thermalZone().is_initialized()
    m, _ = build_model(scene, BuildOptions(new_zone_for_space=True))
    tz = m.getSpaces()[0].thermalZone()
    assert tz.is_initialized() and tz.get().nameString().startswith("S")
    assert tz.get().renderingColor().is_initialized()


def test_zone_without_metadata_gets_a_rendering_colour():
    m, _ = build_model(GltfScene([_face("W", WALL, thermalZoneName="Z1")], {}, "t"), BuildOptions())
    assert m.getThermalZoneByName("Z1").get().renderingColor().is_initialized()


def test_site_follows_weather_fields():
    import json

    fields = {"city": "Bern", "latitude": 46.9, "longitude": 7.4, "timeZone": 1.0, "elevation": 540.0}
    store = json.dumps({"objects": [{"type": "WeatherFile", "name": "w", "fields": fields}]})
    m, _ = build_model(GltfScene([_face("W", WALL)], {"zonalModel": store}, "t"), BuildOptions())
    site = m.getSite()
    assert (site.nameString(), site.latitude(), site.longitude(), site.timeZone(), site.elevation()) == (
        "Bern",
        46.9,
        7.4,
        1.0,
        540.0,
    )


def test_reciprocal_sub_surface_adjacency_is_kept():
    wall = [(0, 0, 0), (10, 0, 0), (10, 0, 3), (0, 0, 3)]
    win = [(2, 0, 1), (4, 0, 1), (4, 0, 2), (2, 0, 2)]
    m, rep = run(
        _face(
            "wall1",
            wall,
            surfaceType="Wall",
            spaceName="A",
            outsideBoundaryCondition="Surface",
            outsideBoundaryConditionObjectName="wall2",
        ),
        _face(
            "wall2",
            wall[::-1],
            surfaceType="Wall",
            spaceName="B",
            outsideBoundaryCondition="Surface",
            outsideBoundaryConditionObjectName="wall1",
        ),
        _face("win1", win, surfaceType="FixedWindow", spaceName="A", outsideBoundaryConditionObjectName="win2"),
        _face("win2", win[::-1], surfaceType="FixedWindow", spaceName="B", outsideBoundaryConditionObjectName="win1"),
    )
    w1, w2 = (m.getSubSurfaceByName(n).get() for n in ("win1", "win2"))
    assert w1.adjacentSubSurface().get().handle() == w2.handle()
    assert w2.adjacentSubSurface().get().handle() == w1.handle()
    assert not any("point back" in w for w in rep.warnings)


def test_window_dividing_its_wall_is_reported_and_skipped():
    low = [(0, 0, 0), (10, 0, 0), (10, 0, 1), (0, 0, 1)]
    high = [(0, 0, 2), (10, 0, 2), (10, 0, 3), (0, 0, 3)]
    strip = [(0, 0, 1), (10, 0, 1), (10, 0, 2), (0, 0, 2)]  # edge to edge: splits the wall in two
    m, rep = run(
        _face("low", low, surfaceType="Wall"),
        _face("high", high, surfaceType="Wall"),
        _face("strip", strip, surfaceType="FixedWindow"),
    )
    assert len(m.getSubSurfaces()) == 0
    assert any("divides its base surface" in w and "low" in w and "high" in w for w in rep.warnings)


def test_window_outside_its_named_wall_is_not_contained():
    beside = [(11, 0, 1), (13, 0, 1), (13, 0, 2), (11, 0, 2)]
    m, rep = run(_face("W", WALL, surfaceType="Wall"), _face("Win", beside, surfaceType="FixedWindow", surfaceName="W"))
    assert len(m.getSubSurfaces()) == 0
    assert any("not contained" in w for w in rep.warnings)


def test_window_touching_one_wall_edge_is_still_attached():
    door = [(2, 0, 0), (3, 0, 0), (3, 0, 2), (2, 0, 2)]
    m, rep = run(_face("W", WALL, surfaceType="Wall"), _face("Door", door, surfaceType="Door", surfaceName="W"))
    assert len(m.getSubSurfaces()) == 1


def test_strips_energyplus_would_collapse_are_left_out():
    from zonal.core.osm.surface_geometry import collapses

    def strip(h):
        return [(0.0, 0.0, 3.0), (5.0, 0.0, 3.0), (5.0, 0.0, 3.0 + h), (0.0, 0.0, 3.0 + h)]

    assert collapses(strip(0.004)) and not collapses(strip(0.02))
    assert collapses([(0, 0, 0), (0.005, 0, 0), (0, 3, 0)])
    m, report = build_model(GltfScene([_face("W", WALL), _face("S", strip(0.004))], {}, "t"), BuildOptions())
    assert [s.nameString() for s in m.getSurfaces()] == ["W"]
    assert any(w.startswith("S: less than 1 cm") for w in report.warnings)


@pytest.mark.parametrize("bulk", [0, 1500])
def test_partner_of_a_strip_left_out_becomes_adiabatic(bulk):
    strip = [(0.0, 0.0, 3.0), (5.0, 0.0, 3.0), (5.0, 0.0, 3.009), (0.0, 0.0, 3.009)]
    wider = [(5.0, 0.0, 3.0), (0.0, 0.0, 3.0), (0.0, 0.0, 3.02), (5.0, 0.0, 3.02)]

    def pair(other):
        return {"outsideBoundaryCondition": "Surface", "outsideBoundaryConditionObjectName": other}

    faces = [_face("A", strip, spaceName="a", **pair("B")), _face("B", wider, spaceName="b", **pair("A"))]
    m, _ = build_model(GltfScene(faces, {}, "t"), BuildOptions(bulk_surfaces=bulk))
    assert [(s.nameString(), s.outsideBoundaryCondition()) for s in m.getSurfaces()] == [("B", "Adiabatic")]


def test_reading_a_model_keeps_the_order_of_the_names():
    import openstudio

    from zonal.core.osm.osm_reader import read_model

    model = openstudio.model.Model()
    for i in range(8):
        space = openstudio.model.Space(model)
        space.setName(f"s{7 - i}")
        for k in range(4):
            pts = [openstudio.Point3d(*p) for p in ((0, k, 0), (1, k, 0), (1, k, 3), (0, k, 3))]
            surface = openstudio.model.Surface(pts, model)
            surface.setName(f"s{7 - i} {k}")
            surface.setSpace(space)
    assert [o["name"] for o in read_model(model)["objects"]] == [f"s{i} {k}" for i in range(8) for k in range(4)]


def test_exterior_window_on_the_edge_of_its_wall_gets_a_gap():
    window = [(1.0, 0.0, 0.0), (2.0, 0.0, 0.0), (2.0, 0.0, 2.0), (1.0, 0.0, 2.0)]
    faces = [_face("W", WALL), _face("D", window, surfaceType="Door", surfaceName="W")]
    m, report = build_model(GltfScene(faces, {}, "t"), BuildOptions())
    door = m.getSubSurfaceByName("D").get()
    zs = sorted(round(v.z(), 5) for v in door.vertices())
    assert zs == [0.001, 0.001, 2.0, 2.0] and not report.warnings
    assert sorted({round(v.x(), 5) for v in door.vertices()}) == [1.0, 2.0]


def test_keep_off():
    from zonal.core.geom.geometry import keep_off, polygon_area

    wall = [(0, 0, 0), (4, 0, 0), (4, 0, 3), (0, 0, 3)]
    corner = [(3, 0, 1), (4, 0, 1), (4, 0, 3), (3, 0, 3)]
    moved = keep_off(corner, wall, 0.01)
    assert [tuple(round(c, 6) for c in p) for p in moved] == [(3, 0, 1), (3.99, 0, 1), (3.99, 0, 2.99), (3, 0, 2.99)]
    assert keep_off(moved, wall, 0.01) == moved
    gable = [(0, 0, 0), (3, 0, 0), (3, 0, 6), (0, 0, 2)]  # pointed corner at the top right
    tip = keep_off([(2, 0, 1), (3, 0, 1), (3, 0, 6), (2, 0, 2)], gable, 0.01)[2]
    assert tip[0] <= 2.99 + 1e-5 and (3 * (tip[2] - 2) - 4 * tip[0]) / 5 <= -0.01 + 1e-5
    middle = [(1, 0, 1), (2, 0, 1), (2, 0, 2), (1, 0, 2)]
    assert keep_off(middle, wall, 0.01) == middle
    notched = [(0, 0, 0), (1, 0, 0), (1, 0, 2), (2, 0, 2), (2, 0, 0), (4, 0, 0), (4, 0, 3), (0, 0, 3)]
    door = [(1, 0, 0), (2, 0, 0), (2, 0, 2), (1, 0, 2)]
    assert polygon_area(keep_off(door, notched, 0.01)) >= 1.97


def test_shadow_method():
    def method(shade=None, **options):
        faces = [_face("W", WALL)]
        if shade is not None:
            roof = [(0, -2, 3), (10, -2, 3), (10, -1, 3), (0, -1, 3)]
            faces.append(_face("O", roof, surfaceType="SiteShading", **shade))
        m, report = build_model(GltfScene(faces, {}, "t"), BuildOptions(**options))
        return m.getShadowCalculation().shadingCalculationMethod()

    assert method() == method({}) == "PixelCounting"
    assert method(pixel_shadows=False) == "PolygonClipping"


def test_shadow_method_stays_with_a_transmittance_schedule_or_another_choice():
    import openstudio

    model = openstudio.model.Model()
    schedule = openstudio.model.ScheduleConstant(model)
    schedule.setName("Tree")
    group = openstudio.model.ShadingSurfaceGroup(model)
    shade = openstudio.model.ShadingSurface([openstudio.Point3d(*p) for p in WALL], model)
    shade.setShadingSurfaceGroup(group)
    shade.setTransmittanceSchedule(schedule)
    m, _ = build_model(GltfScene([_face("W", WALL)], {}, "t"), BuildOptions(base_model=model))
    assert m.getShadowCalculation().shadingCalculationMethod() == "PolygonClipping"

    model = openstudio.model.Model()
    model.getShadowCalculation().setShadingCalculationMethod("Imported")
    m, _ = build_model(GltfScene([_face("W", WALL)], {}, "t"), BuildOptions(base_model=model))
    assert m.getShadowCalculation().shadingCalculationMethod() == "Imported"
