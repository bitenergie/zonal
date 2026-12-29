"""Manual test of the Radiance daylighting workflow: opens Blender with a ready test scene, you run the measure.

https://openstudiocoalition.org/tutorials/radiance_tutorial/

Usage:
    uv run python scripts/dev_radiance.py                    # open Blender, then press Run in the Measures panel
    uv run python scripts/dev_radiance.py --manual           # same, but place the daylighting objects yourself
    uv run python scripts/dev_radiance.py --run              # no window: run the measure and check the results
    uv run python scripts/dev_radiance.py --quality Model    # the model's Radiance parameters (slow); default Testing

The scene: a south room (window with a controlled shade, overhang, desk partition) and a north room (plain window),
a neighbouring building, a weather file, and per room an illuminance map, daylighting control and glare sensor. The
text 'Radiance Test' in Blender lists what to do and what to expect.

What it does besides building the scene
- Blender runs with an empty temporary profile and the add-on from src/: the installed extension is not touched.
- Downloads the "Radiance Daylighting Measure" from the BCL into the output folder, once.
- The measure calls WMIC, which current Windows 11 no longer has, and then crashes. If it is missing, a stand-in is put
  on the PATH of this Blender only. An installed Zonal does not have it.
- The shade is exported, but the measure calculates the south window without it: OpenStudio's Radiance translator deletes
  all shading controls first (`purgeUnusedResourceObjects` takes them for unused; seen with 3.11).
- Sums up the results, which the Measures panel keeps in <out>/zonal_measures/, in the text 'Radiance Results'.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from functools import partial
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = "ZONAL_RADIANCE_TEST"  # set by the launcher: this file then runs inside Blender
MEASURE_UID = "1e3cfef8-b051-4e60-8bb0-ed2d29d4f45f"
MEASURE_URL = f"https://bcl.nlr.gov/api/download?uids={MEASURE_UID}"
KINDS = ("IlluminanceMap", "DaylightingControl", "GlareSensor")
ROOMS = ("South Room", "North Room")
VMX_BOUNCES = 4  # not the default, to see that the Radiance parameters reach the measure

GUIDE = """RADIANCE TEST

{place}1. Look at the scene
   - Each room: map grid (blue), daylighting control (yellow = primary), glare sensor (purple)
   - OpenStudio Inspector > ThermalZone: control and map are assigned
2. Sidebar (N) > Zonal Data > Scripts > Measures: "Radiance Daylighting Measure" is chosen
   - Arguments: Radiance Settings = {quality}
   - Debug Mode also writes check images (.bmp)
3. Press Run. It takes about a minute with "Testing"; the scene is locked meanwhile, Esc cancels
4. Expect
   - Status "Radiance Daylighting Measure: wrote radiance_result.osm"
   - Text 'Radiance Results': metrics (DA, cDA, UDI, sDA) of both rooms. "Testing" is fast but inaccurate
   - Files: {out}/zonal_measures
   - The shade of the south window has no effect: OpenStudio drops it (Zonal Measure Log: "0 controlled window groups")
5. Also try
   - Output = Update Active File: a "... Lights Schedule" per zone comes back, a backup is written, and
     the control and map are no longer assigned to the zones (the measure removes the links on purpose)
   - Delete an illuminance map: only the other room is calculated
"""
PLACE = """0. Add the daylighting objects: Zonal > Modeling > Daylighting
   - Click a type, then a floor; or select a floor of each room and press +
   - Each room needs an illuminance map and a control, a glare sensor is optional

"""


# --- launcher (plain Python) -------------------------------------------------------------------


def _parse_args():
    p = argparse.ArgumentParser(prog="dev_radiance.py", description="Manual test of the Radiance workflow")
    p.add_argument("--manual", action="store_true", help="leave out the daylighting objects, to place them by hand")
    p.add_argument("--run", action="store_true", help="run the measure without a window and check the results")
    p.add_argument("--quality", default="Testing", choices=("Testing", "Model", "High"), help="Radiance settings")
    p.add_argument("--out", type=Path, default=ROOT / "dist" / "radiance_test", help="output folder")
    p.add_argument("--app", type=Path, help="OpenStudioApp executable (default: newest C:/openstudioapplication-*)")
    p.add_argument("--epw", type=Path, help="weather file (default: the one that comes with the measure)")
    p.add_argument("--blender", default=shutil.which("blender"), help="Blender 5.x executable")
    opts = p.parse_args()
    if opts.run and opts.manual:
        p.error("--run needs the daylighting objects, leave out --manual")
    if not opts.blender:
        p.error("blender is not on the PATH, use --blender")
    opts.app = opts.app or _find_app()
    if opts.app is None or not opts.app.is_file():
        p.error("no OpenStudio Application found, use --app")
    return opts


def _find_app() -> Path | None:
    """The newest installed OpenStudio Application, release candidates only if there is nothing else."""

    def rank(path):
        name = path.parent.parent.name
        return "-rc" not in name, [int(n) for n in re.findall(r"\d+", name)]

    return max(Path("C:/").glob("openstudioapplication-*/bin/OpenStudioApp.exe"), key=rank, default=None)


def _fetch_measure(folder: Path) -> Path:
    """The folder of the measure below `folder`, downloaded from the BCL the first time."""
    found = next(folder.glob("*/measure.xml"), None)
    if found is None:
        print(f"[radiance] downloading the measure: {MEASURE_URL}")
        with urllib.request.urlopen(MEASURE_URL, timeout=60) as r:
            zipfile.ZipFile(io.BytesIO(r.read())).extractall(folder)
        found = next(folder.glob("*/measure.xml"))
    return found.parent


def _environment(out: Path, profile: str) -> dict:
    """The environment of Blender, which the OpenStudio CLI and the measure inherit."""
    env = {**os.environ, "BLENDER_USER_RESOURCES": profile}
    path = [env["PATH"]]
    if sys.platform == "win32":
        if not shutil.which("wmic"):  # the measure counts running rmtxop processes with it; it never starts two at once
            shim = out / "bin"
            shim.mkdir(exist_ok=True)
            (shim / "wmic.cmd").write_text("@echo No Instance(s) Available.\n", encoding="ascii")
            path.insert(0, str(shim))
            print("[radiance] WMIC is missing on this Windows: using a stand-in for the measure")
        if not shutil.which("perl"):  # the measure only checks that there is one; Git for Windows has it
            git = shutil.which("git")
            perl = (
                next((p for d in Path(git).resolve().parents if (p := d / "usr/bin/perl.exe").is_file()), None)
                if git
                else None
            )
            if perl is None:
                raise SystemExit("The measure needs perl on the PATH (e.g. the one of Git for Windows)")
            path.append(str(perl.parent))
    env["PATH"] = os.pathsep.join(path)
    return env


def launch() -> int:
    """Prepare the files and start Blender with this script; returns its exit code."""
    opts = _parse_args()
    out = opts.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    measure = _fetch_measure(out / "measures")
    epw = (opts.epw or next((measure / "tests").glob("*.epw"))).resolve()
    if not epw.is_file():
        raise SystemExit(f"Weather file not found: {epw}")
    config = {
        "out": str(out),
        "measures": str(out / "measures"),
        "epw": str(epw),
        "app": str(opts.app.resolve()),
        "quality": opts.quality,
        "manual": opts.manual,
        "run": opts.run,
    }
    print(f"[radiance] {opts.app}")
    # an empty profile: Blender can delete the extension packages of the real one
    with tempfile.TemporaryDirectory(prefix="zonal_radiance_", ignore_cleanup_errors=True) as profile:
        env = {**_environment(out, profile), CONFIG: json.dumps(config)}
        cmd = [opts.blender, *(["-b"] if opts.run else []), "--factory-startup", "--python-exit-code", "1"]
        return subprocess.run([*cmd, "--python", str(Path(__file__).resolve())], env=env, check=False).returncode


# --- inside Blender ----------------------------------------------------------------------------


def build_model():
    """The test building as an OpenStudio model; it is also the template (constructions, space type, parameters)."""
    import openstudio

    osm = openstudio.model
    m = osm.Model()

    def opaque(name, thickness, conductivity, reflectance):
        mat = osm.StandardOpaqueMaterial(m, "MediumRough", thickness, conductivity, 1000, 1000)
        mat.setName(name)
        mat.setVisibleAbsorptance(1 - reflectance)
        con = osm.Construction(m)
        con.setName(name)
        con.setLayers(osm.MaterialVector([mat]))
        return con

    wall, floor = opaque("White Wall", 0.3, 0.1, 0.6), opaque("Grey Floor", 0.3, 0.1, 0.2)
    ceiling = opaque("White Ceiling", 0.3, 0.1, 0.8)
    pane = osm.StandardGlazing(m, "SpectralAverage", 0.006)
    pane.setName("Clear Pane")
    for part in ("Solar", "Visible"):
        at = "atNormalIncidence"
        getattr(pane, f"set{part}Transmittance{at}")(0.85)
        getattr(pane, f"setFrontSide{part}Reflectance{at}")(0.08)
        getattr(pane, f"setBackSide{part}Reflectance{at}")(0.08)
    gap = osm.Gas(m, "Argon", 0.014)
    glazing = osm.Construction(m)
    glazing.setName("Double Glazing")
    glazing.setLayers(osm.MaterialVector([pane, gap, pane]))

    shade = osm.Shade(m)
    shade.setName("Roller Shade")
    shade.setVisibleTransmittance(0.1)
    control = osm.ShadingControl(shade)
    control.setName("South Shade Control")
    control.setShadingControlType("OnIfHighSolarOnWindow")
    control.setSetpoint(200)

    def constant(name, value):
        s = osm.ScheduleConstant(m)
        s.setName(name)
        s.setValue(value)
        return s

    office = osm.SpaceType(m)
    office.setName("Office")
    lights = osm.LightsDefinition(m)
    lights.setWattsperSpaceFloorArea(10)
    people = osm.PeopleDefinition(m)
    people.setPeopleperSpaceFloorArea(0.05)
    for load, schedules in (
        (osm.Lights(lights), {"setSchedule": constant("Lights On", 1)}),
        (
            osm.People(people),
            {
                "setNumberofPeopleSchedule": constant("Occupied", 1),
                "setActivityLevelSchedule": constant("Activity", 120),
            },
        ),
    ):
        load.setSpaceType(office)
        for setter, schedule in schedules.items():
            assert getattr(load, setter)(schedule), setter
    m.getRadianceParameters().setAmbientBouncesVMX(VMX_BOUNCES)

    def points(*pts):
        return openstudio.Point3dVector([openstudio.Point3d(*p) for p in pts])

    rooms = {}
    for name, y in (("South Room", 0), ("North Room", 6)):
        outline = points((0, y, 0), (0, y + 6, 0), (8, y + 6, 0), (8, y, 0))
        room = rooms[name] = osm.Space.fromFloorPrint(outline, 3, m).get()
        room.setName(name)
        room.setSpaceType(office)
        zone = osm.ThermalZone(m)
        zone.setName(f"{name} Zone")
        room.setThermalZone(zone)
        for s in room.surfaces():
            s.setConstruction({"Wall": wall, "Floor": floor, "RoofCeiling": ceiling}[s.surfaceType()])
            s.setName(f"{name} {s.surfaceType()} {s.nameString().split()[-1]}")
    osm.matchSurfaces(osm.SpaceVector(list(rooms.values())))
    for s in m.getSurfaces():
        side = round(s.outwardNormal().y())
        if s.surfaceType() != "Wall" or s.outsideBoundaryCondition() != "Outdoors" or not side:
            continue
        window = s.setWindowToWallRatio(0.4, 0.9, True).get()
        window.setName("South Window" if side < 0 else "North Window")
        window.setConstruction(glazing)
        if side < 0:
            assert window.addShadingControl(control)

    for kind, polygon in (
        ("Building", ((0, -1, 2.9), (8, -1, 2.9), (8, 0, 2.9), (0, 0, 2.9))),  # overhang
        ("Site", ((-4, -15, 0), (4, -15, 0), (4, -15, 8), (-4, -15, 8))),  # neighbour
    ):
        group = osm.ShadingSurfaceGroup(m)
        assert group.setShadingSurfaceType(kind)
        surface = osm.ShadingSurface(points(*polygon), m)
        surface.setName("Overhang" if kind == "Building" else "Neighbour")
        surface.setShadingSurfaceGroup(group)
    desks = osm.InteriorPartitionSurfaceGroup(m)
    desks.setSpace(rooms["South Room"])
    desk = osm.InteriorPartitionSurface(points((3, 3.5, 0), (5, 3.5, 0), (5, 3.5, 1.2), (3, 3.5, 1.2)), m)
    desk.setName("Desk Partition")
    desk.setInteriorPartitionSurfaceGroup(desks)
    desk.setConstruction(wall)
    return m


def build_scene(context, config: dict):
    """The test model in the scene, with its template, weather file and (unless `manual`) daylighting objects."""
    import bpy
    import openstudio

    from zonal.blender.io import importers
    from zonal.blender.panels.inspector import ensure_item
    from zonal.core.osm.osm_reader import read_model

    out, scene = Path(config["out"]), context.scene
    model = build_model()
    template = out / "radiance_template.osm"
    if not model.save(openstudio.toPath(str(template)), True):
        raise RuntimeError(f"could not write {template}")
    scene.zonal.template_path = str(template)
    importers.build_scene(context, read_model(model), 1.0, "Radiance Test")
    ensure_item(scene, "WeatherFile", "Weather File").epwPath = config["epw"]
    if not config["manual"]:
        for ob in scene.objects:
            ob.select_set(ob.type == "MESH" and ob.zonal.surfaceType == "Floor")
        for kind in KINDS:
            assert bpy.ops.scene.zonal_add_daylighting(kind=kind) == {"FINISHED"}
        bpy.ops.object.select_all(action="DESELECT")


def choose_measure(scene, config: dict):
    """The Measures panel, ready to run."""
    from zonal.blender.panels import measures

    found = {m.uid: m for m in measures.all_measures()}
    if MEASURE_UID not in found:
        raise RuntimeError(f"the Radiance measure is not in {config['measures']}")
    s = scene.zonal_measures
    s.category, s.measure = "ALL", MEASURE_UID
    next(a for a in s.args if a.key == "rad_settings").set_value(config["quality"])
    s.source, s.output = "SCENE", "FILE"
    s.output_path = str(Path(config["out"]) / "radiance_result.osm")


def summary(folder: Path) -> str:
    """The files of a run and its daylight metrics as text."""
    lines = [str(folder), ""]
    metrics = folder / "radiance" / "output" / "daylight_metrics.csv"
    if metrics.is_file():
        with metrics.open(newline="", encoding="utf-8") as f:
            rows = [[c.strip() for c in row] for row in csv.reader(f) if row]
        widths = [max(len(r[i]) for r in rows if i < len(r)) for i in range(max(map(len, rows)))]
        lines += ["  ".join(c.ljust(w) for c, w in zip(r, widths, strict=False)).rstrip() for r in rows]
    else:
        lines.append("No daylight_metrics.csv: the measure failed or was cancelled, see the text 'Zonal Measure Log'")
    files = sorted(p for p in folder.rglob("*") if p.is_file())
    lines += ["", *(f"{p.stat().st_size:>12,}  {p.relative_to(folder)}" for p in files)]
    return "\n".join(lines)


def sum_up_results():
    """Write a summary of the files the Measures panel keeps to the text 'Radiance Results'."""
    import bpy

    from zonal.core import measures_core

    keep_files = measures_core.keep_files

    def keep(work, folder):
        kept = keep_files(work, folder)
        if kept is not None:
            text = bpy.data.texts.get("Radiance Results") or bpy.data.texts.new("Radiance Results")
            text.clear()
            text.write(summary(kept))
            print(f"[radiance] results\n{text.as_string()}")
        return kept

    measures_core.keep_files = keep


def show(guide, state):
    """Timer: the guide beside the viewport, then the sidebar tab with the Measures panel once it exists."""
    import bpy

    window = bpy.context.window_manager.windows[0]
    view = max((a for a in window.screen.areas if a.type == "VIEW_3D"), key=lambda a: a.width)
    region = {r.type: r for r in view.regions}
    if not state:
        view.spaces.active.show_region_ui = True
        known = set(window.screen.areas)
        with bpy.context.temp_override(window=window, area=view, region=region["WINDOW"]):
            bpy.ops.screen.area_split(direction="VERTICAL", factor=0.3)
        text = min((*(set(window.screen.areas) - known), view), key=lambda a: a.width)
        text.type = "TEXT_EDITOR"
        text.spaces.active.text = guide
        text.spaces.active.show_word_wrap = True
        text.spaces.active.top = 0
        guide.cursor_set(0)
    elif state["n"] == 1:
        with bpy.context.temp_override(window=window, area=view, region=region["WINDOW"]):
            bpy.ops.view3d.view_all()
    state["n"] = state.get("n", 0) + 1
    if state["n"] < 2:
        return 0.5
    try:
        region["UI"].active_panel_category = "Zonal Data"
    except (AttributeError, TypeError):  # the tabs exist only after the sidebar was drawn
        return 0.5 if state["n"] < 10 else None
    return None


def check(config: dict):
    """Run the measure and compare the outcome with what the tutorial promises."""
    import bpy
    import openstudio

    out = Path(config["out"])
    before = set(out.glob("zonal_measures/*/"))
    assert bpy.ops.scene.zonal_run_measure() == {"FINISHED"}, "the measure failed, see the messages above"
    (folder,) = set(out.glob("zonal_measures/*/")) - before
    assert (folder / "radiance" / "output" / "radout.sql").stat().st_size, "radout.sql is empty"
    metrics = (folder / "radiance" / "output" / "daylight_metrics.csv").read_text(encoding="utf-8")
    for room in ROOMS:
        assert room.replace(" ", "_") in metrics or room in metrics, f"no metrics of {room}"
    result = (
        openstudio.osversion.VersionTranslator().loadModel(openstudio.toPath(str(out / "radiance_result.osm"))).get()
    )
    schedules = [
        s.nameString() for s in result.getScheduleFixedIntervals() if s.nameString().endswith("Lights Schedule")
    ]
    assert len(schedules) == len(ROOMS), f"lighting schedules: {schedules}"
    assert not any(z.primaryDaylightingControl().is_initialized() for z in result.getThermalZones())
    assert result.getRadianceParameters().ambientBouncesVMX() == VMX_BOUNCES, "the Radiance parameters were lost"
    (control,) = result.getShadingControls()
    assert [s.nameString() for s in control.subSurfaces()] == ["South Window"], "the shading control was lost"
    assert abs(control.shadingMaterial().get().to_Shade().get().visibleTransmittance() - 0.1) < 1e-6
    print(f"[radiance] OK: {folder}")


def main(config: dict):
    """Set up the add-on and the scene in this Blender."""
    import addon_utils
    import bpy

    sys.path.insert(0, str(ROOT / "src"))
    sys.path.append(str(ROOT / ".venv" / "Lib" / "site-packages"))  # openstudio; same Python as Blender 5.x
    if addon_utils.enable("zonal", default_set=True) is None:  # as an add-on: the Measures panel needs preferences
        raise RuntimeError("the add-on could not be enabled")
    from zonal.blender import preferences

    bpy.context.preferences.view.show_splash = False
    prefs = preferences.prefs()
    prefs.openstudio_app_path, prefs.measures_folder = config["app"], config["measures"]
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    for collection in list(bpy.data.collections):
        bpy.data.collections.remove(collection)
    out = Path(config["out"])
    with bpy.context.temp_override(window=bpy.context.window_manager.windows[0]):  # operators need the selection
        build_scene(bpy.context, config)
    choose_measure(bpy.context.scene, config)
    sum_up_results()
    guide = bpy.data.texts.new("Radiance Test")
    guide.write(GUIDE.format(place=PLACE if config["manual"] else "", quality=config["quality"], out=out))
    bpy.ops.wm.save_as_mainfile(filepath=str(out / "radiance_test.blend"))
    if config["run"]:
        check(config)
    else:
        print(guide.as_string())
        bpy.app.timers.register(partial(show, guide, {}), first_interval=0.5)


if __name__ == "__main__":
    if CONFIG in os.environ:
        main(json.loads(os.environ[CONFIG]))
    else:
        sys.exit(launch())
