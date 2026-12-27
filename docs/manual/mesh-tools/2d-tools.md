# 2D Tools

!!! reference "Reference"

    Editor
    :   3D Viewport

    Mode
    :   Edit Mode

    Panel
    :   Sidebar ‣ Zonal ‣ Mesh Tools ‣ 2D Tools

The tools work in the world XY plane. Run [Flatten](#flatten) with the plane *XY* first if the mesh is not flat.

Every tool except *Flatten* has a **Tolerance** in *Adjust Last Operation*.

## Intersect All Edges

Split the selected edges where they cross, where a vertex lies on another edge and where they overlap.

![Two slanted lines crossing a horizontal line, before and after the edges are split at the crossings](../../img/reference/mesh_intersection.png)

## T-Trim

Extend or trim the selected edges to the line of the **active** edge and split it there.

The edges do not have to touch. If the active edge does not reach the meeting point, it is extended. A selected edge in
line with the active edge is extended too when the meeting point lies in the gap between them, so three separate edges
become one T junction.

The edges may be in different objects in Edit Mode. Ends in the same object are joined; ends in another object are moved
to the same place.

![A vertical line extended to the active horizontal line, which is split there](../../img/reference/mesh_t-trim.png)

## L-Trim

Extend or trim two selected edges to their common corner.

The two edges may be in different objects. With several objects in Edit Mode you can also select two edges in each of
them; every object then gets its own corner.

![A horizontal and a vertical line joined at their common corner](../../img/reference/mesh_l-trim.png)

## Center Edge

Create an edge halfway between every pair of parallel selected edges, over the length where they overlap.

Max Distance
:   Ignore edges farther apart (0 = any).

Angle
:   Edges within this angle count as parallel.

Delete Originals
:   Remove the two source edges.

![The two long sides of a narrow rectangle replaced by one edge halfway between them](../../img/reference/mesh_center-edge.png)

## Make Faces from Edges

Split the selected edges at their intersections and fill every closed cell with a face. Faces do not overlap and
dangling edges are ignored.

![An L-shaped outline of edges, before and after its closed cells are filled with faces](../../img/reference/mesh_face-from-edge.png)

## Extend Open Edges

Extend the free end of a selected edge until it hits another selected edge.

Max Length
:   Longest extension.

![Short inner lines of an L-shaped floor plan, before and after they are extended to the neighbouring edges](../../img/reference/mesh_extend-open-edges.png)

## Flatten

Move the selected vertices (all, if none are selected) along a normal onto one plane.

Plane
:   *Selection*: normal of the bounding rectangle (best fit plane) of the selected vertices. *Active Edge*: the
    vertical plane along the active edge. *XY*, *XZ*, *YZ*: the world planes.

Reference
:   Where the plane lies. *Center*: halfway between the outermost vertices. *Average*: average of all vertices.
    *Active*: the active vertex, edge or face. *Front* / *Back*: the outermost vertex toward / away from the viewer
    of the Top (XY), Front (XZ) or Right (YZ) view; other planes use the view closest to their normal. *Value*: a
    given position.

Position
:   Distance of the plane from the world origin (*Value* only).

![A tilted mesh, before and after its vertices are set to the same height](../../img/reference/mesh_flatten_to-xy.png)
