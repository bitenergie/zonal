# Import / Export

!!! reference "Reference"

    Editor
    :   Properties editor ‣ Scene

    Panel
    :   Zonal

    Menu
    :   File ‣ Import and File ‣ Export

<figure markdown="span">
  ![The Zonal panel in the scene properties](../img/panel-file.png){ width="450" }
  <figcaption>The Zonal panel of the scene properties.</figcaption>
</figure>

## Operators

Export .osm
:   Reads the evaluated scene directly (no intermediate glTF file), builds the model with the OpenStudio API and
    writes an `.osm`.

Import .osm
:   Reads an `.osm` back: one collection per space, one mesh object per surface, sub surface and shading surface.

The arrow next to each button opens a menu with the other formats. All are converted through the OpenStudio model.

| Format | Export | Import |
| --- | --- | --- |
| OpenStudio Model (`.osm`) | yes | yes |
| gbXML (`.xml`) | yes | yes |
| EnergyPlus (`.idf`) | yes | yes |
| SDD (`.xml`) | yes | result SDD files only |
| OpenStudio glTF (`.glb`, `.gltf`) | yes | yes |

## Export Options

Shown in the file browser.

Selection Only
:   Export only the selected objects.

Apply Unit Scale
:   Multiply coordinates by the scene's *Unit Scale*, so that one Blender unit is *Unit Scale* metres. The import
    option of the same name does the inverse.

Placeholder Constructions
:   Create an empty construction for every construction name that no template provides.

Match Surfaces
:   Link coincident surfaces of different spaces.

Untranslated
:   IDF only. Write the OpenStudio (`OS:`) objects as IDF text, without the EnergyPlus translation.

## Tools

A collapsed sub-panel below the buttons.

Open in OpenStudioApplication
:   Export the scene (next to the `.blend` file, or to the temporary folder when it is unsaved) and open it in the
    OpenStudio Application. The executable is set in the [Preferences](preferences.md).

Show Errors and Warnings
:   List every warning of the last export or import and write it to the text `Zonal Report`.

!!! note
    If the OpenStudio bindings cannot be loaded, the panel shows the reason above the buttons.
