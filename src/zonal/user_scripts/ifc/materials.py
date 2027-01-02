"""IFC materials as OpenStudio materials, and the layer make-up every IFC construction is built from.

Properties come from `Pset_MaterialCommon` (MassDensity), `Pset_MaterialThermal` (ThermalConductivity,
SpecificHeatCapacity) and `Pset_MaterialOptical`, in IFC2X3 also from the `Ifc*MaterialProperties` classes, converted
from the units the file declares. OpenStudio materials carry their thickness, so one `IfcMaterial` gives one material
per thickness it is used with (`MaterialFactory`). `plan` decides the thickness of every part of every construction
name of `layers.Materials`; the "Constructions" script shares it.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, replace
from functools import cached_property
from typing import Any

import numpy as np

from ...core.scripts_core import register
from . import geom
from .layers import Materials, is_glazed, u_value
from .source import IfcData, IfcScript

# defaults for values the file does not give
CONDUCTIVITY = 1.0  # W/mK
DENSITY = 1800.0  # kg/m3
SPECIFIC_HEAT = 1000.0  # J/kgK
MIN_SPECIFIC_HEAT = 100.0  # J/kgK, the lowest value OpenStudio accepts
THICKNESS = 0.1  # m: element whose thickness nothing tells
MAX_GUESS = 1.5  # m: a larger guessed element thickness is not believed
THIN = 0.001  # m: thinner layers (membranes) become massless materials
MIN_RESISTANCE = 0.001  # m2K/W, the lowest value OpenStudio accepts
SURFACE_RESISTANCE = 0.17  # m2K/W, inside + outside films (ISO 6946), to turn a U-value into a layer
WINDOW_U = 2.7  # W/m2K
WINDOW_SHGC = 0.6
WINDOW_VT = 0.7
MAX_U = 7.0  # W/m2K, upper limit of EnergyPlus' simple glazing

# unventilated air layer, horizontal heat flow (ISO 6946): thickness (m) -> resistance (m2K/W)
_AIR_D = (0.0, 0.005, 0.007, 0.01, 0.015, 0.025, 0.3)
_AIR_R = (0.0, 0.11, 0.13, 0.15, 0.17, 0.18, 0.18)

_AIR_WORDS = re.compile(r"\b(air|aire|aria|luft|luftschicht|cavity|hohlraum|intercapedine)\b", re.IGNORECASE)
_NOT_AIR = re.compile(
    r"barri|brake|pare|tight|dicht|seal|tanch|membran|entrain|concrete|b[eé]ton|brick|block|foam|duct", re.IGNORECASE
)
_DB_ID = re.compile(r"id\(\s*([^()\s]+)\s*\)")
# glass / overhead doors by name, as the "Windows and Doors" script classifies them
# property name -> IfcUnitEnum of its values (None: a ratio)
_PROPERTIES = {
    "ThermalConductivity": "THERMALCONDUCTANCEUNIT",
    "MassDensity": "MASSDENSITYUNIT",
    "SpecificHeatCapacity": "SPECIFICHEATCAPACITYUNIT",
    "ThermalIrEmissivityFront": None,
    "SolarTransmittance": None,
    "SolarReflectanceFront": None,
    "VisibleTransmittance": None,
    "VisibleReflectanceFront": None,
}
# plausible SI values; anything outside (exporters write 0 for "not set") counts as missing
_RANGES = {
    "ThermalConductivity": (1e-4, 500.0),
    "MassDensity": (0.01, 25000.0),
    "SpecificHeatCapacity": (MIN_SPECIFIC_HEAT, 10000.0),
}
_STANDARD_SETS = ("Pset_MaterialCommon", "Pset_MaterialThermal", "Pset_MaterialOptical")
_2X3_CLASSES = ("IfcGeneralMaterialProperties", "IfcThermalMaterialProperties", "IfcOpticalMaterialProperties")
# element classes whose materials never bound a space
_SKIPPED = ("IfcFurnishingElement", "IfcDistributionElement", "IfcFeatureElement")
# classes whose geometry or "Width" quantity tells a thickness (a door's Width is the width of its leaf)
_FLAT = ("IfcWall", "IfcCurtainWall", "IfcSlab", "IfcRoof", "IfcPlate", "IfcCovering")


class Notes:
    """Collects what was assumed during a run, to report one warning per kind of assumption."""

    def __init__(self):
        """Start empty."""
        self.items: dict[str, dict[str, None]] = defaultdict(dict)  # heading -> ordered set of names

    def add(self, heading: str, name: str):
        """Remember `name` under `heading`."""
        self.items[heading][name] = None

    def report(self, ctx):
        """One warning per heading, listing its names."""
        for heading, names in self.items.items():
            ctx.warning(f"{heading}: {', '.join(names)}")
        self.items.clear()


# --- units and properties -----------------------------------------------------------------
def unit_factor(data: IfcData, unit_type: str | None, unit: Any = None) -> float:
    """Factor turning a value of `unit_type` into SI units (kg, m, J, W, K).

    Args:
        data: The IFC file, for the project units.
        unit_type: IfcDerivedUnitEnum such as "MASSDENSITYUNIT"; None for ratios.
        unit: The property's own unit, which wins over the project unit.
    """
    if unit_type is None:
        return 1.0
    if unit is None:
        for assignment in data.by_type("IfcUnitAssignment"):
            unit = next((u for u in assignment.Units if getattr(u, "UnitType", None) == unit_type), None)
            if unit is not None:
                break
    if unit is None:
        return 1.0
    util = data.ifc.util.unit
    elements = [(e.Unit, e.Exponent) for e in unit.Elements] if unit.is_a("IfcDerivedUnit") else [(unit, 1)]
    factor = 1.0
    for named, exponent in elements:
        scale = util.get_named_unit_scale(named)
        if getattr(named, "UnitType", None) == "MASSUNIT":
            scale /= 1000.0  # the SI base unit of IFC is the gram
        factor *= scale**exponent
    return factor


def _wrapped(prop) -> tuple[object, object]:
    """(value, own unit) of a single or bounded property, (None, None) for others."""
    value = None
    if prop.is_a("IfcPropertySingleValue"):
        value = prop.NominalValue
    elif prop.is_a("IfcPropertyBoundedValue"):
        value = getattr(prop, "SetPointValue", None)
    return (None, None) if value is None else (value.wrappedValue, prop.Unit)


class MaterialProperties:
    """The properties of every IfcMaterial of one file, in SI units."""

    def __init__(self, data: IfcData):
        """Index the material property sets of `data`."""
        self.data = data

    @cached_property
    def _sets(self) -> dict[int, list]:
        """IfcMaterial id -> its property containers, the standard ones first."""
        out: dict[int, list] = defaultdict(list)
        seen = set()
        for cls in ("IfcMaterialProperties", *_2X3_CLASSES, "IfcExtendedMaterialProperties"):
            for p in self.data.by_type(cls):  # sub classes may be returned twice
                material = getattr(p, "Material", None)
                if p.id() not in seen and material is not None and material.is_a("IfcMaterial"):
                    seen.add(p.id())
                    out[material.id()].append(p)
        for sets in out.values():
            sets.sort(key=lambda p: (not (p.is_a() in _2X3_CLASSES or _set_name(p) in _STANDARD_SETS), p.id()))
        return out

    def values(self, material) -> dict[str, float]:
        """Property name -> SI value of the numeric properties the file gives, implausible values left out."""
        out: dict[str, float] = {}
        for container in self._sets.get(material.id(), ()):
            if container.is_a() in _2X3_CLASSES:
                found = [(name, getattr(container, name, None), None) for name in _PROPERTIES]
            else:
                props = getattr(container, "Properties", None) or getattr(container, "ExtendedProperties", None)
                found = [(p.Name, *_wrapped(p)) for p in props or ()]
            for name, value, unit in found:
                if name in out or name not in _PROPERTIES or isinstance(value, (bool, str)) or value is None:
                    continue
                value = float(value) * unit_factor(self.data, _PROPERTIES[name], unit)
                low, high = _RANGES.get(name, (1e-9, 1.0))  # the others are ratios
                if low <= value <= high:
                    out[name] = value
        return out

    def database_id(self, material) -> str:
        """The materialsdb.org layer id from the material name `id(...)` or its property set, "" if none."""
        found = _DB_ID.search(material.Name or "")
        if found:
            return found.group(1)
        for container in self._sets.get(material.id(), ()):
            if _set_name(container) != "materialsdb.org_layer":
                continue
            for p in getattr(container, "Properties", None) or getattr(container, "ExtendedProperties", None) or ():
                if p.Name in ("id", "MaterialsDBLayerId"):
                    value, _unit = _wrapped(p)
                    if value:
                        return str(value)
        return ""


def _set_name(container) -> str:
    """Name of a material property container ("" for the nameless IFC2X3 classes)."""
    return getattr(container, "Name", None) or ""


# --- OpenStudio materials -----------------------------------------------------------------
@dataclass(frozen=True)
class Part:
    """One layer of a construction: an IfcMaterial (id 0: air gap) at a resolved thickness in metres."""

    material: int
    name: str
    thickness: float
    ventilated: bool = False


@dataclass(frozen=True)
class Phys:
    """The physics of one OpenStudio material.

    Attributes:
        kind: "opaque", "massless" or "air".
        name: OpenStudio material name.
        thickness: In metres.
        resistance: Thermal resistance in m2K/W.
        density: kg/m3 (opaque).
        heat: Specific heat J/kgK (opaque).
        absorptance: (thermal, solar, visible), None where the OpenStudio default stays.
        comment: Object comment.
    """

    kind: str
    name: str
    thickness: float
    resistance: float
    density: float = DENSITY
    heat: float = SPECIFIC_HEAT
    absorptance: tuple = (None, None, None)
    comment: str = ""


def air_resistance(thickness: float) -> float:
    """Thermal resistance (m2K/W) of an unventilated air layer of that thickness (ISO 6946)."""
    return max(float(np.interp(thickness, _AIR_D, _AIR_R)), MIN_RESISTANCE)


def millimetres(thickness: float) -> str:
    """A thickness in metres as text, "12.5 mm"."""
    return f"{round(thickness * 1000, 1):g} mm"


def _absorptances(values: dict) -> tuple:
    """(thermal, solar, visible) absorptance from the optical properties, None where they do not tell."""

    def rest(reflectance, transmittance):
        """1 - reflectance - transmittance, None without a reflectance (a lone 0 must not mean "black")."""
        if reflectance not in values:
            return None
        a = 1.0 - values[reflectance] - values.get(transmittance, 0.0)
        return a if 0.0 <= a <= 1.0 else None

    emissivity = values.get("ThermalIrEmissivityFront")
    return (
        min(emissivity, 0.9999) if emissivity is not None and emissivity <= 1.0 else None,
        rest("SolarReflectanceFront", "SolarTransmittance"),
        rest("VisibleReflectanceFront", "VisibleTransmittance"),
    )


class MaterialFactory:
    """Makes the OpenStudio materials of one file in one model, each (material, thickness) once."""

    def __init__(self, model, data: IfcData, materials: Materials | None = None, notes: Notes | None = None):
        """Create materials in `model` for the IFC materials of `data`, named like `materials.material_names`."""
        from openstudio import model as osm

        self.osm, self.model, self.data = osm, model, data
        self.names = (materials or Materials(data)).material_names
        self.properties = MaterialProperties(data)
        self.notes = notes if notes is not None else Notes()
        self._made: dict[str, object] = {}  # requested name -> OpenStudio object

    def get(self, material, thickness: float, ventilated: bool = False):
        """The OpenStudio material of an IfcMaterial (entity, id, or 0 / None for an air gap) at a thickness (m).

        Returns None for a thickness of zero.
        """
        key = 0 if material is None else material if isinstance(material, int) else material.id()
        phys = self.phys(Part(key, self.names.get(key, "Air Gap"), thickness, ventilated))
        return None if phys is None else self.make(phys)

    def phys(self, part: Part) -> Phys | None:
        """The physics of a part, None if it has no thickness."""
        d = part.thickness
        if d <= 1e-7:
            return None
        name = f"{part.name} {millimetres(d)}"
        material = self.data.file.by_id(part.material) if part.material else None
        values = {} if material is None else self.properties.values(material)
        db_id = "" if material is None else self.properties.database_id(material)
        comment = f"materialsdb.org layer id: {db_id}" if db_id else ""
        if part.ventilated:
            self.notes.add(f"Ventilated air layers given {MIN_RESISTANCE} m2K/W", name)
            return Phys("air", f"{name} ventilated", d, MIN_RESISTANCE, comment=comment)
        if material is None or self.is_air(material.Name or "", values):
            return Phys("air", name, d, air_resistance(d), comment=comment)
        missing = [
            label
            for prop, label in (
                ("ThermalConductivity", "conductivity"),
                ("MassDensity", "density"),
                ("SpecificHeatCapacity", "specific heat"),
            )
            if prop not in values and (d >= THIN or label == "conductivity")
        ]
        if missing:
            self.notes.add(
                f"Missing or invalid material properties, defaults used (conductivity {CONDUCTIVITY:g} W/mK, "
                f"density {DENSITY:g} kg/m3, specific heat {SPECIFIC_HEAT:g} J/kgK)",
                f"{part.name} ({', '.join(missing)})",
            )
        resistance = d / values.get("ThermalConductivity", CONDUCTIVITY)
        return Phys(
            "massless" if d < THIN else "opaque",
            name,
            d,
            max(resistance, MIN_RESISTANCE) if d < THIN else resistance,
            values.get("MassDensity", DENSITY),
            values.get("SpecificHeatCapacity", SPECIFIC_HEAT),
            _absorptances(values),
            comment,
        )

    @staticmethod
    def is_air(name: str, values: dict) -> bool:
        """Whether a material is an air layer: named like one and not described as a solid."""
        return bool(
            _AIR_WORDS.search(name)
            and not _NOT_AIR.search(name)
            and values.get("MassDensity", 0.0) <= 50.0
            and values.get("ThermalConductivity", 0.0) <= 1.0
        )

    def make(self, phys: Phys):
        """The OpenStudio object of `phys` (made once per name)."""
        if phys.name in self._made:
            return self._made[phys.name]
        if phys.kind == "air":
            obj = self.osm.AirGap(self.model)
            obj.setThermalResistance(phys.resistance)
        elif phys.kind == "massless":
            obj = self.osm.MasslessOpaqueMaterial(self.model)
            obj.setThermalResistance(phys.resistance)
        else:
            obj = self.osm.StandardOpaqueMaterial(self.model)
            obj.setThickness(phys.thickness)
            obj.setConductivity(phys.thickness / phys.resistance)
            obj.setDensity(phys.density)
            obj.setSpecificHeat(phys.heat)
        if phys.kind != "air":
            setters = ("setThermalAbsorptance", "setSolarAbsorptance", "setVisibleAbsorptance")
            for setter, value in zip(setters, phys.absorptance, strict=True):
                if value is not None:
                    getattr(obj, setter)(value)
        obj.setName(phys.name)
        if phys.comment:
            obj.setComment(phys.comment)
        self._made[phys.name] = obj
        return obj

    def massless(self, name: str, resistance: float):
        """A massless material with a given resistance (m2K/W)."""
        return self.make(Phys("massless", name, 0.0, max(resistance, MIN_RESISTANCE)))

    def glazing(
        self,
        name_u: float | None,
        u: float | None,
        shgc: float | None = None,
        vt: float | None = None,
        report: bool = True,
    ):
        """The SimpleGlazing material of windows named after `name_u` (U-value as written in the file).

        Args:
            name_u: U-value used in the name, None for windows without one.
            u: U-value in W/m2K, None for the default.
            shgc: Solar heat gain coefficient, None for the default.
            vt: Visible transmittance, None for the default.
            report: Note the defaults used (not wanted for the generic window no element asks for).
        """
        notes = self.notes if report else Notes()
        name = f"Glazing U={name_u:.2f}" if name_u else "Glazing"
        if name in self._made:
            return self._made[name]
        if u is None:
            u = WINDOW_U
            notes.add(f"Windows without ThermalTransmittance given U={WINDOW_U} W/m2K", name)
        elif u > MAX_U:
            notes.add(f"Window U-values limited to {MAX_U:g} W/m2K", f"{name} ({u:.2f})")
            u = MAX_U
        if shgc is None or vt is None:
            notes.add(
                f"Glazing without solar heat gain / visible transmittance given {WINDOW_SHGC} / {WINDOW_VT}", name
            )
        obj = self.osm.SimpleGlazing(self.model)
        obj.setUFactor(u)
        obj.setSolarHeatGainCoefficient(WINDOW_SHGC if shgc is None else shgc)
        obj.setVisibleTransmittance(WINDOW_VT if vt is None else vt)
        obj.setName(name)
        self._made[name] = obj
        return obj


# --- windows and doors --------------------------------------------------------------------
def window_u(data: IfcData, element) -> tuple[float, float] | None:
    """(value as written, W/m2K) of the element's ThermalTransmittance, None if not given (see `layers.u_value`)."""
    value = u_value(data, element)
    return None if value is None else (value, value * unit_factor(data, "THERMALTRANSMITTANCEUNIT"))


def glazing_values(data: IfcData, element) -> tuple[float | None, float | None]:
    """(SHGC, visible transmittance) from `Pset_DoorWindowGlazingType`, None where not given."""
    out = []
    for name in ("SolarHeatGainTransmittance", "VisibleLightTransmittance"):
        value = data.find_prop(element, name)
        out.append(float(value) if isinstance(value, (int, float)) and 0 < value < 1 else None)
    return out[0], out[1]


# --- thickness ----------------------------------------------------------------------------
class _WithoutLayers(Materials):
    """`Materials.thickness` from quantities and geometry only, for layer sets that give just some thicknesses."""

    def assembly(self, element):
        """No assembly, so the thickness is not taken from the layers."""


def element_thickness(data: IfcData, materials: Materials, element) -> float:
    """`Materials.thickness` of walls, slabs, roofs, plates and coverings; 0 if unknown or implausible.

    Other elements (doors, columns, ...) have no thickness to guess: only their material layers count.
    """
    if not any(element.is_a(cls) for cls in _FLAT):
        assembly = materials.assembly(element)
        return assembly.thickness if assembly is not None else 0.0
    value = 0.0
    if element.is_a("IfcRoof") or element.is_a("IfcPlate") or element.is_a("IfcCovering"):
        psets = data.psets(element)
        for qto, key in (
            ("Qto_PlateBaseQuantities", "Width"),
            ("Qto_CoveringBaseQuantities", "Width"),
            ("Qto_SlabBaseQuantities", "Width"),
            ("Qto_SlabBaseQuantities", "Depth"),
            ("BaseQuantities", "Width"),
        ):
            if psets.get(qto, {}).get(key):
                value = float(psets[qto][key]) * data.scale
                break
        if not value and not getattr(element, "IsDecomposedBy", None):
            value = geom.face_distance(data, element)
    value = value or materials.thickness(element)
    return value if 0 < value <= MAX_GUESS else 0.0


# --- the make-up of every construction ----------------------------------------------------
@dataclass
class Spec:
    """What one construction name of `layers.Materials` is made of.

    Attributes:
        name: Construction name (without " Reversed").
        elements: The building elements using it.
        symmetric: No reversed variant is needed.
        parts: Layers in file order with their thickness (opaque constructions).
        glazed: Only windows / glass doors use the name.
        resistance: A single massless layer of that resistance replaces the parts (opaque doors with a U-value).
    """

    name: str
    elements: list
    symmetric: bool
    parts: tuple[Part, ...] = ()
    glazed: bool = False
    resistance: float | None = None


def _fractions(data: IfcData) -> dict[tuple[int, ...], list[float]]:
    """Material ids of a constituent set -> the constituents' fractions, where all are given."""
    out = {}
    for s in data.by_type("IfcMaterialConstituentSet"):
        constituents = s.MaterialConstituents or ()
        values = [c.Fraction for c in constituents]
        if constituents and all(v for v in values):
            out[tuple(c.Material.id() for c in constituents)] = [float(v) for v in values]
    return out


def building_elements(data: IfcData) -> list:
    """The elements whose materials can bound a space (no furniture, services or openings)."""
    return [e for e in data.by_type("IfcElement") if not any(e.is_a(cls) for cls in _SKIPPED)]


def plan(data: IfcData, materials: Materials, notes: Notes) -> list[Spec]:
    """A `Spec` for every construction name used by a building element, in order of first use."""
    used: dict[str, list] = defaultdict(list)
    for element in sorted(building_elements(data), key=lambda e: e.id()):
        name = materials.construction_names.get(element.id())
        if name:
            used[name].append(element)
    fractions = _fractions(data)
    without_layers = _WithoutLayers(data)
    out = []
    for name, elements in used.items():
        assembly = materials.assembly(elements[0])  # the same for every element of the name
        spec = Spec(name, elements, assembly.symmetric)
        out.append(spec)
        glazed = [is_glazed(data, e) for e in elements]
        if all(glazed):
            spec.glazed = True
            continue
        if any(glazed):
            notes.add("Constructions shared by windows and opaque elements are built opaque", name)
        layers = assembly.layers
        parts = [Part(x.material, x.name, x.thickness, x.ventilated) for x in layers]
        if assembly.kind == "layers" and assembly.thickness > 0:
            if any(x.thickness <= 0 for x in layers):
                notes.add("Layers without thickness left out", name)
            spec.parts = tuple(parts)
            continue
        doors = [value for e in elements if e.is_a("IfcDoor") and (value := window_u(data, e)) is not None]
        if len(doors) == len(elements):
            u = float(np.median([si for _raw, si in doors]))
            spec.resistance = max(1.0 / u - SURFACE_RESISTANCE, MIN_RESISTANCE)
            notes.add("Doors built as one massless layer matching their U-value", f"{name} (U={u:.2f})")
            continue
        source = without_layers if assembly.thickness > 0 else materials
        guesses = [g for g in (element_thickness(data, source, e) for e in elements) if g > 0]
        total = float(np.median(guesses)) if guesses else THICKNESS
        if not guesses:
            notes.add(f"Element thickness unknown, {millimetres(THICKNESS)} assumed", name)
        elif max(guesses) - min(guesses) > 0.001:
            notes.add(
                "Elements of different thickness share a construction, median used",
                f"{name} ({millimetres(min(guesses))} to {millimetres(max(guesses))})",
            )
        unknown = [i for i, x in enumerate(layers) if x.thickness <= 0]
        rest = total - assembly.thickness
        weights = None
        if assembly.kind == "constituents":
            weights = fractions.get(tuple(x.material for x in layers))
        weights = [weights[i] if weights else 1.0 for i in unknown]
        if unknown and rest <= 0:
            notes.add("Layers without thickness left out", name)
        for i, w in zip(unknown, weights, strict=True):
            parts[i] = replace(parts[i], thickness=max(rest, 0.0) * w / sum(weights))
        if len(layers) > 1:
            notes.add(
                "Materials without layer thicknesses: element thickness distributed",
                f"{name} ({len(layers)} materials, {millimetres(total)})",
            )
        elif guesses:
            notes.add("Single material: thickness taken from the element", f"{name} ({millimetres(total)})")
        spec.parts = tuple(parts)
    return out


@register
class ImportMaterials(IfcScript):
    """Creates an OpenStudio material for every IfcMaterial and thickness in use."""

    name = "Materials"
    description = (
        "IfcMaterial -> OpenStudio materials (one per thickness in use) with density, conductivity, specific heat and "
        "optical properties; windows give simple glazing. Saved as an extra template file."
    )
    reads_scene = False
    edits_geometry = False
    produces_template = True
    template_extra = True

    def run_ifc(self, model, data, args, ctx) -> bool:
        """Make the materials of the layers in use, glazing for windows and default sized ones for the rest."""
        materials, notes = Materials(data), Notes()
        factory = MaterialFactory(model, data, materials, notes)
        if not materials.material_names:
            ctx.not_applicable("The IFC file has no materials")
            return True
        done: set[int] = set()
        glass_only: set[int] = set()
        for spec in plan(data, materials, notes):
            if spec.glazed:
                glass_only.update(x.material for x in materials.assembly(spec.elements[0]).layers)
            for part in spec.parts:
                phys = factory.phys(part)
                if phys is not None:
                    factory.make(phys)
                    done.add(part.material)
        for element in building_elements(data):
            glazed = is_glazed(data, element)
            u = window_u(data, element)
            if glazed or (u and (element.is_a("IfcCurtainWall") or element.is_a("IfcPlate"))):
                name_u = u[0] if u else None
                factory.glazing(name_u, u[1] if u else None, *glazing_values(data, element))
        unused = sorted(set(materials.material_names) - done - glass_only)
        for key in unused:
            factory.get(key, THICKNESS)
        if unused:
            notes.add(
                f"Materials not used as a layer of a building element, created {millimetres(THICKNESS)} thick",
                ", ".join(materials.material_names[k] for k in unused),
            )
        notes.report(ctx)
        ctx.info(
            f"{len(model.getStandardOpaqueMaterials())} opaque, {len(model.getMasslessOpaqueMaterials())} massless, "
            f"{len(model.getAirGaps())} air gap and {len(model.getSimpleGlazings())} glazing materials "
            f"({len(materials.material_names)} IFC materials)"
        )
        return True
