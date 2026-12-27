"""Separate Faces: one object per face (imports bpy)."""

from __future__ import annotations

import bpy
from bpy.props import BoolProperty

from ...core.tools_core import surface_type_from_normal, unique_name
from ..data.displace import DISPLACE_NAME
from ..data.surface_data import apply_extras, extras, surface_type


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


CLASSES = (OBJECT_OT_zonal_separate_faces,)


def register():
    """Register the classes."""
    for c in CLASSES:
        bpy.utils.register_class(c)


def unregister():
    """Unregister the classes."""
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
