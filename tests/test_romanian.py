"""Romanian is a complete language of the desktop, like German."""

from __future__ import annotations

import re

import pytest

from ricebowl.de import (
    language_prefs, ricepop_i18n, session_text, terminal_skins, ui_catalog, ui_catalog_ro,
)

RO = {"LANG": "ro_RO.UTF-8"}
HOLE = re.compile(r"\{[A-Za-z0-9_]*\}")


def test_every_german_text_also_exists_in_romanian():
    ids = {*ui_catalog.GERMAN, *session_text.GERMAN, *ricepop_i18n._EN.values()}
    assert sorted(ids - set(ui_catalog_ro.ROMANIAN)) == []


def test_texts_keep_their_holes_spaces_and_letters():
    for english, romanian in ui_catalog_ro.ROMANIAN.items():
        assert romanian.strip(), english
        # Holes are filled from left to right, so their order matters.
        assert HOLE.findall(english) == HOLE.findall(romanian), english
        assert english.endswith(" ") == romanian.endswith(" "), english
        assert not set("şţŞŢ") & set(romanian), f"cedilla instead of comma: {romanian}"


def test_language_can_be_chosen_and_reaches_every_catalog(tmp_path, monkeypatch):
    env = {"XDG_CONFIG_HOME": str(tmp_path)}
    language_prefs.save("ro", env)
    assert language_prefs.apply(env) == {"LANGUAGE": "ro:en", "LC_MESSAGES": "ro_RO.UTF-8"}
    assert ui_catalog.language(RO) == "ro"
    assert ui_catalog.translate("Cancel", "ro") == "Anulează"
    assert session_text.tr("Removable drive", RO) != "Removable drive"
    assert "Stick" in session_text.trf("{label} can now be removed.", RO, label="Stick")
    assert session_text.decimal("12.5", RO) == "12,5"
    for name in ("LC_ALL", "LC_MESSAGES", "LANGUAGE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("LANG", "ro_RO.UTF-8")
    assert ricepop_i18n.text("dismiss") == ui_catalog_ro.ROMANIAN[ricepop_i18n._EN["dismiss"]]
    assert set(terminal_skins.BANNERS["ro"]) == set(terminal_skins.BANNERS["en"])


@pytest.mark.parametrize("code", sorted(set(ui_catalog.SUPPORTED_LANGUAGES) - {"en"}))
def test_a_language_is_either_complete_or_marked_as_partly_english(code):
    share = len(ui_catalog.catalog(code)) / len(ui_catalog.GERMAN)
    assert (share < 0.95) == (code in ui_catalog.PARTIAL_LANGUAGES)
