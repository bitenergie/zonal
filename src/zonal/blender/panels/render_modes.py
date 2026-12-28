"""Render modes: colour the viewport by OpenStudio data, with an editable legend (imports bpy)."""

from __future__ import annotations

import bpy
from bpy.app.handlers import persistent
from bpy.props import CollectionProperty, EnumProperty, FloatVectorProperty, StringProperty

from ...core.tools_core import surface_type_from_normal
from .. import preferences
from ..data.surface_data import surface_type
from ..icons import PanelIcon, ik
from ..tabs import ZonalTab

SURFACE_COLORS = {
    "Wall": (0.95, 0.85, 0.45),
    "Floor": (0.60, 0.35, 0.25),
    "RoofCeiling": (0.75, 0.25, 0.25),
    "FixedWindow": (0.55, 0.80, 0.95),
    "OperableWindow": (0.55, 0.80, 0.95),
    "Skylight": (0.55, 0.80, 0.95),
    "Door": (0.75, 0.60, 0.35),
    "GlassDoor": (0.55, 0.80, 0.95),
    "OverheadDoor": (0.75, 0.60, 0.35),
    "TubularDaylightDome": (0.55, 0.80, 0.95),
    "TubularDaylightDiffuser": (0.55, 0.80, 0.95),
    "SiteShading": (0.55, 0.40, 0.70),
    "BuildingShading": (0.55, 0.40, 0.70),
    "SpaceShading": (0.55, 0.40, 0.70),
    "InteriorPartitionSurface": (0.65, 0.65, 0.65),
}
BOUNDARY_COLORS = {
    "Outdoors": (0.45, 0.70, 0.95),
    "Ground": (0.55, 0.40, 0.25),
    "Surface": (0.45, 0.80, 0.45),
    "Adiabatic": (0.70, 0.70, 0.70),
    "Foundation": (0.50, 0.30, 0.20),
}
GREY = (0.8, 0.8, 0.8)


def _surface_type_of(ob) -> str:
    """The object's `surfaceType`, else the type guessed from its first face, "" for an empty mesh."""
    t = surface_type(ob)
    if t in SURFACE_COLORS:
        return t
    if ob.data.polygons:
        return surface_type_from_normal((ob.matrix_world.to_3x3() @ ob.data.polygons[0].normal).normalized().z)
    return ""


def name_color(name: str) -> tuple[float, float, float]:
    """Stable, well-separated colour for a name (golden-ratio hue from a CRC of the name)."""
    import colorsys
    import zlib

    if not name:
        return GREY
    h = (zlib.crc32(name.encode("utf-8")) * 0.6180339887) % 1.0
    return colorsys.hsv_to_rgb(h, 0.55, 0.95)


def _normal_color(ob):
    """Colour encoding the world normal of the first face (XYZ as RGB)."""
    if not ob.data.polygons:
        return GREY
    n = (ob.matrix_world.to_3x3() @ ob.data.polygons[0].normal).normalized()
    return (n.x * 0.5 + 0.5, n.y * 0.5 + 0.5, n.z * 0.5 + 0.5)


def _name_for_mode(scene, ob, mode: str) -> str:
    """Construction / zone / space type / story name of an object (space attributes: from its space)."""
    key = {
        "CONSTRUCTION": "constructionName",
        "ZONE": "thermalZoneName",
        "SPACE_TYPE": "spaceTypeName",
        "STORY": "buildingStoryName",
    }[mode]
    return getattr(ob.zonal, key)


NAME_MODES = ("CONSTRUCTION", "ZONE", "SPACE_TYPE", "STORY")
_legend_busy = False  # True while the legend collection is rebuilt (its colour update must not write overrides)


def _legend_changed(self, context):
    """A swatch of the legend was edited: remember it as an override of that name and re-colour (no legend rebuild)."""
    if _legend_busy:
        return
    sc = context.scene
    for o in sc.zonal_color_overrides:
        if o.mode == self.mode and o.name == self.name:
            o.color = self.color
            break
    else:
        o = sc.zonal_color_overrides.add()
        o.mode, o.name, o.color = self.mode, self.name, self.color
    apply_render_mode(sc, self.mode, rebuild_legend=False)


class ZonalLegendItem(bpy.types.PropertyGroup):
    """One entry of the render mode legend: a label and its colour."""

    name: StringProperty()
    mode: StringProperty()
    color: FloatVectorProperty(
        subtype="COLOR", size=3, min=0.0, max=1.0, default=(0.8, 0.8, 0.8), update=_legend_changed
    )


class ZonalColorOverride(bpy.types.PropertyGroup):
    """A user-edited colour of one name in one render mode (no update callback)."""

    name: StringProperty()
    mode: StringProperty()
    color: FloatVectorProperty(subtype="COLOR", size=3, min=0.0, max=1.0, default=(0.8, 0.8, 0.8))


def apply_render_mode(scene: bpy.types.Scene, mode: str, rebuild_legend: bool = True) -> None:
    """Set the object colours for a render mode and update the legend.

    Args:
        scene: Scene whose mesh objects are coloured.
        mode: Render mode identifier; "OFF" resets the colours.
        rebuild_legend: Refill the legend (False while the user edits a legend colour).
    """
    global _legend_busy
    overrides = {o.name: tuple(o.color) for o in getattr(scene, "zonal_color_overrides", ()) if o.mode == mode}
    legend: dict[str, tuple] = {}
    for ob in scene.objects:
        if ob.type != "MESH":
            continue
        label = ""
        if mode == "SURFACE_TYPE":
            label = _surface_type_of(ob)
            rgb = SURFACE_COLORS.get(label, GREY)
        elif mode == "BOUNDARY":
            v = ob.zonal.outsideBoundaryCondition
            label = v if v in BOUNDARY_COLORS else ""
            rgb = BOUNDARY_COLORS.get(label, GREY)
        elif mode == "NORMAL":
            rgb = _normal_color(ob)
        elif mode in NAME_MODES:
            label = _name_for_mode(scene, ob, mode)
            rgb = name_color(label)
        else:
            rgb = (1.0, 1.0, 1.0)
        if label:
            rgb = overrides.get(label, rgb)
            legend[label] = rgb
        new = (*rgb, 1.0)
        if any(abs(a - b) > 1e-6 for a, b in zip(ob.color, new)):  # unchanged writes would re-trigger the depsgraph
            ob.color = new
    if rebuild_legend and hasattr(scene, "zonal_legend"):
        cur = {i.name: tuple(i.color) for i in scene.zonal_legend}
        if (
            cur.keys() == legend.keys()
            and all(all(abs(a - b) < 1e-6 for a, b in zip(cur[k], legend[k])) for k in cur)
            and all(i.mode == mode for i in scene.zonal_legend)
        ):
            return
        _legend_busy = True
        try:
            scene.zonal_legend.clear()
            for label in sorted(legend):
                item = scene.zonal_legend.add()
                item.name, item.mode, item.color = label, mode, legend[label]
        finally:
            _legend_busy = False


# Live colouring: while a render mode is on, edits of surfaceType / outsideBoundaryCondition made through the
# zonal_<key> proxies (UI or Python) re-colour the scene via the message bus. Subscriptions die on file load.
_live_mode = "OFF"
_msgbus_owner = object()


def _on_zonal_prop_changed():
    """msgbus callback: recolour when a render mode is live."""
    if _live_mode != "OFF":
        apply_render_mode(bpy.context.scene, _live_mode)


_refresh_pending = False


def _refresh_live():
    """Timer callback that reapplies the live render mode."""
    global _refresh_pending
    _refresh_pending = False
    if _live_mode != "OFF":
        try:
            apply_render_mode(bpy.context.scene, _live_mode)
        except Exception:
            pass


def _live_depsgraph_handler(scene, depsgraph=None):
    """Keep an active render mode up to date after any scene change (new/renamed/edited objects, properties).

    Debounced through a timer; apply_render_mode only writes colours that changed, so it does not loop."""
    global _refresh_pending
    if _live_mode == "OFF" or _refresh_pending:
        return
    p = preferences.prefs()
    if p is not None and not p.auto_refresh_render:
        return
    _refresh_pending = True
    bpy.app.timers.register(_refresh_live, first_interval=0.2)


def _subscribe_msgbus():
    """Watch the properties that affect render mode colours."""
    from ..data.surface_data import ZonalSurface

    for key in (
        "surfaceType",
        "outsideBoundaryCondition",
        "constructionName",
        "thermalZoneName",
        "spaceTypeName",
        "buildingStoryName",
    ):
        bpy.msgbus.subscribe_rna(key=(ZonalSurface, key), owner=_msgbus_owner, args=(), notify=_on_zonal_prop_changed)


@persistent
def _load_post(_dummy=None):
    """Reset the render mode after a file load and subscribe again."""
    global _live_mode
    _live_mode = "OFF"  # file-load cleared the subscriptions; modes are not saved with the file
    _subscribe_msgbus()


class VIEW3D_OT_zonal_render_mode(bpy.types.Operator):
    """Colour objects in the viewport by OpenStudio data."""

    bl_idname = "view3d.zonal_render_mode"
    bl_label = "Render Mode"
    bl_description = "Colour objects in the viewport by OpenStudio data (writes Object > Viewport Display > Color)"
    bl_options = {"REGISTER", "UNDO"}

    mode: EnumProperty(
        items=[
            ("SURFACE_TYPE", "By Surface Type", ""),
            ("BOUNDARY", "By Boundary Condition", ""),
            ("NORMAL", "By Normal", ""),
            ("CONSTRUCTION", "By Construction", ""),
            ("ZONE", "By Thermal Zone", ""),
            ("SPACE_TYPE", "By Space Type", ""),
            ("STORY", "By Building Story", ""),
            ("OFF", "Off", ""),
        ]
    )

    @classmethod
    def description(cls, context, properties):
        """Tooltip of the chosen mode."""
        return {
            "SURFACE_TYPE": "Colour by surface type",
            "BOUNDARY": "Colour by boundary condition",
            "NORMAL": "Colour by surface normal direction (XYZ = RGB)",
            "CONSTRUCTION": "Colour by construction",
            "ZONE": "Colour by thermal zone",
            "SPACE_TYPE": "Colour by space type",
            "STORY": "Colour by building story",
            "OFF": "Reset viewport colours",
        }.get(properties.mode, cls.bl_description)

    def execute(self, context):
        """Apply the mode and switch the viewport to object colours."""
        global _live_mode
        apply_render_mode(context.scene, self.mode)
        _live_mode = self.mode
        sd = context.space_data
        if sd is not None and sd.type == "VIEW_3D":
            sd.shading.color_type = "MATERIAL" if self.mode == "OFF" else "OBJECT"
        return {"FINISHED"}


RENDER_MODES = (
    ("SURFACE_TYPE", "Surface Type", "MATERIAL"),
    ("BOUNDARY", "Boundary Condition", "SELECT_INTERSECT"),
    ("NORMAL", "Normal", "ORIENTATION_NORMAL"),
    ("CONSTRUCTION", "Construction", "MOD_BUILD"),
    ("ZONE", "Thermal Zone", "GROUP"),
    ("SPACE_TYPE", "Space Type", "OUTLINER_COLLECTION"),
    ("STORY", "Building Story", "SORTSIZE"),
    ("OFF", "Off", "LOOP_BACK"),
)


def draw_render_buttons(layout):
    """Render mode buttons (grid)."""
    grid = layout.grid_flow(row_major=True, columns=2, even_columns=True, even_rows=True, align=True)
    for mode, label, icon in RENDER_MODES:
        grid.operator(
            "view3d.zonal_render_mode",
            text=label,
            depress=(mode == _live_mode),
            **ik(f"model_render_{mode.lower()}", icon),
        ).mode = mode


def has_legend(context) -> bool:
    """Whether a render mode is active and has legend entries."""
    return _live_mode != "OFF" and bool(len(getattr(context.scene, "zonal_legend", ())))


def draw_render_legend(layout, context):
    """Editable swatches of the active mode's legend + reset."""
    layout.use_property_split = True
    layout.use_property_decorate = False
    col = layout.column(align=True)
    for item in context.scene.zonal_legend:
        if item.mode == _live_mode:
            col.prop(item, "color", text=item.name)
    if any(o.mode == _live_mode for o in context.scene.zonal_color_overrides):
        layout.operator("view3d.zonal_reset_legend_colors", **ik("reset", "LOOP_BACK"))


def draw_render_modes(layout, context):
    """Buttons + legend of the active mode in one layout (viewport shading popover)."""
    draw_render_buttons(layout)
    if has_legend(context):
        layout.separator(type="LINE")
        draw_render_legend(layout, context)


class VIEW3D_OT_zonal_reset_legend_colors(bpy.types.Operator):
    """Forget the edited colours of the active render mode."""

    bl_idname = "view3d.zonal_reset_legend_colors"
    bl_label = "Reset Colors"
    bl_description = "Forget the edited colors of the active render mode"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        """Remove the colour overrides of the live mode and recolour."""
        ov = context.scene.zonal_color_overrides
        for i in reversed(range(len(ov))):
            if ov[i].mode == _live_mode:
                ov.remove(i)
        apply_render_mode(context.scene, _live_mode)
        return {"FINISHED"}


class VIEW3D_PT_zonal_render(PanelIcon, ZonalTab, bpy.types.Panel):
    """Viewport render modes."""

    zonal_icon = "panel_render"
    bl_label = "Rendering"
    bl_idname = "VIEW3D_PT_zonal_render"
    tab_key = "render"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        """Draw the render mode buttons."""
        draw_render_buttons(self.layout)


class VIEW3D_PT_zonal_render_colors(ZonalTab, bpy.types.Panel):
    """Legend of the active render mode."""

    bl_label = "Colors"
    bl_idname = "VIEW3D_PT_zonal_render_colors"
    bl_parent_id = "VIEW3D_PT_zonal_render"

    @classmethod
    def poll(cls, context):
        """Only while there is a legend."""
        return has_legend(context)

    def draw(self, context):
        """Draw the editable legend."""
        draw_render_legend(self.layout, context)


class VIEW3D_PT_zonal_shading(bpy.types.Panel):
    """Own section in the header's shading popover (next to Lighting / Color / Options)."""

    bl_space_type, bl_region_type = "VIEW_3D", "HEADER"
    bl_parent_id = "VIEW3D_PT_shading"
    bl_label = "Zonal"
    bl_idname = "VIEW3D_PT_zonal_shading"

    def draw_header(self, context):
        """Draw the panel icon."""
        self.layout.label(**ik("panel_render"))

    def draw(self, context):
        """Draw the render modes."""
        draw_render_modes(self.layout, context)


CLASSES = (
    ZonalLegendItem,
    ZonalColorOverride,
    VIEW3D_OT_zonal_render_mode,
    VIEW3D_OT_zonal_reset_legend_colors,
    VIEW3D_PT_zonal_render,
    VIEW3D_PT_zonal_render_colors,
    VIEW3D_PT_zonal_shading,
)


def register():
    """Register the classes, the legend properties and the handlers that keep a render mode up to date."""
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.Scene.zonal_legend = CollectionProperty(type=ZonalLegendItem)
    bpy.types.Scene.zonal_color_overrides = CollectionProperty(type=ZonalColorOverride)
    if _live_depsgraph_handler not in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.append(_live_depsgraph_handler)
    _subscribe_msgbus()
    if _load_post not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(_load_post)


def unregister():
    """Undo `register`."""
    bpy.msgbus.clear_by_owner(_msgbus_owner)
    if _load_post in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_load_post)
    if _live_depsgraph_handler in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.remove(_live_depsgraph_handler)
    del bpy.types.Scene.zonal_color_overrides
    del bpy.types.Scene.zonal_legend
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
