"""Demo files for scripts/docs/docs_workflow_videos.py: a floor plan (DXF and PNG), two OBJ models and an IFC.

    uv run python scripts/docs/docs_workflow_assets.py C:\\Users\\Public\\zonal-demo

All geometry is made up here, so the videos show no third-party models.
"""

import struct
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# the floor plan in metres: outer walls 0.3 m thick, two inner walls 0.2 m
OUTER = [(0.0, 0.0), (10.0, 0.0), (10.0, 7.0), (0.0, 7.0)]
INNER_X, INNER_Y = 6.0, 3.5  # centre lines of the inner walls


def wall_lines(t_out=0.3, t_in=0.2):
    """Both faces of every wall as line segments, the way a CAD plan draws them."""
    a, b = t_out / 2, t_in / 2
    lines = []
    for d in (-a, a):  # outer and inner face of the outer walls
        x0, y0, x1, y1 = d, d, 10.0 - d, 7.0 - d
        lines += [((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))]
    for x in (INNER_X - b, INNER_X + b):
        lines.append(((x, a), (x, 7.0 - a)))
    for y in (INNER_Y - b, INNER_Y + b):
        lines.append(((a, y), (INNER_X - b, y)))
    return lines


def write_dxf(path):
    """A minimal ASCII DXF of LINE entities."""
    out = ["0", "SECTION", "2", "ENTITIES"]
    for (x0, y0), (x1, y1) in wall_lines():
        out += ["0", "LINE", "8", "WALLS", "10", f"{x0}", "20", f"{y0}", "30", "0"]
        out += ["11", f"{x1}", "21", f"{y1}", "31", "0"]
    out += ["0", "ENDSEC", "0", "EOF"]
    path.write_text("\n".join(out) + "\n")


def write_png(path, scale=100, margin=1.0):
    """The same walls as a black-on-white plan picture, `scale` pixels per metre."""
    width, height = round((10 + 2 * margin) * scale), round((7 + 2 * margin) * scale)
    rows = [bytearray(b"\xff" * width) for _ in range(height)]

    def fill(x0, y0, x1, y1):
        for row in range(round((7 + margin - y1) * scale), round((7 + margin - y0) * scale)):
            a, b = round((x0 + margin) * scale), round((x1 + margin) * scale)
            rows[row][a:b] = b"\x20" * (b - a)

    for x0, y0, x1, y1 in ((0, 0, 10, 0), (0, 7, 10, 7)):
        fill(x0 - 0.15, y0 - 0.15, x1 + 0.15, y1 + 0.15)
    for x0, y0, x1, y1 in ((0, 0, 0, 7), (10, 0, 10, 7)):
        fill(x0 - 0.15, y0 - 0.15, x1 + 0.15, y1 + 0.15)
    fill(INNER_X - 0.1, 0, INNER_X + 0.1, 7)
    fill(0, INNER_Y - 0.1, INNER_X, INNER_Y + 0.1)

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    raw = b"".join(b"\x00" + bytes(r) for r in rows)
    head = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
    )


def write_obj(path, name, faces):
    """Faces (lists of Z-up points) as a Y-up OBJ, the convention of Blender's importer."""
    points: dict = {}
    index = [[points.setdefault(p, len(points) + 1) for p in face] for face in faces]
    out = [f"o {name}"]
    out += [f"v {x} {z} {-y}" for x, y, z in points]
    out += ["f " + " ".join(map(str, f)) for f in index]
    path.write_text("\n".join(out) + "\n")


def box_faces(x0, y0, x1, y1, z1=3.0):
    """The six faces of a box standing on z = 0, normals outwards."""
    low = [(x0, y0, 0.0), (x1, y0, 0.0), (x1, y1, 0.0), (x0, y1, 0.0)]
    high = [(x, y, z1) for x, y, _ in low]
    sides = [[low[i], low[(i + 1) % 4], high[(i + 1) % 4], high[i]] for i in range(4)]
    return [low[::-1], high, *sides]


def grid_triangles(face, n=2):
    """A quad cut into n x n cells of two triangles each, as CAD exports do."""
    a, b, c, d = face

    def at(u, v):
        return tuple(
            round((1 - v) * ((1 - u) * a[i] + u * b[i]) + v * ((1 - u) * d[i] + u * c[i]), 4) for i in range(3)
        )

    out = []
    for i in range(n):
        for j in range(n):
            p, q, r, s = (
                at(i / n, j / n),
                at((i + 1) / n, j / n),
                at((i + 1) / n, (j + 1) / n),
                at(i / n, (j + 1) / n),
            )
            out += [[p, q, r], [p, r, s]]
    return out


def write_ifc(path):
    """The two-room house of the test suite, with space boundaries and layered walls."""
    sys.path.insert(0, str(ROOT / "tests"))
    from ifc_factory import IfcFactory

    IfcFactory("IFC4").build().write(path)


def main():
    """Write all files into the folder given on the command line."""
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    write_dxf(out / "floor-plan.dxf")
    write_png(out / "floor-plan.png")
    write_obj(out / "building.obj", "Building", box_faces(0, 0, 5, 4) + box_faces(5, 0, 9, 3))
    write_obj(out / "triangulated.obj", "Office", [t for f in box_faces(0, 0, 6, 5) for t in grid_triangles(f)])
    write_ifc(out / "house.ifc")
    print("assets written to", out)


if __name__ == "__main__":
    main()
