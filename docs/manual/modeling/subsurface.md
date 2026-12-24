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

<figure markdown="span">
  ![Three rectangles in the loose geometry, lying on the wall.](../../img/modeling/project-1.webp)
  <figcaption>Three rectangles in the loose geometry, lying on the wall.</figcaption>
</figure>

<figure markdown="span">
  ![After Project All with Create set to Auto: two windows, and a door where the rectangle touches the floor.](../../img/modeling/project-2.webp)
  <figcaption>After Project All with Create set to Auto: two windows, and a door where the rectangle touches the floor.</figcaption>
</figure>

## Adjust Last Operation

Create
:   Sub surface type, *Fixed Window* by default. *Auto* picks *Door* when the face touches the bottom edge of a wall,
    *Skylight* on a roof, else *Fixed Window*.

Plane Tolerance
:   Maximum distance between the loose face and the surface.

Replace Earlier Projections
:   Remove the sub surfaces made before from the same loose face.

## Viewport offset and z-fighting

A sub surface lies in the same plane as its parent surface. The viewport cannot decide which of two coplanar faces is in front, so
they flicker or show ragged patches while you orbit. This is called **z-fighting**.

To prevent it, Zonal adds a **Displace** modifier named `Zonal Displace` to every sub surface (*Properties editor ‣ Modifiers*). It
moves the displayed face along its normal by 0.08 m by default. An object that stops being a sub surface loses the modifier.

- **The model is not changed.** The modifier is switched off while Zonal exports, so the sub surface is written on its parent
  surface. It is also disabled for rendering.
- **The offset has one side.** The face moves the way its normal points, outwards on an exterior wall. Seen from inside the room, the
  wall covers it.
- **The viewport shows the offset position.** Snapping uses the displayed geometry, so a point snapped to a window corner lies off the
  wall by the offset.
- **Change the offset** of one object with the modifier's **Strength**. For sub surfaces made from now on, set
  [**Sub Surface Offset**](../preferences.md#draw-tools) in the preferences; existing ones keep their value.
- **Do not apply the modifier.** Applying it moves the vertices off the wall for good, the export then sees the sub surface there, and
  Zonal adds a new modifier on top.
