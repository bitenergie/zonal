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

Some buttons have shorter names: *From Diagram*, *From Mesh* and *Set Attributes* (*Set Attributes for
Selected Spaces*).

## Create Spaces From Diagram

Extrude the selected horizontal faces (a 2D floor plan) into spaces: one collection per space and floor, with a floor,
a roof and one wall per edge.

Floor Height, Number of Floors
:   Height of one floor and how many to stack.

Thermal Zone per Space
:   Give every new space a thermal zone of its name.

Remove Plan Faces
:   Delete the plan objects afterwards.

<figure markdown="span">
  ![A floor plan of three horizontal faces, all selected.](../../img/modeling/spaces-diagram-1.webp)
  <figcaption>A floor plan of three horizontal faces, all selected.</figcaption>
</figure>

<figure markdown="span">
  ![After Create Spaces From Diagram with two floors: six spaces (top roofs hidden).](../../img/modeling/spaces-diagram-2.webp)
  <figcaption>After Create Spaces From Diagram with two floors: six spaces (top roofs hidden).</figcaption>
</figure>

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

<figure markdown="span">
  ![One mesh of two adjoining volumes.](../../img/modeling/spaces-mesh-1.webp)
  <figcaption>One mesh of two adjoining volumes.</figcaption>
</figure>

<figure markdown="span">
  ![After Create Spaces From Mesh: two spaces with separate surfaces and a matched wall (roofs hidden).](../../img/modeling/spaces-mesh-2.webp)
  <figcaption>After Create Spaces From Mesh: two spaces with separate surfaces and a matched wall (roofs hidden).</figcaption>
</figure>

## Cut by Storey Height

Cut the selected objects, or the entire model, at every storey level. Use it for spaces, or a massing model, that are
several storeys high.

- A **space** becomes one space per storey, with a matched floor and ceiling between them. The lowest storey keeps the
  name; the others are numbered (`Hall`, `Hall 1`, ...). Selecting one surface is enough: the whole space is split.
- A **mesh** that has no surfaces yet gets a face across it at every level. Use
  [Create Spaces From Mesh](#create-spaces-from-mesh) afterwards to turn every storey into spaces.

Windows are cut with their wall. So is the matched surface of a neighbouring space, even if that space is not selected.

Storey Height
:   Distance between two levels.

Ground Floor Height
:   Height of the storey at the base level, if it differs from the others. 0 uses the storey height.

Base Level
:   Height of the floor of the lowest storey, preset to the lowest point of the objects. Levels below it are cut too.

Minimum Height
:   Nothing is cut where the part below or above the level would be lower than this, such as a parapet.

Split Spaces
:   Switch it off to only cut the faces: no floors are added and the pieces stay in their space. Only the selected
    surfaces are cut then, not their whole space.

Scope
:   The selected objects, or the entire model without shading surfaces.

The new spaces keep the space type, construction set and **thermal zone** of the original one; run
[Zone per Space](#zone-per-space) to give each storey its own zone. New spaces, and the ones cut that have no building
story yet, get the story used by other spaces on the same level, else `Story 1`, `Story 2`, ... Daylighting objects move
to the storey they are in.

A space whose surfaces do not close at a level is only cut, not split. *File ‣ Show Errors and Warnings* lists these.

## Cut by Plane

Cut spaces, surfaces or a massing model along a plane at any angle, for example to divide a room, separate an attic or
split a hall into two levels.

1. Add a plane (++shift+a++ ‣ *Mesh ‣ Plane*) and move, turn and scale it to where the cut should be.
2. Select the spaces to cut, then the plane last, so that it is the active object. One surface per space is enough. If
   only the plane is selected, the entire model is cut.
3. Run the command and adjust it in *Adjust Last Operation*.

A space that is cut becomes two spaces with matched surfaces between them. The upper part is the new space (`Hall 1`);
the other one keeps the name. Windows are cut with their wall, and so is the matched surface of a neighbouring space.

Cutting Plane
:   The object that gives the plane. Of a mesh with several faces, the active face is used. A surface of the model works
    too.

Scope
:   The selected objects and their spaces, or the entire model without shading surfaces.

Only Where the Plane Reaches
:   Cut only the spaces and objects the face itself touches; these are cut all the way through. Switch it off to use the
    plane without its edges.

Split Spaces
:   Switch it off to only cut the faces. Only the selected surfaces are cut then, not their whole space.

Add Surfaces
:   What closes the two parts. A steep plane makes **walls**, a flat one a **ceiling** below and a **floor** above. A type
    that is switched off leaves that part open; the surface on the other side then becomes adiabatic.

Update Building Story
:   A part that starts more than 0.5 m above the floor of the original space gets the building story used by other spaces
    on that level, else a new one (`Story 1` ‣ `Story 2`). Spaces divided by a wall keep their story.

New Thermal Zone
:   Give the new space its own thermal zone, named like the space, with the settings of the original zone. Switch it off to
    keep both parts in one zone.

Remove Plane
:   Delete the plane afterwards. Switch it off to use it again; then move it to
    [Loose Geometry](subsurface.md) before exporting. Surfaces of the model are never deleted.

All other attributes, such as the space type and the construction set, are copied. A space whose surfaces do not close at
the plane is only cut, not split. If the plane leaves separate areas on one side, as with a U-shaped room, they stay
together in one space.

## Join to New Collection

Copy the surfaces of the model and join them into one mesh per space, per storey or for the whole model, for example to
export the shape to other programs. The surfaces themselves stay as they are.

The copies are placed in the collection `Zonal - Joined Spaces`, `Zonal - Joined Storeys` or `Zonal - Joined Model`.
They are not part of the energy model and are never exported to OpenStudio. Running the command again replaces the
copies of the same name; rename a copy to keep it.

One Mesh per
:   *Space*, *Storey* or *Model*. A storey is made of the spaces with the same **building story**; spaces without one
    are left out.

Scope
:   The entire model, or the spaces with a selected surface.

Windows and Doors
:   Copy the sub surfaces too. They lie on their walls, so switch this off for a closed volume.

Interior Surfaces
:   Copy the matched surfaces between spaces of the same mesh; both sides become one face. Switch it off to keep only the
    outer shell.

Shading Surfaces
:   Copy the shading surfaces too.

Merge Distance
:   Vertices closer than this are merged, so the faces are connected. 0 keeps them separate.

## Set Attributes for Selected Spaces

Assign values to every space that has a selected surface. Empty fields are left unchanged.

Space Type, Thermal Zone, Building Story, Building Unit, Construction Set
:   The values to assign, picked from the [name library](../library/library.md).

New Thermal Zone per Space
:   Name each space's zone like the space.

<figure markdown="span">
  ![Two of three spaces selected by their floors, coloured by space type.](../../img/modeling/attributes-1.webp)
  <figcaption>Two of three spaces selected by their floors, coloured by space type.</figcaption>
</figure>

<figure markdown="span">
  ![After Set Attributes for Selected Spaces with an office space type: only the selected spaces change.](../../img/modeling/attributes-2.webp)
  <figcaption>After Set Attributes for Selected Spaces with an office space type: only the selected spaces change.</figcaption>
</figure>

## Zone per Space

Give every space its own thermal zone, named like the space.

<figure markdown="span">
  ![Three spaces without a thermal zone.](../../img/modeling/zone-per-space-1.webp)
  <figcaption>Three spaces without a thermal zone.</figcaption>
</figure>

<figure markdown="span">
  ![After Zone per Space: every space has its own zone and colour.](../../img/modeling/zone-per-space-2.webp)
  <figcaption>After Zone per Space: every space has its own zone and colour.</figcaption>
</figure>
