# OpenStudio energy model cheat sheet

How the objects of an OpenStudio model relate to each other and inherit values. Keys and Blender tips: [Blender cheat sheet](cheat-sheet.md).

## OpenStudio relationship diagram

Read each indented item as part of, or used by, the item above it. Zones, spaces and mechanical systems all end up in the **energy usage**. The focus is the envelope (external loads) and the building activity (internal loads), not every object.

<div class="zonal-tree" markdown>

- **Thermal Zone**{ .zt .zt-zone } one or more spaces
    - **Thermostat**{ .zt } links the zone to its **Mechanical System**{ .zt .zt-hvac } ([HVAC Systems](manual/hvac/index.md))
    - **Space**{ .zt .zt-space } also belongs to a **Story**{ .zt }
        - **Space Type**{ .zt .zt-type } internal loads shared by all spaces of the type
            - **People**{ .zt .zt-load } **Lights**{ .zt .zt-load } **Electric Equipment**{ .zt .zt-load } **Gas Equipment**{ .zt .zt-load }
            - **Ventilation**{ .zt .zt-load } **Infiltration**{ .zt .zt-load }
        - **Additional loads**{ .zt .zt-load } only for this space, on top of the space type: task lights, extra equipment
        - **Geometry**{ .zt .zt-geo } external loads
            - **Surface**{ .zt .zt-geo } → **Sub Surface**{ .zt .zt-geo }
            - **Shading Surface Group**{ .zt .zt-geo } **Interior Partition Group**{ .zt .zt-geo }
        - **Daylighting Control**{ .zt .zt-light } **Illuminance Map**{ .zt .zt-light } the control dims the lights
- **Site / Building Shading Group**{ .zt .zt-geo } shading that belongs to no space

</div>

Resources are defined once and referenced many times:

<div class="zonal-tree" markdown>

- **Load Definition**{ .zt .zt-res } e.g. one Lights Definition
    - **Load instances**{ .zt .zt-load } in any number of space types and spaces
- **Schedule**{ .zt .zt-res }
    - **Internal loads**{ .zt .zt-load } when and how much they operate
- **Material**{ .zt .zt-res }
    - **Construction**{ .zt .zt-res } a stack of materials
        - **Surfaces**{ .zt .zt-geo } and **shading groups**{ .zt .zt-geo }

</div>

## OpenStudio inheritance

A blank value is looked up higher in the model. In each column, start at the red dot and follow the arrows until a value is found. Set defaults high up for quick global changes, and override single objects where needed.

<div class="zonal-inherit">
<table class="zonal-inherit__table">
<thead>
<tr><th></th><th>Story</th><th>Thermal Zone</th><th>Space Type</th><th>Schedules</th><th>Boundary Condition</th><th>Construction</th><th>Thermostat</th><th>Internal Loads</th></tr>
</thead>
<tbody>
<tr><th>Building</th><td></td><td></td><td class="dn"><i class="y t" title="Inherited, set by templates"></i></td><td class="dn"><i class="y" title="Inherited"></i></td><td></td><td class="dn"><i class="y t" title="Inherited, set by templates"></i></td><td></td><td></td></tr>
<tr><th>Story</th><td></td><td></td><td class="up dn"></td><td class="up dn"><i class="y" title="Inherited"></i></td><td></td><td class="up dn"><i class="y" title="Inherited"></i></td><td></td><td></td></tr>
<tr><th>Space Type</th><td></td><td></td><td class="up dn"></td><td class="up dn"><i class="y t" title="Inherited, set by templates"></i></td><td></td><td class="up dn"><i class="y" title="Inherited"></i></td><td></td><td><i class="r t" title="Looked up first, set by templates"></i></td></tr>
<tr><th>Space</th><td><i class="r" title="Looked up first"></i></td><td><i class="r" title="Looked up first"></i></td><td class="up"><i class="r" title="Looked up first"></i></td><td class="up dn"><i class="y" title="Inherited"></i></td><td></td><td class="up dn elbow-end"><i class="y" title="Inherited"></i></td><td></td><td><b title="Space type loads and space loads are summed">+</b><i class="r" title="Looked up first"></i></td></tr>
<tr><th>Internal Loads</th><td></td><td></td><td></td><td class="up"><i class="r" title="Looked up first"></i></td><td></td><td class="up dn side"></td><td></td><td></td></tr>
<tr><th>Surface</th><td></td><td></td><td></td><td></td><td><i class="r" title="Looked up first"></i></td><td class="up side"><i class="r" title="Looked up first"></i></td><td></td><td></td></tr>
<tr><th>Sub Surface</th><td></td><td></td><td></td><td></td><td><i class="n" title="Inferred from the parent surface"></i></td><td class="elbow-start"><i class="r" title="Looked up first"></i></td><td></td><td></td></tr>
<tr><th>Thermal Zone</th><td></td><td></td><td></td><td></td><td></td><td></td><td><i class="r" title="Looked up first"></i></td><td></td></tr>
</tbody>
</table>
</div>

<div class="zonal-inherit zonal-inherit--legend">
<span><i class="r"></i> Looked up first; a value here wins</span>
<span><i class="y"></i> Looked up next, if blank below</span>
<span><i class="y t"></i> Where building type templates set values</span>
<span><i class="n"></i> Inferred from the parent, cannot be set</span>
<span><b>+</b> Loads are added together</span>
</div>

More information can be found in the [OpenStudio SDK user documentation](https://natlabrockies.github.io/OpenStudio-user-documentation/reference/model_objects/).
