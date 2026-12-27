"""Script "Spaces": one OpenStudio space per IfcSpace, made of the faces of its solid.

With the wall position "Mid wall" the facing walls of neighbouring spaces are moved to the middle of the wall
between them and ceilings are raised to the floor above (see `spaces_core`), so the surfaces can be matched.
"""

from __future__ import annotations

from collections import Counter

from ...core.osm.gltf_reader import Face as GFace
from ...core.scripts_core import ArgDef, register
from . import geom
from . import spaces_core as core
from .source import IfcData, IfcScript, build_faces

GROUND_TOL = 0.3  # m: unmatched floors this close to the ground level lie on the ground
_TYPES = {"RoofCeiling": "Roof", "Floor": "Floor", "Wall": "Wall"}


def is_external(data: IfcData, space) -> bool:
    """Whether the file marks the space as outside (Pset_SpaceCommon, IFC2X3 / IFC4 attribute)."""
    if data.prop(space, "Pset_SpaceCommon", "IsExternal") is True:
        return True
    return "EXTERNAL" in (getattr(space, "InteriorOrExteriorSpace", None), getattr(space, "PredefinedType", None))


def _listed(names, limit: int = 8) -> str:
    """The first names, comma separated, and how many more there are."""
    more = f" and {len(names) - limit} more" if len(names) > limit else ""
    return ", ".join(names[:limit]) + more


@register
class IfcSpaces(IfcScript):
    """Create OpenStudio spaces from the IfcSpace solids."""

    name = "Spaces"
    description = "One space per IfcSpace from its solid, matched surfaces, a thermal zone per space and its story"
    creates_geometry = True
    with_templates = True

    def own_args(self, model) -> list[ArgDef]:
        """Wall position, gaps, matching, zones and external spaces."""
        return [
            ArgDef(
                "position",
                "Wall Position",
                "choice",
                default="MID",
                choices=(("INSIDE", "Inside faces"), ("MID", "Mid wall")),
                description="Keep the room faces, or move facing walls to mid wall and ceilings up to the floor above",
            ),
            ArgDef("max_wall_gap", "Max Wall Gap (m)", "float", 0.6, description="Widest wall between two spaces"),
            ArgDef("max_slab_gap", "Max Slab Gap (m)", "float", 0.6, description="Thickest slab between two spaces"),
            ArgDef("match", "Match Surfaces", "bool", True, description="Split and pair coincident surfaces"),
            ArgDef("zones", "Thermal Zone per Space", "bool", True),
            ArgDef("skip_external", "Skip External Spaces", "bool", True, description="Spaces marked as external"),
        ]

    def run_ifc(self, model, data, args, ctx) -> bool:
        """Read the shells, move and match them, build the surfaces."""
        spaces, faces = self._shells(model, data, args, ctx)
        if not spaces:
            if not data.by_type("IfcSpace"):
                ctx.error("The file has no IfcSpace")
            else:
                ctx.error("No IfcSpace could be turned into a space")
            return False
        ctx.progress(0.5, "neighbours")
        gaps = max(args["max_wall_gap"], 0.0), max(args["max_slab_gap"], 0.0)
        plan = core.plan_offsets(faces, *gaps)
        if args["position"] == "MID":
            faces = self._move(faces, plan, spaces, data, ctx)
        elif plan.facing:
            ctx.warning(
                f"{len(plan.facing)} pairs of faces look at each other across a wall or slab and stay exterior: "
                "use the wall position 'Mid wall' to connect the spaces"
            )
        ctx.progress(0.7, "matching")
        polygons = [(f.space, p) for f in faces for p in core.split_holes(f)]
        kept = [(s, p) for s, p in polygons if core.usable(p)]
        if len(kept) < len(polygons):
            ctx.info(f"{len(polygons) - len(kept)} sliver faces dropped")
        if args["match"]:
            pieces = core.match_pieces(kept)
        else:
            pieces = [core.Piece(s, p) for s, p in kept]
        ctx.progress(0.85, "building")
        out = self._faces(model, data, spaces, pieces, args)
        report = build_faces(model, out, ctx, north_axis=data.north_axis)
        created = {data.space_names[s.id()] for s in spaces}
        leaky = sorted(
            s.nameString() for s in model.getSpaces() if s.nameString() in created and not s.isEnclosedVolume()
        )
        if leaky:
            ctx.warning(f"{len(leaky)} spaces are not enclosed volumes for OpenStudio, check them: {_listed(leaky)}")
        paired = sum(p.partner is not None for p in pieces)
        ctx.info(f"{len(spaces)} spaces, {len(out)} surfaces, {paired // 2} matched pairs")
        return report.surfaces > 0

    def _shells(self, model, data, args, ctx) -> tuple[list, list[core.Face]]:
        """The usable IfcSpaces and the faces of their solids (face.space indexes the list)."""
        existing = {s.nameString().lower() for s in model.getSpaces() if len(s.surfaces())}
        skipped: dict[str, list[str]] = {}
        spaces, faces, open_shells, failed = [], [], [], []
        everything = sorted(data.by_type("IfcSpace"), key=lambda s: data.space_names[s.id()])
        for k, space in enumerate(everything):
            ctx.progress(0.5 * k / len(everything), "spaces")
            name = data.space_names[space.id()]
            parts = [
                p
                for rel in getattr(space, "IsDecomposedBy", ()) or ()
                for p in rel.RelatedObjects
                if p.is_a("IfcSpace") and p.Representation is not None
            ]
            reason = ""
            if name.lower() in existing:
                reason = "already in the model"
            elif getattr(space, "PredefinedType", None) == "GFA":
                reason = "gross floor area spaces"
            elif args["skip_external"] and is_external(data, space):
                reason = "external"
            elif parts:
                reason = "divided into partial spaces"
            elif space.Representation is None:
                reason = "no geometry"
            if reason:
                skipped.setdefault(reason, []).append(name)
                continue
            try:
                verts, tris = geom.element_triangles(data, space)
            except ValueError as e:
                failed.append(f"{name} ({e})")
                continue
            if geom.signed_volume(verts, tris) < 0:
                tris = tris[:, ::-1]
            shell = core.shell_faces(len(spaces), verts, tris)
            if len(shell) < 4 or core.volume(shell) <= 1e-6:
                failed.append(f"{name} (not a solid)")
                continue
            if core.open_edges(verts, tris):
                open_shells.append(name)
            spaces.append(space)
            faces += shell
        for reason, names in skipped.items():
            report = ctx.warning if reason == "no geometry" else ctx.info
            report(f"{len(names)} spaces skipped, {reason}: {_listed(names)}")
        if failed:
            ctx.warning(f"{len(failed)} spaces skipped, unreadable geometry: {_listed(failed, 5)}")
        if open_shells:
            ctx.warning(f"{len(open_shells)} spaces are not closed solids: {_listed(open_shells)}")
        return spaces, faces

    def _move(self, faces, plan, spaces, data, ctx) -> list[core.Face]:
        """Apply the planned offsets space by space; spaces the offsets do not fit stay as they are."""
        out, unmoved, bent = [], [], []
        start = 0
        counts = Counter(f.space for f in faces)
        for k, space in enumerate(spaces):
            end = start + counts[k]
            result = core.move_faces(faces[start:end], plan.offsets[start:end])
            if result is None:
                unmoved.append(data.space_names[space.id()])
                out += faces[start:end]
            else:
                out += result[0]
                if result[1] > 0.01:
                    bent.append(f"{data.space_names[space.id()]} ({result[1]:.3f} m)")
            start = end
        walls = sum(1 for f, t in zip(faces, plan.offsets) if t > 1e-6 and abs(f.normal[2]) < core.HORIZONTAL)
        ceilings = sum(1 for f, t in zip(faces, plan.offsets) if t > 1e-6 and f.normal[2] >= core.HORIZONTAL)
        ctx.info(f"{walls} walls moved to mid wall, {ceilings} ceilings raised to the floor above")
        if unmoved:
            ctx.warning(f"Kept at the inside faces, the offsets do not fit the shape: {_listed(unmoved)}")
        if bent:
            ctx.warning(f"Faces could not all meet at their corners, check: {_listed(bent)}")
        if plan.mismatched:
            names = sorted({data.space_names[spaces[faces[i].space].id()] for pair in plan.mismatched for i in pair})
            ctx.warning(
                f"{len(plan.mismatched)} face pairs cannot share one plane (walls of different thickness): "
                f"{_listed(names)}"
            )
        return out

    def _faces(self, model, data, spaces, pieces, args) -> list[GFace]:
        """Builder faces: names, surface types, boundary conditions, story and zone."""
        polygons = [p.polygon for p in pieces]
        types = []
        for poly in polygons:
            nz = core.G.polygon_normal_unit(poly)[2]
            types.append("RoofCeiling" if nz >= core.HORIZONTAL else "Floor" if nz <= -core.HORIZONTAL else "Wall")
        floors = [min(v[2] for v in p) for p, t in zip(polygons, types) if t == "Floor"]
        ground = max(min(floors, default=0.0), 0.0) + GROUND_TOL

        taken = {s.nameString().lower() for s in model.getSurfaces()}
        counter: Counter = Counter()
        names = []
        for piece, t in zip(pieces, types):
            space = data.space_names[spaces[piece.space].id()]
            while True:
                counter[piece.space, t] += 1
                name = f"{space} {_TYPES[t]} {counter[piece.space, t]}"
                if name.lower() not in taken:
                    break
            taken.add(name.lower())
            names.append(name)

        out = []
        for k, (piece, t) in enumerate(zip(pieces, types)):
            space = spaces[piece.space]
            name = data.space_names[space.id()]
            extras = {"spaceName": name, "surfaceType": t}
            storey = data.storey_of(space)
            if storey is not None:
                extras["buildingStoryName"] = data.storey_names[storey.id()]
            if args["zones"]:
                extras["thermalZoneName"] = f"{name} Zone"  # OpenStudio renames a zone called like its space
            if piece.partner is not None:
                extras["outsideBoundaryCondition"] = "Surface"
                extras["outsideBoundaryConditionObjectName"] = names[piece.partner]
            elif t == "Floor":
                if min(v[2] for v in piece.polygon) <= ground:
                    extras["outsideBoundaryCondition"] = "Ground"
                else:
                    extras.update(outsideBoundaryCondition="Outdoors", sunExposure="NoSun")
            out.append(GFace(names[k], list(piece.polygon), extras, node_name=names[k]))
        return out
