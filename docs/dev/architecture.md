# Architecture

The add-on exports the Blender scene to an OpenStudio model (`.osm`, plus gbXML, SDD and IDF through the same model) and imports those formats back
into Blender. `scene.collect_scene` reads the evaluated meshes and their Zonal properties directly and `osm_builder` builds the model with the
OpenStudio API.

Property keys (`surfaceType`, `spaceName`, ...) use the names of OpenStudio's
[`*.extras.schema.json`](https://github.com/NREL/OpenStudio/tree/develop/src/gltf) files.

## Two layers

The package `src/zonal/` is split so that everything worth testing runs without Blender:

| Folder | Content | Modules |
| --- | --- | --- |
| `core/` | shared by the folders below | `schema`, `tools_core`, `search_core`, `info_core`, `results_core`, `scripts_core` |
| `core/geom/` | polygon and mesh maths, knows no rooms and no OpenStudio | `geometry`, `tools_geometry`, `mesh2d_core`, `closedness`, `cleanup_core`, `skeleton_core` (with the vendored `bpypolyskel/`), `snap_core`, `volume_core`, `diagram_core` |
| `core/rooms/` | repair and checks of whole rooms | `rebuild_core`, `footprint`, `outlines`, `room_faces`, `limits`, `wall_align`, `stepped_rooms`, `exterior_shell`, `empty_areas`, `roof_gaps`, `near_wall`, `ground_level`, `storey_cut`, `model_check` |
| `core/osm/` | OpenStudio models and file formats | `osm_builder`, `surface_geometry`, `bulk_load`, `model_writer`, `osm_reader`, `kept`, `kept_idf`, `idf_repair`, `all_fields`, `extra_objects`, `openstudio_env`, `gltf_reader`, `gbxml_facing`, `gbxml_ground`, `gbxml_same_room`, `heat_source`, `daylighting`, `room_volume`, `epw`, `format_check` |
| `core/inspector/` | types and fields of the Inspector | `inspector_schema`, `inspector_import`, `inspector_tree`, `schedule_rules` |
| `core/hvac/` | HVAC systems: component catalogue, description as nodes and links, checks, compiler to OpenStudio and reader back, ready-made systems | `catalog`, `overrides`, `factory`, `sockets`, `spec`, `topology`, `compiler`, `reader`, `ready_made`, `outdoor_air_systems`, `layout`, `results` |
| `blender/` | registration and File menu, preferences | `ui`, `preferences`, `tabs`, `icons`, `widgets` |
| `blender/io/` | export and import of whole models | `exporters`, `importers` |
| `blender/data/` | data on objects, collections and the session | `surface_data`, `scene`, `session`, `own_fields`, `extra_texts`, `displace` |
| `blender/edit/` | commands that create, change or check geometry | `modeling`, `draw_tool`, `separate`, `mesh_tools`, `cleanup`, `rebuild`, `storeys`, `cut_plane`, `surface_ops`, `model_check` |
| `blender/hvac/` | node editor for HVAC systems: tree, sockets, nodes made from the catalogue, performance curves, operation schemes, tree <-> description, menus, commands, panels, results on the nodes | `tree`, `nodes`, `curves`, `schemes`, `snapshot`, `upkeep`, `zones`, `check`, `ready_made`, `menus`, `ops`, `panel`, `results` |
| `blender/panels/` | panels with their operators and lists | `main`, `sidebar`, `render_modes`, `inspector`, `schedule_ui`, `props`, `extra_objects`, `daylighting`, `search`, `results`, `scripts`, `storey_list`, `text_templates` |

`core/` never imports `openstudio` at import time: the bindings are loaded lazily through `openstudio_env.load`. numpy and, where faster, `mathutils` /
`bpy` are allowed there. Everything in `blender/` imports `bpy`. The text below names modules without their folder.

`__init__` imports `blender.ui` lazily so the package stays importable in pytest. Keep logic that needs testing in the
pure modules; each Blender module is a thin layer over a `*_core` / `*_schema` partner.

```mermaid
flowchart TB
    subgraph UI["Blender UI (bpy)"]
        ui[exporters / importers]
        tools[draw_tool, separate, render_modes]
        props[props]
        ops[surface_ops]
        search[search]
        insp[inspector]
        res[results]
        scene[scene]
    end
    subgraph PURE["Core"]
        tcore[tools_core / tools_geometry]
        score[search_core]
        ischema[inspector_schema]
        rcore[results_core]
        gr[gltf_reader]
        geo[geometry]
        sch[schema]
    end
    subgraph OS["openstudio bindings"]
        build[osm_builder]
        read[osm_reader]
        env[openstudio_env]
    end
    ui --> scene --> build
    ui --> build
    ui --> read
    tools --> tcore
    ops --> tcore
    search --> score
    insp --> ischema
    res --> rcore
    build --> gr --> geo
    build --> sch
    build --> ischema
    build --> env
    read --> env
```

## Export pipeline

Operator `EXPORT_SCENE_OT_openstudio_osm` in `blender/io/exporters.py`:

```mermaid
flowchart LR
    A[Blender scene] -->|scene.collect_scene| B[Faces + extras]
    B --> D[osm_builder.build_model]
    D --> E[.osm]
    D --> F[scene_to_gbxml / scene_to_sdd / IDF]
```

1. **`scene.collect_scene`** reads the evaluated Blender meshes and their properties directly into `Face` objects (world-space planar polygons plus
   the `extras`: plain custom properties, overwritten by `surface_data.extras(ob)`); there is no glTF file. Objects of the collection `Zonal - Loose Geometry` are never exported. The operator merges the scene extras
   (`northAxis`, `modelObjectMetaData`, the Inspector store as `zonalModel`, the HVAC systems of the node editor as `zonalHvac`, ...) and per-object defaults such as `spaceName` = collection name.
2. **`osm_builder.build_model`** creates the OpenStudio model from the scene and a `BuildOptions` (scale, default space name,
   template `.osm`, per-node `overrides`, optional `match_surfaces`). It returns the model plus a `BuildReport` (counts and warnings).
3. The model is saved as `.osm` (`scene_to_osm`), or translated to gbXML (`scene_to_gbxml`), SDD (`scene_to_sdd`) or IDF. These functions are in `model_writer`.

glTF is one more, standalone, import / export format. `GltfScene` and `Face` (in `gltf_reader`) are the builder's input types for every source.

### Repairs

Like the SketchUp plug-in, the builder repairs geometry and adds a `BuildReport` warning for every fix. `surface_geometry` checks all polygons once, before any OpenStudio
object is made; large models are then loaded as text (`bulk_load`), small ones built surface by surface: `sanitize` (drop polygons with fewer than 3 vertices,
project out-of-plane vertices), `orient` (reverse upside-down Floor / RoofCeiling), `locate_parent` / `conform_to_parent` for sub surfaces (strict match first,
then a relaxed one: flipped, or within 5 cm of the base plane, is fixed), `prepare_sub_surfaces` (openings that fill their base surface lose 1 % along the edges, with their partners), `check_adjacency` and
`check_sub_adjacency` (every `Surface` boundary needs a partner pointing back). Sub surfaces that are `contained` (also with an explicit `surfaceName`) or
`dividing` (an edge-to-edge strip that splits its wall) are rejected with a warning. `finalize_zones` runs after the store: with
`BuildOptions.new_zone_for_space` (preference `new_zone_for_space`) zone-less spaces get a thermal zone, and every zone gets a default `RenderingColor`;
`sync_site` copies the weather file location to the Site.

### From triangles to surfaces (`geometry.py`)

Blender meshes are triangulated (`loop_triangles`, like glTF), while OpenStudio needs one polygon per surface. `faces_from_triangles`:

1. welds coincident vertices (`weld`),
2. clusters edge-connected, coplanar triangles (`cluster_coplanar`),
3. traces the outer boundary loops (`boundary_loops`) and keeps the one with the largest area (holes are dropped, because openings are separate sub surface nodes),
4. removes collinear points (`simplify`).

One Blender mesh with several faces therefore becomes several surfaces (`name 1`, `name 2`, ...), and the `surfaceType` extra is ignored for
base types on multi-face meshes (they are classified by tilt instead).

### Data layout

Each ID type has one root `PointerProperty` named `zonal`, holding typed property groups (no JSON strings, no per-key properties on `bpy.types.Object`):

| Owner | Class | Content |
| --- | --- | --- |
| `Object.zonal` | `surface_data.ZonalSurface` | Surface values as typed properties named by their schema key: enums `surfaceType`, `outsideBoundaryCondition`, `sunExposure`, `windExposure` (`"DEFAULT"` = unset), strings `constructionName`, `transmittanceScheduleName`, and ID pointers `adjacentSurface`, `parentSurface` (Object) and `shadingSpace` (Collection, SpaceShading only). Pointers follow renames and become empty when the target is deleted. `spaceName`, the space attributes and `zone_<key>` are get/set views of the collection and the zone item. |
| `Collection.zonal` | the `Space` class of `inspector` | The values of the space (one collection = one space). |
| `Scene.zonal` | `inspector.ZonalModel` | One typed collection per store type (`store_attr("ThermalZone")` = `thermal_zone`; each type has its own class generated from `inspector_schema`), plus `template_path`, `templates` (added template files) and `excluded` (removed library names). |
| `WindowManager.zonal` | `session.ZonalSession` | Lists rebuilt from the scene (Inspector hierarchy, Surface Search hits): not saved in the `.blend` file, not in the undo stack. |

The schema keys are only the interchange format. `surface_data.extras(ob)` turns `Object.zonal` into extras for the export (they win over plain custom
properties, which still pass through as extras), and `surface_data.apply_extras(ob, props, objects)` writes extras on import (unknown values and missing
targets stay plain custom properties). Key-driven code uses `surface_data.value` / `set_value` / `surface_type`. Files saved before 0.1.0-beta.4 are not
migrated.

### Where the data comes from

Per-node data is read from the node `extras` (see [Data layout](#data-layout)) using the OpenStudio schema keys listed in `schema.py` (`surfaceType`, `spaceName`,
`thermalZoneName`, `outsideBoundaryCondition`, ...). Priority, lowest to highest:

1. operator defaults,
2. mesh extras,
3. node (object) extras,
4. the Inspector **store** (`zonalModel`), which wins over per-surface extras for the store-backed types.

Two kinds of data do not follow this order: the **space of a surface** and the **space attributes** have a single source of truth, see below.

### Spaces: one source of truth

A space has one story, one space type, one thermal zone and so on, so these values must never differ between the surfaces of a space. Per-surface copies were
hard to check and reset for users, so they are not stored per surface any more.

- **The space of a surface is its collection.** `surface_ops.space_collection(ob)` returns the first collection of the object that is neither the scene
  root nor `Zonal - Loose Geometry`; `surface_ops._space_of` is the resolver every module uses. Only the original collection counts: an object linked into
  several collections is a space member only through the first one (Blender does not record where an object was first linked, so this is the first match in
  its collection order). A `spaceName` value is ignored for surfaces. Space shading surfaces use `Object.zonal.shadingSpace` instead, because for them
  it names the space the shading group belongs to, and objects outside any collection fall back to it.
- **Space attributes live on the Space.** `spaceTypeName`, `thermalZoneName`, `buildingStoryName`, `buildingUnitName` and `constructionSetName` are the
  fields `spaceType`, `thermalZone`, `buildingStory`, `buildingUnit` and `defaultConstructionSet` of the space's `Collection.zonal`
  (`inspector.SPACE_ATTR_FIELD` maps the keys to the fields). `inspector.get_space_attr` / `set_space_attr` read and write them, and the views of the same
  names on `Object.zonal` use these helpers, so editing the value on any surface edits it for the whole space. Renaming the collection keeps the values. The Properties editor says so. The tools that
  used to write per-surface values (Create Spaces From Diagram, Set Attributes for Selected Spaces, Set as Interior Partition, the library "New" and "Clear"
  buttons, `object.zonal_set_prop`) write to the store or move the object to a collection instead.
- **Import** (`importers.build_scene`, shared by `.osm`, gbXML, IDF, SDD and glTF) puts these values on the space's `Collection.zonal` (air loops on the zone's item),
  after creating the space collection (so a renamed `.001` collection gets the right values); it does not write them on the surfaces. `osm_reader` reads each zone's air loops.
- **Export** reads the store only. `exporters.default_space_overrides` drops any per-surface (object or mesh) value of these keys on an object that belongs
  to a space: it sets them to `None` under the `!space` key of the overrides, and `scene.object_faces` removes `None` keys after merging the object's own
  extras. Only objects without any space keep their own values (`set_space_attr` writes them there too). The same function forces `spaceName` =
  collection name, so a stale property cannot move a surface. The builder applies the store (`apply_store_spaces`).
  `airLoopHVACNames` is a property of the **thermal zone**, not of the space: OpenStudio's own glTF translator fills it from
  `thermalZone->airLoopHVACs()` (`GltfUserData.cpp`), and the builder calls `loop.addBranchForZone(zone)`. It is therefore the field `airLoops` (comma
  separated names) of the `ThermalZone` store item, applied by `osm_builder.attach_air_loops` in `apply_store_resources`. The export forces the zone
  item's loops onto every surface of the zone (`exporters.ZONE_ATTR_KEYS`); per-surface values are dropped. OpenStudio can connect a zone to only one
  air loop in practice, so expect a single name.
- **Standalone glTF export.** A glTF file has no collections, so `export_gltf_objects` temporarily writes `spaceName`, the space attributes and the zone's air loops onto
  the exported objects and restores them afterwards.

Readers that need a space value (render modes, Surface Search, the Results panel, the Inspector tree) call `_space_of` and `get_space_attr`, or read the
views `ob.zonal.spaceName` / `ob.zonal.thermalZoneName`; never `ob["spaceName"]`.

### Build order (`_Builder.run`)

The order matters:

1. scene metadata: stories, zones, space types, units, construction sets from `modelObjectMetaData`; Inspector store resources (`apply_store_resources`); weather file; `northAxis`,
2. **base surfaces** (Wall, Floor, RoofCeiling, ...), grouped into spaces,
3. **sub surfaces** (parent from `surfaceName`, otherwise by geometric containment),
4. **shading surfaces** and **interior partitions**,
5. store-backed space properties (`apply_store_spaces`), space transforms,
6. **adjacency**: the `Surface` boundary condition is resolved by name after all surfaces exist.

The boundary condition must be set before sun and wind exposure. `Space.transformation()` caches its first value, so it must not be called before
origin and relative north are set (`apply_space_transform`).

### Templates

`BuildOptions.template_osm` clones a template model and strips its spaces, zones, stories and so on, keeping space types, construction sets, constructions (with
materials and schedules). `templates/MinimalTemplate.osm` is the bundled default. `BuildOptions.extra_templates` (`[(path, [types])]`, scene collection
`Scene.zonal.templates` via `props.extra_template_paths`, operator `scene.zonal_import_resources`) merges the listed categories (`SpaceType`, `DefaultConstructionSet`, `Construction`,
`Schedule`) of further files; the first file wins on name clashes. An `.idf` template is translated first (`osm_reader.idf_to_osm_file`).

## Import pipeline

```mermaid
flowchart LR
    A[.osm / .idf] -->|osm_reader.read_osm| C[read_model]
    B[gbXML] -->|GbXMLReverseTranslator.loadModel| C
    C -->|dicts: objects + props| D[importers.build_scene]
    D --> E[Blender meshes in collections]
```

`osm_reader.read_model` turns an OpenStudio model into JSON-serialisable dicts (`kind` = surface / subsurface / shading / partition, a world-space
`polygon`, and `props` using the same keys as the export side, `schema.NODE_KEYS`). `importers.build_scene` creates one mesh per object inside a
collection per space. gbXML has no pipeline of its own: it goes through the OpenStudio model in both directions, so import and export share all of the code above. SDD works the same way (`scene_to_sdd`, `read_sdd`); OpenStudio 3.11's SDD reverse translator only reads result SDDs, not the "Input" SDD it writes.

## Modeling tools

| Feature | Blender side | Pure logic |
| --- | --- | --- |
| Draw Surface / Rectangle, Separate / Join Faces, render modes, sidebar | `draw_tool`, `separate`, `render_modes`, `sidebar` | `tools_core` (`surface_type_from_normal`, `unique_name`, `scan_osm_names`), `tools_geometry` (snapping) |
| Surface Matching, Project Loose Geometry | `surface_ops` | `tools_geometry` (`match_surfaces`, `split_overlap`, `boolean_split_2d`, `project_polygon`) |
| Properties dropdowns, name library, `.osm` template | `props` | `tools_core.scan_osm_names` |
| Surface Search | `search` | `search_core` (`SearchCriteria`, `matches`, azimuth with north axis) |
| Inspector | `inspector` | `inspector_schema` (field table `TYPES`) |
| HVAC systems | `hvac/` | `core/hvac/` (see [HVAC systems](#hvac-systems)) |
| Results | `results` | `results_core` (`SqlResults`, `match_objects`, `value_range`) |
| Scripts | `scripts` | `scripts_core` (`UserScript`, `ScriptContext`, registry; scripts in `user_scripts/<group>/`) |
| Measures | `measures` | `measures_core` (finds measures with `BCLMeasure`, runs them in the OpenStudio CLI), `export_measures` (list *Run on Export*) |
| Spaces & Groups (Create Spaces From Diagram / Mesh), Info Tool | `modeling` | `diagram_core`, `volume_core`, `info_core` |
| Schedule rules (Inspector) | `schedule_ui` | `schedule_rules` (builder: `osm_builder.rules_schedule`) |

Properties of surfaces are the typed properties of `Object.zonal` (see [Data layout](#data-layout)), which gives dropdowns, search fields and object
pickers instead of free text. The exceptions are `spaceName` and the space attributes, which are views of the collection and its `Collection.zonal`
(see [Spaces: one source of truth](#spaces-one-source-of-truth)).

### Inspector

Object-backed types (Surface, SubSurface, ShadingSurface, InteriorPartitionSurface) edit `Object.zonal`. Store-backed types
(Building, ThermalZone, BuildingStory, BuildingUnit, SpaceType, WeatherFile, Default* sets) live in `Scene.zonal.<type>` (Space: `Collection.zonal`),
reached through `inspector.get_item` / `ensure_item` / `store_items` / `all_items`, are exported as the scene
extra `zonalModel` (JSON) and applied by `osm_builder.apply_store_resources` / `apply_store_spaces` through the `FieldDef.setter` names.
To add a type or field, add one entry to `inspector_schema.TYPES`; a test checks that the setter exists in OpenStudio.
`inspector_import` reads the values of existing OpenStudio objects (for example template constructions) back into the store so the panel shows them.
Besides plain fields there are the kinds `COLOR` (colour picker) and `RULES` (a JSON rule list on `ScheduleConstant`, built into a `ScheduleRuleset`;
reading an existing `ScheduleRuleset` back into rules is not implemented).

### Results

`results_core.SqlResults` wraps `openstudio.SqlFile`. `results` keyframes a float custom property `zonal_result` on surfaces (key = object name) and zones
(key = `thermalZoneName`, or space / collection). A shared heatmap material reads it through an Attribute node. Labels are a Geometry Nodes group
`Zonal_ValueLabel` with a keyframed Value input, so they animate and render without a handler. Geometry Nodes inputs are `mod.properties.inputs.<id>.value` and actions use the 5.x channelbag API (helpers `_set_input`, `_input_path`, `_fcurves`).

## HVAC systems

The user draws a node tree. `core/hvac` never sees Blender nodes: `HvacSpec` (`spec`), a list of nodes with values and links that can be
saved as JSON, stands between the two. Checks, compiler, reader and ready-made systems work on it and are tested without Blender.

```mermaid
flowchart LR
    T[Node tree] -->|snapshot.read_tree / named_tree| S[HvacSpec]
    S -->|snapshot.write_tree| T
    S --> A[topology.analyse]
    A -->|issues| K[check]
    A -->|loops and branches| C[compiler]
    C --> M[OpenStudio model]
    M -->|reader.read_systems| S
    R[ready_made] --> S
    Q[eplusout.sql] -->|results| T
```

Catalogue
:   `catalog.json` lists the component types with fields, defaults and units, generated from the OpenStudio wheel. `overrides` holds what the wheel
    cannot tell: labels, menu groups, main fields, sockets, parts. `blender/hvac/nodes.py` makes one node class per type from it.
    Component and field names stay English. Identifiers of trees, nodes, sockets and fields are in saved files: never rename them.

Topology
:   `analyse` follows the chains backwards from the loop nodes and returns loops, branches and `Issue`s. The editor (*Check System*,
    *Check Model*) and the compiler use the same analysis, so both agree about what is wrong.

Export
:   `snapshot.export_hvac` puts the tree of `Scene.zonal.hvac_tree` into the scene extra `zonalHvac`. `osm_builder.apply_hvac` calls
    `compiler.compile_spec` after zones and schedules exist. Zone equipment and terminals are one node in the tree and one object per zone in the
    model. What cannot be built is left out with a warning; the export goes on.

Import
:   `reader.read_systems` turns the loops, zone equipment, setpoints and curves of a model into an `HvacSpec`, equal copies in several zones
    into one node. `layout` places the nodes.

Results
:   With `BuildOptions.hvac_results` the compiler asks EnergyPlus for the variables of each type (`core/hvac/results.py`) and gives the outlet
    nodes fixed names. `Results` are found by object name, so exports use `named_tree`, which gives each unnamed node a name of its own.

To add a component, add an entry to `TYPES` in `overrides` and run `uv run python scripts/hvac_catalog.py`, which writes `catalog.json`. It stops
with a list of the setters that need an entry in `FIELDS`, `EXTRA` or `SKIP`. If the component reports results, add its variables in
`core/hvac/results.py`. `test_hvac_catalog.py` and `test_hvac_reader.py` go through the whole catalogue; `test_hvac_simulation.py` runs EnergyPlus
(marked `slow`).

## OpenStudio bindings

`openstudio_env` finds `import openstudio` for Blender in one of two ways:

1. the wheel bundled in the extension zip (`wheels/`, built by `scripts/build.py`), or
2. an OpenStudio install whose Python matches Blender's CPython (preference `openstudio_path`; `<root>/Python` and `<root>/bin`).

The bindings always run in-process; there is no CLI subprocess backend. The wheel ABI must match Blender's Python: the add-on supports Blender 5.0+ only (CPython 3.13, the same as the dev `.venv`). A mismatch fails with "DLL load failed".

## Repository layout

| Path | Content |
| --- | --- |
| `src/zonal/` | the add-on (see above), `blender_manifest.toml`, `templates/`, `icons/`, `wheels/` (git-ignored) |
| `tests/test_*.py` | pytest unit tests, no Blender needed |
| `tests/blender_*_smoke.py` | headless end-to-end checks run with `blender -b --factory-startup --python ...` |
| `scripts/` | `build.py` (extension zip), `fetch_wheels.py`, `make_icons.py`, `docs/` (pictures, videos and build of the docs), `serve_repo.py` / `make_repo.py` (extension repository), `dev_reload.py` |
| `docs/` | this site (Zensical) |
