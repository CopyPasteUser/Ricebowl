"""P2-6: XP-style Control Panel (Luna only): task pane, property sheets,
Power "Netzbetrieb"/"Akku" grid, icons with provenance, plain subtitles."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from ricebowl.de import energy_policy, settings, ui_catalog
from ricebowl.de import luna_control_panel as cpl

ROOT = Path(__file__).resolve().parents[1]


def test_every_control_panel_page_is_a_property_sheet():
    # First pass: Display, Sounds, Mouse, Power, Date and Time, Appearance, Regional;
    # second pass: every other page of the Luna Control Panel.
    assert set(cpl.PROPERTY_SHEETS) == {key for key, _title, _desc in settings.LUNA_SECTIONS}
    for page, sheet in cpl.PROPERTY_SHEETS.items():
        keys = [key for key, _label in sheet["tabs"]]
        assert keys and len(keys) == len(set(keys)), page
        assert set(sheet["sections"].values()) <= set(keys), page


def test_every_sheet_string_is_german():
    for text in cpl.msgids():
        assert ui_catalog.translate(text, "de") != text or text in ui_catalog._SAME, text
    assert [ui_catalog.translate(c, "de") for c in cpl.POWER_COLUMNS] == ["Netzbetrieb", "Akku"]
    assert ui_catalog.translate("Power Options Properties", "de") == \
        "Eigenschaften von Energieoptionen"


def test_power_grid_uses_real_energy_policy_fields():
    for _title, ac_key, battery_key in cpl.POWER_GRID:
        assert ac_key in energy_policy.DEFAULTS and battery_key in energy_policy.DEFAULTS
        assert battery_key == "battery_" + ac_key


def test_tab_assignment_follows_sections_dividers_and_marks():
    items = [("above", None), ("item", None), ("divider", None),
             ("section", "Playback and recording devices"), ("section", "Speakers"),
             ("item", None), ("divider", None), ("section", "Master volume"),
             ("item", None), ("section", "Now playing"), ("footer", None)]
    assert cpl.assign_sheet_tabs("audio", items) == [
        "above", "volume", "devices", "devices", "devices", "devices",
        "volume", "volume", "volume", "media", "footer"]
    # Unknown (dynamic) monitor sections stay on the first tab.
    assert cpl.assign_sheet_tabs("displays", [("section", "eDP-1"), ("item", None),
                                              ("section", "Saved monitor layout")]) == \
        ["settings", "settings", "layout"]
    assert cpl.assign_sheet_tabs("power", [("item", None)], start="advanced") == ["advanced"]


def test_luna_css_is_loaded_only_for_the_luna_rice():
    plain = cpl.stylesheet(settings.CSS, settings.LUNA_CSS, False)
    luna = cpl.stylesheet(settings.CSS, settings.LUNA_CSS, True)
    assert b".ricespice-luna" not in plain and b"luna-property-sheet" not in plain
    assert b"luna-taskbox" in luna and b"#7ba2e7" in luna
    # Every P2-6 rule is scoped to the Control Panel's Luna window.
    for line in cpl.LUNA_P26_CSS.decode().splitlines():
        if line.rstrip().endswith(("{", ",")) and line.startswith("."):
            assert line.startswith(".ricespice-luna"), line


def test_task_pane_has_see_also_box_and_page_icons_are_bundled_originals():
    assert ("See Also", ("updates", "help")) in settings.LUNA_GROUPS
    for key, name in settings.LUNA_ICON_FILES.items():
        asset = settings.LUNA_ICON_DIR / name
        assert asset.is_file(), key
        assert "Microsoft" not in asset.read_text()[:400]
    assert settings.LUNA_ICON_FILES["power"] == "ricehub-luna-task-battery.svg"
    assert settings.LUNA_ICON_FILES["printers"] == "ricehub-luna-task-printer.svg"
    provenance = json.loads((ROOT / "docs/evidence/luna-p26-cpl-20261202/icon-provenance.json")
                            .read_text())
    assert set(provenance["icons"]) == set(settings.LUNA_ICON_FILES)


def test_subtitles_are_plain_language():
    jargon = ("Wayland", "CUPS", "RicePop", "backend", "Real ", "XP panel", "locale")
    for _key, _title, description in settings.LUNA_SECTIONS:
        assert not any(word in description for word in jargon), description
        assert ui_catalog.translate(description, "de") != description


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


def _wait_until(GLib, condition, seconds=10.0):
    """Run the main loop until ``condition()`` holds (a real state, not a fixed number of
    iterations): GTK scrolls to a focused control and applies a resize after the
    widget is allocated, which can take any number of main-loop turns under load."""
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


def test_gtk_power_page_is_a_property_sheet_with_ac_and_battery_columns(monkeypatch, tmp_path):
    Gtk, Gdk, GLib = _gtk()
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    # A host LC_ALL/LANGUAGE would otherwise outrank LANG and keep this English.
    for name in ("LC_ALL", "LC_MESSAGES", "LANGUAGE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("LANG", "de_DE.UTF-8")
    monkeypatch.setattr(settings.backend, "power_snapshot", lambda: {
        "battery": None, "current": "balanced", "supported": ("power-saver", "balanced")})
    window = settings.RiceSpiceWindow(Gtk, Gdk, GLib, page="power", luna=True)
    try:
        _pump(GLib)
        sheet = window._luna_sheet
        assert sheet is not None and sheet["notebook"].get_n_pages() == 3
        labels = [sheet["notebook"].get_tab_label_text(sheet["notebook"].get_nth_page(i))
                  for i in range(3)]
        assert [text.replace("_", "") for text in labels] == [
            "Energieschemas", "Spielemodus", "Erweitert"]
        texts = []

        def walk(widget):
            if isinstance(widget, Gtk.Label):
                texts.append(widget.get_label())
            if isinstance(widget, Gtk.Container):
                for child in widget.get_children():
                    walk(child)
        walk(sheet["tabs"]["schemes"])
        assert "Netzbetrieb" in texts and "Akku" in texts
        grids = []

        def find_grids(widget):
            if isinstance(widget, Gtk.Grid):
                grids.append(widget)
            if isinstance(widget, Gtk.Container):
                for child in widget.get_children():
                    find_grids(child)
        find_grids(sheet["tabs"]["schemes"])
        assert len(grids) == 1
        combos = [c for c in grids[0].get_children() if isinstance(c, Gtk.ComboBoxText)]
        assert len(combos) == 4
        footer_buttons = []

        def find_buttons(widget):
            if isinstance(widget, Gtk.Button):
                footer_buttons.append(widget)
            elif isinstance(widget, Gtk.Container):
                for child in widget.get_children():
                    find_buttons(child)
        find_buttons(sheet["footer"])
        # XP button row: OK, Cancel, then the page's own commit as the Apply place.
        assert [b.get_label().replace("_", "") for b in footer_buttons][:2] == ["OK", "Abbrechen"]
        assert footer_buttons[2].get_label().replace("_", "").startswith("Energie")
        # Nothing of the page is left loose below the sheet.
        children = window.content.get_children()
        assert children[-1] is sheet["anchor"]
        # Task pane: collapsible boxes, "Siehe auch" among them.
        header = window.luna_taskboxes["See Also"]
        assert header.get_active()
        header.set_active(False)
        assert not header.get_parent().get_children()[1].get_reveal_child()
    finally:
        window.window.destroy()


def test_header_subtitle_is_plain_xp_wording_in_both_languages():
    english = "Pick a task below. Changes are applied after you confirm them."
    assert english in (ROOT / "ricebowl/de/settings.py").read_text()
    german = ui_catalog.translate(english, "de")
    assert german != english and "Wählen Sie" in german
    for text in (english, german):
        assert not any(word in text for word in ("Linux", "Real ", "Echte", "backend"))
    assert "Real Linux settings" not in ui_catalog.GERMAN


def test_control_panel_fonts_prefer_tahoma_with_liberation_fallback():
    css = settings.LUNA_CSS.decode()
    assert '"Liberation Sans", "Tahoma"' not in css
    assert css.count('font-family: "Tahoma", "Liberation Sans", sans-serif;') == 2


@pytest.mark.parametrize("lang", ["en_US.UTF-8", "de_DE.UTF-8"])
def test_gtk_task_pane_scrolls_and_never_clips_at_768_height(monkeypatch, tmp_path, lang):
    Gtk, Gdk, GLib = _gtk()
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    for name in ("LC_ALL", "LC_MESSAGES", "LANGUAGE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("LANG", lang)
    window = settings.RiceSpiceWindow(Gtk, Gdk, GLib, page="timezone", luna=True)
    try:
        # A 1366x768 output minus the 30 px taskbar.
        window.window.resize(960, 738)
        scroller = window.nav_buttons["timezone"].get_ancestor(Gtk.ScrolledWindow)
        adjustment = scroller.get_vadjustment()
        # Wait for the resize and the content to be allocated (real conditions).
        assert _wait_until(GLib, lambda: window.window.get_allocated_height() <= 738
                           and scroller.get_allocated_height() > 0
                           and adjustment.get_upper() > 0)
        assert scroller.get_allocated_height() <= 738
        # The task list (about 576 px) now fits a 768 px screen; the pane still
        # scrolls automatically instead of clipping, which the shorter window
        # below proves with real overflow.
        assert adjustment.get_upper() >= adjustment.get_page_size()
        assert scroller.get_policy()[1] == Gtk.PolicyType.AUTOMATIC
        # A shorter window (small laptop, large fonts) must make the pane scroll.
        window.window.resize(960, 520)
        assert _wait_until(GLib, lambda: adjustment.get_upper() > adjustment.get_page_size()), (
            adjustment.get_upper(), adjustment.get_page_size())
        assert scroller.get_allocated_height() <= window.window.get_allocated_height()

        def in_view(button):
            coords = button.translate_coordinates(scroller, 0, 0)
            return (coords is not None and button.get_allocated_height() > 1
                    and 0 <= coords[1]
                    and coords[1] + button.get_allocated_height()
                    <= scroller.get_allocated_height())

        for key in ("timezone", "region", "help"):
            button = window.nav_buttons[key]
            label = button.get_child().get_children()[1]
            # Long names (German "Datum, Uhrzeit und Regionaleinstellungen") wrap,
            # they are never ellipsized or cut.
            assert label.get_line_wrap() and not label.get_layout().is_ellipsized()
            button.grab_focus()
            assert button.is_focus()
            # GTK scrolls the focused button into view once it is laid out; wait for
            # that outcome instead of pumping a fixed number of iterations.
            assert _wait_until(GLib, lambda b=button: in_view(b)), key
        wrapped = window.nav_buttons["timezone"].get_child().get_children()[1]
        assert _wait_until(GLib, lambda: wrapped.get_layout().get_line_count() == 2)
        if lang.startswith("de"):
            assert wrapped.get_label() == "Datum, Uhrzeit und Regionaleinstellungen"
    finally:
        window.window.destroy()
