"""OpenStudio data of a surface object: the `Object.zonal` property group (imports bpy).

Stored here (typed RNA properties, named by their OpenStudio schema key):
    surfaceType, constructionName, outsideBoundaryCondition, sunExposure, windExposure, transmittanceScheduleName
    plus ID pointers that follow renames: adjacentSurface (``outsideBoundaryConditionObjectName``),
    parentSurface (``surfaceName``) and shadingSpace (``spaceName`` of a SpaceShading surface).

Views (get/set, nothing stored on the object): ``spaceName`` (the object's collection), the space attributes
(``thermalZoneName``, ``spaceTypeName``, ... stored on the space, `Collection.zonal`) and ``zone_<key>`` (stored on
the thermal zone of the space, `Scene.zonal.thermal_zone`). As Object properties they support Alt+click editing of
every selected object.

The schema keys are the interchange format: `extras` turns the group into extras for the exporters, `apply_extras`
fills it from imported extras. Plain custom properties are not read here; the exporter still passes them through
as extras (e.g. from Blender's own glTF importer), below the values of this group.
"""

from __future__ import annotations

import bpy
from bpy.props import BoolProperty, EnumProperty, PointerProperty, StringProperty

from ...core import schema
from ...core.inspector import inspector_schema
from .own_fields import own_fields_property

UNSET = "DEFAULT"  # first item of every enum: not set (Blender enums cannot have an empty identifier)

BOUNDARY_CONDITIONS = ("Outdoors", "Ground", "Surface", "Adiabatic", "Foundation")
SUN_EXPOSURE = ("SunExposed", "NoSun")
WIND_EXPOSURE = ("WindExposed", "NoWind")

# enum fields: key -> (label, choices)
ENUM_FIELDS = {
    "surfaceType": ("Surface Type", schema.ALL_SURFACE_TYPES),
    "outsideBoundaryCondition": ("Boundary Condition", BOUNDARY_CONDITIONS),
    "sunExposure": ("Sun Exposure", SUN_EXPOSURE),
    "windExposure": ("Wind Exposure", WIND_EXPOSURE),
}
STRING_FIELDS = {  # key -> (label, library category of the search list)
    "constructionName": ("Construction", "construction"),
    "transmittanceScheduleName": ("Transmittance Schedule", "schedule"),
}
POINTER_FIELDS = {  # schema key -> (attribute, label): another surface object
    "outsideBoundaryConditionObjectName": ("adjacentSurface", "Adjacent Surface"),
    "surfaceName": ("parentSurface", "Parent Surface"),
}
STORED_KEYS = (*ENUM_FIELDS, *STRING_FIELDS, *POINTER_FIELDS)  # schema keys stored on the object

# space attributes: schema key -> (label, field of the Space group, library category)
SPACE_ATTRS = {
    "thermalZoneName": ("Thermal Zone", "thermalZone", "zone"),
    "spaceTypeName": ("Space Type", "spaceType", "spacetype"),
    "buildingStoryName": ("Building Story", "buildingStory", "story"),
    "buildingUnitName": ("Building Unit", "buildingUnit", "unit"),
    "constructionSetName": ("Construction Set", "defaultConstructionSet", "cset"),
}
ZONE_PROXY_KEYS = ("idealAirLoads", *inspector_schema.ZONE_SETPOINTS)
ZONE_FIELDS = tuple(fd for fd in inspector_schema.TYPES["ThermalZone"].fields if fd.key in ZONE_PROXY_KEYS)


def zone_attr(key: str) -> str:
    """Attribute of `Object.zonal` that edits the zone field `key`."""
    return f"zone_{key}"


# --- reading / writing by schema key ------------------------------------------------------


def value(ob, key: str) -> str:
    """The stored value of a schema key as a string ("" when not set)."""
    z = ob.zonal
    if key in ENUM_FIELDS:
        v = getattr(z, key)
        return "" if v == UNSET else v
    if key in POINTER_FIELDS:
        target = getattr(z, POINTER_FIELDS[key][0])
        return target.name if target is not None else ""
    if key == "spaceName":  # the space a SpaceShading surface belongs to
        return z.shadingSpace.name if z.shadingSpace is not None else ""
    return getattr(z, key)


def surface_type(ob) -> str:
    """The object's surface type ("" = not set: classified by tilt)."""
    return value(ob, "surfaceType")


def set_value(ob, key: str, v) -> bool:
    """Store a schema value ("" / None clears it). False when it cannot be stored (unknown value or target)."""
    z = ob.zonal
    v = "" if v is None else v
    if key in ENUM_FIELDS:
        if v and v not in ENUM_FIELDS[key][1]:
            return False
        setattr(z, key, v or UNSET)
    elif key in POINTER_FIELDS:
        target = bpy.data.objects.get(v) if isinstance(v, str) and v else (v or None)
        if v and target is None:
            return False
        setattr(z, POINTER_FIELDS[key][0], target)
    elif key == "spaceName":
        col = bpy.data.collections.get(v) if isinstance(v, str) and v else (v or None)
        if v and col is None:
            return False
        z.shadingSpace = col
    elif key in STRING_FIELDS:
        if not isinstance(v, str):
            return False
        setattr(z, key, v)
    else:
        return False
    return True


def extras(ob) -> dict:
    """The set values of the group as schema extras (what the exporter merges over plain custom properties)."""
    out = {k: v for k in STORED_KEYS if (v := value(ob, k))}
    if surface_type(ob) == "SpaceShading" and (v := value(ob, "spaceName")):
        out["spaceName"] = v
    return out


def apply_extras(ob, props: dict, objects: dict | None = None) -> dict:
    """Store the known keys of imported extras on `ob`; returns the others (kept as plain custom properties).

    `objects` maps the surface names of the import to the objects created for them (their Blender names may differ).
    A reference to a surface that does not exist stays a plain custom property, so the export still reports it.
    """
    rest = {}
    for k, v in props.items():
        if k in POINTER_FIELDS and objects is not None and v in objects:
            v = objects[v]
        typed = k in STORED_KEYS or (k == "spaceName" and props.get("surfaceType") == "SpaceShading")
        if not (typed and set_value(ob, k, v)):
            rest[k] = v
    return rest


def clear_adjacency(ob) -> None:
    """Drop the boundary condition and the adjacent surface."""
    ob.zonal.outsideBoundaryCondition = UNSET
    ob.zonal.adjacentSurface = None


# --- callbacks -------------------------------------------------------------------------------


def _scene():
    return bpy.context.scene


def _restore_name(category: str, name: str) -> None:
    """Assigning a removed library name brings it back."""
    if name:
        from ..panels.props import set_excluded

        set_excluded(_scene(), category, name, False)


def _on_surface_type(self, context):
    """Sub surfaces get the viewport offset (Displace modifier)."""
    from .displace import sync_subsurface_displace

    sync_subsurface_displace(self.id_data)


def _string_update(key: str, category: str):
    def update(self, context):
        _restore_name(category, getattr(self, key))

    return update


def _search(category: str):
    def search(self, context, edit_text):
        from ..panels.props import category_names

        return category_names(context.scene, category)

    return search


def _is_surface(self, ob) -> bool:
    """Pointer poll: another mesh object."""
    return ob.type == "MESH" and ob is not self.id_data


def _get_space(self) -> str:
    """The space of the object: its collection (a SpaceShading surface: the space it shades)."""
    from ..edit.surface_ops import _space_of

    ob = self.id_data
    if surface_type(ob) == "SpaceShading" and self.shadingSpace is not None:
        return self.shadingSpace.name
    return _space_of(ob)


def _set_space(self, v: str) -> None:
    """Move the object into the space's collection (created if needed)."""
    from ..panels.props import assign_space

    if v and self.id_data.type == "MESH":  # only surfaces live in a space
        assign_space(self.id_data, v)


def _collection_names(self, context, edit_text):
    return [c.name for c in bpy.data.collections]


def _space_attr_prop(key: str):
    label, _field, category = SPACE_ATTRS[key]

    def get(self):
        from ..panels.inspector import get_space_attr

        return get_space_attr(_scene(), self.id_data, key)

    def set_(self, v):
        from ..panels.inspector import set_space_attr

        _restore_name(category, v)
        set_space_attr(_scene(), self.id_data, key, v)

    return StringProperty(name=label, get=get, set=set_, search=_search(category), search_options={"SUGGESTION"})


def zone_item(ob, create: bool):
    """The ThermalZone store item of the zone `ob`'s space belongs to (None: no zone / not created yet)."""
    from ..panels.inspector import ensure_item, get_item, get_space_attr

    zone = get_space_attr(_scene(), ob, "thermalZoneName") if ob.type == "MESH" else ""
    if not zone:
        return None
    return (ensure_item if create else get_item)(_scene(), "ThermalZone", zone)


def _zone_prop(fd: inspector_schema.FieldDef):
    key = fd.key

    def get(self):
        item = zone_item(self.id_data, False)
        return getattr(item, key) if item is not None else fd.default_value

    def set_(self, v):
        item = zone_item(self.id_data, True)
        if item is not None:
            setattr(item, key, v)

    if fd.kind == inspector_schema.BOOL:
        return BoolProperty(name=fd.label, get=get, set=set_)
    return StringProperty(name=fd.label, get=get, set=set_, search=_search(fd.ref), search_options={"SUGGESTION"})


def _annotations() -> dict:
    ann: dict = {}
    for key, (label, choices) in ENUM_FIELDS.items():
        first = "(auto from tilt)" if key == "surfaceType" else "Default"
        ann[key] = EnumProperty(
            name=label,
            items=[(UNSET, first, "")] + [(c, c, "") for c in choices],
            default=UNSET,
            update=_on_surface_type if key == "surfaceType" else None,
            override={"LIBRARY_OVERRIDABLE"},
        )
    for key, (label, category) in STRING_FIELDS.items():
        ann[key] = StringProperty(
            name=label,
            search=_search(category),
            search_options={"SUGGESTION"},
            update=_string_update(key, category),
            override={"LIBRARY_OVERRIDABLE"},
        )
    for attr, label in POINTER_FIELDS.values():
        ann[attr] = PointerProperty(
            type=bpy.types.Object, name=label, poll=_is_surface, override={"LIBRARY_OVERRIDABLE"}
        )
    ann["shadingSpace"] = PointerProperty(
        type=bpy.types.Collection, name="Space", description="The space a SpaceShading surface belongs to"
    )
    ann["spaceName"] = StringProperty(
        name="Space", get=_get_space, set=_set_space, search=_collection_names, search_options={"SUGGESTION"}
    )
    for key in SPACE_ATTRS:
        ann[key] = _space_attr_prop(key)
    for fd in ZONE_FIELDS:
        ann[zone_attr(fd.key)] = _zone_prop(fd)
    ann["own_fields"] = own_fields_property()
    return ann


ZonalSurface = type(
    "ZonalSurface",
    (bpy.types.PropertyGroup,),
    {"__doc__": "OpenStudio data of a surface object.", "__annotations__": _annotations()},
)


def register():
    """Register the group and `Object.zonal`."""
    bpy.utils.register_class(ZonalSurface)
    bpy.types.Object.zonal = PointerProperty(type=ZonalSurface)


def unregister():
    """Undo `register`."""
    del bpy.types.Object.zonal
    bpy.utils.unregister_class(ZonalSurface)
