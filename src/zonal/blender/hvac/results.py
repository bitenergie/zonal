"""Results of a simulation on the nodes of the exported system (imports bpy).

The file is the one of the *Results* panel. What was read is kept in this module: it is neither saved nor undone.
"""

from __future__ import annotations

from pathlib import Path

import bpy
import numpy as np
from bpy.app.handlers import persistent
from bpy.props import EnumProperty

from ...core.hvac import results as R
from ...i18n import pgettext
from ..icons import ik
from . import tree as T
from .snapshot import named_tree

STEP_HOURS = {"Hourly": 1.0, "Daily": 24.0}  # of the variable the Results panel animates

FREQUENCY = EnumProperty(
    name="Results",
    description="How often EnergyPlus writes the temperatures, flows and loads of the HVAC systems to its result file. "
    "Hourly values of a year need about 0.2 MB for each value",
    items=[
        ("NEVER", "Never", "No results of the systems"),
        ("Hourly", "Hourly", "Shows how the systems run; large files for buildings with many zones"),
        ("Daily", "Daily", "Mean values of each day"),
        ("Monthly", "Monthly", "Mean values of each month"),
    ],
    default="Hourly",
)
SHOW = EnumProperty(
    name="Show on Nodes",
    description="Results of the simulation on the nodes of the exported system",
    items=[
        ("NOTHING", "Nothing", "No results on the nodes"),
        ("PERIOD", "Period", "Range of the temperatures while there is flow, highest loads and energy"),
        ("FRAME", "Frame", "Values at the time of the current frame, with the timing of the Results panel"),
    ],
    default="PERIOD",
    update=lambda self, context: redraw(),
)

_loaded: R.Results | None = None
_nodes: dict[str, R.NodeResults] | None = None  # uid -> results, None = to be found again
_texts: dict[tuple[str, str], list[tuple[str, str]]] = {}  # (language, uid) -> lines of the whole period


def redraw():
    """Draw the node editors and side bars again."""
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type in ("NODE_EDITOR", "VIEW_3D"):
                area.tag_redraw()


def forget(_tree=None):
    """Names or links changed: find the results of the nodes again."""
    global _nodes
    _nodes = None
    _texts.clear()


def clear():
    """Drop everything that was read."""
    global _loaded
    _loaded = None
    forget()


def load(path: str) -> R.Results:
    """Read a file. Raises ValueError if it is none of EnergyPlus."""
    global _loaded
    clear()
    _loaded = R.read(path)
    redraw()
    return _loaded


def loaded(scene) -> R.Results | None:
    """What was read from the file the scene names now."""
    same = _loaded is not None and _loaded.path == bpy.path.abspath(scene.zonal_results.sql_path)
    return _loaded if same else None


def suggested_file(scene) -> str:
    """The results OpenStudio wrote for the last export, "" if there are none."""
    exported = scene.zonal_export.filepath
    if not exported:
        return ""
    found = Path(bpy.path.abspath(exported)).with_suffix("") / "run" / "eplusout.sql"
    return str(found) if found.is_file() else ""


def of_node(scene, node) -> R.NodeResults | None:
    """The results of a node of the exported tree."""
    global _nodes
    results = loaded(scene)
    if results is None or node.id_data != scene.zonal.hvac_tree or node.mute:
        return None
    if _nodes is None:
        _nodes = R.of_nodes(results, named_tree(node.id_data))
    return _nodes.get(node.uid)


def step_of_frame(scene, results: R.Results) -> int:
    """The interval the current frame stands for, as the Results panel animates its variable."""
    s = scene.zonal_results
    i = int((scene.frame_current - s.start_frame) / s.frames_per_step + 1e-6) * s.stride
    hours = STEP_HOURS.get(s.freq) if s.variables else None
    if hours is not None and s.freq != results.frequency:
        i = int(np.searchsorted(np.cumsum(results.hours), i * hours, side="right"))
    return min(max(i, 0), len(results.times) - 1)


def lines(scene, results: R.Results, found: R.NodeResults, show: str, key: str = "") -> list[tuple[str, str]]:
    """(name, value) of every row. The texts of the whole period are kept under `key`, as they take long to make."""
    if not results.times:
        return []
    if show == "FRAME":
        i = step_of_frame(scene, results)
        return [(pgettext(r.text), R.at_time(r, i, pgettext)) for r in found.rows]
    at = (bpy.app.translations.locale or "", key)
    if at not in _texts:
        _texts[at] = [x for r in found.rows for x in R.over_period(r, results.hours, pgettext)]
    return _texts[at]


def _draw_lines(layout, rows, factor=0.36):
    """Two columns: names and values."""
    col = layout.column(align=True)
    for name, value in rows:
        split = col.split(factor=factor, align=True)
        split.label(text=name, translate=False)
        split.label(text=value, translate=False)


def draw_node(node, layout):
    """The results on the node itself."""
    scene = bpy.context.scene
    show = scene.zonal_results.hvac_show
    found = of_node(scene, node) if show != "NOTHING" else None
    if found is None:
        return
    if found.twice:
        layout.label(text="Another node has the same name", icon="INFO")
    elif found.rows:
        _draw_lines(layout.box(), lines(scene, loaded(scene), found, show, node.uid))


def draw_active(layout, scene, node):
    """All values of the chosen node, for each zone it is copied for."""
    found = of_node(scene, node) if node is not None and hasattr(node, "hvac_type") else None
    if found is None:
        return
    layout.label(text=node.title(), translate=False)
    if found.twice:
        layout.label(text="Another node has the same name", icon="INFO")
        return
    zones = list(dict.fromkeys([*(z for r in found.rows for z in r.values), *found.sizes]))
    results = loaded(scene)
    show = "FRAME" if scene.zonal_results.hvac_show == "FRAME" else "PERIOD"
    for i, zone in enumerate(zones):
        header, body = layout.panel(f"zonal_hvac_results_{i}", default_closed=i > 0)
        header.label(text=zone or pgettext("Values"), translate=False)
        if not body:
            continue
        own = R.NodeResults(tuple(r for row in found.rows if (r := row.only(zone)).values))
        _draw_lines(body, lines(scene, results, own, show, f"{node.uid} {zone}"))
        if sizes := found.sizes.get(zone):
            body.label(text="Sizes by EnergyPlus")
            _draw_lines(body, [(x.text, R.number(x.value, x.unit)) for x in sizes], 0.7)


def draw_settings(layout, context):
    """Choice of what the nodes show, and what was read."""
    scene = context.scene
    results = loaded(scene)
    if results is None:
        return
    if not results.series:
        layout.label(text="No results of the systems in the file", icon="INFO")
        layout.label(text="Set Results to Hourly and export again")
        return
    layout.row(align=True).prop(scene.zonal_results, "hvac_show", expand=True)
    if scene.zonal_results.hvac_show == "FRAME":
        month, day, hour, minute = results.times[step_of_frame(scene, results)]
        layout.label(text=f"{month:02}-{day:02}  {hour:02}:{minute:02}", icon="TIME", translate=False)


class NODE_PT_zonal_hvac_results(bpy.types.Panel):
    """Results next to the graph."""

    bl_space_type, bl_region_type, bl_category = "NODE_EDITOR", "UI", "Zonal"
    bl_idname = "NODE_PT_zonal_hvac_results"
    bl_label = "Results"

    @classmethod
    def poll(cls, context):
        """Only in the HVAC editor."""
        return context.space_data.tree_type == T.TREE

    def draw(self, context):
        """Choose the file and what is shown, then the values of the active node."""
        layout, scene = self.layout, context.scene
        row = layout.row(align=True)
        row.prop(scene.zonal_results, "sql_path", text="")
        row.operator("scene.zonal_results_browse", text="", **ik("results_browse", "FILEBROWSER"))
        row.operator("scene.zonal_results_load", text="", **ik("refresh", "FILE_REFRESH"))
        draw_settings(layout, context)
        draw_active(layout, scene, context.active_node)


@persistent
def _frame_changed(scene, _depsgraph=None):
    """The nodes follow the current frame."""
    if _loaded is not None and scene.zonal_results.hvac_show == "FRAME":
        redraw()


@persistent
def _file_opened(_path=None):
    """The results belong to the file that was open before."""
    clear()


CLASSES = (NODE_PT_zonal_hvac_results,)


def register():
    """Register the panel, and follow the changes of trees and frames."""
    for c in CLASSES:
        bpy.utils.register_class(c)
    T.LISTENERS.append(forget)
    bpy.app.handlers.frame_change_post.append(_frame_changed)
    bpy.app.handlers.load_post.append(_file_opened)


def unregister():
    """Undo `register`."""
    bpy.app.handlers.load_post.remove(_file_opened)
    bpy.app.handlers.frame_change_post.remove(_frame_changed)
    T.LISTENERS.remove(forget)
    clear()
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
