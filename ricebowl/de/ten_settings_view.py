"""Windows 10 layout of the settings window: category home, per-category sidebar, own pages.

The pages themselves are the shared ones in ``settings.py``; this mixin only adds
the navigation around them and the pages that exist for the Windows 10 rice alone.
"""
from __future__ import annotations

import os
from typing import Any

from . import ten_appearance, ten_hotkeys, ten_settings
from .ui_catalog import translate as _


class Win10SettingsView:
    WIN10_PANE_WIDTH = 720  # outer width of a page column, padding included

    # ---- sidebar ---------------------------------------------------------

    def _win10_build_nav_header(self, navigation: Any) -> None:
        Gtk = self.Gtk
        self._win10_history: list[str] = []
        top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        back = Gtk.Button()
        back.add(Gtk.Image.new_from_icon_name("go-previous-symbolic", Gtk.IconSize.MENU))
        back.set_tooltip_text(_("Back"))
        back.get_accessible().set_name(_("Back"))
        back.connect("clicked", lambda _b: self._win10_go_back())
        top_row.pack_start(back, False, False, 0)
        home = self._win10_icon_button("go-home-symbolic", "Home")
        home.connect("clicked", lambda _b: self.show_home())
        top_row.pack_start(home, True, True, 0)
        navigation.pack_start(top_row, False, False, 0)
        self._win10_nav_search = self._win10_search_entry()
        self._win10_nav_search.get_style_context().add_class("win10-nav-search")
        self._win10_nav_search.connect("changed", self._win10_nav_search_changed)
        navigation.pack_start(self._win10_nav_search, False, False, 0)
        self._win10_nav_category = Gtk.Label(xalign=0)
        self._win10_nav_category.get_style_context().add_class("win10-nav-category")
        navigation.pack_start(self._win10_nav_category, False, False, 0)

    def _win10_go_back(self) -> None:
        history = getattr(self, "_win10_history", [])
        if history:
            prev = history.pop()
            if prev == "home":
                self.show_home()
            else:
                self.show_page(prev)
        else:
            self.show_home()

    def _win10_icon_button(self, icon: str, title: str, *, toggle: bool = False) -> Any:
        Gtk = self.Gtk
        button = Gtk.ToggleButton() if toggle else Gtk.Button()
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        row.pack_start(Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.MENU), False, False, 0)
        label = Gtk.Label(label=_(title), xalign=0)
        label.set_line_wrap(True)
        label.set_max_width_chars(22)
        row.pack_start(label, True, True, 0)
        button.add(row)
        button.get_accessible().set_name(_(title))
        return button

    def _win10_nav_button(self, key: str, title: str) -> Any:
        return self._win10_icon_button(ten_settings.PAGE_ICONS[key], title, toggle=True)

    def _win10_sync_nav(self, page: str) -> None:
        """The sidebar lists only the open category; the home page has none."""
        scroll = getattr(self, "_win10_nav_scroll", None)
        if scroll is None:
            return
        category = ten_settings.category_for_page(page)
        scroll.set_visible(category is not None)
        if category is None:
            return
        self._win10_nav_category.set_text(_(category.title))
        for key, button in self.nav_buttons.items():
            listed = key in category.pages
            button.set_no_show_all(not listed)
            if listed:
                button.show_all()  # its icon and title were skipped while it was hidden
            else:
                button.hide()

    # ---- home and search -------------------------------------------------

    def _win10_search_entry(self) -> Any:
        entry = self.Gtk.SearchEntry()
        entry.set_placeholder_text(_("Find a setting"))
        entry.get_accessible().set_name(_("Find a setting"))
        entry.connect("activate", self._win10_search_activate)
        return entry

    def _win10_search_activate(self, entry: Any) -> None:
        matches = ten_settings.search_pages(entry.get_text())
        if matches:
            self.show_page(matches[0])

    def _win10_nav_search_changed(self, entry: Any) -> None:
        # Typing beside an open page continues in the home page's larger field.
        text = entry.get_text()
        if text.strip():
            entry.set_text("")
            self._win10_home(text)

    def _win10_home(self, query: str = "") -> None:
        Gtk = self.Gtk
        self._begin_view("home")
        self._win10_sync_nav("home")
        self._state("")
        self.window.set_title(_("Settings"))
        title = Gtk.Label(label=_("Settings"))
        title.get_style_context().add_class("win10-home-title")
        self.content.pack_start(title, False, False, 0)
        search = self._win10_search_entry()
        search.set_size_request(330, -1)
        search.set_halign(Gtk.Align.CENTER)
        search.set_text(query)
        self.content.pack_start(search, False, False, 4)
        results = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.content.pack_start(results, False, False, 10)

        def fill(text: str) -> None:
            for child in results.get_children():
                child.destroy()
            if text.strip():
                self._win10_fill_results(results, ten_settings.search_pages(text))
            else:
                self._win10_fill_categories(results)
            results.show_all()

        # The field stays in place while typing; only the results change.
        search.connect("changed", lambda entry: fill(entry.get_text()))
        fill(query)
        self._show_content()
        search.grab_focus()
        search.set_position(-1)

    def _win10_fill_categories(self, box: Any) -> None:
        Gtk = self.Gtk
        flow = Gtk.FlowBox()
        flow.set_selection_mode(Gtk.SelectionMode.NONE)
        flow.set_homogeneous(True)
        flow.set_min_children_per_line(1)
        flow.set_max_children_per_line(3)
        flow.set_column_spacing(8)
        flow.set_row_spacing(8)
        flow.set_halign(Gtk.Align.CENTER)
        for category in ten_settings.WIN10_CATEGORIES:
            tile = Gtk.Button()
            tile.get_style_context().add_class("win10-home-tile")
            tile.get_accessible().set_name(_(category.title))
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
            image = Gtk.Image.new_from_icon_name(category.icon_name, Gtk.IconSize.DND)
            image.set_pixel_size(32)
            image.set_valign(Gtk.Align.START)
            row.pack_start(image, False, False, 0)
            text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            for value, css in ((category.title, "win10-tile-title"),
                               (category.subtitle, "win10-tile-sub")):
                label = Gtk.Label(label=_(value), xalign=0)
                label.set_line_wrap(True)
                label.set_max_width_chars(24)
                label.get_style_context().add_class(css)
                text.pack_start(label, False, False, 0)
            row.pack_start(text, True, True, 0)
            tile.add(row)
            tile.connect("clicked", lambda _b, page=category.pages[0]: self.show_page(page))
            flow.add(tile)
        for child in flow.get_children():
            child.set_can_focus(False)  # Tab goes to the tile, not to its wrapper first.
        box.pack_start(flow, False, False, 0)

    def _win10_fill_results(self, box: Any, pages: list[str]) -> None:
        Gtk = self.Gtk
        if not pages:
            label = Gtk.Label(label=_("No matching settings."))
            label.get_style_context().add_class("ricespice-note")
            box.pack_start(label, False, False, 8)
            return
        titles = {key: title for key, title, _description in ten_settings.WIN10_SECTIONS}
        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        column.set_halign(Gtk.Align.CENTER)
        column.set_size_request(330, -1)
        for key in pages:
            button = self._win10_icon_button(ten_settings.PAGE_ICONS[key], titles[key])
            button.connect("clicked", lambda _b, page=key: self.show_page(page))
            column.pack_start(button, False, False, 0)
        box.pack_start(column, False, False, 0)

    # ---- pages -----------------------------------------------------------

    def _win10_page_header(self, name: str, title: str) -> None:
        self._win10_sync_nav(name)
        self._state("")
        self.window.set_title(_("Settings") + " – " + _(title))
        self._text(title, css="ricespice-title")

    def _win10_fit_content(self, viewport: Any, _allocation: Any) -> None:
        """Pages are a left-aligned column; GTK 3 has no maximum width, so pad the right side."""
        spare = viewport.get_allocated_width() - self.WIN10_PANE_WIDTH
        margin = max(0, spare) if self.page != "home" else 0
        if getattr(self, "_win10_margin", None) == margin:
            return
        self._win10_margin = margin
        provider = getattr(self, "_win10_pad_provider", None)
        if provider is None:
            provider = self.Gtk.CssProvider()
            self.content.get_style_context().add_provider(
                provider, self.Gtk.STYLE_PROVIDER_PRIORITY_USER)
            self._win10_pad_provider = provider
        provider.load_from_data(
            (".ricespice-content { padding: 22px %dpx 22px 30px; }" % (30 + margin)).encode())

    def _win10_own_page(self, name: str) -> None:
        {"wallpaper": self._win10_background,
         "colors": self._win10_colors,
         "desktopicons": self._win10_desktop_icons,
         "taskbar": self._win10_taskbar,
         "keyboard": self._win10_keyboard}[name]()

    def _win10_save(self, patch: dict[str, Any]) -> bool:
        try:
            prefs = ten_settings.save_win10_prefs(patch)
        except OSError as exc:
            self._state(f"Could not save the setting: {exc}")
            return False
        self._state("")
        if {"dark_mode", "accent", "titlebar_accent"} & set(patch):
            ten_appearance.refresh(prefs, os.environ)
        if {"dark_mode", "accent"} & set(patch):
            self._win10_refresh_mako(prefs)
        self._reload_win10_css()
        return True

    def _win10_refresh_mako(self, prefs: dict[str, Any]) -> None:
        """Best-effort live reload of the session Mako toast colours."""
        import shutil
        import subprocess
        from pathlib import Path
        session_cfg = os.environ.get("RICEBOWL_DE_SESSION_CONFIG", "")
        if not session_cfg:
            return
        mako_conf = Path(session_cfg) / "mako" / "config"
        if not mako_conf.is_file():
            return
        try:
            from . import notification_prefs
            rendered = notification_prefs.render_for_session(
                None, win10_dark=bool(prefs.get("dark_mode", True))
            )
            if rendered is not None:
                mako_conf.write_text(rendered, encoding="utf-8")
                makoctl = shutil.which("makoctl")
                if makoctl:
                    subprocess.Popen(
                        [makoctl, "reload"],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
        except Exception:  # noqa: BLE001 - visual refresh must never break saving
            pass

    def _reload_win10_css(self) -> None:
        provider = getattr(self, "_win10_provider", None)
        if provider is not None:
            from .settings import CSS
            provider.load_from_data(CSS + b"\n" + ten_settings.win10_css().encode("utf-8"))

    def _win10_toggle(self, card: Any, key: str, label: str, subtitle: str | None = None) -> None:
        Gtk = self.Gtk
        active = bool(ten_settings.load_win10_prefs()[key])
        holder = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        switch = Gtk.Switch()
        switch.set_active(active)
        switch.get_accessible().set_name(_(label))
        state_lbl = Gtk.Label(label=_("On" if active else "Off"))
        state_lbl.get_style_context().add_class("meridian-row-value")

        def on_toggle(widget, _p):
            now = bool(widget.get_active())
            state_lbl.set_text(_("On" if now else "Off"))
            self._win10_save({key: now})

        switch.connect("notify::active", on_toggle)
        holder.pack_start(switch, False, False, 0)
        holder.pack_start(state_lbl, False, False, 0)
        self._meridian_row(card, label, holder, subtitle=subtitle)

    def _win10_background(self) -> None:
        self._meridian_wallpaper_grid()

    def _win10_desktop_icons(self) -> None:
        card = self._meridian_card()
        self._win10_toggle(card, "show_desktop_icons", "Show desktop icons",
                           "When off, shortcuts and files on the desktop are hidden.")
        shown = ten_settings.load_win10_prefs()["desktop_icons"]
        for action, label in ten_settings.WIN10_DESKTOP_ICONS:
            switch = self.Gtk.Switch()
            switch.set_active(isinstance(shown, list) and action in shown)
            switch.get_accessible().set_name(_(label))

            def toggled(widget, _pspec, action=action):
                prefs = ten_settings.load_win10_prefs()
                self._win10_save({"desktop_icons": ten_settings.with_desktop_icon(
                    prefs, action, bool(widget.get_active()))})

            switch.connect("notify::active", toggled)
            self._meridian_row(card, label, switch)
        self._desktop_app_shortcuts_section(
            meridian_card=self._meridian_card("App shortcuts on Desktop"))

    def _win10_colors(self) -> None:
        Gtk = self.Gtk
        prefs = ten_settings.load_win10_prefs()
        card = self._meridian_card()
        modes = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        light = Gtk.RadioButton.new_with_label_from_widget(None, _("Light"))
        dark = Gtk.RadioButton.new_with_label_from_widget(light, _("Dark"))
        dark.set_active(bool(prefs["dark_mode"]))
        dark.connect("toggled", lambda button: self._win10_save({"dark_mode": button.get_active()}))
        for button in (light, dark):
            modes.pack_start(button, False, False, 0)
        self._meridian_row(
            card, "Choose your color", modes,
            subtitle="Applies at once to the taskbar, Start, flyouts and this window.")
        accents = self._meridian_card("Accent color")
        flow = Gtk.FlowBox()
        flow.set_selection_mode(Gtk.SelectionMode.NONE)
        flow.set_min_children_per_line(8)
        flow.set_max_children_per_line(8)
        flow.set_halign(Gtk.Align.START)
        current = str(prefs["accent"]).casefold()
        for name, colour in ten_settings.WIN10_ACCENTS:
            swatch = self._win10_swatch(name, colour, colour.casefold() == current)
            swatch.connect("clicked", lambda _b, value=colour: self._win10_choose_accent(value))
            flow.add(swatch)
        for child in flow.get_children():
            child.set_can_focus(False)
        accents.pack_start(flow, False, False, 4)
        custom = Gtk.ColorButton()
        rgba = self.Gdk.RGBA()
        if rgba.parse(str(prefs["accent"])):
            custom.set_rgba(rgba)
        custom.set_title(_("Custom color"))
        custom.get_accessible().set_name(_("Custom color"))
        custom.connect("color-set", lambda button: self._win10_choose_accent(
            "#%02x%02x%02x" % tuple(round(part * 255) for part in (
                button.get_rgba().red, button.get_rgba().green, button.get_rgba().blue))))
        self._meridian_row(accents, "Custom color", custom)
        surfaces = self._meridian_card("Show accent color on the following surfaces")
        self._win10_toggle(surfaces, "titlebar_accent", "Title bars and window borders")

    def _win10_choose_accent(self, colour: str) -> None:
        if self._win10_save({"accent": colour}):
            self.show_page("colors")

    def _win10_swatch(self, name: str, colour: str, chosen: bool) -> Any:
        Gtk = self.Gtk
        swatch = Gtk.Button()
        if chosen:
            swatch.add(Gtk.Image.new_from_icon_name("object-select-symbolic", Gtk.IconSize.MENU))
        swatch.set_size_request(44, 44)
        swatch.set_tooltip_text(_(name))
        swatch.get_accessible().set_name(_(name) + (", " + _("selected") if chosen else ""))
        provider = Gtk.CssProvider()
        ink = max(("#ffffff", "#000000"), key=lambda value: ten_settings.contrast(value, colour))
        provider.load_from_data(
            (f"button {{ background-image: none; background-color: {colour}; color: {ink}; "
             "border-radius: 0; padding: 0; }").encode())
        swatch.get_style_context().add_provider(provider, Gtk.STYLE_PROVIDER_PRIORITY_USER)
        return swatch

    def _win10_taskbar(self) -> None:
        card = self._meridian_card()
        self._win10_toggle(card, "search_bar_mode", "Show the search box",
                           "When off, the taskbar shows a search icon.")
        self._win10_toggle(card, "taskbar_labels", "Show labels on taskbar buttons",
                           "When off, open windows are shown as icons only.")
        self._text("Right-click a taskbar button to pin an app to the taskbar or unpin it.",
                   css="ricespice-note")

    def _win10_keyboard(self) -> None:
        links = self._meridian_card()
        button = self.Gtk.Button(label=_("Layout and key repeat"))
        button.get_style_context().add_class("win10-link")
        button.set_halign(self.Gtk.Align.START)
        button.connect("clicked", lambda _b: self.show_page("trackpad"))
        links.pack_start(button, False, False, 0)
        card = self._meridian_card("Shortcuts of this rice")
        for label, keys in ten_hotkeys.shortcut_list():
            value = self.Gtk.Label(label=keys)
            value.get_style_context().add_class("meridian-row-value")
            self._meridian_row(card, label, value)
        self._text(ten_hotkeys.window_tiles.HINT, css="ricespice-note")
        self._text("These shortcuts belong to the rice and cannot be changed here.",
                   css="ricespice-note")
        self._custom_shortcuts(self._meridian_card("Custom Shortcuts"), "win10")
        if hasattr(self, "_meridian_clipboard_history"):
            self._meridian_clipboard_history()
