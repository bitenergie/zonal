"""Session state derived from the scene: `WindowManager.zonal` (imports bpy).

Lists that are rebuilt from the scene (the Inspector hierarchy, the hits of the last Surface Search, the
problems found by Check Model) live on the window manager: they are not written to the .blend file and do not fill the undo stack.
"""

from __future__ import annotations

import bpy
from bpy.props import (
    BoolProperty,
    CollectionProperty,
    EnumProperty,
    FloatProperty,
    IntProperty,
    PointerProperty,
    StringProperty,
)


class ZonalTreeRow(bpy.types.PropertyGroup):
    """One row of the hierarchy: `name` = object name, `kind` = Inspector type ("" = group header)."""

    kind: StringProperty()
    label: StringProperty()
    depth: IntProperty()
    expandable: BoolProperty()
    expanded: BoolProperty(default=True)


class ZonalSearchHit(bpy.types.PropertyGroup):
    """Name of one object found by the search (`name`)."""


class ZonalFinding(bpy.types.PropertyGroup):
    """One problem: `name` = the room; sizes in m² or m."""

    kind: EnumProperty(
        name="Problem",
        items=[
            (
                "MULTI_FACE",
                "Mesh With Several Faces",
                (
                    "The checks of the rooms skip it, and the export sets the type of each face by its tilt. "
                    "Use Separate Faces"
                ),
            ),
            ("NO_LEVEL", "No Floor and No Roof", "The room has walls only"),
            (
                "ROOF_MISSING",
                "Roof Missing",
                "Part of the floor has no roof or ceiling above it. Rebuild Rooms can close the room",
            ),
            (
                "FLOOR_MISSING",
                "Floor Missing",
                "Part of the roof or ceiling has no floor below it. Rebuild Rooms can close the room",
            ),
            (
                "WALL_MISSING",
                "Wall Missing",
                "Floor edges without a wall within the gap distance. Rebuild Rooms can close the room",
            ),
            (
                "FLOOR_GAPS",
                "Gaps in the Floor",
                "The floor pieces have narrow gaps between them, often below walls. Rebuild Rooms closes them",
            ),
            (
                "WALL_OFFSET",
                "Walls Beside the Floor Edge",
                "Floor and walls end on different faces of a thick wall. Close Roof Gaps or Rebuild Rooms joins them",
            ),
            (
                "WRONG_SIDE",
                "Facing the Wrong Way",
                "Floors that face up, or roofs and ceilings that face down. Flip their normals",
            ),
            (
                "DOUBLED",
                "Surfaces on Top of Each Other",
                "The room has two surfaces in the same place, so its area counts twice. Delete one, or use Rebuild Rooms",
            ),
            ("OVERLAP", "Rooms Overlap", "Two rooms take up the same place: one of them is too large or doubled"),
            (
                "FLOOR_AREA",
                "Floor Area Differs",
                "The floor area is not the one of the room in the gbXML file (more than 10% apart)",
            ),
            (
                "UNMATCHED",
                "Neighbors Not Matched",
                "Surfaces of two rooms face each other but are not matched. Use Surface Matching",
            ),
            (
                "PARTNER",
                "Matched Surfaces Do Not Fit",
                "The two surfaces differ in size, or only one refers to the other. Unmatch and match them again",
            ),
            (
                "OPENING_PARTNER",
                "Opening Without Partner",
                "A window or door in an interior surface needs one on the other side, and none in an exterior surface",
            ),
            (
                "OPENING_WALL",
                "Opening Does Not Fit Its Wall",
                "The window or door has no wall, reaches beyond it or covers more than all of it",
            ),
            (
                "SAME_ROOM",
                "Same Room on Both Sides",
                "The gbXML file has this room on both sides: imported as Adiabatic. Set Outdoors for an outer surface",
            ),
            ("BUILD_FAILED", "Check Stopped", "OpenStudio could not check the model. The other problems still count"),
            (
                "NOT_CLOSED",
                "Room May Be Open",
                (
                    "OpenStudio finds edges without a neighboring surface, so EnergyPlus may not find the volume. "
                    "Close Roof Gaps or Rebuild Rooms can close the room"
                ),
            ),
            (
                "FLIPPED",
                "Surface Faces Into the Room",
                "The sun would reach it from the wrong side. Flip its normals in Edit Mode",
            ),
            (
                "CORNERS",
                "Matched Surfaces With Different Corners",
                (
                    "EnergyPlus stops if two matched surfaces differ in their number of corners. "
                    "Unmatch them and use Intersect"
                ),
            ),
            (
                "NO_ZONE",
                "No Thermal Zone",
                (
                    "EnergyPlus leaves out rooms without a thermal zone. "
                    "Use Zone per Space or Set Attributes for Selected Spaces"
                ),
            ),
            (
                "NO_STOREY",
                "No Building Story",
                (
                    "OpenStudio writes no room without a building story to an SDD file. "
                    "Use Set Attributes for Selected Spaces or the script Assign Building Stories"
                ),
            ),
            (
                "NO_CONSTRUCTION",
                "No Construction",
                (
                    "EnergyPlus and valid gbXML files need one for every surface. "
                    "Set a construction, or load a template with a default construction set"
                ),
            ),
            (
                "NO_LAYERS",
                "Construction Without Layers",
                (
                    "The construction is only a name, and EnergyPlus stops without its materials. "
                    "Load a template that has it, or add layers in the OpenStudio Inspector"
                ),
            ),
            ("INVALID", "Invalid Object", "OpenStudio finds a missing or wrong value in the object"),
            (
                "EXPORT_REPAIR",
                "Changed by the Export",
                "The file gets something else than the scene: repaired or left out. The scene stays as it is",
            ),
            ("HVAC", "HVAC System", "The system is built with this problem, or a part is left out. See Check System"),
            ("TRANSLATOR", "Message of the Translator", "OpenStudio says this when it writes the file"),
            (
                "DUPLICATE",
                "Same Surface Twice",
                "Two surfaces have the same corners. Delete one, or use Rebuild Rooms",
            ),
            (
                "TINY",
                "Tiny Surface",
                "Less than 0.1 m². Remove Short Segments or Join Coplanar Faces can remove it",
            ),
            (
                "NO_WEATHER",
                "No Weather File",
                "EnergyPlus needs one to simulate a year. Set it in the OpenStudio Inspector",
            ),
            (
                "NO_DESIGN_DAYS",
                "No Design Days",
                "EnergyPlus needs them to size heating and cooling systems. Choose a .ddy file for the weather file in the OpenStudio Inspector",
            ),
            ("NOT_IN_FORMAT", "Not in the File", "OpenStudio does not write this surface to the file format"),
            (
                "MANY_CORNERS",
                "More Than 25 Corners",
                "Shadows and views take long to calculate. Remove Short Segments makes the outline simpler",
            ),
        ],
    )
    size: FloatProperty()
    cause: EnumProperty(
        name="Cause",
        items=[
            ("NONE", "None", ""),
            ("SHELL", "The room shell of the imported gbXML file has the missing part", ""),
            ("NEIGHBOUR", "Only the neighboring room has a surface there", ""),
            ("UNKNOWN", "No surface found there, not in a neighboring room either", ""),
        ],
    )
    other: StringProperty()
    severity: StringProperty(default="WARNING")  # "ERROR" | "WARNING" | "INFO"
    message: StringProperty()  # text of the builder or of OpenStudio, in English
    objects: StringProperty()  # JSON list of names


class ZonalHvacIssue(bpy.types.PropertyGroup):
    """One problem of the HVAC systems, see `hvac.check`."""

    code: StringProperty()
    severity: StringProperty(default="ERROR")  # "ERROR" | "WARNING"
    message: StringProperty()  # translated
    uids: StringProperty()  # JSON list of the nodes


def _tree_picked(self, context):
    from ..panels.inspector import tree_picked

    tree_picked(self, context)


def _hit_picked(self, context):
    from ..panels.search import hit_picked

    hit_picked(self, context)


def _finding_picked(self, context):
    from ..edit.model_check import finding_picked

    finding_picked(self, context)


def _issue_picked(self, context):
    from ..hvac.check import issue_picked

    issue_picked(self, context)


class ZonalSession(bpy.types.PropertyGroup):
    """Rebuilt lists of the Zonal panels (never saved)."""

    tree: CollectionProperty(type=ZonalTreeRow)
    tree_index: IntProperty(default=-1, update=_tree_picked)
    tree_key: StringProperty()  # "<scene>:<object count>" at the last rebuild
    hits: CollectionProperty(type=ZonalSearchHit)
    hit_index: IntProperty(default=-1, update=_hit_picked)
    hits_scene: StringProperty()  # the scene the hits were found in
    findings: CollectionProperty(type=ZonalFinding)
    finding_index: IntProperty(default=-1, update=_finding_picked)
    findings_scene: StringProperty()  # the scene that was checked
    checked_rooms: IntProperty()
    clean_rooms: IntProperty()
    hvac_issues: CollectionProperty(type=ZonalHvacIssue)
    hvac_index: IntProperty(default=-1, update=_issue_picked)
    hvac_checked: StringProperty()  # the node tree the issues are of


def state(context=None) -> ZonalSession:
    """The session state of the window manager."""
    return (context or bpy.context).window_manager.zonal


CLASSES = (ZonalTreeRow, ZonalSearchHit, ZonalFinding, ZonalHvacIssue, ZonalSession)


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
