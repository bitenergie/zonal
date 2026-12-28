---
hide:
  - navigation
---

# Get started

Build, check and export a two-room model in about 20 minutes. This page is written for **beginners with little or no Blender experience**:
if Blender is new to you (or you come from SketchUp), read [Blender in five minutes](#blender-in-five-minutes) first, then follow the ten steps.

## Before you begin

- **Blender 5.0 or newer** (free, [blender.org](https://www.blender.org/download/)). The extension bundles the OpenStudio bindings.
- **Install Zonal**: *Edit > Preferences > Get Extensions > Repositories > + > Add Remote Repository*, paste
  `https://github.com/bitenergie/zonal/releases/latest/download/index.json`, then search for **Zonal** and click **Install**.
  Or drag the `zonal-<version>.zip` from the [Releases](https://github.com/bitenergie/zonal/releases) page into the Blender window.
  See [Dev > Setup](dev/setup.md) to build the zip yourself.
- **A mouse with a middle button** makes navigation easy. On a laptop, enable *Edit > Preferences > Input > Emulate 3 Button Mouse*
  (then ++alt+lmb++ replaces the middle button).

## Blender in five minutes

### The window

![The Blender window with the areas numbered](img/start/00-overview.webp)

1. **Toolbar**: the tools (Select, Move, Rotate, ...). Zonal adds the **Draw Rectangle Tool**.
2. **3D viewport**: where you model. Shortcut keys act on the area *under the mouse pointer*.
3. **Sidebar**: press ++n++ with the pointer over the viewport. Its tabs are *Item* (position and size of the selected object)
   and the two tabs with the Zonal panels, **Zonal** (modeling) and **Zonal Data** (library, search, results, scripts).
4. **Outliner**: the model tree, like SketchUp's Outliner. A **collection** is a folder of objects, and in Zonal a collection is a **space**.
5. **Properties editor**: scene, object and render settings. Zonal's **Export .osm** button is in *Scene > Zonal*.
6. **Timeline**: animation, ignore it.
7. **Header and tool settings**: menus and the options of the active tool.

### Moving around

| What you want | SketchUp | Blender |
| --- | --- | --- |
| Orbit | middle mouse | ++mmb++ drag |
| Pan | ++shift+mmb++ | ++shift+mmb++ drag |
| Zoom | wheel | mouse wheel |
| Zoom to the whole model | Zoom Extents | ++home++ |
| Zoom to the selection | Zoom Selection | ++numpad-period++ |
| Standard views | Standard Views | ++numpad-1++ front, ++numpad-3++ right, ++numpad-7++ top |
| Perspective / parallel | Camera menu | ++numpad-5++ |

### Doing things

| What you want | SketchUp | Blender |
| --- | --- | --- |
| Select | Select tool (++space++) | ++lmb++ click; ++shift+lmb++ adds; ++a++ all; ++alt+a++ none |
| Move / Rotate / Scale | ++m++ / ++q++ / ++s++ | ++g++ / ++r++ / ++s++, then type a number and press ++enter++ |
| Lock to an axis | arrow keys | after ++g++ press ++x++, ++y++ or ++z++ |
| Exact size | type in the Measurements box | **N > Item > Dimensions** |
| Rectangle tool | Rectangle (++r++) | **Draw Rectangle Tool** in the toolbar, for windows and doors |
| Push / Pull | Push/Pull | none: add a box, or select a face in Edit Mode and press ++e++ (extrude) |
| Group / Component | Group, Component | **Object**. Every OpenStudio surface is one object |
| Tags (layers) | Tags | **Collections**. A collection is a space |
| Entity Info | Entity Info | **Sidebar > Zonal > Properties** |
| Hide / unhide | Hide, Unhide All | ++h++ / ++alt+h++ |
| Delete | ++delete++ | ++x++ or ++delete++ |
| Undo | ++ctrl+z++ | ++ctrl+z++ (redo ++ctrl+shift+z++) |

### Four habits that differ from SketchUp

- **Select first, then act.** Press ++g++, move the mouse (or type `2`), confirm with ++lmb++ or ++enter++. ++esc++ or ++rmb++ cancels.
- **Selected is not active.** Several objects can be selected, but only the one you clicked last is *active*, and the Zonal panels edit
  the active one. Hold ++alt++ while editing a value to apply it to all selected objects.
- **Stay in Object Mode.** ++tab++ switches to Edit Mode (editing vertices and faces). Zonal works on whole objects, so you rarely need it.
- **One surface = one object.** SketchUp faces live inside a group. Here each wall, floor and roof is its own object; the
  **Separate Faces** button does that for you (step 5).

More shortcuts are in the [cheat sheet](cheat-sheet.md).

## Step by step

Each step has a short video. In the videos, the box in the lower left shows the keys and mouse buttons being pressed, and a coloured
circle around the pointer marks a click: yellow for the left button, blue for the right, green for the middle one.

### 1. Start a clean scene and open the Zonal tab

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="img/start/video/01.mp4"></video>

1. Start Blender and pick **General** on the splash screen (or *File > New > General*).
2. In the Outliner, right-click the collection **Collection** and choose **Delete Hierarchy**. This removes the default cube, light and camera.
3. Move the pointer over the viewport, press ++n++ and click the **Zonal** tab on the right edge of the sidebar.

### 2. Load the template

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="img/start/video/02.mp4"></video>

1. Click the tab **Zonal Data**, open **Template & Library** and click **Default** next to *Template*. This fills the name library with space types, construction sets and
   constructions that you pick from later.
2. To look at them, open **Library** and set **Kind** to *Construction Sets*.

### 3. Create a space

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="img/start/video/03.mp4"></video>

A space is a **collection**.

1. In the Outliner, right-click an empty spot and choose **New Collection**.
2. Double-click the new collection, type `Office` and press ++enter++.
3. Click it once so it is highlighted (the *active* collection). Everything you add now goes into `Office`.

### 4. Model the room

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="img/start/video/04.mp4"></video>

1. Hover the viewport, press ++shift+a++ and choose **Mesh > Cube**.
2. Open the **Item** tab of the sidebar. Click **Dimensions** X and type `5`, ++tab++, `4`, ++tab++, `3`, ++enter++.
3. Set **Location Z** to `1.5`. The cube is centred on its origin, so this puts the floor at `Z = 0`.
4. Press ++home++ to bring the model into view, and turn the mouse wheel to zoom out.
5. Press ++ctrl+a++ and choose **Scale**. Typing dimensions changes the object's *Scale*; applying it resets the scale to 1 and keeps the size,
   so snapping and tolerances work correctly.

### 5. Separate Faces

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="img/start/video/05.mp4"></video>

OpenStudio needs one object per surface.

1. Go back to the **Zonal** tab, open **Modeling** and click **Separate Faces**.
2. Every face becomes its own object, named after the box (`Cube`, `Cube 1`, ...), with its surface type (Wall, Floor, RoofCeiling) set from
   its direction. Click single faces to check.

### 6. Add a window

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="img/start/video/06.mp4"></video>

1. Drag with ++mmb++ to turn the view towards a wall, and zoom in.
2. Hold the **Add Cube** button in the toolbar until its menu opens, and choose **Draw Rectangle**. Keep **Clone to Loose Geometry** and
   **Auto Boundary** ticked (the defaults).
3. Click one corner **on the wall**, move, and click the opposite corner. A window appears on the wall
   (a **Door** when the rectangle touches the bottom edge of the wall, a **Skylight** on a roof).

A window is a **sub surface**: the tool draws it as *loose geometry* and **projects** it onto the wall behind. Loose geometry sits in the
collection `Zonal - Loose Geometry` and is never exported. To project by hand, untick **Auto Boundary**, draw (or select any mesh and click
**Move to Loose Geometry** in **Modeling > Subsurface**) and click **Project Selected**, or **Project All**. Projecting again replaces the
earlier result, so you can move the rectangle and project again.

!!! note "Why the window sits slightly in front of the wall"
    A window lies in the same plane as its wall. Two faces in one plane make the viewport flicker between them (**z-fighting**), so Zonal
    gives every sub surface a **Displace** modifier called `Zonal Displace`, which draws it 8 cm further out along its normal.
    This only changes what you see: the exported window lies on the wall. **Do not apply the modifier**, or the window really moves off
    the wall. More under [Subsurface](manual/modeling/subsurface.md#viewport-offset-and-z-fighting).

!!! warning "The rectangle must lie on the wall"
    The loose face is projected onto surfaces in the same plane, within the operator's **Tolerance** (1 mm by default).
    A rectangle floating 5 cm in front of the wall is ignored (the message says "loose faces ignored") unless you raise **Tolerance** in the
    panel that opens at the bottom-left of the viewport after clicking **Project Selected**. The Draw Rectangle tool snaps to the wall for you.

### 7. Assign properties

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="img/start/video/07.mp4"></video>

1. Pick the **Select** tool at the top of the toolbar and click a wall.
2. Close **Modeling** and open **Properties**. It shows and edits the active object. The values under **Space** belong to the *whole space*
   `Office`, so you set them once.
3. Click the **add** button next to **Thermal Zone**, type `Office Zone` and press ++enter++.
4. Click the **Construction Set** field and pick one from the list. Empty values mean "use the OpenStudio default".

The values under **Boundary** can stay on *Default*. Hold ++alt++ while changing a value to apply it to every selected surface.

### 8. Check the model with colours

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="img/start/video/08.mp4"></video>

1. Press ++alt+a++ to deselect everything, then open the **Viewport Shading** popover (the arrow at the right end of the
   viewport header) and go to its section **Zonal**.
2. Click **Surface Type**, **Boundary Condition** and **Thermal Zone** in turn. The legend is below the buttons.

There are also **Space Type**, **Building Story**, **Construction** and **Normal**; **Off** returns to Blender's own colours. These modes never
change the exported data, they help you spot a wall typed as a roof or a boundary left unset. Use **Surface Search** (tab **Zonal Data**) to select, for example,
all `Floor` surfaces, or all walls that face north.

### 9. Add a second space and match the walls

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="img/start/video/09.mp4"></video>

Rooms that touch share walls. EnergyPlus must know that two surfaces are the same wall seen from both rooms.

1. Create a collection `Corridor`, as in step 3, and click it.
2. Add a cube, as in step 4, with **Dimensions** `5`, `2`, `3` and **Location** Y `3`, Z `1.5`, so it touches the office wall. Apply the scale
   and click **Separate Faces**.
3. In **Modeling > Surface**, set **Scope** to *Entire Model* and click **Match**.
4. In the **Viewport Shading** popover, click **Boundary Condition**. To see the shared wall, press ++h++ to hide the selected corridor, turn the view with
   ++mmb++, then press ++alt+h++ to bring it back.

The shared wall now has the boundary condition `Surface` in both spaces and points to its partner. Walls that only partly overlap are
split so that the shared part is matched. **Unmatch** undoes it. Surfaces of the *same* space are never matched with each other.

### 10. Export

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="img/start/video/10.mp4"></video>

1. Open the **Scene** tab in the Properties editor (the cone and sphere icon), scroll down to **Zonal** and click **Export .osm**,
   or use *File > Export > OpenStudio Model (.osm)*. The arrow next to the button offers gbXML, IDF, SDD and glTF.
2. Choose a folder and a file name and confirm. The status bar reports how many surfaces were written.

Open the file in the OpenStudio Application (the **Tools** sub-panel has **Open in OpenStudioApplication**), or run it with the OpenStudio CLI.
If anything looks wrong, **Tools > Show Errors and Warnings** lists what the export repaired or skipped.

!!! tip "If something does not work"
    - **No Zonal tab**: hover the viewport and press ++n++; check that the extension is enabled in *Preferences > Add-ons*.
    - **A shared wall does not become `Surface`**: both rooms must be in different collections and share the same plane. Run **Match** again after moving a space.
    - **A window is missing**: the loose rectangle was not on the wall (see the warning in step 6).
    - **Pressing a key does nothing**: the pointer is over another area (Outliner, Properties editor).

## Next steps

- [Reference manual](manual/index.md): every panel in detail.
- [Cheat sheet](cheat-sheet.md): shortcuts on one page.
- [User scripts](manual/scripts/index.md): the Scripts panel and all 39 ported scripts (building shapes, window-to-wall ratio, overhangs, ...).
- [Dev](dev/setup.md): build, test and extend the add-on.
