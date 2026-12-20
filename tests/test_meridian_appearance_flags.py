"""Reduce motion / Reduce transparency switches share meridian-appearance.json (S10.1)."""
import json
import os
import stat

import pytest

from ricebowl.de import meridian_settings as ms


@pytest.fixture()
def env(tmp_path):
    return {"XDG_CONFIG_HOME": str(tmp_path / "cfg"), "HOME": str(tmp_path)}


def _file(env):
    return os.path.join(env["XDG_CONFIG_HOME"], "ricebowl", "meridian-appearance.json")


def test_flags_default_off_and_opt_outs_default_on(env):
    assert ms.load_appearance_flag("reduce_motion", env) is False
    assert ms.load_appearance_flag("reduce_transparency", env) is False
    assert ms.load_appearance_flag("cursor_theme", env) is True
    assert ms.load_appearance_flag("app_font_inter", env) is True


def test_flag_round_trip_is_private_and_keeps_mode_and_accent(env):
    ms.save_appearance_mode("dark", env)
    ms.save_appearance_accent("#8f5bd6", env)
    assert ms.save_appearance_flag("reduce_motion", True, env) is True
    data = json.load(open(_file(env)))
    assert data == {"version": 1, "mode": "dark", "accent": "#8f5bd6", "reduce_motion": True}
    assert stat.S_IMODE(os.stat(_file(env)).st_mode) == 0o600
    assert ms.load_appearance_mode(env) == "dark"
    assert ms.load_appearance_flag("reduce_motion", env) is True


def test_mode_and_accent_saves_keep_the_switches(env):
    ms.save_appearance_flag("reduce_transparency", True, env)
    ms.save_appearance_flag("cursor_theme", False, env)
    ms.save_appearance_mode("light", env)
    ms.save_appearance_accent("#e04b4b", env)
    data = json.load(open(_file(env)))
    assert data["reduce_transparency"] is True
    assert data["cursor_theme"] is False
    assert data["accent"] == "#e04b4b"


def test_auto_mode_keeps_its_window_when_a_switch_changes(env):
    ms.save_appearance_mode("auto", env, auto=("20:00", "06:30"))
    ms.save_appearance_flag("reduce_motion", True, env)
    data = json.load(open(_file(env)))
    assert (data["auto_from"], data["auto_to"]) == ("20:00", "06:30")


def test_unknown_switch_is_rejected(env):
    with pytest.raises(ValueError):
        ms.save_appearance_flag("blur_everything", True, env)
    with pytest.raises(ValueError):
        ms.load_appearance_flag("blur_everything", env)
