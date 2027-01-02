"""Tests for core/osm/format_check.py: what each file format makes of a model."""

import math
from pathlib import Path

import pytest

pytest.importorskip("openstudio")

from gltf_factory import box_quads
from zonal.core.osm import format_check
from zonal.core.osm.format_check import KINDS, check_format
from zonal.core.osm.gltf_reader import Face, GltfScene
from zonal.core.osm.model_writer import scene_to_idf, scene_to_sdd
from zonal.core.osm.osm_builder import BuildOptions
from zonal.core.rooms.model_check import Finding

TEMPLATE = str(Path(__file__).resolve().parent.parent / "src" / "zonal" / "templates" / "MinimalTemplate.osm")
FORMATS = ("osm", "idf", "gbxml", "sdd")
TYPES = {"floor": "Floor", "roof": "RoofCeiling"}
# a building is checked, not a whole simulation: these are missing in every model without weather data
EXPECTED = {"idf": ["NO_DESIGN_DAYS", "NO_WEATHER"]}


def face(name, polygon, kind, space="A", **extras):
    points = [tuple(map(float, p)) for p in polygon]
    return Face(name, points, {"surfaceType": kind, "spaceName": space, **extras}, name, 0, 1)


def room(space, x0, x1, z0=0, z1=3, **extras):
    extras = {"thermalZoneName": f"{space} zone", "buildingStoryName": "Level 1", **extras}
    quads = box_quads(x0, 0, z0, x1, 4, z1)
    return [face(f"{space} {k}", q, TYPES.get(k, "Wall"), space, **extras) for k, q in quads.items()]


def match(faces, first, second):
    by_name = {f.name: f for f in faces}
    for a, b in ((first, second), (second, first)):
        by_name[a].extras.update(outsideBoundaryCondition="Surface", outsideBoundaryConditionObjectName=b)


def building():
    """Two rooms side by side below a third one, which meets their walls in the middle of its floor edges."""
    faces = [*room("A", 0, 5), *room("B", 5, 9), *room("C", 0, 9, 3, 6)]
    faces = [f for f in faces if f.name != "C floor"]
    for name, x0, x1 in (("C below A", 0, 5), ("C below B", 5, 9)):
        quad = box_quads(x0, 0, 3, x1, 4, 6)["floor"]
        faces.append(face(name, quad, "Floor", "C", thermalZoneName="C zone", buildingStoryName="Level 1"))
    match(faces, "A east", "B west")
    match(faces, "A roof", "C below A")
    match(faces, "B roof", "C below B")
    faces.append(face("Window", [(1, 0, 1), (2, 0, 1), (2, 0, 2), (1, 0, 2)], "FixedWindow"))
    faces.append(face("Tree", [(0, -3, 0), (3, -3, 0), (3, -3, 3), (0, -3, 3)], "SiteShading", ""))
    return faces


def run(faces, fmt, found=(), template=TEMPLATE, **opts):
    return check_format(
        GltfScene(faces, {}, "test"), BuildOptions(y_up=False, template_osm=template, **opts), fmt, found
    )


def kinds(findings):
    return sorted(f.kind for f in findings)


def only(findings, kind):
    (one,) = [f for f in findings if f.kind == kind]
    return one


@pytest.mark.parametrize("fmt", FORMATS)
def test_clean_model(fmt):
    found = run(building(), fmt)
    assert kinds(found) == EXPECTED.get(fmt, []), [(f.kind, f.message) for f in found]


@pytest.mark.parametrize("fmt", FORMATS)
def test_every_format_names_open_rooms_flipped_walls_and_repairs(fmt):
    faces = [*room("A", 0, 5), *room("B", 10, 15), *room("C", 20, 25)]
    faces = [f for f in faces if f.name != "A roof"]
    by_name = {f.name: f for f in faces}
    for name in ("B south", "B east", "B north"):  # the majority: OpenStudio alone names the other three
        by_name[name].polygon.reverse()
    by_name["C floor"].polygon.reverse()
    faces.append(face("Lost", [(50, 0, 1), (51, 0, 1), (51, 0, 2), (50, 0, 2)], "FixedWindow", "C"))
    found = run(faces, fmt)
    assert only(found, "NOT_CLOSED").space == "A"
    flipped = only(found, "FLIPPED")
    assert (flipped.space, sorted(flipped.objects)) == ("B", ["B east", "B north", "B south"])
    repairs = {f.objects[0]: f for f in found if f.kind == "EXPORT_REPAIR"}
    assert repairs["C floor"].severity == "WARNING" and "upside-down" in repairs["C floor"].message
    assert repairs["Lost"].severity == "ERROR" and repairs["Lost"].space == "C"


@pytest.mark.parametrize("fmt", FORMATS)
def test_small_doubled_and_detailed_surfaces(fmt):
    outline = [(10 + 3 * math.cos(k * math.pi / 15), 3 * math.sin(k * math.pi / 15)) for k in range(30)]
    extras = {"thermalZoneName": "R zone", "buildingStoryName": "Level 1"}
    faces = [
        face("R floor", [(x, y, 0) for x, y in reversed(outline)], "Floor", "R", **extras),
        face("R roof", [(x, y, 3) for x, y in outline], "RoofCeiling", "R", **extras),
        *(
            face(f"R wall {k}", [(*p, 0), (*q, 0), (*q, 3), (*p, 3)], "Wall", "R", **extras)
            for k, (p, q) in enumerate(zip(outline, outline[1:] + outline[:1]))
        ),
        *room("A", 0, 5),
        face("Hatch", [(1, 0, 1), (1.2, 0, 1), (1.2, 0, 1.2), (1, 0, 1.2)], "Door"),
    ]
    twin = next(f for f in room("A", 0, 5) if f.name == "A west")
    twin.name = twin.node_name = "Twin"
    found = run([*faces, twin], fmt)
    assert (
        only(found, "MANY_CORNERS").objects == ["R floor", "R roof"] and only(found, "MANY_CORNERS").severity == "INFO"
    )
    assert only(found, "TINY").objects == ["Hatch"]
    assert sorted(only(found, "DUPLICATE").objects) == ["A west", "Twin"]
    known = [Finding("DOUBLED", "A", 12.0, ["A west", "Twin"])]
    assert "DUPLICATE" not in kinds(run([*faces, twin], fmt, known))


def test_rooms_without_zone_or_story():
    faces = [f for f in building() if f.extras.pop("thermalZoneName", 1) and f.extras.pop("buildingStoryName", 1)]
    assert {f.space for f in run(faces, "osm") if f.kind == "NO_ZONE"} == {"A", "B", "C"}
    assert "NO_ZONE" not in kinds(run(faces, "osm", new_zone_for_space=True))
    idf = run(faces, "idf")
    assert {f.severity for f in idf if f.kind == "NO_ZONE"} == {"ERROR"} and "TRANSLATOR" not in kinds(idf)
    assert kinds(run(faces, "gbxml")) == []
    assert kinds(run(faces, "sdd")) == ["NO_STOREY"] * 3 + ["NO_ZONE"] * 3  # not the message, not each surface


def test_constructions():
    """No construction: every format but SDD; a placeholder without layers: EnergyPlus only."""
    for fmt, severity in (("osm", "WARNING"), ("gbxml", "WARNING"), ("idf", "ERROR")):
        found = [f for f in run(building(), fmt, template="") if f.kind not in EXPECTED.get(fmt, [])]
        assert kinds(found) == ["NO_CONSTRUCTION"] * 3, [(f.kind, f.message) for f in found]
        assert {f.severity for f in found} == {severity} and "Window" in found[0].objects + found[1].objects + found[
            2
        ].objects
    placeholder = room("A", 0, 5, constructionName="Brick")
    assert kinds(run(placeholder, "osm", template="")) == [] == kinds(run(placeholder, "gbxml", template=""))
    found = only(run(placeholder, "idf", template=""), "NO_LAYERS")
    assert found.message == "Brick" and len(found.objects) == 6


def test_matched_pair_with_different_corners():
    faces = [*room("A", 0, 5), *room("B", 5, 9)]
    match(faces, "A east", "B west")
    next(f for f in faces if f.name == "B west").polygon[:] = [(5, 4, 0), (5, 0, 0), (5, 0, 3), (5, 2, 3.5), (5, 4, 3)]
    found = only(run(faces, "idf"), "CORNERS")
    assert (found.objects, found.space, found.other) == (["A east", "B west"], "A", "B")
    assert "CORNERS" not in kinds(run(faces, "osm"))
    known = [Finding("PARTNER", "A", 12.0, ["A east", "B west"])]
    assert "CORNERS" not in kinds(run(faces, "idf", known))


def test_sdd_leaves_out_partitions():
    part = face("Screen", [(1, 1, 0), (2, 1, 0), (2, 1, 2), (1, 1, 2)], "InteriorPartitionSurface")
    (found,) = run([*building(), part], "sdd")
    assert (found.kind, found.space, found.objects, found.severity) == ("NOT_IN_FORMAT", "A", ["Screen"], "INFO")


def test_a_known_problem_gets_the_message():
    faces = building()
    next(f for f in faces if f.name == "Window").polygon[:] = [(1, 0, 1), (2, 0, 1), (2, 0, 9), (1, 0, 9)]
    known = [Finding("OPENING_WALL", "A", 8.0, ["Window"])]
    assert kinds(run(faces, "osm", known)) == []
    assert "skipped" in known[0].message


def test_same_messages_are_one_finding():
    faces = room("A", 0, 5)
    for k in range(3):
        faces.append(face(f"W{k}", [(k, 0, 1), (k + 0.5, 0, 1), (k + 0.5, 0, 9), (k, 0, 9)], "FixedWindow"))
    found = only(run(faces, "osm"), "EXPORT_REPAIR")
    assert found.objects == ["W0", "W1", "W2"] and found.message.endswith("(+2)")


def test_validity_and_translator_errors(monkeypatch):
    message = type("Message", (), {"logMessage": lambda self: "Surface 'A south' is bad"})()
    translator = type("T", (), {"errors": lambda self: [message], "warnings": lambda self: []})()
    monkeypatch.setattr(format_check, "write_gbxml", lambda *_: (translator, None))
    found = only(run(building(), "gbxml"), "TRANSLATOR")
    assert (found.objects, found.space, found.severity) == (["A south"], "A", "ERROR")


def test_failures_are_findings(monkeypatch):
    def fail(*_):
        raise RuntimeError("could not write x")

    monkeypatch.setattr(format_check, "write_sdd", fail)
    found = run(building(), "sdd")
    assert [(f.kind, f.message) for f in found] == [("BUILD_FAILED", "could not write x")]
    monkeypatch.setattr(format_check, "build_model", fail)
    assert kinds(run(building(), "osm")) == ["BUILD_FAILED"]


def test_kinds_are_known():
    from zonal.core.rooms import model_check

    assert not set(KINDS) & set(model_check.KINDS)


def test_writers_report_translator_errors(tmp_path):
    """The file is written, but the translator logs errors: they were dropped."""
    faces = [*room("A", 0, 5), *room("B", 5, 9)]
    match(faces, "A east", "B west")
    report = scene_to_idf(GltfScene(faces, {}, "test"), tmp_path / "a.idf", BuildOptions(y_up=False))
    assert any("No construction for either surface" in w for w in report.warnings)
    opts = BuildOptions(y_up=False, template_osm=TEMPLATE)
    report = scene_to_sdd(GltfScene(building(), {}, "test"), tmp_path / "a.xml", opts)
    (line,) = report.warnings  # hundreds of objects of the template, counted
    assert "object(s) are not in the file" in line and "OS:ThermostatSetpoint:DualSetpoint" in line


def test_invalid_fields(monkeypatch):
    """Draft errors are hard to provoke: the strictest level gives real ones."""
    import openstudio

    strictness, build = openstudio.StrictnessLevel, format_check.build_model

    def with_empty_schedule(*args):
        model, report = build(*args)
        openstudio.model.ScheduleCompact(model).setName("A south")  # named like an object of the scene
        return model, report

    monkeypatch.setattr(format_check, "build_model", with_empty_schedule)
    monkeypatch.setattr(openstudio, "StrictnessLevel", lambda _: strictness("Final"))
    invalid = [f for f in run(room("A", 0, 5), "osm") if f.kind == "INVALID"]
    (found,) = [f for f in invalid if f.objects]
    assert (found.objects, found.space, found.severity) == (["A south"], "A", "ERROR")
    assert found.message == "OS:Schedule:Compact 'A south': object has too few or too many fields"


def test_hvac_problems_have_their_own_kind():
    from hvac_factory import heating
    from zonal.core.hvac import spec

    faces = building()
    text = spec.dumps(heating())
    for fmt, days in (("idf", ["ERROR"]), ("osm", [])):
        found = check_format(GltfScene(faces, {"zonalHvac": text}, "test"), BuildOptions(y_up=False), fmt)
        assert [f.severity for f in found if f.kind == "NO_DESIGN_DAYS"] == days
        messages = [f.message for f in found if f.kind == "HVAC"]
        assert any("Room 1" in m for m in messages)
        assert any("no design days" in m for m in messages) == (fmt == "osm")
        assert not any("Room 1" in f.message for f in found if f.kind == "EXPORT_REPAIR")
