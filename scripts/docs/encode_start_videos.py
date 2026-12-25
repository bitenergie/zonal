"""Turn the frames of docs_video_recorder.py into MP4 videos (draws the mouse pointer).

python scripts/docs/encode_start_videos.py <work dir> [--out DIR] [clip ...]     # needs Pillow + ffmpeg on PATH

The default DIR is docs/img/start/video (Get started); the workflow pages use docs/img/workflows.
"""

import json
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parents[2] / "docs" / "img" / "start" / "video"
ARROW = [(0, 0), (0, 25), (6, 19), (10, 29), (15, 27), (11, 17), (19, 17)]
COLOURS = {"LEFTMOUSE": (255, 190, 0), "RIGHTMOUSE": (80, 170, 255), "MIDDLEMOUSE": (120, 230, 120)}


def pointer(img, x, y, button):
    """Draw the pointer, with a coloured halo while a button is held."""
    d = ImageDraw.Draw(img, "RGBA")
    if button:
        d.ellipse((x - 20, y - 20, x + 20, y + 20), fill=COLOURS[button] + (110,), outline=COLOURS[button], width=3)
    pts = [(x + px, y + py) for px, py in ARROW]
    d.polygon(pts, fill=(255, 255, 255))
    d.line(pts + pts[:1], fill=(0, 0, 0), width=2)


def encode(clip, out):
    """Encode one recorded clip."""
    man = json.loads((clip / "frames.json").read_text())
    size = Image.open(clip / man["frames"][0]["f"]).size
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{size[0]}x{size[1]}"]
    cmd += ["-r", str(man["fps"]), "-i", "-", "-c:v", "libx264", "-preset", "veryslow", "-tune", "animation"]
    cmd += ["-crf", "26", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out / f"{clip.name}.mp4")]
    ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for f in man["frames"]:
        img = Image.open(clip / f["f"]).convert("RGB")
        pointer(img, f["x"], f["y"], f["b"])
        ff.stdin.write(img.tobytes())
    ff.stdin.close()
    if ff.wait():
        raise RuntimeError(f"ffmpeg failed on {clip.name}")
    print(
        clip.name, f"{len(man['frames']) / man['fps']:.0f} s", (out / f"{clip.name}.mp4").stat().st_size // 1024, "KB"
    )


def main():
    """Encode all clips, or those named on the command line."""
    args = sys.argv[1:]
    out = OUT
    if "--out" in args:
        i = args.index("--out")
        out = Path(args[i + 1])
        del args[i : i + 2]
    frames = Path(args[0]) / "frames"
    out.mkdir(parents=True, exist_ok=True)
    for clip in sorted(frames.iterdir()):
        if (len(args) < 2 or clip.name in args[1:]) and (clip / "frames.json").exists():
            encode(clip, out)


if __name__ == "__main__":
    main()
