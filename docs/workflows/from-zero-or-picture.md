# From zero or a picture

Use this when you have no digital model: model by hand, or trace a picture. The videos trace a small plan of three
rooms, 10 x 7 m.

## 1. Start clean

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/zero-1.mp4"></video>

1. Start with *File > New > General*.
2. With the pointer over the viewport, press ++a++ (select all), ++x++ and ++enter++ to delete the cube, light and camera.
3. Press ++n++, open the **Zonal Data** tab and click **Default** in [**Template & Library**](../manual/library/index.md).

## 2. Bring in a picture

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/zero-2.mp4"></video>

1. Switch to the top view (++numpad-7++).
2. Press ++shift+a++ and choose *Image > Reference* (or type `reference` and press ++enter++), then pick your PNG or JPG.
   You can also drag the file into the viewport.
3. Scale it to the real size: press ++s++, type the factor, press ++enter++. The picture in the video is 12 m wide and
   comes in 5 m wide, so the factor is 2.4.
4. Optional: make it unselectable in the Outliner, so it is not picked while you draw.

This step is optional. Without a picture, draw the plan from dimensions.

## 3. Draw the floor plan

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/zero-3.mp4"></video>

1. Press ++shift+a++ and add a **Plane**.
2. Scale it to the outline: ++s++ ++x++ `5` ++enter++, then ++s++ ++y++ `3.5` ++enter++ (a 2 x 2 m plane becomes 10 x 7 m).
3. Press ++tab++ for edit mode and ++alt+z++ (X-ray) to see the picture through the face.
4. Cut the rooms with the **Knife**: ++k++, click at both ends of a wall, ++enter++. Each cut splits the face, so
   neighbouring rooms share their edges.

Other ways to draw the plan:

- [**Shape generators**](../manual/scripts/building-shapes.md) (*Scripts > Create Standard Building Shapes*) when the shape
  is a rectangle, L, T, U, H or courtyard; they create stacked stories with perimeter and core zones.
- [**Mesh Tools**](../manual/mesh-tools/index.md) (edit mode): trace the walls as edges, then
  [**Intersect All Edges**](../manual/mesh-tools/2d-tools.md#intersect-all-edges) and **Make Faces from Edges**. **Trim
  Edges** and **Extend Open Edges** close gaps.
- **Extrude to Cursor**: select one vertex and ++ctrl+rmb++ at each corner of the plan. To straighten a wall, set
  *Transform Orientation* to **Local** and scale the selected vertices to zero on one axis (++s++ ++x++ ++0++
  ++enter++). Close the loop with ++f++.
- **Image trace**: *Object > Trace > Image to Grease Pencil*, then *Object > Convert > Mesh* and tidy it with **Mesh
  Tools**. This works on clean black-on-white plans; photos need a manual trace.

## 4. Make spaces

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/zero-4.mp4"></video>

1. In object mode, select the plan.
2. Click [**Create Spaces From Diagram**](../manual/modeling/spaces-groups.md#create-spaces-from-diagram) (*Modeling >
   Spaces & Groups*), set **Floor Height** and **Number of Floors**, and press **OK**.

Each room becomes one collection per floor, with floor, roof and one wall per edge. To model by hand instead, use
[**Extrude 2D Faces**](../manual/mesh-tools/3d-tools.md#extrude-2d-faces) and
[**Separate Faces**](../manual/modeling/surface.md#separate-faces).

## 5. Add windows and doors

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/zero-5.mp4"></video>

1. Hold the **Add Cube** button in the toolbar and choose [**Draw Rectangle**](../manual/modeling/draw-rectangle.md).
2. Click one corner on the wall, then the opposite corner. A rectangle that reaches the floor becomes a door.
3. For a door, click the upper corner first: the first click decides which surface the rectangle lies on.

You can also draw loose rectangles and use [**Project Selected**](../manual/modeling/subsurface.md#operators), or
[**Set Window to Wall Ratio**](../manual/scripts/alter-model.md#set-window-to-wall-ratio) for whole facades.

## 6. Add shading

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/zero-6.mp4"></video>

1. Model neighbours or trees as meshes. In the video: ++shift+a++ **Cube**, then ++s++ to scale and ++g++ to move it.
2. With the object selected, click **Site** or **Building** in [*Modeling > Shading*](../manual/modeling/shading.md).

## 7. Match and export

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/zero-7.mp4"></video>

1. In *Modeling > Surface*, set **Scope** to *Entire Model* and click [**Match**](../manual/modeling/surface.md#surface-matching).
2. Check with the [render mode](../manual/rendering.md) **Boundary Condition** (*Viewport Shading > Zonal*).
3. Assign thermal zones, space types and constructions in the [Inspector](../manual/inspector/index.md).
4. Click **Export .osm** (*Properties editor > Scene > Zonal*).

!!! note
    A picture is only a tracing aid: it is never exported. For a site photo or map, model the building first in a
    local coordinate system and set the **North Axis** in the Inspector (Building).
