# Columns and small details

Columns, ducts and small notches add many surfaces that hardly change the energy result but slow down the simulation.
Select the room and run the command that fits (*Modeling > Cleanup*). The rooms in the videos have no ceiling, so you
can see inside.

## A column in a room

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../../img/workflows/details-1.mp4"></video>

[**Remove Holes**](../../manual/modeling/cleanup.md#remove-holes) removes holes smaller than **Area Threshold** (1 m² by
default), together with the walls inside them.

## A notch in a wall

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../../img/workflows/details-2.mp4"></video>

[**Remove Short Segments**](../../manual/modeling/cleanup.md#remove-short-segments) removes outline segments shorter
than **Segment Distance** (0.2 m by default). A shallow notch, for example around a column in a wall, becomes a straight
wall.

## Walls that cross each other

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../../img/workflows/details-3.mp4"></video>

[**Remove Self-Intersections**](../../manual/modeling/cleanup.md#remove-self-intersections) splits the outline where it
crosses itself and keeps the largest part.

Afterwards run [**Match**](../../manual/modeling/surface.md#surface-matching) again.
