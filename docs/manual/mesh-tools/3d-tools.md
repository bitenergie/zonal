# 3D

!!! reference "Reference"

    Editor
    :   3D Viewport

    Mode
    :   Edit Mode

    Panel
    :   Sidebar ‣ Zonal ‣ Mesh Tools ‣ 3D

## Extrude 2D Faces

Extrude every selected face up: one wall per edge (shared between neighbouring faces), the original face stays as the
floor. Without selected faces, the selected edges become walls.

Height
:   Wall height.

Roof Face
:   Keep a face on top.

![Flat floor faces, before and after they are extruded into walls with a roof face on top](../../img/reference/mesh_extrude-2d-faces.png)

## Intersect

Leave Edit Mode and run [Intersect](../modeling/surface.md#surface-matching) on the selected objects.

## Roof Builder

Build a hipped roof over each selected horizontal face. Faces that share edges get one roof over their merged outline,
and a footprint inside another is a hole.

Size
:   *Pitch* (roof angle) or *Height* (ridge above the eaves).

Overhang
:   Move the eaves outward.

Remove Base Face
:   Delete the footprint face.

![A flat footprint and the hipped roof built over it](../../img/reference/mesh_roof-builder.png)
