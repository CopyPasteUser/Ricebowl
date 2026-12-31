"""One "Input" page in every rice: tabs, deep links, search and real widgets."""
import pytest

from ricebowl import cli
from ricebowl.de import (input_tabs, luna_control_panel, meridian_settings, preferences, settings,
                         ten_settings, ui_catalog)
from tests.test_luna_control_panel_sheet import _pump, _walk

LOOKS = ("meridian", "win10", "phantom", "luna", "")
STRIP = ("meridian", "phantom")  # tabs on one page; Windows 10 has a page per device
WHOLE = (*STRIP, "win10")


def _open(monkeypatch, tmp_path, look, page, lang="en_US.UTF-8"):
    gi = pytest.importorskip("gi")
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gdk, GLib, Gtk
    if not Gtk.init_check([])[0]:
        pytest.skip("needs a display")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("LC_ALL", lang)
    monkeypatch.delenv("RICEBOWL_DE_RECIPE", raising=False)
    monkeypatch.delenv("RICEBOWL_DE_SESSION_CONFIG", raising=False)
    monkeypatch.setattr(preferences, "live_session_directory", lambda *_a, **_k: None)
    window = settings.RiceSpiceWindow(Gtk, Gdk, GLib, page=page, **({look: True} if look else {}))

    def run(work, done):  # the worker's result at once
        done(work())
    monkeypatch.setattr(window, "_background", run)
    _pump(GLib)
    return Gtk, GLib, window


def _strip(window, Gtk):
    return [w for w in _walk(window.content, Gtk) if isinstance(w, Gtk.RadioButton)
            and w.get_parent().get_style_context().has_class("ricespice-tabs")]


def _texts(window, Gtk):
    return [w.get_text() for w in _walk(window.content, Gtk) if isinstance(w, Gtk.Label)]


def _names(window, Gtk, kind):
    return {w.get_accessible().get_name() for w in _walk(window.content, Gtk) if isinstance(w, kind)}


def test_every_rice_lists_the_input_page_once_and_no_old_page():
    for sections in (meridian_settings.MERIDIAN_SECTIONS, settings.PHANTOM_SECTIONS, settings.LUNA_SECTIONS, settings.SECTIONS):
        keys = [key for key, _title, _description in sections]
        assert keys.count("input") == 1
        assert not {"keyboard", "trackpad", "mouse", "controller"} & set(keys)
        assert {k: t for k, t, _d in sections}["input"] == "Input"
    assert "input" in dict(settings.PHANTOM_GROUPS)["03 // GEAR"]
    category = ten_settings.category_for_page("mouse")
    assert category.title == "Input" and category.pages == input_tabs.WIN10_PAGES
    assert ten_settings.resolve_page("input") == "keyboard"


def test_every_preference_is_on_a_tab():
    shown = {key for keys in input_tabs.OPTIONS.values() for key in keys}
    assert shown == {"repeat_rate", "repeat_delay", "pointer_speed", "trackpoint_speed",
                     "touchpad_speed", "natural_scroll", "tap_to_click", "disable_while_typing"}
    assert set(input_tabs.LINKS.values()) <= {key for key, _title in input_tabs.TABS}


@pytest.mark.parametrize("query,tab", [
    ("controller", "controller"), ("xbox", "controller"), ("Gamepad", "controller"),
    ("gamecontroller", "controller"), ("maus", "mouse"), ("tastatur", "keyboard"),
    ("trackpad", "touchpad"), ("gesten", "touchpad"), ("tastenkombinationen", "shortcuts"),
    ("keyboard shortcuts", "shortcuts"), ("zzz", None), ("  ", None)])
def test_search_finds_the_page_and_its_tab(query, tab):
    assert input_tabs.tab_for(query) == tab
    if tab:
        assert "input" in meridian_settings.meridian_search_matches(query)
        assert tab in {input_tabs.LINKS.get(p) for p in ten_settings.search_pages(query)}
        assert "input" in settings.luna_search_matches(query)


@pytest.mark.parametrize("page,tab", sorted(input_tabs.LINKS.items()))
@pytest.mark.parametrize("look", LOOKS)
def test_deep_links_open_the_right_tab(monkeypatch, tmp_path, look, page, tab):
    Gtk, _GLib, window = _open(monkeypatch, tmp_path, look, page)
    try:
        if tab == "shortcuts" and look not in WHOLE:
            assert window.page == "keybinds"
            return
        if look == "win10":
            assert input_tabs.LINKS[window.page] == tab == window._input_tab
            assert not _strip(window, Gtk)
            assert window.open_page("controller") and window.page == "controller"
            return
        assert window.page == "input"
        if look == "luna":
            notebook = window._luna_sheet["notebook"]
            assert notebook.get_current_page() == luna_control_panel.tab_index("input", tab)
        else:
            active = [b.get_accessible().get_name() for b in _strip(window, Gtk) if b.get_active()]
            assert active == [dict(input_tabs.TABS)[tab]]
        # A running window is re-pointed the same way.
        assert window.open_page("controller") and window.page == "input"
        assert window._input_tab == "controller"
    finally:
        window.window.destroy()


@pytest.mark.parametrize("look", WHOLE)
def test_each_tab_shows_its_own_controls(monkeypatch, tmp_path, look):
    Gtk, GLib, window = _open(monkeypatch, tmp_path, look, "input")
    try:
        if look in STRIP:
            assert [b.get_accessible().get_name() for b in _strip(window, Gtk)] == [
                title for _key, title in input_tabs.TABS]
        wanted = {"keyboard": "Keyboard repeats per second", "mouse": "Mouse pointer speed",
                  "touchpad": "Touchpad tap to click",
                  "controller": "Use a game controller as mouse and keyboard",
                  "touch": "Rotate the screen automatically"}
        for index, (key, _title) in enumerate(input_tabs.TABS):
            if look == "win10":
                window.nav_buttons[input_tabs.WIN10_PAGES[index]].clicked()
            else:
                _strip(window, Gtk)[index].set_active(True)
                assert window.page == "input"
            _pump(GLib)
            assert window._input_tab == key
            names = _names(window, Gtk, (Gtk.ComboBox, Gtk.CheckButton, Gtk.Switch, Gtk.Scale))
            assert {tab for tab, name in wanted.items() if name in names} == {key} & set(wanted)
            if key == "shortcuts":
                assert any("custom shortcuts" in text.casefold() for text in _texts(window, Gtk))
    finally:
        window.window.destroy()


@pytest.mark.parametrize("look", WHOLE)
def test_saving_one_tab_keeps_the_values_of_the_others(monkeypatch, tmp_path, look):
    start = {**preferences.DEFAULTS, "pointer_speed": 0.5, "tap_to_click": False}
    saved = []
    monkeypatch.setattr(preferences, "load", lambda *_a, **_k: dict(start))
    monkeypatch.setattr(preferences, "save", lambda values, **_k: saved.append(values) or values)
    Gtk, GLib, window = _open(monkeypatch, tmp_path, look, "keyboard")
    try:
        control = next(w for w in _walk(window.content, Gtk)
                       if isinstance(w, (Gtk.ComboBox, Gtk.Scale))
                       and w.get_accessible().get_name() == "Keyboard repeats per second")
        control.set_active_id("50") if look == "phantom" else control.set_value(3)
        next(w for w in _walk(window.content, Gtk) if isinstance(w, Gtk.Button)
             and w.get_label() == "Save for next RiceBowl login").clicked()
        _pump(GLib)
        assert saved == [{**start, "repeat_rate": 50, "input_enabled": True}]
        assert window._input_tab == "keyboard", "saving stays on the tab"
    finally:
        window.window.destroy()


@pytest.mark.parametrize("look", STRIP)
def test_german_tabs_fit_into_the_window(monkeypatch, tmp_path, look):
    Gtk, GLib, window = _open(monkeypatch, tmp_path, look, "input", "de_DE.UTF-8")
    try:
        window.window.resize(960, 700)
        _pump(GLib, 300)
        buttons = _strip(window, Gtk)
        assert [b.get_accessible().get_name() for b in buttons] == [
            ui_catalog.translate(title, "de") for _key, title in input_tabs.TABS]
        x, _y = buttons[-1].translate_coordinates(window.window, 0, 0)
        assert x + buttons[-1].get_allocated_width() <= window.window.get_allocated_width()
    finally:
        window.window.destroy()


def test_a_slider_reads_from_long_to_short_and_keeps_an_unusual_value(monkeypatch, tmp_path):
    monkeypatch.setattr(preferences, "load",
                        lambda *_a, **_k: {**preferences.DEFAULTS, "repeat_delay": 500})
    Gtk, _GLib, window = _open(monkeypatch, tmp_path, "meridian", "keyboard")
    try:
        delay = next(w for w in _walk(window.content, Gtk) if isinstance(w, Gtk.Scale)
                     and w.get_accessible().get_name() == "Keyboard repeat delay (ms)")
        assert delay.input_value() == 500, "a value between the steps stays until it is moved"
        delay.set_value(4)
        assert delay.input_value() == 300
        delay.set_value(0)
        assert delay.input_value() == 1000
    finally:
        window.window.destroy()


def test_command_line_accepts_every_tab(monkeypatch):
    seen = []
    monkeypatch.setattr(settings, "launch", lambda **kw: seen.append(kw["page"]))
    for page in input_tabs.LINKS:
        assert cli.main(["de", "settings", "--meridian", "--page", page]) == 0
    assert seen == list(input_tabs.LINKS)
