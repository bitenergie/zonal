# From a 2D drawing

Use this for floor plans in CAD formats. The drawing gives you lines; Zonal needs faces, so the work is closing the
lines into rooms and extruding them. The videos use a plan whose walls are drawn as double lines.

## 1. Get a DXF

Blender imports **DXF**, not DWG. Convert a `.dwg` first (for example with the free ODA File Converter, or *Save As DXF*
in your CAD program). Before you save, reduce the drawing to what you need: walls (or room outlines) only, one storey
per file or per layer, no hatches, text or dimensions. Use metres or millimetres consistently.

## 2. Import it

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/drawing-1.mp4"></video>

1. Blender has no built-in DXF importer: install one from *Edit > Preferences > Get Extensions* (search *DXF*).
2. *File > Import > AutoCAD DXF*. Check the **scale** so that one Blender unit is one metre (measure a known wall with the
   *Measure* tool).
3. The lines arrive as a **curve**. Select it (++a++), press ++f3++, type `mesh` and press ++enter++
   (*Object > Convert > Mesh*).

## 3. One line per wall

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/drawing-2.mp4"></video>

1. Press ++tab++ for edit mode and select everything. If the drawing carries stray Z values, run
   [**Flatten**](../manual/mesh-tools/2d-tools.md#flatten) (plane *XY*) first.
2. In [**Mesh Tools > 2D Tools**](../manual/mesh-tools/2d-tools.md) click
   [**Center Edge**](../manual/mesh-tools/2d-tools.md#center-edge).
3. Press ++f9++ and set **Max Distance** a little above the thickest wall (here `0.35`), and tick **Delete Originals**.

Each double-line wall is now one centre line, so neighbouring rooms share their boundary.

## 4. Close the corners and fill the rooms

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/drawing-3.mp4"></video>

1. Select all and click **Extend Open Edges**: inner walls now reach the outer ones.
2. At each outer corner, select the two edges (click, then ++shift++ click) and click **L-Trim**.
3. Select all and click [**Make Faces from Edges**](../manual/mesh-tools/2d-tools.md#make-faces-from-edges). Press ++3++
   (face select mode) and check that no room is missing; a gap in the outline is the usual reason.

Lines that cross each other need **Intersect All Edges** first.

## 5. Extrude rooms into spaces

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/drawing-4.mp4"></video>

1. Back in object mode, select the plan and click
   [**Create Spaces From Diagram**](../manual/modeling/spaces-groups.md#create-spaces-from-diagram).
2. Set **Floor Height** and **Number of Floors**, then **OK**.

Delete faces that are not rooms (stairs, courtyards) first, or give them as *Shading*. If the storeys differ, repeat
steps 2 to 5 for each drawing and move each result to its height (++g++ ++z++).

## 6. Intersect and match

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/drawing-5.mp4"></video>

In *Modeling > Surface*, set **Scope** to *Entire Model*, then click
[**Intersect**](../manual/modeling/surface.md#surface-matching) and **Match**. Walls between neighbouring rooms, and
floors between storeys, get the boundary condition `Surface`.

## 7. Windows

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/drawing-6.mp4"></video>

Windows drawn in the CAD file can be turned into faces the same way as the walls. Stand them in the plane of their wall,
select them, click **Move to Loose Geometry** and then
[**Project All**](../manual/modeling/subsurface.md#operators).

## 8. Attributes and export

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/drawing-7.mp4"></video>

1. Select surfaces of the spaces and click
   [**Set Attributes for Selected Spaces**](../manual/modeling/spaces-groups.md#set-attributes-for-selected-spaces): space
   type, thermal zone, story.
2. Click **[Export .osm](../manual/file.md)**.

!!! warning
    Imported curves (arcs, polylines with bulges) become many short edges. Simplify them in the CAD program, or run
    **Mesh > Clean Up > Merge by Distance** (++m++ in edit mode) before filling faces.
