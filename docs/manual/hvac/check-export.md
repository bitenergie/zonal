# Check, Export and Import

!!! reference "Reference"

    Panel
    :   Sidebar ‣ Zonal ‣ HVAC Systems

## Check System

Lists what OpenStudio or EnergyPlus would not accept, or what would silently do nothing. Click a line to select its nodes.
The nodes carry the same messages. After the first check, the list follows every change.

<figure markdown="span">
  ![Without a pump and a setpoint, the loop shows two errors; the radiators have no zones yet.](../../img/hvac/check.webp)
  <figcaption>Without a pump and a setpoint, the loop shows two errors; the radiators have no zones yet.</figcaption>
</figure>

| Message | What to do |
| --- | --- |
| *has no pump*, *has no fan* | Add one to the supply side. |
| *has no setpoint manager at the end of the supply side* | Add a [setpoint](controls.md#setpoints) as the last node before the loop. |
| *put it behind the mixer* | A setpoint right behind a ground heat exchanger in parallel branches. EnergyPlus then sends the water around the exchanger and can stop. Move the setpoint to the end, before the loop. |
| *serves no thermal zone* | Link a *Thermal Zones* node and fill it. |
| *no thermostat in …* | Give the zone a heating or cooling setpoint. |
| *never runs without a humidistat in …* | Give the zone a dehumidifying setpoint. |
| *with a constant volume fan the values of … have to be above 0* | EnergyPlus stops if such a fan is told to switch off. Use *Fan, On Off* or another schedule. Design days and the default day of the schedule count too. |
| *… is below …* | A high and a low temperature of a radiant system are swapped. Check their schedules. |
| *does not serve the control zone* | Choose a zone that the air loop serves. A setpoint otherwise follows the first zone of the loop. |
| *served twice* | The zone gets its air from two air loops. Remove it from one node. |
| *linked to nothing* | The node is not exported. Link or delete it. |
| *unknown thermal zone* | The zone was renamed or deleted. Grab the rooms again. |
| *there are no design days* | See [Design Days](#design-days). |

[Check Model](../modeling/cleanup.md#check-model) includes these problems.

## Design Days

EnergyPlus calculates every *Autosize* value with the hottest and coldest days of the place. Pick the `.ddy` file that
comes with the weather file. If it has the same name and is next to the `.epw`, choosing the
[weather file](../inspector/properties.md#weather-file) is enough.

## Export

The systems are in the exported `.osm` and `.idf`. gbXML and SDD contain only what OpenStudio's translators support.
Parts that cannot be built are left out, with a warning in [*Show Errors and Warnings*](../file.md#tools).

The objects in the model have the names of the nodes. Equipment that exists once per zone also has the name of its zone.

## Import

**Import HVAC**, an option of the `.osm` import, draws the loops, zone equipment, setpoints and curves of the file as nodes.
If the scene has an exported system already, the imported one is added as a variant.

- Components that the editor does not know get no node. The warnings list them.
- With [Keep Unknown Values](../file.md#keep-unknown-values), on by default, the export puts these components back in their
  place, and with them the schedules and all fields the nodes do not show, such as the g-functions of a ground heat
  exchanger.

!!! warning
    A component without a node is connected again next to the component it had as a neighbor, or to its loop or zone. If you
    delete that, the component is left out, and a warning on export names it.

    The kept g-functions belong to the bore field of the file. If you change the number, length,
    radius or depth of the bore holes, a warning on export reminds you: paste new ones under
    [All Fields](../inspector/properties.md#all-fields).

## Not Covered

| Topic | Not available |
| --- | --- |
| Air loops | Hybrid ventilation; unitary systems with several stages or variable speed; unitary systems in dual duct loops |
| Zones | Ventilated slabs; VRF units in an air loop; choosing single surfaces for radiant floors (only floors, ceilings, both or all) |
| Plant | Operation by temperature difference; heat recovery loops of chillers |
| Values | Performance tables (`Table:Lookup`) |
