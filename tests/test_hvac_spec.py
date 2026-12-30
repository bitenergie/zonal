"""HVAC specification: JSON text and the sockets of the node types."""

import json

import pytest

from hvac_factory import heating
from zonal.core.hvac import catalog as C
from zonal.core.hvac import sockets as S
from zonal.core.hvac.spec import AUTOSIZE, CurveSpec, HvacSpec, LinkSpec, NodeSpec, RangeSpec, SpecError, dumps, loads


def test_round_trip():
    node = NodeSpec(
        "u1",
        "PlantLoop",
        "Heizung Süd",
        fields={"SizingPlant.designLoopExitTemperature": 70.0, "minimumLoopFlowRate": 0, "x": False, "y": AUTOSIZE},
        location=(10.0, -20.5),
    )
    spec = HvacSpec((node, NodeSpec("u2", S.THERMAL_ZONES, zones=("A", "B"))), (LinkSpec("u2", "zones", "u1", "x", 3),))
    assert loads(dumps(spec)) == spec
    assert loads(dumps(heating())) == heating()
    assert loads(dumps(HvacSpec())) == HvacSpec()
    scheme = NodeSpec("s", "X", ranges=(RangeSpec(5000.0, ("a", "b")), RangeSpec(None, ())))
    assert loads(dumps(HvacSpec((scheme,)))) == HvacSpec((scheme,))
    curves = (CurveSpec("Kennlinie", "CurveLinear", {"coefficient2x": 0.5}), CurveSpec("New", "CurveCubic"))
    assert loads(dumps(HvacSpec(curves=curves))) == HvacSpec(curves=curves)


def test_text_is_short():
    text = dumps(HvacSpec((NodeSpec("u1", "PlantLoop"),)))
    assert "curves" not in json.loads(text)
    assert json.loads(text)["nodes"] == [{"uid": "u1", "type": "PlantLoop"}]


@pytest.mark.parametrize(
    "text",
    [
        "",
        "[]",
        "{}",
        '{"version": 1}',
        '{"version": "1", "nodes": [], "links": []}',
        '{"version": 1, "nodes": [{"uid": "a"}], "links": []}',
        '{"version": 1, "nodes": [{"uid": "a", "type": "b", "color": 1}], "links": []}',
        '{"version": 1, "nodes": [], "links": [["a"]]}',
        '{"version": 1, "nodes": [{"uid": "a", "type": "b", "ranges": [5]}], "links": []}',
        '{"version": 1, "nodes": [{"uid": "a", "type": "b"}, {"uid": "a", "type": "c"}], "links": []}',
        '{"version": 1, "nodes": [], "links": [], "curves": [{"type": "CurveCubic"}]}',
        '{"version": 1, "nodes": [], "links": [], "curves": [{"name": "a", "type": "b"}, {"name": "a", "type": "c"}]}',
    ],
)
def test_damaged_text(text):
    with pytest.raises(SpecError):
        loads(text)


def test_newer_version_is_named():
    with pytest.raises(SpecError, match="newer version"):
        loads('{"version": 99}')


def _keys(name):
    s = S.sockets(name)
    return [x.key for x in s.inputs], [x.key for x in s.outputs]


def test_sockets():
    assert _keys("BoilerHotWater") == (["water"], ["water"])
    assert _keys("CoilHeatingWater") == (["air", "water"], ["air", "water", "part"])
    assert _keys("FanOnOff") == ([], ["part"])
    assert _keys("CoilCoolingDXTwoSpeed") == (["air"], ["air", "part"])  # fits into a unitary system
    assert _keys("HumidifierSteamElectric") == (["air"], ["air"])  # OpenStudio would take it on a plant, too
    assert _keys("ChillerElectricEIR") == (["supply_water", "demand_water"],) * 2
    assert _keys("HeatExchangerAirToAirSensibleAndLatent") == (
        ["outdoor_air", "relief_air"],
        ["outdoor_air", "relief_air", "part"],
    )
    assert _keys("AirLoopHVACSupplyPlenum") == (["zones"], ["air"])
    assert _keys("AirLoopHVACReturnPlenum") == (["zones", "air"], ["air"])
    assert _keys("AirTerminalDualDuctVAV") == (["zones"], ["air"])
    assert _keys("SetpointManagerScheduled") == (["air", "water"],) * 2
    assert _keys("SetpointManagerSingleZoneReheat") == (["air"], ["air"])
    assert _keys("AirTerminalSingleDuctVAVReheat") == (["zones", "reheatCoil", "supply_plenum"], ["air"])
    assert _keys("AirLoopHVACUnitaryHeatCoolVAVChangeoverBypass") == (
        ["air", "supplyAirFan", "coolingCoil", "heatingCoil"],
        ["air"],
    )
    assert _keys("ZoneHVACFourPipeFanCoil") == (["zones", "supplyAirFan", "coolingCoil", "heatingCoil"], [])
    assert _keys("AirConditionerVariableRefrigerantFlow") == (["water"], ["water", "refrigerant"])
    assert _keys(S.INDOOR_UNIT)[0][:3] == ["zones", "refrigerant", "coolingCoil"] and not _keys(S.INDOOR_UNIT)[1]
    assert _keys("CoilCoolingDXVariableRefrigerantFlow") == ([], ["part"])
    assert _keys(S.MIXER) == (["water"], ["water"])
    assert S.sockets("PlantLoop").input("supply").multi and not S.sockets("AirLoopHVAC").input("supply").multi
    assert S.sockets("SizingPlant") is None and S.sockets("Nothing") is None


def test_every_node_type_has_sockets():
    for t in C.types().values():
        if t.group:
            s = S.sockets(t.name)
            assert s.inputs or s.outputs, t.name
            for side in (s.inputs, s.outputs):
                assert len({x.key for x in side}) == len(side), t.name
        assert all(S.sockets(t.name).input(key) for key, _type in t.partners), t.name
