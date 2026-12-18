# IFC

!!! reference "Reference"

    Panel
    :   Sidebar ‣ Zonal ‣ Scripts

    Folder
    :   IFC

Scripts that build energy model data from IFC. They are not part of the SketchUp plug-in; the space boundary
processing follows [BIMxBEM](https://github.com/CyrilWaechter/BIMxBEM).

!!! note
    The IFC scripts use `ifcopenshell`, which Zonal does not bundle: install and enable the **Bonsai** add-on.
    They only read the IFC data; the file and the Bonsai project are never changed.

## Source

All IFC scripts share the **IFC File** field below the script selection: an `.ifc` or `.ifczip` file on disk
(`.ifcXML` cannot be read). Leave it empty to read the project open in **Bonsai**.

IFC2X3, IFC4 and IFC4.3 are supported. A site placed more than 1 km from the origin (national grid coordinates) is
moved back to the origin and reported.

## Which geometry script?

| Your file has | Use |
| --- | --- |
| Space boundaries (best: 2nd level) | **Space Boundaries** |
| `IfcSpace` objects, no boundaries | **Spaces** |
| Only walls, slabs, roofs, windows, ... | **Spaces from Building Elements** |

Run **Check Report** first to see which applies. Each of the three adds a new collection to the scene, so run only one.

## Typical order

1. **Check Report**
2. **Constructions** (saves a template file that the export reads)
3. One geometry script
4. After **Spaces** only: **Storeys, Zones and Site** and **Windows and Doors** (the other two geometry scripts
   already create windows and doors)
5. **Export OSM** as usual

Without the Constructions file (or another template that provides them), the surfaces refer to constructions that
have no layers, and doors with such a construction are translated to EnergyPlus as glass doors. **Spaces** assigns no
constructions: load a template with a default construction set.

## Scripts

| Script | What it does | Main variables |
| --- | --- | --- |
| **Check Report** | Write a Markdown or CSV report: schema, units, georeferencing, space boundary quality, missing materials and U-values. | Report file |
| **Materials** | IFC materials to OpenStudio materials, saved as a file. The export only carries materials that a construction uses, so run **Constructions** for those. | none |
| **Constructions** | Layer sets and other material definitions to constructions (plus *Reversed* variants), windows by U-value and an air wall. Saved as an **extra** template; your main template is kept. | none |
| **Space Boundaries** | Surfaces from the space boundaries: windows and doors, adjacency, ground contact, curtain walls, merged split faces. A suspended ceiling is paired with the slab above it across the void (both sides get the slab's construction). An interior boundary without a counterpart becomes adiabatic when another space is behind it, otherwise exterior. | Position preset (Custom / SIA 380); exterior and interior position (inside face, mid, core centre, outside face) |
| **Spaces** | One space per `IfcSpace` solid with matched surfaces. | Inside faces / mid wall; maximum wall and slab gap |
| **Spaces from Building Elements** | Find rooms as the air enclosed by the building elements. Leaks and unresolved rooms are reported and shown as lines. Elements at the outside air are listed, and walls whose IsExternal property disagrees are reported. | Mid wall / inner faces; voxel size; gap tolerance; leak search width; minimum room volume and width; plane snap distance; box detailed elements; max voxels (memory limit of the grid, about 40 MB per million voxels) |
| **Wall Centre Lines** | 2D plan lines of the walls per storey, joined at corners. Lines ending in the open are extended straight to the next line (*Extend Open Ends up to*, 0 = off), which splits large open areas. *Dissolve Parallel Lines within* unites parallel lines that are close to each other, which removes the thin strips left by walls drawn as one wall per layer (off by default, try 0.5 m). Storeys at nearly the same height are drawn as one plan (*Group Storeys within*, 0 = off). Room faces do not overlap: a block of rooms inside another room is linked to its surroundings by two lines. With *Create Room Faces* the rooms can go into **Create Spaces From Diagram**. | Exterior: inside face, mid, core centre, outside face, IFC axis. Interior: mid, core centre, IFC axis, either or both faces |
| **Storeys, Zones and Site** | Building stories, thermal zones from `IfcZone` / `IfcSpatialZone`, north axis and site location for the scene model. | What to import |
| **Windows and Doors** | Add IFC windows and doors to the scene model's surfaces. | Windows, doors, unfilled openings, window type, loose geometry |
| **Shading** | Shading surfaces from shading devices, *Shade* boundaries and optionally proxies or neighbouring geometry. | Sources; largest face or all faces |

With *Loose Geometry* (on by default) **Windows and Doors** also adds the whole outline of every opening, placed or
not, as `<name> Loose` to the *Zonal - Loose Geometry* collection (never exported). Edit these and use **Project Loose
Geometry** to fix openings by hand; remove the sub surface the script made first, or you get it twice.

*Core centre* is the middle of the load-bearing layer (by layer category or priority, else the thickest layer that is
neither insulation nor ventilated).

## Check the result

IFC files differ a lot in quality. Read the script messages (*Show Warnings*): they name the elements that were
skipped, guessed or replaced by defaults. Many files carry no thermal material data, so U-values then come from the
stated defaults. Where walls of different thickness meet, moved boundary positions can leave small steps. In files
with incomplete boundaries or walls, rooms can be open, merged or missing.
