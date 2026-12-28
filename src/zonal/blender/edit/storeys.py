"""Cut by Storey Height and Join to New Collection (imports bpy); maths of the cut in `core/rooms/storey_cut.py`."""

from __future__ import annotations

from bisect import bisect_right

import bmesh
import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty

from ...core import schema
from ...core.geom.geometry import point_in_polygon, polygon_centroid, polygon_normal_unit, seg_dist3
from ...core.geom.tools_geometry import match_surfaces
from ...core.rooms.storey_cut import UP, cut_levels, level_pieces, storey_index, storey_name
from ...core.tools_core import JOINED_COLLECTIONS, surface_type_from_normal, unique_name
from ..data.scene import displace_muted
from ..data.surface_data import clear_adjacency, surface_type
from ..preferences import report_messages
from .rebuild import SHELL_KEY, _spaces
from .surface_ops import (
    _clone_surface,
    _set_world_polygon,
    _space_of,
    _surface_type,
    _world_polygon,
    is_joined,
    is_loose,
)

_SIZES = ("volume", "ceilingHeight", "floorArea")  # stated for the whole space: wrong for a part of it


def _single(ob) -> bool:
    """A mesh object of one face."""
    return ob.type == "MESH" and len(ob.data.polygons) == 1


def _z_range(ob, frame=UP) -> tuple:
    """Lowest and highest point of a mesh object in world space, along the direction of the frame."""
    co = np.empty(len(ob.data.vertices) * 3, dtype=np.float32)
    ob.data.vertices.foreach_get("co", co)
    mw, n = np.array(ob.matrix_world), np.array(frame.normal)
    z = co.reshape(-1, 3) @ (n @ mw[:3, :3]) + n @ mw[:3, 3]
    return float(z.min()), float(z.max())


def _bisect(bm, levels, tol: float, frame=UP) -> None:
    """Cut a mesh in world coordinates at every level."""
    for z in levels:
        geom = [*bm.verts, *bm.edges, *bm.faces]
        bmesh.ops.bisect_plane(bm, geom=geom, dist=tol, plane_co=frame.world((0, 0, z)), plane_no=frame.normal)


def _cut_surface(ob, levels, tol: float, frame=UP) -> list:
    """The world polygons of a single-face object cut at the levels, from bottom to top."""
    bm = bmesh.new()
    try:
        bm.from_mesh(ob.data)
        bm.transform(ob.matrix_world)
        _bisect(bm, levels, tol, frame)
        polys = [[tuple(v.co) for v in f.verts] for f in bm.faces]
    finally:
        bm.free()
    return sorted(polys, key=lambda p: min(frame.local(v)[2] for v in p))


def _cut_mesh(ob, levels, floors: bool, tol: float, scale: float, frame=UP) -> bool:
    """Cut a mesh of several faces in place, with a face across every enclosed volume if `floors`.

    False if a level has no closed outline to fill.
    """
    if ob.data.users > 1:
        ob.data = ob.data.copy()
    closed = True
    bm = bmesh.new()
    try:
        bm.from_mesh(ob.data)
        bm.transform(ob.matrix_world)
        faces = [[frame.local([c * scale for c in v.co]) for v in f.verts] for f in bm.faces]
        _bisect(bm, levels, tol, frame)
        for z in levels if floors else ():
            pieces = level_pieces(faces, z * scale, cells=True)
            closed = closed and pieces is not None
            for piece in pieces or ():
                bm.faces.new([bm.verts.new(frame.world((x / scale, y / scale, z))) for x, y in piece])
            near = [v for v in bm.verts if abs(frame.local(v.co)[2] - z) <= tol]
            bmesh.ops.remove_doubles(bm, verts=near, dist=tol)
        bm.transform(ob.matrix_world.inverted())
        bm.to_mesh(ob.data)
        ob.data.update()
    finally:
        bm.free()
    return closed


def _distance(point, ob) -> float:
    """Distance of a point from a single-face object, 0 if it lies in front of it."""
    poly = _world_polygon(ob, ob.data.polygons[0])
    if point_in_polygon(point, poly, polygon_normal_unit(poly)):
        return 0.0
    return min(seg_dist3(point, a, b) for a, b in zip(poly, poly[1:] + poly[:1]))


def _link_pair(a, b) -> None:
    """Make two surfaces the two sides of one interior surface."""
    for x, y in ((a, b), (b, a)):
        x.zonal.outsideBoundaryCondition = "Surface"
        x.zonal.adjacentSurface = y


def _spread(cuts: dict, objects) -> None:
    """Cut windows with their wall, and both sides of a matched surface alike."""
    children: dict = {}
    for o in objects:
        if _single(o) and o.zonal.parentSurface is not None:
            children.setdefault(o.zonal.parentSurface.name, []).append(o)
    todo = list(cuts)
    while todo:
        ob = bpy.data.objects[todo.pop()]
        for other in [ob.zonal.adjacentSurface, *children.get(ob.name, ())]:
            if other is None or not _single(other) or not other.users_collection:
                continue
            have = cuts.setdefault(other.name, set())
            if not cuts[ob.name] <= have:
                have |= cuts[ob.name]
                todo.append(other.name)


def _cut_surfaces(cuts: dict, objects, tol: float, frame=UP) -> tuple:
    """Cut single-face objects at their levels: ``({name: [pieces]}, interior surfaces without a partner)``."""
    names = {o.name for o in bpy.data.objects}
    pieces, partners = {}, {}
    for name, levels in cuts.items():
        ob = bpy.data.objects[name]
        polys = _cut_surface(ob, sorted(levels), tol, frame)
        if len(polys) < 2:
            continue
        if ob.zonal.outsideBoundaryCondition == "Surface" and ob.zonal.adjacentSurface is not None:
            partners[name] = ob.zonal.adjacentSurface.name
        _set_world_polygon(ob, polys[0])
        pieces[name] = [ob, *(_clone_surface(ob, p, names) for p in polys[1:])]

    def parts(name):
        return pieces.get(name) or [bpy.data.objects[name]]

    alone, done = [], set()
    for a, b in partners.items():
        if a in done:
            continue
        done |= {a, b}
        both = parts(a) + parts(b)
        items = [(o.name, _world_polygon(o, o.data.polygons[0]), k) for k, n in enumerate((a, b)) for o in parts(n)]
        for o in both:
            clear_adjacency(o)
        for x, y in match_surfaces(items, tol):
            _link_pair(bpy.data.objects[x], bpy.data.objects[y])
        alone += [o for o in both if o.zonal.outsideBoundaryCondition != "Surface" and o.zonal.parentSurface is None]
    for o in alone:  # would be exposed to the outdoors
        o.zonal.outsideBoundaryCondition = "Adiabatic"

    new = [o for obs in pieces.values() for o in obs[1:]]
    for sub in [*objects, *new]:
        host = sub.zonal.parentSurface if _single(sub) else None
        if host is not None and host.name in pieces:
            centre = polygon_centroid(_world_polygon(sub, sub.data.polygons[0]))
            sub.zonal.parentSurface = min(pieces[host.name], key=lambda o: _distance(centre, o))
    return pieces, alone


def _band(ob, levels, tol: float, frame=UP) -> int:
    """The part of a cut space an object belongs to."""
    if ob.type != "MESH":
        return bisect_right(levels, frame.local(ob.matrix_world.translation)[2] + tol)
    ob = ob.zonal.parentSurface or ob
    low, high = _z_range(ob, frame)
    middle = (low + high) / 2
    if high - low <= 2 * tol:  # on a level: a floor belongs to the storey above, a ceiling to the one below
        if frame.horizontal:
            above = _surface_type(ob, ob.data.polygons[0]) == "Floor"
        else:
            above = frame.local(polygon_normal_unit(_world_polygon(ob, ob.data.polygons[0])))[2] < 0
        middle += 3 * tol if above else -3 * tol
    return bisect_right(levels, middle)


_LABELS = {"Floor": "Floor", "RoofCeiling": "Ceiling", "Wall": "Wall"}


def _split_space(context, col, levels, regions, tol: float, frame=UP, add=frozenset(_LABELS)) -> tuple:
    """Move everything above each level to a new space and close the parts: ``(parts, new surfaces)``.

    Only surfaces of the types in `add` are made; one whose other side is left out becomes adiabatic.
    """
    parent = next((c for c in bpy.data.collections if col.name in c.children), context.scene.collection)
    parts = [col]
    for _ in levels:
        new = bpy.data.collections.new(unique_name(col.name, {c.name for c in bpy.data.collections}))
        parent.children.link(new)
        for prop in col.zonal.bl_rna.properties:
            if prop.identifier not in ("rna_type", "name", *_SIZES) and not prop.is_readonly:
                setattr(new.zonal, prop.identifier, getattr(col.zonal, prop.identifier))
        parts.append(new)
    for key in _SIZES:
        col.zonal.property_unset(key)
    if SHELL_KEY in col:  # the shell of the whole room: "Rebuild Rooms" would restore it
        del col[SHELL_KEY]
    bands = [
        (ob, _band(ob, levels, tol, frame))
        for ob in col.objects
        if ob.type != "MESH" or (_single(ob) and surface_type(ob) not in schema.SHADING_TYPES)
    ]
    for ob, k in bands:
        if k:
            col.objects.unlink(ob)
            parts[k].objects.link(ob)
    made, names = [], {o.name for o in bpy.data.objects}
    for k, (z, pieces) in enumerate(zip(levels, regions)):
        for piece in pieces:
            pair = []
            for part, ring, side in ((parts[k], piece, 1), (parts[k + 1], piece[::-1], -1)):
                kind = surface_type_from_normal(side * frame.normal[2])
                if kind not in add:
                    continue
                poly = [frame.world((x, y, z)) for x, y in ring]
                name = unique_name(f"{part.name} {_LABELS[kind]}", names)
                names.add(name)
                me = bpy.data.meshes.new(name)
                me.from_pydata(poly, [], [list(range(len(poly)))])
                me.update()
                ob = bpy.data.objects.new(name, me)
                part.objects.link(ob)
                ob.zonal.surfaceType = kind
                pair.append(ob)
            if len(pair) == 2:
                _link_pair(*pair)
            elif pair:  # would be exposed to the outdoors
                pair[0].zonal.outsideBoundaryCondition = "Adiabatic"
            made += pair
    return parts, made


class OBJECT_OT_zonal_cut_storeys(bpy.types.Operator):
    """Cut the model into storeys."""

    bl_idname = "object.zonal_cut_storeys"
    bl_label = "Cut by Storey Height"
    bl_description = (
        "Cut surfaces and meshes at every storey level, and split spaces that are several storeys high into one "
        "space per storey"
    )
    bl_options = {"REGISTER", "UNDO"}

    height: FloatProperty(name="Storey Height", default=3.0, min=0.1, unit="LENGTH")
    ground: FloatProperty(
        name="Ground Floor Height",
        default=0.0,
        min=0.0,
        unit="LENGTH",
        description="Height of the storey at the base level, if it differs. 0: the storey height",
    )
    base: FloatProperty(
        name="Base Level",
        unit="LENGTH",
        options={"SKIP_SAVE"},
        description="Height of the floor of the lowest storey. Preset to the lowest point of the objects",
    )
    margin: FloatProperty(
        name="Minimum Height",
        default=0.5,
        min=0.0,
        unit="LENGTH",
        description="Nothing is cut where the part below or above the level would be lower than this",
    )
    split: BoolProperty(
        name="Split Spaces",
        default=True,
        description=(
            "Make a space of every storey, with a floor and a ceiling between them. Meshes that are no surfaces yet "
            "get a face at every level. Off: the faces are only cut"
        ),
    )
    scope: EnumProperty(
        name="Scope",
        default="SELECTED",
        items=[("SELECTED", "Selection", "The selected objects"), ("ALL", "Entire Model", "")],
    )

    @classmethod
    def poll(cls, context):
        """Object mode with meshes."""
        return context.mode == "OBJECT" and any(o.type == "MESH" for o in context.scene.objects)

    def _picked(self, context) -> list:
        """The mesh objects in scope. Shading and joined copies are cut only if selected."""
        if self.scope == "SELECTED":
            found = [o for o in context.selected_objects if o.type == "MESH" and (is_joined(o) or not is_loose(o))]
        else:
            found = [
                o
                for o in context.scene.objects
                if o.type == "MESH" and not is_loose(o) and surface_type(o) not in schema.SHADING_TYPES
            ]
        return [o for o in found if o.data.polygons]

    def _lowest(self, context) -> float:
        """Lowest point of the objects in scope."""
        return min((_z_range(o)[0] for o in self._picked(context)), default=0.0)

    def invoke(self, context, event):
        """Preset the base level and open the options dialog."""
        if self.scope == "SELECTED" and not self._picked(context):
            self.scope = "ALL"
        self.base = self._lowest(context)
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        """Cut, split the spaces and report."""
        picked = self._picked(context)
        if not picked:
            self.report({"WARNING"}, "Select the objects to cut first")
            return {"FINISHED"}  # not cancelled: the redo panel then offers the entire model
        if not self.properties.is_property_set("base"):
            self.base = self._lowest(context)
        scale = context.scene.unit_settings.scale_length or 1.0  # metres per Blender unit
        tol = 1e-3 / scale
        grid = (self.base, self.height, self.ground)
        objects = list(context.scene.objects)

        cuts: dict = {}  # name -> levels
        everything = _spaces(context, False) if self.split else {}
        lows, plans, notes = {}, {}, []
        hosts = {_space_of(o.zonal.parentSurface or o) for o in picked if _single(o)}
        for name, obs in everything.items():
            ranges = [_z_range(o) for o in obs]
            lows[name], high = min(r[0] for r in ranges), max(r[1] for r in ranges)
            if name not in hosts:
                continue
            levels = cut_levels(lows[name], high, *grid, self.margin)
            if not levels:
                continue
            faces = [[tuple(c * scale for c in p) for p in _world_polygon(o, o.data.polygons[0])] for o in obs]
            regions = [level_pieces(faces, z * scale) for z in levels]
            if any(r is None for r in regions):
                notes.append(f"{name}: not closed, only its surfaces were cut")
            else:
                plans[name] = levels, [[[(x / scale, y / scale) for x, y in p] for p in r] for r in regions]
            for o in bpy.data.collections[name].objects:
                if _single(o) and surface_type(o) not in schema.SHADING_TYPES:
                    cuts[o.name] = set(levels)
        opened = meshes = 0
        for o in picked:
            shading = surface_type(o) in schema.SHADING_TYPES
            if o.name in cuts or (_single(o) and not shading and _space_of(o) in everything):
                continue  # the space decides
            levels = cut_levels(*_z_range(o), *grid, self.margin)
            if not levels:
                continue
            if _single(o):
                cuts[o.name] = set(levels)
            else:
                opened += not _cut_mesh(o, levels, self.split and not shading, tol, scale)
                meshes += 1
        if opened:
            notes.append(f"{opened} mesh(es) not closed at every level: no floor added there")

        _spread(cuts, objects)
        pieces, alone = _cut_surfaces(cuts, objects, tol)
        if alone:
            notes.append(f"{len(alone)} interior surface(s) without a partner set to Adiabatic")
        new = [o for obs in pieces.values() for o in obs[1:]]
        if self.split:
            stories: dict = {}  # storey index -> the name already in use
            for name, low in sorted(lows.items(), key=lambda i: i[1]):
                if story := bpy.data.collections[name].zonal.buildingStory:
                    stories.setdefault(storey_index(low + self.margin, *grid), story)
            for name in sorted(hosts & lows.keys()):
                col = bpy.data.collections[name]
                floors, parts = [lows[name]], [col]
                if name in plans:
                    levels, regions = plans[name]
                    parts, made = _split_space(context, col, levels, regions, tol)
                    floors += levels
                    new += made
                for k, (part, low) in enumerate(zip(parts, floors)):
                    if k or not part.zonal.buildingStory:
                        index = storey_index(low + (tol if k else self.margin), *grid)
                        part.zonal.buildingStory = stories.get(index) or storey_name(index)
        context.view_layer.update()
        for o in new:
            if o.name in context.view_layer.objects:
                o.select_set(True)
        if notes:
            report_messages(self, notes)
        self.report(
            {"INFO"}, f"Cut {len(pieces)} surface(s) and {meshes} mesh(es), split {len(plans)} space(s) into storeys"
        )
        return {"FINISHED"}


# --- join ------------------------------------------------------------------------------------------


def _joined(depsgraph, objects, distance: float) -> tuple:
    """``(bmesh, materials)`` with the faces of all objects in world space, modifiers applied.

    Creates no data in the file: that would make Blender evaluate the scene again for every mesh.
    """
    materials: list = []
    bm = bmesh.new()
    for ob in objects:
        slots = [s.material for s in ob.material_slots] or [None]
        for m in slots:
            if m not in materials:
                materials.append(m)
        ev = ob.evaluated_get(depsgraph)
        me = ev.to_mesh()
        try:
            me.transform(ob.matrix_world)
            if ob.matrix_world.is_negative:
                me.flip_normals()
            index = np.zeros(len(me.polygons), dtype=np.int32)
            me.polygons.foreach_get("material_index", index)
            table = np.array([materials.index(m) for m in slots], dtype=np.int32)
            me.polygons.foreach_set("material_index", table[np.minimum(index, len(slots) - 1)])
            bm.from_mesh(me)
        finally:
            ev.to_mesh_clear()
    if distance > 0:
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=distance)
    return bm, materials


class OBJECT_OT_zonal_join_geometry(bpy.types.Operator):
    """Copy the geometry of spaces, storeys or the model into joined meshes."""

    bl_idname = "object.zonal_join_geometry"
    bl_label = "Join to New Collection"
    bl_description = (
        "Copy the surfaces of every space, every storey or the whole model and join each into one mesh in a new "
        "collection. The surfaces stay as they are; the joined copies are never exported"
    )
    bl_options = {"REGISTER", "UNDO"}

    by: EnumProperty(
        name="One Mesh per",
        default="SPACE",
        items=[
            ("SPACE", "Space", ""),
            ("STOREY", "Storey", "Spaces with the same building story"),
            ("MODEL", "Model", "Everything in one mesh"),
        ],
    )
    scope: EnumProperty(
        name="Scope",
        default="ALL",
        items=[("SELECTED", "Selection", "Spaces with a selected surface"), ("ALL", "Entire Model", "")],
    )
    openings: BoolProperty(name="Windows and Doors", default=True, description="Copy the sub surfaces too")
    interior: BoolProperty(
        name="Interior Surfaces",
        default=True,
        description="Copy matched surfaces whose two sides are both in the mesh. Off: only the outer shell remains",
    )
    shading: BoolProperty(name="Shading Surfaces", default=False, description="Copy the shading surfaces too")
    distance: FloatProperty(
        name="Merge Distance",
        default=1e-3,
        min=0.0,
        precision=4,
        unit="LENGTH",
        description="Vertices closer than this are merged, so the faces are connected. 0: off",
    )

    @classmethod
    def poll(cls, context):
        """Object mode with meshes."""
        return context.mode == "OBJECT" and any(o.type == "MESH" for o in context.scene.objects)

    def invoke(self, context, event):
        """Open the options dialog."""
        return context.window_manager.invoke_props_dialog(self)

    def _groups(self, context) -> tuple:
        """``({name: objects}, objects left out)``."""
        from ..panels.search import _story_of

        scene, groups, left = context.scene, {}, 0
        picked = {_space_of(o) for o in context.selected_objects if o.type == "MESH" and not is_loose(o)} - {""}
        for ob in scene.objects:
            if ob.type != "MESH" or not ob.data.polygons or is_loose(ob):
                continue
            kind, space = surface_type(ob), _space_of(ob)
            if self.scope == "SELECTED" and space not in picked and not (space == "" and ob.select_get()):
                continue
            if kind in schema.SHADING_TYPES and not self.shading:
                continue
            if kind in schema.SUBSURFACE_TYPES and not self.openings:
                continue
            key = {"SPACE": space, "STOREY": _story_of(scene, ob)}.get(self.by, "Model")
            if key:
                groups.setdefault(key, []).append(ob)
            else:
                left += 1
        if not self.interior:
            for obs in groups.values():
                own = {o.name for o in obs}
                obs[:] = [
                    o
                    for o in obs
                    if o.zonal.outsideBoundaryCondition != "Surface"
                    or (other := o.zonal.adjacentSurface) is None
                    or other.name not in own
                ]
        return {k: v for k, v in groups.items() if v}, left

    def execute(self, context):
        """Join every group and select the results."""
        groups, left = self._groups(context)
        if not groups:
            hint = "No space has a building story" if self.by == "STOREY" and left else "Nothing to join"
            self.report({"WARNING"}, hint)
            return {"FINISHED"}  # not cancelled: the redo panel then offers the other options
        with displace_muted(context.scene):
            context.view_layer.update()
            depsgraph = context.evaluated_depsgraph_get()
            joined = {k: _joined(depsgraph, groups[k], self.distance) for k in sorted(groups)}
        target = JOINED_COLLECTIONS[self.by]
        col = bpy.data.collections.get(target) or bpy.data.collections.new(target)
        if col not in context.scene.collection.children_recursive:
            context.scene.collection.children.link(col)
        for o in context.selected_objects:
            o.select_set(False)
        made = []
        for key, (bm, materials) in joined.items():
            name = f"{key} Joined"
            if (old := col.objects.get(name)) is not None:  # the copy of an earlier run
                data = old.data
                bpy.data.objects.remove(old, do_unlink=True)
                if not data.users:
                    bpy.data.meshes.remove(data)
            me = bpy.data.meshes.new(name)
            bm.to_mesh(me)
            bm.free()
            for m in materials if materials != [None] else ():
                me.materials.append(m)
            ob = bpy.data.objects.new(name, me)
            col.objects.link(ob)
            made.append(ob)
        context.view_layer.update()
        for ob in made:
            if ob.name in context.view_layer.objects:
                ob.select_set(True)
                context.view_layer.objects.active = ob
        if left:
            what = "building story" if self.by == "STOREY" else "space"
            self.report({"WARNING"}, f"{left} object(s) without a {what} left out")
        self.report(
            {"INFO"}, f"Joined {sum(map(len, groups.values()))} objects into {len(made)} mesh(es) in '{target}'"
        )
        return {"FINISHED"}


CLASSES = (OBJECT_OT_zonal_cut_storeys, OBJECT_OT_zonal_join_geometry)


def register():
    """Register the operators."""
    for c in CLASSES:
        bpy.utils.register_class(c)


def unregister():
    """Unregister the operators."""
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
