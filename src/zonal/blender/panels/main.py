"""Zonal panels of the Properties editor (object and scene) with the import / export menus (imports bpy)."""

from __future__ import annotations

import bpy
from bpy.props import StringProperty

from .. import preferences
from ..data import surface_data
from ..icons import PanelIcon, ik

OBJECT_FIELDS = (
    ("surfaceType", "Surface Type"),
    ("spaceName", "Space"),
    ("thermalZoneName", "Thermal Zone"),
    ("spaceTypeName", "Space Type"),
    ("buildingStoryName", "Building Story"),
    ("buildingUnitName", "Building Unit"),
    ("constructionName", "Construction"),
    ("constructionSetName", "Construction Set"),
    ("outsideBoundaryCondition", "Boundary Condition"),
    ("outsideBoundaryConditionObjectName", "Adjacent Object"),
    ("sunExposure", "Sun Exposure"),
    ("windExposure", "Wind Exposure"),
    ("surfaceName", "Parent Surface (sub surfaces)"),
)


class OBJECT_OT_zonal_set_prop(bpy.types.Operator):
    """Set an OpenStudio property on the selected objects."""

    bl_idname = "object.zonal_set_prop"
    bl_label = "Set OpenStudio Property"
    bl_options = {"REGISTER", "UNDO"}
    key: StringProperty()
    value: StringProperty()

    def execute(self, context):
        """Set the property where it is stored: the collection, the space store or the object."""
        from .inspector import SPACE_ATTR_FIELD, set_space_attr
        from .props import assign_space

        for ob in context.selected_objects or [context.object]:
            if not ob or ob.type != "MESH":
                continue
            if self.key == "spaceName" and self.value:  # the space of a surface is its collection
                assign_space(ob, self.value)
            elif self.key in SPACE_ATTR_FIELD:  # one value for the whole space
                set_space_attr(context.scene, ob, self.key, self.value)
            elif not surface_data.set_value(ob, self.key, self.value):
                ob[self.key] = self.value  # not an Object.zonal field: a plain extra
        return {"FINISHED"}


class OBJECT_PT_zonal(PanelIcon, bpy.types.Panel):
    """OpenStudio properties of the active mesh object."""

    zonal_icon = "panel_zonal"
    bl_label = "Zonal"
    bl_space_type, bl_region_type, bl_context = "PROPERTIES", "WINDOW", "object"

    @classmethod
    def poll(cls, context):
        """Only for mesh objects."""
        return context.object is not None and context.object.type == "MESH"

    def draw(self, context):
        """Draw the object's property fields."""
        from .props import draw_object_fields

        draw_object_fields(self.layout, context, context.object)


class SCENE_PT_zonal(PanelIcon, bpy.types.Panel):
    """Import, export and tools of the add-on."""

    zonal_icon = "panel_zonal"
    bl_label = "Zonal"
    bl_space_type, bl_region_type, bl_context = "PROPERTIES", "WINDOW", "scene"

    def draw(self, context):
        """Draw the export / import buttons and the tools group."""
        self.layout.use_property_split = True
        self.layout.use_property_decorate = False
        col = self.layout.column()
        ok, msg = preferences.backend_status()
        if not ok:  # the version line is gone; still surface a missing backend
            col.label(text=msg, icon="ERROR")
            col.separator()
        main = col.row(align=True)
        main.scale_y = 1.3
        main.operator("export_scene.openstudio_osm", text="Export .osm", **ik("file_export", "EXPORT"))
        main.menu("SCENE_MT_zonal_export", text="", icon="DOWNARROW_HLT")
        row = col.row(align=True)
        row.operator("import_scene.openstudio_osm", text="Import .osm", **ik("file_import", "IMPORT"))
        row.menu("SCENE_MT_zonal_import", text="", icon="DOWNARROW_HLT")
        header, body = self.layout.panel("zonal_scene_tools", default_closed=True)
        header.label(text="Tools")
        if body is not None:
            body.operator("scene.zonal_open_in_app", **ik("open_app", "WINDOW"))
            body.operator("scene.zonal_show_warnings", **ik("show_warnings", "ERROR"))


_FORMATS = (
    ("osm", "OpenStudio Model (.osm)"),
    ("gbxml", "gbXML (.xml)"),
    ("idf", "EnergyPlus (.idf)"),
    ("sdd", "SDD (.xml)"),
    ("gltf", "OpenStudio glTF"),
)


class SCENE_MT_zonal_import(bpy.types.Menu):
    """Import a file in one of the supported formats."""

    bl_label = "Import"

    def draw(self, context):
        """One entry per format."""
        for key, label in _FORMATS:
            self.layout.operator(f"import_scene.openstudio_{key}", text=label, **ik("file_import", "IMPORT"))


class SCENE_MT_zonal_export(bpy.types.Menu):
    """Export the scene in one of the supported formats."""

    bl_label = "Export"

    def draw(self, context):
        """One entry per format."""
        for key, label in _FORMATS:
            self.layout.operator(f"export_scene.openstudio_{key}", text=label, **ik("file_export", "EXPORT"))


class SCENE_OT_zonal_init_props(bpy.types.Operator):
    """Add the OpenStudio custom properties to the scene."""

    bl_idname = "scene.zonal_init_props"
    bl_label = "Add OpenStudio scene properties"

    def execute(self, context):
        """Set the north axis to 0."""
        context.scene["northAxis"] = 0.0
        return {"FINISHED"}


CLASSES = (
    OBJECT_OT_zonal_set_prop,
    OBJECT_PT_zonal,
    SCENE_PT_zonal,
    SCENE_MT_zonal_import,
    SCENE_MT_zonal_export,
    SCENE_OT_zonal_init_props,
)


def register():
    """Register the classes."""
    for c in CLASSES:
        bpy.utils.register_class(c)


def unregister():
    """Unregister the classes."""
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
