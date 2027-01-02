# Rendering

!!! reference "Reference"

    Editor
    :   3D Viewport

    Panel
    :   Viewport Shading popover ‣ Zonal (the arrow at the right end of the viewport header)

        The sidebar panel *Rendering* is off by default, see [Sidebar Panels](preferences.md#sidebar-panels).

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

## Storeys

The **Storeys** dropdown in the header of the 3D viewport (Object Mode), right of proportional editing, lists every
building story, the highest first. The buttons in the top row allow or prevent selecting all surfaces of a type, in every
storey: walls, floors, roofs and ceilings, windows (with skylights and daylight tubes), doors and shading. A pressed
button means that the type can be selected. Each storey has two buttons:

Arrow
:   Allow or prevent selecting the objects of the storey, to work on one storey without picking surfaces of another.

Eye
:   Show or hide the objects of the storey. Hidden storeys are still exported.

If only some objects of a storey are hidden or locked, the first click hides or locks the rest too. Storeys without
objects are greyed out. Types and storeys set the same lock of an object, so the last click counts: unlocking a storey
also unlocks its surfaces of a locked type. The story of a space is set in [Spaces & Groups](modeling/spaces-groups.md).
