"""Game controller setting: default, storage, start, and honest device list."""
import json
import os
import stat
from unittest import mock

import pytest

from ricebowl.de import controller_settings as cs
from ricebowl.de import session_services

XBOX = """I: Bus=0003 Vendor=045e Product=028e Version=0114
N: Name="Microsoft X-Box 360 pad"
H: Handlers=event20 js0
B: EV=20000b
B: KEY=7cdb000000000000 0 0 0 0
B: ABS=3003f
"""
KEYBOARD = """I: Bus=0011 Vendor=0001 Product=0001 Version=ab41
N: Name="AT Translated Set 2 keyboard"
H: Handlers=sysrq kbd event3 leds
B: EV=120013
B: KEY=402000000 3803078f800d001 feffffdfffefffff fffffffffffffffe
"""
MOTION = """N: Name="Wireless Controller Motion Sensors"
H: Handlers=event22 js1
B: EV=19
B: ABS=3f
"""


@pytest.fixture(autouse=True)
def config(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    return tmp_path / "ricebowl" / "controller.json"


def test_on_by_default_and_saved_privately(config):
    assert cs.load() is True and not config.exists()
    cs.save(False)
    assert cs.load() is False
    assert json.loads(config.read_text()) == {"version": 1, "enabled": False,
                                               "gestures": True}
    assert stat.S_IMODE(config.stat().st_mode) == 0o600
    with pytest.raises(ValueError):
        cs.save(1)


@pytest.mark.parametrize("raw", ["broken", "[]", '{"enabled": "no"}', "{}"])
def test_a_damaged_file_falls_back_to_the_default(config, raw):
    cs.save(False)
    config.write_text(raw)
    os.chmod(config, 0o600)
    assert cs.load() is True


def test_login_starts_the_helper_only_when_wanted():
    def labels(tools, **options):
        services, _notices = session_services.plan(tools.get, is_exec=lambda _p: False, **options)
        return dict(services)

    native = {"riceplate-native": "/usr/bin/riceplate-native"}
    expected = {"game controller and touchpad gestures": ["/usr/bin/riceplate-native", "--controller"]}
    assert labels(native, native_luna=True) == expected
    assert labels(native, bluetooth=False) == expected
    assert labels({}, native_luna=True) == {}
    cs.save(False)
    assert labels(native, native_luna=True) == expected  # the gestures still need it
    cs.save(gestures=False)
    assert labels(native, native_luna=True) == {}


def test_switching_on_starts_the_helper_only_inside_a_session(tmp_path):
    with mock.patch.object(cs.subprocess, "Popen") as popen, \
            mock.patch.object(cs, "command", return_value=["/x/riceplate-native", "--controller"]), \
            mock.patch.object(cs.preferences, "live_session_directory") as session:
        session.return_value = None
        cs.apply(True)
        popen.assert_not_called()
        session.return_value = tmp_path
        cs.apply(False)
        popen.assert_not_called()  # the running helper sees the file and ends
        cs.apply(True)
        assert popen.call_args.args[0] == ["/x/riceplate-native", "--controller"]


def test_controllers_and_gestures_are_separate_choices(config):
    cs.save(gestures=False)
    assert (cs.load(), cs.load_gestures()) == (True, False)
    cs.save(False)
    assert (cs.load(), cs.load_gestures()) == (False, False)
    # A file from before the gestures existed keeps them on.
    config.write_text('{"version": 1, "enabled": false}')
    assert (cs.load(), cs.load_gestures()) == (False, True)


def test_only_touchpads_that_count_three_fingers_are_listed():
    def pad(name, keys):
        return f'N: Name="{name}"\nH: Handlers=mouse2 event5\nB: KEY={keys}\nB: ABS=260800000000003\n'

    listing = "\n".join((XBOX, KEYBOARD, pad("Three fingers", "e520 10000 0 0 0 0"),
                         pad("Two fingers", "2420 10000 0 0 0 0")))
    with mock.patch.object(cs.os, "access", return_value=True):
        assert cs.touchpads(listing) == [cs.Controller("Three fingers", True)]


def test_only_real_controllers_are_listed():
    listing = "\n".join((KEYBOARD, MOTION, XBOX))
    with mock.patch.object(cs.os, "access", return_value=False) as access:
        assert cs.connected(listing) == [cs.Controller("Microsoft X-Box 360 pad", False)]
        access.assert_called_once_with("/dev/input/event20", os.R_OK)
    assert cs.connected("") == []
