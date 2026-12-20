"""Phase M8 unit and truthful-state tests (Desktop/Drives, RiceField, System Settings, Lock)."""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

from ricebowl import cli
from ricebowl.de import (
    lock,
    lock_scene,
    meridian_settings,
    recipes,
    riceprofile,
    settings,
    udisks_watch,
    window_chrome,
)

ROOT = Path(__file__).resolve().parents[1]


class _FakeUdisksBus:
    def __init__(self, initial_paths, blocks, drives, filesystems, events):
        self._initial = list(initial_paths)
        self._blocks = dict(blocks)
        self._drives = dict(drives)
        self._fs = dict(filesystems)
        self._events = list(events)

    def list_block_paths(self):
        return list(self._initial)

    def signals(self):
        yield from self._events

    def get_all(self, path, interface):
        if interface.endswith(".Block"):
            return dict(self._blocks.get(path, {}))
        if interface.endswith(".Drive"):
            return dict(self._drives.get(path, {}))
        if interface.endswith(".Filesystem"):
            return dict(self._fs.get(path, {}))
        return {}

    def call(self, path, interface, method):
        return []


class MeridianM8DesktopDrivesTests(unittest.TestCase):
    def test_write_mounted_drives_state_is_private_and_bounded(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.chmod(tmp, 0o700)
            vols = [
                udisks_watch.Volume(
                    "/org/freedesktop/UDisks2/block_devices/sdb1",
                    "Travel USB",
                    16_000_000_000,
                    "/org/freedesktop/UDisks2/drives/usb0",
                    ("/media/simon/Travel",),
                ),
                udisks_watch.Volume(
                    "/org/freedesktop/UDisks2/block_devices/sdc1",
                    "Unmounted",
                    8_000_000_000,
                    "/org/freedesktop/UDisks2/drives/usb1",
                    (),
                ),
            ]
            out = udisks_watch.write_mounted_drives_state(vols, runtime_dir=tmp)
            self.assertIsNotNone(out)
            self.assertEqual(stat.S_IMODE(out.stat().st_mode), 0o600)
            data = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(data["version"], 1)
            self.assertEqual(len(data["drives"]), 1)
            self.assertEqual(data["drives"][0]["label"], "Travel USB")
            self.assertEqual(data["drives"][0]["mountpoint"], "/media/simon/Travel")

    def test_watch_publishes_initial_and_unplugged_mounted_drives(self):
        p1 = "/org/freedesktop/UDisks2/block_devices/sdb1"
        d1 = "/org/freedesktop/UDisks2/drives/usb0"
        bus = _FakeUdisksBus(
            [p1],
            {p1: {"IdUsage": "filesystem", "IdLabel": "Backup", "Size": 32000000000, "Drive": d1}},
            {d1: {"Removable": True}},
            {p1: {"MountPoints": ["/media/simon/Backup"]}},
            [("removed", p1, [udisks_watch.SERVICE + ".Filesystem"])],
        )
        snapshots: list[list[str]] = []
        udisks_watch.watch(
            bus,
            notify=lambda *a: None,
            opener=lambda *a: None,
            spawn=lambda fn: fn(),
            on_mounted_change=lambda vols: snapshots.append([v.label for v in vols]),
        )
        self.assertEqual(snapshots, [["Backup"], []])

    def test_parse_signals_detects_mount_properties_changed(self):
        line = (
            "/org/freedesktop/UDisks2/block_devices/sdb1: "
            "org.freedesktop.DBus.Properties.PropertiesChanged "
            "('org.freedesktop.UDisks2.Filesystem', {'MountPoints': <[b'/media/a']>} , [])"
        )
        parsed = list(udisks_watch.parse_signals([line]))
        self.assertEqual(
            parsed,
            [("changed", "/org/freedesktop/UDisks2/block_devices/sdb1", [udisks_watch.SERVICE + ".Filesystem"])],
        )

    def test_eject_by_path_rejects_untrusted_path(self):
        ok, msg = udisks_watch.eject_by_path("/etc/passwd")
        self.assertFalse(ok)
        self.assertIn("Invalid", msg)


class MeridianM8RiceFieldTests(unittest.TestCase):
    def test_render_ricefield_meridian_uses_macos_and_light_dark_palettes(self):
        meridian = recipes.parse((ROOT / "examples/wayland/meridian.json").read_bytes())
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "ricebowl"
            cfg.mkdir(mode=0o700)
            app_file = cfg / "meridian-appearance.json"

            app_file.write_text('{"version":1,"mode":"light"}\n', encoding="utf-8")
            os.chmod(app_file, 0o600)
            light_toml = riceprofile.render_ricefield(meridian, env={"XDG_CONFIG_HOME": tmp}).decode()
            self.assertIn('base_theme = "macos"', light_toml)
            self.assertNotIn("surface", light_toml)

            app_file.write_text('{"version":1,"mode":"dark"}\n', encoding="utf-8")
            os.chmod(app_file, 0o600)
            dark_toml = riceprofile.render_ricefield(meridian, env={"XDG_CONFIG_HOME": tmp}).decode()
            self.assertIn('base_theme = "macos"', dark_toml)
            self.assertNotIn("surface", dark_toml)
            self.assertEqual(light_toml, dark_toml)  # app follows the live scheme

            if shutil.which("ricefield"):
                target = Path(tmp) / "meridian.toml"
                target.write_text(dark_toml, encoding="utf-8")
                res = subprocess.run(
                    ["ricefield", "--check-theme-file", str(target)],
                    capture_output=True, text=True, check=False,
                )
                self.assertEqual(res.returncode, 0, res.stderr)

    def test_win10_gets_the_windows_10_file_manager_in_both_modes(self):
        win10 = recipes.load("win10")
        for mode in ("light", "dark"):
            with self.subTest(mode=mode), mock.patch(
                "ricebowl.de.meridian_appearance.prefers_dark", return_value=mode == "dark",
            ):
                toml = riceprofile.render_ricefield(win10, env={}).decode()
                self.assertIn('base_theme = "win10"', toml)
                self.assertNotIn("surface", toml)
                self.assertNotIn("text =", toml)

    def test_luna_ricefield_profile_unchanged(self):
        luna = recipes.parse((ROOT / "examples/wayland/xp-luna-columns.json").read_bytes())
        toml = riceprofile.render_ricefield(luna).decode()
        self.assertIn('base_theme = "xp-luna"', toml)


class MeridianM8SystemSettingsTests(unittest.TestCase):
    def test_all_17_sidebar_sections_and_search_en_de(self):
        keys = [k for k, _, _ in meridian_settings.MERIDIAN_SECTIONS]
        self.assertEqual(
            keys,
            [
                "wifi", "bluetooth", "network", "notifications", "sound", "focus",
                "displays", "wallpaper", "widgets", "battery", "lockscreen", "users", "fingerprint", "keyboard",
                "accessibility", "printers", "trackpad", "region", "timezone", "dock", "defaults", "about",
                "updates",
            ],
        )
        self.assertIn("focus", meridian_settings.meridian_search_matches("nicht stören", lang="de"))
        self.assertIn("dock", meridian_settings.meridian_search_matches("hot corners", lang="en"))
        self.assertIn("about", meridian_settings.meridian_search_matches("kernel", lang="en"))
        self.assertIn("accessibility", meridian_settings.meridian_search_matches("screen reader", lang="en"))
        self.assertEqual(meridian_settings.resolve_page("accessibility"), "accessibility")
        self.assertEqual(meridian_settings.resolve_page("audio"), "sound")
        self.assertEqual(meridian_settings.resolve_page("appearance"), "wallpaper")
        self.assertEqual(meridian_settings.resolve_page("taskbar"), "dock")

    def test_accessibility_pane_is_real_and_translated(self):
        from ricebowl.de import ui_catalog
        sections = {k: (t, d) for k, t, d in meridian_settings.MERIDIAN_SECTIONS}
        self.assertIn("accessibility", sections)
        self.assertNotIn("accessibility", meridian_settings.PAGE_ALIASES)
        for text in sections["accessibility"]:
            self.assertNotEqual(ui_catalog.translate(text, "de"), text)
        grid = [k for _t, keys in meridian_settings.MERIDIAN_HOME_GROUPS for k in keys]
        self.assertIn("accessibility", grid)

    def test_show_all_grid_lists_every_section_exactly_once(self):
        grid = [key for _title, keys in meridian_settings.MERIDIAN_HOME_GROUPS for key in keys]
        sections = [key for key, _t, _d in meridian_settings.MERIDIAN_SECTIONS
                    if key not in meridian_settings.SUBPAGES]  # reached from a parent page
        self.assertEqual(sorted(grid), sorted(sections))
        self.assertEqual(len(grid), len(set(grid)))
        self.assertEqual(meridian_settings.resolve_page("home"), "home")
        for key in sections:
            self.assertIn(key, meridian_settings.MERIDIAN_SIDEBAR_BADGES)

    def test_dock_hot_corners_and_appearance_round_trip_owner_private(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {"XDG_CONFIG_HOME": tmp}
            saved = meridian_settings.save_dock_prefs(
                {"position": "left", "icon_size": 64, "magnification": False, "auto_hide": True},
                env=env,
            )
            self.assertEqual(saved["position"], "left")
            self.assertEqual(meridian_settings.load_dock_prefs(env=env), saved)
            dock_file = Path(tmp) / "ricebowl/meridian-dock-prefs.json"
            self.assertEqual(stat.S_IMODE(dock_file.stat().st_mode), 0o600)
            # The Rust shell uses deny_unknown_fields: the file must use its key names.
            on_disk = json.loads(dock_file.read_text())
            self.assertEqual(
                set(on_disk),
                {"version", "position", "tile_size", "auto_hide", "magnification", "magnification_scale",
                 "show_trash", "show_running_apps", "show_indicators"},
            )
            self.assertEqual(on_disk["tile_size"], 64)

            hc = meridian_settings.save_hot_corners(
                {"top_left": "mission-control", "top_right": "none",
                 "bottom_left": "none", "bottom_right": "launchpad"},
                env=env,
            )
            self.assertEqual(meridian_settings.load_hot_corners(env=env), hc)
            self.assertEqual(hc["dwell_ms"], 150)
            hc = meridian_settings.save_hot_corners({**hc, "dwell_ms": 400}, env=env)
            self.assertEqual(meridian_settings.load_hot_corners(env=env)["dwell_ms"], 400)
            for bad in (-1, 2001, "400", 1.5, True):
                with self.assertRaises(ValueError):
                    meridian_settings.save_hot_corners({**hc, "dwell_ms": bad}, env=env)
            self.assertEqual(meridian_settings.save_appearance_mode("dark", env=env), "dark")
            self.assertEqual(meridian_settings.load_appearance_mode(env=env), "dark")

    def test_about_info_reads_real_system_facts(self):
        rows = dict(meridian_settings.about_info(env={"XDG_SESSION_TYPE": "wayland", "RICEBOWL_DE_RECIPE": "meridian"}))
        self.assertEqual(rows["Desktop Session"], "wayland")
        self.assertEqual(rows["Active Rice"], "meridian")
        self.assertTrue(rows["Computer Name"])
        self.assertTrue(rows["Kernel"])

    def test_truthful_focus_page_surfaces_dnd_error_without_faking(self):
        """Mirrors tests/test_p0_lane_c_truthful_pages.py: backend failure must be shown honestly."""
        class _Probe:
            def __init__(self):
                self.texts = []
                self.buttons = []
                self.states = []

            def _text(self, text, css=""):
                self.texts.append(text)

            def _button(self, label, cb, primary=False):
                self.buttons.append(label)

            def _state(self, text):
                self.states.append(text)

            def _show_content(self):
                pass

            def _background(self, task, on_done):
                try:
                    on_done(task())
                except Exception as exc:  # noqa: BLE001
                    self._state(str(exc))

            def show_page(self, name):
                pass

        probe = _Probe()
        with mock.patch.object(
            settings.notifications, "dnd_status",
            side_effect=settings.notifications.NotificationBridgeError("Mako not running"),
        ):
            settings.RiceSpiceWindow._meridian_focus(probe)
        self.assertIn("Mako not running", probe.states)
        self.assertNotIn("Turn off Do Not Disturb", probe.buttons)

    def test_cli_meridian_settings_and_mutex(self):
        with mock.patch("ricebowl.de.settings.launch") as fake_launch:
            self.assertEqual(cli.main(["de", "settings", "--meridian", "--page", "dock"]), 0)
            fake_launch.assert_called_once_with(page="dock", meridian=True)
        self.assertNotEqual(cli.main(["de", "settings", "--luna", "--meridian"]), 0)


class MeridianM8LockScreenTests(unittest.TestCase):
    def test_session_shows_meridian_and_swaylock_argv(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "ricebowl-labwc-m8test"
            cfg.mkdir(mode=0o700)
            rc = cfg / "rc.xml"
            rc.write_text(
                '<?xml version="1.0"?><labwc_config><theme><name>RiceBowl-Meridian</name></theme></labwc_config>',
                encoding="utf-8",
            )
            os.chmod(rc, 0o600)
            env = {
                "RICEBOWL_DE_SESSION_CONFIG": str(cfg),
                "XDG_CONFIG_HOME": tmp,
                "USER": "simon",
            }
            self.assertTrue(window_chrome.session_shows_meridian(env))
            self.assertFalse(window_chrome.session_shows_luna(env))

            from ricebowl.de import wayland_displays
            parsed_outputs = wayland_displays.parse(
                "HEADLESS-1 \"Headless\"\n  Enabled: yes\n  Modes:\n"
                "    1024x768 px, 60.000000 Hz (current)\n  Position: 0,0\n"
                "  Transform: normal\n  Scale: 1.000000\n"
            )
            scene = lock_scene.prepare_meridian(env, outputs=lambda _e: parsed_outputs)
            self.assertIsNotNone(scene)
            # One output (or several of equal size): the ring lives inside the password field.
            self.assertEqual(scene.layout, "field")
            self.assertIsNotNone(scene.center)
            avatar_radius, _t, _c = lock_scene.ring_geometry(
                lock_scene.load_scene(lock_scene.MERIDIAN_SCENE_FILE),
                [lock_scene.OutputPlan("HEADLESS-1", (1024, 768), 1.0)], "centered")
            geometry = lock_scene.meridian_field_geometry((1024, 768), avatar_radius)
            self.assertEqual(scene.center, (geometry["ring_cx"], geometry["ring_cy"]))
            self.assertLess(scene.radius, geometry["pill_h"] // 2)
            self.assertEqual(len(scene.images), 1)
            img_path = scene.images[0][1]
            self.assertTrue(img_path.is_file())
            self.assertEqual(stat.S_IMODE(img_path.stat().st_mode), 0o600)
            with Image.open(img_path) as im:
                self.assertEqual(im.size, (1024, 768))

            with mock.patch.object(lock_scene, "prepare_meridian", return_value=scene):
                argv = lock.swaylock_argv("/usr/bin/swaylock", env)
            self.assertIn("--indicator-idle-visible", argv)
            self.assertIn(f"HEADLESS-1:{img_path}", argv)
            self.assertIn("Inter", argv)
            self.assertIn("00000000", argv)
            self.assertEqual(argv[argv.index("--indicator-x-position") + 1], str(scene.center[0]))
            self.assertEqual(argv[argv.index("--indicator-y-position") + 1], str(scene.center[1]))
            mixed = wayland_displays.parse(
                "A \"a\"\n  Enabled: yes\n  Modes:\n    1024x768 px, 60.000000 Hz (current)\n"
                "  Position: 0,0\n  Transform: normal\n  Scale: 1.000000\n"
                "B \"b\"\n  Enabled: yes\n  Modes:\n    1280x800 px, 60.000000 Hz (current)\n"
                "  Position: 1024,0\n  Transform: normal\n  Scale: 1.000000\n"
            )
            fallback = lock_scene.prepare_meridian(env, outputs=lambda _e: mixed)
            # swaylock takes one indicator position for all outputs, so mixed sizes keep the
            # ring centred around the avatar.
            self.assertEqual(fallback.layout, "centered")
            self.assertIsNone(fallback.center)


if __name__ == "__main__":
    unittest.main()


class AccentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = {"XDG_CONFIG_HOME": self.tmp.name, "HOME": self.tmp.name}

    def test_accent_round_trip_keeps_mode_and_matches_the_shell_file_format(self):
        meridian_settings.save_appearance_mode("dark", env=self.env)
        self.assertEqual(meridian_settings.load_appearance_accent(env=self.env), "#2b6ef2")
        self.assertEqual(meridian_settings.save_appearance_accent("#2FA44F", env=self.env), "#2fa44f")
        self.assertEqual(meridian_settings.load_appearance_mode(env=self.env), "dark")
        path = Path(self.tmp.name) / "ricebowl" / "meridian-appearance.json"
        # The Rust shell denies unknown fields: only these keys may exist.
        self.assertEqual(json.loads(path.read_text()),
                         {"version": 1, "mode": "dark", "accent": "#2fa44f"})
        meridian_settings.save_appearance_mode("light", env=self.env)
        self.assertEqual(meridian_settings.load_appearance_accent(env=self.env), "#2fa44f")
        meridian_settings.save_appearance_accent("#2b6ef2", env=self.env)
        self.assertNotIn("accent", json.loads(path.read_text()))

    def test_auto_mode_round_trip_and_file_format(self):
        meridian_settings.save_appearance_mode("auto", env=self.env, auto=("20:30", "06:15"))
        self.assertEqual(meridian_settings.load_appearance_mode(env=self.env), "auto")
        self.assertEqual(meridian_settings.load_appearance_auto(env=self.env), ("20:30", "06:15"))
        path = Path(self.tmp.name) / "ricebowl" / "meridian-appearance.json"
        self.assertEqual(json.loads(path.read_text()),
                         {"version": 1, "mode": "auto", "auto_from": "20:30", "auto_to": "06:15"})
        meridian_settings.save_appearance_accent("#2fa44f", env=self.env)
        saved = json.loads(path.read_text())
        self.assertEqual((saved["mode"], saved["auto_from"], saved["accent"]), ("auto", "20:30", "#2fa44f"))
        meridian_settings.save_appearance_mode("light", env=self.env)
        self.assertNotIn("auto_from", json.loads(path.read_text()))

    def test_auto_mode_defaults_and_validation(self):
        meridian_settings.save_appearance_mode("auto", env=self.env)
        self.assertEqual(meridian_settings.load_appearance_auto(env=self.env), ("19:00", "07:00"))
        for bad in (("25:00", "07:00"), ("07:00", "07:00"), ("7:00", "08:00"), ("19:00",)):
            with self.assertRaises(ValueError):
                meridian_settings.save_appearance_mode("auto", env=self.env, auto=bad)

    def test_gtk_side_resolves_auto_once(self):
        from ricebowl.de import meridian_appearance
        import datetime
        data = {"mode": "auto", "auto_from": "00:00", "auto_to": "23:59"}
        with mock.patch.object(meridian_appearance, "_read_appearance_json", return_value=data):
            self.assertIn(meridian_appearance._read_appearance_override({}), ("dark", "light"))
        data = {"mode": "auto", "auto_from": "bad", "auto_to": "07:00"}
        with mock.patch.object(meridian_appearance, "_read_appearance_json", return_value=data):
            self.assertEqual(meridian_appearance._read_appearance_override({}), "light")

    def test_invalid_accent_is_refused(self):
        for bad in ("red", "#12345", "#gggggg", "2b6ef2", "#2b6ef2; x"):
            with self.assertRaises(ValueError):
                meridian_settings.save_appearance_accent(bad, env=self.env)

    def test_css_recolour_replaces_every_blue_variant(self):
        css = meridian_settings.MERIDIAN_LIGHT_CSS
        out = meridian_settings.accent_css(css, "#2fa44f")
        for old in ("#2b6ef2", "#1f5ad1", "rgba(43,110,242"):
            self.assertNotIn(old, out)
        self.assertIn("#2fa44f", out)
        self.assertEqual(meridian_settings.accent_css(css, "#2b6ef2"), css)
