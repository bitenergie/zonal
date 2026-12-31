# Results on the Nodes

!!! reference "Reference"

    Editor
    :   Node editor *Zonal HVAC*

    Panel
    :   Sidebar ‣ Zonal ‣ Results

<figure markdown="span">
  ![The simulated heating loop: the boiler delivers up to 5.18 kW and 5.74 MWh in the year.](../../img/hvac/results.webp)
  <figcaption>The simulated heating loop: the boiler delivers up to 5.18 kW and 5.74 MWh in the year.</figcaption>
</figure>

Load the `eplusout.sql` of the simulation, and the nodes show what the system did. The file dialog starts with the results of
the last export: the folder `run` beside the `.osm`, in a folder of its name. The file is the same as in the
[Results](../results/index.md) panel of the 3D view.

## Reporting

*Results* in the panel **HVAC Systems** sets how often EnergyPlus writes the values. Set it **before the export**.

| Frequency | Use |
| --- | --- |
| Hourly | Shows how the systems run. About 0.2 MB for each value and year; large files for buildings with many zones. |
| Daily, Monthly | Mean values, small files |
| Never | No results of the systems |

## Show on Nodes

Nothing
:   No results on the nodes.

Period
:   The whole simulation: the range of the temperatures while there is flow, the highest loads and the energy.

Frame
:   The values at the current frame, with the timing of the [Animation](../results/animation.md). Play the timeline
    to watch the system together with the coloured rooms.

## Active Node

Below the buttons are the values of the active node, for each zone if there is one copy per zone. *Sizes by EnergyPlus*
lists what EnergyPlus calculated for the *Autosize* values.

## If a Node Shows Nothing

- The node or a zone was renamed after the export. Results are found by name, so export and simulate again.
- *Another node has the same name*: give the nodes different labels and simulate again.
- The component reports nothing of its own, such as a plenum or *Zone Ventilation*.

If you change the system, the nodes show the results of the **old** one until you simulate again.
