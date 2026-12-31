"""Every field of an OpenStudio object, also those Zonal has no control for: description, checks and setting them.

A value is plain text, as in the .osm. The list at the end of an object (g-functions of a ground heat exchanger, ...) is
one value: numbers with commas between them, groups with semicolons.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from ..hvac import catalog as C
from ..hvac import factory
from ..inspector import inspector_schema as S
from .kept import GEOMETRY

EXTRA = "zonalFields"  # scene extra with the values, see `Value`
FLOAT, INT, CHOICE, TEXT, REF, LIST = "float", "int", "choice", "text", "ref", "list"
AUTO = ("autosize", "autocalculate")
SCHEDULES = {"ScheduleNames", "ScheduleTypeLimitsNames"}
# References a component may have by hand; the others connect it, which the links of its node do
FREE = {*SCHEDULES, "UndisturbedGroundTempModels", "DesignSpecificationOutdoorAirNames"}
WIRING = re.compile(r"\b(Nodes?|Port|Branch|Connector|Vertices|Splitter|Mixer|Object Type|Rendering)\b|List Name$")
PLACE = re.compile(
    r"^(Space Name|(Position|Origin) .*|(Psi|Theta|Phi) Rotation .*|[XY] Length)$"
)  # of an empty in the scene
KEPT_BY_SCENE = {"OS_ThermalZone": {"Use Ideal Air Loads"}}  # another way to say what a field of Zonal says


@dataclass(frozen=True)
class Field:
    """A field.

    Attributes:
        label: Its name in the data dictionary of OpenStudio, which also identifies it. For a list the names of a group.
        kind: What it takes: `FLOAT`, `INT`, `CHOICE`, `TEXT`, `REF` (name of another object) or `LIST`.
        unit: Unit in the notation of OpenStudio.
        default: Value while it is empty.
        note: Description.
        choices: Allowed values of a `CHOICE`.
        refs: Kinds of objects a `REF` accepts, in the words of the data dictionary.
        size: Values in one group of a `LIST`.
    """

    label: str
    kind: str
    unit: str = ""
    default: str = ""
    note: str = ""
    choices: tuple[str, ...] = ()
    refs: tuple[str, ...] = ()
    size: int = 0


@dataclass(frozen=True)
class Value:
    """A value the user has set.

    Attributes:
        where: "node" (of an HVAC tree), "object" (of Blender) or "item" (of the Inspector).
        name: uid of the node or name of the object.
        type: Type of the OpenStudio object, e.g. `OS_Surface`. For a node also a type it owns, like the sizing of a loop.
        field: `Field.label`.
        value: The text.
    """

    where: str
    name: str
    type: str
    field: str
    value: str


def dumps(values: Iterable[Value]) -> str:
    """The values as JSON, "" without any."""
    data = [[v.where, v.name, v.type, v.field, v.value] for v in values]
    return json.dumps(data, ensure_ascii=False) if data else ""


def loads(text) -> list[Value]:
    """The opposite of `dumps`; damaged text gives no values."""
    try:
        return [Value(*map(str, x)) for x in json.loads(text)] if text else []
    except (TypeError, ValueError):
        return []


# --- the data dictionary ---------------------------------------------------------------------


def idd_type(openstudio, name: str) -> str:
    """Type of an OpenStudio class, a type of the Inspector or of the HVAC catalogue."""
    cls = getattr(openstudio.model, name, None)
    return cls.iddObjectType().valueName() if hasattr(cls, "iddObjectType") else ""


def _plain(text: str) -> str:
    return "".join(c for c in text.lower() if c.isalnum())


def _known(openstudio, kind: str) -> tuple[set[str], bool]:
    """Names of the fields Zonal has itself, and whether the type is part of an HVAC system."""
    out, system = set(), False
    for t in C.types().values():
        if idd_type(openstudio, t.name) == kind:
            system = True
            out |= {_plain(x) for f in t.fields for x in (f.key, f.setter.removeprefix("set"))}
    for t in S.TYPES.values():
        if idd_type(openstudio, t.name) == kind:
            out |= {_plain(x) for f in t.fields for x in (f.key, f.setter.removeprefix("set")) if x}
    return out | {_plain(x) for x in (GEOMETRY.get(kind) or set()) | KEPT_BY_SCENE.get(kind, set())}, system


_KINDS = {"RealType": FLOAT, "IntegerType": INT, "ChoiceType": CHOICE, "ObjectListType": REF}
_fields: dict[str, tuple[Field, ...]] = {}


def _field(f) -> Field:
    p = f.properties()
    get = lambda x: x.get() if x.is_initialized() else ""
    kind = _KINDS.get(p.type.valueName(), TEXT)
    choices = tuple(k.name() for k in f.keys()) if kind == CHOICE else ()
    note = " ".join(p.note.split())
    return Field(f.name(), kind, get(p.units), get(p.stringDefault), note, choices, tuple(p.objectLists))


def fields_of(openstudio, kind: str) -> tuple[Field, ...]:
    """The fields of a type Zonal has no control for, in the order of the data dictionary; a list comes last."""
    if kind not in _fields:
        idd = openstudio.IdfObject(openstudio.IddObjectType(kind)).iddObject()
        known, system = _known(openstudio, kind)
        placed = any(t.backing == "empty" and idd_type(openstudio, t.name) == kind for t in S.TYPES.values())
        out = []
        for f in map(_field, idd.nonextensibleFields()):
            wired = f.kind == REF and (
                set(f.refs) & {"ConnectionNames", "PortLists"} or (system and not set(f.refs) & FREE)
            )
            wired = wired or bool(WIRING.search(f.label) or (placed and PLACE.search(f.label)))
            names = {_plain(f.label), _plain(f.label.removesuffix(" Name"))}
            if f.label not in ("Handle", "Name") and not wired and not names & known:
                out.append(f)
        group = [_field(f) for f in idd.extensibleGroup()]
        if group and kind not in GEOMETRY and not any(f.kind == REF for f in group):
            label = ", ".join(f.label for f in group)
            out.append(Field(label, LIST, ", ".join(f.unit for f in group if f.unit), size=len(group)))
        _fields[kind] = tuple(out)
    return _fields[kind]


# --- values ----------------------------------------------------------------------------------


def table(text: str) -> list[str]:
    """The values of a list, from any usual notation: a spreadsheet, columns, Python lists, one long row."""
    return [x for x in re.split(r"[;,\s()\[\]{}]+", text) if x]


def table_text(values: list[str], size: int) -> str:
    """Values of a list in the notation of this module."""
    return "; ".join(", ".join(values[i : i + size]) for i in range(0, len(values), size))


def problem(kind: str, value: str, size: int = 0) -> str:
    """Why a value cannot be right, "" if it can."""
    value = value.strip()
    if kind == LIST:
        found = table(value)
        if any(problem(FLOAT, x) for x in found):
            return "not a number"
        return "a group is not complete" if size and len(found) % size else ""
    if kind in (FLOAT, INT) and value and value.lower() not in AUTO:
        try:
            number = float(value)
        except ValueError:
            return "not a number"
        if not math.isfinite(number):
            return "not a number"
        if kind == INT and number != int(number):
            return "not a whole number"
    return ""


def set_value(openstudio, obj, field: str, value: str) -> str:
    """Set a field of an object of the model; returns what is wrong, "" if it is done."""
    kind, value = obj.iddObject().type().valueName(), value.strip()
    f = next((x for x in fields_of(openstudio, kind) if x.label == field), None)
    if f is None:
        return "there is no such field"
    if wrong := problem(f.kind, value, f.size):
        return wrong
    if f.kind == LIST:
        old, new = obj.idfObject(), table(value)
        obj.clearExtensibleGroups()
        for i in range(0, len(new), f.size):
            group = obj.pushExtensibleGroup()
            if group.empty() or not all(group.setString(k, x) for k, x in enumerate(new[i : i + f.size])):
                obj.clearExtensibleGroups()
                for old_group in old.extensibleGroups():
                    obj.pushExtensibleGroup(old_group.fields())
                return f"OpenStudio refused {', '.join(new[i : i + f.size])}"
        return ""
    index = next(i for i, x in enumerate(obj.iddObject().nonextensibleFields()) if x.name() == field)
    if f.kind == INT and value and value.lower() not in AUTO:
        value = str(int(float(value)))
    if not obj.setString(index, value):
        return f"there is no {value}" if f.kind == REF else "OpenStudio refused it"
    return ""


def apply(openstudio, model, values: list[Value], find: Callable[[Value], list], warn: Callable[[str], None]) -> None:
    """Set the values of the user, after everything else.

    Args:
        openstudio: The openstudio module.
        model: The complete model.
        values: The values.
        find: Gives the objects of the model an "object" or "node" stands for.
        warn: Called with the text of every problem.
    """
    for v in values:
        if v.where == "item":
            kind = openstudio.IddObjectType(v.type)
            found = model.getObjectByTypeAndName(kind, v.name)
            everything = model.getObjectsByType(kind)
            unique = len(everything) == 1 and everything[0].iddObject().properties().unique
            objects = [found.get()] if found.is_initialized() else list(everything) if unique else []
        else:
            objects = find(v)
        for obj in objects:
            if wrong := set_value(openstudio, obj, v.field, v.value):
                name = obj.nameString() or v.name
                warn(f"{name}: {v.field} = {v.value[:40]}: {wrong}")


def of_component(openstudio, component, kind: str):
    """The component itself, or the object of another type it owns; None if there is none."""
    if component.iddObject().type().valueName() == kind:
        return component
    for t in C.types().values():
        if t.owners and idd_type(openstudio, t.name) == kind:
            return factory.owned(component, t.name, openstudio)
    return None
