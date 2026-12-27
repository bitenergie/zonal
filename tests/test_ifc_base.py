"""Shared IFC layer (user_scripts/ifc: source, layers, geom) on synthetic IFC2X3 / IFC4 / IFC4X3 files."""

import math
import sys
import types

import numpy as np
import pytest

openstudio = pytest.importorskip("openstudio")
pytest.importorskip("ifcopenshell")

from ifc_factory import HEIGHT, IfcFactory
from zonal.core import scripts_core as sc
from zonal.core.geom.geometry import polygon_area
from zonal.user_scripts.ifc import geom, layers, source

SCHEMAS = ["IFC2X3", "IFC4", "IFC4X3"]


@pytest.fixture(scope="module", params=SCHEMAS)
def built(request):
    return IfcFactory(request.param).build()


def test_data_basics(built):
    d = source.IfcData(built.file)
    assert d.schema == built.schema and d.scale == pytest.approx(0.001)
    assert d.north_axis == 0.0 and not any(d.site_offset)
    assert sorted(d.space_names.values()) == ["A Room A", "B Room B"]
    assert d.storey_of(built.spaces["A"]) == built.storey
    assert d.storey_of(built.walls["south"]) == built.storey
    assert d.by_type("IfcNoSuchClass") == []
    assert d.prop(built.walls["south"], "Pset_WallCommon", "IsExternal") is True


def test_solids_and_surfaces(built):
    d = source.IfcData(built.file)
    faces = geom.solid_faces(d, built.spaces["A"])
    assert len(faces) == 6
    assert sum(map(polygon_area, faces)) == pytest.approx(2 * (4 * 3) + 2 * (4 + 3) * HEIGHT)
    surface = built.boundaries[0].ConnectionGeometry.SurfaceOnRelatingElement
    [(outer, inner)] = geom.surface_faces(d, surface)
    assert not inner and polygon_area(outer) == pytest.approx(4 * HEIGHT)
    world = geom.transform(outer, d.placement(built.boundaries[0].RelatingSpace))
    assert all(abs(p[1]) < 1e-6 for p in world)  # room A's south side


def test_assembly_and_names(built):
    d = source.IfcData(built.file)
    m = layers.Materials(d)
    a = m.assembly(built.walls["south"])
    assert a.kind == "layers" and [x.name for x in a.layers] == ["Plaster", "Concrete", "Insulation"]
    assert a.thickness == pytest.approx(0.315) and a.axis == 1 and a.sense == 1 and not a.symmetric
    assert m.thickness(built.walls["south"]) == pytest.approx(0.315)
    assert m.assembly(built.slabs["floor"]).axis == 2
    outward = d.placement(built.walls["south"])[:3, 1]
    np.testing.assert_allclose(outward, [0, -1, 0], atol=1e-9)
    # listed inside -> outside along +Y: the surface facing outwards needs the reversed construction
    assert m.os_construction_name(built.walls["south"], outward) == "Ext Wall Reversed"
    assert m.os_construction_name(built.walls["south"], -outward) == "Ext Wall"
    assert m.os_construction_name(built.walls["inner"], outward) == "Int Wall"


def test_site_offset_and_true_north():
    f = IfcFactory("IFC4").build(boundaries=False, site_origin=(2600000, 1200000, 0))
    context = f.file.by_type("IfcGeometricRepresentationContext")[0]
    context.TrueNorth.DirectionRatios = (1.0, 0.0)  # north points along +X: +Y is 90 deg counter-clockwise of north
    d = source.IfcData(f.file)
    np.testing.assert_allclose(d.site_offset, [2600000, 1200000, 0])
    assert d.north_axis == pytest.approx(270.0)
    v, _t = geom.element_triangles(d, f.spaces["A"])
    assert np.abs(v).max() < 10


def test_curves():
    f = IfcFactory("IFC4", unit="METRE").build(boundaries=False)
    d = source.IfcData(f.file)
    pts = f.file.create_entity("IfcCartesianPointList2D", CoordList=[(1.0, 0.0), (0.0, 1.0), (-1.0, 0.0)])
    arc = f.file.create_entity(
        "IfcIndexedPolyCurve",
        Points=pts,
        Segments=[f.file.create_entity("IfcArcIndex", (1, 2, 3)), f.file.create_entity("IfcLineIndex", (3, 1))],
    )
    loop = geom.loop_points(d, arc)
    assert len(loop) > 6 and all(math.hypot(*p) <= 1 + 1e-9 for p in loop)
    assert polygon_area([(x, y, 0.0) for x, y in loop]) == pytest.approx(math.pi / 2, rel=0.02)
    first = f.polyline([(0, 0), (1, 0)], closed=False)
    second = f.polyline([(1, 1), (1, 0)], closed=False)  # reversed sense
    segments = [
        f.file.create_entity("IfcCompositeCurveSegment", Transition="CONTINUOUS", SameSense=s, ParentCurve=c)
        for s, c in ((True, first), (False, second))
    ]
    composite = f.file.create_entity("IfcCompositeCurve", Segments=segments, SelfIntersect=False)
    assert geom.curve_points(d, composite) == [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0)]


def square(x0, y0, x1, y1):
    return [(x0, y0, 0.0), (x1, y0, 0.0), (x1, y1, 0.0), (x0, y1, 0.0)]


def test_union_and_inset():
    outer, holes = geom.union_coplanar([square(0, 0, 1, 1), square(1, 0, 2, 0.5), square(1, 0.5, 2, 1)])
    assert not holes and len(outer) == 4 and polygon_area(outer) == pytest.approx(2)
    ring = [square(0, 0, 3, 1), square(0, 2, 3, 3), square(0, 1, 1, 2), square(2, 1, 3, 2)]
    outer, holes = geom.union_coplanar(ring)
    assert polygon_area(outer) == pytest.approx(9) and [polygon_area(h) for h in holes] == [pytest.approx(1)]
    assert geom.union_coplanar([square(0, 0, 1, 1), square(2, 0, 3, 1)]) is None
    door = geom.inset_within(square(1, 0, 2, 2), square(0, 0, 4, 3), 0.01)
    assert min(p[1] for p in door) == pytest.approx(0.01) and max(p[1] for p in door) == pytest.approx(2)
    full = geom.inset_within(square(0, 0, 4, 3), square(0, 0, 4, 3), 0.01)
    assert polygon_area(full) == pytest.approx(3.98 * 2.98)


class _Probe(source.IfcScript):
    name = "probe"

    def run_ifc(self, model, data, args, ctx):
        ctx.info(f"{data.schema} {len(data.by_type('IfcSpace'))}")
        return True


def test_script_sources(tmp_path, monkeypatch):
    f = IfcFactory("IFC4").build(boundaries=False)
    probe = _Probe()
    assert probe.uses_ifc and probe.arguments(None) == []

    def run(args):
        ctx = sc.ScriptContext()
        return probe.execute(openstudio.model.Model(), args, ctx), ctx.messages[-1].text

    path = f.write(tmp_path / "a.ifc")
    assert run({"ifc_path": path}) == (True, "IFC4 2")
    ok, text = run({"ifc_path": str(tmp_path / "missing.ifc")})
    assert not ok and "existing IFC file" in text
    monkeypatch.setitem(sys.modules, "bonsai", None)
    ok, text = run({"ifc_path": ""})
    assert not ok and "Bonsai" in text
    tool = types.SimpleNamespace(Ifc=types.SimpleNamespace(get=lambda: f.file, get_path=lambda: path))
    bonsai = types.ModuleType("bonsai")
    bonsai.tool = tool
    monkeypatch.setitem(sys.modules, "bonsai", bonsai)
    monkeypatch.setitem(sys.modules, "bonsai.tool", tool)
    assert run({"ifc_path": ""}) == (True, "IFC4 2")
    tool.Ifc.get = lambda: None
    ok, text = run({"ifc_path": ""})
    assert not ok and "no IFC project" in text
