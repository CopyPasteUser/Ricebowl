"""Switching monitors on and off never leaves the desktop without a picture."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ricebowl import display_guard
from ricebowl.de import display_mirror, display_power, display_presets, display_restore, wayland_displays

MODE = "1920x1080@60.000000Hz"


class FakeOutputs:
    """A small wlr-randr: connected monitors with an on/off state."""

    def __init__(self, **enabled):
        self.items = {name.replace("_", "-"): {"on": on, "pos": (index * 1920, 0),
                                               "scale": 1.0, "transform": "normal",
                                               "mode": "1920x1080@60.000000Hz"}
                      for index, (name, on) in enumerate(enabled.items())}
        self.calls = []
        self.refuse = None
        self.dark = False

    def run(self, args, environ=None):
        if not args:
            return self.text()
        self.calls.append(args)
        if self.refuse and self.refuse in args:
            raise RuntimeError("wlroots rejected the monitor operation")
        item = self.items[args[args.index("--output") + 1]]
        if "--on" in args:
            item["on"] = True
        if "--off" in args:
            item["on"] = False
        if "--mode" in args:
            item["mode"] = args[args.index("--mode") + 1]
        if "--pos" in args:
            item["pos"] = tuple(map(int, args[args.index("--pos") + 1].split(",")))
        if "--scale" in args:
            item["scale"] = float(args[args.index("--scale") + 1])
        if "--transform" in args:
            item["transform"] = args[args.index("--transform") + 1]
        self.dark |= not any(entry["on"] for entry in self.items.values())
        return ""

    def text(self):
        lines = []
        for name, item in self.items.items():
            lines += [f'{name} "Example Panel (serial 1)"',
                      f"  Enabled: {'yes' if item['on'] else 'no'}", "  Modes:",
                      *self.modes(item)]
            if item["on"]:
                lines += [f"  Position: {item['pos'][0]},{item['pos'][1]}",
                          f"  Transform: {item['transform']}", f"  Scale: {item['scale']:.6f}"]
        return "\n".join(lines) + "\n"

    @staticmethod
    def modes(item):
        for index, mode in enumerate(("1920x1080", "1024x768")):
            marks = ["preferred"] * (index == 0)
            marks += ["current"] * (item["on"] and item["mode"].startswith(mode))
            yield f"    {mode} px, 60.000000 Hz" + (f" ({', '.join(marks)})" if marks else "")

    def on(self):
        return {name for name, item in self.items.items() if item["on"]}


class DisplayPowerTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.root)}))
        self.enterContext(mock.patch.object(wayland_displays, "_in_session", return_value=True))
        self.enterContext(mock.patch.object(display_guard, "TIMEOUT_SECONDS", 0.3))
        self.enterContext(mock.patch("signal.signal"))

    def outputs(self, **enabled):
        fake = FakeOutputs(**enabled)
        self.enterContext(mock.patch.object(wayland_displays, "_run", fake.run))
        return fake

    def change(self, wanted, keep=False, mirror=None):
        guard_root = self.root / "guard"
        guard_root.mkdir(mode=0o700, exist_ok=True)
        with mock.patch.object(wayland_displays, "runtime_root", return_value=guard_root), \
                mock.patch.object(display_power.subprocess, "Popen") as popen:
            change = display_power.begin(wanted, mirror)
            self.assertIn("--worker", popen.call_args.args[0])
        if keep:
            display_guard._write_new(display_guard._keep_path(change), {"keep": True})
        code = display_power.run_worker(change)
        return code, display_guard.read_status(change)[0]

    def test_the_inventory_lists_switched_off_monitors_too(self):
        self.outputs(eDP_1=False, HDMI_A_1=True)
        self.assertEqual([(c.name, c.enabled, c.description) for c in display_power.connectors()],
                         [("eDP-1", False, "Example Panel"), ("HDMI-A-1", True, "Example Panel")])
        with self.assertRaises(ValueError):
            display_power.parse('a;b "x"\n')

    def test_external_only_is_kept_after_confirmation(self):
        fake = self.outputs(eDP_1=True, HDMI_A_1=True)
        self.assertEqual(self.change({"HDMI-A-1"}, keep=True), (0, "kept"))
        self.assertEqual(fake.on(), {"HDMI-A-1"})

    def test_without_confirmation_the_old_arrangement_returns(self):
        fake = self.outputs(eDP_1=True, HDMI_A_1=True)
        fake.items["eDP-1"].update(scale=1.5, transform="90")
        before = json.dumps(fake.items, sort_keys=True, default=list)
        self.assertEqual(self.change({"HDMI-A-1"}), (1, "reverted"))
        self.assertEqual(json.dumps(fake.items, sort_keys=True, default=list), before)

    def test_swapping_monitors_turns_the_new_one_on_first(self):
        fake = self.outputs(eDP_1=True, HDMI_A_1=False)
        self.assertEqual(self.change({"HDMI-A-1"}, keep=True), (0, "kept"))
        self.assertFalse(fake.dark)
        self.assertIn("--on", fake.calls[0])
        self.assertEqual(fake.calls[0][-1], "1920,0")

    def test_a_monitor_that_refuses_to_start_leaves_the_old_one_on(self):
        fake = self.outputs(eDP_1=True, HDMI_A_1=False)
        fake.refuse = "HDMI-A-1"
        code, _state = self.change({"HDMI-A-1"}, keep=True)
        self.assertEqual(code, 1)
        self.assertEqual(fake.on(), {"eDP-1"})
        self.assertFalse(fake.dark)

    def test_the_last_monitor_cannot_be_switched_off(self):
        self.outputs(eDP_1=True)
        for wanted, message in ((set(), "must stay on"), ({"DP-9"}, "no longer connected"),
                                ({"eDP-1"}, "already selected"), ({"a b"}, "Invalid")):
            with self.assertRaisesRegex(ValueError, message):
                display_power.begin(wanted)

    def test_a_tampered_request_is_refused(self):
        self.outputs(eDP_1=True, HDMI_A_1=True)
        guard_root = self.root / "guard"
        guard_root.mkdir(mode=0o700)
        change = display_guard.DisplayChange("a" * 32, guard_root)
        display_guard._write_new(display_guard._request_path(change),
                                 {"version": 1, "baseline": [], "wanted": ["eDP-1"]})
        with self.assertRaises(ValueError):
            display_power.run_worker(change)

    def mirror(self, source, keep=True):
        return self.change({"eDP-1", "HDMI-A-1"}, keep=keep, mirror=source)[0]

    def test_mirroring_and_back_again(self):
        fake = self.outputs(eDP_1=True, HDMI_A_1=True)
        fake.items["HDMI-A-1"]["mode"] = "1024x768@60.000000Hz"
        self.assertEqual(self.mirror("eDP-1"), 0)
        outputs = wayland_displays.inventory()
        self.assertEqual(display_mirror.find(outputs), ("eDP-1", ("HDMI-A-1",)))
        copy = fake.items["HDMI-A-1"]
        # The whole width fits; the bars are above and below.
        self.assertAlmostEqual(copy["scale"], 1024 / 1920, delta=1 / 256)
        self.assertLess(copy["pos"][1], 0)
        # The original was never switched off, the copy came second.
        self.assertFalse([c for c in fake.calls if "--off" in c and "eDP-1" in c])
        self.assertFalse(fake.dark)
        self.assertEqual(self.mirror(""), 0)
        self.assertIsNone(display_mirror.find(wayland_displays.inventory()))
        self.assertEqual(fake.items["HDMI-A-1"]["pos"], (1920, 0))
        self.assertEqual(fake.items["HDMI-A-1"]["scale"], 1.0)

    def test_unconfirmed_mirroring_returns_to_the_old_arrangement(self):
        fake = self.outputs(eDP_1=True, HDMI_A_1=True)
        before = fake.text()
        self.mirror("eDP-1", keep=False)
        self.assertEqual(fake.text(), before)

    def test_mirroring_needs_a_second_monitor_that_is_on(self):
        self.outputs(eDP_1=True, HDMI_A_1=False)
        for wanted, source in (({"eDP-1"}, "eDP-1"), ({"eDP-1", "HDMI-A-1"}, "DP-9")):
            with self.assertRaises(ValueError):
                display_power.begin(wanted, source)

    def test_the_laptop_going_dark_leaves_the_beamer_a_normal_monitor(self):
        fake = self.outputs(eDP_1=True, HDMI_A_1=True)
        fake.items["HDMI-A-1"]["mode"] = "1024x768@60.000000Hz"
        self.assertEqual(self.mirror("eDP-1"), 0)
        self.change({"HDMI-A-1"}, keep=True)
        self.assertEqual(fake.on(), {"HDMI-A-1"})
        self.assertEqual(fake.items["HDMI-A-1"]["scale"], 1.0)

    def test_the_saved_layout_remembers_switched_off_monitors(self):
        fake = self.outputs(eDP_1=False, HDMI_A_1=True)
        saved = display_power.save_layout(expected=[])
        self.assertEqual(display_power.load_off(), ("eDP-1",))
        # Next login: the compositor starts with everything on.
        fake.items["eDP-1"]["on"] = True
        self.assertEqual(display_restore.apply_at_login().status, "applied")
        self.assertEqual(fake.on(), {"HDMI-A-1"})
        display_power.forget_layout(expected=saved)
        self.assertEqual(display_power.load_off(), ())

    def test_the_laptop_alone_never_stays_dark(self):
        self.outputs(eDP_1=False, HDMI_A_1=True)
        display_power.save_layout(expected=[])
        alone = FakeOutputs(eDP_1=True)
        with mock.patch.object(wayland_displays, "_run", alone.run):
            self.assertEqual(display_restore.apply_at_login().status, "mismatch")
        self.assertEqual(alone.on(), {"eDP-1"})
        self.assertEqual(alone.calls, [])

    def test_the_main_monitor_is_a_private_name(self):
        with mock.patch.object(display_power.subprocess, "run") as run:
            run.return_value.returncode = 0
            self.assertIsNone(display_power.primary())
            display_power.set_primary("HDMI-A-1")
            path = self.root / "ricebowl/primary-output"
            self.assertEqual(path.read_text(), "HDMI-A-1\n")
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(display_power.primary(), "HDMI-A-1")
            self.assertEqual(run.call_args.args[0][1:], ("--desktop-command", "reload-outputs"))
            display_power.set_primary(None)
            self.assertIsNone(display_power.primary())
            with self.assertRaises(ValueError):
                display_power.set_primary("../../x")
            run.return_value.returncode = 1
            with self.assertRaisesRegex(RuntimeError, "next login"):
                display_power.set_primary("eDP-1")


if __name__ == "__main__":
    unittest.main()
