# Blender cheat sheet

Keys act on the area under the mouse pointer. Details: [Get started](get-started.md) · [Reference manual](manual/index.md).

## View and select

| Key | Action | Key | Action |
| --- | --- | --- | --- |
| ++n++ | Sidebar (tabs Zonal and Zonal Data) | ++lmb++ / ++shift+lmb++ | Select / add, make active |
| ++mmb++ | Orbit | ++a++ / ++alt+a++ / ++ctrl+i++ | All / none / invert |
| ++shift+mmb++ | Pan | ++b++ | Box select |
| mouse wheel | Zoom | ++l++ | Select linked |
| ++home++ | Frame all | ++h++ / ++alt+h++ | Hide / unhide all |
| ++numpad-period++ | Frame selected | ++numpad-slash++ | Isolate selection |
| ++numpad-1++ ++numpad-3++ ++numpad-7++ | Front / right / top | ++numpad-5++ | Perspective / parallel |

## Edit

| Key | Action | Key | Action |
| --- | --- | --- | --- |
| ++g++ ++r++ ++s++ | Move / rotate / scale | ++x++ ++y++ ++z++ | Lock axis, then type a value |
| ++shift+a++ | Add object | ++m++ | Move to collection (another space) |
| ++shift+d++ | Duplicate | ++x++ | Delete |
| ++tab++ | Edit / Object Mode | ++ctrl+z++ | Undo (redo ++ctrl+shift+z++) |

## Zonal in one table

| Topic | Rule |
| --- | --- |
| Active vs selected | The panels edit the **active** object (clicked last). Hold ++alt++ when you confirm a value to apply it to **all selected**; right-click a field > *Copy to Selected* also works. |
| Space values | Thermal zone, space type, story, building unit and construction set belong to the **space** (collection): set once, valid for all its surfaces. |
| Separate Faces | One object per face; `surfaceType` comes from the face direction. |
| Join Faces | The reverse: one mesh per space, without its matches and surface types. |
| Draw Rectangle | Defaults (*Clone to Loose Geometry*, *Auto Boundary*) draw **windows**. Untick both to draw real surfaces. ++ctrl++ snaps to the grid. |
| Project | Loose rectangle **on the wall** (within *Tolerance*, 1 mm) becomes a sub surface; projecting again replaces it. Always a Fixed Window (choose another type in the redo panel); only the Draw Rectangle tool with *Auto Boundary* picks Door / Skylight automatically. |
| Match | Facing, coplanar surfaces of **different** spaces get boundary `Surface`; partial overlaps are split; *Unmatch* clears. Run it once after all spaces exist and again after moving one. |
| Colours | **Viewport Shading** popover, section **Zonal**: Surface Type, Boundary Condition, Thermal Zone ... only a viewport aid, never exported. |

## Common mistakes

| Mistake | Fix |
| --- | --- |
| **Object scale not applied.** Auto merge, snapping, tolerances and the Mesh Tools then work on wrong distances. | Apply it first: ++ctrl+a++ > *Scale* (or *All Transforms*). |
| **2D commands on a non-flat mesh.** The 2D commands work only on flat (2D) meshes, all vertices at the same Z. Blender's own commands (knife, bisect, ...) are not a substitute. | Use the Zonal commands in **Mesh Tools > 2D Tools**, and run *Flatten* (plane *XY*) first if the mesh is not flat. |
| **Vertices not merged.** Edges that only touch stay open, so no faces form and surfaces do not connect. | Select all, ++m++ > *By Distance* (Merge by Distance). |
| **Edges not intersected.** Crossing edges have no vertex where they meet, so *Faces from Edges* finds no rooms. | Mesh Tools > 2D Tools > *Intersect All Edges*, then merge vertices. |
