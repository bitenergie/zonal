"""The two sidebar tabs: location and visibility of the panels, and their twins in the second tab (imports bpy)."""

from __future__ import annotations

import bpy

from . import preferences

_twins: list = []


class ZonalTab:
    """Panel mixin: location in the Zonal sidebar tab. Top-level panels are shown as chosen in the preferences."""

    bl_space_type, bl_region_type, bl_category = "VIEW_3D", "UI", "Zonal"
    tab = "tab_zonal"  # the list of the preferences that belongs to the tab
    tab_key = ""  # key in `preferences.SIDEBAR_PANELS`; only top-level panels, sub panels follow their parent

    @classmethod
    def in_tab(cls):
        """Whether the preferences show the panel in its tab."""
        return not cls.tab_key or preferences.panel_shown(cls.tab, cls.tab_key)

    @classmethod
    def poll(cls, context):
        """Only in the tab chosen in the preferences; a panel with its own `poll` must ask `in_tab` itself."""
        return cls.in_tab()


def _twin(cls):
    """A copy of a sidebar panel for the tab Zonal Data.

    No subclass: Blender loses the class of a registered panel when a subclass of it is registered. So the methods of
    the panels cannot use `super()`.
    """
    own = {k: v for k, v in vars(cls).items() if k not in ("bl_rna", "__dict__", "__weakref__")}
    attrs = {"bl_idname": f"{cls.bl_idname}_data", "bl_category": "Zonal Data", "tab": "tab_data"}
    if parent := getattr(cls, "bl_parent_id", ""):
        attrs["bl_parent_id"] = f"{parent}_data"
    return type(attrs["bl_idname"], cls.__bases__, own | attrs)


def sidebar_panels(modules) -> list:
    """The sidebar panels of the modules in the order they are registered (parents first)."""
    classes = [c for m in modules for c in getattr(m, "CLASSES_TO_REGISTER", None) or getattr(m, "CLASSES", ())]
    return [c for c in classes if issubclass(c, ZonalTab)]


def register(modules):
    """Register the twins of all sidebar panels of the modules."""
    for c in sidebar_panels(modules):
        twin = _twin(c)
        bpy.utils.register_class(twin)
        _twins.append(twin)


def unregister():
    """Unregister the twins (before the panels they are made from)."""
    while _twins:
        bpy.utils.unregister_class(_twins.pop())
