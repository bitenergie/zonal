"""Daylighting controls, illuminance maps and glare sensors: build, read back and translate."""

import numpy as np
import openstudio
import pytest

from zonal.core.inspector import inspector_schema as S
from zonal.core.osm import daylighting as dl
from zonal.core.osm import osm_reader
from zonal.core.osm.gltf_reader import Face, GltfScene
from zonal.core.osm.osm_builder import BuildOptions, build_model

FLOOR = [(0, 0, 0), (0, 4, 0), (6, 4, 0), (6, 0, 0)]
WALL = [(0, 0, 0), (6, 0, 0), (6, 0, 3), (0, 0, 3)]
ORIGIN = {"xOrigin": 2.0, "yOrigin": -1.0, "zOrigin": 0.5, "relativeNorth": 30.0}


def _item(tname, name, position, angles=(0.0, 0.0, 0.0), space="S", **extra):
    return {"type": tname, "name": name, "space": space, "matrix": dl.pose_matrix(position, angles).tolist(), **extra}


def _scene(items, zone_fields):
    faces = [
        Face("F", FLOOR, {"surfaceType": "Floor", "spaceName": "S", "thermalZoneName": "Z"}),
        Face("W", WALL, {"surfaceType": "Wall", "spaceName": "S", "thermalZoneName": "Z"}),
    ]
    store = S.dumps_model(
        [
            {"type": "Space", "name": "S", "values": dict(ORIGIN)},
            {"type": "ThermalZone", "name": "Z", "values": zone_fields},
        ]
    )
    return GltfScene(faces, {"zonalModel": store, "daylighting": items}, "t")


def _items():
    return [
        _item("DaylightingControl", "C1", (1, 2, 0.8), (0, 0, 30), fields={"illuminanceSetpoint": 300.0}),
        _item("DaylightingControl", "C2", (4, 2, 0.8), fields={"lightingControlType": "Stepped"}),
        _item("IlluminanceMap", "M", (0.5, 0.5, 0.8), size=[5.0, 3.0], fields={"numberofXGridPoints": 4}),
        _item("GlareSensor", "G", (3, 1, 1.2), (10, -20, 135), fields={"maximumGlareProbability": 0.4}),
    ]


ZONE = {
    "primaryDaylightingControl": "C1",
    "primaryDaylightingFraction": 0.6,
    "secondaryDaylightingControl": "C2",
    "secondaryDaylightingFraction": 0.4,
    "illuminanceMap": "M",
}


def _build(items=None, zone=None):
    return build_model(
        _scene(_items() if items is None else items, ZONE if zone is None else zone), BuildOptions(y_up=False)
    )


@pytest.mark.parametrize("angles", [(0, 0, 0), (10, -20, 135), (-170, 45, -90), (30, 90, 0), (30, -90, 0)])
def test_pose_roundtrip(angles):
    m = dl.pose_matrix((1, 2, 3), angles)
    position, back = dl.matrix_pose(m)
    assert position == (1, 2, 3)
    assert np.allclose(dl.pose_matrix(position, back), m, atol=1e-9)


def test_pose_matches_openstudio_transformation():
    model = openstudio.model.Model()
    obj = openstudio.model.GlareSensor(model)
    dl.set_local_pose(obj, "GlareSensor", (1, 2, 3), (10, -20, 135))
    assert np.allclose(dl.transformation_matrix(obj.transformation()), dl.pose_matrix((1, 2, 3), (10, -20, 135)))


def test_objects_keep_their_world_placement_and_fields():
    model, report = _build()
    assert not report.warnings, report.warnings
    space = model.getSpaceByName("S").get()
    assert space.xOrigin() == 2.0
    data = {d["name"]: d for d in osm_reader.read_model(model)["daylighting"]}
    for item in _items():
        got = data[item["name"]]
        assert np.allclose(got["matrix"], item["matrix"], atol=1e-6), item["name"]
        assert got["space"] == "S"
        for key, value in item["fields"].items():
            assert got["fields"][key] == value
    assert data["M"]["size"] == [5.0, 3.0]


def test_zone_links_and_fractions():
    model, _report = _build()
    tz = model.getThermalZoneByName("Z").get()
    assert tz.primaryDaylightingControl().get().nameString() == "C1"
    assert tz.secondaryDaylightingControl().get().nameString() == "C2"
    assert tz.illuminanceMap().get().nameString() == "M"
    assert tz.fractionofZoneControlledbyPrimaryDaylightingControl() == 0.6
    assert osm_reader.read_model(model)["zoneDaylighting"]["Z"] == ZONE


def test_translates_to_energyplus():
    model, _report = _build()
    idf = openstudio.energyplus.ForwardTranslator().translateModel(model)

    def objects(name):
        return idf.getObjectsByType(openstudio.IddObjectType(name))

    (controls,) = objects("Daylighting:Controls")
    # C1 looks 30 deg counter clockwise in the world = 330 deg clockwise from north; the zone's y axis is turned
    # 30 deg clockwise (relative north), so EnergyPlus gets 300 deg clockwise from the zone's y axis
    fields = [controls.getString(i).get() for i in range(controls.numFields())]
    assert "300" in fields
    assert len(objects("Output:IlluminanceMap")) == 1
    assert len(objects("Daylighting:ReferencePoint")) == 2


def test_problems_are_warnings():
    items = [
        _item("DaylightingControl", "C1", (1, 1, 1)),
        _item("DaylightingControl", "Lost", (1, 1, 1), space="Nowhere"),
        _item("IlluminanceMap", "Loose", (1, 1, 1), size=[1.0, 1.0]),
    ]
    model, report = _build(items, {"primaryDaylightingControl": "Gone", "secondaryDaylightingControl": "C1"})
    text = "\n".join(report.warnings)
    assert "Lost: its space 'Nowhere' has no surfaces" in text
    assert "'Gone' is not exported" in text
    assert "Loose: not assigned" in text
    assert len(model.getDaylightingControls()) == 1
