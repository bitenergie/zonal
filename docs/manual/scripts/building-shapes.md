# Create Standard Building Shapes

!!! reference "Reference"

    Panel
    :   Sidebar ‣ Zonal ‣ Scripts

    Folder
    :   Create Standard Building Shapes

Generate a stacked floor plan (stories, spaces, optional perimeter / core zoning). They run on an empty model and the result is **added** to the scene as a new collection.

All shape generators also take these variables: **Number of Floors** (1), **Floor to Floor Height (m)** (3.8),
**Plenum Height (m)** (1) and **Perimeter Zone Depth (m)** (4.57). With a perimeter depth of 0 the floor is split
into a few simple zones; with a depth above 0 every floor gets perimeter zones plus core zones. Each floor becomes a
building story (`Story 1`, `Story 2`, ...) and spaces are named `Story 1 West Perimeter Space`, `Story 1 Core Space`, and so on.

## Set Courtyard Floor Plan

Building around a central courtyard, with optional perimeter / core zoning, stacked in stories.

Variables
:   Building Length (m) (50)<br>
    Building Width (m) (30)<br>
    Courtyard Length (m) (15)<br>
    Courtyard Width (m) (5)

## Set H-Shape Floor Plan

H-shaped building with optional perimeter / core zoning, stacked in stories.

Variables
:   Building Length (m) (40)<br>
    Left Width (m) (40)<br>
    Center Width (m) (10)<br>
    Right Width (m) (40)<br>
    Left End Length (m) (15)<br>
    Right End Length (m) (15)<br>
    Left Upper End Offset (m) (15)<br>
    Right Upper End Offset (m) (15)

## Set L-Shape Floor Plan

L-shaped building with optional perimeter / core zoning, stacked in stories.

Variables
:   Building Length (m) (40)<br>
    Building Width (m) (40)<br>
    Lower End Width (m) (20)<br>
    Upper End Length (m) (20)

## Set Rectangular Floor Plan

Rectangular building with optional perimeter / core zoning, stacked in stories.

Variables
:   Building Length (m) (40)<br>
    Building Width (m) (20)

## Set T-Shape Floor Plan

T-shaped building with optional perimeter / core zoning, stacked in stories.

Variables
:   Building Length (m) (40)<br>
    Building Width (m) (40)<br>
    Upper End Width (m) (20)<br>
    Lower End Length (m) (20)<br>
    Left End Offset (m) (10)

## Set U-Shape Floor Plan

U-shaped building with optional perimeter / core zoning, stacked in stories.

Variables
:   Building Length (m) (40)<br>
    Left Width (m) (40)<br>
    Right Width (m) (40)<br>
    Left End Length (m) (15)<br>
    Right End Length (m) (15)<br>
    Left End Offset (m) (25)
