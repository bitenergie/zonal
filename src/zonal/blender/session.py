"""Session state derived from the scene: `WindowManager.zonal` (imports bpy).

Lists that are rebuilt from the scene (the Inspector hierarchy, the hits of the last Surface Search) live on the
window manager: they are not written to the .blend file and do not fill the undo stack.
"""

from __future__ import annotations

import bpy
from bpy.props import BoolProperty, CollectionProperty, IntProperty, PointerProperty, StringProperty


class ZonalTreeRow(bpy.types.PropertyGroup):
    """One row of the hierarchy: `name` = object name, `kind` = Inspector type ("" = group header)."""

    kind: StringProperty()
    label: StringProperty()
    depth: IntProperty()
    expandable: BoolProperty()
    expanded: BoolProperty(default=True)


class ZonalSearchHit(bpy.types.PropertyGroup):
    """Name of one object found by the search (`name`)."""


def _tree_picked(self, context):
    from .inspector import tree_picked

    tree_picked(self, context)


def _hit_picked(self, context):
    from .search import hit_picked

    hit_picked(self, context)


class ZonalSession(bpy.types.PropertyGroup):
    """Rebuilt lists of the Zonal panels (never saved)."""

    tree: CollectionProperty(type=ZonalTreeRow)
    tree_index: IntProperty(default=-1, update=_tree_picked)
    tree_key: StringProperty()  # "<scene>:<object count>" at the last rebuild
    hits: CollectionProperty(type=ZonalSearchHit)
    hit_index: IntProperty(default=-1, update=_hit_picked)
    hits_scene: StringProperty()  # the scene the hits were found in


def state(context=None) -> ZonalSession:
    """The session state of the window manager."""
    return (context or bpy.context).window_manager.zonal


CLASSES = (ZonalTreeRow, ZonalSearchHit, ZonalSession)


def register():
    """Register the classes and `WindowManager.zonal`."""
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.WindowManager.zonal = PointerProperty(type=ZonalSession)


def unregister():
    """Undo `register`."""
    del bpy.types.WindowManager.zonal
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
