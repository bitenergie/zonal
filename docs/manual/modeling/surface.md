# Surface

!!! reference "Reference"

    Editor
    :   3D Viewport

    Mode
    :   Object Mode

    Panel
    :   Sidebar ‣ Zonal ‣ Modeling ‣ Surface

<figure markdown="span">
  ![The Surface section](../../img/panel-modeling-surface.png){ width="415" }
  <figcaption>The Surface section.</figcaption>
</figure>

## Surface Matching

Scope
:   *Selection* (pairs with at least one selected surface) or *Entire Model*.

Match
:   Set the boundary condition `Surface` on facing surfaces of **different** spaces and link them to each other.
    Partly overlapping surfaces are split, and the shared part is matched.

Unmatch
:   Clear the matching again.

Intersect
:   Only split surfaces, where one passes through another or overlaps it.
    Several surfaces cut together: the walls of a shaft cut its outline out of a flat or sloped roof.
    Surfaces with sub surfaces are not cut where another passes through.

### Adjust Last Operation

Tolerance
:   Distance within which surfaces count as touching.

Reset Constructions
:   Remove hard-assigned constructions from matched surfaces, so they use the interior default of their space.

<figure markdown="span">
  ![Before Match: two offset rooms (roofs hidden), coloured by boundary condition. Grey means not set.](../../img/modeling/match-1.webp)
  <figcaption>Before Match: two offset rooms (roofs hidden), coloured by boundary condition. Grey means not set.</figcaption>
</figure>

<figure markdown="span">
  ![After Match on the Entire Model: the walls are split and the shared part has the boundary condition Surface (green).](../../img/modeling/match-2.webp)
  <figcaption>After Match on the Entire Model: the walls are split and the shared part has the boundary condition Surface (green).</figcaption>
</figure>

<figure markdown="span">
  ![Before Intersect: the selected wall of the office is one surface.](../../img/modeling/intersect-1.webp)
  <figcaption>Before Intersect: the selected wall of the office is one surface.</figcaption>
</figure>

<figure markdown="span">
  ![After Intersect: the wall is split where the other room begins. No boundary condition changes.](../../img/modeling/intersect-2.webp)
  <figcaption>After Intersect: the wall is split where the other room begins. No boundary condition changes.</figcaption>
</figure>

## Separate Faces

Replace each selected multi-face mesh by one object per face (`name`, `name 1`, ...). Custom properties are copied,
and a missing surface type is set from the tilt of the face.

Set Surface Type
:   Turn the automatic surface type off in *Adjust Last Operation*.

<figure markdown="span">
  ![Before Separate Faces: the box is one object.](../../img/modeling/separate-faces-1.webp)
  <figcaption>Before Separate Faces: the box is one object.</figcaption>
</figure>

<figure markdown="span">
  ![After Separate Faces: each face is its own object with a surface type. One wall is selected.](../../img/modeling/separate-faces-2.webp)
  <figcaption>After Separate Faces: each face is its own object with a surface type. One wall is selected.</figcaption>
</figure>

## Join Faces

The reverse of *Separate Faces*: join the selected surfaces into one mesh per space, for example to edit the shape of a
room as a whole. Run *Separate Faces* afterwards to get single surfaces again.

The mesh takes the place of the active surface (else of the first one) and keeps its collection, parent, transform and
the materials; the trailing number of its name is removed (`Room 1` ‣ `Room`). Shading surfaces and interior partitions
are joined separately, by type. A space with only one selected surface is left unchanged, as are objects with modifiers
or shape keys and [loose geometry](subsurface.md).

One object can hold only one value per property:

- The surface type is cleared, so that *Separate Faces* sets it again from the tilt of each face. Shading surfaces and
  partitions keep theirs.
- Values that are the same on all surfaces are kept. Others, such as different constructions, are removed; a warning
  names them.
- Matches with surfaces of other spaces are cleared on both sides. Match again after separating.

### Adjust Last Operation

Merge Vertices
:   Connect the faces at their common edges. Faces that coincide or are smaller than the distance are lost; a warning
    gives their number.

Merge Distance
:   Vertices closer than this are merged.

Join Subsurfaces
:   Windows and doors of the joined surfaces, selected or not, become faces of the mesh. They lose their surface type and
    lie on the faces of their walls.

Move Subsurfaces to Loose Geometry
:   Move the windows and doors to the [loose geometry](subsurface.md), from where they can be projected onto the walls
    again. Switch it off to leave them in their space without a parent surface; the export then finds their wall by
    position. Without effect if the sub surfaces are joined.
