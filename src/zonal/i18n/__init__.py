"""UI translations: one `<lang>.py` per language holding `TRANSLATIONS = {English msgid: translation}`.

Blender translates `bl_label`, `bl_description`, property names / descriptions, enum items and `layout.label(text=)`
by looking the English string up here, so the source code keeps plain English literals (no wrapper calls). Strings
built at run time (f-strings, `self.report(...)`) are not looked up: wrap those in `pgettext(...)`.

Add a language: create `<lang>.py`, add its Blender locale code to `LOCALES`, list it in `scripts/i18n_extract.py`
(`LANGS`). `uv run python scripts/i18n_extract.py` lists the strings still missing.
"""

import importlib

from ..core.inspector.inspector_schema import TYPES

# Blender locale code -> module name in this package
LOCALES = {"de_DE": "de"}

# Blender matches operator names (bl_label of operators) in the "Operator" context, everything else in "*".
CONTEXTS = ("*", "Operator")


def with_units(table: dict[str, str]) -> dict[str, str]:
    """The Inspector labels that carry a unit ("Tube Spacing (m)"), made from the translation of the plain label."""
    fields = (fd for t in TYPES.values() for fd in t.fields if fd.unit)
    return {fd.title: f"{table[fd.label]} ({fd.unit})" for fd in fields if table.get(fd.label)}


def build() -> dict[str, dict[tuple[str, str], str]]:
    """The dict `bpy.app.translations.register` expects: {locale: {(context, msgid): translation}}."""
    tables = {}
    for locale, module in LOCALES.items():
        table = importlib.import_module(f"{__name__}.{module}").TRANSLATIONS
        table = with_units(table) | table
        tables[locale] = {(ctx, msgid): text for msgid, text in table.items() if text for ctx in CONTEXTS}
    return tables


def pgettext(msgid: str) -> str:
    """Translate a run-time string (report messages, labels built in code) into the user's language."""
    import bpy

    return bpy.app.translations.pgettext(msgid)


def register() -> None:
    import bpy

    unregister()
    bpy.app.translations.register(__name__, build())


def unregister() -> None:
    import bpy

    try:
        bpy.app.translations.unregister(__name__)
    except (RuntimeError, ValueError):
        pass  # not registered
