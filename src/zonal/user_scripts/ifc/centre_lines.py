"""Script "Wall Centre Lines": a 2D plan of the walls of every storey, for drawing or "Create Spaces From Diagram".

Per wall the reference line comes from the 'Axis' representation (else from the extent of the body along the wall's
own axes) and the faces from the material layer set usage (else from the body). `centre_lines_core` joins the
chosen lines, extends the open ones and traces the rooms.
"""

from __future__ import annotations

import itertools

import numpy as np

from ...core.scripts_core import ArgDef, register
from . import centre_lines_core as core
from . import geom
from .layers import Materials
from .source import IfcData, IfcScript
from .spaces import is_external

SAMPLES = (0.1, 0.3, 0.5, 0.7, 0.9)  # fractions of the wall length probed for rooms
PROBES = (0.05, 0.35)  # m in front of a face
_BEARING = ("loadbearing", "load bearing", "load-bearing")
_INSULATION = ("insulat", "dämm", "daemm", "isol", "wool", "wolle", "eps", "xps", "pur ", "foam", "styro")
_AIR = ("air", "luft", "cavity", "lame d")

EXTERIOR_CHOICES = (
    ("INSIDE", "Inside face"),
    ("MID", "Mid"),
    ("CORE", "Core centre"),
    ("OUTSIDE", "Outside face"),
    ("AXIS", "IFC Axis"),
)
INTERIOR_CHOICES = (
    ("MID", "Mid"),
    ("CORE", "Core centre"),
    ("AXIS", "IFC Axis"),
    ("FACE1", "Face 1 (-Y)"),
    ("FACE2", "Face 2 (+Y)"),
    ("BOTH", "Both faces"),
)


# --- reference line and faces ------------------------------------------------------------


def _curves(data: IfcData, items, matrix) -> list[np.ndarray]:
    """Polylines (project units, element coordinates) of curve items, mapped items and curve sets included."""
    out = []
    for item in items:
        if item.is_a("IfcMappedItem"):
            mapped = np.array(data.ifc.util.placement.get_mappeditem_transformation(item), dtype=float)
            out += _curves(data, item.MappingSource.MappedRepresentation.Items, matrix @ mapped)
        elif item.is_a("IfcGeometricSet"):
            out += _curves(data, [e for e in item.Elements if e.is_a("IfcCurve")], matrix)
        else:
            try:
                points = geom.curve_points(data, item)
            except (ValueError, RuntimeError, AttributeError):
                continue
            if len(points) > 1:
                out.append(np.array(geom.transform(points, matrix)))
    return out


def _length(points) -> float:
    """Length of a polyline."""
    return float(np.linalg.norm(np.diff(points, axis=0), axis=1).sum())


def _clean(points) -> np.ndarray:
    """A 2D polyline without coincident neighbours."""
    out = [points[0]]
    for p in points[1:]:
        if np.linalg.norm(p - out[-1]) > 1e-4:
            out.append(p)
    return np.array(out)


def axis_line(data: IfcData, wall) -> np.ndarray | None:
    """The 'Axis' representation of a wall as a world polyline in plan (metres), None without a usable one."""
    shape = getattr(wall, "Representation", None)
    if shape is None:
        return None
    curves = []
    for rep in shape.Representations:
        if rep.RepresentationIdentifier == "Axis":
            curves += _curves(data, rep.Items, np.eye(4))
    if not curves:
        return None
    local = max(curves, key=_length) * data.scale
    line = _clean(np.array(geom.transform(local, data.placement(wall)))[:, :2])
    return line if len(line) > 1 and _length(line) > 0.01 else None


def body_vertices(data: IfcData, element) -> np.ndarray:
    """World vertices (m) of an element's body or of its parts, empty if there is none."""
    try:
        return geom.element_triangles(data, element)[0]
    except ValueError:
        pass
    parts = [p for rel in getattr(element, "IsDecomposedBy", ()) or () for p in rel.RelatedObjects]
    found = [v for v in (body_vertices(data, p) for p in parts) if len(v)]
    return np.concatenate(found) if found else np.zeros((0, 3))


def _lateral_range(line, verts) -> tuple[float, float] | None:
    """(lowest, highest) distance of the body vertices to the left of the reference line."""
    if not len(verts):
        return None
    points = verts[:, :2]
    best = np.full(len(points), np.inf)
    side = np.zeros(len(points))
    for k, (a, b) in enumerate(itertools.pairwise(line)):
        size = np.linalg.norm(b - a)
        u = (b - a) / size
        t = (points - a) @ u
        across = (points - a) @ core.left(u)
        # the first and last segment also cover what reaches past the ends of the wall
        lo = -np.inf if k == 0 else 0.0
        hi = np.inf if k == len(line) - 2 else size
        away = np.hypot(across, t - np.clip(t, lo, hi))
        closer = away < best
        best[closer], side[closer] = away[closer], across[closer]
    return float(side.min()), float(side.max())


def _fallback_line(placement, verts) -> tuple[np.ndarray, np.ndarray] | None:
    """(reference line, lateral direction) from the body extent along the longer of the element's plan axes."""
    if not len(verts):
        return None
    x, y = placement[:2, 0], placement[:2, 1]
    if np.linalg.norm(x) < 1e-6 or np.linalg.norm(y) < 1e-6:
        return None
    x, y = x / np.linalg.norm(x), y / np.linalg.norm(y)
    local = verts[:, :2] - placement[:2, 3]
    along, lateral = x, y
    if np.ptp(local @ y) > np.ptp(local @ x):
        along, lateral = y, -x
    t, s = local @ along, local @ lateral
    if np.ptp(t) <= 0.01:
        return None
    at = 0.0 if s.min() - 1e-3 <= 0.0 <= s.max() + 1e-3 else float(s.min() + s.max()) / 2
    base = placement[:2, 3] + at * lateral
    return np.array((base + t.min() * along, base + t.max() * along)), lateral


def core_position(assembly, lo: float, hi: float) -> float:
    """Position of the middle of the load bearing layer, the middle of the wall if the layers do not tell.

    The load bearing layer is the one of category "LoadBearing", else the one with the highest priority, else the
    thickest layer that is neither insulation nor air.
    """
    middle = (lo + hi) / 2
    if assembly is None or assembly.thickness <= 0:
        return middle
    total = assembly.thickness
    if assembly.has_usage and assembly.axis == 1:
        start, sense, factor = assembly.offset, assembly.sense, 1.0
    else:  # no usage: the layers fill the wall from face 1 on, in the listed order
        start, sense, factor = lo, 1, (hi - lo) / total
    centres, before = [], 0.0
    for layer in assembly.layers:
        centres.append(start + sense * factor * (before + layer.thickness / 2))
        before += layer.thickness

    solid = [i for i, layer in enumerate(assembly.layers) if layer.thickness > 0]
    bearing = [i for i in solid if assembly.layers[i].category.lower() in _BEARING]
    if not bearing:
        top = max((assembly.layers[i].priority for i in solid), default=-1)
        ranked = [i for i in solid if assembly.layers[i].priority == top]
        if top >= 0 and len(ranked) < len(solid):
            bearing = ranked
    if not bearing:
        bearing = [
            i
            for i in solid
            if not (layer := assembly.layers[i]).ventilated
            and layer.material
            and not any(word in f"{layer.category} {layer.name}".lower() for word in _INSULATION)
            and not layer.name.lower().startswith(_AIR)
        ]
    if not bearing:
        return middle
    return float(centres[max(bearing, key=lambda i: assembly.layers[i].thickness)])


# --- rooms -------------------------------------------------------------------------------


class Footprints:
    """The floor areas of the IfcSpaces, to ask on which side of a wall the rooms are."""

    def __init__(self, data: IfcData):
        """Read the downward facing triangles of every internal space."""
        triangles, low, high = [], [], []
        for space in data.by_type("IfcSpace"):
            if is_external(data, space) or getattr(space, "PredefinedType", None) == "GFA":
                continue
            try:
                v, t = geom.element_triangles(data, space)
            except ValueError:
                continue
            if geom.signed_volume(v, t) < 0:
                t = t[:, ::-1]
            tri = v[t]
            n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
            down = tri[n[:, 2] < -0.5 * np.linalg.norm(n, axis=1)]
            triangles.append(down[:, :, :2])
            low.append(np.full(len(down), v[:, 2].min()))
            high.append(np.full(len(down), v[:, 2].max()))
        self.triangles = np.concatenate(triangles) if triangles else np.zeros((0, 3, 2))
        self.low = np.concatenate(low) if low else np.zeros(0)
        self.high = np.concatenate(high) if high else np.zeros(0)

    def at(self, elevation: float) -> np.ndarray:
        """The triangles of the spaces present at a wall standing at `elevation`."""
        return self.triangles[(self.low <= elevation + 1.0) & (self.high >= elevation + 0.5)]


def covered(triangles, point) -> bool:
    """Whether a 2D point lies in one of the triangles."""
    if not len(triangles):
        return False
    a = triangles - point
    b = np.roll(a, -1, axis=1)
    c = a[:, :, 0] * b[:, :, 1] - a[:, :, 1] * b[:, :, 0]
    flat = np.abs(c.sum(axis=1)) < 1e-9
    return bool(np.any(~flat & (np.all(c >= -1e-9, axis=1) | np.all(c <= 1e-9, axis=1))))


def room_sides(wall: core.Wall, triangles) -> tuple[int, int, int]:
    """(samples with rooms on both sides, only in front of face 1, only in front of face 2)."""
    steps = np.diff(wall.axis, axis=0)
    sizes = np.linalg.norm(steps, axis=1)
    total = sizes.sum()
    both = first = second = 0
    for fraction in SAMPLES:
        rest = fraction * total
        k = 0
        while k < len(sizes) - 1 and rest > sizes[k]:
            rest -= sizes[k]
            k += 1
        u = steps[k] / sizes[k]
        p, n = wall.axis[k] + rest * u, core.left(u)
        low = any(covered(triangles, p + (wall.lo - d) * n) for d in PROBES)
        high = any(covered(triangles, p + (wall.hi + d) * n) for d in PROBES)
        both += low and high
        first += low and not high
        second += high and not low
    return both, first, second


def property_external(data: IfcData, wall) -> bool | None:
    """Pset_WallCommon / Pset_CurtainWallCommon IsExternal of the wall or its type, None if not given."""
    pset = "Pset_CurtainWallCommon" if wall.is_a("IfcCurtainWall") else "Pset_WallCommon"
    value = data.prop(wall, pset, "IsExternal")
    return value if isinstance(value, bool) else None


def boundary_external(wall) -> bool | None:
    """What the space boundaries of the wall say about it being external, None if they do not tell."""
    kinds = {str(getattr(b, "InternalOrExternalBoundary", "")) for b in getattr(wall, "ProvidesBoundaries", ()) or ()}
    if any(k.startswith("EXTERNAL") for k in kinds):
        return True
    return False if kinds == {"INTERNAL"} else None


def is_exterior(data: IfcData, wall, sides: tuple[int, int, int]) -> tuple[bool | None, bool]:
    """(whether the wall is exterior, whether space boundaries had to be overruled).

    The property decides; without it the space boundaries, unless they call a wall external that has rooms on both
    sides (some authoring tools do); without both the rooms found by `room_sides`. None: nothing tells.
    """
    both, first, second = sides
    value = property_external(data, wall)
    if value is not None:
        return value, False
    value = boundary_external(wall)
    if value is not None:
        wrong = value and both > first + second
        return value and not wrong, wrong
    if not both + first + second:
        return None, False
    return first + second > both, False


# --- the script --------------------------------------------------------------------------


@register
class IfcWallCentreLines(IfcScript):
    """Draw the wall lines of every storey."""

    name = "Wall Centre Lines"
    description = "2D wall lines per storey (faces, centre, core or IFC axis), joined, open ends extended"
    reads_scene = False
    modifies_model = False
    edits_geometry = False

    def own_args(self, model) -> list[ArgDef]:
        """Line positions, storeys, curtain walls, joining, extending and room faces."""
        return [
            ArgDef("exterior", "Exterior Walls", "choice", default="OUTSIDE", choices=EXTERIOR_CHOICES),
            ArgDef("interior", "Interior Walls", "choice", default="MID", choices=INTERIOR_CHOICES),
            ArgDef("storey", "Storey Name Contains", "string", "", description="Blank: all storeys"),
            ArgDef(
                "group",
                "Group Storeys within (m)",
                "float",
                0.3,
                description="Draw storeys at nearly the same height, e.g. one per building part, as one plan. 0: off",
            ),
            ArgDef("curtain_walls", "Include Curtain Walls", "bool", False),
            ArgDef(
                "tolerance",
                "Join Tolerance (m)",
                "float",
                0.1,
                description="How far walls may be apart, beyond their thickness, and still be joined",
            ),
            ArgDef(
                "dissolve",
                "Dissolve Parallel Lines within (m)",
                "float",
                0.0,
                description="Move parallel lines closer than this onto the longest one, e.g. for walls drawn as one "
                "wall per layer. 0: off",
            ),
            ArgDef(
                "extend",
                "Extend Open Ends up to (m)",
                "float",
                10.0,
                description="Carry lines that end in the open straight on to the next line, to split large spaces. "
                "0: off",
            ),
            ArgDef(
                "room_faces",
                "Create Room Faces",
                "bool",
                False,
                description="Add a face per closed loop, e.g. for 'Create Spaces From Diagram'",
            ),
        ]

    def run_ifc(self, model, data, args, ctx) -> bool:
        """One line set per storey, or group of storeys at one height, with walls."""
        groups = self._group_by_level(data, self._walls_by_storey(data, args), args["group"])
        if not groups:
            ctx.error("No walls found" + (f" on storeys containing '{args['storey']}'" if args["storey"] else ""))
            return False
        self.data, self.materials = data, Materials(data)
        self.footprints = Footprints(data)
        self.notes: dict[str, list[str]] = {}
        self._centres: dict[int, np.ndarray] = {}
        total = 0
        for k, (storeys, elements) in enumerate(groups):
            ctx.progress(k / len(groups), "walls")
            walls = [w for w in (self._wall(e) for e in elements) if w is not None]
            if not walls:
                continue
            # the first storey of a group is the one with the most walls: it gives the name and the height
            storey = storeys[0] if storeys else None
            name = data.storey_names[storey.id()] if storey is not None else "No Storey"
            if len(storeys) > 1:
                name += f" +{len(storeys) - 1}"
                ctx.info(f"{name}: grouped {', '.join(data.storey_names[s.id()] for s in storeys)}")
            z = self._elevation(storey, elements)
            segments = core.join(walls, args["exterior"], args["interior"], max(args["tolerance"], 0.0))
            segments = core.dissolve_parallel(segments, args["dissolve"])
            verts, edges = core.graph(segments)
            extensions = core.extend_open_ends(verts, edges, args["extend"])
            if extensions:
                verts, edges = core.graph(segments + extensions)
            faces, links = [], 0
            if args["room_faces"]:
                verts, edges, links = core.connect_islands(verts, edges, walls)
                faces = core.room_faces(verts, edges, walls)
            ctx.line_sets.append(
                {"name": name, "points": [(x, y, z) for x, y in verts], "edges": edges, "faces": faces}
            )
            total += len(walls)
            outer = sum(w.exterior for w in walls)
            rooms = f", {len(faces)} room faces" if args["room_faces"] else ""
            if links:
                rooms += f" ({links} lines added around enclosed blocks)"
            extended = f", {len(extensions)} extension lines" if extensions else ""
            counts = f"{len(walls)} walls ({outer} exterior), {len(edges)} edges{extended}{rooms}"
            ctx.info(f"{name}: {counts} at z = {z:.2f} m")
            if args["room_faces"] and not faces:
                ctx.warning(f"{name}: the wall lines enclose no room")
        for text, names in self.notes.items():
            report = ctx.info if text.startswith("reference line") else ctx.warning
            more = f" and {len(names) - 5} more" if len(names) > 5 else ""
            report(f"{len(names)} walls, {text}: {', '.join(names[:5])}{more}")
        ctx.info(f"{total} walls on {len(ctx.line_sets)} plans")
        return bool(ctx.line_sets)

    def _group_by_level(self, data, groups, tolerance: float) -> list[tuple[list, list]]:
        """[(storeys, walls)]: storeys within `tolerance` of the lowest one of a group are drawn together."""
        merged: list[list] = []  # [level of the lowest storey, [(storey, walls)]]
        for storey, walls in groups:  # sorted from the lowest storey up, walls without a storey last
            if storey is None:
                merged.append([None, [(storey, walls)]])
                continue
            level = self._level(data, storey)
            if tolerance > 0 and merged and level - merged[-1][0] <= tolerance:
                merged[-1][1].append((storey, walls))
            else:
                merged.append([level, [(storey, walls)]])
        out = []
        for _level, members in merged:
            members.sort(key=lambda m: -len(m[1]))
            out.append(([s for s, _w in members if s is not None], [w for _s, walls in members for w in walls]))
        return out

    def _walls_by_storey(self, data, args) -> list[tuple]:
        """[(storey or None, walls)] from the lowest storey up, filtered by name."""
        elements = data.by_type("IfcWall")
        if args["curtain_walls"]:
            elements += data.by_type("IfcCurtainWall")
        ids = {e.id() for e in elements}
        groups: dict = {}
        for e in sorted(elements, key=lambda e: e.id()):
            parts = [p for rel in getattr(e, "IsDecomposedBy", ()) or () for p in rel.RelatedObjects]
            if any(p.id() in ids for p in parts):
                continue  # a wall made of walls: the parts are drawn
            groups.setdefault(data.storey_of(e), []).append(e)
        wanted = str(args["storey"]).strip().lower()
        out = [
            (s, walls)
            for s, walls in groups.items()
            if not wanted or (s is not None and wanted in data.storey_names[s.id()].lower())
        ]
        return sorted(out, key=lambda g: (g[0] is None, self._level(data, g[0]) if g[0] is not None else 0.0))

    @staticmethod
    def _level(data, storey) -> float:
        """Elevation (m) of a storey."""
        if storey.ObjectPlacement is not None:
            return float(data.placement(storey)[2, 3])
        return float(storey.Elevation or 0.0) * data.scale - float(data.site_offset[2])

    def _elevation(self, storey, elements) -> float:
        """Height of a storey's plan: the storey elevation, without a storey the lowest wall base."""
        if storey is not None:
            return self._level(self.data, storey)
        return min(float(self.data.placement(e)[2, 3]) for e in elements)

    def _note(self, text: str, wall):
        """Remember a wall for a summary message."""
        self.notes.setdefault(text, []).append(self.data.element_names[wall.id()])

    def _wall(self, element) -> core.Wall | None:
        """The plan description of one wall, None (with a note) if it has no usable geometry."""
        data = self.data
        placement = data.placement(element)
        assembly = self.materials.assembly(element)
        usage = assembly is not None and assembly.has_usage and assembly.axis == 1 and assembly.thickness > 0
        line = axis_line(data, element)
        verts = None
        lateral = placement[:2, 1]
        if line is None:
            verts = body_vertices(data, element)
            found = _fallback_line(placement, verts)
            if found is None:
                self._note("skipped, neither an axis nor a body", element)
                return None
            line, lateral = found
            self._note("reference line taken from the body (no Axis representation)", element)
        first = line[1] - line[0]
        if np.dot(core.left(first), lateral) < 0:  # the left of the line must be the wall's +Y
            line = line[::-1]
        if usage:
            ends = (assembly.offset, assembly.offset + assembly.sense * assembly.thickness)
            lo, hi = min(ends), max(ends)
        else:
            if verts is None:
                verts = body_vertices(data, element)
            found = _lateral_range(line, verts)
            if found is None:
                half = self.materials.thickness(element) / 2
                if not half:
                    self._note("without a thickness: only the axis is drawn", element)
                found = (-half, half)
            lo, hi = found
        wall = core.Wall(line, lo, hi, core_position(assembly, lo, hi), name=data.element_names[element.id()])

        sides = room_sides(wall, self.footprints.at(float(placement[2, 3])))
        _both, first_side, second_side = sides
        exterior, overruled = is_exterior(data, element, sides)
        if exterior is None:
            self._note("with no property or space to tell whether they are exterior: taken as interior", element)
        if overruled:
            self._note("marked external by space boundaries but with rooms on both sides: taken as interior", element)
        wall.exterior = bool(exterior)
        if wall.exterior:
            if first_side != second_side:
                wall.inside = -1 if first_side > second_side else 1
            else:
                # no rooms to tell: the inside is the side towards the middle of the building
                middle = self._centre(element)
                mid = line.mean(axis=0)
                wall.inside = 1 if np.dot(middle - mid, core.left(line[-1] - line[0])) > 0 else -1
                self._note("exterior without a room on one side: inside guessed from the building centre", element)
        return wall

    def _centre(self, element) -> np.ndarray:
        """Mean position (plan) of the walls of the element's storey."""
        storey = self.data.storey_of(element)
        key = storey.id() if storey is not None else 0
        if key not in self._centres:
            points = [
                self.data.placement(w)[:2, 3] if (line := axis_line(self.data, w)) is None else line.mean(axis=0)
                for w in self.data.by_type("IfcWall")
                if self.data.storey_of(w) == storey
            ]
            self._centres[key] = np.mean(points, axis=0) if points else np.zeros(2)
        return self._centres[key]
