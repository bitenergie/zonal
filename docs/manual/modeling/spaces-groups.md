# Spaces & Groups

!!! reference "Reference"

    Editor
    :   3D Viewport

    Mode
    :   Object Mode

    Panel
    :   Sidebar ‣ Zonal ‣ Modeling ‣ Spaces & Groups

<figure markdown="span">
  ![The Spaces & Groups section](../../img/panel-modeling-spaces.png){ width="465" }
  <figcaption>The Spaces & Groups section.</figcaption>
</figure>

## Create Spaces From Diagram

Extrude the selected horizontal faces (a 2D floor plan) into spaces: one collection per space and floor, with a floor,
a roof and one wall per edge.

Floor Height, Number of Floors
:   Height of one floor and how many to stack.

Thermal Zone per Space
:   Give every new space a thermal zone of its name.

Remove Plan Faces
:   Delete the plan objects afterwards.

## Create Spaces From Mesh

Turn a 3D mesh of several volumes (closed shells, rooms that share walls, partly overlapping walls) into spaces: one
collection per enclosed volume and one object per face.

Tolerance
:   Welding distance.

Apply Modifiers
:   Use the mesh as its modifiers shape it (mirror, array, solidify, ...).

Intersect Faces First
:   Cut faces where other faces pass through them, such as a partition that ends inside a wall or rooms that overlap.
    Overlapping volumes become extra spaces.

Merge Coplanar Faces
:   Join touching coplanar faces of one space into one surface.

Keep Open Volumes
:   Also create a space for a volume that is not watertight.

Intersect and Match Surfaces
:   Split partly shared walls and match the shared ones.

Assign Building Stories
:   Group spaces by their lowest level into `Story 1`, `Story 2`, ...

Thermal Zone per Space
:   Give every new space a thermal zone of its name.

Remove Source Mesh
:   Delete the selected mesh objects afterwards.

## Set Attributes for Selected Spaces

Assign values to every space that has a selected surface. Empty fields are left unchanged.

Space Type, Thermal Zone, Building Story, Building Unit, Construction Set
:   The values to assign, picked from the [name library](../library/library.md).

New Thermal Zone per Space
:   Name each space's zone like the space.

## Zone per Space

Give every space its own thermal zone, named like the space.
