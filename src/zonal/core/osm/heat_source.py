"""Constructions with pipes or wires between two layers, which radiant floors and ceilings need.

The Inspector has one type for all constructions. One with a heat source is a class of its own in OpenStudio.
"""

from __future__ import annotations

from ..inspector.inspector_schema import SOURCE_DEFAULTS


def with_source(osm, model, layers: list, values: dict):
    """A construction with a heat source, None if there are fewer than two layers or no such place.

    Args:
        osm: The module `openstudio.model`.
        model: Model that gets the construction.
        layers: Materials, outside first.
        values: Field key of `inspector_schema.SOURCE_DEFAULTS` -> value; missing ones get the default.
    """
    values = {**SOURCE_DEFAULTS, **values}
    source = int(values["sourceAfterLayer"])
    measured = int(values["temperatureAfterLayer"]) or source
    if not (0 < source < len(layers) and 0 < measured < len(layers)):
        return None
    made = osm.ConstructionWithInternalSource(model)
    if not made.setLayers(osm.MaterialVector(layers)):  # before the places, which are checked against their number
        made.remove()
        return None
    made.setSourcePresentAfterLayerNumber(source)
    made.setTemperatureCalculationRequestedAfterLayerNumber(measured)
    made.setTubeSpacing(float(values["tubeSpacing"]))
    made.setDimensionsForTheCTFCalculation(2 if values["twoDimensional"] else 1)
    made.setTwoDimensionalTemperatureCalculationPosition(float(values["temperaturePosition"]))
    return made


def source_values(construction) -> dict:
    """The values `with_source` takes, read from a construction with a heat source."""
    source = construction.sourcePresentAfterLayerNumber()
    measured = construction.temperatureCalculationRequestedAfterLayerNumber()
    return {
        "sourceAfterLayer": source,
        "temperatureAfterLayer": 0 if measured == source else measured,
        "tubeSpacing": construction.tubeSpacing(),
        "twoDimensional": construction.dimensionsForTheCTFCalculation() == 2,
        "temperaturePosition": construction.twoDimensionalTemperatureCalculationPosition(),
    }


def take_place(old, new):
    """Let `new` replace `old` everywhere in the model, with its name."""
    name = old.nameString()
    for user in old.sources():
        for index in user.getSourceIndices(old.handle()):
            user.setPointer(index, new.handle())
    old.remove()
    new.setName(name)


def _typed(construction):
    """An optional construction as one with a heat source, None if it is none."""
    found = construction.get().to_ConstructionWithInternalSource() if construction.is_initialized() else None
    return found.get() if found is not None and found.is_initialized() else None


def _own(surface):
    """The construction of one side of a pair as (from a default set, construction or None if without a source)."""
    if not surface.isConstructionDefaulted():
        construction = surface.construction()
    else:  # asked directly, `construction` would look at both sides
        construction = surface.space().get().getDefaultConstruction(surface)
    return surface.isConstructionDefaulted(), _typed(construction)


def source_of(surface):
    """The construction of a surface if it has a heat source, else None."""
    return _typed(surface.construction())


def match_partners(osm, model):
    """Give the other side of a floor or ceiling between two rooms the same construction, seen from there.

    OpenStudio does so too, but it may take the side without the source, and it loses the place of the source when it
    turns the construction round. The construction chosen for the surface itself goes before one from a default set,
    and that of a floor before that of a ceiling.
    """
    turned = {}
    for surface in model.getSurfaces():
        partner = surface.adjacentSurface()
        if not partner.is_initialized() or partner.get().nameString() <= surface.nameString():
            continue  # each pair once; a surface can be its own partner
        sides = []
        for s in (surface, partner.get()):
            default, construction = _own(s)
            if construction is not None:
                sides.append((default, s.surfaceType() != "Floor", s.nameString(), s, construction))
        sides.sort(key=lambda x: x[:3])
        if not sides or (len(sides) == 2 and sides[0][0] == sides[1][0] and sides[0][4] != sides[1][4]):
            continue  # nothing to do, or two constructions chosen on purpose
        *_, first, own = sides[0]
        second = partner.get() if first.handle() == surface.handle() else surface
        key = str(own.handle())
        if key not in turned:
            layers, values = list(own.layers()), source_values(own)
            for place in ("sourceAfterLayer", "temperatureAfterLayer"):
                values[place] = values[place] and len(layers) - values[place]
            turned[key] = with_source(osm, model, layers[::-1], values)
            turned[key].setName(f"{own.nameString()} Reversed")
        first.setConstruction(own)
        second.setConstruction(turned[key])
