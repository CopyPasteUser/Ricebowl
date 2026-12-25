"""Tests for the RiceBowl first-run Welcome wizard."""

from __future__ import annotations

from pathlib import Path

import pytest

from ricebowl.de import browser_skins, language_prefs, terminal_skins, welcome


def test_welcome_marker_roundtrip(tmp_path: Path) -> None:
    env = {"HOME": str(tmp_path), "XDG_CONFIG_HOME": str(tmp_path)}
    assert welcome.is_completed(env) is False
    path = welcome.mark_completed(env)
    assert path.is_file()
    assert (path.stat().st_mode & 0o777) == 0o600
    assert welcome.is_completed(env) is True


def test_apply_choices_persists_all_preferences(tmp_path: Path) -> None:
    env = {"HOME": str(tmp_path), "XDG_CONFIG_HOME": str(tmp_path)}
    res = welcome.apply_choices(
        rice="phantom",
        dark=True,
        language="de",
        browser_style=False,
        terminal_style=True,
        env=env,
    )
    assert res["ok"] is True
    assert res["rice"] == "phantom"
    assert language_prefs.load(env) == "de"
    assert terminal_skins.enabled(env) is True
    assert browser_skins.enabled(env) is False
    assert welcome.is_completed(env) is True


def test_apply_choices_rejects_invalid_values(tmp_path: Path) -> None:
    env = {"HOME": str(tmp_path), "XDG_CONFIG_HOME": str(tmp_path)}
    with pytest.raises(ValueError):
        welcome.apply_choices(rice="unknown-rice", env=env)
    with pytest.raises(ValueError):
        welcome.apply_choices(rice="meridian", language="xx", env=env)
