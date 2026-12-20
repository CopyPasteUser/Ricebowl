"""Tests for bundled user avatar presets and native lockscreen argv."""
from __future__ import annotations

from ricebowl.de import lock, profile_picture


def test_list_presets_returns_twelve_avatars():
    presets = profile_picture.list_presets()
    assert len(presets) == 12
    ids = {p["id"] for p in presets}
    assert "avatar-01" in ids
    assert "avatar-12" in ids


def test_set_preset_writes_readable_face_png(tmp_path, monkeypatch):
    monkeypatch.setenv("RICEBOWL_TEST_NO_DBUS", "1")
    env = {"HOME": str(tmp_path), "RICEBOWL_TEST_NO_DBUS": "1"}
    target = profile_picture.set_preset(env, "avatar-01")
    assert target == tmp_path / ".face"
    assert target.is_file()
    assert (target.stat().st_mode & 0o777) == 0o644
    assert target.read_bytes()[:4] == b"\x89PNG"


def test_native_lock_argv_selects_recipe_and_ready_fd(tmp_path):
    argv = lock.native_lock_argv("/usr/bin/riceplate-native", {"HOME": str(tmp_path)}, ready_fd=9)
    assert argv[:4] == ["/usr/bin/riceplate-native", "--lock", "--recipe", "neutral"]
    assert argv[-2:] == ["--ready-fd", "9"]


def test_shared_pixbuf_loader_reads_the_users_face(tmp_path):
    import pytest
    pytest.importorskip("gi")
    pytest.importorskip("PIL")
    from ricebowl.de import lock_scene
    env = {"HOME": str(tmp_path), "RICEBOWL_TEST_NO_DBUS": "1"}
    assert profile_picture.pixbuf(env, "nobody-here", 38) is None
    profile_picture.set_preset(env, "avatar-01")
    from unittest import mock
    with mock.patch.object(lock_scene, "ACCOUNTS_ICONS", tmp_path / "icons"):
        pb = profile_picture.pixbuf(env, "nobody-here", 38)
    assert pb is not None and (pb.get_width(), pb.get_height()) == (38, 38)
    assert pb.get_has_alpha()


def test_shared_pixbuf_loader_uses_accountsservice_icon(tmp_path):
    import os
    import pytest
    pytest.importorskip("gi")
    pytest.importorskip("PIL")
    from unittest import mock
    from ricebowl.de import lock_scene
    home = tmp_path / "home"
    home.mkdir()
    icons = tmp_path / "icons"
    icons.mkdir()
    env = {"HOME": str(home), "RICEBOWL_TEST_NO_DBUS": "1"}
    profile_picture.set_preset({"HOME": str(tmp_path / "x"), "RICEBOWL_TEST_NO_DBUS": "1"}
                               if (tmp_path / "x").mkdir() is None else env, "avatar-02")
    (icons / "alice").write_bytes((tmp_path / "x" / ".face").read_bytes())
    os.chmod(icons / "alice", 0o644)
    with mock.patch.object(lock_scene, "ACCOUNTS_ICONS", icons):
        assert profile_picture.pixbuf(env, "alice", 64, round_=False) is not None
