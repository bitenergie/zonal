# Measures

!!! reference "Reference"

    Editor
    :   3D Viewport

    Panel
    :   Sidebar ‣ Zonal Data ‣ Scripts ‣ Measures

Runs OpenStudio measures on the model of the scene, on an `.osm` file, or [with every export](#run-on-export). Most measures are written in Ruby, so they run
in the OpenStudio CLI: set the **OpenStudio Application** in the [preferences](../preferences.md). It must not be older
than the OpenStudio version of the add-on, shown at the bottom of the preferences.

## Finding Measures { #finding-measures }

These folders are searched, with all their sub folders:

1. the **Measures Folder** of the [preferences](../preferences.md),
2. `OpenStudio/Measures` in your user folder: your own measures,
3. `BCL` in your user folder: measures downloaded with the OpenStudio Application.

A measure found several times is listed once: the first folder wins, and inside a folder the newest version.

There are three kinds. *Model measures* change the OpenStudio model and can run at once. *EnergyPlus measures* change the
`.idf`, and *reporting measures* evaluate a finished simulation: these two only run with an export.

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

## Run on Export { #run-on-export }

**Add to Export** puts the selected measure with its current arguments into the list *Run on Export*. The measures of the
list run with every export. The scene does not change, so nothing has to be undone. A measure can be in the list several
times with different arguments.

The arrow in front of a measure shows its arguments, the check box switches it off. The measures run from top to bottom,
each one on the result of the one before. The list is saved in the `.blend`.

| Kind | `.osm` | `.idf` | Other formats |
| --- | --- | --- | --- |
| Model measure | changes the model | changes the model | changes the model |
| EnergyPlus measure | step of the workflow | changes the file | left out |
| Reporting measure | step of the workflow | left out | left out |

A warning names the measures that were left out.

Steps of the workflow are in `workflow.osw` in the folder named after the `.osm`, with a copy of the measure. The
OpenStudio Application shows them in the tab *Measures* and runs them with the simulation. Their names start with
`Zonal:`. Each export replaces these steps; steps you add in the OpenStudio Application stay.

If a measure fails, nothing is exported and an existing file stays as it was. If a measure is not applicable, the export
goes on with a warning. Files a measure writes go to the folder `<file name>_measures` next to the exported file and are
overwritten by the next export.

The `.blend` contains only the choice and the arguments, not the measures. On another computer they must be in one of the
[measure folders](#finding-measures), else the export stops with a message. Blender does not respond while the measures
run.

!!! note
    OpenStudio empties fields of an `.idf` that refer to an object that does not exist. A warning names them.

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
