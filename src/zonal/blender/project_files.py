"""Paths to files stored in the scene, kept valid when the .blend is saved (imports bpy).

A handler before saving copies the files Zonal wrote to the temp folder while the .blend was unsaved next to it, and
stores paths below its folder relative to it. This has to happen before the write, or the .blend would keep the old
paths. Only afterwards it is known whether a copy was written: then the open file gets its own paths back.
"""

from __future__ import annotations

import filecmp
import os
import shutil
import tempfile
from pathlib import Path

import bpy
from bpy.app.handlers import persistent

UNSAVED_STEMS = ("untitled_", "zonal_")  # file names start with this instead of the name of an unsaved .blend

_changed: list[tuple] = []  # (owner, property, old path) of the save that is running
_relinking = False


def relinking() -> bool:
    """Whether paths are only rewritten: the files are the same, so update callbacks have nothing to read."""
    return _relinking


def same_file(a: str, b: str) -> bool:
    """Whether two absolute paths are equal, without reading the disk."""
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def temp_folder() -> Path:
    """Folder for the files of unsaved scenes."""
    return Path(tempfile.gettempdir()) / "zonal"


def unsaved_file(scene, name: str) -> Path:
    """Path in the temp folder for the template `name`: the one the scene uses already, else in a folder of its own."""
    for path in (scene.zonal.template_path, *(t.path for t in scene.zonal.templates)):
        if path and Path(path).name == name and Path(path).is_relative_to(temp_folder()):
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            return Path(path)
    temp_folder().mkdir(parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix="unsaved_", dir=temp_folder())) / name


def _is_temporary(path: Path) -> bool:
    """Whether Zonal wrote the file to the temp folder; older versions wrote templates directly into it."""
    if path.is_relative_to(temp_folder()):
        return True
    return path.parent == temp_folder().parent and path.name.startswith("zonal_") and path.suffix == ".osm"


def _copy(src: Path, blend: Path) -> Path:
    """Copy a temporary file into the folder of `blend`, named after it. Never overwrites another file."""
    name = src.name
    for prefix in UNSAVED_STEMS:
        if name.startswith(prefix):
            name = f"{blend.stem}_{name.removeprefix(prefix)}"
            break
    folder = blend.parent / "zonal_measures" if "zonal_measures" in src.parts else blend.parent
    folder.mkdir(parents=True, exist_ok=True)
    first = out = folder / name
    n = 2
    while out.exists():
        if filecmp.cmp(src, out, shallow=False):
            return out
        out, n = first.with_name(f"{first.stem}_{n}{first.suffix}"), n + 1
    shutil.copy2(src, out)
    return out


def _paths(scene):
    """(owner, property, kind) of the stored paths.

    "own": may be a file Zonal wrote; "input": a file of the user, or results, which can be too large to copy;
    "output": a relative path stays as it is, so a project saved under another name does not write into the first one.
    """
    model = scene.zonal
    yield model, "template_path", "own"
    for item in model.templates:
        yield item, "path", "own"
    for item in model.weather_file:
        yield item, "epwPath", "own"
        yield item, "ddyPath", "own"
    yield scene.zonal_results, "sql_path", "input"
    for settings in (scene.zonal_scripts, scene.zonal_measures):
        yield settings, "input_path", "input"
        yield settings, "output_path", "output"
    yield scene.zonal_scripts, "ifc_path", "input"
    yield scene.zonal_export, "filepath", "output"


def _new_path(stored: str, kind: str, blend: Path) -> str:
    """The path to store in `blend` for a path stored in the open file."""
    if stored.startswith("//") and (kind == "output" or not bpy.data.filepath):
        return stored
    path = Path(os.path.normpath(bpy.path.abspath(stored)))
    if not path.is_absolute():
        return stored
    if kind == "own" and _is_temporary(path) and path.is_file() and not blend.is_relative_to(temp_folder()):
        try:
            path = _copy(path, blend)
        except OSError as e:  # the link to the temporary file still works for now
            print(f"Zonal: could not copy '{path}' next to the .blend: {e}")
    if path.is_relative_to(blend.parent):
        return bpy.path.relpath(str(path), start=str(blend.parent))
    return str(path)


def _set(changes) -> None:
    """Store (owner, property, path) without the update callbacks reading the files again."""
    global _relinking
    from .io.exporters import update_remembered  # lazy: imports the panels

    _relinking = True
    try:
        for owner, prop, path in changes:
            setattr(owner, prop, path)
            if prop == "filepath":
                update_remembered(owner.id_data, path)
    finally:
        _relinking = False


@persistent
def _save_pre(path, _dummy=None):
    """Relink the stored paths for the file that is about to be written."""
    _changed.clear()
    if not path:
        return
    blend = Path(os.path.abspath(path))
    new = []
    for scene in bpy.data.scenes:
        if not scene.is_editable:
            continue
        for owner, prop, kind in _paths(scene):
            old = getattr(owner, prop)
            if old and (value := _new_path(old, kind, blend)) != old:
                _changed.append((owner, prop, old))
                new.append((owner, prop, value))
    _set(new)


@persistent
def _save_post(path, _dummy=None):
    """Give the open file its paths back if only a copy was written."""
    if not bpy.data.filepath or not same_file(path, bpy.data.filepath):
        _set(_changed)
    _changed.clear()


@persistent
def _save_failed(_path=None, _dummy=None):
    """Give the open file its paths back: nothing was written."""
    _set(_changed)
    _changed.clear()


HANDLERS = (("save_pre", _save_pre), ("save_post", _save_post), ("save_post_fail", _save_failed))


def register():
    """Register the save handlers."""
    for name, handler in HANDLERS:
        handlers = getattr(bpy.app.handlers, name)
        if handler not in handlers:
            handlers.append(handler)


def unregister():
    """Undo `register`."""
    for name, handler in HANDLERS:
        handlers = getattr(bpy.app.handlers, name)
        if handler in handlers:
            handlers.remove(handler)
    _changed.clear()
