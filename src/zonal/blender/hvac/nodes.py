"""Node classes of the HVAC editor, made from the catalogue (imports bpy).

Every component type has a property group with its fields (`node.values`); the fields of the objects a node owns, such
as the sizing of a loop, are in groups named like their type (`node.SizingPlant`).
"""

from __future__ import annotations

import uuid
from functools import cache
from zlib import crc32

import bpy
from bpy.props import (
    BoolProperty,
    CollectionProperty,
    EnumProperty,
    FloatProperty,
    IntProperty,
    PointerProperty,
    StringProperty,
)

from ...core.hvac import catalog as C
from ...core.hvac import overrides as O
from ...core.hvac import sockets as S
from ...core.hvac import topology
from ...core.hvac.spec import AUTOSIZE, rounded
from ...core.inspector import inspector_schema as K
from ...i18n import pgettext
from ..data import own_fields
from .schemes import ZonalHvacEquipment, ZonalHvacRange, draw_ranges, write_ranges
from .tree import SOCKETS, TREE, changed

GROUPS = {  # group of the menu -> (colour of the nodes, icon)
    O.LOOPS: ((0.16, 0.19, 0.30), "FILE_REFRESH"),
    O.PLANT: ((0.13, 0.22, 0.32), "MATFLUID"),
    O.AIR: ((0.14, 0.29, 0.31), "FORCE_WIND"),
    O.TERMINALS: ((0.13, 0.30, 0.23), "TRIA_DOWN_BAR"),
    O.ZONES: ((0.15, 0.28, 0.17), "HOME"),
    O.CONTROLS: ((0.33, 0.25, 0.12), "DRIVER"),
    O.OPERATION: ((0.34, 0.18, 0.12), "TIME"),
}
# nodes without a catalogue entry: type -> (label, group, width, explanation)
EXTRA = {
    S.MIXER: ("Mixer", O.LOOPS, 160, "Joins parallel branches when something follows them, e.g. a setpoint"),
    S.THERMAL_ZONES: ("Thermal Zones", O.ZONES, 240, "Zones served by the terminals and equipment it is linked to"),
}
WIDTH = 280  # field names of OpenStudio are long
STREAM, BUILT_IN = "STREAM", "PART"
SINGLE, DUAL = "SINGLE", "DUAL"  # ducts of an air loop
HOT_AIR = 40.0  # °C, supply air of a new hot duct; OpenStudio starts with 16.7 °C
CONTEXT = "ZonalHvac"  # translation context without entries: names of components and fields stay English
UNSET = "DEFAULT"  # choice of an ENUM field that is not set in OpenStudio
_LABEL = 0.55  # share of the label in a row with a menu or a name
DIGITS = {
    "W": 1,
    "Pa": 1,
    "°C": 2,
    "K": 2,
    "m³/s·m²": 6,
    "m³/s·person": 5,
}  # decimals by unit; Blender shows more for small numbers
SHORT = {  # names that are too long for a node; the sidebar has the full ones
    "designLoopExitTemperature": "Exit Temperature",
    "loopDesignTemperatureDifference": "Temperature Difference",
    "centralCoolingDesignSupplyAirTemperature": "Supply Air, Cooling",
    "centralHeatingDesignSupplyAirTemperature": "Supply Air, Heating",
    "minimumOutdoorAirFlowRate": "Min Outdoor Air",
    "controllingZoneorThermostatLocation": "Controlling Zone",
    "controllingZone": "Controlling Zone",
    "supplyAirFanOperatingModeSchedule": "Fan Schedule",
    "supplyAirFanPlacement": "Fan Placement",
    "radiantSurfaceType": "Surfaces",
    "temperatureControlType": "Control",
    "hydronicTubingLength": "Tube Length",
    "maximumElectricalPowertoPanel": "Max Power",
    "heatingThrottlingRange": "Throttling Range",
    "heatingControlTemperatureSchedule": "Setpoint",
    "coolingControlTemperatureSchedule": "Setpoint",
    "heatingControlThrottlingRange": "Throttling Range",
    "coolingControlThrottlingRange": "Throttling Range",
    "maximumHotWaterFlow": "Max Water Flow",
    "maximumColdWaterFlow": "Max Water Flow",
    "condensationControlType": "Condensation",
    "heatingHighWaterTemperatureSchedule": "Water, High",
    "heatingLowWaterTemperatureSchedule": "Water, Low",
    "heatingHighControlTemperatureSchedule": "Control, High",
    "heatingLowControlTemperatureSchedule": "Control, Low",
    "coolingHighWaterTemperatureSchedule": "Water, High",
    "coolingLowWaterTemperatureSchedule": "Water, Low",
    "coolingHighControlTemperatureSchedule": "Control, High",
    "coolingLowControlTemperatureSchedule": "Control, Low",
    "priorityControlMode": "Priority",
    "maximumOutdoorAirFlowRate": "Max Outdoor Air",
    "outdoorAirControlType": "Outdoor Air",
    "ventilationRateperUnitFloorArea": "Per Floor Area",
    "ventilationRateperOccupant": "Per Person",
    "economizerControlType": "Economizer",
    "fanPoweratDesignAirFlowRate": "Fan Power",
    "fanPowerMinimumFlowFraction": "Min Flow Fraction",
    "sensibleEffectivenessat100HeatingAirFlow": "Effectiveness, Heating",
    "sensibleEffectivenessat100CoolingAirFlow": "Effectiveness, Cooling",
    "constantMinimumAirFlowFraction": "Min Air Flow Fraction",
    "maximumReheatAirTemperature": "Max Reheat Temp.",
    "maximumSupplyAirFlowRate": "Max Supply Air",
    "maximumDamperAirFlowRate": "Max Air Flow Rate",
    "maximumTerminalAirFlowRate": "Max Air Flow Rate",
    "perPersonVentilationRateMode": "Occupancy",
    "supplyAirFlowRateDuringCoolingOperation": "Supply Air, Cooling",
    "supplyAirFlowRateDuringHeatingOperation": "Supply Air, Heating",
    "minimumSupplyAirTemperature": "Min Supply Air",
    "maximumSupplyAirTemperature": "Max Supply Air",
    "setpointatOutdoorLowTemperature": "Setpoint at Low",
    "setpointatOutdoorHighTemperature": "Setpoint at High",
    "offsetTemperatureDifference": "Offset",
    "minimumSetpointTemperature": "Min Setpoint",
    "maximumSetpointTemperature": "Max Setpoint",
    "referenceCoefficientofPerformance": "COP",
    "grossRatedTotalCoolingCapacity": "Cooling Capacity",
    "grossRatedCoolingCOP": "COP, Cooling",
    "ratedHeatingCOP": "COP, Heating",
    "heatPumpWasteHeatRecovery": "Heat Recovery",
    "ratedHeatingCapacity": "Heating Capacity",
    "ratedCoolingCapacity": "Cooling Capacity",
    "ratedHeatingPowerConsumption": "Power",
    "ratedCoolingPowerConsumption": "Power",
    "ratedHeatingCoefficientofPerformance": "COP",
    "ratedCoolingCoefficientofPerformance": "COP",
    "heatExchangerUFactorTimesAreaValue": "UA Value",
    "heatTransferMeteringEndUseType": "End Use",
    "highFanSpeedAirFlowRate": "High Speed Air Flow",
    "highFanSpeedFanPower": "High Speed Fan Power",
    "heaterThermalEfficiency": "Thermal Efficiency",
    "flowRateFractionSchedule": "Flow Fraction",
    "targetTemperatureSchedule": "Target Temperature",
    "ratedHighSpeedTotalCoolingCapacity": "Capacity, High Speed",
    "ratedLowSpeedTotalCoolingCapacity": "Capacity, Low Speed",
    "designMaximumAirFlowRate": "Max Air Flow Rate",
    "coolerDesignEffectiveness": "Effectiveness",
    "coolerMaximumEffectiveness": "Max Effectiveness",
    "primaryAirDesignFlowRate": "Primary Air Flow",
    "primaryDesignAirFlowRate": "Primary Air Flow",
    "maximumPrimaryAirFlowRate": "Max Primary Air",
    "maximumSecondaryAirFlowRate": "Max Secondary Air",
    "minimumPrimaryAirFlowFraction": "Min Primary Fraction",
    "zoneMinimumAirFlowFraction": "Min Air Flow Fraction",
    "supplyAirVolumetricFlowRate": "Supply Air Flow",
    "maximumChilledWaterFlowRate": "Max Water Flow Rate",
    "heatingSetpointTemperatureSchedule": "Setpoint Schedule",
    "minimumSetpointHumidityRatio": "Min Humidity Ratio",
    "maximumSetpointHumidityRatio": "Max Humidity Ratio",
    "referenceGroundTemperatureObjectType": "Ground Temperature",
}


# --- fields -----------------------------------------------------------------------------------


def attr(key: str) -> str:
    """Property name of a field; Blender allows 63 characters, five are needed for `_auto`."""
    return key if len(key) <= 58 else f"{key[:49]}_{crc32(key.encode()):08x}"


def _touched(self, context):
    """Update callback of the fields."""
    changed(self.id_data)


def _search(category: str, kinds: tuple[str, ...] = ()):
    """Search callback for the names of a schedule, a zone or a performance curve of one of the `kinds`."""

    def search(self, context, edit_text):
        """Suggest the names of the library and the Inspector."""
        from ..panels.props import category_names

        if category == "curve":
            return [c.name for c in self.id_data.zonal_curves if c.kind in kinds]
        return category_names(context.scene, category)

    return search


def _properties(f: C.HvacField) -> dict:
    """The properties of one field; a number that can be autosized has a second one, `<name>_auto`."""
    name = attr(f.key)
    base: dict = {
        "name": f"{f.label} ({f.unit})" if f.unit else f.label,
        "description": f.note,
        "translation_context": CONTEXT,
        "update": _touched,
    }
    limits = {k: v for k, v in (("min", f.min), ("max", f.max)) if v is not None}
    if f.kind in (K.FLOAT, K.AUTOCALC):
        digits = 6 if f.key.startswith("coefficient") else DIGITS.get(f.unit, 3)  # those of curves are small
        props = {name: FloatProperty(**base, **limits, default=float(f.default_value), precision=digits)}
        if f.kind == K.AUTOCALC:
            if f.auto_setter.startswith("reset"):  # e.g. the result of a curve
                auto = BoolProperty(name="No Limit", description="There is no limit", default=f.auto, update=_touched)
            else:
                auto = BoolProperty(
                    name="Autosize", description="EnergyPlus calculates the value", default=f.auto, update=_touched
                )
            props[f"{name}_auto"] = auto
        return props
    if f.kind == K.INT:
        return {name: IntProperty(**base, **{k: int(v) for k, v in limits.items()}, default=int(f.default_value))}
    if f.kind == K.BOOL:
        return {name: BoolProperty(**base, default=bool(f.default_value))}
    if f.kind == K.ENUM:
        items = [(c, c, "") for c in f.choices]
        if f.default is None:
            items.insert(0, (UNSET, "(default)", ""))
        return {name: EnumProperty(**base, items=items, default=f.default or UNSET)}
    if f.kind == K.REF:
        base |= {"search": _search(f.ref, f.curves), "search_options": {"SUGGESTION"}}
    return {name: StringProperty(**base, default=f.default_value)}


def _group_class(t: C.HvacType) -> type:
    """Property group with all fields of a type."""
    ann = {}
    for f in t.fields:
        ann.update(_properties(f))
    attrs = {"__doc__": f"Fields of {t.name}.", "__annotations__": ann}
    return type(f"ZonalHvacFields_{t.name}", (bpy.types.PropertyGroup,), attrs)


def read_group(group, t: C.HvacType) -> dict:
    """The values that differ from a new OpenStudio object, as `spec.NodeSpec.fields` takes them."""
    out = {}
    for f in t.fields:
        name = attr(f.key)
        value = getattr(group, name)
        if f.kind == K.AUTOCALC:
            if getattr(group, f"{name}_auto"):
                if not f.auto:
                    out[f.key] = AUTOSIZE
                continue
            if f.auto:
                out[f.key] = rounded(value)
                continue
        if f.kind in (K.FLOAT, K.AUTOCALC):
            value = rounded(value)
            same = value == rounded(float(f.default_value))
        elif f.kind == K.ENUM:
            same = value in (f.default, UNSET)
        else:
            same = value == f.default_value
        if not same:
            out[f.key] = value
    return out


def write_group(group, t: C.HvacType, values: dict):
    """Set the fields of `values`; a value Blender does not accept, e.g. an unknown choice, is left out."""
    for f in t.fields:
        if f.key not in values:
            continue
        name, value = attr(f.key), values[f.key]
        if f.kind == K.AUTOCALC:
            setattr(group, f"{name}_auto", value == AUTOSIZE)
            if value == AUTOSIZE:
                continue
        try:
            setattr(group, name, value)
        except TypeError:
            pass


# --- drawing ---------------------------------------------------------------------------------


def draw_field(layout, group, f: C.HvacField, label: str = ""):
    """One field: a number without the greyed-out value while it is autosized, names and choices with a label."""
    name, label = attr(f.key), label or f.label
    row = layout.row(align=True)
    if f.kind == K.AUTOCALC and getattr(group, f"{name}_auto"):
        row = row.split(factor=0.68, align=True)
        row.label(text=label, translate=False)
        row.prop(group, f"{name}_auto", toggle=True)
    elif f.kind in (K.ENUM, K.REF, K.STRING):
        row = row.split(factor=_LABEL, align=True)
        row.label(text=label, translate=False)
        empty = {}
        if f.constant is not None:  # what an empty field stands for
            follows = f.key in {key for _type, key in O.THERMOSTAT}
            empty["placeholder"] = pgettext("As Thermostat") if follows else f"{f.constant:g} °C"
        row.prop(group, name, text="", **empty)
    else:
        row.prop(group, name, text=f"{label} ({f.unit})" if f.unit else label, translate=False)
        if f.kind == K.AUTOCALC:
            row.prop(group, f"{name}_auto", text="", icon="LOOP_BACK", toggle=True)


def draw_curve_field(layout, node, t: C.HvacType, group, f: C.HvacField):
    """A field for a performance curve: the name is too long to stand beside it."""
    name = attr(f.key)
    layout.label(text=f.label.removesuffix(" Curve"), translate=False)
    row = layout.row(align=True)
    row.prop(group, name, text="", placeholder=pgettext("Default Curve") if f.curve else pgettext("No Curve"))
    op = row.operator("node.zonal_hvac_curve", text="", icon="FCURVE" if getattr(group, name) else "ADD")
    op.tree, op.node = node.id_data.name, node.name
    op.field = f.key if t.name == node.hvac_type else f"{t.name}.{f.key}"


def references(tree, category: str):
    """``(property group, property name, field)`` of all fields that name a schedule, zone or curve."""
    for node in tree.nodes:
        for t, group in node.field_groups() if hasattr(node, "hvac_type") else ():
            for f in t.fields:
                if f.kind == K.REF and f.ref == category:
                    yield group, attr(f.key), f


@cache
def required(name: str) -> tuple[S.Socket, ...]:
    """Inputs a node cannot do without."""
    sockets = S.sockets(name).inputs
    t = C.types().get(name)
    if name == S.MIXER or (t and t.role == C.LOOP):
        return tuple(s for s in sockets if s.key != S.CONTROLS)
    if t and t.role == C.PLENUM:
        return sockets
    if t is None or t.role not in (C.TERMINAL, C.ZONE_EQUIPMENT):
        return ()
    # a slot that is left empty gets its default, but nobody could link the water of a coil
    water = {p.key for p in t.parts if not p.optional and C.PLANT_DEMAND in C.types()[p.default].places}
    return tuple(s for s in sockets if s.key in ("zones", S.REFRIGERANT) or s.key in water)


@cache
def partners(name: str) -> dict[str, str]:
    """Input -> type of the node its plug button adds."""
    t = C.types().get(name)
    if t is None:
        return {}
    out = {p.key: p.default for p in t.parts} | dict(t.partners)
    if S.sockets(name).input("zones"):
        out["zones"] = S.THERMAL_ZONES
    return out


class HvacNode:
    """What all nodes of the editor have in common; `hvac_type` is the type in the specification."""

    hvac_type = ""

    @classmethod
    def poll(cls, tree):
        """Only in HVAC trees."""
        return tree.bl_idname == TREE

    def init(self, context):
        """Make the sockets of a new node."""
        self.uid = uuid.uuid4().hex
        self.width = EXTRA[self.hvac_type][2] if self.hvac_type in EXTRA else WIDTH
        self.use_custom_color, self.color = True, GROUPS[self.hvac_group][0]
        sockets = S.sockets(self.hvac_type)
        for s in sockets.inputs:
            self.inputs.new(SOCKETS[s.medium], s.label, identifier=s.key, use_multi_input=s.multi)
        for s in sockets.outputs:
            self.outputs.new(SOCKETS[s.medium], s.label, identifier=s.key)
        from .schedules import add_main_sockets  # lazy: they need the nodes

        add_main_sockets(self)
        self.show_sockets()
        if hasattr(self, "ranges"):
            write_ranges(self, ())

    def copy(self, node):
        """A copy is another component; `origin` tells which one it was."""
        self.uid, self.origin = uuid.uuid4().hex, node.uid

    def socket(self, key: str, output: bool = False):
        """The socket with this key, None if there is none."""
        return next((s for s in (self.outputs if output else self.inputs) if s.identifier == key), None)

    def partner(self, key: str) -> str:
        """Type of the node the plug button of an input adds, "" = no button."""
        if key == S.DEMAND and getattr(self, "ducts", SINGLE) == DUAL:
            return "AirTerminalDualDuctVAV"
        return partners(self.hvac_type).get(key, "")

    def hidden_sockets(self) -> set[str]:
        """Keys of the sockets the current use of the node does not have."""
        if hasattr(self, "use"):
            return (
                {"part"}
                if self.use == STREAM
                else {s.key for s in S.sockets(self.hvac_type).outputs if s.medium == S.AIR}
            )
        if hasattr(self, "medium"):
            return {S.WATER} if self.medium == "AIR" else {S.AIR}
        if hasattr(self, "ducts"):
            return {S.SECOND_SUPPLY} if self.ducts == SINGLE else set()
        return set()

    def show_sockets(self):
        """Show the sockets of the current use. Links of the others go first: they would stay without being seen."""
        hidden = self.hidden_sockets()
        for s in (*self.inputs, *self.outputs):
            hide = s.identifier in hidden
            if hide:
                for link in list(s.links):
                    self.id_data.links.remove(link)
            s.hide = hide
        if hasattr(self, "ducts"):
            self.socket(S.SUPPLY).name = "Supply" if self.ducts == SINGLE else S.DUCTS[S.SUPPLY]

    def title(self) -> str:
        """Name for lists and messages."""
        return self.label or self.name

    def field_groups(self) -> list[tuple[C.HvacType, object]]:
        """The type itself and the types it owns, each with its property group."""
        t = C.types().get(self.hvac_type)
        own = [(t, self.values)] if t else []
        return own + [(o, getattr(self, o.name)) for o in owned(self.hvac_type)]

    def schedule_slots(self) -> dict[tuple[str, str], S.ScheduleInput]:
        """Type and key of the schedule fields -> their input."""
        return {(x.owned or self.hvac_type, x.field.key): x for x in S.schedule_inputs(self.hvac_type).values()}

    def main_fields(self) -> list[tuple[object, C.HvacField]]:
        """The fields shown on the node, those of owned types included."""
        # the keys in `main` are always fields of the type (tests/test_hvac_catalog.py)
        return [(group, t.field(key)) for t, group in self.field_groups() for key in t.main]  # ty: ignore[invalid-explicit-return]

    def draw_buttons(self, context, layout):
        """Draw what is missing or wrong, the switch of the use and the main fields."""
        from .check import draw_issues  # lazy: they need the nodes
        from .results import draw_node
        from .schedules import used_name

        wanted = [self.socket(s.key) for s in required(self.hvac_type)]
        missing = [s.name for s in wanted if not (s.is_linked or s.hide)]
        if missing:
            row = layout.row()
            row.alert = True
            row.label(text=f"{pgettext('Missing')}: {', '.join(missing)}", icon="ERROR", translate=False)
        draw_issues(self, layout)
        draw_node(self, layout)
        for prop in ("use", "medium", "ducts"):
            if hasattr(self, prop):
                layout.row(align=True).prop(self, prop, expand=True)
        col = layout.column(align=True)
        schedules = self.schedule_slots()
        for t, group in self.field_groups():
            for key in t.main:
                slot = schedules.get((t.name, key))
                if not (slot and self.socket(slot.identifier)):  # else the socket draws the field
                    draw_field(col, group, t.field(key), SHORT.get(key, ""))
        if self.hvac_type == "SetpointManagerScheduled" and not used_name(self, schedules[self.hvac_type, "schedule"]):
            layout.label(text="No schedule: loop temperature")
        if self.hvac_type == "SetpointManagerOutdoorAirReset":
            from .curve_graph import draw_reset

            draw_reset(layout, self)
        if self.hvac_type == S.THERMAL_ZONES:
            from .zones import draw_zones

            draw_zones(self, layout)
        if hasattr(self, "ranges"):
            draw_ranges(self, layout)

    def draw_buttons_ext(self, context, layout):
        """Draw all fields in the sidebar, in groups."""
        from .schedules import draw_slot

        schedules = self.schedule_slots()
        if self.hvac_type == S.THERMAL_ZONES:
            draw_zone_list(self, layout)
        for i, (t, group) in enumerate(self.field_groups()):
            fields = t.fields
            rest = [f for f in fields if f.key not in t.main]
            if i or self.hvac_type in EXTRA:
                parts = [(t.label, fields)]
            else:
                parts = [
                    (pgettext("Main Values"), [f for f in fields if f.key in t.main]),
                    (pgettext("More Values"), [f for f in rest if f.kind != K.REF]),
                    (pgettext("Schedules and Zones"), [f for f in rest if f.kind == K.REF and f.ref != "curve"]),
                    (pgettext("Performance Curves"), [f for f in rest if f.ref == "curve"]),
                ]
            for j, (title, shown_fields) in enumerate(parts):
                if not shown_fields:
                    continue
                header, body = layout.panel(f"zonal_hvac_{t.name}_{j}", default_closed=bool(i or j))
                header.label(text=title, translate=False)
                if body:
                    col = body.column(align=True)
                    for f in shown_fields:
                        if f.ref == "curve":
                            draw_curve_field(col, self, t, group, f)
                        elif f.ref == "schedule":
                            draw_slot(col, self, schedules[t.name, f.key])
                        else:
                            draw_field(col, group, f)
        own_fields.draw(layout, own_fields.node_owner(self), self)

    def draw_label(self):
        """Title without a label by the user; folded nodes also tell their most important value."""
        main = self.main_fields() if self.hide else []
        # with the number of the name, as lists and messages show it
        head = self.name if self.name.startswith(f"{self.bl_label}.") else self.bl_label
        if self.hide and self.hvac_type == S.THERMAL_ZONES:
            return f"{head}: {len(self.zones)}"
        if not main:
            return head
        group, f = main[0]
        name = attr(f.key)
        value = getattr(group, name)
        if f.ref == "schedule":
            from .schedules import used_name

            slots = self.schedule_slots().values()
            value = next(used_name(self, x) for x in slots if x.field is f)
        elif f.kind == K.AUTOCALC and getattr(group, f"{name}_auto"):
            value = "Autosize"
        elif isinstance(value, float):
            value = f"{value:.4g} {f.unit}".rstrip()
        return f"{head}: {value}" if value != "" else head


@cache
def owned(name: str) -> tuple[C.HvacType, ...]:
    """Types whose fields are on the node of `name`; Thermal Zones has those of a zone."""
    return C.owned_by("ThermalZone" if name == S.THERMAL_ZONES else name)


# --- thermal zones ----------------------------------------------------------------------------


class ZonalHvacZone(bpy.types.PropertyGroup):
    """One thermal zone of a Thermal Zones node."""

    name: StringProperty(name="Thermal Zone", search=_search("zone"), search_options={"SUGGESTION"}, update=_touched)


class ZONAL_UL_hvac_zones(bpy.types.UIList):
    """Zones of a Thermal Zones node."""

    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        """Draw the name as a label: a field with `search` takes the click, so the row could not be chosen."""
        layout.label(text=item.name, translate=False, icon="HOME")


def draw_zone_list(node, layout):
    """The zones with buttons to add and remove one, below them the name of the chosen one."""
    row = layout.row()
    row.template_list("ZONAL_UL_hvac_zones", "", node, "zones", node, "zone_index", rows=5)
    col = row.column(align=True)
    for remove, icon in ((False, "ADD"), (True, "REMOVE")):
        op = col.operator("node.zonal_hvac_zone", text="", icon=icon)
        op.tree, op.node, op.remove = node.id_data.name, node.name, remove
    if 0 <= node.zone_index < len(node.zones):
        layout.prop(node.zones[node.zone_index], "name")


def set_zones(node, names):
    """Replace the zones of a Thermal Zones node."""
    node.zones.clear()
    for name in dict.fromkeys(names):
        node.zones.add().name = name
    node.zone_index = 0
    changed(node.id_data)


# --- classes ----------------------------------------------------------------------------------


def idname(hvac_type: str) -> str:
    """`bl_idname` of the node class of a type."""
    return f"ZonalHvac{hvac_type}"


def _switched(self, context):
    """Update callback of the use of a node."""
    self.show_sockets()
    changed(self.id_data)


def _use():
    return EnumProperty(
        name="Use",
        items=[
            (STREAM, "In Stream", "A component of an air loop or of the outdoor air"),
            (BUILT_IN, "Built In", "Part of an air terminal, of zone equipment or of a unitary system"),
        ],
        update=_switched,
    )


def _medium():
    return EnumProperty(
        name="Medium",
        items=[("AIR", "Air", "For an air loop"), ("WATER", "Water", "For a plant loop")],
        default="WATER",
        update=_switched,
    )


def _ducts_switched(self, context):
    """A hot duct needs a design temperature that heats, unless the user has chosen one."""
    sizing, name = self.SizingSystem, topology.HOT_DUCT
    if self.ducts == DUAL and not sizing.is_property_set(name):
        setattr(sizing, name, HOT_AIR)
    _switched(self, context)


def _ducts():
    return EnumProperty(
        name="Ducts",
        items=[
            (SINGLE, "One Duct", "All terminals get the same air"),
            (
                DUAL,
                "Two Ducts",
                (
                    "A hot and a cold duct lead to dual duct terminals. With the terminal for outdoor air "
                    "the first one is the outdoor air, the second one recirculated air"
                ),
            ),
        ],
        update=_ducts_switched,
    )


def _node_class(name: str) -> type:
    """The node class of a type."""
    t = C.types().get(name)
    if t:
        label, group, note = t.label, t.group, t.note
    else:
        label, group, _width, note = EXTRA[name]
    sockets = S.sockets(name)
    ann: dict = {"uid": StringProperty(options={"HIDDEN"}), "origin": StringProperty(options={"HIDDEN"})}
    if t:
        ann["values"] = PointerProperty(type=FIELD_CLASSES[name])
    for o in owned(name):
        ann[o.name] = PointerProperty(type=FIELD_CLASSES[o.name])
    if sockets.output("part") and any(s.medium == S.AIR for s in sockets.outputs):
        ann["use"] = _use()
    if t and t.role == C.SETPOINT and len(sockets.inputs) > 1:
        ann["medium"] = _medium()
    if sockets.input(S.SECOND_SUPPLY):
        ann["ducts"] = _ducts()
    if t and t.role == C.SCHEME:
        ann["ranges"] = CollectionProperty(type=ZonalHvacRange)
    if name == S.THERMAL_ZONES:
        ann |= {"zones": CollectionProperty(type=ZonalHvacZone), "zone_index": IntProperty()}
    ann["own_fields"] = own_fields.own_fields_property()
    attrs = {
        "__doc__": note or label,
        "__annotations__": ann,
        "bl_idname": idname(name),
        "bl_label": label,
        "bl_description": note,
        "bl_icon": GROUPS[group][1],
        "hvac_type": name,
        "hvac_group": group,
    }
    return type(idname(name), (HvacNode, bpy.types.Node), attrs)


FIELD_CLASSES = {name: _group_class(t) for name, t in (C.types() | C.curve_types()).items()}
NODE_CLASSES = {name: _node_class(name) for name in (*C.types(), *EXTRA) if S.sockets(name) is not None}
CLASSES = (
    ZonalHvacEquipment,
    ZonalHvacRange,
    ZonalHvacZone,
    ZONAL_UL_hvac_zones,
    *FIELD_CLASSES.values(),
    *NODE_CLASSES.values(),
)


def register():
    """Register the property groups and the nodes."""
    for c in CLASSES:
        bpy.utils.register_class(c)


def unregister():
    """Undo `register`."""
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
