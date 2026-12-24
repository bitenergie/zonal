# Daylighting

!!! reference "Reference"

    Editor
    :   3D Viewport

    Mode
    :   Object Mode

    Panel
    :   Sidebar ‣ Zonal ‣ Modeling ‣ Daylighting

Daylighting controls, illuminance maps and glare sensors are *Empties*. An object belongs to the space whose
collection it is in: move it to another collection to move it to another space.

## Creating

Click the name of an object, then click a surface. The object is placed 30 inches (0.762 m) off that surface, inside
its space. ++esc++ or the right mouse button cancels.

**➕**
:   Adds the object 30 inches above the floor of every space that has a selected surface. An illuminance map covers the
    floor.

<figure markdown="span">
  ![The floor of a room selected (roof hidden).](../../img/modeling/daylighting-1.webp)
  <figcaption>The floor of a room selected (roof hidden).</figcaption>
</figure>

<figure markdown="span">
  ![After the + buttons: an illuminance map, a daylighting control and a glare sensor (moved aside).](../../img/modeling/daylighting-2.webp)
  <figcaption>After the + buttons: an illuminance map, a daylighting control and a glare sensor (moved aside).</figcaption>
</figure>

## The Objects

Daylighting Control
:   A light sensor. The arrow shows the view direction used for glare (local +Y): rotate the object to turn it.
    Yellow: primary control of its zone, orange: secondary, grey: not assigned.

Illuminance Map
:   A grid of data points. The object sits in one corner; its X and Y scale are the lengths of the map (++s++ resizes
    it).

Glare Sensor
:   A sensor for Radiance, which has no link to a thermal zone. The arrow is its view direction.

Their values are edited in the [OpenStudio Inspector](../inspector/properties.md). The overlay follows the viewport's
*Show Overlays* switch.

## Thermal Zones

A thermal zone uses a primary and a secondary daylighting control, each for a fraction of its lights, and one
illuminance map. A new control or map takes a free place of its space's zone. Change the links and fractions in the
Inspector under *ThermalZone*.

!!! note
    EnergyPlus only dims lights that exist: the spaces need a light object, which most space types of the template files
    include. A control or map that no zone uses has no effect.

## Limits

- Radiance ignores secondary daylighting controls and their fraction.
- OpenStudio's EnergyPlus translation drops the rotation of an illuminance map about the vertical axis.
- The objects are imported from and exported to `.osm`; glTF does not carry them.
