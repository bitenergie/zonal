"""Simulate one July week of an exported model, for the results picture of docs_showcase.py.

    uv run python scripts/docs/docs_showcase_sim.py <model.osm> <weather.epw> <energyplus.exe> <out dir>

Writes <out dir>/eplusout.sql with hourly zone temperatures and solar radiation on the outside surfaces. EnergyPlus
must be the version of the OpenStudio bindings (3.11 -> 25.2). Surfaces that EnergyPlus would refuse (no construction,
or a partner with another number of vertices) become adiabatic and are listed.
"""

import subprocess
import sys
from pathlib import Path

import openstudio

VARIABLES = ("Zone Mean Air Temperature", "Surface Outside Face Incident Solar Radiation Rate per Area")


def repair(model):
    """Make the surfaces adiabatic that EnergyPlus would stop at."""
    fallback = {
        s.surfaceType(): s.construction().get() for s in model.getSurfaces() if s.construction().is_initialized()
    }
    for s in model.getSurfaces():
        other = s.adjacentSurface()
        if s.construction().empty():
            s.setConstruction(fallback[s.surfaceType()])
        elif other.empty() or len(other.get().vertices()) == len(s.vertices()):
            continue
        print("made adiabatic:", s.nameString())
        for x in (s, *([other.get()] if other.is_initialized() else [])):
            for sub in x.subSurfaces():  # not allowed on adiabatic surfaces
                sub.remove()
            x.setOutsideBoundaryCondition("Adiabatic")


def main():
    """Prepare the model, translate it and run EnergyPlus."""
    osm, epw, exe, out = sys.argv[1:5]
    model = openstudio.model.Model.load(openstudio.path(osm)).get()
    repair(model)
    period = model.getRunPeriod()
    period.setBeginMonth(7)
    period.setBeginDayOfMonth(1)
    period.setEndMonth(7)
    period.setEndDayOfMonth(7)
    control = model.getSimulationControl()
    control.setRunSimulationforSizingPeriods(False)
    control.setRunSimulationforWeatherFileRunPeriods(True)
    for name in VARIABLES:
        openstudio.model.OutputVariable(name, model).setReportingFrequency("Hourly")
    idf = Path(out) / "in.idf"
    idf.parent.mkdir(parents=True, exist_ok=True)
    openstudio.energyplus.ForwardTranslator().translateModel(model).save(openstudio.path(str(idf)), True)
    subprocess.check_call([exe, "-w", epw, "-d", out, str(idf)])


if __name__ == "__main__":
    main()
