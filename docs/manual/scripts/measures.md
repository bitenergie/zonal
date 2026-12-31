# Measures

!!! reference "Reference"

    Editor
    :   3D Viewport

    Panel
    :   Sidebar ‣ Zonal Data ‣ Scripts ‣ Measures

Runs OpenStudio measures on the model of the scene or on an `.osm` file. Most measures are written in Ruby, so they run
in the OpenStudio CLI: set the **OpenStudio Application** in the [preferences](../preferences.md). It must not be older
than the OpenStudio version of the add-on, shown at the bottom of the preferences.

## Finding Measures { #finding-measures }

These folders are searched, with all their sub folders:

1. the **Measures Folder** of the [preferences](../preferences.md),
2. `OpenStudio/Measures` in your user folder: your own measures,
3. `BCL` in your user folder: measures downloaded with the OpenStudio Application.

A measure found several times is listed once: the first folder wins, and inside a folder the newest version. Only
*model measures* are listed. EnergyPlus and reporting measures do not change the model.

Category
:   Limits the list. The button next to it searches the folders again.

Measure
:   The measure to run.

## Arguments

The arguments of the measure, with units in the label. The refresh button in the header asks the measure for its
arguments again. Press it when a list should show objects of the model, such as constructions or space types.

## Input / Output

Input
:   **Scene**: the model is built from the OpenStudio objects of the scene. **OSM File**: an existing `.osm` is loaded.

Output
:   **Save as .osm**: the changed model goes to a file and the scene stays untouched. With an empty path, a new file
    named after the measure is written next to the `.blend`. **Open in New Blender** also opens the result in a second
    Blender.

    **Update Active File**: the objects of the scene are replaced by the changed model.

!!! warning
    *Update Active File* does not change the [HVAC systems](../hvac/index.md) of the node editor. Systems a measure has
    added are only in the `.osm` kept in the folder `zonal_measures` next to the `.blend`, and the next export does not
    contain them. Use *Save as .osm* for HVAC measures. To edit the result, import that file into a new scene with
    *Import HVAC*.

After *Update Active File* that `.osm` is also the main [template](../library/index.md) of the scene, so that new
constructions, schedules and space types are exported again. Do not delete it while the scene uses it.
What the measure changed outside of rooms and nodes, such as loads and simulation settings, is
[kept](../file.md#keep-unknown-values) as well.

Other files a measure writes, such as tables, databases or images, are kept with both outputs: in a new folder in
`zonal_measures`, named after the `.blend`, the measure and the time. Some measures write a lot (the Radiance measure
over 100 MB per run). Zonal never deletes these folders.

## Backups { #backups }

Before *Update Active File* changes the scene, a copy of the `.blend` is saved in the folder `zonal_backups` next to it
(in the temp folder if the file was never saved). The newest five are kept. Both can be changed in the
[preferences](../preferences.md#measures). ++ctrl+z++ also undoes the change.

## Running

Run
:   Runs the measure. ++esc++ cancels it. If a measure is not applicable or fails, nothing is changed.

Messages appear in the status bar and the Info editor. The text *Zonal Measure Log* has all of them, with the output of
the CLI.

Some measures of the Building Component Library need the Ruby library `openstudio-extension`, which the CLI does not
contain. They end with a message that names the missing library.

!!! note
    A measure is a program with access to your files. Only run measures from sources you trust.
