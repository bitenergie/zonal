"""Build the documentation: English at the site root, every other language in `site/<lang>/`.

    uv run python scripts/docs/build_docs.py          # all languages
    uv run python scripts/docs/build_docs.py de       # German only (after an English build)

Translations live in `docs-<lang>/`: the pages are the same relative paths as in `docs/`; a page that is not
translated yet falls back to the English one. `docs-<lang>/nav.toml` maps the English nav titles to the translated
ones. Zensical has no i18n plugin, so each language is its own build from a copy of `docs/` with the translated
pages laid over it, using the main config with `docs_dir`, `site_dir` and `theme.language` replaced.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

from markdown.extensions.toc import slugify, unique

ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / "build" / "i18n"
LANGS = ("de",)


def zensical(*args: str) -> None:
    subprocess.run([sys.executable, "-m", "zensical", *args], cwd=ROOT, check=True)


HEADING = re.compile(r"^(#{1,6}) (.*?)(\s*\{[^}]*\})?\s*$")


def headings(text: str) -> list[tuple[int, str, str | None]]:
    """(line index, title, attr_list) of every ATX heading outside code fences."""
    found, fenced = [], False
    for i, line in enumerate(text.splitlines()):
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
        elif not fenced and (m := HEADING.match(line)):
            found.append((i, m.group(2), m.group(3)))
    return found


def keep_english_anchors(english: Path, translated: Path) -> None:
    """Give each translated heading the anchor of the English one, so links between pages (also from the
    untranslated ones) keep working. Needs the same headings in the same order."""
    en_text = english.read_text(encoding="utf-8")
    de_text = translated.read_text(encoding="utf-8")
    en, de = headings(en_text), headings(de_text)
    if len(en) != len(de):
        print(f"warning: {translated.name}: {len(de)} headings, English has {len(en)}; anchors not aligned")
        return
    lines, used = de_text.splitlines(), set()
    for (_, en_title, en_attr), (i, _, de_attr) in zip(en, de, strict=True):
        slug = unique(slugify(re.sub(r"[`*_]", "", en_title), "-"), used)
        if de_attr is None:
            lines[i] = f"{lines[i].rstrip()} {{ #{slug} }}"
        elif en_attr:
            pass  # explicit ids are kept
    translated.write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_language(lang: str) -> None:
    src = ROOT / f"docs-{lang}"
    work = BUILD / lang
    shutil.rmtree(work, ignore_errors=True)
    shutil.copytree(ROOT / "docs", work / "docs", ignore=shutil.ignore_patterns("autoapi"))
    shutil.copytree(src, work / "docs", dirs_exist_ok=True, ignore=shutil.ignore_patterns("nav.toml"))

    for page in src.rglob("*.md"):
        rel = page.relative_to(src)
        if (ROOT / "docs" / rel).exists():
            keep_english_anchors(ROOT / "docs" / rel, work / "docs" / rel)

    config = (ROOT / "zensical.toml").read_text(encoding="utf-8")
    nav_file = src / "nav.toml"
    titles = tomllib.loads(nav_file.read_text(encoding="utf-8")) if nav_file.exists() else {}
    # nav entries look like  { "Title" = "page.md" }  /  { "Title" = [
    config = re.sub(
        r'\{ "([^"]+)" = ',
        lambda m: f'{{ "{titles.get(m.group(1), m.group(1))}" = ',
        config,
    )
    rel = work.relative_to(ROOT).as_posix()
    # Zensical resolves every path against the config's folder and wants docs_dir / site_dir inside it;
    # the result moves to site/<lang> afterwards
    config = config.replace('docs_dir = "docs"', f'docs_dir = "{rel}/docs"')
    config = config.replace('site_dir = "site"', f'site_dir = "{rel}/site"')
    config = config.replace("[project.theme]\n", f'[project.theme]\nlanguage = "{lang}"\n', 1)
    cfg = ROOT / f"zensical.{lang}.toml"  # temporary, git-ignored
    cfg.write_text(config, encoding="utf-8")
    try:
        zensical("build", "--clean", "-f", str(cfg))
    finally:
        cfg.unlink(missing_ok=True)
    out = ROOT / "site" / lang
    shutil.rmtree(out, ignore_errors=True)
    shutil.move(work / "site", out)


def main() -> None:
    langs = sys.argv[1:] or list(LANGS)
    if not sys.argv[1:]:
        zensical("build", "--clean")
    for lang in langs:
        build_language(lang)


if __name__ == "__main__":
    main()
