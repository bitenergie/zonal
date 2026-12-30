"""Preferences, the OpenStudio bindings they point to and the warnings of the last export / import (imports bpy)."""

from __future__ import annotations

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty, PointerProperty, StringProperty

from .icons import ik

ADDON_ID = __package__.rsplit(".", 1)[0]  # "zonal" or "bl_ext.<repo>.zonal"


def prefs():
    """The add-on preferences, None when the add-on is not installed as one (e.g. in tests)."""
    try:
        return bpy.context.preferences.addons[ADDON_ID].preferences
    except (KeyError, AttributeError):
        return None


LAST_MESSAGES: list[str] = []  # every warning of the last export / import ("Show Errors and Warnings")
REPORT_BANNER_MAX = 10


def report_messages(op, warnings) -> None:
    """Remember all warnings of an export / import and show the first few as status bar messages."""
    LAST_MESSAGES[:] = [str(w) for w in warnings]
    p = prefs()
    if p is not None and not p.show_warnings:
        return
    limit = p.warning_banner_max if p is not None else REPORT_BANNER_MAX
    for w in LAST_MESSAGES[:limit]:
        op.report({"WARNING"}, w)
    if len(LAST_MESSAGES) > limit:
        op.report({"WARNING"}, f"{len(LAST_MESSAGES) - limit} more: File > Show Errors and Warnings")


class SCENE_OT_zonal_show_warnings(bpy.types.Operator):
    """List every warning of the last OpenStudio export / import."""

    bl_idname = "scene.zonal_show_warnings"
    bl_label = "Show Errors and Warnings"
    bl_description = (
        "List every warning of the last OpenStudio export / import (also written to the text 'Zonal Report')"
    )

    def invoke(self, context, event):
        """Write the warnings to the text 'Zonal Report' and open the dialog."""
        text = bpy.data.texts.get("Zonal Report") or bpy.data.texts.new("Zonal Report")
        text.clear()
        text.write("\n".join(LAST_MESSAGES) if LAST_MESSAGES else "No warnings.")
        return context.window_manager.invoke_props_dialog(self, width=520)

    def execute(self, context):
        """Nothing to do: the dialog only shows information."""
        return {"FINISHED"}

    def draw(self, context):
        """Draw the first twenty warnings."""
        col = self.layout.column(align=True)
        if not LAST_MESSAGES:
            col.label(text="No warnings in the last export / import.", icon="CHECKMARK")
            return
        col.label(text=f"{len(LAST_MESSAGES)} warning(s):", icon="ERROR")
        for w in LAST_MESSAGES[:20]:
            col.label(text=w if len(w) < 90 else w[:87] + "...")
        if len(LAST_MESSAGES) > 20:
            col.label(text="... see the text 'Zonal Report'")


def _on_unit_system(self, context):
    """Switch the current scene's display units (the stored geometry stays in metres)."""
    us = context.scene.unit_settings
    if self.unit_system == "IP":
        us.system, us.length_unit = "IMPERIAL", "FEET"
    else:
        us.system, us.length_unit = "METRIC", "METERS"


def _on_measures_folder(self, context):
    """Look for measures again when their folder changes."""
    from .panels import measures

    measures.forget_measures()


def _on_path_changed(self, context):
    """Forget the cached backend status when the OpenStudio path changes."""
    global _status
    _status = None


# key: (name, tab that shows the panel by default, if any), in the order of the sidebar
SIDEBAR_PANELS = {
    "properties": ("Properties", "tab_zonal"),
    "library": ("Template & Library", "tab_data"),
    "mesh_tools": ("Mesh Tools", "tab_zonal"),
    "modeling": ("Modeling", "tab_zonal"),
    "render": ("Rendering", ""),  # also in the viewport shading popover
    "search": ("Surface Search", "tab_data"),
    "inspector": ("OpenStudio Inspector", "tab_zonal"),
    "hvac": ("HVAC Systems", "tab_zonal"),
    "results": ("Results", "tab_data"),
    "scripts": ("Scripts", "tab_data"),
}


def panel_shown(tab: str, key: str) -> bool:
    """Whether a sidebar panel is shown in the tab `tab_zonal` or `tab_data`."""
    p = prefs()
    return SIDEBAR_PANELS[key][1] == tab if p is None else getattr(getattr(p, tab), key)


def _on_tabs(self, context):
    """Redraw the sidebars when a panel is switched on or off."""
    for win in context.window_manager.windows:
        for area in win.screen.areas:
            if area.type == "VIEW_3D":
                area.tag_redraw()


def _tab_group(name: str, tab: str):
    """Property group with one checkbox per sidebar panel, set to the defaults of a tab."""
    props = {
        key: BoolProperty(
            name=label, default=default == tab, update=_on_tabs, description="Show the panel in this sidebar tab"
        )
        for key, (label, default) in SIDEBAR_PANELS.items()
    }
    return type(name, (bpy.types.PropertyGroup,), {"__annotations__": props})


ZonalTabPanels = _tab_group("ZonalTabPanels", "tab_zonal")
ZonalDataTabPanels = _tab_group("ZonalDataTabPanels", "tab_data")


class ZonalPreferences(bpy.types.AddonPreferences):
    """Preferences of the Zonal add-on."""

    bl_idname = ADDON_ID

    openstudio_path: StringProperty(
        name="OpenStudio Install",
        subtype="DIR_PATH",
        update=_on_path_changed,
        description="Only needed when the extension was installed without the bundled wheel: an OpenStudio install "
        "folder (contains Python/openstudio.py and bin/) whose Python version matches Blender's",
    )

    openstudio_app_path: StringProperty(
        name="OpenStudio Application",
        subtype="FILE_PATH",
        default="",
        description="OpenStudioApp executable used by 'Open in OpenStudioApplication'; the OpenStudio "
        "CLI next to it runs the measures (e.g. C:\\openstudioapplication-<version>\\bin\\OpenStudioApp.exe)",
    )
    measures_folder: StringProperty(
        name="Measures Folder",
        subtype="DIR_PATH",
        update=_on_measures_folder,
        description="Additional folder with OpenStudio measures. The folders OpenStudio/Measures and BCL in your user "
        "folder are always searched",
    )
    backup_active_file: BoolProperty(
        name="Back Up Before Measures",
        default=True,
        description="Save a copy of the .blend before a measure changes the active file: in the folder "
        "'zonal_backups' next to it, or in the temp folder when the file was never saved",
    )
    backup_keep: IntProperty(
        name="Backups to Keep",
        default=5,
        min=1,
        max=100,
        description="Older backups of the same .blend are deleted",
    )

    show_warnings: BoolProperty(
        name="Show Warnings After Export / Import",
        default=True,
        description="Report the translation warnings (first ten) in the status bar. "
        "All of them stay available through 'Show Errors and Warnings'",
    )
    ask_export_after_save: BoolProperty(
        name="Ask to Export After Saving",
        default=False,
        description="Open a dialog after every save of the .blend that repeats the last export of the scene, "
        "or exports to a file next to the .blend",
    )
    new_zone_for_space: BoolProperty(
        name="New Thermal Zone for Each New Space",
        default=True,
        description="Every space gets a thermal zone named like it: default of 'Create Spaces From Diagram', "
        "and on export for spaces that have none",
    )
    center_far_imports: BoolProperty(
        name="Center Far Away Imports",
        default=True,
        description="Import: move a model whose center is more than 1000 m from the origin to the origin (in plan, "
        "heights are kept). Turn off to keep the coordinates of the file, e.g. to import several files of one site",
    )
    auto_refresh_render: BoolProperty(
        name="Auto-Update Render Mode",
        default=True,
        description="While a render mode (colour by surface type, zone, ...) is on, re-colour the viewport "
        "automatically after every scene change. Turn off for very large scenes",
    )
    warning_banner_max: IntProperty(
        name="Warnings Shown in Status Bar",
        default=REPORT_BANNER_MAX,
        min=1,
        max=100,
        description="How many translation warnings are reported after an export / import (the rest stay in 'Show Errors and Warnings')",
    )
    snap_radius_px: FloatProperty(
        name="Snap Radius",
        default=14.0,
        min=2.0,
        max=60.0,
        subtype="PIXEL",
        description="Draw tools: pixel distance within which the cursor snaps to a vertex, midpoint or edge",
    )
    snap_max_edges: IntProperty(
        name="Snap Edge Budget",
        default=400_000,
        min=1000,
        description="Draw tools: maximum number of scene edges cached for snapping (objects beyond it are not snapped to)",
    )
    displace_offset: FloatProperty(
        name="Sub Surface Offset",
        default=0.08,
        min=0.0,
        unit="LENGTH",
        description="Viewport-only offset of sub surfaces along their normal (avoids z-fighting with the host surface). "
        "Applies to sub surfaces created or changed afterwards",
    )
    plane_fix_tol: FloatProperty(
        name="Out-of-Plane Tolerance",
        default=1e-4,
        min=0.0,
        precision=5,
        unit="LENGTH",
        description="Export: vertices further than this (metres) from the best-fit plane are projected onto it",
    )
    plane_warn_dist: FloatProperty(
        name="Out-of-Plane Warning Distance",
        default=0.0254,
        min=0.0,
        precision=4,
        unit="LENGTH",
        description="Export: projecting a vertex further than this (metres) is reported as a warning",
    )
    sub_plane_dist: FloatProperty(
        name="Sub Surface Plane Distance",
        default=0.05,
        min=0.0,
        precision=4,
        unit="LENGTH",
        description="Export: a sub surface within this distance (metres) of its base surface plane still belongs to it",
    )
    sub_parallel: FloatProperty(
        name="Sub Surface Parallel Limit",
        default=0.98,
        min=0.0,
        max=1.0,
        description="Export: minimum |cos| between sub surface and base surface normals for the relaxed parent search",
    )
    disable_user_scripts: BoolProperty(
        name="Disable OpenStudio Scripts",
        default=False,
        description="Hide the scripts and measures of the Scripts panel (they change the model)",
    )
    unit_system: EnumProperty(
        name="Unit System",
        items=[("SI", "SI", "Metric display units"), ("IP", "IP", "Imperial display units (feet, inches)")],
        default="SI",
        update=_on_unit_system,
        description="Display units of the current scene. Exported models are always SI",
    )

    tab_zonal: PointerProperty(type=ZonalTabPanels, name="Zonal")
    tab_data: PointerProperty(type=ZonalDataTabPanels, name="Zonal Data")

    def draw(self, context):
        """Draw the preferences, with collapsible groups for the sidebar, measures, draw tools and geometry repair."""
        self.layout.use_property_split = True
        self.layout.use_property_decorate = False
        self.layout.label(text="Zonal", **ik("logo"))
        self.layout.prop(self, "openstudio_path")
        self.layout.prop(self, "openstudio_app_path")
        self.layout.prop(self, "unit_system")
        self.layout.prop(self, "show_warnings")
        self.layout.prop(self, "ask_export_after_save")
        self.layout.prop(self, "new_zone_for_space")
        self.layout.prop(self, "center_far_imports")
        self.layout.prop(self, "auto_refresh_render")
        self.layout.prop(self, "warning_banner_max")
        self.layout.prop(self, "disable_user_scripts")
        header, body = self.layout.panel("zonal_prefs_sidebar", default_closed=True)
        header.label(text="Sidebar Panels")
        if body is not None:
            body.use_property_split = False
            row = body.row()
            for tab, label in (("tab_zonal", "Zonal"), ("tab_data", "Zonal Data")):
                col = row.column(align=True)
                col.label(text=label)
                for key in SIDEBAR_PANELS:
                    col.prop(getattr(self, tab), key)
        header, body = self.layout.panel("zonal_prefs_measures", default_closed=True)
        header.label(text="Measures")
        if body is not None:
            for key in ("measures_folder", "backup_active_file", "backup_keep"):
                body.prop(self, key)
        header, body = self.layout.panel("zonal_prefs_draw", default_closed=True)
        header.label(text="Draw Tools")
        if body is not None:
            for key in ("snap_radius_px", "snap_max_edges", "displace_offset"):
                body.prop(self, key)
        header, body = self.layout.panel("zonal_prefs_repair", default_closed=True)
        header.label(text="Geometry Repair on Export")
        if body is not None:
            for key in ("plane_fix_tol", "plane_warn_dist", "sub_plane_dist", "sub_parallel"):
                body.prop(self, key)
        ok, msg = backend_status()
        self.layout.label(text=msg, icon="CHECKMARK" if ok else "ERROR")


_status: tuple[bool, str] | None = None  # cached: panels redraw constantly


def load_openstudio():
    """The `openstudio` module: bundled wheel first, else the install set in the preferences."""
    from ..core.osm import openstudio_env

    p = prefs()
    return openstudio_env.load(bpy.path.abspath(p.openstudio_path) if p and p.openstudio_path else "")


def backend_status() -> tuple[bool, str]:
    """Whether OpenStudio can be loaded, with its version or the error message (cached)."""
    global _status
    if _status is None:
        try:
            _status = True, f"OpenStudio {load_openstudio().openStudioLongVersion()}"
        except ImportError as e:
            _status = False, str(e)
    return _status


CLASSES = (
    SCENE_OT_zonal_show_warnings,
    ZonalTabPanels,
    ZonalDataTabPanels,
    ZonalPreferences,
)


def register():
    """Register the classes."""
    for c in CLASSES:
        bpy.utils.register_class(c)


def unregister():
    """Unregister the classes."""
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
