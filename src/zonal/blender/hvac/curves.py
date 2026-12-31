"""Performance curves of an HVAC tree: storage, commands and the panel in the sidebar (imports bpy).

The curves belong to the tree (`tree.zonal_curves`), the fields of the nodes refer to them by name. An empty field stands
for the curve OpenStudio gives a new component.
"""

from __future__ import annotations

import bpy
from bpy.props import CollectionProperty, EnumProperty, IntProperty, PointerProperty, StringProperty

from ...core.hvac import catalog as C
from ...core.hvac.factory import curve_name
from ...core.hvac.spec import CurveSpec
from ...core.hvac.topology import CURVE_CHOICES
from ...core.inspector.inspector_schema import AUTOCALC
from ...core.tools_core import unique_name
from ...i18n import pgettext
from . import curve_graph
from . import nodes as N
from .tree import TREE, NodeOperator, changed, is_hvac

# Kind of a new curve for a field without a default one, the first that fits
USUAL = ("CurveQuadratic", "CurveBiquadratic", "CurveCubic", "CurveQuadLinear", "CurveQuintLinear")
COEFFICIENT = "coefficient"


def values_of(curve):
    """Property group with the values of the current kind."""
    return getattr(curve, curve.kind)


def _get_title(self):
    """The name shown is the stored one."""
    return self.name


def _set_title(self, value):
    """Rename the curve, and in the fields that use it."""
    tree, old = self.id_data, self.name
    if not value or value == old:
        return
    self.name = unique_name(value, {c.name for c in tree.zonal_curves})
    for group, name, _f in N.references(tree, "curve"):
        if getattr(group, name) == old:
            setattr(group, name, self.name)
    changed(tree)


def _kind_changed(self, context):
    """Another kind takes over the values both have; other coefficients start at 0, so the curve stays the same."""
    if self.last == self.kind:
        return
    old, new = C.curve_types().get(self.last), C.curve_types()[self.kind]
    if old:
        source, target = getattr(self, old.name), values_of(self)
        for f in new.fields:
            name = N.attr(f.key)
            if old.field(f.key):
                setattr(target, name, getattr(source, name))
                if f.kind == AUTOCALC:
                    setattr(target, f"{name}_auto", getattr(source, f"{name}_auto"))
            elif f.key.startswith(COEFFICIENT):
                setattr(target, name, 0.0)
    self.last = self.kind
    changed(self.id_data)


def _curve_class() -> type:
    """Property group of a curve with a group of values for every kind."""
    kinds = C.curve_types()
    ann = {
        "name": StringProperty(options={"HIDDEN"}),
        "title": StringProperty(name="Name", get=_get_title, set=_set_title),
        "kind": EnumProperty(
            name="Kind",
            description="Form of the equation",
            items=[(t.name, t.label, t.note) for t in kinds.values()],
            default=USUAL[0],
            translation_context=N.CONTEXT,
            update=_kind_changed,
        ),
        "last": StringProperty(default=USUAL[0], options={"HIDDEN"}),
    }
    ann |= {name: PointerProperty(type=N.FIELD_CLASSES[name]) for name in kinds}
    attrs = {"__doc__": "One performance curve of an HVAC tree.", "__annotations__": ann}
    return type("ZonalHvacCurve", (bpy.types.PropertyGroup,), attrs)


ZonalHvacCurve = _curve_class()


# --- curves of a tree -------------------------------------------------------------------------


def read_curve(curve) -> CurveSpec:
    """The specification of a curve."""
    return CurveSpec(curve.name, curve.kind, N.read_group(values_of(curve), C.curve_types()[curve.kind]))


def read_curves(tree) -> tuple[CurveSpec, ...]:
    """The curves of a tree, used or not."""
    return tuple({c.name: read_curve(c) for c in reversed(tree.zonal_curves)}.values())[::-1]


def add_curve(tree, spec: CurveSpec):
    """Add a curve; the name gets a number if it is taken."""
    name = unique_name(spec.name, {c.name for c in tree.zonal_curves})
    curve = tree.zonal_curves.add()
    curve.name = name
    curve.last = curve.kind = spec.type  # in this order, so nothing is taken over from another kind
    N.write_group(values_of(curve), C.curve_types()[spec.type], spec.values)
    return curve


def add_curves(tree, specs) -> dict[str, str]:
    """Add the curves of a specification, those the tree has already only once.

    Returns:
        Name in the specification -> name in the tree. Curves of an unknown kind are left out.
    """
    there = {c.name: read_curve(c) for c in tree.zonal_curves}
    names = {}
    for spec in specs:
        if spec.type not in C.curve_types():
            continue
        same = there.get(spec.name)
        equal = same is not None and (same.type, same.values) == (spec.type, spec.values)
        names[spec.name] = spec.name if equal else add_curve(tree, spec).name
    return names


def first_curve(node, t: C.HvacType, f: C.HvacField) -> CurveSpec:
    """What the button of an empty field starts with: the default curve, else one that is 1 everywhere."""
    title = curve_name(f, node.label or t.label)
    if f.curve:
        return CurveSpec(title, f.curve, dict(f.curve_values))
    kind = next((k for k in USUAL if k in f.curves), f.curves[0])
    keys = [x.key for x in C.curve_types()[kind].fields if x.key.startswith(COEFFICIENT)]
    return CurveSpec(title, kind, {k: float(k.endswith("Constant")) for k in keys})


# --- commands ---------------------------------------------------------------------------------


class NODE_OT_zonal_hvac_curve(NodeOperator, bpy.types.Operator):
    """Edit the curve of a field."""

    bl_idname = "node.zonal_hvac_curve"
    bl_label = "Edit Performance Curve"
    bl_description = "Show the curve in the panel Performance Curves. An empty field gets a copy of the default curve"
    bl_options = {"REGISTER", "UNDO"}

    field: StringProperty(options={"HIDDEN", "SKIP_SAVE"})

    def execute(self, context):
        """Choose the curve in the list, after making it if there is none."""
        node = self.target()
        f = C.field_of(node.hvac_type, self.field) if node else None
        if f is None or f.ref != "curve":
            return {"CANCELLED"}
        tree, owned = node.id_data, self.field.rpartition(".")[0]
        t, group = next((t, g) for t, g in node.field_groups() if t.name == (owned or node.hvac_type))
        name = N.attr(f.key)
        if getattr(group, name) not in tree.zonal_curves:
            setattr(group, name, add_curve(tree, first_curve(node, t, f)).name)
            needed, choice = CURVE_CHOICES.get((t.name, f.key), ("", ""))
            if needed and getattr(group, needed) == N.UNSET:
                setattr(group, needed, choice)
        tree.zonal_curve_index = tree.zonal_curves.find(getattr(group, name))
        return {"FINISHED"}


class NODE_OT_zonal_hvac_curve_list(bpy.types.Operator):
    """Add, copy or remove a curve."""

    bl_idname = "node.zonal_hvac_curve_list"
    bl_label = "Change Performance Curves"
    bl_options = {"REGISTER", "UNDO"}

    tree: StringProperty(options={"HIDDEN", "SKIP_SAVE"})
    action: EnumProperty(
        items=[("ADD", "Add", ""), ("COPY", "Copy", ""), ("REMOVE", "Remove", "")], options={"HIDDEN", "SKIP_SAVE"}
    )

    @classmethod
    def description(cls, context, properties):
        """What the button does."""
        return {
            "ADD": pgettext("Add a performance curve"),
            "COPY": pgettext("Add a copy of the chosen performance curve"),
            "REMOVE": pgettext(
                "Remove the chosen performance curve; components that use it get their default curve back"
            ),
        }[properties.action]

    def execute(self, context):
        """Change the list and keep a curve chosen."""
        tree = bpy.data.node_groups.get(self.tree)
        if not is_hvac(tree):
            return {"CANCELLED"}
        curves, index = tree.zonal_curves, tree.zonal_curve_index
        if self.action == "ADD":
            add_curve(tree, CurveSpec("Curve", USUAL[0]))
        elif not 0 <= index < len(curves):
            return {"CANCELLED"}
        elif self.action == "COPY":
            add_curve(tree, read_curve(curves[index]))
        else:
            for group, name in users(tree, curves[index].name):
                setattr(group, name, "")
            curves.remove(index)
        tree.zonal_curve_index = min(index, len(curves) - 1) if self.action == "REMOVE" else len(curves) - 1
        changed(tree)
        return {"FINISHED"}


# --- panel ------------------------------------------------------------------------------------


def users(tree, curve: str) -> list[tuple[object, str]]:
    """Property group and property of the fields that use a curve."""
    return [(group, name) for group, name, _f in N.references(tree, "curve") if getattr(group, name) == curve]


class ZONAL_UL_hvac_curves(bpy.types.UIList):
    """Curves of a tree."""

    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        """Draw the name; double click edits it."""
        layout.prop(item, "title", text="", emboss=False, icon="FCURVE")


class NODE_PT_zonal_hvac_curves(bpy.types.Panel):
    """The performance curves of the tree, below the values of the active node."""

    bl_space_type, bl_region_type, bl_category = "NODE_EDITOR", "UI", "Node"
    bl_idname = "NODE_PT_zonal_hvac_curves"
    bl_label = "Performance Curves"
    bl_order = 100

    @classmethod
    def poll(cls, context):
        """In the HVAC editor with a tree."""
        return context.space_data.tree_type == TREE and is_hvac(context.space_data.node_tree)

    def draw(self, context):
        """The list, then the graph and the equation of the chosen curve."""
        layout, tree = self.layout, context.space_data.node_tree
        row = layout.row()
        row.template_list("ZONAL_UL_hvac_curves", "", tree, "zonal_curves", tree, "zonal_curve_index", rows=4)
        col = row.column(align=True)
        for action, icon in (("ADD", "ADD"), ("REMOVE", "REMOVE"), ("COPY", "DUPLICATE")):
            op = col.operator("node.zonal_hvac_curve_list", text="", icon=icon)
            op.tree, op.action = tree.name, action
        if 0 <= tree.zonal_curve_index < len(tree.zonal_curves):
            draw_curve(layout, tree.zonal_curves[tree.zonal_curve_index], curve_graph.width_of(context.region))


def draw_curve(layout, curve, width: float = curve_graph.WIDEST):
    """Name, kind, graph, coefficients and limits of a curve; `width` is the one of the region in UI units."""
    layout.prop(curve, "title")
    layout.prop(curve, "kind")
    count = len(users(curve.id_data, curve.name))
    layout.label(text=f"{pgettext('Used by')}: {count}", icon="NODETREE" if count else "INFO", translate=False)
    curve_graph.draw(layout, curve.id_data, read_curve(curve), width)
    group, fields = values_of(curve), C.curve_types()[curve.kind].fields
    for coefficients in (True, False):
        col = layout.column(align=True)
        for f in fields:
            if f.key.startswith(COEFFICIENT) == coefficients:
                N.draw_field(col, group, f)


CLASSES = (
    ZonalHvacCurve,
    NODE_OT_zonal_hvac_curve,
    NODE_OT_zonal_hvac_curve_list,
    ZONAL_UL_hvac_curves,
    NODE_PT_zonal_hvac_curves,
)


def register():
    """Register the classes and give every tree its curves."""
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.NodeTree.zonal_curves = CollectionProperty(type=ZonalHvacCurve)
    bpy.types.NodeTree.zonal_curve_index = IntProperty(options={"HIDDEN"})


def unregister():
    """Undo `register`."""
    curve_graph.clear()
    del bpy.types.NodeTree.zonal_curve_index
    del bpy.types.NodeTree.zonal_curves
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
