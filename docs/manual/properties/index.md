# Properties

!!! reference "Reference"

    Editor
    :   3D Viewport, or Properties editor ‣ Object ‣ Zonal

    Panel
    :   Sidebar ‣ Zonal ‣ Properties

<figure markdown="span">
  ![The Properties panel](../../img/panel-properties.png){ width="320" }
  <figcaption>The Properties panel of a wall.</figcaption>
</figure>

The panel edits the **active** mesh object. Empty or *Default* means "use the OpenStudio default".

!!! tip
    ++alt++ while confirming a value applies it to **every selected** object.

## Surface

Surface Type
:   Wall, floor, roof, one of the sub surface types, a shading type or an interior partition.

Parent Surface
:   Sub surfaces only: the surface that holds it.

Space
:   Space shading only: the space it belongs to.

Construction
:   Construction of this surface.

Transmittance Schedule
:   Shading surfaces only.

## Field Buttons

The buttons next to a field:

New
:   Create a named object and assign it.

Select Objects
:   Select everything that belongs to the named space, zone, story, ... or uses the construction or schedule. For a
    parent or adjacent surface: select that surface. ++shift++ adds to the selection.

Pick Surface
:   Eyedropper: click a surface in the viewport.

Clear
:   Remove the value from the selected objects.

## Sections

Not shown for shading surfaces.

- [Space](space.md)
- [Thermal Zone](thermal-zone.md)
- [Boundary](boundary.md)
