"""Surfaces of a large model from OSM text, not one object at a time.

OpenStudio's `Surface(...)` and `setName` scan the objects already in the model, so 40,000 surfaces take about an hour;
loading the same objects from text takes about a minute.
"""

from __future__ import annotations

import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path

UNSAFE = set(",;!\n\r")  # these end a field or start a comment


@dataclass
class Loaded:
    """The objects made from the text, by name."""

    spaces: dict[str, object]
    surfaces: dict[str, object]
    sub_surfaces: dict[str, object]


def writable(names) -> bool:
    """Whether all names are different and can be written as text."""
    names = list(names)
    return len(set(names)) == len(names) and not any(UNSAFE & set(n) for n in names)


def _handle() -> str:
    return f"{{{uuid.uuid4()}}}"


def _vertices(poly) -> str:
    return ",\n".join("  " + ", ".join(repr(float(c)) for c in p) for p in poly)


def osm_text(surfaces: list[tuple], subs: list[tuple]) -> str:
    """One `OS:Space` per space, one `OS:Surface` per base surface and one `OS:SubSurface` per window or door.

    Args:
        surfaces: (name, type, space name, polygon) of each base surface.
        subs: (name, type, base surface name, polygon) of each sub surface.
    """
    spaces = {space: _handle() for _n, _t, space, _p in surfaces}
    handles = {name: _handle() for name, *_x in surfaces}
    blocks = [f"OS:Space,\n  {h},\n  {n};\n" for n, h in spaces.items()]
    for name, t, space, poly in surfaces:
        head = f"OS:Surface,\n  {handles[name]},\n  {name},\n  {t},\n  ,\n  {spaces[space]},\n"
        blocks.append(head + f"  Outdoors,\n  ,\n  SunExposed,\n  WindExposed,\n  ,\n  ,\n{_vertices(poly)};\n")
    for name, t, parent, poly in subs:
        head = f"OS:SubSurface,\n  {_handle()},\n  {name},\n  {t},\n  ,\n  {handles[parent]},\n"
        blocks.append(head + f"  ,\n  ,\n  ,\n  ,\n  ,\n{_vertices(poly)};\n")
    return "\n".join(blocks)


def load(openstudio, model, surfaces: list[tuple], subs: list[tuple]) -> Loaded | None:
    """Add spaces, base surfaces and sub surfaces to `model` (arguments as in `osm_text`); None if that fails.

    The loaded model replaces the contents of `model`: the caller's object is retargeted, so it is filled in place, and
    objects it handed out earlier are stale. Everything else is set through the API afterwards.
    """
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "bulk.osm"
        if not model.save(openstudio.path(str(path)), True):
            return None
        text = path.read_text(encoding="utf-8")
        path.write_text(f"{text}\n{osm_text(surfaces, subs)}", encoding="utf-8")
        found = openstudio.osversion.VersionTranslator().loadModel(openstudio.path(str(path)))
    if not found.is_initialized():
        return None
    new = found.get()
    for wanted, objects in (
        ({space for _n, _t, space, _p in surfaces}, new.getSpaces()),
        ({name for name, *_x in surfaces}, new.getSurfaces()),
        ({name for name, *_x in subs}, new.getSubSurfaces()),
    ):
        if not wanted <= {o.nameString() for o in objects}:
            return None
    # Retarget the caller's model proxy at the loaded model (what SWIG's own `__init__` does): the caller keeps its
    # object and sees the new contents. `Model.swap` leaves the objects pointing at the old workspace (relations like
    # `surface.space()` crash), and every insert method is quadratic too.
    model.this = new.this
    return Loaded(  # objects of the old contents are stale: fetch the new ones
        {o.nameString(): o for o in model.getSpaces()},
        {o.nameString(): o for o in model.getSurfaces()},
        {o.nameString(): o for o in model.getSubSurfaces()},
    )
