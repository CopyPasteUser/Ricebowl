"""Headless GTK tests that DRIVE RiceSpice's real settings controls (SG2 gap 2/6/8).

Real Gtk widgets and the real `RiceSpiceWindow._background` worker/idle path are
used; only the settings backend boundary is replaced by a fake adapter. Each
control is clicked (`clicked`) and the visible label text, the re-rendered
readback and widget state are asserted for: verified success, typed
`SettingsDenied`, generic error, busy (second click refused, no second backend
call) and an indeterminate/stale outcome (shown once, never replayed).
"""

import dataclasses
import threading
import time
import tempfile
import unittest
from contextlib import ExitStack
from unittest import mock

from ricebowl import authorization
from ricebowl.de import settings
from ricebowl.de import settings_backend as backend
from ricebowl.de import system_switches_view as switches
from ricebowl.de.wayland_displays import Output

UNKNOWN = "Automatic time may have changed; outcome unknown; refresh before retrying"


class FakeAdapters:
    """Fake system services at the settings_backend boundary."""

    def __init__(self):
        self.wifi = True
        self.networks = []
        self.wifi_error = None
        self.ntp = True
        self.clock_ntp_value = None
        self.profiles = [{"name": "Home VPN", "kind": "vpn", "active": False,
                          "uuid": "11111111-2222-3333-4444-555555555555"}]
        self.bt = {"powered": True, "adapter": "/org/bluez/hci0", "devices": [
            {"label": "Headset", "address": "AA:BB:CC:DD:EE:FF",
             "paired": True, "connected": False}]}
        self.presets = []
        self.preset_error = None
        self.fail = None          # exception raised by the next mutation
        self.gate = None          # Event a mutation waits on (busy tests)
        self.calls = []

    def mutate(self, name, apply):
        self.calls.append(name)
        if self.gate is not None:
            self.gate.wait(5)
        if self.fail is not None:
            raise self.fail
        return apply()

    # --- reads -----------------------------------------------------------
    def wifi_snapshot(self, rescan=False):
        if self.wifi_error is not None:
            raise self.wifi_error
        return {"enabled": self.wifi, "networks": list(self.networks)}

    def connection_profiles(self):
        return [dict(item) for item in self.profiles]

    def bluetooth_snapshot(self):
        return {"powered": self.bt["powered"], "adapter": self.bt["adapter"],
                "devices": [dict(item) for item in self.bt["devices"]]}

    def timezone_snapshot(self):
        return {"current": "UTC", "zones": ("UTC",)}

    def ntp_snapshot(self):
        return {"available": True, "enabled": self.ntp}

    # --- mutations -------------------------------------------------------
    def set_wifi(self, enabled, *, expected):
        def apply():
            self.wifi = enabled
            return enabled
        return self.mutate("set_wifi", apply)

    def set_ntp(self, enabled, *, expected):
        def apply():
            self.ntp = enabled
            return {"available": True, "enabled": enabled}
        return self.mutate("set_ntp", apply)

    def set_system_clock(self, value, *, expected_ntp=False):
        def apply():
            self.clock_ntp_value = value
            return value
        return self.mutate("set_system_clock", apply)

    def set_connection_profile(self, uuid, enabled, *, expected):
        def apply():
            for item in self.profiles:
                if item["uuid"] == uuid:
                    item["active"] = enabled
            return dict(self.profiles[0])
        return self.mutate("set_connection_profile", apply)

    def set_bluetooth_power(self, enabled, *, expected, expected_adapter=None):
        def apply():
            self.bt["powered"] = enabled
            return self.bluetooth_snapshot()
        return self.mutate("set_bluetooth_power", apply)

    def set_bluetooth_connection(self, address, connected, *, expected,
                                 expected_adapter=None):
        def apply():
            for item in self.bt["devices"]:
                if item["address"] == address:
                    item["connected"] = connected
            return self.bluetooth_snapshot()
        return self.mutate("set_bluetooth_connection", apply)

    # --- display presets -------------------------------------------------
    def preset_load(self):
        if self.preset_error is not None:
            raise self.preset_error
        return [dict(item) for item in self.presets]

    def preset_save(self, entries, *, expected):
        def apply():
            self.presets = [dict(item) for item in entries]
            return entries
        return self.mutate("preset_save", apply)


class _GuiCase(unittest.TestCase):
    def setUp(self):
        try:
            self.Gtk, Gdk, self.GLib = settings._gtk_modules()
        except (ImportError, ValueError):
            self.skipTest("GTK introspection typelib is not installed")
        if not self.Gtk.init_check([])[0]:
            self.skipTest("GTK display is unavailable")
        self.fake = FakeAdapters()
        stack = ExitStack()
        self.addCleanup(stack.close)
        for name in ("wifi_snapshot", "connection_profiles", "bluetooth_snapshot",
                     "timezone_snapshot", "ntp_snapshot", "set_wifi", "set_ntp",
                     "set_system_clock", "set_connection_profile",
                     "set_bluetooth_power", "set_bluetooth_connection"):
            stack.enter_context(mock.patch.object(backend, name, getattr(self.fake, name)))
        stack.enter_context(mock.patch.object(backend, "external_tool", return_value=None))
        stack.enter_context(mock.patch.object(settings.wayland_displays, "_in_session",
                                              return_value=True))
        stack.enter_context(mock.patch.object(
            settings.wayland_displays, "inventory",
            return_value=(Output("HDMI-A-1", "1920x1080@60.000Hz", ("1920x1080@60.000Hz",), 1.0),)))
        connector = settings.display_power.Connector
        stack.enter_context(mock.patch.object(
            settings.display_power, "connectors",
            return_value=(connector("HDMI-A-1", True, "Example"), connector("eDP-1", False))))
        stack.enter_context(mock.patch.object(settings.network_details, "wired_devices",
                                              return_value=(("eth0", "No cable connected"),)))
        self.saved_off = stack.enter_context(mock.patch.object(settings.display_power, "save_off"))
        stack.enter_context(mock.patch.object(settings.display_power, "primary",
                                              return_value="DP-7"))
        stack.enter_context(mock.patch.object(settings.display_presets, "load",
                                              self.fake.preset_load))
        stack.enter_context(mock.patch.object(settings.display_presets, "save",
                                              self.fake.preset_save))
        stack.enter_context(mock.patch.object(settings.display_presets,
                                              "auto_trial_enabled", return_value=False))
        stack.enter_context(mock.patch.object(settings.display_restore, "plan",
                                              return_value=None))
        # Confirmation dialogs are real widgets in production; answer them here.
        self.answer = self.Gtk.ResponseType.YES
        stack.enter_context(mock.patch.object(
            self.Gtk.MessageDialog, "run", lambda _dialog: self.answer))
        self.window = settings.RiceSpiceWindow(self.Gtk, Gdk, self.GLib)
        self.addCleanup(self._close)
        self.pump(lambda: not self.window.busy)

    def _close(self):
        if self.fake.gate is not None:
            self.fake.gate.set()
        with mock.patch.object(self.Gtk, "main_quit"):   # no Gtk.main() is running
            self.window.window.destroy()
        self.pump(lambda: False, limit=5)

    def pump(self, condition, limit=400):
        """Run the GTK main context with a hard bound (about 2 s worst case)."""
        context = self.GLib.MainContext.default()
        for _ in range(limit):
            while context.pending():
                context.iteration(False)
            if condition():
                return True
            time.sleep(0.005)
        return condition()

    def widgets(self):
        found, queue = [], [self.window.content]
        while queue:
            widget = queue.pop()
            found.append(widget)
            if isinstance(widget, self.Gtk.Container):
                queue.extend(widget.get_children())
        return found

    def button(self, label):
        return next((w for w in self.widgets() if isinstance(w, self.Gtk.Button)
                     and w.get_label() == label), None)

    def texts(self):
        return [w.get_text() for w in self.widgets() if isinstance(w, self.Gtk.Label)]

    def status(self):
        return self.window.status.get_text()

    def open_page(self, page, ready_label):
        self.window.show_page(page)
        self.assertTrue(self.pump(lambda: self.button(ready_label) is not None),
                        f"{page} page never showed {ready_label!r}")
        self.assertFalse(self.window.busy)

    def click(self, label):
        button = self.button(label)
        self.assertIsNotNone(button, f"missing button {label!r}")
        self.assertTrue(button.get_sensitive())
        button.clicked()

    def settle(self):
        self.assertTrue(self.pump(lambda: not self.window.busy), "worker never finished")

    # The five-state matrix shared by every mutating control ---------------
    def drive_failure(self, page, label, exc, expected_text):
        self.open_page(page, label)
        self.fake.fail = exc
        self.click(label)
        self.assertTrue(self.pump(lambda: self.status() == expected_text),
                        f"status was {self.status()!r}")
        self.settle()
        self.pump(lambda: False, limit=10)   # a replay would show up here
        self.assertEqual(len(self.fake.calls), 1, "failed write must never be replayed")
        button = self.button(label)
        self.assertIsNotNone(button, "page must keep the original control after failure")
        self.assertTrue(button.get_sensitive(), "control must not stay latched busy")
        self.assertEqual(self.status(), expected_text)

    def drive_busy(self, page, label, after_label):
        self.open_page(page, label)
        self.fake.gate = threading.Event()
        self.click(label)
        self.assertTrue(self.window.busy)
        self.assertTrue(self.pump(lambda: len(self.fake.calls) == 1))
        self.button(label).clicked()          # second click while in flight
        self.assertIn("retry this action", self.status())
        self.pump(lambda: False, limit=10)
        self.assertEqual(len(self.fake.calls), 1, "busy click must not reach the backend")
        self.fake.gate.set()
        self.assertTrue(self.pump(lambda: self.button(after_label) is not None))
        self.settle()
        self.assertEqual(len(self.fake.calls), 1)

    def drive_matrix(self, page, label, after_label, check_success, stale_text,
                     generic_text="Backend refused", reset=None):
        """Run denied, generic, stale and busy against fresh windows state."""
        cases = (
            ("denied", backend.SettingsDenied(), authorization.DENIED_MESSAGE),
            ("generic", backend.SettingsError(generic_text),
             "Unavailable or denied: " + generic_text),
            ("stale", backend.SettingsError(stale_text),
             "Unavailable or denied: " + stale_text),
        )
        for name, exc, expected in cases:
            with self.subTest(outcome=name):
                self.fake.calls.clear()
                self.fake.fail = None
                if reset:
                    reset()
                self.drive_failure(page, label, exc, expected)
        with self.subTest(outcome="busy"):
            self.fake.calls.clear()
            self.fake.fail = None
            if reset:
                reset()
            self.drive_busy(page, label, after_label)
            check_success()
        with self.subTest(outcome="success"):
            self.fake.calls.clear()
            self.fake.fail = None
            self.fake.gate = None
            if reset:
                reset()
            self.open_page(page, label)
            self.click(label)
            self.assertTrue(self.pump(lambda: self.button(after_label) is not None))
            self.settle()
            self.assertEqual(len(self.fake.calls), 1)
            check_success()


class NetworkControlTests(_GuiCase):
    def test_wifi_radio_toggle_all_outcomes(self):
        def reset():
            self.fake.wifi = True

        def success():
            self.assertTrue(self.pump(lambda: self.status() == "Wi-Fi radio: disabled"),
                            self.status())
            self.assertFalse(self.fake.wifi)
            self.assertIn("Enable Wi-Fi to look for networks.", self.texts())

        self.drive_matrix("network", "Disable Wi-Fi", "Enable Wi-Fi", success,
                          "Wi-Fi radio may have changed; outcome unknown; refresh",
                          reset=reset)

    def test_wifi_radio_enable_shows_enabled_readback(self):
        self.fake.wifi = False
        self.open_page("network", "Enable Wi-Fi")
        self.click("Enable Wi-Fi")
        self.assertTrue(self.pump(lambda: self.button("Disable Wi-Fi") is not None))
        self.assertTrue(self.pump(lambda: self.status() == "Wi-Fi radio: enabled"))

    def test_saved_profile_activation_all_outcomes(self):
        def reset():
            self.fake.profiles[0]["active"] = False

        def success():
            self.assertTrue(self.pump(
                lambda: "Home VPN · vpn · Connected" in self.texts()), self.texts())
            self.assertTrue(self.fake.profiles[0]["active"])

        self.drive_matrix("network", "Connect Home VPN", "Disconnect Home VPN", success,
                          "Network profile may have changed; provider verification "
                          "failed; refresh", reset=reset)

    def test_saved_profile_declined_confirmation_never_calls_backend(self):
        self.open_page("network", "Connect Home VPN")
        self.answer = self.Gtk.ResponseType.NO
        self.click("Connect Home VPN")
        self.pump(lambda: False, limit=10)
        self.assertEqual(self.fake.calls, [])
        self.assertFalse(self.window.busy)
        self.assertIn("Home VPN · vpn · Disconnected", self.texts())

    def test_wifi_scan_provider_error_is_not_an_empty_list(self):
        self.fake.wifi_error = backend.SettingsError("NetworkManager is not running")
        self.window.show_page("network")
        self.assertTrue(self.pump(lambda: any(
            "Wi-Fi radio/scan unavailable: NetworkManager is not running" in text
            for text in self.texts())), self.texts())
        self.assertIsNone(self.button("Disable Wi-Fi"))
        self.assertIsNone(self.button("Enable Wi-Fi"))
        self.assertFalse(any("No networks reported" in text for text in self.texts()))
        self.assertTrue(self.button("Refresh visible networks").get_sensitive())

    def test_wifi_scan_empty_result_says_so_and_offers_refresh(self):
        self.window.show_page("network")
        self.assertTrue(self.pump(lambda: any(
            text.startswith("No networks reported") for text in self.texts())), self.texts())
        self.assertFalse(any("unavailable" in text for text in self.texts()
                             if text.startswith("Wi-Fi radio")))
        self.assertTrue(self.button("Disable Wi-Fi").get_sensitive())
        self.assertTrue(self.button("Refresh visible networks").get_sensitive())


class BluetoothControlTests(_GuiCase):
    def test_bluetooth_power_all_outcomes(self):
        def reset():
            self.fake.bt["powered"] = True

        def success():
            self.assertTrue(self.pump(lambda: self.status() == "Bluetooth adapter: off"),
                            self.status())
            self.assertFalse(self.fake.bt["powered"])
            # Device actions are withdrawn while the adapter is off.
            self.assertIsNone(self.button("Connect"))

        self.drive_matrix("bluetooth", "Turn Bluetooth off", "Turn Bluetooth on", success,
                          "Bluetooth power may have changed; outcome unknown; refresh",
                          reset=reset)

    def test_bluetooth_device_connect_all_outcomes(self):
        def reset():
            self.fake.bt["devices"][0]["connected"] = False

        def success():
            self.assertTrue(self.pump(lambda: "Headset · connected" in self.texts()),
                            self.texts())
            self.assertTrue(self.fake.bt["devices"][0]["connected"])

        self.drive_matrix("bluetooth", "Connect", "Disconnect", success,
                          "Bluetooth device may have changed; outcome unknown; refresh",
                          reset=reset)

    def test_bluetooth_disconnect_shows_disconnected_readback(self):
        self.fake.bt["devices"][0]["connected"] = True
        self.open_page("bluetooth", "Disconnect")
        self.click("Disconnect")
        self.assertTrue(self.pump(lambda: "Headset · disconnected" in self.texts()))
        self.assertIsNotNone(self.button("Connect"))


class TimeControlTests(_GuiCase):
    def test_ntp_toggle_disable_all_outcomes(self):
        def reset():
            self.fake.ntp = True

        def success():
            self.assertTrue(self.pump(lambda: "Current state: disabled" in self.texts()),
                            self.texts())
            self.assertFalse(self.fake.ntp)
            # Manual clock entry only appears once the readback says NTP is off.
            self.assertIsNotNone(self.button("Set system date/time…"))

        self.drive_matrix("timezone", "Disable automatic time", "Enable automatic time",
                          success, UNKNOWN, reset=reset)

    def test_ntp_enable_busy_and_success_readback(self):
        self.fake.ntp = False
        self.open_page("timezone", "Enable automatic time")
        self.fake.gate = threading.Event()
        self.click("Enable automatic time")
        self.assertTrue(self.pump(lambda: len(self.fake.calls) == 1))
        self.button("Enable automatic time").clicked()
        self.assertIn("retry this action", self.status())
        self.fake.gate.set()
        self.assertTrue(self.pump(lambda: self.button("Disable automatic time") is not None))
        self.assertIn("Current state: enabled", self.texts())
        self.assertIsNone(self.button("Set system date/time…"))
        self.assertEqual(self.fake.calls, ["set_ntp"])

    def test_ntp_disable_declined_never_calls_backend(self):
        self.open_page("timezone", "Disable automatic time")
        self.answer = self.Gtk.ResponseType.NO
        self.click("Disable automatic time")
        self.pump(lambda: False, limit=10)
        self.assertEqual(self.fake.calls, [])
        self.assertIn("Current state: enabled", self.texts())

    def _clock_entry(self):
        return next(w for w in self.widgets() if isinstance(w, self.Gtk.Entry)
                    and not isinstance(w, self.Gtk.SearchEntry))

    def _type_clock(self, value="2030-01-02 03:04:05"):
        self._clock_entry().set_text(value)

    def test_manual_clock_all_outcomes(self):
        self.fake.ntp = False
        label = "Set system date/time…"
        self.open_page("timezone", label)
        cases = (
            ("denied", backend.SettingsDenied(), authorization.DENIED_MESSAGE),
            ("generic", backend.SettingsError("Backend refused"),
             "Unavailable or denied: Backend refused"),
            ("stale", backend.SettingsError(
                "System time may have changed; outcome unknown; refresh before retrying"),
             "Unavailable or denied: System time may have changed; outcome unknown; "
             "refresh before retrying"))
        for name, exc, expected in cases:
            with self.subTest(outcome=name):
                self.fake.calls.clear()
                self.fake.fail = exc
                self._type_clock()
                self.click(label)
                self.assertTrue(self.pump(lambda: self.status() == expected), self.status())
                self.settle()
                self.pump(lambda: False, limit=10)
                self.assertEqual(self.fake.calls, ["set_system_clock"])
                self.assertTrue(self.button(label).get_sensitive())
                self.assertEqual(self._clock_entry().get_text(), "2030-01-02 03:04:05")
        with self.subTest(outcome="busy"):
            self.fake.calls.clear()
            self.fake.fail = None
            self.fake.gate = threading.Event()
            self.click(label)
            self.assertTrue(self.pump(lambda: len(self.fake.calls) == 1))
            self.button(label).clicked()
            self.assertIn("retry this action", self.status())
            self.pump(lambda: False, limit=10)
            self.assertEqual(self.fake.calls, ["set_system_clock"])
            self.fake.gate.set()
            self.assertTrue(self.pump(lambda: self.fake.clock_ntp_value is not None
                                      and "verified" in self.status()), self.status())
            self.settle()
            self.assertEqual(self.fake.calls, ["set_system_clock"])
        with self.subTest(outcome="success"):
            # The verified backend value is shown, and NTP stays off in the readback.
            self.assertIn("System clock set and verified: 2030-01-02 03:04:05",
                          self.status())
            self.assertIn("Current state: disabled", self.texts())

    def test_manual_clock_incomplete_value_is_rejected_before_backend(self):
        self.fake.ntp = False
        self.open_page("timezone", "Set system date/time…")
        self._type_clock("2030-01-02")
        self.click("Set system date/time…")
        self.assertIn("Enter a complete local date/time", self.status())
        self.assertEqual(self.fake.calls, [])

    def test_manual_clock_declined_confirmation_never_calls_backend(self):
        self.fake.ntp = False
        self.open_page("timezone", "Set system date/time…")
        self._type_clock()
        self.answer = self.Gtk.ResponseType.NO
        self.click("Set system date/time…")
        self.pump(lambda: False, limit=10)
        self.assertEqual(self.fake.calls, [])


class DisplayPresetControlTests(_GuiCase):
    ENTRY = {"name": "HDMI-A-1", "mode": "1920x1080@60.000Hz", "scale": 1.0, "x": 0, "y": 0}

    def test_save_preset_success_shows_saved_layout(self):
        self.open_page("displays", "Save current layout as preset")
        self.click("Save current layout as preset")
        self.assertTrue(self.pump(lambda: self.button("Forget saved monitor layout")
                                  is not None))
        self.assertEqual(self.fake.presets, [self.ENTRY])
        self.assertIn("HDMI-A-1 · 1920x1080@60.000Hz · 1× · 0,0", self.texts())
        self.assertEqual(self.saved_off.call_args.args[0], ["eDP-1"])

    def test_saved_networks_offer_details_and_forgetting(self):
        self.fake.profiles = [{"uuid": "u-1", "kind": "802-11-wireless", "name": "Home",
                               "device": "wlan0", "active": True}]
        self.open_page("network", "Forget…")
        self.assertTrue(any("eth0" in text for text in self.texts()))
        with mock.patch.object(settings.network_details, "forget") as forget:
            self.answer = self.Gtk.ResponseType.NO
            self.click("Forget…")
            self.settle()
            forget.assert_not_called()
            self.answer = self.Gtk.ResponseType.YES
            self.click("Forget…")
            self.assertTrue(self.pump(lambda: forget.called))
            forget.assert_called_once_with("u-1", name="Home")
            self.settle()
        with mock.patch.object(settings.network_details, "details",
                               side_effect=backend.SettingsError("gone")) as details:
            self.click("Address and DNS…")
            self.assertTrue(self.pump(lambda: details.called))
            self.settle()
            self.assertIn("gone", self.status())

    def test_bluetooth_codes_are_asked_in_a_dialog(self):
        prompt = settings._PairingPrompt(self.window, "Example Keyboard")
        for kind, text, wanted in (("pin", "0000", "0000"), ("confirm", None, True)):
            answers = []
            prompt.ask(settings.bluetooth_pairing.Question(kind, "042042", answers.append))
            self.assertTrue(self.pump(lambda: prompt.dialog is not None))
            dialog = prompt.dialog
            accept = dialog.get_widget_for_response(self.Gtk.ResponseType.OK)
            if text is not None:
                self.assertFalse(accept.get_sensitive())
                entry = next(child for child in dialog.get_content_area().get_children()[0]
                             .get_children() if isinstance(child, self.Gtk.Entry))
                entry.set_text(text)
            self.assertTrue(accept.get_sensitive())
            accept.clicked()
            self.assertEqual((answers, prompt.dialog), ([wanted], None))
        answers = []
        prompt.ask(settings.bluetooth_pairing.Question("show", "000987", answers.append))
        self.assertTrue(self.pump(lambda: prompt.dialog is not None))
        prompt.close()                       # the device took the code
        self.assertTrue(self.pump(lambda: prompt.dialog is None))
        self.assertEqual(answers, [])

    def test_startup_programs_can_be_added_switched_and_removed(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(
                "os.environ", {"XDG_CONFIG_HOME": folder, "XDG_CONFIG_DIRS": folder + "/none"}):
            self.open_page("defaults", "Add")
            entries = {entry.get_placeholder_text(): entry for entry in self.widgets()
                       if isinstance(entry, self.Gtk.Entry)}
            entries["Name"].set_text("Notes")
            entries["Command, e.g. foot"].set_text("true")
            self.click("Add")
            self.assertTrue(self.pump(lambda: any(
                isinstance(w, self.Gtk.CheckButton) and w.get_label() == "Notes"
                for w in self.widgets())))
            check = next(w for w in self.widgets()
                         if isinstance(w, self.Gtk.CheckButton) and w.get_label() == "Notes")
            check.set_active(False)
            self.settle()
            items = settings.login_items.list_items(dict(settings.os.environ))
            self.assertEqual([(item.name, item.enabled) for item in items], [("Notes", False)])
            self.click("Remove")
            self.settle()
            self.assertEqual(settings.login_items.list_items(dict(settings.os.environ)), [])

    def test_monitors_can_be_switched_and_one_always_stays_on(self):
        self.open_page("displays", "Turn on")
        self.assertFalse(self.button("Turn off").get_sensitive())
        with mock.patch.object(settings.display_power, "begin",
                               side_effect=ValueError("refused")) as begin:
            self.click("Turn on")
            self.assertTrue(self.pump(lambda: begin.called))
        self.assertEqual(begin.call_args.args[0], {"HDMI-A-1", "eDP-1"})
        self.assertIn("eDP-1 · Off", self.texts())

    def test_forget_preset_success_clears_the_layout(self):
        self.fake.presets = [dict(self.ENTRY)]
        self.open_page("displays", "Forget saved monitor layout")
        self.click("Forget saved monitor layout")
        self.assertTrue(self.pump(lambda: "No monitor layout has been saved." in self.texts()),
                        self.texts())
        self.assertEqual(self.fake.presets, [])
        self.assertIsNone(self.button("Forget saved monitor layout"))

    def test_stale_and_write_failures_are_visible_and_keep_the_saved_layout(self):
        # The real store raises ValueError for a stale expected preset.
        stale = ValueError("Saved monitor layout changed; refresh before replacing")
        for label, preset in (("Save current layout as preset", []),
                              ("Forget saved monitor layout", [dict(self.ENTRY)])):
            for exc in (stale, OSError("disk full")):
                with self.subTest(button=label, error=type(exc).__name__):
                    self.fake.presets = [dict(item) for item in preset]
                    self.fake.calls.clear()
                    self.fake.fail = exc
                    self.open_page("displays", label)
                    self.click(label)
                    expected = settings.denial_or_error_text(exc)
                    self.assertTrue(self.pump(lambda: self.status() == expected),
                                    self.status())
                    self.settle()
                    self.assertEqual(self.fake.calls, ["preset_save"])
                    self.assertEqual(self.fake.presets, preset)
                    self.assertTrue(self.button(label).get_sensitive())

    def test_preset_busy_second_click_refused(self):
        self.fake.presets = [dict(self.ENTRY)]
        self.open_page("displays", "Forget saved monitor layout")
        self.fake.gate = threading.Event()
        self.click("Forget saved monitor layout")
        self.assertTrue(self.pump(lambda: len(self.fake.calls) == 1))
        self.button("Forget saved monitor layout").clicked()
        self.assertIn("retry this action", self.status())
        self.pump(lambda: False, limit=10)
        self.assertEqual(self.fake.calls, ["preset_save"])
        self.fake.gate.set()
        self.assertTrue(self.pump(lambda: "No monitor layout has been saved." in self.texts()))

    def test_unreadable_preset_store_offers_no_save_or_forget(self):
        self.fake.preset_error = ValueError("Unsafe monitor preset file")
        self.window.show_page("displays")
        self.assertTrue(self.pump(lambda: any(
            "Saved monitor layout unavailable: Unsafe monitor preset file" in text
            for text in self.texts())), self.texts())
        self.assertIsNone(self.button("Save current layout as preset"))
        self.assertIsNone(self.button("Forget saved monitor layout"))


class PowerControlTests(_GuiCase):
    """Suspend confirm cancel/denial/busy through the real dialog + worker path."""

    def setUp(self):
        super().setUp()
        self.power_calls = []
        self.power_gate = None
        self.power_fail = None

        def power_action(action, **_kw):
            self.power_calls.append(action)
            if self.power_gate is not None:
                self.power_gate.wait(5)
            if self.power_fail is not None:
                raise self.power_fail

        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(mock.patch.object(backend, "power_action", power_action))
        stack.enter_context(mock.patch.object(
            backend, "power_snapshot", return_value={"profile": None, "profiles": (),
                                                     "battery": None}))
        stack.enter_context(mock.patch.dict(settings.os.environ, {"RICEBOWL_DE_NESTED": "0"}))
        self.addCleanup(lambda: self.power_gate and self.power_gate.set())

    def test_suspend_cancel_never_reaches_backend(self):
        self.open_page("power", "Suspend computer…")
        self.answer = self.Gtk.ResponseType.NO
        self.click("Suspend computer…")
        self.pump(lambda: False, limit=10)
        self.assertEqual(self.power_calls, [])
        self.assertFalse(self.window.busy)
        self.assertNotIn("Suspend requested", self.status())

    def test_suspend_confirm_success_requests_once(self):
        self.open_page("power", "Suspend computer…")
        self.click("Suspend computer…")
        self.assertTrue(self.pump(lambda: self.status() == "Suspend requested"))
        self.assertEqual(self.power_calls, ["suspend"])

    def test_suspend_and_lock_denial_show_typed_text_and_claim_nothing(self):
        for label in ("Suspend computer…", "Lock screen"):
            with self.subTest(label=label):
                self.power_calls.clear()
                self.power_fail = backend.SettingsDenied()
                self.open_page("power", label)
                self.click(label)
                self.assertTrue(self.pump(
                    lambda: self.status() == authorization.DENIED_MESSAGE),
                    self.status())
                self.settle()
                self.pump(lambda: False, limit=10)
                self.assertEqual(len(self.power_calls), 1, "no replay")
                self.assertNotIn("requested", self.status())
                self.assertNotIn("launched", self.status())
                self.assertTrue(self.button(label).get_sensitive())

    def test_suspend_busy_second_request_refused(self):
        self.open_page("power", "Suspend computer…")
        self.power_gate = threading.Event()
        self.click("Suspend computer…")
        self.assertTrue(self.window.busy)
        self.assertTrue(self.pump(lambda: len(self.power_calls) == 1))
        self.button("Suspend computer…").clicked()
        self.assertIn("retry this action", self.status())
        self.button("Lock screen").clicked()
        self.pump(lambda: False, limit=10)
        self.assertEqual(self.power_calls, ["suspend"], "busy click must not reach backend")
        self.power_gate.set()
        self.settle()
        self.assertEqual(self.power_calls, ["suspend"])


class SystemSwitchTests(_GuiCase):
    """Firewall, firmware, touchpad swipes, game mode and mirroring on their pages."""

    def setUp(self):
        super().setUp()
        self.patch(switches.firewall, "state", return_value=switches.firewall.State("ufw"))
        self.patch(switches.firewall, "remote_login", return_value=False)
        self.patch(switches.controller_settings, "command", return_value=["x"])
        self.answer = self.Gtk.ResponseType.OK

    def patch(self, target, name, **options):
        patcher = mock.patch.object(target, name, **options)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def flip(self, page, label):
        self.open_page(page, label)
        box = self.button(label)
        box.set_active(not box.get_active())
        self.settle()
        return box

    def test_the_firewall_switch_follows_the_real_state(self):
        label = "Block unasked connections from outside"
        switch = self.patch(switches.firewall, "switch")
        box = self.flip("network", label)
        switch.assert_called_once_with(True)
        self.assertTrue(box.get_active() and box.get_sensitive())
        self.assertEqual(self.status(), "Firewall switched on")
        # Refused: the box goes back and the reason is shown.
        switch.side_effect = switches.firewall.FirewallError("Authorisation was refused or cancelled")
        box = self.flip("network", label)
        self.assertFalse(box.get_active())
        self.assertEqual(self.status(), "Authorisation was refused or cancelled")
        self.assertEqual(switch.call_count, 2, "putting the box back must not switch again")

    def test_a_running_remote_login_is_asked_about_first(self):
        switches.firewall.remote_login.return_value = True
        switch = self.patch(switches.firewall, "switch")
        self.answer = self.Gtk.ResponseType.CANCEL
        self.assertFalse(self.flip("network", "Block unasked connections from outside").get_active())
        switch.assert_not_called()

    def test_without_a_firewall_there_is_no_switch(self):
        switches.firewall.state.return_value = switches.firewall.State(None)
        self.open_page("network", "Disable Wi-Fi")
        self.assertIsNone(self.button("Block unasked connections from outside"))
        self.assertTrue(any(text.startswith("No firewall is installed") for text in self.texts()))

    def test_swipes_and_game_mode_are_saved(self):
        apply = self.patch(switches.controller_settings, "apply")
        self.flip("touchpad", "Control the desktop with three fingers")
        apply.assert_called_once_with(gestures=False)
        self.patch(backend, "power_snapshot", return_value={
            "current": "balanced", "supported": ["balanced"], "battery": None})
        self.patch(switches.game_mode, "active", return_value=False)
        self.patch(switches.game_mode, "switch",
                   return_value=["This computer has no performance profile."])
        self.flip("power", "Full power and no notifications while playing")
        self.assertEqual(self.status(), "Game mode switched on: "
                                        "This computer has no performance profile.")

    def test_firmware_is_looked_up_on_request_and_installed_one_by_one(self):
        ready = switches.firmware.Firmware("a" * 40, "Dock", "1", "2", "Fixes", True, "", "restart")
        blocked = ready._replace(device="b" * 40, name="BIOS", problem="Connect the charger first.")
        self.patch(switches.firmware, "available", return_value=True)
        check = self.patch(switches.firmware, "check", return_value=[ready, blocked])
        install = self.patch(switches.firmware, "install", return_value="restart")
        switches.firmware_section(self.window)
        self.window._show_content()
        check.assert_not_called()
        self.click("Check for firmware updates")
        self.settle()
        buttons = {w.get_accessible().get_name(): w for w in self.widgets()
                   if isinstance(w, self.Gtk.Button) and w.get_label() == "Install"}
        self.assertFalse(buttons["Install: BIOS"].get_sensitive())
        self.assertIn("Connect the charger first.", self.texts())
        self.answer = self.Gtk.ResponseType.CANCEL
        buttons["Install: Dock"].clicked()
        install.assert_not_called()
        self.answer = self.Gtk.ResponseType.OK
        buttons["Install: Dock"].clicked()
        self.settle()
        install.assert_called_once_with(ready)
        self.assertIn("Restart the computer to finish.", self.texts())

    def test_mirroring_is_offered_with_two_monitors_and_can_be_ended(self):
        modes = ("1920x1080@60.000Hz",)
        pair = [Output("eDP-1", modes[0], modes, 1.0), Output("HDMI-A-1", modes[0], modes, 1.0)]
        connector = settings.display_power.Connector
        self.patch(settings.display_power, "connectors", return_value=(
            connector("eDP-1", True), connector("HDMI-A-1", True)))
        begin = self.patch(settings.display_power, "begin", side_effect=ValueError("no change"))
        pair[1] = dataclasses.replace(pair[1], position=(1920, 0))
        self.patch(settings.wayland_displays, "inventory", return_value=tuple(pair))
        self.open_page("displays", "Show the same picture on all monitors")
        self.click("Show the same picture on all monitors")
        self.settle()
        begin.assert_called_once_with({"eDP-1", "HDMI-A-1"}, "eDP-1")
        pair[1] = dataclasses.replace(pair[1], position=(0, 0))
        settings.wayland_displays.inventory.return_value = tuple(pair)
        self.open_page("displays", "Stop mirroring")
        self.click("Stop mirroring")
        self.settle()
        begin.assert_called_with({"eDP-1", "HDMI-A-1"}, "")


if __name__ == "__main__":
    unittest.main()
