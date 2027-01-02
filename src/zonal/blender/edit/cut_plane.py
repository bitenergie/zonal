"""Cut by Plane: cut surfaces, meshes and spaces along the plane of an object (imports bpy)."""

from __future__ import annotations

import bpy
from bpy.props import BoolProperty, EnumProperty, StringProperty

from ...core import schema
from ...core.geom.geometry import polygon_normal_unit
from ...core.geom.tools_geometry import area2d
from ...core.rooms.storey_cut import CutFrame, level_pieces, next_storey, reaches
from ..data.surface_data import surface_type
from ..preferences import report_messages
from .rebuild import _spaces
from .storeys import _cut_mesh, _cut_surfaces, _single, _split_space, _spread, _z_range
from .surface_ops import _space_of, _world_polygon, is_joined, is_loose

_MIN_PART = 0.01  # metres: a space is not split where a part would be thinner than this
_SAME_LEVEL = 0.5  # metres: floors closer than this in height belong to one storey


def _plane_search(self, context, edit_text):
    """Names of the mesh objects; drawn planes come before the surfaces of the model."""
    obs = [o for o in context.scene.objects if o.type == "MESH" and o.data.polygons]
    return [o.name for o in sorted(obs, key=lambda o: (not _single(o), bool(surface_type(o)), o.name))]


def _copy_zone(scene, source: str, name: str) -> None:
    """Create the thermal zone `name` with the Inspector settings of the zone `source`."""
    from ..panels.inspector import ensure_item, get_item, populate_from_template, store_collection

    if get_item(scene, "ThermalZone", name) is not None:
        return
    new = ensure_item(scene, "ThermalZone", name)
    old = get_item(scene, "ThermalZone", source)
    if old is None:  # only in the template: read its values under the old name
        if source:
            new.name = source
            populate_from_template(scene, new)
            new.name = name
        return
    new = store_collection(scene, "ThermalZone")[name]
    for prop in old.bl_rna.properties:
        key = prop.identifier
        if key in ("rna_type", "name") or prop.is_readonly or prop.type in ("POINTER", "COLLECTION"):
            continue
        if old.is_property_set(key):
            setattr(new, key, getattr(old, key))


class OBJECT_OT_zonal_cut_plane(bpy.types.Operator):
    """Cut the model along a plane."""

    bl_idname = "object.zonal_cut_plane"
    bl_label = "Cut by Plane"
    bl_description = (
        "Cut surfaces, meshes and spaces along the plane of the active object, at any angle. A space that is cut "
        "becomes two spaces with matched surfaces between them"
    )
    bl_options = {"REGISTER", "UNDO"}

    plane: StringProperty(
        name="Cutting Plane",
        description="Object whose face gives the plane. Of a mesh with several faces, the active face is used",
        search=_plane_search,
        options={"SKIP_SAVE"},
    )
    scope: EnumProperty(
        name="Scope",
        default="SELECTED",
        items=[
            ("SELECTED", "Selection", "The selected objects, and the spaces they belong to"),
            ("ALL", "Entire Model", ""),
        ],
        options={"SKIP_SAVE"},
    )
    limit: BoolProperty(
        name="Only Where the Plane Reaches",
        default=True,
        description="Cut only the spaces and objects the face itself touches. Off: the plane has no end",
    )
    split: BoolProperty(
        name="Split Spaces",
        default=True,
        description="Make two spaces of every space that is cut. Off: the faces are only cut",
    )
    add: EnumProperty(
        name="Add Surfaces",
        options={"ENUM_FLAG"},
        default={"Wall", "Floor", "RoofCeiling"},
        items=[
            ("Wall", "Walls", "Close the parts with walls where the plane is steep"),
            ("Floor", "Floors", "Close the upper part with a floor where the plane is flat"),
            ("RoofCeiling", "Ceilings", "Close the lower part with a roof or ceiling where the plane is flat"),
        ],
        description="Surfaces to create on the cut. If only one side is created, it becomes adiabatic",
    )
    set_story: BoolProperty(
        name="Update Building Story",
        default=True,
        description="Give a new space on a higher level the building story used there, or a new one",
    )
    new_zone: BoolProperty(
        name="New Thermal Zone",
        default=True,
        description="Give every new space its own thermal zone with the settings of the original one. "
        "Off: both parts stay in the same zone",
    )
    remove_plane: BoolProperty(
        name="Remove Plane",
        default=True,
        description="Delete the cutting plane afterwards. Surfaces of the model are never deleted",
    )

    @classmethod
    def poll(cls, context):
        """Object mode with meshes."""
        return context.mode == "OBJECT" and any(o.type == "MESH" for o in context.scene.objects)

    def draw(self, context):
        """Draw the options; those of new spaces only count if spaces are split."""
        lay = self.layout
        lay.use_property_split = True
        lay.prop(self, "plane", icon="MESH_PLANE")
        lay.row().prop(self, "scope", expand=True)
        lay.prop(self, "limit")
        lay.prop(self, "split")
        col = lay.column()
        col.active = self.split
        col.row().prop(self, "add", expand=True)
        col.prop(self, "set_story")
        col.prop(self, "new_zone")
        lay.prop(self, "remove_plane")

    def _picked(self, context, plane) -> list:
        """The mesh objects in scope without the plane. Shading and joined copies are cut only if selected."""
        if self.scope == "SELECTED":
            found = [o for o in context.selected_objects if is_joined(o) or not is_loose(o)]
        else:
            found = [
                o for o in context.scene.objects if not is_loose(o) and surface_type(o) not in schema.SHADING_TYPES
            ]
        return [o for o in found if o.type == "MESH" and o != plane and o.data.polygons]

    def execute(self, context):
        """Cut, split the spaces and report."""
        scene = context.scene
        if not self.properties.is_property_set("plane") and context.active_object is not None:
            self.plane = context.active_object.name
        plane = scene.objects.get(self.plane)
        # not cancelled in these cases: the redo panel then offers another plane or the entire model
        if plane is None or plane.type != "MESH" or not plane.data.polygons:
            self.report({"WARNING"}, "Choose a mesh object as the cutting plane")
            return {"FINISHED"}
        context.view_layer.update()
        face = plane.data.polygons[0 if _single(plane) else plane.data.polygons.active]
        corners = _world_polygon(plane, face)
        normal = polygon_normal_unit(corners)
        if not any(normal):
            self.report({"WARNING"}, "The face of the cutting plane has no area")
            return {"FINISHED"}
        picked = self._picked(context, plane)
        if not picked and not self.properties.is_property_set("scope"):  # only the plane is selected
            self.scope = "ALL"
            picked = self._picked(context, plane)
        if not picked:
            self.report({"WARNING"}, "Select the objects to cut first")
            return {"FINISHED"}
        if next(c for c in (normal[2], normal[0], normal[1]) if abs(c) > 1e-3) < 0:  # the new space is the upper one
            normal = tuple(-c for c in normal)
        frame = CutFrame(normal)
        scale = scene.unit_settings.scale_length or 1.0  # metres per Blender unit
        tol, thin = 1e-3 / scale, _MIN_PART / scale
        level = sum(frame.local(p)[2] for p in corners) / len(corners)
        outline = [tuple(c * scale for c in frame.local(p)[:2]) for p in corners]
        if area2d(outline) < 0:
            outline.reverse()
        own = bool(surface_type(plane))  # a surface of the model used as the plane
        objects = [o for o in scene.objects if o != plane or own]

        def crossed(obs) -> bool:
            """Whether the plane leaves a part of the objects on both sides."""
            ranges = [_z_range(o, frame) for o in obs]
            return min(r[0] for r in ranges) + thin <= level <= max(r[1] for r in ranges) - thin

        def local(ob) -> list:
            """The faces in the coordinates of the cut, in metres."""
            return [[frame.local([c * scale for c in p]) for p in _world_polygon(ob, f)] for f in ob.data.polygons]

        def in_reach(faces, pieces=None) -> bool:
            """Whether the face of the plane touches them."""
            return not self.limit or reaches(faces, level * scale, outline, pieces)

        cuts: dict = {}  # name -> levels
        everything = _spaces(context, False) if self.split else {}
        if not own:
            everything = {k: rest for k, v in everything.items() if (rest := [o for o in v if o != plane])}
        hosts = {_space_of(o.zonal.parentSurface or o) for o in picked if _single(o)}
        plans, notes = {}, []
        for name in sorted(hosts & everything.keys()):
            obs = everything[name]
            if not crossed(obs):
                continue
            faces = [f for o in obs for f in local(o)]
            region = level_pieces(faces, level * scale)
            if region == [] or not in_reach(faces, region):
                continue
            if region is None:
                notes.append(f"{name}: not closed, only its surfaces were cut")
            else:
                plans[name] = [[(x / scale, y / scale) for x, y in p] for p in region]
            for o in bpy.data.collections[name].objects:
                if _single(o) and (o != plane or own) and surface_type(o) not in schema.SHADING_TYPES:
                    cuts[o.name] = {level}
        opened = meshes = 0
        for o in picked:
            shading = surface_type(o) in schema.SHADING_TYPES
            if o.name in cuts or (_single(o) and not shading and _space_of(o) in everything):
                continue  # the space decides
            if not crossed([o]) or not in_reach(local(o)):
                continue
            if _single(o):
                cuts[o.name] = {level}
            else:
                opened += not _cut_mesh(o, [level], self.split and not shading, tol, scale, frame)
                meshes += 1
        if opened:
            notes.append(f"{opened} mesh(es) not closed at the plane: no face added there")

        _spread(cuts, objects)
        pieces, alone = _cut_surfaces(cuts, objects, tol, frame)
        if alone:
            notes.append(f"{len(alone)} interior surface(s) without a partner set to Adiabatic")
        new = [o for obs in pieces.values() for o in obs[1:]]
        lows = {k: min(_z_range(o)[0] for o in v) for k, v in everything.items()}
        stories = [
            (lows[k], s)
            for k in sorted(lows, key=lows.__getitem__)
            if (s := bpy.data.collections[k].zonal.buildingStory)
        ]
        for name, region in plans.items():
            col = bpy.data.collections[name]
            story, zone = col.zonal.buildingStory, col.zonal.thermalZone
            if not own and plane.name in col.objects:  # drawn into the space: keep it out of the parts
                col.objects.unlink(plane)
                scene.collection.objects.link(plane)
            parts, made = _split_space(context, col, [level], [region], tol, frame, self.add)
            new += made
            if self.set_story:
                self._set_stories(parts, lows[name], story, stories, _SAME_LEVEL / scale)
            if self.new_zone:
                parts[1].zonal.thermalZone = parts[1].name
                _copy_zone(scene, zone, parts[1].name)
        if self.remove_plane and not own and _single(plane):
            data = plane.data
            bpy.data.objects.remove(plane, do_unlink=True)
            if not data.users:
                bpy.data.meshes.remove(data)
        context.view_layer.update()
        for o in new:
            if o.name in context.view_layer.objects:
                o.select_set(True)
        if notes:
            report_messages(self, notes)
        self.report({"INFO"}, f"Cut {len(pieces)} surface(s) and {meshes} mesh(es), split {len(plans)} space(s)")
        return {"FINISHED"}

    @staticmethod
    def _set_stories(parts, low: float, story: str, stories: list, near: float) -> None:
        """A part that starts on the level of the original space keeps its story, a higher one gets that of its level."""
        for part in parts:
            heights = [_z_range(o)[0] for o in part.objects if _single(o)]
            z = min(heights, default=low)
            if story and z <= low + near:
                continue
            found = min(((abs(z - h), s) for h, s in stories), default=(near + 1, ""))
            if found[0] > near:
                found = 0.0, next_storey(story, {s for _h, s in stories})
                stories.append((z, found[1]))
            part.zonal.buildingStory = found[1]


def register():
    """Register the operator."""
    bpy.utils.register_class(OBJECT_OT_zonal_cut_plane)


def unregister():
    """Unregister the operator."""
    bpy.utils.unregister_class(OBJECT_OT_zonal_cut_plane)
