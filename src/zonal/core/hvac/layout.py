"""Positions for the nodes of a specification: every chain in a row that ends at its loop, rows without overlaps."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable

from .spec import HvacSpec

COLUMN, ROW = 80.0, 40.0  # gaps between the nodes
SIZE = (280.0, 200.0)


def arrange(spec: HvacSpec, size: Callable[[str], tuple[float, float]] = lambda uid: SIZE) -> dict[str, tuple]:
    """Upper left corner of each node; `size` gives width and height.

    A node is in the column before the first of the nodes it leads to. Loops and equipment without an output are in
    the last column, one below the other, each with what it needs to its left.
    """
    sources, targets = defaultdict(list), defaultdict(list)
    for x in sorted(spec.links, key=lambda x: x.order):
        sources[x.target].append(x)
        targets[x.source].append(x.target)
    depths: dict[str, int] = {}

    def depth(uid: str, path: frozenset) -> int:
        """Longest way to an end; a ring is cut where it closes."""
        if uid not in depths:
            path |= {uid}
            depths[uid] = max((depth(t, path) + 1 for t in targets[uid] if t not in path), default=0)
        return depths[uid]

    uids = [n.uid for n in spec.nodes]
    for uid in uids:
        depth(uid, frozenset())
    sizes = {uid: size(uid) for uid in uids}
    widths = defaultdict(float)
    for uid in uids:
        widths[depths[uid]] = max(widths[depths[uid]], sizes[uid][0])
    left, x = {}, 0.0
    for d in range(max(widths, default=-1) + 1):
        x -= widths[d] + COLUMN
        left[d] = x
    free: dict[int, float] = {}  # column -> highest free place
    places: dict[str, tuple] = {}

    def place(uid: str, y: float):
        """Put a node as high as its column allows, then what leads to it, socket by socket."""
        if uid in places or uid not in sizes:
            return
        column = depths[uid]
        y = min(y, free.get(column, y))
        places[uid] = (left[column], y)
        free[column] = y - sizes[uid][1] - ROW
        for x in order(uid):
            place(x.source, y)

    def order(uid: str) -> list:
        """Links into a node, supply before demand, the rest as the sockets were linked."""
        last = ("second_supply", "demand")
        return sorted(sources[uid], key=lambda x: (last.index(x.input) + 1 if x.input in last else 0, x.input, x.order))

    ends = [u for u in uids if depths[u] == 0]
    linked = [u for u in ends if sources[u]]
    for uid in (*linked, *(u for u in ends if not sources[u]), *uids):
        if uid not in places:
            place(uid, min(free.values(), default=0.0))
    return places
