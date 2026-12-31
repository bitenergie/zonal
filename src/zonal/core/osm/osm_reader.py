"""Read an OpenStudio model (.osm) into plain dicts that the Blender importer turns into meshes.

Needs the `openstudio` python bindings (see `openstudio_env`) but no bpy. The result is JSON-serialisable:

    {"northAxis": float, "warnings": [...],
     "objects": [{"name", "kind", "space", "polygon": [[x, y, z], ...], "props": {extras key: value}}]}

`kind` is one of surface / subsurface / shading / partition; `props` uses the same keys as the export side
(`schema.NODE_KEYS`) so an imported scene exports back to an equivalent model. Polygons are in building
coordinates (space origin / relative north applied), in metres.
"""

from __future__ import annotations

import tempfile
import uuid
from collections import Counter
from pathlib import Path

import numpy as np

from .. import schema
from ..rooms.rebuild_core import gbxml_shells
from .gbxml_facing import correct_facing
from .gbxml_ground import correct_ground
from .gbxml_same_room import match_neighbours, same_room_surfaces

CONNECTIONS = (  # objects of an .idf that only join others
    "Branch",
    "BranchList",
    "NodeList",
    "ConnectorList",
    "Connector:Splitter",
    "Connector:Mixer",
    "OutdoorAir:Node",
    "OutdoorAir:NodeList",
    "ZoneHVAC:EquipmentConnections",
    "ZoneHVAC:EquipmentList",
)
_SURFACE_TYPES = {t.casefold(): t for t in schema.ALL_SURFACE_TYPES}
FAR_DISTANCE = 1000.0  # m from the origin in plan: Blender's 32 bit coordinates get inaccurate far away


def _opt(o):
    """OpenStudio Optional* -> value or None."""
    return o.get() if o is not None and o.is_initialized() else None


def _name(o) -> str:
    """Name of a model object or optional, "" if empty."""
    o = _opt(o)
    return o.nameString() if o is not None else ""


def _poly(tr, vertices) -> list[list[float]]:
    """Vertices as coordinate lists, transformed by `tr` when given."""
    return [[p.x(), p.y(), p.z()] for p in (tr * vertices if tr is not None else vertices)]


def _surface_type(text: str) -> str:
    """The type in our spelling; an .idf can have it in capitals."""
    return _SURFACE_TYPES.get(text.casefold(), text)


def _put(props: dict, key: str, value):
    """Set `props[key]` unless the value is empty."""
    if value not in ("", None):
        props[key] = value


def _construction_name(obj) -> str:
    """Name of the object's construction, "" if it has none or cannot have one."""
    try:
        return _name(obj.construction())
    except Exception:
        return ""


def space_props(sp) -> dict:
    """The space level custom properties (space, zone, air loops, space type, story, unit, construction set)."""
    props: dict = {"spaceName": sp.nameString()}
    _put(props, "thermalZoneName", _name(sp.thermalZone()))
    zone = _opt(sp.thermalZone())
    if zone is not None:  # air loops serve the zone; the Blender side stores them on the zone
        loops = [a.nameString() for a in zone.airLoopHVACs()]
        if loops:
            props["airLoopHVACNames"] = {str(i): n for i, n in enumerate(loops)}
    _put(props, "spaceTypeName", _name(sp.spaceType()))
    _put(props, "buildingStoryName", _name(sp.buildingStory()))
    _put(props, "buildingUnitName", _name(sp.buildingUnit()))
    _put(props, "constructionSetName", _name(sp.defaultConstructionSet()))
    return props


_MATERIAL_KINDS = ("Blind", "Shade", "Screen", "DaylightRedirectionDevice")


def shading_control_def(c) -> dict:
    """The OpenStudio ShadingControl as plain data (rebuilt by `osm_builder`): type, control, setpoints, material."""
    d: dict = {
        "shadingType": c.shadingType(),
        "shadingControlType": c.shadingControlType(),
        "glareControlIsActive": bool(c.glareControlIsActive()),
        "multipleSurfaceControlType": c.multipleSurfaceControlType(),
    }
    for key, getter in (("setpoint", c.setpoint), ("setpoint2", c.setpoint2)):
        value = _opt(getter()) if hasattr(getter(), "is_initialized") else getter()
        if value is not None:
            d[key] = float(value)
    slat = c.typeofSlatAngleControlforBlinds()
    if slat:
        d["slatAngleControl"] = slat
    mat = _opt(c.shadingMaterial())
    if mat is not None:
        kind = next((k for k in _MATERIAL_KINDS if getattr(mat, f"to_{k}")().is_initialized()), "")
        if kind:
            d["material"] = {"kind": kind, "name": mat.nameString()}
    cons = _opt(c.construction())
    if cons is not None:
        d["constructionName"] = cons.nameString()
    return d


def read_daylighting(model) -> tuple[list[dict], dict[str, dict]]:
    """(daylighting objects, zone name -> daylighting links and fractions), see `daylighting`."""
    from ..inspector import inspector_import, inspector_schema
    from . import daylighting

    objects = []
    for tname in daylighting.TYPES:
        for obj in getattr(model, f"get{tname}s")():
            space = _opt(obj.space())
            if space is None:
                continue
            local = daylighting.pose_matrix(*daylighting.local_pose(obj, tname))
            d = {
                "type": tname,
                "name": obj.nameString(),
                "space": space.nameString(),
                "matrix": (daylighting.transformation_matrix(space.transformation()) @ local).tolist(),
                "fields": inspector_import.object_fields(obj, inspector_schema.TYPES[tname]),
            }
            if tname == daylighting.MAP:
                d["size"] = [obj.xLength(), obj.yLength()]
            objects.append(d)
    zones: dict[str, dict] = {}
    for tz in _by_name(model.getThermalZones()):
        links = {}
        for key in daylighting.ZONE_LINKS:
            if name := _name(getattr(tz, key)()):
                links[key] = name
        if links:
            links["primaryDaylightingFraction"] = tz.fractionofZoneControlledbyPrimaryDaylightingControl()
            links["secondaryDaylightingFraction"] = tz.fractionofZoneControlledbySecondaryDaylightingControl()
            zones[tz.nameString()] = links
    return objects, zones


def center_far_model(data: dict, limit: float = FAR_DISTANCE) -> tuple[float, float] | None:
    """Move a `read_model` dictionary to the origin in plan if its centre is more than `limit` metres away.

    The centre is that of the bounding box of the spaces (of everything without spaces). Heights are kept and the
    move is in whole metres. Changes `data` in place.

    Returns:
        The (x, y) that was subtracted, None if the model was not moved.
    """
    objects = data["objects"]
    points = [p for o in objects if o["space"] for p in o["polygon"]] or [p for o in objects for p in o["polygon"]]
    if not points:
        return None
    xy = np.asarray(points, dtype=np.float64)[:, :2]
    cx, cy = (xy.min(axis=0) + xy.max(axis=0)) / 2
    if np.hypot(cx, cy) <= limit:
        return None
    dx, dy = float(round(cx)), float(round(cy))

    def moved(polygon):
        return [[x - dx, y - dy, z] for x, y, z in polygon]

    for o in objects:
        o["polygon"] = moved(o["polygon"])
    for shell in data.get("shells", {}).values():
        shell["faces"] = [moved(f) for f in shell["faces"]]
    for d in data.get("daylighting", []):
        d["matrix"][0][3] -= dx
        d["matrix"][1][3] -= dy
    return dx, dy


def model_text(model) -> str:
    """The whole model as .osm text."""
    file = model.toIdfFile()
    version = file.versionObject()
    first = [version.get()] if version.is_initialized() else []
    return "\n".join(str(o) for o in (*first, *(o for o in file.objects() if o.iddObject().name() != "OS:Version")))


def not_read(objects) -> list[str]:
    """What the EnergyPlus reader of OpenStudio leaves out without a word."""
    found = Counter(o.iddObject().name() for o in objects)
    for name in ("Version", *CONNECTIONS):
        found.pop(name, None)
    if not found:
        return []
    names = ", ".join(f"{name} ({n})" for name, n in found.most_common())
    return [f"OpenStudio cannot read {sum(found.values())} objects of the .idf, they are left out: {names}"]


def read_osm(path, hvac: bool = False) -> dict:
    """Load an .osm file (upgrading older versions) and return the `read_model` dictionary.

    With `hvac` its key `hvac` has the systems of the model (`core.hvac.reader.Reading`).

    Raises:
        RuntimeError: The file is not a loadable OpenStudio model.
    """
    import openstudio

    loaded = openstudio.osversion.VersionTranslator().loadModel(openstudio.path(str(path)))
    if not loaded.is_initialized():
        raise RuntimeError(f"could not load '{path}' as an OpenStudio model")
    out = read_model(loaded.get())
    out["text"] = model_text(loaded.get())
    if hvac:
        from ..hvac.reader import read_systems

        out["hvac"] = read_systems(openstudio, loaded.get(), f"{uuid.uuid4().hex[:8]}-")
    return out


def read_gbxml(path) -> dict:
    """gbXML -> same dict as `read_osm`, through OpenStudio's gbXML reverse translator."""
    import openstudio

    rt = openstudio.gbxml.GbXMLReverseTranslator()
    loaded = rt.loadModel(openstudio.path(str(path)))
    if not loaded.is_initialized():
        errs = "; ".join(e.logMessage() for e in rt.errors())
        raise RuntimeError(f"could not load '{path}' as gbXML" + (f": {errs}" if errs else ""))
    out = read_model(loaded.get())
    out["warnings"] = [w.logMessage() for w in rt.warnings()] + out["warnings"]
    out["shells"] = gbxml_shells(path)  # not part of the model: for "Rebuild Rooms"
    notes = correct_ground(path, out["objects"]) + correct_facing(out["shells"], out["objects"])
    added, same = same_room_surfaces(path, out["shells"], out["objects"])
    out["objects"] += added
    if added:
        same[1:1] = match_neighbours(out["objects"])
    out["warnings"] = notes + same + out["warnings"]
    return out


def read_idf(path, keep: bool = False) -> dict:
    """EnergyPlus .idf -> same dict as `read_osm`, through OpenStudio's EnergyPlus reverse translator.

    With `keep` its key `idf` has what OpenStudio loses, for the next .idf export (`kept_idf.Loss`).
    """
    import openstudio

    from . import idf_repair, kept_idf

    rt, taken, source = openstudio.energyplus.ReverseTranslator(), [], str(path)
    load = lambda: openstudio.IdfFile.load(openstudio.path(str(path)), openstudio.IddFileType("EnergyPlus"))
    original, readable = load(), load()
    with tempfile.TemporaryDirectory() as tmp:
        if readable.is_initialized():
            readable = readable.get()  # each `get` is another copy
            taken = kept_idf.without_unreadable(openstudio, readable)
            source = str(Path(tmp) / "read.idf")
            readable.save(openstudio.path(source), True)
        loaded = rt.loadModel(openstudio.path(source))
    if not loaded.is_initialized():
        errs = "; ".join(e.logMessage() for e in rt.errors())
        raise RuntimeError(f"could not load '{path}' as an IDF" + (f": {errs}" if errs else ""))
    if original.is_initialized():
        idf_repair.repair(original.get(), loaded.get())
    out = read_model(loaded.get())
    out["text"] = model_text(loaded.get())
    notes = not_read([*rt.untranslatedIdfObjects(), *taken])
    if keep:
        out["idf"], notes = _what_is_lost(path, original, rt, loaded.get(), notes)
    out["warnings"] = notes + [w.logMessage() for w in rt.warnings()] + out["warnings"]
    return out


def _what_is_lost(path, file, translator, model, notes: list[str]) -> tuple[str, list[str]]:
    """The loss of an .idf as text, and the messages about it; `notes` are those without keeping anything."""
    import openstudio

    from . import kept_idf

    now, version = openstudio.energyPlusVersion(), openstudio.IdfFile.loadVersionOnly(openstudio.path(str(path)))
    if not version.is_initialized() or not file.is_initialized() or not now.startswith(version.get().str()):
        if notes:
            found = version.get().str() if version.is_initialized() else "?"
            notes = [*notes, f"To keep them, convert the file from EnergyPlus {found} to {now} (IDFVersionUpdater)"]
        return "", notes
    back = openstudio.energyplus.ForwardTranslator().translateModel(model)
    loss = kept_idf.lost(openstudio, file.get(), translator.untranslatedIdfObjects(), back)
    loss.setpoints = kept_idf.setpoints(model)
    if loss.objects:
        n = len(loss.objects)
        notes = [f"OpenStudio cannot represent {n} objects of the .idf: they come back when you export an .idf"]
    return loss.dumps(), notes


def read_sdd(path) -> dict:
    """SDD (California Title 24 Simulation Data Dictionary) -> same dict as `read_osm`, via OpenStudio's SDD translator."""
    import openstudio

    rt = openstudio.sdd.SddReverseTranslator()
    loaded = rt.loadModel(openstudio.path(str(path)))
    if not loaded.is_initialized():
        errs = "; ".join(e.logMessage() for e in rt.errors())
        raise RuntimeError(f"could not load '{path}' as SDD" + (f": {errs}" if errs else ""))
    out = read_model(loaded.get())
    out["warnings"] = [w.logMessage() for w in rt.warnings()] + out["warnings"]
    return out


def idf_to_osm_file(idf_path, osm_path) -> list[str]:
    """Translate an EnergyPlus .idf to an .osm file (e.g. to use its constructions / schedules as a template).

    Returns the translator warnings; raises RuntimeError when the file cannot be read or written.
    """
    import openstudio

    rt = openstudio.energyplus.ReverseTranslator()
    loaded = rt.loadModel(openstudio.path(str(idf_path)))
    if not loaded.is_initialized():
        errs = "; ".join(e.logMessage() for e in rt.errors())
        raise RuntimeError(f"could not load '{idf_path}' as an IDF" + (f": {errs}" if errs else ""))
    if not loaded.get().save(openstudio.path(str(osm_path)), True):
        raise RuntimeError(f"could not write '{osm_path}'")
    return [w.logMessage() for w in rt.warnings()]


def _by_name(objects) -> list:
    """OpenStudio returns objects by handle, which is random after a translation; later steps depend on the order."""
    return sorted(objects, key=lambda o: o.nameString())


def read_model(model) -> dict:
    """Convert a model into plain data for the Blender mesh builder.
    Returns:
        A dict with `objects` (one entry per surface, sub surface, shading surface and partition: name, kind, space,
            world polygon, custom properties), `northAxis`, `shadingControls`, `daylighting`, `zoneDaylighting` and
            `warnings`.
    """
    out: dict = {"northAxis": model.getBuilding().northAxis(), "warnings": [], "objects": [], "shadingControls": {}}
    objects = out["objects"]
    out["daylighting"], out["zoneDaylighting"] = read_daylighting(model)

    for sp in _by_name(model.getSpaces()):
        tr = sp.transformation()
        base = space_props(sp)
        for s in _by_name(sp.surfaces()):
            props = dict(base)
            props["surfaceType"] = _surface_type(s.surfaceType())
            _put(props, "constructionName", _construction_name(s))
            props["outsideBoundaryCondition"] = s.outsideBoundaryCondition()
            _put(props, "outsideBoundaryConditionObjectName", _name(s.adjacentSurface()))
            props["sunExposure"] = s.sunExposure()
            props["windExposure"] = s.windExposure()
            objects.append(
                {
                    "name": s.nameString(),
                    "kind": "surface",
                    "space": sp.nameString(),
                    "polygon": _poly(tr, s.vertices()),
                    "props": props,
                }
            )
            for ss in _by_name(s.subSurfaces()):
                sprops = dict(base)
                sprops["surfaceType"] = _surface_type(ss.subSurfaceType())
                sprops["surfaceName"] = s.nameString()
                sprops["subSurfaceName"] = ss.nameString()
                _put(sprops, "constructionName", _construction_name(ss))
                _put(sprops, "outsideBoundaryConditionObjectName", _name(ss.adjacentSubSurface()))
                controls = list(ss.shadingControls())
                if controls:
                    sprops["shadingControlName"] = controls[0].nameString()
                    out["shadingControls"].setdefault(controls[0].nameString(), shading_control_def(controls[0]))
                    if len(controls) > 1:
                        out["warnings"].append(
                            f"{ss.nameString()}: only the first of {len(controls)} shading controls is kept"
                        )
                objects.append(
                    {
                        "name": ss.nameString(),
                        "kind": "subsurface",
                        "space": sp.nameString(),
                        "polygon": _poly(tr, ss.vertices()),
                        "props": sprops,
                    }
                )
        for g in _by_name(sp.interiorPartitionSurfaceGroups()):
            gtr = g.buildingTransformation()
            for p in _by_name(g.interiorPartitionSurfaces()):
                pprops = dict(base)
                pprops["surfaceType"] = "InteriorPartitionSurface"
                _put(pprops, "constructionName", _construction_name(p))
                objects.append(
                    {
                        "name": p.nameString(),
                        "kind": "partition",
                        "space": sp.nameString(),
                        "polygon": _poly(gtr, p.vertices()),
                        "props": pprops,
                    }
                )

    for c in _by_name(model.getShadingControls()):  # including controls not assigned to any sub surface
        out["shadingControls"].setdefault(c.nameString(), shading_control_def(c))

    for g in _by_name(model.getShadingSurfaceGroups()):
        gtype = g.shadingSurfaceType()  # Site / Building / Space
        space = _opt(g.space())
        # building coordinates: a space group includes its space's placement, site/building groups only their own
        gtr = g.buildingTransformation() if space is not None else g.transformation()
        for sh in _by_name(g.shadingSurfaces()):
            props = {"surfaceType": f"{gtype}Shading", "shadingName": sh.nameString()}
            if space is not None:
                props["spaceName"] = space.nameString()
            _put(props, "constructionName", _construction_name(sh))
            _put(props, "transmittanceScheduleName", _name(sh.transmittanceSchedule()))
            objects.append(
                {
                    "name": sh.nameString(),
                    "kind": "shading",
                    "space": space.nameString() if space else "",
                    "polygon": _poly(gtr, sh.vertices()),
                    "props": props,
                }
            )
    return out
