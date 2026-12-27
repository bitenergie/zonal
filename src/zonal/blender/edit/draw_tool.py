"""Draw Rectangle tool with snapping and its hover preview (imports bpy)."""

from __future__ import annotations

import bpy
import gpu
import numpy as np
from bpy.app.handlers import persistent
from bpy.props import BoolProperty, FloatProperty, FloatVectorProperty
from bpy_extras import view3d_utils
from gpu_extras.batch import batch_for_shader
from mathutils import Vector, geometry

from ...core.geom import tools_geometry
from ...core.geom.snap_core import SnapGeometry
from ...core.tools_core import surface_type_from_normal, unique_name
from .. import preferences
from ..data.displace import sync_subsurface_displace
from ..icons import tool_icon

SNAP_PX = 14.0
SNAP_MAX_EDGES = 400_000  # total edges cached for snapping; objects beyond the budget are not snapped to
SNAP_TYPES = {"MESH", "CURVE", "SURFACE", "FONT"}


def _pref(name: str, default):
    """Add-on preference ``name`` (the module constant ``default`` when preferences are unavailable)."""
    p = preferences.prefs()
    return getattr(p, name, default) if p is not None else default


SNAP_COLORS = {
    "first": (1.0, 1.0, 1.0, 1.0),
    "vertex": (1.0, 0.85, 0.1, 1.0),
    "midpoint": (0.2, 0.9, 1.0, 1.0),
    "edge": (0.4, 1.0, 0.3, 1.0),
    "grid": (0.7, 0.7, 0.7, 1.0),
}
DRAW_OP = "view3d.zonal_draw_rectangle"


def _active_draw_props(context):
    """Operator properties of the active draw tool (its settings live on the tool, not on the scene), or None."""
    try:
        tool = context.workspace.tools.from_space_view3d_mode("OBJECT")
        if tool is not None and tool.idname in DRAW_TOOL_IDS:
            return tool.operator_properties(DRAW_OP)
    except Exception:
        pass
    return None


@persistent
def _geo_dirty_handler(scene, depsgraph=None):
    """Geometry / transform / collection changes invalidate the snap cache."""
    global _scene_geo_dirty
    if depsgraph is not None and not _scene_geo_dirty:
        for u in depsgraph.updates:
            if u.is_updated_geometry or u.is_updated_transform or isinstance(u.id, bpy.types.Collection):
                _scene_geo_dirty = True
                break


def _uniform_shader():
    """The built-in uniform colour shader, None if unavailable (e.g. in background mode)."""
    for name in ("UNIFORM_COLOR", "3D_UNIFORM_COLOR"):
        try:
            return gpu.shader.from_builtin(name)
        except Exception:
            continue
    return None


def _draw_preview(op):
    """Draw handler: the outline and points of the surface being drawn."""
    pts = list(op.pts)
    if op.hover is not None:
        pts.append(op.hover)
    shader = _uniform_shader()
    if shader is None or not pts:
        return
    shader.bind()
    try:
        gpu.state.line_width_set(2.0)
        gpu.state.point_size_set(8.0)
    except AttributeError:
        pass
    coords = [tuple(p) for p in pts]
    if len(pts) >= 3:
        coords.append(coords[0])
    shader.uniform_float("color", (1.0, 0.55, 0.1, 1.0))
    batch_for_shader(shader, "LINE_STRIP", {"pos": coords}).draw(shader)
    shader.uniform_float("color", (1.0, 1.0, 1.0, 1.0))
    batch_for_shader(shader, "POINTS", {"pos": [tuple(p) for p in op.pts]}).draw(shader)


_drawing = False  # a draw operator is running: it shows its own marker, the hover preview stays hidden
_hovering = False
DRAW_TOOL_IDS = ("zonal.draw_rectangle",)


def _draw_snap_marker(op):
    """Small square at the active snap point (screen space), coloured by snap kind."""
    if op.snap is None or (_drawing and isinstance(op, VIEW3D_OT_zonal_draw_hover)):
        return
    pos, kind = op.snap
    sp = view3d_utils.location_3d_to_region_2d(op.region, op.region_data, pos)
    shader = _uniform_shader()
    if sp is None or shader is None:
        return
    r = 6.0
    x, y = sp.x, sp.y
    shader.bind()
    try:
        gpu.state.line_width_set(2.0)
    except AttributeError:
        pass
    shader.uniform_float("color", SNAP_COLORS.get(kind, (1.0, 1.0, 1.0, 1.0)))
    batch_for_shader(
        shader, "LINE_LOOP", {"pos": [(x - r, y - r), (x + r, y - r), (x + r, y + r), (x - r, y + r)]}
    ).draw(shader)


_scene_geo = None
_scene_geo_dirty = True


def _build_scene_geometry(context) -> SnapGeometry:
    """Vertices and edges of every visible object in world space (evaluated, so modifiers and instances count)."""
    verts, e1s, e2s, total = [], [], [], 0
    max_edges = _pref("snap_max_edges", SNAP_MAX_EDGES)
    for inst in context.evaluated_depsgraph_get().object_instances:
        ob = inst.object
        if not inst.show_self or ob.type not in SNAP_TYPES:
            continue
        try:
            me = ob.to_mesh()
        except RuntimeError:
            continue
        try:
            nv, ne = len(me.vertices), len(me.edges)
            if nv == 0 or total + ne > max_edges:
                continue
            co = np.empty(nv * 3, dtype=np.float32)
            me.vertices.foreach_get("co", co)
            mw = np.array(inst.matrix_world, dtype=np.float64)
            wco = co.reshape(-1, 3).astype(np.float64) @ mw[:3, :3].T + mw[:3, 3]
            ed = np.empty(ne * 2, dtype=np.int32)
            me.edges.foreach_get("vertices", ed)
            ed = ed.reshape(-1, 2)
        finally:
            ob.to_mesh_clear()
        total += ne
        verts.append(wco)
        if ne:
            e1s.append(wco[ed[:, 0]])
            e2s.append(wco[ed[:, 1]])
    cat = lambda parts: np.concatenate(parts) if parts else None
    return SnapGeometry(cat(verts), cat(e1s), cat(e2s))


def _scene_geometry(context) -> SnapGeometry:
    """Snap targets of the scene, rebuilt only after the geometry changed."""
    global _scene_geo, _scene_geo_dirty
    if _scene_geo is None or _scene_geo_dirty:
        _scene_geo, _scene_geo_dirty = _build_scene_geometry(context), False
    return _scene_geo


def _occluded(context, p: Vector) -> bool:
    """True when a surface lies between the viewer and p (so p is not a point the user can see)."""
    rv3d = context.region_data
    inv = rv3d.view_matrix.inverted()
    if rv3d.is_perspective:
        origin = inv.translation
        d = p - origin
        dist = d.length
        if dist < 1e-9:
            return False
        direction = d / dist
    else:
        direction = inv.to_3x3() @ Vector((0.0, 0.0, -1.0))
        dist = 1e4
        origin = p - direction * dist
    tol = 1e-3 * dist + 1e-4
    return bool(context.scene.ray_cast(context.view_layer.depsgraph, origin, direction, distance=dist - tol)[0])


def _pick_ray(self, context, event):
    """View ray under the mouse.
    Returns:
        (origin, direction, mouse position in region pixels).
    """
    co = (event.mouse_region_x, event.mouse_region_y)
    return (
        view3d_utils.region_2d_to_origin_3d(context.region, context.region_data, co),
        view3d_utils.region_2d_to_vector_3d(context.region, context.region_data, co),
        co,
    )


def _pick_point(self, context, event):
    """World point under the cursor on the drawing plane, plus whether it snapped to the first point."""
    origin, direction, co = _pick_ray(self, context, event)
    hit, loc, nrm, _idx, _hit_ob, _m = context.scene.ray_cast(context.view_layer.depsgraph, origin, direction)
    if self.plane is None:
        if hit:
            n = Vector(nrm)
            if n.dot(direction) > 0:
                n.negate()
            self.plane = (Vector(loc), n.normalized())
        else:
            n = Vector((0.0, 0.0, 1.0))
            if n.dot(direction) > 0:
                n.negate()
            self.plane = (context.scene.cursor.location.copy(), n)
    p = geometry.intersect_line_plane(origin, origin + direction, self.plane[0], self.plane[1])
    if p is None:
        return None, False
    # snapping: the first point closes the loop; otherwise the best of the drawn polyline and every visible
    # object (cached, vectorised), ranked by pixel distance + a per-kind bias (vertex < midpoint < edge)
    self.snap = None
    region, rv3d = context.region, context.region_data
    ui = context.preferences.system.ui_scale
    max_px = _pref("snap_radius_px", SNAP_PX) * ui
    mouse = np.array(co, dtype=np.float64)
    best, kind = None, ""
    if len(self.pts) >= 3:
        sp = view3d_utils.location_3d_to_region_2d(region, rv3d, self.pts[0])
        if sp is not None and (sp - Vector(co)).length < max_px:
            best, kind = self.pts[0], "first"
    if best is None:
        persp = np.array(rv3d.perspective_matrix, dtype=np.float64)
        o_np, d_np = np.array(origin), np.array(direction.normalized())
        args = (persp, region.width, region.height, mouse, o_np, d_np, max_px)
        found = []
        if self.ALLOW_AXIS and len(self.pts) >= 2:
            drawn = np.array([tuple(q) for q in self.pts], dtype=np.float64)
            found.append(SnapGeometry(drawn[1:], drawn[:-1], drawn[1:]).nearest(*args, bias_scale=ui))
        scene_hit = _scene_geometry(context).nearest(*args, bias_scale=ui)
        if scene_hit is not None and not _occluded(context, Vector(scene_hit[2])):
            found.append(scene_hit)
        found = [f for f in found if f is not None]
        if found:
            _score, kind, xyz = min(found, key=lambda f: f[0])
            best = Vector(xyz)
    pl_p, pl_n = self.plane
    snapped = best is not None
    q = p
    if snapped:
        # project the snapped point onto the drawing plane
        q = best - pl_n * (best - pl_p).dot(pl_n)
        if kind == "first":
            self.snap = (q, kind)
            return q, True
    # axis lock: slide along the chosen world axis (projected into the drawing plane) from the last point
    ref = self._ref()
    direction = None
    if self.axis and ref is not None and self.ALLOW_AXIS:
        d = tools_geometry.axis_in_plane(self.axis, tuple(pl_n))
        if d is not None:
            direction = d
            q = Vector(tools_geometry.constrain_to_direction(tuple(q), tuple(ref), d))
    # Ctrl: snap to the grid increment (distance along the locked axis, else world grid)
    if event.ctrl and not snapped:
        step = getattr(self, "snap_increment", 0.1)
        q = Vector(
            tools_geometry.snap_to_grid(
                tuple(q),
                step,
                tuple(pl_p),
                tuple(pl_n),
                ref=tuple(ref) if direction is not None else None,
                direction=direction,
            )
        )
        kind = "grid"
    if snapped or kind == "grid":
        self.snap = (q, kind)
    return q, False


def _hover_watch():
    """Timer: start the snap preview as soon as a draw tool becomes active (tool keymaps don't see plain mouse moves)."""
    try:
        if not _hovering:
            for win in bpy.context.window_manager.windows:
                try:
                    tool = win.workspace.tools.from_space_view3d_mode("OBJECT")
                except Exception:
                    continue
                if tool is None or tool.idname not in DRAW_TOOL_IDS:
                    continue
                for area in win.screen.areas:
                    region = next((r for r in area.regions if r.type == "WINDOW"), None)
                    if area.type == "VIEW_3D" and region is not None:
                        with bpy.context.temp_override(window=win, area=area, region=region):
                            bpy.ops.view3d.zonal_draw_hover("INVOKE_DEFAULT")
                        return 0.3
    except Exception:
        pass
    return 0.3


class _HoverState:
    """Stand-in for the draw operator's state so its _pick can run before the first click."""

    ALLOW_AXIS = False
    axis = None
    snap_increment = 0.1

    def __init__(self):
        """Start with no points, plane or snap target."""
        self.pts, self.plane, self.snap = [], None, None

    def _ref(self):
        """No reference point: hovering has no first click."""
        return None  # noqa: RET501

    def _ray(self, context, event):
        """View ray under the mouse."""
        return _pick_ray(self, context, event)


class VIEW3D_OT_zonal_draw_hover(bpy.types.Operator):
    """Shows the snap marker while a draw tool is active, before the first click (never swallows events)."""

    bl_idname = "view3d.zonal_draw_hover"
    bl_label = "Draw Tool Snap Preview"
    bl_options = {"INTERNAL"}

    @classmethod
    def poll(cls, context):
        """Only in a 3D viewport."""
        return context.area is not None and context.area.type == "VIEW_3D" and context.region_data is not None

    def invoke(self, context, event):
        """Start the hover loop unless one is already running."""
        global _hovering
        if _hovering:
            return {"PASS_THROUGH"}
        _hovering = True
        self.region, self.region_data = context.region, context.region_data
        self.state, self.snap = _HoverState(), None
        self._handle = bpy.types.SpaceView3D.draw_handler_add(_draw_snap_marker, (self,), "WINDOW", "POST_PIXEL")
        context.window_manager.modal_handler_add(self)
        return {"RUNNING_MODAL", "PASS_THROUGH"}

    def _stop(self, context):
        """Remove the draw handler and end the loop."""
        global _hovering
        _hovering = False
        bpy.types.SpaceView3D.draw_handler_remove(self._handle, "WINDOW")
        if context.area:
            context.area.tag_redraw()

    def modal(self, context, event):
        """Update the snap marker on mouse moves until a draw tool is no longer active."""
        try:
            tool = context.workspace.tools.from_space_view3d_mode(context.mode)
            active = tool is not None and tool.idname in DRAW_TOOL_IDS
        except Exception:
            active = True
        if not active or context.area is None or context.region is None:
            self._stop(context)
            return {"CANCELLED", "PASS_THROUGH"}
        if event.type in {"MOUSEMOVE", "LEFT_CTRL", "RIGHT_CTRL"} and not _drawing:
            inside = 0 <= event.mouse_region_x <= self.region.width and 0 <= event.mouse_region_y <= self.region.height
            self.state.plane, self.state.snap = None, None
            props = _active_draw_props(context)
            if props is not None:
                self.state.snap_increment = props.snap_increment
            if inside:
                _pick_point(self.state, context, event)
            self.snap = self.state.snap
            context.area.tag_redraw()
        return {"PASS_THROUGH"}


class _DrawBase:
    """Shared state / lifecycle of the draw operators (a mixin: Blender mishandles subclassed operators)."""

    @classmethod
    def poll(cls, context):
        """Only in a 3D viewport."""
        return context.area is not None and context.area.type == "VIEW_3D" and context.region_data is not None

    # picking ------------------------------------------------------------------------
    def _ray(self, context, event):
        """View ray under the mouse."""
        return _pick_ray(self, context, event)

    def _pick(self, context, event):
        """World point under the cursor on the drawing plane, plus whether it snapped to the first point."""
        return _pick_point(self, context, event)

    ALLOW_AXIS = True
    axis = None
    snap = None  # (world point, kind) of the active snap, drawn as a small square

    def _ref(self):
        """Point the axis lock / distance snapping is measured from."""
        return self.pts[-1] if self.pts else None

    def _status(self, context):
        """Show the key help and the active axis lock in the status bar."""
        extra = f" | Axis: {self.axis}" if self.axis else ""
        context.workspace.status_text_set(self.HELP + extra)

    # lifecycle ----------------------------------------------------------------------
    def invoke(self, context, event):
        """Place the first point and start the modal drawing."""
        self.pts, self.plane, self.hover, self.at_first, self.axis = [], None, None, False, None
        self.hover, self.at_first = self._pick(context, event)
        if self.hover is None:
            self.report({"WARNING"}, "View is parallel to the drawing plane")
            return {"CANCELLED"}
        self.pts.append(self.hover.copy())
        self._add_handlers(context)
        context.workspace.status_text_set(self.HELP)
        context.window_manager.modal_handler_add(self)
        context.area.tag_redraw()
        return {"RUNNING_MODAL"}

    def _add_handlers(self, context):
        """Add the preview draw handlers and mark drawing as active."""
        global _drawing
        _drawing = True
        self.region, self.region_data = context.region, context.region_data
        self._handle = bpy.types.SpaceView3D.draw_handler_add(_draw_preview, (self,), "WINDOW", "POST_VIEW")
        self._handle_px = bpy.types.SpaceView3D.draw_handler_add(_draw_snap_marker, (self,), "WINDOW", "POST_PIXEL")

    def _end(self, context):
        """Remove the draw handlers and clear the status text."""
        global _drawing
        _drawing = False
        bpy.types.SpaceView3D.draw_handler_remove(self._handle, "WINDOW")
        bpy.types.SpaceView3D.draw_handler_remove(self._handle_px, "WINDOW")
        context.workspace.status_text_set(None)
        if context.area:
            context.area.tag_redraw()

    def modal(self, context, event):
        """Handle navigation, axis locks, mouse moves and clicks until the shape is finished or cancelled."""
        if (
            event.type in {"MIDDLEMOUSE", "WHEELUPMOUSE", "WHEELDOWNMOUSE", "TRACKPADPAN", "TRACKPADZOOM"}
            or event.type.startswith(("NDOF", "NUMPAD"))
            and event.type != "NUMPAD_ENTER"
        ):
            return {"PASS_THROUGH"}
        if event.type in {"X", "Y", "Z"} and event.value == "PRESS":
            self.axis = None if self.axis == event.type else event.type  # same key again releases the lock
            self._status(context)
            event_type = "MOUSEMOVE"
        else:
            event_type = event.type
        if event_type in {"MOUSEMOVE", "LEFT_CTRL", "RIGHT_CTRL"}:
            p, self.at_first = self._pick(context, event)
            if p is not None:
                self.hover = p
            context.area.tag_redraw()
            return {"RUNNING_MODAL"}
        if event.type == "ESC" and event.value == "PRESS":
            self._end(context)
            return {"CANCELLED"}
        if event.type == "BACK_SPACE" and event.value == "PRESS":
            if len(self.pts) > 1:
                self.pts.pop()
            else:
                self._end(context)
                return {"CANCELLED"}
            return {"RUNNING_MODAL"}
        if event.type == "LEFTMOUSE" and event.value == "PRESS":
            p, at_first = self._pick(context, event)
            if p is None:
                return {"RUNNING_MODAL"}
            if at_first:
                return self._finish(context)
            if not self.pts or (p - self.pts[-1]).length > 1e-6:
                self.pts.append(p.copy())
            return {"RUNNING_MODAL"}
        if event.type in {"RET", "NUMPAD_ENTER", "RIGHTMOUSE"} and event.value == "PRESS":
            return self._finish(context)
        return {"RUNNING_MODAL"}

    def _finish(self, context):
        """End the modal drawing and create the surface from the collected points."""
        self._end(context)
        assert self.plane is not None
        return self._create(context, self.pts, self.plane[1])

    def _create(self, context, pts, plane_normal):
        """Create one surface object from world points; wound counter-clockwise around plane_normal."""
        pts = list(pts)
        if len(pts) < 3:
            return {"CANCELLED"}
        newell = Vector((0.0, 0.0, 0.0))
        for a, b in zip(pts, pts[1:] + pts[:1]):
            newell += a.cross(b)
        if newell.length < 1e-9:
            self.report({"WARNING"}, "Degenerate polygon")
            return {"CANCELLED"}
        if newell.dot(plane_normal) < 0:  # wind counter-clockwise around the plane normal (facing the viewer)
            pts.reverse()
            newell.negate()
        stype = surface_type_from_normal(newell.normalized().z)
        name = unique_name(stype, {o.name for o in bpy.data.objects})
        me = bpy.data.meshes.new(name)
        me.from_pydata([tuple(p) for p in pts], [], [list(range(len(pts)))])
        me.update()
        ob = bpy.data.objects.new(name, me)
        auto_boundary = bool(getattr(self, "auto_boundary", False))
        if auto_boundary or getattr(self, "clone_to_loose", False):  # drawing aid: no surface type, never exported
            from .surface_ops import loose_collection

            loose_collection(create=True).objects.link(ob)
        else:
            context.collection.objects.link(ob)
            ob.zonal.surfaceType = stype
            sync_subsurface_displace(ob)
        for o in context.view_layer.objects.selected:
            o.select_set(False)
        ob.select_set(True)
        context.view_layer.objects.active = ob
        if auto_boundary:
            res = bpy.ops.object.zonal_project_loose(scope="SELECTED", surface_type="AUTO")
            if "FINISHED" not in res:
                self.report({"WARNING"}, "Auto Boundary: the rectangle does not lie on any surface")
        return {"FINISHED"}


class VIEW3D_OT_zonal_draw_rectangle(_DrawBase, bpy.types.Operator):
    """Draw a rectangular OpenStudio surface."""

    bl_idname = "view3d.zonal_draw_rectangle"
    bl_label = "Draw Rectangle Surface"
    bl_description = (
        "Click a corner, then drag/click the opposite corner to draw a rectangular OpenStudio surface. "
        "Width / Height > 0 (tool settings) fix that dimension; both fixed places it with one click"
    )
    bl_options = {"REGISTER", "UNDO"}

    HELP = "Draw Rectangle: move + LMB place opposite corner | Ctrl: snap to grid | RMB / Esc: cancel"
    ALLOW_AXIS = False  # a rectangle is already aligned to the plane's axes

    def _ref(self):
        """The first corner, as the reference point for snapping."""
        return Vector(self.origin)

    fixed_width: FloatProperty(
        name="Fixed Width",
        default=0.0,
        min=0.0,
        subtype="DISTANCE",
        unit="LENGTH",
        description="Fixed width (0 = set by dragging)",
    )
    fixed_height: FloatProperty(
        name="Fixed Height",
        default=0.0,
        min=0.0,
        subtype="DISTANCE",
        unit="LENGTH",
        description="Fixed height (0 = set by dragging)",
    )
    snap_increment: FloatProperty(
        name="Snap Increment",
        default=0.1,
        min=0.001,
        subtype="DISTANCE",
        unit="LENGTH",
        description="Grid step used while holding Ctrl",
    )
    clone_to_loose: BoolProperty(
        name="Clone to Loose Geometry",
        default=True,
        description="Move the drawn rectangle to the Loose Geometry collection (a drawing aid without surface type, never exported)",
    )
    auto_boundary: BoolProperty(
        name="Auto Boundary",
        default=True,
        description=(
            "Project the drawn rectangle onto the surfaces it lies on (Project Selected): the sub surface type is "
            "chosen automatically, Door when it touches the bottom edge of a wall, Skylight on a roof"
        ),
    )
    width: FloatProperty(name="Width", subtype="DISTANCE", unit="LENGTH", default=1.0)
    height: FloatProperty(name="Height", subtype="DISTANCE", unit="LENGTH", default=1.0)
    origin: FloatVectorProperty(size=3, options={"HIDDEN", "SKIP_SAVE"})
    axis_u: FloatVectorProperty(size=3, options={"HIDDEN", "SKIP_SAVE"})
    axis_v: FloatVectorProperty(size=3, options={"HIDDEN", "SKIP_SAVE"})

    def _corners(self, w, h):
        """The four corners of a `w` x `h` rectangle in the drawing plane."""
        o, u, v = Vector(self.origin), Vector(self.axis_u), Vector(self.axis_v)
        return [o, o + u * w, o + u * w + v * h, o + v * h]

    def _size_from(self, p):
        """Width/height for the opposite corner p: fixed scene values where > 0, otherwise dragged."""
        d = p - Vector(self.origin)
        w, h = d.dot(Vector(self.axis_u)), d.dot(Vector(self.axis_v))
        if self.fixed_w > 0:
            w = self.fixed_w * (-1.0 if w < 0 else 1.0)
        if self.fixed_h > 0:
            h = self.fixed_h * (-1.0 if h < 0 else 1.0)
        return w, h

    def invoke(self, context, event):
        """Pick the first corner; with both dimensions fixed the rectangle is created at once."""
        self.pts, self.plane, self.hover, self.at_first = [], None, None, False
        p, _ = self._pick(context, event)
        if p is None:
            self.report({"WARNING"}, "View is parallel to the drawing plane")
            return {"CANCELLED"}
        assert self.plane is not None
        n = self.plane[1]
        u = Vector((1.0, 0.0, 0.0)) if abs(n.z) > 0.9999 else Vector((0.0, 0.0, 1.0)).cross(n).normalized()
        v = n.cross(u).normalized()  # u x v == n
        self.origin, self.axis_u, self.axis_v = p, u, v
        self.fixed_w, self.fixed_h = max(self.fixed_width, 0.0), max(self.fixed_height, 0.0)
        if self.fixed_w > 0 and self.fixed_h > 0:
            self.width, self.height = self.fixed_w, self.fixed_h
            return self.execute(context)
        self.pts = self._corners(0.0, 0.0)
        self._add_handlers(context)
        context.workspace.status_text_set(self.HELP)
        context.window_manager.modal_handler_add(self)
        context.area.tag_redraw()
        return {"RUNNING_MODAL"}

    def modal(self, context, event):
        """Resize the preview with the mouse and create the rectangle on the second click."""
        if event.type in {"MIDDLEMOUSE", "WHEELUPMOUSE", "WHEELDOWNMOUSE", "TRACKPADPAN", "TRACKPADZOOM"}:
            return {"PASS_THROUGH"}
        if event.type == "MOUSEMOVE" or (event.type == "LEFTMOUSE" and event.value == "PRESS"):
            p, _ = self._pick(context, event)
            if p is None:
                return {"RUNNING_MODAL"}
            w, h = self._size_from(p)
            if event.type == "MOUSEMOVE":
                self.pts = self._corners(w, h)
                context.area.tag_redraw()
                return {"RUNNING_MODAL"}
            self._end(context)
            if abs(w) < 1e-6 or abs(h) < 1e-6:
                return {"CANCELLED"}
            self.width, self.height = w, h
            return self.execute(context)
        if event.type in {"ESC", "RIGHTMOUSE"} and event.value == "PRESS":
            self._end(context)
            return {"CANCELLED"}
        return {"RUNNING_MODAL"}

    def draw(self, context):  # redo panel: only the size is redoable; the tool settings live in the top bar
        """Redo panel with width and height."""
        self.layout.prop(self, "width")
        self.layout.prop(self, "height")

    def execute(self, context):  # also the redo path: width / height editable in the operator panel
        """Create the rectangle from the stored corner, axes and size (also used by redo)."""
        if not any(self.axis_u) or abs(self.width) < 1e-6 or abs(self.height) < 1e-6:
            return {"CANCELLED"}
        n = Vector(self.axis_u).cross(Vector(self.axis_v))
        return self._create(context, self._corners(self.width, self.height), n)


class ZONAL_WT_draw_rectangle(bpy.types.WorkSpaceTool):
    """Toolbar tool for drawing rectangular surfaces."""

    bl_space_type = "VIEW_3D"
    bl_context_mode = "OBJECT"
    bl_idname = "zonal.draw_rectangle"
    bl_label = "Draw Rectangle"
    bl_description = "Draw a rectangular OpenStudio surface with optional fixed width and height"
    bl_icon = "ops.mesh.primitive_plane_add_gizmo"
    bl_widget = None
    bl_keymap = (
        ("view3d.zonal_draw_rectangle", {"type": "LEFTMOUSE", "value": "PRESS"}, None),
        ("view3d.zonal_draw_hover", {"type": "MOUSEMOVE", "value": "ANY"}, None),
    )

    def draw_settings(context, layout, tool):
        """Show the tool settings in the tool header."""
        props = tool.operator_properties("view3d.zonal_draw_rectangle")
        for key in ("fixed_width", "fixed_height", "snap_increment", "clone_to_loose", "auto_boundary"):
            layout.prop(props, key)


@persistent
def _load_post(_dummy=None):
    """Forget the snap targets of the previous file."""
    global _scene_geo, _scene_geo_dirty
    _scene_geo, _scene_geo_dirty = None, True


CLASSES = (
    VIEW3D_OT_zonal_draw_hover,
    VIEW3D_OT_zonal_draw_rectangle,
)


def register():
    """Register the operators, the toolbar tool, the handlers and the hover timer."""
    for c in CLASSES:
        bpy.utils.register_class(c)
    ZONAL_WT_draw_rectangle.bl_icon = tool_icon("tool_draw_rectangle")
    try:
        bpy.utils.register_tool(ZONAL_WT_draw_rectangle, after={"builtin.primitive_cube_add"}, separator=True)
    except Exception:
        bpy.utils.register_tool(ZONAL_WT_draw_rectangle)
    if _geo_dirty_handler not in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.append(_geo_dirty_handler)
    if not bpy.app.timers.is_registered(_hover_watch):
        bpy.app.timers.register(_hover_watch, first_interval=1.0, persistent=True)
    if _load_post not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(_load_post)


def unregister():
    """Undo `register`."""
    if _load_post in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_load_post)
    if bpy.app.timers.is_registered(_hover_watch):
        bpy.app.timers.unregister(_hover_watch)
    if _geo_dirty_handler in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.remove(_geo_dirty_handler)
    bpy.utils.unregister_tool(ZONAL_WT_draw_rectangle)
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
