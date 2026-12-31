"""Corrects what OpenStudio reads wrong from an EnergyPlus .idf (3.11), by the values in the file."""

from __future__ import annotations

import re


def repair(file, model) -> None:
    """Correct a model that was read from `file` (an `IdfFile`)."""
    by_type: dict[str, list] = {}
    for o in file.objects():
        by_type.setdefault(o.iddObject().name(), []).append(o)
    _heat_sources(by_type, model)
    _outdoors(by_type, model)
    _perimeters(by_type, model)


def _text(o, index: int) -> str:
    value = o.getString(index)
    return value.get() if value.is_initialized() else ""


def _heat_sources(by_type: dict, model) -> None:
    """Every source is read as behind the first layer (the place is set before the layers).

    Such a construction is also made twice, and the surfaces get the copy "<name> 1".
    """
    constructions = {c.nameString().casefold(): c for c in model.getConstructionWithInternalSources()}
    named = {_text(o, 0).casefold() for o in by_type.get("Construction", ())}
    for o in by_type.get("ConstructionProperty:InternalHeatSource", ()) if constructions else ():
        name = _text(o, 1).casefold()
        construction = constructions.get(name)
        source, asked = o.getInt(2), o.getInt(3)
        if construction is None or not source.is_initialized():
            continue
        construction.setSourcePresentAfterLayerNumber(source.get())
        if asked.is_initialized():
            construction.setTemperatureCalculationRequestedAfterLayerNumber(asked.get())
        for other, copy in constructions.items():
            if other in named or not re.fullmatch(re.escape(name) + r" \d+", other):
                continue
            for surface in (*model.getSurfaces(), *model.getSubSurfaces()):
                used = surface.construction()
                if used.is_initialized() and used.get().handle() == copy.handle():
                    surface.setConstruction(construction)
            copy.remove()


def _outdoors(by_type: dict, model) -> None:
    """A surface outdoors that also names itself is read as adiabatic, and floors outdoors get sun."""
    surfaces = {s.nameString().casefold(): s for s in model.getSurfaces()}
    for o in by_type.get("BuildingSurface:Detailed", ()):
        surface = surfaces.get(_text(o, 0).casefold())
        if surface is None or _text(o, 5).casefold() != "outdoors":
            continue
        if surface.outsideBoundaryCondition() != "Outdoors":
            surface.setOutsideBoundaryCondition("Outdoors")
        for value, now, enter in (
            (_text(o, 7), surface.sunExposure, surface.setSunExposure),
            (_text(o, 8), surface.windExposure, surface.setWindExposure),
        ):
            if value and value.casefold() != now().casefold():
                enter(value)


def _perimeters(by_type: dict, model) -> None:
    """The exposed fraction of a foundation is not read at all: it has a random value."""
    fractions = {
        _text(o, 0).casefold(): o.getDouble(3) for o in by_type.get("SurfaceProperty:ExposedFoundationPerimeter", ())
    }
    for o in model.getSurfacePropertyExposedFoundationPerimeters() if fractions else ():
        fraction = fractions.get(o.surfaceName().casefold())
        if fraction is not None and fraction.is_initialized():
            o.setExposedPerimeterFraction(fraction.get())
