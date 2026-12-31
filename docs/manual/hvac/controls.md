# Controls and Operation

!!! reference "Reference"

    Editor
    :   Node editor *Zonal HVAC*

    Menu
    :   Add ‣ Controls and Add ‣ Operation

## Setpoints

A setpoint manager (menu *Controls*) says how warm the air or water should be at its place in the chain. Every air loop
and every plant loop needs one at the end of the supply side, directly before the loop node. Switch the node to *Air* or
*Water*.

| Node | The setpoint follows |
| --- | --- |
| Setpoint, Scheduled | A schedule. **Without a schedule** it is the design temperature of the loop. |
| Setpoint, Outdoor Air Reset | The outdoor temperature, between two points. The usual heating curve. |
| Setpoint, Follow Outdoor Air, Follow Ground | The outdoor air or the ground |
| Setpoint, Warmest Zone, Coldest Zone | The zone with the highest cooling or heating load |
| Setpoint, Average Cooling, Average Heating | The average load of the zones |
| Setpoint, Single Zone Reheat, Single Zone Cooling, Single Zone Heating | One control zone |
| Setpoint, Mixed Air | The setpoint at the end of the loop, less the heat of the fan. Belongs between the components. |
| Setpoint, Minimum Humidity, Maximum Humidity | The humidistats of the zones |
| Setpoint, Scheduled High and Low | Two schedules, for loops that heat and cool |

<figure markdown="span">
  ![Setpoint, Outdoor Air Reset: the water gets colder the warmer it is outdoors.](../../img/hvac/reset.webp)
  <figcaption>Setpoint, Outdoor Air Reset: the water gets colder the warmer it is outdoors.</figcaption>
</figure>

*Setpoint, Outdoor Air Reset* shows its setpoint over the outdoor temperature. The graph follows every change of the two
points. Below the first and above the second point the setpoint stays the same.

## Operation

Nodes of the menu *Operation* are linked to the input **Controls** of a loop. Without any, the loop runs whenever there is a
load, and air loops all the time.

When the loop runs:

| Node | Effect |
| --- | --- |
| Night Cycle | Air loop: starts the fan at night when a zone leaves its setpoints |
| Optimum Start | Air loop: starts just early enough in the morning |
| Night Ventilation | Air loop: cools the building with night air |
| Availability, Scheduled, Scheduled On, Scheduled Off | On and off by a schedule |
| Turn On / Turn Off at High / Low Temperature | On and off by a temperature in the loop or outdoors |

Which equipment of a plant loop runs:

<figure markdown="span">
  ![Up to 5000 W only the first boiler runs, above both.](../../img/hvac/operation.webp)
  <figcaption>Up to 5000 W only the first boiler runs, above both.</figcaption>
</figure>

*Operation by Heating Load*, *Cooling Load*, *Outdoor Dry-Bulb*, *Wet-Bulb*, *Dewpoint* or *Humidity* divide the load or the
weather into ranges.

Add Range
:   Add a range above the last one. *Up to* is its upper limit; an empty range means that nothing runs.

Add Equipment
:   Choose equipment from the supply side. The first in the list has priority.

!!! warning
    Once a loop has such a node, equipment that is in no range never runs. *Check System* reports it.
