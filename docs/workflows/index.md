# Workflows

Four ways to get a building into Zonal, depending on what you start with. Every workflow ends the same way:
check the model with the [Rendering](../manual/rendering.md) modes, **Match** the shared walls, then **Export .osm**
(see [Get started](../get-started.md), steps 8 to 10).

| You start with | Chapter |
| --- | --- |
| Nothing, or a picture (sketch, scan, aerial photo, plan image) | [From zero or a picture](from-zero-or-picture.md) |
| A 2D drawing (DXF, DWG) | [From a 2D drawing](from-2d-drawing.md) |
| A 3D model (gbXML, glTF, GeoJSON, OBJ, STL) | [From a 3D model](from-3d-model.md) |
| An IFC project open in Bonsai | [From IFC](from-ifc.md) |

Once the building is complete, [An HVAC system](hvac-system.md) adds heating to it, simulates it and shows the results.

Imported geometry often needs repair. The **Cleanup** commands are shown in the subpages of
[From a 3D model](from-3d-model.md#cleanup-workflows).

Each task has a short video. The box in the lower left shows the keys and mouse buttons being pressed, and a coloured
circle around the pointer marks a click: yellow for the left button, blue for the right, green for the middle one.

!!! tip
    Zonal reads **one thing**: Blender meshes. A space is a collection, a surface is a mesh face with a *Surface Type*.
    Anything Blender can import is a possible source; the work is turning its geometry into collections of surfaces.
    Meshes you only want to trace over belong in the `Zonal - Loose Geometry` collection (never exported).
