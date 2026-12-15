"""Tests for bundled user avatar presets and native lockscreen argv."""
from __future__ import annotations

from macrice.de import lock, profile_picture


def test_list_presets_returns_eight_original_avatars():
    presets = profile_picture.list_presets()
    assert len(presets) == 8
    ids = {p["id"] for p in presets}
    assert "alpine-peak" in ids
    assert "cobalt-prism" in ids


def test_set_preset_writes_readable_face_png(tmp_path, monkeypatch):
    monkeypatch.setenv("RICEBOWL_TEST_NO_DBUS", "1")
    env = {"HOME": str(tmp_path), "RICEBOWL_TEST_NO_DBUS": "1"}
    target = profile_picture.set_preset(env, "alpine-peak")
    assert target == tmp_path / ".face"
    assert target.is_file()
    assert (target.stat().st_mode & 0o777) == 0o644
    assert target.read_bytes()[:4] == b"\x89PNG"


def test_native_lock_argv_selects_recipe_and_ready_fd(tmp_path):
    argv = lock.native_lock_argv("/usr/bin/riceplate-native", {"HOME": str(tmp_path)}, ready_fd=9)
    assert argv[:4] == ["/usr/bin/riceplate-native", "--lock", "--recipe", "neutral"]
    assert argv[-2:] == ["--ready-fd", "9"]
