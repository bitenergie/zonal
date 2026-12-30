# Preferences

!!! reference "Reference"

    Editor
    :   Preferences

    Menu
    :   Edit ‣ Preferences ‣ Add-ons ‣ Zonal

<figure markdown="span">
  ![The Zonal preferences in the Add-ons tab](../img/panel-settings.png){ width="700" }
  <figcaption>The Zonal preferences under Add-ons.</figcaption>
</figure>

## General

OpenStudio Install
:   Only needed when the extension was installed without the bundled wheel: an OpenStudio folder (with
    `Python/openstudio.py` and `bin/`) whose Python version matches Blender's.

OpenStudio Application
:   The `OpenStudioApp` executable used by [Open in OpenStudioApplication](file.md#tools). The OpenStudio CLI next to
    it runs the [measures](scripts/measures.md).

Unit System
:   *SI* or *IP* display units of the current scene. Exported models are always SI.

Show Warnings After Export / Import
:   Report the first translation warnings in the status bar.

Warnings Shown in Status Bar
:   How many warnings are reported there.

Ask to Export After Saving
:   Open the dialog [Export Model?](file.md#export-after-saving) after every save. Off by default.

New Thermal Zone for Each New Space
:   Every space gets a thermal zone of its name: default of *Create Spaces From Diagram*, and applied on export to
    spaces without a zone.

Center Far Away Imports
:   Move an imported model to the origin when its center is more than 1000 m away in plan, because Blender loses
    precision far from the origin. Heights are kept, and the offset is reported as a warning. Turn off to keep the
    coordinates of the file, for example to import several files of one site.

Auto-Update Render Mode
:   Re-colour the viewport after every change while a [render mode](rendering.md) is on. Turn off for very large scenes.

Disable OpenStudio Scripts
:   Disable the [Scripts](scripts/index.md) panel.

## Sidebar Panels

Two lists, one per tab of the sidebar: **Zonal** and **Zonal Data**. Switch on the panels a tab shows; a panel can be in
both tabs or in none, and a tab without panels disappears.

| Tab | Panels by default |
| --- | --- |
| Zonal | Properties, Mesh Tools, Modeling, OpenStudio Inspector, HVAC Systems |
| Zonal Data | Template & Library, Surface Search, Results, Scripts (with Measures) |

*Rendering* is in neither tab, because the [render modes](rendering.md) are also in the Viewport Shading popover.

## Measures

Measures Folder
:   Additional folder with [measures](scripts/measures.md#finding-measures).

Back Up Before Measures
:   Save a copy of the `.blend` before a measure changes the active file, see [Backups](scripts/measures.md#backups).

Backups to Keep
:   Older backups of the same `.blend` are deleted.

## Draw Tools

Snap Radius
:   Pixel distance within which the cursor snaps to a vertex, midpoint or edge.

Snap Edge Budget
:   Maximum number of scene edges cached for snapping.

Sub Surface Offset
:   Viewport-only offset of sub surfaces along their normal, against z-fighting.

## Geometry Repair on Export

Out-of-Plane Tolerance
:   Vertices further than this from the best-fit plane are projected onto it.

Out-of-Plane Warning Distance
:   Projecting a vertex further than this is reported as a warning.

Sub Surface Plane Distance
:   A sub surface within this distance of its base surface plane still belongs to it.

Sub Surface Parallel Limit
:   Minimum |cos| between the normals of sub surface and base surface in the relaxed parent search.
