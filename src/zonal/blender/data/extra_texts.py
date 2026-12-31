"""The texts with OpenStudio and EnergyPlus objects of the user (`core/osm/extra_objects.py`; imports bpy)."""

from __future__ import annotations

import hashlib
import tempfile
from pathlib import Path

import bpy

from ...core.osm import extra_objects


def extra_texts(scene) -> list[tuple[str, str]]:
    """Name and content of every text in use."""
    return [(i.text.name, i.text.as_string()) for i in scene.zonal.extra if i.use and i.text is not None]


def library_file(scene) -> list[tuple[str, str]]:
    """(path, name) of a model with the OpenStudio objects, for whoever reads templates; empty without any."""
    texts = [(name, text) for name, text in extra_texts(scene) if "os:" in text.lower()]
    if not texts:
        return []
    key = hashlib.md5(repr(texts).encode()).hexdigest()[:10]
    path = Path(bpy.app.tempdir or tempfile.gettempdir()) / f"extra_{key}.osm"
    if not path.exists():
        from ..preferences import load_openstudio

        try:
            openstudio = load_openstudio()
        except Exception:
            return []  # the export says so
        model = extra_objects.library_model(openstudio, extra_objects.read(openstudio, texts).model)
        path.write_text(str(model), encoding="utf-8")
    return [(str(path), "Extra Objects")]
