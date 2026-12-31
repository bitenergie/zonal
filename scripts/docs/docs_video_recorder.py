"""Record docs videos by driving a real Blender window with simulated mouse and keyboard events.

    blender --enable-event-simulate -p 0 0 1600 900 --python scripts/docs/docs_video_recorder.py -- <work dir>

Needs a scratch BLENDER_USER_RESOURCES with Zonal and the Screencast Keys extension installed and enabled.
The session stays open and runs every <work dir>/cmd/*.py in name order (result in *.log). Such a file
either runs at once or defines `task()`, a generator using the helpers below. Screenshots do not contain the
pointer, so each frame's pointer position goes to frames/<clip>/frames.json and
scripts/docs/encode_start_videos.py draws it.
"""

import json
import math
import shutil
import sys
import traceback
from pathlib import Path

import bpy
from bpy_extras.view3d_utils import location_3d_to_region_2d
from mathutils import Vector

WORK = Path(sys.argv[sys.argv.index("--") + 1])
CMD = WORK / "cmd"
CMD.mkdir(parents=True, exist_ok=True)
FPS = 15

S = {"x": 800, "y": 450, "clip": None, "frames": [], "button": None, "mods": {}}


def win():
    """The one Blender window."""
    return bpy.context.window_manager.windows[0]


def area(kind="VIEW_3D"):
    """The first area of that type."""
    return next(a for a in win().screen.areas if a.type == kind)


def region(kind="WINDOW", area_type="VIEW_3D"):
    """A region of an area."""
    return next(r for r in area(area_type).regions if r.type == kind)


def over(kind="WINDOW", area_type="VIEW_3D"):
    """Context override for a region."""
    return bpy.context.temp_override(
        window=win(), screen=win().screen, area=area(area_type), region=region(kind, area_type)
    )


def project(co):
    """Screenshot coordinates of a 3D point in the viewport."""
    r = region()
    p = location_3d_to_region_2d(r, area().spaces.active.region_3d, Vector(co))
    return round(r.x + p.x), round(win().height - r.y - p.y)


def event(type, value="PRESS", **kw):
    """Simulate one event at the pointer."""
    for k, v in S["mods"].items():
        kw.setdefault(k, v)
    win().event_simulate(type=type, value=value, x=S["x"], y=win().height - S["y"], **kw)


def capture(path):
    """Screenshot of the window."""
    with bpy.context.temp_override(window=win(), screen=win().screen):
        bpy.ops.screen.screenshot(filepath=str(path))


def settled():
    """Hook before each capture: a script can wait here until the window may be filmed."""
    yield from ()


def frame():
    """One video frame (or just a short wait while not recording)."""
    yield 0.03
    yield from settled()
    if S["clip"]:
        name = f"{len(S['frames']):05d}.png"
        capture(WORK / "frames" / S["clip"] / name)
        S["frames"].append({"f": name, "x": S["x"], "y": S["y"], "b": S["button"]})


def start(clip):
    """Begin recording a clip."""
    d = WORK / "frames" / clip
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    S["clip"], S["frames"] = clip, []


def stop():
    """Finish the clip."""
    d = WORK / "frames" / S["clip"]
    (d / "frames.json").write_text(json.dumps({"fps": FPS, "frames": S["frames"]}))
    print("recorded", S["clip"], len(S["frames"]), "frames")
    S["clip"] = None


def wait(seconds=1.0):
    """Hold the picture."""
    for _ in range(max(1, round(seconds * FPS))):
        yield from frame()


def move(x, y, seconds=None):
    """Glide the pointer to screenshot coordinates (origin top left)."""
    x0, y0 = S["x"], S["y"]
    if seconds is None:
        seconds = 0.25 + min(0.6, math.hypot(x - x0, y - y0) / 1600)
    n = max(2, round(seconds * FPS))
    for i in range(1, n + 1):
        t = i / n
        t = t * t * (3 - 2 * t)
        S["x"], S["y"] = round(x0 + (x - x0) * t), round(y0 + (y - y0) * t)
        event("MOUSEMOVE", "NOTHING")
        yield from frame()


def click(x=None, y=None, button="LEFTMOUSE", after=0.5, **mods):
    """Move there and click."""
    if x is not None:
        yield from move(x, y)
    yield from wait(0.2)
    S["button"] = button
    event(button, "PRESS", **mods)
    yield from frame()
    yield from frame()
    event(button, "RELEASE", **mods)
    S["button"] = None
    yield from wait(after)


def double_click(x, y, after=0.6):
    """Two clicks without a frame in between, which Blender takes as a double click."""
    yield from move(x, y)
    yield from wait(0.2)
    S["button"] = "LEFTMOUSE"
    for _ in range(2):
        event("LEFTMOUSE")
        event("LEFTMOUSE", "RELEASE")
    yield from frame()
    yield from frame()
    S["button"] = None
    yield from wait(after)


def drag(x, y, button="MIDDLEMOUSE", seconds=1.2, after=0.5, **mods):
    """Drag from the pointer to (x, y) with a button held."""
    S["mods"] = mods
    mod_keys = {"shift": "LEFT_SHIFT", "ctrl": "LEFT_CTRL", "alt": "LEFT_ALT"}
    for m in mods:
        event(mod_keys[m])
    S["button"] = button
    event(button, "PRESS")
    yield from frame()
    yield from move(x, y, seconds)
    event(button, "RELEASE")
    S["button"] = None
    S["mods"] = {}
    for m in mods:
        event(mod_keys[m], "RELEASE")
    yield from wait(after)


def key(type, after=0.6, unicode=None, **mods):
    """Press a key, with modifiers given as shift=True, ctrl=True, alt=True."""
    mod_keys = {"shift": "LEFT_SHIFT", "ctrl": "LEFT_CTRL", "alt": "LEFT_ALT"}
    S["mods"] = {}
    for m in mods:
        S["mods"][m] = True
        event(mod_keys[m])
    yield from frame()
    kw = {"unicode": unicode} if unicode and not mods.get("ctrl") else {}
    event(type, "PRESS", **kw)
    yield from frame()
    event(type, "RELEASE")
    for m in mods:
        S["mods"].pop(m)
        event(mod_keys[m], "RELEASE")
    yield from wait(after)


CHARS = {" ": "SPACE", ".": "PERIOD", "-": "MINUS", "\t": "TAB", "\n": "RET"}
CHARS |= {":": "SEMI_COLON", "\\": "BACK_SLASH", "_": "MINUS", ",": "COMMA"}
DIGITS = ["ZERO", "ONE", "TWO", "THREE", "FOUR", "FIVE", "SIX", "SEVEN", "EIGHT", "NINE"]


def type_text(text, per_char=0.1):
    """Type into the focused text field."""
    for c in text:
        t = CHARS.get(c) or (DIGITS[int(c)] if c.isdigit() else c.upper())
        if c in "\t\n":
            event(t)
            event(t, "RELEASE")
        else:
            event(t, "PRESS", unicode=c, shift=c.isupper())
            event(t, "RELEASE")
        yield from wait(per_char)


def setup():
    """Preferences for the recording and Screencast Keys on."""
    p = bpy.context.preferences
    p.view.show_splash = False
    p.view.ui_scale = 1.2
    p.view.show_developer_ui = False
    p.filepaths.use_auto_save_temporary_files = False
    sk = p.addons["bl_ext.user_default.screencast_keys"].preferences
    sk.font_size = 22
    sk.display_time = 7.0  # wall clock; capturing is slower than video time
    yield 0.5
    with over():
        bpy.ops.wm.sk_screencast_keys("INVOKE_DEFAULT")
    yield 0.5
    for name in dir(bpy.types):  # readers do not have the add-on: hide its sidebar tab
        if name.startswith("SK_PT_"):
            bpy.utils.unregister_class(getattr(bpy.types, name))


def commands():
    """Run command files as they appear."""
    yield from setup()
    (WORK / "ready").write_text("ok")
    env = globals()
    while True:
        todo = sorted(f for f in CMD.glob("*.py") if not f.with_suffix(".log").exists())
        if not todo:
            yield 0.3
            continue
        f = todo[0]
        out = WORK / "output.txt"
        real = sys.stdout
        with out.open("w", encoding="utf-8") as fh:
            sys.stdout = fh
            try:
                env.pop("task", None)
                exec(compile(f.read_text(encoding="utf-8"), f.name, "exec"), env)
                if "task" in env:
                    yield from env["task"]()
            except Exception:
                print(traceback.format_exc())
                S["clip"], S["button"], S["mods"] = None, None, {}
            finally:
                sys.stdout = real
        out.replace(f.with_suffix(".log"))


def timer(gen=commands()):
    """Drive the command loop."""
    try:
        return next(gen)
    except Exception:
        (WORK / "crash.log").write_text(traceback.format_exc())
        return None


bpy.app.timers.register(timer, first_interval=1.0, persistent=True)
