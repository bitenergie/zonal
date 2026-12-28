"""Mesh Tools panel (mesh edit mode only): 2D line-work tools and 3D tools (imports bpy).

All operators work on the selected edges / faces of every object in edit mode. The 2D maths happens in world
coordinates (XY plane, `core/geom/mesh2d_core.py`) and is written back to the local mesh coordinates.
"""

from __future__ import annotations

import math

import bmesh
import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty
from mathutils import Vector

from ...core.geom import mesh2d_core as m2
from ...core.geom.skeleton_core import RoofError, roof_faces
from ..icons import ik
from ..tabs import ZonalTab


def _objects(context):
    """Mesh objects in edit mode."""
    return [o for o in context.objects_in_mode_unique_data if o.type == "MESH"]


def _tuple(v) -> tuple:
    """A mathutils vector as a plain tuple."""
    return (v[0], v[1], v[2])


def _selected_edges(bm):
    """The selected edges of a bmesh."""
    return [e for e in bm.edges if e.select]


def _world_seg(mw, e):
    """World coordinates of an edge as a 3D tuple pair."""
    return _tuple(mw @ e.verts[0].co), _tuple(mw @ e.verts[1].co)


def _join(bm, v, dest) -> bool:
    """Merge vertex `v` into `dest` (`v` moves onto it); False if nothing was done (same or already connected)."""
    if v is dest or not v.is_valid or any(e.other_vert(v) is dest for e in v.link_edges):
        return False
    if set(v.link_faces) & set(dest.link_faces):  # vert_splice refuses (and can crash) when the verts share a face
        v.co = dest.co
        bmesh.ops.weld_verts(bm, targetmap={v: dest})
    else:
        bmesh.utils.vert_splice(v, dest)
    return True


def _select_only(bm, edges):
    """Select exactly `edges` (and their vertices)."""
    for g in (bm.verts, bm.edges, bm.faces):
        for x in g:
            x.select_set(False)
    for e in edges:
        e.select_set(True)
    bm.select_flush_mode()


def _split_selected(bm, mw, tol):
    """Split the selected edges at crossings / touching points / overlap ends and weld the new vertices.

    Returns the selected edges afterwards (a split edge keeps its identity for the first part).
    """
    edges = _selected_edges(bm)
    if len(edges) < 2:
        return edges
    segs = [_world_seg(mw, e) for e in edges]
    splits = m2.split_points(segs, tol)
    inv = mw.inverted()
    touched = {v for e in edges for v in e.verts}
    result = list(edges)
    for e, seg, pts in zip(edges, segs, splits):
        params = m2.split_params(seg, pts, tol)
        if not params:
            continue
        start, cur, prev = e.verts[0], e, 0.0
        for t in params:
            ne, nv = bmesh.utils.edge_split(cur, start, (t - prev) / (1.0 - prev))
            nv.co = inv @ Vector(m2._lerp(seg[0], seg[1], t))
            touched.add(nv)
            result.append(ne)
            start, cur, prev = nv, ne, t
    for g in (bm.verts, bm.edges):
        g.ensure_lookup_table()
    for e in result:
        e.select_set(True)  # the weld replaces edge objects: the selection tells which edges are ours afterwards
    bmesh.ops.remove_doubles(bm, verts=[v for v in touched if v.is_valid], dist=tol)
    return _selected_edges(bm)


class _EditOp:
    """Mixin: only in mesh edit mode."""

    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        """Mesh edit mode."""
        return context.mode == "EDIT_MESH" and bool(_objects(context))


class _TolOp(_EditOp):
    """Mixin with the snapping tolerance."""

    tolerance: FloatProperty(name="Tolerance", default=1e-3, min=1e-6, unit="LENGTH")


# --- 2D tools --------------------------------------------------------------------------------------


class MESH_OT_zonal_intersect_edges(_TolOp, bpy.types.Operator):
    """Split the selected edges at all their intersections."""

    bl_idname = "mesh.zonal_intersect_edges"
    bl_label = "Intersect All Edges"
    bl_description = (
        "Split the selected edges where they cross, where a vertex lies on another edge and where they overlap "
        "(2D, XY plane)"
    )

    def execute(self, context):
        """Split and weld on every edited object."""
        n = 0
        for ob in _objects(context):
            bm = bmesh.from_edit_mesh(ob.data)
            before = len(bm.edges)
            edges = _split_selected(bm, ob.matrix_world, self.tolerance)
            _select_only(bm, edges)
            n += len(bm.edges) - before
            bmesh.update_edit_mesh(ob.data)
        self.report({"INFO"}, f"{n} edge(s) added by splitting")
        return {"FINISHED"}


class MESH_OT_zonal_trim_edges(_TolOp, bpy.types.Operator):
    """T trim to the active edge, or L trim two edges to their corner."""

    bl_idname = "mesh.zonal_trim_edges"
    bl_label = "Trim Edges"
    bl_description = (
        "T: extend or trim the selected edges to the line of the active edge and split it there; the active edge is "
        "extended if it does not reach them. L: extend or trim two selected edges to their common corner. The edges "
        "may be in different objects"
    )

    mode: EnumProperty(name="Mode", items=[("T", "T Trim", ""), ("L", "L Trim", "")], default="T")

    def execute(self, context):
        """T: split the cutter and join the trimmed ends to it. L: move both ends to the corner."""
        obs = _objects(context)
        obs.sort(key=lambda o: o is not context.edit_object)  # the active edge is in the active object
        items = [(ob, bmesh.from_edit_mesh(ob.data)) for ob in obs]
        picked = [(ob, bm, e) for ob, bm in items for e in _selected_edges(bm)]
        if self.mode == "L":
            pairs = [picked] if len(picked) == 2 else [[p for p in picked if p[0] is ob] for ob in obs]
            pairs = [p for p in pairs if p]
            if not pairs or any(len(p) != 2 for p in pairs):
                self.report({"ERROR"}, "L Trim needs exactly two selected edges, in total or in each object")
                return {"CANCELLED"}
            moved, skipped = self._corners(pairs)
        else:
            active = ((ob, bm, bm.select_history.active) for ob, bm in items)
            act = next((a for a in active if isinstance(a[2], bmesh.types.BMEdge) and a[2].select), None)
            if act is None:
                self.report({"ERROR"}, "T Trim needs an active selected edge (click it last)")
                return {"CANCELLED"}
            moved, skipped = self._to_active(act, [p for p in picked if p[2] is not act[2]])
        for ob in obs:
            bmesh.update_edit_mesh(ob.data)
        self.report({"INFO"} if moved else {"WARNING"}, f"{moved} edge end(s) moved, {skipped} skipped")
        return {"FINISHED"}

    @staticmethod
    def _corners(pairs):
        """L trim each pair of ``(object, bmesh, edge)``. Returns the numbers of moved ends and skipped pairs."""
        moved = skipped = 0
        for pair in pairs:
            res = m2.corner_trim(*(_world_seg(ob.matrix_world, e) for ob, _, e in pair))
            if res is None:
                skipped += 1
                continue
            for (ob, _, e), (end, p) in zip(pair, res):
                e.verts[end].co = ob.matrix_world.inverted() @ Vector(p)
                moved += 1
        return moved, skipped

    def _to_active(self, act, others):
        """T trim `others` to the line of `act`, all ``(object, bmesh, edge)``. Returns the moved and skipped numbers.

        Selected edges in line with the active one are further pieces of that line. The pieces are extended to the
        hits and split there; ends in the same mesh are joined, in another object they only move to the same place.
        """
        tol = self.tolerance
        cutter = _world_seg(act[0].matrix_world, act[2])
        length = math.hypot(cutter[1][0] - cutter[0][0], cutter[1][1] - cutter[0][1])
        pieces, spans, ends, hits = [act], [(0.0, length)], [], []
        moved = skipped = 0
        for ob, bm, e in others:
            seg = _world_seg(ob.matrix_world, e)
            span = m2.span_on(seg, cutter, tol)
            if span is not None:
                pieces.append((ob, bm, e))
                spans.append(span)
                continue
            r = m2.trim_to(seg, cutter, tol)
            if r is None:
                skipped += 1
            else:
                ends.append((ob, bm, e.verts[r[0]]))
                hits.append(m2._param(r[1], *cutter) * length)
        if not hits:
            return 0, skipped + len(pieces) - 1
        new, owners, joints = m2.reach_hits(spans, hits, tol)
        used = set(owners) | {k for joint in joints for k in joint[:2]}
        skipped += sum(k not in used for k in range(1, len(pieces)))

        # extend the pieces; low / high = their vertices in the direction of the cutter
        lines = []
        for (ob, _, e), old, span in zip(pieces, spans, new):
            mw = ob.matrix_world
            seg = _world_seg(mw, e)
            low, high = e.verts
            if m2._param(seg[0], *cutter) > m2._param(seg[1], *cutter):
                seg, low, high = seg[::-1], high, low
            line = [m2._lerp(*seg, (x - old[0]) / (old[1] - old[0])) for x in span]
            for v, x0, x, p in zip((low, high), old, span, line):
                if x != x0:
                    v.co = mw.inverted() @ Vector(p)
                    moved += 1
            lines.append((low, high, line))

        # split every piece at its hits, in order along it, then join the ends to the split vertices
        todo = [(h, k, end) for h, k, end in zip(hits, owners, ends)]
        for left, right, at in joints:
            todo.append((at, left, (*pieces[right][:2], lines[right][0])))
        targets = []
        for k, (ob, bm, cur) in enumerate(pieces):
            start, high, line = lines[k]
            (lo, hi), inv = new[k], ob.matrix_world.inverted()
            low, prev, last = start, lo, None
            for h, end in sorted(((h, end) for h, owner, end in todo if owner == k), key=lambda x: x[0]):
                if h - lo <= tol:
                    dest = low
                elif hi - h <= tol:
                    dest = high
                elif last is not None and h - prev <= tol:
                    dest = last
                else:
                    ne, dest = bmesh.utils.edge_split(cur, start, (h - prev) / (hi - prev))
                    dest.co = inv @ Vector(m2._lerp(*line, (h - lo) / (hi - lo)))
                    ne.select_set(True)
                    dest.select_set(True)
                    # the new edge is the part at `start`, or the rest: go on with the one that reaches `high`
                    cur = next(e for e in (cur, ne) if high in e.verts)
                    start, prev, last = dest, h, dest
                targets.append((end, ob, dest))
        for (ob, bm, v), dest_ob, dest in targets:
            if ob is dest_ob:
                done = dest.is_valid and _join(bm, v, dest)
            else:
                co = ob.matrix_world.inverted() @ (dest_ob.matrix_world @ dest.co) if dest.is_valid else None
                done = co is not None and v.is_valid and (v.co - co).length > 1e-6
                if done:
                    v.co = co
            moved += done
            skipped += not done
        return moved, skipped


class MESH_OT_zonal_center_edges(_TolOp, bpy.types.Operator):
    """Create edges halfway between parallel edges."""

    bl_idname = "mesh.zonal_center_edges"
    bl_label = "Center Edge"
    bl_description = (
        "For every pair of parallel selected edges create an edge at the centre between them, only over the length "
        "where they overlap. With more than two edges the nearest partner is used"
    )

    max_distance: FloatProperty(
        name="Max Distance", default=0.0, min=0.0, unit="LENGTH", description="Ignore edges farther apart (0 = any)"
    )
    angle: FloatProperty(name="Angle", default=1.0, min=0.0, max=45.0, description="Parallel within (degrees)")
    delete_originals: BoolProperty(name="Delete Originals", default=False)

    def execute(self, context):
        """Add the centre edges."""
        n = 0
        for ob in _objects(context):
            bm = bmesh.from_edit_mesh(ob.data)
            mw, inv = ob.matrix_world, ob.matrix_world.inverted()
            edges = _selected_edges(bm)
            found = m2.center_edges([_world_seg(mw, e) for e in edges], self.tolerance, self.max_distance, self.angle)
            new = []
            for p, q in found:
                v = [bm.verts.new(inv @ Vector(x)) for x in (p, q)]
                new.append(bm.edges.new(v))
            if self.delete_originals and new:
                bmesh.ops.delete(bm, geom=edges, context="EDGES")
            _select_only(bm, new)
            n += len(new)
            bmesh.update_edit_mesh(ob.data)
        self.report({"INFO"} if n else {"WARNING"}, f"{n} centre edge(s) created")
        return {"FINISHED"}


class MESH_OT_zonal_faces_from_edges(_TolOp, bpy.types.Operator):
    """Create faces from selected edges."""

    bl_idname = "mesh.zonal_faces_from_edges"
    bl_label = "Make Faces from Edges"
    bl_description = (
        "Split the selected edges at their intersections and fill every closed cell with a face (XY plane): "
        "no overlapping faces, dangling edges are ignored"
    )

    def execute(self, context):
        """Fill the cells."""
        created = skipped = 0
        for ob in _objects(context):
            bm = bmesh.from_edit_mesh(ob.data)
            mw = ob.matrix_world
            edges = _split_selected(bm, mw, self.tolerance)
            verts = list({v for e in edges for v in e.verts})
            index = {v: i for i, v in enumerate(verts)}
            xy = [(mw @ v.co)[:2] for v in verts]
            cells, sk = m2.faces_from_graph(xy, [(index[e.verts[0]], index[e.verts[1]]) for e in edges])
            skipped += sk
            new = []
            for cell in cells:
                vs = [verts[i] for i in cell]
                try:
                    if bm.faces.get(vs) is not None:
                        continue
                    f = bm.faces.new(vs)
                except ValueError:
                    skipped += 1  # degenerate cell
                    continue
                f.normal_update()
                if (mw.to_3x3() @ f.normal).z < 0:
                    f.normal_flip()
                new.append(f)
            created += len(new)
            bmesh.update_edit_mesh(ob.data)
        if skipped:
            self.report({"WARNING"}, f"{created} face(s) created, {skipped} cell(s) around islands skipped")
        else:
            self.report({"INFO"} if created else {"WARNING"}, f"{created} face(s) created")
        return {"FINISHED"}


class MESH_OT_zonal_extend_open_edges(_TolOp, bpy.types.Operator):
    """Extend dangling edge ends to the next edge."""

    bl_idname = "mesh.zonal_extend_open_edges"
    bl_label = "Extend Open Edges"
    bl_description = (
        "Extend the free end of selected edges (a vertex with only one selected edge) along the edge until it hits "
        "another selected edge, within the maximum length"
    )

    max_length: FloatProperty(name="Max Length", default=1.0, min=1e-4, unit="LENGTH")

    def execute(self, context):
        """Extend, splitting the hit edge."""
        n = 0
        for ob in _objects(context):
            bm = bmesh.from_edit_mesh(ob.data)
            mw, _inv = ob.matrix_world, ob.matrix_world.inverted()
            edges = _selected_edges(bm)
            deg: dict = {}
            for e in edges:
                for v in e.verts:
                    deg[v] = deg.get(v, 0) + 1
            for v in [v for v, c in deg.items() if c == 1]:
                if not v.is_valid:
                    continue
                own = [e for e in v.link_edges if e.select]
                if len(own) != 1:
                    continue
                u = own[0].other_vert(v)
                a, b = mw @ u.co, mw @ v.co
                d = b.xy - a.xy
                if d.length == 0:
                    continue
                edges = [e for e in edges if e.is_valid]
                segs = [_world_seg(mw, e) for e in edges]
                skip = {i for i, e in enumerate(edges) if v in e.verts}
                hit = m2.ray_hit(_tuple(b), tuple(d.normalized()), segs, self.max_length, self.tolerance, skip)
                if hit is None:
                    continue
                _, k, t = hit
                target = edges[k]
                length = (segs[k][1][0] - segs[k][0][0], segs[k][1][1] - segs[k][0][1])
                ln = (length[0] ** 2 + length[1] ** 2) ** 0.5
                if t * ln <= self.tolerance:
                    dest = target.verts[0]
                elif (1 - t) * ln <= self.tolerance:
                    dest = target.verts[1]
                else:
                    ne, dest = bmesh.utils.edge_split(target, target.verts[0], t)
                    edges.append(ne)
                    ne.select_set(True)
                    dest.select_set(True)
                if _join(bm, v, dest):
                    n += 1
            bmesh.update_edit_mesh(ob.data)
        self.report({"INFO"} if n else {"WARNING"}, f"{n} edge end(s) extended")
        return {"FINISHED"}


# normals of the world planes, pointing at the viewer of Blender's Top / Front / Right view
_PLANES = {"XY": (0.0, 0.0, 1.0), "XZ": (0.0, -1.0, 0.0), "YZ": (1.0, 0.0, 0.0)}


def _line_normal(direction) -> Vector:
    """Horizontal normal of a line (the vertical plane through it); world X for a vertical line."""
    n = Vector(direction).cross((0.0, 0.0, 1.0))
    return n.normalized() if n.length > 1e-6 * Vector(direction).length else Vector((1.0, 0.0, 0.0))


def _fit_normal(points) -> Vector:
    """Normal of the best fit plane (bounding rectangle) of world points; points on a line give `_line_normal`."""
    a = np.array(points, dtype=float)
    _, size, axes = np.linalg.svd(a - a.mean(axis=0), full_matrices=False)
    if size[0] <= 1e-6:
        return Vector((0.0, 0.0, 1.0))
    if len(size) < 3 or size[1] <= 1e-5 * size[0]:
        return _line_normal(axes[0])
    return Vector(axes[2])


def _face_the_viewer(n: Vector) -> Vector:
    """Flip `n` so its dominant axis points like the matching normal of `_PLANES`."""
    axis = max(range(3), key=lambda i: abs(n[i]))
    return -n if (n[axis] > 0) == (axis == 1) else n


class MESH_OT_zonal_flatten(_EditOp, bpy.types.Operator):
    """Flatten the selected vertices onto one plane."""

    bl_idname = "mesh.zonal_flatten"
    bl_label = "Flatten"
    bl_description = (
        "Move the selected vertices (all vertices if nothing is selected) along a normal onto one plane: "
        "the best fit of the selection, the active edge or a world plane"
    )

    plane: EnumProperty(
        name="Plane",
        items=[
            ("AUTO", "Selection", "Normal of the bounding rectangle (best fit plane) of the selected vertices"),
            ("EDGE", "Active Edge", "Vertical plane along the active edge"),
            ("XY", "XY", "World XY plane"),
            ("XZ", "XZ", "World XZ plane"),
            ("YZ", "YZ", "World YZ plane"),
        ],
        default="AUTO",
    )
    reference: EnumProperty(
        name="Reference",
        items=[
            ("CENTER", "Center", "Halfway between the outermost vertices"),
            ("AVERAGE", "Average", "Average of all vertices"),
            ("ACTIVE", "Active", "Active vertex, or center of the active edge or face"),
            ("FRONT", "Front", "Outermost vertex toward the viewer of the Top (XY), Front (XZ) or Right (YZ) view"),
            ("BACK", "Back", "Outermost vertex away from that viewer"),
            ("VALUE", "Value", "Given world position"),
        ],
        default="CENTER",
    )
    position: FloatProperty(
        name="Position", default=0.0, unit="LENGTH", description="Distance of the plane from the world origin"
    )

    def draw(self, context):
        """Show the position only when it is used."""
        col = self.layout.column()
        col.prop(self, "plane")
        col.prop(self, "reference")
        if self.reference == "VALUE":
            col.prop(self, "position")

    def execute(self, context):
        """One plane for all edited objects."""
        meshes = [(ob, bmesh.from_edit_mesh(ob.data)) for ob in _objects(context)]
        picked = [(ob, [v for v in bm.verts if v.select]) for ob, bm in meshes]
        if not any(verts for _, verts in picked):
            picked = [(ob, list(bm.verts)) for ob, bm in meshes]
        points = [ob.matrix_world @ v.co for ob, verts in picked for v in verts]
        if not points:
            self.report({"WARNING"}, "No vertices")
            return {"CANCELLED"}
        active = None  # (object, element)
        for ob, bm in meshes:
            act = bm.select_history.active
            if act is not None and act.select:
                active = ob, act
                break

        if self.plane == "EDGE":
            if active is None or not isinstance(active[1], bmesh.types.BMEdge):
                self.report({"ERROR"}, "Needs an active selected edge (click it last)")
                return {"CANCELLED"}
            a, b = (active[0].matrix_world @ v.co for v in active[1].verts)
            normal = _face_the_viewer(_line_normal(b - a))
        elif self.plane == "AUTO":
            normal = _face_the_viewer(_fit_normal(points))
        else:
            normal = Vector(_PLANES[self.plane])

        heights = [normal.dot(p) for p in points]
        if self.reference == "ACTIVE":
            if active is None:
                self.report({"ERROR"}, "Needs an active selected element (click it last)")
                return {"CANCELLED"}
            ob, act = active
            verts = [act] if isinstance(act, bmesh.types.BMVert) else act.verts
            height = sum(normal.dot(ob.matrix_world @ v.co) for v in verts) / len(verts)
        elif self.reference == "CENTER":
            height = (min(heights) + max(heights)) / 2
        elif self.reference == "AVERAGE":
            height = sum(heights) / len(heights)
        elif self.reference == "FRONT":
            height = max(heights)
        elif self.reference == "BACK":
            height = min(heights)
        else:  # the position is a world coordinate along the dominant axis, whichever way the normal points
            height = self.position if normal[max(range(3), key=lambda i: abs(normal[i]))] > 0 else -self.position

        for ob, verts in picked:
            mw, inv = ob.matrix_world, ob.matrix_world.inverted()
            for v in verts:
                w = mw @ v.co
                v.co = inv @ (w + normal * (height - normal.dot(w)))
            bmesh.update_edit_mesh(ob.data)
        self.report({"INFO"}, f"{len(points)} vertex(es) flattened")
        return {"FINISHED"}


# --- 3D tools --------------------------------------------------------------------------------------


class MESH_OT_zonal_extrude_walls(_EditOp, bpy.types.Operator):
    """Extrude faces (or edges) upward to build walls."""

    bl_idname = "mesh.zonal_extrude_walls"
    bl_label = "Extrude 2D Faces"
    bl_description = (
        "Extrude every selected face up by the height: a wall for every edge (one shared wall between neighbouring faces), the original faces stay as floor. "
        "Without selected faces the selected edges are extruded to walls"
    )

    height: FloatProperty(name="Height", default=3.0, unit="LENGTH")
    cap_top: BoolProperty(name="Roof Face", default=True, description="Keep a face on top")

    def execute(self, context):
        """Extrude on every edited object."""
        n = 0
        for ob in _objects(context):
            bm = bmesh.from_edit_mesh(ob.data)
            up = ob.matrix_world.inverted().to_3x3() @ Vector((0.0, 0.0, self.height))
            faces = [f for f in bm.faces if f.select]
            if faces:
                inner = [e for e in {e for f in faces for e in f.edges} if sum(f.select for f in e.link_faces) > 1]
                geom = faces + list({e for f in faces for e in f.edges}) + list({v for f in faces for v in f.verts})
                orig_verts = {v for f in faces for v in f.verts}
                res = bmesh.ops.extrude_face_region(bm, geom=geom, use_keep_orig=True)["geom"]
                new_verts = {g for g in res if isinstance(g, bmesh.types.BMVert)}
                bmesh.ops.translate(bm, vec=up, verts=list(new_verts))
                # which BMFace object ended up on which end is not defined: tell them by their vertices
                ends = {*faces, *(g for g in res if isinstance(g, bmesh.types.BMFace))}
                tops = [f for f in ends if all(v in new_verts for v in f.verts)]
                floors = [f for f in ends if all(v in orig_verts for v in f.verts)]
                sides = {f for t in tops for e in t.edges for f in e.link_faces} - set(tops) - set(floors)
                # Blender already turned the kept originals into the floor (facing away from the top)
                bm.normal_update()
                # the top must look along the extrusion, else the whole shell is inside out
                flip = bool(tops) and (ob.matrix_world.to_3x3() @ tops[0].normal).z * (1 if self.height > 0 else -1) < 0
                if flip:
                    for f in [*tops, *sides, *floors]:
                        f.normal_flip()
                # edges between selected faces got no wall: add one shared wall (a single face) for each
                top_of = {tuple(round(c, 5) for c in (v.co - up)): v for v in new_verts}
                for e in inner:
                    a_, b_ = e.verts
                    ta, tb = (top_of.get(tuple(round(c, 5) for c in v.co)) for v in (a_, b_))
                    if ta is None or tb is None or bm.faces.get([a_, b_, tb, ta]) is not None:
                        continue
                    wall = bm.faces.new([a_, b_, tb, ta])
                    wall.normal_update()
                    ref = next(f for f in e.link_faces if f in floors)
                    out = (a_.co + b_.co) / 2 - ref.calc_center_median()
                    if wall.normal.dot(out) < 0:
                        wall.normal_flip()
                if not self.cap_top:
                    bmesh.ops.delete(bm, geom=tops, context="FACES_ONLY")
                n += len(faces)
            else:
                edges = _selected_edges(bm)
                if not edges:
                    continue
                res = bmesh.ops.extrude_edge_only(bm, edges=edges)["geom"]
                bmesh.ops.translate(bm, vec=up, verts=[g for g in res if isinstance(g, bmesh.types.BMVert)])
                n += len(edges)
            bmesh.update_edit_mesh(ob.data)
        if not n:
            self.report({"WARNING"}, "Select faces or edges")
            return {"CANCELLED"}
        return {"FINISHED"}


class MESH_OT_zonal_intersect_mesh(_EditOp, bpy.types.Operator):
    """Intersect the selected surface objects (Surface Matching: Intersect)."""

    bl_idname = "mesh.zonal_intersect_mesh"
    bl_label = "Intersect"
    bl_description = (
        "Leave edit mode and run the Intersect tool of Surface Matching on the selected objects: surfaces that "
        "pass through each other or overlap are split"
    )

    def execute(self, context):
        """Object mode round trip."""
        bpy.ops.object.mode_set(mode="OBJECT")
        try:
            res = bpy.ops.object.zonal_match_surfaces(mode="INTERSECT", scope="SELECTED")
        finally:
            bpy.ops.object.mode_set(mode="EDIT")
        return res


def _boundary_loops(group):
    """Closed boundary loops (lists of BMVert) of a set of faces: edges used by exactly one face of the group."""
    members = set(group)
    nbr: dict = {}
    for f in group:
        for e in f.edges:
            if sum(1 for lf in e.link_faces if lf in members) == 1:
                for v in e.verts:
                    nbr.setdefault(v, []).append(e)
    used, loops = set(), []
    for e0 in [e for es in nbr.values() for e in es]:
        if e0 in used:
            continue
        loop, e, v = [], e0, e0.verts[0]
        while e not in used:
            used.add(e)
            loop.append(v)
            v = e.other_vert(v)
            e = next((x for x in nbr[v] if x not in used), None)
            if e is None:
                break
        if len(loop) >= 3:
            loops.append(loop)
    return loops


def _footprints(flat, mw):
    """Merge edge-connected faces into footprints: ``[(outline points, [hole points], faces)]``.

    A footprint's biggest boundary loop is its outline, other loops (rings of faces) and footprints lying inside
    another one are holes.
    """
    parent = {f: f for f in flat}

    def find(f):
        """Union-find root."""
        while parent[f] is not f:
            parent[f] = parent[parent[f]]
            f = parent[f]
        return f

    members = set(flat)
    for f in flat:
        for e in f.edges:
            for g in e.link_faces:
                if g in members:
                    parent[find(f)] = find(g)
    groups: dict = {}
    for f in flat:
        groups.setdefault(find(f), []).append(f)
    prints = []
    for faces in groups.values():
        loops = [[_tuple(mw @ v.co) for v in loop] for loop in _boundary_loops(faces)]
        if not loops:
            continue
        loops.sort(key=lambda p: -abs(m2.polygon_area_xy(p)))
        prints.append([loops[0], loops[1:], list(faces)])
    prints.sort(key=lambda t: -abs(m2.polygon_area_xy(t[0])))
    roots: list = []
    for fp in prints:
        host = next((r for r in roots if m2.inside_xy(fp[0][0][:2], [p[:2] for p in r[0]])), None)
        if host is None:
            roots.append(fp)
        else:
            host[1].append(fp[0])
            host[2].extend(fp[2])
    return [tuple(r) for r in roots]


class MESH_OT_zonal_roof_builder(_EditOp, bpy.types.Operator):
    """Build a hipped roof from selected horizontal faces."""

    bl_idname = "mesh.zonal_roof_builder"
    bl_label = "Roof Builder"
    bl_description = (
        "Build a hipped roof over each selected horizontal face with the straight skeleton algorithm "
        "(bpypolyskel). Selected faces that share edges get one roof over their merged outline; a footprint inside another is a hole"
    )

    mode: EnumProperty(
        name="Size",
        items=[("PITCH", "Pitch", "Roof angle"), ("HEIGHT", "Height", "Height of the ridge above the eaves")],
        default="PITCH",
    )
    pitch: FloatProperty(
        name="Pitch", default=math.radians(30), min=math.radians(1), max=math.radians(80), subtype="ANGLE"
    )
    height: FloatProperty(name="Height", default=2.0, min=0.01, unit="LENGTH")
    overhang: FloatProperty(name="Overhang", default=0.0, unit="LENGTH", description="Move the eaves outward")
    remove_base: BoolProperty(name="Remove Base Face", default=False)

    def draw(self, context):
        """Show the field of the chosen size mode."""
        col = self.layout.column()
        col.prop(self, "mode", expand=True)
        col.prop(self, "pitch" if self.mode == "PITCH" else "height")
        col.prop(self, "overhang")
        col.prop(self, "remove_base")

    def execute(self, context):
        """Build the roofs."""
        built, failed, flat_found = 0, 0, False
        for ob in _objects(context):
            bm = bmesh.from_edit_mesh(ob.data)
            mw, inv = ob.matrix_world, ob.matrix_world.inverted()
            faces = [f for f in bm.faces if f.select]
            flat = [f for f in faces if abs((mw.to_3x3() @ f.normal).normalized().z) > 0.999]
            failed += len(faces) - len(flat)
            flat_found |= bool(flat)
            new_faces = []
            for outline, holes, group in _footprints(flat, mw):
                try:
                    verts, polys = roof_faces(
                        outline,
                        holes,
                        math.degrees(self.pitch),
                        self.height if self.mode == "HEIGHT" else 0.0,
                        self.overhang,
                    )
                except RoofError as e:
                    self.report({"WARNING"}, f"Roof failed: {e}")
                    failed += len(group)
                    continue
                bv = [bm.verts.new(inv @ Vector(p)) for p in verts]
                for poly in polys:
                    try:
                        new_faces.append(bm.faces.new([bv[i] for i in poly]))
                    except ValueError:
                        pass  # duplicate face
                bmesh.ops.remove_doubles(bm, verts=list({*bv, *(v for f in group for v in f.verts)}), dist=1e-5)
                built += 1
                if self.remove_base:
                    bmesh.ops.delete(bm, geom=group, context="FACES_ONLY")
            for g in (bm.verts, bm.edges, bm.faces):
                for x in g:
                    x.select_set(False)
            for f in new_faces:
                if f.is_valid:
                    f.select_set(True)
            bm.select_flush_mode()
            bmesh.update_edit_mesh(ob.data)
        if not built:
            if not flat_found:  # a failed skeleton has already been reported
                self.report({"WARNING"}, "Select horizontal faces")
            return {"CANCELLED"}
        if failed:
            self.report({"WARNING"}, f"{built} roof(s) built, {failed} face(s) skipped")
        return {"FINISHED"}


# --- panels ----------------------------------------------------------------------------------------


class _MeshPanel(ZonalTab):
    """Panel location: the Zonal tab, mesh edit mode only."""

    @classmethod
    def poll(cls, context):
        """Only in mesh edit mode."""
        return cls.in_tab() and context.mode == "EDIT_MESH"


class VIEW3D_PT_zonal_mesh_tools(_MeshPanel, bpy.types.Panel):
    """Line work and 3D tools for mesh edit mode."""

    bl_label = "Mesh Tools"
    bl_idname = "VIEW3D_PT_zonal_mesh_tools"
    tab_key = "mesh_tools"

    def draw(self, context):
        """The subpanels hold the buttons."""
        self.layout.label(text="Select edges or faces", icon="RESTRICT_SELECT_OFF")


class VIEW3D_PT_zonal_mesh_2d(_MeshPanel, bpy.types.Panel):
    """2D line-work tools."""

    bl_label = "2D Tools"
    bl_idname = "VIEW3D_PT_zonal_mesh_2d"
    bl_parent_id = "VIEW3D_PT_zonal_mesh_tools"

    def draw(self, context):
        """Draw the 2D operators."""
        lay = self.layout
        col = lay.column(align=True)
        col.operator("mesh.zonal_intersect_edges", **ik("mesh_intersect_edges", "SNAP_EDGE"))
        row = col.row(align=True)
        row.operator("mesh.zonal_trim_edges", text="T-Trim").mode = "T"
        row.operator("mesh.zonal_trim_edges", text="L-Trim").mode = "L"
        col.operator("mesh.zonal_center_edges", **ik("mesh_center_edge", "ALIGN_CENTER"))
        col.operator("mesh.zonal_faces_from_edges", **ik("mesh_faces_from_edges", "FACESEL"))
        col.operator("mesh.zonal_extend_open_edges", **ik("mesh_extend_edges", "EXPERIMENTAL"))
        col.operator("mesh.zonal_flatten", **ik("mesh_flatten_xy", "AXIS_TOP"))


class VIEW3D_PT_zonal_mesh_3d(_MeshPanel, bpy.types.Panel):
    """3D tools."""

    bl_label = "3D"
    bl_idname = "VIEW3D_PT_zonal_mesh_3d"
    bl_parent_id = "VIEW3D_PT_zonal_mesh_tools"

    def draw(self, context):
        """Draw the 3D operators."""
        col = self.layout.column(align=True)
        col.operator("mesh.zonal_extrude_walls", **ik("mesh_extrude_walls", "MOD_SOLIDIFY"))
        col.operator("mesh.zonal_intersect_mesh", **ik("mesh_intersect", "SELECT_INTERSECT"))
        col.operator("mesh.zonal_roof_builder", **ik("mesh_roof", "HOME"))


CLASSES = (
    MESH_OT_zonal_intersect_edges,
    MESH_OT_zonal_trim_edges,
    MESH_OT_zonal_center_edges,
    MESH_OT_zonal_faces_from_edges,
    MESH_OT_zonal_extend_open_edges,
    MESH_OT_zonal_flatten,
    MESH_OT_zonal_extrude_walls,
    MESH_OT_zonal_intersect_mesh,
    MESH_OT_zonal_roof_builder,
    VIEW3D_PT_zonal_mesh_tools,
    VIEW3D_PT_zonal_mesh_2d,
    VIEW3D_PT_zonal_mesh_3d,
)


def register():
    """Register the operators and panels."""
    for c in CLASSES:
        bpy.utils.register_class(c)


def unregister():
    """Unregister them again."""
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
