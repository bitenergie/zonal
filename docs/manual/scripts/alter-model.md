# Alter or Add Model Elements

!!! reference "Reference"

    Panel
    :   Sidebar ‣ Zonal Data ‣ Scripts

    Folder
    :   Alter or Add Model Elements

Edit the model: zones, stories, windows, shading, photovoltaics, constructions, loads.

The pictures show each script before and after it runs, on a small example model.

## Add New Thermal Zone For Spaces With No Thermal Zone

Create one new thermal zone for every space that has none.

<figure markdown="span">
  ![Three rooms without a thermal zone, coloured by thermal zone.](../../img/scripts/add-zones-1.webp)
  <figcaption>Three rooms without a thermal zone, coloured by thermal zone.</figcaption>
</figure>

<figure markdown="span">
  ![Every room has its own zone.](../../img/scripts/add-zones-2.webp)
  <figcaption>Every room has its own zone.</figcaption>
</figure>

## Add Overhangs by Projection Factor

Add an overhang to the selected windows (sub surfaces, surfaces or spaces).

Variables
:   Projection Factor (Fraction) (0.5)<br>
    Offset (Fraction) (0)<br>
    Remove Existing Space Shading Groups (off)

Note
:   Acts on the **selection**

<figure markdown="span">
  ![Two selected windows.](../../img/scripts/overhangs-1.webp)
  <figcaption>Two selected windows.</figcaption>
</figure>

<figure markdown="span">
  ![An overhang above each window.](../../img/scripts/overhangs-2.webp)
  <figcaption>An overhang above each window.</figcaption>
</figure>

## Add Photovoltaics

Add simple photovoltaic generators to the selected surfaces and shading surfaces.

Variables
:   Choose Electric Load Center Distribution (choice: *New Electric Load Center Distribution*)<br>
    Fraction of Surface Area with Active Solar Cells (1)<br>
    Fixed Cell Efficiency (0.2)

Note
:   Acts on the **selection**

## Add Shading Controls

Create shading controls from a shading material and / or a switchable glazing construction.

Variables
:   Shading material (choice: *None*, *New Blind*, *New DaylightRedirectionDevice*, *New Shade*)<br>
    Switchable construction (choice: *None*)

## Assign Building Stories

Give every space without a story the story matching its lowest z coordinate.

<figure markdown="span">
  ![Three floors without building stories, coloured by building story.](../../img/scripts/building-stories-1.webp)
  <figcaption>Three floors without building stories, coloured by building story.</figcaption>
</figure>

<figure markdown="span">
  ![One story per floor level.](../../img/scripts/building-stories-2.webp)
  <figcaption>One story per floor level.</figcaption>
</figure>

## Change Shading Type

Set the selected top level shading groups to Site or Building shading.

Variables
:   Shading Type (choice: Site, Building)

Note
:   Acts on the **selection**

<figure markdown="span">
  ![A selected canopy that is Building shading (see the legend).](../../img/scripts/shading-type-1.webp)
  <figcaption>A selected canopy that is Building shading (see the legend).</figcaption>
</figure>

<figure markdown="span">
  ![The canopy is Site shading.](../../img/scripts/shading-type-2.webp)
  <figcaption>The canopy is Site shading.</figcaption>
</figure>

## Cleanup Origins

Move the origin of the selected spaces (and their shading / partition groups) to their bounding box minimum.

Note
:   Acts on the **selection**

## Export Selected Spaces to a new External Model

Copy the selected spaces into a new .osm file.

Variables
:   Save Export Spaces As (file)

Note
:   Acts on the **selection**, model unchanged

<figure markdown="span">
  ![Two of three rooms are selected.](../../img/scripts/export-spaces-1.webp)
  <figcaption>Two of three rooms are selected.</figcaption>
</figure>

<figure markdown="span">
  ![The exported file, imported into an empty scene.](../../img/scripts/export-spaces-2.webp)
  <figcaption>The exported file, imported into an empty scene.</figcaption>
</figure>

## Intersect Space Geometry

Intersect and match the surfaces of all spaces whose bounding boxes overlap.

<figure markdown="span">
  ![Two rooms share part of a wall, both sides facing outdoors.](../../img/scripts/intersect-space-1.webp)
  <figcaption>Two rooms share part of a wall, both sides facing outdoors.</figcaption>
</figure>

<figure markdown="span">
  ![The shared part is split off and matched.](../../img/scripts/intersect-space-2.webp)
  <figcaption>The shared part is split off and matched.</figcaption>
</figure>

## Make Selected Surfaces Adiabatic and Assign a Construction

Set the selected surfaces' boundary condition to Adiabatic and optionally assign a construction.

Variables
:   Pick a Construction For Selected Surfaces (Optional) (choice: &lt;none&gt;)

Note
:   Acts on the **selection**

<figure markdown="span">
  ![Two selected exterior walls, coloured by boundary condition.](../../img/scripts/adiabatic-1.webp)
  <figcaption>Two selected exterior walls, coloured by boundary condition.</figcaption>
</figure>

<figure markdown="span">
  ![Both walls are adiabatic.](../../img/scripts/adiabatic-2.webp)
  <figcaption>Both walls are adiabatic.</figcaption>
</figure>

## Merge Spaces From External File

Copy the spaces of another .osm into the model; spaces with the same name are replaced.

Variables
:   Select OSM File to Import Spaces From (file)

<figure markdown="span">
  ![A model with one room.](../../img/scripts/merge-spaces-1.webp)
  <figcaption>A model with one room.</figcaption>
</figure>

<figure markdown="span">
  ![The two rooms of the file are added.](../../img/scripts/merge-spaces-2.webp)
  <figcaption>The two rooms of the file are added.</figcaption>
</figure>

## Move Selected Surfaces to New Space

Create a space and move the selected surfaces (with their sub surfaces) into it.

Note
:   Acts on the **selection**

<figure markdown="span">
  ![One space in one thermal zone; the surfaces of its right half are selected.](../../img/scripts/new-space-1.webp)
  <figcaption>One space in one thermal zone; the surfaces of its right half are selected.</figcaption>
</figure>

<figure markdown="span">
  ![The selected surfaces form a new space, which has no thermal zone yet.](../../img/scripts/new-space-2.webp)
  <figcaption>The selected surfaces form a new space, which has no thermal zone yet.</figcaption>
</figure>

## Remove Hard Assigned Constructions

Reset the construction of every surface and sub surface so default construction sets apply.

Note
:   Asks for **confirmation**

<figure markdown="span">
  ![Two walls with hard assigned constructions, coloured by construction.](../../img/scripts/hard-constructions-1.webp)
  <figcaption>Two walls with hard assigned constructions, coloured by construction.</figcaption>
</figure>

<figure markdown="span">
  ![Both walls use the default constructions again.](../../img/scripts/hard-constructions-2.webp)
  <figcaption>Both walls use the default constructions again.</figcaption>
</figure>

## Remove Loads Directly Assigned to Spaces

Remove internal mass, people, lights, equipment, infiltration and outdoor air assigned to spaces.

Note
:   Asks for **confirmation**

## Remove Orphan Photovoltaics

Remove photovoltaics without a surface or distribution, plus empty distributions and inverters.

## Remove Orphan SubSurfaces

Remove sub surfaces that have no parent surface.

Note
:   Asks for **confirmation**

## Remove Photovoltaics

Remove the photovoltaics of the selected surfaces, optionally with empty distributions and inverters.

Variables
:   Remove Empty Electric Load Center Distribution And Orphaned Inverters? (choice: Yes, No)

Note
:   Acts on the **selection**

## Remove Unused ThermalZones

Remove thermal zones without spaces or equipment.

Note
:   Asks for **confirmation**

## Rename Thermal Zones Based On Space Names

Name every thermal zone after its first space (alphabetically), plus ' - Plus' for several.

<figure markdown="span">
  ![Zones named Zone 1 to Zone 3 (see the legend).](../../img/scripts/rename-zones-1.webp)
  <figcaption>Zones named <code>Zone 1</code> to <code>Zone 3</code> (see the legend).</figcaption>
</figure>

<figure markdown="span">
  ![Each zone is named after its space.](../../img/scripts/rename-zones-2.webp)
  <figcaption>Each zone is named after its space.</figcaption>
</figure>

## Set Interior Partition Height Above Floor

Move the upper edge of every interior partition surface to the given height.

Variables
:   Height (m) (1.7)

<figure markdown="span">
  ![A low interior partition.](../../img/scripts/partition-height-1.webp)
  <figcaption>A low interior partition.</figcaption>
</figure>

<figure markdown="span">
  ![The partition is 2.2 m high.](../../img/scripts/partition-height-2.webp)
  <figcaption>The partition is 2.2 m high.</figcaption>
</figure>

## Set Shading Controls

Assign a shading control to the selected sub surfaces (or remove it).

Variables
:   Set Shading Controls (choice: &lt;No Shading Control&gt;)

Note
:   Acts on the **selection**

## Set Window Property Frame and Divider

Assign a window frame and divider to the selected sub surfaces (or remove it).

Variables
:   Window Property Frame and Divider (choice: &lt;None&gt;)

Note
:   Acts on the **selection**

## Set Window to Wall Ratio

Add a window band to the selected exterior walls.

Variables
:   Window to Wall Ratio (Fraction) (0.4)<br>
    Offset (meters) (0.76)<br>
    Application Type (choice: Above Floor, Below Ceiling)

Note
:   Acts on the **selection**

<figure markdown="span">
  ![Two selected exterior walls.](../../img/scripts/window-ratio-1.webp)
  <figcaption>Two selected exterior walls.</figcaption>
</figure>

<figure markdown="span">
  ![A window band on each wall.](../../img/scripts/window-ratio-2.webp)
  <figcaption>A window band on each wall.</figcaption>
</figure>
