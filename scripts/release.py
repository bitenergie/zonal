"""Release a new version: bump, check, commit, tag and push.

    uv run python scripts/release.py                    # next version, e.g. 0.1.0-beta.4 -> 0.1.0-beta.5
    uv run python scripts/release.py 0.2.0              # a given version
    uv run python scripts/release.py --dry-run          # show what would happen, change nothing

Pushing the `vX.Y.Z` tag starts .github/workflows/release.yml, which publishes the GitHub Release. Nothing is pushed
before you confirm; if a check fails or you don't confirm, the version files are restored.
"""

import argparse
import ctypes
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# file -> the start of the line that holds the version
VERSION_LINES = {
    "pyproject.toml": "version = ",
    "src/zonal/blender_manifest.toml": "version = ",
    "src/zonal/__init__.py": "__version__ = ",
}
SEMVER = re.compile(r"\d+\.\d+\.\d+(-[0-9A-Za-z]+(\.[0-9A-Za-z]+)*)?")


def console_mode(restore: int | None = None) -> int | None:
    """The mode of the Windows console output, or set it back to `restore`; None without a console."""
    if sys.platform != "win32":
        return None
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
    if restore is not None:
        kernel32.SetConsoleMode(handle, restore)
    mode = ctypes.c_uint32()
    return mode.value if kernel32.GetConsoleMode(handle, ctypes.byref(mode)) else None


def output(*cmd: str) -> str:
    """Stdout of a command."""
    return subprocess.run(cmd, cwd=ROOT, check=True, capture_output=True, text=True).stdout.strip()


def run(*cmd: str, dry: bool = False) -> None:
    """Show a command and, unless dry, run it."""
    print("$", subprocess.list2cmdline(cmd), flush=True)
    if dry:
        return
    mode = console_mode()
    try:
        subprocess.run(cmd, cwd=ROOT, check=True)
    finally:
        # the test run can leave the console without line break handling (CR LF then print as symbols)
        console_mode(mode)


def current_version() -> str:
    """The version in pyproject.toml."""
    return re.search(r'^version = "([^"]+)"', (ROOT / "pyproject.toml").read_text("utf-8"), re.MULTILINE)[1]


def next_version(version: str) -> str:
    """Count up the last number: 0.1.0-beta.4 -> 0.1.0-beta.5, 0.1.0 -> 0.1.1."""
    head, number = re.fullmatch(r"(.*?)(\d+)", version).groups()
    return f"{head}{int(number) + 1}"


def bump(old: str, new: str) -> None:
    """Write the new version into all version files (line endings are kept)."""
    for name, prefix in VERSION_LINES.items():
        path = ROOT / name
        data = path.read_bytes()
        line = f'{prefix}"{old}"'.encode()
        if data.count(b"\n" + line) != 1:
            raise SystemExit(f"{name}: expected exactly one line {line.decode()}")
        path.write_bytes(data.replace(b"\n" + line, b"\n" + f'{prefix}"{new}"'.encode()))


def problems(tag: str) -> list[str]:
    """Reasons not to release from the current state."""
    found = []
    if output("git", "branch", "--show-current") != "main":
        found.append("not on the main branch")
    if output("git", "status", "--porcelain"):
        found.append("there are uncommitted changes")
    if output("git", "tag", "--list", tag) or output("git", "ls-remote", "--tags", "origin", tag):
        found.append(f"tag {tag} already exists")
    return found


def main() -> int:
    """Run the release."""
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("version", nargs="?", help="new version (default: count up the last number)")
    ap.add_argument("--dry-run", action="store_true", help="show the steps, change nothing")
    a = ap.parse_args()

    old = current_version()
    new = (a.version or next_version(old)).removeprefix("v")
    if not SEMVER.fullmatch(new) or new == old:
        raise SystemExit(f"not a new version: {new}")
    tag = f"v{new}"
    print(f"release {old} -> {new}{' (dry run)' if a.dry_run else ''}\n")

    found = problems(tag)
    for p in found:
        print("problem:", p)
    if found and not a.dry_run:
        return 1

    dry = a.dry_run
    run("git", "pull", "--ff-only", dry=dry)
    files = [*VERSION_LINES, "uv.lock"]
    committed = False
    try:
        print(f"set version {new} in {', '.join(VERSION_LINES)}")
        if not dry:
            bump(old, new)
        run("uv", "lock", dry=dry)
        run("uv", "run", "ruff", "check", ".", dry=dry)
        run("uv", "run", "pytest", "-q", "-m", "", dry=dry)

        if not dry:
            print("\nCommits going to origin/main (this also deploys the documentation):")
            print(output("git", "log", "--oneline", "origin/main..HEAD") or "  only the version bump")
            if input(f"\nPublish the release? Type {tag} to confirm: ").strip() != tag:
                print("aborted")
                return 1

        run("git", "add", *files, dry=dry)
        run("git", "commit", "-m", f"chore: release {new}", dry=dry)
        committed = not dry
        run("git", "tag", tag, dry=dry)
        # both or neither: a tag without its commit on main would release something nobody can see
        try:
            run("git", "push", "--atomic", "origin", "main", tag, dry=dry)
        except subprocess.CalledProcessError:
            print(f"push failed; the commit and tag {tag} are local. Retry: git push --atomic origin main {tag}")
            return 1
    finally:
        if not dry and not committed:
            run("git", "restore", "--source=HEAD", "--staged", "--worktree", "--", *files)

    print("\nfollow the build with:  gh run watch")
    return 0


if __name__ == "__main__":
    sys.exit(main())
