# Components

!!! reference "Reference"

    Editor
    :   Node editor *Zonal HVAC*

    Menu
    :   Add (++shift+a++)

The nodes of the *Add* menu, by sub menu. *Controls* and *Operation* have [a page of their own](controls.md).
Which components fit together: [HVAC components cheat sheet](../../cheat-sheet-hvac.md).

## Loops

| Node | Use |
| --- | --- |
| Air Loop | Central air system. *Two Ducts* adds a second supply side for dual duct terminals. |
| Plant Loop | Hot water, chilled water, condenser water or service hot water. *Loop Type* and *Exit Temperature* are its design values. |
| Mixer | Joins [parallel branches](editor.md#parallel-branches) |

## Air

Components of an air loop, and parts of units.

| Nodes | Use |
| --- | --- |
| Outdoor Air System | Outdoor air for the air loop, with the economizer. Heat recovery and coils for the outdoor air lead to its inputs *Outdoor Air* and *Relief Air*. |
| Fan: Constant Volume, Variable Volume, On Off, System Model | Every air loop needs one. *On Off* is for units that cycle. |
| Heating Coil: Water, Electric, Gas, DX Single Speed, Water Source Heat Pump | |
| Cooling Coil: Water, DX Single Speed, DX Two Speed, Water Source Heat Pump | |
| Heat Recovery | Between outdoor air and relief air |
| Evaporative Cooler: Direct, Indirect | |
| Humidifier: Electric, Gas | Needs *Setpoint, Minimum Humidity* directly behind it, and a humidistat in a zone |
| Unitary System, Unitary Heat Pump, Unitary VAV with Bypass | Fan and coils in one unit that follows the thermostat of its controlling zone |

## Plant

| Nodes | Use |
| --- | --- |
| Pump: Constant Speed, Variable Speed | Every plant loop needs one |
| Pumps in Parallel: Constant Speed, Variable Speed | Several equal pumps as one node |
| Boiler, Water Heater | *Water Heater* has a tank |
| Chiller, Electric | *Demand Water* leads to the loop of the cooling tower; without it the chiller is cooled by air |
| Cooling Tower: Single, Two, Variable Speed; Fluid Cooler: Dry, Evaporative | Give off heat outdoors |
| Heat Pump: Plant Heating, Plant Cooling | With air as the source, or water if *Demand Water* is linked |
| Heat Pump: Water to Water Heating, Cooling | Between two plant loops |
| Heat Exchanger, Water | Between two plant loops |
| Ground Heat Exchanger, Vertical | Boreholes |
| District Heating, District Cooling | |
| Water Use | Taps and showers, on the demand side of a loop for service hot water |
| Bypass Pipe | A branch without equipment |

## Air Terminals

They bring the air of an air loop into the rooms. Link their output *Air* to *Demand* and the rooms to *Zones*.

| Nodes | Use |
| --- | --- |
| Air Terminal: Constant Volume, Constant Volume Reheat | The same air flow all the time |
| Air Terminal: VAV, VAV Reheat, VAV Heat and Cool, VAV Heat and Cool Reheat | The air flow follows the load |
| Air Terminal: Parallel Fan Powered, Series Fan Powered | With a fan of their own |
| Chilled Beam | With a cooling coil for water |
| Air Terminal: Dual Duct VAV, Constant Volume, Outdoor Air | For an air loop with *Two Ducts* |
| Supply Plenum, Return Plenum | A space above the ceiling or below the floor that the air flows through. It is a thermal zone of its own. |

## Zones

Units in the rooms. Most work without an air loop.

| Nodes | Use |
| --- | --- |
| Thermal Zones | [The rooms](editor.md#thermal-zones) |
| Fan Coil, Four Pipe | Fan with a heating and a cooling coil for water |
| Baseboard: Water, Electric, Radiant Water, Radiant Electric | Radiators. Those with water have their own *Heating Coil* node. |
| Unit Heater; Radiant Heater, High Temperature | For halls |
| Packaged Terminal AC, Packaged Terminal Heat Pump | Compact units in the outer wall |
| Water Source Heat Pump | On a water loop |
| VRF Outdoor Unit, VRF Indoor Unit | The *Refrigerant* link leads from the outdoor unit to all its indoor units |
| Radiant Surfaces: Variable Flow, Constant Flow, Electric | [Heated and cooled floors and ceilings](#radiant-floors-and-ceilings) |
| Cooling Panel | With its own cooling coil node |
| Energy Recovery Ventilator, Unit Ventilator | Outdoor air for single rooms, with or without heat recovery |
| Zone Ventilation, Exhaust Fan, Dehumidifier | |

## Radiant Floors and Ceilings

The pipes or wires are part of the construction. In the [Inspector](../inspector/properties.md#heat-source), set *Heat Source After
Layer* of the floor or ceiling construction. If it is a construction of the template, all floors that use it are heated.

On the node *Radiant Surfaces*, choose floors, ceilings, both or all surfaces of the zones. Rooms without such a
construction are left out, with a warning. Empty setpoints follow the thermostat of the zone.
