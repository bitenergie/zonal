"""IFC scripts "Storeys, Zones and Site" and "Windows and Doors" on synthetic and real files."""

import glob
import os

import numpy as np
import pytest

openstudio = pytest.importorskip("openstudio")
pytest.importorskip("ifcopenshell")

from ifc_factory import EXT, HEIGHT, IfcFactory
from zonal.core import scripts_core as sc
from zonal.core.geom.geometry import polygon_area, polygon_normal_unit
from zonal.core.osm.gltf_reader import Face
from zonal.user_scripts.ifc import geom, openings, source, storeys_zones_site

SCHEMAS = ["IFC2X3", "IFC4", "IFC4X3"]
SITE = "Storeys, Zones and Site"
OPENINGS = "Windows and Doors"
TESTFILES = os.environ.get(
    "ZONAL_IFC_TESTFILES",
    os.path.join(
        os.path.dirname(__file__), "..", "reference", "IfcRelSpaceBoundary_TestFiles", "IfcRelSpaceBoundary2ndLevel"
    ),
)
REAL = sorted(glob.glob(os.path.join(TESTFILES, "*.ifc*")))


# --- helpers ---------------------------------------------------------------------------


def spaces_model(data, rename=None):
    """A model with one space per IfcSpace solid (what the Spaces script produces, inside faces)."""
    model = openstudio.model.Model()
    faces = []
    for space in data.by_type("IfcSpace"):
        try:
            polys = geom.solid_faces(data, space)
        except ValueError:
            continue
        name = data.space_names[space.id()]
        name = rename(name) if rename else name
        faces += [Face(f"{name} {i}", p, {"spaceName": name}) for i, p in enumerate(polys)]
    source.build_faces(model, faces, sc.ScriptContext(), match_surfaces=True)
    return model


def box_faces(name, x0, x1, y1=3.0, z1=HEIGHT):
    """The six faces of a box room, normals outwards."""
    a, b, c, d = (x0, 0, 0), (x1, 0, 0), (x1, y1, 0), (x0, y1, 0)
    e, f, g, h = (x0, 0, z1), (x1, 0, z1), (x1, y1, z1), (x0, y1, z1)
    loops = {
        "floor": [a, d, c, b],
        "roof": [e, f, g, h],
        "south": [a, b, f, e],
        "east": [b, c, g, f],
        "north": [c, d, h, g],
        "west": [d, a, e, h],
    }
    return [Face(f"{name} {k}", p, {"spaceName": name}) for k, p in loops.items()]


def mid_wall_model():
    """Both rooms of the factory reaching the middle of the internal wall, surfaces matched."""
    model = openstudio.model.Model()
    faces = box_faces("A Room A", 0.0, 4.05) + box_faces("B Room B", 4.05, 7.1)
    source.build_faces(model, faces, sc.ScriptContext(), match_surfaces=True)
    return model


def run(name, model, path, **args):
    ctx = sc.ScriptContext()
    ok = sc.get("IFC", name).execute(model, {"ifc_path": str(path), **args}, ctx)
    assert ok, [m.text for m in ctx.messages]
    return ctx


def warnings(ctx):
    return [m.text for m in ctx.messages if m.level == "WARNING"]


def world(sub):
    tr = sub.surface().get().space().get().transformation()
    return [(p.x(), p.y(), p.z()) for p in tr * sub.vertices()]


@pytest.fixture(scope="module", autouse=True)
def discovered():
    sc.discover()


class ZoneFactory(IfcFactory):
    """The factory building plus IFC zones, a roof window, an unfilled opening and glazed / panel properties."""

    def zone(self, name, members, cls="IfcZone", **kw):
        z = self.root(cls, name, **kw)
        self.root("IfcRelAssignsToGroup", RelatedObjects=members, RelatingGroup=z)
        return z

    def spatial_zone(self, name, spaces, kind="THERMAL"):
        z = self.root("IfcSpatialZone", name, PredefinedType=kind)
        self.root("IfcRelReferencedInSpatialStructure", RelatedElements=spaces, RelatingStructure=z)
        return z

    def roof_window(self):
        slab = self.slabs["roof"]
        place = self.local((1.0, 1.0, 0.0), parent=slab.ObjectPlacement)
        opening = self.product(
            "IfcOpeningElement", "Roof Opening", place, [self.representation([self.box(0, 0, 0, 0.8, 1.2, 0.2)])]
        )
        self.root("IfcRelVoidsElement", RelatingBuildingElement=slab, RelatedOpeningElement=opening)
        element = self.product(
            "IfcWindow",
            "Roof Window",
            self.local(parent=place),
            [self.representation([self.box(0, 0, 0.15, 0.8, 1.2, 0.2)])],
        )
        self.root("IfcRelFillsElement", RelatingOpeningElement=opening, RelatedBuildingElement=element)
        return element

    def hole(self):
        wall = self.walls["north"]  # runs along +x from (0, 3), local +y outwards
        place = self.local((5.0, 0.0, 0.0), parent=wall.ObjectPlacement)
        opening = self.product(
            "IfcOpeningElement", "Passage", place, [self.representation([self.box(0, 0, 0, 1.0, EXT, 2.0)])]
        )
        self.root("IfcRelVoidsElement", RelatingBuildingElement=wall, RelatedOpeningElement=opening)
        return opening


def written(tmp_path, factory, name="a.ifc"):
    return factory.write(tmp_path / name)


# --- storeys, zones and site -----------------------------------------------------------


def test_compound_angle():
    angle = storeys_zones_site.compound_angle
    assert angle((47, 22, 30)) == pytest.approx(47.375)
    assert angle((-87, -35, -40, -500000)) == pytest.approx(-(87 + 35 / 60 + 40.5 / 3600))
    assert angle((0, -30, 0)) == pytest.approx(-0.5)
    assert angle(None) is None


@pytest.mark.parametrize("schema", SCHEMAS)
def test_storeys_zones_site(tmp_path, schema):
    f = ZoneFactory(schema).build(boundaries=False)
    f.file.by_type("IfcGeometricRepresentationContext")[0].TrueNorth.DirectionRatios = (1.0, 0.0)
    f.zone("Flat", [f.spaces["A"], f.spaces["B"]])
    f.zone("Second", [f.spaces["B"]])
    path = written(tmp_path, f)
    model = spaces_model(source.IfcData(f.file))
    for space in model.getSpaces():  # a zone per space, as the Spaces script makes them
        zone = openstudio.model.ThermalZone(model)
        zone.setName(space.nameString())
        space.setThermalZone(zone)

    ctx = run(SITE, model, path)
    [story] = model.getBuildingStorys()
    assert story.nameString() == "Ground" and story.nominalZCoordinate().get() == pytest.approx(0.0)
    assert len(story.spaces()) == 2
    assert [z.nameString() for z in model.getThermalZones()] == ["Flat"]
    assert len(model.getThermalZones()[0].spaces()) == 2
    assert any("several zones" in w for w in warnings(ctx))
    assert model.getBuilding().northAxis() == pytest.approx(270.0)
    assert ctx.site == {
        "latitude": pytest.approx(47 + 22 / 60),
        "longitude": pytest.approx(8.55),
        "elevation": pytest.approx(400.0),
    }
    assert model.getSite().latitude() == pytest.approx(47 + 22 / 60)
    assert model.getSite().elevation() == pytest.approx(400.0)

    run(SITE, model, path)  # nothing doubles
    assert len(model.getBuildingStorys()) == 1 and len(model.getThermalZones()) == 1


def test_toggles_and_renamed_spaces(tmp_path):
    f = ZoneFactory("IFC4").build(boundaries=False)
    thermal = f.spatial_zone("Heated", [f.spaces["B"]])
    f.spatial_zone("Fire", [f.spaces["A"]], "FIRESAFETY")
    path = written(tmp_path, f)
    data = source.IfcData(f.file)
    assert [name for _z, name, _m in storeys_zones_site.zone_groups(data)] == ["Heated"]
    assert [name for _z, name, _m in storeys_zones_site.zone_groups(data, True)] == [thermal.Name, "Fire"]

    model = spaces_model(data, rename=lambda n: f"Renamed {n}")
    ctx = run(SITE, model, path, stories=False, north=False, location=False)
    assert not model.getBuildingStorys() and not ctx.site
    assert any("by geometry" in m.text for m in ctx.messages)
    zones = {s.nameString(): s.thermalZone() for s in model.getSpaces()}
    assert zones["Renamed B Room B"].get().nameString() == "Heated"
    assert zones["Renamed A Room A"].empty()


def test_spatial_zone_by_shape_and_story_by_height(tmp_path):
    f = ZoneFactory("IFC4").build(boundaries=False)
    zone = f.root("IfcSpatialZone", "West", PredefinedType="THERMAL")
    zone.ObjectPlacement = f.local(parent=f.storey_place)
    zone.Representation = f.e(
        "IfcProductDefinitionShape",
        Representations=[f.representation([f.box(-0.1, -0.1, -0.1, 4.05, 3.1, HEIGHT + 0.1)])],
    )
    upper = f.root("IfcBuildingStorey", "Upper", ObjectPlacement=f.local((0, 0, 3.0), parent=f.storey_place))
    f.aggregate(f.building, [upper])
    path = written(tmp_path, f)
    model = openstudio.model.Model()
    faces = box_faces("A Room A", 0.0, 4.0) + [
        Face(face.name, [(x, y, z + 3.2) for x, y, z in face.polygon], face.extras)
        for face in box_faces("Attic", 0.0, 3.0)
    ]
    source.build_faces(model, faces, sc.ScriptContext())
    run(SITE, model, path)
    spaces = {s.nameString(): s for s in model.getSpaces()}
    assert spaces["A Room A"].thermalZone().get().nameString() == "West"
    assert spaces["Attic"].buildingStory().get().nameString() == "Upper"
    assert spaces["A Room A"].buildingStory().get().nominalFloortoFloorHeight().get() == pytest.approx(3.0)


def test_site_reaches_the_export(clean_scene, tmp_path):
    """Through the panel: the location lands in the Inspector weather file and the exported .osm."""
    bpy = clean_scene
    from zonal.blender.io.importers import build_scene
    from zonal.blender.panels.scripts import rebuild_args
    from zonal.core.osm.osm_reader import read_model

    f = ZoneFactory("IFC4").build(boundaries=False)
    f.file.by_type("IfcGeometricRepresentationContext")[0].TrueNorth.DirectionRatios = (1.0, 0.0)
    f.zone("Flat", [f.spaces["A"], f.spaces["B"]])
    path = written(tmp_path, f)
    build_scene(bpy.context, read_model(spaces_model(source.IfcData(f.file))), 1.0, "IFC")
    s = bpy.context.scene.zonal_scripts
    s.category = "IFC"
    s.script = SITE
    rebuild_args(s)
    s.ifc_path = str(path)
    assert bpy.ops.scene.zonal_run_script("EXEC_DEFAULT") == {"FINISHED"}
    assert bpy.context.scene["northAxis"] == pytest.approx(270.0)

    out = tmp_path / "out.osm"
    assert bpy.ops.export_scene.openstudio_osm(filepath=str(out)) == {"FINISHED"}
    model = openstudio.osversion.VersionTranslator().loadModel(openstudio.path(str(out))).get()
    assert model.getSite().latitude() == pytest.approx(47 + 22 / 60, abs=1e-4)
    assert model.getSite().longitude() == pytest.approx(8.55, abs=1e-4)
    assert model.getSite().elevation() == pytest.approx(400.0)
    assert model.getWeatherFile().latitude() == pytest.approx(47 + 22 / 60, abs=1e-4)
    assert model.getBuilding().northAxis() == pytest.approx(270.0)
    assert [z.nameString() for z in model.getThermalZones()] == ["Flat"]
    assert [s.nameString() for s in model.getBuildingStorys()] == ["Ground"]


# --- windows and doors -----------------------------------------------------------------


@pytest.mark.parametrize("schema", SCHEMAS)
def test_openings(tmp_path, schema):
    f = ZoneFactory(schema).build(boundaries=False)
    path = written(tmp_path, f)
    model = spaces_model(source.IfcData(f.file))
    run(OPENINGS, model, path)
    subs = {(s.surface().get().space().get().nameString(), s.subSurfaceType()): s for s in model.getSubSurfaces()}
    assert sorted(subs) == [("A Room A", "Door"), ("A Room A", "FixedWindow"), ("B Room B", "Door")]
    window = subs["A Room A", "FixedWindow"]
    assert polygon_area(world(window)) == pytest.approx(1.2, rel=1e-3)
    assert window.construction().get().nameString() == "Window U=1.10"
    assert polygon_normal_unit(world(window))[1] == pytest.approx(-1.0)
    door = world(subs["A Room A", "Door"])
    assert min(p[2] for p in door) == pytest.approx(0.01) and max(p[2] for p in door) == pytest.approx(2.1)
    assert all(p[0] == pytest.approx(4.0) for p in door)
    assert subs["A Room A", "Door"].construction().get().nameString() == "Door"  # no material: the opaque default
    ctx = run(OPENINGS, model, path)
    assert len(model.getSubSurfaces()) == 3 and any("already there" in m.text for m in ctx.messages)


def test_adjacent_pair_skylight_hole_and_options(tmp_path):
    f = ZoneFactory("IFC4").build(boundaries=False)
    f.roof_window()
    f.hole()
    f.pset(f.door, "Pset_DoorCommon", {"GlazingAreaFraction": 0.8, "ThermalTransmittance": 2.0})
    f.root(
        "IfcRelDefinesByProperties",
        RelatedObjects=[f.window],
        RelatingPropertyDefinition=f.root(
            "IfcWindowPanelProperties", "Panel", OperationType="SIDEHUNGLEFTHAND", PanelPosition="MIDDLE"
        ),
    )
    path = written(tmp_path, f)
    model = mid_wall_model()
    run(OPENINGS, model, path, unfilled=True)
    by_type = {}
    for s in model.getSubSurfaces():
        by_type.setdefault(s.subSurfaceType(), []).append(s)
    assert {k: len(v) for k, v in by_type.items()} == {"GlassDoor": 2, "OperableWindow": 1, "Skylight": 1, "Door": 1}
    a, b = by_type["GlassDoor"]
    assert a.adjacentSubSurface().get().handle() == b.handle()
    assert b.adjacentSubSurface().get().handle() == a.handle()
    pa, pb = np.array(world(a)), np.array(world(b))
    assert sorted(map(tuple, pa.round(6))) == sorted(map(tuple, pb.round(6)))
    assert np.dot(polygon_normal_unit(world(a)), polygon_normal_unit(world(b))) == pytest.approx(-1.0)
    assert a.construction().get().nameString() == "Window U=2.00"
    [skylight] = by_type["Skylight"]
    assert polygon_area(world(skylight)) == pytest.approx(0.96, rel=1e-3)
    assert skylight.surface().get().surfaceType() == "RoofCeiling"
    [passage] = by_type["Door"]
    assert polygon_area(world(passage)) == pytest.approx(1.99, rel=1e-2)

    only_windows = mid_wall_model()
    run(OPENINGS, only_windows, path, doors=False, constructions=False, window_type="FixedWindow")
    assert sorted(s.subSurfaceType() for s in only_windows.getSubSurfaces()) == ["FixedWindow", "Skylight"]
    assert all(s.construction().empty() for s in only_windows.getSubSurfaces())


def test_overlap_is_trimmed_or_skipped(tmp_path):
    f = ZoneFactory("IFC4").build(boundaries=False)
    south = f.walls["south"]
    # the wall runs towards -x from x = 7.1: local 4.8 .. 5.5 is x 1.6 .. 2.3, overlapping the window at 1.0 .. 2.2
    f.filling("IfcWindow", "Overlapping", south, 3.9, 0.9, 1.5, 1.0, 0.0, EXT)
    path = written(tmp_path, f)
    model = spaces_model(source.IfcData(f.file))
    ctx = run(OPENINGS, model, path, doors=False)
    assert any("trimmed" in m.text for m in ctx.messages)
    polys = [world(s) for s in model.getSubSurfaces()]
    assert len(polys) == 2
    (a0, a1), (b0, b1) = sorted((min(p[0] for p in q), max(p[0] for p in q)) for q in polys)
    assert a1 <= b0


def test_openings_need_surfaces(tmp_path):
    f = IfcFactory("IFC4").build(boundaries=False)
    path = written(tmp_path, f)
    ctx = sc.ScriptContext()
    ok = sc.get("IFC", OPENINGS).execute(openstudio.model.Model(), {"ifc_path": path}, ctx)
    assert not ok and "no surfaces" in ctx.messages[-1].text


def test_quadrilateral_and_hull():
    octagon = [(1, 0, 0), (2, 0, 0), (3, 0, 1), (3, 0, 2), (2, 0, 3), (1, 0, 3), (0, 0, 2), (0, 0, 1)]
    rect = openings.quadrilateral(octagon, (0, -1, 0))
    assert len(rect) == 4 and polygon_area(rect) == pytest.approx(polygon_area(octagon))
    assert len(openings.convex_hull([(0, 0), (1, 0), (2, 0), (2, 2), (1, 1), (0, 2)])) == 4
    outer = [(0, 0), (4, 0), (4, 4), (0, 4)]
    inner = [(1, 1), (2, 1), (2, 2), (1, 2)]
    assert openings.overlap_area(outer, inner) == pytest.approx(1.0)


# --- real files ------------------------------------------------------------------------


@pytest.mark.skipif(not REAL, reason="IFC test files not found (ZONAL_IFC_TESTFILES)")
@pytest.mark.parametrize("path", REAL, ids=os.path.basename)
def test_real_files(path):
    if path.endswith(".ifcxml"):
        ctx = sc.ScriptContext()
        assert not sc.get("IFC", SITE).execute(openstudio.model.Model(), {"ifc_path": path}, ctx)
        assert "ifcXML" in ctx.messages[-1].text
        return
    data = source.IfcData(*source.open_file(path))
    model = spaces_model(data)
    run(SITE, model, path)
    assert all(s.buildingStory().is_initialized() for s in model.getSpaces())
    run(OPENINGS, model, path)
    if data.by_type("IfcWindow") or data.by_type("IfcDoor"):
        assert model.getSubSurfaces()
    for sub in model.getSubSurfaces():
        parent = sub.surface().get()
        assert 3 <= len(sub.vertices()) <= 4
        assert 0.0 < sub.grossArea() < parent.grossArea()
        assert sub.outwardNormal().dot(parent.outwardNormal()) > 0.999
        if sub.adjacentSubSurface().is_initialized():
            assert sub.adjacentSubSurface().get().grossArea() == pytest.approx(sub.grossArea(), rel=1e-3)
    for surface in model.getSurfaces():
        polys = [world(s) for s in surface.subSurfaces()]
        if len(polys) > 1:
            frame = geom.frame(polys[0])
            flat = [openings.TG.to2d(p, *frame[:3]) for p in polys]
            for i, a in enumerate(flat):
                assert all(openings.overlap_area(a, b) <= openings.OVERLAP_AREA for b in flat[i + 1 :])
    count = len(model.getSubSurfaces())
    run(OPENINGS, model, path)
    assert len(model.getSubSurfaces()) == count


def test_loose_outlines(tmp_path):
    factory = ZoneFactory().build(boundaries=False)
    path = written(tmp_path, factory)
    ctx = run(OPENINGS, mid_wall_model(), path)
    assert ctx.line_sets
    assert all(ls["collection"] == "Zonal - Loose Geometry" for ls in ctx.line_sets)
    assert all(ls["name"].endswith(" Loose") and len(ls["points"]) >= 3 for ls in ctx.line_sets)
    assert len({ls["name"] for ls in ctx.line_sets}) == len(ctx.line_sets)
    assert not run(OPENINGS, mid_wall_model(), path, loose=False).line_sets
