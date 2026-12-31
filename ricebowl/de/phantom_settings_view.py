"""Phantom layout of the RiceSpice pages: cut-paper cards in two columns.

Every page fills ``self.content`` with plain widgets, partly only after a system
query has answered. ``_phantom_layout`` runs after each of those steps and turns
the widgets that are not laid out yet into cards; no page needs its own code.
"""
from __future__ import annotations

from typing import Any

from .ui_catalog import translate as _

INK, PAPER, RED = (0.04, 0.04, 0.05), (1.0, 1.0, 1.0), (0.85, 0.02, 0.09)
COLUMN = 372  # px; two of them fit beside the navigation at the default width
OWN = ("phantom-item-row", "phantom-line", "phantom-columns", "phantom-card")


def _shape(cr, points, fill=None, stroke=None, width=3.0) -> None:
    cr.new_path()
    for point in points:
        cr.line_to(*point)
    cr.close_path()
    if fill:
        cr.set_source_rgb(*fill)
        cr.fill_preserve()
    if stroke:
        cr.set_line_width(width)
        cr.set_source_rgb(*stroke)
        cr.stroke_preserve()
    cr.new_path()


def _size(widget) -> tuple[float, float]:
    alloc = widget.get_allocation()
    return float(alloc.width), float(alloc.height)


def draw_card(card, cr) -> bool:
    """Black paper with an uneven white cut edge on a red one."""
    w, h = _size(card)
    a, b = card.phantom_cut
    edge = [(3, 12 + a), (w - 9, 9 - a), (w - 13 + b, h - 11), (5 + b, h - 9 - a)]
    _shape(cr, [(x + 6, y + 6) for x, y in edge], RED)
    _shape(cr, edge, INK, PAPER, 3.0)
    return False


def draw_tag(label, cr) -> bool:
    w, h = _size(label)
    _shape(cr, [(9, 3), (w, 0), (w - 9, h - 3), (0, h)], PAPER, INK, 3.0)
    return False


def draw_button(button, cr) -> bool:
    from gi.repository import Gtk
    w, h = _size(button)
    state, style = button.get_state_flags(), button.get_style_context()
    off = bool(state & Gtk.StateFlags.INSENSITIVE)
    hot = not off and bool(state & (Gtk.StateFlags.PRELIGHT | Gtk.StateFlags.ACTIVE))
    main = style.has_class("ricespice-action") or style.has_class("suggested-action")
    body = [(10, 2), (w - 4, 1), (w - 13, h - 5), (1, h - 4)]
    if not off:
        _shape(cr, [(x + 3, y + 3) for x, y in body], PAPER if hot else RED)
    _shape(cr, body, RED if (hot or main) and not off else INK,
           (0.35, 0.35, 0.4) if off else PAPER, 2.0)
    if button.has_visible_focus():
        _shape(cr, [(14, 6), (w - 9, 5), (w - 16, h - 9), (7, h - 8)], None, PAPER, 1.0)
    return False


class PhantomSettingsView:
    """Mixin of the Settings window."""

    def _phantom_has(self, widget, *classes: str) -> bool:
        style = widget.get_style_context()
        return any(style.has_class(name) for name in classes)

    def _phantom_box(self, css: str, *, vertical: bool = False, spacing: int = 10) -> Any:
        Gtk = self.Gtk
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL if vertical
                      else Gtk.Orientation.HORIZONTAL, spacing=spacing)
        box.get_style_context().add_class(css)
        return box

    def _phantom_layout(self) -> None:
        content = self.content
        self._phantom_drop_empty(content)
        loose = [child for child in content.get_children()
                 if not self._phantom_has(child, "phantom-done")]
        if not loose:
            return
        for child in loose:
            child.get_style_context().add_class("phantom-done")
        late = len(loose) < len(content.get_children())
        cards = []
        for head, items in self._phantom_groups(
                [child for child in loose if not self._phantom_has(child, "phantom-banner")], late):
            if late and head is not None and not items:
                head.destroy()  # nothing to report under this title
                continue
            for item in ([head] if head is not None else []) + items:
                if item.get_parent() is not None:
                    item.get_parent().remove(item)
            card = self._phantom_card(head, items)
            card.get_style_context().add_class("phantom-done")
            content.pack_start(card, False, False, 0)
            card.show_all()
            cards.append(card)
        # Small neighbours share the width, larger ones keep a line of their own.
        run: list = []
        for card in cards + [None]:
            if card is not None and getattr(card, "phantom_titled", False) \
                    and card.get_preferred_width()[0] <= COLUMN \
                    and card.get_preferred_height_for_width(COLUMN)[1] <= 560:
                run.append(card)
                continue
            if len(run) > 1:
                self._phantom_columns(run)
            run = []

    def _phantom_keybinds(self) -> None:
        """The keys of the running rice, then the user's own ones."""
        from . import ten_hotkeys, window_chrome, window_tiles
        Gtk = self.Gtk
        self._text("Shortcuts of this rice", css="ricespice-section")
        grid = Gtk.Grid(column_spacing=26, row_spacing=6)
        grid.set_column_homogeneous(True)
        rows: dict[str, list[str]] = {}
        for key, _action, command, _release in window_chrome.phantom_keybinds():
            label = ten_hotkeys.label_of(command)
            keys = ten_hotkeys.readable_keys(key)
            if keys not in rows.setdefault(label, []):
                rows[label].append(keys)
        for index, (label, keys) in enumerate(rows.items()):
            line = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            name = Gtk.Label(label=_(label), xalign=0.0)
            name.get_style_context().add_class("phantom-row-label")
            line.pack_start(name, True, True, 0)
            line.pack_end(Gtk.Label(label=" / ".join(keys), xalign=1.0), False, False, 0)
            grid.attach(line, index % 2, index // 2, 1, 1)
        self.content.pack_start(grid, False, False, 0)
        self._text(window_tiles.HINT, css="ricespice-note")
        self._text("Custom Shortcuts", css="ricespice-section")
        self._custom_shortcuts(self.content, "phantom")

    def _phantom_drop_empty(self, box) -> None:
        """Forget wrappers whose widgets a page has destroyed meanwhile."""
        for child in box.get_children():
            if isinstance(child, self.Gtk.Box) and self._phantom_has(child, *OWN):
                self._phantom_drop_empty(child)
                if not child.get_children():
                    child.destroy()

    def _phantom_groups(self, widgets: list, late: bool) -> list:
        """(heading, widgets) pairs; one-choice sections become rows of one card."""
        combo = self.Gtk.ComboBox
        groups: list = []
        for widget in widgets:
            if self._phantom_has(widget, "ricespice-section", "meridian-group-title"):
                groups.append((widget, []))
            else:
                if not groups:
                    groups.append((None, []))
                groups[-1][1].append(widget)
        if late and self.page == "power" and len(groups) > 1 and groups[0][0] is None:
            battery = groups.pop(0)[1]  # the charge belongs to the energy profile below it
            groups[0][1][:0] = battery
        merged: list = []
        for index, (head, items) in enumerate(groups):
            single = head is not None and bool(items) and isinstance(items[0], combo)
            following = groups[index + 1][1] if index + 1 < len(groups) else []
            before = merged[-1][1] if merged else None
            if single and before is not None and (
                    not before or getattr(before[-1], "phantom_choice", False)):
                before.extend([head, *items])
            elif single and following and isinstance(following[0], combo):
                merged.append((None, [head, *items]))
            else:
                merged.append((head, items))
            # A card stays open for more rows only while its last widget is a choice.
            tail = merged[-1][1][-2:]
            if tail and (isinstance(tail[-1], combo)
                         or single and len(tail) == 2 and isinstance(tail[0], combo)):
                tail[-1].phantom_choice = True
        return merged

    def _phantom_card(self, head, items: list) -> Any:
        Gtk = self.Gtk
        if head is None and items and all(isinstance(item, Gtk.Button) for item in items):
            bar = self._phantom_box("phantom-line")
            for button in items:
                self._phantom_dress(button)
                bar.pack_end(button, False, False, 0)
            return bar
        card = self._phantom_box("phantom-card", vertical=True)
        text = head.get_text().strip() if head is not None else ""
        card.phantom_cut = (len(text) % 3 - 1) * 2.5, (len(text) % 4) * 1.5
        card.phantom_titled = head is not None
        card.connect("draw", draw_card)
        if head is not None:
            head.set_text(f"[ {text.upper()} ]")
            head.set_halign(Gtk.Align.START)
            head.set_line_wrap(False)
            head.set_ellipsize(3)  # Pango.EllipsizeMode.END: a long title never widens the page
            head.set_selectable(False)
            style = head.get_style_context()
            style.remove_class("ricespice-section")
            style.remove_class("meridian-group-title")
            style.add_class("phantom-tag")
            head.connect("draw", draw_tag)
            card.pack_start(head, False, False, 0)
        self._phantom_rows(card, items)
        self._phantom_dress(card)
        return card

    def _phantom_rows(self, card, items: list) -> None:
        """Put caption, choice and its button on one line instead of three."""
        Gtk = self.Gtk
        index = 0

        def take_buttons(limit: int) -> list:
            nonlocal index
            taken: list = []
            while index < len(items) and len(taken) < limit and isinstance(items[index], Gtk.Button) \
                    and not isinstance(items[index], Gtk.CheckButton):
                taken.append(items[index])
                index += 1
            return taken

        def button_of_choice() -> list:
            """The button acting on a choice; a run of plain buttons is its own strip."""
            lone = not any(isinstance(item, Gtk.Button) for item in items[index + 1:index + 2])
            return take_buttons(1) if lone or index < len(items) and self._phantom_has(
                items[index], "suggested-action") else []

        while index < len(items):
            item = items[index]
            index += 1
            after = items[index] if index < len(items) else None
            is_text = isinstance(item, Gtk.Label)
            short = is_text and len(item.get_text()) <= 60 and "\n" not in item.get_text()
            if short and isinstance(after, Gtk.ComboBox):
                index += 1
                row = self._phantom_box("phantom-item-row")
                item.set_text(item.get_text().rstrip(":"))
                self._phantom_caption(item)
                row.pack_start(item, True, True, 0)
                for button in button_of_choice():
                    row.pack_end(button, False, False, 0)
                after.set_size_request(150, -1)
                row.pack_end(after, False, True, 0)
            elif isinstance(item, Gtk.ComboBox):
                row = self._phantom_box("phantom-line")
                row.pack_start(item, True, True, 0)
                for button in button_of_choice():
                    row.pack_start(button, False, False, 0)
            elif is_text and not self._phantom_has(item, "ricespice-note", "ricespice-desc") \
                    and isinstance(after, Gtk.Button) and not isinstance(after, Gtk.CheckButton):
                row = self._phantom_box("phantom-item-row")
                self._phantom_caption(item)
                row.pack_start(item, True, True, 0)
                for button in take_buttons(2):
                    row.pack_start(button, False, False, 0)
            elif isinstance(item, Gtk.Button) and not isinstance(item, Gtk.CheckButton):
                index -= 1
                row = self._phantom_box("phantom-line")
                room = 330 if card.phantom_titled and len(items) < 9 else 640
                while button := next(iter(take_buttons(1)), None):
                    # A loose button does not know the rice font yet, so its text decides.
                    room -= 56 + 6.2 * len(button.get_label() or "")
                    if room < 0 and row.get_children():
                        index -= 1  # the rest starts the next line
                        break
                    row.pack_start(button, False, False, 0)
            else:
                row = item
                if isinstance(item, Gtk.Box) and item.get_orientation() == Gtk.Orientation.HORIZONTAL:
                    row.get_style_context().add_class("phantom-item-row")
                    for child in item.get_children()[:1]:
                        if isinstance(child, Gtk.Label):
                            child.get_style_context().add_class("phantom-row-label")
                row.get_style_context().remove_class("ricespice-card")
            card.pack_start(row, False, False, 0)

    def _phantom_caption(self, label) -> None:
        style = label.get_style_context()
        for name in ("ricespice-section", "ricespice-note"):
            style.remove_class(name)
        style.add_class("phantom-row-label")
        label.set_xalign(0.0)
        label.set_line_wrap(True)

    def _phantom_columns(self, cards: list) -> None:
        columns = self._phantom_box("phantom-columns", spacing=14)
        columns.set_homogeneous(True)
        sides = [self._phantom_box("phantom-columns", vertical=True, spacing=8) for _ in range(2)]
        heights = [0, 0]
        position = self.content.get_children().index(cards[0])
        for side in sides:
            side.set_valign(self.Gtk.Align.START)
            columns.pack_start(side, True, True, 0)
        for card in cards:
            target = heights.index(min(heights))
            heights[target] += card.get_preferred_height_for_width(COLUMN)[1] + 8
            self.content.remove(card)
            sides[target].pack_start(card, False, False, 0)
        columns.get_style_context().add_class("phantom-done")
        self.content.pack_start(columns, False, False, 0)
        self.content.reorder_child(columns, position)

    def _phantom_dress(self, widget) -> None:
        """Give buttons their slanted cut, sliders a star, long choices an ellipsis."""
        Gtk = self.Gtk
        style = widget.get_style_context()
        if style.has_class("phantom-dressed"):
            return
        if isinstance(widget, Gtk.ComboBox):
            style.add_class("phantom-dressed")
            for cell in widget.get_cells():
                if isinstance(cell, Gtk.CellRendererText):
                    cell.set_property("ellipsize", 3)
            return
        if isinstance(widget, Gtk.Button):
            if widget.get_label() and not isinstance(widget, Gtk.ToggleButton):
                style.add_class("phantom-dressed")
                style.add_class("phantom-cut")
                widget.set_valign(Gtk.Align.CENTER)
                widget.connect("draw", draw_button)
            return
        if isinstance(widget, Gtk.Scale):
            style.add_class("phantom-dressed")
            widget.connect_after("draw", self._phantom_draw_knob)
            return
        if isinstance(widget, Gtk.Container):
            for child in widget.get_children():
                self._phantom_dress(child)

    def _phantom_draw_knob(self, scale, cr) -> bool:
        start, end = scale.get_slider_range()
        rect = scale.get_range_rect()
        x, y = (start + end) / 2.0, rect.y + rect.height / 2.0
        self._phantom_star(cr, x, y, 13.0, 5.6)
        cr.set_source_rgb(*RED)
        cr.fill_preserve()
        cr.set_line_width(2.0)
        cr.set_source_rgb(*PAPER)
        cr.stroke()
        return False
