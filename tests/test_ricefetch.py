"""Tests for RiceBowl's lightweight zero-dependency ricefetch greeter."""
import re
from datetime import datetime, timezone

import pytest

from ricebowl.de import ricefetch

ENV = {"USER": "alice", "SHELL": "/bin/bash", "TERM": "foot", "LABWC_PID": "42"}
PICTURES = ["win10", "meridian", "phantom", *(f"luna{step}" for step in range(8))]


@pytest.mark.parametrize("look,expected_rice", [
    ("win10", "RiceBowl · Cobalt"),
    ("cobalt", "RiceBowl · Cobalt"),
    ("luna", "RiceBowl · Luna"),
    ("meridian", "RiceBowl · Meridian"),
])
def test_render_includes_logo_and_rice_name(look, expected_rice):
    env = {"USER": "alice", "SHELL": "/bin/zsh", "RICEBOWL_TERMINAL_NAME": "kitty", "LABWC_PID": "42"}
    out = ricefetch.render(look, env=env, color=True, lang="en")
    assert expected_rice in out
    assert "alice@" in out
    assert "zsh" in out
    assert "kitty" in out
    assert "labwc" in out
    assert "\x1b[" in out


def test_render_plain_strips_ansi_and_supports_german():
    env = {"USER": "bob", "SHELL": "/bin/bash", "TERM": "foot"}
    out = ricefetch.render("meridian", env=env, color=False, lang="de")
    assert "\x1b[" not in out
    assert "RiceBowl · Meridian" in out
    assert "bob@" in out
    assert "Speicher:" in out or "Laufzeit:" in out or "Kernel:" in out


def test_missing_files_omit_fields_gracefully(tmp_path):
    missing = tmp_path / "nope"
    assert ricefetch._read_os_name(missing) is None
    assert ricefetch._read_cpu(missing) is None
    assert ricefetch._read_memory(missing) is None
    assert ricefetch._read_uptime(missing) is None


@pytest.mark.parametrize("name", PICTURES)
def test_pictures_hold_only_colours_and_blocks(name):
    lines = (ricefetch._ART_DIR / f"{name}.ans").read_text(encoding="utf-8").splitlines()
    assert 14 <= len(lines) <= 20
    for line in lines:
        assert line.endswith("\x1b[0m")
        assert not re.sub(r"\x1b\[[0-9;]*m", "", line).strip(" ▀▄█▌▐▖▗▘▙▚▛▜▝▞▟")
    assert max(len(ricefetch._strip_ansi(line)) for line in lines) <= 40


@pytest.mark.parametrize("look", ["win10", "luna", "meridian", "phantom"])
def test_every_line_fits_the_window(look, monkeypatch):
    monkeypatch.setattr(ricefetch.socket, "gethostname", lambda: "a-really-long-computer-name-from-a-vendor")
    for columns in (30, 60, 67, 82, 120):
        monkeypatch.setenv("COLUMNS", str(columns))
        monkeypatch.setenv("LINES", "26")
        lines = ricefetch._strip_ansi(ricefetch.render(look, env=ENV, lang="de")).splitlines()
        assert max(map(len, lines)) <= columns
        assert any("RiceBowl ·" in line for line in lines)
        picture = any(set(line) & set("▀▄█▌▐") for line in lines)
        assert picture or columns < 67
        assert not picture or columns > 30


def test_no_picture_without_colour_on_the_console_or_when_missing(monkeypatch, tmp_path):
    blocks = set("▀▄█▌▐")
    assert not blocks & set(ricefetch.render("phantom", env=ENV, color=False, lang="en"))
    assert not blocks & set(ricefetch.render("phantom", env={**ENV, "TERM": "linux"}, lang="en"))
    monkeypatch.setattr(ricefetch, "_ART_DIR", tmp_path)
    out = ricefetch.render("phantom", env=ENV, lang="en")
    assert not blocks & set(out) and "RiceBowl · Phantom" in out


@pytest.mark.parametrize("day,step", [
    ((2026, 12, 9), 0), ((2026, 12, 17), 2), ((2026, 12, 24), 4), ((2026, 12, 30), 6), ((2027, 1, 7), 0),
])
def test_luna_shows_the_moon_of_the_day(day, step):
    now = datetime(*day, 12, tzinfo=timezone.utc).timestamp()
    assert ricefetch.moon_phase(now) == step
    expected = (ricefetch._ART_DIR / f"luna{step}.ans").read_text(encoding="utf-8").splitlines()
    assert ricefetch._picture("luna", ENV, now) == expected


@pytest.mark.parametrize("raw,short", [
    ("Intel(R) Core(TM) i5-8250U CPU @ 1.60GHz", "Intel Core i5-8250U"),
    ("AMD Ryzen 7 5800X 8-Core Processor", "AMD Ryzen 7 5800X"),
    ("Apple M2", "Apple M2"),
])
def test_cpu_name_without_filler(tmp_path, monkeypatch, raw, short):
    source = tmp_path / "cpuinfo"
    source.write_text(f"processor\t: 0\nmodel name\t: {raw}\n", encoding="utf-8")
    monkeypatch.setattr(ricefetch.os, "cpu_count", lambda: 8)
    assert ricefetch._read_cpu(source) == f"{short} (8)"
