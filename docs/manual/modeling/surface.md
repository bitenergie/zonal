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

Replace each selected multi-face mesh by one object per face (`name`, `name.001`, ...). Custom properties are copied,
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
