"""Settings turns on a soft-blocked Bluetooth radio by unblocking it first.

rfkill, BlueZ and the clock are mocked; no host radio is touched.
"""
import os
import tempfile
import unittest
from unittest import mock

from ricebowl.de import settings_backend as backend


def rfkill_tree(root, soft, hard="0"):
    entry = os.path.join(root, "rfkill0")
    os.makedirs(entry)
    for name, value in (("type", "bluetooth"), ("soft", soft), ("hard", hard)):
        with open(os.path.join(entry, name), "w", encoding="ascii") as handle:
            handle.write(value + "\n")


class SettingsBluetoothUnblockTests(unittest.TestCase):
    def test_soft_and_hard_block_are_read_from_sysfs(self):
        with tempfile.TemporaryDirectory() as root:
            rfkill_tree(root, "1")
            self.assertTrue(backend.bluetooth_soft_blocked(root))
        with tempfile.TemporaryDirectory() as root:
            rfkill_tree(root, "1", hard="1")
            self.assertFalse(backend.bluetooth_soft_blocked(root))
        with tempfile.TemporaryDirectory() as root:
            rfkill_tree(root, "0")
            self.assertFalse(backend.bluetooth_soft_blocked(root))

    def test_a_missing_adapter_with_a_soft_block_reads_as_off(self):
        with (
            mock.patch("ricebowl.bluetooth_dbus.snapshot", side_effect=RuntimeError("none")),
            mock.patch.object(backend, "bluetooth_soft_blocked", return_value=True),
        ):
            state = backend.bluetooth_snapshot()
        self.assertEqual(state, {"powered": False, "adapter": backend.BLOCKED_ADAPTER,
                                 "devices": []})

    def test_turning_on_unblocks_then_powers_the_adapter(self):
        blocked = {"powered": False, "adapter": backend.BLOCKED_ADAPTER, "devices": []}
        off = {"powered": False, "adapter": "/org/bluez/hci0", "devices": []}
        on = {"powered": True, "adapter": "/org/bluez/hci0", "devices": []}
        with (
            mock.patch.object(backend, "bluetooth_snapshot", side_effect=[blocked, off, on]),
            mock.patch.object(backend.subprocess, "run") as run,
            mock.patch("time.sleep"),
            mock.patch("ricebowl.bluetooth_dbus.set_power") as setter,
        ):
            result = backend.set_bluetooth_power(True, expected=False,
                                                 expected_adapter=backend.BLOCKED_ADAPTER)
        self.assertEqual(result, on)
        self.assertEqual(run.call_args.args[0], ["rfkill", "unblock", "bluetooth"])
        setter.assert_called_once_with("/org/bluez/hci0", True)

    def test_a_missing_rfkill_is_reported_and_nothing_is_powered(self):
        blocked = {"powered": False, "adapter": backend.BLOCKED_ADAPTER, "devices": []}
        with (
            mock.patch.object(backend, "bluetooth_snapshot", return_value=blocked),
            mock.patch.object(backend.subprocess, "run", side_effect=FileNotFoundError),
            mock.patch("ricebowl.bluetooth_dbus.set_power") as setter,
        ):
            with self.assertRaisesRegex(backend.SettingsError, "rfkill is not installed"):
                backend.set_bluetooth_power(True, expected=False)
        setter.assert_not_called()


if __name__ == "__main__":
    unittest.main()
