"""Create OpenStudio HVAC objects of the types in `overrides.TYPES` with working defaults."""

from __future__ import annotations

from .overrides import ALWAYS_ON, TEMPERATURE, TYPES, Part

# Schedules every model can make by itself: name -> method
BUILT_IN_SCHEDULES = {
    "Always On Discrete": "alwaysOnDiscreteSchedule",
    "Always Off Discrete": "alwaysOffDiscreteSchedule",
    "Always On Continuous": "alwaysOnContinuousSchedule",
}
TEMPERATURE_SCHEDULE = "Zonal Supply Temperature"


def _temperature_schedule(openstudio, model):
    """A constant 60 °C schedule with temperature limits; scheduled setpoint managers refuse any other kind."""
    found = model.getScheduleRulesetByName(TEMPERATURE_SCHEDULE)
    if found.is_initialized():
        return found.get()
    schedule = openstudio.model.ScheduleRuleset(model, 60.0)
    schedule.setName(TEMPERATURE_SCHEDULE)
    return schedule


def create(openstudio, model, name: str, parts: dict | None = None):
    """Create an object that can exist on its own.

    Args:
        openstudio: The openstudio module.
        model: Model that gets the object.
        name: Key of `overrides.TYPES`.
        parts: Part key -> existing component; missing ones are created with their default type.
    """
    args = []
    for arg in TYPES[name].args:
        if arg == ALWAYS_ON:
            args.append(model.alwaysOnDiscreteSchedule())
        elif arg == TEMPERATURE:
            args.append(_temperature_schedule(openstudio, model))
        elif isinstance(arg, Part):
            args.append((parts or {}).get(arg.key) or create(openstudio, model, arg.default))
    obj = getattr(openstudio.model, name)(model, *args)
    for part in TYPES[name].late:
        if part.key in (parts or {}):
            old = getattr(obj, part.getter or part.key)()
            getattr(obj, f"set{part.key[0].upper()}{part.key[1:]}")(parts[part.key])
            old.remove()
    if name == "WaterUseConnections":  # useless without an equipment, which has all the values
        equipment = openstudio.model.WaterUseEquipment(openstudio.model.WaterUseEquipmentDefinition(model))
        obj.addWaterUseEquipment(equipment)
    return obj


def owned(owner, name: str):
    """The object of type `name` that belongs to `owner`, None if it does not exist (yet) or `owner` has none.

    A water coil has its controller only once it is on a plant loop.
    """
    found = owner
    for step in TYPES[name].getter.split("."):
        getter = getattr(found, step, None)
        found = getter() if getter else None
        if hasattr(found, "is_initialized"):
            found = found.get() if found.is_initialized() else None
        elif isinstance(found, tuple):  # a list, of which the first counts
            found = found[0] if found else None
    return found
