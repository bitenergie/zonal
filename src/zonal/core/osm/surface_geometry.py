"""The checks and repairs of surface polygons before OpenStudio gets them (those of the SketchUp plugin's check_model_object).

No OpenStudio here: `SurfaceGeometry` turns the faces of a scene into the polygons of base surfaces and sub surfaces.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import TYPE_CHECKING

import numpy as np

from ..geom.geometry import (
    best_fit_plane,
    dot,
    inset,
    keep_off,
    max_plane_distance,
    point_in_polygon,
    polygon_area,
    polygon_normal_unit,
    project_to_plane,
    simplify,
    sub,
)
from .gltf_reader import Face
from .gltf_reader import extra_text as _s

if TYPE_CHECKING:
    from .osm_builder import BuildOptions

MIN_AREA = 1e-6  # m2: smaller polygons are degenerate
FULL_MARGIN = 0.01  # share of its area an opening loses when it fills its whole surface
EDGE_GAP = 0.001  # m: distance of exterior openings to the edge of their surface
JOIN_DIST = 0.01  # m: EnergyPlus joins corners this close


def collapses(pts) -> bool:
    """Whether fewer than 3 corners are left once EnergyPlus has joined those closer than `JOIN_DIST`."""
    left = []
    for p in pts:
        if not left or math.dist(p, left[-1]) > JOIN_DIST:
            left.append(p)
    while len(left) > 1 and math.dist(left[0], left[-1]) <= JOIN_DIST:
        left.pop()
    return len(left) < 3


class SurfaceGeometry:
    """Polygons of the base surfaces and sub surfaces of a model.

    `prepare` checks every face once, before any OpenStudio object is made, so it does not matter to the checks how the
    objects are made afterwards (`bulk_load` or one by one).

    Attributes:
        base: id of a base surface face -> its polygon, None if the face cannot be used.
        polys: Base surface name -> (polygon, unit normal, space name).
        subs: id of a sub surface face -> (base surface name, polygon), None if the face cannot be used.
        outlines: id of a sub surface face made smaller -> its original polygon.
        strips: Names of surfaces left out because EnergyPlus would collapse them.
    """

    def __init__(self, opts: BuildOptions, warn: Callable[[str], None]):
        self.opts, self.warn = opts, warn
        self.base: dict[int, list | None] = {}
        self.polys: dict[str, tuple] = {}
        self.subs: dict[int, tuple | None] = {}
        self.outlines: dict[int, list] = {}
        self.strips: set[str] = set()
        self._index = None  # numpy view of `polys`, see _base_index

    def prepare(self, base: list[tuple[Face, str]], subs: list[Face]):
        """Check all base surfaces (with their types), then the sub surfaces on them."""
        for f, t in base:
            poly = self.sanitize(f.polygon, f.name)
            if poly is not None:
                poly = self.orient(poly, t, f.name)
                self.polys[f.name] = (poly, polygon_normal_unit(poly), self.space_of(f))
            self.base[id(f)] = poly
        self.prepare_sub_surfaces(subs)

    def space_of(self, f: Face) -> str:
        """Name of the space of a base surface."""
        return _s(f.extras, "spaceName") or self.opts.default_space_name

    def sanitize(self, poly, name: str):
        """Drop duplicate / collinear vertices and project out-of-plane vertices onto the best-fit plane.

        Returns None (with a warning) when no valid polygon is left (fewer than 3 vertices / no area).
        """
        pts = simplify([tuple(p) for p in poly])
        if len(pts) < 3:
            self.warn(f"{name}: fewer than 3 distinct vertices, skipped")
            return None
        centroid, n = best_fit_plane(pts)
        if n == (0.0, 0.0, 0.0) or polygon_area(pts) < MIN_AREA:
            # nearly collinear points have a normal but no area: OpenStudio's constructors refuse such a polygon,
            # the OSM text loader does not
            self.warn(f"{name}: degenerate polygon (no area), skipped")
            return None
        if collapses(pts):
            self.strips.add(name)
            self.warn(f"{name}: less than 1 cm wide, EnergyPlus cannot use it, skipped")
            return None
        worst = max_plane_distance(pts, centroid, n)
        if worst > self.opts.plane_fix_tol:
            if worst > self.opts.plane_warn_dist:
                self.warn(f"{name}: vertices were {worst:.3f} m out of plane, projected onto the best-fit plane")
            pts = project_to_plane(pts, centroid, n)
        return pts

    def orient(self, poly, surface_type: str, name: str):
        """Floors must face down and roofs / ceilings up: reverse an upside-down polygon (with a warning)."""
        nz = polygon_normal_unit(poly)[2]
        if (surface_type == "Floor" and nz > 1e-6) or (surface_type == "RoofCeiling" and nz < -1e-6):
            self.warn(f"{name}: {surface_type} surface was upside-down, fixed")
            return poly[::-1]
        return poly

    def conform_to_parent(self, poly, parent: str, name: str):
        """Make a sub surface polygon agree with its base surface: face the same way, lie in its plane.

        Only acts on a polygon that is nearly parallel to / close to the parent plane (like the plugin's
        "inside-out" and "not in the same plane" fixes); anything else is returned unchanged.
        """
        ppoly, pn, _sp = self.polys[parent]
        n = polygon_normal_unit(poly)
        c = dot(n, pn)
        if abs(c) < self.opts.sub_parallel:
            return poly
        dist = max(abs(dot(pn, sub(p, ppoly[0]))) for p in poly)
        if dist > self.opts.sub_plane_dist:
            return poly
        if c < 0:
            self.warn(f"sub surface '{name}': inside-out (normal opposes its base surface), fixed")
            poly = poly[::-1]
        if dist > self.opts.plane_fix_tol:
            if dist > self.opts.plane_warn_dist:
                self.warn(f"sub surface '{name}': not in the plane of '{parent}' ({dist:.3f} m), projected onto it")
            poly = project_to_plane(poly, ppoly[0], pn)
        return poly

    def locate_parent(self, poly, ex, name: str = ""):
        """(base surface name | None, sub surface polygon fixed to lie in / face like that surface).

        Order: the ``surfaceName`` extra, a strict geometric match (same plane and facing, inside the base
        polygon), then a relaxed one (flipped and / or slightly off the plane, inside after projection).
        """
        pname = _s(ex, "surfaceName")
        if pname in self.polys:
            return pname, self.conform_to_parent(poly, pname, name)
        names, normals, offsets = self._base_index()
        if not names:
            return None, poly
        n = np.array(polygon_normal_unit(poly))
        pts = np.array(poly).reshape(-1, 3)
        # vectorised normal + plane prefilter; the exact point-in-polygon test only runs on the survivors
        cos = normals @ n
        dist = np.abs(pts @ normals.T - offsets).max(axis=0)  # worst vertex distance to each base plane
        strict = (cos > 0.999) & (np.abs(offsets - normals @ pts[0]) < 1e-3)
        for k in np.nonzero(strict)[0].tolist():
            bpoly, pn, _sp = self.polys[names[k]]
            if all(point_in_polygon(p, bpoly, pn, 1e-3) for p in poly):
                return names[k], poly
        relaxed = (np.abs(cos) >= self.opts.sub_parallel) & (dist <= self.opts.sub_plane_dist) & ~strict
        best = None
        for k in np.nonzero(relaxed)[0].tolist():
            bpoly, pn, _sp = self.polys[names[k]]
            proj = project_to_plane(poly, bpoly[0], pn)
            if all(point_in_polygon(p, bpoly, pn, 1e-3) for p in proj) and (best is None or dist[k] < best[0]):
                best = (float(dist[k]), names[k])
        if best is None:
            return None, poly
        return best[1], self.conform_to_parent(poly, best[1], name)

    def contained(self, poly, parent: str, tol: float = 1e-3) -> bool:
        """All sub surface vertices lie in (or on the border of) the base surface (the plug-in's "not contained" check)."""
        bpoly, pn, _sp = self.polys[parent]
        return all(point_in_polygon(p, bpoly, pn, tol) for p in poly)

    def dividing(self, poly, tol: float = 1e-3) -> list[str]:
        """Base surfaces a sub surface cuts through (the plug-in's "divides its base surface" check), [] if it does not.

        A strip window running from edge to edge splits its wall into two meshes (two base surfaces): it touches
        (an edge of) each of them but is contained by none. At least two coplanar base surfaces must hold two or
        more of its vertices on or inside their outline.
        """
        names, normals, offsets = self._base_index()
        if len(names) < 2:
            return []
        n = np.array(polygon_normal_unit(poly))
        coplanar = (np.abs(normals @ n) > 0.999) & (np.abs(offsets - normals @ np.array(poly[0])) < tol * 10)
        hit = []
        for k in np.nonzero(coplanar)[0].tolist():
            bpoly, pn, _sp = self.polys[names[k]]
            if sum(point_in_polygon(p, bpoly, pn, tol) for p in poly) >= 2:
                hit.append(names[k])
        return hit if len(hit) >= 2 else []

    def _base_index(self):
        """(names, unit normals, plane offsets) of all base surfaces in insertion order, rebuilt when it grew."""
        if self._index is None or len(self._index[0]) != len(self.polys):
            names = list(self.polys)
            normals = np.array([self.polys[k][1] for k in names]).reshape(-1, 3)
            firsts = np.array([self.polys[k][0][0] for k in names]).reshape(-1, 3)
            self._index = (names, normals, np.einsum("ij,ij->i", normals, firsts))
        return self._index

    def prepare_sub_surface(self, f: Face):
        """``(base surface name, polygon)`` of a sub surface after the geometry checks, None (with a warning) to skip it.

        Faces without a parent, not contained by it or dividing it are skipped.
        """
        ex = f.extras
        poly = self.sanitize(f.polygon, f.name)
        if poly is None:
            return None
        parent, poly = self.locate_parent(poly, ex, f.name)
        if parent is not None:
            poly = self.sanitize(poly, f.name)  # conforming to the parent can collapse a sliver
            if poly is None:
                return None
        if parent is not None and not self.contained(poly, parent):
            # an explicit surfaceName is trusted for the plane, but the plugin still demands containment
            cut = self.dividing(poly)
            self.warn(
                f"sub surface '{f.name}': divides its base surface ({', '.join(cut)}), skipped"
                if cut
                else f"sub surface '{f.name}': not contained by its base surface '{parent}', skipped"
            )
            return None
        if parent is None:
            cut = self.dividing(poly)
            self.warn(
                f"sub surface '{f.name}': divides its base surface ({', '.join(cut)}), skipped"
                if cut
                else f"sub surface '{f.name}': no parent surface found, skipped"
            )
            return None
        return parent, poly

    def prepare_sub_surfaces(self, faces: list):
        """Fill `subs` for all sub surfaces and make those smaller that leave nothing of their base surface.

        EnergyPlus needs some area around the openings, but Revit's gbXML gives every window a piece of wall of its
        own size. One or more openings that fill their surface lose about 1 % of their area along the edges; their
        partners on the other side too, so that pairs stay equal.
        """
        on = {}
        for f in faces:
            result = self.subs[id(f)] = self.prepare_sub_surface(f)
            if result is not None:
                on.setdefault(result[0], []).append(f)
        full, by_name = [], {f.name: f for f in faces}
        for parent, own in on.items():
            room = polygon_area(self.polys[parent][0])
            areas = [polygon_area(p[1]) for f in own if (p := self.subs[id(f)])]  # all of `own` have one
            if 0.999 * room <= sum(areas) <= 1.001 * room:
                full += own
                continue
            for f, area in zip(own, areas):  # others lie in front of it: smaller edges do not help
                if area >= 0.999 * room:
                    self.warn(f"sub surface '{f.name}': same size as its base surface '{parent}', skipped")
                    self.subs[id(f)] = None
        partners = [by_name.get(_s(f.extras, "outsideBoundaryConditionObjectName")) for f in full]
        smaller = {id(f): (f, p) for f in [*full, *partners] if f is not None and (p := self.subs[id(f)]) is not None}
        for key, (f, (parent, poly)) in smaller.items():
            edges = sum(math.dist(a, b) for a, b in zip(poly, [*poly[1:], poly[0]]))
            less = inset(poly, FULL_MARGIN * polygon_area(poly) / edges)
            if not self.contained(less, parent) or not 0.9 < polygon_area(less) / polygon_area(poly) < 1.0:
                self.warn(f"sub surface '{f.name}': same size as its base surface '{parent}', skipped")
                self.subs[key] = None
                continue
            self.outlines[key] = poly
            self.subs[key] = (parent, less)
        if made := [f.name for f, _p in smaller.values() if id(f) in self.outlines]:
            self.warn(
                f"{len(made)} window(s) or door(s) filled their whole surface and were made {FULL_MARGIN:.0%} "
                f"smaller: {', '.join(made[:5])}{', ...' if len(made) > 5 else ''}"
            )

        # EnergyPlus rounds when it checks whether a wall surrounds its window: one on the edge may count as outside
        paired = {_s(f.extras, "outsideBoundaryConditionObjectName") for f in faces}
        for f in faces:
            if (prepared := self.subs[id(f)]) is None or f.name in paired:
                continue
            if _s(f.extras, "outsideBoundaryConditionObjectName"):
                continue
            parent, poly = prepared
            less = keep_off(poly, self.polys[parent][0], EDGE_GAP)
            if less != poly and self.contained(less, parent):
                self.outlines.setdefault(id(f), poly)
                self.subs[id(f)] = (parent, less)
