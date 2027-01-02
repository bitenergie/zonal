"""Import, Rebuild Rooms and the exterior shell on real gbXML files (optional, slow).

Get the files with `uv run python scripts/fetch_gbxml_samples.py`; without them everything here is skipped.
Files above 8 MB take minutes and need `ZONAL_GBXML_ALL=1`.
"""

import math
import os

import pytest

pytest.importorskip("openstudio")

from gbxml_samples import samples
from zonal.core.osm.osm_reader import read_gbxml
from zonal.core.rooms.empty_areas import Filling
from zonal.core.rooms.exterior_shell import extract, measure
from zonal.core.rooms.rebuild_core import rebuild
from zonal.core.rooms.room_faces import is_closed

LARGEST = math.inf if os.environ.get("ZONAL_GBXML_ALL") else 8e6  # bytes
NO_GBXML = {"ptowerLEED.xml", "Scotstounhouse8-s6.xml"}
# m of open edges in the exterior shell, which should have none: known faults, lower the value when one is mended
OPEN = {
    "aim0013.xml": 14.3,
    "london-royal-arsenal-woolwich.xml": 14.3,
    "softhouse4.xml": 0.25,
}

SAMPLES = [s for s in samples() if s.size <= LARGEST]
pytestmark = [pytest.mark.slow, pytest.mark.skipif(not SAMPLES, reason="run scripts/fetch_gbxml_samples.py")]


def file_name(sample) -> str:
    return (sample.member or sample.path.name).rsplit("/", 1)[-1]


@pytest.mark.parametrize("sample", [s for s in SAMPLES if file_name(s) in NO_GBXML], ids=lambda s: s.name)
def test_other_xml_files_are_refused(sample, tmp_path):
    with pytest.raises(RuntimeError, match="could not load"):
        read_gbxml(str(sample.place(tmp_path)))


@pytest.mark.parametrize("sample", [s for s in SAMPLES if file_name(s) not in NO_GBXML], ids=lambda s: s.name)
def test_rooms_and_exterior_shell(sample, tmp_path):
    data = read_gbxml(str(sample.place(tmp_path)))
    surfaces = [o for o in data["objects"] if o["kind"] == "surface" and o.get("space")]
    assert surfaces or not data["shells"]
    named = {o["space"] for o in surfaces}  # as in the command: spaces without surfaces are not seen
    shells = {n: s for n, s in data["shells"].items() if n in named}
    filling = Filling(
        windows=[
            [tuple(p) for p in o["polygon"]] for o in data["objects"] if "Window" in o["props"].get("surfaceType", "")
        ]
    )
    rooms, skipped = rebuild(
        {n: s["faces"] for n, s in shells.items()},
        areas={n: s["area"] for n, s in shells.items()},
        volumes={n: s["volume"] for n, s in shells.items()},
        walls=[[tuple(p) for p in o["polygon"]] for o in surfaces],
        filling=filling,
    )
    assert {r.name for r in rooms} | set(skipped) == set(shells) | set(filling.sources)  # no room gets lost
    assert all(skipped.values())
    assert [r.name for r in rooms if not is_closed(r.faces)] == []
    shell = extract(rooms, {n: shells[n]["faces"] for n in skipped})
    assert measure(shell.polygons())["open"] <= OPEN.get(file_name(sample), 0.01)
