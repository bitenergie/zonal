"""Keep what Zonal cannot represent of an imported model: whole objects and single fields.

The file is stored as text in the scene. After the import the untouched scene is built once (`pending`), and what that
build misses is noted. Later builds put it back, a field only if it still has the value of that first build: whatever
was changed in Zonal wins.

    seed   what depends on no room and no system (constructions, schedules, settings, ...) is there from the start
    early  loads and fields of rooms, zones and surfaces, before the zones are completed
    late   the rest, once the HVAC systems are built
"""

from __future__ import annotations

import base64
import json
import re
import tempfile
import uuid
import zlib
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from ..hvac import catalog as C
from ..hvac import factory

HANDLE = re.compile(r"\{[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\}")
# Made anew from the scene: never put back as objects. The value has the fields Zonal knows, None = all of them
GEOMETRY = {
    "OS_Space": {
        "Space Type Name",
        "Default Construction Set Name",
        "Direction of Relative North",
        "X Origin",
        "Y Origin",
        "Z Origin",
        "Building Story Name",
        "Thermal Zone Name",
        "Building Unit Name",
    },
    "OS_Surface": {
        "Surface Type",
        "Construction Name",
        "Space Name",
        "Outside Boundary Condition",
        "Sun Exposure",
        "Wind Exposure",
        "Number of Vertices",
    },
    "OS_SubSurface": {
        "Sub Surface Type",
        "Construction Name",
        "Surface Name",
        "Outside Boundary Condition Object",
        "Shading Control Name",
        "Number of Vertices",
    },
    "OS_ShadingSurface": {
        "Construction Name",
        "Shading Surface Group Name",
        "Transmittance Schedule Name",
        "Number of Vertices",
    },
    "OS_InteriorPartitionSurface": {"Construction Name", "Interior Partition Surface Group Name", "Number of Vertices"},
    "OS_ThermalZone": {
        "Primary Daylighting Control Name",
        "Fraction of Zone Controlled by Primary Daylighting Control",
        "Secondary Daylighting Control Name",
        "Fraction of Zone Controlled by Secondary Daylighting Control",
        "Illuminance Map Name",
    },
    "OS_ShadingSurfaceGroup": None,
    "OS_InteriorPartitionSurfaceGroup": None,
    "OS_ShadingControl": None,
    "OS_Daylighting_Control": None,
    "OS_IlluminanceMap": None,
    "OS_Glare_Sensor": None,
}
OTHER_SIDE = "Outside Boundary Condition Object"  # the scene knows surfaces, but no foundations or coefficients
ROOMS = {"OS_BuildingStory", "OS_BuildingUnit"}  # part of the scene, but one nobody uses is put back
PLUMBING = {
    "OS_Node",
    "OS_Connection",
    "OS_PortList",
    "OS_Connector_Splitter",
    "OS_Connector_Mixer",
    "OS_AirLoopHVAC_ZoneSplitter",
    "OS_AirLoopHVAC_ZoneMixer",
    "OS_ZoneHVAC_EquipmentList",
    "OS_AvailabilityManagerAssignmentList",
}
LISTS = "OS_ModelObjectList"
GROUND_HEAT_EXCHANGER = "OS_GroundHeatExchanger_Vertical"
BORES = ("Number of Bore Holes", "Bore Hole Length", "Bore Hole Radius", "Bore Hole Top Depth")  # g-functions fit these
KEYS = {  # type -> field with the name of what it reports
    "OS_Output_Variable": "Key Value",
    "OS_EnergyManagementSystem_Sensor": "Output Variable or Output Meter Index Key Name",
}
# Parts of another object: they come with it and are never compared by name, which OpenStudio numbers
INHERITED = {"Construction Name", "Space Type Name", "Default Construction Set Name"}  # Zonal enters what is inherited
PARTS = {
    LISTS,
    "OS_Schedule_Day",
    "OS_Schedule_Rule",
    "OS_ScheduleTypeLimits",
    "OS_DefaultSurfaceConstructions",
    "OS_DefaultSubSurfaceConstructions",
    "OS_StandardsInformation_Construction",
    "OS_StandardsInformation_Material",
    "OS_AdditionalProperties",
}
FOLLOWING = {
    t for t in PARTS if t.startswith(("OS_Schedule_Rule", "OS_Standards", "OS_Additional"))
}  # name their owner
# What a template replaces by name
LIBRARY = re.compile(
    r"OS_(SpaceType|DefaultConstructionSet|DefaultScheduleSet|Construction|Material|WindowMaterial|Schedule(?!TypeL))"
)
SETTINGS = re.compile(
    r"OS_(YearDescription|ClimateZones|WeatherFile|LifeCycleCost_Parameters|RunPeriod|SizingPeriod|Timestep)"
)
ZONE = "OS_ThermalZone"


def packed(text: str) -> str:
    """Text for a string property of the scene."""
    return base64.b85encode(zlib.compress(text.encode("utf-8"), 6)).decode("ascii")


def unpacked(data: str) -> str:
    """The opposite of `packed`."""
    return zlib.decompress(base64.b85decode(data)).decode("utf-8")


@dataclass
class KeptFile:
    """An imported model and what Zonal misses of it.

    Attributes:
        name: Name of the file, for messages.
        text: The whole model as .osm text.
        settings: Use its simulation settings, site and design days instead of those of a template.
        origins: Handle of an HVAC object -> (node, zone or None) that stands for it.
        unknown: Handles of the HVAC components without a node.
        schedules: Names of the schedules the nodes refer to, None if the systems were not read.
        names: Object type -> name in the file -> name in the scene, where Blender changed it.
        pending: Nothing is noted yet: the next build does it.
        objects: Handles of the objects to put back.
        fields: (handle, name of the field or "" for the list at the end, value the scene gives it).
        places: Handle of an unknown HVAC component -> where it belongs.
        idf: What OpenStudio lost of an .idf (`kept_idf.Loss`), packed.
    """

    name: str
    text: str
    settings: bool = True
    origins: dict[str, tuple] = field(default_factory=dict)
    unknown: list[str] = field(default_factory=list)
    schedules: list[str] | None = None
    names: dict[str, dict[str, str]] = field(default_factory=dict)
    pending: bool = True
    objects: list[str] = field(default_factory=list)
    fields: list[tuple] = field(default_factory=list)
    places: dict[str, list] = field(default_factory=dict)
    idf: str = ""

    def notes(self) -> str:
        """Everything but the text, as JSON."""
        return json.dumps({k: v for k, v in vars(self).items() if k not in ("name", "text")})

    @classmethod
    def load(cls, name: str, text: str, notes: str) -> KeptFile:
        """The opposite of `notes`."""
        return cls(name, text, **json.loads(notes))


@dataclass(slots=True)
class _Object:
    """An object of the file as plain text."""

    handle: str
    type: str
    name: str
    text: str
    fields: list[str]
    labels: list[str]  # names of the fields before the list at the end
    defaults: list[str]
    size: int  # of a group of that list, 0 = there is none

    @property
    def groups(self) -> list[str]:
        """The values of the list at the end."""
        return self.fields[len(self.labels) :]


_labels: dict[str, tuple] = {}  # type -> names and defaults of its fields


def _described(idd, count: int) -> tuple[list[str], list[str]]:
    key = idd.name()
    if len(_labels.get(key, ((),))[0]) < count:
        fields = [idd.getField(i).get() for i in range(count)]
        defaults = [f.properties().stringDefault for f in fields]
        _labels[key] = [f.name() for f in fields], [d.get() if d.is_initialized() else "" for d in defaults]
    names, defaults = _labels[key]
    return names[:count], defaults[:count]


def _object(o) -> _Object:
    """Read an `IdfObject`."""
    idd = o.iddObject()
    fields = [(v.get() if (v := o.getString(i)).is_initialized() else "") for i in range(o.numFields())]
    labels, defaults = _described(idd, min(o.numNonextensibleFields(), len(fields)))
    named = idd.hasNameField() and o.name().is_initialized()
    size = idd.properties().numExtensible
    kind = idd.type().valueName()
    return _Object(fields[0], kind, o.name().get() if named else "", str(o), fields, labels, defaults, size)


_files: dict[int, dict[str, _Object]] = {}  # hash of the text -> its objects; plain data, as SWIG objects crash at exit


def _read(openstudio, text: str) -> dict[str, _Object]:
    """The objects of a file by handle, upgraded if an older OpenStudio wrote it."""
    key = hash(text)
    if key not in _files:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "kept.osm"
            path.write_text(text, encoding="utf-8")
            file = openstudio.IdfFile.load(openstudio.path(str(path)), openstudio.IddFileType("OpenStudio"))
            now = openstudio.VersionString(openstudio.openStudioVersion())
            if not file.is_initialized() or file.get().version() != now:  # the translator is ten times slower
                loaded = openstudio.osversion.VersionTranslator().loadModel(openstudio.path(str(path)))
                if not loaded.is_initialized():
                    raise RuntimeError("it cannot be read")
                file = loaded.get().toIdfFile()
            else:
                file = file.get()
        while len(_files) > 3:
            _files.pop(next(iter(_files)))
        _files[key] = {x.handle: x for x in map(_object, file.objects())}
    return _files[key]


def _same(a: str, b: str) -> bool:
    """Whether two field values say the same: Blender keeps seven digits."""
    if a.casefold() == b.casefold():
        return True
    try:
        x, y = float(a), float(b)
    except ValueError:
        return False
    return abs(x - y) <= 2e-6 * max(abs(x), abs(y))


class Keeper:
    """Puts what is kept of one file into the model of a builder, or notes it (`KeptFile.pending`).

    Args:
        openstudio: The openstudio module.
        kept: The file.
        warn: Called with the text of every problem.
        taken: Handles of what was put back, shared by the files of a scene: a load of one is not that of another.
    """

    def __init__(self, openstudio, kept: KeptFile, warn, taken: set[str]):
        self.os, self.kept, self.warn, self.taken = openstudio, kept, warn, taken
        self.objects = _read(openstudio, kept.text)
        self.links = {h: HANDLE.findall(" ".join(o.fields[1:])) for h, o in self.objects.items()}
        self.users = defaultdict(list)
        for h, targets in self.links.items():
            for t in targets:
                self.users[t].append(h)
        self.handles: dict[str, str] = {}  # object of the file -> the one put into the model
        self.made: dict[tuple, object] = {}  # (node, zone) -> object of the systems
        self.owned = {getattr(openstudio.model, n).iddObjectType().valueName() for n, t in C.types().items()}
        self.hvac = set(kept.origins) | set(kept.unknown)
        self.model = None
        self.lost: Counter = Counter()

    # --- what is what

    def of(self, handle: str) -> _Object | None:
        """An object of the file."""
        return self.objects.get(handle)

    def is_hvac(self, o: _Object) -> bool:
        """Whether an object is a component, a connection or a part of a system."""
        if o.type.endswith("_Definition") and not self.users[o.handle]:
            return False
        return o.handle in self.hvac or o.type in PLUMBING or o.type in self.owned or o.type.startswith(_HVAC)

    def reaches(self) -> tuple[set[str], set[str]]:
        """The objects that refer to rooms or systems, directly or through others; and those that refer to systems."""

        def closure(start):
            found, todo = set(start), list(start)
            while todo:
                for h in self.users[todo.pop()]:
                    if h not in found and self.of(h) and not LIBRARY.match(self.of(h).type):
                        found.add(h)
                        todo.append(h)
            return found

        systems = closure([h for h, o in self.objects.items() if self.is_hvac(o)])
        rooms = [h for h, o in self.objects.items() if o.type in GEOMETRY or o.type in ROOMS]
        return closure(rooms) | systems, systems

    def with_parts(self, handles) -> list[str]:
        """The objects with those that belong to them, `PARTS` and curves, in the order of the file."""
        found, todo = set(handles), list(handles)
        while todo:
            h = todo.pop()
            for x in (*self.links[h], *self.users[h]):
                o = self.of(x)
                if o is None or x in found or self.is_hvac(o):
                    continue
                part = o.type in PARTS or o.type.startswith(("OS_Curve", "OS_Table"))
                if part if x in self.links[h] else o.type in FOLLOWING:
                    found.add(x)
                    todo.append(x)
        return [h for h in self.objects if h in found]

    # --- finding objects of the model

    def find(self, handle: str):
        """The object of the model an object of the file stands for, None if there is none (any more)."""
        if handle in self.handles:
            return self.model_object(self.handles[handle])
        o = self.of(handle)
        if o is None:
            return None
        if handle in self.kept.origins:
            return self.made.get(tuple(self.kept.origins[handle]))
        if o.type == "OS_Node":
            return self.find_node(handle)
        if self.is_hvac(o) or not o.name:
            return self.owned_by(o)
        name = self.kept.names.get(o.type, {}).get(o.name, o.name)
        found = self.model.getObjectByTypeAndName(self.os.IddObjectType(o.type), name)
        if not found.is_initialized() or (str(found.get().handle()) in self.taken and not LIBRARY.match(o.type)):
            return None
        return found.get()

    def find_node(self, handle: str):
        """A node between components, found by the component before or behind it or by its loop."""
        place = self.place_on(handle)
        if place:
            return self.node_at(*place[0][1:])
        for h in self.users[handle]:
            o = self.of(h)
            host = self.find(h) if o.type in ("OS_PlantLoop", "OS_AirLoopHVAC") else None
            if host is not None:
                found = host.getTarget(o.fields.index(handle))
                return found.get() if found.is_initialized() else None
        return None

    def node_at(self, handle: str, label: str):
        """The node at a port of a component."""
        host = self.find(handle)
        if host is None or not hasattr(host, "connectedObject"):
            return None
        ports = [i for i in range(host.numNonextensibleFields()) if host.iddObject().getField(i).get().name() == label]
        node = host.connectedObject(ports[0]) if ports else None
        return node.get() if node is not None and node.is_initialized() else None

    def owned_by(self, o: _Object):
        """An object that belongs to another one, like a sizing object or a controller."""
        kind = o.type.removeprefix("OS_").replace("_", "")
        for h in (*self.links[o.handle], *self.users[o.handle]):
            if (of := self.of(h)) is None or of.type in PLUMBING:
                continue
            if h in self.kept.origins and kind in C.types() and C.types()[kind].owners:
                host = self.made.get(tuple(self.kept.origins[h]))
                found = factory.owned(host, kind) if host is not None else None
                if found is not None:
                    return found
            elif of.type in GEOMETRY and h in self.links[o.handle]:
                host = self.find(h)
                found = host.getSources(self.os.IddObjectType(o.type)) if host is not None else ()
                if len(found) == 1:
                    return found[0]
        return None

    def model_object(self, handle: str):
        """An object of the model by its handle."""
        found = self.model.getObject(self.os.toUUID(handle))
        return found.get() if found.is_initialized() else None

    # --- putting objects back

    def add(self, handles) -> None:
        """Put objects into the model. Those whose room or component is gone are left out and counted in `lost`."""
        for h in handles:
            if self.of(h).type == "OS_ScheduleTypeLimits" and h not in self.handles:
                found = self.model.getScheduleTypeLimitsByName(self.of(h).name)
                if found.is_initialized() and all(
                    _same(self.value(found.get(), i), v) for i, v in enumerate(self.of(h).fields) if i
                ):
                    self.handles[h] = str(found.get().handle())
        chosen = [h for h in dict.fromkeys(handles) if h not in self.handles]
        texts, inside = {}, set(chosen)
        while True:  # an object left out can take others with it
            targets = {}
            for t in {x for h in inside for x in self.links[h]} - inside:
                found = self.find(t)
                targets[t] = str(found.handle()) if found is not None else ""
            out = {h for h in inside if not self.fits(h, targets)}
            if not out:
                break
            inside -= out
            self.lost.update(self.of(h).type for h in out if self.of(h).type not in PARTS)
        for h in inside:
            free = not self.model.getObject(self.os.toUUID(h)).is_initialized()
            targets[h] = h if free else f"{{{uuid.uuid4()}}}"
        for h in chosen:
            if h in inside:
                texts[h] = HANDLE.sub(lambda m: targets.get(m.group(), m.group()), self.of(h).text)
        objects, taken = [], set()
        for h, text in texts.items():
            new, o = self.os.IdfObject.load(text).get(), self.of(h)
            if o.name:
                name, n = o.name, 1
                while (o.type, name) in taken or self.exists(o.type, name):
                    n += 1
                    name = f"{o.name} {n}"
                taken.add((o.type, name))
                if name != o.name:
                    new.setName(name)
            objects.append(new)
            self.handles[h] = targets[h]
        added = self.model.addObjects(self.os.IdfObjectVector(objects)) if objects else ()
        if len(added) < len(objects):
            self.warn(f"{self.kept.name}: OpenStudio did not take back {len(objects)} objects")
            for h in texts:
                del self.handles[h]
        for h in texts:  # its name is that of the meter, there can be one per frequency
            if self.of(h).type == "OS_Output_Meter" and h in self.handles:
                self.model.getOutputMeter(self.os.toUUID(self.handles[h])).get().setName(self.of(h).name)
        self.taken |= {self.handles[h] for h in texts if h in self.handles}

    def exists(self, kind: str, name: str) -> bool:
        """Whether the model has an object of this type and name."""
        return self.model.getObjectByTypeAndName(self.os.IddObjectType(kind), name).is_initialized()

    def fits(self, handle: str, targets: dict[str, str]) -> bool:
        """Whether an object still makes sense without the objects that have no handle in `targets`."""
        for t in self.links[handle]:
            if targets.get(t, t) == "" and self.of(t) is not None and self.of(t).type not in PLUMBING - {"OS_Node"}:
                return handle in self.kept.unknown  # a component is connected again, and works without a schedule
        return True

    def seed(self, model) -> None:
        """Put in what refers to no room and no system; names a template has already are those of the template."""
        self.model = model
        dependent, _ = self.reaches()
        roots, replaced = [], []
        for h, o in self.objects.items():
            users = [u for u in self.users[h] if self.of(u)]
            if h in dependent or o.type == "OS_Version" or self.is_hvac(o):
                continue
            if o.type in PARTS and (users or o.type in FOLLOWING or o.type == LISTS):
                continue
            if users and all(self.is_hvac(self.of(u)) for u in users) and not self.is_wanted(o, users):
                continue  # curves and the like: the systems have their own
            if o.type == "OS_Rendering_Color" and any(self.of(u).type in GEOMETRY for u in users):
                continue  # the scene has one, or it comes with the zone
            kind = self.os.IddObjectType(o.type)
            if self.is_setting(o):
                if not self.make_way(o):
                    continue
            elif LIBRARY.match(o.type) and self.exists(o.type, o.name):
                other = model.getObjectByTypeAndName(kind, o.name).get()
                self.handles[h] = str(other.handle())
                if not self.alike(o, other):
                    replaced.append(o.name)
                continue
            roots.append(h)
        self.add([h for h in self.with_parts(roots) if h not in dependent])
        if replaced and self.kept.pending:
            names = ", ".join(sorted(replaced)[:5]) + (", …" if len(replaced) > 5 else "")
            self.warn(f"{self.kept.name}: the scene has others of the same name already, which are used: {names}")

    def make_way(self, o: _Object) -> bool:
        """Remove the present settings of the type of `o`; False if they stay: the first file imported has the say."""
        there = list(self.model.getObjectsByType(self.os.IddObjectType(o.type)))
        if there and (not self.kept.settings or any(str(x.handle()) in self.taken for x in there)):
            return False
        for old in there:
            old.remove()
        return True

    def add_rest(self, handles: list[str]) -> None:
        """`add`, where settings (some name zones, like the groups for shadows) replace the present ones."""
        self.add(
            [h for h in handles if h in self.handles or not self.is_setting(self.of(h)) or self.make_way(self.of(h))]
        )

    def alike(self, o: _Object, other) -> bool:
        """Whether an object of the model says the same as one of the file; colours do not count."""
        for i, value in enumerate(o.fields[1:], 1):
            if (to := self.of(value)) is not None:
                if to.type == "OS_Rendering_Color" or not to.name or to.type in PARTS:
                    continue
                value = f"{to.type}|{to.name}"
            if not _same(self.value(other, i), value):
                return False
        return other.numFields() == len(o.fields)

    def is_wanted(self, o: _Object, users: list[str]) -> bool:
        """Whether a library object only systems use has to be there; a constant schedule can be a value of its node."""
        if "Schedule" not in o.type or self.kept.schedules is None:
            return bool(LIBRARY.match(o.type))
        return o.name in self.kept.schedules or any(u in self.kept.unknown for u in users)

    def is_setting(self, o: _Object) -> bool:
        """Whether an object is a setting of the whole simulation."""
        if o.type not in _unique:
            idd = self.os.IdfObject(self.os.IddObjectType(o.type)).iddObject()
            _unique[o.type] = idd.properties().unique or bool(SETTINGS.match(o.type))
        return _unique[o.type]

    # --- steps of the build

    def early(self, model) -> None:
        """Rooms, zones and surfaces: what belongs to them, then their fields."""
        self.model = model
        dependent, systems = self.reaches()
        if self.kept.pending:
            self.note([h for h in dependent - systems])
        self.add_rest([h for h in self.kept.objects if h not in systems])
        self.set_fields(systems, False)

    def late(self, model, made: dict[tuple, object]) -> None:
        """Systems: components without a node, then what refers to systems, then their fields."""
        self.model, self.made = model, made
        _, systems = self.reaches()
        if self.kept.pending:
            self.note([h for h in systems])
            self.kept.places = {h: p for h in self.kept.unknown if (p := self.place_of(h))}
        for h, places in self.kept.places.items():
            self.put_component(h, places)
        self.add_rest([h for h in self.kept.objects if h in systems])
        self.set_fields(systems, True)
        self.rename_keys()
        if self.kept.pending:
            self.kept.objects = [h for h in self.kept.objects if h in self.handles]
            self.kept.places = {h: p for h, p in self.kept.places.items() if h in self.handles}
            self.kept.pending = False
        if self.lost and self.active():
            gone = ", ".join(f"{n} {t.removeprefix('OS_').replace('_', ':')}" for t, n in sorted(self.lost.items()))
            self.warn(f"{self.kept.name}: left out, as what they belong to is gone: {gone}")

    def rename_keys(self) -> None:
        """Let output variables and sensors follow components and nodes, which they name as plain text."""
        named = {o.name.casefold(): h for h, o in self.objects.items() if o.name and self.is_hvac(o)}
        asked = {
            (v.variableName(), v.keyValue().casefold(), v.reportingFrequency()): str(v.handle())
            for v in self.model.getOutputVariables()
        }
        for h, o in self.objects.items():
            if h not in self.handles or o.type not in KEYS or KEYS[o.type] not in o.labels:
                continue
            index = o.labels.index(KEYS[o.type])
            target = self.find(named.get(o.fields[index].casefold(), ""))
            if target is None or _same(target.nameString(), o.fields[index]):
                continue
            mine = self.model_object(self.handles[h])
            variable = mine.to_OutputVariable()
            if variable.is_initialized():
                v = variable.get()
                if (v.variableName(), target.nameString().casefold(), v.reportingFrequency()) in asked:
                    mine.remove()  # EnergyPlus reports what is asked for twice
                    del self.handles[h]
                    continue
            mine.setString(index, target.nameString())

    def warn_bores(self, _model, tables: set[str]) -> None:
        """Tell if a bore field was changed but has the g-functions of the file; `tables`: nodes with their own."""
        for h, (uid, _zone) in self.kept.origins.items():
            o = self.of(h)
            if o is None or o.type != GROUND_HEAT_EXCHANGER or uid in tables or not o.groups:
                continue
            target = self.find(h)
            if target is None:
                continue
            changed = [x for x in BORES if not _same(self.value(target, (i := o.labels.index(x))), o.fields[i])]
            if changed:
                names = ", ".join(changed)
                self.warn(
                    f"{target.nameString()}: {names} changed, but the g-functions are still those of {self.kept.name}"
                )

    def active(self) -> bool:
        """Whether the systems of the file are those that are built; other trees are variants."""
        return not self.kept.origins or any(tuple(x) in self.made for x in self.kept.origins.values())

    def set_fields(self, systems: set[str], late: bool) -> None:
        """Give the fields their value of the file where the scene did not change them."""
        for handle, label, base in self.kept.fields:
            if (handle in systems) != late or (o := self.of(handle)) is None:
                continue
            target = self.find(handle)
            if target is None:
                continue
            if not label:
                self.set_list(target, o, base)
                continue
            if label == "Use Ideal Air Loads" and any(z == target.nameString() for _u, z in self.made):
                continue
            index, value = o.labels.index(label), o.fields[o.labels.index(label)]
            if label == OTHER_SIDE and not _same(self.value(target, index - 1), o.fields[index - 1]):
                continue  # no foundation any more
            if not _same(self.value(target, index), base):
                continue
            if HANDLE.fullmatch(value):
                other = self.find(value)
                if other is None:
                    self.add(self.with_parts([value]))
                    other = self.find(value)
                done = other is not None and target.setPointer(index, other.handle())
            else:
                done = target.setString(index, value)
            if not done:
                self.warn(f"{self.kept.name}: could not set {label} of {o.name or o.type}")

    def set_list(self, target, o: _Object, base: list) -> None:
        """The same for the list at the end of an object."""
        now = [self.value(target, i) for i in range(target.numNonextensibleFields(), target.numFields())]
        if len(now) != len(base) or not all(map(_same, now, base)):
            return
        target.clearExtensibleGroups()
        for i in range(0, len(o.groups), o.size):
            group = target.pushExtensibleGroup()
            for k, value in enumerate(o.groups[i : i + o.size]):
                group.setString(k, value)

    @staticmethod
    def value(target, index: int) -> str:
        """Value of a field of the model; type and name of the object it refers to."""
        if index >= target.numFields():
            return ""
        other = target.getTarget(index)
        if other.is_initialized():
            other = other.get()
            return f"{other.iddObject().type().valueName()}|{other.nameString()}"
        text = target.getString(index)
        return text.get() if text.is_initialized() else ""

    # --- noting what is missing

    def note(self, handles: list[str]) -> None:
        """Note the objects the model lacks and the fields that have other values in the file."""
        missing = []
        for h in handles:
            o = self.of(h)
            if o.type in PLUMBING or o.type in PARTS:
                continue
            target = self.find(h)
            if target is not None:
                self.compare(o, target)
            elif o.type not in GEOMETRY and not self.is_hvac(o):
                missing.append(h)
        ours = [h for h in self.with_parts(missing) if h not in self.handles]
        self.kept.objects += [h for h in ours if h not in self.kept.objects]
        for h in handles:  # they can belong to an object that is there
            if self.of(h).type == "OS_AdditionalProperties" and h not in self.kept.objects:
                self.kept.objects.append(h)

    def compare(self, o: _Object, target) -> None:
        """Note the fields of an object."""
        known = GEOMETRY.get(o.type, set())
        if known is None:
            return
        system = self.is_hvac(o)
        for i, (label, default, value) in enumerate(zip(o.labels, o.defaults, o.fields, strict=False)):
            if label in INHERITED and label in known and not value and (now := self.value(target, i)):
                self.kept.fields.append((o.handle, label, now))
            if i == 0 or not value or label == "Name" or label in known:
                continue
            now = self.value(target, i)
            if HANDLE.fullmatch(value):
                other = self.of(value)
                if other is None or self.is_hvac(other) or other.type in GEOMETRY or other.type == LISTS:
                    continue
                if now and not (system and other.type.startswith("OS_Table")):
                    continue  # Zonal knows the field, and made or chose the object
            elif _same(now, value) or (not now and _same(value, default)):
                continue
            self.kept.fields.append((o.handle, label, now))
        if o.size and o.type not in GEOMETRY and o.groups and not HANDLE.search(" ".join(o.groups)):
            now = [self.value(target, i) for i in range(target.numNonextensibleFields(), target.numFields())]
            if len(now) != len(o.groups) or not all(map(_same, now, o.groups)):
                self.kept.fields.append((o.handle, "", now))

    # --- components without a node

    def place_of(self, handle: str) -> list:
        """Where a component is connected: ("zone", zone) ("node", neighbour, its port),
        ("on", node) or ("branch", loop, side)."""
        o, places = self.of(handle), []
        for h in self.users[handle]:
            if self.of(h) and self.of(h).type == "OS_ZoneHVAC_EquipmentList":
                places += [("zone", z) for z in self.links[h] if self.of(z) and self.of(z).type == ZONE]
        for i, label in enumerate(o.labels):
            if "Inlet" in label and HANDLE.fullmatch(o.fields[i]):
                places += self.place_at(o.fields[i])
            elif label.startswith("Setpoint Node") and self.of(o.fields[i]):
                places.append(("on", o.fields[i]))
        return places

    def place_at(self, connection: str) -> list:
        """The place of an inlet, from its connection."""
        before, after = self.follow(connection, -1), None
        if before is None:
            return []
        # the way on starts behind the component: its outlet has the same words as the inlet
        o = self.of(self.ends(connection)[1])
        out = o.labels[o.fields.index(connection)].replace("Inlet", "Outlet")
        if out in o.labels and HANDLE.fullmatch(o.fields[o.labels.index(out)]):
            after = self.follow(o.fields[o.labels.index(out)], 1)
        for found in (before, after):
            if found and found[0] in self.kept.origins:
                return [("node", *found)]
        loop = self.loop_of(connection)
        return [("branch", *loop)] if loop else []

    def place_on(self, node: str) -> list:
        """The place of a node: the component before or behind it."""
        o = self.of(node)
        for label, step in (("Inlet Port", -1), ("Outlet Port", 1)):
            port = o.fields[o.labels.index(label)] if label in o.labels else ""
            found = self.follow(port, step) if self.of(port) else None
            if found and (found[0] in self.kept.origins or self.of(found[0]).type == ZONE):
                return [("node", *found)]
        return []

    def ends(self, connection: str) -> tuple[str, str]:
        """The objects a connection leads from and to."""
        found = HANDLE.findall(" ".join(self.of(connection).fields[1:]))
        return (found[0], found[1]) if len(found) == 2 else ("", "")

    def follow(self, connection: str, step: int) -> tuple[str, str] | None:
        """The next object that is no node, with the name of its port, against (-1) or with (1) the flow."""
        for _ in range(50):
            h = self.ends(connection)[0 if step < 0 else 1]
            o = self.of(h)
            if o is None:
                return None
            if o.type != "OS_Node":
                port = o.fields.index(connection)
                return h, o.labels[port] if port < len(o.labels) else ""
            ports = [
                x for x in o.fields if x in self.objects and self.of(x).type == "OS_Connection" and x != connection
            ]
            if not ports:
                return h, ""
            connection = ports[0]
        return None

    def loop_of(self, connection: str) -> tuple[str, str] | None:
        """The loop and its side of a branch, found by the splitter or mixer it ends at."""
        for step in (-1, 1):
            found = self.follow(connection, step)
            if found is None:
                continue
            for h in self.users[found[0]]:
                o = self.of(h)
                if o.type in ("OS_PlantLoop", "OS_AirLoopHVAC"):
                    label = o.labels[o.fields.index(found[0])]
                    return h, "demand" if "Demand" in label else "supply"
        return None

    def put_component(self, handle: str, places: list) -> None:
        """Put a component without a node back to its place."""
        if not self.active():
            return
        o = self.of(handle)
        self.add(self.with_parts([handle]))
        comp = None
        if handle in self.handles:
            comp = self.model.getHVACComponent(self.os.toUUID(self.handles[handle])).get()
        done = comp is not None and all(self.put_at(comp, p) for p in places)
        if not done:
            self.warn(f"{self.kept.name}: {o.name} could not be connected again, its neighbours in the system changed")
            if comp is not None:
                made = self.model_object(self.handles.pop(handle))
                if made is not None:  # OpenStudio removes some when it refuses the place
                    made.remove()

    def put_at(self, comp, place) -> bool:
        """Connect a component at one place."""
        kind, handle, *rest = place
        if kind == "on":
            return self.find(handle) is not None  # it came with the reference to its node
        if kind == "node":
            node = self.node_at(handle, *rest)
            node = node.to_Node() if node is not None else None
            return node is not None and node.is_initialized() and comp.addToNode(node.get())
        host = self.find(handle)
        if host is None:
            return False
        if kind == "zone":
            zone = self.model.getThermalZone(host.handle()).get()
            unit = comp.to_ZoneHVACComponent()
            return unit.is_initialized() and unit.get().addToThermalZone(zone)
        return getattr(host, f"add{rest[0].capitalize()}BranchForComponent")(comp)


_unique: dict[str, bool] = {}
# Components and their controls the catalogue may lack; anything else of a system is found by what it refers to
_HVAC = (
    "OS_AirLoopHVAC",
    "OS_PlantLoop",
    "OS_Coil",
    "OS_Fan",
    "OS_Pump",
    "OS_Boiler",
    "OS_Chiller",
    "OS_AirTerminal",
    "OS_ZoneHVAC",
    "OS_SetpointManager",
    "OS_AvailabilityManager",
    "OS_PlantEquipmentOperation",
    "OS_Controller",
    "OS_Sizing_System",
    "OS_Sizing_Plant",
    "OS_Pipe",
    "OS_Duct",
)
