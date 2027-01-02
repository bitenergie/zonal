# Setup

## Development environment

```
uv sync                       # Python 3.13 venv with the openstudio wheel
uv run pytest -q              # unit tests (no Blender needed)
uv run python scripts/fetch_gbxml_samples.py  # optional: real gbXML files (340 MB) for the slow tests
uv run python scripts/review_rebuild.py       # optional: Rebuild Rooms on those files, pictures in rebuild_review/summary.md
uv run ruff check .
```

## Build and install the extension

```
uv run python scripts/build.py            # builds dist/zonal-<ver>.zip
uv run python scripts/build.py --install  # ...and installs into Blender
```

## Working on these docs

```
uv sync --group docs
uv run zensical serve    # live preview
uv run python scripts/docs/build_docs.py    # static site in ./site, German in ./site/de
```

!!! note "Screenshots are generated"
    Every picture of the [reference manual](../manual/index.md) comes from a script in `scripts/docs/`. The docstring at
    the top of each script has the exact command.

### Regenerating the screenshots and the hero animation

`scripts/docs/docs_showcase.py` makes the feature and showcase pictures of the home page.
`scripts/docs/docs_panel_shots.py` makes the pictures of the sidebar panels (`docs/img/panel-*.png`).
`scripts/docs/docs_screenshots.py` starts a real (GUI) Blender, builds the demo model and saves the viewport pictures (`docs/img/view-*.png`) and the hero animation. It uses a scratch profile of its own; for `docs_panel_shots.py` set `BLENDER_USER_RESOURCES` to an empty scratch directory.

```
uv run python scripts/docs/docs_screenshots.py                       # newest Blender 5.x in Program Files
uv run python scripts/docs/docs_screenshots.py --blender "C:\Path\blender.exe" --out documentation\img
```

A Blender 5.x is needed because the development `.venv` provides the `openstudio` bindings for CPython 3.13.
To add a panel picture, add an entry to `SHOTS` in `docs_panel_shots.py`; for a viewport picture, add a `yield from viewport_shot(...)` line to `stills()` in `docs_screenshots.py`.

`--hero-only` renders just the animated hero of the home page (`img/hero.webp`: the storeys of the demo building lift apart while the camera turns); `--no-hero` skips it. It needs `ffmpeg` on the `PATH`.
