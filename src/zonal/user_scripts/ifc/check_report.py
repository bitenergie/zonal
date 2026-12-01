"""Read only check of an IFC file for energy modelling, written as Markdown or CSV.

Rows are (section, item, value). The report covers the file header, georeferencing, entity counts, space boundary
level and defects, missing materials and properties, and which IFC scripts have data to work on.
"""

from __future__ import annotations

import csv
import io
from collections import Counter

from ...core.scripts_core import ArgDef, register
from .layers import Materials
from .shading import looks_like_shading, shade_boundaries
from .source import IfcData, IfcScript
from .storeys_zones_site import has_true_north, site_location, zone_groups

COUNTED = (
    "IfcSite",
    "IfcBuilding",
    "IfcBuildingStorey",
    "IfcSpace",
    "IfcZone",
    "IfcSpatialZone",
    "IfcWall",
    "IfcCurtainWall",
    "IfcSlab",
    "IfcRoof",
    "IfcCovering",
    "IfcWindow",
    "IfcDoor",
    "IfcOpeningElement",
    "IfcShadingDevice",
    "IfcBuildingElementProxy",
    "IfcMaterial",
    "IfcMaterialLayerSet",
    "IfcRelSpaceBoundary",
)
# element classes whose material matters for an energy model
ENVELOPE = ("IfcWall", "IfcCurtainWall", "IfcSlab", "IfcRoof", "IfcWindow", "IfcDoor", "IfcCovering", "IfcPlate")
LISTED = 10


def _label(entity) -> str:
    """'#id Name' of an entity."""
    return f"#{entity.id()} {getattr(entity, 'Name', None) or ''}".strip()


def _some(entities) -> str:
    """Count and the first names of a list of entities ("0" when empty)."""
    entities = list(entities)
    if not entities:
        return "0"
    names = "; ".join(_label(e) for e in entities[:LISTED])
    return f"{len(entities)}: {names}" + ("; ..." if len(entities) > LISTED else "")


def boundary_level(boundary) -> int:
    """2 for a second level space boundary (by class, name or description), else 1."""
    name = (boundary.Name or "").replace(" ", "").lower()
    description = (boundary.Description or "").strip().lower()
    if boundary.is_a("IfcRelSpaceBoundary2ndLevel") or name == "2ndlevel" or description in ("2a", "2b"):
        return 2
    return 1


def boundary_defects(data: IfcData) -> dict:
    """The counts and defective entities of the file's space boundaries.

    Keys `corresponding` / `parent` are None where the schema has no such attributes (IFC2X3, or plain boundaries).
    """
    all_boundaries = data.by_type("IfcRelSpaceBoundary")
    shades = {b.id() for b in shade_boundaries(data)}
    boundaries = [b for b in all_boundaries if b.id() not in shades]
    second = [b for b in boundaries if boundary_level(b) == 2]
    used = second or boundaries
    physical = [b for b in used if b.PhysicalOrVirtualBoundary != "VIRTUAL"]
    linked = [b for b in used if hasattr(b, "CorrespondingBoundary")]
    corresponding = parent = None
    if linked:
        corresponding = [
            b
            for b in linked
            if b.InternalOrExternalBoundary == "INTERNAL"
            and b.PhysicalOrVirtualBoundary != "VIRTUAL"
            and b.CorrespondingBoundary is None
        ]
        parent = [
            b
            for b in linked
            if b.ParentBoundary is None
            and b.RelatedBuildingElement is not None
            and getattr(b.RelatedBuildingElement, "FillsVoids", None)
        ]
    return {
        "total": len(all_boundaries),
        "first": len(boundaries) - len(second),
        "second": len(second),
        "shade": len(shades),
        "virtual": sum(b.PhysicalOrVirtualBoundary == "VIRTUAL" for b in used),
        "internal": sum(b.InternalOrExternalBoundary == "INTERNAL" for b in used),
        "no_geometry": [b for b in used if b.ConnectionGeometry is None],
        "no_element": [b for b in physical if b.RelatedBuildingElement is None],
        "corresponding": corresponding,
        "parent": parent,
    }


def thermal_materials(data: IfcData) -> set[int]:
    """Ids of the materials that come with a thermal conductivity (or thermal resistance)."""
    keys = ("ThermalConductivity", "ThermalResistance")
    out = set()
    for p in data.by_type("IfcMaterialProperties"):
        material = getattr(p, "Material", None)
        if material is None:
            continue
        if getattr(p, "ThermalConductivity", None):  # IfcThermalMaterialProperties (IFC2X3)
            out.add(material.id())
        for attr in ("Properties", "ExtendedProperties"):
            for prop in getattr(p, attr, None) or ():
                value = getattr(prop, "NominalValue", None)
                if prop.Name in keys and value is not None and value.wrappedValue:
                    out.add(material.id())
    return out


def georeferencing(data: IfcData) -> list[tuple[str, str]]:
    """(item, value) rows about where the model is."""
    offset = data.site_offset
    rows = [
        ("Site offset removed (m)", ", ".join(f"{v:.3f}" for v in offset) if any(offset) else "none"),
        ("True north", f"north axis {data.north_axis:.2f} deg" if has_true_north(data) else "not given"),
    ]
    location = site_location(data)
    for key in ("latitude", "longitude", "elevation"):
        rows.append((f"Site {key}", f"{location[key]:.5f}" if key in location else "not given"))
    conversions = data.by_type("IfcMapConversion")
    if not conversions:
        rows.append(("Map conversion", "none" if data.schema != "IFC2X3" else "not part of IFC2X3"))
    for c in conversions:
        crs = getattr(c.TargetCRS, "Name", "")
        shift = f"E {c.Eastings}, N {c.Northings}, H {c.OrthogonalHeight}"
        axis = f"x axis ({c.XAxisAbscissa}, {c.XAxisOrdinate})"
        rows.append(("Map conversion", f"{shift}, {axis}, scale {c.Scale}, CRS {crs}"))
    return rows


def script_readiness(data: IfcData, defects: dict, materials: Materials) -> list[tuple[str, str]]:
    """(IFC script, what it can do with this file) rows."""
    spaces = data.by_type("IfcSpace")
    solids = sum(s.Representation is not None for s in spaces)
    walls = data.by_type("IfcWall")
    layered = sum(
        (a := materials.assembly(e)) is not None and a.thickness > 0 for c in ENVELOPE for e in data.by_type(c)
    )
    windows, doors = len(data.by_type("IfcWindow")), len(data.by_type("IfcDoor"))
    shading = len(data.by_type("IfcShadingDevice"))
    named = sum(looks_like_shading(data, e) for e in data.by_type("IfcBuildingElementProxy"))
    storeys, zones = len(data.by_type("IfcBuildingStorey")), len(zone_groups(data))

    def verdict(ok, yes: str, no: str) -> str:
        """'yes: ...' or 'no: ...'."""
        return f"yes: {yes}" if ok else f"no: {no}"

    n_materials = len(data.by_type("IfcMaterial"))
    boundaries = (
        f"yes: {defects['second']} second level boundaries"
        if defects["second"]
        else f"limited: only {defects['first']} first level boundaries"
        if defects["first"]
        else "no: no space boundaries (use the Spaces script)"
    )
    return [
        ("Materials", verdict(n_materials, f"{n_materials} material(s)", "no IfcMaterial")),
        ("Constructions", verdict(layered, f"{layered} element(s) with layer thicknesses", "no layered elements")),
        ("Spaces", verdict(solids, f"{solids} space(s) with geometry", "no IfcSpace with geometry")),
        ("Space Boundaries", boundaries),
        ("Wall Centre Lines", verdict(walls, f"{len(walls)} wall(s)", "no walls")),
        (
            "Storeys, Zones and Site",
            verdict(
                storeys or zones or site_location(data) or has_true_north(data),
                f"{storeys} storey(s), {zones} zone(s)",
                "no storeys, zones, location or true north",
            ),
        ),
        ("Windows and Doors", verdict(windows or doors, f"{windows} window(s), {doors} door(s)", "none in the file")),
        (
            "Shading",
            verdict(
                shading or named or defects["shade"],
                f"{shading} device(s), {named} proxy(ies) named like shading, {defects['shade']} shade boundary(ies)",
                "no shading elements (context geometry can still be chosen)",
            ),
        ),
    ]


def build_report(data: IfcData) -> list[tuple[str, str, str]]:
    """The report as (section, item, value) rows."""
    rows: list[tuple[str, str, str]] = []

    def add(section: str, item: str, value):
        """Append one row."""
        rows.append((section, item, str(value)))

    unit = {0.001: "millimetre", 0.01: "centimetre", 1.0: "metre", 0.3048: "foot", 0.0254: "inch"}
    add("File", "Path", data.path or "(not saved)")
    add("File", "Schema", data.file.schema)
    add("File", "Application", data.application or "not given")
    add("File", "Length unit", f"{unit.get(round(data.scale, 6), 'other')} ({data.scale:g} m)")
    for item, value in georeferencing(data):
        add("Georeferencing", item, value)
    for ifc_class in COUNTED:
        add("Counts", ifc_class, len(data.by_type(ifc_class)))

    defects = boundary_defects(data)
    level = "2nd level" if defects["second"] else "1st level only" if defects["first"] else "none"
    add("Space boundaries", "Level", level)
    for key, item in (
        ("total", "All"),
        ("first", "1st level"),
        ("second", "2nd level"),
        ("shade", "Shade"),
        ("virtual", "Virtual"),
        ("internal", "Internal"),
    ):
        add("Space boundaries", item, defects[key])
    add("Space boundaries", "Without connection geometry", _some(defects["no_geometry"]))
    add("Space boundaries", "Physical without building element", _some(defects["no_element"]))
    for key, item in (
        ("corresponding", "Internal without corresponding boundary"),
        ("parent", "Opening fillings without parent boundary"),
    ):
        value = defects[key]
        add("Space boundaries", item, "not available in this file's boundaries" if value is None else _some(value))

    spaces = data.by_type("IfcSpace")
    bounded = {b.RelatingSpace.id() for b in data.by_type("IfcRelSpaceBoundary") if b.RelatingSpace is not None}
    add("Spaces", "Without geometry", _some(s for s in spaces if s.Representation is None))
    add("Spaces", "Without boundaries", _some(s for s in spaces if s.id() not in bounded))

    materials = Materials(data)
    elements = {e.id(): e for c in ENVELOPE for e in data.by_type(c)}
    bare = [e for e in elements.values() if materials.assembly(e) is None]
    add("Materials", "Envelope elements without material", _some(bare))
    for ifc_class, n in sorted(Counter(e.is_a() for e in bare).items()):
        add("Materials", f"... of them {ifc_class}", n)
    used = {
        layer.material
        for e in elements.values()
        if (a := materials.assembly(e)) is not None
        for layer in a.layers
        if layer.material
    }
    thermal = thermal_materials(data)
    add(
        "Materials",
        "Used materials without thermal properties",
        _some(data.file.by_id(i) for i in sorted(used - thermal)),
    )
    for ifc_class, pset in (("IfcWindow", "Pset_WindowCommon"), ("IfcDoor", "Pset_DoorCommon")):
        missing = [
            e
            for e in data.by_type(ifc_class)
            if not data.prop(e, pset, "ThermalTransmittance") and not data.find_prop(e, "ThermalTransmittance")
        ]
        add("Openings", f"{ifc_class} without U-value", _some(missing))

    for script, value in script_readiness(data, defects, materials):
        add("Scripts", script, value)
    return rows


def to_markdown(rows) -> str:
    """The rows as one Markdown table per section."""

    def cell(text: str) -> str:
        """Text safe inside a table cell."""
        return text.replace("|", "\\|").replace("\r", " ").replace("\n", " ")

    out = ["# IFC Check Report"]
    section = None
    for name, item, value in rows:
        if name != section:
            section = name
            out += ["", f"## {name}", "", "| Item | Value |", "| --- | --- |"]
        out.append(f"| {cell(item)} | {cell(value)} |")
    return "\n".join(out) + "\n"


def to_csv(rows) -> str:
    """The rows as CSV with a header line."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(("Section", "Item", "Value"))
    writer.writerows(rows)
    return out.getvalue()


@register
class CheckReport(IfcScript):
    """Write a report on the IFC data an energy model needs."""

    name = "Check Report"
    description = (
        "Check an IFC file for energy modelling (units, georeferencing, space boundaries, materials, U-values) and "
        "write a Markdown report, or CSV when the file name ends with .csv."
    )
    reads_scene = False
    modifies_model = False
    edits_geometry = False

    def own_args(self, model):
        """The report file."""
        return [ArgDef("report_path", "Report (.md, .csv)", "path", "//ifc_check_report.md", ext="md")]

    def run_ifc(self, model, data, args, ctx):
        """Build the rows, write them and summarise."""
        rows = build_report(data)
        values = {(s, i): v for s, i, v in rows}
        path = args["report_path"]
        if path:
            text = to_csv(rows) if path.lower().endswith(".csv") else to_markdown(rows)
            try:
                with open(path, "w", encoding="utf-8", newline="") as f:
                    f.write(text)
            except OSError as e:
                ctx.error(f"Could not write '{path}': {e}")
                return False
            ctx.info(f"Wrote {path}")
        ctx.info(
            f"{values['File', 'Schema']}, {values['Counts', 'IfcSpace']} space(s), space boundaries: "
            f"{values['Space boundaries', 'Level']} ({values['Space boundaries', 'All']})"
        )
        for section, item in (
            ("Spaces", "Without geometry"),
            ("Space boundaries", "Without connection geometry"),
            ("Space boundaries", "Physical without building element"),
            ("Materials", "Envelope elements without material"),
            ("Materials", "Used materials without thermal properties"),
            ("Openings", "IfcWindow without U-value"),
        ):
            count = values[section, item].split(":")[0]
            if count != "0":
                ctx.warning(f"{item}: {count}")
        blocked = [i for (s, i), v in values.items() if s == "Scripts" and not v.startswith("yes")]
        if blocked:
            ctx.info(f"Scripts with missing data: {', '.join(blocked)}")
        return True
