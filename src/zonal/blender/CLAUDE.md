# blender/

Modules register from `tools.register()` / `ui.py`. Pure logic belongs in `core/`. Use `layout.panel()` for collapsible groups (test fake layouts need `panel()` returning a tuple) and the 5.x modifier / action APIs.

## Data (`surface_data.py`, `inspector.py`, `session.py`)
- `Object.zonal`: typed props named by schema key (enums `"DEFAULT"` = unset), pointers `adjacentSurface`, `parentSurface`, `shadingSpace` (Collection); views `spaceName`, space attributes, `zone_<key>` (Alt+click edits all selected).
- `Scene.zonal` (`inspector.ZonalModel`): one typed collection per store type (`store_attr("ThermalZone")` = `thermal_zone`), plus `template_path`, `templates[]`, `excluded[]`. `WindowManager.zonal`: rebuilt lists, never saved.
- Schema keys are interchange only: `surface_data.extras(ob)` (export, wins over plain custom props, which pass through) and `apply_extras` (import; unknown values / missing targets stay plain props). In code use `value/set_value/surface_type`. No migration of files older than 0.1.0-beta.4.
- Daylighting objects (`daylighting.py`): Empties with `Object.zonal_kind` and `Object.zonal_<type>`; space = collection; illuminance map size = X/Y scale; zones link them by pointer (no `users_collection` = deleted).
- Space attributes: `inspector.get_space_attr/set_space_attr`. `ui.default_space_overrides` sets per-surface values of space objects to `None`; imports (`ui.build_scene`) write the store; standalone glTF export writes them on objects temporarily.

## Inspector (`inspector.py` + `core/inspector_schema.py`)
Surface-like types edit `Object.zonal`, daylighting types their Empty (above); other types live in the store (`get_item/ensure_item/store_items/all_items`), Space in `Collection.zonal`. New type/field = one entry in `inspector_schema.TYPES` (a test checks the setter exists). Field kinds `COLOR` and `RULES` (`schedule_ui.py`; calendar = pattern - `exc_MM` + `inc_MM` bit masks, since `dates_MM` BoolVectors max 32). Not covered: Facility, ShadingControl, FrameAndDivider, Rendering:Color.
No tree view in Blender: Hierarchy is a `UIList` over `WindowManager.zonal.tree`, collapsed in `filter_items`, rebuilt by `scene.zonal_tree_refresh` and depsgraph handler (`tree_key`).
Select buttons (`widgets.draw_select_button` -> `object.zonal_select_members`): `inspector.members_of(scene, type, name)` finds the objects of a space, zone, story, ...; `can_select` lists the types.

## Panels
- `tools.py` (draw, separate faces, sidebar, render modes with editable legend `Scene.zonal_legend` / `zonal_color_overrides`, pie Ctrl+Shift+O), `props.py` (object props, library `UIList` with Kind dropdown, templates), `surface_ops.py` (match / intersect = `object.zonal_match_surfaces(mode=...)`, loose geometry; collection `Zonal - Loose Geometry` is never exported).
- `mesh_tools.py` (edit mode): maths in `core/mesh2d_core.py` in world XY, write back to local. `remove_doubles` after `edge_split` replaces edges: re-read the selection. `extrude_face_region(use_keep_orig=True)` already flips the floor.
- `cleanup.py` (holes, join coplanar, self-intersections, short segments; maths in `core/cleanup_core.py`): one bmesh function per command; object mode welds a space's surface objects, runs it and writes back (`_write_back`).
- `rebuild.py` (Rebuild Rooms, maths in `core/rebuild_core.py`; Align Walls moves existing vertices, `core/wall_align.move_walls`; Close Roof Gaps widens floors / roofs to the walls, `core/roof_gaps.py`): gbXML import stores `Collection["zonal_shell"]` with the surface centres (`places`), so the shell follows a moved or turned model (`_stored_shells`; if it cannot, the surfaces are used); surfaces are replaced by clones of the nearest old one, then matched. Shell outlines first snap onto the original walls (`snap_walls`): neighbouring shells facet curved walls differently. *Fill Empty Areas* (`core/empty_areas.py`, in plan per storey, after alignment) adds rooms; unselected and skipped rooms must be passed as `Filling.others`, else their place looks empty.
- `modeling.py`: spaces from diagram / mesh, selected space attributes, shading / partition, Info Tool.
- `storeys.py` (Cut by Storey Height, maths in `core/storey_cut.py`: cuts spread to windows and matched partners before any object is changed; Join to New Collection). Collections in `tools_core.AUX_COLLECTIONS` (loose geometry, joined copies) are no spaces: `surface_ops.is_loose` is true for both.
- `search.py` (`Scene.zonal_search`, over `core/search_core.py`).
- `results.py`: keyframes float prop `zonal_result`; labels = Geometry Nodes group `Zonal_ValueLabel` (no handler). Modifier inputs `mod.properties.inputs.<id>.value` (`_set_input`); channelbag actions (`_fcurves`). Tests need `ZONAL_SAMPLE_SQL`.
- Preferences: `ZonalPreferences`. Warnings via `ui.report_messages` (`ui.LAST_MESSAGES`).
