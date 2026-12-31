"""The Input page, drawn the way each rice would draw it.

* Meridian: a centred segmented control, sliders and switches as rows of one card.
* Cobalt (Windows 10): no tabs, one sidebar page per device, controls under their caption.
* Phantom: interlocking slanted, numbered cut-outs.
* Luna: the tabs of an XP property sheet (``luna_control_panel``).
"""
from __future__ import annotations

from typing import Any

from . import input_tabs, luna_control_panel, phantom_settings_view, system_switches_view
from .ui_catalog import translate as _

# Captions at the ends of a slider. The delay runs from long to short, so "right" is quicker.
_ENDS = {"repeat_delay": ("Long", "Short")}


def draw_phantom_tab(button, cr) -> bool:
    """A slice of a slanted strip; the chosen one is red, taller and carries a star."""
    from gi.repository import Gtk
    w, h = float(button.get_allocated_width()), float(button.get_allocated_height())
    state, on = button.get_state_flags(), button.get_active()
    hot = bool(state & Gtk.StateFlags.PRELIGHT)
    top, foot = (1, h - 5) if on else (8, h - 9)
    tilt = -2 if on else (button.input_index % 3) - 1
    body = [(13, top + 2), (w - 2, top - min(tilt, 0)), (w - 15, foot), (1, foot + min(tilt, 0))]
    shape = phantom_settings_view._shape
    ink, paper, red = (phantom_settings_view.INK, phantom_settings_view.PAPER,
                       phantom_settings_view.RED)
    if on or hot:
        shape(cr, [(x + 4, y + 4) for x, y in body], paper if on else red)
    shape(cr, body, red if on else ink, paper if on or hot else (0.55, 0.55, 0.62),
          3.0 if on else 2.0)
    if button.has_visible_focus():
        shape(cr, [(18, top + 6), (w - 9, top + 5), (w - 20, foot - 4), (8, foot - 4)],
              None, paper, 1.0)
    return False


class InputSettingsView:
    """Mixin of the Settings window."""

    # ---- which part is open ------------------------------------------------

    def _input_target(self, name: str) -> str:
        """The page for a deep link ("mouse", "controller"); remembers the part it means.

        "keybinds" stays a page where the rice has one (Luna, the plain view).
        """
        if self.win10:
            if name == input_tabs.PAGE:  # re-rendered after a change
                return next(page for page in input_tabs.WIN10_PAGES
                            if input_tabs.LINKS[page] == self._input_tab)
            name = "touchpad" if name == "trackpad" else name
            if name in input_tabs.WIN10_PAGES:
                self._input_tab = input_tabs.LINKS[name]
            return name
        tab = input_tabs.LINKS.get(name)
        if tab is None or (name == "keybinds" and not self._input_has_shortcuts()):
            return name
        self._set_input_tab(tab)
        return input_tabs.PAGE

    def _input_has_shortcuts(self) -> bool:
        return self.cards or self.phantom

    def _set_input_tab(self, tab: str) -> None:
        self._input_tab = tab
        if self.luna and tab != "shortcuts":
            self._luna_sheet_tabs[input_tabs.PAGE] = luna_control_panel.tab_index(
                input_tabs.PAGE, tab)

    def _input_tab_from_search(self, query: str) -> None:
        """A search for "controller" opens the page on that part."""
        tab = input_tabs.tab_for(query)
        if tab is not None and (tab != "shortcuts" or self._input_has_shortcuts()):
            self._set_input_tab(tab)

    # ---- the page ----------------------------------------------------------

    def _input_page(self) -> None:
        if self.luna:  # one property sheet with all tabs
            self._preferences(input_tabs.PAGE)
            self._input_layout_link()
            return
        if self.meridian:
            self._input_segments()
        elif self.phantom:
            self._input_cutouts()
        elif not self.win10:
            self._input_plain_tabs()
        tab = self._input_tab
        if tab == "controller":
            self._controller_section()
        elif tab == "touch":
            self._touch_section()
        elif tab == "shortcuts":
            if self.meridian:
                self._meridian_shortcuts()
            elif self.win10:
                self._win10_shortcuts()
            else:
                self._keybinds()
        else:
            self._preferences(input_tabs.PAGE)
            if tab == "touchpad":
                system_switches_view.gestures_section(self)
            if tab == "keyboard":
                if self.meridian:
                    self._meridian_modifier_keys()
                self._input_layout_link()

    def _input_layout_link(self) -> None:
        if self.win10:
            self._text("Related settings", css="ricespice-section")
        button = self._button("Change the keyboard layout…", lambda: self.show_page("region"))
        if self.win10:
            button.get_style_context().add_class("win10-link")

    def _input_choices(self, make) -> Any:
        """A row of radio buttons, so arrow keys and screen readers work in every rice."""
        Gtk = self.Gtk
        strip = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        strip.get_style_context().add_class("ricespice-tabs")
        strip.get_accessible().set_name(_(input_tabs.TITLE))
        group = None
        for index, (key, title) in enumerate(input_tabs.TABS):
            if key == "shortcuts" and not self._input_has_shortcuts():
                continue  # a page of its own in the plain view
            button = Gtk.RadioButton.new_from_widget(group)
            group = group or button
            button.set_mode(False)
            button.input_index = index
            button.set_active(key == self._input_tab)
            button.get_accessible().set_name(_(title))
            make(button, index, _(title))

            def chosen(widget, key=key):
                if widget.get_active() and key != self._input_tab:
                    self._set_input_tab(key)
                    self.show_page(input_tabs.PAGE)

            button.connect("toggled", chosen)
            strip.pack_start(button, False, False, 0)
        self.content.pack_start(strip, False, False, 0)
        return strip

    def _input_plain_tabs(self) -> None:
        def make(button, _index, title):
            button.set_label(title)
            if button.get_active():
                button.get_style_context().add_class("suggested-action")
        self._input_choices(make).set_spacing(4)

    def _input_segments(self) -> None:
        def make(button, _index, title):
            button.set_label(title)
        strip = self._input_choices(make)
        strip.get_style_context().add_class("meridian-segments")
        strip.set_halign(self.Gtk.Align.CENTER)

    def _input_cutouts(self) -> None:
        def make(button, index, title):
            row = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=6)
            number = self.Gtk.Label(label=f"{index + 1:02d}")
            number.get_style_context().add_class("phantom-tab-number")
            row.pack_start(number, False, False, 0)
            row.pack_start(self.Gtk.Label(label=title.upper()), False, False, 0)
            button.add(row)
            button.get_style_context().add_class("phantom-tab")
            button.connect("draw", draw_phantom_tab)
        strip = self._input_choices(make)
        strip.get_style_context().add_class("phantom-banner")  # stays above the cards

    # ---- sliders and switches (Meridian, Cobalt) ---------------------------

    def _input_dials_begin(self) -> None:
        self._input_card = self._meridian_card() if self.meridian else None

    def _input_dial(self, key: str, caption: str, choices, value, *, missing: bool) -> Any:
        """A control with ``input_value()``: the chosen value, unchanged until it is moved."""
        Gtk = self.Gtk
        hint = ("No TrackPoint is connected right now; this speed cannot be applied."
                if missing else None)
        if choices == (False, True):
            control = Gtk.Switch()
            control.set_active(bool(value))
            control.input_value = control.get_active
            holder = control
            if self.win10:
                holder = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
                state = Gtk.Label(label=_("On" if value else "Off"))
                control.connect("notify::active", lambda widget, _p: state.set_text(
                    _("On" if widget.get_active() else "Off")))
                holder.pack_start(control, False, False, 0)
                holder.pack_start(state, False, False, 0)
        else:
            steps = tuple(choices)[::-1] if key == "repeat_delay" else tuple(choices)
            nearest = min(range(len(steps)), key=lambda index: abs(steps[index] - value))
            control = Gtk.Scale.new_with_range(
                Gtk.Orientation.HORIZONTAL, 0, len(steps) - 1, 1)
            control.set_draw_value(False)
            control.set_round_digits(0)
            control.set_size_request(230 if self.meridian else 300, -1)
            if self.meridian:
                for index in range(len(steps)):
                    control.add_mark(index, Gtk.PositionType.BOTTOM, None)
            control.set_value(nearest)
            control.input_value = lambda: (
                value if round(control.get_value()) == nearest
                else steps[round(control.get_value())])
            holder = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            for index, end in enumerate(_ENDS.get(key, ("Slow", "Fast"))):
                label = Gtk.Label(label=_(end))
                label.get_style_context().add_class("meridian-row-value")
                holder.pack_start(label, False, False, 0)
                if index == 0:
                    holder.pack_start(control, False, False, 0)
        control.get_accessible().set_name(_(caption))
        holder.set_sensitive(not missing)
        if self.meridian:
            self._meridian_row(self._input_card, caption, holder, subtitle=hint)
            return control
        # Windows 10: the caption, below it the control, both on the left edge.
        block = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        block.get_style_context().add_class("ricespice-tabs")
        block.set_margin_bottom(10)
        block.pack_start(Gtk.Label(label=_(caption), xalign=0), False, False, 0)
        holder.set_halign(Gtk.Align.START)
        block.pack_start(holder, False, False, 0)
        if hint:
            block.pack_start(self._label(hint, css="ricespice-note"), False, False, 0)
        self.content.pack_start(block, False, False, 0)
        return control
