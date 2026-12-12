# Workflows

Four ways to get a building into Zonal, depending on what you start with. Every workflow ends the same way:
check the model with the [Rendering](interface-guide.md#rendering) modes, **Match** the shared walls, then **Export .osm**
(see [Get started](get-started.md), steps 8 to 10).

| You start with | Chapter |
| --- | --- |
| Nothing, or a picture (sketch, scan, aerial photo, plan image) | [From zero or a picture](#from-zero-or-a-picture) |
| A 2D drawing (DXF, DWG) | [From a 2D drawing](#from-a-2d-drawing) |
| A 3D model (gbXML, glTF, GeoJSON, OBJ, STL) | [From a 3D model](#from-a-3d-model) |
| An IFC project open in Bonsai | [From IFC](#from-ifc-bonsai) |

!!! tip
    Zonal reads **one thing**: Blender meshes. A space is a collection, a surface is a mesh face with a *Surface Type*.
    Anything Blender can import is a possible source; the work is turning its geometry into collections of surfaces.
    Meshes you only want to trace over belong in the `Zonal - Loose Geometry` collection (never exported).

## From zero or a picture

Use this when you have no digital model: model by hand, or trace a picture.

1. **Start clean.** *File > New > General*, delete the default cube, open the **Zonal** tab (++n++) and load a template
   in **Template & Library** (**Default** is enough to start).
2. **Optional: bring in a picture.** *Add > Image > Reference* (or drag a PNG / JPG into the viewport), then switch to the
   top view (++numpad-7++). Scale the image so a known distance matches: move it with ++g++, scale with ++s++, or type
   the size in the *Item* tab. Lock it (Outliner > selectability) so it is not picked while you draw.
3. **Draw the floor plan.** Pick one of:
    - **Shape generators** (*Scripts > Create Standard Building Shapes*) when the shape is a rectangle, L, T, U, H or
      courtyard; they create stacked stories with perimeter and core zones.
    - **Draw Rectangle Tool** with *Clone to Loose Geometry* and *Auto Boundary* unticked: real surfaces.
    - **Mesh Tools** (mesh edit mode): trace the walls as edges, then **Intersect All Edges** and
      **Make Faces from Edges**. **Trim Edges** and **Extend Open Edges** close gaps.
    - **Outline and Knife tool**: draw the outer outline as one face (Add > Mesh > Plane, or a closed loop and ++f++), then
      cut it into rooms with the **Knife** tool (++k++ in edit mode). Click along the wall lines; with *Snap* on the
      cuts follow vertices and edge midpoints. Press ++enter++ to confirm. Each cut splits the face, so the rooms share
      their edges.
    - **Image trace**: with the picture in the top view, click the corners of the walls in edit mode while snapping
      is off (the image is not geometry), or let Blender trace it: select the image and use *Object > Trace > Image to
      Grease Pencil*, then convert the result (*Object > Convert > Mesh*) and tidy it with **Mesh Tools**. Tracing
      works on clean black-on-white plans; photos need a manual trace.
    - **Extrude to Cursor and local scale**: in edit mode select one vertex or edge and ++ctrl+rmb++ at each corner of
      the plan: every click extrudes a new vertex and edge to the cursor, in the plane of the view (use the top view).
      To straighten a wall, set *Transform Orientation* to **Local** and scale the selected vertices to zero on one
      axis (++s++ ++x++ ++0++ ++enter++, or ++y++ for the other direction). They line up on a common line along the
      object's axes, so the wall is exactly straight or aligned with the grid. Then close the loop with ++f++.
4. **Make spaces.** Select the plan faces and run **Create Spaces From Diagram** (*Modeling > Spaces & Groups*): one
   collection per space and floor, with floor, roof and one wall per edge. Set **Floor Height** and **Number of Floors**.
   Or extrude with **Extrude 2D Faces** and **Separate Faces** if you want to model by hand.
5. **Add windows and doors.** Draw rectangles on the walls with the Draw Rectangle Tool (defaults give windows), or draw
   loose rectangles and use **Project Selected**. Use **Set Window to Wall Ratio** from the Scripts panel for whole facades.
6. **Add shading.** Model neighbours or trees as meshes and set them **Site / Building** shading (*Modeling > Shading*).
7. **Match and export.** Run **Match** once all spaces exist, assign thermal zones, space types and constructions in the
   [Inspector](interface-guide.md#search-and-inspector), then **Export .osm**.

!!! note
    A picture is only a tracing aid: it is never exported. For a site photo or map, model the building first in a
    local coordinate system and set the **North Axis** in the Inspector (Building).

## From a 2D drawing

Use this for floor plans in CAD formats. The drawing gives you lines; Zonal needs faces, so the work is closing the
lines into rooms and extruding them.

1. **Get a DXF.** Blender imports **DXF**, not DWG. Convert a `.dwg` first (for example with the free ODA File Converter,
   or *Save As DXF* in your CAD program). Before you save, reduce the drawing to what you need: walls (or room outlines)
   only, one storey per file or per layer, no hatches, text or dimensions. Use metres or millimetres consistently.
2. **Import it.** Blender 5 has no built-in DXF importer: install one from *Edit > Preferences > Get Extensions* (search
   *DXF*), then use *File > Import > AutoCAD DXF*. Check the **scale** option so that one Blender unit is one metre
   (measure a known wall with the *Measure* tool). Put each storey at its own height, with ++g++ ++z++.
3. **Clean the lines.** Select the imported object and enter edit mode (++tab++). In **Mesh Tools > 2D Tools**:
    - **Flatten to XY** puts all vertices at one height (CAD drawings often carry stray Z values).
    - **Intersect All Edges** splits lines where they cross; **Trim Edges** and **Extend Open Edges** fix corners that
      do not meet. **Center Edge** merges the two lines of a double-line wall into one centre line. It works for
      the outer walls and also for the boundaries between spaces inside the building, so interior walls drawn as two
      lines become one shared boundary and neighbouring rooms no longer overlap.
    - **Make Faces from Edges** fills every closed cell with a face. Check that no room is missing; a gap in the outline
      is the usual reason.
4. **Extrude rooms into spaces.** Pick the room faces and run **Create Spaces From Diagram** (floor height, number of
   floors). Each room becomes one space with its walls, floor and roof. Delete faces that are not rooms (stairs,
   courtyards) first, or give them as *Shading*.
5. **Several storeys.** Repeat per storey, or copy a storey (++shift+d++) and move it up. Use **Create Spaces From
   Diagram** with *Number of Floors* only for identical floors.
6. **Intersect and match.** Run **Intersect** and **Match** over the *Entire Model* so walls between neighbouring
   rooms (and floors between storeys) get the boundary condition `Surface`.
7. **Windows.** Windows drawn as lines or blocks in the CAD file can be turned into faces the same way, moved to
   *Zonal - Loose Geometry*, and then projected onto the walls with **Project All**.
8. **Properties and export.** Set thermal zones, space types and stories (**Set Attributes for Selected Spaces**), then
   **Export .osm**.

!!! warning
    Imported curves (arcs, polylines with bulges) become many short edges. Simplify them in the CAD program, or
    run **Mesh > Clean Up > Merge by Distance** (++m++ in edit mode) before filling faces.

## From a 3D model

Use this when someone already gave you geometry. What you do depends on how much of the model structure the file
carries.

| Format | What you get | How to bring it in |
| --- | --- | --- |
| **gbXML** | Spaces, surfaces, openings, zones, constructions | Zonal imports it directly: *File > Import > Import gbXML (.xml)* (or the arrow next to **Import .osm**) |
| **glTF** | Meshes; Zonal properties if the file came from OpenStudio or Zonal | *File > Import > Import OpenStudio glTF (.glb/.gltf)* reads the properties. Blender's own glTF importer gives plain meshes |
| **OBJ, STL** | Plain triangle meshes, no structure | Blender's *File > Import > Wavefront (.obj)* or *STL (.stl)* |
| **GeoJSON** | 2D footprints (and often a height attribute) | Needs a GIS importer extension for Blender, or convert the footprints to DXF / OBJ in a GIS program first |

### Files with structure (gbXML, OpenStudio glTF)

1. Import with the Zonal operator. Each space becomes a collection, each surface and opening a mesh object.
2. Open **Show Errors and Warnings** (*Scene > Zonal > Tools*) to read what the translator changed.
3. Check with the Rendering modes, edit what is wrong, and **Export .osm** (or back to gbXML).

### Plain meshes (OBJ, STL, plain glTF, GeoJSON footprints)

1. **Import and check units.** OBJ and STL carry no unit: scale the object (or the importer's *Scale*) so that one Blender
   unit is one metre. Apply scale and rotation (*Object > Apply > All Transforms*, ++ctrl+a++).
2. **Know what the mesh is.**
    - **Closed volumes or a building shell with interior walls** (typical for a CAD or BIM export): select it and run
      **Create Spaces From Mesh**. It finds the enclosed volumes, one collection per cell, with one surface per face,
      splits partly overlapping walls and matches the shared ones. If rooms overlap or a partition ends inside a wall,
      tick **Intersect Faces First**.
    - **One outer shell (a massing model)**: it is one space. Put the object in a collection named after the space,
      then **Separate Faces** so each face becomes a surface with a type from its direction.
    - **Footprints with a height (GeoJSON, site plans)**: keep the footprint faces, flatten them to one Z with **Flatten
      to XY**, and use **Create Spaces From Diagram** with the height (and storeys) from the file's attributes. The
      footprints of *neighbouring* buildings are better set as **Site** shading.
    - **Terrain, trees, neighbours**: select the objects and use **Set as Shading Surface** (Site or Building).
3. **Clean the mesh.** Triangulated exports split a wall into many triangles. Zonal merges coplanar triangles back into
   one face on export, but a lot of tiny faces is slow to check: in edit mode, **Mesh > Clean Up > Merge by Distance**
   and **Dissolve Limited** (++ctrl+x++ > *Limited Dissolve*) reduce them.
4. **Windows.** Meshes seldom label windows. Draw them with the Draw Rectangle Tool, or project loose rectangles
   (**Project All**). **Set Window to Wall Ratio** adds a band when you only need a ratio.
5. **Match, set attributes, export.** Run **Match**, set the zone, space type and construction set in the Inspector, and
   **Export .osm**.

## From IFC (Bonsai)

Use this for BIM models. The IFC scripts read the IFC data and build spaces, surfaces, windows, stories and constructions.
They need the **Bonsai** add-on (it ships `ifcopenshell`); Zonal only reads the project, it never changes it.

1. **Open the model.** Load the IFC in Bonsai (*File > Open IFC Project*), or leave Bonsai out and type the path of an
   `.ifc` / `.ifczip` into the **IFC File** field of the Scripts panel (category **IFC**). Leave the field empty to use
   the project open in Bonsai.
2. **Check what the file offers.** Run **Check Report** (Markdown or CSV). It shows the schema, units, georeferencing,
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
6. **When rooms are missing.** Read the messages (**Show Errors and Warnings**). For *Spaces from Building Elements* try a
   smaller voxel size or a larger gap tolerance; leaks are shown as lines. Alternatively run **Wall Centre Lines** and
   build the rooms with **Create Spaces From Diagram** (see [From a 2D drawing](#from-a-2d-drawing)).
7. **Fix by hand.** Edit the result like any other model: loose geometry, **Project Loose Geometry** for windows, **Match**
   after moving a space. Use the Rendering modes to find surfaces with the wrong boundary condition.
8. **Export.** **Export .osm** as usual. The *Constructions* template is added automatically; add a main template for
   schedules and loads.

Details of every IFC script are in [User scripts > IFC](user-scripts.md#ifc).
