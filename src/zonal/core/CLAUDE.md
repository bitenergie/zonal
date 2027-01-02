# core/

## Geometry (`geometry.py`)
Meshes are triangulated; `faces_from_triangles` welds, clusters edge-connected coplanar triangles, traces the largest boundary loop (holes dropped: openings are separate sub-surface nodes), drops collinear points. A multi-face mesh yields `name 1`, `name 2`, …, and its `surfaceType` extra is ignored for base types (classified by tilt).

## Exterior shell (`exterior_shell.py`)
Union of the aligned rooms of `rebuild_core.rebuild` as vertical columns over plan cells. Closed by construction: faces are built from shared (plan point, height) corners and joined without moving or adding any, so never clean up single faces afterwards. `_fill_holes` works on plan sections between all heights in use; `_slits` closes the mouths of slits up to the gap distance, so they count as holes. `scripts/compare_exterior_shell.py <folder>` compares it with Rebuild Rooms on gbXML files.

## Rebuild Rooms, where things are
`rebuild_core._attempt` has the steps in order (why in that order: its docstring); a room that does not stay closed gives another round with that room in `keep` or `blocks`. `footprint` reads a shell, `outlines` cleans and divides loops in plan, `wall_align` moves walls, `room_faces` has `Room`, its faces and `is_closed`. These import each other only in the order limits, outlines, room_faces, footprint / wall_align / stepped_rooms, empty_areas, rebuild_core.
`limits.py`: limits used by several modules, kept apart as numerical, clean-up and alignment; never replace them by one tolerance. `geom/closedness.edge_uses` is the only edge count with T-junctions for rooms and shell.

## Rebuild Rooms, running it again (`aligned`)
The lines `align` makes can lie within `gap` of each other, so a second run would move them again. The command stores the gap distance on each space (`Collection["zonal_rebuilt"]`, metres) and passes the rooms done with at least this gap as `aligned`: `_settle` holds the walls two of them share. Do not guess from the geometry whether a model is aligned already: raw files have walls that coincide by chance, and holding those lost walls between rooms. If a roof does not close beside held walls, another round holds none. `stitch` keeps shared walls only when starting from surfaces; outlines read from the shells again touch before they are in place. Small changes remain on a second run (reading the outline again, `stitch`).

## Rebuild Rooms, sloped roofs (`room_faces._cells`)
`faces_from_segments` skips a cell around a separate loop (island). `_links` connects islands first, else the strip between the old roof ring and a grown outline is lost and the walls stay at the old position.
`footprint._EVEN`: roofs within 10 cm of the highest point are read as a level ceiling; their planes are too alike for clean edges, and the rooms were skipped as too complex.

## Rebuild Rooms, rooms with steps (`stepped_rooms.py`)
`steps` splits a shell of level and vertical faces into parts; `rebuild` aligns them as rooms of the same name (`Room.parts` afterwards) and `united` joins them. Parts are chosen by likeness to the shell, not by the stated volume (Revit states it net, 8-25 % smaller). In `wall_align.stitch` a room's parts have one turn, by total area, and look at other rooms before each other: the part beside a wall is always closest and hides the neighbour. `drop_doubles` leaves out parts inside another room (`Room.dropped`).
Under a sloped roof only the floor is divided (`floor_steps`; the parts have `Room.roofs`); raised floors are told from roofs by their normal. Steps likened too little to the shell (`better=0`) count only if the room would run into another one without them.

`stitch` limits shrinking to 25 %, not growing: a 1.5 m corridor closed on both sides grows by half. Its last pass lets a room follow neighbours that closed up to another room above or below it, only if more of its outline then lies on walls (`_touching`); without that condition it coarsens zigzag facades and loses windows.

Some shells draw round walls as 15 cm steps; `remove_short` eats such outlines up, so `outlines.clean_loops` smooths them first (`straighten`), only if more than half of the sides are short: other outlines lose floor by it.
`FLOOR_AREA` in `model_check` compares with the shell, not with the stated area: files add up floors one above the other (4686 instead of 1501 m2) or state 1 m2 for a shaft.

## Rebuild Rooms, leaning walls and windows without a wall
Revit floors lie a little above the lowest point of the shell and need not follow a zigzag facade. With leaning walls the floor outline counts (`footprint._level_outline`) and a wall's line is taken at its foot (`wall_align._foot_line`). `near_wall.nearest_place` puts leftover exterior openings on another wall of their room; it runs after matching, since only then exterior walls are known.
`ground_level.split_at_ground` cuts new walls where the old Ground walls end: EnergyPlus stops at a window on a Ground wall. `rebuild._trim_overlaps` runs after matching and looks at both sides of a wall together, else the sides keep different windows.

## Rebuild Rooms, thin strips
EnergyPlus joins corners closer than 1 cm and then reports degenerate surfaces. `_join_ceilings` gives ceilings under a roof one height (floors and storeys have `levels`), else matching cuts strips of some mm off the walls. Strips beside rooms that cannot be rebuilt are left out by the builder (`collapses`).
`osm_reader._by_name`: OpenStudio returns objects by random handle; matching and alignment depend on the order.

## Rebuild Rooms, doubled walls
Three causes: `stitch` pulls a wall onto another wall of the same room (`outlines.unfold` takes both out; a part standing in a courtyard of its room must stay); the strip between old roof edge and moved wall took one roof plane all round (`_strip_cuts` cuts it at the roof corners); `snap_walls` folds round outlines. The latter cuts small twists off (`_untwist`) and refuses outlines that still cross themselves (`_crossings`); trying a shorter reach instead lost windows.

## Rebuild Rooms, rooms left unchanged
Their neighbours move, matching accepts 1 mm: `rebuild._match_across` matches them again across the gap (`gbxml_same_room.pair_across`, shared with the import), former neighbours only. Both sides of a pair need the same number of corners, else EnergyPlus stops. Pieces cut off a surface are interior only for rooms left unchanged (`_INSIDE`); those of rebuilt rooms can be exterior.

## Check Model (`model_check.py`)
Read-only checks per room by plan samples (floor under roof, wall on floor edge), neighbours and openings; kinds and units in `KINDS`, texts in `blender/data/session.ZonalFinding`. Run it before and after a repair to judge the repair.
Shells and `same_room` describe the imported file, edits never update them: passed only with *Compare With Imported gbXML* (`FROM_FILE` kinds).

## Check Model for a file format (`format_check.py`)
`check_format` builds the model in memory (`write_gbxml/idf/sdd` of `model_writer`, temp folder) and never raises. It gets the room findings, to not repeat them; `_SKIPPED` / `_SAME` say which messages have a finding of their own.
OpenStudio 3.11 traps: `findSurfacesWithIncorrectOrientation` compares surfaces with each other and names the wrong ones if most are flipped (`_outwards` decides); `isEnclosedVolume` copes with T-junctions; `validityReport` only at Draft (Final: false HVAC errors), and `fieldIdentifier` raises outside scope Field; the log cuts texts off at a `[` in a name; the SDD translator logs nearly every object as an error (`LEFT_OUT`).
`XMLValidator.gbxmlValidator` must not be used: its schema file is deleted before `validate`, which then crashes the process (6.01 crashes at once). With the 7.03 schema from gbxml.org, OpenStudio's files are valid except for surfaces without `constructionIdRef`: that is *No Construction*.

## gbXML, ground and outdoors (`gbxml_ground.py`)
OpenStudio reads `exposedToSun` and the direction, not `surfaceType`; `correct_ground` goes by the type and runs before `correct_facing`. Ground walls with openings stay Outdoors.

## gbXML, surfaces facing the wrong way (`gbxml_facing.py`)
Type and direction contradict each other in two ways: floor inside out (turn it) or ceiling called floor (rename it); only the room shell tells which. Shells can be open: a single parity ray says "inside" below the building, so `_inside` needs both directions to agree. The builder's `orient` always trusts the type. Walls: turned only with no room within 1 m behind, a matched pair only if both sides are wrong (one side = overlapping rooms).

## gbXML, same room twice (`gbxml_same_room.py`)
OpenStudio drops surfaces whose two `AdjacentSpaceId` are equal. Those on the boundary of the room shell come back as Adiabatic (custom property `gbxmlSameRoom` = type in the file); surfaces inside a room must stay out, or the room gets a second floor. `match_neighbours` then matches them with a room up to 0.45 m behind (another such surface, or one called Outdoors without openings) and splits partial overlaps, each surface in its own plane: matched pairs need not coincide.

## Extras
Schema keys (`surfaceType`, `spaceName`, `thermalZoneName`, `outsideBoundaryCondition`, …) come from custom properties. Priority low -> high: operator defaults (`spaceName` = collection) < mesh extras < node extras. Scene props -> scene extras (`northAxis`, `modelObjectMetaData`: story/zone colours, nominal heights, multiplier). The store is exported as scene extra `zonalModel` (JSON), applied by `apply_store_resources/apply_store_spaces` via `FieldDef.setter`; it wins over per-surface extras; defaults are not exported.

## Builder (`osm_builder.py`, `surface_geometry.py`, `bulk_load.py`, `model_writer.py`)
- `osm_builder` makes the objects and keeps what shares its object cache. `SurfaceGeometry.prepare` checks all polygons once, before any OpenStudio object exists; both ways to create surfaces (one by one, `load_surfaces`) take its results, so a failed bulk load falls back without repairing or warning twice. `model_writer` has the formats (`scene_to_*`, `write_*`).
- `_Builder.run` order matters: base surfaces -> sub surfaces (parent by `surfaceName`, else containment) -> shading / partitions -> adjacency (by name, after all surfaces exist). Set boundary condition before sun/wind exposure.
- Repairs like the SketchUp plugin (`surface_geometry`; adjacency in `osm_builder`), each adding a `BuildReport` warning: `sanitize`, `orient`, `locate_parent/conform_to_parent` (flipped or within 5 cm is fixed), `prepare_sub_surfaces` (openings that fill their base, common in Revit gbXML, lose `FULL_MARGIN`; so do their partners; unpaired openings on the edge of their base move in by `EDGE_GAP`, silently: EnergyPlus rounds and else warns that the base does not surround them), `check_adjacency` (`equal_corners`: EnergyPlus stops when a matched pair differs in its number of corners, and `sanitize` simplifies each side on its own), `check_sub_adjacency`; `contained` and `dividing` sub surfaces are rejected.
- After the store: `finalize_zones` (pref `new_zone_for_space`, zone colours, `set_zone_volumes`: EnergyPlus takes 10 m3 for closed rooms with T-junctions, so the volume is entered; `AUTOCALC` fields are not imported, it cannot get stale), `set_shadow_method` (PixelCounting; checked by ray tracing: PolygonClipping let in up to 26 % too much sun, splitting concave surfaces does not cure it), `sync_site` (WeatherFile -> Site).
- `load_surfaces` / `bulk_load.load` (>= `BuildOptions.bulk_surfaces` = 1500): OpenStudio constructors / `setName` are quadratic (also `addObjects`, merges; `Model.swap` breaks relations), so spaces and surfaces are appended as IDF text, reloaded with `VersionTranslator`, and `model.this = loaded.this` (earlier fetched objects are stale). Other fields are then set by API. `sanitize` must reject < `MIN_AREA`. OpenStudio removes the sub surfaces of a surface set to Adiabatic / Ground, so those are created after `add_surface` (`late`). Test `tests/test_osm_bulk.py`; set the default to 0 to run the whole suite through it.

## Daylighting (`daylighting.py`)
Scene extra `daylighting` (world 4x4 matrices) and ThermalZone store fields carry the links; `apply_daylighting` runs after `finalize_zones`. OpenStudio angles are `Rz(phi) Ry(theta) Rx(psi)`, view = local +Y. Don't use `aimAt` (GlareSensor writes radians into degree fields).

## Templates
`BuildOptions.template_osm` (+ `template_types`) clones the model minus spaces/zones/stories and shading controls (they are scene data), keeping space types, construction sets, constructions, materials, schedules. `extra_templates=[(path, [types])]` merges categories (`SpaceType`, `DefaultConstructionSet`, `Construction`, `Schedule`) via `clone`; first file wins on name clashes. `BuildOptions.excluded` = removed library names (`drop_excluded`; `named` returns None for them, callers must handle it). `.idf` templates are translated on each use (cached by mtime). Default: `templates/MinimalTemplate.osm`.

## Kept from imports (`core/osm/kept.py`, `blender/data/kept.py`)
What Zonal cannot represent of an `.osm` / `.idf` comes back on export. The whole file is stored as text in `Scene.zonal.kept`, with notes made by one build of the untouched scene right after the import (`pending`). A field is only put back if it still has the value of that first build, so an edit in Zonal wins without anything being tracked. Steps in `_Builder.run`: `seed` (library, settings; like a template), `early` (rooms, zones, surfaces; before `finalize_zones`), `late` (after `apply_hvac`).
- `origins` (handle -> node and zone, from the reader) finds the component of a node; names do not work, Zonal gives its own. A new type that Zonal makes itself from the scene must be in `GEOMETRY`, `PLUMBING` or the catalogue, else it is there twice.
- The same name: a template wins for library objects, the file for settings, the first of several files over the others (`taken`).
- Schedules only systems use are left out if the reader turned them into a constant of the node (`KeptFile.schedules`), else every round of export and import adds one. `test_rounds_add_nothing` guards against such leftovers.
- Scripts and measures replace the kept files by their result (`data.kept.replace`), else the export would undo them; handles survive the OpenStudio CLI, so `BuildReport.hvac_nodes` stays valid.
- Traps: `find` returns nothing for nodes between a splitter and a mixer; an object that refers to such a node is left out, with a warning. Adding a setpoint manager to the node it is on already removes it.
- SWIG objects in a module cache crash Python at exit, hence `_Object`. `IdfFile.load` is ten times faster than `VersionTranslator`, which only older files need.

## Kept from .idf files (`core/osm/kept_idf.py`, `idf_repair.py`)
What OpenStudio loses of an `.idf` is found by comparing the file with its own way through OpenStudio (`lost`), stored as `KeptFile.idf` (`Loss`, JSON) and added in `write_idf` (`put_back`). Text and names, no pointers, as in Extra Objects.
- `without_unreadable` takes HVAC systems out before OpenStudio reads the file: it reads fragments and crashes at some terminals. One object invalid at Draft makes it refuse the file; with two run periods it reads none.
- Systems and EMS come back only as a whole: EnergyPlus stops at a reference to something that is gone (`5ZoneAirCooledWithSpacesHVAC`).
- `idf_repair` corrects what OpenStudio reads wrong (place of heat sources, `Outdoors` surfaces that name themselves, fraction of an exposed foundation perimeter: random memory). Add new cases there, not in `kept_idf`.
- OpenStudio gives loads other names (`_2` -> `_3`, `<space> ` in front): `_renumbered`, else they are there twice. EnergyPlus names the loads of a zone list after the space as soon as there is one: `_name_loads`, `_zone_lists`.
- Traps: `OptionalIdfFile.get()` returns a copy each time; EnergyPlus 25.2 crashes with a tariff and life cycle costs if only design days run; OpenStudio adds `Sizing:Parameters` with 1.25 / 1.15, while EnergyPlus without it takes 1.
- Check changes with the example files of EnergyPlus: import, export, run both files and compare the energy. Known differences: several spaces per zone, DElight, daylight through an interior window.

## All Fields (`core/osm/all_fields.py`, `blender/data/own_fields.py`)
Values for fields Zonal has no control for, as text, in the collection `own_fields` of nodes, objects, spaces and store items; scene extra `zonalFields`. Fields are named by their label in the data dictionary of OpenStudio. Applied last in `_Builder.run`, so they win over kept values too.
`fields_of` leaves out what Zonal has itself (labels compared with keys and setters without punctuation), connections (`WIRING`, `FREE`) and the place of empties (`PLACE`). A new control in the schema or catalogue removes its field from the list, but values already in a scene then no longer apply (warning "there is no such field").
`Keeper.warn_bores`: g-functions of the file with a changed bore field.

## Extra Objects (`core/osm/extra_objects.py`, `blender/panels/extra_objects.py`)
Text blocks with objects of the user (`Scene.zonal.extra` -> `BuildOptions.extra`). `OS:` objects go into the model: `seed` = what others can name (`LIBRARY`, before the scene, so the Inspector wins), `late` = the rest, before All Fields. EnergyPlus objects wait in `BuildReport.energyplus` for `write_idf`; other formats warn (`_tell_energyplus`), so a new writer needs that call.
- They are added to an `IdfFile`, not to the workspace: that one has pointers instead of names and refuses or renames. `_key` says which object is meant: name, else a reference in the first field (one `Sizing:Zone` per zone).
- Without a name of its own an object is compared as a whole (`drop_doubles`, `_equal`), since scripts keep the built model and the texts are applied again.
- `kept.finish` builds without them, else their values would count as edits of the user.
- `library_model` makes a model of the texts alone, so that the library and the Inspector read it like a template.
- OpenStudio traps: `IdfObject.load` with an empty handle logs a failed assertion; `validityReport` errors only have a field in scope Field.

## Measures of the export (`core/export_measures.py`, `measure_runner/`)
Only `scene_to_*` run them, never `build_model`: Check, scripts and `kept.finish` see the model without.
- EnergyPlus measures run on the written `.idf` through our own `run.rb` / `run.py`: a workflow of the CLI with an `.idf` as seed translates it to an OpenStudio model and back and loses objects. `OSRunner` needs a `WorkflowJSON` with a current step.
- `.osm`: steps of `<name>/workflow.osw`; ours are known by `MARK` in their name.
- `Workspace.load` empties references to missing objects and only logs it (`LOST`).
- `openstudio measure -a` rewrites `measure.xml` in the folder of the user: `compute_arguments` puts the original back. Try the CLI only on copies of measures.

## Constructions with a heat source (`core/osm/heat_source.py`)
The Inspector has one type `Construction`; with `sourceAfterLayer` > 0 the builder makes a `ConstructionWithInternalSource` with the same name that takes over all references (`take_place`), so editing the floor of the template heats all floors that inherit it. `getConstructionByName` does not find this class: `lookup` and `inspector_import._find` ask for both. `match_partners` gives the other side of a slab the reversed construction: OpenStudio's own `reverseConstructionWithInternalSource` sets the place before the layers and so loses it, and `Surface.construction()` looks at both sides of a pair (ask `isConstructionDefaulted` / `Space.getDefaultConstruction`).

## Other formats
- Property keys are named after `reference/openstudio_gltf/schemas/*.extras.schema.json`.
- gbXML / SDD / IDF go through the OpenStudio model (`scene_to_gbxml/sdd/idf_untranslated`, `osm_reader.read_gbxml/read_sdd` -> shared `read_model`). OpenStudio 3.11 SDD: writer crashes on empty `OS:ClimateZones` (removed first); reader only reads result SDDs.
- Files from OpenStudio (generator `OpenStudio`) are Y-up behind a `Z_UP` node; `read_gltf` converts. Blender export is Z-up.

## Schedules
`ScheduleConstant` + `RULES` field (`schedule_rules.py`) -> `rules_schedule` builds a `ScheduleRuleset` (first list item = rule index 0; weekday filters assume year 2009). Template schedules are read-only and exported unchanged (`apply_store_schedule`).

## HVAC catalogue (`core/hvac`)
`catalog.json` is generated by `scripts/hvac_catalog.py` from the wheel plus `overrides.py`: never edit it, run the script after a change of either. A new type is one entry in `overrides.TYPES`; the script lists what else needs a decision. Types with `owners` (sizing objects, controllers) are not nodes, their fields belong on the node of the owner. Defaults come from new objects, places and allowed parts from trying them.
`late` = parts the constructor makes itself, `needs` = fields EnergyPlus cannot do without (issue `MISSING_VALUE`), `supply_air_only` = refuse places OpenStudio takes by mistake. `test_every_component_comes_back` places every type, builds it and reads it back; what EnergyPlus needs besides shows only a simulation (`test_hvac_simulation.py`), so add each new type to one.
`on_demand`: an owned object that exists only once a value is set (`factory.owned(…, make=openstudio)`), like the controller of an energy recovery ventilator. `NO_LIMIT`: limits that are off while empty, `AUTOCALC` with a `reset…` setter, since 0 °C is a limit.
Performance curves: section `curves` (`curve_types()`, role `CURVE`, tables and unit types left out). A field with `ref="curve"` has the kinds it accepts (found by trying) and the default curve with its values. Limits of the result are `AUTOCALC` with a `reset…` setter: not set is not 0.
Unitary systems: role `UNITARY`, in the supply air with parts like a terminal, but existing once. `Part.optional` = an empty slot stays empty; `Part.types` where OpenStudio takes parts EnergyPlus or its own translator cannot handle.
VRF: the outdoor unit (role `OUTDOOR_UNIT`) leads `REFRIGERANT` to indoor units, which are zone equipment copied per zone (`INDOOR_UNIT`). Traps: OpenStudio's own outdoor unit does not run (lowest part load 0.25, its curves begin at 0.5: `factory` sets 0.5, issue `PART_LOAD`); EnergyPlus refuses the priority *Scheduled* and never sends water through a supplemental water coil, so neither is offered. The fan of an indoor unit has no setter, only the constructor takes it.
Operation of loops: roles `MANAGER` (availability managers) and `SCHEME` (plant operation, `limits` / `unit` of its ranges), places `AIR_CONTROLS` / `PLANT_CONTROLS`. `overrides.SENSOR` is a field of ours: a place on the loop instead of a node name.
OpenStudio 3.11 trap: `PlantLoop.autosizeMinimumLoopFlowRate` fails an assertion, which also resets the log level.

## HVAC specification (`core/hvac`)
`spec` (nodes and links, JSON) -> `topology.analyse` (loops as before / branches / after, streams, zones, parts, issues); neither bpy nor openstudio. `sockets` derives the inputs and outputs of a node from its role; the keys are saved in files, never rename them. A stream passes a component through sockets with the same key.
- Chains run in flow direction and end in the loop node (no rings). Relief air is the exception: drawn from outdoors to the outdoor air system, else heat recovery forms a ring; `Streams.relief` is in flow direction.
- An empty branch is a bypass. A plant side without parallel branches is divided as OpenStudio expects it (`divide`).
- Zones with the same problem become one issue (`join_zones`): a terminal can serve hundreds.
- Rules learnt from EnergyPlus: a mixed air setpoint never at the end of the supply side; a humidifier needs a `MinimumHumidityRatio` setpoint right behind it; multi zone humidity setpoints need a humidistat; a loop with boiler and tower may have either loop type.
- `HvacSpec.curves`: fields name a curve; an empty field is the default curve. Trap: OpenStudio drops the curve of a boiler without `efficiencyCurveTemperatureEvaluationVariable` and says nothing (`CURVE_CHOICES`, issue `CURVE_NOT_USED`).
- Loops have a third input `controls`; link order = priority of the managers. `NodeSpec.ranges` = ranges of a scheme (upper limit, equipment by priority), the last one open.
- Rules of operation: with any scheme on a loop OpenStudio applies no default, so equipment in no scheme never runs (`NOT_IN_SCHEME`); components with their own setpoint also need a primary scheme; on air loops a manager that forces off always wins; `AvailabilityManagerScheduledOff` keeps OpenStudio's *Always Off*, which switches the loop off for good, hence `needs`.
- Rules of unitary systems: control by load needs a zone of the loop (`unit_zones`: the only one is taken) and no setpoint manager; a fan that cannot cycle needs a fan schedule; a hot water coil cannot be sized while `centralHeatingMaximumSystemAirFlowRatio` has its default 0.3 (made for VAV), EnergyPlus then says "Autosizing of heating coil UA failed". An air loop is left out with its unit.
- Rules of VRF (`check_outdoor_units`): indoor and outdoor units need each other (`Topology.indoor`) and are left out together. Linked to a plant the outdoor unit is water cooled: the compiler sets `overrides.WATER_COOLED`, the reader drops it.
- Rules of radiant systems (`check_radiant`): they work on the surfaces of their zone whose construction has a heat source (`Facts.heated`, slab = both sides of a surface pair). A zone without one is taken out of `Topology.zones` (OpenStudio would silently skip the system and leave its coils on the plant); EnergyPlus stops when two systems share a slab. An empty setpoint schedule follows the thermostat of the zone (`overrides.THERMOSTAT`, compiler `follow_thermostat`, reader `thermostat_schedule`), else `HvacField.constant`. The constant flow system needs both coils in its constructor; the one that is not linked stays without water. EnergyPlus stops at its pump if the flow is fixed and the power is below flow x head / motor efficiency (`PUMP_POWER`).
- Demand side of an air loop (`air_demand`): `Side.before` = supply plenums, one branch per terminal, `after` = return plenums; `Topology.plenums` says which terminal uses which. A supply plenum leads to the input `supply_plenum` of the terminals, which lead to the return plenum. A plenum is exactly one zone without equipment.
- Two ducts (`Loop.dual_duct`, input `second_supply`): `Side.before` = shared part, then the hot and the cold branch. Only dual duct terminals fit; each duct needs a setpoint at its end; an outdoor air system inside a duct stops EnergyPlus; with the terminal *Outdoor Air* the first duct is outdoor air, not hot (`has_hot_duct`).
- Rules of ventilators (`check_ventilator`): an energy recovery ventilator has both air flows autosized or none, and then its heat exchanger and fans too; its heat exchanger is a component of the outdoor air as well, so `part` can stand beside other outputs than `air`. A unit ventilator needs no coil (no `NO_COIL`); OpenStudio starts it with *Always Off* for the minimum outdoor air, `factory` sets *Always On*.
- Values of schedules (`Facts.schedules`, lowest and highest over all day schedules: EnergyPlus also counts the default day, design days and custom days): it stops at a constant volume fan whose fan schedule leaves 0 < value <= 1 (`CONTINUOUS_FAN`; the bypass unit and the unitary heat pump run), and at constant flow coils with a high temperature below the low one (equal is fine).
- Ground heat exchanger: OpenStudio runs it `Uncontrolled`, but with a setpoint manager at its outlet inside a branch by `ComponentSetpoint`; with parallel branches the water then goes around it and EnergyPlus stops because the loop is too hot (`SETPOINT_BEHIND_GROUND`).
- New issue code: entry in `ISSUES` plus a test; `test_every_code_has_a_test` checks it. Specifications in tests: `tests/hvac_factory.py`.

## HVAC compiler (`core/hvac/compiler.py`)
Scene extra `zonalHvac` (JSON of `spec`) -> `_Builder.read_hvac` (early: served zones ignore the `airLoops` text) and `apply_hvac` (after `finalize_zones` and `heat_source.match_partners`, since radiant systems need the final constructions; ideal air loads switched on later would remove all equipment). Never raises: `ISSUES` texts and refusals become report warnings. A loop, terminal or equipment with an error that would make it wrong is left out as a whole, with everything that depends on it (`find_left_out`). The step order in `run` matters.
OpenStudio 3.11 traps: a component added at an inlet node goes in front of the earlier ones; at the outdoor node too, at the relief node behind them, and heat recovery enters both streams at once; adding a boiler resets the fluid of its loop to water (`restore_fluid`); `addBranchForZone` takes the zone off its other loops; a schedule must fit the control variable of a setpoint manager; object names with a comma become `&#44` in EnergyPlus; `components()` does not list parallel branches in order; `addBranchForZone` is quadratic per loop (100 terminals 1.4 s, 400 34 s); with two ducts OpenStudio makes the setpoints between the components for the first duct only and points every mixed air setpoint to it, so `fill_setpoints` makes them (names end with `FILLED`, which the reader skips); `ThermalZone.setSupplyPlenum` looks at the first air loop of a zone only, hence `place_plenums`; a single zone setpoint manager takes the first zone of the loop when it gets its node, whatever was set before, hence `keep_control_zone`.

## HVAC results (`core/hvac/results.py`)
- The names tie nodes and results together: object = `catalog.object_name` (node or type label, plus zone), the OpenStudio node behind it = `<object> [stream] Outlet` (`name_outlets`, always). `BuildOptions.hvac_results` = frequency of the `Output:Variable`s, "" = none.
- A new type needs an entry in `VARIABLES` (first start that fits; `{}` = reports nothing). The names are those of the EnergyPlus source: `outputVariableNames()` of OpenStudio has wrong and missing ones. `simulate` in `test_hvac_simulation.py` fails if EnergyPlus does not know a variable or a component finds no value.
- Terminals report under the name of their distribution unit (`ADU <name>` or `<name> Air Distribution Unit`).
- `read` uses `sqlite3` and numpy, not `openstudio.SqlFile`. Names that occur twice give no values rather than wrong ones. Tests make files with `tests/hvac_sql.py`.

## HVAC reader (`core/hvac/reader.py`)
Model -> `Reading` (spec, unknown types with names, notes, schedules); the round trip spec -> model -> spec is tested in `test_hvac_reader.py`. Only *Import .osm* uses it (`read_osm(path, hvac=True)`), never scripts or measures. Equal terminals or zone equipment become one node; names that OpenStudio or the compiler would give are dropped. Nothing disappears silently: a component without a node ends up in `unknown` or `notes` (`sweep`). Curves equal to the default are dropped, equal ones become one `CurveSpec`, tables give a note. A night cycle that says no more than the loop field `nightCycleControlType` stays that field, else it becomes a node. Unitary systems in a zone or in the outdoor air are noted, not read (`misplaced`). A new catalogue type is read without more code if its getters are named like its setters (`GETTERS` for the exceptions).
`ready_made.py`: 1 to 10 are the `addSystemType…` in a temporary model, read back; 11 to 14 are written out in `outdoor_air_systems.py` (units in the zones without outdoor air of their own, air loop sized for `VentilationRequirement`); systems with `per_zone` get one air loop per zone; `BETTER` = values that differ from OpenStudio's.
Simulations: `tests/test_hvac_simulation.py` (slow). A new design day has 23 °C wet bulb and 31000 Pa, set both. `core/osm/ddy.py` reads `.ddy` files itself: OpenStudio's reader puts files in the field order of EnergyPlus 6 and older into wrong fields without a warning.

## Pure logic used by the UI
`tools_core`, `tools_geometry`, `mesh2d_core`, `diagram_core`, `volume_core`, `search_core`, `results_core`, `inspector_schema`, `inspector_tree`, `scripts_core`, `info_core`. `skeleton_core` wraps the vendored GPL-3 `bpypolyskel/` (needs mathutils, excluded from ruff; hip roofs, overhang, inner face = hole). `results_core.SqlResults`: index `ts.values()`, `list()` on it segfaults.
