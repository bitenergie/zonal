"""OpenStudio measures: find them on disk and run them with the OpenStudio CLI (no bpy).

Listing uses OpenStudio's own BCL classes (`BCLMeasure`). Most measures are Ruby, which the Python bindings cannot run,
so a run writes the model and a one step workflow to a work folder and starts `openstudio run --measures_only`; the
OpenStudio Application installs that program next to its own. The Blender panel is blender/panels/measures.py.

Choices that list model objects are handles, and a model built from the scene gets new handles every time. They are
kept as "object:<idd type>|<name>" (`portable_choices`) and turned back into a handle of the model that is run.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from .scripts_core import ArgDef

NUMBERS = {"Double": float, "Integer": int}
OBJECT_CHOICE = "object:"
STAMP = "%Y%m%d-%H%M%S"
LOG_NAME = "cli.log"
MODEL, ENERGYPLUS, REPORTING = KINDS = ("ModelMeasure", "EnergyPlusMeasure", "ReportingMeasure")


# --- finding measures ------------------------------------------------------------------------


@dataclass
class MeasureArg:
    """One argument of a measure; `default` is None when the measure has none."""

    name: str
    label: str
    type: str  # Double, Integer, Boolean, Choice, String, Path
    default: str | None = None
    required: bool = False
    model_dependent: bool = False
    choices: tuple = ()  # (value, label)


@dataclass
class Measure:
    """A measure found on disk."""

    uid: str
    name: str
    title: str
    description: str
    category: str
    folder: Path
    modified: str = ""
    args: list[MeasureArg] = field(default_factory=list)
    kind: str = MODEL  # one of `KINDS`; only model measures can run by themselves
    script: Path = Path()
    class_name: str = ""


def default_folders(home: Path | None = None) -> list[Path]:
    """The folders the OpenStudio Application uses: the user's own measures, then the downloaded BCL ones."""
    home = home or Path.home()
    return [home / "OpenStudio" / "Measures", home / "BCL"]


def cli_path(app: str | os.PathLike) -> Path | None:
    """The OpenStudio CLI belonging to the OpenStudioApp executable `app`, None if it is not found."""
    if not str(app):
        return None
    name = "openstudio.exe" if sys.platform == "win32" else "openstudio"
    for folder in list(Path(app).parents)[:5]:  # macOS: the application is a bundle inside the install folder
        for path in (folder / name, folder / "bin" / name):
            if path.is_file():
                return path
    return None


def _text(value) -> str | None:
    """An argument value as text the way measure.xml writes it (true / false), None for no value."""
    if value is None:
        return None
    return str(value).lower() if isinstance(value, bool) else str(value)


def _is_handle(value: str) -> bool:
    return value.startswith("{") and value.endswith("}")


def _label(title: str, units: str) -> str:
    return f"{title} ({units})" if units else title


def _xml_arg(a) -> MeasureArg:
    """A `BCLMeasureArgument`. Handles in it belong to the model of the measure's author and are left out."""
    default = a.defaultValue().get() if a.defaultValue().is_initialized() else None
    names = list(a.choiceDisplayNames())
    values = list(a.choiceValues())
    if len(names) != len(values):
        names = values
    choices = tuple((v, n) for v, n in zip(values, names, strict=True) if not _is_handle(v))
    # measures hardly ever set the flag itself
    dependent = a.modelDependent() or (a.type() == "Choice" and (not choices or len(choices) < len(values)))
    units = a.units().get() if a.units().is_initialized() else ""
    return MeasureArg(
        a.name(),
        _label(a.displayName() or a.name(), units),
        a.type(),
        None if default is not None and _is_handle(default) else default,
        a.required(),
        dependent,
        choices,
    )


def _measure(openstudio, folder: Path) -> Measure | None:
    """The measure in `folder`, None if it is unreadable or of another kind."""
    loaded = openstudio.BCLMeasure.load(openstudio.toPath(str(folder)))
    if not loaded.is_initialized():
        return None
    m = loaded.get()
    kind = m.measureType().valueName()
    if kind not in KINDS:
        return None
    script = m.primaryRubyScriptPath()
    if not script.is_initialized():
        script = m.primaryPythonScriptPath()
    modified = m.versionModified()
    return Measure(
        uid=m.uid() or str(folder),
        name=m.name(),
        title=m.displayName() or m.name(),
        description=m.description().strip(),
        category=m.taxonomyTag().split(".")[0] or "Other",
        folder=folder,
        modified=modified.get().toISO8601() if modified.is_initialized() else "",
        args=[_xml_arg(a) for a in m.arguments()],
        kind=kind,
        script=Path(str(script.get())) if script.is_initialized() else Path(),
        class_name=m.className(),
    )


def measure_uid(folder: Path) -> str:
    """The id of the measure in `folder`, empty if there is none."""
    import openstudio

    loaded = openstudio.BCLMeasure.load(openstudio.toPath(str(folder)))
    return loaded.get().uid() if loaded.is_initialized() else ""


def find_measures(folders: Iterable[str | os.PathLike]) -> list[Measure]:
    """The measures below `folders`, sorted by title.

    A measure found several times is listed once: the first folder wins, inside a folder the newest version.
    """
    import openstudio

    found: dict[str, Measure] = {}
    for folder in folders:
        here: dict[str, Measure] = {}
        for xml in sorted(Path(folder).rglob("measure.xml")) if Path(folder).is_dir() else []:
            m = _measure(openstudio, xml.parent)
            if m is not None and (m.uid not in here or m.modified > here[m.uid].modified):
                here[m.uid] = m
        found = {**here, **found}
    return sorted(found.values(), key=lambda m: (m.title.lower(), str(m.folder)))


# --- arguments -------------------------------------------------------------------------------


def _names_by_type(model) -> dict[str, set[str]]:
    """Names of the model's objects per idd type."""
    out: dict[str, set[str]] = {}
    for ob in model.objects():
        if name := ob.nameString():
            out.setdefault(ob.iddObject().name(), set()).add(name)
    return out


def portable_choices(names_by_type: dict[str, set[str]], choices: Iterable[tuple[str, str]]) -> dict[str, str]:
    """Handle -> "object:<type>|<name>" for the (value, label) pairs that are model objects.

    The CLI lists the arguments for a copy of the model with other handles, so objects are recognised by their label,
    which is the name. The type is the one that has all the names (with several, the one with the fewest others).
    """
    objects = {v: label for v, label in choices if _is_handle(v)}
    wanted = set(objects.values())
    kinds = [(len(names), kind) for kind, names in names_by_type.items() if wanted <= names]
    if not objects or not kinds:
        return {}
    kind = min(kinds)[1]
    return {v: f"{OBJECT_CHOICE}{kind}|{name}" for v, name in objects.items()}


def resolve_choice(model, value: str) -> str:
    """The handle in `model` of a choice made portable by `portable_choices`; other values stay as they are.

    Raises:
        RuntimeError: The object is not in the model.
    """
    if not value.startswith(OBJECT_CHOICE):
        return value
    kind, name = value[len(OBJECT_CHOICE) :].split("|", 1)
    for ob in model.getObjectsByName(name, True):
        if ob.iddObject().name() == kind:
            return str(ob.handle())
    raise RuntimeError(f"'{name}' is not in the model: refresh the arguments")


def arg_defs(args: Iterable[MeasureArg]) -> list[ArgDef]:
    """The arguments as panel variables. Numbers without a default become text, so that they can stay empty."""
    out = []
    for a in args:
        kind, default, choices = "string", a.default or "", ()
        if a.type in NUMBERS and a.default not in (None, ""):
            kind, default = a.type.lower().replace("double", "float").replace("integer", "int"), float(a.default)
        elif a.type == "Boolean" and a.default is not None:
            kind, default = "bool", a.default.lower() == "true"
        elif a.type in ("Boolean", "Choice"):
            kind = "choice"
            choices = a.choices or ((("true", "true"), ("false", "false")) if a.type == "Boolean" else ())
            if a.default not in {v for v, _ in choices}:
                choices, default = (("", "<none>"), *choices), ""
        elif a.type == "Path":
            kind = "path"
        out.append(ArgDef(a.name, a.label, kind, default, choices))
    return out


def run_values(args: Iterable[MeasureArg], values: dict, model) -> dict:
    """The panel `values` as workflow arguments; empty ones are left out.

    Raises:
        RuntimeError: A required argument is empty, a number is not one or a chosen object is gone.
    """
    out = {}
    for a in args:
        v = values.get(a.name, "")
        if v == "":
            if a.required:
                hint = " (refresh the arguments to list the objects of the model)" if a.model_dependent else ""
                raise RuntimeError(f"'{a.label}' needs a value{hint}")
            continue
        if a.type in NUMBERS:
            try:
                v = NUMBERS[a.type](f"{v:.7g}" if isinstance(v, float) else v)  # panel numbers are 32 bit floats
            except ValueError:
                raise RuntimeError(f"'{a.label}' is not a number: {v}") from None
        elif a.type == "Boolean":
            v = v if isinstance(v, bool) else v == "true"
        else:
            v = resolve_choice(model, str(v))
        out[a.name] = v
    return out


# --- weather file ----------------------------------------------------------------------------


def _weather(model):
    w = model.getOptionalWeatherFile()
    return w.get() if w.is_initialized() else None


def weather_path(model) -> str:
    """Path of the model's weather file as stored in the model, empty without one."""
    w = _weather(model)
    return str(w.path().get()) if w is not None and w.path().is_initialized() else ""


def _url_field(weather) -> int:
    return weather.iddObject().getFieldIndex("Url").get()


class WeatherGuard:
    """Makes the weather file of a model usable for the CLI, which refuses to run when it cannot find the file.

    Attributes:
        missing: Path of a weather file that does not exist; the measure then runs without one.
    """

    def __init__(self, model, folders: Iterable[Path]):
        """Point the model to the file (looked up in `folders`), or take the weather file out while it runs."""
        self.missing, self._object, self._url, self._used = "", None, "", ""
        w = _weather(model)
        if w is None:
            return
        stored = weather_path(model)
        found = next((p for f in folders if stored and (p := Path(f) / stored).is_file()), None)
        if found is None:
            self.missing, self._object = stored, w.idfObject()  # no path: only site data, nothing is missing
            w.remove()
            return
        self._url = w.getString(_url_field(w)).get()
        self._used = str(found.resolve())
        w.setString(_url_field(w), self._used)

    def restore(self, model) -> bool:
        """Put the original entry back into the changed `model`; True if the measure chose another weather file."""
        w = _weather(model)
        if w is None:
            if self._object is not None:
                model.addObject(self._object)
            return False
        if self._used and Path(weather_path(model)) == Path(self._used):
            w.setString(_url_field(w), self._url)
            return False
        return True


# --- running ---------------------------------------------------------------------------------


def _popen_options(cwd: Path) -> dict:
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONHOME", "PYTHONPATH")}  # the CLI has its own Python
    env["PYTHONDONTWRITEBYTECODE"] = "1"  # leave the measure folders as they are
    return {"cwd": str(cwd), "env": env, "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}


def _explain(log: str) -> str:
    """The reason of a failed CLI call in one line."""
    if m := re.search(r"Version extracted from file '([\d.]+)' is not supported by OpenStudio Version ([\d.]+)", log):
        return f"The linked OpenStudio Application is too old: it has OpenStudio {m[2]}, the model needs {m[1]}"
    if m := re.search(r"cannot load such file -- ([^\s\"]+)", log):
        return f"The measure needs the Ruby library '{m[1]}', which the OpenStudio CLI does not contain"
    if m := re.search(r"No module named '([^']+)'", log):
        return f"The measure needs the Python module '{m[1]}', which the OpenStudio CLI does not find"
    lines = [ln.strip() for ln in log.splitlines() if ln.strip()]
    return next((ln for ln in reversed(lines) if "error" in ln.lower()), lines[-1] if lines else "no output")


def save_model(model, path: Path):
    """Write the model.

    Raises:
        RuntimeError: The file cannot be written.
    """
    import openstudio

    if not model.save(openstudio.toPath(str(path)), True):
        raise RuntimeError(f"could not write '{path}'")


def load_model(path: Path):
    """Load an .osm.

    Raises:
        RuntimeError: The file is not a loadable model.
    """
    import openstudio

    loaded = openstudio.osversion.VersionTranslator().loadModel(openstudio.toPath(str(path)))
    if not loaded.is_initialized():
        raise RuntimeError(f"could not load '{path}' as an OpenStudio model")
    return loaded.get()


def run_cli(cmd: list[str], folder: Path, log: Path, timeout: float) -> tuple[int, str]:
    """Run the CLI in `folder`; returns its exit code and output, which is also written to `log`.

    Raises:
        RuntimeError: It did not end in time.
    """
    with log.open("wb") as f:
        try:
            p = subprocess.run(
                cmd, check=False, stdout=f, stderr=subprocess.STDOUT, timeout=timeout, **_popen_options(folder)
            )
        except subprocess.TimeoutExpired:
            raise RuntimeError(f"no answer from the OpenStudio CLI after {timeout:.0f} s") from None
    return p.returncode, log.read_text(encoding="utf-8", errors="replace")


def compute_arguments(cli: Path, measure: Measure, model, work: Path, timeout: float = 120.0) -> list[MeasureArg]:
    """The arguments of `measure` for `model`, including the choices that depend on it.

    Raises:
        RuntimeError: The CLI cannot load the measure.
    """
    if measure.kind == ENERGYPLUS:
        import openstudio

        source = work / "in.idf"
        openstudio.energyplus.ForwardTranslator().translateModel(model).save(openstudio.toPath(str(source)), True)
    else:
        source = work / "in.osm"
        save_model(model, source)
    cmd = [str(cli), "measure", "-a", str(source), str(measure.folder)]
    xml = measure.folder / "measure.xml"
    before = xml.read_bytes()
    try:
        p = subprocess.run(cmd, check=False, capture_output=True, timeout=timeout, **_popen_options(work))
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"no answer from the OpenStudio CLI after {timeout:.0f} s") from None
    finally:
        if xml.read_bytes() != before:  # the CLI "updates" the measure, which gives it another version
            xml.write_bytes(before)
    out = p.stdout.decode("utf-8", "replace")
    for m in re.finditer(r"^\{", out, re.MULTILINE):  # log lines come first
        try:
            data = json.JSONDecoder().raw_decode(out, m.start())[0]
        except ValueError:
            continue
        if "arguments" in data:
            names = _names_by_type(model)
            return [_json_arg(a, names) for a in data["arguments"]]
        if "name" in data:  # a measure without arguments
            return []
    raise RuntimeError(_explain(out + p.stderr.decode("utf-8", "replace")))


def _json_arg(a: dict, names_by_type: dict[str, set[str]]) -> MeasureArg:
    values = [_text(v) for v in a.get("choice_values", [])]
    choices = list(zip(values, map(str, a.get("choice_display_names") or values), strict=False))
    objects = portable_choices(names_by_type, choices)
    default = _text(a.get("default_value"))
    return MeasureArg(
        a["name"],
        _label(a.get("display_name") or a["name"], a.get("units") or ""),
        a["type"],
        objects.get(default, default),
        bool(a.get("required")),
        bool(a.get("model_dependent")) or any(_is_handle(v) for v in values),
        tuple((objects.get(v, v), label) for v, label in choices),
    )


@dataclass
class RunResult:
    """Outcome of a measure run.

    Attributes:
        status: "Success", "NA" (not applicable) or "Fail".
        messages: (level, text) pairs, levels as in Blender's `report`.
        osm: The changed model, None unless the run succeeded.
        log: Output of the CLI.
    """

    status: str
    messages: list[tuple[str, str]]
    osm: Path | None
    log: str


class MeasureRun:
    """One measure running in the OpenStudio CLI."""

    def __init__(self, cli: Path, measure: Measure, model, arguments: dict, work: Path):
        """Write the model and the workflow to the empty folder `work` and start the CLI."""
        self.work = work
        save_model(model, work / "in.osm")
        osw = {
            "seed_file": str(work / "in.osm"),
            "measure_paths": [str(measure.folder.parent)],
            "steps": [{"measure_dir_name": measure.folder.name, "arguments": arguments}],
        }
        (work / "job.osw").write_text(json.dumps(osw, indent=1), encoding="utf-8")
        with (work / LOG_NAME).open("wb") as log:
            cmd = [str(cli), "run", "--measures_only", "--workflow", str(work / "job.osw")]
            self.process = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, **_popen_options(work))

    def running(self) -> bool:
        """Whether the CLI still works."""
        return self.process.poll() is None

    def cancel(self):
        """Stop the CLI."""
        self.process.kill()
        self.process.wait()

    def result(self, timeout: float | None = None) -> RunResult:
        """Wait for the end and read what the measure reported.

        Raises:
            RuntimeError: It did not end within `timeout` seconds.
        """
        try:
            code = self.process.wait(timeout)
        except subprocess.TimeoutExpired:
            self.cancel()
            raise RuntimeError(f"no answer from the OpenStudio CLI after {timeout:.0f} s") from None
        log = (self.work / LOG_NAME).read_text(encoding="utf-8", errors="replace")
        return read_result(self.work, code, log)


def read_result(work: Path, code: int, log: str) -> RunResult:
    """The `RunResult` of the finished workflow in `work` (`code`: exit code of the CLI)."""
    step = {}
    out = work / "out.osw"
    if out.is_file():
        steps = json.loads(out.read_text(encoding="utf-8")).get("steps") or [{}]
        step = steps[0].get("result") or {}
    osm = work / "run" / "in.osm"
    return step_result(step, code or not osm.is_file(), log, osm)


def step_result(step: dict, code: int, log: str, osm: Path | None = None) -> RunResult:
    """The `RunResult` of a step as the CLI describes it; with a `code` other than 0 a success is none."""
    messages = [("ERROR", t) for t in step.get("step_errors", [])]
    messages += [("WARNING", t) for t in step.get("step_warnings", [])]
    messages += [("INFO", t) for t in step.get("step_info", [])]
    messages += [("INFO", t) for k in ("step_initial_condition", "step_final_condition") if (t := step.get(k))]
    status = str(step.get("step_result") or "Fail")
    if status not in ("NA", "Fail") and code:
        status = "Fail"
    if status == "Fail" and not step.get("step_errors"):
        messages.insert(0, ("ERROR", _explain(log)))
    ok = status not in ("NA", "Fail")
    return RunResult("Success" if ok else status, messages, osm if ok else None, log)


def keep_files(work: Path, folder: Path) -> Path | None:
    """Move what the measure of the finished run in `work` wrote besides the model (tables, databases, images).

    Args:
        work: Work folder of the `MeasureRun`.
        folder: Where to put the files; a number is added if it exists.

    Returns:
        The new folder, None if the measure wrote no files.
    """
    for step in sorted((work / "run").glob("000_*")):  # the measure runs in the folder "<step>_<measure>"
        if any(p.is_file() for p in step.rglob("*")):
            target = free_path(folder)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(step, target)
            return target
    return None


def hvac_count(model) -> int:
    """Number of HVAC systems: air loops, plant loops and zone equipment."""
    return len(model.getAirLoopHVACs()) + len(model.getPlantLoops()) + len(model.getZoneHVACComponents())


# --- files -----------------------------------------------------------------------------------


def free_path(path: Path) -> Path:
    """`path`, with a number added if the file exists."""
    n, out = 2, path
    while out.exists():
        out, n = path.with_name(f"{path.stem}_{n}{path.suffix}"), n + 1
    return out


def backup_path(folder: Path, stem: str, when: datetime | None = None) -> Path:
    """Name of a new backup of `<stem>.blend` in `folder`."""
    return free_path(folder / f"{stem}_{(when or datetime.now()).strftime(STAMP)}.blend")


def prune_backups(folder: Path, stem: str, keep: int) -> list[Path]:
    """Delete all but the newest `keep` backups of `<stem>.blend`; other files are never touched."""
    ours = re.compile(re.escape(stem) + r"_(\d{8}-\d{6})(?:_(\d+))?\.blend")
    found = [(m[1], int(m[2] or 1), p) for p in folder.glob("*.blend") if (m := ours.fullmatch(p.name))]
    old = [p for *_, p in sorted(found, reverse=True)[max(keep, 1) :]]
    for p in old:
        p.unlink()
    return old
