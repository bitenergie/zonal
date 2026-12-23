# core/

## Geometry (`geometry.py`)
Meshes are triangulated; `faces_from_triangles` welds, clusters edge-connected coplanar triangles, traces the largest boundary loop (holes dropped: openings are separate sub-surface nodes), drops collinear points. A multi-face mesh yields `name 1`, `name 2`, …, and its `surfaceType` extra is ignored for base types (classified by tilt).

## Extras
Schema keys (`surfaceType`, `spaceName`, `thermalZoneName`, `outsideBoundaryCondition`, …) come from custom properties. Priority low -> high: operator defaults (`spaceName` = collection) < mesh extras < node extras. Scene props -> scene extras (`northAxis`, `modelObjectMetaData`: story/zone colours, nominal heights, multiplier). The store is exported as scene extra `zonalModel` (JSON), applied by `apply_store_resources/apply_store_spaces` via `FieldDef.setter`; it wins over per-surface extras; defaults are not exported.

## Builder (`osm_builder.py`)
- `_Builder.run` order matters: base surfaces -> sub surfaces (parent by `surfaceName`, else containment) -> shading / partitions -> adjacency (by name, after all surfaces exist). Set boundary condition before sun/wind exposure.
- Repairs like the SketchUp plugin, each adding a `BuildReport` warning: `sanitize`, `orient`, `locate_parent/conform_to_parent` (flipped or within 5 cm is fixed; sub surface as big as its base is skipped), `check_adjacency`, `check_sub_adjacency`; `contained` and `dividing` sub surfaces are rejected.
- After the store: `finalize_zones` (pref `new_zone_for_space`, zone colours), `sync_site` (WeatherFile -> Site).
- `load_surfaces` (>= `BuildOptions.bulk_surfaces` = 1500): OpenStudio constructors / `setName` are quadratic (also `addObjects`, merges; `Model.swap` breaks relations), so spaces and surfaces are appended as IDF text, reloaded with `VersionTranslator`, and `model.this = loaded.this` (earlier fetched objects are stale). Other fields are then set by API. `sanitize` must reject < `MIN_AREA`. Test `tests/test_osm_bulk.py`; set the default to 0 to run the whole suite through it.

## Daylighting (`daylighting.py`)
Scene extra `daylighting` (world 4x4 matrices) and ThermalZone store fields carry the links; `apply_daylighting` runs after `finalize_zones`. OpenStudio angles are `Rz(phi) Ry(theta) Rx(psi)`, view = local +Y. Don't use `aimAt` (GlareSensor writes radians into degree fields).

## Templates
`BuildOptions.template_osm` (+ `template_types`) clones the model minus spaces/zones/stories, keeping space types, construction sets, constructions, materials, schedules. `extra_templates=[(path, [types])]` merges categories (`SpaceType`, `DefaultConstructionSet`, `Construction`, `Schedule`) via `clone`; first file wins on name clashes. `BuildOptions.excluded` = removed library names (`drop_excluded`; `named` returns None for them, callers must handle it). `.idf` templates are translated on each use (cached by mtime). Default: `templates/MinimalTemplate.osm`.

## Other formats
- Property keys are named after `reference/openstudio_gltf/schemas/*.extras.schema.json`.
- gbXML / SDD / IDF go through the OpenStudio model (`scene_to_gbxml/sdd/idf_untranslated`, `osm_reader.read_gbxml/read_sdd` -> shared `read_model`). OpenStudio 3.11 SDD: writer crashes on empty `OS:ClimateZones` (removed first); reader only reads result SDDs.
- Files from OpenStudio (generator `OpenStudio`) are Y-up behind a `Z_UP` node; `read_gltf` converts. Blender export is Z-up.

## Schedules
`ScheduleConstant` + `RULES` field (`schedule_rules.py`) -> `rules_schedule` builds a `ScheduleRuleset` (first list item = rule index 0; weekday filters assume year 2009). Template schedules are read-only and exported unchanged (`apply_store_schedule`).

## Pure logic used by the UI
`tools_core`, `tools_geometry`, `mesh2d_core`, `diagram_core`, `volume_core`, `search_core`, `results_core`, `inspector_schema`, `inspector_tree`, `scripts_core`, `info_core`. `skeleton_core` wraps the vendored GPL-3 `bpypolyskel/` (needs mathutils, excluded from ruff; hip roofs, overhang, inner face = hole). `results_core.SqlResults`: index `ts.values()`, `list()` on it segfaults.
