"""Fetch the gbXML sample files for the optional tests (tests/test_gbxml_samples.py), about 340 MB.

    uv run python scripts/fetch_gbxml_samples.py

Two public repositories, each at a fixed commit, go to tests/data/gbxml_samples (git-ignored). Neither states a
licence, so the files are never committed here. Of `spider` only the folder with the samples is downloaded.
Run it again after changing a commit below; files that are there already are not loaded again.
"""

from __future__ import annotations

import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

TARGET = Path(__file__).resolve().parents[1] / "tests" / "data" / "gbxml_samples"
SOURCES = {  # folder -> (repository, commit, what to check out)
    "green_building_xml": (
        "https://github.com/GreenBuildingXML/Sample_gbXML_Files",
        "c6a991689adcb72343490e9c93e49cb1d8244ca5",
        "/*",
    ),
    "spider": (
        "https://github.com/ladybug-tools/spider",
        "23bb9569dae07fecb076daf0fa21e6c4cc11fcc7",
        "/gbxml-sample-files/",
    ),
}


def fetch(name: str) -> str:
    """Bring one folder to its commit."""
    url, commit, pattern = SOURCES[name]
    folder = TARGET / name

    def git(*args):
        subprocess.run(["git", "-C", str(folder), *args], check=True, capture_output=True, text=True)

    if not (folder / ".git").exists():  # without this, git would work on the repository around the folder
        folder.mkdir(parents=True, exist_ok=True)
        git("init", "--quiet")
        git("remote", "add", "origin", url)
        git("config", "core.autocrlf", "false")  # the files stay as they are
        git("config", "core.longpaths", "true")
    git("sparse-checkout", "set", "--no-cone", pattern)
    git("fetch", "--quiet", "--depth=1", "--filter=blob:none", "origin", commit)
    git("checkout", "--quiet", "--detach", commit)
    files = [p for p in folder.rglob("*") if p.is_file() and ".git" not in p.parts]
    return f"{name}: {len(files)} files, {sum(p.stat().st_size for p in files) / 1e6:.0f} MB"


def main() -> None:
    """Fetch all sources side by side."""
    with ThreadPoolExecutor() as pool:
        for line in pool.map(fetch, SOURCES):
            print(line)
    print(f"in {TARGET}")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as error:
        raise SystemExit(f"git failed: {error.stderr.strip()}") from error
