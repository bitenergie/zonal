# Cleanup

!!! reference "Reference"

    Editor
    :   3D Viewport

    Mode
    :   Edit Mode

    Panel
    :   Sidebar ‣ Zonal ‣ Mesh Tools ‣ Cleanup

Commands that repair and simplify a mesh, such as an imported floor plan or a room that is still one object. They work
on the selected faces, or on all faces if none is selected. In Object Mode the same commands clean whole spaces, see
[Cleanup in Modeling](../modeling/cleanup.md), which also has the commands for entire models.

The *room outline* is the outline of the floor. In a flat floor plan every face is a room. The rooms in the pictures
have no ceiling, so that you can see inside.

Every command also has a *Tolerance* in *Adjust Last Operation*: vertices closer than this count as the same point.

## Remove Holes

Removes holes that are smaller than the *Area Threshold*, together with the walls inside them.

### Column in a room

<figure markdown="span">
  ![A column standing in a room.](../../img/modeling/holes-column-1.webp)
  <figcaption>A column standing in a room.</figcaption>
</figure>

<figure markdown="span">
  ![The column and the hole in the floor are gone.](../../img/modeling/holes-column-2.webp)
  <figcaption>The column and the hole in the floor are gone.</figcaption>
</figure>

### Duct opening in a floor plan

<figure markdown="span">
  ![A floor plan with a duct opening.](../../img/modeling/holes-plan-1.webp)
  <figcaption>A floor plan with a duct opening.</figcaption>
</figure>

<figure markdown="span">
  ![The opening is filled and the plan is one face.](../../img/modeling/holes-plan-2.webp)
  <figcaption>The opening is filled and the plan is one face.</figcaption>
</figure>

## Join Coplanar Faces

Joins faces that lie in one plane and removes collinear vertices. *Angle Tolerance* sets how flat two faces must be to
count as coplanar.

### Triangulated geometry

<figure markdown="span">
  ![An imported room made of triangles.](../../img/modeling/join-triangles-1.webp)
  <figcaption>An imported room made of triangles.</figcaption>
</figure>

<figure markdown="span">
  ![One face for the floor and one for each wall.](../../img/modeling/join-triangles-2.webp)
  <figcaption>One face for the floor and one for each wall.</figcaption>
</figure>

### Extra vertices on straight edges

<figure markdown="span">
  ![A floor outline with vertices in the middle of its straight sides.](../../img/modeling/join-vertices-1.webp)
  <figcaption>A floor outline with vertices in the middle of its straight sides.</figcaption>
</figure>

<figure markdown="span">
  ![Only the corners are left.](../../img/modeling/join-vertices-2.webp)
  <figcaption>Only the corners are left.</figcaption>
</figure>

## Remove Self-Intersections

Splits a room outline where it crosses itself and keeps only the part with the largest area. The walls follow.

### Floor plan

<figure markdown="span">
  ![An outline that crosses itself, shown in wireframe.](../../img/modeling/intersections-plan-1.webp)
  <figcaption>An outline that crosses itself, shown in wireframe.</figcaption>
</figure>

<figure markdown="span">
  ![The small loop is cut off.](../../img/modeling/intersections-plan-2.webp)
  <figcaption>The small loop is cut off.</figcaption>
</figure>

### Room with walls

<figure markdown="span">
  ![The walls cross each other and form a small loop.](../../img/modeling/intersections-room-1.webp)
  <figcaption>The walls cross each other and form a small loop.</figcaption>
</figure>

<figure markdown="span">
  ![The walls of the loop are gone.](../../img/modeling/intersections-room-2.webp)
  <figcaption>The walls of the loop are gone.</figcaption>
</figure>

## Remove Short Segments

Removes segments of the room outline that are shorter than the *Segment Distance*. *Keep Coplanar Walls* keeps walls
that end up in one line apart instead of joining them.

### Notch around a column

A U-shaped notch or bump that is not deeper than the segment distance is projected onto the walls beside it.

<figure markdown="span">
  ![A shallow notch in a wall.](../../img/modeling/segments-notch-1.webp)
  <figcaption>A shallow notch in a wall.</figcaption>
</figure>

<figure markdown="span">
  ![One straight wall.](../../img/modeling/segments-notch-2.webp)
  <figcaption>One straight wall.</figcaption>
</figure>

### Step between two walls

The inner wall moves out to the line of the outer one.

<figure markdown="span">
  ![Two parallel walls with a short step between them.](../../img/modeling/segments-step-1.webp)
  <figcaption>Two parallel walls with a short step between them.</figcaption>
</figure>

<figure markdown="span">
  ![Both walls lie on one line.](../../img/modeling/segments-step-2.webp)
  <figcaption>Both walls lie on one line.</figcaption>
</figure>

### Cut-off corner

The neighbouring walls are lengthened until they meet.

<figure markdown="span">
  ![A corner cut off by a short wall.](../../img/modeling/segments-corner-1.webp)
  <figcaption>A corner cut off by a short wall.</figcaption>
</figure>

<figure markdown="span">
  ![The two long walls meet in a corner.](../../img/modeling/segments-corner-2.webp)
  <figcaption>The two long walls meet in a corner.</figcaption>
</figure>

### Narrow slot

<figure markdown="span">
  ![A slot narrower than the segment distance.](../../img/modeling/segments-slot-1.webp)
  <figcaption>A slot narrower than the segment distance.</figcaption>
</figure>

<figure markdown="span">
  ![The slot is closed.](../../img/modeling/segments-slot-2.webp)
  <figcaption>The slot is closed.</figcaption>
</figure>
