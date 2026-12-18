# Alter or Add Model Elements

!!! reference "Reference"

    Panel
    :   Sidebar ‣ Zonal ‣ Scripts

    Folder
    :   Alter or Add Model Elements

Edit the model: zones, stories, windows, shading, photovoltaics, constructions, loads.

## Add New Thermal Zone For Spaces With No Thermal Zone

Create one new thermal zone for every space that has none.

## Add Overhangs by Projection Factor

Add an overhang to the selected windows (sub surfaces, surfaces or spaces).

Variables
:   Projection Factor (Fraction) (0.5)<br>
    Offset (Fraction) (0)<br>
    Remove Existing Space Shading Groups (off)

Note
:   Acts on the **selection**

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

## Change Shading Type

Set the selected top level shading groups to Site or Building shading.

Variables
:   Shading Type (choice: Site, Building)

Note
:   Acts on the **selection**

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

## Intersect Space Geometry

Intersect and match the surfaces of all spaces whose bounding boxes overlap.

## Make Selected Surfaces Adiabatic and Assign a Construction

Set the selected surfaces' boundary condition to Adiabatic and optionally assign a construction.

Variables
:   Pick a Construction For Selected Surfaces (Optional) (choice: &lt;none&gt;)

Note
:   Acts on the **selection**

## Merge Spaces From External File

Copy the spaces of another .osm into the model; spaces with the same name are replaced.

Variables
:   Select OSM File to Import Spaces From (file)

## Move Selected Surfaces to New Space

Create a space and move the selected surfaces (with their sub surfaces) into it.

Note
:   Acts on the **selection**

## Remove Hard Assigned Constructions

Reset the construction of every surface and sub surface so default construction sets apply.

Note
:   Asks for **confirmation**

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

## Set Interior Partition Height Above Floor

Move the upper edge of every interior partition surface to the given height.

Variables
:   Height (m) (1.7)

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
