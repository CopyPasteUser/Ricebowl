"""Emoji & Symbols picker for Meridian (S9.4).

The list comes from ``emoji_data`` (generated from the Unicode character names and
the installed emoji font's coverage). The picker is an on-demand GTK3 window with no
resident process. Choosing an emoji closes the window, puts the text on the Wayland
clipboard and, when ``wtype`` is available, types it into the app that had focus. If
typing is not possible the text stays on the clipboard and the user is told so.
"""
from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import tempfile
from pathlib import Path
from typing import Sequence

from . import emoji_data, preferences

RECENT_FILE = "meridian-emoji-recent.json"
RECENT_MAX = 24
SEARCH_MAX = 240
TONES = ("", "\U0001F3FB", "\U0001F3FC", "\U0001F3FD", "\U0001F3FE", "\U0001F3FF")
TONE_LABELS = ("Default", "Light", "Medium-light", "Medium", "Medium-dark", "Dark")
RECENT = -1  # pseudo category for the recent list
TAB_ICONS = ("\U0001F600", "\U0001F43B", "\U0001F34E", "\u26bd", "\U0001F697", "\U0001F4A1", "\u2764")
KAOMOJI_CAT = len(emoji_data.CATEGORIES)
SYMBOLS_CAT = KAOMOJI_CAT + 1
EXTRA_CATEGORIES: tuple[tuple[int, str, str], ...] = (
    (KAOMOJI_CAT, ";-)", "Kaomoji"),
    (SYMBOLS_CAT, "Ω", "Symbols"),
)
KAOMOJI_ROWS: tuple[tuple[str, str, int, bool], ...] = (
    (r"¯\_(ツ)_/¯", "shrug dunno kaomoji", KAOMOJI_CAT, False),
    ("(╯°□°）╯︵ ┻━┻", "table flip angry kaomoji", KAOMOJI_CAT, False),
    ("┬─┬ノ( º _ ºノ)", "put table back calm kaomoji", KAOMOJI_CAT, False),
    ("(づ｡◕‿‿◕｡)づ", "hug love kaomoji", KAOMOJI_CAT, False),
    ("(•‿•)", "smile happy kaomoji", KAOMOJI_CAT, False),
    ("(¬_¬)", "annoyed side eye kaomoji", KAOMOJI_CAT, False),
    ("(☞ﾟヮﾟ)☞", "finger guns point kaomoji", KAOMOJI_CAT, False),
    ("ಠ_ಠ", "disapproval stare kaomoji", KAOMOJI_CAT, False),
    ("(T_T)", "crying sad kaomoji", KAOMOJI_CAT, False),
    ("(^_-)", "wink kaomoji", KAOMOJI_CAT, False),
    ("(ﾉ◕ヮ◕)ﾉ*:･ﾟ✧", "sparkles excited kaomoji", KAOMOJI_CAT, False),
    ("ʕ•ᴥ•ʔ", "bear cute kaomoji", KAOMOJI_CAT, False),
    ("(ง •̀_•́)ง", "fight determined kaomoji", KAOMOJI_CAT, False),
    ("(｡♥‿♥｡)", "heart eyes love kaomoji", KAOMOJI_CAT, False),
    ("(>_<)", "oops stressed kaomoji", KAOMOJI_CAT, False),
    ("(o_O)", "confused surprised kaomoji", KAOMOJI_CAT, False),
)
SYMBOL_ROWS: tuple[tuple[str, str, int, bool], ...] = (
    ("€", "euro currency symbol", SYMBOLS_CAT, False),
    ("£", "pound sterling currency symbol", SYMBOLS_CAT, False),
    ("¥", "yen currency symbol", SYMBOLS_CAT, False),
    ("©", "copyright symbol", SYMBOLS_CAT, False),
    ("®", "registered trademark symbol", SYMBOLS_CAT, False),
    ("™", "trademark symbol", SYMBOLS_CAT, False),
    ("°", "degree symbol", SYMBOLS_CAT, False),
    ("±", "plus minus math symbol", SYMBOLS_CAT, False),
    ("×", "multiply times math symbol", SYMBOLS_CAT, False),
    ("÷", "divide math symbol", SYMBOLS_CAT, False),
    ("≠", "not equal math symbol", SYMBOLS_CAT, False),
    ("≤", "less or equal math symbol", SYMBOLS_CAT, False),
    ("≥", "greater or equal math symbol", SYMBOLS_CAT, False),
    ("≈", "approximately equal math symbol", SYMBOLS_CAT, False),
    ("∞", "infinity math symbol", SYMBOLS_CAT, False),
    ("√", "square root math symbol", SYMBOLS_CAT, False),
    ("π", "pi greek math symbol", SYMBOLS_CAT, False),
    ("Ω", "omega ohm greek symbol", SYMBOLS_CAT, False),
    ("µ", "micro mu greek symbol", SYMBOLS_CAT, False),
    ("§", "section legal symbol", SYMBOLS_CAT, False),
    ("¶", "pilcrow paragraph symbol", SYMBOLS_CAT, False),
    ("•", "bullet dot symbol", SYMBOLS_CAT, False),
    ("—", "em dash punctuation", SYMBOLS_CAT, False),
    ("–", "en dash punctuation", SYMBOLS_CAT, False),
    ("…", "ellipsis dots punctuation", SYMBOLS_CAT, False),
    ("←", "left arrow symbol", SYMBOLS_CAT, False),
    ("→", "right arrow symbol", SYMBOLS_CAT, False),
    ("↑", "up arrow symbol", SYMBOLS_CAT, False),
    ("↓", "down arrow symbol", SYMBOLS_CAT, False),
    ("↔", "left right arrow symbol", SYMBOLS_CAT, False),
    ("⇒", "double right arrow implies", SYMBOLS_CAT, False),
    ("✓", "check mark tick symbol", SYMBOLS_CAT, False),
    ("✗", "cross mark x symbol", SYMBOLS_CAT, False),
    ("★", "solid star symbol", SYMBOLS_CAT, False),
    ("☆", "hollow star symbol", SYMBOLS_CAT, False),
    ("♥", "heart suit symbol", SYMBOLS_CAT, False),
    ("♪", "music note symbol", SYMBOLS_CAT, False),
    ("⌘", "command key symbol", SYMBOLS_CAT, False),
    ("⌥", "option alt key symbol", SYMBOLS_CAT, False),
    ("⇧", "shift key symbol", SYMBOLS_CAT, False),
    ("⌃", "control key symbol", SYMBOLS_CAT, False),
)
_VS16 = "️"
EXTRA_SEQUENCES: tuple[tuple[str, str, int, bool], ...] = (
    ("🇩🇪", "flag germany deutschland", 4, False),
    ("🇦🇹", "flag austria oesterreich", 4, False),
    ("🇨🇭", "flag switzerland schweiz", 4, False),
    ("🇪🇺", "flag european union europa", 4, False),
    ("🇺🇸", "flag united states usa", 4, False),
    ("🇬🇧", "flag united kingdom uk", 4, False),
    ("🇫🇷", "flag france frankreich", 4, False),
    ("🇯🇵", "flag japan", 4, False),
    ("🏳️\u200d🌈", "rainbow flag pride", 4, False),
    ("❤️\u200d🔥", "heart on fire", 6, False),
    ("👨\u200d👩\u200d👧\u200d👦", "family parents child", 0, False),
    ("🤷\u200d♂️", "man shrugging", 0, True),
    ("🤷\u200d♀️", "woman shrugging", 0, True),
    ("🤦\u200d♂️", "man facepalming", 0, True),
    ("🤦\u200d♀️", "woman facepalming", 0, True),
    ("👨\u200d💻", "man technologist developer", 0, True),
    ("👩\u200d💻", "woman technologist developer", 0, True),
)
_ALL_EMOJI = emoji_data.EMOJI + EXTRA_SEQUENCES + KAOMOJI_ROWS + SYMBOL_ROWS
_BY_BASE = {text.replace(_VS16, ""): (text, name, cat, tone)
            for text, name, cat, tone in _ALL_EMOJI}

GERMAN_ALIASES: dict[str, tuple[str, ...]] = {
    "lachen": ("laugh", "tears of joy", "grinning"),
    "lächeln": ("smil",),
    "herz": ("heart",),
    "liebe": ("heart", "love"),
    "daumen": ("thumbs",),
    "feuer": ("fire",),
    "stern": ("star",),
    "sonne": ("sun",),
    "mond": ("moon",),
    "regen": ("rain", "cloud"),
    "schnee": ("snow",),
    "kaffee": ("coffee",),
    "bier": ("beer",),
    "pizza": ("pizza",),
    "kuchen": ("cake",),
    "auto": ("automobile", "car"),
    "flugzeug": ("airplane",),
    "haus": ("house",),
    "baum": ("tree",),
    "blume": ("blossom", "flower"),
    "hund": ("dog",),
    "katze": ("cat",),
    "musik": ("music", "note"),
    "buch": ("book",),
    "telefon": ("phone",),
    "computer": ("computer", "laptop"),
    "uhr": ("clock", "watch"),
    "geld": ("money", "dollar"),
    "geschenk": ("gift",),
    "party": ("party", "confetti"),
    "weinen": ("crying",),
    "traurig": ("sad", "disappointed", "crying"),
    "wütend": ("angry",),
    "kuss": ("kiss",),
    "danke": ("folded hands",),
    "ok": ("ok",),
    "haken": ("check",),
    "kreuz": ("cross",),
    "warnung": ("warning",),
    "blitz": ("high voltage", "lightning"),
    "erde": ("globe", "earth"),
    "flagge": ("flag",),
    "deutschland": ("germany",),
    "österreich": ("austria",),
    "schweiz": ("switzerland",),
    "europa": ("european",),
    "familie": ("family",),
    "schulterzucken": ("shrugging",),
    "facepalm": ("facepalm",),
    "entwickler": ("technologist", "developer"),
    "müde": ("tired", "sleepy"),
    "schlafen": ("sleeping",),
    "krank": ("sick", "thermometer", "mask"),
    "geist": ("ghost",),
    "roboter": ("robot",),
    "rakete": ("rocket",),
    "idee": ("light bulb",),
    "glühbirne": ("light bulb",),
    "schloss": ("lock",),
    "schlüssel": ("key",),
}


def _base(text: str) -> str:
    return text.replace(_VS16, "")


def with_tone(text: str, tone: int) -> str:
    """Apply a skin tone (0 = none) to an emoji that supports one."""
    entry = _BY_BASE.get(_base(text))
    if entry is None or not entry[3] or not 0 < tone < len(TONES):
        return text
    return _base(text) + TONES[tone]


def lookup(text: str) -> tuple[str, str, int, bool] | None:
    """The data row for a picked text (tone modifiers ignored), or None."""
    stripped = _base(text)
    for modifier in TONES[1:]:
        stripped = stripped.replace(modifier, "")
    return _BY_BASE.get(stripped)


def _word_matches(word: str, name: str) -> bool:
    if word in name or (word.endswith("e") and word[:-1] + "ing" in name):
        return True
    for key, targets in GERMAN_ALIASES.items():
        if key == word or (len(word) >= 3 and key.startswith(word)):
            if any(t in name for t in targets):
                return True
    return False


def _apply_meridian_css(Gtk, window) -> None:
    try:
        from . import meridian_appearance, recipes
        dark = meridian_appearance.prefers_dark(recipes.load("meridian"), os.environ)
        bg = "#1e232b" if dark else "#f5f7fa"
        fg = "#eef2f7" if dark else "#1c222b"
        entry_bg = "#2a313d" if dark else "#ffffff"
        border = "#3c4657" if dark else "#cfd7e2"
        css = (
            f"window {{ background-color: {bg}; color: {fg}; }}\n"
            f"entry {{ background-color: {entry_bg}; color: {fg}; border-radius: 10px; border: 1px solid {border}; padding: 6px 10px; }}\n"
            f"button {{ border-radius: 8px; padding: 4px 8px; }}\n"
        ).encode("utf-8")
        provider = Gtk.CssProvider()
        provider.load_from_data(css)
        screen = window.get_screen()
        if screen is not None:
            Gtk.StyleContext.add_provider_for_screen(
                screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )
    except Exception:
        pass


def search(query: str, category: int | None = None) -> list[tuple[str, str, int, bool]]:
    """Rows whose English name (or German alias) matches every word of ``query``."""
    words = query.lower().split()
    rows = []
    for row in _ALL_EMOJI:
        if category is not None and row[2] != category:
            continue
        name = row[1]
        if all(_word_matches(word, name) for word in words):
            rows.append(row)
            if category is None and words and len(rows) >= SEARCH_MAX:
                break
    return rows


def load_recent() -> list[str]:
    try:
        raw = preferences._checked_file(preferences._directory() / RECENT_FILE)
        value = json.loads(raw) if raw is not None and len(raw) <= 4096 else None
    except (OSError, UnicodeError, ValueError, preferences.PreferenceError):
        return []
    if type(value) is not dict or value.get("version") != 1 or type(value.get("items")) is not list:
        return []
    seen: list[str] = []
    for item in value["items"]:
        if type(item) is str and lookup(item) is not None and item not in seen:
            seen.append(item)
    return seen[:RECENT_MAX]


def remember(text: str) -> list[str]:
    """Move ``text`` to the front of the recents and save them (best effort)."""
    if lookup(text) is None:
        raise ValueError("Not a known emoji")
    items = [text] + [item for item in load_recent() if item != text]
    items = items[:RECENT_MAX]
    directory = preferences._directory()
    try:
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        info = directory.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o022):
            return items
        fd, temporary = tempfile.mkstemp(prefix=".meridian-emoji-", dir=directory)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as output:
                json.dump({"version": 1, "items": items}, output, ensure_ascii=False)
            os.replace(temporary, directory / RECENT_FILE)
        finally:
            Path(temporary).unlink(missing_ok=True)
    except OSError:
        pass
    return items


def insert(text: str, *, run=subprocess.run, which=shutil.which) -> str:
    """Copy ``text`` and, where possible, type it. Returns what really happened.

    ``"typed"``: copied and typed; ``"copied"``: only on the clipboard (no wtype or
    typing failed). Raises ``RuntimeError`` when even copying is impossible.
    """
    if lookup(text) is None:
        raise ValueError("Not a known emoji")
    copier = which("wl-copy")
    if copier is None:
        raise RuntimeError("Install wl-clipboard (wl-copy) to insert emoji.")
    try:
        run([copier, "--", text], check=True, timeout=5, capture_output=True)
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError("Could not put the emoji on the clipboard.") from exc
    typer = which("wtype")
    if typer is None:
        return "copied"
    try:
        run([typer, "--", text], check=True, timeout=5, capture_output=True)
    except (OSError, subprocess.SubprocessError):
        return "copied"
    return "typed"


def category_names() -> Sequence[str]:
    return emoji_data.CATEGORIES


class EmojiWindow:
    def __init__(self, Gtk, GLib, translate=lambda text: text):
        self.Gtk, self.GLib, self._ = Gtk, GLib, translate
        self.category = RECENT if load_recent() else 0
        self.tone = 0
        self.window = Gtk.Window(title=self._("Emoji & Symbols"))
        self.window.set_default_size(480, 480)
        self.window.set_size_request(360, 340)
        self.window.connect("destroy", lambda _w: Gtk.main_quit())
        self.window.connect("key-press-event", self._key)
        try:
            from gi.repository import Gdk
            from . import gtk_theme_bridge
            gtk_theme_bridge.setup_window(
                self.window, icon_name="ricebowl-emoji", app_id="ricebowl-emoji",
                Gtk=Gtk, Gdk=Gdk, GLib=GLib,
            )
            header, _badge = gtk_theme_bridge.make_header(
                Gtk=Gtk,
                icon_name="ricebowl-emoji",
                title=self._("Emoji & Symbols"),
                subtitle="",
            )
        except Exception:  # noqa: BLE001 - safe fallback
            _apply_meridian_css(Gtk, self.window)
            header = None

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.window.add(outer)

        self.tone_box = Gtk.ComboBoxText()
        for label in TONE_LABELS:
            self.tone_box.append_text(self._(label))
        self.tone_box.set_active(0)
        self.tone_box.set_valign(Gtk.Align.CENTER)
        self.tone_box.get_accessible().set_name(self._("Skin tone"))
        self.tone_box.connect("changed", self._tone_changed)

        if header is not None:
            header.pack_end(self.tone_box, False, False, 0)
            outer.pack_start(header, False, False, 0)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        root.set_border_width(10)
        outer.pack_start(root, True, True, 0)

        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.search_entry = Gtk.SearchEntry()
        self.search_entry.set_placeholder_text(self._("Search emoji (English / Deutsch)"))
        self.search_entry.get_accessible().set_name(self._("Search emoji"))
        self.search_entry.connect("search-changed", lambda _e: self._fill())
        self.search_entry.connect("activate", lambda _e: self._pick_first())
        top.pack_start(self.search_entry, True, True, 0)
        if header is None:
            top.pack_start(self.tone_box, False, False, 0)
        root.pack_start(top, False, False, 0)

        tabs = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        tabs.get_style_context().add_class("rice-seg-box")
        self.tab_buttons: dict[int, object] = {}
        group = None
        for index, label in [(RECENT, "\U0001F552")] + [
                (i, TAB_ICONS[i]) for i in range(len(emoji_data.CATEGORIES))] + [
                (cat, icon) for cat, icon, _name in EXTRA_CATEGORIES]:
            button = Gtk.RadioButton.new_from_widget(group) if group else Gtk.RadioButton()
            group = group or button
            button.set_mode(False)
            button.get_style_context().add_class("rice-tool-btn")
            button.set_label(label)
            if index == RECENT:
                name = self._("Recent")
            elif index < len(emoji_data.CATEGORIES):
                name = self._(emoji_data.CATEGORIES[index])
            else:
                name = self._(next(n for c, _i, n in EXTRA_CATEGORIES if c == index))
            button.set_tooltip_text(name)
            button.get_accessible().set_name(name)
            button.connect("toggled", self._tab_toggled, index)
            tabs.pack_start(button, True, True, 0)
            self.tab_buttons[index] = button
        root.pack_start(tabs, False, False, 0)

        scroller = Gtk.ScrolledWindow()
        scroller.get_style_context().add_class("rice-card-inset")
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.grid = Gtk.FlowBox()
        self.grid.set_selection_mode(Gtk.SelectionMode.NONE)
        self.grid.set_homogeneous(True)
        self.grid.set_valign(Gtk.Align.START)
        self.grid.set_max_children_per_line(30)
        self.grid.set_min_children_per_line(4)
        self.grid.set_activate_on_single_click(True)
        scroller.add(self.grid)
        root.pack_start(scroller, True, True, 0)

        status_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        status_bar.get_style_context().add_class("rice-statusbar")
        self.status = Gtk.Label()
        self.status.set_xalign(0)
        self.status.set_line_wrap(True)
        status_bar.pack_start(self.status, True, True, 0)
        outer.pack_end(status_bar, False, False, 0)
        self.tab_buttons[self.category].set_active(True)
        self._fill()
        self.window.show_all()
        self.search_entry.grab_focus()

    def _key(self, _window, event):
        if event.keyval == 0xFF1B:  # Escape
            self.window.destroy()
            return True
        return False

    def _tab_toggled(self, button, index):
        if button.get_active():
            self.category = index
            self._fill()

    def _tone_changed(self, box):
        self.tone = max(box.get_active(), 0)
        self._fill()

    def _rows(self):
        query = self.search_entry.get_text()
        if query.strip():
            return [(row[0], row[1], row[3]) for row in search(query)]
        if self.category == RECENT:
            items = load_recent()
            return [(text, lookup(text)[1], False) for text in items]
        return [(row[0], row[1], row[3]) for row in search("", self.category)]

    def _fill(self):
        Gtk = self.Gtk
        for child in self.grid.get_children():
            self.grid.remove(child)
        rows = self._rows()
        for text, name, takes_tone in rows:
            shown = with_tone(text, self.tone) if takes_tone else text
            button = Gtk.Button(label=shown)
            button.set_relief(Gtk.ReliefStyle.NONE)
            button.set_tooltip_text(name)
            button.get_accessible().set_name(name)
            button.connect("clicked", lambda _b, value=shown: self._choose(value))
            button.show()
            self.grid.add(button)
        if rows:
            self.status.set_text("")
        elif self.search_entry.get_text().strip():
            self.status.set_text(self._("No emoji match this search."))
        else:
            self.status.set_text(self._("Nothing used yet. Pick a category."))
        self._first = rows[0] if rows else None

    def _pick_first(self):
        if self._first is not None:
            text, _name, takes_tone = self._first
            self._choose(with_tone(text, self.tone) if takes_tone else text)

    def _choose(self, text):
        try:
            remember(text)
        except ValueError as exc:
            self.status.set_text(self._(str(exc)))
            return
        # Hide first so keyboard focus returns to the app the emoji is meant for.
        self.window.hide()

        def finish():
            try:
                outcome = insert(text)
            except RuntimeError as exc:
                outcome = str(exc)
            if outcome == "typed":
                self.window.destroy()
                return False
            self.status.set_text(self._(
                "Copied to the clipboard. Paste it with Ctrl+V (typing needs wtype).")
                if outcome == "copied" else self._(outcome))
            self.window.show()
            return False

        self.GLib.timeout_add(250, finish)


def launch() -> None:
    try:
        import gi
        gi.require_version("Gdk", "3.0")
        gi.require_version("Gtk", "3.0")
        from gi.repository import Gdk, GLib, Gtk
    except (ImportError, ValueError) as exc:
        raise RuntimeError("The emoji picker requires GTK 3 and PyGObject") from exc
    if Gdk.Display.get_default() is None:
        raise RuntimeError("The emoji picker requires a graphical Wayland display")
    from .ui_catalog import translate
    EmojiWindow(Gtk, GLib, translate)
    Gtk.main()
