"""On-demand RiceBowl Clock, Timer, Stopwatch & Calendar utility.

Zero background daemons: timers only tick while the window is open and active.
Notes are stored locally in ``~/.config/ricebowl/calendar-notes.json`` (0600,
atomic write). ``.ics`` files can be opened read-only for quick preview.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
import time
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

MAX_FILE_BYTES = 256 * 1024
MAX_NOTES = 500
WORLD_ZONES: tuple[tuple[str, str | None], ...] = (
    ("Local", None),
    ("UTC", "UTC"),
    ("New York", "America/New_York"),
    ("London", "Europe/London"),
    ("Tokyo", "Asia/Tokyo"),
)
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def format_duration(ms: int) -> str:
    """Format milliseconds as ``HH:MM:SS`` (or ``MM:SS.cc`` when under an hour)."""
    clamped = max(0, int(ms))
    total_s, rem_ms = divmod(clamped, 1000)
    hours, rem_s = divmod(total_s, 3600)
    minutes, seconds = divmod(rem_s, 60)
    if hours > 0:
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
    return f"{minutes:02d}:{seconds:02d}.{rem_ms // 10:02d}"


def format_countdown(seconds: int) -> str:
    """Format remaining countdown seconds as ``HH:MM:SS`` or ``MM:SS``."""
    s = max(0, int(seconds))
    hours, rem = divmod(s, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def parse_timer_hms(hours: int, minutes: int, seconds: int) -> int:
    """Return bounded timer duration in seconds (1..86400)."""
    total = int(hours) * 3600 + int(minutes) * 60 + int(seconds)
    if total < 1 or total > 86400:
        raise ValueError("Timer duration must be between 1 second and 24 hours")
    return total


def world_clocks(now: datetime | None = None) -> list[tuple[str, str, str]]:
    """Return ``(label, HH:MM:SS, YYYY-MM-DD)`` for local and world time zones."""
    ref = (now or datetime.now().astimezone())
    if ref.tzinfo is None:
        ref = ref.astimezone()
    out: list[tuple[str, str, str]] = []
    for label, tz_name in WORLD_ZONES:
        try:
            dt = ref if tz_name is None else ref.astimezone(ZoneInfo(tz_name))
            out.append((label, dt.strftime("%H:%M:%S"), dt.strftime("%Y-%m-%d")))
        except Exception:  # noqa: BLE001 - missing tzdata skips optional zone
            continue
    return out


def _notes_path(env: Mapping[str, str] | None = None) -> Path:
    environ = os.environ if env is None else env
    raw = environ.get("XDG_CONFIG_HOME") or ""
    base = Path(raw) if raw and os.path.isabs(raw) else Path(environ.get("HOME") or Path.home()) / ".config"
    return base / "ricebowl" / "calendar-notes.json"


def load_notes(env: Mapping[str, str] | None = None) -> dict[str, str]:
    """Load owner-private ``{YYYY-MM-DD: note}`` calendar notes."""
    path = _notes_path(env)
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "r", encoding="utf-8") as stream:
            info = os.fstat(stream.fileno())
            if (not stat.S_ISREG(info.st_mode)
                    or info.st_uid != os.geteuid()
                    or info.st_mode & 0o077
                    or info.st_size > MAX_FILE_BYTES):
                return {}
            data = json.load(stream)
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict) or data.get("version") != 1:
        return {}
    raw_notes = data.get("notes")
    if not isinstance(raw_notes, dict):
        return {}
    return {
        k: v[:2000]
        for k, v in raw_notes.items()
        if isinstance(k, str) and _DATE_RE.match(k) and isinstance(v, str) and v.strip()
    }


def save_note(date_iso: str, text: str, env: Mapping[str, str] | None = None) -> dict[str, str]:
    """Save or delete a note for ``date_iso`` atomically with mode ``0600``."""
    if not _DATE_RE.match(date_iso):
        raise ValueError("Date must be YYYY-MM-DD")
    notes = load_notes(env)
    cleaned = (text or "").strip()[:2000]
    if cleaned:
        notes[date_iso] = cleaned
    else:
        notes.pop(date_iso, None)
    if len(notes) > MAX_NOTES:
        oldest = sorted(notes)[: len(notes) - MAX_NOTES]
        for key in oldest:
            notes.pop(key, None)
    path = _notes_path(env)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    payload = json.dumps({"version": 1, "notes": notes}, indent=1, sort_keys=True).encode("utf-8")
    fd, tmp_name = tempfile.mkstemp(prefix=".calendar-notes-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as stream:
            os.fchmod(stream.fileno(), 0o600)
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp_name, path)
    finally:
        if os.path.lexists(tmp_name):
            os.unlink(tmp_name)
    return notes


def parse_ics_summary(path: Path) -> list[dict[str, str]]:
    """Read-only preview of ``VEVENT`` entries (``SUMMARY`` + ``DTSTART``) from an ``.ics`` file."""
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_FILE_BYTES:
            return []
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    events: list[dict[str, str]] = []
    current: dict[str, str] | None = None
    for raw in text.splitlines():
        line = raw.strip()
        if line == "BEGIN:VEVENT":
            current = {}
        elif line == "END:VEVENT" and current is not None:
            if current.get("summary") or current.get("start"):
                events.append({
                    "summary": current.get("summary", "(Untitled)"),
                    "start": current.get("start", ""),
                })
            current = None
        elif current is not None:
            if line.startswith("SUMMARY:"):
                current["summary"] = line[len("SUMMARY:"):].strip()[:160]
            elif line.startswith("DTSTART"):
                _k, sep, val = line.partition(":")
                if sep:
                    current["start"] = val.strip()[:40]
        if len(events) >= 100:
            break
    return events


def _notify_timer_done() -> None:
    try:
        from . import rice_sounds
        rice_sounds.play("notification")
    except Exception:  # noqa: BLE001
        pass
    tool = shutil.which("notify-send")
    if tool:
        try:
            subprocess.run(
                [tool, "--app-name=RiceBowl Clock", "--icon=ricebowl-clock",
                 "Timer finished", "Your countdown has reached 00:00."],
                check=False, timeout=5,
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        except (OSError, subprocess.SubprocessError):
            pass


def launch(ics_path: Path | None = None) -> int:
    """Open the GTK3 Clock / Timer / Stopwatch / Calendar window."""
    try:
        import gi
        gi.require_version("Gdk", "3.0")
        gi.require_version("Gtk", "3.0")
        from gi.repository import Gdk, GLib, Gtk
    except (ImportError, ValueError):
        return 2

    from . import gtk_theme_bridge, ui_catalog
    _ = ui_catalog.translate

    window = Gtk.Window(title=_("RiceBowl Clock"))
    window.set_default_size(640, 500)
    gtk_theme_bridge.setup_window(
        window, icon_name="ricebowl-clock", app_id="ricebowl-clock",
        Gtk=Gtk, Gdk=Gdk, GLib=GLib,
    )

    outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    window.add(outer)

    header, header_pill = gtk_theme_bridge.make_header(
        Gtk=Gtk,
        icon_name="ricebowl-clock",
        title=_("RiceBowl Clock"),
        subtitle=_("World time, countdown timer, stopwatch & calendar notes"),
        badge=datetime.now().astimezone().strftime("%Z") or "LOCAL",
    )
    outer.pack_start(header, False, False, 0)

    notebook = Gtk.Notebook()
    outer.pack_start(notebook, True, True, 0)

    # --- Tab 1: Clock ---
    clock_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
    clock_box.set_border_width(16)

    hero_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    hero_card.get_style_context().add_class("rice-card")
    big_time = Gtk.Label(label="--:--:--")
    big_time.get_style_context().add_class("rice-hero-num")
    big_time.set_markup("<span font_family='monospace' size='38000' weight='bold'>--:--:--</span>")
    big_date = Gtk.Label()
    big_date.get_style_context().add_class("rice-subtle")
    hero_card.pack_start(big_time, False, False, 4)
    hero_card.pack_start(big_date, False, False, 0)
    clock_box.pack_start(hero_card, False, False, 0)

    world_title = Gtk.Label(xalign=0, label=_("WORLD CLOCKS"))
    world_title.get_style_context().add_class("rice-section-title")
    clock_box.pack_start(world_title, False, False, 0)

    world_grid = Gtk.Grid(column_spacing=10, row_spacing=10, column_homogeneous=True)
    world_labels: dict[str, tuple[Gtk.Label, Gtk.Label]] = {}
    wc_items = [(lbl, t, d) for lbl, t, d in world_clocks() if lbl != "Local"]
    for idx, (label, _t, _d) in enumerate(wc_items):
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        card.get_style_context().add_class("rice-row-card")
        top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        city_lbl = Gtk.Label(xalign=0, label=label)
        city_lbl.get_style_context().add_class("rice-section-title")
        date_pill = Gtk.Label()
        date_pill.get_style_context().add_class("rice-pill")
        top_row.pack_start(city_lbl, True, True, 0)
        top_row.pack_end(date_pill, False, False, 0)
        val_lbl = Gtk.Label(xalign=0)
        val_lbl.get_style_context().add_class("rice-mono")
        card.pack_start(top_row, False, False, 0)
        card.pack_start(val_lbl, False, False, 0)
        world_labels[label] = (val_lbl, date_pill)
        world_grid.attach(card, idx % 2, idx // 2, 1, 1)
    clock_box.pack_start(world_grid, False, False, 0)
    notebook.append_page(clock_box, Gtk.Label(label=_("Clock")))

    def tick_clock() -> bool:
        clocks = world_clocks()
        for lbl, t_str, d_str in clocks:
            if lbl == "Local":
                big_time.set_markup(
                    f"<span font_family='monospace' size='38000' weight='bold'>{t_str}</span>"
                )
                big_date.set_text(d_str)
            elif lbl in world_labels:
                val_lbl, date_pill = world_labels[lbl]
                val_lbl.set_markup(f"<span font_family='monospace' size='18000' weight='bold'>{t_str}</span>")
                date_pill.set_text(d_str)
        return True

    tick_clock()
    clock_source = GLib.timeout_add_seconds(1, tick_clock)

    # --- Tab 2: Timer ---
    timer_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    timer_box.set_border_width(16)

    timer_hero = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    timer_hero.get_style_context().add_class("rice-card")
    timer_display = Gtk.Label()
    timer_display.set_markup("<span font_family='monospace' size='36000' weight='bold'>05:00</span>")
    timer_progress = Gtk.ProgressBar()
    timer_progress.set_fraction(1.0)
    timer_hero.pack_start(timer_display, False, False, 4)
    timer_hero.pack_start(timer_progress, False, False, 0)
    timer_box.pack_start(timer_hero, False, False, 0)

    spin_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    spin_card.get_style_context().add_class("rice-card")
    spin_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    h_spin = Gtk.SpinButton.new_with_range(0, 23, 1)
    m_spin = Gtk.SpinButton.new_with_range(0, 59, 1)
    s_spin = Gtk.SpinButton.new_with_range(0, 59, 1)
    m_spin.set_value(5)
    for lbl, spin in ((_("H"), h_spin), (_("M"), m_spin), (_("S"), s_spin)):
        grp = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        tag = Gtk.Label(xalign=0, label=lbl)
        tag.get_style_context().add_class("rice-section-title")
        grp.pack_start(tag, False, False, 0)
        grp.pack_start(spin, False, False, 0)
        spin_row.pack_start(grp, True, True, 0)
    spin_card.pack_start(spin_row, False, False, 0)

    timer_state: dict[str, Any] = {"remaining": 300, "total": 300, "running": False, "source": None}

    def render_timer() -> None:
        timer_display.set_markup(
            f"<span font_family='monospace' size='36000' weight='bold'>{format_countdown(timer_state['remaining'])}</span>"
        )
        total = max(1, int(timer_state.get("total", 1)))
        timer_progress.set_fraction(max(0.0, min(1.0, timer_state["remaining"] / total)))

    def stop_timer_source() -> None:
        if timer_state["source"] is not None:
            GLib.source_remove(timer_state["source"])
            timer_state["source"] = None
        timer_state["running"] = False

    def tick_timer() -> bool:
        if not timer_state["running"]:
            timer_state["source"] = None
            return False
        timer_state["remaining"] -= 1
        render_timer()
        if timer_state["remaining"] <= 0:
            stop_timer_source()
            _notify_timer_done()
            return False
        return True

    presets = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    for mins in (1, 5, 10, 15, 25):
        pbtn = Gtk.Button(label=f"{mins}m")
        def set_preset(_b, m=mins):
            stop_timer_source()
            h_spin.set_value(0)
            m_spin.set_value(m)
            s_spin.set_value(0)
            timer_state["remaining"] = m * 60
            timer_state["total"] = m * 60
            render_timer()
        pbtn.connect("clicked", set_preset)
        presets.pack_start(pbtn, True, True, 0)
    spin_card.pack_start(presets, False, False, 0)
    timer_box.pack_start(spin_card, False, False, 0)

    t_actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    t_start = Gtk.Button(label=_("Start"))
    t_start.get_style_context().add_class("suggested-action")
    t_pause = Gtk.Button(label=_("Pause"))
    t_reset = Gtk.Button(label=_("Reset"))

    def on_timer_start(_b):
        if timer_state["running"]:
            return
        if timer_state["remaining"] <= 0:
            try:
                total = parse_timer_hms(
                    h_spin.get_value_as_int(), m_spin.get_value_as_int(), s_spin.get_value_as_int()
                )
                timer_state["remaining"] = total
                timer_state["total"] = total
            except ValueError:
                return
        timer_state["running"] = True
        render_timer()
        timer_state["source"] = GLib.timeout_add_seconds(1, tick_timer)

    def on_timer_reset(_b):
        stop_timer_source()
        try:
            total = parse_timer_hms(
                h_spin.get_value_as_int(), m_spin.get_value_as_int(), s_spin.get_value_as_int()
            )
            timer_state["remaining"] = total
            timer_state["total"] = total
        except ValueError:
            timer_state["remaining"] = 300
            timer_state["total"] = 300
        render_timer()

    t_start.connect("clicked", on_timer_start)
    t_pause.connect("clicked", lambda _b: stop_timer_source())
    t_reset.connect("clicked", on_timer_reset)
    for btn in (t_start, t_pause, t_reset):
        t_actions.pack_start(btn, True, True, 0)
    timer_box.pack_start(t_actions, False, False, 0)
    notebook.append_page(timer_box, Gtk.Label(label=_("Timer")))

    # --- Tab 3: Stopwatch ---
    sw_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    sw_box.set_border_width(16)
    sw_hero = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    sw_hero.get_style_context().add_class("rice-card")
    sw_display = Gtk.Label()
    sw_display.set_markup("<span font_family='monospace' size='36000' weight='bold'>00:00.00</span>")
    sw_hero.pack_start(sw_display, False, False, 4)
    sw_box.pack_start(sw_hero, False, False, 0)

    sw_state: dict[str, Any] = {"running": False, "start_mono": 0.0, "elapsed_ms": 0, "source": None}
    laps_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    laps_box.set_border_width(8)
    laps_scroll = Gtk.ScrolledWindow()
    laps_scroll.get_style_context().add_class("rice-card-inset")
    laps_scroll.add(laps_box)
    laps_count = {"n": 0}

    def sw_current_ms() -> int:
        if sw_state["running"]:
            return sw_state["elapsed_ms"] + int((time.monotonic() - sw_state["start_mono"]) * 1000)
        return sw_state["elapsed_ms"]

    def tick_sw() -> bool:
        if not sw_state["running"]:
            sw_state["source"] = None
            return False
        sw_display.set_markup(
            f"<span font_family='monospace' size='36000' weight='bold'>{format_duration(sw_current_ms())}</span>"
        )
        return True

    def stop_sw() -> None:
        if sw_state["running"]:
            sw_state["elapsed_ms"] = sw_current_ms()
            sw_state["running"] = False
        if sw_state["source"] is not None:
            GLib.source_remove(sw_state["source"])
            sw_state["source"] = None

    sw_actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    sw_start = Gtk.Button(label=_("Start"))
    sw_start.get_style_context().add_class("suggested-action")
    sw_lap = Gtk.Button(label=_("Lap"))
    sw_stop = Gtk.Button(label=_("Stop"))
    sw_reset = Gtk.Button(label=_("Reset"))

    def on_sw_start(_b):
        if not sw_state["running"]:
            sw_state["start_mono"] = time.monotonic()
            sw_state["running"] = True
            sw_state["source"] = GLib.timeout_add(50, tick_sw)

    def on_sw_lap(_b):
        laps_count["n"] += 1
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        row.get_style_context().add_class("rice-row-card")
        row.pack_start(Gtk.Label(xalign=0, label=f"#{laps_count['n']:02d}"), True, True, 0)
        t_lbl = Gtk.Label(xalign=1, label=format_duration(sw_current_ms()))
        t_lbl.get_style_context().add_class("rice-mono")
        row.pack_end(t_lbl, False, False, 0)
        laps_box.pack_start(row, False, False, 0)
        laps_box.show_all()

    def on_sw_reset(_b):
        stop_sw()
        sw_state["elapsed_ms"] = 0
        laps_count["n"] = 0
        for child in laps_box.get_children():
            laps_box.remove(child)
        sw_display.set_markup("<span font_family='monospace' size='36000' weight='bold'>00:00.00</span>")

    sw_start.connect("clicked", on_sw_start)
    sw_lap.connect("clicked", on_sw_lap)
    sw_stop.connect("clicked", lambda _b: stop_sw())
    sw_reset.connect("clicked", on_sw_reset)
    for btn in (sw_start, sw_lap, sw_stop, sw_reset):
        sw_actions.pack_start(btn, True, True, 0)
    sw_box.pack_start(sw_actions, False, False, 0)
    sw_box.pack_start(laps_scroll, True, True, 0)
    notebook.append_page(sw_box, Gtk.Label(label=_("Stopwatch")))

    # --- Tab 4: Calendar ---
    cal_split = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    cal_split.set_border_width(14)
    calendar = Gtk.Calendar()
    cal_split.pack_start(calendar, False, False, 0)

    notes_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    notes_card.get_style_context().add_class("rice-card")
    day_title = Gtk.Label(xalign=0)
    day_title.get_style_context().add_class("rice-title")
    notes_card.pack_start(day_title, False, False, 0)

    notes_cache = load_notes()
    note_view = Gtk.TextView()
    note_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
    note_view.set_left_margin(8)
    note_view.set_right_margin(8)
    note_view.set_top_margin(8)
    note_view.set_bottom_margin(8)
    note_buf = note_view.get_buffer()
    note_scroll = Gtk.ScrolledWindow()
    note_scroll.get_style_context().add_class("rice-card-inset")
    note_scroll.add(note_view)
    notes_card.pack_start(note_scroll, True, True, 0)

    note_status = Gtk.Label(xalign=0)
    note_status.get_style_context().add_class("rice-subtle")

    def selected_iso() -> str:
        y, m, d = calendar.get_date()
        return f"{y:04d}-{m + 1:02d}-{d:02d}"

    def refresh_marks() -> None:
        calendar.clear_marks()
        y, m, _d = calendar.get_date()
        prefix = f"{y:04d}-{m + 1:02d}-"
        for key in notes_cache:
            if key.startswith(prefix):
                try:
                    calendar.mark_day(int(key[-2:]))
                except ValueError:
                    pass

    def on_day_changed(_cal) -> None:
        iso = selected_iso()
        day_title.set_text(iso)
        note_buf.set_text(notes_cache.get(iso, ""))
        refresh_marks()

    def on_save_note(_b=None) -> None:
        iso = selected_iso()
        start, end = note_buf.get_bounds()
        text = note_buf.get_text(start, end, True)
        try:
            notes_cache.clear()
            notes_cache.update(save_note(iso, text))
            refresh_marks()
            note_status.set_text(_("Saved note for {}").format(iso))
        except (OSError, ValueError) as exc:
            note_status.set_text(str(exc))

    note_actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    note_actions.pack_start(note_status, True, True, 0)
    save_btn = Gtk.Button(label=_("Save note"))
    save_btn.get_style_context().add_class("suggested-action")
    save_btn.connect("clicked", on_save_note)
    note_actions.pack_end(save_btn, False, False, 0)
    notes_card.pack_start(note_actions, False, False, 0)

    if ics_path is not None:
        events = parse_ics_summary(ics_path)
        if events:
            ev_lbl = Gtk.Label(
                xalign=0,
                label=_("Imported events ({}): ").format(ics_path.name)
                + ", ".join(f"{e['summary']} ({e['start']})" for e in events[:5]),
            )
            ev_lbl.set_line_wrap(True)
            ev_lbl.get_style_context().add_class("rice-subtle")
            notes_card.pack_start(ev_lbl, False, False, 2)

    cal_split.pack_start(notes_card, True, True, 0)
    calendar.connect("day-selected", on_day_changed)
    calendar.connect("month-changed", on_day_changed)
    on_day_changed(calendar)
    notebook.append_page(cal_split, Gtk.Label(label=_("Calendar")))
    if ics_path is not None:
        notebook.set_current_page(3)

    del header_pill

    def on_destroy(_w) -> None:
        GLib.source_remove(clock_source)
        stop_timer_source()
        stop_sw()
        Gtk.main_quit()

    window.connect("destroy", on_destroy)
    window.show_all()
    Gtk.main()
    return 0
