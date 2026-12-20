# 2D Tools

!!! reference "Reference"

    Editor
    :   3D Viewport

    Mode
    :   Edit Mode

    Panel
    :   Sidebar ‣ Zonal ‣ Mesh Tools ‣ 2D Tools

The tools work in the world XY plane. Run [Flatten to XY](#flatten-to-xy) first if the mesh is not flat.

Every tool except *Flatten to XY* has a **Tolerance** in *Adjust Last Operation*.

## Intersect All Edges

Split the selected edges where they cross, where a vertex lies on another edge and where they overlap.

![Two slanted lines crossing a horizontal line, before and after the edges are split at the crossings](../../img/reference/mesh_intersection.png)

## T-Trim

Extend or trim the selected edges to the **active** edge and split it there.

![A vertical line extended to the active horizontal line, which is split there](../../img/reference/mesh_t-trim.png)

## L-Trim

Extend or trim exactly two selected edges to their common corner.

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

## Flatten to XY

Set the world Z of the selected vertices (all, if none are selected) to one value.

Z
:   World height.

Use Active Vertex
:   Take Z from the active vertex.

![A tilted mesh, before and after its vertices are set to the same height](../../img/reference/mesh_flatten_to-xy.png)
