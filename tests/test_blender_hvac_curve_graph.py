"""Graph of the performance curves in the panel."""

import numpy as np
import pytest

from conftest import requires_bpy
from test_blender_hvac import Layout, tree  # noqa: F401  (fixture)
from zonal.core.hvac.spec import CurveSpec

pytestmark = requires_bpy


def drawn(curve):
    """Kinds of the drawn elements, and the texts of the labels."""
    from zonal.blender.hvac import curves as V

    layout = Layout()
    V.draw_curve(layout, curve)
    return [kind for kind, _text in layout.log], [text for kind, text in layout.log if kind == "label"]


def pixels(curve):
    from zonal.blender.hvac import curve_graph as D

    preview = D._previews[f"tree {curve.id_data.session_uid}"]
    px = np.empty(len(preview.image_pixels_float), np.float32)
    preview.image_pixels_float.foreach_get(px)
    return px


def test_graph_follows_the_curve(tree):  # noqa: F811
    from zonal.blender.hvac import curve_graph as D
    from zonal.blender.hvac.curves import add_curve

    D.clear()  # pictures of other tests
    curve = add_curve(tree, CurveSpec("Own", "CurveLinear", {"maximumValueofx": 2.0}))
    kinds, labels = drawn(curve)
    assert "template_icon" in kinds and {"0", "x", "2"} <= set(labels)
    before = pixels(curve)
    assert before.max() == pytest.approx(1.0)
    curve.CurveLinear.coefficient2x = -1.0
    assert "-2" in drawn(curve)[1]
    assert not np.array_equal(before, pixels(curve)) and len(D._previews) == 1


def test_legend_and_held_inputs(tree):  # noqa: F811
    from zonal.blender.hvac.curves import add_curve

    labels = drawn(add_curve(tree, CurveSpec("Own", "CurveQuadLinear")))[1]
    assert {"w", "x = -100", "x = 0", "x = 100", "y = 50, z = 50"} <= set(labels)


def test_no_graph_of_an_empty_range(tree):  # noqa: F811
    from zonal.blender.hvac.curves import add_curve

    kinds, _labels = drawn(add_curve(tree, CurveSpec("Own", "CurveLinear", {"minimumValueofx": 1.0})))
    assert "template_icon" not in kinds and "prop" in kinds


def test_pictures_are_freed(tree):  # noqa: F811
    from zonal.blender.hvac import curve_graph as D
    from zonal.blender.hvac.curves import add_curve

    curve = add_curve(tree, CurveSpec("Own", "CurveLinear"))
    drawn(curve)
    D.clear()
    assert D._previews is None and not D._shown
    assert "template_icon" in drawn(curve)[0]


def test_graph_of_an_outdoor_air_reset(tree):  # noqa: F811
    from unittest.mock import MagicMock

    from zonal.blender.hvac import curve_graph as D

    D.clear()
    nodes = [tree.nodes.new("ZonalHvacSetpointManagerOutdoorAirReset") for _ in range(2)]

    def shown():
        for n in nodes:
            D.draw_reset(MagicMock(), n)
        return dict(D._shown)

    before = shown()
    assert len(before) == 2  # one picture for each node
    nodes[0].values.setpointatOutdoorLowTemperature = 60
    assert sum(before[k] != v for k, v in shown().items()) == 1
    nodes[0].values.outdoorLowTemperature = 50
    layout = MagicMock()
    D.draw_reset(layout, nodes[0])
    assert layout.row().alert and not layout.column.called
    D.clear()
