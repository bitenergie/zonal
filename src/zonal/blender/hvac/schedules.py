"""Schedule node: one schedule for any number of components, with the editor of the Inspector (imports bpy).

The node only names a schedule of the Inspector or of a template. A link is another way to fill the field of a
component: `snapshot.read_tree` puts the name into the field, so specification, checks and compiler know no such node.
The most important schedule fields always have an input, the others get one from the plug button in the sidebar.
"""

from __future__ import annotations

import bpy
from bpy.props import EnumProperty, StringProperty

from ...core.hvac import catalog as C
from ...core.hvac import factory
from ...core.hvac import sockets as S
from ...i18n import pgettext
from . import nodes as N
from .tree import SOCKETS, TREE, NodeOperator, changed, sources

NODE = "ZonalHvacSchedule"  # in saved files: never rename it
OUTPUT = "schedule"
TEMPERATURE = 20.0  # °C, value of a new schedule for a temperature
LINES = 5  # rules listed on the node


# --- inputs of the components -----------------------------------------------------------------


def slot_of(node, identifier: str) -> S.ScheduleInput | None:
    """The schedule field a socket stands for."""
    return S.schedule_inputs(getattr(node, "hvac_type", "")).get(identifier)


def group_of(node, slot: S.ScheduleInput):
    """The property group with the field."""
    return getattr(node, slot.owned) if slot.owned else node.values


def slot_label(slot: S.ScheduleInput) -> str:
    """Text of the socket."""
    return N.SHORT.get(slot.field.key, slot.field.label)


def add_socket(node, slot: S.ScheduleInput):
    """The input of a schedule field, made if it is missing."""
    return node.socket(slot.identifier) or node.inputs.new(
        SOCKETS[S.SCHEDULE], slot_label(slot), identifier=slot.identifier
    )


def add_main_sockets(node):
    """Inputs for the schedule fields that are shown on the node."""
    for slot in S.schedule_inputs(node.hvac_type).values():
        if slot.main:
            add_socket(node, slot)


def linked_name(node, identifier: str) -> str:
    """Name of the schedule linked to an input, "" = none."""
    socket = node.socket(identifier)
    found = sources(socket) if socket else ()
    return next((n.schedule for n, _key in found if n.bl_idname == NODE), "")


def linked(node) -> dict[str, str]:
    """Field key of the specification -> name, for the fields that have their schedule from a link."""
    slots = S.schedule_inputs(node.hvac_type)
    names = {s.key: linked_name(node, i) for i, s in slots.items()}
    return {key: name for key, name in names.items() if name}


def used_name(node, slot: S.ScheduleInput) -> str:
    """Name of the schedule a field has, by link or typed."""
    return linked_name(node, slot.identifier) or getattr(group_of(node, slot), N.attr(slot.field.key))


# --- drawing ----------------------------------------------------------------------------------


def draw_slot(layout, node, slot: S.ScheduleInput, label: str = ""):
    """A schedule field with its plug button; a linked one only tells the name."""
    socket = node.socket(slot.identifier)
    is_linked = socket is not None and socket.is_linked
    row = layout.row(align=True)
    if is_linked:
        parts = row.split(factor=0.55, align=True)
        parts.label(text=label or slot.field.label, translate=False)
        parts.label(text=used_name(node, slot) or "...", translate=False)
    else:
        N.draw_field(row, group_of(node, slot), slot.field, label)
    op = row.operator(
        "node.zonal_hvac_schedule_link", text="", icon="UNLINKED" if is_linked else "PLUGIN", emboss=is_linked
    )
    op.tree, op.node, op.socket = node.id_data.name, node.name, slot.identifier


def draw_socket(socket, layout, node, text: str):
    """An input without a link shows the field itself, like the sockets of Blender's own nodes."""
    slot = None if socket.is_output or socket.is_linked else slot_of(node, socket.identifier)
    if slot:
        draw_slot(layout, node, slot, slot_label(slot))
    else:
        layout.label(text=text, translate=False)


def draw_summary(layout, scene, name: str):
    """The value of a constant schedule, else its rules in short.

    Templates are not opened here: nodes are drawn all the time, and also while nobody needs OpenStudio.
    """
    from ..panels.inspector import get_item
    from ..panels.props import library_names
    from ..panels.schedule_ui import summary

    item = get_item(scene, "ScheduleConstant", name)
    if item is None:
        if name in factory.BUILT_IN_SCHEDULES or name in library_names(scene, "schedule"):
            layout.label(text="Schedule of the library", icon="ASSET_MANAGER")
        else:
            row = layout.row()
            row.alert = True
            row.label(text="Schedule not found", icon="ERROR")
        return
    if not len(item.profile):
        layout.prop(item, "scheduleValue")
    col = layout.column(align=True)
    if len(item.profile):
        values = [p.value for p in item.profile]
        text = f"{pgettext('Default Day')}: {min(values):g} - {max(values):g}"
        col.label(text=text, icon="TIME", translate=False)
    for rule in item.rules[:LINES]:
        col.label(text=f"{rule.name}: {summary(rule)}", icon="SORTTIME", translate=False)
    if len(item.rules) > LINES:
        col.label(text=f"+ {len(item.rules) - LINES}", icon="BLANK1", translate=False)


class ZonalHvacSchedule(bpy.types.Node):
    """A schedule for the components it is linked to"""

    bl_idname = NODE
    bl_label = "Schedule"
    bl_description = "A schedule for the components it is linked to"
    bl_icon = "TIME"

    def _names(self, context, edit_text):
        """Suggest the schedules of the library and the Inspector."""
        from ..panels.props import category_names

        return category_names(context.scene, "schedule")

    def _changed(self, context):
        changed(self.id_data)

    schedule: StringProperty(
        name="Schedule",
        description="Schedule of the Inspector or of a template",
        search=_names,
        search_options={"SUGGESTION"},
        update=_changed,
    )

    @classmethod
    def poll(cls, tree):
        """Only in HVAC trees."""
        return tree.bl_idname == TREE

    def init(self, context):
        """Make the output of a new node."""
        self.width = 240
        self.use_custom_color, self.color = True, (0.30, 0.27, 0.16)
        self.outputs.new(SOCKETS[S.SCHEDULE], "Schedule", identifier=OUTPUT)

    def draw_name(self, layout):
        """The choice of the schedule with buttons for a new one and a copy."""
        row = layout.row(align=True)
        row.prop(self, "schedule", text="")
        for action, icon in (("NEW", "ADD"), ("COPY", "DUPLICATE")):
            sub = row.row(align=True)
            sub.enabled = action == "NEW" or bool(self.schedule)
            op = sub.operator("node.zonal_hvac_schedule", text="", icon=icon)
            op.tree, op.node, op.action = self.id_data.name, self.name, action

    def draw_buttons(self, context, layout):
        """Draw the name and what the schedule does."""
        self.draw_name(layout)
        if self.schedule:
            draw_summary(layout, context.scene, self.schedule)

    def draw_buttons_ext(self, context, layout):
        """Draw the editor of the Inspector in the sidebar."""
        from ..panels.inspector import draw_schedule

        self.draw_name(layout)
        if self.schedule and not draw_schedule(layout, context.scene, self.schedule):
            draw_summary(layout, context.scene, self.schedule)

    def draw_label(self):
        """Title without a label by the user; a folded node tells its schedule."""
        return f"{self.bl_label}: {self.schedule}" if self.hide and self.schedule else self.bl_label


# --- commands ---------------------------------------------------------------------------------


def start_value(node) -> float:
    """Value of a new schedule: on, or a temperature if the first component it is linked to wants one."""
    for link in node.outputs[0].links:
        slot = slot_of(link.to_node, link.to_socket.identifier)
        if slot is None:
            continue
        if slot.field.constant is not None:
            return slot.field.constant
        setpoint = C.types()[link.to_node.hvac_type].role == C.SETPOINT if not slot.owned else False
        return TEMPERATURE if setpoint or "temperature" in slot.field.key.lower() else 1.0
    return 1.0


class NODE_OT_zonal_hvac_schedule(NodeOperator, bpy.types.Operator):
    """Give a Schedule node a new schedule."""

    bl_idname = "node.zonal_hvac_schedule"
    bl_label = "New Schedule"
    bl_options = {"REGISTER", "UNDO"}

    action: EnumProperty(items=[("NEW", "New", ""), ("COPY", "Copy", "")], options={"HIDDEN", "SKIP_SAVE"})

    @classmethod
    def description(cls, context, properties):
        """What the button does."""
        return {
            "NEW": pgettext("Make a new schedule; edit it in the sidebar, tab Node"),
            "COPY": pgettext("Make an editable copy of this schedule and use it here"),
        }[properties.action]

    def execute(self, context):
        """Make the schedule and choose it."""
        from ..panels import inspector as I
        from ..panels.props import library_add

        node, scene = self.target(), context.scene
        if node is None or node.bl_idname != NODE:
            return {"CANCELLED"}
        if self.action == "NEW":
            name = I.free_schedule_name(scene, "Schedule")
            I.ensure_item(scene, "ScheduleConstant", name).scheduleValue = start_value(node)
            library_add(scene, "schedule", name)
        else:
            name = I.copy_schedule(scene, node.schedule, f"{node.schedule} Copy")
            if not name:
                self.report({"WARNING"}, f"'{node.schedule}' cannot be copied")
                return {"CANCELLED"}
        node.schedule = name
        return {"FINISHED"}


class NODE_OT_zonal_hvac_schedule_link(NodeOperator, bpy.types.Operator):
    """Link a schedule field to a Schedule node, or separate it."""

    bl_idname = "node.zonal_hvac_schedule_link"
    bl_label = "Link Schedule Node"
    bl_description = (
        "Link a Schedule node to this field: the one with the same schedule, for an empty field the selected one, "
        "else a new one. A linked field is separated and keeps the name of its schedule"
    )
    bl_options = {"REGISTER", "UNDO"}

    socket: StringProperty(options={"HIDDEN", "SKIP_SAVE"})

    def execute(self, context):
        """Make or remove the link."""
        from .ops import place_left

        node = self.target()
        slot = slot_of(node, self.socket) if node else None
        if slot is None:
            return {"CANCELLED"}
        tree, group, name = node.id_data, group_of(node, slot), N.attr(slot.field.key)
        socket = add_socket(node, slot)
        if socket.is_linked:
            setattr(group, name, used_name(node, slot))
            for link in list(socket.links):
                tree.links.remove(link)
            if not slot.main:
                node.inputs.remove(socket)
        else:
            wanted = getattr(group, name)
            there = [n for n in tree.nodes if n.bl_idname == NODE and not n.mute]
            source = next((n for n in there if (n.schedule == wanted if wanted else n.select)), None)
            if source is None:
                source = tree.nodes.new(NODE)
                source.schedule = wanted
                place_left(source, node)
            tree.links.new(source.outputs[0], socket)
        changed(tree)
        return {"FINISHED"}


CLASSES = (ZonalHvacSchedule, NODE_OT_zonal_hvac_schedule, NODE_OT_zonal_hvac_schedule_link)


def register():
    """Register the node and its commands."""
    for c in CLASSES:
        bpy.utils.register_class(c)


def unregister():
    """Undo `register`."""
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
