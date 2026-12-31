"""Graph of the performance curves."""

import numpy as np
import pytest

from zonal.core.hvac import catalog as C
from zonal.core.hvac import curve_graph as G
from zonal.core.hvac.spec import CurveSpec

COOLING = CurveSpec(
    "Capacity",
    "CurveBiquadratic",
    dict(C.types()["ChillerElectricEIR"].field("coolingCapacityFunctionOfTemperature").curve_values),
)


@pytest.mark.parametrize("t", C.curve_types().values(), ids=C.curve_types())
def test_values_are_those_of_openstudio(t):
    from zonal.core.osm.openstudio_env import load

    openstudio = load()
    curve = getattr(openstudio.model, t.name)(openstudio.model.Model())
    values = {}
    for i, f in enumerate(f for f in t.fields if f.key.startswith("coefficient")):
        values[f.key] = 0.3 + 0.17 * i
        assert getattr(curve, f.setter)(values[f.key]) is not False
    letters = [f.key[-1] for f in t.fields if f.key.startswith("minimumValueof")]
    assert len(letters) == t.variables
    for at in (0.2, 0.55, 0.9):
        point = [at + 0.02 * i for i in range(len(letters))]
        inputs = {a: np.array([v]) for a, v in zip(letters, point, strict=True)}
        assert G.evaluate(CurveSpec("c", t.name, values), inputs)[0] == pytest.approx(curve.evaluate(*point))


def test_one_input_is_one_line():
    g = G.graph(CurveSpec("c", "CurveLinear", {"coefficient1Constant": 0.83, "coefficient2x": 0.17}))
    assert (g.axis, g.x, g.names, g.held, len(g.lines)) == ("x", (0, 1), (), (), 1)
    assert g.y == pytest.approx((0.8, 1.0))


def test_second_input_gives_three_lines():
    g = G.graph(COOLING)
    assert g.x == (5, 10) and g.names == ("y = 24", "y = 29.5", "y = 35") and len(g.lines) == 3
    assert g.y[0] <= g.lines.min() and g.lines.max() <= g.y[1]
    assert (g.lines[0] > g.lines[2]).all()  # less capacity when it is hotter outside


def test_other_inputs_stay_in_the_middle():
    g = G.graph(CurveSpec("c", "CurveQuadLinear"))
    assert g.axis == "w" and g.names[0] == "x = -100" and g.held == ("y = 50", "z = 50")


def test_equal_lines_are_drawn_once():
    g = G.graph(CurveSpec("c", "CurveBiquadratic", {"coefficient1Constant": 1.0}))
    assert len(g.lines) == 1 and g.names == () and g.y == pytest.approx((0, 2))


def test_limits_of_the_result():
    g = G.graph(CurveSpec("c", "CurveLinear", {"minimumCurveOutput": 0.25, "maximumCurveOutput": 0.5}))
    assert (g.lines.min(), g.lines.max()) == (0.25, 0.5)


def test_nothing_to_draw():
    assert G.graph(CurveSpec("c", "CurveLinear", {"minimumValueofx": 2.0})) is None
    assert G.graph(CurveSpec("c", "CurveExponentialDecay", {"coefficient3C3": 1e6})) is None
    power = {"coefficient3Constant": 0.5, "minimumValueofx": -2.0, "maximumValueofx": -1.0}
    assert G.graph(CurveSpec("c", "CurveExponent", power)) is None


@pytest.mark.parametrize(
    "low, high", [(0.83, 1.0), (-3.0, 17.0), (1e-7, 3e-7), (250.0, 9999.0), (0.0, 0.0), (5.0, 5.0)]
)
def test_round_range(low, high):
    start, end = G._round_range(low, high)
    assert start <= low and high <= end and end - start <= max(4 * (high - low), 2 * abs(low), 2.0 * (low == 0))


def test_picture():
    g = G.graph(CurveSpec("c", "CurveLinear"))
    px = G.picture(g, (0, 0, 0), (0.2, 0.2, 0.2), [(1, 0, 0)], 64)
    assert px.shape == (64, 64, 4) and px.dtype == np.float32 and (px[..., 3] == 1).all()
    assert px[30, 30, 0] == pytest.approx(1.0)  # on the diagonal
    assert px[8, 40, 0] == pytest.approx(G.WASH) and px[40, 8, 0] == 0.0  # below and above it
