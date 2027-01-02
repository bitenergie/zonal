"""Run Rebuild Rooms on the gbXML sample files and write before / after pictures with a summary, to look through.

    uv run python scripts/fetch_gbxml_samples.py          # once: the sample files
    uv run python scripts/review_rebuild.py               # all files up to 8 MB
    uv run python scripts/review_rebuild.py aim urban     # only files with one of these texts in their name
    uv run python scripts/review_rebuild.py --max-mb 30 --jobs 4 --timeout 3600

Output: rebuild_review/summary.md (git-ignored), the files with the most errors left first. Every file is imported,
checked with Check Model, rebuilt with the defaults of the command and checked again, in a process of its own with an
empty Blender profile. Results of files that are not part of a run stay in the summary; `--clean` removes them.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "rebuild_review"
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

VIEWS = {
    "outside": "Outside",
    "open": "Top storeys, ceilings and roofs hidden",
    "problems": "Problems: red = error, orange = warning",
}
SIZE = (1000, 700)
RED, ORANGE, PLAIN = (0.9, 0.05, 0.05, 1.0), (1.0, 0.5, 0.0, 1.0), (0.6, 0.6, 0.6, 0.08)
REPORT = re.compile(r"^(?:Info|Warning|Error): (Rebuilt \d+ of .*|No room could be rebuilt.*)$", re.MULTILINE)
MAX_ROOMS = 15  # per kind of error
MAX_NOTES = 30  # per file in the summary, all are in result.json


# ---- one file, in a process of its own ---------------------------------------------------


class Pictures:
    """Workbench pictures of the rooms, all from the place that fits the model before the rebuild."""

    def __init__(self, bpy, folder: Path):
        from mathutils import Euler, Vector

        self.bpy, self.folder = bpy, folder
        scene = bpy.context.scene
        points = [o.matrix_world @ v.co for o in self.surfaces() for v in o.data.vertices]
        turn = Euler((math.radians(55), 0, math.radians(30)), "XYZ").to_matrix()
        seen = [turn.transposed() @ p for p in points]
        low, high = (Vector([f(p[i] for p in seen) for i in range(3)]) for f in (min, max))
        size = high - low
        camera = bpy.data.cameras.new("Review")
        camera.type = "ORTHO"
        camera.ortho_scale = max(size.x, size.y * SIZE[0] / SIZE[1], 1.0) * 1.08
        away = size.length + 10
        camera.clip_start, camera.clip_end = 0.1, 3 * away
        ob = bpy.data.objects.new("Review", camera)
        middle = (low + high) / 2
        ob.matrix_world = turn.to_4x4()
        ob.location = turn @ Vector((middle.x, middle.y, high.z + away))
        scene.collection.objects.link(ob)
        scene.camera = ob
        self.to_camera = turn @ Vector((0, 0, 1))

        scene.render.engine = "BLENDER_WORKBENCH"
        scene.render.resolution_x, scene.render.resolution_y = SIZE
        scene.render.resolution_percentage = 100
        scene.render.image_settings.file_format = "WEBP"
        scene.render.image_settings.quality = 85
        scene.view_settings.view_transform = "Standard"
        scene.display.render_aa = "8"
        shading = scene.display.shading
        shading.light, shading.color_type = "STUDIO", "OBJECT"
        shading.show_object_outline, shading.show_cavity = True, True
        scene.world = bpy.data.worlds.new("Review")
        scene.world.color = (1, 1, 1)

    def surfaces(self) -> list:
        """Surfaces and openings of the rooms; shading and loose geometry are not in the pictures."""
        from zonal.blender.edit.surface_ops import is_loose, space_collection
        from zonal.blender.panels.render_modes import _surface_type_of
        from zonal.core import schema

        kinds = {*schema.BASE_SURFACE_TYPES, *schema.SUBSURFACE_TYPES}
        return [
            o
            for o in self.bpy.context.scene.objects
            if o.type == "MESH"
            and o.data.polygons
            and not is_loose(o)
            and space_collection(o)
            and _surface_type_of(o) in kinds
        ]

    def _covers(self, surfaces) -> set:
        """Flat faces above the floor of their room, whichever way they face (gbXML files mix that up)."""
        from zonal.blender.edit.surface_ops import space_collection

        flat, floor = [], {}
        for ob in surfaces:
            heights = [(ob.matrix_world @ v.co).z for v in ob.data.vertices]
            room = space_collection(ob)
            floor[room] = min(floor.get(room, math.inf), *heights)
            if abs((ob.matrix_world.to_3x3() @ ob.data.polygons[0].normal).normalized().z) > 0.25:
                flat.append((ob, room, sum(heights) / len(heights)))
        return {ob for ob, room, height in flat if height > floor[room] + 0.5}

    @contextlib.contextmanager
    def _apart(self, surfaces):
        """Keep faces in one plane from flickering: surfaces a little into their room, openings towards the camera."""
        from zonal.blender.panels.render_modes import _surface_type_of
        from zonal.core import schema

        before = [(ob, ob.matrix_world.copy()) for ob in surfaces]
        for ob, matrix in before:
            if _surface_type_of(ob) in schema.SUBSURFACE_TYPES:
                shift = self.to_camera * 0.05
            else:
                shift = (matrix.to_3x3() @ ob.data.polygons[0].normal).normalized() * -0.01
            moved = matrix.copy()
            moved.translation += shift
            ob.matrix_world = moved
        try:
            yield
        finally:
            for ob, matrix in before:
                ob.matrix_world = matrix
            self.bpy.context.view_layer.update()

    def take(self, stage: str, findings: list) -> None:
        """Save the pictures `<stage>-<view>.webp`."""
        from zonal.blender.panels.render_modes import apply_render_mode

        bpy, scene = self.bpy, self.bpy.context.scene
        surfaces = self.surfaces()
        shown, covers = set(surfaces), self._covers(surfaces)
        apply_render_mode(scene, "SURFACE_TYPE")
        for view in VIEWS:
            if view == "problems":
                faults = {
                    level: {name for f in findings if f["severity"] == level for name in f["objects"]}
                    for level in ("ERROR", "WARNING")
                }
                for ob in surfaces:
                    ob.color = RED if ob.name in faults["ERROR"] else ORANGE if ob.name in faults["WARNING"] else PLAIN
            for ob in scene.objects:
                ob.hide_render = ob.type == "MESH" and (ob not in shown or (view == "open" and ob in covers))
            scene.render.filepath = str(self.folder / f"{stage}-{view}.webp")
            with self._apart(surfaces):
                bpy.ops.render.render(write_still=True)


def _checked(bpy) -> dict:
    """Result of Check Model on the scene."""
    from zonal.blender.data import session

    if "FINISHED" not in bpy.ops.object.zonal_check_model(check_for="BLENDER"):
        return {"rooms": 0, "clean": 0, "findings": []}
    st = session.state(bpy.context)
    findings = [
        {"kind": f.kind, "room": f.name, "size": f.size, "severity": f.severity, "objects": json.loads(f.objects)}
        for f in st.findings
    ]
    return {"rooms": st.checked_rooms, "clean": st.clean_rooms, "findings": findings}


def work(source: str, folder: Path) -> None:
    """Import, check, rebuild and check again; `result.json` is written after each step, so a crash leaves the rest."""
    if not os.environ.get("BLENDER_USER_RESOURCES"):
        raise SystemExit("BLENDER_USER_RESOURCES must point to an empty folder")
    import bpy

    import zonal

    bpy.ops.wm.read_factory_settings(use_empty=True)
    zonal.register()
    from zonal.blender import preferences

    result: dict = {"step": "import"}

    def step(name: str) -> None:
        result["step"] = name
        (folder / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")

    step("import")
    bpy.ops.import_scene.openstudio_gbxml(filepath=source)
    bpy.context.view_layer.update()
    step("check before")
    result["before"] = _checked(bpy)
    if not result["before"]["rooms"]:
        result["note"] = "The file has no surfaces in rooms"
        step("done")
        return
    step("pictures before")
    pictures = Pictures(bpy, folder)
    result["before"]["surfaces"] = len(pictures.surfaces())
    pictures.take("before", result["before"]["findings"])
    step("rebuild")
    start = time.perf_counter()
    answer = bpy.ops.object.zonal_rebuild_rooms(scope="ALL")
    result["seconds"] = time.perf_counter() - start
    result["rebuilt"] = "FINISHED" in answer
    result["notes"] = list(preferences.LAST_MESSAGES)
    bpy.context.view_layer.update()
    step("check after")
    result["after"] = _checked(bpy)
    step("pictures after")
    result["after"]["surfaces"] = len(pictures.surfaces())
    pictures.take("after", result["after"]["findings"])
    step("done")


# ---- all files ---------------------------------------------------------------------------


def run(sample, folder: Path, timeout: float) -> dict:
    """Work on one sample in a new process; returns (and stores) its result."""
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    log = ""
    with tempfile.TemporaryDirectory(prefix="zonal_review_", ignore_cleanup_errors=True) as scratch:
        profile, data = Path(scratch, "profile"), Path(scratch, "data")
        profile.mkdir()
        data.mkdir()
        env = {**os.environ, "BLENDER_USER_RESOURCES": str(profile), "PYTHONIOENCODING": "utf-8"}
        command = [sys.executable, __file__, "--work", str(sample.place(data)), str(folder)]
        try:
            done = subprocess.run(
                command, env=env, timeout=timeout, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False
            )
            log, code = done.stdout.decode("utf-8", "replace"), done.returncode
            fault = "" if code == 0 else f"stopped with code {code}"
        except subprocess.TimeoutExpired as error:
            log, fault = (error.stdout or b"").decode("utf-8", "replace"), f"stopped after {timeout:.0f} s"
    (folder / "log.txt").write_text(log, encoding="utf-8")
    path = folder / "result.json"
    result = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"step": "start"}
    if result["step"] != "done":
        lines = [line.strip() for line in log.splitlines() if re.match(r"\s*(\w*Error|\w*Exception)\b.*:", line)]
        result["failed"] = f"{result['step']}: {fault or 'not finished'}" + (f" ({lines[-1]})" if lines else "")
    if told := REPORT.findall(log):
        result["report"] = told[-1]
    result |= {"name": sample.name, "size": sample.size, "date": f"{datetime.now():%Y-%m-%d %H:%M}"}
    path.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return result


def folders(found) -> dict:
    """Folder name -> sample; always made from all samples, so a name does not depend on the files of a run."""
    out: dict = {}
    for sample in found:
        stem = Path((sample.member or sample.path.name).replace("\\", "/")).stem
        slug = re.sub(r"[^a-z0-9]+", "-", stem.lower()).strip("-")
        name, n = slug, 1
        while name in out:
            n += 1
            name = f"{slug}-{n}"
        out[name] = sample
    return out


def _count(stage: dict | None, severity: str) -> int | None:
    """Number of findings of a severity, None if the step was not reached."""
    return None if stage is None else sum(f["severity"] == severity for f in stage["findings"])


def _change(result: dict, value) -> str:
    """`before → after` of a number."""
    a, b = (value(result.get(stage)) for stage in ("before", "after"))
    return " → ".join("–" if v is None else str(v) for v in (a, b))


def _text(value: str) -> str:
    """Plain text for Markdown: names from the files may hold anything."""
    return re.sub(r"([\\`*_{}\[\]<>|#~$])", r"\\\1", " ".join(str(value).split()))


def _status(result: dict) -> str:
    """One word on how it went."""
    if "failed" in result:
        return "**failed**"
    if "after" not in result:
        return "no rooms"
    if not result["rebuilt"]:
        return "**not rebuilt**"
    before, after = (_count(result[s], "ERROR") for s in ("before", "after"))
    return "no errors" if not after else "better" if after < before else "same" if after == before else "**worse**"


def _problem_table(result: dict) -> list:
    """Table of the kinds of problems before and after."""
    from zonal.core.rooms.model_check import KINDS

    sums = {}
    for stage in ("before", "after"):
        number, size = Counter(), Counter()
        for f in result.get(stage, {}).get("findings", []):
            number[f["severity"], f["kind"]] += 1
            size[f["severity"], f["kind"]] += f["size"]
        sums[stage] = number, size
    order, severities = list(KINDS), ["ERROR", "WARNING", "INFO"]
    keys = sorted({*sums["before"][0], *sums["after"][0]}, key=lambda k: (severities.index(k[0]), order.index(k[1])))
    if not keys:
        return ["No problems found.", ""]
    lines = ["| Problem | Severity | Before | After |", "| --- | --- | ---: | ---: |"]
    for key in keys:
        cells = []
        for stage in ("before", "after"):
            number, size = sums[stage]
            unit = KINDS[key[1]]
            extra = f" ({size[key]:.1f} {unit})" if unit and size[key] else ""
            cells.append("–" if stage not in result else f"{number[key]}{extra}")
        lines.append(f"| {key[1].replace('_', ' ').capitalize()} | {key[0].lower()} | {cells[0]} | {cells[1]} |")
    return [*lines, ""]


def _section(name: str, result: dict) -> list:
    """Details and pictures of one file."""
    lines = [
        f"## {name}",
        "",
        f"{_text(result['name'])}, {result['size'] / 1e6:.1f} MB",
        "",
    ]
    if "failed" in result:
        lines += [f"**Failed:** {_text(result['failed'])} ([log]({name}/log.txt))", ""]
    for key in ("note", "report"):
        if key in result:
            lines += [_text(result[key]), ""]
    if "before" not in result or "note" in result:
        return lines
    lines += _problem_table(result)
    left: dict = {}
    for f in result.get("after", {}).get("findings", []):
        if f["severity"] == "ERROR":
            left.setdefault(f["kind"], {})[f["room"]] = None  # a dict keeps the order
    for kind, rooms in left.items():
        more = f" and {len(rooms) - MAX_ROOMS} more" if len(rooms) > MAX_ROOMS else ""
        named = ", ".join(_text(room) for room in list(rooms)[:MAX_ROOMS])
        lines.append(f"- {kind.replace('_', ' ').capitalize()} after the rebuild: {named}{more}")
    if left:
        lines.append("")
    lines += ["| | Before | After |", "| --- | --- | --- |"]
    for view, title in VIEWS.items():
        cells = [
            f"![{stage}]({name}/{stage}-{view}.webp)" if (OUT / name / f"{stage}-{view}.webp").exists() else "–"
            for stage in ("before", "after")
        ]
        lines.append(f"| {title} | {cells[0]} | {cells[1]} |")
    lines.append("")
    if notes := result.get("notes"):
        lines += ["<details>", f"<summary>{len(notes)} message(s) of Rebuild Rooms</summary>", ""]
        lines += [f"- {_text(n)}" for n in notes[:MAX_NOTES]]
        if len(notes) > MAX_NOTES:
            lines.append(f"- {len(notes) - MAX_NOTES} more in [result.json]({name}/result.json)")
        lines += ["", "</details>", ""]
    return lines


def write_summary() -> Path:
    """Make `summary.md` from all results in the folder."""
    results = {}
    for path in OUT.glob("*/result.json"):
        result = json.loads(path.read_text(encoding="utf-8"))
        if "name" in result:  # else its run was interrupted
            results[path.parent.name] = result

    def rank(item):
        name, r = item
        wrong = "failed" in r or not r.get("rebuilt", True)
        return not wrong, -(_count(r.get("after"), "ERROR") or 0), -(_count(r.get("after"), "WARNING") or 0), name

    ordered = sorted(results.items(), key=rank)
    states = Counter(_status(r).strip("*") for _, r in ordered)
    lines = [
        "# Rebuild Rooms on the gbXML sample files",
        "",
        f"{len(ordered)} files: " + ", ".join(f"{n} {state}" for state, n in states.most_common()) + ".",
        "",
        (
            "Made by `scripts/review_rebuild.py`. Numbers are before → after. Errors and warnings are those of Check Model "
            "(Blender model, default gap distance); the result compares the errors. The pictures of a file all have the "
            "same view, and leave out shading and loose geometry."
        ),
        "",
        "| File | Result | Errors | Warnings | Rooms without problems | Surfaces and openings | Rebuild | Run |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for name, r in ordered:
        cells = [
            f"[{name}](#{name})",
            _status(r),
            _change(r, lambda s: _count(s, "ERROR")),
            _change(r, lambda s: _count(s, "WARNING")),
            _change(r, lambda s: s and f"{s['clean']} / {s['rooms']}"),
            _change(r, lambda s: s and s.get("surfaces")),
            f"{r['seconds']:.1f} s" if "seconds" in r else "–",
            r["date"],
        ]
        lines.append(f"| {' | '.join(cells)} |")
    lines.append("")
    for name, r in ordered:
        lines += _section(name, r)
    path = OUT / "summary.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def main() -> None:
    """Run the chosen files side by side and write the summary."""
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # Windows: "→" when the output is piped
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("names", nargs="*", help="only files with one of these texts in their name")
    parser.add_argument("--max-mb", type=float, default=8.0, help="leave out larger files (default: 8)")
    parser.add_argument(
        "--jobs", type=int, default=min(10, max(1, (os.cpu_count() or 1) // 2)), help="files at the same time"
    )
    parser.add_argument("--timeout", type=float, default=1200, help="seconds per file (default: 1200)")
    parser.add_argument("--clean", action="store_true", help="remove all earlier results first")
    args = parser.parse_args()

    from gbxml_samples import samples

    everything = folders(samples())
    if not everything:
        raise SystemExit("No sample files: run scripts/fetch_gbxml_samples.py first")
    wanted = [n.lower() for n in args.names]
    chosen = {
        name: s
        for name, s in everything.items()
        if s.size <= args.max_mb * 1e6 and (not wanted or any(w in name or w in s.name.lower() for w in wanted))
    }
    if not chosen:
        raise SystemExit("No sample file fits these names and --max-mb")
    if args.clean:
        shutil.rmtree(OUT, ignore_errors=True)
    print(f"{len(chosen)} of {len(everything)} files, {args.jobs} at a time")
    with ThreadPoolExecutor(args.jobs) as pool:
        jobs = {pool.submit(run, s, OUT / name, args.timeout): name for name, s in chosen.items()}
        for n, job in enumerate(as_completed(jobs), 1):
            r = job.result()
            errors = _change(r, lambda s: _count(s, "ERROR"))
            print(
                f"[{n}/{len(jobs)}] {jobs[job]}: {r.get('failed') or _status(r).strip('*')}, errors {errors}",
                flush=True,
            )
    print(f"Summary: {write_summary()}")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--work"]:
        work(sys.argv[2], Path(sys.argv[3]))
    else:
        with contextlib.suppress(KeyboardInterrupt):
            main()
