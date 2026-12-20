"""Tests for RiceBowl's lightweight zero-dependency ricefetch greeter."""
import pytest

from ricebowl.de import ricefetch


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
