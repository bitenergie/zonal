# Node Editor

!!! reference "Reference"

    Editor
    :   Node editor *Zonal HVAC*

    Panel
    :   Sidebar ‣ Zonal and Sidebar ‣ Node

**Open HVAC Editor** divides the 3D view and shows the tree in the lower half. ++ctrl+space++ enlarges the editor under
the pointer to the whole window and back.

## Loops and Chains

<figure markdown="span">
  ![A heating loop: pump, boiler and setpoint lead to Supply, the coil of the radiators leads to Demand.](../../img/hvac/heating-loop.webp)
  <figcaption>A heating loop: pump, boiler and setpoint lead to Supply, the coil of the radiators leads to Demand.</figcaption>
</figure>

A loop has two sides, and each is an open chain that **ends in the loop node**. You never link the way back.

Supply
:   What makes the air or water warm or cold: pump or fan, boilers, coils. The link from node to node is the direction of
    the flow. A setpoint manager is usually the last node before the loop.

Demand
:   What uses it. In a plant loop these are coils, in an air loop the air terminals. Link each one to *Demand*.

Controls
:   Nodes of the menu [*Operation*](controls.md#operation). Optional.

<figure markdown="span">
  ![An air loop: outdoor air, cooling coil, fan and setpoint lead to Supply, the air terminal of the rooms leads to Demand.](../../img/hvac/air-loop.webp)
  <figcaption>An air loop: outdoor air, cooling coil, fan and setpoint lead to Supply, the air terminal of the rooms leads to Demand.</figcaption>
</figure>

Some components are part of two loops. A chiller has *Supply Water* for the chilled water and *Demand Water* for the
cooling tower: the first one is in the supply chain of one loop, the second one leads to *Demand* of the other.

## Add and Link Nodes

++shift+a++
:   Open the *Add* menu. Type part of a name to search all components, for example `boiler`.

Plug button
:   Beside an empty input. It adds the node that usually belongs there and links it.

Drag from socket to socket
:   Link two nodes. Sockets of different colours do not fit; a wrong link turns red and is not exported.

| Socket | Carries |
| --- | --- |
| Light blue | Air |
| Dark blue | Water |
| Green | Thermal zones |
| Grey | A part, such as the coil of a radiator |
| Orange | Controls of a loop |
| Purple | Refrigerant of a VRF system |
| Yellow | A schedule |

A red *Missing* on a node names the inputs that it needs.
Muted nodes (++m++) are left out of the export. In a chain, the nodes on both sides are then connected directly.

**Arrange Nodes** puts every chain in a row that ends at its loop, supply above demand.

## Parallel Branches

<figure markdown="span">
  ![Two boilers side by side, joined by a Mixer before the setpoint.](../../img/hvac/parallel.webp)
  <figcaption>Two boilers side by side, joined by a Mixer before the setpoint.</figcaption>
</figure>

Link one output to several nodes to divide the flow. If something follows the branches, such as a setpoint, join them with
the node **Mixer** (menu *Loops*). If the loop follows directly, link all branches to *Supply*. A side can divide and join
once.

## Built-In Parts

Some coils, fans and heat exchangers can be in the air stream or inside another unit. The switch on the node says which:

In Stream
:   A component of an air loop or of the outdoor air.

Built In
:   Part of a terminal, of a unit in the zones or of a unitary system. Its output *Part* leads to the unit.

A coil with water also has a water output: link it to *Demand* of the plant loop. An empty input for a part gets the
default part of OpenStudio.

## Thermal Zones

The node **Thermal Zones** (menu *Zones*) lists the zones and shows their number and floor area.

Grab Selection
:   Take the zones of what is selected in the 3D view, whole rooms or single surfaces. ++shift++ and click adds them to
    the list.

Arrow button
:   Select the rooms of the node in the 3D view.

Menu button
:   Fill the list with the zones of a building story, or with *All Zones Without a System*.

The list itself is in the sidebar (++n++, tab **Node**), where you can also type names: click a zone and change its name
below the list. A room without a thermal zone is listed under the name of its space.

A zone can get its air from one air loop and also have other units, such as radiators.

## Values

The most important values are on the node, all others in the sidebar (++n++, tab **Node**). The names are those of
OpenStudio, so they stay English in every language.

Autosize
:   EnergyPlus calculates the value. Click it to enter your own.

Reset button
:   Beside a value that you have changed: back to the default.

All Fields
:   At the end of the sidebar: [fields that Zonal does not show](../inspector/properties.md#all-fields), such as the
    g-functions of a ground heat exchanger.

## Schedules

Schedules come from the [Inspector](../inspector/schedules.md) and the [templates](../library/index.md). Type the name into
the field of a component, or use the node **Schedule** (menu *Add*): link its output to the yellow inputs of all components
that share the schedule.

Plus button
:   Make a new schedule. It starts with 1, or with 20 °C if the linked component needs a temperature.

Copy button
:   Make an editable copy, for example of a schedule of a template.

The rules and the calendar are in the sidebar (++n++, tab **Node**), as in the Inspector. It is the same schedule: a change
applies wherever it is used, also in thermal zones.

Only the most important schedule fields have an input on the node. The plug button beside the other fields, in the sidebar,
adds an input and links it. It uses the Schedule node with the same schedule, for an empty field the selected one, else a new
one. The same button separates a linked field, which keeps its schedule.

## Performance Curves

Curves say how capacity and efficiency change with temperature and load. An empty curve field uses the default curve of
the component. The button beside the field makes a copy that you can edit in the panel **Performance Curves**
(sidebar, tab **Node**).

The curves belong to the tree and are shared by name: a change applies to every component that uses the curve.
*Used by* shows how many there are.

![Panel Performance Curves with the graph of a chiller curve](../../img/hvac/curve.webp)

The graph shows the curve between its minimum and maximum values and follows every change. A curve with more inputs is
drawn over the first one, with a line each for the lowest, middle and highest value of the second. Further inputs stay in
the middle of their range; the values are given below the graph. If a minimum is not below its maximum, there is no graph.

## Ready-Made Systems

**Ready-Made System** adds a complete system: 1 to 10 are the system types of ASHRAE 90.1 Appendix G, 11 to 14 combine
units in the rooms with an air loop for the outdoor air. Choose the system and the zones: the selected rooms, those of a story, or all that have none yet. Everything can be changed afterwards.

| No. | System | Contents |
| --- | --- | --- |
| 1 | Packaged Terminal AC | Units in the zones with DX cooling, heating water from a boiler |
| 2 | Packaged Terminal Heat Pump | Units in the zones with a heat pump and electric heating |
| 3 | Packaged Rooftop AC | One air loop per zone, DX cooling and gas heating |
| 4 | Packaged Rooftop Heat Pump | One air loop per zone, heat pump and electric heating |
| 5 | Packaged VAV with Reheat | DX cooling, terminals with heating water from a boiler |
| 6 | Packaged VAV with Fan Powered Boxes | DX cooling, fan powered terminals with electric reheat |
| 7 | VAV with Reheat | Chiller with cooling tower, terminals with heating water from a boiler |
| 8 | VAV with Fan Powered Boxes | Chiller with cooling tower, fan powered terminals with electric reheat |
| 9 | Warm Air Furnace, Gas | One air loop per zone, gas heating, no cooling |
| 10 | Warm Air Furnace, Electric | One air loop per zone, electric heating, no cooling |
| 11 | Fan Coils with Outdoor Air System | Fan coils, chiller with cooling tower, boiler |
| 12 | Chilled Beams with Outdoor Air System | Active chilled beams, baseboards, chiller with cooling tower, boiler |
| 13 | VRF with Outdoor Air System | Indoor units that share one outdoor unit, electric backup heating |
| 14 | Geothermal Heat Pumps with Outdoor Air System | Heat pumps on a loop with a bore field, electric backup heating |

In systems 5 and 7 the terminals open further when a room needs more heat (*Damper Heating Action* `Reverse`). OpenStudio's own
version and a terminal you add yourself use `Normal`: they heat with the smallest air flow only, and rooms can stay cold.

In systems 11 to 14 the air loop has heat recovery and is sized for the outdoor air the spaces need. It blows in air of
18 °C, with chilled beams 14 °C. The units in the rooms only heat and cool.

!!! warning "Size the bore field of system 14"

    EnergyPlus does not size it. The node *Ground Heat Exchanger, Vertical* starts with 120 holes of 76.2 m and 0.03 m³/s.
    Enter the number, the length and the design flow rate for your building, and the values of the ground.
