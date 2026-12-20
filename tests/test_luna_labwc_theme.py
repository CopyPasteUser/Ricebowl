"""LX1: real labwc 0.7.x XP Luna window chrome (keys, art, session glue, rollback)."""

import os
import re
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from contextlib import ExitStack
from dataclasses import replace
from pathlib import Path
from unittest import mock

from ricebowl.de import live_recovery, recipes, session, staging, window_chrome
from ricebowl.de.window_chrome import (
    LABWC_071_THEMERC_KEYS, LABWC_072_ONLY_THEMERC_KEYS, LABWC_072_THEMERC_KEYS,
    LABWC_THEMERC_KEYS, LUNA_BUTTON_IMAGES, LUNA_THEME_SOURCE, labwc_chrome, labwc_rc,
    luna_themerc, themerc_keys)

ROOT = Path(__file__).resolve().parents[1]
LUNA = ROOT / "examples/wayland/xp-luna-columns.json"
# Pinned 0.7.2 source provisioned for local CI; the table is also checked there.
LABWC_072_SOURCE = Path("/opt/labwc-sg5-src/src/theme.c")


def unknown_keys(text: str) -> list[str]:
    return [key for key in themerc_keys(text) if key not in LABWC_THEMERC_KEYS]


def _luna():
    return recipes.parse(LUNA.read_bytes())


class ThemercKeyContractTests(unittest.TestCase):
    def test_every_emitted_key_is_parsed_by_labwc_071_and_072(self):
        luna = _luna()
        generic = replace(luna, recipe_id="not-xp-luna")
        texts = {"luna": labwc_chrome(luna), "generic-columns": labwc_chrome(generic),
                 "tracked-themerc": (LUNA_THEME_SOURCE / "themerc").read_text(encoding="utf-8")}
        for name, text in texts.items():
            with self.subTest(name=name):
                self.assertIsNotNone(text)
                self.assertTrue(themerc_keys(text))
                self.assertEqual(unknown_keys(text), [])
                self.assertEqual(len(themerc_keys(text)), len(set(themerc_keys(text))))

    def test_unknown_or_072_only_keys_are_rejected(self):
        dead = ("window.active.title.bg: Gradient Vertical\n"
                "window.active.title.bg.colorTo: #17438f\n"
                "window.button.width: 26\nwindow.titlebar.padding.height: 2\n"
                "window.active.shadow.size: 40\n")
        self.assertEqual(unknown_keys(dead), [
            "window.active.title.bg", "window.active.title.bg.colorTo",
            "window.button.width", "window.titlebar.padding.height",
            "window.active.shadow.size"])
        self.assertFalse(LABWC_072_ONLY_THEMERC_KEYS & LABWC_THEMERC_KEYS)
        self.assertEqual(LABWC_THEMERC_KEYS, LABWC_071_THEMERC_KEYS)
        self.assertEqual(len(LABWC_071_THEMERC_KEYS), 47)

    def test_key_table_matches_the_pinned_072_source_when_present(self):
        if not LABWC_072_SOURCE.is_file():
            self.skipTest("pinned labwc 0.7.2 source is not provisioned on this host")
        source = LABWC_072_SOURCE.read_text(encoding="utf-8")
        parsed = set(re.findall(r'match_glob\(key, "([^"]+)"\)', source))
        self.assertEqual(parsed, set(LABWC_072_THEMERC_KEYS))

    def test_luna_chrome_has_titlebar_height_and_distinct_states(self):
        values = dict(line.split(": ", 1) for line in luna_themerc().splitlines()
                      if line and not line.startswith("#"))
        self.assertTrue(28 <= int(values["titlebar.height"]) <= 30)
        self.assertNotEqual(values["window.active.title.bg.color"],
                            values["window.inactive.title.bg.color"])
        self.assertEqual(values["window.active.label.text.color"], "#ffffff")
        for key in ("osd.bg.color", "osd.border.color", "osd.label.text.color",
                    "menu.items.active.bg.color"):
            self.assertIn(key, values)


class LunaButtonArtTests(unittest.TestCase):
    def setUp(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow is a dev-only asset-generation dependency")
        self.Image = Image

    def test_tracked_theme_is_exactly_the_generator_output(self):
        result = subprocess.run([sys.executable, str(ROOT / "scripts/build_luna_labwc_theme.py"),
                                 "--check"], capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((LUNA_THEME_SOURCE / "themerc").read_text(encoding="utf-8"),
                         luna_themerc())

    def test_png_sizes_alpha_and_colours(self):
        names = sorted(path.name for path in LUNA_THEME_SOURCE.glob("*.png"))
        self.assertEqual(names, sorted(LUNA_BUTTON_IMAGES))
        self.assertEqual(len(names), 20)
        for name in names:
            with self.subTest(name=name), self.Image.open(LUNA_THEME_SOURCE / name) as image:
                self.assertEqual(image.format, "PNG")
                self.assertEqual(image.mode, "RGBA")
                # Fits labwc's fixed 26 px slot without downscaling.
                self.assertEqual(image.size, (21, 21))
                self.assertLess((LUNA_THEME_SOURCE / name).stat().st_size, 4096)
                pixels = image.load()
                for corner in ((0, 0), (20, 0), (0, 20), (20, 20)):
                    self.assertEqual(pixels[corner][3], 0, corner)
                if name.startswith("menu"):
                    continue
                r, g, b, a = pixels[3, 17]  # face below the glyphs
                self.assertEqual(a, 255)
                if name.startswith("close"):
                    self.assertGreater(r, g + 40)
                    self.assertGreater(r, b + 40)
                else:
                    self.assertGreater(b, r + 30)
                whites = sum(1 for y in range(21) for x in range(3, 18)
                             if min(pixels[x, y][:3]) > 225 and pixels[x, y][3] > 200)
                self.assertGreater(whites, 8, "white glyph missing")

    def test_active_hover_and_inactive_differ(self):
        for button in ("iconify", "max", "max_toggled", "close", "menu"):
            with self.subTest(button=button):
                images = [self.Image.open(LUNA_THEME_SOURCE / f"{button}{suffix}.png").tobytes()
                          for suffix in ("-active", "_hover-active", "-inactive")]
                self.assertEqual(len(set(images)), 3)


class LunaRcAndMenuTests(unittest.TestCase):
    BASE = (ROOT / "ricebowl/de/resources/labwc/rc.xml").read_text(encoding="utf-8")

    def test_luna_rc_sets_theme_corner_fonts_and_switcher(self):
        root = ET.fromstring(labwc_rc(self.BASE, _luna()))
        self.assertEqual(root.findtext("theme/name"), "RiceBowl-Luna")
        self.assertEqual(root.findtext("theme/cornerRadius"), "7")
        fonts = {font.get("place"): font for font in root.findall("theme/font")}
        self.assertEqual(set(fonts), {"ActiveWindow", "InactiveWindow", "MenuItem", "OSD"})
        self.assertEqual(fonts["ActiveWindow"].findtext("weight"), "bold")
        self.assertTrue(fonts["ActiveWindow"].findtext("name").startswith("Tahoma,"))
        self.assertIn("Liberation Sans", fonts["ActiveWindow"].findtext("name"))
        fields = root.findall("windowSwitcher/fields/field")
        self.assertEqual([field.get("content") for field in fields], ["title"])
        # Existing reviewed shortcuts survive.
        self.assertTrue(root.findall("keyboard/keybind[@key='W-l']"))

    def test_other_rices_get_the_base_rc_byte_for_byte(self):
        classic = recipes.load("classic")
        generic = replace(_luna(), recipe_id="not-xp-luna")
        for recipe in (None, classic, generic):
            self.assertIs(labwc_rc(self.BASE, recipe), self.BASE)
        luna = labwc_rc(self.BASE, _luna())
        stripped = ET.fromstring(window_chrome.without_luna_rc(luna))
        self.assertIsNone(stripped.find("theme"))
        self.assertIsNone(stripped.find("windowSwitcher"))
        self.assertIs(window_chrome.without_luna_rc(self.BASE), self.BASE)

    def test_luna_client_menu_is_xp_and_desktop_menu_keeps_safe_exit(self):
        root = ET.fromstring(recipes.labwc_menu(_luna()))
        client = root.find("menu[@id='client-menu']")
        self.assertIsNotNone(client)
        items = [(item.get("label"), item.find("action").get("name"))
                 for item in client.findall("item")]
        self.assertEqual(items, [("Restore", "ToggleMaximize"), ("Move", "Move"),
                                 ("Size", "Resize"), ("Minimize", "Iconify"),
                                 ("Maximize", "Maximize"), ("Close", "Close")])
        self.assertFalse([node for node in client.iter("action") if node.get("command")])
        desktop = root.find("menu[@id='root-menu']")
        # LX6: only the fixed XP desktop cascades; rice groups (Programs,
        # Places, Session) belong to the Start menu.
        self.assertEqual([node.get("id") for node in desktop.findall("menu")],
                         ["luna-arrange-icons", "luna-new"],
                         "rice groups belong to the Start menu")
        self.assertEqual(desktop.findall("item")[-1].get("label"), "Log out of RiceBowl")
        other = ET.fromstring(recipes.labwc_menu(replace(_luna(), recipe_id="not-xp-luna")))
        self.assertIsNone(other.find("menu[@id='client-menu']"))
        self.assertTrue(other.find("menu[@id='root-menu']").findall("menu"))


class PrivateThemeInstallTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.config = Path(self.temp.name) / "config"
        self.config.mkdir(mode=0o700)

    def test_install_copies_only_fixed_files_owner_only(self):
        target = window_chrome.install_private_theme(self.config)
        self.assertEqual(sorted(path.name for path in target.iterdir()),
                         sorted(window_chrome.LUNA_THEME_FILES))
        for path in target.iterdir():
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(path.read_bytes(), (LUNA_THEME_SOURCE / path.name).read_bytes())
        self.assertTrue(window_chrome.private_theme_installed(self.config))
        window_chrome.install_private_theme(self.config)  # idempotent

    def test_symlinked_or_oversized_source_is_refused(self):
        source = Path(self.temp.name) / "source"
        source.mkdir()
        for name in window_chrome.LUNA_THEME_FILES:
            (source / name).write_bytes((LUNA_THEME_SOURCE / name).read_bytes())
        (source / "themerc").unlink()
        (source / "themerc").symlink_to(LUNA_THEME_SOURCE / "themerc")
        with self.assertRaises(OSError):
            window_chrome.install_private_theme(self.config, source)
        (source / "themerc").unlink()
        (source / "themerc").write_bytes(b"#" * (70 * 1024))
        with self.assertRaises(OSError):
            window_chrome.install_private_theme(self.config, source)

    def test_session_data_dirs_prepend_keeps_xdg_default(self):
        self.assertEqual(window_chrome.session_data_dirs(self.config, None),
                         f"{self.config}/share:/usr/local/share:/usr/share")
        self.assertEqual(window_chrome.session_data_dirs(self.config, "/opt/x:/usr/share"),
                         f"{self.config}/share:/opt/x:/usr/share")


class _ExecCalled(Exception):
    def __init__(self, program, argv, env):
        super().__init__(program)
        self.program, self.argv, self.env = program, argv, env


def _record_exec(program, argv, env):
    raise _ExecCalled(program, argv, env)


class LunaStartPathTests(unittest.TestCase):
    """Every way of starting Luna gets the Luna chrome (plan §2.5)."""

    def setUp(self):
        self.runtime = tempfile.TemporaryDirectory()
        os.chmod(self.runtime.name, 0o700)
        self.addCleanup(self.runtime.cleanup)
        self.config_home = Path(self.runtime.name) / "config"
        self.config_home.mkdir(mode=0o700)
        patch = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.config_home)})
        patch.start()
        self.addCleanup(patch.stop)
        self.env = {"XDG_RUNTIME_DIR": self.runtime.name,
                    "DBUS_SESSION_BUS_ADDRESS": "unix:path=test",
                    "XDG_DATA_DIRS": "/usr/share/ubuntu:/usr/local/share:/usr/share"}
        self.tools = {name: f"/usr/bin/{name}" for name in
                      (*session.REQUIRED_TOOLS, "dbus-run-session", "swayidle")}

    def _start(self, **kwargs):
        with mock.patch("ricebowl.de.session._check_runtime_dir"), \
                self.assertRaises(_ExecCalled) as caught:
            session.start(environment=self.env, which=self.tools.get, execute=_record_exec,
                          **kwargs)
        call = caught.exception
        config = Path(call.argv[call.argv.index("--config-dir") + 1])
        self.addCleanup(session._cleanup_labwc_config,
                        {"RICEBOWL_DE_SESSION_CONFIG": str(config),
                         "XDG_RUNTIME_DIR": self.runtime.name})
        return call, config

    def assert_luna_chrome(self, call, config):
        self.assertEqual(call.env["XDG_DATA_DIRS"],
                         f"{config}/share:/usr/share/ubuntu:/usr/local/share:/usr/share")
        self.assertTrue(window_chrome.private_theme_installed(config))
        self.assertEqual((config / "themerc-override").read_text(encoding="utf-8"),
                         luna_themerc())
        rc = ET.parse(config / "rc.xml").getroot()
        self.assertEqual(rc.findtext("theme/name"), "RiceBowl-Luna")
        self.assertIsNotNone(ET.parse(config / "menu.xml").getroot()
                             .find("menu[@id='client-menu']"))

    def test_nested_preview_with_explicit_recipe(self):
        for panel in ("waybar", "native"):
            with self.subTest(panel=panel):
                self.tools["riceplate-native"] = "/usr/bin/riceplate-native"
                call, config = self._start(nested=True, recipe="xp-luna-columns", panel=panel)
                self.assert_luna_chrome(call, config)

    def test_full_login_with_saved_luna_selection(self):
        recipes.change_selection("xp-luna-columns", expected_active="classic",
                                 expected_semantic_sha256=staging._hash("xp-luna-columns"))
        with mock.patch("ricebowl.de.session.os.geteuid", return_value=os.getuid() or 1000), \
                mock.patch.object(live_recovery, "_owner_running", return_value=False):
            call, config = self._start()
        self.assertEqual(call.env["RICEBOWL_DE_RECIPE"], "xp-luna-columns")
        self.assert_luna_chrome(call, config)

    def test_broken_theme_copy_degrades_to_luna_colours_not_a_failed_login(self):
        with mock.patch.object(window_chrome, "install_private_theme",
                               side_effect=OSError("unreadable")), \
                mock.patch("sys.stderr") as stderr:
            call, config = self._start(nested=True, recipe="xp-luna-columns")
        self.assertIn("Luna window buttons unavailable",
                      "".join(str(args) for args in stderr.write.call_args_list))
        self.assertEqual((config / "themerc-override").read_text(encoding="utf-8"),
                         luna_themerc())
        self.assertEqual(call.program, "/usr/bin/labwc")

    def test_classic_start_keeps_upstream_look_but_can_find_luna_later(self):
        call, config = self._start(nested=True, recipe="classic")
        self.assertFalse((config / "themerc-override").exists())
        self.assertFalse(window_chrome.private_theme_installed(config))
        self.assertEqual(call.env["XDG_DATA_DIRS"].split(":")[0], f"{config}/share")
        self.assertIsNone(ET.parse(config / "rc.xml").getroot().find("theme"))


class FakeProcess:
    def __init__(self):
        self.terminated = False

    def poll(self):
        return 0 if self.terminated else None

    def terminate(self):
        self.terminated = True

    def kill(self):
        self.terminated = True

    def wait(self, timeout=None):
        return 0


class LiveSwitchRollbackTests(unittest.TestCase):
    """A live switch to Luna and back restores the other rice's files byte for byte."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.runtime = root / "run"
        self.runtime.mkdir(mode=0o700)
        self.config_home = root / "config"
        self.config_home.mkdir(mode=0o700)
        patch = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.config_home)})
        patch.start()
        self.addCleanup(patch.stop)
        self.sleep = mock.patch("ricebowl.de.session.time.sleep")
        self.sleep.start()
        self.addCleanup(self.sleep.stop)

    def controller(self, active, mode="native"):
        recipe = recipes.load(active)
        config = session._custom_labwc_config(
            recipe if recipe.menu is not None else None, str(self.runtime),
            native_luna_hotkeys=(mode == "native"))
        env = {"XDG_RUNTIME_DIR": str(self.runtime), "RICEBOWL_DE_SESSION_CONFIG": str(config),
               "RICEBOWL_DE_RECIPE": active, "WAYLAND_DISPLAY": "wayland-19"}
        stack = ExitStack()
        self.addCleanup(stack.close)
        tools = {name: f"/usr/bin/{name}" for name in
                 ("labwc", "swaybg", "riceplate-native", "waybar")}
        wallpaper = FakeProcess()
        controller = session._LiveSwitch(
            env=env, mode=mode, which=tools.get,
            spawn=lambda command, **kwargs: FakeProcess(), cleanup=stack,
            initial_panel=FakeProcess(), initial_wallpaper=wallpaper, background=[wallpaper],
            frame_readiness=False)
        reconfigure = mock.patch.object(controller, "_reconfigure")
        reconfigure.start()
        self.addCleanup(reconfigure.stop)
        return controller, config

    @staticmethod
    def snapshot(config):
        return {name: (config / name).read_bytes() if (config / name).exists() else None
                for name in ("rc.xml", "menu.xml", "themerc-override")}

    def change(self, controller, action, token=None, expected=None):
        return controller.handle({"action": action, "recipe": token,
                                  "sha256": staging._hash(token) if token else None,
                                  "expected": expected})

    def test_classic_to_luna_and_restore_is_byte_identical(self):
        for mode in ("native", "waybar"):
            with self.subTest(mode=mode):
                controller, config = self.controller("classic", mode)
                before = self.snapshot(config)
                self.change(controller, "apply", "xp-luna-columns", "classic")
                during = self.snapshot(config)
                self.assertEqual(during["themerc-override"].decode(), luna_themerc())
                self.assertEqual(ET.fromstring(during["rc.xml"]).findtext("theme/name"),
                                 "RiceBowl-Luna")
                self.assertTrue(window_chrome.private_theme_installed(config))
                self.change(controller, "restore", expected="xp-luna-columns")
                self.assertEqual(self.snapshot(config), before)
                recipes.change_selection("classic", expected_active="classic",
                                         expected_semantic_sha256=staging._hash("classic"))

    def test_luna_session_to_chrome_and_back(self):
        controller, config = self.controller("xp-luna-columns")
        luna_files = self.snapshot(config)
        chrome = recipes.load("chrome")
        # Same rule as session.start(): a menu-less recipe uses the default menu.
        fresh_chrome = session._custom_labwc_config(
            chrome if chrome.menu is not None else None, str(self.runtime),
            native_luna_hotkeys=True)
        self.change(controller, "apply", "chrome", "xp-luna-columns")
        switched = self.snapshot(config)
        self.assertIsNone(ET.fromstring(switched["rc.xml"]).find("theme"))
        # Leaving Luna gives exactly the files a fresh Chrome session has.
        self.assertEqual(switched, self.snapshot(fresh_chrome))
        self.change(controller, "restore", expected="chrome")
        self.assertEqual(self.snapshot(config), luna_files)

    def test_waybar_rescue_keeps_luna_chrome_but_drops_native_hotkeys(self):
        controller, config = self.controller("xp-luna-columns")
        from ricebowl.de import luna_hotkeys
        self.assertIn("W-d", luna_hotkeys.commands((config / "rc.xml").read_text()))
        controller.rescue_panel()
        rc = (config / "rc.xml").read_text()
        self.assertNotIn("W-d", luna_hotkeys.commands(rc))
        self.assertEqual(ET.fromstring(rc).findtext("theme/name"), "RiceBowl-Luna")


if __name__ == "__main__":
    unittest.main()
