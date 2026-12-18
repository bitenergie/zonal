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

### Adjust Last Operation

Tolerance
:   Distance within which surfaces count as touching.

Reset Constructions
:   Remove hard-assigned constructions from matched surfaces, so they use the interior default of their space.

## Separate Faces

Replace each selected multi-face mesh by one object per face (`name`, `name.001`, ...). Custom properties are copied,
and a missing surface type is set from the tilt of the face.

Set Surface Type
:   Turn the automatic surface type off in *Adjust Last Operation*.
