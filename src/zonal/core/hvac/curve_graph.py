"""The graph of a performance curve or an outdoor air reset: its values and a picture of them.

A curve with one input is one line. With more inputs the first one runs along the axis, the second one has a line each
for its lowest, middle and highest value, and the others stay in the middle of their range.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

import numpy as np

from .catalog import curve_types
from .spec import AUTOSIZE, CurveSpec

SAMPLES = 129
DIVISIONS = 4  # of both axes
SIZE = 512  # pixels of the picture
LINE_WIDTH = 4.0  # of the picture, which is shown at about half its size
WASH = 0.15  # opacity of the area below a single line
_LIMIT = re.compile(r"minimumValueof(\w)$")
_TERM = re.compile(r"([a-z])(?:POW(\d))?$")


@dataclass(frozen=True)
class Graph:
    """What is drawn of a curve.

    Attributes:
        axis: Text below the middle of the horizontal axis: the input of a curve, for a reset the value there.
        x: Its lowest and highest value.
        y: Lower and upper end of the vertical axis, round numbers.
        lines: Values of the curve, one row per line, evenly spaced over `x`.
        names: The value of the second input for each line, empty if there is only one line.
        held: The inputs that do not change, e.g. `y = 50`.
    """

    axis: str
    x: tuple[float, float]
    y: tuple[float, float]
    lines: np.ndarray
    names: tuple[str, ...] = ()
    held: tuple[str, ...] = ()


def number(value: float) -> str:
    """A short text for a value on an axis."""
    return f"{value:.4g}"


def _skew_normal(x, c1, c2, c3, c4):
    """Exponential skew normal, as in the Engineering Reference of EnergyPlus."""

    def part(z, side):
        erf = np.vectorize(math.erf, otypes=[float])(np.abs(side) / math.sqrt(2.0))
        return np.exp(-0.5 * z**2) * (1.0 + np.copysign(1.0, side) * erf)

    side = (np.exp(c3 * x) * c4 * x - c1) / c2
    return part((x - c1) / c2, side) / part(np.float64(-c1 / c2), np.float64(-c1 / c2))


SPECIAL = {
    "CurveDoubleExponentialDecay": lambda x, a, b, c, d, e: a + b * np.exp(c * x) + d * np.exp(e * x),
    "CurveExponent": lambda x, a, b, c: a + b * x**c,
    "CurveExponentialDecay": lambda x, a, b, c: a + b * np.exp(c * x),
    "CurveExponentialSkewNormal": _skew_normal,
    "CurveRectangularHyperbola1": lambda x, a, b, c: a * x / (b + x) + c,
    "CurveRectangularHyperbola2": lambda x, a, b, c: a * x / (b + x) + c * x,
    "CurveSigmoid": lambda x, a, b, c, d, e: a + b / (1.0 + np.exp((c - x) / d)) ** e,
}


def _all_values(spec: CurveSpec) -> dict:
    """The values of a curve with those a new one has; a limit of the result that is not set is None."""
    values = {f.key: f.default for f in curve_types()[spec.type].fields} | dict(spec.values)
    return {k: None if v == AUTOSIZE else v for k, v in values.items()}


def _polynomial(values: dict, inputs: dict[str, np.ndarray]):
    """Sum of the terms, which the names of the coefficients tell, e.g. `coefficient9xPOW2TIMESY`."""
    total = 0.0
    for key, factor in values.items():
        if not key.startswith("coefficient"):
            continue
        term = re.sub(r"^coefficient\d+", "", key)
        if term != "Constant":
            for part in term.split("TIMES"):
                letter, power = _TERM.match(part[0].lower() + part[1:]).groups()
                factor = factor * inputs[letter] ** int(power or 1)
        total = total + factor
    return total


def evaluate(spec: CurveSpec, inputs: dict[str, np.ndarray]) -> np.ndarray:
    """Values of a curve, within the limits of its result. Not finite where the equation has no value."""
    values = _all_values(spec)
    with np.errstate(all="ignore"):
        if special := SPECIAL.get(spec.type):
            result = special(inputs["x"], *(v for k, v in values.items() if k.startswith("coefficient")))
        else:
            result = _polynomial(values, inputs)
        result = np.array(np.broadcast_to(result, np.broadcast_shapes(*(np.shape(v) for v in inputs.values()))), float)
        low, high = values["minimumCurveOutput"], values["maximumCurveOutput"]
        if low is not None:
            result = np.maximum(result, low)
        return result if high is None else np.minimum(result, high)


def _round_range(low: float, high: float) -> tuple[float, float]:
    """Ends of an axis around the values, so that its divisions are round numbers."""
    if high - low <= 1e-6 * max(abs(low), abs(high), 1e-6):  # a level line, in the middle
        margin = abs(low) or 1.0
        low, high = low - margin, high + margin
    size = 10.0 ** math.floor(math.log10((high - low) / DIVISIONS))
    for step in (size * f for f in (1, 2, 2.5, 3, 4, 5, 6, 8, 10, 20)):
        start = math.floor(low / step + 1e-9)
        if (start + DIVISIONS) * step >= high - 1e-9 * step:
            break
    return start * step, (start + DIVISIONS) * step


def graph(spec: CurveSpec) -> Graph | None:
    """The graph of a curve, None if a range is empty or the equation has no values in it."""
    values = _all_values(spec)
    letters = [m[1] for k in values if (m := _LIMIT.match(k))]
    ranges = {a: (values[f"minimumValueof{a}"], values[f"maximumValueof{a}"]) for a in letters}
    axis, *others = letters
    if ranges[axis][0] >= ranges[axis][1] or any(low > high for low, high in ranges.values()):
        return None
    inputs = {axis: np.linspace(*ranges[axis], SAMPLES)[None, :]}
    names, held = (), ()
    if others:
        second, *rest = others
        levels = np.linspace(*ranges[second], 3)
        inputs[second] = levels[:, None]
        names = tuple(f"{second} = {number(v)}" for v in levels)
        middle = {a: sum(ranges[a]) / 2 for a in rest}
        inputs |= {a: np.array([[v]]) for a, v in middle.items()}
        held = tuple(f"{a} = {number(v)}" for a, v in middle.items())
    lines = evaluate(spec, inputs)
    finite = lines[np.isfinite(lines)]
    if finite.size < 2 or np.abs(finite).max() > 1e30:
        return None
    lines = np.where(np.isfinite(lines), lines, np.nan)  # a gap in the line
    if names and np.allclose(lines, lines[:1], rtol=1e-6, atol=1e-12, equal_nan=True):
        lines, names = lines[:1], ()  # the second input changes nothing
    return Graph(axis, ranges[axis], _round_range(float(finite.min()), float(finite.max())), lines, names, held)


def reset_graph(low: float, at_low: float, high: float, at_high: float) -> Graph | None:
    """The setpoint of an outdoor air reset over the outdoor temperature, None if `low` is not below `high`.

    Args:
        low: Lower outdoor temperature; below it the setpoint stays at `at_low`.
        at_low: Setpoint at `low`.
        high: Higher outdoor temperature; above it the setpoint stays at `at_high`.
        at_high: Setpoint at `high`.
    """
    if low >= high:
        return None
    margin = (high - low) / 2  # so that the two points are on grid lines
    x = (low - margin, high + margin)
    line = np.interp(np.linspace(*x, SAMPLES), (low, high), (at_low, at_high))
    return Graph(number((low + high) / 2), x, _round_range(min(at_low, at_high), max(at_low, at_high)), line[None, :])


def picture(g: Graph, surface, grid, colours, size: int = SIZE) -> np.ndarray:
    """The plot area as RGBA pixels (float32, `size` x `size` x 4), lowest row first.

    Args:
        g: The graph.
        surface: RGB of the background.
        grid: RGB of the grid lines.
        colours: RGB of each line, first the one of the lowest value.
        size: Width and height in pixels.
    """
    px = np.empty((size, size, 4), np.float32)
    px[...] = (*surface, 1.0)

    def blend(cover, colour):
        px[..., :3] += cover[..., None] * (np.asarray(colour, np.float32) - px[..., :3])

    for i in range(DIVISIONS + 1):
        at = min(round(i * size / DIVISIONS), size - 2)
        px[at : at + 2, :, :3] = px[:, at : at + 2, :3] = grid
    column = (np.arange(size) + 0.5) / size * (g.lines.shape[1] - 1)
    row = np.arange(size, dtype=np.float32)[:, None] + 0.5
    half = LINE_WIDTH / 2
    for line, colour in zip(g.lines, colours, strict=False):
        height = (line - g.y[0]) / (g.y[1] - g.y[0]) * size
        height = np.clip(height, half, size - half)  # a line on the edge keeps its width
        y = np.interp(column, np.arange(len(line)), height)
        slope = np.gradient(y)
        away = np.nan_to_num(np.abs(row - y) / np.sqrt(1.0 + slope**2), nan=np.inf)
        if len(g.lines) == 1:
            blend(np.where(row < y, WASH, 0.0), colour)
        blend(np.clip(half + 0.5 - away, 0.0, 1.0), colour)
    return px
