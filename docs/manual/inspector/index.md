# OpenStudio Inspector

!!! reference "Reference"

    Editor
    :   3D Viewport

    Panel
    :   Sidebar ‣ Zonal ‣ OpenStudio Inspector

View and edit OpenStudio objects. Pick an object here, then edit it in [Properties](properties.md).

## Selector

Hierarchy
:   A collapsible Building / Story / Space / Surface tree, with buttons to refresh it and to select the objects of the
    highlighted row in the viewport.

Type
:   A drop-down for the object type (with the number of objects) and one for the object.

<figure markdown="span">
  ![The Inspector with the type picker](../../img/panel-inspector-type.png){ width="320" }
  <figcaption>Picking by type.</figcaption>
</figure>

## Buttons

Select Objects (arrow)
:   Select everything in the viewport that belongs to the object: the surfaces of a space, zone, story, space type or
    of the whole building, or those that use a construction or schedule. ++shift++ adds to the selection. Hidden
    objects are not selected. Works in Object Mode.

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
