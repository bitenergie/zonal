"""Rebuild Rooms, Align Walls, Close Roof Gaps and Extract Exterior Shell (imports bpy), maths in `core/`.

The outlines come from the gbXML shell geometry that the import stores on the space collections (`SHELL_KEY`,
face polygons and floor area in Blender units), else from the surfaces of the space.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty
from mathutils import Vector

from ...core import schema
from ...core.geom.geometry import polygon_area, polygon_centroid, polygon_normal_unit
from ...core.geom.tools_geometry import match_surfaces, project_polygon, split_overlap
from ...core.osm.gbxml_same_room import is_worth_a_piece, pair_across
from ...core.rooms import rebuild_core as rb
from ...core.rooms.empty_areas import Filling
from ...core.rooms.exterior_shell import extract
from ...core.rooms.ground_level import split_at_ground
from ...core.rooms.near_wall import nearest_place
from ...core.rooms.roof_gaps import close_roof_gaps
from ...core.rooms.stepped_rooms import floor_area
from ...core.rooms.wall_align import move_walls
from ...core.tools_core import EXTERIOR_COLLECTION, unique_name
from ..data.surface_data import clear_adjacency
from ..preferences import report_messages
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

SHELL_KEY = "zonal_shell"  # collection property: JSON: faces, stated area and volume
REBUILT_KEY = "zonal_rebuilt"  # collection property: gap distance (metres) of the last Rebuild Rooms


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
    surface of that orientation the result is ``(None, False)``. A wall that is mostly exterior does not become
    adiabatic because of a column in it (same room on both sides in gbXML), which may be closest to its centre.
    """
    normal, centre = Vector(polygon_normal_unit(face)), Vector(polygon_centroid(face))
    best, exterior, covered = None, None, {True: 0.0, False: 0.0}
    for ob, poly, n, c in originals:
        if _kind(n) != kind or (kind == "wall" and normal.dot(Vector(n)) < 0.9):
            continue
        away = abs(Vector(n).dot(centre - Vector(poly[0])))
        key = (max(away - reach, 0.0), (centre - Vector(c)).length)
        if best is None or key < best[0]:
            best = key, ob
        condition = ob.zonal.outsideBoundaryCondition
        if kind == "wall" and key[0] == 0.0 and condition in {"Adiabatic", "DEFAULT", "Outdoors"}:
            outside = condition != "Adiabatic"
            covered[outside] += _overlap(_onto(poly, face), face, 1e-3)
            if outside and (exterior is None or key < exterior[0]):
                exterior = key, ob
    if exterior and best and best[1].zonal.outsideBoundaryCondition == "Adiabatic" and covered[True] > covered[False]:
        best = exterior
    return (best[1], best[0][0] == 0.0) if best else (None, False)


def _by_ground(faces, info, reach: float, scale: float) -> list:
    """``[(kind, polygon, surfaces it can take its data from)]``: walls that rise above the ground are cut there,
    since a window on a ground wall stops EnergyPlus."""
    grounds = [i for i in info if i[0].zonal.outsideBoundaryCondition == "Ground" and _kind(i[2]) == "wall"]
    rest = [i for i in info if i not in grounds]
    out = []
    for kind, poly in faces:
        parts = split_at_ground(poly, [g[1] for g in grounds], reach, 0.5 / scale) if kind == "wall" else None
        if parts is None:
            out.append((kind, poly, info))
        else:
            out += [(kind, p, grounds) for p in parts[0]] + [(kind, p, rest) for p in parts[1]]
    return out


def _replace(context, col, originals, faces, reach: float, scale: float = 1.0):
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
    for kind, poly, sources in _by_ground(faces, info, reach, scale):
        source, near = _template(poly, kind, sources, reach)
        if source is not None:
            ob = _clone_surface(source, poly, names)
            wanted.setdefault(source.name, ob)
            wrong, right = {"ceiling": ("Floor", "RoofCeiling"), "floor": ("RoofCeiling", "Floor")}.get(kind, ("", ""))
            if ob.zonal.surfaceType == wrong:  # common in gbXML; the export would turn the surface over
                ob.zonal.surfaceType = right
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
    of the first; floor and ceiling take the boundary condition of the nearest one on the same level. If a neighbour
    has a thermal zone, the space gets one of its own: EnergyPlus leaves out spaces without a zone and makes the
    surfaces around them adiabatic.
    """
    beside = bpy.data.collections[around[0][0]]
    col = bpy.data.collections.new(room.name)
    parent = next((c for c in bpy.data.collections if beside.name in c.children), context.scene.collection)
    parent.children.link(col)
    col.zonal.buildingStory = beside.zonal.buildingStory
    if any(bpy.data.collections[name].zonal.thermalZone for name, _ in around):
        col.zonal.thermalZone = unique_name(col.name, {c.zonal.thermalZone for c in bpy.data.collections})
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


def _to_nearest_wall(context, lost, scale: float) -> list:
    """Put exterior windows and doors without a wall on the nearest exterior wall of their space; returns notes.

    `lost` has ``(sub surface, polygon, space)``. Run after matching: only then it is known which walls are exterior.
    """
    spaces, lines, openings = _spaces(context, False), [], {}
    for ob in context.scene.objects:
        if ob.type == "MESH" and len(ob.data.polygons) == 1 and not is_loose(ob) and ob.zonal.parentSurface is not None:
            openings.setdefault(ob.zonal.parentSurface, []).append(_world_polygon(ob, ob.data.polygons[0]))
    for sub, poly, space in sorted(lost, key=lambda item: -polygon_area(item[1])):
        walls = [o for o in spaces.get(space, []) if o.zonal.outsideBoundaryCondition in {"DEFAULT", "Outdoors"}]
        faces = [(_world_polygon(o, o.data.polygons[0]), openings.get(o, [])) for o in walls]
        found = nearest_place(poly, faces, 2.0 / scale, scale=scale)
        if found is None:
            continue
        i, placed, distance, angle = found
        for c in list(sub.users_collection):
            c.objects.unlink(sub)
        bpy.data.collections[space].objects.link(sub)
        _set_world_polygon(sub, placed)
        clear_adjacency(sub)
        sub.zonal.parentSurface = walls[i]
        openings.setdefault(walls[i], []).append(placed)
        lines.append(
            f"{space}: {sub.name} put on the nearest wall, {distance * scale:.1f} m away and turned by {angle:.0f}°"
        )
    context.view_layer.update()
    return lines


def _trim_overlaps(context, scale: float, tol: float) -> list:
    """Cut windows and doors where a larger one on the same wall covers them, remove what is left without a use.

    They come from different walls of the file that are one wall now; EnergyPlus stops if they exceed it. Run after
    matching: both sides of a wall are looked at together and get the same pieces. Returns notes.
    """
    openings: dict = {}
    for ob in context.scene.objects:
        if ob.type == "MESH" and len(ob.data.polygons) == 1 and not is_loose(ob) and ob.zonal.parentSurface is not None:
            openings.setdefault(ob.zonal.parentSurface, []).append((ob, _world_polygon(ob, ob.data.polygons[0])))
    names, lines, done = {o.name for o in bpy.data.objects}, [], set()
    for wall, own in openings.items():
        behind = wall.zonal.adjacentSurface
        if behind is not None and behind.zonal.adjacentSurface != wall:
            behind = None
        if wall in done or len(own) + len(openings.get(behind, [])) < 2:
            continue
        done.update((wall, behind))
        entries = [(poly, [(ob, False)]) for ob, poly in own]  # one per opening, with its objects on both sides
        for ob, poly in openings.get(behind, []):
            poly = poly[::-1]
            for there, obs in entries:
                size = max(polygon_area(poly), polygon_area(there))
                if len(obs) == 1 and not obs[0][1] and _overlap(poly, there, 10 * tol) >= 0.9 * size:
                    obs.append((ob, True))
                    break
            else:
                entries.append((poly, [(ob, True)]))
        lines += _trim_wall(entries, names, scale, tol)
    return lines


def _trim_wall(entries, names, scale: float, tol: float) -> list:
    """`_trim_overlaps` for one wall; `entries` = ``[(polygon, [(object, whether it is wound the other way)])]``."""
    lines, placed, least = [], [], 0.02 / scale**2
    for poly, obs in sorted(entries, key=lambda e: -polygon_area(e[0])):
        pieces, over = [poly], ""
        for other, there in placed:
            left = []
            for piece in pieces:
                cut = split_overlap(piece, there[::-1], 10 * tol)
                if cut is None or sum(map(polygon_area, cut["and_a"])) < least:
                    left.append(piece)
                else:
                    over = over or other
                    left += cut["a_only"]
            pieces = left
        ob = obs[0][0]
        name = ob.name
        if over:
            pieces = [p for p in pieces if _is_useful(p, scale)]
            before, after = (sum(map(polygon_area, ps)) * scale**2 for ps in ([poly], pieces))
            lines.append(
                f"{space_collection(ob)}: {name} overlapped {over}, "
                + (f"trimmed from {before:.1f} to {after:.1f} m²" if pieces else f"removed ({before:.1f} m²)")
            )
            for ob, turned in obs:
                for piece in pieces[1:]:
                    clear_adjacency(_clone_surface(ob, piece[::-1] if turned else piece, names))
                if pieces:
                    _set_world_polygon(ob, pieces[0][::-1] if turned else pieces[0])
                else:
                    bpy.data.objects.remove(ob)
        placed += [(name, piece) for piece in pieces]
    return lines


def _is_useful(poly, scale: float) -> bool:
    """Whether a piece of a window is more than a strip (5 cm) or crumb (0.05 m²)."""
    area, around = polygon_area(poly), sum(math.dist(a, b) for a, b in zip(poly, poly[1:] + poly[:1]))
    return area * scale**2 >= 0.05 and 2 * area / around * scale >= 0.05


def _inside(poly, face, tol: float):
    """The part of a sub surface inside the surface `face` (wound like it), None if more than 1 % sticks out."""
    tol = max(tol, 2.4e-7 * max(abs(c) for p in poly for c in p))  # as in `_rehost`
    part = project_polygon(poly, face, tol)
    return part if part is not None and polygon_area(part) >= 0.99 * polygon_area(poly) else None


def _trim(sub, poly, part) -> None:
    """Cut off what sticks out of the surface: the export skips a sub surface that is not inside its surface."""
    if polygon_area(part) < (1 - 1e-5) * polygon_area(poly):
        _set_world_polygon(sub, part)


def _hosted(context, tol: float) -> dict:
    """``{sub surface: area of its surface}`` for all sub surfaces that lie inside their surface."""
    out = {}
    for sub in context.scene.objects:
        if sub.type != "MESH" or len(sub.data.polygons) != 1 or is_loose(sub):
            continue
        host = sub.zonal.parentSurface
        if host is None or len(host.data.polygons) != 1:
            continue
        face = _world_polygon(host, host.data.polygons[0])
        if _inside(_world_polygon(sub, sub.data.polygons[0]), face, tol) is not None:
            out[sub] = polygon_area(face)
    return out


def _follow_split(context, hosted: dict, reach: float, tol: float) -> None:
    """Move sub surfaces to the piece they lie in, where matching has split their surface (`hosted`: state before).

    One that lies across several pieces is divided; its parts are matched again.
    """
    names, spaces, divided = {o.name for o in bpy.data.objects}, _spaces(context, False), []
    walls = {}
    for sub, area in hosted.items():
        host = sub.zonal.parentSurface
        face = _world_polygon(host, host.data.polygons[0])
        if abs(polygon_area(face) - area) <= 1e-4 * area:
            continue
        poly = _world_polygon(sub, sub.data.polygons[0])
        if (part := _inside(poly, face, tol)) is not None:
            _trim(sub, poly, part)
            continue
        space = space_collection(sub)
        if space not in walls:
            walls[space] = [(space, o, _world_polygon(o, o.data.polygons[0])) for o in spaces.get(space, [])]
        fitting = ((o, part) for _, o, f in walls[space] if (part := _inside(poly, f, tol)) is not None)
        whole, part = next(fitting, (None, None))
        if whole is not None:
            sub.zonal.parentSurface = whole
            _trim(sub, poly, part)
            continue
        partner, before = sub.zonal.adjacentSurface, set(names)
        if partner is not None:
            clear_adjacency(partner)
            divided.append(partner)
        _rehost(sub, poly, _host_index(walls[space]), names, reach, tol)
        divided += [sub, *(bpy.data.objects[n] for n in names - before)]
    parts = [(o.name, _world_polygon(o, o.data.polygons[0]), space_collection(o)) for o in dict.fromkeys(divided)]
    for pair in match_surfaces(parts, max(tol, 1e-3)):
        for a, b in (pair, pair[::-1]):
            bpy.data.objects[a].zonal.outsideBoundaryCondition = "Surface"
            bpy.data.objects[a].zonal.adjacentSurface = bpy.data.objects[b]


def _drop_stale_pairs(subs, touched) -> None:
    """Clear links of sub surfaces that are not mutual, or whose surfaces are not matched with each other."""
    for sub in subs:
        other = sub.zonal.adjacentSurface
        if other is None or space_collection(sub) not in touched and space_collection(other) not in touched:
            continue
        host, back = sub.zonal.parentSurface, other.zonal.adjacentSurface
        wall = host.zonal.adjacentSurface if host is not None else None
        if back == sub and wall is not None and other.zonal.parentSurface == wall:
            continue
        clear_adjacency(sub)
        if back == sub:
            clear_adjacency(other)


def _overlap(a, b, tol: float) -> float:
    """Area shared by two sub surfaces in one plane (either may be concave)."""
    parts = (project_polygon(a, b, tol), project_polygon(b, a, tol))
    return max(polygon_area(p) if p else 0.0 for p in parts)


def _onto(poly, face, tol: float = 0.0):
    """A polygon moved along the normal of `face` onto its plane, unchanged if it lies within `tol` of it."""
    n = Vector(polygon_normal_unit(face))
    away = [n.dot(Vector(p) - Vector(face[0])) for p in poly]
    if max(map(abs, away)) <= tol:
        return poly
    return [tuple(Vector(p) - n * d) for p, d in zip(poly, away)]


def _pair_openings(context, touched, tol: float) -> tuple:
    """Pair windows and doors on matched surfaces of the spaces in `touched`; returns ``(new objects, pairs)``.

    Run after matching. An opening on an interior surface needs a partner: without it EnergyPlus rejects the model.
    An opening already there is linked, else one is made; where a different one covers part of the place, none is.
    """
    names, made, pairs = {o.name for o in bpy.data.objects}, [], 0
    spaces, divided, openings = _spaces(context, False), set(), {}
    todo = [
        o
        for o in context.scene.objects
        if o.type == "MESH" and len(o.data.polygons) == 1 and o.zonal.parentSurface is not None and not is_loose(o)
    ]
    _drop_stale_pairs(todo, touched)
    for o in todo:
        openings.setdefault(space_collection(o), []).append(o)
    while todo:
        sub = todo.pop()
        host = sub.zonal.parentSurface
        wall = host.zonal.adjacentSurface if host is not None else None
        if wall is None or sub.zonal.adjacentSurface is not None:
            continue
        space, behind = space_collection(host), space_collection(wall)
        if not {space, behind} & touched:
            continue
        poly = _world_polygon(sub, sub.data.polygons[0])
        face = _world_polygon(wall, wall.data.polygons[0])
        flat = max(tol, 2.4e-7 * max(abs(c) for p in poly for c in p))  # as in `_rehost`
        across = _onto(poly, face, flat)  # the two sides of a wall may lie apart, see `_match_across`
        shape = _inside(across, face, tol)  # wound like the wall behind
        if shape is None:
            own = _world_polygon(host, host.data.polygons[0])
            if sub in divided or project_polygon(poly, own, flat) is None:
                continue
            # matching has split the wall there: divide the opening too
            before = set(names)
            walls = [(space, o, _world_polygon(o, o.data.polygons[0])) for o in spaces.get(space, [])]
            _rehost(sub, poly, _host_index(walls), names, 10 * tol, tol)
            new = [bpy.data.objects[n] for n in names - before]
            divided.update((sub, *new))
            openings.setdefault(space, []).extend(new)
            todo += [sub, *new]
            continue
        area, other, taken = polygon_area(poly), None, False
        for o in openings.get(behind, []):
            there = _world_polygon(o, o.data.polygons[0])
            shared = _overlap(across, there, 10 * flat)
            if o.zonal.adjacentSurface is None and shared > 0.9 * max(area, polygon_area(there)):
                other = o
                break
            taken |= shared > 0.01 * area
        if other is None:
            if taken:
                continue
            other = _clone_surface(sub, shape, names)
            for c in list(other.users_collection):
                c.objects.unlink(other)
            bpy.data.collections[behind].objects.link(other)
            openings.setdefault(behind, []).append(other)
            made.append(other)
        else:  # a little different: both get the same outline
            _set_world_polygon(other, shape)
        if across is poly:
            _trim(sub, poly, shape[::-1])
        else:
            _trim(sub, poly, _onto(shape[::-1], poly))
        other.zonal.parentSurface = wall
        for a, b in ((sub, other), (other, sub)):
            a.zonal.outsideBoundaryCondition = "Surface"
            a.zonal.adjacentSurface = b
            a.zonal.constructionName = ""  # as in matching: the interior default
        pairs += 1
    return made, pairs


_INSIDE = "zonal_inside"  # custom property during a rebuild, copied to the pieces that matching cuts off


def _match_across(context, former, interior: list, scale: float) -> int:
    """Match rooms left unchanged with their rebuilt neighbours, which have moved away from them a little.

    Each surface stays in its plane, as in the gbXML import. `former` = ``{(unchanged space, rebuilt space)}`` that
    were matched before: only these may be again. Their surfaces have the mark `_INSIDE`. Pieces of surfaces in
    `interior` that find no partner are added to it. Run after matching; returns the number of pairs.
    """
    if not former:
        return 0
    stay, moved = {a for a, _ in former}, {b for _, b in former}
    outside = {  # walls with a window to the outdoors
        o.zonal.parentSurface
        for o in context.scene.objects
        if o.type == "MESH" and o.zonal.parentSurface is not None and o.zonal.adjacentSurface is None
    }
    surfaces, new, inner = [], [], set(interior)
    for name, obs in _spaces(context, False).items():
        if name not in stay and name not in moved:
            continue
        for ob in obs:
            inside, condition = _INSIDE in ob or ob in inner, ob.zonal.outsideBoundaryCondition
            if (
                condition == "Surface"
                or not inside
                and (name in stay or condition not in {"DEFAULT", "Outdoors"} or ob in outside)
            ):
                continue
            poly = [tuple(c * scale for c in p) for p in _world_polygon(ob, ob.data.polygons[0])]
            surfaces.append({"space": name, "polygon": poly, "object": ob})
            new.append(name in stay)
    if not any(new):
        return 0
    pairs, left = pair_across(surfaces, new, 0.3, lambda a, b: (a, b) in former)
    names, used = {o.name for o in bpy.data.objects}, set()

    def piece(i, poly):
        """The surface itself for its first piece, a copy for the others."""
        ob, poly = surfaces[i]["object"], [tuple(float(c) / scale for c in p) for p in poly]
        if i in used:
            return _clone_surface(ob, poly, names)
        used.add(i)
        _set_world_polygon(ob, poly)
        return ob

    linked = [(piece(i, a), piece(k, b)) for i, a, k, b in pairs]
    for i in list(used):
        for q in left[i]:
            if is_worth_a_piece(q):
                rest = piece(i, q)
                if surfaces[i]["object"] in inner:
                    interior.append(rest)
    for pair in linked:  # after the copies, which take over the boundary condition
        for a, b in (pair, pair[::-1]):
            a.zonal.outsideBoundaryCondition = "Surface"
            a.zonal.adjacentSurface = b
            a.zonal.sunExposure = a.zonal.windExposure = "DEFAULT"
            a.zonal.constructionName = ""  # as in matching: the interior default
    return len(linked)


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


@dataclass
class _Rebuilt:
    """The rooms made by `_OutlineTool.rebuilt` and what they were made from (metres)."""

    rooms: list
    skipped: dict  # name -> why not rebuilt
    shells: dict  # name -> face polygons
    kept: dict  # name -> stored gbXML shell
    everything: dict  # name -> surface objects, of all spaces if empty areas are filled
    filling: Filling | None


class _OutlineTool(_RoomTool):
    """Properties and first step of the commands that make rooms from outlines."""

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

    def rebuilt(self, context, spaces, scale: float, fill: bool) -> _Rebuilt:
        """Aligned rooms from the shells or surfaces of the spaces; the scene stays as it is."""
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
        if fill:
            everything = _spaces(context, False)
            others = {
                name: [[tuple(c * scale for c in p) for p in _world_polygon(o, o.data.polygons[0])] for o in obs]
                for name, obs in everything.items()
                if name not in shells
            }
            taken = {c.name for c in bpy.data.collections}
            filling = Filling(
                windows=_windows(context, scale), others=others, taken=taken, courtyard=self.courtyard * scale**2
            )
        gap = self.gap * scale
        # a larger gap than last time is there to join more walls
        aligned = {n for n in spaces if bpy.data.collections[n].get(REBUILT_KEY, 0.0) >= gap - 1e-6}
        rooms, skipped = rb.rebuild(
            shells,
            gap,
            self.hole_area * scale**2,
            self.segment * scale,
            areas=areas,
            volumes=volumes,
            walls=walls,
            filling=filling,
            aligned=frozenset(aligned),
        )
        return _Rebuilt(rooms, skipped, shells, kept, everything, filling)


class OBJECT_OT_zonal_rebuild_rooms(_OutlineTool, bpy.types.Operator):
    """Rebuild all rooms with shared walls."""

    bl_idname = "object.zonal_rebuild_rooms"
    bl_label = "Rebuild Rooms"
    bl_description = (
        "Replace the surfaces of spaces by new ones built from their floor outlines: walls, floors and ceilings "
        "closer than the gap distance are joined, then the surfaces are matched"
    )
    fill: BoolProperty(
        name="Fill Empty Areas",
        default=True,
        description=(
            "Create a space for every area enclosed by the rooms of a storey that belongs to no room. "
            "Narrow and small areas are added to a room beside them; courtyards stay open"
        ),
    )
    courtyard: FloatProperty(
        name="Smallest Courtyard",
        default=15.0,
        min=0.0,
        unit="AREA",
        description=(
            "Empty areas smaller than this are filled even if windows face them; larger ones with windows and no "
            "rooms above stay open"
        ),
    )

    def execute(self, context):
        """Rebuild, exchange the surfaces, match and report."""
        scale = context.scene.unit_settings.scale_length or 1.0  # metres per Blender unit
        spaces = self.picked_spaces(context)
        if not spaces and self.scope == "SELECTED":
            return {"FINISHED"}  # not cancelled: the redo panel then offers the entire model
        built = self.rebuilt(context, spaces, scale, self.fill)
        rooms, skipped, shells, kept = built.rooms, built.skipped, built.shells, built.kept
        everything, filling = built.everything, built.filling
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
        former = {(space_collection(o), space_collection(o.zonal.adjacentSurface)) for o in interior}
        for o in interior:
            clear_adjacency(o)
            o[_INSIDE] = True  # all pieces of these are interior; those of new surfaces can be exterior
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
            made, inner, openings = _replace(context, col, spaces[room.name], faces, reach, scale)
            interior += inner
            new += [ob for ob, _ in made]
            hosts += [(room.name, ob, poly) for ob, poly in made]
            subs += openings
            area = floor_area(room.faces) if room.parts else rb.area_of(room.loops)
            if room.area and abs(area - room.area) > 0.1 * room.area:
                lines.append(f"{room.name}: floor area {room.area:.1f} m² -> {area:.1f} m²")
            lines += [f"{room.name}: {area:.1f} m² left out, they are inside {other}" for other, area in room.dropped]
        lines += [f"{n}: not rebuilt, {why}" for n, why in sorted(skipped.items())]
        lines += filling.notes if filling else []
        # rooms left unchanged can take openings of their neighbours too
        hosts += [
            (name, o, _world_polygon(o, o.data.polygons[0])) for name in skipped if name in spaces for o in spaces[name]
        ]
        index, names = _host_index(hosts), {o.name for o in bpy.data.objects}
        lost, exterior = 0, []
        for sub, poly in subs:
            space, inside = space_collection(sub), sub.zonal.adjacentSurface is not None
            if not _rehost(sub, poly, index, names, opening_reach, tol):
                lost += 1
                if space and not inside:
                    exterior.append((sub, poly, space))

        context.view_layer.update()  # forget the removed objects
        for ob in context.view_layer.objects:
            ob.select_set(False)
        visible = set(context.view_layer.objects)
        for ob in new:
            if ob in visible:
                ob.select_set(True)
        context.view_layer.update()
        hosted = _hosted(context, tol)
        bpy.ops.object.zonal_match_surfaces(
            mode="MATCH", scope="ALL" if self.scope == "ALL" else "SELECTED", tolerance=max(tol, 1e-3)
        )
        context.view_layer.update()
        across = _match_across(context, former, interior, scale)
        for o in context.scene.objects:
            if _INSIDE in o:
                del o[_INSIDE]
                interior.append(o)
        interior = list(dict.fromkeys(interior))
        context.view_layer.update()
        _follow_split(context, hosted, opening_reach, tol)
        context.view_layer.update()
        trimmed = _trim_overlaps(context, scale, tol)
        lines += trimmed
        context.view_layer.update()
        for room in (*rooms, *added):
            bpy.data.collections[room.name][REBUILT_KEY] = self.gap * scale
        for room in rooms:  # the shell where the room is now, for the next time
            if stored := kept.get(room.name):
                store_shell(bpy.data.collections[room.name], stored["faces"], stored["area"], stored.get("volume", 0.0))
        alone = _unmatched_to_adiabatic(interior)
        near = _to_nearest_wall(context, exterior, scale)
        lines += near
        lost -= len(near)
        touched = {room.name for room in (*rooms, *added)} | (set(skipped) if self.scope == "ALL" else set())
        partners, paired = _pair_openings(context, touched, tol)
        visible.update(partners)
        context.view_layer.update()
        to_check = {*skipped, *(room.name for room in added)}
        for ob in visible & set(context.view_layer.objects):  # leave the rooms to check selected
            ob.select_set(space_collection(ob) in to_check)

        report_messages(self, lines)
        msg = f"Rebuilt {len(rooms)} of {len(shells)} rooms"
        if skipped:
            msg += f"; {len(skipped)} left unchanged (selected)"
        if added:
            msg += f"; {len(added)} new space(s) in empty areas (selected)"
        if across:
            msg += f"; {across} pair(s) matched across the gap to a room left unchanged"
        if alone:
            msg += f"; {alone} interior surface(s) without partner set to Adiabatic"
        if paired:
            msg += f"; {paired} interior window(s) or door(s) paired, {len(partners)} of them with a new partner"
        if near:
            msg += f"; {len(near)} window(s) or door(s) put on the nearest wall, see the warnings"
        if trimmed:
            msg += f"; {len(trimmed)} overlapping window(s) or door(s) trimmed, see the warnings"
        if lost:
            msg += f"; {lost} sub surface(s) moved to Loose Geometry"
        self.report({"WARNING" if skipped or added or near or trimmed or lost else "INFO"}, msg)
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


SHELL_MARK = "zonal_exterior_shell"  # object property: made by the command, so the next run may replace it


class OBJECT_OT_zonal_exterior_shell(_OutlineTool, bpy.types.Operator):
    """One mesh around all rooms."""

    bl_idname = "object.zonal_exterior_shell"
    bl_label = "Extract Exterior Shell"
    bl_description = (
        "Create one closed mesh around the building, without inner walls and slabs. Walls, floors and ceilings closer "
        "than the gap distance are joined as in Rebuild Rooms; the spaces stay as they are"
    )
    courtyard: FloatProperty(
        name="Smallest Courtyard",
        default=15.0,
        min=0.0,
        unit="AREA",
        description=(
            "Holes inside the building with less area than this are filled; courtyards, atriums and light wells "
            "of at least this area stay open"
        ),
    )

    def execute(self, context):
        """Rebuild the rooms in memory, unite them and add the mesh."""
        spaces = self.picked_spaces(context)
        if not spaces:
            return {"FINISHED"} if self.scope == "SELECTED" else {"CANCELLED"}
        scale = context.scene.unit_settings.scale_length or 1.0  # metres per Blender unit
        built = self.rebuilt(context, spaces, scale, True)
        leftover = {n: built.shells[n] for n in built.skipped}
        shell = extract(built.rooms, leftover, self.gap * scale, self.courtyard * scale**2)
        report_messages(self, shell.notes)
        if not shell.faces:
            self.report({"WARNING"}, "No closed room found")
            return {"CANCELLED"}

        col = bpy.data.collections.get(EXTERIOR_COLLECTION)
        if col is None:
            col = bpy.data.collections.new(EXTERIOR_COLLECTION)
        if col.name not in context.scene.collection.children:
            context.scene.collection.children.link(col)
        for old in [o for o in col.objects if SHELL_MARK in o]:
            me = old.data
            bpy.data.objects.remove(old)
            if not me.users:
                bpy.data.meshes.remove(me)
        points = np.asarray(shell.verts) / scale
        origin = points.min(axis=0)  # near the mesh: Blender stores 32 bit coordinates
        me = bpy.data.meshes.new("Exterior Shell")
        me.from_pydata((points - origin).tolist(), [], shell.faces)
        me.update()
        ob = bpy.data.objects.new("Exterior Shell", me)
        ob.location = origin.tolist()
        ob[SHELL_MARK] = True
        col.objects.link(ob)
        context.view_layer.update()
        for other in context.selected_objects:
            other.select_set(False)
        if ob.name in context.view_layer.objects:
            ob.select_set(True)
            context.view_layer.objects.active = ob
        self.report({"WARNING" if shell.notes else "INFO"}, f"Exterior shell with {len(shell.faces)} faces")
        return {"FINISHED"}


CLASSES = (
    OBJECT_OT_zonal_rebuild_rooms,
    OBJECT_OT_zonal_align_walls,
    OBJECT_OT_zonal_close_roof_gaps,
    OBJECT_OT_zonal_exterior_shell,
)
