# Draw Rectangle

!!! reference "Reference"

    Editor
    :   3D Viewport

    Mode
    :   Object Mode

    Tool
    :   Toolbar ‣ Draw Rectangle

<figure markdown="span">
  ![First corner clicked: the rectangle follows the mouse on the wall.](../../img/modeling/draw-rectangle-1.webp)
  <figcaption>First corner clicked: the rectangle follows the mouse on the wall.</figcaption>
</figure>

<figure markdown="span">
  ![Second click: with Auto Boundary ticked the rectangle becomes a window.](../../img/modeling/draw-rectangle-2.webp)
  <figcaption>Second click: with Auto Boundary ticked the rectangle becomes a window.</figcaption>
</figure>

Click a corner, then drag or click the opposite corner. Points snap to vertices, edge midpoints and edges.

!!! tip
    With the default settings the tool draws **windows**. Untick *Clone to Loose Geometry* and *Auto Boundary* to
    draw real surfaces.

## Tool Settings

Shown in the tool header.

Fixed Width, Fixed Height
:   Fix that dimension (0 = set by dragging). With both set, one click places the rectangle.

Snap Increment
:   Grid step used while holding ++ctrl++.

Clone to Loose Geometry
:   Move the rectangle to the `Zonal - Loose Geometry` collection: a drawing aid that is never exported.

Auto Boundary
:   Project the rectangle onto the surface it lies on and create a sub surface. The type is chosen automatically:
    *Door* when it touches the bottom edge of a wall, *Skylight* on a roof.

## Adjust Last Operation

Width, Height
:   Change the size of the rectangle just drawn.
