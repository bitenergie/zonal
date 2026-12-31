"""What the HVAC editor does by itself after a change (imports bpy)."""

from __future__ import annotations

import uuid

import bpy
from bpy.props import BoolProperty

from ...core.hvac import sockets as S
from ...core.hvac import topology
from . import tree as T
from .schedules import add_main_sockets
from .schemes import follow_copies
from .snapshot import read_tree

# loop type -> exit temperature in °C and temperature difference in K, as in the systems OpenStudio offers
DESIGN = {"Cooling": (7.22, 6.67), "Condenser": (29.4, 5.6)}


def adopt(tree):
    """A new tree survives saving, and the first one of a scene is the one that is exported."""
    if tree.zonal_known:
        return
    tree.zonal_known = True
    tree.use_fake_user = True  # else a variant is lost with the file
    store = bpy.context.scene.zonal
    if store.hvac_tree is None:
        store.hvac_tree = tree


def separate_uids(tree):
    """New identifiers for nodes that got a copy of one, e.g. from the clipboard."""
    seen = set()
    for n in tree.nodes:
        if hasattr(n, "hvac_type"):
            if n.uid in seen:
                n.uid, n.origin = uuid.uuid4().hex, n.uid
            seen.add(n.uid)


def new_sockets(tree):
    """Nodes of older files get the sockets that were added since, e.g. the controls of a loop."""
    for n in tree.nodes:
        if not hasattr(n, "hvac_type"):
            continue
        sockets, count = S.sockets(n.hvac_type), len(n.inputs) + len(n.outputs)
        for s in sockets.inputs:
            if not n.socket(s.key):
                n.inputs.new(T.SOCKETS[s.medium], s.label, identifier=s.key, use_multi_input=s.multi)
        for s in sockets.outputs:
            if not n.socket(s.key, output=True):
                n.outputs.new(T.SOCKETS[s.medium], s.label, identifier=s.key)
        add_main_sockets(n)
        if len(n.inputs) + len(n.outputs) > count:
            n.show_sockets()


def size_loops(tree):
    """Size a plant loop for cooling when a chiller or tower is linked, unless the user chose a type."""
    loops = [n for n in tree.nodes if getattr(n, "hvac_type", "") == "PlantLoop"]
    unset = {n.uid: n.SizingPlant for n in loops if not n.SizingPlant.is_property_set("loopType")}
    if not unset:
        return
    spec = read_tree(tree)
    types = {n.uid: n.type for n in spec.nodes}
    for issue in topology.analyse(spec).issues:
        if issue.code != "WRONG_LOOP_TYPE" or issue.uids[0] not in unset:
            continue
        sizing = unset[issue.uids[0]]
        equipment = types[issue.uids[1]]
        sizing.loopType = next(t for start, t in topology.LOOP_TYPES.items() if equipment.startswith(start))
        exit_temperature, difference = DESIGN.get(sizing.loopType, (None, None))
        for name, value in (
            ("designLoopExitTemperature", exit_temperature),
            ("loopDesignTemperatureDifference", difference),
        ):
            if value is not None and not sizing.is_property_set(name):
                setattr(sizing, name, value)


STEPS = (adopt, new_sockets, separate_uids, follow_copies, size_loops)


def register():
    """Listen to changes of the trees."""
    bpy.types.NodeTree.zonal_known = BoolProperty(options={"HIDDEN"})
    T.LISTENERS.extend(STEPS)


def unregister():
    """Undo `register`."""
    for step in STEPS:
        T.LISTENERS.remove(step)
    del bpy.types.NodeTree.zonal_known
