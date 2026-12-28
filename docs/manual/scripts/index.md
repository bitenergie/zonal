# Scripts

!!! reference "Reference"

    Editor
    :   3D Viewport

    Panel
    :   Sidebar ‣ Zonal Data ‣ Scripts ‣ Classic Scripts

<figure markdown="span">
  ![The Scripts panel](../../img/panel-scripts.png){ width="320" }
  <figcaption>The Scripts panel.</figcaption>
</figure>

Python ports of the original OpenStudio SketchUp plug-in *user scripts*. All 39 scripts of the plug-in are available,
in the same folders. They work on an OpenStudio model, so nothing needs to be installed besides the add-on. The
additional [IFC](ifc.md) folder reads IFC data and needs the Bonsai add-on.

OpenStudio measures have their own sub panel, see [Measures](measures.md).

## Using the Panel

Folder
:   Script folder.

Script
:   Shown when the folder has more than one.

IFC File
:   IFC scripts only, see [IFC](ifc.md#source).

Run
:   Run the script. Messages appear in the status bar and the Info editor.

## Variables

The arguments of the script, with units in the label. Drop-downs that list model objects are filled from the input
model: press the refresh button in the header after the scene or the input file changed.

## Input / Output

Input
:   **Scene**: the model is built from the OpenStudio objects of the scene (same pipeline as *Export .osm*).
    **OSM File**: an existing `.osm` is loaded instead.

Output
:   **Update Scene**: the OpenStudio objects of the scene are replaced by the changed model (one collection per space;
    your collections are reused). Data that is not part of an OpenStudio model, such as Inspector entries, is not
    carried over. **Save as .osm**: the changed model goes to a new file and the scene stays untouched.

Special cases:

- **Shape generators** run on an empty model and **add** their spaces as a new collection.
- **Reports** write their file and never change the scene.
- **Visualization** scripts only change visibility or create view layers; they always use the scene.
- The **wizard** and **BCL weather** scripts do not change geometry. With *Update Scene* the wizard result becomes the
  scene template (`<blend name>_template.osm`) and the building defaults are set in the Inspector; the downloaded
  weather file becomes the Inspector weather file.
- Scripts that asked *Yes / No* in SketchUp show a confirmation dialog.

Paths starting with `//` are relative to the `.blend` file, or to Blender's working folder if it is unsaved.

## Help

Describes the selected script.

!!! note
    Scripts marked **selection** only touch the selected objects. A space counts as selected when all of its objects
    are selected.

## Script Folders

- [Create Standard Building Shapes](building-shapes.md)
- [Alter or Add Model Elements](alter-model.md)
- [Reports](reports.md)
- [Visualization](visualization.md)
- [Building Component Library](component-library.md)
- [On Demand Template Generators](templates.md)
- [IFC](ifc.md)

## Differences from the SketchUp Plug-in

- Interaction with SketchUp is replaced by Blender equivalents: the selection is the Blender selection, hiding
  entities is object visibility, SketchUp scenes (*pages*) are view layers, dialogs are confirmation pop-ups.
- *Get BCL Weather File* has no second dialog: type the city, then choose which search result to download with
  **Result Number** (all results are listed in the messages).
- *OSM Diagnostic Script* runs on the input model (scene or file) instead of asking for a file.
- The wizard fixes three problems of the original script (setters that do not exist in current OpenStudio, a
  misspelled key in the data file, and the skylight construction being stored as the overhead door).
