"""Curves, surfaces and solid measures of user_scripts/ifc/geom.py on hand-made IFC entities; results wrappers."""

import math
from types import SimpleNamespace

import numpy as np
import pytest

from zonal.core.results_core import SqlResults
from zonal.user_scripts.ifc import geom as g

ifcopenshell = pytest.importorskip("ifcopenshell")


@pytest.fixture
def data():
    from zonal.user_scripts.ifc.source import IfcData

    f = ifcopenshell.file(schema="IFC4")
    metre = f.createIfcSIUnit(UnitType="LENGTHUNIT", Name="METRE")
    radian = f.createIfcSIUnit(UnitType="PLANEANGLEUNIT", Name="RADIAN")
    f.createIfcProject(ifcopenshell.guid.new(), UnitsInContext=f.createIfcUnitAssignment([metre, radian]))
    return IfcData(f)


def _point(data, *c):
    return data.file.createIfcCartesianPoint([float(x) for x in c])


def _placement(data):
    return data.file.createIfcAxis2Placement3D(_point(data, 0, 0, 0))


def _circle(data, r=2.0):
    return data.file.createIfcCircle(_placement(data), r)


def _trim(data, basis, a, b, sense=True, master="PARAMETER"):
    return data.file.createIfcTrimmedCurve(basis, a, b, sense, master)


def _param(data, value):
    return [data.file.create_entity("IfcParameterValue", float(value))]


def test_transform_of_nothing_and_arcs():
    assert g.transform([], np.eye(4)) == []
    assert len(g._arc((0, 0), (1, 0), (2, 0))) == 3  # collinear points stay as they are
    arc = g._arc((1, 0, 0), (0, 1, 0), (-1, 0, 0))
    assert all(math.isclose(np.linalg.norm(p), 1.0) for p in arc)
    assert np.allclose(arc[0], (1, 0, 0)) and np.allclose(arc[-1], (-1, 0, 0))


def test_full_circle_and_trimmed_circle(data):
    full = g.curve_points(data, _circle(data))
    assert all(math.isclose(math.hypot(*p[:2]), 2.0) for p in full)

    quarter = g.curve_points(data, _trim(data, _circle(data), _param(data, 0), _param(data, math.pi / 2)))
    assert np.allclose(quarter[0], (2, 0, 0)) and np.allclose(quarter[-1], (0, 2, 0))
    assert all(p[0] >= -1e-9 and p[1] >= -1e-9 for p in quarter)

    # against the sense of the circle: the long way round
    long = g.curve_points(data, _trim(data, _circle(data), _param(data, 0), _param(data, math.pi / 2), sense=False))
    assert any(p[1] < -1.9 for p in long)

    # trims given as points, equal ends: the whole circle
    ends = [_point(data, 2, 0, 0)]
    whole = g.curve_points(data, _trim(data, _circle(data), ends, ends, master="CARTESIAN"))
    assert any(p[0] < -1.9 for p in whole)


def test_trimmed_line_and_unsupported_curves(data):
    f = data.file
    vector = f.createIfcVector(f.createIfcDirection([1.0, 0.0, 0.0]), 2.0)
    line = f.createIfcLine(_point(data, 1, 0, 0), vector)
    pts = g.curve_points(data, _trim(data, line, _param(data, 0), _param(data, 3)))
    assert np.allclose(pts, [(1, 0, 0), (7, 0, 0)])

    ellipse = f.createIfcEllipse(_placement(data), 2.0, 1.0)
    with pytest.raises(ValueError, match="not supported"):
        g.curve_points(data, _trim(data, ellipse, _param(data, 0), _param(data, 1)))
    with pytest.raises(ValueError, match="not supported"):
        g.curve_points(data, ellipse)


def test_unreadable_surface_and_element_without_geometry(data):
    plane = data.file.createIfcPlane(_placement(data))
    with pytest.raises(ValueError, match="cannot read the surface IfcPlane"):
        g.surface_faces(data, plane)
    assert g._triples([1, 2, 3, 4, 5, 6]) == [(1, 2, 3), (4, 5, 6)]
    wall = data.file.createIfcWall(ifcopenshell.guid.new())
    with pytest.raises(ValueError, match="has no geometry"):
        g.element_triangles(data, wall)
    assert g.face_distance(data, wall) == 0.0


def test_face_distance_without_opposite_faces(data, monkeypatch):
    flat = np.array([(0, 0, 0), (1, 0, 0), (0, 1, 0)], dtype=float)
    monkeypatch.setattr(g, "element_triangles", lambda *a: (flat, np.array([(0, 1, 2)])))
    assert g.face_distance(data, None) == 0.0  # one side only
    monkeypatch.setattr(g, "element_triangles", lambda *a: (flat, np.array([(0, 0, 0)])))
    assert g.face_distance(data, None) == 0.0  # no triangle with an area


def test_union_of_nothing_or_of_corner_touching_squares():
    assert g.union_coplanar([]) is None
    a = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)]
    b = [(x + 1, y + 1, z) for x, y, z in a]
    assert g.union_coplanar([a, b]) is None


class _Vector:
    """An OpenStudio vector as `series` may use it: size and index, no iteration."""

    def __init__(self, values):
        self._values = values

    def size(self):
        return len(self._values)

    def __getitem__(self, i):
        return self._values[i]

    __iter__ = None


def _optional(value):
    return SimpleNamespace(empty=lambda: value is None, get=lambda: value)


def test_sql_results_wrappers():
    hours = SimpleNamespace(totalHours=lambda: 0.25)
    ts = SimpleNamespace(
        values=lambda: _Vector([1, 2]),
        intervalLength=lambda: _optional(hours),
        units=lambda: "C",
        firstReportDateTime=lambda: SimpleNamespace(toString=lambda: "2009-Jan-01 01:00:00"),
    )
    sql = SqlResults.__new__(SqlResults)
    sql._sql = SimpleNamespace(
        availableEnvPeriods=lambda: ["RUN"],
        availableReportingFrequencies=lambda env: ["Hourly"],
        availableVariableNames=lambda env, freq: ["Temperature"],
        availableKeyValues=lambda env, freq, var: ["ZONE 1"],
        timeSeries=lambda env, freq, var, key: _optional(ts if key == "ZONE 1" else None),
    )
    assert sql.env_periods() == ["RUN"] and sql.frequencies("RUN") == ["Hourly"]
    assert sql.variables("RUN", "Hourly") == ["Temperature"] and sql.keys("RUN", "Hourly", "Temperature") == ["ZONE 1"]
    series = sql.series("RUN", "Hourly", "Temperature", "ZONE 1")
    assert (series.values, series.units, series.interval_hours) == ([1.0, 2.0], "C", 0.25)
    assert sql.series("RUN", "Hourly", "Temperature", "nope") is None
    ts.intervalLength = lambda: _optional(None)
    assert sql.series("RUN", "Hourly", "Temperature", "ZONE 1").interval_hours == 1.0
