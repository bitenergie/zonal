"""Build (and optionally install) the Blender extension zip.

uv run python scripts/build.py            # -> dist/zonal-<ver>-<platform>.zip
uv run python scripts/build.py --install  # also install into Blender's user_default repo
"""

import argparse
import os
import platform
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BLENDER = os.environ.get("BLENDER") or r"C:\Program Files\Blender Foundation\Blender 5.3\blender.exe"


def main() -> int:
    """Fetch the wheels, build the extension zips and optionally install the one for this platform."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--blender", default=BLENDER)
    ap.add_argument("--install", action="store_true")
    a = ap.parse_args()
    subprocess.run([sys.executable, str(ROOT / "scripts" / "fetch_wheels.py")], check=True)
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    # Factory startup has no enabled extensions, so on the real profile Blender could delete their packages.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as scratch:
        subprocess.run(
            [
                a.blender,
                "--factory-startup",
                "--command",
                "extension",
                "build",
                "--split-platforms",
                "--source-dir",
                str(ROOT / "src" / "zonal"),
                "--output-dir",
                str(dist),
            ],
            check=True,
            env={**os.environ, "BLENDER_USER_RESOURCES": scratch},
        )
    if a.install:
        plat = {"win32": "windows_x64", "linux": "linux_x64", "darwin": "macos_arm64"}[sys.platform]
        if sys.platform == "darwin" and platform.machine() == "x86_64":
            plat = "macos_x64"
        zips = sorted(dist.glob(f"zonal-*-{plat}.zip"), key=lambda p: p.stat().st_mtime)
        # No --factory-startup: install-file saves the preferences, so factory ones would replace the user's.
        cmd = [a.blender, "--command", "extension", "install-file", "-r", "user_default", "--enable", str(zips[-1])]
        subprocess.run(cmd, check=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
