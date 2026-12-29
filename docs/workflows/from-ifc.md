# From IFC (Bonsai)

Use this for BIM models. The IFC scripts read the IFC data and build spaces, surfaces, windows, stories and
constructions. They need the **Bonsai** add-on (it ships `ifcopenshell`); Zonal only reads the project, it never changes
it. The videos use an office building with 82 rooms
(`AC20-Institute-Var-2.ifc`, KIT).

## 1. Choose the file

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/ifc-1.mp4"></video>

1. In the [Scripts panel](../manual/scripts/index.md) set the category to **IFC**.
2. Type the path of an `.ifc` / `.ifczip` into **IFC File**. Or load the model in Bonsai (*File > Open IFC Project*) and
   leave the field empty.

## 2. Check what the file offers

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/ifc-2.mp4"></video>

Run [**Check Report**](../manual/scripts/ifc.md#scripts) (Markdown or CSV). It shows the schema, units, georeferencing,
space boundary quality and missing materials. This decides step 4.

## 3. Constructions

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/ifc-3.mp4"></video>

Run **Constructions** first. It converts the material layer sets into OpenStudio constructions and saves them as an
extra template that export reads. Without it surfaces have constructions without layers.

## 4. Build the geometry

Run **one** of these (each adds a new collection):

| Your file has | Run |
| --- | --- |
| Space boundaries (2nd level is best) | **Space Boundaries**: surfaces, windows, doors, adjacency, ground contact |
| `IfcSpace` objects, no boundaries | **Spaces**, then step 5 |
| Only walls, slabs, roofs, windows | **Spaces from Building Elements**: finds rooms as enclosed air |

### Space Boundaries

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/ifc-4.mp4"></video>

To control where the surface sits in the wall, change the positions under **Variables** (inside face, mid, core centre,
outside face; slabs also top face). By default exterior surfaces are at the outside face, interior walls at mid and
interior slabs at the top face.

### Spaces from Building Elements

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/ifc-6.mp4"></video>

This script has many variables: scroll the sidebar down to reach **Run**. It searches
the whole building, which takes about 40 seconds here; the video skips the wait.

## 5. Complete the building

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/ifc-5.mp4"></video>

After **Spaces** run **Storeys, Zones and Site** (stories, thermal zones, north axis, site location) and **Windows and
Doors**. Optionally run **Shading** for shading devices and neighbours.

## 6. When rooms are missing

Read the messages ([**Show Errors and Warnings**](../manual/file.md#tools)). For *Spaces from Building Elements* try a
smaller voxel size or a larger gap tolerance; leaks are shown as lines. Alternatively run **Wall Centre Lines** and build
the rooms with [**Create Spaces From Diagram**](../manual/modeling/spaces-groups.md#create-spaces-from-diagram) (see
[From a 2D drawing](from-2d-drawing.md)).

## 7. Fix by hand

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/drawing-5.mp4"></video>

Edit the result like any other model: loose geometry,
[**Project Loose Geometry**](../manual/modeling/subsurface.md#operators) for windows,
[**Match**](../manual/modeling/surface.md#surface-matching) after moving a space. Use the
[Rendering modes](../manual/rendering.md) to find surfaces with the wrong boundary condition.

## 8. Export

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/zero-7.mp4"></video>

**Export .osm** as usual. While Bonsai is enabled, use *File > Export > OpenStudio Model (.osm)*. The *Constructions*
template is added automatically; add a main template for schedules and loads.

Details of every IFC script are in [Scripts ‣ IFC](../manual/scripts/ifc.md).
