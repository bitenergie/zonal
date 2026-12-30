"""Plain description of the HVAC systems of a building: nodes and links, independent of Blender and OpenStudio.

It travels as JSON from the node editor to the model builder and back.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field

VERSION = 1
AUTOSIZE = "autosize"  # value of a field that is autosized although a new object is not


class SpecError(ValueError):
    """The JSON text is not a usable specification."""


def rounded(value: float) -> float:
    """Seven significant digits, what Blender's floats keep."""
    return float(f"{value:.7g}")


@dataclass(frozen=True)
class RangeSpec:
    """One range of an operation scheme.

    Attributes:
        limit: Upper limit of the range, None = no limit. The range starts where the one before ends.
        equipment: Nodes that run in the range, the first has priority.
    """

    limit: float | None = None
    equipment: tuple[str, ...] = ()


@dataclass(frozen=True)
class NodeSpec:
    """One node.

    Attributes:
        uid: Identifier that stays the same when the node is renamed.
        type: OpenStudio class, or `sockets.MIXER` / `sockets.THERMAL_ZONES`.
        name: Name given by the user; "" = none.
        fields: Values that differ from the default, by field key. Fields of an owned object have its type in front:
            `SizingPlant.designLoopExitTemperature`. `AUTOSIZE` switches a number to autosizing.
        zones: Names of the thermal zones (`sockets.THERMAL_ZONES` only).
        location: Position in the node editor, None = to be arranged.
        ranges: Ranges of an operation scheme, from low to high.
    """

    uid: str
    type: str
    name: str = ""
    fields: dict = field(default_factory=dict)
    zones: tuple[str, ...] = ()
    location: tuple[float, float] | None = None
    ranges: tuple[RangeSpec, ...] = ()


@dataclass(frozen=True)
class LinkSpec:
    """One link.

    Attributes:
        source: Node the link starts at.
        output: Key of its output.
        target: Node the link ends at.
        input: Key of its input.
        order: Position among the links of the same input, 0 = top.
    """

    source: str
    output: str
    target: str
    input: str
    order: int = 0


@dataclass(frozen=True)
class CurveSpec:
    """One performance curve; the fields of the nodes refer to it by name.

    Attributes:
        name: Name, unique in the specification.
        type: OpenStudio class, e.g. `CurveBiquadratic`.
        values: Coefficients and limits that differ from a new curve, by field key.
    """

    name: str
    type: str
    values: dict = field(default_factory=dict)


@dataclass(frozen=True)
class HvacSpec:
    """All systems of a building."""

    nodes: tuple[NodeSpec, ...] = ()
    links: tuple[LinkSpec, ...] = ()
    curves: tuple[CurveSpec, ...] = ()


def dumps(spec: HvacSpec) -> str:
    """The specification as JSON text; empty values are left out."""

    def short(item):
        return {k: v for k, v in asdict(item).items() if v not in ("", None, {}, ())}

    def node(n):
        ranges = {"ranges": [[r.limit, list(r.equipment)] for r in n.ranges]} if n.ranges else {}
        return short(n) | ranges

    links = [[x.source, x.output, x.target, x.input, x.order] for x in spec.links]
    data = {"version": VERSION, "nodes": [node(n) for n in spec.nodes], "links": links}
    if spec.curves:
        data["curves"] = [short(c) for c in spec.curves]
    return json.dumps(data, ensure_ascii=False)


def _node(data: dict) -> NodeSpec:
    """A node from its JSON object."""
    location = data.get("location")
    return NodeSpec(
        **{
            **data,
            "zones": tuple(data.get("zones", ())),
            "ranges": tuple(RangeSpec(limit, tuple(uids)) for limit, uids in data.get("ranges", ())),
            "location": None if location is None else (float(location[0]), float(location[1])),
        }
    )


def loads(text: str) -> HvacSpec:
    """The specification from JSON text. Raises SpecError if it is damaged or from a newer version."""
    try:
        data = json.loads(text)
        version = data["version"]
        if version > VERSION:
            raise SpecError(f"made by a newer version of Zonal (format {version}, known {VERSION})")
        spec = HvacSpec(
            tuple(_node(n) for n in data["nodes"]),
            tuple(LinkSpec(*x) for x in data["links"]),
            tuple(CurveSpec(**c) for c in data.get("curves", ())),
        )
    except SpecError:
        raise
    except (ValueError, KeyError, TypeError, IndexError, AttributeError) as e:
        raise SpecError(f"not a valid HVAC description: {e}") from e
    if len({n.uid for n in spec.nodes}) != len(spec.nodes):
        raise SpecError("two nodes have the same uid")
    if len({c.name for c in spec.curves}) != len(spec.curves):
        raise SpecError("two curves have the same name")
    return spec
