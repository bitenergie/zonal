"""Script "Spaces from Building Elements": rooms from walls, slabs and roofs (no IfcSpace, no boundaries)."""

import os
from pathlib import Path

import numpy as np
import pytest

openstudio = pytest.importorskip("openstudio")
pytest.importorskip("ifcopenshell")

from ifc_factory import DOOR, EXT, HEIGHT, IfcFactory
from zonal.core import scripts_core as sc
from zonal.core.geom.geometry import polygon_area
from zonal.user_scripts.ifc import element_spaces as es
from zonal.user_scripts.ifc import element_spaces_cells as cells
from zonal.user_scripts.ifc import element_spaces_core as core
from zonal.user_scripts.ifc import element_spaces_voxels as vox

SCHEMAS = ["IFC2X3", "IFC4", "IFC4X3"]
# room A / B between the wall axes (mid walls, mid slabs) and between the inner faces
MID_A = (4.05 + EXT / 2) * (3 + EXT) * (HEIGHT + 0.2)
MID_B = (7.1 + EXT / 2 - 4.05) * (3 + EXT) * (HEIGHT + 0.2)
NET_A, NET_B = 4 * 3 * HEIGHT, 3 * 3 * HEIGHT
REAL = Path(
    os.environ.get(
        "ZONAL_IFC_TESTFILES",
        Path(__file__).parents[1] / "reference" / "IfcRelSpaceBoundary_TestFiles" / "IfcRelSpaceBoundary2ndLevel",
    )
)


class ElementsOnly(IfcFactory):
    """The factory building without IfcSpace and boundaries, with the defects a test asks for.

    Attributes:
        lengths: Wall name -> pieces ``[(from, to)]`` along the wall replacing the full length.
        classes: Wall name -> IFC class used instead of IfcWall.
        omit: Names of walls / slabs left out.
        wall_height: Height of all walls.
    """

    def __init__(self, schema="IFC4", **defects):
        super().__init__(schema)
        self.lengths = defects.pop("lengths", {})
        self.classes = defects.pop("classes", {})
        self.omit = defects.pop("omit", ())
        self.wall_height = defects.pop("wall_height", HEIGHT)
        assert not defects

    def wall(self, name, start, direction, length, y0, y1):
        pieces = self.lengths.get(name, [(0.0, length)])
        place = self.local((*start, 0), x=direction, parent=self.storey_place)
        body = self.representation([self.box(a, y0, 0, b, y1, self.wall_height) for a, b in pieces])
        wall = self.product(self.classes.get(name, "IfcWall"), name, place, [body])
        self.walls[name] = wall
        return wall

    def build(self, **kw):
        super().build(boundaries=False, **kw)
        for space in list(self.spaces.values()):
            self.file.remove(space)
        self.spaces = {}
        for name in self.omit:
            self.file.remove(self.walls.pop(name, None) or self.slabs.pop(name))
        return self

    def extra(self, cls, name, box):
        """One more element in world coordinates."""
        element = self.product(cls, name, self.local(parent=self.storey_place), [self.representation([self.box(*box)])])
        self.contain(self.storey, [element])
        return element


def run(factory, tmp_path, **args):
    """(model, context, success) of the script on the factory's file."""
    path = factory.write(tmp_path / "model.ifc")
    return run_file(path, **args)


def run_file(path, **args):
    script = sc.get("IFC", es.IfcElementSpaces.name)
    model, ctx = openstudio.model.Model(), sc.ScriptContext()
    ok = script.execute(model, {"ifc_path": str(path), **args}, ctx)
    return model, ctx, ok


def messages(ctx, level="WARNING"):
    return [m.text for m in ctx.messages if m.level == level]


def volumes(model):
    return sorted((s.volume() for s in model.getSpaces()), reverse=True)


def forward_errors(model):
    translator = openstudio.energyplus.ForwardTranslator()
    translator.translateModel(model)
    return [e.logMessage() for e in translator.errors()]


def surfaces(model, **where):
    out = []
    for s in model.getSurfaces():
        if all(getattr(s, k)() == v for k, v in where.items()):
            out.append(s)
    return out


# --- the synthetic building ------------------------------------------------------------------


def test_registered():
    script = sc.get("IFC", "Spaces from Building Elements")
    assert script.creates_geometry
    assert next(a.key for a in script.arguments(None)) == "position"


@pytest.mark.parametrize("schema", SCHEMAS)
def test_mid_surfaces(schema, tmp_path):
    model, ctx, ok = run(ElementsOnly(schema).build(), tmp_path)
    assert ok, messages(ctx, "ERROR")
    assert not messages(ctx)
    assert volumes(model) == [pytest.approx(MID_A, rel=1e-4), pytest.approx(MID_B, rel=1e-4)]
    assert len(model.getSurfaces()) == 12 and len(model.getThermalZones()) == 2
    assert sorted(s.nameString() for s in model.getSpaces()) == ["Ground Room 1", "Ground Room 2"]
    assert all(s.buildingStory().get().nameString() == "Ground" for s in model.getSpaces())
    # one shared wall, on the axis of the internal wall, pointing at each other
    a, b = surfaces(model, outsideBoundaryCondition="Surface")
    assert a.adjacentSurface().get().handle() == b.handle()
    assert {round(v.x(), 6) for s in (a, b) for v in s.vertices()} == {4.05}
    assert a.construction().get().nameString() == "Int Wall"
    assert {s.surfaceType() for s in surfaces(model, outsideBoundaryCondition="Ground")} == {"Floor"}
    outer = [s for s in surfaces(model, outsideBoundaryCondition="Outdoors") if s.surfaceType() == "Wall"]
    assert len(outer) == 6 and {s.construction().get().nameString() for s in outer} == {"Ext Wall Reversed"}
    subs = {s.nameString(): s for s in model.getSubSurfaces()}
    assert sorted(subs) == ["Door", "Door 2", "Window"]
    assert subs["Window"].grossArea() == pytest.approx(1.2 * 1.0, rel=1e-3)
    assert subs["Window"].construction().get().nameString() == "Window U=1.10"
    assert subs["Door"].adjacentSubSurface().get().nameString() == "Door 2"
    assert subs["Door"].grossArea() == pytest.approx(DOOR[2] * (DOOR[3] - 0.0), rel=0.02)
    assert any("confirms 2 of 2" in t for t in messages(ctx, "INFO"))
    assert not forward_errors(model)


def test_inner_faces(tmp_path):
    model, ctx, ok = run(ElementsOnly().build(), tmp_path, position="INSIDE", zones=False)
    assert ok, messages(ctx, "ERROR")
    assert volumes(model) == [pytest.approx(NET_A, rel=1e-5), pytest.approx(NET_B, rel=1e-5)]
    assert sorted(s.floorArea() for s in model.getSpaces()) == [pytest.approx(9.0), pytest.approx(12.0)]
    assert not model.getThermalZones()
    assert len(surfaces(model, outsideBoundaryCondition="Adiabatic")) == 2
    assert [s.nameString() for s in model.getSubSurfaces()] == ["Window"]
    assert any("Adiabatic" in t for t in messages(ctx))
    assert not forward_errors(model)


def test_ground_choices(tmp_path):
    factory = ElementsOnly().build()
    model, _ctx, ok = run(factory, tmp_path, ground="NONE")
    assert ok and not surfaces(model, outsideBoundaryCondition="Ground")
    model, _ctx, ok = run(factory, tmp_path, ground="HEIGHT", ground_level=3.0)
    assert ok and len(surfaces(model, outsideBoundaryCondition="Ground")) >= 8


@pytest.mark.parametrize(
    "lengths",
    [
        {"inner": [(0.0, 2.96)]},  # 4 cm short of the north wall
        {"south": [(-0.3, 7.5)], "inner": [(-0.2, 3.25)]},  # walls running through each other
    ],
    ids=["gap", "overlap"],
)
def test_unclean_joints(lengths, tmp_path):
    model, ctx, ok = run(ElementsOnly(lengths=lengths).build(), tmp_path)
    assert ok, messages(ctx, "ERROR")
    assert volumes(model) == [pytest.approx(MID_A, rel=0.01), pytest.approx(MID_B, rel=0.01)]
    assert len(surfaces(model, outsideBoundaryCondition="Surface")) >= 2
    assert not forward_errors(model)


def test_openings_already_cut(tmp_path):
    """A tessellated wall with the hole in its body is closed by the opening element."""
    y, _sill, width, height = DOOR

    class Cut(ElementsOnly):
        def wall(self, name, start, direction, length, y0, y1):
            if name != "inner":
                return super().wall(name, start, direction, length, y0, y1)
            place = self.local((*start, 0), x=direction, parent=self.storey_place)
            parts = [(0, y, 0, HEIGHT), (y + width, length, 0, HEIGHT), (y, y + width, height, HEIGHT)]
            body = self.representation([self.box(a, y0, z0, b, y1, z1) for a, b, z0, z1 in parts])
            self.walls[name] = self.product("IfcWall", name, place, [body])
            return self.walls[name]

    model, ctx, ok = run(Cut().build(), tmp_path)
    assert ok, messages(ctx, "ERROR")
    assert volumes(model) == [pytest.approx(MID_A, rel=1e-3), pytest.approx(MID_B, rel=1e-3)]
    assert len(model.getSubSurfaces()) == 3


def test_missing_piece_leaks_outside(tmp_path):
    # the south wall runs from x = 7.1 towards -x: a 0.8 m hole in front of room B
    factory = ElementsOnly(lengths={"south": [(0.0, 1.0), (1.8, 7.1)]}).build()
    model, ctx, ok = run(factory, tmp_path)
    assert ok
    assert volumes(model) == [pytest.approx(MID_A, rel=0.01)]
    [text] = [t for t in messages(ctx) if t.startswith("Leak")]
    assert "open to the outside" in text
    path = next(s for s in ctx.line_sets if s["name"] == "IFC leak 1")
    assert len(path["edges"]) == len(path["points"]) - 1
    xs, ys = np.array(path["points"])[:, 0], np.array(path["points"])[:, 1]
    assert 4 < xs[0] < 7.3 and ys.min() < -EXT  # from room B out through the hole
    gap = next(s for s in ctx.line_sets if s["name"] == "IFC leak 1 gap")
    centre = np.mean(gap["points"], axis=0)
    assert 5.0 < centre[0] < 6.4 and -0.6 < centre[1] < 0.3
    # without the leak search nothing is said about it
    _model, ctx, _ok = run(factory, tmp_path, leak_gap=0.0)
    assert not [t for t in messages(ctx) if t.startswith("Leak")] and not ctx.line_sets


def test_virtual_element_separates(tmp_path):
    lengths = {"inner": [(0.0, 2.2)]}  # a 0.8 m passage between the rooms
    model, ctx, ok = run(ElementsOnly(lengths=lengths).build(), tmp_path)
    assert ok and len(model.getSpaces()) == 1
    assert any("joined to a neighbour" in t for t in messages(ctx))
    factory = ElementsOnly(lengths=lengths).build()
    factory.extra("IfcVirtualElement", "Virtual", (4.045, 2.2, 0, 4.055, 3.0, HEIGHT))
    model, ctx, ok = run(factory, tmp_path)
    assert ok, messages(ctx, "ERROR")
    assert volumes(model) == [pytest.approx(MID_A, rel=0.02), pytest.approx(MID_B, rel=0.02)]
    air = [s for s in model.getSurfaces() if s.isAirWall()]
    assert not [t for t in messages(ctx) if t.startswith("Leak")]
    assert len(air) in (0, 2)  # a separate surface when the virtual element has its own
    assert not forward_errors(model)


def test_virtual_wall_becomes_air_boundary(tmp_path):
    factory = ElementsOnly(omit=("inner",)).build()
    factory.extra("IfcVirtualElement", "Virtual", (4.045, -0.05, 0, 4.055, 3.05, HEIGHT))
    model, ctx, ok = run(factory, tmp_path)
    assert ok, messages(ctx, "ERROR")
    assert len(model.getSpaces()) == 2
    air = [s for s in model.getSurfaces() if s.isAirWall()]
    assert len(air) == 2 and {s.outsideBoundaryCondition() for s in air} == {"Surface"}
    assert air[0].construction().get().to_ConstructionAirBoundary().is_initialized()
    assert not forward_errors(model)


def _box(x0, y0, z0, x1, y1, z1):
    v = np.array([(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)], dtype=float)
    quads = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    return v, np.array([t for q in quads for t in ((q[0], q[1], q[2]), (q[0], q[2], q[3]))])


@pytest.mark.parametrize("approximate", [False, True])
def test_wall_without_planes(approximate):
    """A divider that offers no plane: reported, or cut along the voxels on request (and marked)."""
    boxes = [
        ("slab", (-0.2, -0.2, -0.2, 7.2, 3.2, 0)),
        ("slab", (-0.2, -0.2, 2.5, 7.2, 3.2, 2.7)),
        ("wall", (-0.2, -0.2, 0, 7.2, 0, 2.5)),
        ("wall", (-0.2, 3, 0, 7.2, 3.2, 2.5)),
        ("wall", (-0.2, 0, 0, 0, 3, 2.5)),
        ("wall", (7, 0, 0, 7.2, 3, 2.5)),
    ]
    elements = [core.Element(k, kind, *_box(*box)) for k, (kind, box) in enumerate(boxes)]
    elements.append(core.Element(9, "wall", *_box(2.93, 0, 0, 3.07, 3, 2.5), planes=False))
    result = core.reconstruct(elements, core.Options(approximate=approximate, leak_gap=0.0))
    assert result.stats["flood"] == 2
    if approximate:
        assert [r.status for r in result.rooms] == ["check", "check"]
        assert any(s.approximate for s in result.surfaces)
        assert sum(r.volume for r in result.rooms) == pytest.approx(7.2 * 3.2 * 2.7, rel=0.02)
        assert result.rooms[0].volume / result.rooms[1].volume == pytest.approx(3.1 / 4.1, rel=0.1)
    else:
        assert any(r.status != "ok" and r.notes for r in result.rooms)


def test_proxies_by_geometry(tmp_path):
    factory = ElementsOnly(classes={"inner": "IfcBuildingElementProxy"}).build()
    factory.extra("IfcBuildingElementProxy", "Box", (1.0, 1.0, 0.0, 1.5, 1.5, 0.5))
    model, ctx, ok = run(factory, tmp_path)
    assert ok and len(model.getSpaces()) == 2
    info = messages(ctx, "INFO")
    assert any("proxies used" in t and "inner" in t for t in info)
    assert any("Ignored" in t and "1 BuildingElementProxy" in t for t in info)


def test_sloped_roof(tmp_path):
    x0, x1, low, high = -EXT, 7.1 + EXT, 2.7, 4.0

    class Sloped(ElementsOnly):
        def build(self):
            super().build()
            self.file.remove(self.slabs.pop("roof"))
            profile = self.e(
                "IfcArbitraryClosedProfileDef",
                ProfileType="AREA",
                # extruded along +Y: profile y points down
                OuterCurve=self.polyline([(x0, -low), (x1, -high), (x1, -high - 0.2), (x0, -low - 0.2)]),
            )
            solid = self.e(
                "IfcExtrudedAreaSolid",
                SweptArea=profile,
                Position=self.axis3((0, -EXT, 0), z=(0, 1, 0), x=(1, 0, 0)),
                ExtrudedDirection=self.direction(0, 0, 1),
                Depth=(3 + 2 * EXT) * self.k,
            )
            roof = self.product("IfcRoof", "roof", self.local(parent=self.storey_place), [self.representation([solid])])
            self.contain(self.storey, [roof])
            return self

    model, ctx, ok = run(Sloped(wall_height=4.3).build(), tmp_path, position="INSIDE")
    assert ok, messages(ctx, "ERROR")
    slope = (high - low) / (x1 - x0)
    expected = [3 * (b - a) * (low + slope * ((a + b) / 2 - x0)) for a, b in ((0.0, 4.0), (4.1, 7.1))]
    assert volumes(model) == [pytest.approx(v, rel=1e-4) for v in sorted(expected, reverse=True)]
    roofs = [s for s in model.getSurfaces() if s.surfaceType() == "RoofCeiling"]
    assert len(roofs) == 2 and all(abs(r.outwardNormal().x()) > 0.1 for r in roofs)


def test_open_model_fails_visibly(tmp_path):
    model, ctx, ok = run(ElementsOnly(omit=("roof",)).build(), tmp_path)
    assert not ok and not model.getSpaces()
    assert any("No room" in t for t in messages(ctx, "ERROR"))


def test_bad_input(tmp_path):
    empty = ElementsOnly(omit=("floor", "roof", "south", "north", "west", "east", "inner")).build()
    _model, ctx, ok = run(empty, tmp_path)
    assert not ok and "bounding element" in messages(ctx, "ERROR")[0]
    _model, ctx, ok = run(empty, tmp_path, voxel=2.0)
    assert not ok and "voxel size" in messages(ctx, "ERROR")[0]


def test_existing_space_names(tmp_path):
    path = ElementsOnly().build().write(tmp_path / "model.ifc")
    model, ctx, ok = run_file(path)
    ctx = sc.ScriptContext()
    script = sc.get("IFC", es.IfcElementSpaces.name)
    assert ok and script.execute(model, {"ifc_path": path}, ctx)
    assert len({s.nameString() for s in model.getSpaces()}) == 4


def test_narrow_room_eaten_by_gap_tolerance(tmp_path):
    factory = ElementsOnly().build()
    factory.extra("IfcWall", "lining", (3.4, 0.0, 0.0, 3.45, 3.0, HEIGHT))  # a 0.55 m wide closet
    model, _ctx, ok = run(factory, tmp_path)
    assert ok and len(model.getSpaces()) == 3
    model, ctx, ok = run(factory, tmp_path, gap=0.7)
    assert ok and any("fills a narrow room" in t for t in messages(ctx))


# --- pure geometry ---------------------------------------------------------------------------


def test_components_and_closing():
    solid = np.zeros((20, 12, 8), dtype=bool)
    solid[10] = True
    solid[10, 5:7, 3:5] = False
    labels, n = vox.components(~solid)
    assert n == 1 and labels[10, 5, 3] == 0 and labels[10, 0, 0] == -1
    labels, n = vox.components(~vox.close(solid, 1))
    assert n == 2
    snake = np.zeros((1, 5, 5), dtype=bool)
    snake[0, 0] = snake[0, :, 4] = snake[0, 4] = snake[0, 2:, 0] = True
    assert vox.components(snake)[1] == 1


def test_voxelise_box():
    grid = vox.make_grid((0, 0, 0), (1, 1, 1), 0.1, 0.4, 10**6)
    v = np.array([(x, y, z) for x in (0, 1) for y in (0, 1) for z in (0, 1)], dtype=float)
    quads = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    tris = v[[t for q in quads for t in ((q[0], q[1], q[2]), (q[0], q[2], q[3]))]]
    shell = vox.surface_voxels(grid, tris)
    inside = vox.inside_voxels(grid, tris)
    assert len(inside) == pytest.approx(1000, rel=0.01)
    solid = np.zeros(grid.shape, dtype=bool)
    solid.ravel()[shell] = True
    labels, n = vox.components(~solid)
    assert n == 2  # the hollow inside is sealed off by the surface voxels
    assert vox.make_grid((0, 0, 0), (100, 100, 100), 0.05, 1.0, 10**6).size > 0.9


def test_grow_meets_in_the_middle():
    labels = np.full((9, 1, 1), -1, dtype=np.int32)
    labels[0], labels[8] = 1, 2
    out = vox.grow(labels, np.ones(labels.shape, dtype=bool), 10)
    assert out.ravel().tolist() == [1, 1, 1, 1, 2, 2, 2, 2, 2]


def test_split_cell_keeps_volume():
    box = cells._box_faces((0, 0, 0), (2, 1, 1))
    n = np.array((1.0, 1.0, 0.0)) / np.sqrt(2)
    below, above = cells.split_cell(box, 0, n, float(n @ (1.0, 0.5, 0.0)))
    assert cells.cell_volume(below) + cells.cell_volume(above) == pytest.approx(2.0)
    assert cells.cell_volume(below) == pytest.approx(1.0)


def test_merge_pieces_with_hole():
    def rect(x0, y0, x1, y1):
        return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]

    ring = [rect(0, 0, 3, 1), rect(0, 2, 3, 3), rect(0, 1, 1, 2), rect(2, 1, 3, 2)]
    out = cells.merge_pieces(ring)
    assert len(out) >= 2
    assert sum(polygon_area([(x, y, 0.0) for x, y in p]) for p in out) == pytest.approx(8.0)
    assert len(cells.merge_pieces([rect(0, 0, 1, 1), rect(1, 0, 2, 1)])) == 1


def test_sub_surface_outlines():
    angle = np.linspace(0, 2 * np.pi, 40, endpoint=False)
    circle = np.stack((np.cos(angle), np.sin(angle)), axis=1)
    outline = core._outline(circle)
    assert len(outline) == 4
    assert polygon_area([(x, y, 0.0) for x, y in outline]) == pytest.approx(np.pi, rel=0.01)
    ell = [(0, 0, 0), (3, 0, 0), (3, 1, 0), (1, 1, 0), (1, 3, 0), (0, 3, 0)]
    parts = core.split_fenestration([tuple(map(float, p)) for p in ell])
    assert all(len(p) <= 4 for p in parts) and sum(map(polygon_area, parts)) == pytest.approx(5.0)


# --- real files ------------------------------------------------------------------------------

# file -> spaces the script finds with inner faces (IfcSpace count in brackets, see the script report)
ROOMS = {
    "2Storey_AC22_IFC2X3.ifc": 7,  # (7)
    "2Storey_MN95_R19_IFC2X3.ifc": 7,  # (7), site coordinates far away
    "2Storey_R19_IFC2X3.ifc": 7,  # (7)
    "ExternalEarth_R20_IFC2X3.ifc": 3,  # (7, four of them are neighbours without elements)
    "ExternalEarth_R20_IFC4.ifc": 3,
    "ExternalEarth_R20_IFC4.ifczip": 3,
    "HouseWithGarage_AC22_IFC2X3.ifc": 2,  # (7, virtual elements without geometry)
    "OpeningDesign_Aalseth Lane_AC24_IFC4.ifczip": None,
    "OpeningDesign_Aalseth Lane_R21_IFC2X3.ifczip": None,
    "OverSplitted_R20_IFC2X3.ifc": 2,  # (6, four neighbours)
    "SmallHouse_BB_IFC4.ifczip": 3,  # (4, one without volume)
    "Triangle_AC24_IFC4.ifczip": 1,
    "Triangle_BB_IFC4.ifczip": 1,
    "Triangle_R19_IFC2X3.ifczip": 1,
}


@pytest.mark.parametrize("name", sorted(ROOMS))
def test_real_files(name):
    path = REAL / name
    if not path.is_file():
        pytest.skip("IFC test files not available")
    model, ctx, ok = run_file(path, position="INSIDE")
    assert ok, messages(ctx, "ERROR")
    if ROOMS[name] is not None:
        assert len(model.getSpaces()) == ROOMS[name]
    else:
        assert len(model.getSpaces()) >= 14
    assert all(s.volume() > 0.5 for s in model.getSpaces())
    assert all(len(s.vertices()) <= 4 for s in model.getSubSurfaces())
    assert not forward_errors(model)


@pytest.mark.parametrize("name", ["2Storey_R19_IFC2X3.ifc", "Triangle_AC24_IFC4.ifczip"])
def test_real_files_mid(name):
    path = REAL / name
    if not path.is_file():
        pytest.skip("IFC test files not available")
    model, ctx, ok = run_file(path)
    assert ok, messages(ctx, "ERROR")
    assert len(model.getSpaces()) == ROOMS[name]
    assert any(f"confirms {ROOMS[name]} of {ROOMS[name]}" in t for t in messages(ctx, "INFO"))
    assert not forward_errors(model)


# --- plane clustering, box stand-ins, exterior elements ------------------------------------------


def _candidate(normal, offset, weight=1.0, extent=1.0, tier=1):
    n = np.asarray(normal, dtype=float)
    n /= np.linalg.norm(n)
    p = n * offset
    return cells.Candidate(n, p, weight, p - extent / 2, p + extent / 2, tier)


def _turned(degrees):
    a = np.radians(degrees)
    return (np.cos(a), np.sin(a), 0.0)


def test_planes_turn_small_faces_parallel():
    """A small face 1.5 degrees off joins the direction of a large wall; a long one would move too far."""
    big = _candidate((1, 0, 0), 2.0, weight=20.0, extent=10.0)
    small = _candidate(_turned(1.5), 5.0, extent=1.0)
    long = _candidate(_turned(1.5), 8.0, extent=20.0)
    planes = cells.Planes([big, small, long], 0.03)
    assert len(planes) == 3
    assert np.allclose(planes.normals[:2], (1, 0, 0))
    assert planes.normals[2] @ (1, 0, 0) < cells.PARALLEL
    # the small face keeps its centre on the turned plane
    assert planes.offsets[1] == pytest.approx(small.point @ (1, 0, 0))


def test_planes_average_offsets_without_chaining():
    # one cluster: placed at the weighted mean
    planes = cells.Planes([_candidate((1, 0, 0), 0.0, 3.0), _candidate((1, 0, 0), 0.02, 1.0)], 0.03)
    assert len(planes) == 1 and planes.offsets[0] == pytest.approx(0.005)
    # 0 - 0.025 - 0.05: two planes, not one chain
    chain = [_candidate((1, 0, 0), x, w) for x, w in ((0.0, 3.0), (0.025, 1.0), (0.05, 2.0))]
    assert sorted(cells.Planes(chain, 0.03).offsets) == pytest.approx([0.00625, 0.05])
    # a mid plane wins over a heavier element face; opposite normals are the same plane
    mixed = [_candidate((-1, 0, 0), 0.0, 9.0, tier=2), _candidate((1, 0, 0), 0.01, 1.0, tier=1)]
    planes = cells.Planes(mixed, 0.03)
    assert len(planes) == 1 and planes.tiers[0] == 1 and abs(planes.offsets[0]) == pytest.approx(0.01)
    assert planes.near(np.zeros(3), np.zeros(3), 0.0).tolist() == [True]


def _sphere(radius=0.5, rings=12, segments=16, centre=(0, 0, 0)):
    verts = [(0, 0, radius)]
    for i in range(1, rings):
        t = np.pi * i / rings
        verts += [
            (radius * np.sin(t) * np.cos(p), radius * np.sin(t) * np.sin(p), radius * np.cos(t))
            for p in np.linspace(0, 2 * np.pi, segments, endpoint=False)
        ]
    verts.append((0, 0, -radius))
    tris = [(0, 1 + (j + 1) % segments, 1 + j) for j in range(segments)]
    for i in range(rings - 2):
        a, b = 1 + i * segments, 1 + (i + 1) * segments
        for j in range(segments):
            k = (j + 1) % segments
            tris += [(a + j, a + k, b + k), (a + j, b + k, b + j)]
    last = len(verts) - 1
    tris += [
        (last, 1 + (rings - 2) * segments + j, 1 + (rings - 2) * segments + (j + 1) % segments) for j in range(segments)
    ]
    return np.array(verts, dtype=float) + centre, np.array(tris)


def _detailed_box(x0, y0, z0, x1, y1, z1, angle=0.0, cuts=6):
    """A box with many vertices (each face subdivided), turned about z."""
    v, t = _box(x0, y0, z0, x1, y1, z1)
    pts = v[t]
    for _ in range(cuts // 2):  # split every triangle into four
        a, b, c = pts[:, 0], pts[:, 1], pts[:, 2]
        ab, bc, ca = (a + b) / 2, (b + c) / 2, (c + a) / 2
        pts = np.concatenate([np.stack(x, axis=1) for x in ((a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca))])
    s, co = np.sin(angle), np.cos(angle)
    pts = pts @ np.array(((co, s, 0), (-s, co, 0), (0, 0, 1)))
    return pts.reshape(-1, 3), np.arange(len(pts) * 3).reshape(-1, 3)


def test_oriented_box():
    verts, tris = _detailed_box(0, 0, 0, 2.0, 0.3, 1.0, angle=np.radians(30))
    box, box_tris, volume = core.oriented_box(verts, tris)
    assert volume == pytest.approx(0.6, rel=1e-6)
    assert core.mesh_volume(box, box_tris) == pytest.approx(0.6, rel=1e-6)
    assert core.mesh_volume(verts, tris) == pytest.approx(0.6, rel=1e-6)
    faces = cells.element_faces(box, box_tris)
    assert len(faces) == 6 and np.allclose(faces[0].normal @ faces[0].centre - faces[0].offset, 0)
    # outward winding: the face normals point away from the centre
    assert all(f.normal @ (f.centre - box.mean(axis=0)) > 0 for f in faces)
    _v, _t, flat = core.oriented_box(np.array([(0, 0, 0), (1, 0, 0), (0, 1, 0)], float), np.array([(0, 1, 2)]))
    assert flat == pytest.approx(1.0 * 1.0 * core.MIN_BOX)


def test_box_stand_in():
    verts, tris = _detailed_box(0, 0, 0, 0.4, 0.4, 2.5, angle=0.3)
    assert len(verts) > core.DETAIL_VERTS
    boxed = core.box_stand_in(core.Element(1, "column", verts, tris))
    assert boxed is not None and len(boxed.verts) == 8 and boxed.key == 1
    assert core.box_stand_in(core.Element(2, "wall", verts, tris)) is None  # walls keep their shape
    sphere = _sphere()
    assert core.box_stand_in(core.Element(3, "proxy", *sphere)) is None  # fills only half its box
    sealed = core.box_stand_in(core.Element(4, "wall", *sphere, planes=False))
    assert sealed is not None and not sealed.planes
    small = _box(0, 0, 0, 1, 1, 1)
    assert core.box_stand_in(core.Element(5, "proxy", *small)) is None
    elements, count = core.simplify_elements([core.Element(1, "column", verts, tris), core.Element(5, "proxy", *small)])
    assert count == 1 and len(elements[0].verts) == 8 and elements[1].verts is small[0]


def test_exterior_exposure():
    boxes = [
        ("slab", (-0.2, -0.2, -0.2, 7.2, 3.2, 0)),
        ("slab", (-0.2, -0.2, 2.5, 7.2, 3.2, 2.7)),
        ("wall", (-0.2, -0.2, 0, 7.2, 0, 2.5)),
        ("wall", (-0.2, 3, 0, 7.2, 3.2, 2.5)),
        ("wall", (-0.2, 0, 0, 0, 3, 2.5)),
        ("wall", (7, 0, 0, 7.2, 3, 2.5)),
        ("wall", (2.93, 0, 0, 3.07, 3, 2.5)),
    ]
    elements = [core.Element(k, kind, *_box(*box)) for k, (kind, box) in enumerate(boxes)]
    elements.append(core.Element(10, "column", *_detailed_box(1.0, 1.0, 0.0, 1.3, 1.3, 2.5)))
    result = core.reconstruct(elements, core.Options(leak_gap=0.0, verify=False))
    assert result.stats["flood"] == 2 and result.stats["boxed"] == 1
    assert core.exterior_keys(result) == {0, 1, 2, 3, 4, 5}
    assert result.exposure[6] == 0 and result.exposure[10] == 0
    plain = core.reconstruct(elements, core.Options(leak_gap=0.0, verify=False, simplify=False))
    assert plain.stats["boxed"] == 0


def test_exterior_report(tmp_path):
    factory = ElementsOnly().build()
    model, ctx, ok = run(factory, tmp_path)
    assert ok
    assert any(t.startswith("Exterior elements:") and "4 wall" in t for t in messages(ctx, "INFO"))
    assert not any("IsExternal" in t for t in messages(ctx))
    # the inner wall claims to be external
    inner = factory.walls["inner"]
    for rel in inner.IsDefinedBy:
        for prop in getattr(rel.RelatingPropertyDefinition, "HasProperties", ()) or ():
            if prop.Name == "IsExternal":
                prop.NominalValue.wrappedValue = True
    model, ctx, ok = run(factory, tmp_path)
    assert any("IsExternal = True do not touch" in t and "inner" in t for t in messages(ctx))


# --- separate buildings get a grid each -----------------------------------------------------------


def _house(dx, key0):
    """Two rooms with a divider (the geometry of `test_wall_without_planes`) shifted by `dx` metres."""
    boxes = [
        ("slab", (-0.2, -0.2, -0.2, 7.2, 3.2, 0)),
        ("slab", (-0.2, -0.2, 2.5, 7.2, 3.2, 2.7)),
        ("wall", (-0.2, -0.2, 0, 7.2, 0, 2.5)),
        ("wall", (-0.2, 3, 0, 7.2, 3.2, 2.5)),
        ("wall", (-0.2, 0, 0, 0, 3, 2.5)),
        ("wall", (7, 0, 0, 7.2, 3, 2.5)),
        ("wall", (2.93, 0, 0, 3.07, 3, 2.5)),
    ]
    return [
        core.Element(key0 + k, kind, *_box(x0 + dx, y0, z0, x1 + dx, y1, z1))
        for k, (kind, (x0, y0, z0, x1, y1, z1)) in enumerate(boxes)
    ]


def test_split_groups():
    near = _house(0, 0) + _house(3, 100)  # overlapping: one group
    assert [len(g) for g in core.split_groups(near, 2.0)] == [14]
    far = _house(0, 0) + _house(60, 100) + _house(130, 200)
    groups = core.split_groups(far, 2.0)
    assert [len(g) for g in groups] == [7, 7, 7]
    assert core.split_groups([], 2.0) == [] and len(core.split_groups(far[:1], 2.0)) == 1


def test_buildings_far_apart_are_merged():
    elements = _house(0, 0) + _house(60, 100)
    options = core.Options(leak_gap=0.0)
    split = core.reconstruct(elements, options)
    whole = core.reconstruct(elements, core.Options(leak_gap=0.0, split=False))
    assert split.stats["groups"] == 2 and "groups" not in whole.stats
    assert split.stats["flood"] == whole.stats["flood"] == 4
    assert sorted(r.label for r in split.rooms) == [1, 2, 3, 4]
    assert sorted(round(r.volume, 1) for r in split.rooms) == sorted(round(r.volume, 1) for r in whole.rooms)
    assert len(split.surfaces) == len(whole.surfaces)
    assert split.stats["verified"] == whole.stats["verified"] == 4
    # labels and partners are consistent across the merged groups
    labels = {r.label for r in split.rooms}
    for i, s in enumerate(split.surfaces):
        assert s.room in labels and (not s.other or s.other in labels)
        if s.partner is not None:
            back = split.surfaces[s.partner]
            assert back.partner == i and back.room == s.other and s.room == back.other
    assert sum(s.partner is not None for s in split.surfaces) == 4  # one shared divider per house, both sides
    assert {k for k, v in split.exposure.items() if v > 0.15} == {*range(6), *range(100, 106)}
    assert {r.region.centre[0] < 30 for r in split.rooms} == {True, False}
    assert core.summarize(split)["pairs"] == 2
