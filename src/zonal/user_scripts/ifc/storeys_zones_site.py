"""Building stories, thermal zones, north axis and site location of an IFC file, applied to the scene model.

The model's spaces are matched to the IfcSpaces by their shared names (`IfcData.space_names`); a space the names do
not find is matched by geometry (an interior point inside an IfcSpace solid), and gets a story by its floor height.
"""

from __future__ import annotations

import numpy as np

from ...core.geom import tools_geometry as TG
from ...core.scripts_core import ArgDef, register
from . import geom
from .source import IfcData, IfcScript, unique_names

FLOOR_TOLERANCE = 0.5  # m: a space floor this far below a story's elevation still belongs to that story
_UNDEFINED_ZONE_TYPES = (None, "NOTDEFINED", "USERDEFINED")


# --- IFC side --------------------------------------------------------------------------


def storey_elevations(data: IfcData) -> dict[int, float]:
    """IfcBuildingStorey id -> height of its base in model coordinates (m).

    The placement is used (it matches the geometry). Files that leave every storey placement at the same height and
    only give `Elevation` (relative to the building) are read from that attribute.
    """
    storeys = data.by_type("IfcBuildingStorey")
    placed = {s.id(): float(data.placement(s)[2, 3]) for s in storeys if s.ObjectPlacement is not None}
    listed = {s.id(): float(s.Elevation) * data.scale for s in storeys if s.Elevation is not None}
    flat = len(placed) > 1 and np.ptp(list(placed.values())) < 1e-6 and len({round(v, 4) for v in listed.values()}) > 1
    out = {}
    for s in storeys:
        i = s.id()
        if i in placed and not (flat and i in listed):
            out[i] = placed[i]
        else:
            out[i] = listed.get(i, 0.0) + (placed.get(i, 0.0) if flat else 0.0)
    return out


def inside_mesh(point, verts: np.ndarray, tris: np.ndarray) -> bool:
    """Whether a point lies inside a closed triangle mesh (ray casting in a skewed direction)."""
    p = np.asarray(point, dtype=float)
    if np.any(p < verts.min(axis=0)) or np.any(p > verts.max(axis=0)):
        return False
    d = np.array([0.5291, 0.3607, 0.7681])
    a = verts[tris[:, 0]]
    e1, e2 = verts[tris[:, 1]] - a, verts[tris[:, 2]] - a
    h = np.cross(d, e2)
    det = np.einsum("ij,ij->i", e1, h)
    ok = np.abs(det) > 1e-12
    inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
    s = p - a
    u = np.einsum("ij,ij->i", s, h) * inv
    q = np.cross(s, e1)
    v = (q @ d) * inv
    t = np.einsum("ij,ij->i", e2, q) * inv
    return int(np.count_nonzero(ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 1e-9))) % 2 == 1


# --- model side ------------------------------------------------------------------------


def space_probe(space) -> tuple[tuple, float] | None:
    """(a point inside the space, its lowest z) in building coordinates, None for a space without surfaces."""
    tr = space.transformation()
    polys = [(s.surfaceType(), [(p.x(), p.y(), p.z()) for p in tr * s.vertices()]) for s in space.surfaces()]
    if not polys:
        return None
    points = np.array([p for _t, poly in polys for p in poly])
    low = float(points[:, 2].min())
    floors = [poly for t, poly in polys if t == "Floor"]
    if floors:
        floor = max(floors, key=lambda f: abs(TG.area2d([(p[0], p[1]) for p in f])))
        x, y = TG.interior_point([(p[0], p[1]) for p in floor])
        z = float(np.mean([p[2] for p in floor]))
        top = float(points[:, 2].max())
        return (float(x), float(y), z + min(0.1, max(top - z, 0.02) / 2)), low
    return tuple(((points.min(axis=0) + points.max(axis=0)) / 2).tolist()), low


def match_spaces(data: IfcData, model, ctx=None) -> tuple[dict, list]:
    """(model space handle -> IfcSpace, [model spaces without an IfcSpace]).

    Spaces are matched by name first, then by an interior point lying inside an IfcSpace solid.
    """
    by_name = {name.lower(): data.file.by_id(i) for i, name in data.space_names.items()}
    matched, rest = {}, []
    for space in sorted(model.getSpaces(), key=lambda s: s.nameString()):
        found = by_name.get(space.nameString().lower())
        if found is None:
            rest.append(space)
        else:
            matched[str(space.handle())] = found
    if not rest:
        return matched, []
    meshes = []
    for ifc_space in data.by_type("IfcSpace"):
        try:
            meshes.append((ifc_space, *geom.element_triangles(data, ifc_space)))
        except ValueError:
            continue
    unmatched = []
    by_geometry = 0
    for space in rest:
        probe = space_probe(space)
        found = None
        if probe is not None:
            found = next((s for s, v, t in meshes if inside_mesh(probe[0], v, t)), None)
        if found is None:
            unmatched.append(space)
        else:
            matched[str(space.handle())] = found
            by_geometry += 1
    if ctx is not None and by_geometry:
        ctx.info(f"{by_geometry} space(s) matched to an IfcSpace by geometry (their names differ)")
    return matched, unmatched


def _listed(names, limit: int = 5) -> str:
    """The first names, comma separated."""
    names = list(names)
    return ", ".join(names[:limit]) + (", ..." if len(names) > limit else "")


def assign_stories(data: IfcData, model, matched: dict, ctx):
    """Create the building stories of the file and assign the model's spaces to them."""
    import openstudio

    elevations = storey_elevations(data)
    if not elevations:
        ctx.warning("The IFC file has no IfcBuildingStorey: no stories assigned")
        return
    stories = {}
    ordered = sorted(elevations, key=lambda i: (elevations[i], i))
    for k, i in enumerate(ordered):
        name = data.storey_names[i]
        found = model.getBuildingStoryByName(name)
        if found.is_initialized():
            story = found.get()
        else:
            story = openstudio.model.BuildingStory(model)
            story.setName(name)
        story.setNominalZCoordinate(elevations[i])
        above = next((elevations[j] for j in ordered[k + 1 :] if elevations[j] > elevations[i] + 1e-3), None)
        if above is not None:
            story.setNominalFloortoFloorHeight(above - elevations[i])
        stories[i] = story
    assigned, by_height = 0, 0
    for space in model.getSpaces():
        ifc_space = matched.get(str(space.handle()))
        storey = None if ifc_space is None else data.storey_of(ifc_space)
        story = None if storey is None else stories.get(storey.id())
        if story is None:
            probe = space_probe(space)
            if probe is None:
                continue
            below = [i for i in ordered if elevations[i] <= probe[1] + FLOOR_TOLERANCE]
            story = stories[below[-1] if below else ordered[0]]
            by_height += 1
        space.setBuildingStory(story)
        assigned += 1
    ctx.info(f"{len(stories)} building story(ies), {assigned} space(s) assigned")
    if by_height:
        ctx.info(f"{by_height} space(s) assigned to a story by their floor height")


def _relations(value) -> list:
    """An inverse attribute as a list (IFC2X3 gives a single relation for IfcGroup.IsGroupedBy)."""
    if value is None:
        return []
    return list(value) if isinstance(value, (list, tuple)) else [value]


def _members(group, seen=None) -> list:
    """The IfcSpaces of an IfcZone or IfcSpatialZone, nested zones included."""
    seen = set() if seen is None else seen
    if group.id() in seen:
        return []
    seen.add(group.id())
    related = []
    if group.is_a("IfcSpatialZone"):
        for attr, key in (("ReferencesElements", "RelatedElements"), ("ContainsElements", "RelatedElements")):
            for rel in getattr(group, attr, ()) or ():
                related += list(getattr(rel, key))
        for rel in getattr(group, "IsDecomposedBy", ()) or ():
            related += list(rel.RelatedObjects)
    for rel in _relations(getattr(group, "IsGroupedBy", None)):
        related += list(rel.RelatedObjects)
    out = []
    for item in related:
        if item.is_a("IfcSpace"):
            out.append(item)
        elif item.is_a("IfcZone") or item.is_a("IfcSpatialZone"):
            out += _members(item, seen)
    return out


def zone_groups(data: IfcData, all_types: bool = False) -> list:
    """The IfcZones and IfcSpatialZones that become thermal zones, most thermal first.

    Spatial zones count when their type is THERMAL or not defined (all of them with `all_types`).

    Returns:
        [(entity, zone name, [IfcSpace])].
    """
    ranked = [(1, z) for z in data.by_type("IfcZone")]
    for z in data.by_type("IfcSpatialZone"):
        kind = getattr(z, "PredefinedType", None)
        if kind == "THERMAL":
            ranked.append((0, z))
        elif all_types or kind in _UNDEFINED_ZONE_TYPES:
            ranked.append((2, z))
    names = unique_names(
        [z for _r, z in ranked],
        lambda z: " ".join(dict.fromkeys(x for x in (z.Name, getattr(z, "LongName", None)) if x)),
    )
    return [(z, names[z.id()], _members(z)) for _r, z in sorted(ranked, key=lambda x: (x[0], x[1].id()))]


def assign_zones(data: IfcData, model, matched: dict, all_types: bool, ctx):
    """Create thermal zones from the IFC zones and move their spaces into them."""
    import openstudio

    groups = zone_groups(data, all_types)
    if not groups:
        ctx.info("The IFC file has no IfcZone / thermal IfcSpatialZone: thermal zones unchanged")
        return
    spaces = {str(s.handle()): s for s in model.getSpaces()}
    of_ifc: dict[int, list] = {}
    for handle, ifc_space in matched.items():
        of_ifc.setdefault(ifc_space.id(), []).append(handle)
    chosen: dict[str, str] = {}  # space handle -> zone name
    conflicts: dict[str, list[str]] = {}
    probes = None
    for entity, name, members in groups:
        handles = [h for s in members for h in of_ifc.get(s.id(), ())]
        if not members and entity.is_a("IfcSpatialZone") and entity.Representation is not None:
            try:  # a spatial zone given by its own shape only
                verts, tris = geom.element_triangles(data, entity)
            except ValueError:
                verts = None
            if verts is not None:
                if probes is None:
                    probes = {h: space_probe(s) for h, s in spaces.items()}
                handles = [h for h, p in probes.items() if p is not None and inside_mesh(p[0], verts, tris)]
        if not handles:
            ctx.info(f"Zone '{name}': none of its spaces is in the model, skipped")
            continue
        for h in dict.fromkeys(handles):
            if h not in chosen:
                chosen[h] = name
            elif chosen[h] != name:
                conflicts.setdefault(h, [chosen[h]]).append(name)
    for h, names in conflicts.items():
        ctx.warning(
            f"Space '{spaces[h].nameString()}' is in several zones ({_listed(names)}): it stays in '{names[0]}'"
        )
    zones, replaced = {}, {}
    for h, name in sorted(chosen.items(), key=lambda x: spaces[x[0]].nameString()):
        if name not in zones:
            found = model.getThermalZoneByName(name)
            if found.is_initialized():
                zones[name] = found.get()
            else:
                zones[name] = openstudio.model.ThermalZone(model)
                zones[name].setName(name)
        old = spaces[h].thermalZone()
        if old.is_initialized() and old.get().handle() != zones[name].handle():
            replaced[str(old.get().handle())] = old.get()
        spaces[h].setThermalZone(zones[name])
    for zone in replaced.values():  # zones emptied by the moves, unless something else is attached to them
        if not zone.spaces() and not zone.equipment() and not zone.airLoopHVACs():
            zone.remove()
    if chosen:
        ctx.info(f"{len(zones)} thermal zone(s) from the IFC zones, {len(chosen)} space(s) assigned")


def compound_angle(value) -> float | None:
    """Decimal degrees of an IfcCompoundPlaneAngleMeasure (degrees, minutes, seconds[, millionths of a second])."""
    if not value:
        return None
    parts = [*list(value), 0, 0, 0, 0][:4]
    sign = next((-1.0 if p < 0 else 1.0 for p in parts if p), 1.0)
    d, m, s, u = (abs(float(p)) for p in parts)
    return sign * (d + m / 60.0 + s / 3600.0 + u / 3.6e9)


def site_location(data: IfcData) -> dict[str, float]:
    """The `latitude` / `longitude` (degrees) and `elevation` (m) the first IfcSite with data gives."""
    for site in sorted(data.by_type("IfcSite"), key=lambda s: s.RefLatitude is None):
        out = {}
        lat, lon = compound_angle(site.RefLatitude), compound_angle(site.RefLongitude)
        if lat is not None and lon is not None and abs(lat) <= 90 and abs(lon) <= 180 and (lat or lon):
            out["latitude"], out["longitude"] = lat, lon
        if site.RefElevation is not None:
            elevation = float(site.RefElevation) * data.scale
            if -300.0 <= elevation < 8900.0:  # the range OpenStudio accepts
                out["elevation"] = elevation
        if out:
            return out
    return {}


def has_true_north(data: IfcData) -> bool:
    """Whether the file gives the direction of true north."""
    return any(getattr(c, "TrueNorth", None) is not None for c in data.by_type("IfcGeometricRepresentationContext"))


@register
class StoreysZonesSite(IfcScript):
    """Stories, thermal zones, north axis and site location from IFC."""

    name = "Storeys, Zones and Site"
    description = (
        "Building stories from IfcBuildingStorey, thermal zones from IfcZone / IfcSpatialZone, the north axis from "
        "TrueNorth and the site location. Spaces are matched by name, else by geometry."
    )

    def own_args(self, model):
        """One toggle per part."""
        return [
            ArgDef("stories", "Building Stories", "bool", True),
            ArgDef("zones", "Thermal Zones", "bool", True),
            ArgDef(
                "all_zone_types",
                "All Spatial Zone Types",
                "bool",
                False,
                description="Also fire, lighting, ventilation, ... IfcSpatialZones, not only thermal / undefined ones",
            ),
            ArgDef("north", "North Axis", "bool", True),
            ArgDef("location", "Site Location", "bool", True),
        ]

    def run_ifc(self, model, data, args, ctx):
        """Apply the chosen parts to the model."""
        if args["stories"] or args["zones"]:
            if not model.getSpaces():
                ctx.warning("The model has no spaces: run the IFC 'Spaces' or 'Space Boundaries' script first")
            else:
                matched, unmatched = match_spaces(data, model, ctx)
                if unmatched:
                    ctx.warning(
                        f"{len(unmatched)} space(s) have no matching IfcSpace: "
                        f"{_listed(s.nameString() for s in unmatched)}"
                    )
                if args["stories"]:
                    assign_stories(data, model, matched, ctx)
                if args["zones"]:
                    assign_zones(data, model, matched, args["all_zone_types"], ctx)
        if args["north"]:
            if has_true_north(data):
                model.getBuilding().setNorthAxis(data.north_axis)
                ctx.info(f"North axis: {data.north_axis:.2f} deg")
            else:
                ctx.warning("The IFC file does not give TrueNorth: north axis unchanged")
        if args["location"]:
            self.apply_location(model, data, ctx)
        return True

    def apply_location(self, model, data, ctx):
        """Set the model's Site and hand the same values to the Inspector's weather file."""
        location = site_location(data)
        if not location:
            ctx.warning("The IFC site has no latitude / longitude / elevation: location unchanged")
            return
        weather = model.getOptionalWeatherFile()
        if weather.is_initialized() and weather.get().url().is_initialized():
            ctx.warning("The IFC site location replaces the location of the weather file in the Inspector")
        site = model.getSite()
        for key, setter in (("latitude", "setLatitude"), ("longitude", "setLongitude"), ("elevation", "setElevation")):
            if key in location:
                getattr(site, setter)(location[key])
        ctx.site = location
        ctx.info("Site: " + ", ".join(f"{k} {v:.5f}" for k, v in location.items()))
