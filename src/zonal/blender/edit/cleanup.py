"""Geometry cleanup commands (imports bpy): holes, coplanar faces, self-intersections and short segments.

Every command is a function on a bmesh in world coordinates, working on the faces tagged in the face layer
`_TARGET`. Edit mode runs it on the edit mesh; object mode on a temporary welded mesh of each space's surface objects,
which is then written back to the objects (`_clean_space`).
"""

from __future__ import annotations

import math

import bmesh
import bpy
from bpy.props import BoolProperty, FloatProperty

from ...core import schema
from ...core.geom import cleanup_core as cc
from ...core.geom.geometry import point_in_polygon, polygon_area, polygon_centroid, polygon_normal_unit, weld
from ...core.geom.mesh2d_core import inside_xy, polygon_area_xy
from ...core.geom.tools_geometry import _seg_dist
from ..data.surface_data import clear_adjacency, value
from ..icons import ik
from . import rebuild
from .mesh_tools import _boundary_loops
from .surface_ops import (
    _clone_surface,
    _set_world_polygon,
    _surface_type,
    _world_polygon,
    is_loose,
    loose_collection,
    space_collection,
)

_TARGET = "zonal_clean"  # face layer: 1 = face to clean
_SOURCE = "zonal_source_face"  # face layer: index of the surface object the face comes from


# --- bmesh helpers ---------------------------------------------------------------------------------


def _targets(bm) -> list:
    """The faces to clean."""
    layer = bm.faces.layers.int[_TARGET]
    return [f for f in bm.faces if f[layer]]


def _components(faces) -> list:
    """Edge-connected groups of `faces`."""
    left = set(faces)
    groups = []
    for f in faces:
        if f not in left:
            continue
        left.discard(f)
        group, stack = [], [f]
        while stack:
            g = stack.pop()
            group.append(g)
            for e in g.edges:
                for h in e.link_faces:
                    if h in left:
                        left.discard(h)
                        stack.append(h)
        groups.append(group)
    return groups


def _is_flat(f, tol) -> bool:
    """Horizontal face (by its height range: the normal of a self-intersecting face may vanish)."""
    z = [v.co.z for v in f.verts]
    return max(z) - min(z) <= tol


def _delete_loose(bm, verts):
    """Remove the edges and vertices among `verts` that no face uses anymore."""
    verts = [v for v in verts if v.is_valid]
    edges = {e for v in verts for e in v.link_edges if not e.link_faces}
    bmesh.ops.delete(bm, geom=list(edges), context="EDGES")
    loose = [v for v in verts if v.is_valid and not v.link_edges]
    bmesh.ops.delete(bm, geom=loose, context="VERTS")


# --- remove holes ----------------------------------------------------------------------------------


def _within(p, poly, tol) -> bool:
    """Whether the point is inside the XY polygon or on its border."""
    return inside_xy(p, poly) or any(_seg_dist(p, a, b) <= tol for a, b in zip(poly, poly[1:] + poly[:1]))


def _cut_keyholes(bm, max_area, tol) -> list:
    """Replace faces whose outline runs into a small hole and back by their outer loop: the hole polygons."""
    holes = []
    for f in _targets(bm):
        verts = list(f.verts)
        if not _is_flat(f, tol):
            continue
        pts = [(v.co.x, v.co.y) for v in verts]
        loops = cc.keyhole_loops(pts, tol)
        inner = [[pts[i] for i in lp] for lp in loops[1:]]
        if not inner or any(abs(polygon_area_xy(h)) >= max_area for h in inner):
            continue
        outer = [verts[i] for i in loops[0]]
        if bm.faces.get(outer) is None:
            new = bm.faces.new(outer, f)
            new.normal_update()
            if new.normal.z * f.normal.z < 0:
                new.normal_flip()
            bm.faces.remove(f)
            _delete_loose(bm, verts)
            holes += inner
    return holes


def remove_holes(bm, tol, area_threshold, holes=()) -> int:
    """Fill the holes of horizontal faces below the threshold and remove the column / duct walls in them.

    `holes` are XY polygons already cut out of the outlines. Returns the number of holes removed.
    """
    holes = [*holes, *_cut_keyholes(bm, area_threshold, tol)]
    loops = []  # XY polygons of the inner loops
    for group in _components([f for f in _targets(bm) if _is_flat(f, tol)]):
        rings = [[(v.co.x, v.co.y) for v in loop] for loop in _boundary_loops(group)]
        rings.sort(key=lambda p: -abs(polygon_area_xy(p)))
        loops += [r for r in rings[1:] if abs(polygon_area_xy(r)) < area_threshold]
    for loop in loops:  # floor and ceiling report the same column
        centre = (sum(p[0] for p in loop) / len(loop), sum(p[1] for p in loop) / len(loop))
        if not any(inside_xy(centre, h) for h in holes):
            holes.append(loop)

    for hole in holes:
        layer = bm.faces.layers.int[_TARGET]
        inner = []
        for f in _targets(bm):
            c = f.calc_center_median()
            if all(_within((v.co.x, v.co.y), hole, tol) for v in f.verts) and (
                inside_xy((c.x, c.y), hole) if _is_flat(f, tol) else _within((c.x, c.y), hole, tol)
            ):
                inner.append(f)
        verts = list({v for f in inner for v in f.verts})
        bmesh.ops.delete(bm, geom=inner, context="FACES_ONLY")
        _delete_loose(bm, verts)
        # fill what is left of the hole on every level and merge the filler with the faces around it
        flat = [f for f in _targets(bm) if _is_flat(f, tol)]
        for group in _components(flat):
            rings = _boundary_loops(group)
            rings.sort(key=lambda lp: -abs(polygon_area_xy([v.co for v in lp])))
            for ring in rings[1:]:
                if not all(_within((v.co.x, v.co.y), hole, tol) for v in ring) or bm.faces.get(ring) is not None:
                    continue
                edges = [bm.edges.get((a, b)) for a, b in zip(ring, ring[1:] + ring[:1])]
                around = list({f for e in edges if e is not None for f in e.link_faces if f in group})
                fill = bm.faces.new(ring, around[0])
                fill[layer] = 1
                fill.normal_update()
                if fill.normal.z * around[0].normal.z < 0:
                    fill.normal_flip()
                bmesh.ops.dissolve_faces(bm, faces=[fill, *around], use_verts=False)
    bm.normal_update()
    return len(holes)


# --- join coplanar faces ---------------------------------------------------------------------------


def join_coplanar(bm, tol, angle) -> int:
    """Limited Dissolve of the target faces (not over seams): the number of faces and vertices removed."""
    faces = _targets(bm)
    before = len(bm.faces) + len(bm.verts)
    bm.normal_update()
    bmesh.ops.dissolve_limit(
        bm,
        angle_limit=angle,
        use_dissolve_boundaries=False,
        verts=list({v for f in faces for v in f.verts}),
        edges=list({e for f in faces for e in f.edges}),
        delimit={"SEAM"},
    )
    bm.normal_update()
    return before - len(bm.faces) - len(bm.verts)


# --- outline changes -------------------------------------------------------------------------------


def _outlines(group, tol) -> list:
    """Vertex loops of the room polygon(s) of a connected group of faces.

    A flat group is a floor plan: every face is a room. Otherwise it is a room: the outline of its lowest
    horizontal faces.
    """
    flat = [f for f in group if _is_flat(f, tol)]
    heights = [v.co.z for f in group for v in f.verts]
    if max(heights) - min(heights) <= tol:
        return [list(f.verts) for f in flat]
    if not flat:
        return _base_loops(group, min(heights), tol)
    low = min(f.verts[0].co.z for f in flat)
    return _boundary_loops([f for f in flat if f.verts[0].co.z - low <= tol])


def _base_loops(walls, low, tol) -> list:
    """Closed vertex loops of the bottom edges of walls without a floor."""
    neighbours: dict = {}
    for e in {e for f in walls for e in f.edges}:
        if all(v.co.z - low <= tol for v in e.verts):
            a, b = e.verts
            neighbours.setdefault(a, []).append(b)
            neighbours.setdefault(b, []).append(a)
    loops, seen = [], set()
    for start in neighbours:
        loop, prev, v = [], None, start
        while v not in seen and len(neighbours[v]) == 2:
            seen.add(v)
            loop.append(v)
            prev, v = v, next(u for u in neighbours[v] if u is not prev)
        if v is start and len(loop) >= 3:
            loops.append(loop)
    return loops


def _apply_moves(bm, group, moves, tol):
    """Move every vertex of `group` standing on an old XY position to the new one and clean up what collapses.

    `moves` is a list of ``(old (x, y), new (x, y))``. Heights are kept, but vertices of sloped faces stay on them.
    """
    verts = list({v for f in group for v in f.verts})
    bm.normal_update()
    planes = {}  # vertex -> (point, normal) of a sloped face
    for f in group:
        if 0.1 < abs(f.normal.z) < 0.999:
            for v in f.verts:
                planes.setdefault(v, (f.verts[0].co.copy(), f.normal.copy()))
    new = {}
    for v in verts:
        hit = next((q for p, q in moves if math.hypot(v.co.x - p[0], v.co.y - p[1]) <= tol), None)
        if hit is not None:
            new[v] = hit
    for v, (x, y) in new.items():
        z = v.co.z
        if v in planes:
            p, n = planes[v]
            z = p.z - (n.x * (x - p.x) + n.y * (y - p.y)) / n.z
        v.co = (x, y, z)
    edges = list({e for f in group for e in f.edges})
    bmesh.ops.remove_doubles(bm, verts=[v for v in verts if v.is_valid], dist=tol)
    verts = [v for v in verts if v.is_valid]
    bmesh.ops.dissolve_degenerate(bm, dist=tol, edges=[e for e in edges if e.is_valid])
    flat = [f for f in {f for v in verts if v.is_valid for f in v.link_faces} if f.calc_area() <= tol * tol]
    bmesh.ops.delete(bm, geom=flat, context="FACES_ONLY")
    _delete_loose(bm, verts)
    bm.normal_update()


def _change_outlines(bm, tol, change) -> int:
    """Apply `change(loop) -> (new loop, count)` to every room polygon: the total count."""
    total = 0
    for group in _components(_targets(bm)):
        moves, count = [], 0
        for loop in _outlines(group, tol):
            old = [(v.co.x, v.co.y) for v in loop]
            new, n = change(old)
            if n and cc.changed(old, new, tol):
                count += n
                moves += [(p, q) for p, q in zip(old, new) if math.dist(p, q) > tol]
        if moves:
            _apply_moves(bm, group, moves, tol)
        total += count
    return total


def remove_self_intersections(bm, tol) -> int:
    """Keep the largest part of every self-intersecting room polygon: the number of polygons fixed."""

    def change(loop):
        """One outline."""
        new = cc.largest_part(loop, tol)
        return new, int(cc.changed(loop, new, tol))

    return _change_outlines(bm, tol, change)


def remove_short_segments(bm, tol, distance, keep_coplanar, angle) -> int:
    """Remove the short segments of every room polygon: the number of segments removed."""
    n = _change_outlines(bm, tol, lambda loop: cc.remove_short(loop, distance, tol))
    if n and not keep_coplanar:
        join_coplanar(bm, tol, angle)
    return n


# --- object mode: the surfaces of a space ----------------------------------------------------------


def _property_key(ob) -> tuple:
    """Surfaces with different keys are never joined."""
    return _surface_type(ob, ob.data.polygons[0]), value(ob, "outsideBoundaryCondition"), value(ob, "constructionName")


def _outline_loops(poly, tol) -> list:
    """Loops of point indices of a face outline in any plane: more than one = it touches itself (a slit to a hole)."""
    normal = polygon_normal_unit(poly)
    axis = max(range(3), key=lambda k: abs(normal[k]))
    return cc.keyhole_loops([[c for k, c in enumerate(p) if k != axis] for p in poly], tol)


def _build(items, tol, max_hole):
    """A welded bmesh of ``[(object, world polygon)]``: ``(bm, holes cut from keyholed outlines, used items)``.

    Surfaces with a self-touching outline cannot be a mesh face: with `max_hole` their small holes are cut,
    otherwise they are left out (and stay as they are).
    """
    used, outlines, holes = [], [], []
    for ob, poly in items:
        loops = _outline_loops(poly, tol)
        if len(loops) > 1:
            if max(p[2] for p in poly) - min(p[2] for p in poly) > tol:
                continue  # a wall with a cut opening
            inner = [[poly[i][:2] for i in lp] for lp in loops[1:]]
            if not max_hole or any(abs(polygon_area_xy(h)) >= max_hole for h in inner):
                continue
            holes += inner
            poly_in = [poly[i] for i in loops[0]]
            if polygon_normal_unit(poly_in)[2] * polygon_normal_unit(poly)[2] < 0:
                poly_in.reverse()
        else:
            poly_in = poly
        used.append((ob, poly))
        outlines.append(poly_in)
    bm = bmesh.new()
    target, source = bm.faces.layers.int.new(_TARGET), bm.faces.layers.int.new(_SOURCE)
    points, remap = weld([p for o in outlines for p in o], tol)
    verts = [bm.verts.new(p) for p in points]
    k = 0
    for i, outline in enumerate(outlines):
        ids = list(dict.fromkeys(remap[k : k + len(outline)]))
        k += len(outline)
        if len(ids) < 3 or bm.faces.get([verts[j] for j in ids]) is not None:
            continue
        f = bm.faces.new([verts[j] for j in ids])
        f[target], f[source] = 1, i
    bm.normal_update()
    return bm, holes, used


def _mark_seams(bm, items):
    """Seams between surfaces that must not be joined."""
    source = bm.faces.layers.int[_SOURCE]
    keys = [_property_key(ob) for ob, _ in items]
    for e in bm.edges:
        e.seam = len({keys[f[source]] for f in e.link_faces}) > 1


def _fill_openings(bm, openings, tol) -> list:
    """Close the holes between the target faces that a sub surface fills exactly: the vertex loops of the new faces.

    Without them a wall made of pieces around its window cannot become one face.
    """
    target, source = bm.faces.layers.int[_TARGET], bm.faces.layers.int[_SOURCE]
    verts = list(bm.verts)
    rings = []
    for poly in openings:
        ring = [next((v for v in verts if math.dist(v.co, p) <= 2 * tol), None) for p in poly]
        if None in ring or len(set(ring)) != len(ring) or bm.faces.get(ring) is not None:
            continue
        edges = [bm.edges.get((a, b)) for a, b in zip(ring, ring[1:] + ring[:1])]
        if any(e is None or len(e.link_faces) != 1 for e in edges):
            continue
        normal = polygon_normal_unit(poly)
        around = [e.link_faces[0] for e in edges]
        if any(abs(sum(a * b for a, b in zip(normal, f.normal))) < 0.999 for f in around):
            continue
        loop = next(lp for lp in edges[0].link_loops)
        if loop.vert is ring[0]:  # the new face runs against its neighbours
            ring.reverse()
        fill = bm.faces.new(ring)
        fill[target], fill[source] = 1, around[0][source]
        fill.normal_update()
        rings.append(ring)
    return rings


def _remove_fillers(bm, rings) -> int:
    """Delete the faces of `_fill_openings` that were not joined with the faces around them: their number."""
    left = [f for ring in rings if all(v.is_valid for v in ring) and (f := bm.faces.get(ring)) is not None]
    bmesh.ops.delete(bm, geom=left, context="FACES_ONLY")
    return len(left)


def _same_polygon(a, b, tol) -> bool:
    """Same vertices (in any order of the start)."""
    return len(a) == len(b) and all(any(math.dist(p, q) <= 2 * tol for q in b) for p in a)


def _origin(poly, fallback, items, tol) -> int:
    """The surface a result face comes from: the largest original lying inside it, else `fallback`."""
    normal = polygon_normal_unit(poly)
    best, area = fallback, 0.0
    for i, (_ob, old) in enumerate(items):
        c = polygon_centroid(old)
        if (
            abs(sum(a * b for a, b in zip(normal, polygon_normal_unit(old)))) > 0.999
            and abs(sum(n * (a - b) for n, a, b in zip(normal, c, poly[0]))) <= 2 * tol
            and point_in_polygon(c, poly, normal, tol)
            and polygon_area(old) > area
        ):
            best, area = i, polygon_area(old)
    return best


def _drop_adjacency(ob):
    """Unmatch a changed surface and its partner."""
    if ob.zonal.outsideBoundaryCondition != "Surface":
        return False
    other = ob.zonal.adjacentSurface
    for o in (ob, other):
        if o is not None:
            clear_adjacency(o)
    return True


def _contains(base, points, tol, off) -> bool:
    """Whether the points lie in the polygon, at most `off` away from its plane."""
    normal = polygon_normal_unit(base)
    for p in points:
        d = sum(n * (a - b) for n, a, b in zip(normal, p, base[0]))
        if abs(d) > off or not point_in_polygon([a - d * n for a, n in zip(p, normal)], base, normal, tol):
            return False
    return True


def _rehost(subs, surfaces, old, tol, angle) -> int:
    """Give the sub surfaces a parent that still contains them; the others become loose geometry (returned count).

    A sub surface that did not lie exactly on its parent before (`old`: parent name -> polygon) goes to the surface
    its parent was joined into. `angle` is the largest bend between joined surfaces.
    """
    lost = 0
    for sub, parent in subs:
        poly = _world_polygon(sub, sub.data.polygons[0])
        host = next((ob for ob, base in surfaces if _contains(base, poly, 10 * tol, 10 * tol)), None)
        if host is None:
            for ob, base in surfaces:
                off = max(10 * tol, math.sin(angle) * max(math.dist(base[0], p) for p in base))
                if _contains(base, old[parent], 10 * tol, off):
                    host = ob
                    break
        if host is not None:
            sub.zonal.parentSurface = host
            continue
        _drop_adjacency(sub)
        sub.zonal.parentSurface = None
        target = loose_collection(create=True)
        for c in list(sub.users_collection):
            c.objects.unlink(sub)
        target.objects.link(sub)
        lost += 1
    return lost


def _remove_surface(ob):
    """Delete a surface object; objects parented to it keep their place."""
    children = [(c, c.matrix_world.copy()) for c in ob.children]
    me = ob.data
    for c, mw in children:
        c.parent = None
        c.matrix_world = mw
    bpy.data.objects.remove(ob, do_unlink=True)
    if not me.users:
        bpy.data.meshes.remove(me)


def _write_back(scene, bm, items, tol, angle=0.0) -> dict:
    """Store the faces of the cleaned mesh in the surface objects: counts of what happened."""
    source = bm.faces.layers.int[_SOURCE]
    polys = [[tuple(v.co) for v in f.verts] for f in bm.faces]
    origins = [_origin(p, f[source], items, tol) for p, f in zip(polys, bm.faces)]
    old = {ob.name: poly for ob, poly in items}
    subs = [(o, p.name) for o in scene.objects if o.type == "MESH" and (p := o.zonal.parentSurface) and p.name in old]
    names = {o.name for o in bpy.data.objects}
    stats = {"changed": 0, "removed": 0, "unmatched": 0, "lost": 0}
    surfaces, used, touched = [], set(), set()
    # an original that is still there keeps its object; the others are matched biggest first
    order = sorted(range(len(polys)), key=lambda k: -polygon_area(polys[k]))
    kept = {k for k in order if _same_polygon(polys[k], items[origins[k]][1], tol)}
    for k in kept:
        used.add(origins[k])
        surfaces.append((items[origins[k]][0], polys[k]))
    unchanged = {ob.name for ob, _ in surfaces}
    for k in order:
        if k in kept:
            continue
        i = origins[k]
        ob = items[i][0]
        if i in used:
            ob = _clone_surface(ob, polys[k], names)
            clear_adjacency(ob)
        else:
            used.add(i)
            stats["unmatched"] += _drop_adjacency(ob)
            _set_world_polygon(ob, polys[k])
        stats["changed"] += 1
        touched.add(ob.name)
        surfaces.append((ob, polys[k]))
    gone = [ob for i, (ob, _) in enumerate(items) if i not in used]
    for ob in gone:
        stats["unmatched"] += _drop_adjacency(ob)
    if stats["changed"] or gone:
        stats["lost"] = _rehost([s for s in subs if s[1] not in unchanged], surfaces, old, tol, angle)
    for ob in gone:
        _remove_surface(ob)
        stats["removed"] += 1
    return stats


# --- operators -------------------------------------------------------------------------------------


def _single_surface(ob) -> bool:
    """A single-face object that stands for one base surface."""
    return (
        ob.type == "MESH"
        and not is_loose(ob)
        and len(ob.data.polygons) == 1
        and _surface_type(ob, ob.data.polygons[0]) in schema.BASE_SURFACE_TYPES
    )


class _CleanOp:
    """Mixin: runs `clean(bm, holes)` on the edit meshes, or on the spaces / meshes of the selected objects."""

    bl_options = {"REGISTER", "UNDO"}

    tolerance: FloatProperty(name="Tolerance", default=1e-3, min=1e-6, unit="LENGTH")

    max_hole = 0.0  # holes of keyholed outlines below this area may be cut
    angle = 0.0  # largest bend between joined surfaces
    fill_openings = False  # treat holes filled by a sub surface as part of the surface around them

    @classmethod
    def poll(cls, context):
        """Mesh edit mode, or object mode with selected meshes."""
        if context.mode == "EDIT_MESH":
            return True
        return context.mode == "OBJECT" and any(o.type == "MESH" for o in context.selected_objects)

    def clean(self, bm, holes) -> int:
        """Run the command on a bmesh: the number of things cleaned."""
        raise NotImplementedError

    def _clean_in_world(self, bm, mw) -> int:
        """Run on a mesh in object coordinates."""
        bm.transform(mw)
        bm.normal_update()
        n = self.clean(bm, [])
        bm.transform(mw.inverted())
        bm.normal_update()
        return n

    def _clean_mesh(self, bm, mw, selected_only) -> int:
        """Run on one object's mesh: the selected faces, or all of them."""
        layer = bm.faces.layers.int.new(_TARGET)
        picked = [f for f in bm.faces if f.select] if selected_only else []
        for f in picked or bm.faces:
            f[layer] = 1
        n = self._clean_in_world(bm, mw)
        bm.faces.layers.int.remove(bm.faces.layers.int[_TARGET])
        return n

    def _clean_space(self, context, items, stats) -> int:
        """Run on the welded surfaces of one space and write the result back."""
        bm, holes, used = _build(items, self.tolerance, self.max_hole)
        try:
            _mark_seams(bm, used)
            rings = []
            if self.fill_openings:
                names = {ob.name for ob, _ in used}
                openings = [
                    _world_polygon(o, o.data.polygons[0])
                    for o in context.scene.objects
                    if o.type == "MESH"
                    and len(o.data.polygons) == 1
                    and (p := o.zonal.parentSurface) is not None
                    and p.name in names
                ]
                rings = _fill_openings(bm, openings, self.tolerance)
            n = self.clean(bm, holes)
            n -= len(rings) - _remove_fillers(bm, rings)
            if n:
                for k, v in _write_back(context.scene, bm, used, self.tolerance, self.angle).items():
                    stats[k] = stats.get(k, 0) + v
        finally:
            bm.free()
        return n

    def execute(self, context):
        """Clean and report."""
        stats: dict = {}
        total = skipped = 0
        if context.mode == "EDIT_MESH":
            for ob in context.objects_in_mode_unique_data:
                if ob.type == "MESH":
                    total += self._clean_mesh(bmesh.from_edit_mesh(ob.data), ob.matrix_world, True)
                    bmesh.update_edit_mesh(ob.data)
        else:
            spaces, meshes = set(), []
            for ob in context.selected_objects:
                if ob.type != "MESH" or is_loose(ob):
                    continue
                host = ob.zonal.parentSurface or ob
                if _single_surface(host) and space_collection(host):
                    spaces.add(space_collection(host))
                elif len(ob.data.polygons) > 1 and value(ob, "surfaceType"):
                    skipped += 1
                else:
                    meshes.append(ob)
            for space in sorted(spaces):
                items = [
                    (o, _world_polygon(o, o.data.polygons[0]))
                    for o in context.scene.objects
                    if _single_surface(o) and o.zonal.parentSurface is None and space_collection(o) == space
                ]
                total += self._clean_space(context, items, stats)
            for ob in meshes:
                bm = bmesh.new()
                bm.from_mesh(ob.data)
                n = self._clean_mesh(bm, ob.matrix_world, False)
                if n:
                    bm.to_mesh(ob.data)
                    ob.data.update()
                bm.free()
                total += n
        self._report(total, stats, skipped)
        return {"FINISHED"}

    def _report(self, total, stats, skipped):
        """One message, a warning when something needs attention."""
        msg = self.done.format(total)
        if stats.get("unmatched"):
            msg += f"; {stats['unmatched']} surface(s) unmatched, run Match again"
        if stats.get("lost"):
            msg += f"; {stats['lost']} sub surface(s) moved to Loose Geometry"
        if skipped:
            msg += f"; {skipped} multi-face surface(s) skipped (use Separate Faces)"
        self.report({"WARNING" if stats.get("lost") or skipped or not total else "INFO"}, msg)


_ANGLE = {"default": math.radians(1.0), "min": 0.0, "max": math.radians(45.0), "subtype": "ANGLE"}


class OBJECT_OT_zonal_remove_holes(_CleanOp, bpy.types.Operator):
    """Fill small holes in rooms."""

    bl_idname = "object.zonal_remove_holes"
    bl_label = "Remove Holes"
    bl_description = (
        "Remove holes inside rooms that are smaller than the area threshold, such as columns and ducts, "
        "together with their walls"
    )
    done = "{} hole(s) removed"

    area_threshold: FloatProperty(
        name="Area Threshold",
        default=1.0,
        min=0.0,
        unit="AREA",
        description="The maximum area for a hole below which it will be removed",
    )

    @property
    def max_hole(self):
        """Cut keyholed holes below the threshold."""
        return self.area_threshold

    def clean(self, bm, holes):
        """Remove the holes."""
        return remove_holes(bm, self.tolerance, self.area_threshold, holes)


class OBJECT_OT_zonal_join_coplanar(_CleanOp, bpy.types.Operator):
    """Merge coplanar faces."""

    bl_idname = "object.zonal_join_coplanar"
    bl_label = "Join Coplanar Faces"
    bl_description = (
        "Join coplanar walls, floors and roofs of rooms and remove collinear vertices. Surfaces with a different "
        "type, boundary condition or construction stay apart"
    )
    done = "{} face(s) and vertex(es) removed"
    fill_openings = True

    angle: FloatProperty(name="Angle Tolerance", **_ANGLE)

    def clean(self, bm, holes):
        """Limited dissolve."""
        return join_coplanar(bm, self.tolerance, self.angle)


class OBJECT_OT_zonal_remove_self_intersections(_CleanOp, bpy.types.Operator):
    """Keep the largest part of self-intersecting rooms."""

    bl_idname = "object.zonal_remove_self_intersections"
    bl_label = "Remove Self-Intersections"
    bl_description = (
        "Split self-intersecting room outlines at the intersections and keep only the part with the largest area"
    )
    done = "{} outline(s) fixed"

    def clean(self, bm, holes):
        """Cut the outlines."""
        return remove_self_intersections(bm, self.tolerance)


class OBJECT_OT_zonal_remove_short_segments(_CleanOp, bpy.types.Operator):
    """Remove short wall segments."""

    bl_idname = "object.zonal_remove_short_segments"
    bl_label = "Remove Short Segments"
    bl_description = (
        "Remove segments of room outlines that are shorter than the segment distance. U-shaped notches are "
        "projected onto the walls beside them"
    )
    done = "{} segment(s) removed"

    distance: FloatProperty(
        name="Segment Distance",
        default=0.2,
        min=0.0,
        unit="LENGTH",
        description="The maximum length of a segment below which it will be removed",
    )
    keep_coplanar: BoolProperty(
        name="Keep Coplanar Walls",
        default=False,
        description="Keep the coplanar walls in the result instead of joining them",
    )

    def clean(self, bm, holes):
        """Change the outlines."""
        return remove_short_segments(bm, self.tolerance, self.distance, self.keep_coplanar, _ANGLE["default"])


OPERATORS = (
    (OBJECT_OT_zonal_remove_holes, "cleanup_holes", "SELECT_SUBTRACT"),
    (OBJECT_OT_zonal_join_coplanar, "cleanup_join", "MOD_DECIM"),
    (OBJECT_OT_zonal_remove_self_intersections, "cleanup_intersections", "SELECT_DIFFERENCE"),
    (OBJECT_OT_zonal_remove_short_segments, "cleanup_segments", "IPO_LINEAR"),
)


def _draw_buttons(layout):
    """The commands on single problems."""
    col = layout.column(align=True)
    for op, icon, fallback in OPERATORS:
        col.operator(op.bl_idname, **ik(icon, fallback))


class _CleanupPanel:
    """Location in the Zonal tab."""

    bl_space_type, bl_region_type, bl_category = "VIEW_3D", "UI", "Zonal"
    bl_label = "Cleanup"

    def draw(self, context):
        """Draw the buttons."""
        if context.mode == "OBJECT":
            self.layout.operator(rebuild.OBJECT_OT_zonal_rebuild_rooms.bl_idname, **ik("cleanup_rebuild", "HOME"))
            self.layout.operator(rebuild.OBJECT_OT_zonal_align_walls.bl_idname, **ik("cleanup_align", "SNAP_EDGE"))
            self.layout.operator(rebuild.OBJECT_OT_zonal_close_roof_gaps.bl_idname, **ik("cleanup_roofs", "HOME"))
            self.layout.operator(rebuild.OBJECT_OT_zonal_exterior_shell.bl_idname, **ik("cleanup_shell", "MESH_CUBE"))
        _draw_buttons(self.layout)


class VIEW3D_PT_zonal_modeling_cleanup(_CleanupPanel, bpy.types.Panel):
    """Cleanup commands for spaces."""

    bl_idname = "VIEW3D_PT_zonal_modeling_cleanup"
    bl_parent_id = "VIEW3D_PT_zonal_modeling"

    @classmethod
    def poll(cls, context):
        """Object mode (edit mode has its own panel)."""
        return context.mode == "OBJECT"


class VIEW3D_PT_zonal_mesh_cleanup(_CleanupPanel, bpy.types.Panel):
    """Cleanup commands for the edit mesh."""

    bl_idname = "VIEW3D_PT_zonal_mesh_cleanup"
    bl_parent_id = "VIEW3D_PT_zonal_mesh_tools"

    @classmethod
    def poll(cls, context):
        """Mesh edit mode."""
        return context.mode == "EDIT_MESH"


CLASSES = (
    *rebuild.CLASSES,
    *(op for op, _, _ in OPERATORS),
    VIEW3D_PT_zonal_modeling_cleanup,
    VIEW3D_PT_zonal_mesh_cleanup,
)


def register():
    """Register the operators and panels (after their parent panels)."""
    for c in CLASSES:
        bpy.utils.register_class(c)


def unregister():
    """Unregister them again."""
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
