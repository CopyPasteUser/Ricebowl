"""LX2: session-only XP Luna app appearance; nothing global is ever written."""

import dataclasses
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest import mock

from ricebowl.de import diagnostics, luna_appearance, recipes, session, staging, window_chrome
from ricebowl.de.luna_appearance import BASE_KEY, MANAGED, Host

ROOT = Path(__file__).resolve().parents[1]
FULL = Host(gtk_theme=True, icon_theme=True, tahoma=True, liberation=True,
            cursor="DMZ-White", qt=("qt5", "qt6"), dconf="/usr/bin/dconf")
NOTHING = Host(gtk_theme=False, icon_theme=False, tahoma=False, liberation=False,
               cursor=None, qt=(), dconf=None)
# FULL models the free fallback theme; OWN adds the original RiceBowl cursors.
OWN = dataclasses.replace(FULL, own_cursor=True)
FALLBACK_MANAGED = set(MANAGED) - {"XCURSOR_PATH"}
REAL_DCONF = shutil.which("dconf")
REAL_GSETTINGS = shutil.which("gsettings")


def luna():
    return recipes.parse((ROOT / "examples/wayland/xp-luna-columns.json").read_bytes())


def fake_compile(argv, **kwargs):
    """Stand-in for `dconf compile OUT DIR`: record the keyfile, write OUT."""
    assert argv[1] == "compile", argv
    source = Path(argv[3])
    Path(argv[2]).write_text((source / "00-ricebowl-luna").read_text()
                             + "#locks\n" + (source / "locks/00-ricebowl-luna").read_text())
    return subprocess.CompletedProcess(argv, 0)


def tree_digest(root: Path) -> dict[str, str]:
    """Every regular file and symlink under ``root`` with its content hash."""
    result = {}
    for path in sorted(root.rglob("*")):
        relative = str(path.relative_to(root))
        if path.is_symlink():
            result[relative] = "link:" + os.readlink(path)
        elif path.is_file():
            result[relative] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def user_home(root: Path) -> Path:
    """A throw-away HOME with the files a real user may already have."""
    home = root / "home"
    for relative, content in (
            (".config/dconf/user", b"GVariant\x00not-really-but-opaque"),
            (".config/gtk-3.0/settings.ini", b"[Settings]\ngtk-icon-theme-name=Humanity\n"),
            (".config/gtk-4.0/settings.ini", b"[Settings]\ngtk-font-name=Inter 11\n"),
            (".config/fontconfig/fonts.conf", b"<fontconfig/>\n"),
            (".icons/default/index.theme", b"[Icon Theme]\nInherits=Adwaita\n"),
            (".cache/fontconfig/keep", b"x")):
        path = home / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    return home


class EnvironmentTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.config = self.root / "ricebowl-labwc-test"
        self.config.mkdir(mode=0o700)
        window_chrome.private_data_dir(self.config).mkdir(mode=0o700)

    def prepare(self, recipe, env=None, host=FULL, run=fake_compile):
        env = {"XDG_DATA_DIRS": f"{self.config / 'share'}:/usr/share"} if env is None else env
        return luna_appearance.prepare(self.config, recipe, env, host=host, run=run)

    def test_only_luna_gets_variables_or_files(self):
        before = tree_digest(self.config)
        for name in ("classic", "chrome", "windows-11"):
            with self.subTest(recipe=name):
                try:
                    recipe = recipes.load(name)
                except recipes.RecipeError:
                    continue
                self.assertEqual(self.prepare(recipe), {})
                self.assertEqual(tree_digest(self.config), before)
        self.assertEqual(self.prepare(None), {})
        self.assertEqual(tree_digest(self.config), before)

    def test_luna_sets_every_variable_from_private_files(self):
        values = self.prepare(luna())
        self.assertEqual(set(values), FALLBACK_MANAGED)
        self.assertEqual(values["GTK_THEME"], "RiceBowl-Luna")
        self.assertEqual(values["XCURSOR_THEME"], "DMZ-White")
        self.assertEqual(values["XCURSOR_SIZE"], "24")
        self.assertEqual(values["QT_QPA_PLATFORMTHEME"], "gtk3")
        fonts = Path(values["FONTCONFIG_FILE"])
        profile = Path(values["DCONF_PROFILE"])
        for path in (fonts, profile):
            self.assertTrue(path.is_relative_to(self.config), path)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        text = fonts.read_text()
        self.assertIn("<include ignore_missing=\"no\">/etc/fonts/fonts.conf</include>", text)
        self.assertIn("<dir>/usr/share/wine/fonts</dir>", text)
        self.assertIn(f"<cachedir>{self.config / 'fontconfig/cache'}</cachedir>", text)
        self.assertLess(text.index("<cachedir>"), text.index("<include"))
        self.assertIn("<glob>/usr/share/wine/fonts/tahoma.ttf</glob>", text)
        self.assertIn("<family>Liberation Sans</family>", text)
        database = self.config / "dconf/ricebowl-luna"
        self.assertEqual(profile.read_text(), f"user-db:user\nfile-db:{database}\n")
        compiled = database.read_text()
        for line in ("gtk-theme='RiceBowl-Luna'", "icon-theme='RiceHub-Luna-Icons'",
                     "cursor-theme='DMZ-White'", "cursor-size=24", "font-name='Tahoma 9'",
                     "/org/gnome/desktop/interface/icon-theme"):
            self.assertIn(line, compiled)
        share = self.config / "share"
        self.assertTrue((share / "themes/RiceBowl-Luna").is_dir())
        self.assertFalse((share / "themes/RiceBowl-Luna").is_symlink())
        for version in ("gtk-3.0", "gtk-4.0"):
            self.assertEqual(Path(os.readlink(share / "themes/RiceBowl-Luna" / version)),
                             (luna_appearance.GTK_THEME_SOURCE / version).resolve())
        self.assertEqual(Path(os.readlink(share / "icons/RiceHub-Luna-Icons")),
                         luna_appearance.ICON_THEME_SOURCE.resolve())
        # Idempotent: a second prepare (live switch back) changes nothing.
        before = tree_digest(self.config)
        self.assertEqual(self.prepare(luna()), values)
        self.assertEqual(tree_digest(self.config), before)

    def test_own_luna_cursors_win_over_the_fallback_theme(self):
        values = self.prepare(luna(), host=OWN)
        self.assertEqual(set(values), set(MANAGED))
        self.assertEqual(values["XCURSOR_THEME"], "RiceBowl-Luna-Cursors")
        icons = self.config / "share/icons"
        self.assertTrue(values["XCURSOR_PATH"].startswith(f"{icons}:"))
        self.assertTrue((icons / "RiceBowl-Luna-Cursors/cursors/left_ptr").is_file())
        self.assertTrue((icons / "RiceBowl-Luna-Cursors").is_symlink())
        self.assertIn("cursor-theme='RiceBowl-Luna-Cursors'",
                      (self.config / "dconf/ricebowl-luna").read_text())
        rows = {key: detail for key, _status, _label, detail in luna_appearance.checks({}, OWN)}
        self.assertIn("RiceBowl-Luna-Cursors", rows["luna-cursor"])

    def test_absent_tools_set_no_variable_and_report_unstyled(self):
        self.assertEqual(self.prepare(luna(), host=NOTHING), {})
        self.assertFalse((self.config / "fontconfig").exists())
        self.assertFalse((self.config / "dconf").exists())
        rows = {key: (status, detail) for key, status, _label, detail
                in luna_appearance.checks({}, NOTHING)}
        for key in ("luna-gtk-theme", "luna-gsettings", "luna-font", "luna-cursor", "luna-qt"):
            self.assertEqual(rows[key][0], "unstyled", key)
        self.assertIn("fonts-wine is not installed", rows["luna-font"][1])
        self.assertIn("dconf-cli is not installed", rows["luna-gsettings"][1])
        self.assertIn("qt5-gtk-platformtheme and qt6-gtk-platformtheme", rows["luna-qt"][1])
        self.assertIn("stay unstyled", rows["luna-qt"][1])
        self.assertIn("dmz-cursor-theme", rows["luna-cursor"][1])
        self.assertEqual(rows["luna-toolkit-limits"][0], "limit")

    def test_each_missing_piece_drops_only_its_own_variable(self):
        cases = {
            # P2-1: without fonts-wine a private fontconfig still maps Tahoma
            # to Liberation Sans, so no variable is dropped.
            "tahoma": (set(), "font-name='Liberation Sans 9'"),
            "cursor": ({"XCURSOR_THEME", "XCURSOR_SIZE"}, None),
            "qt": ({"QT_QPA_PLATFORMTHEME"}, None),
            "dconf": ({"DCONF_PROFILE"}, None),
            "gtk_theme": ({"GTK_THEME"}, None),
        }
        for field, (dropped, dconf_line) in cases.items():
            with self.subTest(missing=field):
                shutil.rmtree(self.config / "dconf", ignore_errors=True)
                missing = {"tahoma": False, "cursor": None, "qt": (), "dconf": None,
                           "gtk_theme": False}[field]
                host = dataclasses.replace(FULL, **{field: missing})
                values = self.prepare(luna(), host=host)
                self.assertEqual(FALLBACK_MANAGED - set(values), dropped)
                if dconf_line:
                    self.assertIn(dconf_line, (self.config / "dconf/ricebowl-luna").read_text())
                rows = {key: status for key, status, *_ in luna_appearance.checks({}, host)}
                self.assertIn("unstyled", rows.values())

    def test_missing_tahoma_maps_every_luna_font_request_to_liberation(self):
        values = self.prepare(luna(), host=dataclasses.replace(FULL, tahoma=False))
        conf = Path(values["FONTCONFIG_FILE"]).read_text()
        self.assertNotIn("/usr/share/wine/fonts", conf)
        for family in ("Tahoma", "sans-serif"):
            self.assertIn(f'<alias binding="strong"><family>{family}</family>'
                          "<prefer><family>Liberation Sans</family></prefer></alias>", conf)
        self.assertNotIn("FONTCONFIG_FILE", self.prepare(
            luna(), host=dataclasses.replace(FULL, tahoma=False, liberation=False)))

    def test_failed_dconf_compile_keeps_session_without_profile(self):
        def broken(argv, **kwargs):
            raise subprocess.CalledProcessError(1, argv)
        values = self.prepare(luna(), run=broken)
        self.assertNotIn("DCONF_PROFILE", values)
        self.assertIn("GTK_THEME", values)

    def test_round_trip_restores_original_variables_exactly(self):
        original = {"HOME": "/home/u", "GTK_THEME": "Adwaita:dark", "XCURSOR_SIZE": "32",
                    "QT_QPA_PLATFORMTHEME": "qt5ct"}
        values = self.prepare(luna(), env=original)
        self.assertEqual(values["XCURSOR_SIZE"], "32")  # explicit size is kept
        inside = luna_appearance.environment(original, values)
        self.assertEqual(inside["GTK_THEME"], "RiceBowl-Luna")
        self.assertIn(BASE_KEY, inside)
        # Switching away from Luna removes everything, restoring user values.
        self.assertEqual(luna_appearance.environment(inside, {}), original)
        # A second Luna start inside Luna still records the true originals.
        again = luna_appearance.environment(inside, values)
        self.assertEqual(luna_appearance.environment(again, {}), original)
        self.assertEqual(luna_appearance.environment(original, {}), original)
        with self.assertRaises(ValueError):
            luna_appearance.environment(original, {"LD_PRELOAD": "x"})

    def test_malformed_marker_is_dropped_without_guessing(self):
        for marker in ("{", "[]", json.dumps({"GTK_THEME": None}),
                       json.dumps({key: 1 for key in MANAGED})):
            with self.subTest(marker=marker):
                env = {"GTK_THEME": "Foo", BASE_KEY: marker}
                self.assertEqual(luna_appearance.environment(env, {}), {"GTK_THEME": "Foo"})

    def test_high_contrast_accessibility_wins_over_luna_theme(self):
        env = {"GTK_THEME": "HighContrast", "XCURSOR_SIZE": "48"}
        values = self.prepare(luna(), env=env)
        self.assertNotIn("GTK_THEME", values)
        self.assertEqual(values["XCURSOR_SIZE"], "48")
        compiled = (self.config / "dconf/ricebowl-luna").read_text()
        self.assertNotIn("gtk-theme", compiled)
        self.assertNotIn("icon-theme", compiled)
        self.assertIn("cursor-size=48", compiled)
        self.assertEqual(luna_appearance.environment(env, values)["GTK_THEME"], "HighContrast")

    def test_custom_dconf_profile_is_never_replaced(self):
        env = {"DCONF_PROFILE": "/etc/dconf/profile/kiosk"}
        values = self.prepare(luna(), env=env)
        self.assertNotIn("DCONF_PROFILE", values)
        self.assertEqual(luna_appearance.environment(env, values)["DCONF_PROFILE"],
                         env["DCONF_PROFILE"])
        rows = {key: detail for key, _s, _l, detail in luna_appearance.checks(env, FULL)}
        self.assertIn("custom DCONF_PROFILE", rows["luna-gsettings"])

    def test_system_profile_layers_keep_admin_databases_below(self):
        etc = self.root / "etc"
        (etc / "dconf/profile").mkdir(parents=True)
        private = self.config / "share"
        (etc / "dconf/profile/user").write_text("# admin\nuser-db:user\nsystem-db:local\n")
        self.assertEqual(luna_appearance.base_profile({}, private, sysconfdir=str(etc)),
                         ["user-db:user", "system-db:local"])
        (etc / "dconf/profile/user").write_text("user-db:user\nsystem-db:local; rm -rf /\n")
        self.assertIsNone(luna_appearance.base_profile({}, private, sysconfdir=str(etc)))
        # The private share dir prepended to XDG_DATA_DIRS is never a source.
        (private / "dconf/profile").mkdir(parents=True)
        (private / "dconf/profile/user").write_text("file-db:/tmp/evil\n")
        self.assertEqual(luna_appearance.base_profile(
            {"XDG_DATA_DIRS": f"{private}:/nonexistent"}, private,
            sysconfdir=str(self.root / "none")), ["user-db:user"])

    def test_diagnostics_rows_are_part_of_de_check(self):
        report = diagnostics.inspect(environment={"XDG_SESSION_TYPE": "wayland"},
                                     which=lambda _: None, appearance=NOTHING)
        keys = [check.key for check in report.checks]
        self.assertEqual(keys[-1], "integration")
        for key in ("luna-gtk-theme", "luna-gsettings", "luna-font", "luna-cursor",
                    "luna-qt", "luna-toolkit-limits"):
            self.assertIn(key, keys)
        full = diagnostics.inspect(environment={}, which=lambda _: None, appearance=FULL)
        statuses = {check.key: check.status for check in full.checks}
        self.assertEqual(statuses["luna-font"], "ok")
        self.assertEqual(statuses["luna-gsettings"], "ok")


@unittest.skipUnless(REAL_DCONF and REAL_GSETTINGS, "dconf-cli and gsettings are required")
class RealDconfProfileTests(unittest.TestCase):
    """The private profile really shadows the user's db and never writes HOME."""

    def test_locked_luna_values_shadow_user_db_without_writing_it(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            home = root / "home"
            keyfile = root / "user.d"
            keyfile.mkdir()
            (keyfile / "00").write_text("[org/gnome/desktop/interface]\n"
                                        "icon-theme='Humanity'\nclock-format='12h'\n")
            (home / ".config/dconf").mkdir(parents=True)
            subprocess.run([REAL_DCONF, "compile", str(home / ".config/dconf/user"),
                            str(keyfile)], check=True)
            runtime = root / "run"
            runtime.mkdir(mode=0o700)
            config = runtime / "ricebowl-labwc-x"
            config.mkdir(mode=0o700)
            window_chrome.private_data_dir(config).mkdir(mode=0o700)
            host = dataclasses.replace(FULL, dconf=REAL_DCONF)
            values = luna_appearance.prepare(config, luna(), {}, host=host)
            before = tree_digest(home)
            base = {"HOME": str(home), "XDG_RUNTIME_DIR": str(runtime),
                    "PATH": os.environ.get("PATH", "/usr/bin"), "GSETTINGS_BACKEND": "dconf"}

            def get(key, env):
                return subprocess.run([REAL_GSETTINGS, "get", "org.gnome.desktop.interface",
                                       key], env=env, capture_output=True, text=True,
                                      check=True, timeout=10).stdout.strip()

            inside = {**base, "DCONF_PROFILE": values["DCONF_PROFILE"]}
            self.assertEqual(get("icon-theme", base), "'Humanity'")
            self.assertEqual(get("icon-theme", inside), "'RiceHub-Luna-Icons'")
            self.assertEqual(get("font-name", inside), "'Tahoma 9'")
            self.assertEqual(get("clock-format", inside), "'12h'")  # user db still read
            refused = subprocess.run([REAL_GSETTINGS, "set", "org.gnome.desktop.interface",
                                      "icon-theme", "Adwaita"], env=inside,
                                     capture_output=True, text=True, timeout=10)
            self.assertNotEqual(refused.returncode, 0)
            self.assertEqual(tree_digest(home), before)


class SessionGlueTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.runtime = self.root / "run"
        self.runtime.mkdir(mode=0o700)
        self.home = user_home(self.root)
        # RiceBowl's own recipe state lives apart from the hashed HOME.
        self.config_home = self.root / "state"
        patch = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.config_home),
                                             "HOME": str(self.home)})
        patch.start()
        self.addCleanup(patch.stop)
        self.tools = {name: f"/usr/bin/{name}" for name in
                      (*session.REQUIRED_TOOLS, "dbus-run-session", "swayidle",
                       "riceplate-native")}
        if REAL_DCONF:
            self.tools["dconf"] = REAL_DCONF
        detect = mock.patch("ricebowl.de.luna_appearance.detect",
                            side_effect=lambda which: dataclasses.replace(
                                FULL, dconf=which("dconf")))
        detect.start()
        self.addCleanup(detect.stop)

    def start(self, recipe):
        env = {"XDG_RUNTIME_DIR": str(self.runtime), "DBUS_SESSION_BUS_ADDRESS": "unix:path=x",
               "DISPLAY": ":0", "HOME": str(self.home), "XDG_CONFIG_HOME": str(self.config_home),
               "XCURSOR_SIZE": "24"}
        calls = []

        def record(program, argv, environment):
            calls.append((argv, environment))
            raise SystemExit(0)
        with mock.patch("ricebowl.de.session.os.geteuid", return_value=os.getuid()), \
                mock.patch("ricebowl.de.session._check_runtime_dir"), \
                self.assertRaises(SystemExit):
            session.start(nested=True, panel="native", recipe=recipe, environment=env,
                          which=self.tools.get, execute=record)
        argv, launched = calls[0]
        config = Path(argv[argv.index("--config-dir") + 1])
        return env, launched, config

    def test_start_sets_luna_only_and_home_is_untouched_through_cleanup(self):
        before = tree_digest(self.home)
        env, launched, config = self.start("xp-luna-columns")
        for key in ("GTK_THEME", "XCURSOR_THEME", "FONTCONFIG_FILE", "QT_QPA_PLATFORMTHEME"):
            self.assertIn(key, launched)
        if REAL_DCONF:
            self.assertTrue(Path(launched["DCONF_PROFILE"]).is_relative_to(config))
        self.assertTrue(Path(launched["FONTCONFIG_FILE"]).is_relative_to(config))
        self.assertEqual(launched["XDG_DATA_DIRS"].split(":")[0], str(config / "share"))
        self.assertTrue((config / "share/themes/RiceBowl-Luna/gtk-3.0/gtk.css").is_file())
        self.assertTrue((config / "share/themes/RiceBowl-Luna/openbox-3/themerc").is_file())
        self.assertEqual(tree_digest(self.home), before)
        # The supervisor's cleanup (logout) removes every private file.
        session._cleanup_labwc_config(launched)
        self.assertFalse(config.exists())
        self.assertEqual(tree_digest(self.home), before)
        # A non-Luna nested session started from inside the Luna session
        # inherits none of it.
        inherited = {**launched, "DISPLAY": ":0"}
        inherited.pop("WAYLAND_DISPLAY", None)
        calls = []

        def record(program, argv, environment):
            calls.append(environment)
            raise SystemExit(0)
        with mock.patch("ricebowl.de.session.os.geteuid", return_value=os.getuid()), \
                mock.patch("ricebowl.de.session._check_runtime_dir"), \
                self.assertRaises(SystemExit):
            session.start(nested=True, recipe="classic", environment=inherited,
                          which=self.tools.get, execute=record)
        classic = calls[0]
        self.addCleanup(session._cleanup_labwc_config, classic)
        for key in (*MANAGED, BASE_KEY):
            self.assertEqual(classic.get(key), env.get(key), key)
        self.assertEqual(tree_digest(self.home), before)

    def test_classic_start_has_no_appearance_variables(self):
        env, launched, config = self.start("classic")
        self.addCleanup(session._cleanup_labwc_config, launched)
        for key in (*MANAGED, BASE_KEY):
            self.assertEqual(launched.get(key), env.get(key), key)
        self.assertFalse((config / "fontconfig").exists())
        self.assertFalse((config / "dconf").exists())
        self.assertFalse((config / "share/themes/RiceBowl-Luna").exists())


class LiveSwitchPanelEnvironmentTests(unittest.TestCase):
    """Live switches give the panel (and apps it launches) the rice's look."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.runtime = root / "run"
        self.runtime.mkdir(mode=0o700)
        self.home = user_home(root)
        patch = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(root / "state")})
        patch.start()
        self.addCleanup(patch.stop)
        for target in ("ricebowl.de.session.time.sleep",):
            sleeper = mock.patch(target)
            sleeper.start()
            self.addCleanup(sleeper.stop)
        detect = mock.patch("ricebowl.de.luna_appearance.detect",
                            side_effect=lambda which: dataclasses.replace(FULL, dconf=None))
        detect.start()
        self.addCleanup(detect.stop)

    def test_classic_to_luna_and_restore_panel_environment(self):
        from tests.test_luna_labwc_theme import FakeProcess
        config = session._custom_labwc_config(None, str(self.runtime), native_luna_hotkeys=True)
        self.addCleanup(shutil.rmtree, config, True)
        original = {"XDG_RUNTIME_DIR": str(self.runtime), "RICEBOWL_DE_SESSION_CONFIG": str(config),
                    "RICEBOWL_DE_RECIPE": "classic", "WAYLAND_DISPLAY": "wayland-19",
                    "GTK_THEME": "Adwaita:dark"}
        spawned = []

        def spawn(command, **kwargs):
            spawned.append((command, kwargs["env"]))
            return FakeProcess()
        tools = {name: f"/usr/bin/{name}" for name in ("labwc", "swaybg", "riceplate-native")}
        stack = ExitStack()
        self.addCleanup(stack.close)
        wallpaper = FakeProcess()
        controller = session._LiveSwitch(
            env=original, mode="native", which=tools.get, spawn=spawn, cleanup=stack,
            initial_panel=FakeProcess(), initial_wallpaper=wallpaper, background=[wallpaper],
            frame_readiness=False)
        reconfigure = mock.patch.object(controller, "_reconfigure")
        reconfigure.start()
        self.addCleanup(reconfigure.stop)
        before = tree_digest(self.home)

        def change(action, token=None, expected=None):
            controller.handle({"action": action, "recipe": token,
                               "sha256": staging._hash(token) if token else None,
                               "expected": expected})
            return next(env for command, env in reversed(spawned)
                        if command[0].endswith("riceplate-native"))

        luna_env = change("apply", "xp-luna-columns", "classic")
        self.assertEqual(luna_env["GTK_THEME"], "RiceBowl-Luna")
        self.assertEqual(luna_env["XCURSOR_THEME"], "DMZ-White")
        self.assertTrue(Path(luna_env["FONTCONFIG_FILE"]).is_relative_to(config))
        restored = change("restore", expected="xp-luna-columns")
        for key in (*MANAGED, BASE_KEY):
            self.assertEqual(restored.get(key), original.get(key), key)
        self.assertEqual(tree_digest(self.home), before)
        recipes.change_selection("classic", expected_active="classic",
                                 expected_semantic_sha256=staging._hash("classic"))


if __name__ == "__main__":
    unittest.main()
