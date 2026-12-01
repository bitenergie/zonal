"""Material associations of IFC elements as plain layer lists, and the construction names all scripts share.

Covers IfcMaterial, IfcMaterialLayerSet(Usage), IfcMaterialProfileSet(Usage), IfcMaterialConstituentSet
(layer thicknesses from the element's base quantities, as in the IFC4 Reference View) and the IFC2X3
IfcMaterialList. An element without material inherits it from its type, then from its aggregated parts: the layers
of all IfcBuildingElementPart children lying behind each other, else the first part's (e.g. the slabs of a roof).

Layer order: `Assembly.layers` is the order listed in the file. IFC places the layers along `direction` (the local
axis, sign included). OpenStudio constructions are ordered outside -> inside, so on a surface whose outward normal
points along that direction the list must be reversed (`os_construction_name`).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace

import numpy as np

from . import geom
from .source import IfcData, clean_name

REVERSED = " Reversed"
AIR_WALL = "Air Wall"  # the ConstructionAirBoundary of virtual boundaries
OPAQUE_DOOR = "Door"  # the construction of opaque doors without material
GLAZED_TYPES = ("FixedWindow", "OperableWindow", "Skylight", "GlassDoor")
_COMMON_PSETS = {
    "IfcWindow": "Pset_WindowCommon",
    "IfcDoor": "Pset_DoorCommon",
    "IfcCurtainWall": "Pset_CurtainWallCommon",
    "IfcPlate": "Pset_PlateCommon",
}
_GLASS_WORDS = re.compile(r"glass|glaz|vitr|verre|glas(t[uü]r)", re.IGNORECASE)
_OVERHEAD_WORDS = re.compile(r"garage|overhead|sectional|roller|rolltor|sektionaltor", re.IGNORECASE)
_AXES = {"AXIS1": 0, "AXIS2": 1, "AXIS3": 2}
_WALLS = ("IfcWall", "IfcCurtainWall")
_SLABS = ("IfcSlab", "IfcRoof", "IfcCovering", "IfcPlate")


@dataclass(frozen=True)
class Layer:
    """One layer of an assembly.

    Attributes:
        material: Entity id of the IfcMaterial, 0 if the layer has none (an air gap).
        name: Material name.
        thickness: In metres, 0 when the file gives none.
        category: IFC4 layer / constituent category (e.g. "LoadBearing", "Insulation"), "" if none.
        priority: IFC4 layer priority, -1 if none.
        ventilated: Ventilated air layer.
    """

    material: int
    name: str
    thickness: float
    category: str = ""
    priority: int = -1
    ventilated: bool = False


@dataclass
class Assembly:
    """The material make-up of an element.

    Attributes:
        kind: "layers" (known thicknesses), "single", "list", "constituents" or "profiles" (no layer geometry).
        name: Name of the layer set / material in the file.
        layers: Parts in file order.
        axis: Local axis the layers are stacked along: 0, 1 or 2.
        sense: +1 or -1 (DirectionSense).
        offset: Position (m) of the first layer face along the axis from the reference line.
        has_usage: Whether `axis` / `sense` / `offset` come from a usage entity (otherwise assumed by class).
    """

    kind: str
    name: str
    layers: list[Layer] = field(default_factory=list)
    axis: int = 1
    sense: int = 1
    offset: float = 0.0
    has_usage: bool = False

    @property
    def thickness(self) -> float:
        """Total thickness in metres (0 when unknown)."""
        return sum(layer.thickness for layer in self.layers)

    @property
    def signature(self) -> tuple:
        """What makes two assemblies the same construction."""
        return tuple((layer.material, round(layer.thickness, 5)) for layer in self.layers)

    @property
    def symmetric(self) -> bool:
        """Whether reversing the layers changes nothing."""
        sig = self.signature
        return sig == sig[::-1]


class Materials:
    """Assemblies and construction names of one file (build once per run)."""

    def __init__(self, data: IfcData):
        """Prepare the caches for `data`."""
        self.data = data
        self._cache: dict[int, Assembly | None] = {}
        self._names: dict[int, str] | None = None
        self.material_names = _material_names(data)

    # --- assembly of an element ----------------------------------------------------------
    def assembly(self, element) -> Assembly | None:
        """The assembly of an element or element type (inherited if needed), None without material."""
        if element is None:
            return None
        key = element.id()
        if key not in self._cache:
            self._cache[key] = None  # guards against cycles
            self._cache[key] = self._resolve(element)
        return self._cache[key]

    def _resolve(self, element) -> Assembly | None:
        """Own association, else the type's, else the stacked building element parts', else the first part's."""
        found = self._own(element)
        if found is None:
            element_type = self.data.element_type(element)
            if element_type is not None and element_type != element:
                found = self._own(element_type, quantities_from=element)
        if found is None:
            found = self._stacked_parts(element)
        if found is None:
            for rel in getattr(element, "IsDecomposedBy", ()) or ():
                for part in rel.RelatedObjects:
                    found = self.assembly(part)
                    if found is not None:
                        return found
        return found

    def _stacked_parts(self, element) -> Assembly | None:
        """The joined assembly of building element parts that are the layers of an element.

        All aggregated objects must be IfcBuildingElementPart with a material, at least two of them, and their bodies
        (where they have one) must follow each other along the element's stacking axis rather than lie side by side.
        The layers are listed in the direction of that axis; a part without layer thickness takes its body's.
        """
        parts = [p for rel in getattr(element, "IsDecomposedBy", ()) or () for p in rel.RelatedObjects]
        if len(parts) < 2 or not all(p.is_a("IfcBuildingElementPart") for p in parts):
            return None
        made = Assembly("layers", "")
        self._default_axis(made, element)
        direction = self.data.placement(element)[:3, made.axis]
        direction = direction / (np.linalg.norm(direction) or 1.0)
        found = []  # (position, order, extent or None, name, layers along the direction)
        for order, part in enumerate(parts):
            assembly = self.assembly(part)
            if assembly is None:
                return None
            matrix = self.data.placement(part)
            own = matrix[:3, assembly.axis] * assembly.sense
            layers = assembly.layers[::-1] if own @ direction < -1e-6 else list(assembly.layers)
            try:
                along = geom.element_triangles(self.data, part)[0] @ direction
                extent = (float(along.min()), float(along.max()))
                position = sum(extent) / 2
            except (ValueError, RuntimeError):
                extent = None
                position = float((matrix[:3, 3] + own * assembly.offset) @ direction)
            if extent is not None and len(layers) == 1 and layers[0].thickness <= 0:
                layers = [replace(layers[0], thickness=extent[1] - extent[0])]
            found.append((position, order, extent, assembly.name, layers))
        bodies = [x[2] for x in found if x[2] is not None]
        for i, (lo, hi) in enumerate(bodies):
            for lo2, hi2 in bodies[i + 1 :]:
                if min(hi, hi2) - max(lo, lo2) > 0.5 * min(hi - lo, hi2 - lo2):
                    return None  # side by side
        found.sort(key=lambda x: (round(x[0], 4), x[1]))
        made.layers = [layer for x in found for layer in x[4]]
        made.name = " + ".join(dict.fromkeys(x[3] for x in found))
        return made

    def _own(self, element, quantities_from=None) -> Assembly | None:
        """The assembly from the element's own material association."""
        for rel in getattr(element, "HasAssociations", ()) or ():
            if rel.is_a("IfcRelAssociatesMaterial") and rel.RelatingMaterial is not None:
                made = self._from_select(rel.RelatingMaterial, quantities_from or element)
                if made is not None:
                    self._default_axis(made, element)
                    return made
        return None

    @staticmethod
    def _default_axis(assembly: Assembly, element):
        """Without a usage entity walls stack along local Y, slabs and roofs along local Z."""
        if not assembly.has_usage and element.is_a().startswith(_SLABS):
            assembly.axis = 2

    def _layer(self, material, thickness: float = 0.0, **kw) -> Layer:
        """A layer made of `material` (None: an air gap)."""
        if material is None:
            return Layer(0, "Air Gap", thickness, **kw)
        return Layer(material.id(), self.material_names[material.id()], thickness, **kw)

    def _from_select(self, m, element) -> Assembly | None:
        """Assembly of one IfcMaterialSelect."""
        scale = self.data.scale
        kind = m.is_a()
        if kind == "IfcMaterial":
            return Assembly("single", self.material_names[m.id()], [self._layer(m)])
        if kind == "IfcMaterialLayerSetUsage":
            made = self._from_select(m.ForLayerSet, element)
            if made is None:
                return None
            made.axis = _AXES.get(m.LayerSetDirection, 1)
            made.sense = -1 if m.DirectionSense == "NEGATIVE" else 1
            made.offset = float(m.OffsetFromReferenceLine or 0.0) * scale
            made.has_usage = True
            return made
        if kind in ("IfcMaterialLayerSet", "IfcMaterialLayer"):
            raw = m.MaterialLayers if kind == "IfcMaterialLayerSet" else (m,)
            layers = [
                self._layer(
                    x.Material,
                    float(x.LayerThickness or 0.0) * scale,
                    category=getattr(x, "Category", None) or "",
                    priority=_int(getattr(x, "Priority", None)),
                    ventilated=getattr(x, "IsVentilated", None) is True,
                )
                for x in raw
            ]
            name = getattr(m, "LayerSetName", None) or getattr(m, "Name", None) or " + ".join(x.name for x in layers)
            return Assembly("layers", name, layers)
        if kind == "IfcMaterialList":
            layers = [self._layer(x) for x in m.Materials]
            type_name = getattr(element, "ObjectType", None) or getattr(self.data.element_type(element), "Name", None)
            return Assembly("list", type_name or " + ".join(x.name for x in layers), layers)
        if kind in ("IfcMaterialProfileSetUsage", "IfcMaterialProfileSetUsageTapering"):
            return self._from_select(m.ForProfileSet, element)
        if kind in ("IfcMaterialProfileSet", "IfcMaterialProfile"):
            raw = m.MaterialProfiles if kind == "IfcMaterialProfileSet" else (m,)
            layers = [self._layer(x.Material, category=x.Category or "") for x in raw]
            return Assembly("profiles", m.Name or " + ".join(x.name for x in layers), layers)
        if kind in ("IfcMaterialConstituentSet", "IfcMaterialConstituent"):
            raw = (m.MaterialConstituents or ()) if kind == "IfcMaterialConstituentSet" else (m,)
            widths = self._constituent_widths(element)
            layers = [self._layer(x.Material, widths.get(x.Name, 0.0), category=x.Category or "") for x in raw]
            if not layers:
                return None
            layered = all(layer.thickness > 0 for layer in layers)
            name = m.Name or " + ".join(x.name for x in layers)
            return Assembly("layers" if layered else "constituents", name, layers)
        return None

    def _constituent_widths(self, element) -> dict[str, float]:
        """Constituent name -> thickness (m) from complex quantities of a `*BaseQuantities` set (IFC4 RV, ArchiCAD)."""
        out: dict[str, float] = {}
        for rel in getattr(element, "IsDefinedBy", ()) or ():
            definition = getattr(rel, "RelatingPropertyDefinition", None)
            if definition is None or not definition.is_a("IfcElementQuantity"):
                continue
            if not (definition.Name or "").endswith("BaseQuantities"):
                continue
            for q in definition.Quantities:
                if q.is_a("IfcPhysicalComplexQuantity"):
                    for part in q.HasQuantities:
                        if part.is_a("IfcQuantityLength"):
                            out[q.Name] = float(part.LengthValue) * self.data.scale
                            break
        return out

    # --- thickness -----------------------------------------------------------------------
    def thickness(self, element) -> float:
        """Best guess (m) of an element's thickness, 0 if nothing tells.

        Layers (when all have a thickness), base quantity `Width` / `Depth` of walls, slabs and roofs, aggregated
        parts, bounding box representation, geometry (walls: smallest horizontal extent, slabs and roofs: distance of
        the two largest opposite faces). A partial layer sum is the last resort.
        """
        assembly = self.assembly(element)
        total = assembly.thickness if assembly is not None else 0.0
        if total > 0 and all(layer.thickness > 0 for layer in assembly.layers):
            return total
        wall, slab = element.is_a().startswith(_WALLS), element.is_a("IfcSlab") or element.is_a("IfcRoof")
        if wall or slab:
            psets = self.data.psets(element)
            for qto, key in (
                ("Qto_WallBaseQuantities", "Width"),
                ("Qto_SlabBaseQuantities", "Width"),
                ("BaseQuantities", "Width"),
                ("Qto_SlabBaseQuantities", "Depth"),
            ):
                value = psets.get(qto, {}).get(key)
                if value:
                    return float(value) * self.data.scale
        parts = [p for rel in getattr(element, "IsDecomposedBy", ()) or () for p in rel.RelatedObjects]
        if parts:
            if self._stacked_parts(element) is not None:  # layers behind each other add up
                return sum(self.thickness(p) for p in parts) or total
            return max(self.thickness(p) for p in parts) or total
        representation = getattr(element, "Representation", None)
        if representation is None or not (wall or slab):
            return total
        for rep in representation.Representations:
            if rep.RepresentationIdentifier == "Box" and rep.RepresentationType == "BoundingBox":
                box = rep.Items[0]
                return float(box.YDim if wall else box.ZDim) * self.data.scale
        if total > 0:
            return total
        if slab:
            return geom.face_distance(self.data, element)
        try:
            settings = self.data.ifc.geom.settings()  # local coordinates: extents along the element's axes
            shape = self.data.ifc.geom.create_shape(settings, element)
            v = np.array(shape.geometry.verts, dtype=float).reshape(-1, 3)
        except Exception:
            return 0.0
        if not len(v):
            return 0.0
        extent = np.ptp(v, axis=0)
        return float(min(extent[0], extent[1]))

    # --- construction names --------------------------------------------------------------
    @property
    def construction_names(self) -> dict[int, str]:
        """Element id -> construction name; elements with the same make-up share one name."""
        if self._names is None:
            self._names = {}
            by_signature: dict[tuple, str] = {}
            taken: set[str] = set()
            elements = self.data.by_type("IfcElement") + self.data.by_type("IfcElementType")
            for element in sorted(elements, key=lambda e: e.id()):
                assembly = self.assembly(element)
                if assembly is None:
                    continue
                base = clean_name(assembly.name) or "Construction"
                key = (base.lower(), assembly.signature)
                if key not in by_signature:
                    candidate, k = base, 1
                    while candidate.lower() in taken:
                        k += 1
                        candidate = f"{base} {k}"
                    taken.add(candidate.lower())
                    by_signature[key] = candidate
                self._names[element.id()] = by_signature[key]
        return self._names

    def stacking_direction(self, element) -> np.ndarray | None:
        """World unit vector along which the element's listed layers follow each other, None without material."""
        assembly = self.assembly(element)
        if assembly is None:
            return None
        axis = self.data.placement(element)[:3, assembly.axis] * assembly.sense
        length = np.linalg.norm(axis)
        return axis / length if length else None

    def os_construction_name(self, element, outward_normal=None) -> str:
        """OpenStudio construction name for a surface of `element` ("" without material).

        With the surface's outward normal (pointing away from the space) the reversed variant is chosen when the
        listed layers run from inside to outside.
        """
        if element is None:
            return ""
        name = self.construction_names.get(element.id(), "")
        assembly = self.assembly(element)
        if not name or outward_normal is None or assembly.symmetric:
            return name
        direction = self.stacking_direction(element)
        if direction is not None and float(np.dot(direction, outward_normal)) > 1e-6:
            return name + REVERSED
        return name


def glazing_name(u_value: float | None) -> str:
    """Construction name of a window with that U-value (W/m2K)."""
    return f"Window U={u_value:.2f}" if u_value and u_value > 0 else "Window"


def u_value(data: IfcData, element) -> float | None:
    """ThermalTransmittance of a window, door, curtain wall or plate as written in the file, None if not given.

    Read from the class' `Pset_*Common`; windows and doors may also carry it in another property set.
    """
    if element is None:
        return None
    for cls, pset in _COMMON_PSETS.items():
        if element.is_a(cls):
            value = data.prop(element, pset, "ThermalTransmittance")
            if value is None and cls in ("IfcWindow", "IfcDoor"):
                value = data.find_prop(element, "ThermalTransmittance")
            if isinstance(value, (int, float)) and value > 0:
                return float(value)
    return None


def is_overhead_door(data: IfcData, element) -> bool:
    """Whether a door is an overhead / rolling door, by operation type or name."""
    objects = [o for o in (element, data.element_type(element)) if o is not None]
    if "ROLLINGUP" in {getattr(o, "OperationType", None) for o in objects}:
        return True
    return bool(_OVERHEAD_WORDS.search(_names(objects)))


def is_glazed(data: IfcData, element) -> bool:
    """Whether an element is a window or a glass door.

    An overhead door never is. Else `GlazingAreaFraction` (at least 0.5) decides, and without it the names of the
    door and its type.
    """
    if element.is_a("IfcWindow"):
        return True
    if not element.is_a("IfcDoor") or is_overhead_door(data, element):
        return False
    fraction = data.find_prop(element, "GlazingAreaFraction")
    if isinstance(fraction, (int, float)):
        return fraction >= 0.5
    objects = [o for o in (element, data.element_type(element)) if o is not None]
    return bool(_GLASS_WORDS.search(_names(objects)))


def door_type(data: IfcData, element) -> str:
    """OpenStudio sub surface type of a door: "OverheadDoor", "GlassDoor" or "Door"."""
    if element is None or not element.is_a("IfcDoor"):
        return "Door"
    if is_overhead_door(data, element):
        return "OverheadDoor"
    return "GlassDoor" if is_glazed(data, element) else "Door"


def sub_surface_construction(materials: Materials, element, surface_type: str, outward_normal=None) -> str:
    """Construction name of a sub surface: windows and glass doors by U-value, other doors by their layers."""
    if surface_type in GLAZED_TYPES:
        return glazing_name(u_value(materials.data, element))
    return materials.os_construction_name(element, outward_normal) or OPAQUE_DOOR


def _names(objects) -> str:
    """Name and object type of the objects as one searchable text."""
    return " ".join(str(getattr(o, a, None) or "") for o in objects for a in ("Name", "ObjectType"))


def _int(value) -> int:
    """`value` as int, -1 if it is not a number (IFC4 stores priority as a number, some tools as a ratio)."""
    try:
        return int(value)
    except (TypeError, ValueError):
        return -1


def _material_names(data: IfcData) -> dict[int, str]:
    """IfcMaterial id -> unique material name."""
    from .source import unique_names

    return unique_names(data.by_type("IfcMaterial"), lambda m: m.Name)
