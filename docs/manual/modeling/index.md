# Modeling

!!! reference "Reference"

    Editor
    :   3D Viewport

    Mode
    :   Object Mode

    Panel
    :   Sidebar ‣ Zonal ‣ Modeling

    Pie Menu
    :   ++ctrl+shift+o++

<figure markdown="span">
  ![The Modeling panel with its sub-panels](../../img/panel-modeling.png){ width="320" }
  <figcaption>The Modeling panel.</figcaption>
</figure>

The panel itself holds the [Info Tool](info-tool.md). The other tools are in its sections.

- [Draw Rectangle](draw-rectangle.md)
- [Info Tool](info-tool.md)
- [Surface](surface.md)
- [Cleanup](cleanup.md)
- [Subsurface](subsurface.md)
- [Spaces & Groups](spaces-groups.md)
- [Shading](shading.md)

## Pie Menu

++ctrl+shift+o++ opens Draw Rectangle, Separate Faces, Match Selection, Info Tool, Set Attributes, Color by Surface
Type and Color Off.

## Choosing a Geometry Tool

OpenStudio geometry can be made with several tools. The guidance below, including the FloorspaceJS and SketchUp Plug-in
columns of the matrix, is adapted from the [OpenStudio Coalition feature
overview](https://openstudiocoalition.org/about/features/) and extended with Zonal.

- **FloorspaceJS**, the geometry editor inside the OpenStudio Application, is typically quicker when simple geometry is
  enough and no 3D drawing files or geometry from other models are needed. It creates simpler elements that run faster.
- **The SketchUp Plug-in** may be needed for more complicated 3D shapes, or to work with third-party drawing and model
  files.
- **Zonal** covers the same ground as the SketchUp Plug-in inside Blender: free 3D modeling, the importers of OpenStudio
  and Blender, and IFC through [scripts](../scripts/ifc.md). Simple buildings can also be made quickly, by
  [extruding a floor plan](spaces-groups.md#create-spaces-from-diagram) or with the
  [shape generators](../scripts/building-shapes.md).

Geometry created in FloorspaceJS can be brought into SketchUp or Zonal as an `.osm` file, but FloorspaceJS does not
recognize geometry from any other source. In some cases it therefore makes sense to begin with simple forms in
FloorspaceJS and move on to SketchUp or Zonal for later, more detailed representations.

### Building Geometry Tool Matrix

| Feature | FloorspaceJS | SketchUp Plug-in | Zonal |
| --- | :---: | :---: | :---: |
| Trace 2D floor plans | X | X | X |
| Assign thermal zones, space types, construction sets | X | X | X |
| Add windows and doors | X | X | X |
| Add daylight controls | X | X | X |
| Building and window shading | X | X | X |
| Smooth transitions between OpenStudio Application and geometry editor | X | + | + |
| Standard building shapes (rectangle, L, T, U, H, courtyard) |  | X | X |
| Intersect and match surfaces | X | X | X |
| Draw complex 3D shapes |  | X | X |
| Import IDF, gbXML, OSM, SDD |  | X | X¹ |
| Import IFC |  |  | X² |
| Leverage third-party CAD files |  | X | X³ |
| Add detailed daylighting analysis elements |  | X | X⁴ |
| Plug-in specific OpenStudio Measures |  | X | ⁵ |

\+ You can move back and forth between the OpenStudio Application and the tool, but you are more likely to introduce
model errors unless you are careful. With Zonal, [Export .osm](../file.md#operators) builds a new model from the scene,
the templates, the Inspector and the node editor. The import reads [HVAC systems](../hvac/check-export.md#import) back, except
components the editor does not know. Space loads and other objects that you added in the OpenStudio Application are not
read back and can be missing from the next export.

1. SDD: result SDD files only, see [Import / Export](../file.md#operators).
2. With the [IFC scripts](../scripts/ifc.md), which need the Bonsai add-on.
3. Through Blender's importers, such as DXF (an extension), OBJ and STL: see
   [From a 2D drawing](../../workflows/from-2d-drawing.md) and [From a 3D model](../../workflows/from-3d-model.md).
4. [Illuminance maps and glare sensors](daylighting.md).
5. Zonal does not run Measures. The *user scripts* of the SketchUp Plug-in are ported to the
   [Scripts panel](../scripts/index.md).
