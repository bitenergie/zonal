# user_scripts/

## Scripts panel (`blender/panels/scripts.py` + `core/scripts_core.py`)
Ports of the SketchUp-plugin Ruby scripts (`reference/user_scripts/`, all 39 ported): one `@register`ed `UserScript` class per script, several per module in `<group>/`, found by `discover()`. Category = folder, args copy Ruby `arguments` 1:1. `inSelection` -> `ctx.in_selection`, `yesNoPrompt` -> `confirm_message`.
Flags: `creates_geometry` (empty model, new collection), `modifies_model=False` (report), `viewport` (`ctx.show_spaces/hide_spaces/view_layers`), `reads_scene=False`, `edits_geometry=False`, `produces_template` (saves `<blend>_template.osm`). Also `ctx.weather_file`, `ctx.building_defaults`, `ctx.line_sets`, `ctx.site`, `BuildOptions.base_model`. BCL weather needs manifest `network`. `templates/resources/` = copy of the Ruby wizard data. Tests `tests/test_scripts_core.py`, `tests/blender_scripts_smoke.py`.

## IFC (`ifc/`)
- `source.py` (`IfcScript`, `IfcData`, naming), `layers.py` (material assemblies, construction names, window/door rules), `geom.py`, `boundary_core.py` (port of `reference/BIMxBEM-master`), `element_spaces*` (rooms by voxel flood fill; `cells.Planes` snaps/clusters planes, `core.simplify_elements` boxes detail, `core.reconstruct` runs per touching group, `Options.max_voxels` 100 M ~ 40 B/voxel).
- `ifcopenshell` is not bundled (Bonsai ships it): never import at module level. The IFC file / Bonsai project is read only.
- Constructions are ordered outside -> inside; asymmetric sets also get `<name> Reversed`. Surfaces refer to them by name (`template_extra`).
- Tests `tests/test_ifc_*.py` + `ifc_factory.py`; real files `ZONAL_IFC_TESTFILES`, large `ZONAL_SAMPLE_IFC`. Headless `tests/blender_ifc_smoke.py` with scratch `BLENDER_USER_RESOURCES`; never enable a real profile's extensions headless (Blender deletes other extensions' packages).
- Schema questions: IFC MCP `ifc_docs` / `ifc_schema`.
