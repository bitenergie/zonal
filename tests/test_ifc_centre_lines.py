"""IFC script "Wall Centre Lines": synthetic IFC2X3 / IFC4 / IFC4X3 models, the 2D joining and real test files."""

import glob
import itertools
import math
import os
from pathlib import Path

import numpy as np
import pytest

openstudio = pytest.importorskip("openstudio")
pytest.importorskip("ifcopenshell")

from ifc_factory import IfcFactory
from zonal.core import scripts_core as sc
from zonal.core.geom.diagram_core import is_horizontal, plan_spaces
from zonal.core.geom.tools_geometry import area2d
from zonal.user_scripts.ifc import centre_lines_core as core
from zonal.user_scripts.ifc.centre_lines import (
    EXTERIOR_CHOICES,
    INTERIOR_CHOICES,
    IfcWallCentreLines,
    core_position,
)
from zonal.user_scripts.ifc.layers import Assembly, Layer

SCHEMAS = ["IFC2X3", "IFC4", "IFC4X3"]
TESTFILES = os.environ.get(
    "ZONAL_IFC_TESTFILES",
    str(Path(__file__).parents[1] / "reference/IfcRelSpaceBoundary_TestFiles/IfcRelSpaceBoundary2ndLevel"),
)
REAL = sorted(glob.glob(os.path.join(TESTFILES, "*.ifc")) + glob.glob(os.path.join(TESTFILES, "*.ifczip")))
# distance outwards from the inner face of the exterior walls (plaster 0.015, concrete 0.2, insulation 0.1)
OUT = {"INSIDE": 0.0, "MID": 0.1575, "CORE": 0.115, "OUTSIDE": 0.315, "AXIS": 0.0}
# x positions of the interior wall (faces at 4.0 and 4.1, its +Y side points towards -x)
INNER = {"MID": (4.05,), "CORE": (4.05,), "AXIS": (4.05,), "FACE1": (4.1,), "FACE2": (4.0,), "BOTH": (4.0, 4.1)}


def run(source, tmp_path, **args):
    """(context, success) of the script on a factory or a file path."""
    path = source if isinstance(source, str) else source.write(tmp_path / "model.ifc")
    ctx = sc.ScriptContext()
    ok = IfcWallCentreLines().execute(openstudio.model.Model(), {"ifc_path": path, **args}, ctx)
    return ctx, ok


def polygons(line_set):
    return [[line_set["points"][i] for i in face] for face in line_set["faces"]]


def areas(line_set):
    return sorted(area2d([p[:2] for p in poly]) for poly in polygons(line_set))


def extent(line_set):
    p = np.array(line_set["points"])
    return np.concatenate((p.min(axis=0)[:2], p.max(axis=0)[:2]))


def dangling(line_set):
    """Number of line ends not connected to anything."""
    degree = np.bincount(np.array(line_set["edges"]).ravel(), minlength=len(line_set["points"]))
    return int((degree == 1).sum())


@pytest.fixture(scope="module", params=SCHEMAS)
def factory_file(request, tmp_path_factory):
    path = tmp_path_factory.mktemp("lines") / f"{request.param}.ifc"
    return IfcFactory(request.param).build(boundaries=False).write(path)


@pytest.mark.parametrize("exterior,interior", list(itertools.product(OUT, INNER)))
def test_positions(factory_file, tmp_path, exterior, interior):
    assert {c[0] for c in EXTERIOR_CHOICES} == set(OUT) and {c[0] for c in INTERIOR_CHOICES} == set(INNER)
    ctx, ok = run(factory_file, tmp_path, exterior=exterior, interior=interior, room_faces=True)
    assert ok, [m.text for m in ctx.messages]
    [plan] = ctx.line_sets
    assert plan["name"] == "Ground" and {p[2] for p in plan["points"]} == {0.0}
    o = OUT[exterior]
    np.testing.assert_allclose(extent(plan), [-o, -o, 7.1 + o, 3 + o], atol=1e-6)
    xs = INNER[interior]
    expected = sorted([(xs[0] + o) * (3 + 2 * o), (7.1 + o - xs[-1]) * (3 + 2 * o)])
    assert areas(plan) == pytest.approx(expected)  # two closed rooms, the wall strip left out
    assert dangling(plan) == 0
    inner = sorted({round(p[0], 6) for p in plan["points"] if -o + 0.01 < p[0] < 7.1 + o - 0.01})
    assert inner == pytest.approx(list(xs))
    assert len(plan["edges"]) == (10 if len(xs) == 2 else 7)


def test_faces_are_optional_and_feed_the_diagram_tool(tmp_path):
    f = IfcFactory("IFC4").build(boundaries=False)
    ctx, ok = run(f, tmp_path)
    assert ok and ctx.line_sets[0]["faces"] == [] and ctx.line_sets[0]["edges"]
    ctx, _ok = run(f, tmp_path, room_faces=True)
    polys = polygons(ctx.line_sets[0])
    assert all(is_horizontal(p) for p in polys)
    assert len(plan_spaces(polys, 2.7)) == 2


def test_storey_elevation_filter_and_site_offset(tmp_path):
    f = IfcFactory("IFC4").build(boundaries=False, site_origin=(2600000, 1200000, 400))
    f.storey_place.RelativePlacement.Location.Coordinates = (0.0, 0.0, 3000.0)
    ctx, ok = run(f, tmp_path, storey="grou")
    assert ok and ctx.line_sets[0]["points"][0][2] == pytest.approx(3.0)
    np.testing.assert_allclose(extent(ctx.line_sets[0]), [-0.315, -0.315, 7.415, 3.315], atol=1e-6)
    ctx, ok = run(f, tmp_path, storey="attic")
    assert not ok and not ctx.line_sets


def test_exterior_from_spaces_without_properties(tmp_path):
    f = IfcFactory("IFC4").build(boundaries=False)
    for rel in f.file.by_type("IfcRelDefinesByProperties"):
        if rel.RelatingPropertyDefinition.Name == "Pset_WallCommon":
            f.file.remove(rel)
    ctx, ok = run(f, tmp_path, room_faces=True)
    assert ok and any("(4 exterior)" in m.text for m in ctx.messages)
    np.testing.assert_allclose(extent(ctx.line_sets[0]), [-0.315, -0.315, 7.415, 3.315], atol=1e-6)


@pytest.mark.parametrize("schema", SCHEMAS)
def test_fallback_without_axis_and_usage(tmp_path, schema):
    f = IfcFactory(schema).build(boundaries=False)
    for wall in f.walls.values():
        shape = wall.Representation
        shape.Representations = [r for r in shape.Representations if r.RepresentationIdentifier != "Axis"]
    for rel in list(f.file.by_type("IfcRelAssociatesMaterial")):
        if rel.RelatingMaterial.is_a("IfcMaterialLayerSetUsage"):
            rel.RelatingMaterial = rel.RelatingMaterial.ForLayerSet
    ctx, ok = run(f, tmp_path, room_faces=True)
    assert ok and any("no Axis representation" in m.text for m in ctx.messages)
    np.testing.assert_allclose(extent(ctx.line_sets[0]), [-0.315, -0.315, 7.415, 3.315], atol=1e-6)
    assert areas(ctx.line_sets[0]) == pytest.approx(sorted([4.365 * 3.63, 3.365 * 3.63]))


def test_reversed_axis_and_negative_sense(tmp_path):
    f = IfcFactory("IFC4").build(boundaries=False)
    # the same wall described from the other end of its axis, and from the outer face inwards
    for rep in f.walls["south"].Representation.Representations:
        if rep.RepresentationIdentifier == "Axis":
            rep.Items[0].Points = list(rep.Items[0].Points)[::-1]
    for rel in f.walls["north"].HasAssociations:
        rel.RelatingMaterial.DirectionSense = "NEGATIVE"
        rel.RelatingMaterial.OffsetFromReferenceLine = 315.0
    ctx, ok = run(f, tmp_path)
    assert ok
    np.testing.assert_allclose(extent(ctx.line_sets[0]), [-0.315, -0.315, 7.415, 3.315], atol=1e-6)


def test_curtain_wall_optional(tmp_path):
    f = IfcFactory("IFC4", unit="METRE").build(boundaries=False)
    place = f.local((0.0, 6.0, 0.0), parent=f.storey_place)
    plate = f.product("IfcPlate", "pane", place, [f.representation([f.box(0, 0, 0, 3, 0.1, 2.7)])])
    curtain = f.root("IfcCurtainWall", "glass", ObjectPlacement=place)
    f.aggregate(curtain, [plate])
    f.contain(f.storey, [curtain])
    ctx, _ok = run(f, tmp_path)
    assert extent(ctx.line_sets[0])[3] < 4
    ctx, _ok = run(f, tmp_path, curtain_walls=True, interior="MID")
    assert extent(ctx.line_sets[0])[3] == pytest.approx(6.05)


def test_core_position():
    layers = [Layer(1, "Render", 0.02), Layer(2, "Insulation", 0.2), Layer(3, "Brick", 0.15)]
    wall = Assembly("layers", "w", layers, has_usage=True, axis=1, sense=1, offset=0.0)
    assert core_position(wall, 0.0, 0.37) == pytest.approx(0.295)  # thickest layer that is not insulation
    wall.sense, wall.offset = -1, 0.37
    assert core_position(wall, 0.0, 0.37) == pytest.approx(0.37 - 0.295)
    marked = [layers[0], Layer(2, "Stud", 0.2, category="LoadBearing"), layers[2]]
    assert core_position(Assembly("layers", "w", marked), 0.0, 0.37) == pytest.approx(0.12)
    ranked = [Layer(1, "a", 0.1, priority=90), Layer(2, "b", 0.2, priority=10)]
    assert core_position(Assembly("layers", "w", ranked), 0.0, 0.3) == pytest.approx(0.05)
    assert core_position(None, -0.1, 0.3) == pytest.approx(0.1)


# --- joining ------------------------------------------------------------------------------


def wall(a, b, t=0.2, exterior=False, inside=1):
    return core.Wall(np.array((a, b), float), -t / 2, t / 2, 0.0, exterior, inside)


def rooms(walls, exterior="MID", interior="MID"):
    verts, edges = core.graph(core.join(walls, exterior, interior))
    return sorted(area2d([verts[i] for i in f]) for f in core.room_faces(verts, edges, walls))


def test_triangle_corners_meet():
    corners = [(0, 0), (6, 0), (2, 4)]
    # every wall stops 0.15 short of its corners
    walls = []
    for a, b in zip(corners, corners[1:] + corners[:1]):
        a, b = np.array(a, float), np.array(b, float)
        u = (b - a) / np.linalg.norm(b - a)
        walls.append(wall(a + 0.15 * u, b - 0.15 * u, 0.3, exterior=True))
    assert rooms(walls) == pytest.approx([12.0])
    outer = rooms(walls, exterior="OUTSIDE")
    assert len(outer) == 1 and outer[0] > 12


def test_t_junction_gap_and_overshoot_and_split_wall():
    outline = [
        wall((0, 0), (8, 0), exterior=True),
        wall((8, 0), (8, 4), exterior=True),
        wall((8, 4), (0, 4), exterior=True),
        wall((0, 4), (0, 0), exterior=True),
    ]
    short = wall((3, 0.1), (3, 3.9))  # stops at the faces
    long = wall((6, -0.08), (6, 4.08))  # runs past the centre lines
    assert rooms([*outline, short, long]) == pytest.approx([8.0, 12.0, 12.0])
    assert rooms([*outline, short, long], interior="BOTH") == pytest.approx([1.9 * 4, 2.8 * 4, 2.9 * 4])
    # one exterior wall in two thicknesses: with the outside lines they are connected by a step
    split = [wall((0, 0), (5, 0), 0.4, True), wall((5, 0), (8, 0), 0.2, True), *outline[1:]]
    verts, edges = core.graph(core.join(split, "OUTSIDE", "MID"))
    assert len(core.room_faces(verts, edges, split)) == 1
    assert np.bincount(np.array(edges).ravel()).min() >= 2


def extended(walls, max_length=10.0):
    """(room areas, extension segments, number of open ends) after extending the open ends."""
    segments = core.join(walls, "MID", "MID")
    new = core.extend_open_ends(*core.graph(segments), max_length)
    verts, edges = core.graph(segments + new)
    found = sorted(area2d([verts[i] for i in f]) for f in core.room_faces(verts, edges, walls))
    return found, new, int((np.bincount(np.array(edges).ravel()) == 1).sum())


def hall(width=10.0, depth=6.0):
    corners = [(0, 0), (width, 0), (width, depth), (0, depth)]
    return [wall(a, b, exterior=True) for a, b in zip(corners, corners[1:] + corners[:1])]


def test_extend_open_end_splits_a_hall():
    walls = [*hall(), wall((4, 0), (4, 2))]
    found, new, open_ends = extended(walls)
    assert found == pytest.approx([24.0, 36.0]) and open_ends == 0
    np.testing.assert_allclose(new, [((4, 2), (4, 6))])
    found, new, open_ends = extended(walls, max_length=3.0)  # too far
    assert found == pytest.approx([60.0]) and not new and open_ends == 1
    assert not extended(walls, max_length=0.0)[1]


def test_extend_shortest_first_and_stop_on_extensions():
    # the stub from below needs 5 m, the one from the left 7 m: it goes second and stops on the first
    found, new, open_ends = extended([*hall(), wall((4, 0), (4, 1)), wall((0, 3), (3, 3))])
    assert open_ends == 0
    assert sorted(round(math.dist(a, b), 6) for a, b in new) == [1.0, 5.0]
    assert found == pytest.approx([12.0, 12.0, 36.0])


def test_extend_closes_gaps_and_snaps_to_offset_ends():
    found, new, open_ends = extended([*hall(), wall((4, 0), (4, 2)), wall((4, 6), (4, 3.5))])
    assert found == pytest.approx([24.0, 36.0]) and len(new) == 1 and open_ends == 0
    # 0.1 m beside each other: one straight piece and a step, no sliver
    found, new, open_ends = extended([*hall(), wall((4, 0), (4, 2)), wall((4.1, 6), (4.1, 3.5))])
    assert len(found) == 2 and sum(found) == pytest.approx(60.0) and len(new) == 2 and open_ends == 0


def test_extend_ignores_stubs_and_ends_facing_nothing():
    stub = core.graph([((0, 0), (4, 0)), ((4, 0), (4, 4)), ((2, 0), (2, 0.2))])
    ends = {tuple(np.round(s[0], 6)) for s in core.extend_open_ends(*stub, 10.0)}
    assert (2.0, 0.2) not in ends and not ends
    assert not core.extend_open_ends([], [], 10.0)


def box(x0, y0, x1, y1):
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    return [wall(a, b) for a, b in zip(corners, corners[1:] + corners[:1])]


@pytest.mark.parametrize(
    "inner",
    [
        box(3, 2, 5, 4),
        [*box(2, 2, 4, 4), *box(6, 1, 8, 3)],  # two blocks side by side
        [*box(2, 1, 8, 5), *box(4, 2, 6, 4)],  # one inside the other
        [*box(3, 2, 5, 4), wall((0, 3), (3, 3))],  # held by a single wall
    ],
    ids=["one", "two", "nested", "bridged"],
)
def test_enclosed_blocks_leave_no_overlapping_faces(inner):
    walls = [*hall(), *inner]
    verts, edges = core.graph(core.join(walls, "MID", "MID"))
    assert sum(area2d([verts[i] for i in f]) for f in core.room_faces(verts, edges, walls)) > 60.1
    verts, edges, links = core.connect_islands(verts, edges, walls)
    faces = core.room_faces(verts, edges, walls)
    assert links >= 2 and sum(area2d([verts[i] for i in f]) for f in faces) == pytest.approx(60.0)
    assert all(len(set(f)) == len(f) for f in faces)  # simple polygons
    assert core.connect_islands(verts, edges, walls)[2] == 0


def test_block_touching_at_one_corner_is_linked():
    corners = [(0, 0), (10, 0), (10, 6), (0, 6), (0, 0), (3, 2), (5, 2), (5, 4), (3, 4), (3, 2)]
    segments = [(np.array(a, float), np.array(b, float)) for a, b in itertools.pairwise(corners) if a != (0, 0)]
    segments += [(np.array((0.0, 0.0)), np.array((10.0, 0.0))), (np.array((0.0, 0.0)), np.array((3.0, 2.0)))]
    segments.append((np.array((0.0, 0.0)), np.array((0.0, 6.0))))
    verts, edges = core.graph(segments)
    walls = hall()
    verts, edges, _links = core.connect_islands(verts, edges, walls)
    faces = core.room_faces(verts, edges, walls)
    assert all(len(set(f)) == len(f) for f in faces)
    assert sum(area2d([verts[i] for i in f]) for f in faces) == pytest.approx(60.0)


def test_extend_passes_over_a_hook_at_the_end():
    hooked = [((0, 0), (10, 0)), ((10, 0), (10, 6)), ((10, 6), (0, 6)), ((0, 6), (0, 0))]
    hooked += [((4, 0), (4, 5)), ((4, 5), (4.07, 5))]
    new = core.extend_open_ends(*core.graph(hooked), 10.0)
    np.testing.assert_allclose(new, [((4, 5), (4, 6))])


def test_dissolve_parallel_lines():
    # a second "layer" wall 0.3 inside the south wall, and a partition that ends on it
    walls = [*hall(), wall((1, 0.3), (9, 0.3)), wall((4, 0.3), (4, 6))]
    segments = core.join(walls, "MID", "MID")
    verts, edges = core.graph(core.dissolve_parallel(segments, 0.0))
    assert len(core.room_faces(verts, edges, walls)) == 1  # the layer and the partition enclose nothing
    assert min(abs(p[1] - 0.3) for p in verts) < 1e-6
    verts, edges = core.graph(core.dissolve_parallel(segments, 0.5))
    assert {round(p[1], 6) for p in verts} == {0.0, 6.0}  # the layer and the partition moved to the long wall
    assert sorted(area2d([verts[i] for i in f]) for f in core.room_faces(verts, edges, walls)) == pytest.approx(
        [24.0, 36.0]
    )
    assert np.bincount(np.array(edges).ravel()).min() >= 2
    assert not core.dissolve_parallel([], 0.5)


def test_dissolve_keeps_distant_lines_and_does_not_creep():
    lines = [((0, 0), (10, 0)), ((0, 0.4), (9, 0.4)), ((0, 0.8), (8, 0.8)), ((0, 3), (7, 3))]
    found = core.dissolve_parallel(lines, 0.5)
    assert sorted(round(float(a[1]), 6) for a, _b in found) == [0.0, 0.8, 3.0]


def test_storeys_at_one_height_are_grouped(tmp_path):
    f = IfcFactory("IFC4").build(boundaries=False)
    upper = f.root("IfcBuildingStorey", "Annex", ObjectPlacement=f.local((0.0, 0.0, 0.1)))
    f.aggregate(f.file.by_type("IfcBuilding")[0], [upper])
    moved = f.walls["north"]
    for rel in moved.ContainedInStructure:
        rel.RelatedElements = [e for e in rel.RelatedElements if e != moved]
    f.contain(upper, [moved])
    path = f.write(tmp_path / "split.ifc")
    ctx, ok = run(path, tmp_path, room_faces=True)
    assert ok, [m.text for m in ctx.messages]
    [plan] = ctx.line_sets
    assert plan["name"] == "Ground +1" and len(plan["faces"]) == 2
    ctx, ok = run(path, tmp_path, room_faces=True, group=0.0)
    assert ok and [s["name"] for s in ctx.line_sets] == ["Ground", "Annex"]
    ctx, ok = run(path, tmp_path, group=0.05)
    assert ok and len(ctx.line_sets) == 2


def test_merge_collinear():
    merged = core.merge_collinear([((0, 0), (1, 0)), ((3, 0), (1, 0)), ((5, 0), (4, 0)), ((0, 1), (1, 1))])
    assert sorted(round(math.dist(a, b), 6) for a, b in merged) == [1.0, 1.0, 3.0]


def test_offset_polyline_mitres_corners():
    line = core.offset_polyline([(0, 0), (2, 0), (2, 2)], 0.5)
    np.testing.assert_allclose(line, [(0, 0.5), (1.5, 0.5), (1.5, 2)])


# --- real files ---------------------------------------------------------------------------


@pytest.mark.skipif(not REAL, reason="no IFC test files")
@pytest.mark.parametrize("path", REAL, ids=os.path.basename)
def test_real_files(path, tmp_path):
    ctx, ok = run(path, tmp_path, room_faces=True)
    assert ok, [m.text for m in ctx.messages]
    assert all(ls["edges"] for ls in ctx.line_sets)
    assert any(ls["faces"] for ls in ctx.line_sets)
    assert all(is_horizontal(p) and area2d([q[:2] for q in p]) > 0.2 for ls in ctx.line_sets for p in polygons(ls))
    ctx, ok = run(path, tmp_path, exterior="INSIDE", interior="BOTH", curtain_walls=True)
    assert ok, [m.text for m in ctx.messages]
