"""IFC material layer sets as OpenStudio constructions, named the way the other IFC scripts refer to them.

For every name of `layers.Materials.construction_names` used by a building element one construction is made with the
layers read outside -> inside in the order the file lists them, plus a "<name> Reversed" one when that differs
(`Materials.os_construction_name` picks between them). Windows and glass doors get `layers.glazing_name` constructions
(simple glazing from their U-value), and the air wall used for virtual space boundaries is added.
"""

from __future__ import annotations

from ...core.scripts_core import register
from .layers import AIR_WALL, OPAQUE_DOOR, REVERSED, Materials, glazing_name
from .materials import (
    MaterialFactory,
    Notes,
    Phys,
    Spec,
    building_elements,
    glazing_values,
    is_glazed,
    millimetres,
    plan,
    window_u,
)
from .source import IfcScript

MAX_LAYERS = 10  # of an EnergyPlus construction
_AIR_DENSITY, _AIR_HEAT = 1.2, 1005.0  # kg/m3, J/kgK: an air layer merged into a solid one


def merge(a: Phys, b: Phys) -> Phys:
    """One homogeneous opaque layer with the thickness, resistance and heat capacity of two adjacent layers."""
    thickness = a.thickness + b.thickness
    densities = [_AIR_DENSITY if x.kind == "air" else x.density for x in (a, b)]
    heats = [_AIR_HEAT if x.kind == "air" else x.heat for x in (a, b)]
    masses = [rho * x.thickness for rho, x in zip(densities, (a, b), strict=True)]
    resistance = a.resistance + b.resistance
    density = sum(masses) / thickness
    heat = sum(m * c for m, c in zip(masses, heats, strict=True)) / sum(masses)
    parts = [x.name.removeprefix("Merged ").split(" = ")[0] for x in (a, b)]
    name = f"Merged {' + '.join(parts)} = {millimetres(thickness)}"
    return Phys("opaque", name, thickness, resistance, density, heat, a.absorptance)


def limit_layers(layers: list[Phys], limit: int = MAX_LAYERS) -> list[Phys]:
    """The layers with the thinnest adjacent pairs merged until there are at most `limit`.

    The outermost and innermost absorptances are kept; total thickness, resistance and heat capacity do not change.
    """
    layers = list(layers)
    while len(layers) > limit:
        # prefer pairs that leave both surface layers (and so their absorptances) alone
        pairs = range(1, len(layers) - 2) if len(layers) > 3 else range(len(layers) - 1)
        i = min(pairs, key=lambda i: layers[i].thickness + layers[i + 1].thickness)
        layers[i : i + 2] = [merge(layers[i], layers[i + 1])]
    return layers


def outer_air_to_massless(layers: list[Phys]) -> list[Phys]:
    """Air layers on either face become massless layers of the same resistance (EnergyPlus forbids air gaps there)."""
    out = list(layers)
    for i in {0, len(out) - 1}:
        if out[i].kind == "air":
            out[i] = Phys(
                "massless", f"{out[i].name} surface layer", out[i].thickness, out[i].resistance, comment=out[i].comment
            )
    return out


class ConstructionBuilder:
    """Makes the constructions of one IFC file in one model."""

    def __init__(self, model, data, materials: Materials | None = None):
        """Build into `model` from `data`."""
        from openstudio import model as osm

        self.osm, self.model, self.data = osm, model, data
        self.materials = materials or Materials(data)
        self.notes = Notes()
        self.factory = MaterialFactory(model, data, self.materials, self.notes)
        self.made: dict[str, object] = {}

    def construction(self, name: str, layers: list):
        """The construction called `name` made of those OpenStudio materials (made once); None if rejected."""
        if name in self.made:
            return self.made[name]
        c = self.osm.Construction(self.model)
        vector = self.osm.MaterialVector()
        for m in layers:
            vector.append(m)
        if not c.setLayers(vector):
            c.remove()
            self.notes.add("Constructions OpenStudio rejected", name)
            return None
        if c.setName(name).get() != name:
            self.notes.add("Constructions renamed because the name was taken", f"{name} -> {c.nameString()}")
        self.made[name] = c
        return c

    def opaque(self, spec: Spec):
        """The construction of an opaque spec and, unless symmetric, its reversed variant."""
        if spec.name in self.made:
            self.notes.add("Material make-ups named like a window construction are not built", spec.name)
            return
        if spec.resistance is not None:
            layers = [self.factory.massless(f"{spec.name} massless", spec.resistance)]
        else:
            physics = [p for p in map(self.factory.phys, spec.parts) if p is not None]
            if not physics:
                self.notes.add("Constructions without any layer thickness skipped", spec.name)
                return
            if len(physics) > MAX_LAYERS:
                self.notes.add(
                    f"More than {MAX_LAYERS} layers: thin neighbours merged", f"{spec.name} ({len(physics)} layers)"
                )
                physics = limit_layers(physics)
            if any(physics[i].kind == "air" for i in (0, -1)):
                self.notes.add("Air layers on a face of the construction made massless", spec.name)
                physics = outer_air_to_massless(physics)
            layers = [self.factory.make(p) for p in physics]
        self.construction(spec.name, layers)
        if not spec.symmetric:
            self.construction(spec.name + REVERSED, layers[::-1])

    def window(self, name: str, elements: list):
        """The glazing construction `name`, with the U-value / solar properties of the first element giving them."""
        found = [x for x in (window_u(self.data, e) for e in elements) if x]
        u = found[0] if found else None
        if len({round(raw, 2) for raw, _si in found}) > 1:
            self.notes.add("Windows of different U-value share a construction, the first one is used", name)
        values = [glazing_values(self.data, e) for e in elements] or [(None, None)]
        shgc, vt = (next((v[i] for v in values if v[i] is not None), None) for i in (0, 1))
        glazing = self.factory.glazing(u[0] if u else None, u[1] if u else None, shgc, vt, report=bool(elements))
        self.construction(name, [glazing])

    def glazing_constructions(self):
        """One `glazing_name` construction per U-value of windows, glass doors, curtain walls and plates."""
        groups: dict[str, list] = {glazing_name(None): []}
        for element in sorted(building_elements(self.data), key=lambda e: e.id()):
            u = window_u(self.data, element)
            panel = element.is_a("IfcCurtainWall") or element.is_a("IfcPlate")
            if is_glazed(self.data, element) or (panel and u):
                groups.setdefault(glazing_name(u[0] if u else None), []).append(element)
        for name, elements in groups.items():
            self.window(name, elements)

    def air_wall(self):
        """The air boundary construction virtual space boundaries use."""
        c = self.osm.ConstructionAirBoundary(self.model)
        c.setName(AIR_WALL)
        return c

    def default_door(self):
        """The construction of opaque doors without material (U about 2 W/m2K), unless a make-up has that name."""
        if OPAQUE_DOOR not in self.made:
            self.construction(OPAQUE_DOOR, [self.factory.massless(f"{OPAQUE_DOOR} massless", 0.33)])

    def build(self):
        """Make every construction: the air wall, the glazing ones and the layered ones."""
        self.air_wall()  # first: it must get exactly this name
        self.glazing_constructions()
        for spec in plan(self.data, self.materials, self.notes):
            if not spec.glazed:
                self.opaque(spec)
                continue
            # a name only windows use: glazing under that name too, so both ways of naming a window work
            self.window(spec.name, spec.elements)
            if not spec.symmetric:
                self.window(spec.name + REVERSED, spec.elements)
        self.default_door()


@register
class ImportConstructions(IfcScript):
    """Creates the OpenStudio constructions of the IFC building elements."""

    name = "Constructions"
    description = (
        "IFC material layers -> OpenStudio constructions (and reversed variants), window constructions from the "
        "U-value and an air wall. Saved as an extra template file; surfaces refer to them by name."
    )
    reads_scene = False
    edits_geometry = False
    produces_template = True
    template_extra = True

    def run_ifc(self, model, data, args, ctx) -> bool:
        """Build the constructions and report what had to be assumed."""
        builder = ConstructionBuilder(model, data)
        builder.build()
        builder.notes.report(ctx)
        if not builder.materials.construction_names:
            ctx.warning("No element has a material: only window and air wall constructions were made")
        ctx.info(f"{len(model.getConstructions())} constructions and the air wall created")
        return True
