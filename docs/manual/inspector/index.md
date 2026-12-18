# OpenStudio Inspector

!!! reference "Reference"

    Editor
    :   3D Viewport

    Panel
    :   Sidebar ‣ Zonal ‣ OpenStudio Inspector

View and edit OpenStudio objects. Pick an object here, then edit it in [Properties](properties.md).

## Selector

Hierarchy
:   A collapsible Building / Story / Space / Surface tree, with a button to refresh it.

Type
:   A drop-down for the object type (with the number of objects) and one for the object.

<figure markdown="span">
  ![The Inspector with the type picker](../../img/panel-inspector-type.png){ width="320" }
  <figcaption>Picking by type.</figcaption>
</figure>

## Buttons

For objects that are stored in the scene:

Add (**+**)
:   Create an object of the chosen type.

Remove (**-**)
:   The export skips the object, also when a template file contains it. Restore it in the
    [Library](../library/library.md). A Space or Building only loses its Inspector values.

Duplicate and Edit
:   Schedules only, see [Schedules](schedules.md).

## Sections

- [Properties](properties.md)
- [Schedules](schedules.md)
