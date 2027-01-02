"""Find out what a file format would make of a model: build it in memory, ask OpenStudio, name the objects (no bpy).

The model is built like for an export. What the builder had to repair, the errors and warnings of OpenStudio's
translators and a few own checks become findings of `rooms.model_check`, each with the objects it is about. Problems
the checks of the rooms have found already are not listed again.
"""

from __future__ import annotations

import re
import tempfile
from collections import defaultdict
from pathlib import Path

import numpy as np

from ..hvac.topology import ISSUES
from ..rooms.model_check import Finding
from .gbxml_facing import _outwards
from .gbxml_same_room import _Faces, _normal
from .model_writer import LEFT_OUT, write_gbxml, write_idf, write_sdd
from .osm_builder import build_model
from .room_volume import closed_volume

TINY_AREA = 0.1  # m2
MANY_CORNERS = 25

# units of `Finding.size`, in the order of the list
KINDS = {
    "BUILD_FAILED": "",
    "NOT_CLOSED": "",
    "FLIPPED": "m²",
    "CORNERS": "m²",
    "NO_ZONE": "",
    "NO_STOREY": "",
    "NO_CONSTRUCTION": "m²",
    "NO_LAYERS": "m²",
    "INVALID": "",
    "EXPORT_REPAIR": "",
    "HVAC": "",
    "TRANSLATOR": "",
    "DUPLICATE": "m²",
    "TINY": "m²",
    "NO_WEATHER": "",
    "NO_DESIGN_DAYS": "",
    "NOT_IN_FORMAT": "",
    "MANY_CORNERS": "",
}

# what leaves a room open
OPEN = {"NO_LEVEL", "ROOF_MISSING", "FLOOR_MISSING", "WALL_MISSING", "FLOOR_GAPS", "WALL_OFFSET", "DOUBLED"}
# part of a builder message -> kinds of findings that already tell about the same object
_SAME = {
    "upside-down": {"WRONG_SIDE"},
    "inside-out": {"WRONG_SIDE"},
    "base surface": {"OPENING_WALL"},
    "parent surface": {"OPENING_WALL"},
    "adjacent": {"PARTNER", "OPENING_PARTNER"},
}
_SKIPPED = (  # messages about something that has its own finding, or that nobody can repair
    "no default construction set provides one",  # NO_CONSTRUCTION
    "No construction for either surface",  # NO_CONSTRUCTION
    "volume was taken from the gbXML file",  # NOT_CLOSED
    "is not associated with a ThermalZone",  # NO_ZONE
    "not assigned to a building story",  # NO_STOREY
    "does not control any SubSurfaces",  # unused shading controls of a template
)
_QUOTED = re.compile(r"'(.+?)'(?=[\s,.:;)]|$)")
_GEOMETRY = ("OS:Surface", "OS:SubSurface", "OS:ShadingSurface", "OS:InteriorPartitionSurface")


def tiny(surfaces) -> list:
    """The surfaces, windows or doors with next to no area."""
    return [s for s in surfaces if s.grossArea() < TINY_AREA]


def many_corners(surfaces) -> list:
    """The surfaces with a very detailed outline."""
    return [s for s in surfaces if len(s.vertices()) > MANY_CORNERS]


def doubled(model) -> list[tuple]:
    """Pairs of surfaces with the same corners in one surface group, windows and doors before their surfaces."""
    pairs = []
    for group in model.getPlanarSurfaceGroups():
        planar = [c.to_PlanarSurface().get() for c in group.children() if c.to_PlanarSurface().is_initialized()]
        subs = [s for p in planar if p.to_Surface().is_initialized() for s in p.to_Surface().get().subSurfaces()]
        everything = subs + planar
        if len(everything) < 2:
            continue
        middles = np.asarray([np.mean([(v.x(), v.y(), v.z()) for v in p.vertices()], axis=0) for p in everything])
        for i, first in enumerate(everything):
            near = np.nonzero(np.abs(middles[i + 1 :] - middles[i]).max(axis=1) < 0.05)[0] + i + 1
            for j in near.tolist():
                if first.equalVertices(everything[j]) or first.reverseEqualVertices(everything[j]):
                    pairs.append((first, everything[j]))
                    break
    return pairs


class _Names:
    """Finds the Blender objects and the room behind the names in a built model."""

    def __init__(self, scene, model, report):
        self.objects, self.rooms = {}, {}
        for f in scene.faces:
            node = f.node_name or f.name
            self.objects[f.name] = self.objects[node] = node
            if not str(f.extras.get("surfaceType")).endswith("Shading"):
                self.rooms[node] = f.extras.get("spaceName") or ""
        self.spaces = {sp.nameString() for sp in model.getSpaces()}
        for getter in ("getSurfaces", "getSubSurfaces", "getShadingSurfaces", "getInteriorPartitionSurfaces"):
            for o in getattr(model, getter)():
                if node := report.sources.get(str(o.handle())):
                    self.objects[o.nameString()] = node
                    space = o.space()
                    self.rooms[node] = space.get().nameString() if space.is_initialized() else ""

    def of(self, items) -> list[str]:
        """Blender objects of model surfaces."""
        return sorted({self.objects.get(s.nameString(), s.nameString()) for s in items})  # OpenStudio's order is random

    def located(self, text: str) -> tuple[list[str], str]:
        """``(objects, room)`` a message is about; the first name in it counts for the room."""
        parts = text.split(": ")
        names = [": ".join(parts[:i]) for i in range(1, len(parts))]
        names += _QUOTED.findall(text)
        names += parts[-1].split(". ")[0].split(", ")
        objects = list(dict.fromkeys(self.objects[n] for n in names if n in self.objects))
        room = self.rooms.get(objects[0], "") if objects else next((n for n in names if n in self.spaces), "")
        return objects, room


class _Check:
    """The checks of one format; `found` are the findings of the rooms, `new` those added here."""

    def __init__(self, scene, model, report, fmt: str, found):
        self.model, self.report, self.fmt = model, report, fmt
        self.names = _Names(scene, model, report)
        self.known, self.new = list(found), []

    def add(self, kind: str, space: str, items, severity: str = "WARNING", size: float = 0.0, **more):
        """Add a finding about surfaces of the model."""
        self.new.append(Finding(kind, space, size, self.names.of(items), severity=severity, **more))

    def told(self, kinds, objects) -> list:
        """Findings of these kinds that name all of the objects."""
        return [f for f in self.known + self.new if f.kind in kinds and objects and set(objects) <= set(f.objects)]

    def messages(self, kind: str, texts, severity: str):
        """Messages of the builder or of OpenStudio, those with the same wording and room as one finding."""
        groups = defaultdict(list)
        for text in dict.fromkeys(str(t).strip() for t in texts):
            if any(s in text for s in _SKIPPED) or LEFT_OUT.match(text):
                continue
            objects, room = self.names.located(text)
            same = next((kinds for part, kinds in _SAME.items() if part in text), ())
            if told := self.told(same, objects[:1]):
                told[0].message = told[0].message or text
                continue
            wording = text
            for name in sorted({*objects, *(n for n in _QUOTED.findall(text))}, key=len, reverse=True):
                wording = wording.replace(name, "")
            groups[wording, room].append((text, objects))
        for (_, room), entries in groups.items():
            text = min(entries)[0] + (f" (+{len(entries) - 1})" if len(entries) > 1 else "")
            objects = sorted({o for _, own in entries for o in own})
            lost = kind == "EXPORT_REPAIR" and "skipped" in text
            self.new.append(Finding(kind, room, 0.0, objects, severity="ERROR" if lost else severity, message=text))

    def valid(self, workspace):
        """OpenStudio's own check of the object fields. Stricter levels complain about faultless HVAC systems."""
        import openstudio

        report = workspace.validityReport(openstudio.StrictnessLevel("Draft"))
        texts = []
        while (error := report.nextError()).is_initialized():
            error = error.get()
            idd = error.objectType()
            subject = [idd.get().valueDescription()] if idd.is_initialized() else []
            if name := error.objectName():
                subject.append(f"'{name}'")
            if error.scope().valueName() == "Field":  # else OpenStudio raises
                subject.append(f"field {error.fieldIdentifier() + 1}")
            texts.append(f"{' '.join(subject)}: {error.type().valueDescription()}")
        told = {f.message for f in self.new if f.kind == "INVALID"}
        self.messages("INVALID", [t for t in texts if t not in told], "ERROR")

    def rooms(self):
        """Rooms that are open, and surfaces that face into their room."""
        for sp in self.model.getSpaces():
            surfaces = list(sp.surfaces())
            if not surfaces:
                continue
            name = sp.nameString()
            polygons = [[(v.x(), v.y(), v.z()) for v in s.vertices()] for s in surfaces]
            wrong = []
            # OpenStudio compares the surfaces with each other: if most face the wrong way it names the others
            if len(surfaces) > 3 and sp.findSurfacesWithIncorrectOrientation():
                solid = _Faces(polygons)
                wrong = [
                    i
                    for i, p in enumerate(polygons)
                    if _outwards(solid, np.asarray(p, dtype=float), _normal(np.asarray(p, dtype=float))[0]) < 0
                ]
            if wrong:
                turned = [surfaces[i] for i in wrong]
                self.add("FLIPPED", name, turned, size=sum(s.grossArea() for s in turned))
                polygons = [p[::-1] if i in set(wrong) else p for i, p in enumerate(polygons)]
            if any(f.kind in OPEN and f.space == name for f in self.known):
                continue
            # neither test is sure alone: corners on the edge of a neighbouring surface, tiny differences
            if closed_volume(polygons) is None and not sp.isEnclosedVolume():
                self.add("NOT_CLOSED", name, surfaces)

    def surfaces(self):
        """Surfaces that are tiny, doubled or very detailed."""
        both = [*self.model.getSurfaces(), *self.model.getSubSurfaces()]
        for kind, items, severity in (("TINY", tiny(both), "WARNING"), ("MANY_CORNERS", many_corners(both), "INFO")):
            for space, own in self.by_room(items).items():
                self.add(kind, space, own, severity, sum(s.grossArea() for s in own) if kind == "TINY" else 0.0)
        groups = defaultdict(list)
        for pair in doubled(self.model):
            if not self.told({"DOUBLED"}, self.names.of(pair)):
                groups[self.room(pair[0])].append(pair)
        for space, pairs in groups.items():
            self.add("DUPLICATE", space, [s for p in pairs for s in p], size=sum(p[0].grossArea() for p in pairs))

    def room(self, surface) -> str:
        """Name of the space of a surface."""
        space = surface.space()
        return space.get().nameString() if space.is_initialized() else ""

    def by_room(self, items) -> dict[str, list]:
        """Space name -> its surfaces."""
        out = defaultdict(list)
        for s in items:
            out[self.room(s)].append(s)
        return out

    def spaces_without(self, kind: str, getter: str, severity: str):
        """Rooms without a thermal zone or building storey."""
        for sp in self.model.getSpaces():
            if sp.surfaces() and not getattr(sp, getter)().is_initialized():
                self.add(kind, sp.nameString(), sp.surfaces(), severity)

    def constructions(self, severity: str):
        """Surfaces left without a construction by the user, the template and its default construction sets."""
        both = [*self.model.getSurfaces(), *self.model.getSubSurfaces()]
        for space, own in self.by_room(s for s in both if not s.construction().is_initialized()).items():
            self.add("NO_CONSTRUCTION", space, own, severity, sum(s.grossArea() for s in own))

    def layers(self):
        """Surfaces with a construction that is only a name (the placeholders of the export)."""

        def empty(s) -> bool:
            c = s.construction()
            layered = c.get().to_LayeredConstruction() if c.is_initialized() else c
            return layered.is_initialized() and not layered.get().layers()

        both = [*self.model.getSurfaces(), *self.model.getSubSurfaces()]
        for space, own in self.by_room(s for s in both if empty(s)).items():
            names = sorted({s.construction().get().nameString() for s in own})
            size = sum(s.grossArea() for s in own)
            self.add("NO_LAYERS", space, own, "ERROR", size, message=", ".join(names))

    def corners(self):
        """Matched pairs with different numbers of corners."""
        for s in self.model.getSurfaces():
            adjacent = s.adjacentSurface()
            if not adjacent.is_initialized():
                continue
            pair = sorted((s, adjacent.get()), key=lambda x: x.nameString())
            if pair[0].handle() != s.handle() or len(pair[0].vertices()) == len(pair[1].vertices()):
                continue
            if not self.told({"PARTNER"}, self.names.of(pair)):
                self.add("CORNERS", self.room(s), pair, "ERROR", s.grossArea(), other=self.room(pair[1]))

    def weather(self):
        """What a simulation needs besides the building."""
        if not self.model.getWeatherFile().url().is_initialized():
            self.add("NO_WEATHER", "", [])
        if not self.model.getDesignDays():
            self.add("NO_DESIGN_DAYS", "", [], "ERROR" if self.report.hvac else "INFO")  # systems are sized with them

    def not_in_sdd(self, texts):
        """Surfaces OpenStudio leaves out of an SDD file; it says so of nearly every other object of a model too."""
        groups = defaultdict(list)
        for text in texts:
            match = LEFT_OUT.match(text)
            if not match or match[1] not in _GEOMETRY or match[2] not in self.names.objects:
                continue
            node = self.names.objects[match[2]]
            room = self.names.rooms.get(node, "")
            if not any(f.kind == "NO_STOREY" and f.space == room for f in self.new):
                partition = match[1] == "OS:InteriorPartitionSurface"  # SDD has none: nothing to repair
                groups[room, "INFO" if partition else "WARNING"].append(node)
        for (room, severity), nodes in groups.items():
            self.new.append(Finding("NOT_IN_FORMAT", room, 0.0, sorted(set(nodes)), severity=severity))

    def translate(self):
        """Write the file to a temporary folder and list what the translator says."""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / ("check.idf" if self.fmt == "idf" else "check.xml")
            if self.fmt == "idf":
                told = len(self.report.warnings)
                translator, workspace = write_idf(self.model, path, self.report)
                self.messages("EXPORT_REPAIR", self.report.warnings[told:], "WARNING")
            else:
                write = {"gbxml": write_gbxml, "sdd": write_sdd}[self.fmt]
                translator, workspace = write(self.model, path)
        errors, warnings = ([m.logMessage() for m in log] for log in (translator.errors(), translator.warnings()))
        self.messages("TRANSLATOR", errors, "ERROR")
        self.messages("TRANSLATOR", warnings, "WARNING")
        if self.fmt == "idf":
            self.valid(workspace)
        if self.fmt == "sdd":
            self.not_in_sdd(errors + warnings)

    def run(self) -> list:
        """All checks of the format."""
        self.rooms()
        if self.fmt != "gbxml":  # rooms without a zone are in a gbXML file, but not simulated
            self.spaces_without("NO_ZONE", "thermalZone", "ERROR" if self.fmt == "idf" else "WARNING")
        if self.fmt == "sdd":
            self.spaces_without("NO_STOREY", "buildingStory", "ERROR")
        else:
            self.constructions("ERROR" if self.fmt == "idf" else "WARNING")
        if self.fmt == "idf":
            self.layers()
            self.corners()
            self.weather()
        self.surfaces()
        hvac = set(self.report.hvac_warnings)
        self.messages("EXPORT_REPAIR", [w for w in self.report.warnings if w not in hvac], "WARNING")
        told = ISSUES["NO_DESIGN_DAYS"][1] if self.fmt == "idf" else ""  # `weather` tells it already
        self.messages("HVAC", [w for w in self.report.hvac_warnings if w != told], "WARNING")
        self.valid(self.model)
        if self.fmt != "osm":
            self.translate()
        return self.new


def check_format(scene, opts, fmt: str, found=()) -> list:
    """Problems a model would have in a file format. Never raises: a failed build is a finding too.

    Args:
        scene: `GltfScene` of the model.
        opts: `BuildOptions` as for the export.
        fmt: "osm" | "idf" | "gbxml" | "sdd".
        found: Findings of `model_check.check`: not repeated, but given the message about the same object.
    """
    checks = None
    try:
        model, report = build_model(scene, opts)
        checks = _Check(scene, model, report, fmt, found)
        return checks.run()
    except Exception as e:
        failed = Finding("BUILD_FAILED", "", severity="ERROR", message=str(e) or type(e).__name__)
        return [failed, *(checks.new if checks else [])]
