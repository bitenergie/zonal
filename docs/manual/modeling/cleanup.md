# Cleanup

!!! reference "Reference"

    Editor
    :   3D Viewport

    Mode
    :   Object Mode and Edit Mode

    Panel
    :   Sidebar ‣ Zonal ‣ Modeling ‣ Cleanup, in Edit Mode Sidebar ‣ Zonal ‣ Mesh Tools ‣ Cleanup

Four commands that repair and simplify geometry, for example before you [match surfaces](surface.md#surface-matching).

- In **Object Mode** they work on whole spaces: select any surface of a space, and its floor, walls and roof are
  cleaned together. Selected meshes with several faces that are not surfaces yet, such as a floor plan, are cleaned
  as they are.
- In **Edit Mode** they work on the selected faces, or on all faces if none is selected.

The *room outline* is the outline of the floor. In a flat floor plan every face is a room.

## Remove Holes

Removes holes in a room that are smaller than a certain area, together with the walls inside them. Use it to remove
column and duct holes.

Area Threshold
:   The maximum area for a hole below which it is removed.

## Join Coplanar Faces

Joins coplanar walls, floors and roofs and removes collinear vertices from the room outline. Surfaces with a different
surface type, boundary condition or construction are not joined.

Angle Tolerance
:   Faces that meet at a smaller angle count as coplanar.

## Remove Self-Intersections

Splits a room outline where it crosses itself and keeps only the part with the largest area. The walls follow.

## Remove Short Segments

Removes segments of the room outline that are shorter than a certain length, for example the notch around a column.

- A U-shaped notch or bump that is not deeper than the segment distance is projected onto the walls beside it,
  however wide it is. A slot narrower than the segment distance is closed.
- A step between two parallel walls is removed by moving the inner wall out to the line of the outer one.
- Otherwise the neighbouring walls are lengthened until they meet in a corner.

An outline with fewer than three longer segments is left unchanged.

Segment Distance
:   The maximum length of a segment below which it is removed.

Keep Coplanar Walls
:   Keep coplanar walls apart in the result. Otherwise they are joined as by *Join Coplanar Faces*.

## What Happens to the Surfaces

A surface that stays keeps its name and settings. Surfaces that changed or disappeared are unmatched: run
[**Match**](surface.md#surface-matching) again. Windows and doors move to the surface that now contains them. Those
that no longer fit on any surface are moved to the [Loose Geometry](subsurface.md) collection.

Every command also has a *Tolerance* in *Adjust Last Operation*: vertices closer than this count as the same point.
