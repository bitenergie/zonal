"""All Fields: values for OpenStudio fields that Zonal has no control for (`core/osm/all_fields.py`; imports bpy).

They are kept as text in the collection `own_fields` of a node, a surface, a space or an item of the Inspector.
"""

from __future__ import annotations

import bpy
from bpy.props import CollectionProperty, EnumProperty, StringProperty

from ...core.osm import all_fields as A
from ...core.osm import kept as K
from ...i18n import pgettext

LIBRARY = {  # kind of reference -> category of the library
    "ScheduleNames": "schedule",
    "ConstructionNames": "construction",
    "SpaceTypeNames": "spacetype",
    "DefaultConstructionSetNames": "cset",
    "DefaultScheduleSetNames": "scheduleset",
}


def _problem(kind: str, value: str, size: int) -> str:
    """`all_fields.problem` in the language of the user."""
    texts = {
        "not a number": pgettext("not a number"),
        "not a whole number": pgettext("not a whole number"),
        "a group is not complete": pgettext("a group is not complete"),
    }
    return texts.get(A.problem(kind, value, size), "")


def _openstudio():
    from ..preferences import load_openstudio

    load_openstudio()
    import openstudio

    return openstudio


def _field(item) -> A.Field | None:
    """The description of the field of an item."""
    return next((f for f in A.fields_of(_openstudio(), item.type) if f.label == item.name), None)


def _search(self, context, edit_text):
    """Suggest the choices of a field, or names it can refer to."""
    f = _field(self)
    if f is None:
        return []
    if f.choices:
        return list(f.choices)
    from ..panels.props import category_names

    names = {n for ref in f.refs if ref in LIBRARY for n in category_names(context.scene, LIBRARY[ref])}
    for _kept, objects in _kept_objects(context.scene) if f.refs else ():
        for o in objects.values():
            if o.name and set(_references(o.type)) & set(f.refs):
                names.add(o.name)
    return sorted(names)


def _references(kind: str) -> tuple[str, ...]:
    openstudio = _openstudio()
    return tuple(openstudio.IdfObject(openstudio.IddObjectType(kind)).iddObject().references())


def _touched(self, context):
    """An HVAC tree is checked again after each change."""
    if isinstance(self.id_data, bpy.types.NodeTree):
        from ..hvac.tree import changed

        changed(self.id_data)


class ZonalOwnField(bpy.types.PropertyGroup):
    """The value of one field; `name` is the name of the field in the data dictionary of OpenStudio."""

    type: StringProperty(options={"HIDDEN"})
    kind: StringProperty(options={"HIDDEN"})
    unit: StringProperty(options={"HIDDEN"})
    value: StringProperty(
        name="Value",
        description="Value as in the .osm file; empty clears the field. Rows of a table are divided by semicolons",
        search=_search,
        search_options={"SUGGESTION"},
        update=_touched,
    )


def own_fields_property():
    """The collection for the annotations of a property group or node."""
    return CollectionProperty(type=ZonalOwnField, name="All Fields")


# --- whose fields ----------------------------------------------------------------------------


class Owner:
    """What the fields belong to.

    Attributes:
        fields: The collection.
        where: See `all_fields.Value`.
        name: See `all_fields.Value`.
        classes: OpenStudio classes the fields can be from: the object and what it owns.
    """

    def __init__(self, fields, where: str, name: str, classes: list[str]):
        self.fields, self.where, self.name, self.classes = fields, where, name, classes

    def types(self) -> list[str]:
        """Their types in the data dictionary."""
        return [t for c in self.classes if (t := A.idd_type(_openstudio(), c))]


def node_owner(node) -> Owner | None:
    """A node of an HVAC tree; None if it stands for no object."""
    groups = [t.name for t, _group in node.field_groups()] if hasattr(node, "field_groups") else []
    return Owner(node.own_fields, "node", node.uid or node.name, groups) if groups else None


def inspector_owner(scene) -> Owner | None:
    """What is chosen in the Inspector."""
    from ..panels import inspector as I

    chosen = scene.zonal_inspector
    t = I.S.TYPES.get(chosen.type)
    if t is None or not chosen.object:
        return None
    if t.backing == "store":
        item = I.get_item(scene, t.name, chosen.object)
        return Owner(item.own_fields, "item", item.name, [t.name]) if item is not None else None
    ob = bpy.data.objects.get(chosen.object)
    if ob is None or (t.backing == "empty" and I.empty_kind(ob) != t.name):
        return None
    group = I.empty_props(ob) if t.backing == "empty" else ob.zonal
    return Owner(group.own_fields, "item" if t.backing == "empty" else "object", ob.name, [t.name])


def collect(scene, overrides) -> list[A.Value]:
    """All values of the scene, as the scene extra `zonalFields` takes them."""
    from ..hvac.snapshot import node_uids
    from ..panels import inspector as I

    out = []

    def add(where, name, fields):
        out.extend(A.Value(where, name, f.type, f.name, f.value) for f in fields)

    for item in I.all_items(scene):
        add("item", item.name, item.own_fields)
    for ob in scene.objects:
        if I.empty_kind(ob):
            add("item", ob.name, I.empty_props(ob).own_fields)
        elif ob.name in overrides:
            add("object", ob.name, ob.zonal.own_fields)
    if (tree := scene.zonal.hvac_tree) is not None:
        uids = node_uids(tree)
        for node in tree.nodes:
            if hasattr(node, "own_fields") and not node.mute:
                add("node", uids[node.name], node.own_fields)
    return out


def _groups(ob) -> list:
    """The collections an object can have."""
    from ..panels import inspector as I

    return [ob.zonal.own_fields, *([I.empty_props(ob).own_fields] if I.empty_kind(ob) else [])]


def remember(ob) -> list[list[tuple]]:
    """The fields of an object that is about to be made anew, for `restore`."""
    return [[(f.name, f.type, f.kind, f.unit, f.value) for f in fields] for fields in _groups(ob)]


def restore(ob, remembered: list[list[tuple]]):
    """Give an object the fields its predecessor had."""
    for fields, values in zip(_groups(ob), remembered, strict=False):
        for value in values:
            item = fields.add()
            item.name, item.type, item.kind, item.unit, item.value = value


# --- values of imported files ----------------------------------------------------------------


def _kept_objects(scene):
    """`(file, its objects)` of the imported models."""
    from .kept import kept_files

    for kept in kept_files(scene):
        try:
            yield kept, K._read(_openstudio(), kept.text)
        except RuntimeError:
            continue


def kept_values(scene, owner: Owner) -> dict[tuple[str, str], str]:
    """(type, field) -> value the export takes from an imported file."""
    out = {}
    for kept, objects in _kept_objects(scene):
        for kind in owner.types():
            if owner.where == "node":
                handles = [h for h, (uid, _zone) in kept.origins.items() if uid == owner.name]
            else:
                names = {new: old for old, new in kept.names.get(kind, {}).items()}
                name = names.get(owner.name, owner.name)
                handles = [h for h, o in objects.items() if o.type == kind and o.name == name]
            o = next((o for h in handles if (o := objects.get(h)) and o.type == kind), None)
            if o is None:
                continue
            for f in A.fields_of(_openstudio(), kind):
                if f.kind == A.LIST:
                    value = A.table_text(o.groups, f.size)
                else:
                    value = o.fields[o.labels.index(f.label)] if f.label in o.labels else ""
                    if value in objects:
                        value = objects[value].name
                if value:
                    out.setdefault((kind, f.label), value)
    return out


# --- commands --------------------------------------------------------------------------------

_choices: list[tuple[str, str, str]] = []  # Blender needs them to stay alive
_offered: list[tuple[str, A.Field, str]] = []  # type, field, start value


def _items(self, context):
    """The fields found by `invoke`: an operator does not know its node when Blender asks for the items."""
    return _choices


class _FieldOperator:
    """Finds the owner: a node if one is given, else what is chosen in the Inspector."""

    bl_options = {"REGISTER", "UNDO"}

    tree: StringProperty(options={"HIDDEN", "SKIP_SAVE"})
    node: StringProperty(options={"HIDDEN", "SKIP_SAVE"})

    def owner(self, context) -> Owner | None:
        """The owner, None if it is gone."""
        if not self.node:
            return inspector_owner(context.scene)
        tree = bpy.data.node_groups.get(self.tree)
        node = tree.nodes.get(self.node) if tree is not None else None
        return node_owner(node) if node is not None else None


class SCENE_OT_zonal_field_add(_FieldOperator, bpy.types.Operator):
    """Search the fields of OpenStudio and add one to the list."""

    bl_idname = "scene.zonal_field_add"
    bl_label = "Add Field"
    bl_description = "Search all OpenStudio fields of this object that Zonal does not show, and set one"
    bl_property = "choice"

    field: StringProperty(name="Field", description="Name of the field in OpenStudio", options={"SKIP_SAVE"})
    choice: EnumProperty(name="Field", items=_items, options={"HIDDEN", "SKIP_SAVE"})

    def offer(self, context, owner: Owner):
        """List the fields that are not set yet, with the values of an imported file."""
        there, kept = {(f.type, f.name) for f in owner.fields}, kept_values(context.scene, owner)
        _offered.clear()
        _choices.clear()
        types = owner.types()
        for kind in types:
            for f in A.fields_of(_openstudio(), kind):
                if (kind, f.label) in there:
                    continue
                value = kept.get((kind, f.label), "")
                front = "" if kind == types[0] else kind.removeprefix("OS_").replace("_", ":") + ": "
                shown = f" = {value[:30]}{'…' if len(value) > 30 else ''}" if value else ""
                note = f.note or (f"{pgettext('Default')}: {f.default}" if f.default else "")
                _choices.append(
                    (str(len(_offered)), f"{front}{f.label}{f' ({f.unit})' if f.unit else ''}{shown}", note)
                )
                _offered.append((kind, f, value or f.default))

    def invoke(self, context, event):
        """Open the search."""
        owner = self.owner(context)
        if owner is None:
            return {"CANCELLED"}
        self.offer(context, owner)
        if not _offered:
            self.report({"INFO"}, "Zonal shows all fields of this object already")
            return {"CANCELLED"}
        context.window_manager.invoke_search_popup(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        """Add the field with its present value."""
        owner = self.owner(context)
        if owner is None:
            return {"CANCELLED"}
        if self.field:
            self.offer(context, owner)
            found = next((x for x in _offered if x[1].label == self.field), None)
        else:
            found = _offered[int(self.choice)] if self.choice else None
        if found is None:
            self.report({"WARNING"}, "There is no such field, or it is in the list already")
            return {"CANCELLED"}
        kind, f, value = found
        item = owner.fields.add()
        item.name, item.type, item.kind, item.unit = f.label, kind, f.kind, f.unit
        item.value = value
        return {"FINISHED"}


class SCENE_OT_zonal_field_remove(_FieldOperator, bpy.types.Operator):
    """Take a field out of the list."""

    bl_idname = "scene.zonal_field_remove"
    bl_label = "Remove Field"
    bl_description = "Do not set this field any more: the value of the imported file or the default counts again"

    index: bpy.props.IntProperty(options={"HIDDEN", "SKIP_SAVE"})

    def execute(self, context):
        """Remove it."""
        owner = self.owner(context)
        if owner is None or not 0 <= self.index < len(owner.fields):
            return {"CANCELLED"}
        owner.fields.remove(self.index)
        return {"FINISHED"}


class SCENE_OT_zonal_field_paste(_FieldOperator, bpy.types.Operator):
    """Fill a table from the clipboard."""

    bl_idname = "scene.zonal_field_paste"
    bl_label = "Paste Table"
    bl_description = (
        "Replace the table by the numbers in the clipboard, for example columns of a spreadsheet or a list from Ironbug"
    )

    index: bpy.props.IntProperty(options={"HIDDEN", "SKIP_SAVE"})
    text: StringProperty(options={"HIDDEN", "SKIP_SAVE"})

    def execute(self, context):
        """Read the numbers."""
        owner = self.owner(context)
        if owner is None or not 0 <= self.index < len(owner.fields):
            return {"CANCELLED"}
        item = owner.fields[self.index]
        size = item.name.count(", ") + 1
        text = self.text or context.window_manager.clipboard
        values = A.table(text)
        if not values or (wrong := _problem(A.LIST, text, size)):
            self.report({"ERROR"}, f"{pgettext('No table in the clipboard')}: {wrong if values else ''}")
            return {"CANCELLED"}
        item.value = A.table_text(values, size)
        self.report({"INFO"}, f"{len(values) // size} rows")
        return {"FINISHED"}


# --- drawing ---------------------------------------------------------------------------------


def draw(layout, owner: Owner | None, node=None):
    """The list with its buttons, folded in; it only reads what is stored, OpenStudio may not be loaded yet."""
    if owner is None:
        return
    header, body = layout.panel(f"zonal_own_fields_{owner.where}", default_closed=True)
    title = pgettext("All Fields")
    header.label(text=f"{title} ({len(owner.fields)})" if len(owner.fields) else title, translate=False)
    if not body:
        return

    def button(row, name, icon, **values):
        op = row.operator(name, text=values.pop("text", ""), icon=icon)
        if node is not None:
            op.tree, op.node = node.id_data.name, node.name
        for k, v in values.items():
            setattr(op, k, v)

    main = owner.fields[0].type if owner.fields else ""
    for i, item in enumerate(owner.fields):
        col = body.column(align=True)
        front = "" if item.type == main else item.type.removeprefix("OS_").replace("_", ":") + ": "
        unit = f" ({item.unit})" if item.unit else ""
        col.label(text=f"{front}{item.name}{unit}", translate=False)
        row = col.row(align=True)
        wrong = _problem(item.kind, item.value, item.name.count(", ") + 1 if item.kind == A.LIST else 0)
        sub = row.row(align=True)
        sub.alert = bool(wrong)
        sub.prop(item, "value", text="")
        if item.kind == A.LIST:
            button(row, "scene.zonal_field_paste", "PASTEDOWN", index=i)
        button(row, "scene.zonal_field_remove", "X", index=i)
        if wrong:
            col.label(text=wrong, icon="ERROR", translate=False)
    button(body, "scene.zonal_field_add", "VIEWZOOM", text=pgettext("Add Field"))


CLASSES = (ZonalOwnField, SCENE_OT_zonal_field_add, SCENE_OT_zonal_field_remove, SCENE_OT_zonal_field_paste)


def register():
    """Register the property group and the commands."""
    for c in CLASSES:
        bpy.utils.register_class(c)


def unregister():
    """Undo `register`."""
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
