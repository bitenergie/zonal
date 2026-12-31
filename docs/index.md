---
hide:
  - navigation
  - toc
---

<div class="zonal-hero" markdown>
<div class="zonal-hero__text" markdown>

<span class="zonal-badge">Beta &middot; in testing</span>

# Model buildings in Blender. Simulate in OpenStudio.

Zonal lets you build a building energy model in Blender and export it to OpenStudio. Draw or import the geometry,
assign spaces, zones, constructions and schedules, check the model visually and export it for simulation with
OpenStudio / EnergyPlus in one click. Existing OpenStudio models can be imported back into Blender to edit them.

[Get started](get-started.md){ .md-button .md-button--primary }
[Reference manual](manual/index.md){ .md-button }

</div>
<div class="zonal-hero__img" markdown>
![A four-storey model: the storeys lift apart, change colour and settle again](img/hero.webp)
</div>
</div>

## What you get

<div class="grid cards" markdown>

-   :lucide-pencil-ruler:{ .lg .middle } **Draw surfaces**

    ---

    Draw Surface and Draw Rectangle tools with snapping, automatic face separation and loose geometry for windows.

-   :lucide-layers:{ .lg .middle } **Spaces are collections**

    ---

    A collection is a space. Zones, stories, space types and construction sets come from a template and name library.

-   :lucide-link:{ .lg .middle } **Surface matching**

    ---

    Adjacent surfaces of different spaces are matched and linked automatically, splitting partial overlaps.

-   :lucide-search:{ .lg .middle } **Search and inspect**

    ---

    Select surfaces by type, orientation, construction or boundary condition and edit every OpenStudio field.

-   :lucide-chart-no-axes-combined:{ .lg .middle } **Show results**

    ---

    Animate EnergyPlus results from the `.sql` file as heatmaps and value labels in the viewport.

-   :lucide-file-output:{ .lg .middle } **Export anywhere**

    ---

    Export to `.osm`, gbXML, SDD and IDF, and import the same formats back into Blender.

</div>

## How it works

<div class="grid cards zonal-steps" markdown>

-   **Model in Blender**

    ---

    Every collection is a **space**, every face a **surface**. Draw, extrude or import geometry with the tools you already know.

-   **Describe with OpenStudio**

    ---

    Pick space types, zones, stories and constructions from a template, or set any OpenStudio field in the Inspector. Draw [HVAC systems](manual/hvac/index.md) as nodes.

-   **Check it visually**

    ---

    Colour the model by surface type, boundary condition, zone or construction and search for what looks wrong.

-   **Export and simulate**

    ---

    One click writes the `.osm` that OpenStudio and EnergyPlus run. Results come back as heatmaps in the viewport.

</div>

## See it in action

What Zonal does with real building models. Every picture is Blender's 3D viewport.
New to Blender? The [Get started](get-started.md) page walks through every click.

<div class="grid cards zonal-gallery" markdown>

-   ![An office building: left the IFC elements, right the energy model](img/showcase/feature-ifc.webp)

    **IFC import.** Left the BIM model, right the energy model made from it: spaces, windows, constructions and adjacency. [Workflow](workflows/from-ifc.md)

-   ![The same rooms before and after Rebuild Rooms](img/showcase/feature-cleanup.webp)

    **Cleanup.** An imported gbXML file before (left) and after (right) *Rebuild Rooms*: gaps closed, walls straightened, shared walls matched. [Cleanup](manual/modeling/cleanup.md)

-   ![Rooms with illuminance maps, daylighting controls and glare sensors](img/showcase/feature-daylighting.webp)

    **Daylighting.** Illuminance maps (cyan), daylighting controls (yellow) and glare sensors (magenta), added to all selected rooms at once. [Daylighting](manual/modeling/daylighting.md)

-   ![Zone temperatures as a heatmap with value labels](img/showcase/feature-results.webp)

    **Results.** Zone temperatures of an EnergyPlus run on a July afternoon, as a heatmap with labels. Play the timeline to see them change. [Results](manual/results/index.md)

-   ![An open storey coloured by boundary condition](img/showcase/feature-matching.webp)

    **Surface matching.** Green walls and floors are matched with the room next door, blue ones face the outside. [Surface matching](manual/modeling/surface.md#surface-matching)

-   ![One building in four render modes](img/showcase/feature-modes.webp)

    **Render modes.** One model, from left to right by *surface type*, *boundary condition*, *building story* and *thermal zone*. [Rendering](manual/rendering.md)

</div>

## Showcase

Two imported buildings, and four made with the [shape generators](manual/scripts/building-shapes.md), Match, window-to-wall ratio,
overhangs and site shading. The colours are the [render modes](manual/rendering.md).

<div class="grid cards zonal-gallery" markdown>

-   ![Four-storey office building with a curved roof](img/showcase/institute.webp)

    **Institute building from IFC**, 82 rooms on 5 levels with 206 windows, made by the script *Space Boundaries* and *Rebuild Rooms*. Model: AC20-Institute-Var-2, KIT.

-   ![Large office building without its roof](img/showcase/headquarters.webp)

    **Headquarters from gbXML**, a gbXML sample file after *Rebuild Rooms*, roofs hidden.

-   ![Courtyard building coloured by surface type](img/showcase/courtyard.webp)

    **Courtyard**, 4 storeys with overhangs, coloured by *surface type*.

-   ![U-shaped building between two neighbouring blocks](img/showcase/u-shape.webp)

    **U-shape with neighbours**, 4 storeys, window overhangs and site shading, coloured by *boundary condition*.

-   ![H-shaped building coloured by thermal zone](img/showcase/h-shape.webp)

    **H-shape**, 3 storeys, coloured by *thermal zone*: perimeter and core zones are generated per floor.

-   ![Twelve-storey tower between neighbouring blocks](img/showcase/tower.webp)

    **Tower in context**, 12 storeys, 45 % window-to-wall ratio, shading from neighbouring buildings.

</div>

## Formats

| Format | File type | Export | Import |
| --- | --- | :---: | :---: |
| OpenStudio Model | `.osm` | :lucide-check: | :lucide-check: |
| gbXML | `.xml` | :lucide-check: | :lucide-check: |
| EnergyPlus Input Data File (IDF) | `.idf` | :lucide-check: | :lucide-check: |
| Standard Data Dictionary (SDD) | `.xml` | :lucide-check: | Result SDD files only |
| glTF (binary or separate files) | `.glb`, `.gltf` | :lucide-check: | :lucide-check: |
| EnergyPlus results (SQLite), shown as heatmaps and value labels in the viewport | `.sql` | | :lucide-check: |

Imported models are rebuilt as Blender spaces (collections) and surfaces (mesh objects).
Templates in `.osm` or `.idf` format provide space types, construction sets and schedules as defaults for a new model.

## Where to go next

<div class="grid cards" markdown>

-   :lucide-rocket:{ .lg .middle } **[Get started](get-started.md)**

    ---

    Ten illustrated steps, with SketchUp-to-Blender translation tables for first-time Blender users.

-   :lucide-book-open:{ .lg .middle } **[Reference manual](manual/index.md)**

    ---

    One page for every panel, tool and option.

-   :lucide-keyboard:{ .lg .middle } **[Cheat sheet](cheat-sheet.md)**

    ---

    Shortcuts and the habits that differ from SketchUp, on one page.

-   :lucide-scroll-text:{ .lg .middle } **[User scripts](manual/scripts/index.md)**

    ---

    39 ready-made scripts: building shapes, window ratios, overhangs, reports and the template wizard.

</div>
