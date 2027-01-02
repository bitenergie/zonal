"""Broken, incomplete and unusual IFC files: each script goes on and says what it left out."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np
import pytest

openstudio = pytest.importorskip("openstudio")
pytest.importorskip("ifcopenshell")

from ifc_factory import EXT, IfcFactory
from test_ifc_shading_report import ShadingFactory
from test_ifc_site_openings import mid_wall_model, spaces_model
from zonal.core import scripts_core as sc
from zonal.user_scripts.ifc import boundaries as B
from zonal.user_scripts.ifc import boundary_core as C
from zonal.user_scripts.ifc import centre_lines as L
from zonal.user_scripts.ifc import constructions, openings, shading, source, storeys_zones_site
from zonal.user_scripts.ifc.layers import Assembly, Layer


@pytest.fixture(scope="module", autouse=True)
def discovered():
    sc.discover()


def run(name, factory, tmp_path, model=None, **args):
    """(model, context, all messages as one text)"""
    model, ctx = model or openstudio.model.Model(), sc.ScriptContext()
    path = factory.write(tmp_path / "a.ifc")
    sc.get("IFC", name).execute(model, {"ifc_path": path, **args}, ctx)
    return model, ctx, "\n".join(m.text for m in ctx.messages)


def without_body(element):
    element.Representation = None


# --- shading


def test_shading_of_an_assembly_and_of_nothing(tmp_path):
    f = ShadingFactory("IFC4").build(boundaries=False).surround()
    louvre = f.root("IfcShadingDevice", "Louvre", ObjectPlacement=f.local(parent=f.storey_place))
    blades = [
        f.slab_shape("IfcBuildingElementProxy", f"Blade {i}", (1, -1, i), (1.0, 0.2), f.storey_place) for i in (1, 2)
    ]
    empty = f.root("IfcBuildingElementProxy", "Bracket")
    f.aggregate(louvre, [*blades, empty])
    f.root("IfcShadingDevice", "Ghost", ObjectPlacement=f.local(parent=f.storey_place))
    model, _ctx, text = run("Shading", f, tmp_path, named=False, faces="ALL", min_area=0.1)
    names = [s.nameString() for s in model.getShadingSurfaces()]
    assert sum(n.startswith("Louvre") for n in names) == 4  # top and bottom of both blades
    assert "1 item(s) without usable geometry: Ghost" in text


def test_shade_boundaries_that_cannot_be_used(tmp_path):
    f = ShadingFactory("IFC4").build(boundaries=False).surround()
    good, broken = f.shade_boundary(), f.shade_boundary()
    good.RelatedBuildingElement = f.overhang
    broken.ConnectionGeometry = None
    model, _ctx, text = run("Shading", f, tmp_path)
    assert [s.nameString() for s in model.getShadingSurfaces()] == ["Overhang 1"]  # once: as the boundary
    assert model.getShadingSurfaces()[0].grossArea() == pytest.approx(1.0) and f"boundary #{broken.id()}" in text
    _model, ctx, text = run("Shading", f, tmp_path, min_area=5.0)
    assert "1 item(s) smaller than the minimum area skipped" in text and not ctx.applicable


def test_site_shading_warns_about_the_north_axis(tmp_path):
    f = ShadingFactory("IFC4").build(boundaries=False).surround()
    f.file.by_type("IfcGeometricRepresentationContext")[0].TrueNorth.DirectionRatios = (1.0, 0.0)
    _model, _ctx, text = run("Shading", f, tmp_path, group="Site")
    assert "Site shading ignores the building's north axis" in text


def test_shading_surface_openstudio_refuses(tmp_path, monkeypatch):
    f = ShadingFactory("IFC4").build(boundaries=False).surround()
    line = [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (2.0, 0.0, 0.0)]
    monkeypatch.setattr(shading, "pick_faces", lambda *_args: [line])
    model, _ctx, text = run("Shading", f, tmp_path)
    assert "Overhang 1: " in text and not model.getShadingSurfaces()


# --- windows and doors


def test_openings_without_geometry_and_on_the_ground(tmp_path):
    f = IfcFactory("IFC4").build(boundaries=False)
    without_body(f.window)
    without_body(f.window.FillsVoids[0].RelatingOpeningElement)
    model = spaces_model(source.IfcData(f.file))
    for s in model.getSurfaces():
        if s.surfaceType() == "Wall":
            s.setOutsideBoundaryCondition("Ground")
    model, _ctx, text = run("Windows and Doors", f, tmp_path, model)
    assert "1 element(s) no usable geometry: Window" in text
    assert "placed on a surface in ground contact" in text and model.getSubSurfaces()


def test_opening_far_from_every_surface(tmp_path):
    f = IfcFactory("IFC4").build(boundaries=False)
    # local x of the south wall runs towards -x: this window is 20 m east of the house
    f.filling("IfcWindow", "Lost", f.walls["south"], -20.0, 0.9, 1.0, 1.0, 0.0, EXT)
    _model, _ctx, text = run("Windows and Doors", f, tmp_path, mid_wall_model())
    assert "1 element(s) no parallel surface at the opening: Lost" in text


def test_openings_openstudio_refuses(tmp_path, monkeypatch):
    f = IfcFactory("IFC4").build(boundaries=False)
    monkeypatch.setattr(openings._Placer, "add", lambda *_args: None)
    model, _ctx, text = run("Windows and Doors", f, tmp_path, mid_wall_model())
    assert "element(s) rejected by OpenStudio" in text and not model.getSubSurfaces()


def test_sub_surface_that_is_not_attached_is_removed(monkeypatch):
    model = mid_wall_model()
    placer = openings._Placer(model, 0.05)
    base, sub = MagicMock(), MagicMock()
    sub.setSurface.return_value = False
    monkeypatch.setattr(openstudio.model, "SubSurface", lambda *_args: sub)
    base.transform = openstudio.Transformation()
    assert placer.add([(0, 0, 0), (1, 0, 0), (1, 0, 1)], base, "W") is None
    sub.remove.assert_called_once()
    monkeypatch.undo()
    base.transform = openstudio.Transformation()
    assert placer.add([(0, 0, 0), (1, 0, 0), (2, 0, 0)], base, "Line") is None  # no plane: the bindings raise


def test_unfilled_openings_that_are_no_doors():
    """Recesses, niches and openings in other elements stay out."""
    f = IfcFactory("IFC4").build(boundaries=False)
    wall = f.walls["north"]

    def opening(name, host, depth=EXT, **kw):
        place = f.local((1.0, 0.0, 0.5), parent=host.ObjectPlacement)
        made = f.product("IfcOpeningElement", name, place, [f.representation([f.box(0, 0, 0, 1.0, depth, 1.0)])], **kw)
        f.root("IfcRelVoidsElement", RelatingBuildingElement=host, RelatedOpeningElement=made)
        return made

    opening("Through", wall)
    opening("Recess", wall, PredefinedType="RECESS")
    opening("Niche", wall, depth=0.1)
    without_body(opening("Ghost", wall))
    column = f.product(
        "IfcColumn", "Column", f.local(parent=f.storey_place), [f.representation([f.box(0, 0, 0, 1, 1, 3)])]
    )
    opening("In a column", column)
    reader = openings._Reader(source.IfcData(f.file))
    assert [o.Name for o in reader.unfilled()] == ["Through"]
    assert reader.host_of(f.slabs["roof"]) is None


def test_opening_helpers_with_nothing_to_go_by():
    verts, none = np.zeros((3, 3)), np.zeros((0, 3), dtype=int)
    assert openings._list(None) == [] and openings._list("a") == ["a"]
    assert openings.normal_directions(verts, np.array([[0, 1, 2]])) == []
    assert openings.through_axes(verts, none) == []
    assert openings.convex_hull([(0, 0), (1, 1)]) == [(0, 0), (1, 1)]
    empty = openings._Placer(openstudio.model.Model(), 0.05)
    assert empty.candidates(SimpleNamespace(verts=verts)) == []


def test_loose_outline_without_a_surface_lies_in_the_middle():
    corners = np.array([(x, y, z) for x in (0, 1) for y in (0.0, 0.3) for z in (1, 3)], dtype=float)
    opening = SimpleNamespace(verts=corners, axes=[np.array((0.0, 1.0, 0.0))], faces=[])
    outline = openings.loose_outline(opening, None)
    assert len(outline) == 4 and all(p[1] == pytest.approx(0.15) for p in outline)
    assert openings.G.polygon_area(outline) == pytest.approx(2.0)


# --- wall centre lines


def lines(factory, tmp_path, **args):
    ctx = sc.ScriptContext()
    path = factory.write(tmp_path / "a.ifc")
    ok = L.IfcWallCentreLines().execute(openstudio.model.Model(), {"ifc_path": path, **args}, ctx)
    return ok, ctx, "\n".join(m.text for m in ctx.messages)


def test_walls_without_axis_body_or_thickness(tmp_path):
    f = IfcFactory("IFC4").build(boundaries=False)
    f.root("IfcWall", "Ghost", ObjectPlacement=f.local(parent=f.storey_place))
    axis = f.representation([f.polyline([(0, 0), (2, 0)], closed=False)], "Axis", "Curve2D")
    thin = f.product("IfcWall", "Thin", f.local((1.0, 1.0, 0), parent=f.storey_place), [axis])
    f.contain(f.storey, [thin])
    ok, _ctx, text = lines(f, tmp_path)
    assert ok
    assert "1 walls, skipped, neither an axis nor a body: Ghost" in text
    assert "1 walls, without a thickness: only the axis is drawn: Thin" in text


def test_wall_without_a_storey_is_drawn_at_its_base(tmp_path):
    f = IfcFactory("IFC4").build(boundaries=False)
    rep = f.representation([f.box(0, 0, 0, 5, 0.2, 2)])
    f.product("IfcWall", "Garden", f.local((0, 20, 1.5)), [rep])
    ok, ctx, _text = lines(f, tmp_path)
    assert ok and len(ctx.line_sets) == 2
    garden = ctx.line_sets[-1]
    assert {round(p[2], 3) for p in garden["points"]} == {1.5}


def test_wall_made_of_walls_is_drawn_once(tmp_path):
    f = IfcFactory("IFC4").build(boundaries=False)
    _ok, before, _text = lines(f, tmp_path)
    whole = f.root("IfcWall", "Whole", ObjectPlacement=f.local(parent=f.storey_place))
    f.contain(f.storey, [whole])
    f.aggregate(whole, [f.walls["south"]])
    _ok, after, text = lines(f, tmp_path)
    assert "5 walls on 1 plans" in text and len(after.line_sets[0]["edges"]) == len(before.line_sets[0]["edges"])


def test_axis_from_mapped_items_and_sets(tmp_path):
    f = IfcFactory("IFC4").build(boundaries=False)
    wall = f.walls["north"]
    axis = next(r for r in wall.Representation.Representations if r.RepresentationIdentifier == "Axis")
    line, expected = axis.Items[0], L.axis_line(source.IfcData(f.file), wall)
    axis.Items = [f.e("IfcGeometricCurveSet", Elements=[line, f.point(0, 0)])]
    assert np.allclose(L.axis_line(source.IfcData(f.file), wall), expected)
    source_map = f.e(
        "IfcRepresentationMap",
        MappingOrigin=f.axis3(),
        MappedRepresentation=f.representation([line], "Axis", "Curve2D"),
    )
    target = f.e("IfcCartesianTransformationOperator3D", LocalOrigin=f.point(1, 0, 0))
    axis.Items = [f.e("IfcMappedItem", MappingSource=source_map, MappingTarget=target)]
    assert np.allclose(L.axis_line(source.IfcData(f.file), wall), expected + (1, 0))  # the wall runs along x
    axis.Items = [f.box(0, 0, 0, 1, 1, 1)]  # no curve at all
    assert L.axis_line(source.IfcData(f.file), wall) is None


def test_space_boundaries_tell_whether_a_wall_is_exterior():
    data = MagicMock()
    data.prop.return_value = None

    def wall(*kinds):
        made = MagicMock(ProvidesBoundaries=[SimpleNamespace(InternalOrExternalBoundary=k) for k in kinds])
        made.is_a.return_value = False
        return made

    assert L.is_exterior(data, wall("EXTERNAL", "INTERNAL"), (0, 5, 0)) == (True, False)
    assert L.is_exterior(data, wall("EXTERNAL_EARTH"), (5, 0, 0)) == (False, True)  # rooms on both sides
    assert L.is_exterior(data, wall("INTERNAL"), (0, 5, 0)) == (False, False)
    assert L.is_exterior(data, wall(), (0, 0, 0)) == (None, False)


def test_centre_line_helpers_with_nothing_to_go_by():
    none, flat = np.zeros((0, 3)), np.zeros((4, 3))
    assert L._lateral_range(np.array([(0, 0), (1, 0)]), none) is None
    assert L._fallback_line(np.eye(4), none) is None and L._fallback_line(np.eye(4), flat) is None
    upright = np.array([(0, 0, 1, 0), (0, 1, 0, 0), (1, 0, 0, 0), (0, 0, 0, 1)], dtype=float)
    assert L._fallback_line(upright, np.eye(3)) is None  # the element's x axis points up
    assert not L.covered(np.zeros((0, 3, 2)), np.zeros(2))
    air = Assembly("layers", "Cavity", [Layer(0, "Air", 0.1, ventilated=True)])
    assert L.core_position(air, 0.0, 0.4) == pytest.approx(0.2)


# --- space boundaries


def test_boundaries_that_cannot_be_read_are_listed():
    f = IfcFactory("IFC4").build()
    point, unreadable, other = f.boundaries[0], f.boundaries[1], f.boundaries[2]
    point.ConnectionGeometry = f.e("IfcConnectionPointGeometry", PointOnRelatingElement=f.point(0, 0, 0))
    surface = unreadable.ConnectionGeometry.SurfaceOnRelatingElement
    surface.OuterBoundary = f.polyline([(0, 0), (1, 0)], closed=False)
    other.RelatingSpace = None
    conversion = B.convert(source.IfcData(f.file), C.Options("INSIDE", "INSIDE"))
    text = str(vars(conversion.log))
    assert "connection geometry is not a surface" in text
    assert "something else than a space" in text
    assert conversion.surfaces


def test_first_level_boundaries_give_way_to_second_level():
    f = IfcFactory("IFC4").build()
    first = f.root(
        "IfcRelSpaceBoundary1stLevel",
        "1stLevel",
        RelatingSpace=f.spaces["A"],
        RelatedBuildingElement=f.walls["south"],
        ConnectionGeometry=f.boundaries[0].ConnectionGeometry,
        PhysicalOrVirtualBoundary="PHYSICAL",
        InternalOrExternalBoundary="EXTERNAL",
    )
    log = C.Log()
    found = B.select_boundaries(source.IfcData(f.file), log)
    assert first.id() not in {b.id() for b in found} and "1st level boundary ignored" in str(vars(log))


def test_plates_and_assemblies():
    f = IfcFactory("IFC4").build(boundaries=False)
    curtain, plate, loose = f.root("IfcCurtainWall", "Front"), f.root("IfcPlate", "Pane"), f.root("IfcPlate", "Loose")
    f.aggregate(curtain, [plate])
    data = source.IfcData(f.file)
    assert B.element_kind(data, plate) == "curtain" and B.element_kind(data, loose) == "other"

    whole, piece = f.root("IfcWall", "Whole"), f.root("IfcBuildingElementPart", "Layer")
    f.aggregate(whole, [f.walls["south"]])
    f.aggregate(f.walls["south"], [piece])
    hosts = {h.Name for h in B.host_elements(source.IfcData(f.file), f.window)}
    assert hosts == {"south", "Whole", "Layer"}


def test_element_with_broken_materials_still_gives_geometry():
    f = IfcFactory("IFC4").build()
    log, materials = C.Log(), MagicMock()
    materials.thickness.side_effect = RuntimeError("boom")
    reader = B.Reader(source.IfcData(f.file), log, materials)
    made = reader.element(f.walls["south"])
    assert made.kind == "wall" and not made.thickness
    assert "cannot be read (RuntimeError)" in str(vars(log)) and "without a known thickness" in str(vars(log))
    without_body(f.spaces["A"])
    assert reader.space(f.spaces["A"]).faces == []


# --- constructions


def test_constructions_openstudio_rejects_or_renames():
    f = IfcFactory("IFC4").build(boundaries=False)
    model = openstudio.model.Model()
    openstudio.model.Construction(model).setName("Taken")
    b = constructions.ConstructionBuilder(model, source.IfcData(f.file))
    layer = openstudio.model.MasslessOpaqueMaterial(model)
    renamed = b.construction("Taken", [layer])
    assert renamed.nameString() != "Taken" and b.construction("Taken", []) is renamed
    b.osm = MagicMock()
    b.osm.Construction.return_value.setLayers.return_value = False
    assert b.construction("Bad", [layer]) is None
    b.osm.Construction.return_value.remove.assert_called_once()
    text = str(vars(b.notes))
    assert "Constructions OpenStudio rejected" in text and "the name was taken" in text


def test_file_without_materials(tmp_path):
    f = IfcFactory("IFC4").build(boundaries=False)
    for rel in list(f.file.by_type("IfcRelAssociatesMaterial")):
        f.file.remove(rel)
    _model, _ctx, text = run("Constructions", f, tmp_path)
    assert "No element has a material" in text


# --- storeys, zones and site


def test_storeys_zones_and_site_with_gaps(tmp_path):
    f = IfcFactory("IFC4").build(boundaries=False)
    context = f.file.by_type("IfcGeometricRepresentationContext")[0]
    context.TrueNorth = None
    _model, _ctx, text = run("Storeys, Zones and Site", f, tmp_path)
    assert "The model has no spaces" in text and "does not give TrueNorth" in text

    outer, inner = f.root("IfcZone", "All"), f.root("IfcZone", "Inner")
    f.root("IfcRelAssignsToGroup", RelatedObjects=[inner, f.spaces["A"]], RelatingGroup=outer)
    f.root("IfcRelAssignsToGroup", RelatedObjects=[f.spaces["B"], outer], RelatingGroup=inner)  # a circle
    assert {s.Name for s in storeys_zones_site._members(outer)} == {"A", "B"}


def test_probe_of_a_space_without_floor():
    model = openstudio.model.Model()
    space = openstudio.model.Space(model)
    assert storeys_zones_site.space_probe(space) is None
    points = openstudio.Point3dVector([openstudio.Point3d(*p) for p in [(0, 0, 1), (4, 0, 1), (4, 0, 3), (0, 0, 3)]])
    wall = openstudio.model.Surface(points, model)
    wall.setSpace(space)
    assert storeys_zones_site.space_probe(space) == ((2.0, 0.0, 2.0), 1.0)


# --- reading the file


def test_bonsai_project_without_a_path(monkeypatch):
    tool = MagicMock()
    tool.Ifc.get_path.side_effect = RuntimeError("not saved")
    monkeypatch.setitem(__import__("sys").modules, "bonsai", SimpleNamespace(tool=tool))
    assert source.bonsai_file() == (tool.Ifc.get.return_value, "")


def test_file_ifcopenshell_gives_nothing_for(monkeypatch, tmp_path):
    path = tmp_path / "a.ifc"
    path.write_text("x", "utf-8")
    monkeypatch.setattr(source, "require_ifcopenshell", lambda: SimpleNamespace(open=lambda _path: None))
    with pytest.raises(source.IfcSourceError, match=r"could not read 'a\.ifc'"):
        source.open_file(str(path))


def test_data_without_placements_and_north():
    f = IfcFactory("IFC4").build(boundaries=False)
    f.file.by_type("IfcGeometricRepresentationContext")[0].TrueNorth = None
    f.site.ObjectPlacement = None
    data = source.IfcData(f.file)
    assert data.north_axis == 0.0 and not data.site_offset.any()
    assert np.allclose(data.placement(f.site), np.eye(4))
    data.ifc = MagicMock()
    data.ifc.util.element.get_psets.side_effect = data.ifc.util.element.get_aggregate.side_effect = RuntimeError
    assert data.psets(f.window) == {} and data.parent(f.window) is None
