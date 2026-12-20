"""WP P1-8: auto-rotate preference is opt-in, strict and honest."""
import json
import os
import stat
from unittest import mock

import pytest

from ricebowl.de import touch_settings as ts


@pytest.fixture(autouse=True)
def config(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    return tmp_path / "ricebowl" / "touch.json"


def test_default_is_off_and_load_does_not_create(config):
    assert ts.load() is False
    assert not config.parent.exists()


def test_save_roundtrip_is_private(config):
    assert ts.save(True) is True
    assert ts.load() is True
    assert json.loads(config.read_text()) == {"auto_rotate": True, "version": 1}
    assert stat.S_IMODE(config.stat().st_mode) & 0o077 == 0
    ts.save(False)
    assert ts.load() is False
    with pytest.raises(ts.TouchSettingsError):
        ts.save("yes")


@pytest.mark.parametrize("raw", ['{"version":1}', '{"version":2,"auto_rotate":true}',
                                 '{"version":1,"auto_rotate":1}', "nope",
                                 '{"version":1,"auto_rotate":true,"x":1}'])
def test_malformed_files_are_rejected(config, raw):
    ts.save(False)
    config.write_text(raw)
    os.chmod(config, 0o600)
    with pytest.raises(ts.TouchSettingsError):
        ts.load()


def test_group_readable_file_is_unsafe(config):
    ts.save(True)
    os.chmod(config, 0o644)
    with pytest.raises(ts.TouchSettingsError):
        ts.load()


def test_rotation_status_is_honest_about_missing_parts():
    with mock.patch("shutil.which", return_value=None):
        status = ts.rotation_status()
    assert not status["available"] and "iio-sensor-proxy" in status["reason"]
    with mock.patch("shutil.which", side_effect=lambda n: None if n == "wlr-randr" else "/x"):
        assert "wlr-randr" in ts.rotation_status()["reason"]
    with mock.patch("shutil.which", return_value="/x"), \
            mock.patch.object(ts, "_has_accelerometer", return_value=None):
        assert not ts.rotation_status()["available"]
    with mock.patch("shutil.which", return_value="/x"), \
            mock.patch.object(ts, "_has_accelerometer", return_value=False):
        assert "accelerometer" in ts.rotation_status()["reason"]
    with mock.patch("shutil.which", return_value="/x"), \
            mock.patch.object(ts, "_has_accelerometer", return_value=True):
        assert ts.rotation_status() == {"available": True, "reason": ""}


def test_osk_unavailable_is_an_error_not_a_fake_launch():
    with mock.patch("shutil.which", return_value=None):
        assert ts.osk_command() is None
        with pytest.raises(ts.TouchSettingsError):
            ts.launch_osk()
    with mock.patch("shutil.which", side_effect=lambda n: "/usr/bin/squeekboard"
                    if n == "squeekboard" else None), \
            mock.patch("subprocess.Popen") as popen:
        assert ts.launch_osk() == "squeekboard"
        assert popen.call_args.args[0] == ["/usr/bin/squeekboard"]
