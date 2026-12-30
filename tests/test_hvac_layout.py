"""Positions of the nodes: chains run to the right, nothing overlaps."""

from itertools import combinations

import pytest

from hvac_factory import build, heating, vav
from zonal.core.hvac.layout import arrange
from zonal.core.hvac.spec import HvacSpec, LinkSpec

SIZES = {"pump": (280, 120), "b1": (280, 300), "mix": (160, 80)}


def size(uid):
    return SIZES.get(uid, (280, 200))


@pytest.mark.parametrize("make", [heating, vav])
def test_chains_run_to_the_right_without_overlap(make):
    spec = make()
    places = arrange(spec, size)
    assert set(places) == {n.uid for n in spec.nodes}
    for x in spec.links:
        assert places[x.source][0] + size(x.source)[0] < places[x.target][0]
    for a, b in combinations(places, 2):
        (ax, ay), (bx, by) = places[a], places[b]
        apart = ax + size(a)[0] <= bx or bx + size(b)[0] <= ax or ay - size(a)[1] >= by or by - size(b)[1] >= ay
        assert apart, (a, b)


def test_branches_in_order_and_supply_on_top():
    places = arrange(heating())
    assert places["b1"][1] > places["b2"][1] and places["sp"][1] > places["coil"][1]
    assert places["pump"][1] == places["b1"][1] == places["loop"][1]


def test_rings_and_empty():
    assert arrange(HvacSpec()) == {}
    ring = build({"a": "PumpConstantSpeed", "b": "PipeAdiabatic", "c": "PipeAdiabatic"}, "a > b > c")
    ring = HvacSpec(ring.nodes, (*ring.links, LinkSpec("c", "water", "a", "water")))
    assert set(arrange(ring)) == {"a", "b", "c"}
