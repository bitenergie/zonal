# CLAUDE.md

Blender 5.x extension for building energy modeling: model in Blender, export / import OpenStudio `.osm` (also gbXML, SDD, IDF, glTF).

`GltfScene` / `Face` in `core/osm/gltf_reader.py` are the builder's input types for every source (the name is historical). `reference/` is local-only: never compile or edit it.

i18n: add-on UI strings are English literals in the source; `src/zonal/i18n/<lang>.py` maps them to translations (registered with `bpy.app.translations`), `scripts/i18n_extract.py` lists missing / stale msgids and `tests/test_i18n.py` fails on either. Docs: translated pages in `docs-<lang>/` overlay `docs/`; `scripts/docs/build_docs.py` builds English at the site root and each language in `site/<lang>/`.

Subsystem notes load from nested files; read the one for the area you touch before changing it:
- `src/zonal/core/CLAUDE.md`: geometry, model builder, gbXML / SDD / IDF, templates, bulk load
- `src/zonal/blender/CLAUDE.md`: data layout detail, panels, tools, UI widgets
- `src/zonal/user_scripts/CLAUDE.md`: Scripts panel and IFC scripts

## Commands

```bash
uv run pytest -q tests/test_x.py          # while iterating: affected tests only
uv run pytest -q                          # all but `slow` (~1.5 min)
uv run pytest -q -m ""                    # incl. slow (real IFC, wizard; ~5 min)
uv run pytest -q -m "" -n 10 --dist loadfile   # the same in parallel (~2.5 min); --dist loadfile keeps each file in one process
uv run python scripts/fetch_gbxml_samples.py   # real gbXML files for tests/test_gbxml_samples.py (slow; skipped without them)
uv run python scripts/review_rebuild.py [name ...]   # Rebuild Rooms on those files: before / after pictures in rebuild_review/summary.md
uv run ruff check .
uv run python scripts/build.py [--install]   # dist/zonal-<ver>.zip; --install puts it in Blender's user_default
BLENDER_USER_RESOURCES=<empty scratch dir> blender -b --factory-startup --python tests/blender_smoke.py -- C:\path\out.osm   # headless e2e (Windows paths)
```

Every process that loads Blender needs `BLENDER_USER_RESOURCES` set to an empty scratch dir: `blender -b`, `--factory-startup` included, and every script that imports `bpy`. Without it Blender can delete the real profile's extension packages. `tests/conftest.py` sets it for pytest. Other `tests/blender_*_smoke.py` cover single panels. `tests/blender_installed.py` checks the zip's wheel.

## Architecture

- Folders: `core/geom` (polygon maths), `core/rooms` (Rebuild Rooms, shell, checks), `core/osm` (builder, readers, gbXML), `core/inspector` (schema, schedules), `core/hvac` (HVAC component catalogue, system description, checks, compiler); `blender/data`, `blender/io` (export, import), `blender/edit` (geometry commands), `blender/hvac` (node editor for HVAC), `blender/panels`. Only modules shared by several folders sit at the top of `core/` and `blender/`. `core/geom` imports nothing from the other folders. Notes name modules without their folder.
- Pipeline (`blender/io/exporters.py` `EXPORT_SCENE_OT_openstudio_osm`): `blender/data/scene.collect_scene` (evaluated meshes + props -> `Face`s, no glTF file) -> `core/osm/osm_builder.build_model` -> `scene_to_osm`.
- `blender/*` imports `bpy`; `__init__` imports the UI lazily so the package stays importable in pytest. `core/` never imports openstudio at module level (`openstudio_env.load`, always in-process).
- Performance beats bpy-freedom, also in `core/`: numpy, `foreach_get`, mathutils; vectorise hot loops.
- Data: `Object.zonal` = surface values named by schema key; `Collection.zonal` = the Space; `Scene.zonal` = typed store per OpenStudio type. An object's space is its collection; space attributes live on the Space, never per surface.

## Gotchas

- **Blender 5.0+ only; no compatibility code for < 5.** Blender 5.x and `.venv` are both CPython 3.13, matching the bundled openstudio 3.11 wheel.
- `pyproject.toml` `tool.uv.required-environments` is needed for uv to resolve the Windows openstudio wheels.
- `Space.transformation()` caches its first value: set origin / relative north before calling it (`osm_builder.apply_space_transform`).
- Wheels in `src/zonal/wheels/` are git-ignored; `scripts/fetch_wheels.py` recreates them.
