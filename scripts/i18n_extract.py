"""List the translatable UI strings of the add-on and compare them with the translation tables.

    uv run python scripts/i18n_extract.py            # report missing / stale msgids per language
    uv run python scripts/i18n_extract.py --template # print the missing msgids as a ready-to-fill dict for `de`

Picked up: `bl_label`, `bl_description`, `name=`/`description=` keywords (properties, enum items), `text=` keywords
(layout.label / prop / operator), the first argument of `layout.label(...)` and `pgettext(...)`, and enum item tuples
`(identifier, name, description, ...)`. f-strings are skipped: they cannot be looked up.
"""

from __future__ import annotations

import argparse
import ast
import importlib
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "zonal"
sys.path.insert(0, str(SRC.parent))
SCAN = ("blender", "user_scripts")
EXTRA_FILES = ("core/inspector/inspector_schema.py",)  # field labels of the Inspector
ISSUE_FILE = "core/hvac/topology.py"  # texts of the HVAC checks: the tuples (severity, text)
READY_MADE_FILE = "core/hvac/ready_made.py"  # names and notes of the systems: `System(number, name, note)`
LANGS = ("de",)
KEYWORDS = {"name", "description", "text"}
ATTRS = {"bl_label", "bl_description"}
LABEL = re.compile(
    r"[A-Z][A-Za-z0-9()/&'-]*( [A-Za-z0-9()/&'-]+)+|[A-Z][a-z]+"
)  # 'Title Case Label' (no CamelCase ids)
KEY = r"[a-z]+[A-Z][A-Za-z]*|[A-Z][A-Z_0-9]+"  # camelCase / UPPER_CASE identifiers


def _s(node: ast.AST) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def extract_file(path: pathlib.Path) -> set[str]:
    found: set[str] = set()
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in ATTRS for t in node.targets):
            if (v := _s(node.value)) is not None:
                found.add(v)
        elif isinstance(node, ast.Call):
            for kw in node.keywords:
                if kw.arg in KEYWORDS and (v := _s(kw.value)) is not None:
                    found.add(v)
                elif kw.arg == "items" and isinstance(kw.value, (ast.List, ast.Tuple)):
                    for item in kw.value.elts:
                        if isinstance(item, ast.Tuple) and len(item.elts) >= 2:
                            for part in item.elts[1:3]:
                                if (v := _s(part)) is not None:
                                    found.add(v)
            f = node.func
            # run-time strings: pgettext("...")
            if isinstance(f, ast.Name) and f.id == "pgettext" and node.args and (v := _s(node.args[0])):
                found.add(v)
            # inspector schema fields: _f("key", "Label", TYPE, ...)
            if isinstance(f, ast.Name) and f.id == "_f" and len(node.args) >= 2 and (v := _s(node.args[1])):
                found.add(v)
            if isinstance(f, ast.Attribute) and f.attr == "label" and node.args and (v := _s(node.args[0])):
                found.add(v)
    # ("identifierKey", "Label") rows of field / mode / enum tables
    for node in ast.walk(tree):
        if isinstance(node, ast.Tuple) and len(node.elts) in (2, 3):
            key, label = _s(node.elts[0]), _s(node.elts[1])
            if key and label and re.fullmatch(KEY, key) and label != label.upper() and not re.fullmatch(KEY, label):
                found.add(label)
    return {s for s in found if s.strip() and any(c.isalpha() for c in s)}


def extract() -> set[str]:
    found: set[str] = set()
    for sub in SCAN:
        for path in (SRC / sub).rglob("*.py"):
            found |= extract_file(path)
    for node in ast.walk(ast.parse((SRC / ISSUE_FILE).read_text(encoding="utf-8"))):
        pair = node.elts if isinstance(node, ast.Tuple) and len(node.elts) == 2 else (None, None)
        if getattr(pair[0], "id", "") in ("ERROR", "WARNING") and (v := _s(pair[1])) is not None:
            found.add(v)
    for node in ast.walk(ast.parse((SRC / READY_MADE_FILE).read_text(encoding="utf-8"))):
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "System":
            found |= {v for a in node.args if (v := _s(a)) is not None}
    for name in EXTRA_FILES:
        path = SRC / name
        found |= extract_file(path)
        # the schema also builds labels in helpers (`_ref(...)`, dict values): take every label-like constant
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and LABEL.fullmatch(node.value):
                found.add(node.value)
    found |= importlib.import_module("zonal.core.hvac.results").texts()
    # labels built in a loop ("Layer 2")
    schema = importlib.import_module("zonal.core.inspector.inspector_schema")
    return found | {fd.label for t in schema.TYPES.values() for fd in t.fields}


def load(lang: str) -> dict[str, str]:
    return importlib.import_module(f"zonal.i18n.{lang}").TRANSLATIONS


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--template", action="store_true", help="print missing msgids as dict entries")
    args = ap.parse_args()
    ids = extract()
    print(f"{len(ids)} translatable strings")
    for lang in LANGS:
        table = load(lang)
        missing = sorted(ids - table.keys())
        stale = sorted(table.keys() - ids)
        print(f"[{lang}] translated {len(ids) - len(missing)}/{len(ids)}, stale {len(stale)}")
        if args.template:
            for m in missing:
                print(f'    {m!r}: "",')
        else:
            for m in stale:
                print(f"  stale: {m!r}")


if __name__ == "__main__":
    main()
