"""Measures that run with every export (no bpy); finding and running a single one is in `measures_core`.

Model measures change the model before it is written, one after another. EnergyPlus measures run on the finished .idf;
with an .osm, they and the reporting measures become steps of its workflow, which the OpenStudio Application and the
CLI run with the simulation. If a measure fails there is no export: a file without it would look complete.
"""

from __future__ import annotations

import json
import re
import shutil
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from . import measures_core as mc

RUNNER = Path(__file__).parent / "measure_runner"
MARK = "Zonal: "  # name of our steps in a workflow, which can have others of the user
TIMEOUT = 1800.0  # seconds for one measure: Blender waits for it
LOST = re.compile(r"named '([^']*)', points to an object named (.+) from field \d+, but that object cannot be located")


@dataclass
class Step:
    """A measure with the values of its arguments (`MeasureArg.name` -> panel value)."""

    measure: mc.Measure
    args: list[mc.MeasureArg]
    values: dict


@dataclass
class ExportMeasures:
    """The measures of an export.

    Attributes:
        cli: The OpenStudio CLI.
        steps: The measures in their order.
        folders: Where the weather file of the model may be.
        files: Folder for what the measures write besides the model, one folder per measure.
        done: Titles of the measures that ran.
    """

    cli: Path
    steps: list[Step]
    folders: list[Path]
    files: Path
    done: list[str] = field(default_factory=list)

    def of(self, *kinds: str) -> list[Step]:
        """The steps of these kinds of measure."""
        return [s for s in self.steps if s.measure.kind in kinds]

    # --- on the model

    def change_model(self, model, warn: Callable[[str], None]):
        """Run the model measures; returns the changed model.

        Raises:
            RuntimeError: A measure failed.
        """
        for step in self.of(mc.MODEL):
            model = self._run(step, model, warn, self._on_model)
        return model

    def _on_model(self, step: Step, model, warn, work: Path):
        arguments = mc.run_values(step.args, step.values, model)
        guard = mc.WeatherGuard(model, self.folders)
        if guard.missing:
            warn(f"{step.measure.title}: weather file not found, ran without it: {guard.missing}")
        result = mc.MeasureRun(self.cli, step.measure, model, arguments, work).result(TIMEOUT)
        if self._is_done(step, result, warn, work):
            model = mc.load_model(result.osm)
        guard.restore(model)
        return model

    # --- on the .idf

    def change_idf(self, path: Path, model, warn: Callable[[str], None]) -> None:
        """Run the EnergyPlus measures on a written .idf.

        The workflow of the CLI cannot do it: it reads an .idf as an OpenStudio model first, which loses objects.

        Raises:
            RuntimeError: A measure failed.
        """
        for step in self.of(mc.ENERGYPLUS):
            self._run(step, model, warn, lambda *a: self._on_idf(path, *a))

    def _on_idf(self, idf: Path, step: Step, model, warn, work: Path):
        measure, out = step.measure, work / "out.json"
        weather = mc.weather_path(model)
        epw = next((p for f in self.folders if weather and (p := Path(f) / weather).is_file()), "")
        values = mc.run_values(step.args, step.values, model)
        job = {
            "idf": str(idf),
            "osm": str(work / "in.osm"),
            "epw": str(epw),
            "out": str(out),
            "folder": str(measure.folder),
            "script": str(measure.script),
            "class": measure.class_name,
            "arguments": {k: mc._text(v) for k, v in values.items()},
        }
        mc.save_model(model, work / "in.osm")
        (work / "job.json").write_text(json.dumps(job), encoding="utf-8")
        inside = work / "run" / "000_measure"  # what it writes is found there, as after a workflow
        inside.mkdir(parents=True)
        python = measure.script.suffix == ".py"
        command = "execute_python_script" if python else "execute_ruby_script"
        cmd = [str(self.cli), command, str(RUNNER / ("run.py" if python else "run.rb")), str(work / "job.json")]
        code, log = mc.run_cli(cmd, inside, work / mc.LOG_NAME, TIMEOUT)
        for name, gone in dict.fromkeys(LOST.findall(log)):
            warn(
                f"{measure.title}: '{name}' refers to '{gone}', which does not exist: OpenStudio has emptied the field"
            )
        found = json.loads(out.read_text(encoding="utf-8")) if out.is_file() else None
        result = mc.step_result({"step_result": "Success", **found} if found is not None else {}, code, log)
        self._is_done(step, result, warn, work)
        return model

    # --- both

    def _run(self, step: Step, model, warn, run):
        with tempfile.TemporaryDirectory(prefix="zonal_measure_", ignore_cleanup_errors=True) as work:
            try:
                return run(step, model, warn, Path(work))
            except RuntimeError as e:
                title = step.measure.title
                raise RuntimeError(f"Nothing exported, the measure '{title}' failed: {e}") from None

    def _is_done(self, step: Step, result: mc.RunResult, warn, work: Path) -> bool:
        """Report the messages of a run and keep its files; False if the measure was not applicable."""
        title = step.measure.title
        if result.status == "Fail":
            raise RuntimeError("; ".join(t for level, t in result.messages if level == "ERROR") or "no message")
        for level, text in result.messages:
            if level == "WARNING":
                warn(f"{title}: {text}")
        if result.status == "NA":
            reason = next((t for level, t in result.messages if level == "INFO"), "")
            warn(f"{title}: not applicable, nothing changed" + (f" ({reason})" if reason else ""))
            return False
        for folder in sorted((work / "run").glob("000_*")):
            if any(p.is_file() for p in folder.rglob("*")):
                shutil.copytree(folder, self.files / step.measure.name, dirs_exist_ok=True)
        self.done.append(title)
        return True

    # --- the workflow of an .osm

    def add_to_workflow(self, osm_path: Path, model) -> None:
        """Enter the EnergyPlus and reporting measures as steps in the workflow of a written .osm.

        Raises:
            RuntimeError: A value is missing, or a measure cannot be copied.
        """
        steps = []
        measures = osm_path.parent / osm_path.stem / "measures"
        for step in self.of(mc.ENERGYPLUS, mc.REPORTING):
            title = step.measure.title
            try:
                arguments = mc.run_values(step.args, step.values, model)
                folder = _copy_measure(step.measure, measures)
            except (RuntimeError, OSError) as e:
                raise RuntimeError(f"measure '{title}': {e}") from None
            steps.append({"name": MARK + title, "measure_dir_name": folder.name, "arguments": arguments})
            self.done.append(title)
        set_workflow_steps(osm_path, steps)

    def tell_left_out(self, kinds: tuple[str, ...], warn: Callable[[str], None]) -> None:
        """Warn about the measures the format has no place for."""
        if names := [s.measure.title for s in self.of(*kinds)]:
            place = "an .osm" if kinds == (mc.REPORTING,) else "an .osm or .idf"
            warn(f"Measures left out, they need {place}: {', '.join(names)}")


def _copy_measure(measure: mc.Measure, folder: Path) -> Path:
    """Copy a measure into the project folder of an .osm, where the OpenStudio Application looks for it."""
    name, n = measure.folder.name, 1
    while (target := folder / name).exists() and mc.measure_uid(target) != measure.uid:
        n += 1
        name = f"{measure.folder.name}_{n}"
    if target.resolve() != measure.folder.resolve():
        skip = shutil.ignore_patterns("__pycache__", "tests", ".git")
        shutil.copytree(measure.folder, target, dirs_exist_ok=True, ignore=skip)
    return target


def set_workflow_steps(osm_path: Path, steps: list[dict]) -> None:
    """Replace our steps in ``<osm name>/workflow.osw``; those the user added in the OpenStudio Application stay."""
    path = osm_path.parent / osm_path.stem / "workflow.osw"
    now = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        if not steps:
            return
        data = {"seed_file": f"../{osm_path.name}", "created_at": now}
    others = [s for s in data.get("steps") or [] if not str(s.get("name", "")).startswith(MARK)]
    if not steps and len(others) == len(data.get("steps") or []):
        return
    data.update(steps=[*others, *steps], updated_at=now)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=3), encoding="utf-8")
