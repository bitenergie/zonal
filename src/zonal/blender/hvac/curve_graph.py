"""The graph of a performance curve in a panel, and of an outdoor air reset on its node (imports bpy).

Blender's own curve widget only takes control points, so the plot area is a picture, shown as a preview icon. There is one
for each tree and each such node, made again when its curve or the theme changes. Numbers and names around it are labels.
"""

from __future__ import annotations

import bpy
import bpy.utils.previews
import numpy as np

from ...core.hvac import curve_graph as G
from ...core.hvac.spec import CurveSpec
from ...i18n import pgettext
from ..icons import theme_variant


def _rgb(text: str) -> tuple[float, ...]:
    """Colour of a hex code."""
    return tuple(int(text[i : i + 2], 16) / 255 for i in (0, 2, 4))


# Background, grid lines, lines from the lowest to the highest value, and a line that is alone
COLOURS = {
    "dark": (_rgb("1d1d1d"), _rgb("333333"), [_rgb(c) for c in ("1b64be", "519ced", "b6d5f8")], _rgb("519ced")),
    "light": (_rgb("ffffff"), _rgb("dedede"), [_rgb(c) for c in ("84b9f3", "257de0", "0e3d7e")], _rgb("257de0")),
}
SMALLEST, WIDEST = 6.0, 18.0  # of the region in UI units, one is the height of a button
MARGIN = 2.8  # of the panel and the tabs beside it
AXIS = 2.6  # width of the numbers beside the plot
NODE_MARGIN = 1.2  # both sides of a node
SWATCH = 16  # pixels

_previews: bpy.utils.previews.ImagePreviewCollection | None = None
_shown: dict[str, tuple] = {}  # preview -> what it shows


def clear():
    """Free the pictures."""
    global _previews
    if _previews is not None:
        bpy.utils.previews.remove(_previews)
    _previews = None
    _shown.clear()


def _icon(name: str, content: tuple, make) -> int:
    """Icon with the pixels of `make`, which is only called for another `content`."""
    global _previews
    if _previews is None:
        _previews = bpy.utils.previews.new()
    preview = _previews.get(name) or _previews.new(name)
    if _shown.get(name) != content:
        px = make()
        preview.image_size = px.shape[1::-1]
        preview.image_pixels_float.foreach_set(px.ravel())
        _shown[name] = content
    return preview.icon_id


def _swatch(variant: str, i: int) -> int:
    """Icon in the colour of a line."""
    colour = (*COLOURS[variant][2][i], 1.0)
    return _icon(f"{variant} {i}", colour, lambda: np.full((SWATCH, SWATCH, 4), colour, np.float32))


def width_of(region) -> float:
    """Width of a region in UI units, which follow its zoom."""
    view = region.view2d
    pixels = view.region_to_view(region.width, 0)[0] - view.region_to_view(0, 0)[0]
    return pixels / (20 * bpy.context.preferences.system.ui_scale)


def draw(layout, tree, spec: CurveSpec, width: float):
    """The graph of a curve of a tree; nothing if a range is empty, which the check of the system tells."""
    g = G.graph(spec)
    if g is None:
        return
    side = min(max(width, SMALLEST), WIDEST) - MARGIN - AXIS
    _plot(layout, f"tree {tree.session_uid}", (spec.type, tuple(sorted(spec.values.items()))), g, side)


def draw_reset(layout, node):
    """The setpoint of an outdoor air reset between its two points; a hint if they are in the wrong order."""
    v = node.values
    points = (
        v.outdoorLowTemperature,
        v.setpointatOutdoorLowTemperature,
        v.outdoorHighTemperature,
        v.setpointatOutdoorHighTemperature,
    )
    g = G.reset_graph(*points)
    if g is None:
        row = layout.row()
        row.alert = True
        row.label(text="Outdoor Low must be below Outdoor High", icon="ERROR")
        return
    layout.label(text=f"{pgettext('Setpoint Temperature')} (°C)", translate=False)
    side = min(max(node.width / 20, SMALLEST), WIDEST) - NODE_MARGIN - AXIS
    _plot(layout, f"node {node.id_data.session_uid} {node.uid}", points, g, side)
    _text(layout, f"{pgettext('Outdoor Temperature')} (°C)", "RIGHT")


def _plot(layout, name: str, values: tuple, g: G.Graph, side: float):
    """A graph with its numbers; `name` is that of the preview, which is made again for other `values`."""
    variant = theme_variant()
    surface, grid, colours, alone = COLOURS[variant]
    picture = _icon(name, (variant, *values), lambda: G.picture(g, surface, grid, colours if g.names else [alone]))

    col = layout.column(align=True)
    row = col.row(align=True)
    numbers = row.column(align=True)
    numbers.ui_units_x = AXIS
    for i, value in enumerate((g.y[1], sum(g.y) / 2, g.y[0])):
        if i:
            gap = numbers.column()
            gap.scale_y = max((side - 3) / 2, 0.01)
            gap.label(text="")
        _text(numbers, G.number(value), "RIGHT")
    row.template_icon(icon_value=picture, scale=side)

    row = col.row(align=True)
    _space(row)
    for text, alignment in ((G.number(g.x[0]), "LEFT"), (g.axis, "CENTER"), (G.number(g.x[1]), "RIGHT")):
        third = row.column(align=True)
        third.ui_units_x = side / 3
        _text(third, text, alignment)

    if g.names:
        row = col.row(align=True)
        for i, text in enumerate(g.names):
            row.label(text=text, icon_value=_swatch(variant, i), translate=False)
    if g.held:
        _text(col, ", ".join(g.held), "CENTER")


def _space(row):
    """The width of the numbers, empty."""
    space = row.column()
    space.ui_units_x = AXIS
    space.label(text="")


def _text(layout, text: str, alignment: str):
    """A label that is not translated."""
    row = layout.row()
    row.alignment = alignment
    row.label(text=text, translate=False)
