"""Node tree <-> specification, and what the rest of the add-on needs of the trees (Blender)."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import replace

from ...core.hvac import catalog as C
from ...core.hvac import sockets as S
from ...core.hvac.spec import HvacSpec, LinkSpec, NodeSpec, dumps
from ...core.hvac.topology import HOT_DUCT
from . import nodes as N
from .curves import add_curves, read_curves
from .schedules import NODE as SCHEDULE_NODE
from .schedules import linked
from .schemes import read_ranges, write_ranges
from .tree import SOCKETS, sources, trees


def node_uids(tree) -> dict[str, str]:
    """Node name -> uid; a uid that is there twice gets a number, since a drawing must not fail the export.

    Schedule nodes are left out: they only fill fields of the others.
    """
    seen, out = Counter(), {}
    for n in tree.nodes:
        if n.bl_idname in ("NodeReroute", "NodeFrame", SCHEDULE_NODE):
            continue
        uid = getattr(n, "uid", "") or n.name
        seen[uid] += 1
        out[n.name] = uid if seen[uid] == 1 else f"{uid}~{seen[uid]}"
    return out


def read_node(node, uid: str) -> NodeSpec:
    """The specification of one node."""
    place = tuple(round(v, 1) for v in node.location_absolute)
    hvac_type = getattr(node, "hvac_type", "")
    if not hvac_type:  # made by another version of the add-on
        return NodeSpec(uid, node.bl_idname, node.label, location=place)
    fields = {}
    for t, group in node.field_groups():
        front = "" if t.name == hvac_type else f"{t.name}."
        fields |= {front + k: v for k, v in N.read_group(group, t).items()}
    fields |= linked(node)
    zones = tuple(dict.fromkeys(z.name for z in node.zones if z.name)) if hvac_type == S.THERMAL_ZONES else ()
    ranges = read_ranges(node) if hasattr(node, "ranges") else ()
    return NodeSpec(uid, hvac_type, node.label, fields, zones, place, ranges)


def read_tree(tree) -> HvacSpec:
    """The specification of a tree. Muted nodes and links do not exist."""
    uids = node_uids(tree)
    used = [n for n in tree.nodes if n.name in uids and not n.mute]
    links = []
    for n in used:
        for s in n.inputs:
            if s.bl_idname == SOCKETS[S.SCHEDULE]:  # `read_node` has the name
                continue
            for i, (source, key) in enumerate(x for x in sources(s) if x[0].name in uids):
                links.append(LinkSpec(uids[source.name], key, uids[n.name], s.identifier, i))
    return HvacSpec(tuple(read_node(n, uids[n.name]) for n in used), tuple(links), read_curves(tree))


def drawn_tree(tree) -> tuple[HvacSpec, dict[str, object]]:
    """The specification with the Schedule nodes, only to arrange the nodes, and uid -> node."""
    spec, uids = read_tree(tree), node_uids(tree)
    nodes = {uid: tree.nodes[name] for name, uid in uids.items()}
    own = {f"schedule:{n.name}": n for n in tree.nodes if n.bl_idname == SCHEDULE_NODE and not n.mute}
    names = {n.name: uid for uid, n in own.items()}
    links = [
        LinkSpec(names[source.name], key, uids[n.name], s.identifier, i)
        for n in tree.nodes
        if n.name in uids and not n.mute
        for s in n.inputs
        for i, (source, key) in enumerate(sources(s))
        if source.name in names
    ]
    extra = tuple(NodeSpec(uid, SCHEDULE_NODE) for uid in own)
    return replace(spec, nodes=spec.nodes + extra, links=spec.links + tuple(links)), nodes | own


def named_tree(tree) -> HvacSpec:
    """The specification with the number of the node (`Fan.001`) in the names nobody chose.

    Else OpenStudio would number equal names itself, and the results could not be told apart.
    """
    spec = read_tree(tree)
    names = {uid: name for name, uid in node_uids(tree).items()}
    numbers = {n.uid: re.search(r"\.(\d+)$", names[n.uid]) for n in spec.nodes if not n.name}
    return replace(
        spec,
        nodes=tuple(
            replace(n, name=f"{C.object_name(n)} {int(found.group(1))}") if (found := numbers.get(n.uid)) else n
            for n in spec.nodes
        ),
    )


def write_tree(spec: HvacSpec, tree) -> list[str]:
    """Add the nodes and links of a specification to a tree; returns the types that are unknown and left out."""
    made, unknown = {}, []
    curves = add_curves(tree, spec.curves)
    out = {(x.source, x.output) for x in spec.links}
    into = {(x.target, x.input) for x in spec.links}
    for spec_node in spec.nodes:
        if spec_node.type not in N.NODE_CLASSES:
            unknown.append(spec_node.type)
            continue
        node = made[spec_node.uid] = tree.nodes.new(N.idname(spec_node.type))
        node.uid, node.label = spec_node.uid, spec_node.name
        node.location = spec_node.location or (0, 0)
        if hasattr(node, "use"):
            node.use = N.BUILT_IN if (node.uid, "part") in out else N.STREAM
        if hasattr(node, "medium"):
            node.medium = "AIR" if (node.uid, S.AIR) in out | into else "WATER"
        if hasattr(node, "ducts") and (node.uid, S.SECOND_SUPPLY) in into:
            node.ducts = N.DUAL
            node.SizingSystem.property_unset(HOT_DUCT)  # the specification says it if it is not the default
        for t, group in node.field_groups():
            front = "" if t.name == spec_node.type else f"{t.name}."
            own = {k[len(front) :]: v for k, v in spec_node.fields.items() if k.startswith(front)}
            own |= {k: curves[v] for k, v in own.items() if (f := t.field(k)) and f.ref == "curve" and v in curves}
            N.write_group(group, t, own)
        if spec_node.type == S.THERMAL_ZONES:
            N.set_zones(node, spec_node.zones)
        if hasattr(node, "ranges"):
            write_ranges(node, spec_node.ranges)
    for x in sorted(spec.links, key=lambda x: -x.order):  # Blender puts every new link on top
        if x.source in made and x.target in made:
            a, b = made[x.source].socket(x.output, output=True), made[x.target].socket(x.input)
            if a and b:
                tree.links.new(a, b)
    return unknown


def export_hvac(scene) -> str:
    """The active tree of the scene as JSON for the scene extra ``zonalHvac``, "" without a system."""
    tree = scene.zonal.hvac_tree
    spec = named_tree(tree) if tree else HvacSpec()
    return dumps(spec) if spec.nodes else ""


def rename(category: str, old: str, new: str):
    """Follow the new name of a thermal zone ("zone") or schedule ("schedule") in all trees."""
    for tree in trees():
        for node in tree.nodes:
            if node.bl_idname == SCHEDULE_NODE and category == "schedule" and node.schedule == old:
                node.schedule = new
            if not hasattr(node, "hvac_type"):
                continue
            if category == "zone" and node.hvac_type == S.THERMAL_ZONES:
                for z in node.zones:
                    if z.name == old:
                        z.name = new
        for group, name, _f in N.references(tree, category):
            if getattr(group, name) == old:
                setattr(group, name, new)
