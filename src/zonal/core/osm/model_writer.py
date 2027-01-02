"""Build the model of a scene and write it: .osm with its weather file and workflow, gbXML, SDD and IDF."""

from __future__ import annotations

import re
import shutil
import tempfile
from collections import Counter
from datetime import UTC
from pathlib import Path

from ..export_measures import set_workflow_steps
from ..measures_core import ENERGYPLUS, REPORTING
from . import extra_objects, kept_idf
from .gltf_reader import GltfScene, read_gltf
from .kept import unpacked
from .osm_builder import BuildOptions, BuildReport, build_model


def scene_to_osm(scene: GltfScene, osm_path, opts: BuildOptions | None = None) -> BuildReport:
    """Build the model from already collected faces (e.g. straight from Blender meshes) and save the .osm."""
    model, report = _final_model(scene, opts)
    _tell_energyplus(report)
    import openstudio

    _localize_weather_file(model, osm_path, report)
    if opts is not None and opts.measures is not None:
        opts.measures.add_to_workflow(Path(osm_path).resolve(), model)
    else:
        set_workflow_steps(Path(osm_path).resolve(), [])
    if not model.save(openstudio.path(str(osm_path)), True):
        raise RuntimeError(f"could not write {osm_path}")
    return report


def _final_model(scene: GltfScene, opts: BuildOptions | None) -> tuple:
    """`build_model`, then the measures of the export that change the model."""
    opts = opts or BuildOptions()
    model, report = build_model(scene, opts)
    if opts.measures is not None:
        model = opts.measures.change_model(model, report.warnings.append)
    return model, report


def _localize_weather_file(model, osm_path, report: BuildReport):
    """Copy the .epw to ``<osm dir>/files`` and reference it by file name, as the OpenStudio app does.

    The app resolves a weather file through the model's file paths (``<osm name>/files``, ...), so an absolute
    path to some other folder shows up as "not set" in its GUI.
    """

    osm_path = Path(osm_path)
    osw = osm_path.resolve().parent / osm_path.stem / "workflow.osw"
    try:
        wf = model.getWeatherFile()
        url = wf.url()
        src = Path(url.get()) if url.is_initialized() else None
        if src is None or not src.is_file():
            # the osw's weather_file replaces the model's weather file when the app opens it, so a stale one
            # (from an earlier export) must not survive
            _write_workflow(osw, osm_path.name, None)
            return
        # the OpenStudio app resolves it in <osm name>/files (its project folder), the CLI/measures in ./files
        base = osm_path.resolve().parent
        for files in (base / "files", base / osm_path.stem / "files"):
            files.mkdir(parents=True, exist_ok=True)
            dst = files / src.name
            if not (dst.exists() and dst.samefile(src)):
                shutil.copy2(src, dst)
        _write_workflow(osw, osm_path.name, src.name)
        o = wf.iddObject()
        idx = next(i for i in range(o.numFields()) if o.getField(i).get().name() == "Url")
        if not wf.setString(idx, src.name):
            raise RuntimeError("could not set the Url field")
    except Exception as e:
        report.warnings.append(f"weather file: could not copy next to the .osm ({e})")


def _write_workflow(osw_path, osm_name: str, epw_name: str | None):
    """``<osm name>/workflow.osw`` as the OpenStudio app writes it: it links the seed model and the weather file.

    Per the OSW spec a ``weather_file`` in the osw replaces the weather file of the seed model before
    measures run, so the osw must always agree with the model: ``epw_name`` is set, or (None) any stale
    ``weather_file`` is removed. An osw already written by the app is only updated; with no weather file
    and no existing osw nothing is written.
    """
    import json
    from datetime import datetime

    now = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    try:
        data = json.loads(osw_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        if epw_name is None:
            return
        data = {"created_at": now, "steps": []}
    data.update(seed_file=f"../{osm_name}", updated_at=now)
    if epw_name:
        data["weather_file"] = epw_name
    else:
        data.pop("weather_file", None)
    osw_path.parent.mkdir(parents=True, exist_ok=True)
    osw_path.write_text(json.dumps(data, indent=3), encoding="utf-8")


def _write_error(path, translator) -> RuntimeError:
    """The error of a translator that could not write its file."""
    errs = "; ".join(e.logMessage() for e in translator.errors())
    return RuntimeError(f"could not write {path}" + (f": {errs}" if errs else ""))


def write_gbxml(model, path) -> tuple:
    """Write a gbXML file; returns ``(translator with its log, None)``."""
    import openstudio

    ft = openstudio.gbxml.GbXMLForwardTranslator()
    if not ft.modelToGbXML(model, openstudio.path(str(path))):
        raise _write_error(path, ft)
    return ft, None


def _tell_energyplus(report: BuildReport) -> None:
    """Warn that a format has no place for the EnergyPlus objects of the user."""
    if n := len(report.energyplus):
        report.warnings.append(f"{n} added EnergyPlus object(s) are left out: only an EnergyPlus .idf can have them")
    for kept in report.kept_idf:
        if n := len(kept_idf.Loss.loads(unpacked(kept.idf)).objects):
            report.warnings.append(f"{kept.name}: {n} EnergyPlus objects are left out: only an .idf can have them")


def write_idf(model, path, report: BuildReport | None = None) -> tuple:
    """Write an EnergyPlus .idf; returns ``(translator with its log, EnergyPlus workspace)``.

    `report` is that of the build: its EnergyPlus objects are added, and it gets the warnings about them.
    """
    import openstudio

    ft = openstudio.energyplus.ForwardTranslator()
    workspace = ft.translateModel(model)
    file = workspace
    if report is not None and (report.energyplus or report.kept_idf):
        file, warn = workspace.toIdfFile(), report.warnings.append
        for kept in report.kept_idf:
            loss = kept_idf.Loss.loads(unpacked(kept.idf))
            renamed = {old: new for names in kept.names.values() for old, new in names.items()}
            kept_idf.put_back(openstudio, file, kept.name, loss, renamed, warn, kept_idf.setpoints(model))
        extra_objects.add_to_idf(openstudio, file, report.energyplus, warn)
    if not file.save(openstudio.path(str(path)), True):
        raise _write_error(path, ft)
    return ft, workspace


def write_sdd(model, path) -> tuple:
    """Write a California SDD (.xml); returns ``(translator with its log, None)``."""
    import openstudio

    # OpenStudio 3.11's SDD translator crashes (access violation) on an empty OS:ClimateZones, which the builder adds
    for cz in list(model.getObjectsByType(openstudio.IddObjectType("OS:ClimateZones"))):
        cz.remove()
    ft = openstudio.sdd.SddForwardTranslator()
    if not ft.modelToSDD(model, openstudio.path(str(path))):
        raise _write_error(path, ft)
    return ft, None


# the SDD translator says this of nearly every object that is no geometry; the log cuts a text off at a "[" in the name
LEFT_OUT = re.compile(
    r"Object of type '(OS:[\w:]+)'(?: and named '(?:[^']*$|(.*)'))?"
    r"(?:$| was not translated\.$| does not currently map into SDD format\.$)",
    re.DOTALL,
)


def translator_messages(translator) -> list[str]:
    """Errors and warnings of a translator that wrote its file.

    The SDD translator logs every object it has no place for, hundreds with a template: these are counted by type.
    """
    messages, left_out = [], Counter()
    for m in (*translator.errors(), *translator.warnings()):
        text = m.logMessage()
        if match := LEFT_OUT.match(text):
            left_out[match[1]] += 1
        else:
            messages.append(text)
    if left_out:
        counts = ", ".join(f"{n} {kind}" for kind, n in left_out.most_common())
        messages.append(f"{left_out.total()} object(s) are not in the file: {counts}")
    return messages


def _scene_to(write, scene: GltfScene, path, opts: BuildOptions | None) -> BuildReport:
    """Build the model like `scene_to_osm`, then write it with one of the `write_*` functions."""
    model, report = _final_model(scene, opts)
    measures, warn = opts.measures if opts is not None else None, report.warnings.append
    if write is write_idf:
        if measures is None:
            translator = write(model, path, report)[0]
        else:
            with tempfile.TemporaryDirectory(prefix="zonal_measure_", ignore_cleanup_errors=True) as folder:
                idf = Path(folder) / "in.idf"  # no file without the measures is left if one fails
                translator = write(model, idf, report)[0]
                measures.change_idf(idf, model, warn)
                shutil.copyfile(idf, path)
            measures.tell_left_out((REPORTING,), warn)
    else:
        _tell_energyplus(report)
        if measures is not None:
            measures.tell_left_out((ENERGYPLUS, REPORTING), warn)
        translator = write(model, path)[0]
    report.warnings.extend(translator_messages(translator))
    return report


def scene_to_gbxml(scene: GltfScene, gbxml_path, opts: BuildOptions | None = None) -> BuildReport:
    """Build the model like `scene_to_osm`, then write it with OpenStudio's gbXML forward translator."""
    return _scene_to(write_gbxml, scene, gbxml_path, opts)


def scene_to_idf(scene: GltfScene, idf_path, opts: BuildOptions | None = None) -> BuildReport:
    """Build the model like `scene_to_osm`, then write an EnergyPlus .idf with OpenStudio's forward translator."""
    return _scene_to(write_idf, scene, idf_path, opts)


def scene_to_idf_untranslated(scene: GltfScene, idf_path, opts: BuildOptions | None = None) -> BuildReport:
    """The model's OS: objects as an IDF text file, without the EnergyPlus translation (Export Untranslated Idf)."""
    model, report = _final_model(scene, opts)
    _tell_energyplus(report)
    if opts is not None and opts.measures is not None:
        opts.measures.tell_left_out((ENERGYPLUS, REPORTING), report.warnings.append)
    import openstudio

    if not model.toIdfFile().save(openstudio.path(str(idf_path)), True):
        raise RuntimeError(f"could not write {idf_path}")
    return report


def scene_to_sdd(scene: GltfScene, sdd_path, opts: BuildOptions | None = None) -> BuildReport:
    """Build the model like `scene_to_osm`, then write a California SDD (.xml) with OpenStudio's SDD translator."""
    return _scene_to(write_sdd, scene, sdd_path, opts)


def gltf_to_osm(gltf_path, osm_path, opts: BuildOptions | None = None) -> BuildReport:
    """Standalone glTF -> .osm conversion."""
    opts = opts or BuildOptions()
    scene = read_gltf(gltf_path, y_up=opts.y_up, scale=opts.scale, overrides=opts.overrides)
    return scene_to_osm(scene, osm_path, opts)


def gltf_to_gbxml(gltf_path, gbxml_path, opts: BuildOptions | None = None) -> BuildReport:
    """Standalone glTF -> gbXML conversion."""
    opts = opts or BuildOptions()
    scene = read_gltf(gltf_path, y_up=opts.y_up, scale=opts.scale, overrides=opts.overrides)
    return scene_to_gbxml(scene, gbxml_path, opts)
