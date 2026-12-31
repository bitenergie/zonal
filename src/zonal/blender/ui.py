"""Registration of all Blender parts of the add-on and the File menu entries (imports bpy)."""

from __future__ import annotations

import bpy

from . import icons, preferences, project_files, tabs
from .data import own_fields, session
from .edit import cleanup, cut_plane, draw_tool, mesh_tools, model_check, modeling, separate, storeys, surface_ops
from .hvac import check as hvac_check
from .hvac import curves as hvac_curves
from .hvac import menus as hvac_menus
from .hvac import nodes as hvac_nodes
from .hvac import ops as hvac_ops
from .hvac import panel as hvac_panel
from .hvac import ready_made as hvac_ready_made
from .hvac import results as hvac_results
from .hvac import schedules as hvac_schedules
from .hvac import schemes as hvac_schemes
from .hvac import tree as hvac_tree
from .hvac import upkeep as hvac_upkeep
from .hvac import zones as hvac_zones
from .io import exporters, importers, save_export
from .panels import (
    daylighting,
    extra_objects,
    inspector,
    main,
    measures,
    props,
    render_modes,
    results,
    scripts,
    search,
    sidebar,
    storey_list,
    text_templates,
)


def menu_func(self, context):
    """File > Export entry for .osm."""
    self.layout.operator(exporters.EXPORT_SCENE_OT_openstudio_osm.bl_idname, text="OpenStudio Model (.osm)")


def menu_func_import(self, context):
    """File > Import entry for .osm."""
    self.layout.operator(importers.IMPORT_SCENE_OT_openstudio_osm.bl_idname, text="OpenStudio Model (.osm)")


def menu_func_gltf(self, context):
    """File > Export entry for glTF."""
    self.layout.operator(exporters.EXPORT_SCENE_OT_openstudio_gltf.bl_idname, text="OpenStudio glTF (.glb)")


def menu_func_import_gltf(self, context):
    """File > Import entry for glTF."""
    self.layout.operator(importers.IMPORT_SCENE_OT_openstudio_gltf.bl_idname, text="OpenStudio glTF (.glb/.gltf)")


def menu_func_gbxml(self, context):
    """File > Export entry for gbXML."""
    self.layout.operator(exporters.EXPORT_SCENE_OT_openstudio_gbxml.bl_idname, text="gbXML (.xml) via OpenStudio")


def menu_func_import_gbxml(self, context):
    """File > Import entry for gbXML."""
    self.layout.operator(importers.IMPORT_SCENE_OT_openstudio_gbxml.bl_idname, text="gbXML (.xml) via OpenStudio")


def menu_func_sdd(self, context):
    """File > Export entry for SDD."""
    self.layout.operator(exporters.EXPORT_SCENE_OT_openstudio_sdd.bl_idname, text="SDD (.xml) via OpenStudio")


def menu_func_import_sdd(self, context):
    """File > Import entry for SDD."""
    self.layout.operator(importers.IMPORT_SCENE_OT_openstudio_sdd.bl_idname, text="SDD (.xml) via OpenStudio")


def menu_func_idf(self, context):
    """File > Export entry for IDF."""
    self.layout.operator(
        exporters.EXPORT_SCENE_OT_openstudio_idf.bl_idname, text="EnergyPlus IDF (.idf) via OpenStudio"
    )


def menu_func_import_idf(self, context):
    """File > Import entry for IDF."""
    self.layout.operator(
        importers.IMPORT_SCENE_OT_openstudio_idf.bl_idname, text="EnergyPlus IDF (.idf) via OpenStudio"
    )


MODULES = (  # in this order: panels appear in the order they are registered, and `props` registers `Object.zonal`
    preferences,
    exporters,
    importers,
    save_export,
    project_files,
    main,
    session,
    own_fields,
    props,
    extra_objects,
    surface_ops,
    mesh_tools,
    separate,
    sidebar,
    render_modes,
    modeling,
    storeys,
    cut_plane,
    model_check,
    cleanup,
    daylighting,
    search,
    inspector,
    hvac_tree,
    hvac_nodes,
    hvac_curves,
    hvac_schemes,
    hvac_schedules,
    hvac_menus,
    hvac_ops,
    hvac_zones,
    hvac_upkeep,
    hvac_check,
    hvac_ready_made,
    hvac_panel,
    hvac_results,
    results,
    scripts,
    measures,
    storey_list,
    text_templates,
    draw_tool,
)
EXPORT_MENU = (menu_func, menu_func_gbxml, menu_func_idf, menu_func_gltf, menu_func_sdd)
IMPORT_MENU = (
    menu_func_import_idf,
    menu_func_import_gltf,
    menu_func_import,
    menu_func_import_gbxml,
    menu_func_import_sdd,
)


def register():
    """Register every module and add the File menu entries."""
    for m in MODULES:
        m.register()
    tabs.register(MODULES)
    for f in EXPORT_MENU:
        bpy.types.TOPBAR_MT_file_export.append(f)
    for f in IMPORT_MENU:
        bpy.types.TOPBAR_MT_file_import.append(f)


def unregister():
    """Undo `register` and free the custom icons."""
    for f in IMPORT_MENU:
        bpy.types.TOPBAR_MT_file_import.remove(f)
    for f in EXPORT_MENU:
        bpy.types.TOPBAR_MT_file_export.remove(f)
    tabs.unregister()
    for m in reversed(MODULES):
        m.unregister()
    icons.unregister()
