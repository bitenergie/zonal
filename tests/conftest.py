"""Shared pytest fixtures. Tests needing Blender use the ``bpy`` PyPI module (Python 3.13 only)."""

import atexit
import os
import shutil
import tempfile

# The bpy module uses the real Blender profile too, and with factory settings it deletes the Python packages of all
# extensions there. Set before the first import of bpy; processes started by tests inherit it. The tests write to the
# folder, so each worker of pytest-xdist gets its own inside that of the main process, which removes them all.
_profile = os.environ.get("BLENDER_USER_RESOURCES")
if not _profile or "PYTEST_XDIST_WORKER" in os.environ:
    os.environ["BLENDER_USER_RESOURCES"] = tempfile.mkdtemp(prefix="zonal_blender_profile_", dir=_profile or None)
    atexit.register(shutil.rmtree, os.environ["BLENDER_USER_RESOURCES"], ignore_errors=True)


import pytest

try:
    import bpy  # noqa: F401

    HAVE_BPY = True
except ImportError:  # pragma: no cover
    HAVE_BPY = False

requires_bpy = pytest.mark.skipif(not HAVE_BPY, reason="bpy module not installed")


@pytest.fixture(scope="session")
def addon():
    """Register the add-on once per session; returns the bpy module."""
    if not HAVE_BPY:
        pytest.skip("bpy module not installed")
    import bpy

    import zonal

    zonal.register()
    yield bpy
    zonal.unregister()


@pytest.fixture
def clean_scene(addon):
    """Empty the current scene (objects, collections, meshes) before each test."""
    bpy = addon
    bpy.ops.wm.read_factory_settings(use_empty=True)
    return bpy


def pytest_collection_modifyitems(items):
    """Tests on the real IFC sample files are slow (several seconds each): mark them ``slow``."""
    for item in items:
        if item.originalname.startswith("test_real_file"):
            item.add_marker(pytest.mark.slow)
