r"""Headless check of the IFC scripts in Blender, with an IFC file and with a stand-in for the Bonsai project:

BLENDER_USER_RESOURCES=<empty scratch dir> blender -b --factory-startup --python tests/blender_ifc_smoke.py -- C:\path\model.ifc

Never enable Bonsai (or any extension) from a real Blender profile here: Blender then treats it as the only enabled
extension and removes the packages of all others from the shared `extensions/.local` folder. The Bonsai source is
therefore served by a stub `bonsai.tool` module. The IFC file is not written.

Dev only: borrows the uv venv's site-packages for `openstudio` and `ifcopenshell`.
"""

import hashlib
import os
import sys
import types
from pathlib import Path

import bpy

root = Path(__file__).resolve().parent.parent
argv = sys.argv[sys.argv.index("--") + 1 :]
ifc_path = Path(argv[0])
digest = hashlib.sha256(ifc_path.read_bytes()).hexdigest()
if not os.environ.get("BLENDER_USER_RESOURCES"):
    raise SystemExit("set BLENDER_USER_RESOURCES to an empty scratch folder (the real profile must stay untouched)")

sys.path.insert(0, str(root / "src"))
sys.path.append(str(root / ".venv" / "Lib" / "site-packages"))

import zonal
from zonal.core import scripts_core as sc

for ob in list(bpy.data.objects):
    bpy.data.objects.remove(ob)
zonal.register()
try:
    scene = bpy.context.scene
    s = scene.zonal_scripts
    s.category = "IFC"
    names = sc.scripts("IFC")
    print("IFC scripts:", names)
    import ifcopenshell

    print("ifcopenshell:", ifcopenshell.version, ifcopenshell.__file__)

    def run(name, source, **values):
        s.category = "IFC"
        s.script = name
        s.output = "SCENE"
        args = {a.key: a for a in s.args}
        s.ifc_path = str(ifc_path) if source == "FILE" else ""
        for key, value in values.items():
            args[key].set_value(value)
        result = bpy.ops.scene.zonal_run_script()
        print(f"  [{source}] {name}: {result} {s.status}")
        assert result == {"FINISHED"}, (name, source, s.status)

    def meshes():
        return [o for o in scene.objects if o.type == "MESH" and "surfaceType" in o]

    def clear():
        for o in list(scene.objects):
            bpy.data.objects.remove(o)
        for c in list(scene.collection.children):
            bpy.data.collections.remove(c)

    sources = ["FILE", "BONSAI"]
    results = {}
    for source in sources:
        if source == "BONSAI":  # a stand-in for the project open in Bonsai
            opened = ifcopenshell.open(str(ifc_path))
            tool = types.SimpleNamespace(
                Ifc=types.SimpleNamespace(get=lambda f=opened: f, get_path=lambda: str(ifc_path))
            )
            stub = types.ModuleType("bonsai")
            stub.tool = tool
            modules: dict = {"bonsai": stub, "bonsai.tool": tool}
            sys.modules.update(modules)
        counts = {}
        for name in ("Space Boundaries", "Spaces from Building Elements", "Spaces"):
            before = set(scene.objects)
            run(name, source)
            made = [o for o in set(scene.objects) - before if "surfaceType" in o]
            assert made, name
            counts[name] = len(made)
            if name != "Spaces":
                for o in made:
                    bpy.data.objects.remove(o)
        # the scene now holds the spaces: the scripts that change the scene model
        run("Storeys, Zones and Site", source)
        run("Windows and Doors", source)
        counts["with openings"] = len(meshes())
        run("Constructions", source)
        run("Materials", source)
        run("Shading", source)
        run("Wall Centre Lines", source, room_faces=True)
        run("Check Report", source, **{k: str(ifc_path.parent / "ifc_report.md") for k in ("report_path",)})
        assert any(c.name.startswith("IFC Plan") for c in bpy.data.collections)
        assert any("constructions" in i.path for i in scene.zonal.templates)
        out = str(ifc_path.parent / f"smoke_{source.lower()}.osm")
        assert bpy.ops.export_scene.openstudio_osm(filepath=out) == {"FINISHED"}
        import openstudio

        model = openstudio.osversion.VersionTranslator().loadModel(openstudio.path(out)).get()
        layered = sum(1 for c in model.getConstructions() if c.layers() and not c.nameString().startswith("Air"))
        counts["exported"] = (len(model.getSpaces()), len(model.getSurfaces()), len(model.getSubSurfaces()), layered)
        results[source] = counts
        print(source, counts)
        assert model.getSpaces() and model.getSurfaces() and layered
        clear()
        scene.zonal.templates.clear()
    if len(results) == 2:
        assert results["FILE"] == results["BONSAI"], results
    assert hashlib.sha256(ifc_path.read_bytes()).hexdigest() == digest, "the IFC file was modified"
    print("OK")
finally:
    zonal.unregister()
