"""Objects the user adds as text: OpenStudio objects go into the model, EnergyPlus objects into the translated .idf.

An object with the type and name of an existing one changes that one: its fields are taken over, those the text leaves
out at the end stay as they are. A list at the end of an object (layers, vertices, ...) is replaced as a whole.
"""

from __future__ import annotations

import re
import uuid
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field

from .kept import HANDLE, LIBRARY, _same

IGNORED = {"Version", "OS:Version", "Catchall", "CommentOnly", "UserCustom"}
REFERENCE = "ObjectListType"
METER = re.compile(r"(OS:)?Output:Meter\b")  # their name is that of the meter: several can have the same
WRONG = {  # `DataErrorType` of OpenStudio -> what is wrong with a value
    "DataType": "is not a value this field takes",
    "NumericBound": "is out of range",
    "NullAndRequired": "is missing",
}


@dataclass
class Extra:
    """An object of a text.

    Attributes:
        type: Name of the type, e.g. `OS:Schedule:Constant` or `Output:Variable`.
        fields: The values, as in the text; those of OpenStudio begin with the handle, which may be empty.
        source: Name of the text.
    """

    type: str
    fields: list[str]
    source: str = ""

    @property
    def openstudio(self) -> bool:
        """Whether it belongs into the model, not into the .idf."""
        return self.type.startswith("OS:")

    def text(self) -> str:
        """The object in the notation of an .idf."""
        return ",\n  ".join([self.type, *self.fields]) + ";\n"


@dataclass
class Extras:
    """All objects of the user, with what is wrong in the texts."""

    objects: list[Extra] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)

    @property
    def model(self) -> list[Extra]:
        """Those of OpenStudio."""
        return [e for e in self.objects if e.openstudio]

    @property
    def energyplus(self) -> list[Extra]:
        """Those of EnergyPlus."""
        return [e for e in self.objects if not e.openstudio]


# --- reading ---------------------------------------------------------------------------------


def split(text: str) -> tuple[list[list[str]], str]:
    """The objects of a text as lists of values, the type first; and what is left without a semicolon at its end."""
    bare = "\n".join(line.partition("!")[0] for line in text.splitlines())
    *objects, rest = bare.split(";")
    values = [[re.sub(r"\s*\n\s*", " ", v.strip()) for v in o.split(",")] for o in objects]
    return [v for v in values if any(v)], " ".join(rest.split())


def _idd(openstudio, name: str):
    """The description of a type, None if there is no such type."""
    try:
        return openstudio.IdfObject(openstudio.IddObjectType(name)).iddObject()
    except Exception:  # SWIG raises SystemError for an unknown name
        return None


def _field_name(idd, index: int) -> str:
    found = idd.getField(index)
    return found.get().name() if found.is_initialized() else f"field {index + 1}"


def _refers(idd, index: int) -> bool:
    """Whether a field takes the name of another object."""
    found = idd.getField(index)
    return found.is_initialized() and found.get().properties().type.valueName() == REFERENCE


def _label(idd, e: Extra) -> str:
    name = _name(idd, e)
    return f"{e.source}: {e.type}{f' {name}' if name else ''}"


def _name_index(idd) -> int:
    """Index of the field with the name, -1 for types without one."""
    return idd.nameFieldIndex().get() if idd.hasNameField() else -1


def _name(idd, e: Extra) -> str:
    """Name of the object, "" for types without one."""
    i = _name_index(idd)
    return e.fields[i] if 0 <= i < len(e.fields) else ""


def read(openstudio, texts: list[tuple[str, str]]) -> Extras:
    """Read the texts of the user and check each object by itself.

    Args:
        openstudio: The openstudio module.
        texts: Name and content of each text.
    """
    out = Extras()
    for source, text in texts:
        found, rest = split(text)
        if rest:
            out.problems.append(f"{source}: no semicolon at the end: {rest[:60]}")
        for kind, *values in found:
            idd = _idd(openstudio, kind)
            if idd is None:
                out.problems.append(f"{source}: there is no object type {kind[:60]}")
                continue
            if idd.name() == "Version" and values and not openstudio.energyPlusVersion().startswith(values[0]):
                now = openstudio.energyPlusVersion()
                out.problems.append(f"{source}: is for EnergyPlus {values[0]}, fields can have moved in {now}")
            if idd.name() in IGNORED:
                continue
            e = Extra(idd.name(), values, source)
            if e.openstudio and values and values[0] and not HANDLE.fullmatch(values[0]):
                e.fields.insert(0, "")  # written by hand, without a handle
            out.objects.append(e)
            out.problems.extend(check(openstudio, idd, e))
    return out


def check(openstudio, idd, e: Extra) -> list[str]:
    """What is wrong with the values of an object, without looking at others."""
    room = idd.numFields()
    if not idd.properties().extensible and len(e.fields) > room:
        return [f"{_label(idd, e)}: has {len(e.fields)} fields, there are only {room}"]
    values = e.fields
    if e.openstudio:  # an empty handle makes OpenStudio log a failed assertion
        values = [f"{{{uuid.uuid4()}}}", *e.fields[1:]]
    loaded = openstudio.IdfObject.load(Extra(e.type, values).text())
    if not loaded.is_initialized():
        return [f"{_label(idd, e)}: OpenStudio cannot read it"]
    out = []
    report = loaded.get().validityReport(openstudio.StrictnessLevel("Draft"))
    while (error := report.nextError()).is_initialized():
        error = error.get()
        if error.scope().valueName() != "Field":  # it has no field then, asking raises
            continue
        i = error.fieldIdentifier()
        described = idd.getField(i)
        if not described.is_initialized() or described.get().properties().type.valueName() in (REFERENCE, "HandleType"):
            continue
        value = e.fields[i] if i < len(e.fields) else ""
        what = WRONG.get(error.type().valueName(), "is wrong")
        out.append(f"{_label(idd, e)}: {_field_name(idd, i)}{f' = {value[:40]}' if value else ''} {what}")
    return out


def _key(idd, e: Extra) -> tuple[int, str]:
    """Index and value of the field that tells which object is meant, -1 if none does.

    Types without a name can begin with a reference instead, like the sizing of a zone: there is one per zone.
    """
    if METER.match(e.type):
        return -1, ""
    if name := _name(idd, e):
        return _name_index(idd), name
    first = 1 if e.openstudio else 0
    if not idd.hasNameField() and len(e.fields) > first and _refers(idd, first):
        return first, e.fields[first]
    return -1, ""


# --- OpenStudio objects ----------------------------------------------------------------------


def set_name(model, obj, name: str) -> None:
    """Name an object; only the class of a meter accepts a name that exists."""
    meter = model.getOutputMeter(obj.handle())
    (meter.get() if meter.is_initialized() else obj).setName(name)


class ModelExtras:
    """Puts the OpenStudio objects into the model: `seed` what others can name, `late` the rest.

    Args:
        openstudio: The openstudio module.
        extras: The objects; only those of OpenStudio count.
        warn: Called with the text of every problem.
    """

    def __init__(self, openstudio, extras: list[Extra], warn: Callable[[str], None]):
        self.os, self.warn = openstudio, warn
        self.waiting = extras
        self.inside = {e.fields[0]: e for e in extras if e.fields and e.fields[0]}  # by the handle in the text
        self.handles: dict[str, str] = {}  # handle in the text -> in the model
        self.names: set[str] = set()  # of schedules, which are not pruned then

    def seed(self, model) -> None:
        """Materials, constructions, schedules and space types, with all they refer to by handle."""
        chosen, new = set(), [e for e in self.waiting if LIBRARY.match(e.type.replace(":", "_"))]
        while new:
            chosen |= set(map(id, new))
            links = {h for e in new for v in e.fields[1:] for h in HANDLE.findall(v)}
            new = [e for h, e in self.inside.items() if h in links and id(e) not in chosen]
        self.put(model, [e for e in self.waiting if id(e) in chosen])

    def late(self, model) -> None:
        """Everything else, once the rooms and systems are there."""
        self.put(model, self.waiting)

    def put(self, model, extras: list[Extra]) -> None:
        """Create or find the objects first, then fill them: they can refer to each other in any order."""
        now = set(map(id, extras))
        self.waiting = [e for e in self.waiting if id(e) not in now]
        made = []
        for e in extras:
            obj = self.target(model, e)
            if obj is None:
                self.warn(f"{e.source}: OpenStudio cannot create {e.type}")
                continue
            made.append((e, obj))
            if "Schedule" in e.type:
                self.names.add(obj.nameString())
            if e.fields and e.fields[0]:
                self.handles[e.fields[0]] = str(obj.handle())
        for e, obj in made:
            self.fill(model, e, obj)
        self.drop_doubles(model, [obj for e, obj in made if _key(obj.iddObject(), e)[0] < 0])

    def target(self, model, e: Extra):
        """The object of the model that is meant, a new one if there is none."""
        kind = self.os.IddObjectType(e.type)
        there = list(model.getObjectsByType(kind))
        idd = _idd(self.os, e.type)
        if idd.properties().unique and there:
            return there[0]
        index, value = _key(idd, e)
        if index >= 0:
            for o in there:
                refers = o.getTarget(index)
                now = refers.get().nameString() if refers.is_initialized() else o.getString(index).get()
                if now.casefold() == value.casefold() or (value in self.handles and now == self.handles[value]):
                    return o
        new = model.addObject(self.os.IdfObject(kind))
        if not new.is_initialized():
            return None
        if name := _name(idd, e):
            set_name(model, new.get(), name)
        return new.get()

    def fill(self, model, e: Extra, obj) -> None:
        """Set the fields."""
        idd = obj.iddObject()
        count = idd.numFields()
        named = _name_index(idd)
        label = _label(idd, e)
        for i, value in enumerate(e.fields[1:count], 1):
            if i != named and (wrong := self.set(model, obj, i, value, _refers(idd, i))):
                self.warn(f"{label}: {_field_name(idd, i)} = {value[:40]}: {wrong}")
        size, values = idd.properties().numExtensible, e.fields[count:]
        if not size or not values:
            return
        obj.clearExtensibleGroups()
        for start in range(0, len(values), size):
            group, part = obj.pushExtensibleGroup(), values[start : start + size]
            if group.empty():
                self.warn(f"{label}: OpenStudio takes only {start // size} entries")
                return
            for k, value in enumerate(part):
                if wrong := self.set(model, group, k, value, _refers(idd, count + start + k)):
                    self.warn(f"{label}: {_field_name(idd, count + start + k)} = {value[:40]}: {wrong}")

    def set(self, model, obj, index: int, value: str, refers: bool) -> str:
        """Set one field of an object or group, `refers` to another object or not; returns what is wrong."""
        if HANDLE.fullmatch(value):
            handle = self.handles.get(value, value)
            if not model.getObject(self.os.toUUID(handle)).is_initialized():
                return "the object it refers to is not in the text"
            value = handle
        if obj.setString(index, value):
            return ""
        return "there is no such object" if refers else "OpenStudio refused it"

    def drop_doubles(self, model, objects: list) -> None:
        """Take out new objects without a name of their own that say the same as one of the model."""
        for obj in objects:
            named = -1 if METER.match(obj.iddObject().name()) else _name_index(obj.iddObject())
            values = lambda o, skip=named: [
                v.get() if (v := o.getString(i, True)).is_initialized() else ""
                for i in range(1, o.numFields())
                if i != skip
            ]
            mine = values(obj)
            for other in model.getObjectsByType(obj.iddObject().type()):
                if other.handle() != obj.handle():
                    theirs = values(other)
                    if len(theirs) == len(mine) and all(map(_same, mine, theirs)):
                        obj.remove()
                        break


# --- EnergyPlus objects ----------------------------------------------------------------------


def add_to_idf(openstudio, file, extras: list[Extra], warn: Callable[[str], None]) -> None:
    """Put the EnergyPlus objects of the user into the translated model.

    Args:
        openstudio: The openstudio module.
        file: Result of the translation, as `IdfFile`.
        extras: The objects; only those of EnergyPlus count.
        warn: Called with the text of every problem.
    """
    added = []
    for e in extras:
        idd = _idd(openstudio, e.type)
        there = list(file.getObjectsByType(idd))
        index, value = _key(idd, e)
        old = next((o for o in there if index >= 0 and _value(o, index).casefold() == value.casefold()), None)
        if idd.properties().unique and there:
            old = there[0]
        merged = e
        if old is not None:
            rest = [_value(old, i) for i in range(len(e.fields), old.numFields())]
            if idd.properties().extensible and len(e.fields) > idd.numFields():
                rest = []
            merged = Extra(e.type, e.fields + rest, e.source)
        elif any(_equal(o, e) for o in there if index < 0):
            continue
        new = openstudio.IdfObject.load(merged.text())
        if not new.is_initialized():
            continue  # `check` has said so
        if old is not None:
            file.removeObject(old)
        file.addObject(new.get())
        added.append((e, new.get()))
    _check_references(file, added, warn)


def _value(o, index: int) -> str:
    found = o.getString(index)
    return found.get() if found.is_initialized() else ""


def _equal(o, e: Extra) -> bool:
    """Whether an object of the file says the same; empty fields at the end do not count."""
    size = max(o.numFields(), len(e.fields))
    return all(_same(_value(o, i), e.fields[i] if i < len(e.fields) else "") for i in range(size))


def _check_references(file, added: list[tuple[Extra, object]], warn: Callable[[str], None]) -> None:
    """Warn about names no object has."""
    if not added:
        return
    names = defaultdict(set)  # kind of reference -> names
    for o in file.objects():
        idd = o.iddObject()
        for i in range(o.numFields()):
            described = idd.getField(i)
            for ref in described.get().properties().references if described.is_initialized() else ():
                names[ref].add(_value(o, i).casefold())
    for e, o in added:
        idd = o.iddObject()
        for i, value in enumerate(e.fields):
            described = idd.getField(i)
            if not value or not described.is_initialized():
                continue
            p = described.get().properties()
            if p.type.valueName() != REFERENCE or not p.objectLists:
                continue
            if not any(value.casefold() in names[ref] for ref in p.objectLists):
                warn(f"{_label(idd, e)}: {_field_name(idd, i)}: there is no {value}")


def library_model(openstudio, extras: list[Extra]):
    """A model with nothing but the OpenStudio objects, to look up what they offer."""
    model = openstudio.model.Model()
    maker = ModelExtras(openstudio, extras, lambda _text: None)
    maker.seed(model)
    maker.late(model)
    return model


def summary(extras: Extras) -> str:
    """What the texts contain, e.g. "2 OS:Material, 1 Output:Variable"."""
    return ", ".join(f"{n} {kind}" for kind, n in Counter(e.type for e in extras.objects).items())


def has_objects(text: str) -> bool:
    """Whether a text looks like objects, before OpenStudio is asked."""
    return any(re.fullmatch(r"[A-Za-z][\w:\- ]*", o[0]) and len(o) > 1 for o in split(text)[0])
