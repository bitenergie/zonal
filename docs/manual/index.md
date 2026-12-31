# Reference Manual

Every panel, tool and option that Zonal adds to Blender. New to Blender? Start with [Get started](../get-started.md).

Most panels are in the 3D viewport **Sidebar** (++n++), in the tabs **Zonal** and **Zonal Data**. The
[Preferences](preferences.md#sidebar-panels) set which tab shows which panel; the locations below are the defaults.

<figure markdown="span">
  ![A four-storey L-shaped building in the 3D viewport](../img/view-model.png)
  <figcaption>The demo model of this manual: a four-storey building with a neighbouring block as site shading.</figcaption>
</figure>

## Concepts

| OpenStudio | Blender |
| --- | --- |
| Space | A **collection** (its name is the default space name) |
| Surface, Sub Surface, Shading Surface | A single-face **mesh object** with a **Surface Type** |
| Properties of a surface | Zonal properties of the object (`Object.zonal`); adjacent and parent surfaces are links to objects, so they follow renames |
| Space type, thermal zone, story, building unit, construction set | Stored once per **space** (on its collection), never per surface |
| Named objects (zones, stories, constructions, ...) | The [name library](library/library.md) and the [Inspector](inspector/index.md) store |
| Air loops, plant loops, zone equipment | Nodes in a **node tree** [*Zonal HVAC*](hvac/index.md) |
| Drawing aids | Meshes in the collection `Zonal - Loose Geometry` (never exported) |
| Joined copies of the model (older versions) | Meshes in the collections `Zonal - Joined …` (never exported) |

## Contents

| Section | Where in Blender |
| --- | --- |
| [Import / Export](file.md) | Properties editor ‣ Scene ‣ Zonal |
| [Modeling](modeling/index.md) | Sidebar ‣ Zonal ‣ Modeling |
| [Mesh Tools](mesh-tools/index.md) | Sidebar ‣ Zonal ‣ Mesh Tools (Edit Mode) |
| [Properties](properties/index.md) | Sidebar ‣ Zonal ‣ Properties |
| [Template & Library](library/index.md) | Sidebar ‣ Zonal Data ‣ Template & Library |
| [Surface Search](search/index.md) | Sidebar ‣ Zonal Data ‣ Surface Search |
| [OpenStudio Inspector](inspector/index.md) | Sidebar ‣ Zonal ‣ OpenStudio Inspector |
| [HVAC Systems](hvac/index.md) | Sidebar ‣ Zonal ‣ HVAC Systems, node editor *Zonal HVAC* |
| [Rendering](rendering.md) | Viewport Shading popover ‣ Zonal |
| [Results](results/index.md) | Sidebar ‣ Zonal Data ‣ Results |
| [Scripts](scripts/index.md) | Sidebar ‣ Zonal Data ‣ Scripts |
| [Preferences](preferences.md) | Edit ‣ Preferences ‣ Add-ons ‣ Zonal |
