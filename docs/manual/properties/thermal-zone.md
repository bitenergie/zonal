# Thermal Zone

!!! reference "Reference"

    Panel
    :   Sidebar ‣ Zonal ‣ Properties ‣ Thermal Zone

HVAC settings of the zone that the object's space belongs to. Set a [Thermal Zone](space.md) first. The values belong
to the zone, so all of its spaces share them.

Ideal Air Loads
:   Give the zone an ideal air loads system. Switch it off if the zone gets a real [HVAC system](../hvac/index.md).

Heating Setpoint Schedule, Cooling Setpoint Schedule
:   Thermostat schedules. HVAC systems run only in zones that have one.

Humidifying Setpoint Schedule, Dehumidifying Setpoint Schedule
:   Humidistat schedules.

The **+** button creates a constant schedule and uses it as the setpoint, for the zones of all selected objects. It starts
with 20 °C for heating, 26 °C for cooling, 30 % for humidifying and 60 % for dehumidifying; change its *Value* in the
[Inspector](../inspector/schedules.md). The **-** button removes the schedule from
the zone.
