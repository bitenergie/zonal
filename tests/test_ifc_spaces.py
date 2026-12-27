"""IFC script "Spaces": synthetic IFC2X3 / IFC4 / IFC4X3 models, the pure shell geometry and real test files."""

import glob
import os
from collections import Counter
from pathlib import Path

import numpy as np
import pytest

openstudio = pytest.importorskip("openstudio")
pytest.importorskip("ifcopenshell")

from ifc_factory import HEIGHT, IfcFactory
from zonal.core import scripts_core as sc
from zonal.core.geom.geometry import polygon_area
from zonal.user_scripts.ifc import spaces_core as core
from zonal.user_scripts.ifc.spaces import IfcSpaces

SCHEMAS = ["IFC2X3", "IFC4", "IFC4X3"]
TESTFILES = os.environ.get(
    "ZONAL_IFC_TESTFILES",
    str(Path(__file__).parents[1] / "reference/IfcRelSpaceBoundary_TestFiles/IfcRelSpaceBoundary2ndLevel"),
)
REAL = sorted(glob.glob(os.path.join(TESTFILES, "*.ifc")) + glob.glob(os.path.join(TESTFILES, "*.ifczip")))


class SpacesFactory(IfcFactory):
    """The factory with further spaces."""

    def space(self, name, x0, y0, z0, x1, y1, z1):
        place = self.local((x0, y0, z0), parent=self.storey_place)
        rep = self.representation([self.box(0, 0, 0, x1 - x0, y1 - y0, z1 - z0)])
        space = self.product("IfcSpace", name, place, [rep])
        self.aggregate(self.storey, [space])
        return space

    def courtyard(self, name, x0, y0, size, hole):
        """A square space of side `size` with a square hole of side `hole` in its middle."""
        a, b = (size - hole) / 2, (size + hole) / 2
        profile = self.e(
            "IfcArbitraryProfileDefWithVoids",
            ProfileType="AREA",
            OuterCurve=self.polyline([(0, 0), (size, 0), (size, size), (0, size)]),
            InnerCurves=[self.polyline([(a, a), (a, b), (b, b), (b, a)])],
        )
        solid = self.e(
            "IfcExtrudedAreaSolid",
            SweptArea=profile,
            Position=self.axis3(),
            ExtrudedDirection=self.direction(0, 0, 1),
            Depth=HEIGHT * self.k,
        )
        place = self.local((x0, y0, 0), parent=self.storey_place)
        space = self.product("IfcSpace", name, place, [self.representation([solid])])
        self.aggregate(self.storey, [space])
        return space


def run(source, tmp_path, **args):
    """(model, context, success) of the script on a factory or a file path."""
    path = source if isinstance(source, str) else source.write(tmp_path / "model.ifc")
    model, ctx = openstudio.model.Model(), sc.ScriptContext()
    ok = IfcSpaces().execute(model, {"ifc_path": path, **args}, ctx)
    return model, ctx, ok


def spaces_of(model):
    return {s.nameString(): s for s in model.getSpaces()}


def boundaries(model):
    return Counter(s.outsideBoundaryCondition() for s in model.getSurfaces())


def forward_errors(model):
    """Translation errors other than the missing constructions of a model without a template."""
    translator = openstudio.energyplus.ForwardTranslator()
    translator.translateModel(model)
    return [e.logMessage() for e in translator.errors() if "No construction" not in e.logMessage()]


def check_adjacency(model):
    for s in model.getSurfaces():
        if s.outsideBoundaryCondition() == "Surface":
            other = s.adjacentSurface().get()
            assert other.adjacentSurface().get().handle() == s.handle()
            assert other.space().get().handle() != s.space().get().handle()
            assert other.grossArea() == pytest.approx(s.grossArea(), rel=1e-3)


@pytest.mark.parametrize("schema", SCHEMAS)
def test_inside_faces(schema, tmp_path):
    model, ctx, ok = run(IfcFactory(schema).build(boundaries=False), tmp_path, position="INSIDE")
    assert ok, [m.text for m in ctx.messages]
    spaces = spaces_of(model)
    assert sorted(spaces) == ["A Room A", "B Room B"]
    assert spaces["A Room A"].floorArea() == pytest.approx(12) and spaces["B Room B"].floorArea() == pytest.approx(9)
    assert all(s.isEnclosedVolume() for s in spaces.values())
    assert boundaries(model) == {"Ground": 2, "Outdoors": 10}
    for space in spaces.values():
        assert space.thermalZone().get().nameString() == f"{space.nameString()} Zone"
        assert space.buildingStory().get().nameString() == "Ground"
        assert Counter(s.surfaceType() for s in space.surfaces()) == {"Wall": 4, "Floor": 1, "RoofCeiling": 1}
    assert any("Mid wall" in m.text for m in ctx.messages if m.level == "WARNING")
    assert not forward_errors(model)


@pytest.mark.parametrize("schema", SCHEMAS)
def test_mid_wall_connects_rooms(schema, tmp_path):
    model, ctx, ok = run(IfcFactory(schema).build(boundaries=False), tmp_path)
    assert ok, [m.text for m in ctx.messages]
    spaces = spaces_of(model)
    assert spaces["A Room A"].floorArea() == pytest.approx(4.05 * 3)
    assert spaces["B Room B"].floorArea() == pytest.approx(3.05 * 3)
    assert all(s.isEnclosedVolume() for s in spaces.values())
    assert boundaries(model) == {"Ground": 2, "Outdoors": 8, "Surface": 2}
    check_adjacency(model)
    shared = next(s for s in model.getSurfaces() if s.outsideBoundaryCondition() == "Surface")
    assert all(v.x() + shared.space().get().xOrigin() == pytest.approx(4.05) for v in shared.vertices())
    assert not [m for m in ctx.messages if m.level != "INFO"]
    assert not forward_errors(model)


def test_options_and_rerun(tmp_path):
    factory = IfcFactory("IFC4").build(boundaries=False)
    path = factory.write(tmp_path / "a.ifc")
    model, _ctx, ok = run(path, tmp_path, zones=False, match=False)
    assert ok and not model.getThermalZones() and "Surface" not in boundaries(model)
    count = len(model.getSurfaces())
    again = sc.ScriptContext()
    assert not IfcSpaces().execute(model, {"ifc_path": path}, again)
    assert len(model.getSurfaces()) == count
    assert any("already in the model" in m.text for m in again.messages)


def test_gap_limit(tmp_path):
    model, _ctx, ok = run(IfcFactory("IFC4").build(boundaries=False), tmp_path, max_wall_gap=0.05)
    assert ok and "Surface" not in boundaries(model)


@pytest.mark.parametrize("schema", SCHEMAS)
def test_skipped_spaces(schema, tmp_path):
    f = IfcFactory(schema).build(boundaries=False)
    f.pset(f.spaces["B"], "Pset_SpaceCommon", {"IsExternal": True})
    f.aggregate(f.storey, [f.root("IfcSpace", "empty")])
    model, ctx, ok = run(f, tmp_path)
    assert ok and list(spaces_of(model)) == ["A Room A"]
    text = " ".join(m.text for m in ctx.messages)
    assert "skipped, external" in text and "skipped, no geometry" in text
    model, _ctx, _ok = run(f, tmp_path, skip_external=False)
    assert len(model.getSpaces()) == 2


def test_external_attribute(tmp_path):
    f = IfcFactory("IFC2X3").build(boundaries=False)
    f.spaces["A"].InteriorOrExteriorSpace = "EXTERNAL"
    model, _ctx, _ok = run(f, tmp_path)
    assert list(spaces_of(model)) == ["B Room B"]


@pytest.mark.parametrize("schema", SCHEMAS)
def test_ceiling_raised_to_floor_above(schema, tmp_path):
    f = SpacesFactory(schema).build(boundaries=False)
    f.space("up", 0.0, 0.0, HEIGHT + 0.3, 4.0, 3.0, 5.7)
    model, ctx, ok = run(f, tmp_path)
    assert ok, [m.text for m in ctx.messages]
    spaces = spaces_of(model)
    assert spaces["A Room A"].volume() == pytest.approx(4.05 * 3 * 3.0)
    pairs = [
        s for s in spaces["up"].surfaces() if s.surfaceType() == "Floor" and s.outsideBoundaryCondition() == "Surface"
    ]
    assert sum(s.grossArea() for s in pairs) == pytest.approx(12.0)
    # the part of room B's ceiling next to the upper space stays a roof, the upper floor is not on the ground
    assert all(s.outsideBoundaryCondition() != "Ground" for s in spaces["up"].surfaces())
    assert all(s.isEnclosedVolume() for s in spaces.values())
    check_adjacency(model)


def test_neighbours_behind_different_walls(tmp_path):
    f = SpacesFactory("IFC4", unit="METRE").build(boundaries=False)
    # a long space north of both rooms: 0.2 behind them
    f.space("corridor", 0.0, 3.2, 0.0, 7.1, 4.5, HEIGHT)
    model, ctx, ok = run(f, tmp_path)
    assert ok, [m.text for m in ctx.messages]
    spaces = spaces_of(model)
    assert all(s.isEnclosedVolume() for s in spaces.values())
    assert spaces["corridor"].floorArea() == pytest.approx(7.1 * 1.4)
    assert spaces["A Room A"].floorArea() == pytest.approx(4.05 * 3.1)
    check_adjacency(model)
    north = [
        s
        for s in spaces["corridor"].surfaces()
        if s.outsideBoundaryCondition() == "Surface" and s.surfaceType() == "Wall"
    ]
    assert sorted(round(s.grossArea() / HEIGHT, 3) for s in north) == [3.05, 4.05]
    assert not forward_errors(model)


@pytest.mark.parametrize("schema", SCHEMAS)
def test_courtyard_keeps_its_hole(schema, tmp_path):
    f = SpacesFactory(schema).build(boundaries=False)
    f.courtyard("yard", 20.0, 0.0, 5.0, 1.0)
    model, ctx, ok = run(f, tmp_path)
    assert ok, [m.text for m in ctx.messages]
    yard = spaces_of(model)["yard"]
    assert yard.floorArea() == pytest.approx(24.0)
    assert yard.isEnclosedVolume() and yard.volume() == pytest.approx(24.0 * HEIGHT)
    assert not forward_errors(model)


# --- pure geometry -----------------------------------------------------------------------


def box(space, x0, y0, z0, x1, y1, z1):
    """The six outward faces of a box."""
    v = [(x, y, z) for z in (z0, z1) for y in (y0, y1) for x in (x0, x1)]
    loops = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]
    return [core.Face(space, [v[i] for i in loop]) for loop in loops]


def test_nearest_face_wins_over_farther_one():
    # a thin shaft between two rooms: the rooms must not jump over it
    faces = box(0, 0, 0, 0, 2, 2, 3) + box(1, 2.1, 0, 0, 2.3, 2, 3) + box(2, 2.4, 0, 0, 4, 2, 3)
    plan = core.plan_offsets(faces, 0.6, 0.6)
    moved = [t for f, t in zip(faces, plan.offsets) if abs(f.normal[0]) > 0.9 and t > 0]
    assert moved == pytest.approx([0.05] * 4) and not plan.mismatched


def test_thicker_wall_comes_to_the_same_plane():
    faces = box(0, 0, 0, 0, 2, 4, 3) + box(1, 2.1, 0, 0, 4, 2, 3) + box(2, 2.3, 2, 0, 4, 4, 3)
    plan = core.plan_offsets(faces, 0.6, 0.6)
    planes = {
        round(f.outer[0][0] + t * f.normal[0], 6)
        for f, t in zip(faces, plan.offsets)
        if abs(f.normal[0]) > 0.9 and 1.9 < f.outer[0][0] < 2.4
    }
    assert planes == {2.05}


def test_niche_collapses_into_the_wall():
    # a room with a 0.05 deep recess in its east wall; both end up on the mid plane of a 0.2 wall
    outline = [(0, 0), (2, 0), (2, 1), (2.05, 1), (2.05, 2), (2, 2), (2, 3), (0, 3)]
    floor = core.Face(0, [(x, y, 0.0) for x, y in outline][::-1])
    top = core.Face(0, [(x, y, 3.0) for x, y in outline])
    walls = [
        core.Face(0, [(*a, 0.0), (*b, 0.0), (*b, 3.0), (*a, 3.0)]) for a, b in zip(outline, outline[1:] + outline[:1])
    ]
    faces = [floor, top, *walls]
    offsets = np.array(
        [0.1 if f.normal[0] > 0.9 and f.outer[0][0] < 2.01 else 0.05 if f.normal[0] > 0.9 else 0.0 for f in faces]
    )
    moved, error = core.move_faces(faces, offsets)
    assert error < 1e-6 and len(moved) < len(faces)
    assert core.volume(moved) == pytest.approx(2.1 * 3 * 3)


def test_offsets_that_do_not_fit_are_refused():
    faces = box(0, 0, 0, 0, 1, 1, 1)
    offsets = np.array([0.0, 0.0, 0.0, 0.0, -0.7, -0.7])
    assert core.move_faces(faces, offsets) is None


def test_split_holes_and_match():
    outer = [(0, 0, 0), (4, 0, 0), (4, 4, 0), (0, 4, 0)]
    holes = [[(1, 1, 0), (1, 2, 0), (2, 2, 0), (2, 1, 0)], [(2.5, 1.5, 0), (2.5, 3, 0), (3, 3, 0), (3, 1.5, 0)]]
    parts = core.split_holes(core.Face(0, outer, holes))
    assert sum(map(polygon_area, parts)) == pytest.approx(16 - 1 - 0.75)
    wide = [(0, 0, 0), (0, 0, 3), (4, 0, 3), (4, 0, 0)]
    narrow = [(1, 0, 0), (3, 0, 0), (3, 0, 3), (1, 0, 3)]
    pieces = core.match_pieces([(0, wide), (1, narrow)])
    assert sum(p.partner is not None for p in pieces) == 2
    assert sum(polygon_area(p.polygon) for p in pieces if p.space == 0) == pytest.approx(12)
    for k, p in enumerate(pieces):
        if p.partner is not None:
            assert pieces[p.partner].partner == k and pieces[p.partner].space != p.space


# --- real files ---------------------------------------------------------------------------


@pytest.mark.skipif(not REAL, reason="no IFC test files")
@pytest.mark.parametrize("path", REAL, ids=os.path.basename)
def test_real_files(path, tmp_path):
    for position in ("INSIDE", "MID"):
        model, ctx, ok = run(path, tmp_path, position=position)
        assert ok, [m.text for m in ctx.messages]
        spaces = model.getSpaces()
        assert spaces and all(s.floorArea() > 0 for s in spaces)
        assert sum(s.isEnclosedVolume() for s in spaces) >= 0.7 * len(spaces)
        assert all(s.thermalZone().is_initialized() for s in spaces)
        check_adjacency(model)
        assert not forward_errors(model)
