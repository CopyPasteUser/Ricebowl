"""Luna Control Panel, second pass: every remaining page is an XP property sheet
(Network, Bluetooth, Notifications, Users, Updates, Printers, Default Programs,
Keyboard Shortcuts, Help, Taskbar, Accessibility), Alt+letter mnemonics on every
sheet's buttons and tabs, and German for backend state words.

Real GTK widgets on a headless labwc/Wayland display (skipped without one). Only
the system-service boundary is replaced (the same fakes as the SG2/lane S tests),
so every control still shows the state its service reported.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

from ricebowl import hardware_status
from ricebowl.de import (daily_settings, daily_tools, default_apps, luna_hotkeys,
                        notifications, settings, ui_catalog)
from ricebowl.de import luna_control_panel as cpl
from ricebowl.de import settings_backend as backend
from tests.test_de_settings_gui_controls import FakeAdapters
from ricebowl.de import ricecooker

ROOT = Path(__file__).resolve().parents[1]
NEW_PAGES = ("network", "bluetooth", "notifications", "users", "updates", "printers",
             "defaults", "keybinds", "help", "taskbar", "accessibility")
# Every label the property-sheet button row can show (the page's own commit
# takes the Apply place), English msgids; the planner is run on their German too.
COMMIT_LABELS = (
    "Apply", "Save for next RiceBowl login", "Save power options for next login",
    "Set as default printer", "Save and apply shortcuts",
    "Save RicePop appearance for next login",
)


def _gtk():
    if not os.environ.get("WAYLAND_DISPLAY") and not os.environ.get("DISPLAY"):
        pytest.skip("no display")
    try:
        import gi
        gi.require_version("Gtk", "3.0")
        gi.require_version("Gdk", "3.0")
        from gi.repository import Gdk, GLib, Gtk
    except (ImportError, ValueError) as exc:
        pytest.skip(f"GTK unavailable: {exc}")
    if not Gtk.init_check([])[0]:
        pytest.skip("GTK cannot open a display")
    return Gtk, Gdk, GLib


def _pump(GLib, rounds=200):
    context = GLib.MainContext.default()
    for _ in range(rounds):
        context.iteration(False)


def _walk(widget, Gtk):
    yield widget
    if isinstance(widget, Gtk.Container):
        for child in widget.get_children():
            yield from _walk(child, Gtk)


def _wait(GLib, condition, seconds=10.0):
    """Run the main loop until ``condition()`` holds. A key-activated GTK button
    clicks itself after a short animation (about 250 ms), so a fixed number of
    loop turns is not a reliable way to wait for it."""
    import time
    context = GLib.MainContext.default()
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        while context.iteration(False):
            pass
        if condition():
            return True
        time.sleep(0.005)
    return condition()


def _plain(text):
    return text.replace("_", "")


def _install_fakes(monkeypatch):
    fake = FakeAdapters()
    fake.networks = [
        {"ssid": "HomeNet", "signal": 80, "security": "WPA2", "connected": True},
        {"ssid": "Cafe", "signal": 40, "security": "", "connected": False}]
    fake.profiles = [
        {"name": "Home VPN", "kind": "wireguard", "active": False,
         "uuid": "11111111-2222-3333-4444-555555555555"},
        {"name": "Office", "kind": "802-11-wireless", "active": True,
         "uuid": "11111111-2222-3333-4444-555555555556"}]
    for name in ("wifi_snapshot", "connection_profiles", "bluetooth_snapshot"):
        monkeypatch.setattr(backend, name, getattr(fake, name))
    monkeypatch.setattr(backend, "set_wifi", fake.set_wifi)
    monkeypatch.setattr(backend, "power_snapshot", lambda: {
        "battery": {"percent": 85, "charging": False, "label": "Discharging"},
        "current": "balanced", "supported": ("power-saver", "balanced")})
    monkeypatch.setattr(notifications, "dnd_status", lambda: {"do_not_disturb": False})
    monkeypatch.setattr(daily_settings, "users_snapshot", lambda: {
        "user": "tester", "uid": 1000, "name": "Tester", "home": "/home/tester",
        "shell": "/bin/bash", "groups": ["users"], "password_tool": "foot"})
    monkeypatch.setattr(daily_settings, "updates_snapshot", lambda: {
        "count": 2, "tool": "mintupdate", "packages": [
            {"name": "libfoo", "old": "1.0", "new": "1.1"},
            {"name": "bar", "old": "", "new": "2.0"}]})
    monkeypatch.setattr(daily_settings, "printers_snapshot", lambda: {
        "printers": [{"name": "Office", "status": "idle"},
                     {"name": "Lab", "status": "printing"}],
        "default": "Office", "tool": "system-config-printer"})
    monkeypatch.setattr(daily_tools, "removable_drives", lambda: [])
    monkeypatch.setattr(daily_tools, "screenshot_capabilities",
                        lambda: {"full": True, "region": False, "clipboard": False})
    monkeypatch.setattr(default_apps, "snapshot", lambda: {"roles": [
        {"role": role, "label": label, "current": "a.desktop", "current_name": "App A",
         "candidates": [{"id": "a.desktop", "name": "App A", "recommended": True},
                        {"id": "b.desktop", "name": "App B"}]}
        for role, (label, _keys) in default_apps.ROLES.items()]})
    return fake


def _open(monkeypatch, tmp_path, page, lang="en_US.UTF-8"):
    Gtk, Gdk, GLib = _gtk()
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    for name in ("LC_ALL", "LC_MESSAGES", "LANGUAGE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("LANG", lang)
    fake = _install_fakes(monkeypatch)
    window = settings.RiceSpiceWindow(Gtk, Gdk, GLib, page=page, luna=True)
    window._background = lambda work, done: done(work())  # the test controls each service
    window.show_page(page)
    _pump(GLib)
    return Gtk, Gdk, GLib, window, fake


def _footer_buttons(window, Gtk):
    return [w for w in _walk(window._luna_sheet["footer"], Gtk) if isinstance(w, Gtk.Button)]


def _tab_label(window, index):
    notebook = window._luna_sheet["notebook"]
    return notebook.get_tab_label(notebook.get_nth_page(index))


# ---- pure data ------------------------------------------------------------

def test_new_sheet_titles_tabs_and_headings_are_german():
    for page in NEW_PAGES:
        sheet = cpl.PROPERTY_SHEETS[page]
        for text in (sheet["title"], *[label for _key, label in sheet["tabs"]],
                     *[t for t in sheet["sections"] if t not in cpl._RICEPOP_TEXTS]):
            assert (ui_catalog.translate(text, "de") != text
                    or text in ui_catalog._SAME), (page, text)


def test_notification_headings_map_in_both_languages():
    sections = cpl.PROPERTY_SHEETS["notifications"]["sections"]
    from ricebowl.de import ricepop_i18n
    for catalog in (ricepop_i18n._EN, ricepop_i18n._DE):
        assert sections[catalog["inbox_title"]] == "general"
        assert sections[catalog["appearance_title"]] == "appearance"


@pytest.mark.parametrize("lang", ["en", "de"])
def test_mnemonics_never_repeat_a_letter_on_any_sheet(lang):
    """Alt+letter reaches one control: every footer button and tab of every sheet."""
    for page, sheet in cpl.PROPERTY_SHEETS.items():
        for commit in COMMIT_LABELS:
            labels = [ui_catalog.translate(text, lang) for text in
                      ("OK", "Cancel", commit, *[label for _key, label in sheet["tabs"]])]
            marked = cpl.with_mnemonics(labels)
            letters = [text.split("_", 1)[1][0].lower() for text in marked if "_" in text]
            assert len(letters) == len(labels), (page, commit, lang, marked)  # none left out
            assert len(set(letters)) == len(letters), (page, commit, lang, marked)
            assert all(letter.isascii() and letter.isalpha() for letter in letters)


def test_mnemonic_planning_is_deterministic_and_keeps_the_obvious_letters():
    labels = ["OK", "Cancel", "Apply", "Settings", "Desktop", "Saved layout"]
    first = cpl.with_mnemonics(labels)
    assert first == cpl.with_mnemonics(labels)
    assert first[:3] == ["_OK", "_Cancel", "_Apply"]
    assert [text.split("_", 1)[1][0].lower() for text in first] == [
        "o", "c", "a", "s", "d", "l"]
    # A label with its own underscore is never touched; no free letter leaves it plain.
    assert cpl.with_mnemonics(["a_b"]) == ["a_b"]
    assert cpl.with_mnemonics(["A", "a", "á"]) == ["_A", "a", "á"]


# ---- the pages are property sheets ---------------------------------------------

@pytest.mark.parametrize("lang", ["en_US.UTF-8", "de_DE.UTF-8"])
@pytest.mark.parametrize("page", NEW_PAGES)
def test_remaining_pages_are_property_sheets_with_group_boxes(monkeypatch, tmp_path, page, lang):
    Gtk, _Gdk, _GLib, window, _fake = _open(monkeypatch, tmp_path, page, lang)
    try:
        sheet = window._luna_sheet
        assert sheet is not None, page
        notebook = sheet["notebook"]
        assert notebook.get_n_pages() == len(cpl.PROPERTY_SHEETS[page]["tabs"])
        # Heading, tabs and the window title are the sheet's, in the page language.
        title = ui_catalog.translate(cpl.PROPERTY_SHEETS[page]["title"], lang[:2])
        assert window.window.get_title() == title
        assert notebook.get_accessible().get_name() == title
        labels = [_plain(_tab_label(window, i).get_label()) for i in range(notebook.get_n_pages())]
        assert labels == [ui_catalog.translate(label, lang[:2])
                          for _key, label in cpl.PROPERTY_SHEETS[page]["tabs"]]
        frames = [w for w in _walk(notebook, Gtk) if isinstance(w, Gtk.Frame)]
        assert frames, f"{page} has no group box"
        assert all(f.get_style_context().has_class("luna-groupbox") for f in frames)
        # No flat-form remnant: no rule or heading left loose in a tab.
        for tab in sheet["tabs"].values():
            assert not [w for w in tab.get_children() if isinstance(w, Gtk.Separator)]
        # OK and Cancel, then the page's own commit or a disabled Apply, under the sheet.
        buttons = _footer_buttons(window, Gtk)
        assert [_plain(b.get_label()) for b in buttons[:2]] == [
            ui_catalog.translate("OK", lang[:2]), ui_catalog.translate("Cancel", lang[:2])]
        assert len(buttons) == 3
        assert window.content.get_children()[-1] is sheet["anchor"]
    finally:
        window.window.destroy()


def test_network_sheet_keeps_real_wifi_and_profile_state(monkeypatch, tmp_path):
    Gtk, _Gdk, _GLib, window, fake = _open(monkeypatch, tmp_path, "network")
    try:
        tabs = window._luna_sheet["tabs"]

        def texts(key):
            return [w.get_label() if isinstance(w, Gtk.Button) else w.get_text()
                    for w in _walk(tabs[key], Gtk) if isinstance(w, (Gtk.Label, Gtk.Button))]
        assert "Disable Wi-Fi" in texts("wifi")  # the radio really is on
        assert "HomeNet · 80% signal · WPA2 · Connected" in texts("wifi")
        assert "Cafe · 40% signal · Open (no password)" in texts("wifi")
        # XP list rows: short command labels, the full action as the accessible name.
        names = [w.get_accessible().get_name() for w in _walk(tabs["wifi"], Gtk)
                 if isinstance(w, Gtk.Button)]
        assert "Connect to Cafe" in names and "Connect to HomeNet" not in names
        assert "Connect" in texts("wifi")
        # English keeps the service's own type id; German says it in words (below).
        # VPN has a tab of its own.
        assert "Home VPN · wireguard · Disconnected" in texts("vpn")
        assert "Home VPN · wireguard · Disconnected" not in texts("profiles")
        assert "Office · 802-11-wireless · Connected" in texts("profiles")
        assert "Enterprise Wi-Fi and VPN enrollment" in texts("advanced")
        # The toggle is the real service call, expected state included.
        toggle = next(w for w in _walk(tabs["wifi"], Gtk)
                      if isinstance(w, Gtk.Button) and w.get_label() == "Disable Wi-Fi")
        toggle.clicked()
        assert fake.wifi is False and "set_wifi" in fake.calls
        # A page of single-button commands has no commit: Apply is disabled and says why.
        apply = _footer_buttons(window, Gtk)[2]
        assert _plain(apply.get_label()) == "Apply" and not apply.get_sensitive()
        assert apply.get_tooltip_text() == cpl.APPLY_NONE_TIP
    finally:
        window.window.destroy()


def test_network_sheet_says_everything_in_german(monkeypatch, tmp_path):
    Gtk, _Gdk, _GLib, window, _fake = _open(monkeypatch, tmp_path, "network", "de_DE.UTF-8")
    try:
        tabs = window._luna_sheet["tabs"]
        texts = [w.get_label() if isinstance(w, Gtk.Button) else w.get_text()
                 for key in ("wifi", "profiles", "vpn") for w in _walk(tabs[key], Gtk)
                 if isinstance(w, (Gtk.Label, Gtk.Button))]
        assert "HomeNet · 80% Signal · WPA2 · Verbunden" in texts
        assert "Cafe · 40% Signal · Offen (ohne Passwort)" in texts
        assert "Home VPN · WireGuard · Getrennt" in texts
        assert "Office · WLAN · Verbunden" in texts
        assert "WLAN ausschalten" in texts
    finally:
        window.window.destroy()


def test_network_unavailable_state_is_shown_not_hidden(monkeypatch, tmp_path):
    Gtk, _Gdk, GLib = _gtk()
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("LANG", "en_US.UTF-8")
    fake = _install_fakes(monkeypatch)
    fake.wifi_error = backend.SettingsError("provider is not running")
    window = settings.RiceSpiceWindow(Gtk, _Gdk, GLib, page="network", luna=True)
    window._background = lambda work, done: done(work())
    window.show_page("network")
    _pump(GLib)
    try:
        labels = [w.get_text() for w in _walk(window._luna_sheet["tabs"]["wifi"], Gtk)
                  if isinstance(w, Gtk.Label)]
        assert "Wi-Fi radio/scan unavailable: provider is not running" in labels
        assert not [w for w in _walk(window._luna_sheet["tabs"]["wifi"], Gtk)
                    if isinstance(w, Gtk.Button) and w.get_label() in ("Disable Wi-Fi", "Enable Wi-Fi")]
    finally:
        window.window.destroy()


def test_bluetooth_sheet_shows_adapter_and_device_state(monkeypatch, tmp_path):
    Gtk, _Gdk, _GLib, window, _fake = _open(monkeypatch, tmp_path, "bluetooth")
    try:
        tabs = window._luna_sheet["tabs"]
        adapter = [w.get_label() for w in _walk(tabs["adapter"], Gtk) if isinstance(w, Gtk.Button)]
        assert "Turn Bluetooth off" in adapter  # powered in the fake service
        devices = [w.get_text() for w in _walk(tabs["devices"], Gtk) if isinstance(w, Gtk.Label)]
        assert "Headset · disconnected" in devices
        assert window.status.get_text() == "Bluetooth adapter: on"
    finally:
        window.window.destroy()


def test_printers_default_is_the_sheets_apply_and_ok_applies_then_closes(monkeypatch, tmp_path):
    Gtk, _Gdk, GLib, window, _fake = _open(monkeypatch, tmp_path, "printers", "de_DE.UTF-8")
    chosen = []
    monkeypatch.setattr(daily_settings, "set_default_printer",
                        lambda name, expected: chosen.append((name, expected)) or name)
    try:
        window.show_home()
        window.show_page("printers")
        _pump(GLib)
        tab = window._luna_sheet["tabs"]["printers"]
        # Real queue states, in German; the default marker too.
        texts = [w.get_text() for w in _walk(tab, Gtk) if isinstance(w, Gtk.Label)]
        assert "Office · bereit · Standard" in texts and "Lab · druckt" in texts
        combo = next(w for w in _walk(tab, Gtk) if isinstance(w, Gtk.ComboBoxText))
        assert combo.get_active_id() == "Office"  # the real default, not a guess
        footer = _footer_buttons(window, Gtk)
        ok, commit = footer[0], footer[2]
        assert _plain(commit.get_label()) == "Als Standarddrucker festlegen"
        assert not commit.get_sensitive()
        combo.set_active_id("Lab")
        assert commit.get_sensitive()
        ok.clicked()
        _pump(GLib)
        assert chosen == [("Lab", "Office")]
        assert window._luna_sheet is None and window.page == "home"
    finally:
        window.window.destroy()


def test_keyboard_shortcuts_commit_is_disabled_until_edited_and_ok_saves(monkeypatch, tmp_path):
    Gtk, _Gdk, GLib, window, _fake = _open(monkeypatch, tmp_path, "keybinds")
    saved = []
    monkeypatch.setattr(luna_hotkeys, "apply_overrides",
                        lambda overrides: saved.append(overrides) or False)
    try:
        window.show_home()
        window.show_page("keybinds")
        _pump(GLib)
        footer = _footer_buttons(window, Gtk)
        ok, commit = footer[0], footer[2]
        assert _plain(commit.get_label()) == "Save and apply shortcuts"
        assert not commit.get_sensitive()
        entries = [w for w in _walk(window._luna_sheet["tabs"]["shortcuts"], Gtk)
                   if isinstance(w, Gtk.Entry)]
        assert entries and all(e.get_text() == row["key"] for e, row in
                               zip(entries, luna_hotkeys.snapshot()))  # real saved keys
        entries[0].set_text("C-A-q")
        assert commit.get_sensitive()
        ok.clicked()
        _pump(GLib)
        assert len(saved) == 1 and "C-A-q" in saved[0].values()
        assert window._luna_sheet is None and window.page == "home"
    finally:
        window.window.destroy()


def test_accessibility_sheet_uses_the_real_saved_preferences(monkeypatch, tmp_path):
    Gtk, _Gdk, _GLib, window, _fake = _open(monkeypatch, tmp_path, "accessibility")
    try:
        tabs = window._luna_sheet["tabs"]
        reader = [w.get_label() for w in _walk(tabs["reader"], Gtk) if isinstance(w, Gtk.CheckButton)]
        assert reader == ["Start Orca on full RiceBowl login"]
        display = [w for w in _walk(tabs["display"], Gtk) if isinstance(w, Gtk.CheckButton)]
        assert [w.get_label() for w in display] == ["Request high-contrast GTK theme"]
        assert not display[0].get_active()  # nothing saved yet: the real default
        commit = _footer_buttons(window, Gtk)[2]
        assert _plain(commit.get_label()) == "Save for next RiceBowl login"
        assert not commit.get_sensitive()
        display[0].set_active(True)
        assert commit.get_sensitive()
    finally:
        window.window.destroy()


def test_help_and_taskbar_group_their_sections_on_tabs(monkeypatch, tmp_path):
    Gtk, _Gdk, _GLib, window, _fake = _open(monkeypatch, tmp_path, "help")
    try:
        def headings(page_window, key):
            return [f.get_label_widget().get_text() for f in _walk(page_window._luna_sheet["tabs"][key], Gtk)
                    if isinstance(f, Gtk.Frame)]
        assert headings(window, "start") == ["Start menu"]
        assert headings(window, "tools") == ["Screenshot tools", "Open a settings page"]
        window.show_page("taskbar")
        _pump(_GLib)
        assert headings(window, "taskbar") == ["Taskbar behavior", "Clock"]
        assert headings(window, "related") == ["Related controls"]
    finally:
        window.window.destroy()


# ---- Alt+letter mnemonics on the live widgets --------------------------------------

@pytest.mark.parametrize("lang", ["en_US.UTF-8", "de_DE.UTF-8"])
@pytest.mark.parametrize("page", ["power", "displays", "network", "printers", "keybinds",
                                  "taskbar", "notifications"])
def test_every_sheet_control_has_a_unique_mnemonic_and_nothing_else_does(
        monkeypatch, tmp_path, page, lang):
    Gtk, _Gdk, GLib, window, _fake = _open(monkeypatch, tmp_path, page, lang)
    try:
        _pump(GLib)
        buttons = _footer_buttons(window, Gtk)
        notebook = window._luna_sheet["notebook"]
        tabs = [_tab_label(window, i) for i in range(notebook.get_n_pages())]
        # The mnemonic is in each button's own label, aimed back at the button; the
        # button's plain label (what finders read) is unchanged.
        assert all(b.get_child().get_use_underline() and b.get_child().get_mnemonic_widget() is b
                   for b in buttons)
        assert all("_" not in b.get_label() for b in buttons)
        assert all(t.get_use_underline() for t in tabs)
        letters = [b.get_child().get_label().split("_", 1)[1][0].lower() for b in buttons]
        letters += [t.get_label().split("_", 1)[1][0].lower() for t in tabs]
        assert len(letters) == len(set(letters)), letters
        # The page's own commit button never loses its translated text or accessible name.
        assert buttons[0].get_accessible().get_name() == ui_catalog.translate("OK", lang[:2])
        # No other widget of the window claims a mnemonic (task pane, search, page body).
        others = [w for w in _walk(window.window, Gtk)
                  if isinstance(w, (Gtk.Button, Gtk.Label)) and w not in buttons
                  and w not in tabs and not isinstance(w.get_parent(), Gtk.Button)
                  and w.get_use_underline()]
        assert others == []
        # Re-rendering the same page keeps the same letters (idempotent).
        before = [b.get_child().get_label() for b in _footer_buttons(window, Gtk)]
        window._show_content()
        assert before == [b.get_child().get_label() for b in _footer_buttons(window, Gtk)]
    finally:
        window.window.destroy()


def test_alt_letter_activates_cancel_and_switches_tabs(monkeypatch, tmp_path):
    Gtk, Gdk, GLib, window, _fake = _open(monkeypatch, tmp_path, "power")
    try:
        window.show_home()
        window.show_page("power")
        _pump(GLib)
        window.window.present()
        _pump(GLib)
        notebook = window._luna_sheet["notebook"]
        second = _tab_label(window, 1)
        key = Gdk.keyval_from_name(second.get_label().split("_", 1)[1][0].lower())
        assert window.window.mnemonic_activate(key, Gdk.ModifierType.MOD1_MASK)
        assert notebook.get_current_page() == 1
        cancel = _footer_buttons(window, Gtk)[1]
        letter = Gdk.keyval_from_name(
            cancel.get_child().get_label().split("_", 1)[1][0].lower())
        assert window.window.mnemonic_activate(letter, Gdk.ModifierType.MOD1_MASK)
        assert _wait(GLib, lambda: window._luna_sheet is None and window.page == "home")
    finally:
        window.window.destroy()


def test_alt_ok_with_no_change_closes_without_writing(monkeypatch, tmp_path):
    Gtk, Gdk, GLib, window, _fake = _open(monkeypatch, tmp_path, "network")
    try:
        window.show_home()
        window.show_page("network")
        _pump(GLib)
        ok = _footer_buttons(window, Gtk)[0]
        assert window.window.mnemonic_activate(
            Gdk.keyval_from_name(ok.get_child().get_label().split("_", 1)[1][0].lower()),
            Gdk.ModifierType.MOD1_MASK)
        assert _wait(GLib, lambda: window._luna_sheet is None and window.page == "home")
    finally:
        window.window.destroy()


# ---- group boxes follow their headings ------------------------------------------

def test_a_group_box_is_removed_with_its_heading(monkeypatch, tmp_path):
    Gtk, _Gdk, GLib, window, _fake = _open(monkeypatch, tmp_path, "power")
    try:
        sheet = window._luna_sheet
        tab = sheet["tabs"]["schemes"]
        before = len([w for w in tab.get_children() if isinstance(w, Gtk.Frame)])
        frame = next(w for w in tab.get_children() if isinstance(w, Gtk.Frame))
        frame.get_label_widget().destroy()
        _pump(GLib)
        after = len([w for w in tab.get_children() if isinstance(w, Gtk.Frame)])
        assert after == before - 1
    finally:
        window.window.destroy()


# ---- backend state words in German ----------------------------------------------------

def test_battery_state_words_are_german_and_english_is_untouched():
    for english, german in {"Charging": "Wird geladen", "Fully charged": "Vollständig geladen",
                            "Discharging": "Wird entladen",
                            "Battery status unknown": "Akkustatus unbekannt"}.items():
        assert ui_catalog.translate(english, "de") == german
        assert ui_catalog.translate(english, "en") == english
    assert ui_catalog.translate("Battery: 85% · Discharging", "de") == "Akku: 85% · Wird entladen"
    assert ui_catalog.translate("Battery: 85%", "de") == "Akku: 85%"
    assert ui_catalog.translate("Battery: 85% · Discharging", "en") == "Battery: 85% · Discharging"


def test_every_battery_label_the_service_can_report_is_translated():
    import ast
    tree = ast.parse((ROOT / "ricebowl/hardware_status.py").read_text())
    labels = set()
    reader = next(node for node in ast.walk(tree)
                  if isinstance(node, ast.FunctionDef) and node.name == "read_battery")
    for node in ast.walk(reader):
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "label" for t in node.targets):
            labels |= {c.value for c in ast.walk(node.value)
                       if isinstance(c, ast.Constant) and isinstance(c.value, str)
                       and c.value[:1].isupper()}
    assert labels >= {"Charging", "Fully charged", "Discharging", "Battery status unknown"}
    for label in labels:
        assert ui_catalog.translate(label, "de") != label, label
    assert hardware_status.BatteryState is not None


def test_power_page_shows_the_battery_state_in_german(monkeypatch, tmp_path):
    Gtk, _Gdk, _GLib, window, _fake = _open(monkeypatch, tmp_path, "power", "de_DE.UTF-8")
    try:
        texts = [w.get_text() for w in _walk(window.content, Gtk) if isinstance(w, Gtk.Label)]
        assert "Akku: 85% · Wird entladen" in texts
        assert not [t for t in texts if "Discharging" in t]
    finally:
        window.window.destroy()


def test_service_error_texts_are_german_through_the_status_strip():
    for message in ("Wi-Fi state changed; refresh before applying",
                    "Bluetooth adapter changed; refresh before applying",
                    "Power profile change could not be verified",
                    "Screen-off timeout is unavailable: wlopm is not installed."):
        german = ui_catalog.translate(message, "de")
        assert german != message
        assert ui_catalog.translate("Unavailable or denied: " + message, "de") == \
            "Nicht verfügbar oder verweigert: " + german
    assert ui_catalog.translate("Bluetooth pair timed out", "de") == \
        "Bluetooth-Vorgang „Koppeln“ hat zu lange gedauert"


ENGLISH_WORDS = re.compile(
    r"\b(the|and|is|are|not|with|your|you|when|only|pending|installed|enabled|disabled|"
    r"connected|disconnected|session|programs|running|login|default|discharging|charging)\b",
    re.I)


def test_no_page_of_the_german_control_panel_shows_english_service_words(monkeypatch, tmp_path):
    """Render every page against the fake services in German and look for English words:
    the leak the first sheet pass left ("Discharging", "disconnected", "enabled", ...)."""
    # Names of this computer's autostart entries are data; one fixed entry stands in for them.
    (tmp_path / "xdg/autostart").mkdir(parents=True)
    (tmp_path / "xdg/autostart/applet.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=Applet\nExec=nm-applet\n")
    monkeypatch.setenv("XDG_CONFIG_DIRS", str(tmp_path / "xdg"))
    # So are the names of the updates waiting on this computer.
    monkeypatch.setattr(ricecooker, "available", lambda: None)
    monkeypatch.setattr(ricecooker, "check", lambda **_k: [
        ricecooker.Update("beispiel;2;amd64;main", "beispiel", "2", "amd64", "main",
                          "normal", "Beispielpaket")])
    Gtk, Gdk, GLib, window, _fake = _open(monkeypatch, tmp_path, "power", "de_DE.UTF-8")
    leaks = []
    try:
        for page, _title, _description in settings.LUNA_SECTIONS:
            window.show_page(page)
            _pump(GLib)
            texts = [w.get_text() for w in _walk(window.content, Gtk) if isinstance(w, Gtk.Label)]
            texts += [w.get_label() or "" for w in _walk(window.content, Gtk)
                      if isinstance(w, Gtk.Button)]
            texts.append(window.status.get_text())
            for text in texts:
                # "Orca", device and file names are data; the words checked are English prose.
                if ENGLISH_WORDS.search(text):
                    leaks.append(f"{page}: {text[:90]!r}")
    finally:
        window.window.destroy()
    assert not leaks, "English left on German pages:\n" + "\n".join(leaks)


def test_every_keyboard_shortcut_name_is_german():
    from ricebowl.de import luna_hotkeys
    for _hid, label, *_rest in luna_hotkeys.CONFIGURABLE_HOTKEYS:
        assert ui_catalog.translate(label, "de") != label, label


@pytest.mark.parametrize("lang", ["en_US.UTF-8", "de_DE.UTF-8"])
def test_task_pane_keeps_216_px_on_every_page_even_with_the_bold_selected_entry(
        monkeypatch, tmp_path, lang):
    """The selected task-pane entry is bold (wider): a long word such as German
    "Internetverbindungen" or "Standardprogramme" must not widen the pane on that page."""
    Gtk, _Gdk, GLib, window, _fake = _open(monkeypatch, tmp_path, "power", lang)
    try:
        window.window.resize(1024, 745)
        widths = {}
        for page, _title, _description in settings.LUNA_SECTIONS:
            window.show_page(page)
            scroller = window.nav_buttons[page].get_ancestor(Gtk.ScrolledWindow)
            _wait(GLib, lambda: scroller.get_allocated_width() > 1)
            _pump(GLib, 50)
            widths[page] = scroller.get_allocated_width()
        assert set(widths.values()) == {216}, widths
    finally:
        window.window.destroy()


def test_updates_overflow_line_and_the_network_editor_hint_are_german(monkeypatch, tmp_path):
    """Two leaks found in the container captures: "...and 17 more" (more than 50 pending
    updates) and the note shown when NetworkManager's connection editor is missing."""
    assert ui_catalog.translate("…and 17 more", "de") == "…und 17 weitere"
    assert ui_catalog.translate(
        "For EAP-TLS/client certificates and advanced VPN protocols, install NetworkManager's "
        "connection editor.", "de").startswith("Für EAP-TLS/Clientzertifikate")
    Gtk, _Gdk, GLib, window, _fake = _open(monkeypatch, tmp_path, "updates", "de_DE.UTF-8")
    try:
        # The Updates page is RiceCooker (PackageKit) now and lists up to 100.
        monkeypatch.setattr(ricecooker, "available", lambda: None)
        monkeypatch.setattr(ricecooker, "check", lambda **_k: [
            ricecooker.Update(f"pkg{i};2;amd64;main", f"pkg{i}", "2", "amd64", "main",
                              "normal", "") for i in range(103)])
        window.show_page("updates")
        _pump(GLib)
        texts = [w.get_text() for w in _walk(window.content, Gtk) if isinstance(w, Gtk.Label)]
        assert "…und 3 weitere" in texts and "103 Update(s) bereit zur Installation" in texts
    finally:
        window.window.destroy()
