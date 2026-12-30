"""Write `src/zonal/core/hvac/catalog.json` from the installed openstudio wheel and `overrides.py`.

    uv run python scripts/hvac_catalog.py           # write the file
    uv run python scripts/hvac_catalog.py --check   # only tell whether it is up to date

Fields come from the setters of the Python classes, enriched with the IDD. Defaults are read from new objects, and the
places a component accepts are found by trying them.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from zonal.core.hvac import catalog as C
from zonal.core.hvac import factory
from zonal.core.hvac import overrides as O
from zonal.core.inspector.inspector_schema import AUTOCALC, BOOL, ENUM, FLOAT, INT, REF, STRING
from zonal.core.osm import openstudio_env

UNITS = {
    "C": "°C",
    "deltaC": "K",
    "dimensionless": "",
    "m3": "m³",
    "m3/s": "m³/s",
    "m3/s-m2": "m³/s·m²",
    "m3/s-W": "m³/s·W",
    "W/m2": "W/m²",
    "J/m3-K": "J/m³·K",
    "m2/m": "m²/m",
    "W/m-K": "W/m·K",
    "m3/s-person": "m³/s·person",
    "W/(m3/s)": "W/(m³/s)",
    "W-s/m3-Pa": "W·s/m³·Pa",
    "kg-H2O/kg-Air": "kg/kg",
    "kg-H2O/kg-air": "kg/kg",
    "kgWater/kgDryAir": "kg/kg",
    "rev/min": "1/min",
    "cycles/hr": "1/h",
    "percent": "%",
    "percent/K": "%/K",
}
BASE_ROLES = (  # first match wins
    ("Loop", C.LOOP),
    ("SetpointManager", C.SETPOINT),
    ("AvailabilityManager", C.MANAGER),
    ("PlantEquipmentOperationRangeBasedScheme", C.SCHEME),
    ("ZoneHVACComponent", C.ZONE_EQUIPMENT),
    ("WaterToAirComponent", C.WATER_AIR),
    ("WaterToWaterComponent", C.WATER_WATER),
    ("AirToAirComponent", C.AIR_AIR),
    ("StraightComponent", C.STRAIGHT),
    ("HVACComponent", C.STRAIGHT),  # coils that exist only built in
)
REFS = {
    "ScheduleNames": "schedule",
    "UnivariateFunctions": "curve",
    "BivariateFunctions": "curve",
    "QuadvariateFunctions": "curve",
    "QuintvariateFunctions": "curve",
    "ThermalZoneNames": "zone",
}


class CatalogError(Exception):
    """Something needs a decision in `overrides.py`."""


def clean(text: str) -> str:
    """Letters and digits only, so setter and IDD names can be compared."""
    return re.sub("[^a-z0-9]", "", text.lower())


def value(optional):
    """Content of a boost optional or None."""
    return optional.get() if optional.is_initialized() else None


def new_object(openstudio, name):
    """A fresh object of the type, with its owner if it needs one. Returns (object, things to keep alive)."""
    osm = openstudio.model
    model = osm.Model()
    if not O.TYPES[name].owners:
        return factory.create(openstudio, model, name), (model,)
    owner_name = O.TYPES[name].owners[0]
    if owner_name in O.TYPES:
        owner = factory.create(openstudio, model, owner_name)
    else:
        owner = getattr(osm, owner_name)(model)
    if name == "ControllerWaterCoil":  # exists only on a plant
        osm.PlantLoop(model).addDemandBranchForComponent(owner)
    return factory.owned(owner, name, openstudio), (model, owner)


def role(openstudio, name) -> str:
    """Kind of node, from the base class."""
    if O.TYPES[name].owners:
        return C.OWNED
    if name.startswith("AirTerminal"):
        return C.TERMINAL
    if name.endswith("Plenum"):
        return C.PLENUM
    if name == "AirLoopHVACOutdoorAirSystem":
        return C.OUTDOOR_AIR
    if name.startswith("AirLoopHVACUnitary"):
        return C.UNITARY
    if name.startswith("AirConditioner"):
        return C.OUTDOOR_UNIT
    bases = {b.__name__ for b in getattr(openstudio.model, name).__mro__}
    return next(r for b, r in BASE_ROLES if b in bases)


def places(openstudio, name) -> list[str]:
    """Where OpenStudio accepts the component, found by trying."""
    osm = openstudio.model

    def air(model):
        return osm.AirLoopHVAC(model)

    def outdoor(model):
        system = osm.AirLoopHVACOutdoorAirSystem(model, osm.ControllerOutdoorAir(model))
        system.addToNode(air(model).supplyOutletNode())
        return system

    nodes = {
        C.AIR_SUPPLY: lambda m: air(m).supplyOutletNode(),
        C.PLANT_SUPPLY: lambda m: osm.PlantLoop(m).supplyOutletNode(),
        C.PLANT_DEMAND: lambda m: osm.PlantLoop(m).demandInletNode(),
        C.OUTDOOR_STREAM: lambda m: outdoor(m).outboardOANode().get(),
        C.RELIEF_STREAM: lambda m: outdoor(m).outboardReliefNode().get(),
    }
    found = []
    if role(openstudio, name) == C.PLENUM:  # needs a zone on each side
        return [C.AIR_DEMAND]
    if role(openstudio, name) == C.SCHEME:
        return [C.PLANT_CONTROLS]
    if role(openstudio, name) == C.MANAGER:
        for place, loop in ((C.AIR_CONTROLS, osm.AirLoopHVAC), (C.PLANT_CONTROLS, osm.PlantLoop)):
            model = osm.Model()
            if loop(model).addAvailabilityManager(factory.create(openstudio, model, name)):
                found.append(place)
        return [C.AIR_CONTROLS] if O.TYPES[name].supply_air_only else found
    if O.TYPES[name].supply_air_only:
        nodes = {C.AIR_SUPPLY: nodes[C.AIR_SUPPLY]}
    if C.is_dual_duct(name):  # OpenStudio logs an error for every other place
        nodes = {}
    for place, node in nodes.items():
        model = osm.Model()
        if factory.create(openstudio, model, name).addToNode(node(model)):
            found.append(place)
    if O.TYPES[name].supply_air_only:
        return found
    model = osm.Model()
    zone = osm.ThermalZone(model)
    part = factory.create(openstudio, model, name)
    if name.startswith("AirTerminal"):
        if osm.AirLoopHVAC(model, C.is_dual_duct(name)).addBranchForZone(zone, part):
            found.append(C.AIR_DEMAND)
    elif hasattr(part, "addToThermalZone") and part.addToThermalZone(zone):
        found.append(C.ZONE)
    return found


def part_slots(openstudio, name) -> list[dict]:
    """The part slots with every catalogue type OpenStudio accepts in them."""
    out = []
    for part in O.TYPES[name].parts:
        setter = "set" + part.key[0].upper() + part.key[1:]
        allowed = []
        for other, override in O.TYPES.items():
            named = other in part.types if part.types else other.startswith(("Coil", "Fan"))
            if not named or override.owners:
                continue
            model = openstudio.model.Model()
            candidate = factory.create(openstudio, model, other)
            try:
                if hasattr(getattr(openstudio.model, name), setter):
                    accepted = getattr(factory.create(openstudio, model, name), setter)(candidate)
                else:  # only the constructor takes it, which fails for a type missing in `Part.types`
                    accepted = factory.create(openstudio, model, name, {part.key: candidate})
            except TypeError:  # the argument type is narrower than HVACComponent
                accepted = False
            if accepted:
                allowed.append(other)
        out.append(
            dict(
                key=part.key,
                label=part.label,
                setter=setter,
                getter=part.getter or part.key,
                default=part.default,
                allowed=allowed,
            )
        )
        if part.optional:
            out[-1]["optional"] = True
    return out


def number(x: float):
    """Whole numbers without `.0`, to keep the file short."""
    return int(x) if x == int(x) else x


def curve_types(openstudio, problems: list, used: set) -> list[dict]:
    """The kinds of performance curves with their coefficients and limits. Tables are something else.

    The unit types are left out: EnergyPlus does not calculate with them.
    """
    osm = openstudio.model
    model, general, out = osm.Model(), set(dir(osm.ModelObject)), []
    for name in (n for n in dir(osm) if re.fullmatch(r"Curve[A-Z]\w+(?<!Vector)", n) and n not in O.SKIP_CURVES):
        curve = getattr(osm, name)(model)
        idd = curve.iddObject().nonextensibleFields()
        by_name = {clean(f.name()): i for i, f in enumerate(idd)}
        found = {}
        for setter in (s for s in dir(curve) if re.match("set[A-Z]", s) and s not in general and "UnitType" not in s):
            index = by_name.get(clean(re.sub(r"POW(?=\d)|TIMES", "", setter[3:])))
            if (name, setter) in O.SKIP:
                used.add((name, setter))
                continue
            if index is None:
                problems.append(f"{name} {setter}: no IDD field")
                continue
            f = found[index] = field(curve, index, idd[index], setter, [])
            for a, b in (("**2", "²"), ("**3", "³"), ("**4", "⁴"), ("*", "·")):
                f["label"] = f["label"].replace(a, b)
            f.pop("unit", None)  # `BasedOnField A2` or nothing
            if "default" not in f:  # a limit of the result that need not be there
                f.update(kind=AUTOCALC, auto=True, auto_setter="reset" + setter[3:])
        label = re.sub(r"(?<=[a-z])(?=[A-Z\d])", " ", name.removeprefix("Curve"))
        rows = [found[i] for i in sorted(found)]
        out.append(dict(name=name, label=label, group="", role=C.CURVE, variables=curve.numVariables(), fields=rows))
    return sorted(out, key=lambda t: t["variables"])


def curve_field(openstudio, obj, f: dict, lists, kinds: list[dict]) -> dict:
    """What a field for a curve needs besides: the kinds it accepts, found by trying, and the curve of a new object."""
    osm, model = openstudio.model, obj.model()
    found = getattr(obj, f["key"])()
    found = value(found) if hasattr(found, "is_initialized") else found
    own = {}
    if found is not None:
        name = "Curve" + found.iddObjectType().valueName().removeprefix("OS_Curve_")
        kind = C.from_dict(next(k for k in kinds if k["name"] == name))
        values = factory.curve_values(kind, getattr(found, f"to_{name}")().get())
        own = dict(curve=name, curve_values=[[k, number(v)] for k, v in values.items()])
    accepted = []
    for kind in kinds:
        curve = getattr(osm, kind["name"])(model)
        if not set(curve.iddObject().getField(1).get().properties().references) & set(lists):
            continue
        try:
            if getattr(obj, f["setter"])(curve) is not False:
                accepted.append(kind["name"])
        except TypeError:  # the method takes one kind only
            pass
    note = {"note": f.pop("note")} if "note" in f else {}
    return {**f, "curves": accepted, **own, **note}


def works(obj, index: int, auto: str) -> bool:
    """True if the autosize method has an effect."""
    getattr(obj, auto)()
    return (value(obj.getString(index)) or "").lower() in ("autosize", "autocalculate")


def field(obj, index: int, idd, setter: str, problems: list) -> dict | None:
    """One catalogue field from its IDD field and the value in a new object."""
    props = idd.properties()
    kind = props.type.valueName()
    key = setter[3].lower() + setter[4:]
    f = dict(key=key, label=re.sub(r" Name$", "", idd.name()), kind=STRING, setter=setter)
    text = value(obj.getString(index, True)) or ""
    choices = [k.name() for k in idd.keys()]
    if kind == "ObjectListType":
        refs = {REFS[x] for x in props.objectLists if x in REFS}
        if len(refs) != 1:
            problems.append(f"{obj.iddObject().name()} {setter}: refers to {list(props.objectLists)}")
            return None
        f.update(kind=REF, ref=refs.pop())
    elif kind == "ChoiceType" and {c.lower() for c in choices} in ({"yes", "no"}, {"true", "false"}):
        f["kind"] = BOOL
        if text:
            f["default"] = text.lower() in ("yes", "true")
    elif kind == "ChoiceType":
        f.update(kind=ENUM, choices=choices)
        if text:
            f["default"] = next((c for c in choices if c.lower() == text.lower()), text)
    elif kind in ("RealType", "IntegerType"):
        f["kind"] = FLOAT if kind == "RealType" else INT
        suffix = setter[3:]
        auto = next((a for a in ("autosize" + suffix, "autocalculate" + suffix) if hasattr(obj, a)), "")
        if auto and (type(obj).__name__, auto) not in O.NO_AUTOSIZE:
            if not works(obj, index, auto):
                problems.append(f"{type(obj).__name__} {auto}: has no effect")
            f.update(kind=AUTOCALC, auto_setter=auto, whole=True if kind == "IntegerType" else None)
        if (type(obj).__name__, setter) in O.NO_LIMIT:
            f.update(kind=AUTOCALC, auto_setter="reset" + suffix, auto=True)
        elif text.lower() in ("autosize", "autocalculate"):
            f["auto"] = True
        elif text:
            f["default"] = number(float(text))
        unit = value(props.units) or ""
        f["unit"] = UNITS.get(unit, unit)
        f["min"], f["max"] = (
            None if x is None else number(x) for x in (value(props.minBoundValue), value(props.maxBoundValue))
        )
    elif text:
        f["default"] = text
    f["note"] = " ".join(props.note.split())
    return {k: v for k, v in f.items() if v not in ("", None)}


def constants(obj, name: str, f: dict) -> dict:
    """The temperature a new object has where it needs a schedule; a setpoint manager takes that of its loop."""
    if f.get("ref") != "schedule" or name.startswith("SetpointManager"):
        return {}
    found = getattr(obj, f["key"])()
    found = value(found) if hasattr(found, "is_initialized") else found
    known = {a.name: a.value for a in O.TYPES[name].args if isinstance(a, O.Constant)}
    return {"constant": number(known[found.nameString()])} if found and found.nameString() in known else {}


def fields(openstudio, name, problems: list, used: set, curves: list[dict]) -> list[dict]:
    """All fields of a type in IDD order; settings without IDD field come last."""
    obj, _alive = new_object(openstudio, name)
    cls = getattr(openstudio.model, name)
    general = set(dir(openstudio.model.ModelObject))
    part_setters = {"set" + p.key[0].upper() + p.key[1:] for p in O.TYPES[name].parts}
    extra = O.EXTRA.get(name, ())
    done = part_setters | {e["setter"] for e in extra}
    idd = obj.iddObject().nonextensibleFields()
    by_name = {clean(f.name()): i for i, f in enumerate(idd)}
    found = {}
    for setter in (s for s in dir(cls) if re.match("set[A-Z]", s) and s not in general and s not in done):
        if O.SKIP_PATTERN.fullmatch(setter):
            continue
        skip = next((k for k in ((name, setter), ("*", setter)) if k in O.SKIP), None)
        if skip:
            used.add(skip)
            continue
        if (name, setter) in O.FIELDS:
            used.add((name, setter))
            index = by_name.get(clean(O.FIELDS[name, setter]))
        else:
            index = by_name.get(clean(setter[3:]), by_name.get(clean(setter[3:]) + "name"))
        if index is None:
            problems.append(f"{name} {setter}: no IDD field")
        elif made := field(obj, index, idd[index], setter, problems):
            made |= constants(obj, name, made)
            if made.get("ref") == "curve":
                made = curve_field(openstudio, obj, made, idd[index].properties().objectLists, curves)
            found[index] = made
    return [found[i] for i in sorted(found)] + [dict(e) for e in extra]


def generate(openstudio) -> dict:
    """The whole catalogue as plain data. Raises CatalogError if `overrides.py` needs an entry."""
    problems, used, out = [], set(), []
    log = openstudio.Logger.instance().standardOutLogger()
    log.setLogLevel(openstudio.Fatal)  # trying places and parts logs every refusal
    curves = curve_types(openstudio, problems, used)
    for name, o in O.TYPES.items():
        try:
            new_object(openstudio, name)
        except TypeError as e:
            wanted = [x.strip() for x in str(e).splitlines() if "Model const &" in x]
            problems.append(f"{name}: needs `args`, constructors are {wanted}")
            continue
        kind = role(openstudio, name)
        t = dict(name=name, label=o.label, group=o.group, role=kind)
        if kind not in (C.LOOP, C.OWNED):
            t["places"] = places(openstudio, name)
        if kind == C.SCHEME:
            obj, _alive = new_object(openstudio, name)
            t["limits"] = [number(obj.minimumLowerLimit()), number(obj.maximumUpperLimit())]
            t["unit"] = "W" if name.endswith("Load") else "%" if name.endswith("Humidity") else "°C"
        t["owners"], t["partners"], t["main"] = list(o.owners), [list(p) for p in o.partners], list(o.main)
        t["needs"] = list(o.needs)
        t["parts"] = part_slots(openstudio, name)
        t["fields"] = fields(openstudio, name, problems, used, curves)
        idd = openstudio.IddFactory.instance().getObject(getattr(openstudio.model, name).iddObjectType()).get()
        t["note"] = " ".join(idd.properties().memo.split())
        keys = {f["key"] for f in t["fields"]}
        problems += [
            f"{name}: main field {k} does not exist, there are {sorted(keys)}"
            for k in (*o.main, *o.needs)
            if k not in keys
        ]
        out.append({k: v for k, v in t.items() if v not in ("", [])})
        out[-1].setdefault("group", "")
    log.setLogLevel(openstudio.Warn)
    problems += [f"overrides.py: {k} is not needed" for k in [*O.SKIP, *O.FIELDS] if k not in used]
    if problems:
        raise CatalogError("\n".join(problems))
    return {"openstudio": openstudio.openStudioVersion(), "types": out, "curves": curves}


def dumps(data: dict) -> str:
    """JSON with one line per field, so a change of the wheel gives a readable diff."""

    def line(x):
        return json.dumps(x, ensure_ascii=False)

    def block(t):
        rows = [f"   {line(k)}: {line(v)}" for k, v in t.items() if k not in ("fields", "parts")]
        for k in ("parts", "fields"):
            if t.get(k):
                rows.append(f"   {line(k)}: [\n" + ",\n".join("    " + line(x) for x in t[k]) + "\n   ]")
        return "  {\n" + ",\n".join(rows) + "\n  }"

    lists = [f" {line(k)}: [\n" + ",\n".join(block(t) for t in data[k]) + "\n ]" for k in ("types", "curves")]
    return "{\n" + ",\n".join([f' "openstudio": {line(data["openstudio"])}', *lists]) + "\n}\n"


def main() -> int:
    """Write or check the file."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    try:
        text = dumps(generate(openstudio_env.load()))
    except CatalogError as e:
        print(e, file=sys.stderr)
        return 1
    if a.check:
        same = C.PATH.is_file() and C.PATH.read_text(encoding="utf-8") == text
        print("up to date" if same else "outdated: run scripts/hvac_catalog.py")
        return 0 if same else 1
    C.PATH.write_text(text, encoding="utf-8", newline="\n")
    print(f"{C.PATH}: {text.count(chr(10))} lines")
    return 0


if __name__ == "__main__":
    sys.exit(main())
