"""Check System: problems of a tree as a list and on its nodes (imports bpy).

The list is in `WindowManager.zonal`. Once a tree was checked, every change of it or of the scene checks it again.
"""

from __future__ import annotations

import json
import textwrap

import bpy
from bpy.app.handlers import persistent

from ...core.hvac import catalog as C
from ...core.hvac import topology
from ...core.hvac.overrides import RADIANT_SURFACES
from ...core.inspector import inspector_schema as S
from ...core.inspector import schedule_rules as R
from ...core.osm import ddy
from ...i18n import pgettext
from ..data import session, surface_data
from ..edit.surface_ops import _surface_type, is_loose
from . import tree as T
from .snapshot import node_uids, read_tree
from .zones import zones_of_spaces

ICONS = {"ERROR": "CANCEL", "WARNING": "ERROR"}
# told by the line "Missing" of the node already
_MISSING = {"NO_SUPPLY", "NO_DEMAND", "EMPTY_PART", "NO_ZONES", "EMPTY_DUCT"}
_LINE = 40  # characters that fit on a node
_DELAY = 0.3  # seconds from a change of the scene to the next check: dragging an object changes it all the time

# Found by the last Check System, by scene; reading templates takes too long
_design_days: dict[str, bool] = {}  # whether a template has some
_template_sources: dict[str, frozenset[str]] = {}  # constructions of the templates with a heat source
_template_schedules: dict[str, dict[str, tuple[float, float]]] = {}  # their schedules, see `Facts.schedules`
_built: dict[str, dict[str, tuple]] = {}  # `Facts.heated` of a model built for the zones the objects cannot tell
_FOUND = (_design_days, _template_sources, _template_schedules, _built)


def has_design_days(scene) -> bool | None:
    """Whether the .ddy file or a template has design days; None = no Check System looked into the templates yet."""
    from ..panels.inspector import get_item

    item = get_item(scene, "WeatherFile", "Weather File")
    if item and item.ddyPath and ddy.read(bpy.path.abspath(item.ddyPath)):
        return True
    return _design_days.get(scene.name)


def schedule_ranges(scene, spec) -> dict[str, tuple[float, float]]:
    """`topology.Facts.schedules` for the schedules a specification uses."""
    from ..panels.inspector import field_values, store_items

    used = {name for n in spec.nodes for name in C.schedules_of(n)}
    found = {}
    for item in store_items(scene, "ScheduleConstant"):
        if item.name in used:
            values = field_values(item, S.TYPES["ScheduleConstant"])
            rules, days = R.loads(values.get("rules")), R.loads_days(values.get("dayProfiles"))
            found[item.name] = R.value_range(float(values.get("scheduleValue") or 0.0), rules, days)
    # those of a template win, as in the export; the value of a constant one can be edited
    fixed = {k: v for k, v in _template_schedules.get(scene.name, {}).items() if k in used}
    return found | {k: v for k, v in fixed.items() if k not in found or v[0] != v[1]}


def template_schedules(scene) -> dict[str, tuple[float, float]]:
    """Lowest and highest value of all schedules of the templates; the first template with a name wins."""
    from ...core.hvac.compiler import schedule_range
    from ..panels.inspector import template_models

    found = {}
    for schedule in (s for m in template_models(scene) for s in m.getSchedules()):
        if schedule.nameString() not in found and (values := schedule_range(schedule)):
            found[schedule.nameString()] = values
    return found


def heated_in_model(context) -> dict[str, tuple]:
    """`topology.Facts.heated` of the model the export would make, without its systems; the scene stays as it is."""
    from ...core.hvac.compiler import heated_surfaces as of_zones
    from ...core.osm.osm_builder import build_model
    from ..io.exporters import build_options, export_targets, scene_faces

    overrides = export_targets(context, False)
    opts = build_options(context, overrides, scale=context.scene.unit_settings.scale_length or 1.0)
    faces = scene_faces(context, overrides, opts.scale, sync=False)
    faces.scene_extras.pop("zonalHvac", None)
    model, _report = build_model(faces, opts)
    return of_zones(model.getThermalZones())


def heated_surfaces(scene, zones: dict[str, str]) -> dict[str, tuple] | None:
    """`topology.Facts.heated` for the zones where every floor, ceiling and wall tells its construction.

    The others have it from a default construction set, which only a model can follow: they are known after the
    operator has built one (`_built`).
    """
    from ..panels.inspector import space_collection_of, store_items

    if scene.name not in _template_sources:
        return None
    items = store_items(scene, "Construction")
    sources = _template_sources[scene.name] - {c.name for c in items} | {c.name for c in items if c.sourceAfterLayer}
    found, unknown = {zone: [] for zone in zones.values()}, set()
    for space, zone in zones.items():
        for ob in space_collection_of(scene, space).objects:
            if ob.type != "MESH" or not ob.data.polygons or is_loose(ob):
                continue
            kind = _surface_type(ob, ob.data.polygons[0])
            if kind not in topology.SURFACE_TYPES["AllSurfaces"]:
                continue
            partner = ob.zonal.adjacentSurface
            sides = [ob, partner] if partner else [ob]
            names = {surface_data.value(o, "constructionName") for o in sides}
            if names & sources:
                found[zone].append((kind, min(o.name for o in sides)))
            elif "" in names and sources:
                unknown.add(zone)
    built = _built.get(scene.name, {})
    known = {zone: tuple(slabs) for zone, slabs in found.items() if zone not in unknown}
    known |= {zone: built[zone] for zone in unknown if zone in built}
    return {name: known[zone] for space, zone in zones.items() if zone in known for name in (space, zone)}


def is_radiant(spec) -> bool:
    """Whether a specification has a system that needs surfaces with a heat source."""
    return any(C.field_of(n.type, RADIANT_SURFACES) for n in spec.nodes)


def facts(scene, spec) -> topology.Facts:
    """What the checks of a specification need to know about the building."""
    from ..panels.inspector import store_items

    zones = zones_of_spaces(scene)
    items = store_items(scene, "ThermalZone")

    def having(controlled) -> frozenset:
        """Names of the zones, and of their spaces."""
        controlled = {z.name for z in items if controlled(z)}
        return frozenset(n for space, zone in zones.items() if zone in controlled for n in (space, zone))

    return topology.Facts(
        having(lambda z: z.heatingSetpoint or z.coolingSetpoint),
        has_design_days(scene),
        frozenset({*zones, *zones.values()}),
        having(lambda z: z.humidifyingSetpoint or z.dehumidifyingSetpoint),
        heated_surfaces(scene, zones) if is_radiant(spec) else None,
        schedule_ranges(scene, spec),
    )


def check(tree):
    """Fill the list of the session with the problems of a tree."""
    scene = bpy.context.scene
    names = {uid: getattr(tree.nodes[name], "label", "") or name for name, uid in node_uids(tree).items()}
    spec = read_tree(tree)
    issues = topology.analyse(spec, facts(scene, spec)).issues
    rows = [
        (i.code, i.severity.upper(), topology.message(i, lambda uid: names.get(uid, uid), pgettext), json.dumps(i.uids))
        for i in sorted(issues, key=lambda i: i.severity != topology.ERROR)
    ]
    state = session.state()
    if state.hvac_checked == tree.name and rows == [(r.code, r.severity, r.message, r.uids) for r in state.hvac_issues]:
        return issues  # the chosen line stays chosen
    state.hvac_index = -1
    state.hvac_issues.clear()
    for values in rows:
        row = state.hvac_issues.add()
        row.code, row.severity, row.message, row.uids = values
    state.hvac_checked = tree.name
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type in ("NODE_EDITOR", "VIEW_3D"):
                area.tag_redraw()
    return issues


def recheck(tree):
    """Keep the marks true: check a tree again after a change, if it was checked before."""
    if session.state().hvac_checked == tree.name:
        check(tree)


def recheck_scene():
    """Check the tree of the list again, after a change of the zones, the weather file, a schedule, ..."""
    tree = bpy.data.node_groups.get(session.state().hvac_checked)
    if T.is_hvac(tree):
        check(tree)


@persistent
def _scene_changed(_scene=None, _depsgraph=None):
    """Values of the Inspector and the rooms count too; a timer checks once for many changes."""
    if session.state().hvac_checked and not bpy.app.timers.is_registered(recheck_scene):
        bpy.app.timers.register(recheck_scene, first_interval=_DELAY)


@persistent
def _file_opened(_path=None):
    """The problems belong to the file that was open before."""
    for found in _FOUND:
        found.clear()
    state = session.state()
    state.hvac_index, state.hvac_checked = -1, ""
    state.hvac_issues.clear()


def draw_issues(node, layout):
    """The problems of a node on the node itself."""
    state = session.state()
    if state.hvac_checked != node.id_data.name:
        return
    for row in state.hvac_issues:
        if row.code in _MISSING or node.uid not in row.uids:
            continue
        col = layout.column(align=True)
        col.alert = row.severity == "ERROR"
        text = row.message.removeprefix(f"{node.title()}: ")
        for i, line in enumerate(textwrap.wrap(text, _LINE)):
            col.label(text=line, translate=False, icon="BLANK1" if i else ICONS[row.severity])


def issue_picked(self, context):
    """Clicking a row selects the nodes of the problem and shows them."""
    tree = bpy.data.node_groups.get(self.hvac_checked)
    if tree is None or not 0 <= self.hvac_index < len(self.hvac_issues):
        return
    uids = json.loads(self.hvac_issues[self.hvac_index].uids)
    nodes = {uid: name for name, uid in node_uids(tree).items()}
    chosen = [tree.nodes[nodes[u]] for u in uids if u in nodes]
    if not chosen:
        return
    for n in tree.nodes:
        n.select = n in chosen
    tree.nodes.active = chosen[0]


class NODE_OT_zonal_hvac_check(bpy.types.Operator):
    """List the problems of the HVAC systems."""

    bl_idname = "node.zonal_hvac_check"
    bl_label = "Check System"
    bl_description = "List what OpenStudio or EnergyPlus would not accept, and mark the nodes"

    @classmethod
    def poll(cls, context):
        """There is a tree."""
        return shown_tree(context) is not None

    def execute(self, context):
        """Check the tree of the editor, elsewhere the exported one."""
        from ..panels.inspector import template_models

        scene, tree = context.scene, shown_tree(context)
        for found in _FOUND:
            found.pop(scene.name, None)
        try:
            models = template_models(scene)
            _design_days[scene.name] = any(len(m.getDesignDays()) for m in models)
            constructions = [m.getConstructionWithInternalSources() for m in models]
            _template_sources[scene.name] = frozenset(c.nameString() for found in constructions for c in found)
            _template_schedules[scene.name] = template_schedules(scene)
            if is_radiant(read_tree(tree)):
                zones = zones_of_spaces(scene)
                if set(zones.values()) - (heated_surfaces(scene, zones) or {}).keys():
                    _built[scene.name] = heated_in_model(context)
        except Exception as e:  # without OpenStudio nobody can look into a template
            print(f"Zonal: Check System could not look into the templates: {e}")
        issues = check(tree)
        errors = sum(i.severity == topology.ERROR for i in issues)
        if issues:
            self.report({"WARNING"}, f"{errors} error(s), {len(issues) - errors} warning(s)")
        else:
            self.report({"INFO"}, "No problems found")
        return {"FINISHED"}


def shown_tree(context):
    """The tree of the node editor, elsewhere the exported one."""
    space = context.space_data
    tree = space.node_tree if space and space.type == "NODE_EDITOR" else None
    return tree if T.is_hvac(tree) else context.scene.zonal.hvac_tree


class ZONAL_UL_hvac_issues(bpy.types.UIList):
    """Problems found by Check System."""

    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        """Draw the text with the icon of its severity."""
        layout.label(text=item.message, translate=False, icon=ICONS[item.severity])


def draw_check(layout, context):
    """Button, list and the whole text of the chosen problem."""
    layout.operator("node.zonal_hvac_check", icon="CHECKMARK")
    state, tree = session.state(context), shown_tree(context)
    if tree is None or state.hvac_checked != tree.name:
        return
    if not state.hvac_issues:
        layout.label(text="No problems found", icon="CHECKMARK")
        return
    layout.template_list("ZONAL_UL_hvac_issues", "", state, "hvac_issues", state, "hvac_index", rows=5)
    if 0 <= state.hvac_index < len(state.hvac_issues):
        width = max(24, int(getattr(context.region, "width", 300) / 7.5))
        col = layout.box().column(align=True)
        for line in textwrap.wrap(state.hvac_issues[state.hvac_index].message, width):
            col.label(text=line, translate=False)


CLASSES = (NODE_OT_zonal_hvac_check, ZONAL_UL_hvac_issues)


def register():
    """Register the command and the list, and listen to changes."""
    for c in CLASSES:
        bpy.utils.register_class(c)
    T.LISTENERS.append(recheck)
    bpy.app.handlers.depsgraph_update_post.append(_scene_changed)
    bpy.app.handlers.load_post.append(_file_opened)


def unregister():
    """Undo `register`."""
    bpy.app.handlers.load_post.remove(_file_opened)
    bpy.app.handlers.depsgraph_update_post.remove(_scene_changed)
    if bpy.app.timers.is_registered(recheck_scene):
        bpy.app.timers.unregister(recheck_scene)
    T.LISTENERS.remove(recheck)
    for found in _FOUND:
        found.clear()
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
