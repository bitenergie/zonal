"""Viewport-only offset of sub surfaces, against z-fighting with their host (imports bpy)."""

from __future__ import annotations

from .. import preferences
from . import surface_data

DISPLACE_NAME = "Zonal Displace"
DISPLACE_OFFSET = 0.08  # scene units along the normal; avoids z-fighting between sub surface and host


def sync_subsurface_displace(ob) -> None:
    """Sub surfaces get a viewport-only Displace modifier (small normal offset); other objects lose ours."""
    if ob.type != "MESH":
        return
    from ...core import schema

    mod = ob.modifiers.get(DISPLACE_NAME)
    if surface_data.surface_type(ob) in schema.SUBSURFACE_TYPES:
        if mod is None:
            mod = ob.modifiers.new(DISPLACE_NAME, "DISPLACE")
            mod.mid_level = 0.0
            p = preferences.prefs()
            mod.strength = p.displace_offset if p is not None else DISPLACE_OFFSET
            mod.direction = "NORMAL"
            mod.show_render = False
    elif mod is not None:
        ob.modifiers.remove(mod)
