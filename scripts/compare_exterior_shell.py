"""Compare the exterior shell with the outer faces of Rebuild Rooms on a folder of gbXML files.

    uv run python scripts/compare_exterior_shell.py <folder> [--out result.json] [--jobs 8]

Both start from the same rooms, rebuilt with the defaults of the command. "Outer faces" are the faces of the rooms
without the parts two rooms share. Random points tell how both agree with the room shells in the file.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import random
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

POINTS = 4000


WAY = np.asarray([0.0137, 0.0071])  # the ray leans a little, so it does not run along walls


class Inside:
    """Point in solid (even-odd): how many faces are above the point, seen along the ray."""

    def __init__(self, polygons):
        self.low = self.high = np.zeros(3)
        rings, self.first, self.planes = [], [], []
        for f in polygons:
            p = np.asarray(f, dtype=float)
            flat = p[:, :2] - p[:, 2:] * WAY
            q = np.column_stack([flat, p[:, 2]])
            q -= q[0]
            n = np.cross(q, np.roll(q, -1, axis=0)).sum(axis=0)
            if abs(n[2]) < 1e-9:
                continue
            self.first.append(sum(map(len, rings)))
            rings.append(np.column_stack([flat, np.roll(flat, -1, axis=0)]))
            self.planes.append((-n[0] / n[2], -n[1] / n[2], p[0, 2] + (n[0] * flat[0, 0] + n[1] * flat[0, 1]) / n[2]))
        if rings:
            self.edges, self.planes = np.concatenate(rings), np.asarray(self.planes)
            points = np.concatenate([np.asarray(f, dtype=float) for f in polygons])
            self.low, self.high = points.min(axis=0), points.max(axis=0)

    def __call__(self, p):
        """True or False; None if the solid is open there: looking up and down disagree."""
        if (p < self.low).any() or (p > self.high).any():
            return False
        x, y = p[:2] - p[2] * WAY
        ax, ay, bx, by = self.edges.T
        cross = (ay > y) != (by > y)
        hit = np.zeros(len(ax), dtype=int)
        hit[cross] = x < ax[cross] + (y - ay[cross]) / (by[cross] - ay[cross]) * (bx[cross] - ax[cross])
        inside = np.add.reduceat(hit, self.first) % 2 == 1
        above = self.planes @ (x, y, 1.0) > p[2]
        up, down = (int((inside & side).sum()) % 2 == 1 for side in (above, ~above))
        return up if up == down else None


def compare(path: str) -> dict:
    """The figures of one file."""
    from zonal.core.osm.osm_reader import read_gbxml
    from zonal.core.rooms.empty_areas import Filling
    from zonal.core.rooms.exterior_shell import envelope, extract, measure
    from zonal.core.rooms.rebuild_core import rebuild

    out = {"file": Path(path).name}
    start = time.perf_counter()
    # OpenStudio writes its messages to the C level stdout
    saved, null = os.dup(1), os.open(os.devnull, os.O_WRONLY)
    os.dup2(null, 1)
    try:
        data = read_gbxml(path)
    finally:
        os.dup2(saved, 1)
        os.close(saved)
        os.close(null)
    out["t_read"] = time.perf_counter() - start
    shells = {n: s["faces"] for n, s in data["shells"].items()}
    surfaces = [o for o in data["objects"] if o["kind"] == "surface" and o.get("space")]
    walls = [[tuple(p) for p in o["polygon"]] for o in surfaces]
    named = {o["space"] for o in surfaces}
    out["without_surfaces"] = sorted(set(shells) - named)
    shells = {n: s for n, s in shells.items() if n in named}  # the command sees only spaces with surfaces
    windows = [
        [tuple(p) for p in o["polygon"]] for o in data["objects"] if "Window" in o["props"].get("surfaceType", "")
    ]
    start = time.perf_counter()
    filling = Filling(windows=windows)
    rooms, skipped = rebuild(
        shells,
        areas={n: data["shells"][n]["area"] for n in shells},
        volumes={n: data["shells"][n]["volume"] for n in shells},
        walls=walls,
        filling=filling,
    )
    out["t_rebuild"] = time.perf_counter() - start
    start = time.perf_counter()
    shell = extract(rooms, {n: shells[n] for n in skipped})
    out["t_shell"] = time.perf_counter() - start
    start = time.perf_counter()
    outer = envelope(rooms)
    out["t_envelope"] = time.perf_counter() - start
    out.update(rooms=len(shells), rebuilt=len(rooms) - len(filling.sources), filled=len(filling.sources))
    out.update(skipped=skipped, notes=shell.notes)
    results = {"rebuild": outer, "shell": shell.polygons()}
    for key, polygons in results.items():
        out[key] = measure(polygons)

    # the rooms of the file, against the rebuilt rooms and the shell
    start = time.perf_counter()
    original = [Inside(f) for f in shells.values()]
    rebuilt = [Inside([f for _, f in r.faces]) for r in rooms]
    whole = Inside(results["shell"])
    corners = np.asarray([p for f in shells.values() for g in f for p in g])
    low, high = corners.min(axis=0) - 0.5, corners.max(axis=0) + 0.5
    rnd = random.Random(1)
    count = {"file": 0, "rebuild_missing": 0, "rebuild_extra": 0, "shell_missing": 0, "shell_extra": 0, "unclear": 0}
    for _ in range(POINTS):
        p = np.asarray([rnd.uniform(a, b) for a, b in zip(low, high)])
        found = [s(p) for s in original]
        real = any(found)
        if not real and None in found:
            count["unclear"] += 1
            continue
        count["file"] += real
        for key, hit in (("rebuild", any(s(p) for s in rebuilt)), ("shell", whole(p))):
            count[f"{key}_missing"] += real and not hit
            count[f"{key}_extra"] += bool(hit) and not real
    out["points"], out["box"] = count, float(np.prod(high - low))
    out["t_check"] = time.perf_counter() - start
    out["polygons"] = results
    return out


def row(r: dict) -> str:
    """One line of the table: Rebuild Rooms / exterior shell."""
    a, b, c = r["rebuild"], r["shell"], r["points"]

    def pair(k, f):
        return f"{format(a[k], f)}/{format(b[k], f)}"

    def share(k):
        return "/".join(f"{100 * c[f'{w}_{k}'] / max(c['file'], 1):.1f}" for w in ("rebuild", "shell"))

    return (
        f"{r['file'][:43]:<44}{r['rebuilt']}/{r['rooms']:<5}{pair('open', '.1f'):>14}{pair('crowded', '.1f'):>14}"
        f"{pair('volume', '.0f'):>16}{pair('area', '.0f'):>14}{pair('faces', 'd'):>12}{share('missing'):>12}"
        f"{share('extra'):>12}{r['t_rebuild']:>10.1f}{r['t_shell']:>8.1f}{100 * c['unclear'] / POINTS:>10.1f}"
    )


def main():
    """Run all files in parallel and print the table."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--jobs", type=int, default=max(1, min(10, (os.cpu_count() or 2) // 2)))
    parser.add_argument("--only", default="", help="files with this text in the name")
    args = parser.parse_args()
    files = sorted((f for f in args.folder.glob("*.xml") if args.only in f.name), key=lambda f: -f.stat().st_size)
    results, failed = [], []
    with ProcessPoolExecutor(args.jobs) as pool:
        jobs = {pool.submit(compare, str(f)): f for f in files}
        for job in as_completed(jobs):
            try:
                results.append(job.result())
            except Exception as e:
                failed.append((jobs[job].name, repr(e)))
    head = f"{'file':<44}{'rooms':>8}{'open m':>14}{'crowded m':>14}{'volume m3':>16}{'area m2':>14}"
    print(head + f"{'faces':>12}{'missing %':>12}{'extra %':>12}{'rebuild s':>10}{'shell s':>8}{'unclear %':>10}")
    for r in sorted(results, key=lambda r: r["file"]):
        print(row(r))
    for name, why in failed:
        print(f"FAILED {name}: {why}")
    for r in sorted(results, key=lambda r: -sum(v for k, v in r.items() if k.startswith("t_")))[:4]:
        print("slowest:", r["file"], {k: round(v, 1) for k, v in r.items() if k.startswith("t_")})
    if args.out:
        with contextlib.suppress(OSError):
            args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(results), encoding="utf-8")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
