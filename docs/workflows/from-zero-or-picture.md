# From zero or a picture

Use this when you have no digital model: model by hand, or trace a picture.

1. **Start clean.** *File > New > General*, delete the default cube, open the **Zonal** tab (++n++) and load a template
   in [**Template & Library**](../manual/library/index.md) (**Default** is enough to start).
2. **Optional: bring in a picture.** *Add > Image > Reference* (or drag a PNG / JPG into the viewport), then switch to the
   top view (++numpad-7++). Scale the image so a known distance matches: move it with ++g++, scale with ++s++, or type
   the size in the *Item* tab. Lock it (Outliner > selectability) so it is not picked while you draw.
3. **Draw the floor plan.** Pick one of:
    - [**Shape generators**](../manual/scripts/building-shapes.md) (*Scripts > Create Standard Building Shapes*) when the shape is a rectangle, L, T, U, H or
      courtyard; they create stacked stories with perimeter and core zones.
    - [**Mesh Tools**](../manual/mesh-tools/index.md) (mesh edit mode): trace the walls as edges, then [**Intersect All Edges**](../manual/mesh-tools/2d-tools.md#intersect-all-edges) and
      **Make Faces from Edges**. **Trim Edges** and **Extend Open Edges** close gaps.
    - **Outline and Knife tool**: draw the outer outline as one face (Add > Mesh > Plane, or a closed loop and ++f++), then
      cut it into rooms with the **Knife** tool (++k++ in edit mode). Click along the wall lines; with *Snap* on the
      cuts follow vertices and edge midpoints. Press ++enter++ to confirm. Each cut splits the face, so the rooms share
      their edges.
    - **Image trace**: with the picture in the top view, click the corners of the walls in edit mode while snapping
      is off (the image is not geometry), or let Blender trace it: select the image and use *Object > Trace > Image to
      Grease Pencil*, then convert the result (*Object > Convert > Mesh*) and tidy it with **Mesh Tools**. Tracing
      works on clean black-on-white plans; photos need a manual trace.
    - **Extrude to Cursor and local scale**: in edit mode select one vertex or edge and ++ctrl+rmb++ at each corner of
      the plan: every click extrudes a new vertex and edge to the cursor, in the plane of the view (use the top view).
      To straighten a wall, set *Transform Orientation* to **Local** and scale the selected vertices to zero on one
      axis (++s++ ++x++ ++0++ ++enter++, or ++y++ for the other direction). They line up on a common line along the
      object's axes, so the wall is exactly straight or aligned with the grid. Then close the loop with ++f++.
4. **Make spaces.** Select the plan faces and run [**Create Spaces From Diagram**](../manual/modeling/spaces-groups.md#create-spaces-from-diagram) (*Modeling > Spaces & Groups*): one
   collection per space and floor, with floor, roof and one wall per edge. Set **Floor Height** and **Number of Floors**.
   Or extrude with [**Extrude 2D Faces**](../manual/mesh-tools/3d-tools.md#extrude-2d-faces) and [**Separate Faces**](../manual/modeling/surface.md#separate-faces) if you want to model by hand.
5. **Add windows and doors.** Draw rectangles on the walls with the [Draw Rectangle Tool](../manual/modeling/draw-rectangle.md) (defaults give windows), or draw
   loose rectangles and use [**Project Selected**](../manual/modeling/subsurface.md#operators). Use [**Set Window to Wall Ratio**](../manual/scripts/alter-model.md#set-window-to-wall-ratio) from the Scripts panel for whole facades.
6. **Add shading.** Model neighbours or trees as meshes and set them **Site / Building** shading (*[Modeling > Shading](../manual/modeling/shading.md)*).
7. **Match and export.** Run [**Match**](../manual/modeling/surface.md#surface-matching) once all spaces exist, assign thermal zones, space types and constructions in the
   [Inspector](../manual/inspector/index.md), then **Export .osm**.

!!! note
    A picture is only a tracing aid: it is never exported. For a site photo or map, model the building first in a
    local coordinate system and set the **North Axis** in the Inspector (Building).
