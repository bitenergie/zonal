# From a 3D model

Use this when someone already gave you geometry. What you do depends on how much of the model structure the file
carries.

| Format | What you get | How to bring it in |
| --- | --- | --- |
| **gbXML** | Spaces, surfaces, openings, zones, constructions | Zonal [imports it directly](../manual/file.md#operators): *File > Import > gbXML (.xml) via OpenStudio* (or the arrow next to **Import .osm**) |
| **glTF** | Meshes; Zonal properties if the file came from OpenStudio or Zonal | *File > Import > OpenStudio glTF (.glb/.gltf)* reads the properties. Blender's own glTF importer gives plain meshes |
| **OBJ, STL** | Plain triangle meshes, no structure | Blender's *File > Import > Wavefront (.obj)* or *STL (.stl)* |
| **GeoJSON** | 2D footprints (and often a height attribute) | Needs a GIS importer extension for Blender, or convert the footprints to DXF / OBJ in a GIS program first |

## Files with structure (gbXML, OpenStudio glTF)

### 1. Import with Zonal

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/model-1.mp4"></video>

*File > Import > gbXML (.xml) via OpenStudio*. Each space becomes a collection, each surface and opening a mesh object.

### 2. Check the model

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/model-2.mp4"></video>

1. Click through the [Rendering modes](../manual/rendering.md) (*Viewport Shading > Zonal*): **Surface Type**, **Boundary Condition**, **Thermal Zone**.
2. Open [**Show Errors and Warnings**](../manual/file.md#tools) (*Scene > Zonal > Tools*) to read what the translator changed.
3. Edit what is wrong and **Export .osm** (or back to gbXML).

## Plain meshes (OBJ, STL, plain glTF, GeoJSON footprints)

### 3. Import and check units

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/model-3.mp4"></video>

1. *File > Import > Wavefront (.obj)* or *STL (.stl)*. These files carry no unit: scale the object (or the importer's
   *Scale*) so that one Blender unit is one metre.
2. Apply the transforms: select the object, ++ctrl+a++, **All Transforms**.

### 4. Make spaces

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/model-4.mp4"></video>

What to do depends on what the mesh is:

- **Closed volumes, or a building shell with interior walls** (typical for a CAD or BIM export): select it and run
  [**Create Spaces From Mesh**](../manual/modeling/spaces-groups.md#create-spaces-from-mesh), as in the video. It finds
  the enclosed volumes, splits partly overlapping walls and matches the shared ones. If rooms overlap or a partition
  ends inside a wall, tick **Intersect Faces First**.
- **One outer shell (a massing model)**: it is one space. Put the object in a collection named after the space, then
  [**Separate Faces**](../manual/modeling/surface.md#separate-faces).
- **Footprints with a height (GeoJSON, site plans)**: keep the footprint faces, [**Flatten**](../manual/mesh-tools/2d-tools.md#flatten)
  them (plane *XY*) and use **Create Spaces From Diagram** with the height from the file.

### 5. Shading objects

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/zero-6.mp4"></video>

Select terrain, trees and neighbours and use [**Set as Shading Surface**](../manual/modeling/shading.md#shading-surfaces)
(**Site** or **Building**).

### 6. Windows

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/zero-5.mp4"></video>

Meshes seldom label windows. Draw them with the [Draw Rectangle Tool](../manual/modeling/draw-rectangle.md), project
loose rectangles (**Project All**), or use
[**Set Window to Wall Ratio**](../manual/scripts/alter-model.md#set-window-to-wall-ratio) when you only need a ratio.

### 7. Match, set attributes, export

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/zero-7.mp4"></video>

Run [**Match**](../manual/modeling/surface.md#surface-matching), set the zone, space type and construction set in the
[Inspector](../manual/inspector/index.md), and **Export .osm**.

## Cleanup workflows

Imported geometry often has faults. Pick the one you see:

| What is wrong | Workflow |
| --- | --- |
| Walls made of many triangles | [Triangulated meshes](from-3d-model/triangulated-meshes.md) |
| Gaps between rooms, walls that do not line up | [Gaps between rooms](from-3d-model/gaps-between-rooms.md) |
| Roofs or ceilings that stop short of the walls | [Open roofs](from-3d-model/open-roofs.md) |
| Columns, small notches, walls that cross | [Columns and small details](from-3d-model/columns-and-details.md) |

All commands are described in [Modeling ‣ Cleanup](../manual/modeling/cleanup.md).
