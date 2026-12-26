"""Rebuild Rooms, Align Walls and Close Roof Gaps (imports bpy), see the modules of the same names in `core/`.

The outlines come from the gbXML shell geometry that the import stores on the space collections (`SHELL_KEY`,
face polygons and floor area in Blender units), else from the surfaces of the space.
"""

from __future__ import annotations

import json
import math

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty
from mathutils import Vector

from ..core import rebuild_core as rb
from ..core import schema
from ..core.empty_areas import Filling
from ..core.geometry import polygon_area, polygon_centroid, polygon_normal_unit
from ..core.roof_gaps import close_roof_gaps
from ..core.tools_core import unique_name
from ..core.tools_geometry import project_polygon
from ..core.wall_align import move_walls
from .surface_data import clear_adjacency
from .surface_ops import (
    _clone_surface,
    _new_mesh,
    _set_world_polygon,
    _surface_type,
    _world_polygon,
    is_loose,
    loose_collection,
    space_collection,
)
from .ui import report_messages

SHELL_KEY = "zonal_shell"  # collection property: JSON: faces, stated area and volume


def _places(col) -> dict:
    """Name -> centre of the single-face objects of a space: tells later how the space was moved."""
    return {
        o.name: [round(c, 4) for c in polygon_centroid(_world_polygon(o, o.data.polygons[0]))]
        for o in col.objects
        if o.type == "MESH" and len(o.data.polygons) == 1
    }


def store_shell(col, faces, area: float, volume: float) -> None:
    """Keep the room shell (Blender units) on the space, with the places of its surfaces now."""
    shell = {"faces": faces, "area": area, "volume": volume, "places": _places(col)}
    col[SHELL_KEY] = json.dumps(shell)


def _stored_shells(names) -> dict:
    """Space name -> its stored shell, moved along with the surfaces since it was stored.

    Shells that cannot be brought to their surfaces are left out: the surfaces themselves are used then.
    """
    tol = 0.1 / (bpy.context.scene.unit_settings.scale_length or 1.0)
    found, pairs = {}, {}
    for name in names:
        col = bpy.data.collections[name]
        if SHELL_KEY in col:
            found[name] = json.loads(col[SHELL_KEY])
            now = _places(col)
            pairs[name] = [(p, now[k]) for k, p in found[name].get("places", {}).items() if k in now]
    everywhere = rb.find_move([p for own in pairs.values() for p in own], tol)
    shells = {}
    for name, shell in found.items():
        move = rb.find_move(pairs[name], tol) or everywhere
        points = [p for f in shell["faces"] for p in f]
        if move is not None:
            turn, shift = move
            points = [tuple(p) for p in (np.asarray(points) @ turn.T + shift).tolist()]
            rest = iter(points)
            shell["faces"] = [[next(rest) for _ in f] for f in shell["faces"]]
        middles = np.asarray(list(_places(bpy.data.collections[name]).values()))
        low, high = np.min(points, axis=0) - 10 * tol, np.max(points, axis=0) + 10 * tol
        if np.mean(np.all((middles >= low) & (middles <= high), axis=1)) >= 0.5:
            shells[name] = shell
    return shells


def _spaces(context, selected: bool) -> dict:
    """Space name -> its base surface objects (single faces)."""
    spaces: dict = {}
    for ob in context.scene.objects:
        if (
            ob.type == "MESH"
            and not is_loose(ob)
            and len(ob.data.polygons) == 1
            and ob.zonal.parentSurface is None
            and _surface_type(ob, ob.data.polygons[0]) in schema.BASE_SURFACE_TYPES
            and (name := space_collection(ob))
        ):
            spaces.setdefault(name, []).append(ob)
    if selected:
        picked = {space_collection(o.zonal.parentSurface or o) for o in context.selected_objects if o.type == "MESH"}
        spaces = {k: v for k, v in spaces.items() if k in picked}
    return spaces


def _kind(normal) -> str:
    """Floor, ceiling or wall by the outward normal."""
    return "ceiling" if normal[2] > 0.25 else "floor" if normal[2] < -0.25 else "wall"


def _template(face, kind, originals, reach: float):
    """``(original surface a new face takes its data from, whether it lies within reach)``; same orientation.

    `originals` are ``(object, polygon, normal, centroid)``; nearby planes are preferred to near centres. Without a
    surface of that orientation the result is ``(None, False)``.
    """
    normal, centre = Vector(polygon_normal_unit(face)), Vector(polygon_centroid(face))
    best = None
    for ob, poly, n, c in originals:
        if _kind(n) != kind or (kind == "wall" and normal.dot(Vector(n)) < 0.9):
            continue
        away = abs(Vector(n).dot(centre - Vector(poly[0])))
        key = (max(away - reach, 0.0), (centre - Vector(c)).length)
        if best is None or key < best[0]:
            best = key, ob
    return (best[1], best[0][0] == 0.0) if best else (None, False)


def _replace(context, col, originals, faces, reach: float):
    """Exchange the surfaces of a space by `faces` = ``[(kind, world polygon)]``.

    Returns ``(new (object, polygon) pairs, new interior surfaces, (sub surface, polygon) pairs still to be put on a
    new surface)``.
    """
    info = [
        (ob, poly, polygon_normal_unit(poly), polygon_centroid(poly))
        for ob in originals
        if (poly := _world_polygon(ob, ob.data.polygons[0]))
    ]
    old = {ob.name for ob in originals}
    subs = [
        (o, _world_polygon(o, o.data.polygons[0]))
        for o in context.scene.objects
        if o.type == "MESH" and (p := o.zonal.parentSurface) is not None and p.name in old
    ]
    names = {o.name for o in bpy.data.objects}
    new, interior, wanted = [], [], {}
    for kind, poly in faces:
        source, near = _template(poly, kind, info, reach)
        if source is not None:
            ob = _clone_surface(source, poly, names)
            wanted.setdefault(source.name, ob)
        else:
            name = unique_name(f"{col.name} {kind}", names)
            names.add(name)
            ob = bpy.data.objects.new(name, _new_mesh(originals[0].data, name, poly))
            col.objects.link(ob)
        if source is not None and source.zonal.outsideBoundaryCondition == "Surface":
            if near:
                interior.append(ob)
            clear_adjacency(ob)  # the old partner is replaced too: matching sets the new one
            ob.zonal.sunExposure = ob.zonal.windExposure = "DEFAULT"  # follow from the new boundary condition
        new.append((ob, poly))

    meshes = {ob.data for ob in originals}
    bpy.data.batch_remove(originals)  # one by one is slow: every removal updates the relations of all objects
    bpy.data.batch_remove([me for me in meshes if not me.users])
    for name, ob in wanted.items():  # the first successor keeps the name
        ob.name = name
        ob.data.name = name
    return new, interior, subs


def _windows(context, scale: float) -> list:
    """World polygons of all windows in metres."""
    return [
        [tuple(c * scale for c in p) for p in _world_polygon(o, o.data.polygons[0])]
        for o in context.scene.objects
        if o.type == "MESH"
        and len(o.data.polygons) == 1
        and o.zonal.parentSurface is not None
        and "Window" in _surface_type(o, o.data.polygons[0])
    ]


def _new_space(context, room, around, scale: float):
    """A space for an area that had none: ``(its (object, world polygon) pairs, the interior surfaces)``.

    `around` = ``[(space name, its surfaces)]`` of the neighbours, the nearest first: the new space joins the story
    of the first; floor and ceiling take the boundary condition of the nearest one on the same level.
    """
    beside = bpy.data.collections[around[0][0]]
    col = bpy.data.collections.new(room.name)
    parent = next((c for c in bpy.data.collections if beside.name in c.children), context.scene.collection)
    parent.children.link(col)
    col.zonal.buildingStory = beside.zonal.buildingStory
    level = []
    for _, obs in around:
        for ob in obs:
            poly = _world_polygon(ob, ob.data.polygons[0])
            normal = polygon_normal_unit(poly)
            height = {"floor": room.z0, "ceiling": room.z1}.get(_kind(normal))
            if height is not None and abs(poly[0][2] * scale - height) <= 0.5:
                level.append((ob, poly, normal, polygon_centroid(poly)))
    names = {o.name for o in bpy.data.objects}
    made, interior = [], []
    for kind, face in room.faces:
        poly = [tuple(c / scale for c in p) for p in face]
        name = unique_name(f"{col.name} {kind}", names)
        names.add(name)
        me = bpy.data.meshes.new(name)
        me.from_pydata(poly, [], [list(range(len(poly)))])
        me.update()
        ob = bpy.data.objects.new(name, me)
        col.objects.link(ob)
        source = None if kind == "wall" else _template(poly, kind, level, 0.0)[0]
        condition = "Surface" if kind == "wall" else source.zonal.outsideBoundaryCondition if source else "DEFAULT"
        if condition == "Surface":  # set by matching
            interior.append(ob)
        else:
            ob.zonal.outsideBoundaryCondition = condition
        made.append((ob, poly))
    return made, interior


def _host_index(hosts) -> list:
    """``(object, polygon, normal, low corner, high corner, space)`` of every surface that can take sub surfaces."""
    return [
        (ob, face, Vector(polygon_normal_unit(face)), *(tuple(map(f, zip(*face))) for f in (min, max)), space)
        for space, ob, face in hosts
    ]


def _rehost(sub, poly, hosts, names, reach: float, tol: float) -> bool:
    """Project a sub surface onto the new walls (roof, floor) facing the same way; False if none takes it.

    `hosts` come from `_host_index`; the space of the sub surface is preferred, but another one may take it.
    """
    normal, centre = Vector(polygon_normal_unit(poly)), Vector(polygon_centroid(poly))
    own = space_collection(sub)
    low, high = (tuple(map(f, zip(*poly))) for f in (min, max))
    # Blender stores 32 bit coordinates: far from the origin (georeferenced models) faces are less flat
    tol = max(tol, 2.4e-7 * max(abs(c) for p in poly for c in p))
    found = []
    for ob, face, n, lo, hi, space in hosts:
        if normal.dot(n) < 0.95 or any(low[i] > hi[i] + reach or high[i] < lo[i] - reach for i in range(3)):
            continue
        away = n.dot(centre - Vector(face[0]))
        if abs(away) > reach:
            continue
        flat = [tuple(Vector(p) - n * n.dot(Vector(p) - Vector(face[0]))) for p in poly]
        part = project_polygon(flat, face, tol)
        if part is not None and polygon_area(part) > 0.01 * polygon_area(poly):
            found.append((space != own, abs(away), ob, space, part))
    if not found:
        sub.zonal.parentSurface = None
        target = loose_collection(create=True)
        for c in list(sub.users_collection):
            c.objects.unlink(sub)
        target.objects.link(sub)
        return False
    other, nearest, _, space, _ = min(found, key=lambda f: f[:2])
    if other:  # the sub surface goes to the space of its new wall
        for c in list(sub.users_collection):
            c.objects.unlink(sub)
        bpy.data.collections[space].objects.link(sub)
    mine = [f for f in found if f[3] == space and f[1] <= nearest + 10 * tol]  # one wall, possibly split in pieces
    for k, (_, _, host, _, part) in enumerate(mine):
        ob = sub if k == 0 else _clone_surface(sub, part, names)
        if k == 0:
            _set_world_polygon(ob, part)
        clear_adjacency(ob)
        ob.zonal.parentSurface = host
    return True


def _unmatched_to_adiabatic(interior) -> int:
    """Former interior surfaces left without a partner would be exposed to the outdoors."""
    alone = [o for o in interior if o.zonal.outsideBoundaryCondition != "Surface"]
    for o in alone:
        o.zonal.outsideBoundaryCondition = "Adiabatic"
    return len(alone)


class _RoomTool:
    """Properties and checks shared by the commands that work on rooms."""

    bl_options = {"REGISTER", "UNDO"}

    gap: FloatProperty(
        name="Gap Distance",
        default=0.45,
        min=0.001,
        max=2.0,
        unit="LENGTH",
        description="Walls, and ceilings below floors, closer than this are joined. About the thickest wall",
    )
    scope: EnumProperty(
        name="Scope",
        default="SELECTED",
        items=[("SELECTED", "Selection", "Spaces with a selected surface"), ("ALL", "Entire Model", "")],
    )

    @classmethod
    def poll(cls, context):
        """Object mode with surfaces in a space."""
        return context.mode == "OBJECT" and any(o.type == "MESH" for o in context.scene.objects)

    def picked_spaces(self, context) -> dict:
        """The spaces to work on; warns when the selection has none."""
        spaces = _spaces(context, self.scope == "SELECTED")
        if not spaces and self.scope == "SELECTED":
            self.report({"WARNING"}, "Select a surface of each room first")
        return spaces


class OBJECT_OT_zonal_rebuild_rooms(_RoomTool, bpy.types.Operator):
    """Rebuild all rooms with shared walls."""

    bl_idname = "object.zonal_rebuild_rooms"
    bl_label = "Rebuild Rooms"
    bl_description = (
        "Replace the surfaces of spaces by new ones built from their floor outlines: walls, floors and ceilings "
        "closer than the gap distance are joined, then the surfaces are matched"
    )
    source: EnumProperty(
        name="Outlines From",
        default="SHELL",
        items=[
            ("SHELL", "Shell Geometry", "Room shells of the imported gbXML file, else the surfaces"),
            ("SURFACES", "Surfaces", "Floor faces of the surfaces in the scene, keeping your own edits"),
        ],
    )
    hole_area: FloatProperty(
        name="Area Threshold",
        default=1.0,
        min=0.0,
        unit="AREA",
        description="The maximum area for a hole below which it will be removed",
    )
    segment: FloatProperty(
        name="Segment Distance",
        default=0.2,
        min=0.0,
        unit="LENGTH",
        description="The maximum length of a segment below which it will be removed",
    )

    fill: BoolProperty(
        name="Fill Empty Areas",
        default=True,
        description=(
            "Create a space for every area enclosed by the rooms of a storey that belongs to no room. "
            "Narrow and small areas are added to a room beside them; courtyards stay open"
        ),
    )

    def execute(self, context):
        """Rebuild, exchange the surfaces, match and report."""
        scale = context.scene.unit_settings.scale_length or 1.0  # metres per Blender unit
        spaces = self.picked_spaces(context)
        if not spaces and self.scope == "SELECTED":
            return {"FINISHED"}  # not cancelled: the redo panel then offers the entire model
        shells, areas, volumes = {}, {}, {}
        kept = _stored_shells(spaces) if self.source == "SHELL" else {}
        for name, obs in spaces.items():
            if stored := kept.get(name):
                faces, areas[name] = stored["faces"], stored["area"] * scale**2
                volumes[name] = stored.get("volume", 0.0) * scale**3
            else:
                faces = [_world_polygon(o, o.data.polygons[0]) for o in obs]
            shells[name] = [[tuple(c * scale for c in p) for p in f] for f in faces]
        walls = None
        if self.source == "SHELL" and areas:  # the shells of two rooms can differ, their shared surface cannot
            walls = [
                [tuple(c * scale for c in p) for p in _world_polygon(o, o.data.polygons[0])]
                for obs in _spaces(context, False).values()
                for o in obs
            ]
        everything, filling = spaces, None
        if self.fill:
            everything = _spaces(context, False)
            others = {
                name: [[tuple(c * scale for c in p) for p in _world_polygon(o, o.data.polygons[0])] for o in obs]
                for name, obs in everything.items()
                if name not in shells
            }
            taken = {c.name for c in bpy.data.collections}
            filling = Filling(windows=_windows(context, scale), others=others, taken=taken)
        rooms, skipped = rb.rebuild(
            shells,
            self.gap * scale,
            self.hole_area * scale**2,
            self.segment * scale,
            areas=areas,
            volumes=volumes,
            walls=walls,
            filling=filling,
        )
        if not rooms:
            report_messages(self, [f"{n}: not rebuilt, {why}" for n, why in sorted(skipped.items())])
            self.report({"WARNING"}, "No room could be rebuilt")
            return {"CANCELLED"}

        tol, reach = 1e-3 / scale, self.gap + 0.05 / scale
        # openings often sit on the outer face of a thick wall, the rooms end at its inner face
        opening_reach = max(self.gap, 1.0 / scale) + 0.05 / scale
        new, subs, hosts, lines, interior = [], [], [], [], []
        # surfaces of rooms left unchanged whose partner is about to be replaced
        added = [room for room in rooms if room.name not in spaces]
        rooms = [room for room in rooms if room.name in spaces]
        replaced = {o.name for room in rooms for o in spaces[room.name]}
        interior += [
            o
            for name, obs in _spaces(context, False).items()
            for o in obs
            if o.name not in replaced and (other := o.zonal.adjacentSurface) is not None and other.name in replaced
        ]
        for o in interior:
            clear_adjacency(o)
        for room in added:  # first, while the surfaces around still exist
            around = [(n, everything[n]) for n in filling.sources[room.name] if n in everything]
            made, inner = _new_space(context, room, around or list(spaces.items())[:1], scale)
            interior += inner
            new += [ob for ob, _ in made]
            hosts += [(room.name, ob, poly) for ob, poly in made]
            lines.append(f"{room.name}: new space, {rb.area_of(room.loops):.1f} m², check it")
        for room in rooms:
            col = bpy.data.collections[room.name]
            faces = [(kind, [tuple(c / scale for c in p) for p in f]) for kind, f in room.faces]
            made, inner, openings = _replace(context, col, spaces[room.name], faces, reach)
            interior += inner
            new += [ob for ob, _ in made]
            hosts += [(room.name, ob, poly) for ob, poly in made]
            subs += openings
            area = rb.area_of(room.loops)
            if room.area and abs(area - room.area) > 0.1 * room.area:
                lines.append(f"{room.name}: floor area {room.area:.1f} m² -> {area:.1f} m²")
        lines += [f"{n}: not rebuilt, {why}" for n, why in sorted(skipped.items())]
        lines += filling.notes if filling else []
        # rooms left unchanged can take openings of their neighbours too
        hosts += [
            (name, o, _world_polygon(o, o.data.polygons[0])) for name in skipped if name in spaces for o in spaces[name]
        ]
        index, names = _host_index(hosts), {o.name for o in bpy.data.objects}
        lost = sum(not _rehost(sub, poly, index, names, opening_reach, tol) for sub, poly in subs)

        context.view_layer.update()  # forget the removed objects
        for ob in context.view_layer.objects:
            ob.select_set(False)
        visible = set(context.view_layer.objects)
        for ob in new:
            if ob in visible:
                ob.select_set(True)
        context.view_layer.update()
        bpy.ops.object.zonal_match_surfaces(
            mode="MATCH", scope="ALL" if self.scope == "ALL" else "SELECTED", tolerance=max(tol, 1e-3)
        )
        for room in rooms:  # the shell where the room is now, for the next time
            if stored := kept.get(room.name):
                store_shell(bpy.data.collections[room.name], stored["faces"], stored["area"], stored.get("volume", 0.0))
        alone = _unmatched_to_adiabatic(interior)
        to_check = {*skipped, *(room.name for room in added)}
        for ob in visible & set(context.view_layer.objects):  # leave the rooms to check selected
            ob.select_set(space_collection(ob) in to_check)

        report_messages(self, lines)
        msg = f"Rebuilt {len(rooms)} of {len(shells)} rooms"
        if skipped:
            msg += f"; {len(skipped)} left unchanged (selected)"
        if added:
            msg += f"; {len(added)} new space(s) in empty areas (selected)"
        if alone:
            msg += f"; {alone} interior surface(s) without partner set to Adiabatic"
        if lost:
            msg += f"; {lost} sub surface(s) moved to Loose Geometry"
        self.report({"WARNING" if skipped or added or lost else "INFO"}, msg)
        return {"FINISHED"}


class OBJECT_OT_zonal_align_walls(_RoomTool, bpy.types.Operator):
    """Move the walls of neighbouring rooms onto common lines."""

    bl_idname = "object.zonal_align_walls"
    bl_label = "Align Walls"
    bl_description = (
        "Move the walls of spaces onto common lines where they are closer than the gap distance, keeping the "
        "surfaces and their windows, then match the surfaces. With a selection, the other spaces stay"
    )

    def execute(self, context):
        """Move the vertices, match and report."""
        picked = self.picked_spaces(context)
        if not picked:
            return {"FINISHED"}
        scale = context.scene.unit_settings.scale_length or 1.0  # metres per Blender unit
        spaces = _spaces(context, False)
        faces = {
            name: [[tuple(c * scale for c in p) for p in _world_polygon(o, o.data.polygons[0])] for o in obs]
            for name, obs in spaces.items()
        }
        moved, moves, skipped = move_walls(faces, self.gap * scale, frozenset(spaces) - frozenset(picked))
        subs: dict = {}
        for ob in context.scene.objects:
            if ob.type == "MESH" and not is_loose(ob) and ob.zonal.parentSurface is not None:
                subs.setdefault(ob.zonal.parentSurface, []).append(ob)

        changed, interior, gone = [], set(), []
        for name, polys in moved.items():
            for ob, poly, old in zip(spaces[name], polys, faces[name]):
                if (
                    poly is not None
                    and len(poly) == len(old)
                    and all(math.dist(p, q) < 1e-4 for p, q in zip(poly, old))
                ):
                    continue
                if poly is None and ob in subs:
                    continue  # keep a surface that still carries windows
                if ob.zonal.outsideBoundaryCondition == "Surface":
                    interior.add(ob)
                    if (other := ob.zonal.adjacentSurface) is not None:
                        interior.add(other)
                if poly is None:
                    gone.append(ob)
                    continue
                _set_world_polygon(ob, [tuple(c / scale for c in p) for p in poly])
                changed.append(ob)
                for sub in subs.get(ob, []):
                    points = [
                        moves[name](tuple(c * scale for c in p)) for p in _world_polygon(sub, sub.data.polygons[0])
                    ]
                    _set_world_polygon(sub, [tuple(c / scale for c in p) for p in points])
        for ob in interior:
            clear_adjacency(ob)
        interior -= set(gone)
        for ob in gone:
            bpy.data.objects.remove(ob)

        context.view_layer.update()
        if changed:
            selected = list(context.selected_objects)
            for ob in selected:
                ob.select_set(False)
            visible = set(context.view_layer.objects)
            for ob in [o for name in picked for o in _spaces(context, False).get(name, [])]:
                if ob in visible:
                    ob.select_set(True)
            context.view_layer.update()
            bpy.ops.object.zonal_match_surfaces(
                mode="MATCH", scope="ALL" if self.scope == "ALL" else "SELECTED", tolerance=max(1e-3 / scale, 1e-3)
            )
            context.view_layer.update()
        alone = _unmatched_to_adiabatic(interior & set(context.scene.objects))

        msg = f"Moved {len(changed)} surface(s)"
        if gone:
            msg += f"; removed {len(gone)} collapsed surface(s)"
        if skipped:
            msg += f"; {len(skipped)} room(s) left unchanged"
            report_messages(
                self, [f"{name}: walls not aligned, the room would not stay intact" for name in sorted(skipped)]
            )
        if alone:
            msg += f"; {alone} interior surface(s) without partner set to Adiabatic"
        self.report({"WARNING" if skipped else "INFO"}, msg)
        return {"FINISHED"}


class OBJECT_OT_zonal_close_roof_gaps(_RoomTool, bpy.types.Operator):
    """Widen floors, ceilings and roofs to the walls."""

    bl_idname = "object.zonal_close_roof_gaps"
    bl_label = "Close Roof Gaps"
    bl_description = (
        "Move the edges of floors, ceilings and roofs onto the walls of their space where they stop short of them, "
        "then match the surfaces. Walls stay where they are"
    )

    gap: FloatProperty(
        name="Gap Distance",
        default=0.45,
        min=0.001,
        max=2.0,
        unit="LENGTH",
        description="Gaps up to this width are closed. About the thickest wall",
    )

    def execute(self, context):
        """Move the edges, match and report."""
        picked = self.picked_spaces(context)
        if not picked:
            return {"FINISHED"}
        scale = context.scene.unit_settings.scale_length or 1.0  # metres per Blender unit
        faces = {
            name: [[tuple(c * scale for c in p) for p in _world_polygon(o, o.data.polygons[0])] for o in obs]
            for name, obs in picked.items()
        }
        found = close_roof_gaps(faces, self.gap * scale)
        changed, interior = [], set()
        for name, polys in found.items():
            for i, poly in polys.items():
                ob = picked[name][i]
                if ob.zonal.outsideBoundaryCondition == "Surface":
                    interior.add(ob)
                    if (other := ob.zonal.adjacentSurface) is not None:
                        interior.add(other)
                _set_world_polygon(ob, [tuple(c / scale for c in p) for p in poly])
                changed.append(ob)
        for ob in interior:
            clear_adjacency(ob)

        if changed:
            context.view_layer.update()
            selected = list(context.selected_objects)
            for ob in selected:
                ob.select_set(False)
            visible = set(context.view_layer.objects)
            for ob in [o for obs in picked.values() for o in obs]:
                if ob in visible:
                    ob.select_set(True)
            context.view_layer.update()
            bpy.ops.object.zonal_match_surfaces(
                mode="MATCH", scope="ALL" if self.scope == "ALL" else "SELECTED", tolerance=max(1e-3 / scale, 1e-3)
            )
            context.view_layer.update()
        alone = _unmatched_to_adiabatic(interior & set(context.scene.objects))
        msg = f"Widened {len(changed)} floor, ceiling and roof surface(s)"
        if alone:
            msg += f"; {alone} interior surface(s) without partner set to Adiabatic"
        self.report({"INFO"}, msg)
        return {"FINISHED"}


CLASSES = (OBJECT_OT_zonal_rebuild_rooms, OBJECT_OT_zonal_align_walls, OBJECT_OT_zonal_close_roof_gaps)
