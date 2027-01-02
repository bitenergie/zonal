"""measures_core: finding measures, argument conversion, backups, and real runs in the OpenStudio CLI (if installed)."""

import json
import os
import re
import shutil
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

openstudio = pytest.importorskip("openstudio")

from zonal.core import measures_core as mc

MEASURES = Path(__file__).parent / "data" / "measures"


def find_cli():
    """The CLI of ZONAL_OPENSTUDIO_APP or of the newest installed OpenStudio Application."""
    apps = [os.environ.get("ZONAL_OPENSTUDIO_APP", "")]
    found = Path("C:/").glob("openstudioapplication-*/bin/OpenStudioApp.exe")
    apps += sorted(map(str, found), key=lambda p: [int(n) for n in re.findall(r"\d+", p)[:3]], reverse=True)
    return next((c for a in apps if (c := mc.cli_path(a))), None)


CLI = find_cli()
needs_cli = pytest.mark.skipif(CLI is None, reason="no OpenStudio Application installed")


@pytest.fixture
def measure():
    return mc.find_measures([MEASURES])[0]


@pytest.fixture
def model():
    m = openstudio.model.Model()
    pts = openstudio.Point3dVector([openstudio.Point3d(*p) for p in ((0, 0, 0), (0, 4, 0), (4, 4, 0), (4, 0, 0))])
    openstudio.model.Space.fromFloorPrint(pts, 3, m)
    openstudio.model.Construction(m).setName("Brick | Wall")
    return m


def test_cli_path(tmp_path):
    name = "openstudio.exe" if os.name == "nt" else "openstudio"
    app = tmp_path / "bin" / "OpenStudioApp.exe"
    app.parent.mkdir()
    assert mc.cli_path("") is None
    assert mc.cli_path(app) is None
    (app.parent / name).touch()
    assert mc.cli_path(app) == app.parent / name


def test_find_measures_first_folder_and_newest_version_win(tmp_path):
    def copy(folder, year):
        shutil.copytree(MEASURES / "zonal_test_measure", tmp_path / folder)
        xml = tmp_path / folder / "measure.xml"
        text = xml.read_text(encoding="utf-8")
        old = text[text.index("<version_modified>") : text.index("</version_modified>")]
        xml.write_text(text.replace(old, f"<version_modified>{year}-01-01T00:00:00Z"), encoding="utf-8")

    copy("bcl/new", 2030)
    copy("bcl/old", 2020)
    copy("own/x", 2010)
    assert [m.folder.name for m in mc.find_measures([tmp_path / "bcl"])] == ["new"]
    assert [m.folder.name for m in mc.find_measures([tmp_path / "own", tmp_path / "bcl"])] == ["x"]
    assert mc.find_measures([tmp_path / "missing"]) == []


def test_kind_of_a_measure(tmp_path):
    shutil.copytree(MEASURES / "zonal_test_measure", tmp_path / "r")
    xml = tmp_path / "r" / "measure.xml"
    xml.write_text(xml.read_text(encoding="utf-8").replace("ModelMeasure<", "ReportingMeasure<"), encoding="utf-8")
    assert [m.kind for m in mc.find_measures([tmp_path])] == [mc.REPORTING]


def test_measure_from_xml(measure):
    assert (measure.title, measure.category) == ("Zonal Test Measure", "Envelope")
    args = {a.name: a for a in measure.args}
    assert args["factor"].label == "Factor (m)" and args["factor"].default is None and args["factor"].required
    kinds = {d.key: (d.type, d.default) for d in mc.arg_defs(measure.args)}
    assert kinds == {
        "construction": ("choice", ""),
        "factor": ("string", ""),
        "count": ("int", 3.0),
        "flag": ("bool", True),
    }


def test_arg_defs_choices():
    a = mc.MeasureArg("a", "A", "Choice", "x", choices=(("x", "X"), ("y", "Y")))
    b = mc.MeasureArg("b", "B", "Boolean")
    c = mc.MeasureArg("c", "C", "Path", "p")
    da, db, dc = mc.arg_defs([a, b, c])
    assert (da.default, da.choices) == ("x", a.choices)
    assert (db.type, db.default, len(db.choices)) == ("choice", "", 3)
    assert (dc.type, dc.default) == ("path", "p")


def test_run_values(model):
    A = mc.MeasureArg
    args = [A("d", "D", "Double"), A("i", "I", "Integer"), A("b", "B", "Boolean"), A("s", "S", "String")]
    values = {"d": 0.10000000149011612, "i": "4", "b": "false", "s": ""}
    assert mc.run_values(args, values, model) == {"d": 0.1, "i": 4, "b": False}
    with pytest.raises(RuntimeError, match="not a number"):
        mc.run_values(args, {"d": "1,5"}, model)
    with pytest.raises(RuntimeError, match="needs a value.*refresh"):
        mc.run_values([A("c", "C", "Choice", required=True, model_dependent=True)], {}, model)


def test_object_choice_survives_a_new_model(model):
    """A model built again has other handles: the choice goes by type and name."""
    openstudio.model.SpaceType(model).setName("Brick | Wall")  # same name, but not the other construction
    openstudio.model.Construction(model).setName("Other")
    names = mc._names_by_type(model)
    found = mc.portable_choices(names, [("{1}", "Brick | Wall"), ("{2}", "Other"), ("*all*", "All")])
    stored = found["{1}"]
    assert stored == "object:OS:Construction|Brick | Wall" and "*all*" not in found
    assert mc.portable_choices(names, [("{1}", "Unknown")]) == {}
    other = openstudio.model.Model()
    with pytest.raises(RuntimeError, match="not in the model"):
        mc.resolve_choice(other, stored)
    new = openstudio.model.Construction(other)
    new.setName("Brick | Wall")
    assert mc.resolve_choice(other, stored) == str(new.handle())
    assert mc.resolve_choice(model, "North") == "North"


def test_backups(tmp_path):
    day = datetime(2026, 1, 1, 12)
    first = mc.backup_path(tmp_path, "a", day)
    assert first.name == "a_20260101-120000.blend"
    first.touch()
    second = mc.backup_path(tmp_path, "a", day)
    second.touch()
    newest = mc.backup_path(tmp_path, "a", day.replace(day=2))
    newest.touch()
    others = [tmp_path / n for n in ("a_b_20250101-120000.blend", "a.blend", "a_20250101.blend", "a_x.txt")]
    for p in others:
        p.touch()
    assert mc.prune_backups(tmp_path, "a", 2) == [first]
    assert second.exists() and newest.exists() and all(p.exists() for p in others)


def test_keep_files(tmp_path):
    step = tmp_path / "work" / "run" / "000_m"
    (step / "empty").mkdir(parents=True)
    kept = tmp_path / "zonal_measures" / "house_m"
    assert mc.keep_files(tmp_path / "work", kept) is None and not kept.parent.exists()
    for folder in ("house_m", "house_m_2"):
        (step / "out").mkdir(parents=True)
        (step / "out" / "a.csv").write_text("1")
        assert mc.keep_files(tmp_path / "work", kept) == kept.with_name(folder)
        assert (kept.with_name(folder) / "out" / "a.csv").read_text() == "1" and not step.exists()


def test_read_result_explains_failures(tmp_path):
    r = mc.read_result(tmp_path, 1, "x\nLoadError: cannot load such file -- openstudio/extension/core\n")
    assert r.status == "Fail" and r.osm is None and "'openstudio/extension/core'" in r.messages[0][1]
    assert "'resources'" in mc.read_result(tmp_path, 1, "No module named 'resources'").messages[0][1]
    assert mc.read_result(tmp_path, 1, "a\nsome Error here\nb").messages[0][1] == "some Error here"
    log = "<Error> Version extracted from file '3.11.0' is not supported by OpenStudio Version 3.9.0. Please"
    assert "too old: it has OpenStudio 3.9.0" in mc.read_result(tmp_path, 1, log).messages[0][1]
    # a success without a model is a failure
    (tmp_path / "out.osw").write_text(json.dumps({"steps": [{"result": {"step_result": "Success"}}]}))
    assert mc.read_result(tmp_path, 0, "").status == "Fail"


def epw(folder):
    """A minimal weather file."""
    head = "LOCATION,Test,-,CHE,IWEC,066600,47.38,8.57,1.0,556.0\nDESIGN CONDITIONS,0\n"
    head += "TYPICAL/EXTREME PERIODS,0\nGROUND TEMPERATURES,0\nHOLIDAYS/DAYLIGHT SAVINGS,No,0,0,0\nCOMMENTS 1,\n"
    head += "COMMENTS 2,\nDATA PERIODS,1,1,Data,Sunday,1/ 1,12/31\n"
    rest = ",0,?9,10.0,5.0,70,95000" + ",0" * 6 + ",9999" * 4 + ",0,1,5,5,20,7777,9,999999999,0,0,0,88,0,0,0\n"
    day = datetime(2023, 1, 1)
    rows = (day + timedelta(hours=h) for h in range(8760))
    path = folder / "x.epw"
    path.write_text(head + "".join(f"{d.year},{d.month},{d.day},{d.hour + 1}{rest}" for d in rows))
    return path


def test_weather_guard(tmp_path, model):
    assert mc.WeatherGuard(model, [tmp_path]).restore(model) is False
    path = epw(tmp_path)
    w = openstudio.model.WeatherFile.setWeatherFile(model, openstudio.EpwFile(openstudio.toPath(str(path)))).get()
    w.setString(mc._url_field(w), "x.epw")
    guard = mc.WeatherGuard(model, [tmp_path / "no", tmp_path])
    assert Path(mc.weather_path(model)) == path.resolve() and not guard.missing
    assert guard.restore(model) is False and mc.weather_path(model) == "x.epw"
    # another weather file set by the measure is kept
    guard = mc.WeatherGuard(model, [tmp_path])
    w.setString(mc._url_field(w), "C:/other.epw")
    assert guard.restore(model) is True
    # not found: taken out for the run, back afterwards
    guard = mc.WeatherGuard(model, [tmp_path])
    assert "other.epw" in guard.missing and mc.weather_path(model) == ""
    assert guard.restore(model) is False and "other.epw" in mc.weather_path(model)
    # an entry without a file (site data only) is no reason for a warning
    w = mc._weather(model)
    w.setString(mc._url_field(w), "")
    guard = mc.WeatherGuard(model, [tmp_path])
    assert guard.missing == "" and mc._weather(model) is None
    assert guard.restore(model) is False and mc._weather(model) is not None


def run(measure, model, values, work):
    r = mc.MeasureRun(CLI, measure, model, mc.run_values(measure.args, values, model), work)
    return r.result()


@needs_cli
def test_cli_arguments_and_run(tmp_path, measure, model):
    (tmp_path / "args").mkdir()
    args = mc.compute_arguments(CLI, measure, model, tmp_path / "args")
    choice = {a.name: a for a in args}["construction"]
    assert ("object:OS:Construction|Brick | Wall", "Brick | Wall") in choice.choices
    work = tmp_path / "run"
    work.mkdir()
    r = run(measure, model, {"construction": choice.choices[0][0], "factor": "2.5", "count": 4, "flag": False}, work)
    assert r.status == "Success", r.log
    assert ("INFO", "construction=Brick | Wall factor=2.5 count=4 flag=false") in r.messages
    out = openstudio.osversion.VersionTranslator().loadModel(openstudio.toPath(str(r.osm))).get()
    walls = [s for s in out.getSurfaces() if s.surfaceType() == "Wall"]
    assert walls and all(s.construction().get().nameString() == "Measure Wall" for s in walls)
    assert mc.hvac_count(out) == 1
    assert {str(s.handle()) for s in out.getSurfaces()} == {str(s.handle()) for s in model.getSurfaces()}
    assert sorted(p.name for p in measure.folder.iterdir()) == ["measure.rb", "measure.xml"]


@needs_cli
@pytest.mark.parametrize(("factor", "status", "text"), [("0", "NA", "Factor is zero"), ("-1", "Fail", "negative")])
def test_cli_not_applicable_and_error(tmp_path, measure, model, factor, status, text):
    r = run(measure, model, {"factor": factor, "count": 1, "flag": True}, tmp_path)
    assert r.status == status and r.osm is None
    assert any(text in t for _level, t in r.messages), r.messages


@needs_cli
def test_cli_with_weather_file(tmp_path, measure, model):
    path = epw(tmp_path)
    w = openstudio.model.WeatherFile.setWeatherFile(model, openstudio.EpwFile(openstudio.toPath(str(path)))).get()
    w.setString(mc._url_field(w), "x.epw")
    guard = mc.WeatherGuard(model, [tmp_path])
    (tmp_path / "run").mkdir()
    r = run(measure, model, {"factor": "1", "count": 1, "flag": True}, tmp_path / "run")
    assert r.status == "Success", r.log
    out = openstudio.osversion.VersionTranslator().loadModel(openstudio.toPath(str(r.osm))).get()
    assert guard.restore(out) is False and mc.weather_path(out) == "x.epw"


def test_default_folders(tmp_path):
    assert mc.default_folders(tmp_path) == [tmp_path / "OpenStudio" / "Measures", tmp_path / "BCL"]


def test_unreadable_files_are_named(tmp_path):
    with pytest.raises(RuntimeError, match="could not write"):
        mc.save_model(SimpleNamespace(save=lambda *_args: False), tmp_path / "a.osm")
    with pytest.raises(RuntimeError, match="could not load"):
        mc.load_model(tmp_path / "missing.osm")


def test_broken_measure_is_left_out(tmp_path):
    shutil.copytree(MEASURES / "zonal_test_measure", tmp_path / "good")
    (tmp_path / "bad").mkdir()
    (tmp_path / "bad" / "measure.xml").write_text("<measure>", encoding="utf-8")
    assert [m.folder.name for m in mc.find_measures([tmp_path])] == ["good"]


@pytest.fixture
def cli_answer(monkeypatch):
    """Replaces the CLI by a small Python program."""
    import subprocess
    import sys

    start, run = subprocess.Popen, subprocess.run

    def use(code):
        monkeypatch.setattr(mc.subprocess, "Popen", lambda cmd, **k: start([sys.executable, "-c", code], **k))
        monkeypatch.setattr(mc.subprocess, "run", lambda cmd, **k: run([sys.executable, "-c", code], **k))

    return use


def test_answers_of_the_cli(cli_answer, tmp_path, measure, model):
    def ask():
        return mc.compute_arguments("cli", measure, model, tmp_path)

    cli_answer("print('a log line'); print('{not json'); print('{\"name\": \"m\"}')")
    assert ask() == []  # a measure without arguments
    cli_answer("import sys; sys.stderr.write('some Error here')")
    with pytest.raises(RuntimeError, match="some Error here"):
        ask()


def test_run_is_stopped(cli_answer, tmp_path, measure, model):
    cli_answer("import time; time.sleep(60)")
    for stop in ("cancel", "timeout"):
        work = tmp_path / stop
        work.mkdir()
        r = mc.MeasureRun("cli", measure, model, {}, work)
        assert r.running()
        if stop == "cancel":
            r.cancel()
        else:
            with pytest.raises(RuntimeError, match="no answer from the OpenStudio CLI"):
                r.result(timeout=0.2)
        assert not r.running()
