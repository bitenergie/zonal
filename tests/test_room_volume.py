"""Tests for core/osm/room_volume.py and the zone volumes of the builder."""

import pytest

from test_rebuild_core import box, shell
from zonal.core.osm.gltf_reader import Face, GltfScene
from zonal.core.osm.room_volume import closed_volume

ROOM = shell(box(0, 0, 5, 4))  # floor, roof, walls; 60 m3


def test_closed_room_anywhere():
    assert closed_volume(ROOM) == pytest.approx(60)
    assert closed_volume([[(x + 4e3, y - 5e3, z + 200) for x, y, z in f] for f in ROOM]) == pytest.approx(60)


def test_corner_on_an_edge_and_concave_floor():
    walls = [[(5, a, 0), (5, b, 0), (5, b, 3), (5, a, 3)] for a, b in ((0, 1), (1, 4))]
    assert closed_volume([f for f in ROOM if f != ROOM[3]] + walls) == pytest.approx(60)
    assert closed_volume(shell([(0, 0), (6, 0), (6, 2), (2, 2), (2, 5), (0, 5)])) == pytest.approx(54)


@pytest.mark.parametrize("missing", [{0}, {3}, {0, 1}, {2, 4}])
def test_open_room_has_no_volume(missing):
    assert closed_volume([f for i, f in enumerate(ROOM) if i not in missing]) is None


def test_doubled_or_reversed_surface_has_no_volume():
    assert closed_volume([*ROOM, ROOM[0]]) is None
    assert closed_volume([f[::-1] for f in ROOM]) is None


def build(rooms, stated=None, skip=(), **extras):
    pytest.importorskip("openstudio")
    from zonal.core.osm.osm_builder import build_model

    faces = [
        Face(f"{name}{i}", [tuple(map(float, p)) for p in f], {"spaceName": name, "thermalZoneName": zone}, name)
        for name, zone, room in rooms
        for i, f in enumerate(room)
        if i not in skip
    ]
    model, report = build_model(GltfScene(faces, {"statedVolumes": stated or {}, **extras}, "t"))
    volumes = {
        z.nameString(): z.volume().get() if z.volume().is_initialized() else None for z in model.getThermalZones()
    }
    return volumes, [w for w in report.warnings if "not closed" in w]


NEXT = shell(box(5, 0, 7, 4))  # 24 m3


def test_zone_gets_the_volume_of_its_rooms():
    volumes, warnings = build([("a", "z", ROOM), ("b", "z", NEXT), ("c", "y", shell(box(9, 0, 10, 1)))])
    assert volumes == {"z": pytest.approx(84), "y": pytest.approx(3)} and not warnings


def test_open_room_takes_the_stated_volume_with_a_warning():
    volumes, warnings = build([("a", "z", ROOM)], {"a": 55.0}, skip=(0,))
    assert volumes == {"z": 55.0} and len(warnings) == 1
    assert build([("a", "z", ROOM)], skip=(0,)) == ({"z": None}, [])


def test_volume_of_the_user_wins():
    from zonal.core.inspector import inspector_schema

    store = inspector_schema.dumps_model(
        [
            {"type": "ThermalZone", "name": "z", "values": {"zoneVolume": 99.0, "zoneVolume_hard": True}},
            {"type": "Space", "name": "b", "values": {"volume": 20.0, "volume_hard": True}},
        ]
    )
    volumes, _ = build([("a", "z", ROOM), ("b", "y", NEXT)], zonalModel=store)
    assert volumes == {"z": 99.0, "y": 20.0}


def test_stated_volume_is_passed_in_cubic_metres():
    import json

    bpy = pytest.importorskip("bpy")
    from zonal.blender.data.scene import _stated_volumes

    scene = bpy.data.scenes.new("volumes")
    cols = [bpy.data.collections.new("volume") for _ in range(3)]
    names = [col.name for col in cols]
    for col, data in zip(cols, ({"volume": 1000.0}, {"volume": None}, None)):
        scene.collection.children.link(col)
        if data is not None:
            col["zonal_shell"] = json.dumps(data)
    try:
        scene.unit_settings.scale_length = 0.1
        assert _stated_volumes(scene) == {names[0]: pytest.approx(1.0)}
    finally:
        bpy.data.scenes.remove(scene)
        for col in cols:
            bpy.data.collections.remove(col)
