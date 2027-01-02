"""The Space Boundaries IFC script: processing on plain data, synthetic files and the public test files.

Real files: `ZONAL_IFC_TESTFILES` (default `reference/IfcRelSpaceBoundary_TestFiles/IfcRelSpaceBoundary2ndLevel`,
skipped if absent) and optionally `ZONAL_SAMPLE_IFC` (a file or a folder of larger models).
"""

import functools
import os
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

openstudio = pytest.importorskip("openstudio")
pytest.importorskip("ifcopenshell")

from ifc_factory import EXT, HEIGHT, WINDOW, IfcFactory
from zonal.core import scripts_core as sc
from zonal.user_scripts.ifc import boundaries as B
from zonal.user_scripts.ifc import boundary_core as C
from zonal.user_scripts.ifc import source

SCHEMAS = ["IFC2X3", "IFC4", "IFC4X3"]
MODES = ["INSIDE", "MID", "CORE", "OUTSIDE", "DEFAULT"]  # DEFAULT: outside, mid, slabs at the top
NAME = "Space Boundaries"


def at(mode, **options):
    """Options with the exterior and interior surfaces at the position `mode`."""
    if mode == "DEFAULT":
        return C.Options("OUTSIDE", "MID", slabs="TOP", **options)
    return C.Options(mode, mode, **options)


def convert(factory_or_file, mode="INSIDE", **options):
    data = source.IfcData(getattr(factory_or_file, "file", factory_or_file))
    return B.convert(data, at(mode, **options))


def build(conversion):
    model, ctx = openstudio.model.Model(), sc.ScriptContext()
    report = source.build_faces(model, B.to_faces(conversion), ctx)
    return model, report


def of_space(conversion, name):
    return [s for s in conversion.surfaces if s.space.name == name]


def one(surfaces, **wanted):
    found = [s for s in surfaces if all(getattr(s, k) == v for k, v in wanted.items())]
    assert len(found) == 1, (wanted, [(s.name, s.type, s.condition) for s in surfaces])
    return found[0]


def check_consistency(conversion):
    """Invariants every result must satisfy."""
    by_name = {s.name: s for s in conversion.surfaces}
    assert len(by_name) == len({n.lower() for n in by_name}) == len(conversion.surfaces)
    paired_children = {}
    for s in conversion.surfaces:
        polygon = C.loop(s.polygon)
        assert np.isfinite(polygon).all() and len(polygon) >= 3 and C.area(polygon) > 0, s.name
        normal = C.unit_normal(polygon)
        if s.parent:
            assert len(polygon) <= 4, s.name
            parent = by_name[s.parent]
            assert not parent.parent and parent.space is s.space
            outline = C.loop(parent.polygon)
            frame = C.Frame(C.unit_normal(outline), outline[0])
            assert np.abs((polygon - frame.o) @ frame.n).max() < 1e-3, s.name
            assert normal @ frame.n > 0.999, s.name
            q, p = frame.to2d(outline), frame.to2d(polygon)
            assert (C.inside2d(p, q) | (C.border_distance(p, q) < 1e-3)).all(), s.name
            assert C.area(polygon) < 0.999 * C.area(outline), s.name
            if s.other:
                other = by_name[s.other]
                assert other.other == s.name and other.parent == parent.other, s.name
            if parent.condition == "Surface":
                paired_children[parent.name] = paired_children.get(parent.name, 0) + 1
                assert s.other, s.name
        else:
            assert s.condition in ("Outdoors", "Ground", "Surface", "Adiabatic"), s.name
            assert bool(s.other) == (s.condition == "Surface"), s.name
            if s.type == "Floor":
                assert normal[2] < 0, s.name
            if s.type == "RoofCeiling":
                assert normal[2] > 0, s.name
            if s.other:
                other = by_name[s.other]
                assert other.other == s.name and other is not s
                assert normal @ C.unit_normal(other.polygon) < -0.99, (s.name, other.name)
            assert not s.air_wall or s.condition == "Surface"
    for name, count in paired_children.items():
        assert paired_children.get(by_name[name].other, 0) == count, name


def check_translation(conversion):
    """The model builds without warnings and every surface reaches the IDF, except strips EnergyPlus cannot use."""
    model, report = build(conversion)
    assert [w for w in report.warnings if "less than 1 cm wide" not in w] == []
    strips = {w.split(": less than 1 cm")[0] for w in report.warnings if w.endswith("skipped")}
    base = sum(not s.parent and s.name not in strips for s in conversion.surfaces)
    subs = sum(bool(s.parent) for s in conversion.surfaces)
    assert (len(model.getSurfaces()), len(model.getSubSurfaces())) == (base, subs)
    translator = openstudio.energyplus.ForwardTranslator()
    idf = translator.translateModel(model)
    assert len(idf.getObjectsByType(openstudio.IddObjectType("BuildingSurface:Detailed"))) == base
    windows = idf.getObjectsByType(openstudio.IddObjectType("FenestrationSurface:Detailed"))
    assert len(windows) == subs
    return model


# --- synthetic building ---------------------------------------------------------------------


@pytest.fixture(scope="module", params=SCHEMAS)
def factory(request):
    return IfcFactory(request.param).build()


# x0, x1, y0, y1, z0, z1 of rooms A and B for each position (walls 0.315 / 0.1, slabs 0.2)
BOXES = {
    "INSIDE": ((0, 4, 0, 3, 0, 2.7), (4.1, 7.1, 0, 3, 0, 2.7)),
    "MID": ((-0.1575, 4.05, -0.1575, 3.1575, -0.1, 2.8), (4.05, 7.2575, -0.1575, 3.1575, -0.1, 2.8)),
    # core: plaster 0.015 + half of the 0.2 concrete from the inside
    "CORE": ((-0.115, 4.05, -0.115, 3.115, -0.1, 2.8), (4.05, 7.215, -0.115, 3.115, -0.1, 2.8)),
    "OUTSIDE": ((-0.315, 4.1, -0.315, 3.315, -0.2, 2.9), (4.0, 7.415, -0.315, 3.315, -0.2, 2.9)),
    "DEFAULT": ((-0.315, 4.05, -0.315, 3.315, -0.2, 2.9), (4.05, 7.415, -0.315, 3.315, -0.2, 2.9)),
}


@pytest.mark.parametrize("mode", MODES)
def test_box_rooms_closed_at_every_position(factory, mode):
    conversion = convert(factory, mode)
    check_consistency(conversion)
    check_translation(conversion)
    for name, (x0, x1, y0, y1, z0, z1) in zip(("A Room A", "B Room B"), BOXES[mode]):
        surfaces = of_space(conversion, name)
        points = np.array([p for s in surfaces if not s.parent for p in s.polygon])
        np.testing.assert_allclose(points.min(axis=0), (x0, y0, z0), atol=1e-6)
        np.testing.assert_allclose(points.max(axis=0), (x1, y1, z1), atol=1e-6)
        dx, dy, dz = x1 - x0, y1 - y0, z1 - z0
        assert C.shell_volume(surfaces) == pytest.approx(dx * dy * dz, rel=1e-6)
        assert sum(C.area(s.polygon) for s in surfaces if not s.parent) == pytest.approx(
            2 * (dx * dy + dx * dz + dy * dz), rel=1e-6
        )
    inner = [s for s in conversion.surfaces if s.condition == "Surface"]
    assert len(inner) == 2
    if mode in ("MID", "CORE", "DEFAULT"):  # the two sides meet in the middle of the wall
        a, b = (np.round(np.array(s.polygon), 6) for s in inner)
        assert sorted(map(tuple, a)) == sorted(map(tuple, b))


def test_synthetic_surfaces_and_extras(factory):
    conversion = convert(factory)
    a = of_space(conversion, "A Room A")
    assert sorted(s.type for s in a) == ["Door", "FixedWindow", "Floor", "RoofCeiling", *["Wall"] * 4]
    floor = one(a, type="Floor")
    assert floor.condition == "Ground" and one(a, type="RoofCeiling").condition == "Outdoors"
    window, door = one(a, type="FixedWindow"), one(a, type="Door")
    assert C.area(window.polygon) == pytest.approx(WINDOW[2] * WINDOW[3])
    assert door.other and door.name.startswith("A Room A Door")
    assert min(p[2] for p in door.polygon) == pytest.approx(0.01)  # inset from the floor
    faces = {f.name: f.extras for f in B.to_faces(conversion)}
    assert faces[window.name]["constructionName"] == "Window U=1.10"
    assert faces[window.name]["surfaceName"] == window.parent
    south = faces[window.parent]
    assert south["constructionName"] == "Ext Wall Reversed"  # listed inside -> outside
    assert south["spaceName"] == south["thermalZoneName"] == "A Room A"
    assert south["buildingStoryName"] == "Ground"
    assert "thermalZoneName" not in B.to_faces(conversion, thermal_zones=False)[0].extras
    model = check_translation(conversion)
    assert len(model.getThermalZones()) == 2 and len(model.getBuildingStorys()) == 1
    assert sum(s.adjacentSubSurface().is_initialized() for s in model.getSubSurfaces()) == 2


def test_file_not_modified(factory):
    before = factory.file.to_string()
    convert(factory, "DEFAULT")
    assert factory.file.to_string() == before


class Variant(IfcFactory):
    """The factory with its boundaries edited after they are made."""

    def __init__(self, schema, edit, links=True):
        super().__init__(schema)
        self.edit, self.links = edit, links

    def add_boundaries(self, links=True):
        super().add_boundaries(self.links)
        self.edit(self)

    def find(self, key, element):
        return [
            b for b in self.boundaries if b.RelatingSpace == self.spaces[key] and b.RelatedBuildingElement == element
        ]

    def drop(self, boundaries):
        for b in boundaries:
            self.boundaries.remove(b)
            self.file.remove(b)

    def south(self, x0, x1, z0=0.0, z1=HEIGHT):
        """A loop on the south side of room A."""
        return [(x0, 0, z0), (x1, 0, z0), (x1, 0, z1), (x0, 0, z1)]


@pytest.mark.parametrize("schema", SCHEMAS)
def test_over_split_boundaries_are_merged(schema):
    def edit(f):
        f.drop(f.find("A", f.walls["south"]) + f.find("A", f.window))
        x, sill, w, h = WINDOW
        f.boundary("A", f.walls["south"], f.south(0, 1.5))
        f.boundary("A", f.walls["south"], f.south(1.5, 4))
        f.boundary("A", f.window, f.south(x, 1.5, sill, sill + h))
        f.boundary("A", f.window, f.south(1.5, x + w, sill, sill + h))

    factory = Variant(schema, edit, links=False).build()
    merged = convert(factory)
    split = convert(factory, merge=False)
    check_consistency(merged)
    check_consistency(split)
    south = [s for s in of_space(merged, "A Room A") if s.boundary.element.name == "south"]
    window = one(of_space(merged, "A Room A"), type="FixedWindow")
    assert len(south) == 1 and C.area(south[0].polygon) == pytest.approx(4 * HEIGHT)
    assert C.area(window.polygon) == pytest.approx(1.2)
    assert len(split.surfaces) == len(merged.surfaces) + 2
    check_translation(merged)
    check_translation(split)


@pytest.mark.parametrize("schema", SCHEMAS)
def test_virtual_boundaries_become_air_walls(schema):
    def edit(f):
        h = HEIGHT
        f.drop(f.find("A", f.walls["inner"]) + f.find("B", f.walls["inner"]))
        f.drop(f.find("A", f.door) + f.find("B", f.door))
        f.boundary("A", None, [(4, 0, 0), (4, 3, 0), (4, 3, h), (4, 0, h)], "INTERNAL", "VIRTUAL")
        f.boundary("B", None, [(4.1, 3, 0), (4.1, 0, 0), (4.1, 0, h), (4.1, 3, h)], "INTERNAL", "VIRTUAL")
        f.boundary("A", None, [(4, 0, 0), (4, 0.05, 0), (4, 0.05, h), (4, 0, h)], "INTERNAL", "VIRTUAL")

    conversion = convert(Variant(schema, edit).build())
    check_consistency(conversion)
    air = [s for s in conversion.surfaces if s.air_wall]
    assert len(air) == 2 and all(s.condition == "Surface" and s.name.endswith(str(s.boundary.id)) for s in air)
    assert conversion.log.count("thin internal virtual") == 1
    faces = {f.name: f.extras for f in B.to_faces(conversion)}
    assert faces[air[0].name]["constructionName"] == B.AIR_WALL and faces[air[0].name]["airWall"] is True
    model = check_translation(conversion)
    assert len(model.getConstructionAirBoundarys()) == 1


@pytest.mark.parametrize("schema", SCHEMAS)
def test_unmatched_internal_with_a_space_behind_is_adiabatic(schema):
    def edit(f):
        f.drop(f.find("B", f.walls["inner"]) + f.find("B", f.door))  # A keeps its door on the inner wall

    conversion = convert(Variant(schema, edit).build())
    check_consistency(conversion)
    inner = one([s for s in of_space(conversion, "A Room A") if s.boundary.element.name == "inner"], parent="")
    assert inner.condition == "Adiabatic"
    assert conversion.log.count("another space is behind it: adiabatic") == 1
    assert conversion.log.count("assumed EXTERNAL") == 0
    assert conversion.log.count("window / door of an adiabatic surface removed") == 1
    assert not [s for s in of_space(conversion, "A Room A") if s.type == "Door"]
    check_translation(conversion)


@pytest.mark.parametrize("schema", SCHEMAS)
def test_unmatched_internal_with_nothing_behind_becomes_external(schema):
    def edit(f):
        for b in f.find("A", f.walls["west"]):
            b.InternalOrExternalBoundary = "INTERNAL"

    conversion = convert(Variant(schema, edit).build())
    check_consistency(conversion)
    west = one([s for s in of_space(conversion, "A Room A") if s.boundary.element.name == "west"])
    assert west.condition == "Outdoors"
    assert conversion.log.count("nothing behind it: assumed EXTERNAL") == 1
    check_translation(conversion)


@pytest.mark.parametrize("schema", SCHEMAS)
def test_orphan_window(schema):
    def unfill(f):
        for rel in f.file.by_type("IfcRelFillsElement"):
            if rel.RelatedBuildingElement == f.window:
                f.file.remove(rel)

    found = convert(Variant(schema, unfill, links=False).build())
    check_consistency(found)
    assert found.log.count("host of a hosted boundary found by geometry") == 1
    assert one(of_space(found, "A Room A"), type="FixedWindow").parent

    def alone(f):
        unfill(f)
        f.drop(f.find("A", f.walls["south"]))

    fake = convert(Variant(schema, alone, links=False).build())
    check_consistency(fake)
    assert fake.log.count("no host found") == 1
    window = one(of_space(fake, "A Room A"), type="FixedWindow")
    host = one(fake.surfaces, name=window.parent)
    assert "Host" in host.name and host.type == "Wall"
    check_translation(fake)


@pytest.mark.parametrize("schema", SCHEMAS)
def test_invalid_hosted_boundary_removed(schema):
    """A window boundary on a wall that is not its host (Revit), with the host in the space."""

    def edit(f):
        f.boundary("A", f.window, [(0, 3, 1), (0, 2, 1), (0, 2, 2), (0, 3, 2)])

    conversion = convert(Variant(schema, edit).build())
    check_consistency(conversion)
    assert conversion.log.count("invalid hosted boundary") == 1
    assert len([s for s in conversion.surfaces if s.type == "FixedWindow"]) == 1


@pytest.mark.parametrize("schema", SCHEMAS)
def test_curtain_wall_gets_a_full_window(schema):
    def edit(f):
        curtain = f.root("IfcCurtainWall", "glass", ObjectPlacement=f.walls["north"].ObjectPlacement)
        f.pset(curtain, "Pset_CurtainWallCommon", {"ThermalTransmittance": 1.4})
        [b] = f.find("A", f.walls["north"])
        b.RelatedBuildingElement = curtain

    conversion = convert(Variant(schema, edit).build())
    check_consistency(conversion)
    glass = [s for s in conversion.surfaces if s.boundary.element and s.boundary.element.kind == "curtain"]
    wall, window = one(glass, parent=""), one(glass, type="FixedWindow")
    assert wall.type == "Wall" and window.parent == wall.name
    assert C.area(window.polygon) == pytest.approx((4 - 0.02) * (HEIGHT - 0.02))
    assert B.construction_name(conversion, window) == "Window U=1.40"
    check_translation(conversion)


@pytest.mark.parametrize("schema", SCHEMAS)
@pytest.mark.parametrize("mode", ["INSIDE", "MID"])
def test_unfilled_openings(schema, mode):
    """An empty opening between rooms is an air wall cut out of the wall, one to the outside a window."""

    def edit(f):
        opening = f.root("IfcOpeningElement", "hole", ObjectPlacement=f.walls["inner"].ObjectPlacement)
        f.root("IfcRelVoidsElement", RelatingBuildingElement=f.walls["inner"], RelatedOpeningElement=opening)
        loops = {
            "A": [(4, 2.1, 1), (4, 2.8, 1), (4, 2.8, 2), (4, 2.1, 2)],
            "B": [(4.1, 2.8, 1), (4.1, 2.1, 1), (4.1, 2.1, 2), (4.1, 2.8, 2)],
        }
        for key, loop in loops.items():
            f.boundary(key, opening, loop, "INTERNAL")
        outside = f.root("IfcOpeningElement", "gap", ObjectPlacement=f.walls["north"].ObjectPlacement)
        f.root("IfcRelVoidsElement", RelatingBuildingElement=f.walls["north"], RelatedOpeningElement=outside)
        f.boundary("A", outside, [(2, 3, 1), (1, 3, 1), (1, 3, 2), (2, 3, 2)])

    conversion = convert(Variant(schema, edit).build(), mode)
    check_consistency(conversion)
    air = [s for s in conversion.surfaces if s.air_wall]
    assert len(air) == 2 and sum(C.area(s.polygon) for s in air) == pytest.approx(1.4)
    walls = [s for s in of_space(conversion, "A Room A") if not s.parent and s.boundary.element.name == "inner"]
    full = (3 * HEIGHT) if mode == "INSIDE" else (3 + 2 * 0.1575) * 2.9
    assert sum(C.area(s.polygon) for s in walls) + 0.7 == pytest.approx(full)
    assert len([s for s in conversion.surfaces if s.type == "FixedWindow"]) == 2
    expected = 32.4 if mode == "INSIDE" else 40.4488
    assert C.shell_volume(of_space(conversion, "A Room A")) == pytest.approx(expected)
    check_translation(conversion)


def test_ground_from_site_geometry():
    def edit(f):
        terrain = f.representation([f.box(-5, -5, 1.99, 12, 8, 2.0)])
        f.site.Representation = f.e("IfcProductDefinitionShape", Representations=[terrain])

    factory = Variant("IFC4", edit).build()
    conversion = convert(factory)
    walls = [s for s in conversion.surfaces if s.type == "Wall" and s.condition != "Surface"]
    # the south wall carries a window: surfaces with openings are never put in the ground
    assert sorted(s.condition for s in walls) == [*["Ground"] * 5, "Outdoors"]
    assert {s.condition for s in conversion.surfaces if s.type == "Floor"} == {"Ground"}
    assert {s.condition for s in conversion.surfaces if s.type == "RoofCeiling"} == {"Outdoors"}
    assert not [s for s in convert(factory, earth=False).surfaces if s.condition == "Ground"]


@pytest.mark.parametrize("schema", SCHEMAS)
def test_curved_wall(schema):
    """A surface of linear extrusion gives one wall per profile segment, closing a curved room."""
    angles = np.linspace(0, np.pi, 13)
    arc = [(2 + 2 * np.cos(a), 2 * np.sin(a)) for a in angles]  # from (4, 0) over (2, 2) to (0, 0)

    def edit(f):
        f.drop(f.find("A", f.walls["south"]) + f.find("A", f.walls["north"]) + f.find("A", f.walls["west"]))
        f.drop(f.find("A", f.walls["inner"]) + f.find("A", f.window) + f.find("A", f.door))
        f.drop(f.find("A", f.slabs["floor"]) + f.find("A", f.slabs["roof"]))
        space = f.spaces["A"]
        profile = f.e("IfcArbitraryClosedProfileDef", ProfileType="AREA", OuterCurve=f.polyline(arc))
        solid = f.e(
            "IfcExtrudedAreaSolid",
            SweptArea=profile,
            Position=f.axis3(),
            ExtrudedDirection=f.direction(0, 0, 1),
            Depth=HEIGHT * f.k,
        )
        space.Representation.Representations = [f.representation([solid])]
        f.boundary("A", f.walls["south"], f.south(0, 4))
        f.boundary("A", f.slabs["floor"], [(x, y, 0) for x, y in arc[::-1]])
        f.boundary("A", f.slabs["roof"], [(x, y, HEIGHT) for x, y in arc])
        curved = f.boundary("A", f.walls["north"], f.south(0, 4))
        swept = f.e("IfcArbitraryOpenProfileDef", ProfileType="CURVE", Curve=f.polyline(arc, closed=False))
        curved.ConnectionGeometry.SurfaceOnRelatingElement = f.e(
            "IfcSurfaceOfLinearExtrusion",
            SweptCurve=swept,
            Position=f.axis3(),
            ExtrudedDirection=f.direction(0, 0, 1),
            Depth=HEIGHT * f.k,
        )

    conversion = convert(Variant(schema, edit).build())
    check_consistency(conversion)
    room = of_space(conversion, "A Room A")
    assert len(room) == 3 + 12
    area = C.area([(x, y, 0) for x, y in arc])
    assert C.shell_volume(room) == pytest.approx(area * HEIGHT, rel=1e-4)
    assert len({s.name for s in room}) == len(room)
    bigger = convert(Variant(schema, edit).build(), "MID")
    check_consistency(bigger)
    assert C.shell_volume(of_space(bigger, "A Room A")) > area * 2.9
    check_translation(bigger)


@pytest.mark.parametrize("schema", SCHEMAS)
def test_first_level_fallback_shading_and_missing_geometry(schema):
    def edit(f):
        for b in f.find("A", f.walls["west"]):
            b.ConnectionGeometry = None
        shade = f.boundary("A", f.walls["north"], f.south(0, 4))
        shade.Name = "Shade 1"

    factory = Variant(schema, edit).build()
    conversion = convert(factory)
    assert conversion.log.count("without ConnectionGeometry") == 1
    assert conversion.log.count("shading boundary") == 1
    assert len(conversion.surfaces) == len(convert(IfcFactory(schema).build()).surfaces) - 1
    if schema == "IFC2X3":  # no sub classes there: Name / Description tell the level
        for b in factory.file.by_type("IfcRelSpaceBoundary"):
            b.Name, b.Description = "1stLevel", None
        first = convert(factory)
        assert first.log.count("1st level boundaries are used") == 2 and first.surfaces


@pytest.mark.parametrize(
    ("name", "description", "level"),
    [
        ("2ndLevel", None, 2),
        ("2NDLEVEL.009", None, 2),
        ("2nd Level", None, 2),
        (None, "2a", 2),
        (None, "2B", 2),
        ("1stLevel", None, 1),
    ],
)
def test_level_detection(name, description, level):
    f = IfcFactory("IFC2X3").build()
    b = f.boundaries[0]
    b.Name, b.Description = name, description
    assert B.level_of(b) == level


def run_script(args):
    script = sc.get("IFC", NAME)
    model, ctx = openstudio.model.Model(), sc.ScriptContext()
    return script.execute(model, args, ctx), model, ctx


def test_script(tmp_path):
    script = sc.get("IFC", NAME)
    assert script.creates_geometry and not script.reads_scene
    keys = [a.key for a in script.arguments(None)]
    assert keys == ["exterior", "interior", "slabs", "merge", "earth", "zones", "make_materials", "make_constructions"]
    path = IfcFactory("IFC4").build().write(tmp_path / "a.ifc")
    ok, model, ctx = run_script({"ifc_path": path})
    assert ok, [m.text for m in ctx.messages]
    assert len(model.getSpaces()) == 2 and len(model.getSurfaces()) == 12
    top = max(v.z() for s in model.getSurfaces() for v in s.vertices())
    assert top == pytest.approx(2.9)  # by default at the outside face of the roof
    ok, model, _ctx = run_script(
        {"ifc_path": path, "exterior": "INSIDE", "interior": "INSIDE", "slabs": "INSIDE", "zones": False}
    )
    assert ok and not model.getThermalZones()
    assert max(v.z() for s in model.getSurfaces() for v in s.vertices()) == pytest.approx(2.7)
    empty = IfcFactory("IFC4").build(boundaries=False).write(tmp_path / "b.ifc")
    ok, model, ctx = run_script({"ifc_path": empty})
    assert not ok and not model.getSpaces()
    assert any(m.level == "ERROR" and "'Spaces' script" in m.text for m in ctx.messages)
    xml = tmp_path / "c.ifcxml"
    xml.write_text("<ifcXML/>")
    ok, _model, ctx = run_script({"ifc_path": str(xml)})
    assert not ok and "could not read" in ctx.messages[-1].text


# --- regressions -------------------------------------------------------------------------------


@pytest.mark.parametrize("schema", SCHEMAS)
def test_filling_wall_stays_a_wall(schema):
    """An element filling an opening that is no window or door is not exported as a door."""

    def edit(f):
        south = f.walls["south"]
        opening = f.root("IfcOpeningElement", "niche", ObjectPlacement=south.ObjectPlacement)
        f.root("IfcRelVoidsElement", RelatingBuildingElement=south, RelatedOpeningElement=opening)
        infill = f.wall("infill", (3.7, 0.0), (-1, 0, 0), 0.4, 0.0, EXT)
        f.usage(infill, "Int Wall")
        f.root("IfcRelFillsElement", RelatingOpeningElement=opening, RelatedBuildingElement=infill)
        f.boundary("A", infill, f.south(3.3, 3.7, 0.2, 2.2))

    conversion = convert(Variant(schema, edit, links=False).build())
    check_consistency(conversion)
    infill = one([s for s in conversion.surfaces if s.boundary.element and s.boundary.element.name == "infill"])
    assert infill.type == "Wall" and not infill.parent and infill.condition == "Outdoors"
    assert B.construction_name(conversion, infill) == "Int Wall"
    south = [s for s in conversion.surfaces if s.boundary.element and s.boundary.element.name == "south"]
    walls = [s for s in south if not s.parent and s.space.name == "A Room A"]
    assert sum(C.area(s.polygon) for s in walls) == pytest.approx(4 * HEIGHT - 0.8)  # the window stays part of its wall
    assert C.shell_volume(of_space(conversion, "A Room A")) == pytest.approx(32.4)
    check_translation(conversion)


@pytest.mark.parametrize("virtual", [False, True])
def test_inner_boundary_of_the_file_is_no_door(virtual):
    made = []

    def edit(f):
        element = None if virtual else f.root("IfcColumn", "col", ObjectPlacement=f.walls["south"].ObjectPlacement)
        [south] = f.find("A", f.walls["south"])
        physical = "VIRTUAL" if virtual else "PHYSICAL"
        made.append(f.boundary("A", element, f.south(3, 3.4), physical=physical, parent=south))

    conversion = convert(Variant("IFC4", edit).build())
    check_consistency(conversion)
    inner = one([s for s in conversion.surfaces if s.boundary.id == made[0].id()])
    assert inner.type == "Wall" and not inner.parent and inner.boundary.virtual == virtual
    assert len([s for s in of_space(conversion, "A Room A") if s.type == "Door"]) == 1
    assert C.shell_volume(of_space(conversion, "A Room A")) == pytest.approx(32.4)
    check_translation(conversion)


def parts_wall(f, pieces):
    """Replace the layer set of the north wall by IfcBuildingElementPart children: (material, thickness, body)."""
    wall = f.walls["north"]
    for rel in list(f.file.by_type("IfcRelAssociatesMaterial")):
        if wall in rel.RelatedObjects:
            f.file.remove(rel)
    parts = []
    for i, (material, thickness, body) in enumerate(pieces):
        kw = {"ObjectPlacement": wall.ObjectPlacement}
        if body:
            shape = f.representation([f.box(*body)])
            kw["Representation"] = f.e("IfcProductDefinitionShape", Representations=[shape])
        part = f.root("IfcBuildingElementPart", f"part{i}", **kw)
        f.layer_set(f"P{i}", [(material, thickness)])
        f.usage(part, f"P{i}")
        parts.append(part)
    f.aggregate(wall, parts)


@pytest.mark.parametrize("schema", SCHEMAS)
@pytest.mark.parametrize("bodies", [False, True])
def test_wall_of_building_element_parts_sums_its_layers(schema, bodies, tmp_path):
    # with bodies the outer layer is listed first: the position along the wall's local Y orders them
    inner = ("Concrete", 0.2, (0, 0, 0, 7.1, 0.2, HEIGHT) if bodies else None)
    outer = ("Insulation", 0.1, (0, 0.2, 0, 7.1, 0.3, HEIGHT) if bodies else None)
    pieces = [outer, inner] if bodies else [inner, outer]
    factory = Variant(schema, lambda f: parts_wall(f, pieces)).build()
    conversion = convert(factory, "OUTSIDE")
    materials = conversion.reader.materials
    wall = factory.walls["north"]
    assert [x.name for x in materials.assembly(wall).layers] == ["Concrete", "Insulation"]
    assert materials.thickness(wall) == pytest.approx(0.3)
    north = [s for s in conversion.surfaces if s.boundary.element and s.boundary.element.name == "north"]
    assert north and all(max(p[1] for p in s.polygon) == pytest.approx(3.3) for s in north)
    name = materials.construction_names[wall.id()]
    assert {B.construction_name(conversion, s) for s in north} == {f"{name} Reversed"}
    # the Constructions script builds constructions of the same names and layers
    path = factory.write(tmp_path / "parts.ifc")
    model, ctx = openstudio.model.Model(), sc.ScriptContext()
    assert sc.get("IFC", "Constructions").execute(model, {"ifc_path": path}, ctx)
    layers = {c.nameString(): [x.nameString() for x in c.layers()] for c in model.getConstructions()}
    assert layers[name] == layers[f"{name} Reversed"][::-1]
    assert layers[name][0].startswith("Concrete") and layers[name][1].startswith("Insulation")


def test_side_by_side_parts_are_not_added_up():
    pieces = [("Concrete", 0.2, (0, 0, 0, 3.5, 0.2, HEIGHT)), ("Insulation", 0.1, (3.5, 0, 0, 7.1, 0.1, HEIGHT))]
    factory = Variant("IFC4", lambda f: parts_wall(f, pieces)).build()
    materials = convert(factory).reader.materials
    assert [x.name for x in materials.assembly(factory.walls["north"]).layers] == ["Concrete"]
    assert materials.thickness(factory.walls["north"]) == pytest.approx(0.2)


def plain_room(key, x0, y0, z0, x1, y1, z1):
    """A box `Space` without boundaries."""
    space = C.Space(key, f"room {key}")
    box_boundaries(space, x0, y0, z0, x1, y1, z1, dict.fromkeys(SIDES))
    return space


@pytest.mark.parametrize("merge", [True, False])
def test_pieces_facing_different_rooms_are_not_merged(merge):
    wall = C.Element(10, "wall", thickness=0.1)
    a = plain_room(1, 1, 0, 0, 4, 6, 3)
    b, c = plain_room(2, 4.1, 0, 0, 7, 2.97, 3), plain_room(3, 4.1, 3.03, 0, 7, 6, 3)

    def side(number, space, x, y0, y1, sign):
        loop = C.loop([(x, y0, 0), (x, y1, 0), (x, y1, 3), (x, y0, 3)])
        return C.Boundary(number, space, loop if sign > 0 else loop[::-1], element=wall, external="INTERNAL")

    boundaries = [
        side(1, a, 4, 0, 3, 1),
        side(2, a, 4, 3, 6, 1),
        side(3, b, 4.1, 0, 2.97, -1),  # 1 % smaller than the piece it faces
        side(4, c, 4.1, 3.03, 6, -1),
    ]
    surfaces = C.process(boundaries, options=C.Options(merge=merge, earth=False))
    assert sorted((s.boundary.id, s.condition) for s in surfaces) == [(i, "Surface") for i in (1, 2, 3, 4)]


@pytest.mark.parametrize("order", [("INTERNAL", "EXTERNAL"), ("EXTERNAL", "INTERNAL")])
def test_repeated_boundary_keeps_the_external_one(order):
    room = plain_room(1, 1, 0, -3, 4, 6, 0)
    loop = C.loop([(4, 0, -3), (4, 6, -3), (4, 6, 0), (4, 0, 0)])
    wall = C.Element(10, "wall", thickness=0.3)
    boundaries = [C.Boundary(i, room, loop.copy(), element=wall, external=e) for i, e in enumerate(order, 1)]
    [surface] = C.process(boundaries, ground=C.Ground(level=0.0))
    assert surface.condition == "Ground" and surface.boundary.id == order.index("EXTERNAL") + 1


@pytest.mark.parametrize(("mode", "height"), [("DEFAULT", 3.0), ("MID", 3.009)])
def test_slab_pair_meets_when_the_space_solids_overlap(mode, height):
    low, up = plain_room(1, 0, 0, 0, 4, 6, 3.018), plain_room(2, 0, 0, 3.0, 4, 6, 6)
    slab = C.Element(20, "slab", thickness=0.33)
    flat = C.loop([(0, 0, 0), (4, 0, 0), (4, 6, 0), (0, 6, 0)])
    boundaries = [
        C.Boundary(1, low, flat + (0, 0, 3.018), element=slab, external="INTERNAL"),
        C.Boundary(2, up, flat[::-1] + (0, 0, 3.0), element=slab, external="INTERNAL"),
    ]
    surfaces = C.process(boundaries, options=at(mode, earth=False))
    assert [s.condition for s in surfaces] == ["Surface", "Surface"]
    assert [p[2] for s in surfaces for p in s.polygon] == pytest.approx([height] * 8)


# --- processing on plain data ------------------------------------------------------------------


SIDES = ("floor", "roof", "south", "north", "west", "east")


def box_boundaries(space, x0, y0, z0, x1, y1, z1, elements, partners=()):
    """The six boundaries of a box room; `elements`: side -> Element, `partners`: internal sides."""
    corners = {
        "floor": [(x0, y0, z0), (x0, y1, z0), (x1, y1, z0), (x1, y0, z0)],
        "roof": [(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)],
        "south": [(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)],
        "north": [(x1, y1, z0), (x0, y1, z0), (x0, y1, z1), (x1, y1, z1)],
        "west": [(x0, y1, z0), (x0, y0, z0), (x0, y0, z1), (x0, y1, z1)],
        "east": [(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)],
    }
    space.faces = [C.loop(c) for c in corners.values()]
    return [
        C.Boundary(
            100 * space.key + i,
            space,
            C.loop(loop),
            element=elements[side],
            external="INTERNAL" if side in partners else "EXTERNAL",
        )
        for i, (side, loop) in enumerate(corners.items())
    ]


@pytest.mark.parametrize(("mode", "level"), [("INSIDE", None), ("MID", 2.65), ("CORE", 2.65), ("DEFAULT", 2.8)])
def test_stacked_rooms_meet_in_the_slab(mode, level):
    wall = C.Element(1, "wall", thickness=0.3)
    slab = C.Element(2, "slab", thickness=0.3)
    sides = dict.fromkeys(("south", "north", "west", "east"), wall)
    low, high = C.Space(1, "low"), C.Space(2, "high")
    boundaries = box_boundaries(low, 0, 0, 0, 4, 3, 2.5, {**sides, "floor": slab, "roof": slab}, ("roof",))
    boundaries += box_boundaries(high, 0, 0, 2.8, 4, 3, 5.3, {**sides, "floor": slab, "roof": slab}, ("floor",))
    surfaces = C.process(boundaries, options=at(mode, earth=False))
    pair = [s for s in surfaces if s.condition == "Surface"]
    assert sorted(s.type for s in pair) == ["Floor", "RoofCeiling"]
    heights = {s.space.name: {round(p[2], 6) for p in s.polygon} for s in pair}
    assert heights == ({"low": {2.5}, "high": {2.8}} if level is None else {"low": {level}, "high": {level}})
    for space in (low, high):
        mine = [s for s in surfaces if s.space is space]
        points = np.array([p for s in mine for p in s.polygon])
        assert C.shell_volume(mine) == pytest.approx(np.prod(np.ptp(points, axis=0)))


def suspended_ceiling(between=False):
    """Two stacked rooms: a suspended ceiling (covering) closes the lower one 0.4 m below the slab of the upper one.

    `between`: a thin third room fills the void.
    """
    wall = C.Element(1, "wall", thickness=0.3)
    slab = C.Element(2, "slab", thickness=0.25)
    covering = C.Element(3, "other", thickness=0.02)
    sides = dict.fromkeys(("south", "north", "west", "east"), wall)
    low, high = C.Space(1, "low"), C.Space(2, "high")
    boundaries = box_boundaries(low, 0, 0, 0, 4, 3, 2.6, {**sides, "floor": slab, "roof": covering}, ("roof",))
    # a little smaller than the covering: the upper room's walls are thicker
    boundaries += box_boundaries(high, 0.05, 0, 3.0, 4, 3, 5.6, {**sides, "floor": slab, "roof": slab}, ("floor",))
    if between:
        middle = plain_room(3, 0, 0, 2.7, 4, 3, 2.9)
        floor = C.loop([(0, 0, 2.7), (0, 3, 2.7), (4, 3, 2.7), (4, 0, 2.7)])
        boundaries.append(C.Boundary(399, middle, floor, element=wall))  # the room only needs to be known by its solid
    return boundaries, covering, slab


@pytest.mark.parametrize("mode", ["INSIDE", "MID", "DEFAULT"])
def test_suspended_ceiling_pairs_with_the_slab_above(mode):
    boundaries, covering, slab = suspended_ceiling()
    log = C.Log()
    surfaces = C.process(boundaries, options=at(mode, earth=False), log=log)
    pair = sorted((s for s in surfaces if s.condition == "Surface"), key=lambda s: s.type)
    assert [(s.type, s.space.name, s.boundary.element) for s in pair] == [
        ("Floor", "high", slab),
        ("RoofCeiling", "low", covering),
    ]
    assert pair[0].other == pair[1].name and pair[1].other == pair[0].name
    assert all(s.boundary.void for s in pair)
    assert log.count("paired across a void") == 1
    assert log.count("assumed EXTERNAL") == log.count("adiabatic") == 0


def test_space_in_the_void_prevents_the_pairing():
    boundaries, _covering, _slab = suspended_ceiling(between=True)
    log = C.Log()
    surfaces = C.process(boundaries, options=C.Options(earth=False), log=log)
    by = {(s.space.name, s.type): s.condition for s in surfaces if s.space.name != "room 3"}
    assert by[("low", "RoofCeiling")] == "Adiabatic" and by[("high", "Floor")] == "Adiabatic"
    assert log.count("paired across a void") == 0
    assert log.count("another space is behind it: adiabatic") == 2


def test_void_pair_takes_the_thicker_construction():
    boundaries, covering, slab = suspended_ceiling()
    surfaces = C.process(boundaries, options=C.Options(earth=False))
    materials = SimpleNamespace(
        os_construction_name=lambda entity, normal: f"{entity} {'up' if normal[2] > 0 else 'down'}"
    )
    reader = SimpleNamespace(entities={covering.key: "Covering", slab.key: "Slab"}, materials=materials)
    conversion = SimpleNamespace(reader=reader)
    names = {s.space.name: B.construction_name(conversion, s) for s in surfaces if s.boundary.void}
    assert names == {"low": "Slab up", "high": "Slab down"}


def test_overlapping_and_repeated_boundaries():
    """A boundary listed twice is dropped, one lying inside a larger one is cut out of it."""
    wall, other = C.Element(1, "wall", thickness=0.3), C.Element(2, "wall", thickness=0.3)
    room = C.Space(1, "room")
    boundaries = box_boundaries(room, 0, 0, 0, 4, 3, 2.5, dict.fromkeys(SIDES, wall))
    south = boundaries[2]
    boundaries.append(C.Boundary(900, room, south.outer.copy(), element=wall))
    boundaries.append(C.Boundary(901, room, C.loop([(1, 0, 0), (2, 0, 0), (2, 0, 2.5), (1, 0, 2.5)]), element=other))
    log = C.Log()
    surfaces = C.process(boundaries, options=C.Options(earth=False), log=log)
    assert log.count("listed twice") == 1 and log.count("cut out of the larger one") == 1
    walls = [s for s in surfaces if s.boundary.id in (south.id, 901)]
    assert sum(C.area(s.polygon) for s in walls) == pytest.approx(4 * 2.5)
    assert C.shell_volume(surfaces) == pytest.approx(30)


def test_core_distance():
    def element(*layers, direction=(0, 1, 0)):
        return C.Element(
            1,
            "wall",
            thickness=sum(x.thickness for x in layers),
            layers=layers,
            direction=np.array(direction, dtype=float),
        )

    out, back = np.array([0.0, 1.0, 0.0]), np.array([0.0, -1.0, 0.0])
    plain = (C.LayerInfo(0.02, "Plaster"), C.LayerInfo(0.2, "Mineral wool"), C.LayerInfo(0.15, "Brick"))
    assert C.core_distance(element(*plain), out) == pytest.approx(0.22 + 0.075)  # thickest non insulating
    assert C.core_distance(element(*plain), back) == pytest.approx(0.075)
    category = (C.LayerInfo(0.1, "a", "LoadBearing"), C.LayerInfo(0.3, "b", "Finish"))
    assert C.core_distance(element(*category), out) == pytest.approx(0.05)
    priority = (C.LayerInfo(0.1, "a", priority=10), C.LayerInfo(0.05, "b", priority=90))
    assert C.core_distance(element(*priority), out) == pytest.approx(0.125)
    assert C.core_distance(element(*plain, direction=(1, 0, 0)), out) == pytest.approx(0.185)
    assert C.core_distance(C.Element(2, "wall", thickness=0.4), out) == pytest.approx(0.2)


def square(x0, y0, x1, y1):
    return C.loop([(x0, y0, 0), (x1, y0, 0), (x1, y1, 0), (x0, y1, 0)])


def test_polygon_splitting():
    up = np.array([0.0, 0.0, 1.0])
    for hole in (square(1, 1, 2, 2), square(1, 0, 2, 2), square(0, 0, 4, 1)):
        pieces = C.split_polygon(square(0, 0, 4, 3), [hole], up)
        assert sum(map(C.area, pieces)) == pytest.approx(12 - C.area(hole))
        assert all(C.unit_normal(p) @ up > 0.99 for p in pieces)
    two = C.split_polygon(square(0, 0, 6, 3), [square(1, 1, 2, 2), square(3, 1, 4, 2)], up)
    assert sum(map(C.area, two)) == pytest.approx(16)
    circle = C.loop([(np.cos(a), np.sin(a), 0) for a in np.linspace(0, 2 * np.pi, 25)[:-1]])
    [rectangle] = C.convex_parts(circle, up)
    assert len(rectangle) == 4 and C.area(rectangle) == pytest.approx(C.area(circle))
    ell = C.loop([(0, 0, 0), (3, 0, 0), (3, 1, 0), (1, 1, 0), (1, 3, 0), (0, 3, 0)])
    parts = C.convex_parts(ell, up)
    assert all(len(p) <= 4 for p in parts) and sum(map(C.area, parts)) == pytest.approx(5)


# --- real files ----------------------------------------------------------------------------

_ROOT = Path(__file__).resolve().parents[1]
_FOLDER = Path(
    os.environ.get("ZONAL_IFC_TESTFILES")
    or _ROOT / "reference" / "IfcRelSpaceBoundary_TestFiles" / "IfcRelSpaceBoundary2ndLevel"
)


def real_files():
    found = sorted(p for p in _FOLDER.glob("*") if p.suffix.lower() in (".ifc", ".ifczip", ".ifcxml"))
    extra = os.environ.get("ZONAL_SAMPLE_IFC")
    if extra:
        extra = Path(extra)
        found += sorted(extra.glob("*.ifc")) if extra.is_dir() else [extra]
    return found or [pytest.param(None, marks=pytest.mark.skip(reason="no IFC test files"))]


@functools.cache
def load(path):
    return source.IfcData(*source.open_file(str(path)))


@functools.cache
def converted(path, mode="INSIDE", merge=True):
    return B.convert(load(path), at(mode, merge=merge))


@pytest.mark.parametrize("path", real_files(), ids=lambda p: getattr(p, "name", "none"))
def test_real_file(path):
    if path.suffix.lower() == ".ifcxml":
        with pytest.raises(source.IfcSourceError, match="could not read"):
            load(path)
        return
    conversion = converted(path)
    if not load(path).by_type("IfcRelSpaceBoundary"):
        assert not conversion.surfaces
        ok, _model, ctx = run_script({"ifc_path": str(path)})
        assert not ok and "'Spaces' script" in ctx.messages[-1].text
        return
    check_consistency(conversion)
    check_translation(conversion)
    used = {s.boundary.id for s in conversion.surfaces}
    assert len(used) > 0.7 * conversion.boundaries
    for s in conversion.surfaces:
        assert C.area(s.polygon) < 2000 and np.abs(s.polygon).max() < 1000, s.name
    # shells against the space solids, for the spaces whose boundaries are (nearly) complete in the file
    incomplete = set()
    for (_level, text), items in conversion.log.entries.items():
        if "open shell" in text:
            incomplete |= set(items)
    ratios, floors = [], []
    for space in conversion.reader.spaces.values():
        mine = [s for s in conversion.surfaces if s.space is space]
        if not mine or not space.faces or space.key in incomplete:
            continue
        solid = [C.OutSurface("", space, "", f, None) for f in space.faces]
        ratios.append(C.shell_volume(mine) / C.shell_volume(solid))
        true = sum(C.area(f) for f in space.faces if C.unit_normal(f)[2] < -0.7)
        floor = sum(C.area(s.polygon) for s in mine if not s.parent and C.unit_normal(s.polygon)[2] < -0.7)
        floors.append(floor / true)
    if ratios:
        ratios, floors = np.array(ratios), np.array(floors)
        assert ratios.min() > 0.85 and ratios.max() < 1.15, ratios
        assert (np.abs(ratios - 1) < 0.05).mean() >= 0.8, ratios
        assert (np.abs(floors - 1) < 0.12).all(), floors


@pytest.mark.parametrize("mode", MODES[1:])
@pytest.mark.parametrize("path", real_files(), ids=lambda p: getattr(p, "name", "none"))
def test_real_file_positions(path, mode):
    if path.suffix.lower() == ".ifcxml" or not load(path).by_type("IfcRelSpaceBoundary"):
        pytest.skip("nothing to position")
    if len(load(path).by_type("IfcRelSpaceBoundary")) > 600 and mode != "DEFAULT":
        pytest.skip("large file: only the default position")
    conversion = converted(path, mode)
    check_consistency(conversion)
    check_translation(conversion)
    inside = converted(path)
    for space in conversion.reader.spaces.values():
        mine = [s for s in conversion.surfaces if s.space.key == space.key]
        before = [s for s in inside.surfaces if s.space.key == space.key]
        if not mine:
            continue
        volume = C.shell_volume(before)
        # moving surfaces outwards never shrinks a room much and never blows it up
        assert 0.9 * volume < C.shell_volume(mine) < 3 * volume + 5, space.name


def named(fragment):
    found = [p for p in _FOLDER.glob("*") if fragment in p.name and p.suffix.lower() != ".ifcxml"]
    return sorted(found) or [pytest.param(None, marks=pytest.mark.skip(reason=f"no {fragment} test file"))]


@pytest.mark.parametrize("path", named("OverSplitted"))
def test_over_splitted_file(path):
    merged, split = converted(path), converted(path, merge=False)
    assert len(merged.surfaces) < len(split.surfaces)
    assert merged.log.count("coplanar boundaries merged") >= 2


@pytest.mark.parametrize("path", named("ExternalEarth"))
def test_external_earth_file(path):
    surfaces = converted(path).surfaces
    ground = [s for s in surfaces if s.condition == "Ground"]
    assert ground and {"Wall", "Floor"} <= {s.type for s in ground}
    assert all(max(p[2] for p in s.polygon) <= 0.5 for s in ground)
    assert any(s.condition == "Outdoors" and s.type == "Wall" for s in surfaces)


@pytest.mark.parametrize("path", named("MN95"))
def test_shifted_site_file(path):
    points = np.array([p for s in converted(path).surfaces for p in s.polygon])
    assert np.abs(points).max() < 100


def test_script_makes_materials_and_constructions_first(tmp_path):
    path = IfcFactory("IFC4").build().write(tmp_path / "a.ifc")
    ok, _model, ctx = run_script({"ifc_path": path})
    assert ok and ctx.extra_templates == []  # off by default
    ok, _model, ctx = run_script({"ifc_path": path, "make_materials": True, "make_constructions": True})
    assert ok, [m.text for m in ctx.messages]
    assert [n for n, _m in ctx.extra_templates] == ["Materials", "Constructions"]
    assert len(ctx.extra_templates[1][1].getConstructionAirBoundarys()) == 1  # at least the air wall
