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

    Pick space types, zones, stories and constructions from a template, or set any OpenStudio field in the Inspector.

-   **Check it visually**

    ---

    Colour the model by surface type, boundary condition, zone or construction and search for what looks wrong.

-   **Export and simulate**

    ---

    One click writes the `.osm` that OpenStudio and EnergyPlus run. Results come back as heatmaps in the viewport.

</div>

## See it in action

A complete model in 40 seconds: a space, a window, a second space, matching and export.
New to Blender? The [Get started](get-started.md) page walks through every click.

<div class="zonal-window">
<video class="zonal-video" autoplay loop muted playsinline controls preload="metadata" src="img/walkthrough.mp4"></video>
</div>

## Showcase

Every building below was made inside Blender with Zonal: standard floor-plan scripts for the shape, then
Match Surfaces, window-to-wall ratio, overhangs and site shading. Colours show the render modes.

<div class="grid cards zonal-gallery" markdown>

-   ![Courtyard building coloured by surface type](img/showcase/courtyard.webp)

    **Courtyard**, 3 storeys, coloured by *surface type* (roof, wall, window).

-   ![U-shaped building with overhangs and a neighbouring block](img/showcase/u-shape.webp)

    **U-shape with a neighbour**, 4 storeys, window overhangs, site shading block, coloured by *boundary condition*.

-   ![H-shaped building coloured by thermal zone](img/showcase/h-shape.webp)

    **H-shape**, 3 storeys, coloured by *thermal zone*: perimeter and core zones are generated per floor.

-   ![Twelve-storey tower between two neighbouring blocks](img/showcase/tower.webp)

    **Tower in context**, 12 storeys, 45 % window-to-wall ratio, shading from neighbouring buildings.

-   ![T-shaped building with overhangs](img/showcase/t-shape.webp)

    **T-shape**, 3 storeys with overhangs by projection factor.

-   ![L-shaped building coloured by boundary condition](img/view-render-boundary.png)

    **L-shape**, 4 storeys, the model used throughout the [Reference manual](manual/index.md).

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
