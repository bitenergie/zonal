"""UI translation tables: well-formed, no stale entries, placeholders preserved."""

import importlib.util
import re
import sys
from pathlib import Path

import pytest

from zonal import i18n
from zonal.core.inspector.inspector_schema import TYPES

ROOT = Path(__file__).resolve().parents[1]


def _extractor():
    spec = importlib.util.spec_from_file_location("i18n_extract", ROOT / "scripts" / "i18n_extract.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["i18n_extract"] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def msgids():
    return _extractor().extract()


@pytest.mark.parametrize("locale", sorted(i18n.LOCALES))
def test_no_stale_entries(locale, msgids):
    table = i18n.build()[locale]
    units = {fd.title for t in TYPES.values() for fd in t.fields if fd.unit}  # derived, see `i18n.with_units`
    stale = {m for (_, m) in table} - msgids - units
    assert not stale, f"msgids no longer in the source: {sorted(stale)[:5]}"


@pytest.mark.parametrize("locale", sorted(i18n.LOCALES))
def test_all_strings_translated(locale, msgids):
    table = i18n.build()[locale]
    missing = msgids - {m for (_, m) in table}
    assert not missing, f"{len(missing)} untranslated, run scripts/i18n_extract.py: {sorted(missing)[:5]}"


@pytest.mark.parametrize("locale", sorted(i18n.LOCALES))
def test_placeholders_kept(locale):
    pat = re.compile(r"%\w|\{\w*\}")
    for (_, msgid), text in i18n.build()[locale].items():
        assert sorted(pat.findall(msgid)) == sorted(pat.findall(text)), msgid


@pytest.mark.parametrize("locale", sorted(i18n.LOCALES))
def test_inspector_labels_translated_as_shown(locale):
    table = i18n.build()[locale]
    missing = {fd.title for t in TYPES.values() for fd in t.fields if ("*", fd.title) not in table}
    assert not missing
    if locale == "de_DE":
        assert table["*", "Tube Spacing (m)"] == "Rohrabstand (m)"
