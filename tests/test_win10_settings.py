"""Windows 10 layout of the settings window: page map, search, colours and real widgets."""
import re
from unittest import mock

import pytest

from ricebowl import cli
from ricebowl.de import settings, ten_hotkeys, ten_settings, ui_catalog

PAGES = [key for key, _title, _description in ten_settings.WIN10_SECTIONS]


def test_every_page_belongs_to_one_category_and_has_an_icon():
    listed = [page for item in ten_settings.WIN10_CATEGORIES for page in item.pages]
    assert sorted(listed) == sorted(PAGES) == sorted(set(listed))
    assert set(ten_settings.PAGE_ICONS) == set(PAGES)


@pytest.mark.parametrize("shell_page", [
    "appearance", "audio", "bluetooth", "help", "network", "power", "printers", "region",
    "taskbar", "timezone", "wifi", "input", "keybinds", "notifications", "updates"])
def test_page_ids_used_by_the_shell_open_a_windows_10_page(shell_page):
    assert ten_settings.resolve_page(shell_page) in PAGES


def test_search_finds_pages_in_english_german_and_by_keyword():
    assert ten_settings.search_pages("dark mode")[0] == "colors"
    assert "colors" in ten_settings.search_pages("Akzentfarbe", lang="de")
    assert "network" in ten_settings.search_pages("wlan")
    assert ten_settings.search_pages("personalization lock") == ["lockscreen"]
    assert ten_settings.search_pages("zzz") == [] == ten_settings.search_pages("  ")


@pytest.mark.parametrize("dark", [True, False])
@pytest.mark.parametrize("accent", [value for _name, value in ten_settings.WIN10_ACCENTS])
def test_css_is_fully_resolved_and_link_colour_is_readable(dark, accent):
    css = ten_settings.win10_css({"dark_mode": dark, "accent": accent})
    assert not re.search(r"\b[A-Z]{3,}\b", css)
    page = "#000000" if dark else "#ffffff"
    assert ten_settings.contrast(ten_settings.readable_on(accent, page), page) >= 4.5


def test_malformed_accent_falls_back_to_the_default():
    assert "#0078d7" in ten_settings.win10_css({"accent": "red; }"})


@pytest.mark.parametrize("manager", [None, "taskotto"])
def test_shortcut_list_names_every_keybind_in_german(manager):
    # Ctrl+Shift+Esc is listed only when a task manager is installed, so pin
    # that to keep the count independent of the machine running the test.
    with mock.patch("ricebowl.de.luna_hotkeys.task_manager", return_value=manager):
        rows = ten_hotkeys.shortcut_list()
    assert len(rows) == len(ten_hotkeys.WIN10_KEYBINDS) + (1 if manager else 0)
    assert (("Open Task Manager", "Ctrl + Shift + Esc") in rows) == bool(manager)
    assert ("W-r", "Execute", "riceplate-native --desktop-command run", False) \
        in ten_hotkeys.WIN10_KEYBINDS
    assert ("Open Settings", "Win + I") in rows
    for label, _keys in rows:
        assert ui_catalog.translate(label, "de") != label


def test_apply_win10_keybinds_replaces_silent_print_bind():
    import xml.etree.ElementTree as ET

    keyboard = ET.fromstring(
        '<keyboard>'
        '<keybind key="Print"><action name="Execute" command="ricebowl de shot --clipboard" /></keybind>'
        '<keybind key="W-l"><action name="Execute" command="ricebowl de lock" /></keybind>'
        '</keyboard>'
    )
    ten_hotkeys.apply_win10_keybinds(keyboard)
    prints = [kb for kb in keyboard.findall("keybind") if kb.get("key") == "Print"]
    assert len(prints) == 1
    cmd = prints[0].find("action").findtext("command")
    assert cmd == "ricebowl de screenshot --shot-ui"


def test_cli_opens_the_windows_10_view():
    with mock.patch.object(settings, "launch") as launch:
        assert cli.main(["de", "settings", "--win10", "--page", "audio"]) == 0
        launch.assert_called_once_with(page="audio", win10=True)
        assert cli.main(["de", "settings", "--win10"]) == 0
        launch.assert_called_with(page="home", win10=True)


@pytest.fixture
def gtk(tmp_path, monkeypatch):
    gi = pytest.importorskip("gi")
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, GLib, Gtk
    if not Gtk.init_check([])[0]:
        pytest.skip("GTK display unavailable")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("LC_ALL", "en_US.UTF-8")
    monkeypatch.setattr(settings.RiceSpiceWindow, "_background", lambda *_a: None)
    monkeypatch.setattr(Gtk, "main_quit", lambda: None)
    return Gtk, Gdk, GLib


def _visible_pages(window):
    return [key for key, button in window.nav_buttons.items() if button.get_visible()]


def test_window_navigates_home_category_search_and_saves_toggles(gtk):
    window = settings.RiceSpiceWindow(*gtk, page="home", win10=True)
    try:
        assert not window._win10_nav_scroll.get_visible()
        window.show_page("colors")
        assert window._win10_nav_scroll.get_visible()
        assert _visible_pages(window) == [
            "wallpaper", "colors", "desktopicons", "widgets", "lockscreen", "appearance", "taskbar"]
        # The names must show too, not only the empty buttons (opened from another category).
        assert all(child.get_visible() for key in _visible_pages(window)
                   for child in window.nav_buttons[key].get_child().get_children())
        window._win10_choose_accent("#10893e")
        assert ten_settings.load_win10_prefs()["accent"] == "#10893e"
        window._win10_nav_search.set_text("printer")
        assert window.page == "home"
        assert window._win10_nav_search.get_text() == ""
        assert window.open_page("power") and window.page == "battery"
        assert not window.open_page("no-such-page")
    finally:
        window.window.destroy()


def test_meridian_sidebar_search_still_filters(gtk):
    """Regression: the Windows 10 branch had swallowed the Meridian search signal."""
    window = settings.RiceSpiceWindow(*gtk, page="home", meridian=True)
    try:
        with mock.patch.object(window, "_meridian_home") as home:
            window.search_entry.set_text("wlan")
        assert "wifi" in home.call_args.kwargs["matches"]
        assert window.window.get_style_context().has_class("ricespice-meridian")
    finally:
        window.window.destroy()


@pytest.mark.parametrize("layout", ["win10", "meridian"])
def test_default_apps_keep_the_apply_button_beside_its_choice(gtk, layout):
    Gtk = gtk[0]
    model = {"roles": [{"role": "browser", "label": "Web browser", "current": "a.desktop",
              "current_name": "A", "candidates": [{"id": "a.desktop", "name": "A" * 90}]}]}
    window = settings.RiceSpiceWindow(*gtk, page="home", **{layout: True})
    try:
        with mock.patch.object(window, "_background", lambda work, done: done(work())), \
                mock.patch.object(settings.default_apps, "snapshot", return_value=model):
            window.show_page("defaults")
        boxes = [window.content]
        rows = []
        while boxes:
            children = boxes.pop().get_children()
            rows.append([type(child) for child in children])
            boxes += [child for child in children if isinstance(child, Gtk.Box)]
        assert [Gtk.ComboBoxText, Gtk.Button] in rows
        assert window.content.get_preferred_width()[0] < 720
    finally:
        window.window.destroy()


def test_meridian_profile_header_shows_real_picture_and_opens_profile(gtk, tmp_path, monkeypatch):
    """The sidebar header uses the user's ~/.face and is a button to the users page."""
    from ricebowl.de import profile_picture
    env = {"HOME": str(tmp_path), "RICEBOWL_TEST_NO_DBUS": "1"}
    profile_picture.set_preset(env, "avatar-01")
    monkeypatch.setenv("HOME", str(tmp_path))
    window = settings.RiceSpiceWindow(*gtk, page="home", meridian=True)
    try:
        Gtk = gtk[0]
        assert isinstance(window._meridian_avatar, Gtk.Image)
        button = window._meridian_profile_button
        assert isinstance(button, Gtk.Button) and button.get_can_focus()
        with mock.patch.object(window, "show_page") as show:
            button.clicked()
        show.assert_called_once_with("users")
    finally:
        window.window.destroy()


def test_meridian_profile_header_falls_back_to_initial_without_picture(gtk, tmp_path, monkeypatch):
    from ricebowl.de import lock_scene
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(lock_scene, "ACCOUNTS_ICONS", tmp_path / "none")
    window = settings.RiceSpiceWindow(*gtk, page="home", meridian=True)
    try:
        assert isinstance(window._meridian_avatar, gtk[0].Label)
    finally:
        window.window.destroy()
