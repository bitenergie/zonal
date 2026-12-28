"""Separate Faces: one object per face; Join Faces: one mesh per space again (imports bpy)."""

from __future__ import annotations

import re

import bmesh
import bpy
from bpy.props import BoolProperty, FloatProperty

from ...core import schema
from ...core.tools_core import surface_type_from_normal, unique_name
from ..data.displace import DISPLACE_NAME
from ..data.scene import custom_props
from ..data.surface_data import (
    ENUM_FIELDS,
    STORED_KEYS,
    STRING_FIELDS,
    apply_extras,
    clear_adjacency,
    extras,
    set_value,
    surface_type,
    value,
)
from .cleanup import _contains, _drop_adjacency
from .surface_ops import _world_polygon, is_loose, move_to_loose, space_collection


def _eligible(ob, max_faces: int | None = None) -> bool:
    """Whether a mesh can be separated: two or more faces and no children, shape keys or foreign modifiers."""
    if ob.type != "MESH" or ob.children or any(m.name != DISPLACE_NAME for m in ob.modifiers) or ob.data.shape_keys:
        return False
    n = len(ob.data.polygons)
    return n >= 2 and (max_faces is None or n <= max_faces)


def _plain(v):
    """A custom property value as a plain dict or list instead of an IDProperty wrapper."""
    if hasattr(v, "to_dict"):
        return v.to_dict()
    if hasattr(v, "to_list"):
        return v.to_list()
    return v


def separate_faces(context, objects, set_surface_type: bool = True, max_faces: int | None = None) -> int:
    """Replace every multi-face mesh object by one object per face. Returns the number of objects created."""
    created = []
    todo = [o for o in objects if _eligible(o, max_faces)]
    if todo:  # deselect before deleting, otherwise the selection holds dead references
        for o in list(context.view_layer.objects.selected):
            o.select_set(False)
    for ob in todo:
        me, mw = ob.data, ob.matrix_world.copy()
        rot = mw.to_3x3()
        faces = []
        for poly in me.polygons:
            coords = [me.vertices[i].co.copy() for i in poly.vertices]
            nz = (rot @ poly.normal).normalized().z
            faces.append((coords, nz))
        props = {k: _plain(ob[k]) for k in ob.keys() if not k.startswith("_")}
        data = extras(ob)  # Object.zonal values, re-applied to every piece
        cols, parent, pinv, base = list(ob.users_collection), ob.parent, ob.matrix_parent_inverse.copy(), ob.name
        bpy.data.objects.remove(ob, do_unlink=True)
        if me.users == 0:
            bpy.data.meshes.remove(me)
        names = {o.name for o in bpy.data.objects}
        for coords, nz in faces:
            name = unique_name(base, names)
            names.add(name)
            new_me = bpy.data.meshes.new(name)
            new_me.from_pydata([tuple(c) for c in coords], [], [list(range(len(coords)))])
            new_me.update()
            new = bpy.data.objects.new(name, new_me)
            for c in cols:
                c.objects.link(new)
            new.parent, new.matrix_parent_inverse, new.matrix_world = parent, pinv, mw
            for k, v in props.items():
                new[k] = v
            apply_extras(new, data)
            if set_surface_type and not surface_type(new):
                new.zonal.surfaceType = surface_type_from_normal(nz)
            created.append(new)
    if created:
        for o in created:
            try:
                o.select_set(True)
            except RuntimeError:  # collection excluded from the view layer
                pass
        try:
            context.view_layer.objects.active = created[-1]
        except (RuntimeError, ReferenceError):
            pass
    return len(created)


class OBJECT_OT_zonal_separate_faces(bpy.types.Operator):
    """Split every face of the selected meshes into its own object."""

    bl_idname = "object.zonal_separate_faces"
    bl_label = "Separate Faces"
    bl_description = (
        "Split every face of the selected meshes into its own object (one OpenStudio surface each); "
        "custom properties are copied and a missing surfaceType is set from the face tilt"
    )
    bl_options = {"REGISTER", "UNDO"}

    set_surface_type: BoolProperty(name="Set Surface Type", default=True)

    @classmethod
    def poll(cls, context):
        """Needs a selected mesh."""
        return any(o.type == "MESH" for o in context.selected_objects)

    def execute(self, context):
        """Separate the faces in object mode and report how many objects were created."""
        if context.mode.startswith("EDIT"):
            bpy.ops.object.mode_set(mode="OBJECT")
        n = separate_faces(context, list(context.selected_objects), self.set_surface_type)
        if not n:
            self.report({"INFO"}, "Nothing to separate (need meshes with 2+ faces, no modifiers or children)")
            return {"CANCELLED"}
        self.report({"INFO"}, f"Created {n} face objects")
        return {"FINISHED"}


# --- join ------------------------------------------------------------------------------------------


def _joinable(ob) -> bool:
    """Whether a mesh can be joined: faces, a volume to transform into, no shape keys or foreign modifiers."""
    return (
        len(ob.data.polygons) > 0
        and not ob.data.shape_keys
        and all(m.name == DISPLACE_NAME for m in ob.modifiers)
        and abs(ob.matrix_world.determinant()) > 1e-12
    )


def _is_sub(ob) -> bool:
    return surface_type(ob) in schema.SUBSURFACE_TYPES


def _group_key(ob) -> tuple:
    """Surfaces with the same key become one mesh: a space, its shading and partitions apart by type."""
    kind = surface_type(ob)
    if kind not in schema.SHADING_TYPES and kind != schema.PARTITION_TYPE:
        kind = ""
    return space_collection(ob), kind, value(ob, "spaceName") if kind == "SpaceShading" else ""


def _sub_surfaces(scene, groups, selected, join: bool) -> dict:
    """``{group key: sub surfaces}`` of the surfaces in `groups`, selected or not.

    They belong to their parent surface; without one, to the surface they lie on. If they are joined, selected ones
    on other surfaces go to the mesh of their space.
    """
    key_of = {ob: key for key, obs in groups.items() for ob in obs}
    polys: dict = {}  # group key -> world polygons, filled when needed
    subs: dict = {}
    for ob in scene.objects:
        if ob.type != "MESH" or not _is_sub(ob) or not ob.data.polygons or is_loose(ob):
            continue
        parent, own = ob.zonal.parentSurface, (space_collection(ob), "", "")
        key = key_of.get(parent)
        if parent is None and own in groups:
            if own not in polys:
                polys[own] = [_world_polygon(o, p) for o in groups[own] for p in o.data.polygons]
            poly = _world_polygon(ob, ob.data.polygons[0])
            if any(_contains(base, poly, 1e-2, 1e-2) for base in polys[own]):
                key = own
        if key is None and join and ob in selected and own in groups:
            key = own
        if key is not None:
            subs.setdefault(key, []).append(ob)
    return subs


def _joined_mesh(objects, distance: float | None) -> tuple:
    """``(bmesh in world space, materials, lost faces)`` of the raw meshes; vertices are merged unless None."""
    materials: list = []
    bm = bmesh.new()
    for ob in objects:
        slots = [s.material for s in ob.material_slots] or [None]
        for m in slots:
            if m not in materials:
                materials.append(m)
        table = [materials.index(m) for m in slots]
        nv, nf = len(bm.verts), len(bm.faces)
        bm.from_mesh(ob.data)  # appends
        bm.verts.ensure_lookup_table()
        bm.faces.ensure_lookup_table()
        mw = ob.matrix_world
        for v in bm.verts[nv:]:
            v.co = mw @ v.co
        for f in bm.faces[nf:]:
            f.material_index = table[min(f.material_index, len(table) - 1)]
            if mw.is_negative:
                f.normal_flip()
    before = len(bm.faces)
    if distance is not None:
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=distance)
    return bm, materials, before - len(bm.faces)


def _base_name(ob, others) -> str:
    """The name the pieces had before Separate Faces: without the trailing number."""

    def strip(name):
        return re.sub(r"(?<=.)( \d+|\.\d{3,})$", "", name)

    return ob.name if any(strip(o.name) == ob.name for o in others if o != ob) else strip(ob.name)


def _keep_common_values(ob, objects) -> set:
    """Clear the values of `ob` that are not the same on all objects, return their labels."""
    found = [{**custom_props(o.data), **custom_props(o), **extras(o)} for o in objects]
    dropped = set()
    for k in {k for values in found for k in values} - {"surfaceType", "surfaceName", "spaceName"}:
        v = found[0].get(k)
        if all(values.get(k) == v for values in found):
            if k not in ob and k not in extras(ob):  # was stored on the mesh
                ob[k] = v
            continue
        if k in STORED_KEYS:
            set_value(ob, k, "")
        if k in ob:
            del ob[k]
        dropped.add({**ENUM_FIELDS, **STRING_FIELDS}.get(k, (k,))[0])
    return dropped


def _unparent_children(objects) -> None:
    """Objects parented to `objects` keep their place without a parent."""
    children = [(o, o.matrix_world.copy()) for o in bpy.data.objects if o.parent in objects]
    for o, mw in children:
        o.parent = None
        o.matrix_world = mw


def _unmatch(objects) -> int:
    """Clear the matches of `objects` on both sides: number of matches."""
    n = sum(_drop_adjacency(o) for o in objects)
    for o in bpy.data.objects:  # one-sided links
        if o.type == "MESH" and o.zonal.adjacentSurface in objects:
            clear_adjacency(o)
    return n


def join_faces(context, objects, *, distance: float | None = 1e-3, join_subs=False, subs_to_loose=True) -> dict:
    """Join the surfaces of every space into one mesh, which takes the place of the active or first surface.

    A space with a single surface is left alone. Returns ``made`` (the meshes) and what happened: ``joined``,
    ``unmatched``, ``loose``, ``lost`` (faces), ``collapsed`` (groups of which merging leaves no face: unchanged),
    ``skipped`` (objects) and ``dropped`` (labels of values).
    """
    context.view_layer.update()
    active = context.view_layer.objects.active
    objects = sorted(objects, key=lambda o: o != active)  # the first surface of a group is the one that stays
    selected = {o for o in objects if o.type == "MESH" and not is_loose(o)}
    skipped = {o for o in selected if not _is_sub(o) and not _joinable(o)}
    stats = {"made": [], "joined": 0, "unmatched": 0, "loose": 0, "lost": 0, "collapsed": 0, "dropped": set()}
    groups: dict = {}
    for ob in objects:
        if ob in selected and ob not in skipped and not _is_sub(ob):
            groups.setdefault(_group_key(ob), []).append(ob)
    subs = _sub_surfaces(context.scene, groups, selected, join_subs)
    if join_subs:
        skipped.update(o for obs in subs.values() for o in obs if not _joinable(o))
    plans = []  # (key, surface that stays, base surfaces, objects joined, sub surfaces, bmesh, materials)
    for key, bases in groups.items():
        own = subs.get(key, [])
        pieces = bases + [o for o in own if join_subs and o not in skipped]
        if len(pieces) < 2:
            continue
        bm, materials, lost = _joined_mesh(pieces, distance)
        if not bm.faces:
            bm.free()
            stats["collapsed"] += 1
            continue
        stats["lost"] += lost
        plans.append((key, bases[0], bases, pieces, own, bm, materials))
    # what scans or updates the whole scene is done once for all groups
    joined = {o for plan in plans for o in plan[3]}
    stats["joined"] = len(joined)
    stats["unmatched"] = _unmatch(joined.union(*(plan[4] for plan in plans)))
    names = []
    for key, keep, bases, pieces, own, _bm, _materials in plans:
        names.append(_base_name(keep, bases))
        stats["dropped"] |= _keep_common_values(keep, pieces)
        if not key[1]:  # a type for all faces would be wrong; shading and partitions keep theirs
            set_value(keep, "surfaceType", "")
        for o in own:
            o.zonal.parentSurface = None
            if subs_to_loose and not join_subs:
                move_to_loose(o)
                stats["loose"] += 1
    _unparent_children(joined)
    gone = joined - {plan[1] for plan in plans}
    meshes = {o.data for o in joined}
    if plans:  # deselect before deleting, otherwise the selection holds dead references
        for o in list(context.view_layer.objects.selected):
            o.select_set(False)
    bpy.data.batch_remove(gone)
    context.view_layer.update()
    taken = {o.name for o in bpy.data.objects}
    for (_key, keep, _bases, _pieces, _own, bm, materials), name in zip(plans, names):
        mw = keep.matrix_world
        bm.transform(mw.inverted())
        if mw.is_negative:
            for f in bm.faces:
                f.normal_flip()
        bm.normal_update()
        taken.discard(keep.name)
        name = unique_name(name, taken)
        taken.add(name)
        me = bpy.data.meshes.new(name)
        bm.to_mesh(me)
        bm.free()
        for m in materials if materials != [None] else ():
            me.materials.append(m)
        keep.data = me
        for s in keep.material_slots:
            s.link = "DATA"
        keep.name = name
        stats["made"].append(keep)
    bpy.data.batch_remove([m for m in meshes if not m.users])
    stats["skipped"] = len(skipped)
    for o in stats["made"]:
        if o.name in context.view_layer.objects:  # else: collection excluded from the view layer
            o.select_set(True)
            context.view_layer.objects.active = o
    return stats


class OBJECT_OT_zonal_join_faces(bpy.types.Operator):
    """Join the selected surfaces of every space into one mesh."""

    bl_idname = "object.zonal_join_faces"
    bl_label = "Join Faces"
    bl_description = (
        "Join the selected surfaces into one mesh per space, the reverse of Separate Faces. "
        "Shading surfaces and interior partitions are joined separately; matches with other spaces are cleared"
    )
    bl_options = {"REGISTER", "UNDO"}

    merge: BoolProperty(name="Merge Vertices", default=True, description="Connect the faces at their common edges")
    distance: FloatProperty(
        name="Merge Distance",
        default=1e-3,
        min=0.0,
        precision=4,
        unit="LENGTH",
        description="Vertices closer than this are merged",
    )
    join_subs: BoolProperty(
        name="Join Subsurfaces",
        default=False,
        description="Windows and doors of the surfaces become faces of the mesh and lose their surface type",
    )
    subs_to_loose: BoolProperty(
        name="Move Subsurfaces to Loose Geometry",
        default=True,
        description="Move the windows and doors of the surfaces to the loose geometry, from where they can be "
        "projected again. Off: they stay in their space without a parent surface",
    )

    @classmethod
    def poll(cls, context):
        """Needs a selected mesh."""
        return any(o.type == "MESH" for o in context.selected_objects)

    def draw(self, context):
        """Draw the options; those without effect are greyed out."""
        lay = self.layout
        lay.prop(self, "merge")
        row = lay.row()
        row.enabled = self.merge
        row.prop(self, "distance")
        lay.prop(self, "join_subs")
        row = lay.row()
        row.enabled = not self.join_subs
        row.prop(self, "subs_to_loose")

    def execute(self, context):
        """Join the surfaces in object mode and report what was changed or lost."""
        if context.mode.startswith("EDIT"):
            bpy.ops.object.mode_set(mode="OBJECT")
        stats = join_faces(
            context,
            list(context.selected_objects),
            distance=self.distance if self.merge else None,
            join_subs=self.join_subs,
            subs_to_loose=self.subs_to_loose,
        )
        made, lost, skipped = stats["made"], stats["lost"], stats["skipped"]
        if made:
            msg = f"Joined {stats['joined']} surfaces into {len(made)} mesh(es)"
        elif stats["collapsed"]:
            msg = "Nothing joined"
        else:
            msg = "Nothing to join (need two or more surfaces of the same space)"
        if stats["unmatched"]:
            msg += f"; {stats['unmatched']} surface(s) unmatched"
        if stats["loose"]:
            msg += f"; {stats['loose']} sub surface(s) moved to Loose Geometry"
        if stats["dropped"]:
            msg += f"; values that differed were removed: {', '.join(sorted(stats['dropped']))}"
        if lost:
            msg += f"; {lost} face(s) lost by merging vertices (coincident or too small)"
        if stats["collapsed"]:
            msg += f"; {stats['collapsed']} group(s) unchanged, the merge distance is larger than their faces"
        if skipped:
            msg += f"; {skipped} object(s) skipped (modifiers, shape keys, no faces or zero scale)"
        self.report(
            {"WARNING" if stats["dropped"] or lost or stats["collapsed"] or skipped or not made else "INFO"}, msg
        )
        return {"FINISHED"} if made else {"CANCELLED"}


CLASSES = (OBJECT_OT_zonal_separate_faces, OBJECT_OT_zonal_join_faces)


def register():
    """Register the classes."""
    for c in CLASSES:
        bpy.utils.register_class(c)


def unregister():
    """Unregister the classes."""
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
