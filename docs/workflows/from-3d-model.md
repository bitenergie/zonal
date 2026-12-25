# From a 3D model

Use this when someone already gave you geometry. What you do depends on how much of the model structure the file
carries.

| Format | What you get | How to bring it in |
| --- | --- | --- |
| **gbXML** | Spaces, surfaces, openings, zones, constructions | Zonal [imports it directly](../manual/file.md#operators): *File > Import > Import gbXML (.xml)* (or the arrow next to **Import .osm**) |
| **glTF** | Meshes; Zonal properties if the file came from OpenStudio or Zonal | *File > Import > Import OpenStudio glTF (.glb/.gltf)* reads the properties. Blender's own glTF importer gives plain meshes |
| **OBJ, STL** | Plain triangle meshes, no structure | Blender's *File > Import > Wavefront (.obj)* or *STL (.stl)* |
| **GeoJSON** | 2D footprints (and often a height attribute) | Needs a GIS importer extension for Blender, or convert the footprints to DXF / OBJ in a GIS program first |

## Files with structure (gbXML, OpenStudio glTF)

1. Import with the Zonal operator. Each space becomes a collection, each surface and opening a mesh object.
2. Open [**Show Errors and Warnings**](../manual/file.md#tools) (*Scene > Zonal > Tools*) to read what the translator changed.
3. Check with the [Rendering modes](../manual/rendering.md), edit what is wrong, and **Export .osm** (or back to gbXML).

## Plain meshes (OBJ, STL, plain glTF, GeoJSON footprints)

1. **Import and check units.** OBJ and STL carry no unit: scale the object (or the importer's *Scale*) so that one Blender
   unit is one metre. Apply scale and rotation (*Object > Apply > All Transforms*, ++ctrl+a++).
2. **Know what the mesh is.**
    - **Closed volumes or a building shell with interior walls** (typical for a CAD or BIM export): select it and run
      [**Create Spaces From Mesh**](../manual/modeling/spaces-groups.md#create-spaces-from-mesh). It finds the enclosed volumes, one collection per cell, with one surface per face,
      splits partly overlapping walls and matches the shared ones. If rooms overlap or a partition ends inside a wall,
      tick **Intersect Faces First**.
    - **One outer shell (a massing model)**: it is one space. Put the object in a collection named after the space,
      then [**Separate Faces**](../manual/modeling/surface.md#separate-faces) so each face becomes a surface with a type from its direction.
    - **Footprints with a height (GeoJSON, site plans)**: keep the footprint faces, flatten them to one Z with
      [**Flatten**](../manual/mesh-tools/2d-tools.md#flatten) (plane *XY*), and use **Create Spaces From Diagram** with the height (and storeys) from the file's attributes. The
      footprints of *neighbouring* buildings are better set as **Site** shading.
    - **Terrain, trees, neighbours**: select the objects and use [**Set as Shading Surface**](../manual/modeling/shading.md#shading-surfaces) (Site or Building).
3. **Clean the mesh.** Triangulated exports split a wall into many triangles. Zonal merges coplanar triangles back into
   one face on export, but a lot of tiny faces is slow to check: in edit mode, **Mesh > Clean Up > Merge by Distance**
   and **Dissolve Limited** (++ctrl+x++ > *Limited Dissolve*) reduce them.
4. **Windows.** Meshes seldom label windows. Draw them with the [Draw Rectangle Tool](../manual/modeling/draw-rectangle.md), or project loose rectangles
   (**Project All**). [**Set Window to Wall Ratio**](../manual/scripts/alter-model.md#set-window-to-wall-ratio) adds a band when you only need a ratio.
5. **Match, set attributes, export.** Run [**Match**](../manual/modeling/surface.md#surface-matching), set the zone, space type and construction set in the [Inspector](../manual/inspector/index.md), and
   **Export .osm**.
