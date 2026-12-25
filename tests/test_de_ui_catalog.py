"""WP P1-1: one German catalog for the Control Panel (RiceSpice)."""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from ricebowl.de import settings, ui_catalog
from ricebowl.de.ui_catalog import GERMAN, NOT_UI, translate

ROOT = Path(__file__).resolve().parents[1]
# Control Panel UI paths: the window and the backends whose messages it shows.
CONTROL_PANEL_SOURCES = (
    "ricebowl/de/settings.py",
    "ricebowl/de/daily_settings.py",
    "ricebowl/de/display_presets.py",
    "ricebowl/de/display_restore.py",
    "ricebowl/de/default_apps.py",
    "ricebowl/de/luna_panel_settings.py",
    "ricebowl/de/luna_taskbar_settings.py",
    "ricebowl/de/touch_settings.py",
    "ricebowl/de/luna_control_panel.py",
    "ricebowl/de/meridian_settings.py",
    "ricebowl/de/ten_settings.py",
    "ricebowl/de/ten_settings_view.py",
    "ricebowl/de/wallpaper_gallery_view.py",
    "ricebowl/de/clock_app.py",
    "ricebowl/de/color_picker.py",
    "ricebowl/de/font_viewer.py",
    "ricebowl/de/shot_annotate.py",
    "ricebowl/de/screenshot_panel.py",
    "ricebowl/de/updates_views.py",
    "ricebowl/de/phantom_settings_view.py",
    "ricebowl/de/rice_switcher.py",
    "ricebowl/de/welcome.py",
    # The service layers whose messages and state words the pages show (6 Dec 2026).
    "ricebowl/de/settings_backend.py",
    "ricebowl/de/energy_policy.py",
    "ricebowl/hardware_status.py",
)
UI_LOOKING = re.compile(r"^[A-Z][A-Za-z'\-]*[a-z]")


def _ui_literals(path: Path):
    tree = ast.parse(path.read_text())
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                docstrings.add(id(body[0].value))
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            parts = []
            for value in node.values:
                if isinstance(value, ast.Constant):
                    docstrings.add(id(value))
                    parts.append(str(value.value))
                else:
                    parts.append("{}")
            yield node.lineno, "".join(parts)
        elif (isinstance(node, ast.Constant) and isinstance(node.value, str)
              and id(node) not in docstrings):
            yield node.lineno, node.value


def _is_ui(text: str) -> bool:
    return (bool(UI_LOOKING.match(text)) and not text.isupper()
            and not any(c in text for c in "/_=%#<>"))


@pytest.mark.parametrize("env, expected", [
    ({"LANG": "de_DE.UTF-8"}, "de"),
    ({"LANG": "en_US.UTF-8", "LC_MESSAGES": "de_AT.UTF-8"}, "de"),
    ({"LANG": "de_DE.UTF-8", "LC_ALL": "C"}, "en"),
    ({"LANGUAGE": "de:en"}, "de"),
    ({"LANG": "debug"}, "en"),
    ({}, "en"),
])
def test_language_follows_lc_all_lc_messages_language_lang(env, expected):
    assert ui_catalog.language(env) == expected


def test_no_english_literal_in_control_panel_paths_under_de():
    """String-table test: every UI literal has German (or is reviewed non-UI)."""
    missing = []
    for relative in CONTROL_PANEL_SOURCES:
        for line, text in _ui_literals(ROOT / relative):
            if not _is_ui(text) or text in NOT_UI or text in ui_catalog._SAME:
                continue
            if translate(text, "de") == text:
                missing.append(f"{relative}:{line}: {text!r}")
    assert not missing, "English Control Panel text without German:\n" + "\n".join(missing)


def test_catalog_entries_are_german_and_keep_their_holes():
    hole = re.compile(r"\{[A-Za-z0-9_]*\}")
    for english, german in GERMAN.items():
        assert german, english
        assert hole.findall(english) == hole.findall(german), english
        if english == german:
            assert english in ui_catalog._SAME or not re.search(r"[A-Za-z]", english), english


def test_every_luna_category_page_and_window_title_is_german():
    for _key, title, description in settings.LUNA_SECTIONS:
        assert translate(title, "de") != title or title in ui_catalog._SAME, title
        assert translate(description, "de") != description, description
    for _key, title, _icon, description, _pages in settings.LUNA_CONTROL_CATEGORIES:
        assert translate(title, "de") != title
        assert translate(description, "de") != description
    assert translate("Control Panel · RiceBowl Luna", "de") == "Systemsteuerung · RiceBowl Luna"


def test_xp_era_wording_decision_o3():
    for english, german in {
        "Control Panel": "Systemsteuerung",
        "Appearance and Themes": "Darstellung und Designs",
        "Printers and Faxes": "Drucker und Faxgeräte",
        "Taskbar and Start Menu": "Taskleiste und Startmenü",
        "User Accounts": "Benutzerkonten",
        "Plugged in": "Netzbetrieb",
        "On battery": "Akkubetrieb",
    }.items():
        assert translate(english, "de") == german


def test_templates_prefixes_and_user_data():
    assert translate("Connect to {}", "de") == "Verbinden mit {}"
    assert translate("Connect to Cafe-Gast", "de") == "Verbinden mit Cafe-Gast"
    assert translate("Unavailable or denied: Not authorized", "de").startswith(
        "Nicht verfügbar oder verweigert: ")
    assert translate("Battery: 80%", "de") == "Akku: 80%"
    # Holes that are msgids are translated too; user data is never rewritten.
    assert translate("Set default Output", "de") == "Standard festlegen: Ausgabe"
    assert translate("HomeNet-5G", "de") == "HomeNet-5G"
    # English (and every other locale) is byte-identical.
    assert translate("Connect to Cafe-Gast", "en") == "Connect to Cafe-Gast"


def test_search_finds_german_titles_in_a_german_session(monkeypatch):
    monkeypatch.setenv("LC_ALL", "de_DE.UTF-8")
    assert "printers" in settings.luna_search_matches("Faxgeräte")
    assert "printers" in settings.luna_search_matches("printers")


class _FakeWidget:
    def __init__(self, label, children=()):
        self._label = label
        self._children = list(children)

    def get_label(self):
        return self._label

    def set_label(self, value):
        self._label = value

    def get_use_markup(self):
        return False

    def get_tooltip_text(self):
        return None

    def get_children(self):
        return self._children


class _FakeGtk:
    class Window:
        pass

    class Label(_FakeWidget):
        pass

    class Button:
        pass

    class ComboBox:
        pass

    class Entry:
        pass

    class Frame:
        pass

    class Container(_FakeWidget):
        pass


def test_widget_tree_pass_translates_labels_only_in_german():
    label = _FakeGtk.Label("Default printer")
    data = _FakeGtk.Label("HP-LaserJet")
    box = _FakeGtk.Container(None, [label, data])
    ui_catalog.translate_widget_tree(box, _FakeGtk, "en")
    assert label.get_label() == "Default printer"
    ui_catalog.translate_widget_tree(box, _FakeGtk, "de")
    assert label.get_label() == "Standarddrucker"
    assert data.get_label() == "HP-LaserJet"
