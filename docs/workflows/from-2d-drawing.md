# From a 2D drawing

Use this for floor plans in CAD formats. The drawing gives you lines; Zonal needs faces, so the work is closing the
lines into rooms and extruding them.

1. **Get a DXF.** Blender imports **DXF**, not DWG. Convert a `.dwg` first (for example with the free ODA File Converter,
   or *Save As DXF* in your CAD program). Before you save, reduce the drawing to what you need: walls (or room outlines)
   only, one storey per file or per layer, no hatches, text or dimensions. Use metres or millimetres consistently.
2. **Import it.** Blender 5 has no built-in DXF importer: install one from *Edit > Preferences > Get Extensions* (search
   *DXF*), then use *File > Import > AutoCAD DXF*. Check the **scale** option so that one Blender unit is one metre
   (measure a known wall with the *Measure* tool). Put each storey at its own height, with ++g++ ++z++.
3. **Clean the lines.** Select the imported object and enter edit mode (++tab++). In [**Mesh Tools > 2D Tools**](../manual/mesh-tools/2d-tools.md):
    - [**Flatten**](../manual/mesh-tools/2d-tools.md#flatten) (plane *XY*) puts all vertices at one height (CAD drawings often carry stray Z values).
    - **Intersect All Edges** splits lines where they cross; **Trim Edges** and **Extend Open Edges** fix corners that
      do not meet. [**Center Edge**](../manual/mesh-tools/2d-tools.md#center-edge) merges the two lines of a double-line wall into one centre line. It works for
      the outer walls and also for the boundaries between spaces inside the building, so interior walls drawn as two
      lines become one shared boundary and neighbouring rooms no longer overlap.
    - [**Make Faces from Edges**](../manual/mesh-tools/2d-tools.md#make-faces-from-edges) fills every closed cell with a face. Check that no room is missing; a gap in the outline
      is the usual reason.
4. **Extrude rooms into spaces.** Pick the room faces and run [**Create Spaces From Diagram**](../manual/modeling/spaces-groups.md#create-spaces-from-diagram) (floor height, number of
   floors). Each room becomes one space with its walls, floor and roof. Delete faces that are not rooms (stairs,
   courtyards) first, or give them as *Shading*.
5. **Several storeys.** Repeat per storey, or copy a storey (++shift+d++) and move it up. Use **Create Spaces From
   Diagram** with *Number of Floors* only for identical floors.
6. **Intersect and match.** Run [**Intersect**](../manual/modeling/surface.md#surface-matching) and **Match** over the *Entire Model* so walls between neighbouring
   rooms (and floors between storeys) get the boundary condition `Surface`.
7. **Windows.** Windows drawn as lines or blocks in the CAD file can be turned into faces the same way, moved to
   *Zonal - Loose Geometry*, and then projected onto the walls with [**Project All**](../manual/modeling/subsurface.md#operators).
8. **Properties and export.** Set thermal zones, space types and stories ([**Set Attributes for Selected Spaces**](../manual/modeling/spaces-groups.md#set-attributes-for-selected-spaces)), then
   **[Export .osm](../manual/file.md)**.

!!! warning
    Imported curves (arcs, polylines with bulges) become many short edges. Simplify them in the CAD program, or
    run **Mesh > Clean Up > Merge by Distance** (++m++ in edit mode) before filling faces.
