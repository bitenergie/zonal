# Properties

!!! reference "Reference"

    Panel
    :   Sidebar ‣ Zonal ‣ OpenStudio Inspector ‣ Properties

<figure markdown="span">
  ![The Inspector showing a surface](../../img/panel-inspector-surface.png){ width="320" }
  <figcaption>The fields of a surface.</figcaption>
</figure>

The fields of the picked object.

## Object Types

| Group | Types | Stored in |
| --- | --- | --- |
| Geometry | Surface, SubSurface, ShadingSurface, InteriorPartitionSurface | The object's Zonal properties |
| Geometry | Building, Space | Scene; Space on its collection |
| Daylighting | Daylighting:Control, IlluminanceMap, Glare:Sensor | The Empty's properties |
| Simulation | WeatherFile | Scene |
| HVAC | ThermalZone | Scene |
| Resources | BuildingStory, BuildingUnit, SpaceType, Default Construction / Schedule Sets, Default (Sub)Surface Constructions | Scene |
| Constructions | Construction, opaque and massless materials, air gap, simple glazing, shade | Scene |
| Schedules | Schedule | Scene |

Objects stored in the scene are written into the `.osm` on export, and their values win over per-surface properties.
Default values are not exported.

## North Axis

A field of *Building*. Click **+ North Axis** to add it (scene custom property `northAxis`).

## Weather File

Pick an `.epw` file: its location data fills the fields. A field that differs from the file gets a button to reset it.

*Design Days* takes the `.ddy` file of the place; one with the same name next to the `.epw` file is found by itself.
EnergyPlus sizes heating and cooling systems with these days. Of the many in the file, the export uses heating 99.6 % and
cooling 0.4 %, unless *Use All Design Days* is on. They replace the design days of the template.

## Heat Source

A field of *Construction*, for [radiant floors and ceilings](../hvac/components.md#radiant-floors-and-ceilings). *Heat Source
After Layer* is the number of the layer behind which the pipes or wires lie, counted from the outside. 0 means none. The
construction needs at least two layers, and the last one cannot be chosen.

!!! note
    Not covered yet: Facility, ShadingControl, FrameAndDivider.
