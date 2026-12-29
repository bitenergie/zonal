"""Number the areas in the window picture of docs_start_shots.py and save docs/img/start/00-overview.webp.

uv run --with pillow python scripts/docs/process_start_shots.py
"""

import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / ".cache" / "start_shots"
OUT = ROOT / "docs" / "img" / "start"
OUT.mkdir(parents=True, exist_ok=True)
META = json.loads((SRC / "meta.json").read_text())
ACCENT = (255, 140, 0)


def font(size):
    """The first available bold font of that size."""
    for f in ("/usr/share/fonts/truetype/lato/Lato-Bold.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            pass
    return ImageFont.load_default()


def load(name):
    """Load a raw screenshot."""
    return Image.open(SRC / f"{name}.png").convert("RGB")


def area_of(meta, typ):
    """The recorded area of the given type."""
    return next(a for a in meta["areas"] if a["type"] == typ)


def top_left(meta, rect, img_h, origin_y=None):
    """Blender rect (x, y bottom-left, w, h) -> PIL box. Window shots: origin = window; area shots: origin = the 3D area."""
    x, y, w, h = rect
    return x, img_h - (y + h), x + w, img_h - y


def save(img, name, width=None):
    """Save as WebP, scaled down to `width` if wider."""
    if width and img.width > width:
        img = img.resize((width, round(img.height * width / img.width)), Image.LANCZOS)
    img.save(OUT / f"{name}.webp", quality=88, method=6)
    print("saved", name, img.size)


def overview():
    """Draw numbered markers for the interface areas onto the overview shot."""
    m = META["00-overview"]
    img = load("00-overview")
    H = img.height
    d = ImageDraw.Draw(img, "RGBA")
    v3 = area_of(m, "VIEW_3D")
    outl = area_of(m, "OUTLINER")
    prop = area_of(m, "PROPERTIES")
    tl = area_of(m, "DOPESHEET_EDITOR")
    items = [
        (1, v3["regions"]["TOOLS"]),
        (
            2,
            [
                v3["regions"]["WINDOW"][0] + 60,
                v3["regions"]["WINDOW"][1] + 80,
                v3["regions"]["WINDOW"][2] - 130 - v3["regions"]["UI"][2],
                v3["regions"]["WINDOW"][3] - 160,
            ],
        ),
        (3, v3["regions"]["UI"]),
        (4, [outl["x"], outl["y"], outl["w"], outl["h"]]),
        (5, [prop["x"], prop["y"], prop["w"], prop["h"]]),
        (6, [tl["x"], tl["y"], tl["w"], tl["h"]]),
        (7, v3["regions"]["HEADER"]),
    ]
    f = font(34)
    for n, rect in items:
        x0, y0, x1, y1 = top_left(m, rect, H)
        if n == 2:
            d.rectangle((x0, y0, x1, y1), outline=ACCENT + (255,), width=5)
            bx, by = x0 + 14, y0 + 14
        else:
            d.rectangle((x0, y0, x1, y1), outline=ACCENT + (255,), width=4, fill=ACCENT + (28,))
            bx, by = x0 + 6, y0 + 6
        d.ellipse((bx, by, bx + 52, by + 52), fill=ACCENT + (255,))
        tw = d.textlength(str(n), font=f)
        d.text((bx + 26 - tw / 2, by + 5), str(n), font=f, fill=(20, 20, 20, 255))
    save(img, "00-overview", 1800)


overview()
