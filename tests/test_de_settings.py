"""RiceSpice settings action boundaries and truthful native menu integration."""

import json
import os
import unittest
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
from unittest import mock

from ricebowl.cli import main
from ricebowl.de import recipes, settings, settings_backend as backend


EXAMPLE = Path(__file__).parents[1] / "examples/wayland/quick-controls.json"


class RiceSpiceSettingsTests(unittest.TestCase):
    def test_sections_cover_real_and_delegated_settings_without_background_services(self):
        keys = [section[0] for section in settings.SECTIONS]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(set(keys), {
            "network", "audio", "notifications", "bluetooth", "displays", "input",
            "accessibility", "timezone", "power", "appearance",
            "region", "users", "updates", "printers", "defaults", "keybinds",
        })
        self.assertEqual(set(backend.EXTERNAL_PAGES), {
            "connections", "displays", "input", "accessibility", "timezone",
            "luna_creator",
        })

    def test_saved_network_profiles_activate_by_uuid_without_secrets(self):
        wired = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
        vpn = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
        rows = (f"{wired}:802-3-ethernet:Office\\:LAN:enp1s0\n"
                f"{vpn}:vpn:Mullvad\\\\test:--\n")
        active = {wired}
        commands = []

        def nmcli(*args, mutate=False):
            commands.append((args, mutate))
            if args[-2:] == ("show", "--active"):
                return "\n".join(sorted(active))
            if args[-2:] == ("con", "show"):
                return rows
            if args == ("con", "up", "uuid", vpn):
                active.add(vpn)
                return ""
            if args == ("con", "down", "uuid", wired):
                active.remove(wired)
                return ""
            self.fail(f"Unexpected NetworkManager operation: {args}")

        with mock.patch.object(backend, "_nmcli_profile", side_effect=nmcli):
            before = backend.connection_profiles()
            self.assertEqual(before[0]["name"], "Office:LAN")
            self.assertEqual(before[1]["name"], "Mullvad\\test")
            self.assertEqual(backend.set_connection_profile(vpn, True, expected=False)["active"], True)
            self.assertFalse(backend.set_connection_profile(wired, False, expected=True)["active"])
            with self.assertRaisesRegex(backend.SettingsError, "changed"):
                backend.set_connection_profile(vpn, True, expected=False)
            with self.assertRaises(backend.SettingsError):
                backend.set_connection_profile("--help", True, expected=False)
        self.assertIn((("con", "up", "uuid", vpn), True), commands)
        self.assertIn((("con", "down", "uuid", wired), True), commands)
        self.assertFalse(any("password" in str(item).lower() for item in commands))

    def test_network_profile_parser_rejects_ambiguous_malformed_inventory(self):
        wired = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
        with mock.patch.object(backend, "_nmcli_profile", side_effect=lambda *args, **kwargs:
                               f"{wired}:vpn:Work:--\n{wired}:vpn:Work 2:--" if args[-2:] ==
                               ("con", "show") else ""):
            with self.assertRaisesRegex(backend.SettingsError, "duplicate"):
                backend.connection_profiles()
        for bad in ("broken\\escape", "trailing\\", "a:b:c"):
            with self.subTest(bad=bad), self.assertRaises(backend.SettingsError):
                if bad == "a:b:c":
                    with mock.patch.object(backend, "_nmcli_profile", side_effect=lambda *a, **kw:
                                           bad if a[-2:] == ("con", "show") else ""):
                        backend.connection_profiles()
                else:
                    backend._terse_fields(bad)

    def test_external_tools_are_allowlisted_and_not_shell_interpreted(self):
        with mock.patch.object(backend.shutil, "which", side_effect=lambda name:
                               "/usr/bin/" + name if name == "wdisplays" else None), \
                mock.patch.object(backend.subprocess, "Popen") as opened:
            self.assertEqual(backend.external_tool("displays"), ("wdisplays",))
            backend.open_external("displays")
            self.assertEqual(opened.call_args.args[0], ["wdisplays"])
            self.assertNotIn("shell", opened.call_args.kwargs)
            with self.assertRaises(backend.SettingsError):
                backend.open_external("input")
        with self.assertRaises(backend.SettingsError):
            backend.open_external("../../tmp/evil")

    def test_luna_wallpaper_editor_is_allowlisted_and_never_shell_interpreted(self):
        with mock.patch.object(backend.shutil, "which", side_effect=lambda name:
                               "/usr/bin/ricebowl" if name == "ricebowl" else None), \
             mock.patch.object(backend.subprocess, "Popen") as opened:
            self.assertEqual(backend.external_tool("luna_creator"),
                             ("ricebowl", "creator"))
            backend.open_external("luna_creator")
            self.assertEqual(opened.call_args.args[0], ["ricebowl", "creator"])
            self.assertNotIn("shell", opened.call_args.kwargs)
        with mock.patch.object(backend.shutil, "which", return_value=None), \
             mock.patch.object(backend.subprocess, "Popen") as opened:
            self.assertIsNone(backend.external_tool("luna_creator"))
            with self.assertRaises(backend.SettingsError):
                backend.open_external("luna_creator")
            opened.assert_not_called()

    def test_wifi_change_guards_stale_state_and_verifies_postcondition(self):
        with mock.patch.object(backend, "wifi_state", side_effect=[True, False]), \
                mock.patch.object(backend, "_nmcli", return_value="") as run:
            self.assertFalse(backend.set_wifi(False, expected=True))
            run.assert_called_once_with("radio", "wifi", "off")
        with mock.patch.object(backend, "wifi_state", return_value=False), \
                mock.patch.object(backend, "_nmcli") as run:
            with self.assertRaisesRegex(backend.SettingsError, "changed"):
                backend.set_wifi(False, expected=True)
            run.assert_not_called()
        with self.assertRaises(backend.SettingsError):
            backend.set_wifi(1, expected=True)

    def test_network_inventory_is_bounded_by_existing_networkmanager_reader(self):
        from ricebowl.hardware_status import WifiNetwork

        rows = (WifiNetwork("Home", 90, "WPA2", True),
                WifiNetwork("Guest", 62, "", False))
        with mock.patch.object(backend, "wifi_state", return_value=True), \
                mock.patch("ricebowl.hardware_status.read_wifi_networks", return_value=rows) as scan:
            self.assertEqual(backend.wifi_snapshot(rescan=True)["networks"], [
                {"ssid": "Home", "signal": 90, "security": "WPA2", "connected": True},
                {"ssid": "Guest", "signal": 62, "security": "", "connected": False},
            ])
            scan.assert_called_once_with(rescan=True, fail_on_error=True)
        with mock.patch.object(backend, "wifi_state", return_value=False), \
                mock.patch("ricebowl.hardware_status.read_wifi_networks") as scan:
            self.assertEqual(backend.wifi_snapshot(), {"enabled": False, "networks": []})
            scan.assert_not_called()
        with self.assertRaises(backend.SettingsError):
            backend.wifi_snapshot(rescan="yes")

    def test_wifi_scan_real_adapter_distinguishes_outage_from_no_access_points(self):
        """No mock of the adapter: verify the RiceSpice -> shared reader boundary."""
        from ricebowl import hardware_status

        with mock.patch.object(backend, "wifi_state", return_value=True):
            with mock.patch.object(hardware_status.shutil, "which", return_value=None), \
                 mock.patch.object(hardware_status, "_run") as scan:
                with self.assertRaisesRegex(backend.SettingsError, "scan unavailable"):
                    backend.wifi_snapshot()
                scan.assert_not_called()
                self.assertEqual(hardware_status.read_wifi_networks(), ())

            with mock.patch.object(hardware_status.shutil, "which", return_value="/usr/bin/nmcli"), \
                 mock.patch.object(hardware_status, "_run", return_value=None) as scan:
                with self.assertRaisesRegex(backend.SettingsError, "scan unavailable"):
                    backend.wifi_snapshot(rescan=True)
                self.assertEqual(scan.call_count, 1)
                self.assertEqual(hardware_status.read_wifi_networks(), ())

            # A genuine empty but successful nmcli response is *not* an outage.
            with mock.patch.object(hardware_status.shutil, "which", return_value="/usr/bin/nmcli"), \
                 mock.patch.object(hardware_status, "_run", return_value=""):
                self.assertEqual(backend.wifi_snapshot(), {"enabled": True, "networks": []})

    def test_wifi_scan_options_reject_non_boolean_before_touching_networkmanager(self):
        from ricebowl import hardware_status

        with mock.patch.object(hardware_status.shutil, "which") as lookup:
            with self.assertRaises(ValueError):
                hardware_status.read_wifi_networks(fail_on_error="yes")
            with self.assertRaises(ValueError):
                hardware_status.read_wifi_networks(rescan=1)
            lookup.assert_not_called()

    def test_wifi_scan_provider_loss_is_typed_and_not_a_false_empty_scan(self):
        import subprocess

        for failure in (OSError("NetworkManager disconnected"),
                        RuntimeError("provider stopped"),
                        subprocess.TimeoutExpired("nmcli", 3)):
            with self.subTest(failure=type(failure).__name__), \
                 mock.patch.object(backend, "wifi_state", return_value=True), \
                 mock.patch("ricebowl.hardware_status.read_wifi_networks",
                            side_effect=failure) as scan:
                with self.assertRaisesRegex(backend.SettingsError, "scan unavailable") as raised:
                    backend.wifi_snapshot(rescan=True)
                self.assertIs(raised.exception.__cause__, failure)
                scan.assert_called_once_with(rescan=True, fail_on_error=True)

    def test_connect_wifi_requires_fresh_visible_selection_and_readback(self):
        network = {"enabled": True, "networks": [
            {"ssid": "Guest", "signal": 62, "security": "", "connected": False}]}
        with mock.patch.object(backend, "wifi_snapshot", return_value=network), \
                mock.patch("ricebowl.hardware_status.connect_wifi", return_value=True) as join:
            self.assertTrue(backend.connect_visible_wifi("Guest"))
            join.assert_called_once_with("Guest")
            with self.assertRaisesRegex(backend.SettingsError, "scan again"):
                backend.connect_visible_wifi("Absent")
            with self.assertRaises(backend.SettingsError):
                backend.connect_visible_wifi("bad\x00ssid")
            join.assert_called_once()
        with mock.patch.object(backend, "wifi_snapshot", return_value=network), \
                mock.patch("ricebowl.hardware_status.connect_wifi", return_value=False):
            with self.assertRaisesRegex(backend.SettingsError, "verified"):
                backend.connect_visible_wifi("Guest")

    def test_wpa_password_stays_with_stdin_adapter_and_rejects_unsupported_networks(self):
        personal = {"enabled": True, "networks": [
            {"ssid": "Home", "signal": 78, "security": "WPA2", "connected": False}]}
        with mock.patch.object(backend, "wifi_snapshot", return_value=personal), \
                mock.patch("ricebowl.hardware_status.connect_wifi_secured",
                           return_value=True) as join:
            self.assertTrue(backend.connect_secure_visible_wifi("Home", "correct-passphrase"))
            join.assert_called_once_with("Home", "correct-passphrase")
            for invalid in ("short", "line\nbreaks", "x" * 64,
                            "é" * 40, "\ud800" * 12, None):
                with self.assertRaises(backend.SettingsError):
                    backend.connect_secure_visible_wifi("Home", invalid)
            with self.assertRaisesRegex(backend.SettingsError, "scan again"):
                backend.connect_secure_visible_wifi("Unknown", "correct-passphrase")
            join.assert_called_once()
        unsupported = {"enabled": True, "networks": [
            {"ssid": "Office", "signal": 70, "security": "WPA2 802.1X", "connected": False}]}
        with mock.patch.object(backend, "wifi_snapshot", return_value=unsupported), \
                mock.patch("ricebowl.hardware_status.connect_wifi_secured") as join:
            with self.assertRaisesRegex(backend.SettingsError, "external authentication"):
                backend.connect_secure_visible_wifi("Office", "correct-passphrase")
            join.assert_not_called()

    def test_bluetooth_unpaired_or_stale_devices_are_not_mutated(self):
        fixture = {"powered": True, "adapter": "/org/bluez/hci0", "devices": [
            {"address": "AA:BB:CC:DD:EE:FF", "paired": False,
             "connected": False, "label": "Phone"}]}
        with mock.patch.object(backend, "bluetooth_snapshot", return_value=fixture), \
                mock.patch("ricebowl.bluetooth_dbus.set_connection") as connect:
            with self.assertRaisesRegex(backend.SettingsError, "Pair"):
                backend.set_bluetooth_connection("AA:BB:CC:DD:EE:FF", True, expected=False)
            with self.assertRaisesRegex(backend.SettingsError, "changed"):
                backend.set_bluetooth_connection("AA:BB:CC:DD:EE:FF", False, expected=True)
            connect.assert_not_called()

    def test_bluetooth_power_has_concurrency_guard_and_postcondition(self):
        before = {"powered": False, "adapter": "/org/bluez/hci0", "devices": []}
        after = {**before, "powered": True}
        with mock.patch.object(backend, "bluetooth_snapshot", side_effect=[before, after]), \
                mock.patch("ricebowl.bluetooth_dbus.set_power") as change:
            self.assertEqual(backend.set_bluetooth_power(True, expected=False), after)
            change.assert_called_once_with("/org/bluez/hci0", True)
        with mock.patch.object(backend, "bluetooth_snapshot", return_value=after), \
                mock.patch("ricebowl.bluetooth_dbus.set_power") as change:
            with self.assertRaisesRegex(backend.SettingsError, "changed"):
                backend.set_bluetooth_power(False, expected=False)
            change.assert_not_called()

    def test_bluetooth_connection_uses_reviewed_adapter_and_verifies_postcondition(self):
        address = "AA:BB:CC:DD:EE:FF"
        before = {"powered": True, "adapter": "/org/bluez/hci0", "devices": [
            {"address": address, "paired": True, "connected": False, "label": "Phone"}]}
        after = {**before, "devices": [{**before["devices"][0], "connected": True}]}
        with mock.patch.object(backend, "bluetooth_snapshot", side_effect=[before, after]), \
             mock.patch("ricebowl.bluetooth_dbus.set_connection") as connect:
            self.assertEqual(backend.set_bluetooth_connection(
                address, True, expected=False,
                expected_adapter="/org/bluez/hci0"), after)
            connect.assert_called_once_with(
                address, True, expected_adapter="/org/bluez/hci0")

        replaced = {**after, "adapter": "/org/bluez/hci1"}
        with mock.patch.object(backend, "bluetooth_snapshot",
                               side_effect=[before, replaced]), \
             mock.patch("ricebowl.bluetooth_dbus.set_connection") as connect:
            with self.assertRaisesRegex(backend.SettingsError, "adapter changed"):
                backend.set_bluetooth_connection(
                    address, True, expected=False,
                    expected_adapter="/org/bluez/hci0")
            connect.assert_called_once_with(
                address, True, expected_adapter="/org/bluez/hci0")

    def test_stale_bluetooth_adapter_from_ui_never_calls_bluez(self):
        addr = "AA:BB:CC:DD:EE:FF"
        current = {"powered": True, "adapter": "/org/bluez/hci1", "devices": [
            {"address": addr, "paired": True, "connected": False, "label": "Phone"}]}
        with mock.patch.object(backend, "bluetooth_snapshot", return_value=current), \
             mock.patch("ricebowl.bluetooth_dbus.set_connection") as connect, \
             mock.patch("ricebowl.bluetooth_dbus.set_power") as power:
            with self.assertRaisesRegex(backend.SettingsError, "adapter changed"):
                backend.set_bluetooth_connection(
                    addr, True, expected=False, expected_adapter="/org/bluez/hci0")
            with self.assertRaisesRegex(backend.SettingsError, "adapter changed"):
                backend.set_bluetooth_power(
                    False, expected=True, expected_adapter="/org/bluez/hci0")
            connect.assert_not_called()
            power.assert_not_called()

    def test_bluetooth_ui_buttons_pass_original_adapter_instead_of_current_guess(self):
        from types import SimpleNamespace
        operations = {}
        current = {"powered": True, "adapter": "/org/bluez/hci0", "devices": [
            {"address": "AA:BB:CC:DD:EE:FF", "paired": True,
             "connected": False, "label": "Phone"}]}
        page = SimpleNamespace()
        page._button = lambda label, callback, **_kw: operations.setdefault(label, callback)
        page._text = lambda *_args, **_kw: None
        page._state = lambda _message: None
        page._show_content = lambda: None
        page.show_page = lambda _page: None
        page._background = lambda work, done: done(work())

        class Button:
            def __init__(self, label=""):
                self.label = label

            def connect(self, _signal, callback):
                operations.setdefault(self.label, lambda: callback(self))

        class Box:
            def __init__(self, **_kw):
                pass

            def pack_start(self, *_args):
                pass

        page.Gtk = SimpleNamespace(
            Box=Box, Button=Button, Orientation=SimpleNamespace(HORIZONTAL=0))
        page.content = Box()
        with mock.patch.object(backend, "bluetooth_snapshot", return_value=current), \
             mock.patch.object(backend, "set_bluetooth_connection",
                               return_value=current) as connect, \
             mock.patch.object(backend, "set_bluetooth_power",
                               return_value=current) as power:
            settings.RiceSpiceWindow._bluetooth(page)
            operations["Connect"]()
            operations["Turn Bluetooth off"]()
        connect.assert_called_once_with(
            "AA:BB:CC:DD:EE:FF", True, expected=False,
            expected_adapter="/org/bluez/hci0")
        power.assert_called_once_with(
            False, expected=True, expected_adapter="/org/bluez/hci0")

    def test_bluetooth_power_cannot_report_success_for_replaced_adapter(self):
        before = {"powered": False, "adapter": "/org/bluez/hci0", "devices": []}
        replacement = {"powered": True, "adapter": "/org/bluez/hci1", "devices": []}
        with mock.patch.object(backend, "bluetooth_snapshot",
                               side_effect=[before, replacement]), \
             mock.patch("ricebowl.bluetooth_dbus.set_power") as change:
            with self.assertRaisesRegex(backend.SettingsError, "adapter changed"):
                backend.set_bluetooth_power(True, expected=False)
            change.assert_called_once_with("/org/bluez/hci0", True)

    def test_mutated_radio_state_is_indeterminate_when_provider_dies_during_readback(self):
        with mock.patch.object(backend, "wifi_state",
                               side_effect=[False, backend.SettingsError("NM gone")]), \
             mock.patch.object(backend, "_nmcli") as change:
            with self.assertRaisesRegex(backend.SettingsError,
                                        "may have changed; verification unavailable"):
                backend.set_wifi(True, expected=False)
            change.assert_called_once_with("radio", "wifi", "on")
        # Failure before a write never attempts to change radio state.
        with mock.patch.object(backend, "wifi_state",
                               side_effect=backend.SettingsError("NM gone")), \
             mock.patch.object(backend, "_nmcli") as change:
            with self.assertRaises(backend.SettingsError):
                backend.set_wifi(True, expected=False)
            change.assert_not_called()

    def test_bluez_postwrite_provider_loss_never_claims_definite_failure(self):
        before = {"powered": False, "adapter": "/org/bluez/hci0", "devices": []}
        with mock.patch.object(backend, "bluetooth_snapshot",
                               side_effect=[before, backend.SettingsError("BlueZ gone")]), \
             mock.patch("ricebowl.bluetooth_dbus.set_power") as change:
            with self.assertRaisesRegex(backend.SettingsError,
                                        "power may have changed; verification unavailable"):
                backend.set_bluetooth_power(True, expected=False)
            change.assert_called_once_with("/org/bluez/hci0", True)

        addr = "AA:BB:CC:DD:EE:FF"
        connected_before = {"powered": True, "adapter": "/org/bluez/hci0",
                            "devices": [{"address": addr, "paired": True,
                                         "connected": False, "label": "Phone"}]}
        with mock.patch.object(backend, "bluetooth_snapshot",
                               side_effect=[connected_before,
                                            backend.SettingsError("BlueZ gone")]), \
             mock.patch("ricebowl.bluetooth_dbus.set_connection") as connect:
            with self.assertRaisesRegex(backend.SettingsError,
                                        "connection may have changed; verification unavailable"):
                backend.set_bluetooth_connection(
                    addr, True, expected=False, expected_adapter="/org/bluez/hci0")
            connect.assert_called_once_with(
                addr, True, expected_adapter="/org/bluez/hci0")

    def test_bluez_noop_readback_loss_does_not_claim_an_unverified_mutation(self):
        before = {"powered": False, "adapter": "/org/bluez/hci0", "devices": []}
        with mock.patch.object(backend, "bluetooth_snapshot",
                               side_effect=[before, backend.SettingsError("BlueZ gone")]), \
             mock.patch("ricebowl.bluetooth_dbus.set_power") as change:
            with self.assertRaisesRegex(backend.SettingsError, "BlueZ gone"):
                backend.set_bluetooth_power(False, expected=False)
            change.assert_not_called()

    def test_suspend_refused_in_nested_preview_without_command(self):
        with mock.patch.object(backend.subprocess, "run") as run:
            with self.assertRaisesRegex(backend.SettingsError, "nested"):
                backend.power_action("suspend", nested=True)
            with self.assertRaises(backend.SettingsError):
                backend.power_action("shutdown-now")
            run.assert_not_called()

    def test_suspend_locks_before_requesting_logind_and_lock_reports_success(self):
        result = mock.Mock(returncode=0, stdout=b's "yes"\n', stderr=b"")
        with mock.patch.object(backend.shutil, "which",
                               side_effect=lambda name: "/usr/bin/" + name), \
             mock.patch.object(backend.subprocess, "run", return_value=result) as run, \
             mock.patch.dict(backend.os.environ, {"RICEBOWL_DE_NESTED": "0"}):
            backend.power_action("lock")
            self.assertEqual(run.call_args.args[0], ["/usr/bin/swaylock", "-f"])
            run.reset_mock()
            backend.power_action("suspend")
            # LX3: logind over D-Bus (busctl); loginctl has no suspend verb.
            calls = [call.args[0] for call in run.call_args_list]
            self.assertEqual([call[7] if call[0].endswith("busctl") else call for call in calls],
                             ["CanSuspend", ["/usr/bin/swaylock", "-f"], "Suspend"])
            self.assertEqual(calls[-1][-2:], ["b", "true"])

    def test_suspend_refuses_failed_or_unavailable_screen_lock(self):
        with mock.patch.object(backend.shutil, "which",
                               side_effect=lambda name: None if name == "swaylock"
                               else "/usr/bin/" + name), \
             mock.patch.object(backend.subprocess, "run") as run:
            with self.assertRaisesRegex(backend.SettingsError, "swaylock"):
                backend.power_action("suspend")
            run.assert_not_called()
        def lock_fails(argv, **_kw):
            if argv[0].endswith("busctl"):
                return mock.Mock(returncode=0, stdout=b's "yes"', stderr=b"")
            return mock.Mock(returncode=1)

        with mock.patch.object(backend.shutil, "which",
                               side_effect=lambda name: "/usr/bin/" + name), \
             mock.patch.object(backend.subprocess, "run", side_effect=lock_fails) as run, \
             mock.patch.dict(backend.os.environ, {"RICEBOWL_DE_NESTED": "0"}):
            with self.assertRaisesRegex(backend.SettingsError, "lock failed"):
                backend.power_action("suspend")
            # CanSuspend, then the failed lock; Suspend itself is never called.
            self.assertEqual(run.call_count, 2)
            self.assertEqual(run.call_args.args[0], ["/usr/bin/swaylock", "-f"])

    def test_suspend_refuses_lock_timeout_without_contacting_logind(self):
        import subprocess
        with mock.patch.object(backend.shutil, "which",
                               side_effect=lambda name: "/usr/bin/" + name), \
             mock.patch.object(backend.subprocess, "run", side_effect=lambda argv, **_kw: (
                 mock.Mock(returncode=0, stdout=b's "yes"', stderr=b"")
                 if argv[0].endswith("busctl")
                 else (_ for _ in ()).throw(subprocess.TimeoutExpired("swaylock", 8)))) as run, \
             mock.patch.dict(backend.os.environ, {"RICEBOWL_DE_NESTED": "0"}):
            with self.assertRaisesRegex(backend.SettingsError, "lock failed"):
                backend.power_action("suspend")
            # Only the read-only CanSuspend reached logind; Suspend never did.
            self.assertEqual(run.call_count, 2)

    def test_power_snapshot_shows_real_battery_and_missing_profile_service(self):
        from ricebowl.hardware_status import BatteryState

        with mock.patch("ricebowl.hardware_status.read_power_profiles",
                        return_value=(None, ())), \
                mock.patch("ricebowl.hardware_status.read_battery",
                           return_value=BatteryState(71, True, "Charging")):
            self.assertEqual(backend.power_snapshot(), {
                "current": None, "supported": (),
                "battery": {"percent": 71, "charging": True, "label": "Charging"},
            })
        with mock.patch("ricebowl.hardware_status.read_power_profiles",
                        return_value=("balanced", ("balanced",))), \
                mock.patch("ricebowl.hardware_status.read_battery", return_value=None):
            self.assertIsNone(backend.power_snapshot()["battery"])

    def test_power_provider_loss_is_typed_and_never_claims_success(self):
        import subprocess

        with mock.patch("ricebowl.hardware_status.read_power_profiles",
                        side_effect=OSError("provider offline")), \
             mock.patch("ricebowl.hardware_status.read_battery") as battery:
            with self.assertRaisesRegex(backend.SettingsError,
                                        "Power profile provider unavailable"):
                backend.power_snapshot()
            battery.assert_not_called()

        with mock.patch("ricebowl.hardware_status.read_power_profiles",
                        return_value=("balanced", ("balanced",))), \
             mock.patch("ricebowl.hardware_status.read_battery",
                        side_effect=RuntimeError("battery provider lost")):
            with self.assertRaisesRegex(backend.SettingsError,
                                        "Battery provider unavailable"):
                backend.power_snapshot()

        for failure in (OSError("power daemon gone"), RuntimeError("no bus"),
                        subprocess.TimeoutExpired("powerprofilesctl", 3)):
            with self.subTest(failure=type(failure).__name__), \
                 mock.patch("ricebowl.hardware_status.read_power_profiles",
                            side_effect=failure), \
                 mock.patch("ricebowl.hardware_status.set_power_profile") as change:
                with self.assertRaisesRegex(backend.SettingsError,
                                            "unavailable; refresh before applying") as raised:
                    backend.set_power_profile("power-saver", expected="balanced")
                self.assertIs(raised.exception.__cause__, failure)
                change.assert_not_called()

        with mock.patch("ricebowl.hardware_status.read_power_profiles",
                        side_effect=[("balanced", ("balanced", "power-saver")),
                                     OSError("provider disappeared after mutation")]) as read, \
             mock.patch("ricebowl.hardware_status.set_power_profile") as change:
            with self.assertRaisesRegex(backend.SettingsError,
                                        "may have changed; verification unavailable") as raised:
                backend.set_power_profile("power-saver", expected="balanced")
            self.assertIsInstance(raised.exception.__cause__, OSError)
            self.assertEqual(read.call_count, 2)
            change.assert_called_once_with("power-saver")

    def test_power_profile_change_requires_fresh_supported_state_and_readback(self):
        with mock.patch("ricebowl.hardware_status.read_power_profiles",
                        side_effect=[("balanced", ("balanced", "power-saver")),
                                     ("power-saver", ("balanced", "power-saver"))]), \
                mock.patch("ricebowl.hardware_status.set_power_profile") as change:
            self.assertEqual(backend.set_power_profile("power-saver", expected="balanced"),
                             "power-saver")
            change.assert_called_once_with("power-saver")
        with mock.patch("ricebowl.hardware_status.read_power_profiles",
                        return_value=("balanced", ("balanced", "power-saver"))), \
                mock.patch("ricebowl.hardware_status.set_power_profile") as change:
            with self.assertRaisesRegex(backend.SettingsError, "changed"):
                backend.set_power_profile("power-saver", expected="performance")
            with self.assertRaisesRegex(backend.SettingsError, "not supported"):
                backend.set_power_profile("performance", expected="balanced")
            with self.assertRaises(backend.SettingsError):
                backend.set_power_profile(1, expected="balanced")
            change.assert_not_called()
        with mock.patch("ricebowl.hardware_status.read_power_profiles",
                        side_effect=[("balanced", ("balanced", "power-saver")),
                                     ("balanced", ("balanced", "power-saver"))]), \
                mock.patch("ricebowl.hardware_status.set_power_profile"):
            with self.assertRaisesRegex(backend.SettingsError, "verified"):
                backend.set_power_profile("power-saver", expected="balanced")

    def test_timezone_inventory_and_guarded_polkit_change(self):
        rows = "Europe/Berlin\nUTC\nAmerica/New_York"
        with mock.patch.object(backend, "_timedatectl", side_effect=["UTC", rows]) as call:
            self.assertEqual(backend.timezone_snapshot(), {
                "current": "UTC", "zones": ("America/New_York", "Europe/Berlin", "UTC")})
            self.assertEqual(call.call_args_list, [
                mock.call("show", "-p", "Timezone", "--value"),
                mock.call("list-timezones", "--no-pager")])
        with mock.patch.object(backend, "_timedatectl", side_effect=["UTC", rows,
                                                                      "", "Europe/Berlin"]) as call:
            self.assertEqual(backend.set_timezone("Europe/Berlin", expected="UTC"),
                             "Europe/Berlin")
            self.assertEqual(call.call_args_list[2], mock.call("set-timezone", "Europe/Berlin"))

        with mock.patch.object(backend, "_timedatectl") as run:
            for name in ("../../etc/passwd", "UTC; whoami", "No Such Zone", "x\x00", None):
                if name == "No Such Zone":
                    continue  # Valid syntax but not in the system inventory.
                with self.assertRaises(backend.SettingsError):
                    backend.set_timezone(name, expected="UTC")
            run.assert_not_called()
        with mock.patch.object(backend, "timezone_snapshot", return_value={
                    "current": "Europe/Berlin", "zones": ("Europe/Berlin", "UTC")}), \
                mock.patch.object(backend, "_timedatectl") as run:
            with self.assertRaisesRegex(backend.SettingsError, "changed"):
                backend.set_timezone("UTC", expected="America/New_York")
            with self.assertRaisesRegex(backend.SettingsError, "system list"):
                backend.set_timezone("America/New_York", expected="Europe/Berlin")
            run.assert_not_called()
        with mock.patch.object(backend, "_timedatectl", side_effect=["UTC", "UTC\nEurope/Berlin",
                                                                      "", "UTC"]):
            with self.assertRaisesRegex(backend.SettingsError, "verification"):
                backend.set_timezone("Europe/Berlin", expected="UTC")
        with mock.patch.object(backend, "_timedatectl", side_effect=["UTC", "UTC\n.."]):
            with self.assertRaisesRegex(backend.SettingsError, "invalid"):
                backend.timezone_snapshot()

    def test_ntp_is_explicit_system_wide_and_verified(self):
        with mock.patch.object(backend, "_timedatectl",
                               return_value="CanNTP=yes\nNTP=no") as query:
            self.assertEqual(backend.ntp_snapshot(), {"available": True, "enabled": False})
            query.assert_called_once_with("show", "-p", "CanNTP", "-p", "NTP")
        with mock.patch.object(backend, "_timedatectl", side_effect=[
                "CanNTP=yes\nNTP=no", "", "CanNTP=yes\nNTP=yes"]) as timedated:
            self.assertEqual(backend.set_ntp(True, expected=False)["enabled"], True)
            self.assertEqual(timedated.call_args_list[1], mock.call("set-ntp", "true"))
        with mock.patch.object(backend, "ntp_snapshot", return_value={
                "available": True, "enabled": True}), \
                mock.patch.object(backend, "_timedatectl") as changed:
            with self.assertRaisesRegex(backend.SettingsError, "changed"):
                backend.set_ntp(True, expected=False)
            changed.assert_not_called()
        with mock.patch.object(backend, "ntp_snapshot", return_value={
                "available": False, "enabled": False}), \
                mock.patch.object(backend, "_timedatectl") as changed:
            with self.assertRaisesRegex(backend.SettingsError, "does not offer"):
                backend.set_ntp(True, expected=False)
            changed.assert_not_called()
        with mock.patch.object(backend, "_timedatectl", return_value="NTP=maybe\nCanNTP=yes"):
            with self.assertRaisesRegex(backend.SettingsError, "invalid"):
                backend.ntp_snapshot()
        with self.assertRaises(backend.SettingsError):
            backend.set_ntp("true", expected=False)

    def test_manual_system_clock_is_guarded_and_readback_verified(self):
        target = datetime(2026, 11, 8, 10, 30, 0)

        class Clock:
            @staticmethod
            def strptime(value, pattern):
                return datetime.strptime(value, pattern)

            @staticmethod
            def now():
                return target

        with mock.patch.object(backend, "datetime", Clock), \
                mock.patch.object(backend, "_timedatectl", side_effect=[
                    "CanNTP=yes\nNTP=no", "", "CanNTP=yes\nNTP=no"]) as timedated:
            self.assertEqual(backend.set_system_clock("2026-11-08 10:30:00"),
                             "2026-11-08 10:30:00")
            self.assertEqual(timedated.call_args_list, [
                mock.call("show", "-p", "CanNTP", "-p", "NTP"),
                mock.call("set-time", "2026-11-08 10:30:00"),
                mock.call("show", "-p", "CanNTP", "-p", "NTP"),
            ])
        with mock.patch.object(backend, "_timedatectl") as timedated:
            for invalid in ("not-a-date", "2026-99-08 10:30:00", "2000-02-31 10:30:00",
                            "; rm -rf /", "2026-11-08 10:30", None):
                with self.subTest(invalid=invalid), self.assertRaises(backend.SettingsError):
                    backend.set_system_clock(invalid)
            timedated.assert_not_called()
        with mock.patch.object(backend, "ntp_snapshot", return_value={
                "available": True, "enabled": True}), \
                mock.patch.object(backend, "_timedatectl") as timedated:
            with self.assertRaisesRegex(backend.SettingsError, "Automatic time"):
                backend.set_system_clock("2026-11-08 10:30:00")
            timedated.assert_not_called()

    def test_native_and_fallback_settings_actions_use_fixed_command(self):
        original = json.loads(EXAMPLE.read_text())
        parsed = recipes.parse(json.dumps(original).encode())
        self.assertIn("settings", parsed.menu[1][0].actions)
        actions = ET.fromstring(recipes.labwc_menu(parsed)).find("menu").find("menu")
        self.assertEqual(actions.findall("item")[-1].find("action").attrib,
                         {"name": "Execute", "command": "ricebowl de settings"})
        original["menu"]["groups"][0]["actions"][-1] = "settings; curl malicious"
        with self.assertRaises(recipes.RecipeError):
            recipes.parse(json.dumps(original).encode())
        # A live host session exports its rice; the default launch must not follow it.
        with mock.patch.dict(os.environ), mock.patch("ricebowl.de.settings.launch") as launch:
            os.environ.pop("RICEBOWL_DE_RECIPE", None)
            self.assertEqual(main(["de", "settings"]), 0)
            launch.assert_called_once_with()
        with mock.patch("sys.stderr"):
            self.assertEqual(main(["de", "settings", "--nested"]), 1)
        with mock.patch("ricebowl.de.settings._gtk_modules", side_effect=ValueError("missing Gtk")), \
                mock.patch("sys.stderr"):
            self.assertEqual(main(["de", "settings"]), 1)


if __name__ == "__main__":
    unittest.main()
