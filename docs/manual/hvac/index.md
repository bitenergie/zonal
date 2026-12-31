# HVAC Systems

!!! reference "Reference"

    Editor
    :   3D Viewport and node editor *Zonal HVAC*

    Panel
    :   Sidebar ‣ Zonal ‣ HVAC Systems

<figure markdown="span">
  ![The HVAC Systems panel before a system exists](../../img/panel-hvac.png){ width="440" }
  <figcaption>The HVAC Systems panel.</figcaption>
</figure>

Draw the heating, cooling and ventilation systems of the building as nodes. The export writes them into the OpenStudio
model, connected to the thermal zones of your rooms. After the simulation the nodes show temperatures, flows and loads.

New to this? The workflow [An HVAC system](../../workflows/hvac-system.md) builds a small one from start to finish.

## Concepts

| In the editor | Meaning |
| --- | --- |
| Node tree | All HVAC systems of the building. The tree under *Exported System* is written; other trees are **variants**. |
| Node | A component with its OpenStudio values, such as a boiler, a coil or a fan. |
| Loop node | An air loop or a plant loop (water). The chains of its two sides end here. |
| Link | The direction of the air or water. |
| *Thermal Zones* node | The rooms that air terminals and zone equipment serve. |

One terminal or unit in the zones needs only **one node for all its rooms**. The export makes a copy for every zone.

## Before you start

- Every room needs a thermal zone; [Zone per Space](../modeling/spaces-groups.md#zone-per-space) sets them all at once.
- Every zone needs a thermostat: a heating or cooling setpoint in the
  [Thermal Zone](../properties/thermal-zone.md) properties. Without one the system never runs.
- Switch off *Ideal Air Loads* in zones that get a system.
- EnergyPlus sizes the systems with [design days](check-export.md#design-days).

## Options

Exported System
:   The tree that is exported. *New* starts an empty one.

Ready-Made System
:   Add a [complete system](editor.md#ready-made-systems) for a choice of zones.

Open HVAC Editor
:   Show the tree in a node editor below the 3D view.

Check System
:   List the [problems](check-export.md#check-system) of the tree.

Results
:   How often EnergyPlus writes the [results of the systems](results.md): *Never*, *Hourly*, *Daily* or *Monthly*.

Design Days
:   The `.ddy` file of the place.

The sidebar of the node editor (++n++, tab **Zonal**) has the same panel, with *Arrange Nodes* in addition.

## Sections

- [Node Editor](editor.md)
- [Components](components.md)
- [Controls and Operation](controls.md)
- [Check, Export and Import](check-export.md)
- [Results on the Nodes](results.md)
