"""IFC scripts "Shading" and "Check Report" on synthetic and real files."""

import csv
import glob
import os

import pytest

openstudio = pytest.importorskip("openstudio")
pytest.importorskip("ifcopenshell")

from ifc_factory import IfcFactory
from zonal.core import scripts_core as sc
from zonal.core.geom.geometry import polygon_area
from zonal.core.osm.osm_reader import read_model
from zonal.user_scripts.ifc import check_report, source

SCHEMAS = ["IFC2X3", "IFC4", "IFC4X3"]
TESTFILES = os.environ.get(
    "ZONAL_IFC_TESTFILES",
    os.path.join(
        os.path.dirname(__file__), "..", "reference", "IfcRelSpaceBoundary_TestFiles", "IfcRelSpaceBoundary2ndLevel"
    ),
)
REAL = sorted(glob.glob(os.path.join(TESTFILES, "*.ifc*")))


@pytest.fixture(scope="module", autouse=True)
def discovered():
    sc.discover()


class ShadingFactory(IfcFactory):
    """The factory building plus a shading device, a "Shade" boundary and objects around the house."""

    def slab_shape(self, cls, name, origin, size, parent, **kw):
        """A horizontal 0.05 thick plate of `size` at `origin`."""
        place = self.local(origin, parent=parent)
        rep = self.representation([self.box(0, 0, 0, size[0], size[1], 0.05)])
        return self.product(cls, name, place, [rep], **kw)

    def surround(self):
        """An overhang over the window, a tree-like block on the site and a neighbour building."""
        cls = "IfcBuildingElementProxy" if self.schema == "IFC2X3" else "IfcShadingDevice"
        name = "Sunshade" if self.schema == "IFC2X3" else "Overhang 1"
        self.overhang = self.slab_shape(cls, name, (1.0, -1.0, 2.2), (1.2, 0.6), self.storey_place)
        self.contain(self.storey, [self.overhang])
        self.garage = self.slab_shape(
            "IfcBuildingElementProxy", "Garage", (10.0, 0.0, 2.5), (3.0, 4.0), self.site.ObjectPlacement
        )
        self.contain(self.site, [self.garage])
        neighbour = self.root("IfcBuilding", "Neighbour", ObjectPlacement=self.local((20, 0, 0)))
        self.aggregate(self.site, [neighbour])
        self.block = self.slab_shape("IfcSlab", "Neighbour Roof", (0, 0, 6.0), (5.0, 5.0), neighbour.ObjectPlacement)
        self.contain(neighbour, [self.block])
        return self

    def shade_boundary(self):
        """A 2 x 0.5 horizontal surface above room A, as a boundary named 'Shade'."""
        loop = [(0, -0.5, 2.8), (2, -0.5, 2.8), (2, 0, 2.8), (0, 0, 2.8)]
        b = self.boundary("A", None, loop)
        b.Name = "shade 1"
        return b


def run(name, path, model=None, **args):
    model = model or openstudio.model.Model()
    ctx = sc.ScriptContext()
    ok = sc.get("IFC", name).execute(model, {"ifc_path": str(path), **args}, ctx)
    assert ok, [m.text for m in ctx.messages]
    return model, ctx


def shades(model):
    """name -> (group type, area)."""
    return {
        s.nameString(): (s.shadingSurfaceGroup().get().shadingSurfaceType(), s.grossArea())
        for s in model.getShadingSurfaces()
    }


@pytest.mark.parametrize("schema", SCHEMAS)
def test_shading_sources(tmp_path, schema):
    f = ShadingFactory(schema).build(boundaries=False).surround()
    f.shade_boundary()
    path = f.write(tmp_path / "a.ifc")
    name = f.overhang.Name
    model, _ctx = run("Shading", path)
    found = shades(model)
    assert sorted(found) == sorted([name, "shade 1"])
    assert found[name] == ("Building", pytest.approx(0.72))
    assert found["shade 1"] == ("Building", pytest.approx(1.0))
    surface = model.getShadingSurfaceByName("shade 1").get()
    assert all(v.z() == pytest.approx(2.8) for v in surface.vertices())

    model, _ctx = run("Shading", path, boundaries=False, faces="ALL", min_area=0.001)
    assert len(model.getShadingSurfaces()) == 6

    model, _ctx = run("Shading", path, context=True)
    found = shades(model)
    assert found["Garage"] == ("Site", pytest.approx(12.0))
    assert found["Neighbour Roof"] == ("Site", pytest.approx(25.0))
    assert not {"south", "floor"} & set(found)
    # the result survives the way back into the scene
    objects = {o["name"]: o["props"]["surfaceType"] for o in read_model(model)["objects"]}
    assert objects["Garage"] == "SiteShading" and objects[name] == "BuildingShading"

    model, ctx = run(
        "Shading", path, devices=False, named=False, boundaries=False, classes="IfcSlab, IfcNothing", group="Building"
    )
    assert {"floor", "roof", "Neighbour Roof"} == set(shades(model))
    assert any("IfcNothing" in m.text for m in ctx.messages)


def test_shading_with_north_axis(tmp_path):
    f = ShadingFactory("IFC4").build(boundaries=False).surround()
    f.file.by_type("IfcGeometricRepresentationContext")[0].TrueNorth.DirectionRatios = (1.0, 0.0)
    model, ctx = run("Shading", f.write(tmp_path / "a.ifc"), context=True)
    assert model.getBuilding().northAxis() == pytest.approx(270.0)
    assert shades(model)["Garage"][0] == "Building"
    assert any("north axis" in m.text for m in ctx.messages)


def test_nothing_to_shade(tmp_path):
    f = IfcFactory("IFC4").build(boundaries=False)
    model, ctx = run("Shading", f.write(tmp_path / "a.ifc"))
    assert not ctx.applicable and not model.getShadingSurfaceGroups()


@pytest.mark.parametrize("schema", SCHEMAS)
def test_report(tmp_path, schema):
    f = ShadingFactory(schema).build()
    f.shade_boundary()
    f.boundaries[0].ConnectionGeometry = None
    f.boundaries[1].RelatedBuildingElement = None
    f.e("IfcMaterial", Name="Mystery")
    path = f.write(tmp_path / "a.ifc")
    data = source.IfcData(f.file)
    values = {(s, i): v for s, i, v in check_report.build_report(data)}
    assert values["File", "Length unit"].startswith("millimetre")
    assert values["Space boundaries", "Level"] == "2nd level"
    assert values["Space boundaries", "Shade"] == "1"
    assert values["Space boundaries", "Without connection geometry"].startswith("1:")
    assert values["Space boundaries", "Physical without building element"].startswith("1:")
    links = values["Space boundaries", "Internal without corresponding boundary"]
    assert links == ("not available in this file's boundaries" if schema == "IFC2X3" else "0")
    assert values["Spaces", "Without geometry"] == "0" and values["Spaces", "Without boundaries"] == "0"
    assert values["Materials", "Used materials without thermal properties"] == "0"
    assert values["Openings", "IfcWindow without U-value"] == "0"
    assert values["Openings", "IfcDoor without U-value"].startswith("1:")
    assert values["Scripts", "Space Boundaries"].startswith("yes")

    report = tmp_path / "r.md"
    model, ctx = run("Check Report", path, report_path=str(report))
    text = report.read_text(encoding="utf-8")
    assert text.startswith("# IFC Check Report") and "## Space boundaries" in text
    assert not model.getSpaces() and any(m.level == "WARNING" for m in ctx.messages)
    table = tmp_path / "r.csv"
    run("Check Report", path, report_path=str(table))
    rows = list(csv.reader(table.open(encoding="utf-8")))
    assert rows[0] == ["Section", "Item", "Value"] and ["File", "Schema", f.file.schema] in rows
    run("Check Report", path, report_path="")


def test_map_conversion():
    f = IfcFactory("IFC4").build(boundaries=False)
    crs = f.e("IfcProjectedCRS", Name="EPSG:2056")
    f.e(
        "IfcMapConversion",
        SourceCRS=f.context,
        TargetCRS=crs,
        Eastings=2600000.0,
        Northings=1200000.0,
        OrthogonalHeight=400.0,
    )
    rows = dict(check_report.georeferencing(source.IfcData(f.file)))
    assert "EPSG:2056" in rows["Map conversion"] and "2600000" in rows["Map conversion"]


@pytest.mark.parametrize("name", ["2ndLevel", "2ndLevel.009", "2nd Level"])
def test_report_reads_the_level_like_the_space_boundaries_script(name):
    f = IfcFactory("IFC2X3").build()
    for b in f.boundaries:
        b.Name, b.Description = name, None
    defects = check_report.boundary_defects(source.IfcData(f.file))
    assert (defects["first"], defects["second"]) == (0, len(f.boundaries))


def test_report_defects(tmp_path):
    f = IfcFactory("IFC4").build(links=False)
    values = {(s, i): v for s, i, v in check_report.build_report(source.IfcData(f.file))}
    assert values["Space boundaries", "Internal without corresponding boundary"].startswith("4:")
    assert values["Space boundaries", "Opening fillings without parent boundary"].startswith("3:")
    for b in f.boundaries:
        b.Name, b.Description = "", ""
    defects = check_report.boundary_defects(source.IfcData(f.file))
    assert defects["second"] == len(f.boundaries)  # still second level by class
    bare = IfcFactory("IFC2X3").build(boundaries=False)
    values = {(s, i): v for s, i, v in check_report.build_report(source.IfcData(bare.file))}
    assert values["Space boundaries", "Level"] == "none"
    assert values["Scripts", "Space Boundaries"].startswith("no")
    assert values["Spaces", "Without boundaries"].startswith("2:")
    ctx = sc.ScriptContext()
    args = {"ifc_path": bare.write(tmp_path / "b.ifc"), "report_path": str(tmp_path / "no" / "r.md")}
    assert not sc.get("IFC", "Check Report").execute(openstudio.model.Model(), args, ctx)


@pytest.mark.skipif(not REAL, reason="IFC test files not found (ZONAL_IFC_TESTFILES)")
@pytest.mark.parametrize("path", REAL, ids=os.path.basename)
def test_real_files(tmp_path, path):
    report = tmp_path / "r.md"
    args = {"ifc_path": path}
    if path.endswith(".ifcxml"):
        for name in ("Shading", "Check Report"):
            ctx = sc.ScriptContext()
            assert not sc.get("IFC", name).execute(openstudio.model.Model(), args, ctx)
            assert "ifcXML" in ctx.messages[-1].text
        return
    run("Check Report", path, report_path=str(report))
    assert "## Scripts" in report.read_text(encoding="utf-8")
    run("Shading", path)
    model, _ctx = run("Shading", path, classes="IfcSlab", context=True, proxies=True)
    for surface in model.getShadingSurfaces():
        assert surface.grossArea() >= 0.049
        points = [(v.x(), v.y(), v.z()) for v in surface.vertices()]
        assert polygon_area(points) == pytest.approx(surface.grossArea(), rel=1e-3)
    if source.IfcData(*source.open_file(path)).by_type("IfcSlab"):
        assert model.getShadingSurfaces()
