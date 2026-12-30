"""In-process Blender tests for blender/tabs.py: which panels the two sidebar tabs show."""

from types import SimpleNamespace

import pytest

pytest.importorskip("bpy")

DEFAULTS = {
    "tab_zonal": {"properties", "mesh_tools", "modeling", "inspector", "hvac"},
    "tab_data": {"library", "search", "results", "scripts"},
}


def _originals():
    from zonal.blender import tabs, ui

    return tabs.sidebar_panels(ui.MODULES)


def test_every_sidebar_panel_has_a_twin(addon):
    from zonal.blender import tabs

    originals = _originals()
    assert len(originals) == len(tabs._twins) > 30
    for cls, twin in zip(originals, tabs._twins):  # same order: parents first
        assert twin.bl_idname == f"{cls.bl_idname}_data"
        assert (cls.bl_category, twin.bl_category) == ("Zonal", "Zonal Data")
        assert (twin.bl_label, twin.tab_key) == (cls.bl_label, cls.tab_key)
        parent = getattr(cls, "bl_parent_id", "")
        assert getattr(twin, "bl_parent_id", "") == (f"{parent}_data" if parent else "")
        assert bool(cls.tab_key) != bool(parent)  # exactly the top-level panels are in the preferences
        assert cls.is_registered and twin.is_registered
        for c in (cls, twin):  # Blender must still find both: a twin that is a subclass takes the place of its panel
            assert getattr(addon.types, c.bl_idname) is c
    ids = {c.bl_idname for c in originals}
    assert not ids & {"VIEW3D_PT_zonal_shading", "VIEW3D_PT_zonal_storeys"}  # popovers of the header


def test_names_match_the_panels(addon):
    from zonal.blender import preferences

    labels = [(c.tab_key, c.bl_label) for c in _originals() if c.tab_key]
    assert labels == [(key, name) for key, (name, _tab) in preferences.SIDEBAR_PANELS.items()]


def test_default_tabs(addon):
    from zonal.blender import preferences, tabs

    assert preferences.prefs() is None  # the tests do not install the add-on
    for classes, tab in ((_originals(), "tab_zonal"), (tabs._twins, "tab_data")):
        assert {c.tab_key for c in classes if c.tab_key and c.in_tab()} == DEFAULTS[tab]
        assert all(c.in_tab() for c in classes if not c.tab_key)
    # the check boxes start with the same defaults
    for cls, tab in ((preferences.ZonalTabPanels, "tab_zonal"), (preferences.ZonalDataTabPanels, "tab_data")):
        props = {p.identifier: p.default for p in cls.bl_rna.properties if p.type == "BOOLEAN"}
        assert {key for key, on in props.items() if on} == DEFAULTS[tab]
        assert set(props) == set(preferences.SIDEBAR_PANELS)


def test_preferences_decide(clean_scene, monkeypatch):
    from zonal.blender import preferences, tabs
    from zonal.blender.edit.mesh_tools import VIEW3D_PT_zonal_mesh_tools as MeshTools
    from zonal.blender.panels.props import VIEW3D_PT_zonal_library as Library
    from zonal.blender.panels.props import VIEW3D_PT_zonal_properties as Properties

    keys = preferences.SIDEBAR_PANELS
    lists = {"tab_zonal": dict.fromkeys(keys, False), "tab_data": dict.fromkeys(keys, True)}
    fake = SimpleNamespace(**{tab: SimpleNamespace(**on) for tab, on in lists.items()})
    monkeypatch.setattr(preferences, "prefs", lambda: fake)
    twins = {t.tab_key: t for t in tabs._twins if t.tab_key}
    ctx = SimpleNamespace(object=SimpleNamespace(type="MESH"), mode="EDIT_MESH")
    for cls in (Library, Properties, MeshTools):
        assert not cls.poll(ctx) and twins[cls.tab_key].poll(ctx)
    fake.tab_zonal.library = True
    assert Library.poll(ctx) and twins["library"].poll(ctx)  # both tabs may show it
    # the own condition still counts
    other = SimpleNamespace(object=None, mode="OBJECT")
    assert not twins["properties"].poll(other) and not twins["mesh_tools"].poll(other)
    preferences._on_tabs(None, clean_scene.context)
