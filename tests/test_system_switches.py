"""Firewall, firmware and game mode: real states, refusals and the way back."""
import json
import subprocess
from unittest import mock

import pytest

from ricebowl.de import firewall, firmware, game_mode, notifications
from ricebowl.de import settings_backend as backend


def done(code=0, out="", err=""):
    return subprocess.CompletedProcess([], code, out, err)


def tools(*names):
    return lambda name, path=None: f"/usr/bin/{name}" if name in names else None


# --- firewall ---------------------------------------------------------------

class Machine:
    """ufw or firewalld with a real on/off state behind the commands."""

    def __init__(self, folder, tool="ufw", policy="DROP"):
        self.conf, self.tool, self.calls = folder / "ufw.conf", tool, []
        self.active, self.refuse, self.stuck = False, None, False
        self.conf.write_text("# comment\nENABLED=no\nLOGLEVEL=low\n")
        (folder / "default").write_text(f'DEFAULT_INPUT_POLICY="{policy}"\n')

    def __call__(self, argv, **_options):
        self.calls.append(argv)
        if argv[0] == "systemctl":
            return done(0 if argv[1] == "is-enabled" or (argv[-1] == "firewalld" and self.active)
                        else 3)
        assert argv[0] == "pkexec"
        if self.refuse is not None:
            return self.refuse
        self.active = "enable" in argv
        if self.tool == "ufw" and not self.stuck:
            self.conf.write_text(f"ENABLED={'yes' if self.active else 'no'}\n")
        return done()


@pytest.fixture
def machine(tmp_path, monkeypatch):
    monkeypatch.setattr(firewall, "UFW_STATE", tmp_path / "ufw.conf")
    monkeypatch.setattr(firewall, "UFW_DEFAULTS", tmp_path / "default")
    return Machine(tmp_path)


def test_ufw_is_switched_on_and_off_and_read_back(machine):
    here = {"which": tools("ufw", "pkexec"), "runner": machine}
    assert firewall.state(**here) == firewall.State("ufw", False, True)
    assert firewall.switch(True, **here).enabled
    assert ["pkexec", "ufw", "--force", "enable"] in machine.calls
    machine.calls.clear()
    assert firewall.switch(True, **here).enabled
    assert machine.calls == []  # already on: no password question
    assert not firewall.switch(False, **here).enabled


def test_firewalld_is_used_when_it_is_the_installed_one(machine):
    machine.tool = "firewalld"
    here = {"which": tools("firewall-cmd", "pkexec"), "runner": machine}
    assert firewall.state(**here) == firewall.State("firewalld", False)
    assert firewall.switch(True, **here) == firewall.State("firewalld", True)
    assert ["pkexec", "systemctl", "enable", "--now", "firewalld"] in machine.calls


@pytest.mark.parametrize(("answer", "message"), [
    (done(126), "refused"), (done(1, err="ERROR: no iptables\nmore"), "ERROR: no iptables")])
def test_a_refusal_changes_nothing_and_is_named(machine, answer, message):
    machine.refuse = answer
    with pytest.raises(firewall.FirewallError, match=message):
        firewall.switch(True, which=tools("ufw", "pkexec"), runner=machine)
    assert not firewall.state(which=tools("ufw"), runner=machine).enabled


def test_a_command_that_changes_nothing_is_no_success(machine):
    machine.stuck = True
    with pytest.raises(firewall.FirewallError, match="did not change"):
        firewall.switch(True, which=tools("ufw", "pkexec"), runner=machine)


def test_missing_tools_and_open_rules_are_reported(machine, tmp_path):
    assert firewall.state(which=tools(), runner=machine).tool is None
    with pytest.raises(firewall.FirewallError, match="No firewall"):
        firewall.switch(True, which=tools(), runner=machine)
    (tmp_path / "default").write_text('DEFAULT_INPUT_POLICY="ACCEPT"\n')
    assert firewall.state(which=tools("ufw"), runner=machine).blocks is False


# --- firmware ---------------------------------------------------------------

DEVICE = "0123456789abcdef0123456789abcdef01234567"


def answer(**changes):
    device = {"DeviceId": DEVICE, "Name": "System Firmware", "Version": "0.1.48",
              "Flags": ["internal", "updatable", "needs-reboot"],
              "Releases": [{"Version": "0.1.51", "Summary": "BIOS", "Urgency": "high"},
                           {"Version": "0.1.50", "Urgency": "low"}], **changes}
    return json.dumps({"Devices": [device]})


def test_offered_firmware_is_read_with_its_obstacle():
    item, = firmware.parse(answer())
    assert (item.name, item.version, item.latest) == ("System Firmware", "0.1.48", "0.1.51")
    assert item.security and item.after == "restart" and item.problem == ""
    item, = firmware.parse(answer(Problems=["require-ac-power"]))
    assert item.problem == "Connect the charger first."
    item, = firmware.parse(answer(Problems=["something-new"]))
    assert item.problem  # an unknown obstacle still blocks
    assert firmware.parse(answer(Releases=[])) == []
    assert firmware.parse(answer(DeviceId="--force")) == []
    for broken in ("", "[]", '{"Devices": 3}', '{"Devices": [1]}'):
        with pytest.raises(firmware.FirmwareError):
            firmware.parse(broken)


def test_the_network_is_used_only_when_asked():
    runner = mock.Mock(return_value=done(out='{"Devices": []}'))
    assert firmware.check(runner=runner) == []
    assert [call.args[0][1] for call in runner.call_args_list] == ["get-updates"]
    runner = mock.Mock(side_effect=[done(2), done(2)])  # recent enough, nothing to do
    assert firmware.check(refresh=True, runner=runner) == []
    runner = mock.Mock(return_value=done(1, '{"Error": {"Message": "no network"}}'))
    with pytest.raises(firmware.FirmwareError, match="no network"):
        firmware.check(refresh=True, runner=runner)


def test_only_the_confirmed_device_and_version_is_installed():
    item, = firmware.parse(answer())
    runner = mock.Mock(side_effect=[done(out=answer()), done()])
    assert firmware.install(item, runner=runner) == "restart"
    assert runner.call_args.args[0][:3] == ["fwupdmgr", "update", DEVICE]
    for now in (answer(Problems=["require-ac-power"]), answer(Releases=[{"Version": "9"}]),
                '{"Devices": []}'):
        runner = mock.Mock(return_value=done(out=now))
        with pytest.raises(firmware.FirmwareError):
            firmware.install(item, runner=runner)
        assert runner.call_count == 1  # nothing was installed
    runner = mock.Mock(side_effect=[done(out=answer()), done(1, err="Authentication refused")])
    with pytest.raises(firmware.FirmwareError, match="refused"):
        firmware.install(item, runner=runner)


# --- game mode --------------------------------------------------------------

@pytest.fixture
def desk(tmp_path, monkeypatch):
    """A power profile and Do Not Disturb that behave like the real services."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    now = {"profile": "balanced", "dnd": False, "supported": ["balanced", "performance"]}

    def set_profile(name, *, expected):
        assert now["profile"] == expected
        now["profile"] = name

    def set_dnd(value, *, expected=None):
        assert now["dnd"] == expected
        now["dnd"] = value

    monkeypatch.setattr(backend, "power_snapshot", lambda: {
        "current": now["profile"], "supported": now["supported"], "battery": None})
    monkeypatch.setattr(backend, "set_power_profile", set_profile)
    monkeypatch.setattr(notifications, "dnd_status", lambda: {"do_not_disturb": now["dnd"]})
    monkeypatch.setattr(notifications, "set_dnd", set_dnd)
    return now


def test_game_mode_brings_back_what_was_set_before(desk):
    assert game_mode.switch(True) == [] and game_mode.active()
    assert (desk["profile"], desk["dnd"]) == ("performance", True)
    assert game_mode.switch(True) == []  # twice changes nothing
    assert game_mode.switch(False) == [] and not game_mode.active()
    assert (desk["profile"], desk["dnd"]) == ("balanced", False)


def test_game_mode_leaves_the_owners_own_choices_alone(desk):
    desk["dnd"] = True
    game_mode.switch(True)
    desk["profile"] = "power-saver"  # changed by hand while playing
    game_mode.switch(False)
    assert (desk["profile"], desk["dnd"]) == ("power-saver", True)


def test_game_mode_names_the_part_that_is_missing(desk, monkeypatch):
    desk["supported"] = ["balanced"]
    assert game_mode.switch(True) == ["This computer has no performance profile."]
    assert desk["dnd"] and game_mode.active()
    game_mode.switch(False)
    monkeypatch.setattr(notifications, "dnd_status", mock.Mock(
        side_effect=notifications.NotificationBridgeError("no mako", "x")))
    with pytest.raises(game_mode.GameModeError):
        game_mode.switch(True)
    assert not game_mode.active()


def test_a_forgotten_game_mode_ends_at_the_next_login(desk, monkeypatch):
    game_mode.switch(True)
    monkeypatch.setattr(notifications, "dnd_status", mock.Mock(
        side_effect=notifications.NotificationBridgeError("not started yet", "x")))
    game_mode.end_leftover()
    assert desk["profile"] == "balanced" and not game_mode.active()
