"""M2-4: Meridian labwc 0.7.x window chrome and private GTK CSD decoration layout."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from unittest import mock
import xml.etree.ElementTree as ET
from pathlib import Path

from ricebowl.de import meridian_appearance, recipes, window_chrome
from ricebowl.de.window_chrome import (
    LABWC_THEMERC_KEYS,
    MERIDIAN_CORNER_RADIUS,
    MERIDIAN_DARK_THEME_NAME,
    MERIDIAN_DARK_THEME_SOURCE,
    MERIDIAN_THEME_NAME,
    MERIDIAN_THEME_SOURCE,
    labwc_chrome,
    labwc_rc,
    meridian_themerc,
    themerc_keys,
)

ROOT = Path(__file__).resolve().parents[1]
BASE_RC = (ROOT / "ricebowl/de/resources/labwc/rc.xml").read_text(encoding="utf-8")


class MeridianWindowChromeTests(unittest.TestCase):
    def setUp(self):
        # Never read the real owner's shortcuts (a saved bare Super_L changes the rc).
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        patched = mock.patch.dict(os.environ, {"HOME": home.name, "XDG_CONFIG_HOME": home.name})
        patched.start()
        self.addCleanup(patched.stop)

    def _meridian(self):
        return recipes.load("meridian")

    def test_meridian_themerc_uses_only_shared_labwc_071_072_keys(self):
        meridian = self._meridian()
        patched = mock.patch.dict(os.environ, {"RICEBOWL_LABWC_VERSION": "labwc 0.7.1"})
        patched.start()
        self.addCleanup(patched.stop)
        for dark, tracked in ((False, MERIDIAN_THEME_SOURCE), (True, MERIDIAN_DARK_THEME_SOURCE)):
            with self.subTest(dark=dark):
                text = labwc_chrome(meridian, dark=dark)
                self.assertEqual(text, meridian_themerc(dark=dark))
                self.assertEqual((tracked / "themerc").read_text(encoding="utf-8"), text)
                keys = themerc_keys(text)
                self.assertTrue(keys)
                self.assertEqual([k for k in keys if k not in LABWC_THEMERC_KEYS], [])
                self.assertEqual(len(keys), len(set(keys)))
                self.assertIn("window.label.text.justify: Center", text)

    def test_shadow_keys_only_for_labwc_072_or_newer(self):
        from ricebowl.de.window_chrome import (
            LABWC_072_ONLY_THEMERC_KEYS, labwc_has_shadows, parse_labwc_version)
        self.assertEqual(parse_labwc_version("labwc 0.7.2 (+xwayland +svg)"), (0, 7, 2))
        self.assertEqual(parse_labwc_version("labwc 0.8"), (0, 8, 0))
        self.assertIsNone(parse_labwc_version("garbage"))
        self.assertFalse(labwc_has_shadows((0, 7, 1)))
        self.assertTrue(labwc_has_shadows((0, 7, 2)))
        self.assertTrue(labwc_has_shadows((0, 8, 0)))
        with mock.patch("ricebowl.de.window_chrome.installed_labwc_version", return_value=None):
            self.assertFalse(labwc_has_shadows(parse_labwc_version("")))
        meridian = self._meridian()
        for dark in (False, True):
            with self.subTest(dark=dark):
                with mock.patch.dict(os.environ, {"RICEBOWL_LABWC_VERSION": "labwc 0.7.1"}):
                    old = labwc_chrome(meridian, dark=dark)
                with mock.patch.dict(os.environ, {"RICEBOWL_LABWC_VERSION": "labwc 0.7.2"}):
                    new = labwc_chrome(meridian, dark=dark)
                self.assertNotIn("shadow", old)
                keys = themerc_keys(new)
                shadows = [k for k in keys if "shadow" in k]
                self.assertEqual(len(shadows), 4)
                self.assertTrue(set(shadows) <= LABWC_072_ONLY_THEMERC_KEYS)
                self.assertEqual(len(keys), len(set(keys)))

    def test_meridian_rc_sets_inter_font_corner_radius_10_and_theme_name(self):
        meridian = self._meridian()
        for dark, expected_name in ((False, MERIDIAN_THEME_NAME), (True, MERIDIAN_DARK_THEME_NAME)):
            with self.subTest(dark=dark):
                root = ET.fromstring(labwc_rc(BASE_RC, meridian, dark=dark))
                self.assertEqual(root.findtext("theme/name"), expected_name)
                self.assertEqual(root.findtext("theme/cornerRadius"), str(MERIDIAN_CORNER_RADIUS))
                fonts = {f.get("place"): f for f in root.findall("theme/font")}
                self.assertEqual(set(fonts), {"ActiveWindow", "InactiveWindow", "MenuItem", "OSD"})
                self.assertTrue(fonts["ActiveWindow"].findtext("name").startswith("Inter,"))
                self.assertIn("Liberation Sans", fonts["ActiveWindow"].findtext("name"))
                self.assertEqual(root.findtext("core/decoration"), "server")
                self.assertEqual(root.findtext("placement/policy"), "center")
                desktops = root.find("desktops")
                self.assertIsNotNone(desktops)
                self.assertEqual(desktops.get("number"), "4")
                keybinds = {
                    kb.get("key"): (kb.findall("action/command") or [None])[-1]
                    for kb in root.findall("keyboard/keybind")
                }
                keybinds = {k: (v.text if v is not None else None) for k, v in keybinds.items()}
                for key, expected_cmd in window_chrome._meridian_execute_keybinds(
                        {"HOME": "/nonexistent-ricebowl-home"}):
                    self.assertEqual(keybinds.get(key), expected_cmd, key)
                actions = {
                    # The Super-tap cancel step comes first in every Super combination.
                    kb.get("key"): kb.find(
                        "action[@name!='Execute']"
                        if kb.find("action[@name='Execute']/command") is not None
                        and kb.findtext("action/command") == window_chrome.SUPER_CANCEL_COMMAND
                        else "action")
                    for kb in root.findall("keyboard/keybind")
                }
                for key, expected_name, expected_attrs in window_chrome.MERIDIAN_LABWC_KEYBINDS:
                    act = actions.get(key)
                    self.assertIsNotNone(act, key)
                    self.assertEqual(act.get("name"), expected_name, key)
                    for attr, val in expected_attrs.items():
                        self.assertEqual(act.get(attr), val, f"{key}:{attr}")
                # Base W-space (fuzzel) must be replaced, never duplicated.
                w_space = root.findall("keyboard/keybind[@key='W-space']")
                self.assertEqual(len(w_space), 1)

    def test_bare_super_is_the_only_modifier_only_default_and_super_enter_maximizes(self):
        # Default spotlight is Super_L; on labwc >= 0.7.2 it uses native onRelease="yes"
        # without super-tap/super-cancel, while 0.7.1 falls back to SUPER_TAP_COMMAND.
        with mock.patch.dict(os.environ, {"RICEBOWL_LABWC_VERSION": "0.7.4"}):
            keys = dict(window_chrome._meridian_execute_keybinds({}))
            self.assertEqual(keys.get("Super_L"), "riceplate-native --desktop-command spotlight")
            self.assertNotIn("Control_L", keys)
            self.assertIn("W-space", keys)
            self.assertIn("Print", keys)
            self.assertTrue(keys["Print"].endswith("de screenshot --shot-ui"))  # area choice
            self.assertIn("S-Print", keys)
            self.assertIn("A-Print", keys)
            keyboard = ET.fromstring("<keyboard><default/></keyboard>")
            with mock.patch("ricebowl.de.meridian_settings.load_shortcuts",
                            return_value={"finder": "W-e", "spotlight": "Super_L"}):
                window_chrome._apply_meridian_keybinds(keyboard, {})
            kb = keyboard.find("./keybind[@key='Super_L']")
            self.assertIsNotNone(kb)
            self.assertEqual(kb.get("onRelease"), "yes")
            self.assertNotIn("super-cancel", ET.tostring(keyboard, encoding="unicode"))
        self.assertIn(("W-Return", "ToggleMaximize", {}), window_chrome.MERIDIAN_LABWC_KEYBINDS)

    def test_bare_super_tap_opens_spotlight_and_finder_is_super_e(self):
        from ricebowl.de import meridian_settings

        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "ricebowl"
            cfg.mkdir(mode=0o700)
            path = cfg / "meridian-shortcuts.json"
            path.write_text('{"version": 1, "finder": "", "spotlight": "Super_L", "launchpad": "F4"}')
            path.chmod(0o600)
            env = {"XDG_CONFIG_HOME": tmp, "HOME": tmp}
            shortcuts = meridian_settings.load_shortcuts(env)
            self.assertEqual(shortcuts["finder"], "W-e")
            self.assertEqual(shortcuts["spotlight"], "Super_L")
            with mock.patch.dict(os.environ, {"RICEBOWL_LABWC_VERSION": "0.7.1"}):
                binds = dict(window_chrome._meridian_execute_keybinds(env))
                self.assertEqual(binds["Super_L"], window_chrome.SUPER_TAP_COMMAND)
            self.assertEqual(binds["W-e"], "riceplate-native --desktop-command finder")
            self.assertEqual(binds["W-space"], "riceplate-native --desktop-command spotlight")
            self.assertEqual(binds["C-A-m"], "riceplate-native --desktop-command focus-menubar")
            self.assertNotIn("Control_L", binds)
            # Finder never takes a bare Super tap.
            path.write_text('{"version": 1, "finder": "Super_L"}')
            path.chmod(0o600)
            self.assertEqual(meridian_settings.load_shortcuts(env)["finder"], "W-e")

    def test_without_a_bare_super_no_cancel_step_is_added(self):
        keyboard = ET.fromstring("<keyboard><default/></keyboard>")
        no_super = {"HOME": "/nonexistent-ricebowl-home"}
        with mock.patch("ricebowl.de.meridian_settings.load_shortcuts",
                        return_value={"finder": "W-e", "spotlight": "W-space"}):
            window_chrome._apply_meridian_keybinds(keyboard, no_super)
        text = ET.tostring(keyboard, encoding="unicode")
        self.assertNotIn("super-cancel", text)
        self.assertNotIn("super-tap", text)

    def test_luna_and_classic_rc_stay_unchanged(self):
        luna = recipes.load("xp-luna-columns")
        classic = recipes.load("classic")
        self.assertIs(labwc_rc(BASE_RC, classic), BASE_RC)
        luna_root = ET.fromstring(labwc_rc(BASE_RC, luna))
        self.assertEqual(luna_root.findtext("theme/name"), window_chrome.LUNA_THEME_NAME)
        self.assertEqual(luna_root.findtext("theme/cornerRadius"), str(window_chrome.LUNA_CORNER_RADIUS))

    def test_install_private_meridian_theme_copies_bounded_files_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "ricebowl-labwc-test"
            config.mkdir(mode=0o700)
            for dark in (False, True):
                window_chrome.install_private_meridian_theme(config, dark=dark)
                self.assertTrue(window_chrome.private_meridian_theme_installed(config, dark=dark))

    def test_private_gtk_csd_layout_never_touches_home_config_and_restores_env(self):
        meridian = self._meridian()
        luna = recipes.load("xp-luna-columns")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            home.mkdir(mode=0o700)
            config = root / "runtime/ricebowl-labwc-test"
            config.mkdir(parents=True, mode=0o700)
            base_env = {
                "HOME": str(home),
                "XDG_CONFIG_HOME": str(home / ".config"),
                "XDG_CONFIG_DIRS": "/etc/xdg",
            }
            # Non-Meridian recipes produce empty overrides and write nothing.
            self.assertEqual(meridian_appearance.prepare(config, luna, base_env), {})
            self.assertFalse((config / "meridian-gtk").exists())

            overrides = meridian_appearance.prepare(config, meridian, base_env, dark=False)
            self.assertIn("XDG_CONFIG_DIRS", overrides)
            self.assertTrue(overrides["XDG_CONFIG_DIRS"].startswith(str(config / "meridian-gtk") + ":"))
            for subdir in ("gtk-3.0", "gtk-4.0"):
                ini = (config / "meridian-gtk" / subdir / "settings.ini").read_text(encoding="utf-8")
                self.assertIn("gtk-decoration-layout=:minimize,maximize,close", ini)
            # Never writes ~/.config/gtk-*
            self.assertFalse((home / ".config/gtk-3.0").exists())
            self.assertFalse((home / ".config/gtk-4.0").exists())

            # Switching back to another rice restores the original env exactly.
            applied = meridian_appearance.environment(base_env, overrides)
            self.assertEqual(applied.get("GTK_THEME"), "RiceBowl-Meridian")
            # Original Meridian cursors are session-private; the size stays the user's.
            self.assertEqual(applied.get("XCURSOR_THEME"), "RiceBowl-Meridian-Cursors")
            self.assertTrue(applied["XCURSOR_PATH"].startswith(str(config / "share/icons") + ":"))
            self.assertTrue((config / "share/icons/RiceBowl-Meridian-Cursors/cursors/left_ptr").is_file())
            self.assertNotIn("XCURSOR_SIZE", applied)
            self.assertIn(meridian_appearance.BASE_KEY, applied)
            restored = meridian_appearance.environment(applied, {})
            self.assertEqual(restored, base_env)
            # Waterfox/Firefox run as native Wayland clients in Meridian only,
            # so they never start the lazy Xwayland server.
            self.assertEqual(applied.get("MOZ_ENABLE_WAYLAND"), "1")
            self.assertEqual(applied.get("MOZ_DBUS_REMOTE"), "1")
            self.assertNotIn("MOZ_ENABLE_WAYLAND", restored)
            # An explicit owner choice is never overridden.
            own = meridian_appearance.prepare(
                config, meridian, {**base_env, "MOZ_ENABLE_WAYLAND": "0"}, dark=False)
            self.assertNotIn("MOZ_ENABLE_WAYLAND", own)
            self.assertEqual(own.get("MOZ_DBUS_REMOTE"), "1")
            # A base recorded by an older RiceBowl (fewer variables) still
            # restores what it recorded and leaves the rest alone.
            older = {key: None for key in meridian_appearance.MANAGED[:6]}
            older["GTK_THEME"] = "Mint-Y"
            legacy = {"GTK_THEME": "RiceBowl-Meridian", "MOZ_ENABLE_WAYLAND": "0",
                      meridian_appearance.BASE_KEY: json.dumps(older)}
            self.assertEqual(meridian_appearance.base_environment(legacy),
                             {"GTK_THEME": "Mint-Y", "MOZ_ENABLE_WAYLAND": "0"})

            # Dark mode selects RiceBowl-Meridian-Dark and copies gtk-{3,4}.0/gtk.css
            dark_overrides = meridian_appearance.prepare(config, meridian, base_env, dark=True)
            self.assertEqual(dark_overrides.get("GTK_THEME"), "RiceBowl-Meridian-Dark")
            self.assertTrue((config / "share/themes/RiceBowl-Meridian-Dark/gtk-3.0/gtk.css").is_file())
            self.assertTrue((config / "share/themes/RiceBowl-Meridian-Dark/gtk-4.0/gtk.css").is_file())
            self.assertTrue((config / "share/icons/RiceBowl-Meridian-Icons/index.theme").is_file())
            self.assertIn(
                "Inherits=Papirus-Dark,Papirus,Adwaita,hicolor",
                (config / "share/icons/RiceBowl-Meridian-Icons/index.theme").read_text(encoding="utf-8"),
            )
            ini_dark = (config / "meridian-gtk/gtk-3.0/settings.ini").read_text(encoding="utf-8")
            self.assertIn("gtk-application-prefer-dark-theme=1", ini_dark)
            self.assertIn("gtk-icon-theme-name=RiceBowl-Meridian-Icons", ini_dark)
            self.assertIn("gtk-font-name=Inter 10", ini_dark)  # O-M5 enabled by default

            # HighContrast accessibility theme always wins over GTK_THEME
            hc_env = {**base_env, "GTK_THEME": "HighContrast"}
            hc_overrides = meridian_appearance.prepare(config, meridian, hc_env, dark=True)
            self.assertNotIn("GTK_THEME", hc_overrides)

            # Explicit opt-out app_font_inter=false restores system app font
            rb_cfg = home / ".config/ricebowl"
            rb_cfg.mkdir(parents=True, mode=0o700)
            app_json = rb_cfg / "meridian-appearance.json"
            app_json.write_text('{"version":1,"mode":"dark","app_font_inter":false}\n', encoding="utf-8")
            os.chmod(app_json, 0o600)
            opt_overrides = meridian_appearance.prepare(config, meridian, base_env, dark=True)
            self.assertEqual(opt_overrides.get("GTK_THEME"), "RiceBowl-Meridian-Dark")
            ini_opt = (config / "meridian-gtk/gtk-3.0/settings.ini").read_text(encoding="utf-8")
            self.assertNotIn("gtk-font-name=Inter", ini_opt)

            # Honest diagnostics report GTK, icons, dconf, Qt, cursor, and O-M5 font state
            rows = {name: status for name, status, _label, _detail in meridian_appearance.checks(base_env)}
            self.assertEqual(rows["meridian_gtk"], "ok")
            self.assertEqual(rows["meridian_icons"], "ok")
            self.assertEqual(rows["meridian_cursor"], "ok")
            self.assertEqual(rows["meridian_app_font"], "ok")

    def test_window_buttons_setting_drives_gtk_and_labwc_08(self):
        meridian = self._meridian()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            home.mkdir(mode=0o700)
            rb_cfg = home / ".config/ricebowl"
            rb_cfg.mkdir(parents=True, mode=0o700)
            config = root / "runtime/ricebowl-labwc-test"
            config.mkdir(parents=True, mode=0o700)
            base_env = {
                "HOME": str(home),
                "XDG_CONFIG_HOME": str(home / ".config"),
                "XDG_CONFIG_DIRS": "/etc/xdg",
            }
            app_json = rb_cfg / "meridian-appearance.json"
            app_json.write_text('{"version":1,"mode":"dark","window_buttons":"left"}\n', encoding="utf-8")
            os.chmod(app_json, 0o600)

            meridian_appearance.prepare(config, meridian, base_env, dark=True)
            for subdir in ("gtk-3.0", "gtk-4.0"):
                ini = (config / "meridian-gtk" / subdir / "settings.ini").read_text(encoding="utf-8")
                self.assertIn("gtk-decoration-layout=close,minimize,maximize:", ini)

            with mock.patch.dict(os.environ, {"RICEBOWL_LABWC_VERSION": "labwc 0.7.4"}):
                rc_07 = ET.fromstring(labwc_rc(BASE_RC, meridian, dark=True, env=base_env))
                self.assertIsNone(rc_07.find("theme/titlebar"))
            with mock.patch.dict(os.environ, {"RICEBOWL_LABWC_VERSION": "labwc 0.8.0"}):
                rc_left = ET.fromstring(labwc_rc(BASE_RC, meridian, dark=True, env=base_env))
                self.assertEqual(rc_left.findtext("theme/titlebar/layout"), "close,iconify,max:")
                rc_right = ET.fromstring(
                    labwc_rc(BASE_RC, meridian, dark=True, button_side="right", env=base_env)
                )
                self.assertEqual(rc_right.findtext("theme/titlebar/layout"), "icon:iconify,max,close")

            app_json.write_text('{"version":1,"mode":"dark","window_buttons":"right"}\n', encoding="utf-8")
            os.chmod(app_json, 0o600)
            meridian_appearance.prepare(config, meridian, base_env, dark=True)
            ini_r = (config / "meridian-gtk/gtk-3.0/settings.ini").read_text(encoding="utf-8")
            self.assertIn("gtk-decoration-layout=:minimize,maximize,close", ini_r)


if __name__ == "__main__":
    unittest.main()
