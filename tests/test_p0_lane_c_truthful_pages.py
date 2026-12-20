"""P0-5 (truthful Appearance/Power) and P0-2 (layout and scale survive login), lane C.

Everything runs in a temporary config dir; the compositor boundary (wlr-randr)
is replaced by a small stateful fake so exact-match / mismatch / failure paths
are covered without touching a real display.
"""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ricebowl.de import (display_presets, display_restore, energy_policy, recipes, session,
                        settings, wayland_displays)

MODE = "2560x1440@60.000000Hz"
LOW = "1920x1080@60.000000Hz"


class _Home(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.config = self.root / "config"
        self.config.mkdir(mode=0o700)
        patch = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.config)})
        patch.start()
        self.addCleanup(patch.stop)

    def write_energy(self, data):
        directory = self.config / "ricebowl"
        directory.mkdir(mode=0o700, exist_ok=True)
        path = directory / "energy.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        path.chmod(0o600)


class EnergyMigrationTests(_Home):
    def test_new_defaults_are_xp_like(self):
        policy, problem = energy_policy.load()
        self.assertIsNone(problem)
        self.assertEqual((policy["lock_s"], policy["screen_off_s"], policy["suspend_idle_s"],
                          policy["battery_screen_off_s"], policy["battery_suspend_idle_s"]),
                         (600, 900, 0, 300, 900))

    def test_schema_one_defaults_move_to_new_defaults(self):
        self.write_energy({"screen_off_s": 900, "suspend_idle_s": 1800,
                           "lid": "nothing", "power_button": "suspend"})
        policy, problem = energy_policy.load()
        self.assertIsNone(problem)
        self.assertEqual(policy, {**energy_policy.DEFAULTS, "lid": "nothing",
                                  "power_button": "suspend"})

    def test_schema_one_custom_values_are_kept_for_both_power_sources(self):
        self.write_energy({"screen_off_s": 120, "suspend_idle_s": 3600})
        policy, _ = energy_policy.load()
        self.assertEqual((policy["screen_off_s"], policy["battery_screen_off_s"]), (120, 120))
        self.assertEqual((policy["suspend_idle_s"], policy["battery_suspend_idle_s"]),
                         (3600, 3600))
        self.assertEqual(policy["lock_s"], 600)

    def test_save_writes_versioned_file_and_roundtrips_lock(self):
        saved = energy_policy.save({"lock_s": 300, "battery_screen_off_s": 0})
        raw = json.loads((self.config / "ricebowl" / "energy.json").read_text())
        self.assertEqual(raw["version"], 2)
        self.assertEqual(energy_policy.load()[0], saved)
        self.assertEqual(saved["lock_s"], 300)
        self.assertEqual(saved["battery_screen_off_s"], 0)

    def test_invalid_and_unknown_versions_fall_back_with_reason(self):
        for data in ({"version": 3}, {"version": 2, "lock_s": 5}, {"version": 2, "bogus": 1},
                     {"lock_s": 600}):
            self.write_energy(data)
            policy, problem = energy_policy.load()
            self.assertEqual(policy, energy_policy.DEFAULTS)
            self.assertIn("ignored", problem)
        for bad in (-1, 10, True, "5", 10**9):
            with self.assertRaises(energy_policy.EnergyError):
                energy_policy.validate({"lock_s": bad})

    def test_idle_arguments_lock_and_power_source(self):
        policy = dict(energy_policy.DEFAULTS)
        args, notices = energy_policy.idle_arguments(
            policy, wlopm="/w", suspend_command="S", lock_command="L")
        self.assertEqual(args, ["timeout", "600", "L", "timeout", "900", "/w --off '*'",
                                "resume", "/w --on '*'"])
        self.assertEqual(notices, [])
        args, _ = energy_policy.idle_arguments(
            policy, wlopm="/w", suspend_command="S", lock_command="L", battery=True)
        self.assertEqual(args, ["timeout", "600", "L", "timeout", "300", "/w --off '*'",
                                "resume", "/w --on '*'", "timeout", "900", "S"])
        never_lock = dict(policy, lock_s=0)
        args, _ = energy_policy.idle_arguments(
            never_lock, wlopm=None, suspend_command="S", lock_command="L")
        self.assertEqual(args, [])

    def test_screen_off_falls_back_to_wlr_randr(self):
        policy = dict(energy_policy.DEFAULTS)
        args, notices = energy_policy.idle_arguments(
            policy, wlopm=None, wlr_randr="/usr/bin/wlr-randr", suspend_command="S")
        self.assertEqual(notices, [])
        self.assertEqual(args[0:2], ["timeout", "900"])
        self.assertIn("/usr/bin/wlr-randr --off", args[2])
        self.assertIn("/usr/bin/wlr-randr --on", args[4])
        args, notices = energy_policy.idle_arguments(
            policy, wlopm=None, wlr_randr=None, suspend_command="S")
        self.assertEqual(args, [])
        self.assertTrue(notices)

    def test_on_battery_reads_sysfs_once(self):
        root = self.root / "ps"

        def supply(name, **files):
            (root / name).mkdir(parents=True)
            for key, value in files.items():
                (root / name / key).write_text(value + "\n")
        self.assertFalse(energy_policy.on_battery(root))  # missing directory
        supply("BAT0", type="Battery", scope="System")
        supply("AC", type="Mains", online="0")
        supply("hidpp", type="Battery", scope="Device")
        self.assertTrue(energy_policy.on_battery(root))
        (root / "AC" / "online").write_text("1\n")
        self.assertFalse(energy_policy.on_battery(root))
        # A desktop with only mains power is never "on battery".
        desktop = self.root / "desk"
        (desktop / "AC").mkdir(parents=True)
        (desktop / "AC" / "type").write_text("Mains\n")
        (desktop / "AC" / "online").write_text("1\n")
        self.assertFalse(energy_policy.on_battery(desktop))


WLR = """eDP-1 "Panel (eDP-1)"
  Physical size: 310x170 mm
  Enabled: yes
  Modes:
    2560x1440 px, 60.000000 Hz (preferred, current)
    1920x1080 px, 60.000000 Hz
  Position: 0,0
  Transform: normal
  Scale: 1.000000
"""


class DensityTests(unittest.TestCase):
    def test_ppi_and_suggested_scale(self):
        output = wayland_displays.parse(WLR)[0]
        self.assertEqual(output.physical_mm, (310, 170))
        self.assertAlmostEqual(wayland_displays.ppi(output), 209.8, places=1)
        self.assertEqual(wayland_displays.suggested_scale(output), 1.5)
        import dataclasses
        dense = dataclasses.replace(output, physical_mm=(210, 120))
        self.assertEqual(wayland_displays.suggested_scale(dense), 2.0)
        self.assertIsNone(wayland_displays.suggested_scale(
            dataclasses.replace(output, scale=1.5)))
        self.assertIsNone(wayland_displays.suggested_scale(
            dataclasses.replace(output, physical_mm=(600, 340))))  # about 107 ppi
        self.assertIsNone(wayland_displays.ppi(dataclasses.replace(output, physical_mm=None)))
        self.assertIsNone(wayland_displays.ppi(dataclasses.replace(output, physical_mm=(0, 0))))

    def test_headless_without_size_gives_no_hint(self):
        text = WLR.replace("  Physical size: 310x170 mm\n", "")
        self.assertIsNone(wayland_displays.suggested_scale(wayland_displays.parse(text)[0]))


class FakeCompositor:
    """Stateful stand-in for wlr-randr: inventory() and _set() share one state."""

    def __init__(self, outputs, fail_on=None, missing=False):
        self.state = {name: [mode, scale, pos] for name, mode, scale, pos in outputs}
        self.fail_on, self.missing, self.sets = fail_on, missing, []

    def inventory(self, environ=None):
        if self.missing:
            raise RuntimeError("wlr-randr is not installed")
        return tuple(wayland_displays.Output(n, v[0], (MODE, LOW), v[1], v[2])
                     for n, v in self.state.items())

    def set(self, name, mode, scale, position=None, environ=None):
        self.sets.append((name, mode, scale, position))
        if name == self.fail_on and len(self.sets) == 1:
            raise RuntimeError("wlroots rejected the monitor operation")
        self.state[name] = [mode, scale, position]

    def patches(self):
        return (mock.patch.object(wayland_displays, "inventory", self.inventory),
                mock.patch.object(wayland_displays, "_set", self.set))


class LoginApplyTests(_Home):
    def save_layout(self, entries):
        outputs = tuple(wayland_displays.Output(n, m, (MODE, LOW), s, p)
                        for n, m, s, p in entries)
        display_presets.save(display_presets.from_outputs(outputs), expected=[])

    def run_login(self, compositor):
        first, second = compositor.patches()
        with first, second:
            return display_restore.apply_at_login({"X": "1"})

    def test_exact_match_is_applied_without_any_prompt_or_worker(self):
        self.save_layout([("eDP-1", MODE, 1.5, (0, 0))])
        compositor = FakeCompositor([("eDP-1", MODE, 1.0, (0, 0))])
        with mock.patch.object(display_restore.subprocess, "Popen") as spawned:
            result = self.run_login(compositor)
        self.assertEqual(result.status, "applied")
        spawned.assert_not_called()
        self.assertEqual(compositor.state["eDP-1"], [MODE, 1.5, (0, 0)])

    def test_scale_reported_in_wayland_fixed_point_is_applied(self):
        # wlr output management carries the scale in 1/256 steps: a chosen 1.6
        # or 1.33 is reported and saved as 1.601562 / 1.328125.
        for stored in (1.601562, 1.328125):
            with self.subTest(stored=stored):
                if display_presets.load():
                    display_presets.save([], expected=display_presets.load())
                self.save_layout([("eDP-1", MODE, stored, (0, 0))])
                compositor = FakeCompositor([("eDP-1", MODE, 1.0, (0, 0))])
                self.assertEqual(self.run_login(compositor).status, "applied")
                self.assertEqual(compositor.state["eDP-1"], [MODE, stored, (0, 0)])

    def test_unsupported_scale_is_still_left_untouched(self):
        self.save_layout([("eDP-1", MODE, 1.9, (0, 0))])
        compositor = FakeCompositor([("eDP-1", MODE, 1.0, (0, 0))])
        self.assertEqual(self.run_login(compositor).status, "mismatch")
        self.assertEqual(compositor.sets, [])

    def test_already_active_changes_nothing(self):
        self.save_layout([("eDP-1", MODE, 1.5, (0, 0))])
        compositor = FakeCompositor([("eDP-1", MODE, 1.5, (0, 0))])
        self.assertEqual(self.run_login(compositor).status, "already")
        self.assertEqual(compositor.sets, [])

    def test_changed_hardware_is_left_untouched(self):
        self.save_layout([("eDP-1", MODE, 1.5, (0, 0))])
        for connected in ([("eDP-1", MODE, 1.0, (0, 0)), ("HDMI-A-1", LOW, 1.0, (2560, 0))],
                          [("DP-3", MODE, 1.0, (0, 0))]):
            compositor = FakeCompositor(connected)
            self.assertEqual(self.run_login(compositor).status, "mismatch")
            self.assertEqual(compositor.sets, [])

    def test_unavailable_mode_or_missing_tool_is_not_applied(self):
        self.save_layout([("eDP-1", MODE, 1.5, (0, 0))])
        gone = FakeCompositor([("eDP-1", MODE, 1.0, (0, 0))])
        gone.inventory = lambda environ=None: (wayland_displays.Output(
            "eDP-1", LOW, (LOW,), 1.0, (0, 0)),)
        self.assertEqual(self.run_login(gone).status, "mismatch")
        missing = FakeCompositor([("eDP-1", MODE, 1.0, (0, 0))], missing=True)
        result = self.run_login(missing)
        self.assertEqual(result.status, "unavailable")
        self.assertIn("wlr-randr", result.detail)

    def test_nothing_saved_and_failed_apply_rolls_back(self):
        compositor = FakeCompositor([("eDP-1", MODE, 1.0, (0, 0))])
        self.assertEqual(self.run_login(compositor).status, "none")
        self.save_layout([("eDP-1", MODE, 1.5, (0, 0)), ("HDMI-A-1", LOW, 1.0, (1707, 0))])
        compositor = FakeCompositor([("eDP-1", MODE, 1.0, (0, 0)),
                                     ("HDMI-A-1", MODE, 1.0, (2560, 0))], fail_on="eDP-1")
        result = self.run_login(compositor)
        self.assertEqual(result.status, "failed")
        self.assertEqual(compositor.state["HDMI-A-1"], [MODE, 1.0, (2560, 0)])
        self.assertEqual(compositor.state["eDP-1"], [MODE, 1.0, (0, 0)])

    def test_session_hook_skips_trial_only_when_layout_is_in_place(self):
        env = {"RICEBOWL_DE_NESTED": "0", "RICEBOWL_DE_SHELL_CHILD": "1"}
        for status, expected in (("applied", True), ("already", True), ("mismatch", False),
                                 ("failed", False), ("unavailable", False)):
            with mock.patch.object(display_restore, "apply_at_login",
                                   return_value=display_restore.LoginResult(status, "x")), \
                    mock.patch("sys.stderr"):
                self.assertIs(session._apply_saved_displays(env), expected)
        with mock.patch.object(display_restore, "apply_at_login") as called:
            self.assertFalse(session._apply_saved_displays({"RICEBOWL_DE_NESTED": "1",
                                                            "RICEBOWL_DE_SHELL_CHILD": "1"}))
            called.assert_not_called()

    def test_scale_hint_once_and_decline_is_remembered(self):
        output = wayland_displays.parse(WLR)[0]
        self.assertIsNone(display_presets.hint_state())
        self.assertEqual(display_presets.scale_hint((output,)), ("eDP-1", 1.5))
        display_presets.set_hint_state("suggested")
        self.assertEqual(display_presets.scale_hint((output,)), ("eDP-1", 1.5))  # page still shows
        display_presets.set_hint_state("declined")
        self.assertIsNone(display_presets.scale_hint((output,)))
        with self.assertRaises(ValueError):
            display_presets.set_hint_state("yes")

    def test_login_hint_notifies_once_without_changing_outputs(self):
        env = {"RICEBOWL_DE_NESTED": "0", "RICEBOWL_DE_SHELL_CHILD": "1"}
        spawned = []
        compositor = FakeCompositor([("eDP-1", MODE, 1.0, (0, 0))])
        compositor.inventory = lambda environ=None: wayland_displays.parse(WLR)
        first, second = compositor.patches()
        with first, second:
            for _ in range(2):
                session._login_scale_hint(env, lambda n: "/usr/bin/" + n,
                                          lambda cmd, **k: spawned.append(cmd))
        self.assertEqual(len(spawned), 1)
        self.assertIn("1.5x", spawned[0][-1])
        self.assertEqual(compositor.sets, [])


class AppearanceModelTests(_Home):
    LUNA_ENV = {"RICEBOWL_DE_RECIPE": "xp-luna-columns", "RICEBOWL_DE_PANEL": "native",
                "RICEBOWL_DE_NESTED": "0"}

    def test_first_login_luna_is_running_and_next_login_default(self):
        model = settings.appearance_model(self.LUNA_ENV)
        self.assertEqual(model["running_text"], "Luna (running)")
        self.assertEqual(model["next_login"], "xp-luna-columns")
        self.assertIsNone(model["saved"])
        self.assertIn("default", model["next_login_text"])
        self.assertIn(("xp-luna-columns", "Luna"), model["choices"])
        self.assertNotIn(("classic", "Classic"), model["choices"], "unreleased rices are hidden")
        self.assertEqual([token for token, _ in model["choices"]][:3], ["meridian", "xp-luna-columns", "win10"])

    def test_saved_choice_is_separate_from_running_rice(self):
        settings.save_next_login("classic", None)
        model = settings.appearance_model(self.LUNA_ENV)
        self.assertEqual(model["running"], "xp-luna-columns")
        self.assertEqual(model["next_login"], "classic")
        self.assertEqual(model["next_login_text"], "Classic")
        # selection round-trip through the real selection file
        settings.save_next_login("xp-luna-columns", "classic")
        self.assertEqual(settings.appearance_model(self.LUNA_ENV)["next_login"],
                         "xp-luna-columns")
        self.assertEqual(settings.appearance_model(self.LUNA_ENV)["previous"], "classic")
        self.assertEqual(settings.appearance_model(self.LUNA_ENV)["saved"], "xp-luna-columns")

    def test_not_in_a_session_and_non_native_default_to_classic(self):
        model = settings.appearance_model({})
        self.assertEqual(model["next_login"], "classic")
        self.assertIn("not in a RiceBowl", model["running_text"])
        self.assertEqual(settings.appearance_model(
            {"RICEBOWL_DE_PANEL": "waybar", "RICEBOWL_DE_NESTED": "0"})["next_login"], "classic")

    def test_imported_running_rice_path_is_reduced_to_its_id(self):
        model = settings.appearance_model({"RICEBOWL_DE_RECIPE": "/x/recipes/orbit-studio.json"})
        self.assertEqual(model["running"], "orbit-studio")


if __name__ == "__main__":
    unittest.main()
