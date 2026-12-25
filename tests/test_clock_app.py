from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from ricebowl.de import clock_app


def test_format_duration_and_countdown():
    assert clock_app.format_duration(0) == "00:00.00"
    assert clock_app.format_duration(65430) == "01:05.43"
    assert clock_app.format_duration(3661000) == "01:01:01"
    assert clock_app.format_countdown(90) == "01:30"
    assert clock_app.format_countdown(3661) == "01:01:01"


def test_parse_timer_hms():
    assert clock_app.parse_timer_hms(0, 5, 0) == 300
    assert clock_app.parse_timer_hms(1, 0, 30) == 3630
    with pytest.raises(ValueError):
        clock_app.parse_timer_hms(0, 0, 0)
    with pytest.raises(ValueError):
        clock_app.parse_timer_hms(25, 0, 0)


def test_world_clocks_returns_local_and_utc():
    ref = datetime(2026, 12, 25, 12, 0, 0, tzinfo=timezone.utc)
    clocks = clock_app.world_clocks(ref)
    labels = [c[0] for c in clocks]
    assert "Local" in labels
    assert "UTC" in labels
    utc_row = next(c for c in clocks if c[0] == "UTC")
    assert utc_row[1] == "12:00:00"
    assert utc_row[2] == "2026-12-25"


def test_notes_roundtrip_and_delete(tmp_path):
    env = {"XDG_CONFIG_HOME": str(tmp_path), "HOME": str(tmp_path)}
    assert clock_app.load_notes(env) == {}
    saved = clock_app.save_note("2026-12-25", "Launch RiceBowl", env=env)
    assert saved == {"2026-12-25": "Launch RiceBowl"}
    note_file = tmp_path / "ricebowl" / "calendar-notes.json"
    assert (note_file.stat().st_mode & 0o777) == 0o600
    assert clock_app.load_notes(env) == {"2026-12-25": "Launch RiceBowl"}
    assert clock_app.save_note("2026-12-25", "   ", env=env) == {}
    with pytest.raises(ValueError):
        clock_app.save_note("not-a-date", "hi", env=env)


def test_parse_ics_summary(tmp_path):
    ics = tmp_path / "demo.ics"
    ics.write_text(
        "BEGIN:VCALENDAR\n"
        "BEGIN:VEVENT\n"
        "DTSTART:20261225T100000Z\n"
        "SUMMARY:Release Day\n"
        "END:VEVENT\n"
        "END:VCALENDAR\n",
        encoding="utf-8",
    )
    events = clock_app.parse_ics_summary(ics)
    assert events == [{"summary": "Release Day", "start": "20261225T100000Z"}]
