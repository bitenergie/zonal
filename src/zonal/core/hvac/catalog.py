"""The HVAC component types with their fields, loaded from the generated `catalog.json`.

The file is written by `scripts/hvac_catalog.py` from the installed openstudio wheel and `overrides.py`; never edit it.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from ..inspector.inspector_schema import AUTOCALC, BOOL, FLOAT, INT

PATH = Path(__file__).with_name("catalog.json")

# What a component looks like in the graph; decides its sockets
LOOP, OUTDOOR_AIR, STRAIGHT, WATER_AIR = "loop", "outdoor_air", "straight", "water_air"
WATER_WATER, AIR_AIR, TERMINAL = "water_water", "air_air", "terminal"
ZONE_EQUIPMENT, SETPOINT, OWNED = "zone_equipment", "setpoint", "owned"
UNITARY = "unitary"  # in the supply air, with fan and coils built in
OUTDOOR_UNIT = "outdoor_unit"  # serves the VRF units in the zones, cooled by air or by a plant loop
PLENUM = "plenum"  # a zone the air of others goes through
MANAGER, SCHEME = "manager", "scheme"  # linked to a loop: when it runs, and which equipment
CURVE = "curve"  # not a node: a performance curve

# Places a component accepts
AIR_SUPPLY, AIR_DEMAND, PLANT_SUPPLY, PLANT_DEMAND = "air_supply", "air_demand", "plant_supply", "plant_demand"
OUTDOOR_STREAM, RELIEF_STREAM, ZONE = "outdoor_stream", "relief_stream", "zone"
AIR_CONTROLS, PLANT_CONTROLS = "air_controls", "plant_controls"


@dataclass(frozen=True)
class HvacField:
    """One editable value of a component.

    Attributes:
        key: Setter without `set`, e.g. `nominalCapacity`.
        label: Name in the OpenStudio data dictionary.
        kind: Field kind of `inspector_schema`; `AUTOCALC` = number that can be autosized.
        setter: OpenStudio method that applies the value.
        default: Value in a new object; None = not set.
        unit: SI unit as shown to the user.
        ref: What a `REF` field names: schedule, curve or zone.
        choices: Allowed values of an `ENUM` field.
        min: Lower limit, None = no limit.
        max: Upper limit, None = no limit.
        auto_setter: Method that switches back to autosizing (`AUTOCALC` only).
        auto: True if a new object is autosized (`AUTOCALC` only).
        whole: True for a number without decimals (`AUTOCALC` only, else the kind tells).
        curves: Types of performance curve the field accepts (`ref` "curve" only).
        curve: Type of the curve a new object has, "" = none.
        curve_values: Its values that differ from a new curve, as pairs.
        constant: Temperature in °C of the schedule a new object has (`ref` "schedule" only), None = no such schedule.
        note: Explanation from the data dictionary.
    """

    key: str
    label: str
    kind: str
    setter: str
    default: object = None
    unit: str = ""
    ref: str = ""
    choices: tuple[str, ...] = ()
    min: float | None = None
    max: float | None = None
    auto_setter: str = ""
    auto: bool = False
    whole: bool = False
    curves: tuple[str, ...] = ()
    curve: str = ""
    curve_values: tuple[tuple[str, float], ...] = ()
    constant: float | None = None
    note: str = ""

    @property
    def default_value(self):
        """The default, or the empty value of the kind: Blender has no unset numbers."""
        if self.default is not None:
            return self.default
        return {FLOAT: 0.0, AUTOCALC: 0.0, INT: 0, BOOL: False}.get(self.kind, "")


@dataclass(frozen=True)
class PartSlot:
    """A place for a built-in component, e.g. the reheat coil of a terminal.

    Attributes:
        key: Name in the specification.
        label: Text of the socket.
        setter: OpenStudio method that replaces the part.
        getter: OpenStudio method that returns the part.
        default: Type created when nothing is linked.
        allowed: Types OpenStudio accepts here.
        optional: True if nothing is created when nothing is linked.
    """

    key: str
    label: str
    setter: str
    getter: str
    default: str
    allowed: tuple[str, ...]
    optional: bool = False

    @property
    def is_fan(self) -> bool:
        """Whether the slot is for a fan."""
        return self.default.startswith("Fan")


@dataclass(frozen=True)
class HvacType:
    """One OpenStudio component type.

    Attributes:
        name: OpenStudio class.
        label: Name of the node.
        group: Section of the Add menu; "" if it is not a node.
        role: Kind of node (`LOOP`, `STRAIGHT`, ...).
        places: Where OpenStudio accepts it (`AIR_SUPPLY`, ...).
        fields: All editable values.
        main: Keys of the fields shown on the node itself (of the owner, for `OWNED`).
        parts: Built-in components.
        owners: Types whose node shows the fields of this one (`OWNED` only).
        partners: Input socket -> type its plug button adds.
        needs: Keys of the fields EnergyPlus cannot do without.
        variables: Number of inputs (`CURVE` only).
        limits: Lowest and highest value of the ranges (`SCHEME` only).
        unit: Unit of the ranges (`SCHEME` only).
        note: Explanation from the data dictionary.
    """

    name: str
    label: str
    group: str
    role: str
    places: tuple[str, ...] = ()
    fields: tuple[HvacField, ...] = ()
    main: tuple[str, ...] = ()
    parts: tuple[PartSlot, ...] = ()
    owners: tuple[str, ...] = ()
    partners: tuple[tuple[str, str], ...] = ()
    needs: tuple[str, ...] = ()
    variables: int = 0
    limits: tuple[float, ...] = ()
    unit: str = ""
    note: str = ""

    def field(self, key: str) -> HvacField | None:
        """The field with this key, None if there is none."""
        return next((f for f in self.fields if f.key == key), None)


def _tuples(values: dict) -> dict:
    """JSON lists as tuples, so the dataclasses are immutable."""

    def convert(v):
        return tuple(convert(x) for x in v) if isinstance(v, list) else v

    return {k: convert(v) for k, v in values.items()}


def from_dict(data: dict) -> HvacType:
    """One type of the JSON file."""
    return HvacType(
        **_tuples({k: v for k, v in data.items() if k not in ("fields", "parts")}),
        fields=tuple(HvacField(**_tuples(f)) for f in data.get("fields", ())),
        parts=tuple(PartSlot(**_tuples(p)) for p in data.get("parts", ())),
    )


@cache
def _data() -> dict:
    return json.loads(PATH.read_text(encoding="utf-8"))


@cache
def types() -> dict[str, HvacType]:
    """All component types by OpenStudio class name, in the order of the Add menu."""
    return {t["name"]: from_dict(t) for t in _data()["types"]}


@cache
def curve_types() -> dict[str, HvacType]:
    """The kinds of performance curves by OpenStudio class name, those with fewer inputs first."""
    return {t["name"]: from_dict(t) for t in _data()["curves"]}


def field_of(node_type: str, key: str) -> HvacField | None:
    """The field a key of `spec.NodeSpec.fields` stands for, which can be one of an owned object."""
    owned, _dot, name = key.rpartition(".")
    t = types().get(owned or node_type)
    return t.field(name) if t else None


def schedules_of(node) -> set[str]:
    """Names of the schedules the fields of a `spec.NodeSpec` refer to."""
    fields = ((field_of(node.type, key), value) for key, value in node.fields.items())
    return {str(value) for f, value in fields if value and f and f.ref == "schedule"}


def object_name(node, zone: str | None = None) -> str:
    """Name of the OpenStudio object of a `spec.NodeSpec`: its own or its type, plus the zone it is a copy for.

    Without the comma of the type labels, which EnergyPlus would show as `&#44`.
    """
    t = types().get(node.type)
    name = node.name or (t.label.replace(",", "") if t else node.type)
    return f"{name} {zone}" if zone else name


def is_dual_duct(name: str) -> bool:
    """Whether a type is an air terminal with an inlet for each of two ducts."""
    return name.startswith("AirTerminalDualDuct")


@cache
def owned_by(owner: str) -> tuple[HvacType, ...]:
    """Types whose fields belong on the node of `owner`, e.g. the sizing object of a loop."""
    return tuple(t for t in types().values() if owner in t.owners)


@cache
def built_in() -> frozenset[str]:
    """Types that fit into a part slot and so need the *Built In* mode."""
    return frozenset(name for t in types().values() for p in t.parts for name in p.allowed)
