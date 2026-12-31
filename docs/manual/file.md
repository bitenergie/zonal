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
    writes an `.osm`. The [HVAC systems](hvac/index.md) of the node editor are included.

Import .osm
:   Reads an `.osm` back: one collection per space, one mesh object per surface, sub surface and shading surface.
    With *Import HVAC*, on by default, the systems of the file become nodes: see [HVAC Systems](hvac/check-export.md#import).
    What Zonal has no fields for is [kept](#keep-unknown-values).

The arrow next to each button opens a menu with the other formats. All are converted through the OpenStudio model.

| Format | Export | Import |
| --- | --- | --- |
| OpenStudio Model (`.osm`) | yes | yes |
| gbXML (`.xml`) | yes | yes |
| EnergyPlus (`.idf`) | yes | yes |
| SDD (`.xml`) | yes | result SDD files only |
| OpenStudio glTF (`.glb`, `.gltf`) | yes | yes |

### Keep Unknown Values { #keep-unknown-values }

An `.osm` or `.idf` contains more than Zonal can show: loads, simulation settings, design days, output variables, energy
management programs, photovoltaics, unusual components, single fields such as the g-functions of a ground heat exchanger.
With *Keep Unknown Values*, on by default, the import stores the model in the `.blend`, and every export puts these
things back.

- **What you change in Zonal wins.** A value of the file is only used where the scene still says the same as right after
  the import.
- What belongs to a deleted room or component is left out. A warning on export lists it.
- Constructions, schedules and space types of the file appear in the [library](library/index.md) without adding it as a
  template. If a template has one of the same name, that of the template is used; a warning on import lists the names.
- Simulation settings, site and design days of the file replace those of a template. If you import several files, the first
  one has the say.
- The original file is never changed, and it is no longer needed after the import.

The files are listed in *Template & Library* under *Kept from Imports*. The **X** removes one: its rooms and HVAC systems
stay, everything else is no longer exported.

!!! note
    Without *Import HVAC* the systems of an `.osm` are not kept either.

#### EnergyPlus files { #keep-unknown-idf }

OpenStudio cannot read every object of an `.idf`, among them all HVAC systems. Zonal keeps these objects as text. They come
back when you export an `.idf`; the other formats have no place for them, and a warning tells how many are left out.

- The HVAC systems do not appear in the node editor. They come back only as a whole: not if you add systems or ideal air
  loads in Zonal, and not if a zone they serve is gone. A warning gives the reason. The same goes for energy management (EMS)
  and Python programs.
- A setpoint schedule you choose for a zone in Zonal replaces that of the file.
- The file must have the version of EnergyPlus that Zonal exports. A warning names it if not; convert older files with the
  *IDFVersionUpdater* of EnergyPlus.
- OpenStudio joins several spaces in one zone. What refers to a single one of them is left out, and with it the HVAC systems.

### gbXML: the same room on both sides { #gbxml-same-room }

Revit writes some surfaces, often of the type *Air*, with the same room on both sides. Where such a surface closes the
room, for example as its only roof, it is imported as *Adiabatic*, without its openings; inside a room it is left out.
If another room lies directly behind it, up to 45 cm away, the two surfaces are matched instead, and split where they
overlap only in part. The other surface must be exterior in the file and have no openings.
*Show Errors and Warnings* gives the numbers, [Check Model](modeling/cleanup.md#check-model) with
*Compare With Imported gbXML* lists the surfaces. Set *Outdoors* for a real roof or outer wall.

### gbXML: ground and outdoors { #gbxml-ground }

The import sets *Ground* and *Outdoors* by the type of a surface in the file: slabs on grade, underground slabs and
underground walls lie on the ground, raised and exposed floors, roofs and exterior walls are outdoors. The file can say
otherwise in *exposedToSun*, or leave it out. Underground walls with windows or doors stay outdoors, since EnergyPlus
allows none on the ground. Surfaces between two rooms are not affected.
Surfaces that belong to no room are left out; *Show Errors and Warnings* names them.

### gbXML: surfaces facing the wrong way { #gbxml-facing }

Some gbXML files contain floors, ceilings and walls that face into their room, or call a ceiling a floor. If the file has
room shells, the import turns the first over and corrects the type of the others. Otherwise walls would get the sun from
the wrong side, and rooms could end up with two floors.
Surfaces for which the shell gives no clear answer stay as they are. *Show Errors and Warnings* gives the numbers.

### Windows as large as their wall { #full-size-windows }

Some Revit versions give every window in a gbXML file its own piece of wall of exactly the same size. EnergyPlus needs some
wall around a window, so the export makes windows and doors that fill their whole surface about 1 % smaller, alone or
together, and does the same with their partners in the next room. The objects in Blender stay as they are.

Exterior windows and doors that touch the edge of their wall are exported with a gap of 1 mm. Without it, EnergyPlus often
warns that the wall does not surround the window.

### Volume of the rooms { #zone-volume }

EnergyPlus finds the volume of a room only if neighboring surfaces share all their corners, and otherwise may calculate
with 10 m³. The export therefore calculates the volume of every closed room and enters it for its thermal zone, unless
you have set a *Volume* for the zone or the space yourself. For a room that is not closed, it takes the volume stated in
the gbXML file and warns about it. If there is none, EnergyPlus decides;
[Check Model](modeling/cleanup.md#check-model) shows what is missing.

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

Accurate Shadows
:   Set the shadow method of EnergyPlus to *PixelCounting*, on by default. The usual method (*PolygonClipping*) misses many
    shadows of concave surfaces such as L-shaped roofs, so too much sun gets in: up to 26 % too much in our
    test buildings. *PixelCounting* needs a graphics card with OpenGL; without one, EnergyPlus warns and uses the usual
    method. It takes shading surfaces as opaque, so models in which one has a transmittance schedule keep the usual method.
    *Open in OpenStudioApplication* always uses the default.

Untranslated
:   IDF only. Write the OpenStudio (`OS:`) objects as IDF text, without the EnergyPlus translation.

## Linked Files { #linked-files }

When you save the `.blend`, Zonal stores the paths of templates, weather file, results and exports in its folder or below
relative to it, so you can move the whole folder. Files elsewhere keep their full path.

Templates and weather files that scripts or measures wrote to the temporary folder while the scene was unsaved are copied
next to the `.blend` on the first save. Simulation results are not copied.

## Export After Saving { #export-after-saving }

With *Ask to Export After Saving* in the [Preferences](preferences.md), the dialog *Export Model?* opens after every save
of the `.blend`, but not after *Save Copy*. Click *Export*, or close the dialog to only save.

Format
:   `.osm`, gbXML, `.idf` or SDD. The extension of the file follows the format. SDD files get `_sdd` in their name, so
    they do not replace a gbXML file, which also ends in `.xml`.

File
:   A note appears if the file exists: exporting overwrites it, also if it is the file you imported.

The dialog starts with the format, file and options of the last export of the scene, or with an `.osm` next to the
`.blend`. They are written to the `.blend` with the next save. Files in the folder of the `.blend` are still found after you
move the whole folder. Exports with *Selection Only* and *Open in OpenStudioApplication* are not remembered; the dialog
always exports the whole scene.

## Tools

A collapsed sub-panel below the buttons.

Open in OpenStudioApplication
:   Export the scene (next to the `.blend` file, or to the temporary folder when it is unsaved) and open it in the
    OpenStudio Application. The executable is set in the [Preferences](preferences.md).

Show Errors and Warnings
:   List every warning of the last export or import and write it to the text `Zonal Report`.

!!! note
    If the OpenStudio bindings cannot be loaded, the panel shows the reason above the buttons.
