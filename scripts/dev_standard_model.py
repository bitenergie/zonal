"""Developer start-up with a standard test model: like `dev_reload.py`, plus a floor-plan building with Swiss constructions.

Usage:
    blender --factory-startup --python scripts/dev_standard_model.py
    blender --factory-startup --python scripts/dev_standard_model.py -- --plan l --floors 3 --wwr 0.4
    blender --factory-startup --python scripts/dev_standard_model.py -- --set length=60 --set width=15
    blender -b --factory-startup --python scripts/dev_standard_model.py -- --export C:\\tmp\\standard.osm

What it does
- Starts the add-on from src/ with auto-reload (runs `dev_reload.py`).
- Builds the building with a `user_scripts/shapes/floor_plans.py` script (perimeter / core zoning, one story per
  floor), intersects + matches the surfaces, puts windows on the exterior walls (window-to-wall ratio, sill 0.8 m)
  and gives every space its own thermal zone. The result is imported into the scene (one collection per space).
- Writes the Swiss template `dist/standard_model/swiss_template.osm` (materials, constructions, construction set)
  and makes it the scene template. The construction set is the Building's default construction set.
- Inspector store: constant setpoint schedules (heating 21 °C, cooling 26 °C) and every thermal zone with ideal air
  loads + a dual setpoint thermostat using them.

Constructions (U incl. surface resistances Rsi/Rse per SIA 180 / EN ISO 6946; insulation thickness is solved for U):
    Opaque against outdoors (walls, roof, exposed floor)   0.17 W/(m²K)   Flumroc B135: plaster, 200 mm concrete,
                                                                          Flumroc Dämmplatte 3, ventilated cladding
    Opaque against ground (floor, wall)                    0.25 W/(m²K)
    Interior wall (plain brick, plastered)                 1.70 W/(m²K)
    Interior slab                                          0.70 W/(m²K)
    Window (simple glazing)                                1.00 W/(m²K)
The ventilated cavity and the cladding of B135 are left out (EN ISO 6946: Rse = Rsi for well-ventilated layers, which
is also how Flumroc computes its table; λ of Dämmplatte 3 = 0.033 W/(mK) reproduces that table).
"""

from __future__ import annotations

import argparse
import runpy
import sys
from pathlib import Path

import bpy

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent

PLANS = {
    "rect": "RectangularFloorPlan",
    "l": "LShapeFloorPlan",
    "t": "TShapeFloorPlan",
    "u": "UShapeFloorPlan",
    "h": "HShapeFloorPlan",
    "courtyard": "CourtyardFloorPlan",
}

HEATING_C, COOLING_C = 21.0, 26.0
HEATING_SCHEDULE = "CH Heating Setpoint 21C"
COOLING_SCHEDULE = "CH Cooling Setpoint 26C"
CONSTRUCTION_SET = "CH Standard SIA 380-1"

# name: (conductivity W/(mK), density kg/m³, specific heat J/(kgK), roughness)
MATERIALS = {
    "CH Innenputz": (0.70, 1400, 1000, "Smooth"),
    "CH Beton armiert": (2.30, 2400, 1000, "MediumRough"),
    "CH Zementestrich": (1.40, 2000, 1080, "MediumRough"),
    "CH Backstein": (0.44, 1100, 900, "Rough"),
    "CH Flumroc Daemmplatte 3": (0.033, 60, 1030, "MediumRough"),
    "CH Trittschalldaemmung": (0.035, 100, 1030, "MediumRough"),
    "CH XPS": (0.035, 35, 1450, "MediumRough"),
}

# name: (target U, Rsi + Rse, layers outside -> inside as (material, thickness m); thickness None = solved for U)
CONSTRUCTIONS = {
    "CH Aussenwand B135": (
        0.17,
        0.13 + 0.13,  # ventilated cladding: Rse = Rsi (Flumroc / EN ISO 6946)
        [("CH Flumroc Daemmplatte 3", None), ("CH Beton armiert", 0.200), ("CH Innenputz", 0.015)],
    ),
    "CH Dach": (
        0.17,
        0.10 + 0.04,
        [("CH Flumroc Daemmplatte 3", None), ("CH Beton armiert", 0.250), ("CH Innenputz", 0.010)],
    ),
    "CH Boden gegen aussen": (
        0.17,
        0.17 + 0.04,
        [("CH Flumroc Daemmplatte 3", None), ("CH Beton armiert", 0.250), ("CH Zementestrich", 0.080)],
    ),
    "CH Boden gegen Erdreich": (
        0.25,
        0.17 + 0.0,
        [("CH XPS", None), ("CH Beton armiert", 0.250), ("CH Zementestrich", 0.080)],
    ),
    "CH Wand gegen Erdreich": (
        0.25,
        0.13 + 0.0,
        [("CH XPS", None), ("CH Beton armiert", 0.250), ("CH Innenputz", 0.015)],
    ),
    "CH Innenwand Backstein": (  # symmetric, so the two sides of a matched wall are identical
        1.70,
        0.13 + 0.13,
        [("CH Innenputz", 0.010), ("CH Backstein", None), ("CH Innenputz", 0.010)],  # plain brick, thickness solved
    ),
    "CH Geschossdecke": (  # as a floor: outside = the ceiling of the space below
        0.70,
        0.13 + 0.13,
        [
            ("CH Innenputz", 0.010),
            ("CH Beton armiert", 0.250),
            ("CH Trittschalldaemmung", None),
            ("CH Zementestrich", 0.080),
        ],
    ),
}
WINDOW = ("CH Fenster", 1.0, 0.50, 0.70)  # name, U, SHGC, visible transmittance


def _parse_args():
    """Options after `--` on the Blender command line."""
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    p = argparse.ArgumentParser(prog="dev_standard_model.py")
    p.add_argument("--plan", default="rect", choices=sorted(PLANS), help="floor plan shape")
    p.add_argument("--floors", type=int, default=2, help="number of floors")
    p.add_argument("--wwr", type=float, default=0.4, help="window-to-wall ratio of the exterior walls (0 = none)")
    p.add_argument("--set", action="append", default=[], metavar="KEY=VALUE", help="floor plan argument override")
    p.add_argument("--export", default="", help="export the scene to this .osm (e.g. with -b)")
    return p.parse_args(argv)


def _solve_layers(u: float, films: float, layers):
    """Layers with the missing insulation thickness solved so that the construction reaches `u` (rounded to mm)."""
    known = sum(t / MATERIALS[m][0] for m, t in layers if t is not None)
    out = []
    for m, t in layers:
        if t is None:
            t = round(MATERIALS[m][0] * (1.0 / u - films - known), 3)
            if t <= 0:
                raise ValueError(f"{m}: U = {u} is reached without insulation")
        out.append((m, t))
    return out


def u_value(films: float, layers) -> float:
    """U-value incl. surface resistances."""
    return 1.0 / (films + sum(t / MATERIALS[m][0] for m, t in layers))


def build_template(path: Path) -> dict[str, float]:
    """Write the Swiss materials / constructions / construction set as an .osm; returns construction name -> U."""
    import openstudio

    osm = openstudio.model
    model = osm.Model()
    cons, report, materials = {}, {}, {}
    for cname, (u, films, layers) in CONSTRUCTIONS.items():
        layers = _solve_layers(u, films, layers)
        mats = openstudio.model.MaterialVector()
        for m, t in layers:
            key = f"{m} {round(t * 1000)}mm"
            if key not in materials:  # shared, so a symmetric layer order is recognised as symmetric
                k, rho, cp, rough = MATERIALS[m]
                materials[key] = osm.StandardOpaqueMaterial(model, rough, t, k, rho, cp)
                materials[key].setName(key)
            mats.append(materials[key])
        c = osm.Construction(model)
        c.setName(cname)
        c.setLayers(mats)
        cons[cname] = c
        report[cname] = u_value(films, layers)
    name, u, shgc, vt = WINDOW
    glazing = osm.SimpleGlazing(model, u, shgc)
    glazing.setName(f"{name} Glazing")
    glazing.setVisibleTransmittance(vt)
    win = osm.Construction(model)
    win.setName(name)
    win.setLayers(openstudio.model.MaterialVector([glazing]))
    report[name] = u
    ceiling = cons["CH Geschossdecke"].reverseConstruction()
    ceiling.setName("CH Geschossdecke Reversed")

    def surfaces(label, wall, floor, roof):
        s = osm.DefaultSurfaceConstructions(model)
        s.setName(label)
        s.setWallConstruction(wall)
        s.setFloorConstruction(floor)
        s.setRoofCeilingConstruction(roof)
        return s

    cset = osm.DefaultConstructionSet(model)
    cset.setName(CONSTRUCTION_SET)
    cset.setDefaultExteriorSurfaceConstructions(
        surfaces("CH Exterior", cons["CH Aussenwand B135"], cons["CH Boden gegen aussen"], cons["CH Dach"])
    )
    cset.setDefaultInteriorSurfaceConstructions(
        surfaces("CH Interior", cons["CH Innenwand Backstein"], cons["CH Geschossdecke"], ceiling)
    )
    cset.setDefaultGroundContactSurfaceConstructions(
        surfaces(
            "CH Ground",
            cons["CH Wand gegen Erdreich"],
            cons["CH Boden gegen Erdreich"],
            cons["CH Boden gegen Erdreich"],
        )
    )
    sub = osm.DefaultSubSurfaceConstructions(model)
    sub.setName("CH Sub Surfaces")
    for setter in (
        "setFixedWindowConstruction",
        "setOperableWindowConstruction",
        "setGlassDoorConstruction",
        "setSkylightConstruction",
    ):
        getattr(sub, setter)(win)
    sub.setDoorConstruction(cons["CH Aussenwand B135"])
    cset.setDefaultExteriorSubSurfaceConstructions(sub)
    cset.setInteriorPartitionConstruction(cons["CH Innenwand Backstein"])
    path.parent.mkdir(parents=True, exist_ok=True)
    if not model.save(openstudio.path(str(path)), True):
        raise RuntimeError(f"Could not write {path}")
    return report


def build_geometry(opts):
    """The floor plan model: spaces, intersected + matched surfaces, windows and one thermal zone per space."""
    import openstudio

    from zonal.core.scripts_core import ScriptContext
    from zonal.user_scripts.shapes import floor_plans

    script = getattr(floor_plans, PLANS[opts.plan])()
    args = {"num_floors": float(opts.floors)}
    for kv in opts.set:
        key, _, value = kv.partition("=")
        args[key.strip()] = float(value)
    model = openstudio.model.Model()
    ctx = ScriptContext()
    if not script.execute(model, args, ctx):
        raise RuntimeError("; ".join(m.text for m in ctx.messages))
    spaces = openstudio.model.SpaceVector(list(model.getSpaces()))
    openstudio.model.intersectSurfaces(spaces)
    openstudio.model.matchSurfaces(spaces)
    if opts.wwr > 0:
        for s in model.getSurfaces():
            if s.surfaceType() == "Wall" and s.outsideBoundaryCondition() == "Outdoors":
                s.setWindowToWallRatio(opts.wwr, 0.8, True)
    for sp in spaces:
        tz = openstudio.model.ThermalZone(model)
        tz.setName(f"{sp.nameString()} Zone")
        sp.setThermalZone(tz)
    return model, script.name


def fill_store(scene, zones):
    """Building construction set, setpoint schedules and ideal air loads of every zone in the Inspector store."""
    from zonal.blender.panels.inspector import ensure_item
    from zonal.core.inspector import inspector_schema, schedule_rules

    ensure_item(scene, "Building", inspector_schema.BUILDING_NAME).defaultConstructionSet = CONSTRUCTION_SET
    limits = {"name": "Temperature", "lower": -60.0, "upper": 200.0, "numeric": "Continuous", "unit": "Temperature"}
    for name, value in ((HEATING_SCHEDULE, HEATING_C), (COOLING_SCHEDULE, COOLING_C)):
        item = ensure_item(scene, "ScheduleConstant", name)
        item.scheduleValue = value
        item.dayProfiles = schedule_rules.dumps_days({"limits": limits})
    for zone in sorted(zones):
        item = ensure_item(scene, "ThermalZone", zone)
        item.idealAirLoads = True
        item.heatingSetpoint = HEATING_SCHEDULE
        item.coolingSetpoint = COOLING_SCHEDULE


def main():
    """Start the dev add-on, then build and import the standard model."""
    opts = _parse_args()
    runpy.run_path(str(HERE / "dev_reload.py"))  # registers the add-on from src/ and starts the watcher

    from zonal.blender.io.importers import build_scene
    from zonal.core.osm.osm_reader import read_model

    for ob in [o for o in bpy.data.objects if o.name in ("Cube",)]:
        bpy.data.objects.remove(ob, do_unlink=True)
    scene = bpy.context.scene
    template = ROOT / "dist" / "standard_model" / "swiss_template.osm"
    u_values = build_template(template)
    scene.zonal.template_path = str(template)

    model, plan_name = build_geometry(opts)
    data = read_model(model)
    scale = 1.0 / (scene.unit_settings.scale_length or 1.0)
    counts = build_scene(bpy.context, data, scale, plan_name.removeprefix("Set "))
    fill_store(scene, [z.nameString() for z in model.getThermalZones()])

    print(f"[zonal-dev] standard model: {', '.join(f'{n} {k}' for k, n in counts.items())}")
    print(f"[zonal-dev] template {template}")
    for name, u in u_values.items():
        print(f"[zonal-dev]   {name:<28} U = {u:.3f} W/(m2K)")
    if opts.export:
        res = bpy.ops.export_scene.openstudio_osm(filepath=opts.export)
        print(f"[zonal-dev] export {opts.export}: {res}")


main()
