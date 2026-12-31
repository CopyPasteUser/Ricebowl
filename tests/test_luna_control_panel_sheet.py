"""Luna Control Panel as an XP property sheet: group boxes, OK/Cancel/Apply,
natural-width controls, one task-pane width in English and German.

Real GTK widgets on a headless labwc/Wayland display (skipped without one).
Every control keeps its real state: nothing here applies a setting except
through the page's own backend call, which the tests replace with a recorder.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from ricebowl.de import energy_policy, preferences, settings, ui_catalog
from ricebowl.de import luna_control_panel as cpl

ROOT = Path(__file__).resolve().parents[1]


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


def _wait(GLib, condition, seconds=3.0):
    import time
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        _pump(GLib, 20)
        if condition():
            return True
        time.sleep(0.01)
    return condition()


def _open(monkeypatch, tmp_path, page, lang="en_US.UTF-8", sync=True):
    Gtk, Gdk, GLib = _gtk()
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    for name in ("LC_ALL", "LC_MESSAGES", "LANGUAGE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("LANG", lang)
    monkeypatch.setattr(settings.backend, "power_snapshot", lambda: {
        "battery": None, "current": "balanced", "supported": ("power-saver", "balanced")})
    window = settings.RiceSpiceWindow(Gtk, Gdk, GLib, page=page, luna=True)
    if sync:
        # Run backend work synchronously: the test controls what each call returns.
        window._background = lambda work, done: done(work())
    _pump(GLib)
    return Gtk, Gdk, GLib, window


def _combo(window, Gtk, name):
    return next(w for w in _walk(window.content, Gtk)
                if isinstance(w, Gtk.ComboBox) and w.get_accessible().get_name() == name)


def _sheet_buttons(window, Gtk):
    return [w for w in _walk(window._luna_sheet["footer"], Gtk) if isinstance(w, Gtk.Button)]


# ---- pure data -----------------------------------------------------------

def test_sheet_button_strings_and_tips_are_german():
    for text in (cpl.OK_TIP, cpl.CANCEL_TIP, cpl.APPLY_NONE_TIP, cpl.APPLY_IDLE_TIP,
                 "Lock or stand by now"):
        assert ui_catalog.translate(text, "de") != text, text
    assert ui_catalog.translate("Cancel", "de") == "Abbrechen"
    assert ui_catalog.translate("Apply", "de") == "Übernehmen"
    # The tips never promise more than OK/Cancel do.
    assert "stay applied" in cpl.CANCEL_TIP and "stay applied" in cpl.OK_TIP


def test_new_rules_are_scoped_to_the_luna_window_and_add_no_other_font():
    css = cpl.LUNA_P26_CSS.decode()
    assert "luna-groupbox" in css and "luna-sheet-button" in css
    assert "font-family" not in css  # Tahoma-first comes from LUNA_CSS only
    plain = cpl.stylesheet(settings.CSS, settings.LUNA_CSS, False)
    assert b"luna-groupbox" not in plain and b"luna-sheet-button" not in plain


def test_power_sheet_sections_include_the_actions_group():
    assert cpl.PROPERTY_SHEETS["power"]["sections"]["Lock or stand by now"] == "advanced"


# ---- group boxes ----------------------------------------------------------

@pytest.mark.parametrize("lang,title", [
    ("en_US.UTF-8", "Settings for this power scheme"),
    ("de_DE.UTF-8", "Einstellungen für dieses Energieschema"),
])
def test_sections_are_xp_group_boxes_with_their_heading_as_frame_label(
        monkeypatch, tmp_path, lang, title):
    Gtk, _Gdk, _GLib, window = _open(monkeypatch, tmp_path, "power", lang)
    try:
        frames = [w for w in _walk(window._luna_sheet["tabs"]["schemes"], Gtk)
                  if isinstance(w, Gtk.Frame)]
        assert title in [frame.get_label_widget().get_label() for frame in frames]
        assert all(frame.get_style_context().has_class("luna-groupbox") for frame in frames)
        # No loose rule or heading label is left over from the flat form.
        tab = window._luna_sheet["tabs"]["schemes"]
        assert not [w for w in tab.get_children() if isinstance(w, Gtk.Separator)]
    finally:
        window.window.destroy()


# ---- OK / Cancel / Apply --------------------------------------------------

def test_commit_stays_disabled_until_a_control_changes_then_ok_commits_and_closes(
        monkeypatch, tmp_path):
    Gtk, _Gdk, GLib, window = _open(monkeypatch, tmp_path, "power")
    saved = []
    monkeypatch.setattr(energy_policy, "save", lambda changes: saved.append(changes) or changes)
    try:
        # Opened from the category view so Back/close has somewhere to go.
        window.show_home()
        window.show_page("power")
        _pump(GLib)
        buttons = _sheet_buttons(window, Gtk)
        assert [b.get_label().replace("_", "") for b in buttons] == [
            "OK", "Cancel", "Save & apply power options"]
        ok, _cancel, commit = buttons
        assert not commit.get_sensitive() and commit.get_tooltip_text()
        _combo(window, Gtk, "Lock the computer after").set_active_id("300")
        assert commit.get_sensitive()
        ok.clicked()
        _pump(GLib)
        assert len(saved) == 1 and saved[0]["lock_s"] == 300
        # The sheet closed: the category view is back, no sheet any more.
        assert window._luna_sheet is None and window.page == "home"
    finally:
        window.window.destroy()


def test_ok_without_changes_closes_and_writes_nothing(monkeypatch, tmp_path):
    Gtk, _Gdk, GLib, window = _open(monkeypatch, tmp_path, "input")
    writes = []
    monkeypatch.setattr(preferences, "save", lambda *args, **kw: writes.append(args))
    try:
        window.show_home()
        window.show_page("input")
        _pump(GLib)
        ok = _sheet_buttons(window, Gtk)[0]
        ok.clicked()
        _pump(GLib)
        assert writes == [] and window.page == "home"
    finally:
        window.window.destroy()


def test_cancel_and_escape_drop_pending_edits_without_applying(monkeypatch, tmp_path):
    Gtk, Gdk, GLib, window = _open(monkeypatch, tmp_path, "power")
    saved = []
    monkeypatch.setattr(energy_policy, "save", lambda changes: saved.append(changes) or changes)
    try:
        for how in ("cancel", "escape"):
            window.show_home()
            window.show_page("power")
            _pump(GLib)
            _combo(window, Gtk, "Lock the computer after").set_active_id("300")
            if how == "cancel":
                _sheet_buttons(window, Gtk)[1].clicked()
            else:
                event = Gdk.Event.new(Gdk.EventType.KEY_PRESS)
                event.keyval = Gdk.KEY_Escape
                event.state = 0
                assert window._luna_key_press(window.window, event)
            _pump(GLib)
            assert window._luna_sheet is None and window.page == "home", how
        assert saved == []
    finally:
        window.window.destroy()


def test_failed_commit_keeps_the_sheet_open_and_says_why(monkeypatch, tmp_path):
    # The real worker/UI-thread path, so the real error handling runs.
    Gtk, _Gdk, GLib, window = _open(monkeypatch, tmp_path, "power", sync=False)

    def refuse(_changes):
        raise energy_policy.EnergyError("Power policy is not writable")
    monkeypatch.setattr(energy_policy, "save", refuse)
    try:
        window.show_home()
        window.show_page("power")
        assert _wait(GLib, lambda: not window.busy)
        _combo(window, Gtk, "Lock the computer after").set_active_id("300")
        _sheet_buttons(window, Gtk)[0].clicked()  # OK
        assert _wait(GLib, lambda: "not writable" in window.status.get_text())
        assert window.page == "power" and window._luna_sheet is not None
        assert window._luna_close_after is None
        # A later, unrelated re-render must not close the sheet by surprise.
        window.show_page("power")
        assert window.page == "power" and window._luna_sheet is not None
    finally:
        window.window.destroy()


@pytest.mark.parametrize("lang,apply_label", [("en_US.UTF-8", "Apply"), ("de_DE.UTF-8", "Übernehmen")])
def test_page_without_a_commit_shows_a_disabled_apply_that_says_why(
        monkeypatch, tmp_path, lang, apply_label):
    Gtk, _Gdk, _GLib, window = _open(monkeypatch, tmp_path, "timezone", lang)
    try:
        buttons = _sheet_buttons(window, Gtk)
        assert [b.get_label().replace("_", "") for b in buttons][2] == apply_label
        apply = buttons[2]
        assert not apply.get_sensitive()
        assert apply.get_tooltip_text() == ui_catalog.translate(cpl.APPLY_NONE_TIP, lang[:2])
    finally:
        window.window.destroy()


def test_sheet_buttons_are_keyboard_reachable_and_not_below_the_fold(monkeypatch, tmp_path):
    Gtk, _Gdk, GLib, window = _open(monkeypatch, tmp_path, "power", "de_DE.UTF-8")
    try:
        window.window.resize(960, 738)  # 1366x768 minus the taskbar
        _pump(GLib, 400)
        ok, cancel, _commit = _sheet_buttons(window, Gtk)
        for button in (ok, cancel):
            assert button.get_can_focus() and button.get_sensitive()
            button.grab_focus()
            _pump(GLib)
            assert window.window.get_focus() is button
            # The sheet scrolls inside itself, so the buttons stay inside the window.
            _ok, y = button.translate_coordinates(window.window, 0, 0)
            assert 0 <= y and y + button.get_allocated_height() <= window.window.get_allocated_height()
    finally:
        window.window.destroy()


# ---- natural widths, German fit -------------------------------------------

def test_dropdowns_keep_natural_width_and_stacked_commands_sit_side_by_side(
        monkeypatch, tmp_path):
    Gtk, _Gdk, GLib, window = _open(monkeypatch, tmp_path, "input", "de_DE.UTF-8")
    try:
        window.window.resize(960, 738)
        _pump(GLib, 300)
        tab_width = window._luna_sheet["tabs"]["keyboard"].get_allocated_width()
        combos = [w for w in _walk(window.content, Gtk) if isinstance(w, Gtk.ComboBox)]
        assert combos
        for combo in combos:
            assert combo.get_halign() == Gtk.Align.START
            assert cpl.COMBO_MIN_WIDTH <= combo.get_allocated_width() <= tab_width // 2
        flows = [w for w in _walk(window.content, Gtk)
                 if isinstance(w, Gtk.FlowBox) and w.get_style_context().has_class("luna-button-flow")]
        assert flows, "the two touch commands share one wrapping row"
        for flow in flows:
            for child in flow.get_children():
                assert not child.get_can_focus()  # one Tab stop per button
    finally:
        window.window.destroy()


def test_task_pane_has_one_width_in_english_and_german(monkeypatch, tmp_path):
    widths = {}
    for lang in ("en_US.UTF-8", "de_DE.UTF-8"):
        Gtk, _Gdk, GLib, window = _open(monkeypatch, tmp_path, "power", lang)
        try:
            window.window.resize(960, 738)
            _pump(GLib, 300)
            scroller = window.nav_buttons["power"].get_ancestor(Gtk.ScrolledWindow)
            widths[lang] = scroller.get_allocated_width()
        finally:
            window.window.destroy()
    assert widths["en_US.UTF-8"] == widths["de_DE.UTF-8"] == 216, widths


def test_german_view_switch_caption_wraps_and_keeps_its_translation(monkeypatch, tmp_path):
    Gtk, _Gdk, GLib, window = _open(monkeypatch, tmp_path, "power", "de_DE.UTF-8")
    try:
        label = window.luna_view_switch.get_child()
        assert label.get_label() == "Zur klassischen Ansicht wechseln"
        assert label.get_line_wrap()
        window.show_home()  # set_label rebuilds the child; the wrap must survive
        window.luna_view_switch.clicked()
        _pump(GLib)
        label = window.luna_view_switch.get_child()
        assert label.get_line_wrap() and label.get_label() == "Zur Kategorieansicht wechseln"
    finally:
        window.window.destroy()


def test_long_german_commit_label_wraps_instead_of_widening_the_window(monkeypatch, tmp_path):
    Gtk, _Gdk, GLib, window = _open(monkeypatch, tmp_path, "power", "de_DE.UTF-8")
    try:
        _pump(GLib, 300)
        commit = _sheet_buttons(window, Gtk)[2]
        assert commit.get_label().replace("_", "") == "Energieoptionen speichern & anwenden"
        assert commit.get_child().get_line_wrap()
        # The window may not need more than 700 px even with this label.
        assert window.window.get_preferred_width()[0] <= 700
    finally:
        window.window.destroy()


def test_plain_window_has_no_property_sheet_or_group_boxes(monkeypatch, tmp_path):
    Gtk, Gdk, GLib = _gtk()
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    window = settings.RiceSpiceWindow(Gtk, Gdk, GLib, page="power", luna=False)
    try:
        _pump(GLib)
        assert window._luna_sheet is None
        # A FlowBox is fine: standalone buttons are grouped into a command strip.
        assert not [w for w in _walk(window.content, Gtk)
                    if isinstance(w, (Gtk.Notebook, Gtk.Frame))]
    finally:
        window.window.destroy()
