"""Helpers for the modeling tools (no openstudio)."""

from __future__ import annotations

# Meshes in this collection are drawing aids ("loose geometry"): never exported, projected on demand
LOOSE_COLLECTION = "Zonal - Loose Geometry"

# Library categories: category -> (object custom property, label)
LIBRARY_CATEGORIES = {
    "zone": ("thermalZoneName", "Thermal Zone"),
    "spacetype": ("spaceTypeName", "Space Type"),
    "story": ("buildingStoryName", "Building Story"),
    "unit": ("buildingUnitName", "Building Unit"),
    "construction": ("constructionName", "Construction"),
    "cset": ("constructionSetName", "Construction Set"),
}

# Names that only feed the Inspector's reference dropdowns (no per-object custom property, no library panel box)
INSPECTOR_CATEGORIES = (
    "schedule",
    "scheduleset",
    "defsurf",
    "defsubsurf",
    "opaquemat",
    "masslessmat",
    "airgap",
    "glazing",
    "shade",
)

_TEMPLATE_IDD = {
    "OS:SpaceType": "spacetype",
    "OS:Construction": "construction",
    "OS:Construction:AirBoundary": "construction",
    "OS:DefaultConstructionSet": "cset",
    "OS:DefaultScheduleSet": "scheduleset",
    "OS:DefaultSurfaceConstructions": "defsurf",
    "OS:DefaultSubSurfaceConstructions": "defsubsurf",
    "OS:Material": "opaquemat",
    "OS:Material:NoMass": "masslessmat",
    "OS:Material:AirGap": "airgap",
    "OS:WindowMaterial:SimpleGlazingSystem": "glazing",
    "OS:WindowMaterial:Shade": "shade",
    "OS:Schedule:Ruleset": "schedule",
    "OS:Schedule:Constant": "schedule",
    "OS:Schedule:Compact": "schedule",
    "OS:Schedule:Year": "schedule",
    "OS:Schedule:FixedInterval": "schedule",
    "OS:Schedule:VariableInterval": "schedule",
}


def surface_type_from_normal(nz: float) -> str:
    """Same tilt thresholds as osm_builder._auto_type (normal z of the outward face)."""
    if nz > 0.707:
        return "RoofCeiling"
    if nz < -0.707:
        return "Floor"
    return "Wall"


def unique_name(base: str, existing) -> str:
    """`base` if free, else `base 1`, `base 2`, ... (OpenStudio style numbering)."""
    taken = set(existing)
    if base not in taken:
        return base
    i = 1
    while f"{base} {i}" in taken:
        i += 1
    return f"{base} {i}"


def scan_osm_names(text: str) -> dict[str, list[str]]:
    """Names of template objects in an .osm file, by library category (no openstudio needed).

    OSM is IDF text: comma separated fields, `;` ends an object, `!` starts a comment (OpenStudio writes
    `!- Field`, hand written files also `! Field`). After the class name, field 1 is the handle and field 2 the name.
    """
    out: dict[str, list[str]] = {c: [] for c in (*LIBRARY_CATEGORIES, *INSPECTOR_CATEGORIES)}
    code = "\n".join(line.split("!", 1)[0] for line in text.splitlines())  # comments may hold "," and ";"
    for block in code.split(";"):
        fields = [f.strip() for f in block.split(",")]
        cat = _TEMPLATE_IDD.get(fields[0]) if len(fields) > 2 else None
        if cat and fields[2] and fields[2] not in out[cat]:
            out[cat].append(fields[2])
    return out


# --- extra template files (the plugin's "Import Constructions / Schedules / Space Types") -------------

IMPORT_CATEGORIES = {
    "CONSTRUCTION": ("Constructions", ["Construction"]),
    "SCHEDULE": ("Schedules", ["Schedule"]),
    "SPACE_TYPE": ("Space Types", ["SpaceType"]),
    "ALL": ("Everything", ["SpaceType", "DefaultConstructionSet", "Construction", "Schedule"]),
}


def encode_extra_templates(paths) -> str:
    """Template file paths -> JSON text stored in a scene property."""
    import json

    return json.dumps([str(p) for p in paths])


def encode_excluded(pairs) -> str:
    """(category, name) pairs removed from the library -> JSON text stored in a scene property."""
    import json

    return json.dumps(sorted(list(p) for p in set(pairs)))


def decode_excluded(text) -> set[tuple[str, str]]:
    """Inverse of `encode_excluded`; anything malformed gives an empty set."""
    import json

    try:
        return {(str(c), str(n)) for c, n in json.loads(text)} if text else set()
    except (ValueError, TypeError):
        return set()


def decode_extra_templates(text) -> list[str]:
    """Inverse of `encode_extra_templates`; anything malformed gives an empty list."""
    import json

    try:
        data = json.loads(text) if text else []
        # earlier versions stored {"path": ..., "types": [...]}
        return [d if isinstance(d, str) else str(d["path"]) for d in data]
    except (ValueError, TypeError, KeyError):
        return []
