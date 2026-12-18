# Subsurface

!!! reference "Reference"

    Editor
    :   3D Viewport

    Mode
    :   Object Mode

    Panel
    :   Sidebar ‣ Zonal ‣ Modeling ‣ Subsurface

<figure markdown="span">
  ![The Subsurface section](../../img/panel-modeling-subsurface.png){ width="468" }
  <figcaption>The Subsurface section.</figcaption>
</figure>

## Operators

Move to Loose Geometry
:   Move the selected objects to the `Zonal - Loose Geometry` collection.

Project Selected, Project All
:   Project loose faces onto the coplanar surfaces of the model and create sub surfaces (windows, doors, ...) in every
    space they touch.

## Adjust Last Operation

Create
:   Sub surface type, *Fixed Window* by default. *Auto* picks *Door* when the face touches the bottom edge of a wall,
    *Skylight* on a roof, else *Fixed Window*.

Plane Tolerance
:   Maximum distance between the loose face and the surface.

Replace Earlier Projections
:   Remove the sub surfaces made before from the same loose face.
