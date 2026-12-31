"""What OpenStudio loses of an EnergyPlus .idf, kept as text for the next .idf export.

`lost` compares a file with its own way through OpenStudio (read and translated back), since that also drops objects it
has read, like lights of a space list. `put_back` adds them to the exported file, if all they refer to is still there.
"""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, fields

from .extra_objects import IGNORED, METER, REFERENCE, Extra, _idd, _value
from .kept import _same

KEPT_FOR_READER = re.compile(r"(HVACTemplate|Sizing|DesignSpecification|ZoneControl|ThermostatSetpoint):")
GEOMETRY = "Thermal Zones and Surfaces"  # group of the types that are drawn in the scene
NOT_DRAWN = {  # of that group
    *("ZoneList", "ZoneGroup", "SpaceList", "GeometryTransform"),
    *("WindowProperty:StormWindow", "WindowProperty:AirflowControl", "WindowProperty:FrameAndDivider"),
    *("WindowShadingControl", "ShadingProperty:Reflectance"),
}
EQUIPMENT = "ZoneVentilation:"  # OpenStudio reads it as equipment of the zone, which Zonal does not take from an .idf
SYSTEMS = re.compile(
    r"HVAC|Fans|Coils|Evaporative|Humidifiers|Heat Recovery|Unitary|Refrigerant|Controllers|Air Distribution|"
    r"Node-Branch|Pumps|Plant|Condenser|Solar Collectors|Water Heaters|Availability Managers|Setpoint Managers|Faults"
)  # groups
MAKES_SYSTEM = re.compile(r"(HVACTemplate:(?!Thermostat)|ZoneHVAC:|AirLoopHVAC$|PlantLoop$|CondenserLoop$)")
CONTROL = re.compile(r"(EnergyManagementSystem|PythonPlugin):")
WATCHES = re.compile(r"EnergyManagementSystem:(Sensor|Actuator|InternalVariable)$")
ADDED = re.compile(r"(LifeCycleCost:|Sizing:Parameters$)")
TEMPLATE = "HVACTemplate:"
PERIOD = "RunPeriod"
THERMOSTAT = "ZoneControl:Thermostat"
DRAWN = {  # fields that can be empty after reading: construction, frame
    "BuildingSurface:Detailed": (2,),
    "FenestrationSurface:Detailed": (2, 6),
}
FIXED = {"people", "lightinglevel", "equipmentlevel", "flow/zone"}  # methods that do not depend on the floor area
LOADS = {"Internal Gains", "Zone Airflow"}  # OpenStudio puts the name of the space in front of theirs


@dataclass(frozen=True)
class _Shape:
    """What the data dictionary says about a type, as plain data."""

    group: str
    unique: bool
    key: int  # index of the field with the name, or of the reference that tells which object is meant; else -1
    fields: tuple[tuple[tuple, tuple], ...]  # per field: kinds of reference its value is, kinds it needs
    size: int  # of a group of the list at the end, 0 = none

    def at(self, index: int) -> tuple[tuple, tuple]:
        """The entry of `fields` for a value."""
        if index < len(self.fields):
            return self.fields[index]
        return (
            self.fields[len(self.fields) - self.size + (index - len(self.fields)) % self.size]
            if self.size
            else ((), ())
        )

    @property
    def listed(self) -> int:
        """Index of the first value of the list at the end."""
        return len(self.fields) - self.size


_shapes: dict[str, _Shape] = {}


def _shape(openstudio, kind: str) -> _Shape:
    if kind not in _shapes:
        idd, fields = _idd(openstudio, kind), []
        size = idd.properties().numExtensible
        for i in range(idd.numFields() + size):
            p = idd.getField(i).get().properties()
            fields.append((tuple(p.references), tuple(p.objectLists) if p.type.valueName() == REFERENCE else ()))
        key = 0 if not METER.match(kind) and (idd.hasNameField() or (idd.numFields() and fields[0][1])) else -1
        _shapes[kind] = _Shape(idd.group(), idd.properties().unique, key, tuple(fields), size)
    return _shapes[kind]


def _plain(o) -> Extra:
    return Extra(o.iddObject().name(), [_value(o, i) for i in range(o.numFields())])


class _Names:
    """The names of a file by kind of reference."""

    def __init__(self, openstudio, objects: Iterable[Extra], undefined: Iterable[str] = ()):
        self.os, self.kinds = openstudio, defaultdict(set)
        self.undefined = {n.casefold() for n in undefined}
        for o in objects:
            self.add(o)

    def add(self, o: Extra) -> None:
        """Count the names of one more object."""
        shape = _shape(self.os, o.type)
        for i, value in enumerate(o.fields):
            for ref in shape.at(i)[0]:
                self.kinds[ref].add(value.casefold())

    def taken(self, o: Extra) -> bool:
        """Whether something that can stand in for it has the name, like a schedule of another type."""
        shape = _shape(self.os, o.type)
        kinds = shape.at(0)[0] if shape.key == 0 else ()
        return bool(kinds) and all(o.fields[0].casefold() in self.kinds[r] for r in kinds)

    def missing(self, o: Extra) -> list[int]:
        """Indices of the fields that name something that does not exist."""
        shape = _shape(self.os, o.type)
        return [
            i
            for i, value in enumerate(o.fields)
            if value
            and (needs := shape.at(i)[1])
            and value.casefold() not in self.undefined
            and not any(value.casefold() in self.kinds[r] for r in needs)
        ]


class _There:
    """Finds out whether a file has an object already."""

    def __init__(self, openstudio, objects: list[Extra]):
        self.os = openstudio
        self.named: dict[tuple, Extra] = {}
        self.by_type = defaultdict(list)
        for o in objects:
            self.by_type[o.type].append(o)
            if (key := self.key(o)) is not None:
                self.named[key] = o

    def key(self, o: Extra):
        """Type and name, None for objects without a name."""
        i = _shape(self.os, o.type).key
        return (o.type, o.fields[i].casefold()) if 0 <= i < len(o.fields) else None

    def has(self, o: Extra) -> bool:
        """Whether there is one of this name, or one that says the same if it has none."""
        if _shape(self.os, o.type).unique:
            return bool(self.by_type[o.type])
        if (key := self.key(o)) is not None:
            return key in self.named
        return any(_equal(o, other) for other in self.by_type[o.type])


def _equal(a: Extra, b: Extra) -> bool:
    size = max(len(a.fields), len(b.fields))
    x, y = ([*e.fields, *[""] * (size - len(e.fields))] for e in (a, b))
    return all(map(_same, x, y))


@dataclass
class Loss:
    """What OpenStudio loses of a file.

    Attributes:
        objects: Objects to put back.
        fragments: Type and name of the parts of systems OpenStudio did read; `objects` has the whole systems.
        blanks: Type, name, index and value of fields it empties.
        keys: What sensors and actuators watch, as far as it is in the file.
        added: Types of `ADDED` the file does not have, but OpenStudio writes.
        undefined: Names the file itself does not define, which EnergyPlus puts up with.
        controls: Type and name of all sensors, actuators and programs of the file, read or not.
        period: Values of the run period as OpenStudio wrote it: it loses the first weekday and the holidays.
        setpoints: `setpoints` of the model as it was read: what differs from it later was set in Zonal.
    """

    objects: list[Extra]
    fragments: list[list[str]]
    blanks: list[tuple[str, str, int, str]]
    keys: list[str] = field(default_factory=list)
    added: list[str] = field(default_factory=list)
    undefined: list[str] = field(default_factory=list)
    controls: list[list[str]] = field(default_factory=list)
    period: list[str] = field(default_factory=list)
    setpoints: dict[str, list[str]] = field(default_factory=dict)

    def dumps(self) -> str:
        """As text."""
        objects = [[o.type, *o.fields] for o in self.objects]
        others = [getattr(self, f.name) for f in fields(self)[1:]]
        return json.dumps([objects, *others], ensure_ascii=False)

    @classmethod
    def loads(cls, data: str) -> Loss:
        """The opposite of `dumps`."""
        objects, *others = json.loads(data)
        return cls([Extra(kind, values) for kind, *values in objects], *others)


# --- on import -------------------------------------------------------------------------------


def without_unreadable(openstudio, file) -> list:
    """Take out of a file what confuses OpenStudio before it reads it, and return the objects.

    It reads only fragments of HVAC systems, and crashes at some (air terminals with an availability schedule). With a
    second run period it takes neither of them. A single object it finds invalid makes it refuse the file.
    """
    taken, periods = [], 0
    draft = openstudio.StrictnessLevel("Draft")
    for o in list(file.objects()):
        kind = o.iddObject().name()
        periods += kind == PERIOD
        system = SYSTEMS.search(o.iddObject().group()) and not KEPT_FOR_READER.match(kind)
        if system or (kind == PERIOD and periods > 1) or not o.isValid(draft):
            taken.append(o)
            file.removeObject(o)
    return taken


def lost(openstudio, file, untranslated, translated) -> Loss:
    """What of a file does not survive OpenStudio, without geometry.

    Args:
        openstudio: The openstudio module.
        file: The file as `IdfFile`.
        untranslated: Objects the reader says it cannot read.
        translated: The model that was read, translated back.
    """
    source = [o for o in map(_plain, file.objects()) if o.type not in IGNORED]
    unread = {o.text() for o in map(_plain, untranslated)}
    back = list(map(_plain, translated.objects()))
    group = lambda o: _shape(openstudio, o.type).group
    out, fragments = [], []
    if any(MAKES_SYSTEM.match(o.type) and not o.type.startswith(TEMPLATE) for o in source):
        # OpenStudio reads only fragments of systems: all of it counts as lost
        is_system = lambda o: bool(SYSTEMS.search(group(o))) and not o.type.startswith(TEMPLATE)
        out = [o for o in source if is_system(o)]
        fragments = [o for o in back if is_system(o)]
        source_left = [o for o in source if not is_system(o)]
        back = [o for o in back if not is_system(o)]
    else:
        source_left = source
    there, names = _There(openstudio, back), _Names(openstudio, back)
    before, rest, blanks = Counter(o.type for o in source), [], []
    for o in source_left:
        shape = _shape(openstudio, o.type)
        if shape.group == GEOMETRY and o.type not in NOT_DRAWN:
            twin = there.named.get(there.key(o))
            if twin is not None:
                blanks += [b for b in _blanks(o, twin, 2) if b[2] in DRAWN.get(o.type, ())]
            continue
        if o.type == PERIOD or o.type.startswith(EQUIPMENT):
            out.append(o)
            continue
        name = o.fields[0].casefold() if o.fields else ""
        if o.text() in unread:
            gone = not there.has(o) or (shape.unique and not any(_equal(o, x) for x in there.by_type[o.type]))
        elif shape.group in LOADS:
            twins = [x for x in there.by_type[o.type] if x.fields[0].casefold().endswith(name) and _same_place(o, x)]
            twins = twins or [x for x in there.by_type[o.type] if _renumbered(o, x)]
            blanks += [b for x in twins for b in _blanks(o, x, 2)]
            gone = not twins
        else:  # read, but under another name perhaps
            if not shape.unique and (twin := there.named.get(there.key(o))) is not None:
                blanks += _blanks(o, twin, 1)
            gone = not there.has(o) and len(there.by_type[o.type]) < before[o.type]
            gone = gone and not names.taken(o)  # a schedule can come back as one of another type
        (out if gone else rest).append(o)
    out = _without_spaces(source, out)
    every = _Names(openstudio, source)
    open_names = sorted({o.fields[i] for o in out for i in every.missing(o)})
    by_name = defaultdict(list)
    for o in rest:
        if o.fields and (shape := _shape(openstudio, o.type)).key == 0:
            for kind in shape.at(0)[0]:
                by_name[kind, o.fields[0].casefold()].append(o)
    wanted = {
        (kind, v.casefold())
        for o in out
        for i, v in enumerate(o.fields)
        for kind in _shape(openstudio, o.type).at(i)[1]
    } | {(kind, v.casefold()) for t, _name, i, v in blanks for kind in _shape(openstudio, t).at(i)[1]}
    listed = set()
    while wanted:  # what they refer to comes along: the export of Zonal leaves out what the scene does not use
        new = [o for w in wanted for o in by_name.pop(w, ()) if id(o) not in listed]
        new = list({id(o): o for o in new}.values())
        listed |= {id(o) for o in new}
        out += new
        wanted = {
            (kind, v.casefold())
            for o in new
            for i, v in enumerate(o.fields)
            for kind in _shape(openstudio, o.type).at(i)[1]
        }
    keys = [list(k) for o in fragments if (k := there.key(o)) is not None]
    known = _values(o for o in source if not CONTROL.match(o.type))
    controls = [o for o in source if CONTROL.match(o.type)]
    watched = [k for k in _watched(controls) if k.casefold() in known]
    return Loss(
        out,
        keys,
        blanks,
        watched,
        sorted({o.type for o in map(_plain, translated.objects()) if ADDED.match(o.type)} - set(before)),
        open_names,
        [list(k) for o in controls if (k := there.key(o)) is not None],
        next((o.fields for o in back if o.type == PERIOD), []),
    )


def _values(objects: Iterable[Extra]) -> set[str]:
    """All values, without those of reports: they can ask for what does not exist."""
    return {v.casefold() for o in objects if not o.type.startswith("Output") for v in o.fields}


def _watched(objects: list[Extra]) -> list[str]:
    """Names of what sensors and actuators are for: plain text, no references."""
    return [o.fields[1] for o in objects if WATCHES.match(o.type) and len(o.fields) > 1 and o.fields[1]]


def setpoints(model) -> dict[str, list[str]]:
    """Zone -> names of the schedules for heating and cooling, of the zones with a thermostat."""
    found = {}
    for zone in model.getThermalZones():
        thermostat = zone.thermostatSetpointDualSetpoint()
        if thermostat.is_initialized():
            both = (
                thermostat.get().heatingSetpointTemperatureSchedule(),
                thermostat.get().coolingSetpointTemperatureSchedule(),
            )
            found[zone.nameString()] = [s.get().nameString() if s.is_initialized() else "" for s in both]
    return found


def _blanks(o: Extra, back: Extra, first: int) -> list[tuple[str, str, int, str]]:
    """Values from index `first` on that are empty after the way through OpenStudio."""
    fields = [*back.fields, *[""] * (len(o.fields) - len(back.fields))]
    return [(o.type, back.fields[0], i, v) for i, v in enumerate(o.fields) if i >= first and v and not fields[i]]


def _same_place(o: Extra, back: Extra) -> bool:
    """Whether a load of one zone is still in it; those of a list are told by their name alone."""
    zone, place = o.fields[1].casefold(), back.fields[1].casefold()
    return place in (zone, f"{zone} space") or back.fields[0].casefold() != o.fields[0].casefold()


def _renumbered(o: Extra, back: Extra) -> bool:
    """Whether it is the same load with another number: OpenStudio does not want the name of a zone twice."""
    a, b = (re.sub(r"[ _]?\d+$", "", x.fields[0].casefold()) for x in (o, back))
    zone = o.fields[1].casefold()
    return (
        b == a
        and back.fields[1].casefold() in (zone, f"{zone} space")
        and all(_same(x, y) for x, y in zip(o.fields[2:], back.fields[2:], strict=False) if x and y)
    )


def _without_spaces(source: list[Extra], out: list[Extra]) -> list[Extra]:
    """OpenStudio joins the spaces of a zone and names them anew: refer to the zones instead where that is the same."""
    zone_of = {o.fields[0].casefold(): o.fields[1] for o in source if o.type == "Space" and len(o.fields) > 1}
    if not zone_of:
        return out
    spaces = defaultdict(set)
    for space, zone in zone_of.items():
        spaces[zone].add(space)
    result = []
    for o in out:
        if o.type == "SpaceList":
            members = {v.casefold() for v in o.fields[1:] if v}
            zones = list(dict.fromkeys(zone_of[m] for m in sorted(members) if m in zone_of))
            if members and set().union(*(spaces[z] for z in zones)) == members:
                result.append(Extra("ZoneList", [o.fields[0], *zones]))
            continue
        result.append(o)
    whole = {next(iter(s)): zone for zone, s in spaces.items() if len(s) == 1}
    for o in result:
        if o.type == "ZoneList" or len(o.fields) < 2:
            continue
        place = o.fields[1].casefold()
        if place in whole:
            o.fields[1] = whole[place]
        elif place in zone_of and len(o.fields) > 3 and o.fields[3].casefold() in FIXED:
            o.fields[1] = zone_of[place]
    return result


# --- on export -------------------------------------------------------------------------------


def put_back(openstudio, file, name: str, loss: Loss, renamed: dict, warn: Callable[[str], None], now: dict) -> None:
    """Add the objects to an exported file.

    What the scene has itself wins. The HVAC systems of the file come back only as a whole.

    Args:
        openstudio: The openstudio module.
        file: The exported `IdfFile`.
        name: Name of the imported file.
        loss: Result of `lost`.
        renamed: Name in the imported file -> in the scene.
        warn: Called with the text of every problem.
        now: `setpoints` of the exported model.
    """
    group = lambda o: _shape(openstudio, o.type).group
    present, fragments = [], set(map(tuple, loss.fragments))
    parts = []  # of the systems of the file, as far as OpenStudio read them
    keys = _There(openstudio, [])
    for o in file.objects():
        plain = _plain(o)
        if keys.key(plain) in fragments:
            parts.append((o, plain))
        else:
            present.append(plain)
    objects = [_rename(openstudio, o, renamed) for o in loss.objects]
    periods = [o for o in present if o.type == PERIOD]
    if all(_equal(o, Extra(PERIOD, loss.period)) for o in periods):  # not changed since
        for o in list(file.objects()):
            if o.iddObject().name() == PERIOD:
                file.removeObject(o)
        present = [o for o in present if o.type != PERIOD]
    else:
        objects = [o for o in objects if o.type != PERIOD]
    systems = [o for o in objects if SYSTEMS.search(group(o))]
    others = [o for o in objects if not SYSTEMS.search(group(o))]
    changed = {}
    before = {renamed.get(zone, zone): names for zone, names in loss.setpoints.items()}
    for zone, names in now.items():
        old = before.get(zone, ["", ""])
        if any(new and new != was for new, was in zip(names, old, strict=True)):
            changed[zone.casefold()] = [new or was for new, was in zip(names, old, strict=True)]
    if changed:
        systems = _set_thermostats(systems, others, changed)
    dropped: list[Extra] = []
    if any(MAKES_SYSTEM.match(o.type) for o in systems):
        others, dropped = _complete(openstudio, [*present, *systems], others, loss.undefined)
        names = _Names(openstudio, [*present, *systems, *others], loss.undefined)
        broken = next(((o, i) for o in systems for i in names.missing(o)), None)
        why = ""
        if any(MAKES_SYSTEM.match(o.type) for o in present):
            why = "the scene has its own"
        elif broken is not None:
            why = f"{broken[0].type} {broken[0].fields[0]} needs {broken[0].fields[broken[1]]}, which is gone"
        if why:
            warn(f"{name}: its HVAC systems are left out: {why}")
            systems = []
            present += [plain for _o, plain in parts]
            parts = []
    others, more = _complete(openstudio, [*present, *systems], others, loss.undefined)
    dropped += more
    there_now = _values(o for o in (*present, *systems, *others) if not CONTROL.match(o.type))
    if missing := [k for k in loss.keys if renamed.get(k, k).casefold() not in there_now]:
        warn(f"{name}: its control programs (EMS) are left out: {missing[0]} is gone")
        others = [o for o in others if not CONTROL.match(o.type)]
        theirs = set(map(tuple, loss.controls))
        for o in list(file.objects()):  # those OpenStudio did read
            if keys.key(_plain(o)) in theirs:
                file.removeObject(o)
        present = [o for o in present if keys.key(o) not in theirs]
    others, more = _complete(openstudio, [*present, *systems], others, loss.undefined)
    dropped += more
    if dropped:
        counts = ", ".join(f"{n} {kind}" for kind, n in Counter(o.type for o in dropped).most_common(8))
        warn(f"{name}: left out, as something they refer to is gone: {counts}")
    # EnergyPlus 25.2 crashes with tariffs and life cycle costs if it runs only design days
    unwanted = (
        {k for k in loss.added if k.startswith("Life")}
        if any(o.type.startswith("UtilityCost:") for o in others)
        else set()
    )
    if systems:  # without this object EnergyPlus sizes with factor 1, OpenStudio writes 1.25 and 1.15
        unwanted |= {k for k in loss.added if k.startswith("Sizing")}
    for o in list(file.objects()) if unwanted else ():
        if o.iddObject().name() in unwanted:
            file.removeObject(o)
    for o, _plain_part in parts:
        file.removeObject(o)
    present = _zone_lists(file, present, others)
    _name_loads(openstudio, [*present, *others], others)
    there, names = _There(openstudio, present), _Names(openstudio, present)
    for o in (*systems, *others):
        if _shape(openstudio, o.type).unique:
            for old in list(file.getObjectsByType(_idd(openstudio, o.type))):
                file.removeObject(old)
        elif there.has(o) or names.taken(o):
            continue
        new = openstudio.IdfObject.load(o.text())
        if new.is_initialized():
            file.addObject(new.get())
    _fill(openstudio, file, loss.blanks, renamed)


def _set_thermostats(systems: list[Extra], others: list[Extra], changed: dict[str, list[str]]) -> list[Extra]:
    """The systems of the file with the setpoints that were changed in Zonal.

    Args:
        systems: Objects of the systems.
        others: Other objects of the file, with its lists of zones.
        changed: Zone in lower case -> names of the schedules for heating and cooling.
    """
    lists = {o.fields[0].casefold(): [v for v in o.fields[1:] if v] for o in others if o.type == "ZoneList"}
    result, added = [], {}
    for o in systems:
        zones = lists.get(o.fields[1].casefold(), [o.fields[1]]) if o.type == THERMOSTAT else ()
        if not any(z.casefold() in changed for z in zones):
            result.append(o)
            continue
        single = len(zones) == 1 and zones[0] == o.fields[1]
        for zone in zones:  # EnergyPlus names those of a list like this too
            control = Extra(o.type, [o.fields[0] if single else f"{zone} {o.fields[0]}", zone, *o.fields[2:]])
            if (names := changed.get(zone.casefold())) is not None:
                heating, cooling = names
                kind, number = (
                    ("DualSetpoint", 4)
                    if heating and cooling
                    else ("SingleHeating", 1)
                    if heating
                    else ("SingleCooling", 2)
                )
                own, always = f"{zone} Setpoints", f"Thermostat Type {number}"
                control.fields[2:] = [always, f"ThermostatSetpoint:{kind}", own]
                added[always] = Extra("Schedule:Constant", [always, "", str(number)])
                added[own] = Extra(f"ThermostatSetpoint:{kind}", [own, *filter(None, names)])
            result.append(control)
    return [*result, *added.values()]


def _zone_lists(file, present: list[Extra], objects: list[Extra]) -> list[Extra]:
    """OpenStudio turns lists of zones into lists of spaces: remove those the file has as list of the same zones.

    EnergyPlus names the loads of a list after its members, and demand managers and programs use these names.
    """
    zone_of = {o.fields[0].casefold(): o.fields[1].casefold() for o in present if o.type == "Space"}
    size = Counter(zone_of.values())
    wanted = {
        o.fields[0].casefold(): {v.casefold() for v in o.fields[1:] if v} for o in objects if o.type == "ZoneList"
    }
    same = set()
    for o in present:
        if o.type == "SpaceList" and o.fields[0].casefold() in wanted:
            zones = {zone_of.get(v.casefold(), "") for v in o.fields[1:] if v}
            if zones == wanted[o.fields[0].casefold()] and all(size[z] == 1 for z in zones):
                same.add(o.fields[0].casefold())
    for o in list(file.objects()) if same else ():
        if o.iddObject().name() == "SpaceList" and _value(o, 0).casefold() in same:
            file.removeObject(o)
    return [o for o in present if o.type != "SpaceList" or o.fields[0].casefold() not in same]


def _name_loads(openstudio, objects: list[Extra], users: list[Extra]) -> None:
    """Correct the names of single loads of a list in demand managers and programs.

    EnergyPlus names them "<zone> <load>", but "<space> <load>" as soon as a zone has a space, as all from OpenStudio.
    """
    spaces = defaultdict(list)
    for o in objects:
        if o.type == "Space":
            spaces[o.fields[1].casefold()].append(o.fields[0])
    lists = {o.fields[0].casefold(): [v for v in o.fields[1:] if v] for o in objects if o.type == "ZoneList"}
    names = {}
    for o in objects:
        if len(o.fields) > 1 and _shape(openstudio, o.type).group in LOADS:
            for zone in lists.get(o.fields[1].casefold(), ()):
                if len(there := spaces[zone.casefold()]) == 1:
                    names[f"{zone} {o.fields[0]}".casefold()] = f"{there[0]} {o.fields[0]}"
    for o in users if names else ():
        if CONTROL.match(o.type) or o.type.startswith("DemandManager:"):
            o.fields[:] = [names.get(v.casefold(), v) for v in o.fields]


def _rename(openstudio, o: Extra, renamed: dict) -> Extra:
    """The object with the present names of surfaces and zones; a copy, as the list can be used again."""
    shape = _shape(openstudio, o.type)
    watches = 1 if WATCHES.match(o.type) else -1
    return Extra(o.type, [renamed.get(v, v) if shape.at(i)[1] or i == watches else v for i, v in enumerate(o.fields)])


def _complete(
    openstudio, present: list[Extra], objects: list[Extra], undefined: list[str]
) -> tuple[list[Extra], list[Extra]]:
    """The objects whose references exist, and the others. Lists only lose the entries that are gone."""
    dropped = []
    while True:
        names, kept = _Names(openstudio, [*present, *objects], undefined), []
        for o in objects:
            missing, shape = names.missing(o), _shape(openstudio, o.type)
            if (
                missing
                and shape.size == 1
                and min(missing) >= shape.listed
                and len(missing) < len(o.fields) - shape.listed
            ):
                o = Extra(o.type, [v for i, v in enumerate(o.fields) if i not in missing])
            elif missing:
                dropped.append(o)
                continue
            kept.append(o)
        if len(kept) == len(objects):
            return kept, dropped
        objects = kept


def _fill(openstudio, file, blanks: list, renamed: dict) -> None:
    """Enter the values OpenStudio has emptied, where they are still empty and what they name exists."""
    wanted = defaultdict(list)
    for kind, name, index, value in blanks:
        wanted[kind, renamed.get(name, name).casefold()].append((index, value))
    names = _Names(openstudio, map(_plain, file.objects())) if wanted else None
    for o in file.objects() if wanted else ():
        for index, value in wanted.get((o.iddObject().name(), _value(o, 0).casefold()), ()):
            needs, value = _shape(openstudio, o.iddObject().name()).at(index)[1], renamed.get(value, value)
            if not _value(o, index) and (not needs or any(value.casefold() in names.kinds[r] for r in needs)):
                o.setString(index, value)
