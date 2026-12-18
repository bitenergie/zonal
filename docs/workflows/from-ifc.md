# From IFC (Bonsai)

Use this for BIM models. The IFC scripts read the IFC data and build spaces, surfaces, windows, stories and constructions.
They need the **Bonsai** add-on (it ships `ifcopenshell`); Zonal only reads the project, it never changes it.

1. **Open the model.** Load the IFC in Bonsai (*File > Open IFC Project*), or leave Bonsai out and type the path of an
   `.ifc` / `.ifczip` into the **IFC File** field of the [Scripts panel](../manual/scripts/index.md) (category **IFC**). Leave the field empty to use
   the project open in Bonsai.
2. **Check what the file offers.** Run [**Check Report**](../manual/scripts/ifc.md#scripts) (Markdown or CSV). It shows the schema, units, georeferencing,
   space boundary quality and missing materials. This decides step 4.
3. **Constructions.** Run **Constructions** first. It converts the material layer sets into OpenStudio constructions
   and saves them as an extra template that export reads. Without it surfaces have constructions without layers.
4. **Build the geometry.** Run one of these (each adds a new collection, so run only one):

    | Your file has | Run |
    | --- | --- |
    | Space boundaries (2nd level is best) | **Space Boundaries**: surfaces, windows, doors, adjacency, ground contact |
    | `IfcSpace` objects, no boundaries | **Spaces**, then **Windows and Doors** |
    | Only walls, slabs, roofs, windows | **Spaces from Building Elements**: finds rooms as enclosed air |

   Tip: to control where the surface sits in the wall, change the *exterior / interior position* (inside face, mid, core
   centre, outside face). A preset follows SIA 380.
5. **Complete the building.** After **Spaces** run **Storeys, Zones and Site** (stories, thermal zones, north axis, site
   location) and **Windows and Doors**. Optionally run **Shading** for shading devices and neighbours.
6. **When rooms are missing.** Read the messages ([**Show Errors and Warnings**](../manual/file.md#tools)). For *Spaces from Building Elements* try a
   smaller voxel size or a larger gap tolerance; leaks are shown as lines. Alternatively run **Wall Centre Lines** and
   build the rooms with [**Create Spaces From Diagram**](../manual/modeling/spaces-groups.md#create-spaces-from-diagram) (see [From a 2D drawing](from-2d-drawing.md)).
7. **Fix by hand.** Edit the result like any other model: loose geometry, [**Project Loose Geometry**](../manual/modeling/subsurface.md#operators) for windows, [**Match**](../manual/modeling/surface.md#surface-matching)
   after moving a space. Use the [Rendering modes](../manual/rendering.md) to find surfaces with the wrong boundary condition.
8. **Export.** **Export .osm** as usual. The *Constructions* template is added automatically; add a main template for
   schedules and loads.

Details of every IFC script are in [Scripts ‣ IFC](../manual/scripts/ifc.md).
