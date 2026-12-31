"""What Zonal cannot represent of imported models, stored in the scene (`core/osm/kept.py`; imports bpy)."""

from __future__ import annotations

import hashlib
import tempfile
from pathlib import Path

import bpy

from ...core.osm.kept import KeptFile, packed, unpacked


def kept_files(scene) -> list[KeptFile]:
    """The imported models the export puts unknown values back from."""
    return [KeptFile.load(i.name, unpacked(i.text), i.notes) for i in scene.zonal.kept]


def library_paths(scene) -> list[tuple[str, str]]:
    """(path, name of the file) of each imported model, written to the temporary folder for whoever reads templates."""
    out = []
    for item in scene.zonal.kept:
        key = hashlib.md5(item.text.encode()).hexdigest()[:10]
        path = Path(bpy.app.tempdir or tempfile.gettempdir()) / f"kept_{key}.osm"
        if not path.exists():
            path.write_text(unpacked(item.text), encoding="utf-8")
        out.append((str(path), item.name))
    return out


def _add(scene, kept: KeptFile):
    """Store a file; its constructions, schedules and settings count from now on."""
    item = scene.zonal.kept.add()
    item.name, item.text, item.notes = kept.name, packed(kept.text), kept.notes()
    from ..panels.props import sync_library_from_templates

    sync_library_from_templates(scene)
    return item


def start(scene, data: dict, name: str):
    """Store the model of an import: its constructions, schedules and settings count from now on.

    Args:
        scene: The scene.
        data: Data of the import, with the `text` of the model.
        name: Name of the file.
    """
    kept, reading = KeptFile(name, data["text"]), data.get("hvac")
    if reading is not None:
        kept.origins, kept.unknown, reading.kept = reading.origins, list(reading.left), True
        kept.schedules = reading.schedules
    if data.get("idf"):
        kept.idf = packed(data["idf"])
    return _add(scene, kept)


def replace(context, model, data: dict, report, name: str) -> list[str]:
    """Keep the result of a script or measure once it is in the scene, instead of the files its input was built from.

    Args:
        context: Blender context.
        model: The changed model.
        data: Its data, as given to `build_scene`.
        report: The `BuildReport` of the input if that was the scene, None for a file: it comes on top then.
        name: Name of the script or measure, for messages.

    Returns:
        Messages for the user.
    """
    from ...core.osm.osm_reader import model_text

    kept = KeptFile(name, model_text(model))
    if report is not None:
        lost = next((k for k in kept_files(context.scene) if k.idf), None)  # the script did not see it
        kept.idf = lost.idf if lost is not None else ""
        context.scene.zonal.kept.clear()
        kept.origins, kept.unknown, kept.schedules = report.hvac_nodes, report.hvac_unknown, report.hvac_schedules
    return finish(context, _add(context.scene, kept), data)


def finish(context, item, data: dict) -> list[str]:
    """Build the scene once and note what is missing in it; returns messages.

    `data["names"]` tells which objects and spaces have another name than in the file.
    """
    from ...core.hvac.spec import dumps
    from ...core.osm.osm_builder import build_model
    from ..io.exporters import build_options, export_targets, scene_faces

    index = list(context.scene.zonal.kept).index(item)
    overrides = export_targets(context, False)
    opts = build_options(context, overrides, scale=context.scene.unit_settings.scale_length or 1.0)
    opts.extra = []  # they are no edits: without them the values of the file have to come back
    kept = opts.kept[index]
    kept.names = data.get("names", {})
    faces = scene_faces(context, overrides, opts.scale, sync=False)
    if (reading := data.get("hvac")) is not None:  # its tree can be a variant that is not exported yet
        faces.scene_extras["zonalHvac"] = dumps(reading.spec)
    _model, report = build_model(faces, opts)
    item.notes = kept.notes()
    return [w for w in report.warnings if w.startswith(f"{kept.name}: ")]
