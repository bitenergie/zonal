# HVAC components cheat sheet

Which components fit together in an [HVAC system](manual/hvac/index.md), and which ones need each other. What each component does: [Components](manual/hvac/components.md).

<div class="zonal-hvac" markdown>

| Label | Meaning |
| --- | --- |
| **Air**{ .zh .zh-air } | Only in air loops (light blue sockets) |
| **Water**{ .zh .zh-water } | Only in plant loops (dark blue sockets) |
| **Air + Water**{ .zh .zh-both } | Connects an air loop or the air of a unit with a plant loop |
| **No loop**{ .zh .zh-none } | Works in the room on its own, with electricity, gas or refrigerant |

</div>

## What every system needs

<div class="zonal-tree" markdown>

- **Air Loop**{ .zt .zt-air }
    - **Must have**{ .zt .zt-must }
        - Supply: a **fan**, or a unitary system with a fan
        - Supply: a **setpoint manager** at the end, unless a unitary system follows a thermostat
        - Demand: at least one **air terminal**, linked to *Thermal Zones*
    - **Can have**{ .zt .zt-can }
        - Supply: Outdoor Air System, coils, evaporative cooler, humidifier, unitary system
        - Demand: supply and return plenum
        - Controls: Night Cycle, Optimum Start, Night Ventilation, availability by schedule or temperature
- **Plant Loop**{ .zt .zt-water }
    - **Must have**{ .zt .zt-must }
        - A **pump**, usually first on the supply side
        - Supply: **equipment that heats or cools**, such as a boiler or a chiller
        - Supply: a **setpoint manager** at the end
        - Demand: at least one **consumer**, such as a water coil
    - **Can have**{ .zt .zt-can }
        - Parallel branches, joined by a **Mixer**
        - Bypass Pipe
        - Controls: operation by load or weather, availability by schedule or temperature
- **Thermal Zone**{ .zt .zt-zone }
    - **Must have**{ .zt .zt-must } a **thermostat**, and *Ideal Air Loads* switched off
    - **Can have**{ .zt .zt-can } air from **one** air loop, and other units in the room as well, such as radiators

</div>

EnergyPlus also needs [design days](manual/hvac/check-export.md#design-days) to size the systems.

## Air or water

● belongs here · ○ can also be here

<div class="zonal-hvac zonal-hvac--places" markdown>

| Component | Medium | Air Loop: Supply | Outdoor air stream | Air Loop: Demand | Plant Loop: Supply | Plant Loop: Demand | Room | Inside a unit |
| --- | --- | :-: | :-: | :-: | :-: | :-: | :-: | :-: |
| Outdoor Air System | **Air**{ .zh .zh-air } | ● | | | | | | |
| Fan: Constant Volume, Variable Volume, System Model | **Air**{ .zh .zh-air } | ● | ○ | | | | | ○ |
| Fan, On Off | **Air**{ .zh .zh-air } | | | | | | | ● |
| Coils: Electric, Gas, DX | **Air**{ .zh .zh-air } | ● | ○ | | | | | ○ |
| Coils: Water, Water Source Heat Pump | **Air + Water**{ .zh .zh-both } | ● | ○ | | | ● | | ○ |
| Heat Recovery | **Air**{ .zh .zh-air } | | ● | | | | | ○ |
| Evaporative Cooler | **Air**{ .zh .zh-air } | ● | ○ | | | | | |
| Humidifier | **Air**{ .zh .zh-air } | ● | | | | | | |
| Unitary systems | **Air**{ .zh .zh-air } | ● | | | | | | |
| Air terminals | **Air**{ .zh .zh-air } | | | ● | | | ● | |
| Chilled Beam | **Air + Water**{ .zh .zh-both } | | | ● | | ● | ● | |
| Supply Plenum, Return Plenum | **Air**{ .zh .zh-air } | | | ● | | | ● | |
| Pumps, Bypass Pipe | **Water**{ .zh .zh-water } | | | | ● | ○ | | |
| Boiler, District Heating, District Cooling | **Water**{ .zh .zh-water } | | | | ● | | | |
| Cooling towers, fluid coolers, Ground Heat Exchanger | **Water**{ .zh .zh-water } | | | | ● | | | |
| Chiller, Heat Pump Plant Heating / Cooling, Water Heater | **Water**{ .zh .zh-water } | | | | ● | ○ | | |
| Heat Pump Water to Water, Heat Exchanger Water | **Water**{ .zh .zh-water } | | | | ● | ● | | |
| Water Use | **Water**{ .zh .zh-water } | | | | | ● | | |
| Baseboard (Water, Radiant Water), Cooling Panel, Radiant Surfaces (Variable, Constant Flow) | **Water**{ .zh .zh-water } | | | | | ● | ● | |
| Fan Coil, Water Source Heat Pump | **Air + Water**{ .zh .zh-both } | | | | | ● | ● | |
| Packaged Terminal AC / Heat Pump, Unit Heater, Unit Ventilator | **No loop**{ .zh .zh-none } | | | | | ○ | ● | |
| VRF Outdoor Unit | **No loop**{ .zh .zh-none } | | | | | ○ | | |
| VRF Indoor Unit | **No loop**{ .zh .zh-none } | | | | | | ● | |
| Baseboard (Electric, Radiant Electric), Radiant Surfaces Electric, Radiant Heater | **No loop**{ .zh .zh-none } | | | | | | ● | |
| Energy Recovery Ventilator, Zone Ventilation, Exhaust Fan, Dehumidifier | **No loop**{ .zh .zh-none } | | | | | | ● | |

</div>

A component with two ● has to be linked in both places. A water coil, for example, is in the air stream, and its water output leads to *Demand* of a plant loop. If it is built into a unit, only the water output is left to link. With a water coil, unitary systems and air terminals also need a plant loop.

## Air

<div class="zonal-hvac" markdown>

| Component | Must be combined with | Can be combined with |
| --- | --- | --- |
| Outdoor Air System | | Heat Recovery, fans and coils on *Outdoor Air* and *Relief Air* |
| Heat Recovery | **Both** *Outdoor Air* and *Relief Air* of the Outdoor Air System; or an Energy Recovery Ventilator | |
| Fan, On Off | A unit that it is built into | |
| Coil: Water | Plant loop with hot or chilled water | |
| Coil: Water Source Heat Pump | Plant loop that supplies and takes heat | Boiler and cooling tower, or a ground heat exchanger, on that loop |
| Coil: Electric, Gas, DX | | Every fan |
| Humidifier | *Setpoint, Minimum Humidity* directly behind it; a humidistat in a zone of the loop | |
| Unitary System | At least one coil; a controlling zone if the loop serves several | Fan, second coil, supplemental heating |
| Unitary Heat Pump | A controlling zone if the loop serves several | Gas instead of electric supplemental heating |
| Unitary VAV with Bypass | | Terminals *VAV Heat and Cool* |

</div>

Unitary systems do not work in an air loop with *Two Ducts*.

## Plant

<div class="zonal-hvac" markdown>

| Component | Loop Type | Must be combined with | Can be combined with |
| --- | --- | --- | --- |
| Boiler, District Heating | Heating | | Other heat sources in parallel |
| Water Heater | Heating | | Water Use; a second loop on *Demand Water* that heats the tank |
| Chiller, Electric | Cooling | | Loop with a cooling tower on *Demand Water*; cooled by air without it |
| District Cooling | Cooling | | Chillers in parallel |
| Heat Pump: Plant Heating | Heating | | Source loop on *Demand Water*; air as the source without it |
| Heat Pump: Plant Cooling | Cooling | | Loop on *Demand Water* that takes the heat; air without it |
| Heat Pump: Water to Water Heating | Heating | **Second loop** on *Demand Water* | Ground heat exchanger on that loop |
| Heat Pump: Water to Water Cooling | Cooling | **Second loop** on *Demand Water* | Ground heat exchanger on that loop |
| Heat Exchanger, Water | any | **Second loop** on *Demand Water* | |
| Cooling Tower, Fluid Cooler | Condenser | | Chiller or heat pump on the demand side |
| Ground Heat Exchanger | any | | Heat pumps on the demand side. In parallel branches, put the setpoint behind the *Mixer*. |
| Water Use | Heating | | Water Heater on the supply side |

</div>

The loop type has to match **one** of the components on the supply side. A loop for heat pumps with a boiler and a cooling tower can have either type.

## Air Terminals

All of them need an air loop and *Thermal Zones*.

<div class="zonal-hvac" markdown>

| Terminal | Air loop | Must be combined with | Can be combined with |
| --- | --- | --- | --- |
| Constant Volume; VAV; VAV Heat and Cool | One duct | | Plenums |
| Constant Volume Reheat; VAV Reheat; VAV Heat and Cool Reheat | One duct | A reheat coil: Water (with a hot water loop), Electric or Gas | Plenums |
| Parallel, Series Fan Powered | One duct | | Reheat coil: Electric (default), Water or Gas; plenums |
| Chilled Beam | One duct | *Cooling Coil, Chilled Beam* on a chilled water loop | Radiators for heating; plenums |
| Dual Duct VAV, Constant Volume, Outdoor Air | *Two Ducts* | A setpoint at the end of **each** duct; a fan in front of the split or in each duct | Outdoor Air System in front of the split; Return Plenum |
| Supply Plenum | One duct | A thermal zone of its own, without equipment | |
| Return Plenum | One or two ducts | A thermal zone of its own, without equipment | |

</div>

## Zones

All of them need *Thermal Zones*, except the VRF Outdoor Unit. None of them needs an air loop.

<div class="zonal-hvac" markdown>

| Unit | Must be combined with | Can be combined with |
| --- | --- | --- |
| Baseboard: Water, Radiant Water | Its own *Heating Coil* on a hot water loop | |
| Cooling Panel | *Cooling Coil, Panel* on a chilled water loop | |
| Fan Coil, Four Pipe | *Cooling Coil, Water* on a chilled water loop; a heating coil: Water (hot water loop) or Electric | |
| Water Source Heat Pump | Heating **and** cooling coil *Water Source Heat Pump*, both on a plant loop | Supplemental heating |
| Radiant Surfaces: Variable, Constant Flow | A construction with a [heat source](manual/inspector/properties.md#heat-source); a heating **or** cooling coil of the same kind on a plant loop | Both coils |
| Radiant Surfaces, Electric | A construction with a heat source | |
| VRF Outdoor Unit | At least one VRF Indoor Unit (*Refrigerant*) | Plant loop; cooled by air without it |
| VRF Indoor Unit | One VRF Outdoor Unit (*Refrigerant*) | Supplemental heating: Electric or Gas |
| Radiant Heater, High Temperature | A schedule for the heating setpoint | |
| Dehumidifier | A humidistat in the zone | |
| Packaged Terminal AC / Heat Pump, Unit Heater | | A water coil on a hot water loop |
| Unit Ventilator | | Heating and cooling coil |
| Energy Recovery Ventilator; Zone Ventilation; Exhaust Fan; Baseboard: Electric, Radiant Electric | | |

</div>

## Fans and coils inside units

**Bold** is what the unit gets if you link nothing. Parts marked with * are optional: without a link the unit has none.

<div class="zonal-hvac" markdown>

| Unit | Fan | Heating or reheat coil | Cooling coil | Supplemental heating |
| --- | --- | --- | --- | --- |
| Unitary System | Constant Volume, Variable Volume, On Off, System Model \* | Water, Electric, Gas, DX, HP \* | Water, DX, DX Two Speed, HP \* | Water, Electric, Gas \* |
| Unitary Heat Pump | Constant Volume, **On Off** | **DX** | **DX** | **Electric**, Gas |
| Unitary VAV with Bypass | **Constant Volume**, On Off, System Model | Water, Electric, **Gas**, DX, VRF | **DX** | – |
| Air Terminal, VAV Reheat | – | **Water**, Electric, Gas | – | – |
| Air Terminal, Parallel Fan Powered | **Constant Volume**, System Model | Water, **Electric**, Gas | – | – |
| Air Terminal, Constant Volume Reheat | – | **Water**, Electric, Gas | – | – |
| Air Terminal, Series Fan Powered | **Constant Volume**, System Model | Water, **Electric**, Gas | – | – |
| Air Terminal, VAV Heat and Cool Reheat | – | **Water**, Electric, Gas | – | – |
| Fan Coil, Four Pipe | **On Off**, System Model | **Water**, Electric | **Water** | – |
| Packaged Terminal AC | Constant Volume, **On Off**, System Model | Water, **Electric**, Gas | **DX** | – |
| Packaged Terminal Heat Pump | Constant Volume, **On Off**, System Model | **DX** | **DX** | Water, **Electric**, Gas |
| Unit Heater | **Constant Volume**, Variable Volume, On Off, System Model | Water, **Electric**, Gas | – | – |
| Water Source Heat Pump | **On Off**, System Model | **HP** | **HP** | Water, **Electric**, Gas |
| VRF Indoor Unit | Constant Volume, **On Off**, System Model | **VRF** | **VRF** | Electric, Gas \* |
| Energy Recovery Ventilator | **On Off**, System Model | – | – | – |
| Unit Ventilator | **Constant Volume**, Variable Volume, On Off, System Model | Water, Electric, Gas \* | Water \* | – |

</div>

*HP* = *Water Source Heat Pump*, *DX* = *DX Single Speed*. A default that uses water still has to be linked, because it needs a plant loop.

## Setpoints and operation

<div class="zonal-hvac" markdown>

| Node | Medium | Note |
| --- | --- | --- |
| Setpoint: Scheduled, Outdoor Air Reset, Follow Outdoor Air, Follow Ground, Scheduled High and Low | **Air**{ .zh .zh-air } or **Water**{ .zh .zh-water } | *Scheduled High and Low* needs both schedules |
| Setpoint: Warmest Zone, Coldest Zone, Average Cooling, Average Heating | **Air**{ .zh .zh-air } | For loops with several zones |
| Setpoint: Single Zone Reheat, Cooling, Heating | **Air**{ .zh .zh-air } | Follows one control zone of the loop |
| Setpoint, Mixed Air | **Air**{ .zh .zh-air } | Between the components, never at the end. Needs another setpoint at the end. |
| Setpoint: Minimum, Maximum Humidity | **Air**{ .zh .zh-air } | Needs a humidistat in a zone of the loop |
| Night Cycle, Optimum Start, Night Ventilation | **Air**{ .zh .zh-air } | Only one night cycle per loop |
| Availability: Scheduled, On, Off; Turn On / Off at High / Low Temperature | **Air**{ .zh .zh-air } or **Water**{ .zh .zh-water } | |
| Operation by Heating Load, Cooling Load | **Water**{ .zh .zh-water } | One of each per loop. Every component has to be in a range. |
| Operation by Outdoor Dry-Bulb, Wet-Bulb, Dewpoint, Humidity | **Water**{ .zh .zh-water } | Only one of the four per loop. Every component has to be in a range. |

</div>

## Common combinations

<div class="zonal-hvac" markdown>

| System | In the rooms | Air loop | Plant loops |
| --- | --- | --- | --- |
| Radiators | Baseboard, Water | | Hot water: pump, boiler |
| Floor heating | Radiant Surfaces, Variable Flow | | Hot water: pump, boiler or heat pump |
| Ventilation with radiators | Air Terminal, Constant Volume; Baseboard, Water | Outdoor Air System with Heat Recovery, heating coil, fan | Hot water |
| VAV with reheat | Air Terminal, VAV Reheat | Outdoor Air System, cooling coil, Fan Variable Volume | Hot water, chilled water, condenser water |
| Fan coils with fresh air | Fan Coil; Air Terminal, Constant Volume | Outdoor Air System with Heat Recovery, coils, fan | Hot water, chilled water, condenser water |
| VRF | VRF Indoor Unit | | None; VRF Outdoor Unit |
| Ground source heat pumps | Water Source Heat Pump | | One loop: pump, Ground Heat Exchanger |

</div>

[Ready-Made Systems](manual/hvac/editor.md#ready-made-systems) adds many of these complete. *Check System* lists [what is missing](manual/hvac/check-export.md#check-system).
