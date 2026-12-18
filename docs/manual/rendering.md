# Rendering

!!! reference "Reference"

    Editor
    :   3D Viewport

    Panel
    :   Sidebar ‣ Zonal ‣ Rendering, or the viewport shading popover ‣ Zonal

    Pie Menu
    :   ++ctrl+shift+o++

<figure markdown="span">
  ![The Rendering panel](../img/panel-rendering.png){ width="320" }
  <figcaption>The render modes.</figcaption>
</figure>

The modes colour the viewport by OpenStudio data. They write *Object ‣ Viewport Display ‣ Color* and switch the
viewport colour type to *Object*. The exported data is never touched.

## Modes

Surface Type
:   Walls, floors, roofs, windows, doors and shading surfaces.

Boundary Condition
:   Outdoors, Ground, Surface, Adiabatic, Foundation. Unset values are grey.

Normal
:   Direction of the surface normal (XYZ as RGB).

Construction, Thermal Zone, Space Type, Building Story
:   One colour per name.

Off
:   Back to Blender's colours.

<figure markdown="span">
  ![Model coloured by surface type](../img/view-render-surface-type.png)
  <figcaption>Mode <i>Surface Type</i>.</figcaption>
</figure>

<figure markdown="span">
  ![Model coloured by boundary condition](../img/view-render-boundary.png)
  <figcaption>Mode <i>Boundary Condition</i>.</figcaption>
</figure>

## Colors

A section with the legend of the active mode.

Swatches
:   Click to change a colour.

Reset Colors
:   Forget the edited colours of the active mode.

With [Auto-Update Render Mode](preferences.md#general) the colours follow your edits.
