"""Zonal: building energy modeling for Blender, exports the scene to an OpenStudio model (.osm).

Pipeline: `blender.data.scene` reads the evaluated meshes and custom properties (following the OpenStudio glTF
`extras` schema) -> `core.osm.osm_builder` (openstudio python bindings) -> `.osm`.

The package is importable without bpy: `blender.ui` is only imported on register.
"""

bl_info = {
    "name": "Zonal",
    "author": "Marco Conte",
    "version": (0, 1, 0),
    "blender": (5, 0, 0),
    "location": "File > Export > OpenStudio Model (.osm)",
    "description": "Export Blender geometry to an OpenStudio .osm via the OpenStudio glTF schema",
    "category": "Import-Export",
}

__version__ = "0.1.0-beta.6"


def register():
    """Register the add-on with Blender (the bpy modules are imported lazily so the package imports without them)."""
    from . import i18n
    from .blender import ui as blender_ui

    i18n.register()
    blender_ui.register()


def unregister():
    """Unregister the add-on from Blender."""
    from . import i18n
    from .blender import ui as blender_ui

    blender_ui.unregister()
    i18n.unregister()
