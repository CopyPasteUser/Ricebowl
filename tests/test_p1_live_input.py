"""P1-4 Live settings, lane C: preferences schema, rc.xml rendering, live apply,
and the Control Panel Mouse and Keyboard / Taskbar pages.

Everything runs in temporary directories with a fake ``labwc --reconfigure``;
the real compositor is exercised by tests/test_p1_live_input_labwc.py.
"""
import json
import os
import stat
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

from macrice.de import luna_hotkeys, preferences, settings

RC = """<?xml version="1.0"?>
<labwc_config>
  <keyboard>
    <default />
    <keybind key="W-Return"><action name="Execute" command="foot" /></keybind>
  </keyboard>
</labwc_config>
"""
ON = {**preferences.DEFAULTS, "input_enabled": True}


def session_dir(parent: str, *, rc: str = RC, base: bool = True) -> Path:
    directory = Path(parent) / "ricebowl-labwc-test"
    directory.mkdir(mode=0o700)
    (directory / "rc.xml").write_text(rc)
    if base:
        (directory / ".ricebowl-base-rc.xml").write_text(rc)
    (directory / ".ricebowl-managed").touch(mode=0o600)
    return directory


class SchemaTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patch = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": self.tmp.name})
        patch.start()
        self.addCleanup(patch.stop)
        self.path = Path(self.tmp.name) / "ricebowl/ricespice.json"

    def write(self, payload: dict) -> None:
        self.path.parent.mkdir(mode=0o700, exist_ok=True)
        self.path.write_text(json.dumps(payload))
        self.path.chmod(0o600)

    def test_version_2_migrates_one_speed_to_every_device(self):
        legacy = {k: v for k, v in preferences.DEFAULTS.items()
                  if k not in ("touchpad_speed", "trackpoint_speed", "disable_while_typing")}
        legacy["pointer_speed"] = 0.5
        self.write({"version": 2, **legacy})
        loaded = preferences.load()
        self.assertEqual((loaded["touchpad_speed"], loaded["trackpoint_speed"]), (0.5, 0.5))
        self.assertTrue(loaded["disable_while_typing"])
        preferences.save(loaded, expected=loaded)
        self.assertEqual(json.loads(self.path.read_text())["version"], 3)

    def test_version_2_with_new_fields_or_version_3_missing_fields_is_rejected(self):
        everything = {k: v for k, v in preferences.DEFAULTS.items()}
        self.write({"version": 2, **everything})
        with self.assertRaises(preferences.PreferenceError):
            preferences.load()
        self.write({"version": 3, **{k: v for k, v in everything.items()
                                      if k != "trackpoint_speed"}})
        with self.assertRaises(preferences.PreferenceError):
            preferences.load()

    def test_new_fields_are_validated(self):
        original = preferences.load()
        for change in ({"trackpoint_speed": 0.3}, {"touchpad_speed": True},
                       {"disable_while_typing": "yes"}, {"touchpad_speed": 9}):
            with self.subTest(change=change), self.assertRaises(preferences.PreferenceError):
                preferences.save({**original, **change}, expected=original)
        self.assertFalse(self.path.exists())


class RenderTests(unittest.TestCase):
    def test_all_device_settings_are_written_and_trackpoint_is_addressed_by_name(self):
        values = {**ON, "pointer_speed": -0.5, "touchpad_speed": 0.5, "trackpoint_speed": 1.0,
                  "disable_while_typing": False, "natural_scroll": True, "repeat_rate": 50,
                  "repeat_delay": 300}
        text = preferences.render_input(RC, values, {"trackpoints": ["TPPS/2 IBM TrackPoint"]})
        root = ET.fromstring(text)
        self.assertEqual(root.findtext("keyboard/repeatRate"), "50")
        self.assertEqual(root.findtext("keyboard/repeatDelay"), "300")
        by = {d.get("category"): d for d in root.findall("libinput/device")}
        self.assertEqual(by["default"].findtext("pointerSpeed"), "-0.5")
        self.assertEqual(by["touchpad"].findtext("pointerSpeed"), "0.5")
        self.assertEqual(by["touchpad"].findtext("disableWhileTyping"), "no")
        self.assertEqual(by["TPPS/2 IBM TrackPoint"].findtext("pointerSpeed"), "1.0")
        self.assertIsNone(by["TPPS/2 IBM TrackPoint"].find("tap"))

    def test_no_trackpoint_means_no_invented_device_rule(self):
        root = ET.fromstring(preferences.render_input(RC, ON, {"trackpoints": []}))
        self.assertEqual([d.get("category") for d in root.findall("libinput/device")],
                         ["default", "touchpad"])

    def test_device_name_with_xml_metacharacters_is_escaped(self):
        name = 'Odd "<TrackPoint>" & co'
        root = ET.fromstring(preferences.render_input(RC, ON, {"trackpoints": [name]}))
        self.assertIn(name, [d.get("category") for d in root.findall("libinput/device")])

    def test_idempotent_and_reversible_and_keeps_unrelated_sections(self):
        devices = {"trackpoints": ["T"]}
        once = preferences.render_input(RC, ON, devices)
        self.assertEqual(preferences.render_input(once, ON, devices), once)
        changed = preferences.render_input(once, {**ON, "repeat_rate": 15}, devices)
        root = ET.fromstring(changed)
        self.assertEqual(len(root.findall("libinput")), 1)
        self.assertEqual(len(root.findall("keyboard/repeatRate")), 1)
        self.assertEqual(root.findtext("keyboard/repeatRate"), "15")
        restored = ET.fromstring(preferences.render_input(changed, preferences.DEFAULTS, devices))
        self.assertIsNone(restored.find("libinput"))
        self.assertIsNone(restored.find("keyboard/repeatRate"))
        self.assertEqual(restored.find("keyboard/keybind").get("key"), "W-Return")

    def test_luna_hotkeys_still_compile_from_a_live_rewritten_rc(self):
        text = preferences.render_input(RC, ON, {"trackpoints": []})
        compiled = luna_hotkeys.render(text, True, which=lambda _name: None)
        self.assertIn("repeatRate", compiled)
        self.assertIn("C-A-Return", compiled)  # the moved base bind, re-keyed

    def test_malformed_or_foreign_rc_is_refused(self):
        for bad in ("<nope", "<other/>", "x" * 70_000):
            with self.subTest(bad=bad[:12]), self.assertRaises(preferences.PreferenceError):
                preferences.render_input(bad, ON, {})


class DeviceDiscoveryTests(unittest.TestCase):
    SAMPLE = '''I: Bus=0011 Vendor=0002 Product=000a Version=0000
N: Name="TPPS/2 IBM TrackPoint"
H: Handlers=mouse1 event6

I: Bus=0011 Vendor=0002 Product=0007 Version=01b1
N: Name="SynPS/2 Synaptics TouchPad"
H: Handlers=mouse0 event5

I: Bus=0003 Vendor=046d Product=c52b Version=0111
N: Name="Logitech USB Receiver Mouse"
H: Handlers=mouse2 event7
'''

    def test_finds_real_names_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "devices"
            source.write_text(self.SAMPLE)
            found = preferences.input_devices(source)
        self.assertEqual(found, {"touchpads": ["SynPS/2 Synaptics TouchPad"],
                                 "trackpoints": ["TPPS/2 IBM TrackPoint"]})

    def test_unreadable_source_is_empty_not_an_error(self):
        self.assertEqual(preferences.input_devices(Path("/nonexistent/devices")),
                         {"touchpads": [], "trackpoints": []})


class ApplyLiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.chmod(self.tmp.name, 0o700)
        self.addCleanup(self.tmp.cleanup)
        self.dir = session_dir(self.tmp.name)
        self.env = {"RICEBOWL_DE_SESSION_CONFIG": str(self.dir), "LABWC_PID": "1234"}
        self.calls = []

    def reconfigure(self, env):
        self.calls.append((self.dir / "rc.xml").read_text())

    def test_rewrites_rc_and_baseline_then_reloads(self):
        values = {**ON, "repeat_rate": 35, "touchpad_speed": 0.5}
        self.assertTrue(preferences.apply_live(values, devices={"trackpoints": []},
                                               env=self.env, reconfigure=self.reconfigure))
        for name in ("rc.xml", ".ricebowl-base-rc.xml"):
            root = ET.fromstring((self.dir / name).read_text())
            self.assertEqual(root.findtext("keyboard/repeatRate"), "35", name)
            self.assertEqual(stat.S_IMODE((self.dir / name).stat().st_mode), 0o600)
        self.assertIn("<repeatRate>35</repeatRate>", self.calls[0],
                      "labwc is reloaded only after the file is in place")

    def test_outside_a_session_nothing_is_touched(self):
        for env in ({}, {"RICEBOWL_DE_SESSION_CONFIG": str(self.dir)},
                    {"RICEBOWL_DE_SESSION_CONFIG": "relative", "LABWC_PID": "1"}):
            with self.subTest(env=env):
                self.assertFalse(preferences.apply_live(ON, env=env, reconfigure=self.fail))
        self.assertEqual((self.dir / "rc.xml").read_text(), RC)

    def test_unmarked_or_open_directory_is_not_a_session(self):
        (self.dir / ".ricebowl-managed").unlink()
        self.assertFalse(preferences.apply_live(ON, env=self.env, reconfigure=self.fail))
        (self.dir / ".ricebowl-managed").touch(mode=0o600)
        os.chmod(self.dir, 0o755)
        self.assertFalse(preferences.apply_live(ON, env=self.env, reconfigure=self.fail))

    def test_failed_reload_restores_both_files_and_reports(self):
        def refuse(_env):
            raise preferences.PreferenceError("labwc did not accept the reload")
        with self.assertRaisesRegex(preferences.PreferenceError, "did not accept"):
            preferences.apply_live({**ON, "repeat_rate": 50}, devices={}, env=self.env,
                                   reconfigure=refuse)
        self.assertEqual((self.dir / "rc.xml").read_text(), RC)
        self.assertEqual((self.dir / ".ricebowl-base-rc.xml").read_text(), RC)

    def test_baseline_symlink_is_never_followed(self):
        (self.dir / ".ricebowl-base-rc.xml").unlink()
        victim = Path(self.tmp.name) / "victim.xml"
        victim.write_text(RC)
        (self.dir / ".ricebowl-base-rc.xml").symlink_to(victim)
        preferences.apply_live(ON, devices={}, env=self.env, reconfigure=lambda _e: None)
        self.assertEqual(victim.read_text(), RC)

    def fail(self, _env):
        raise AssertionError("labwc must not be reloaded outside a session")


class SessionBaselineHandoffTests(unittest.TestCase):
    def test_live_switch_recompiles_from_the_rewritten_baseline(self):
        from macrice.de import session
        with tempfile.TemporaryDirectory() as tmp:
            os.chmod(tmp, 0o700)
            directory = session_dir(tmp)
            switch = session._LiveSwitch.__new__(session._LiveSwitch)
            switch.menu = directory / "menu.xml"
            switch._base_rc = RC
            preferences.apply_live({**ON, "repeat_rate": 50}, devices={},
                                   env={"RICEBOWL_DE_SESSION_CONFIG": str(directory),
                                        "LABWC_PID": "1"}, reconfigure=lambda _e: None)
            switch._refresh_base_rc()
            self.assertIn("<repeatRate>50</repeatRate>", switch._base_rc)
            switch._base_rc = None
            switch._refresh_base_rc()
            self.assertIsNone(switch._base_rc, "no baseline means no rc management")


class PagesTests(unittest.TestCase):
    """The real GTK pages in a fake live session (skipped without GTK/display)."""

    def setUp(self):
        try:
            self.Gtk, Gdk, self.GLib = settings._gtk_modules()
        except (ImportError, ValueError):
            self.skipTest("GTK introspection typelib is not installed")
        if not self.Gtk.init_check([])[0]:
            self.skipTest("GTK display is unavailable")
        self.tmp = tempfile.TemporaryDirectory()
        os.chmod(self.tmp.name, 0o700)
        self.addCleanup(self.tmp.cleanup)
        self.dir = session_dir(self.tmp.name)
        patch = mock.patch.dict(os.environ, {
            "XDG_CONFIG_HOME": self.tmp.name + "/cfg",
            "RICEBOWL_DE_SESSION_CONFIG": str(self.dir), "LABWC_PID": "4321"})
        patch.start()
        self.addCleanup(patch.stop)
        self.reloads = []
        patch = mock.patch.object(preferences, "_reconfigure",
                                  lambda env: self.reloads.append(1))
        patch.start()
        self.addCleanup(patch.stop)
        patch = mock.patch.object(preferences, "input_devices", return_value={
            "touchpads": ["T Touchpad"], "trackpoints": ["T TrackPoint"]})
        patch.start()
        self.addCleanup(patch.stop)
        self.window = settings.RiceSpiceWindow(self.Gtk, Gdk, self.GLib, page="input", luna=True)
        self.addCleanup(self.close)

    def close(self):
        with mock.patch.object(self.Gtk, "main_quit"):
            self.window.window.destroy()

    def pump(self, condition, limit=400):
        context = self.GLib.MainContext.default()
        for _ in range(limit):
            while context.pending():
                context.iteration(False)
            if condition():
                return True
            import time
            time.sleep(0.005)
        return False

    def widgets(self):
        found = []

        def walk(widget):
            found.append(widget)
            if isinstance(widget, self.Gtk.Container):
                for child in widget.get_children():
                    walk(child)
        walk(self.window.content)
        return found

    def button(self, label):
        return next((w for w in self.widgets()
                     if isinstance(w, self.Gtk.Button) and w.get_label() == label), None)

    def test_apply_changes_the_running_session_and_says_so(self):
        self.pump(lambda: self.button("Apply") is not None)
        self.assertIsNotNone(self.button("Apply"), "live label, no 'next login' wording")
        self.assertNotIn("next RiceBowl login", " ".join(
            w.get_label() or "" for w in self.widgets() if isinstance(w, self.Gtk.Button)))
        combos = {w.get_accessible().get_name(): w for w in self.widgets()
                  if isinstance(w, self.Gtk.ComboBoxText)}
        combos["TrackPoint pointer speed"].set_active_id("1.0")
        combos["Keyboard repeats per second"].set_active_id("35")
        self.button("Apply").clicked()
        self.assertTrue(self.pump(lambda: "Applied to this session"
                                  in self.window.status.get_text()), self.window.status.get_text())
        self.assertEqual(preferences.load()["trackpoint_speed"], 1.0)
        root = ET.fromstring((self.dir / "rc.xml").read_text())
        self.assertEqual(root.findtext("keyboard/repeatRate"), "35")
        self.assertEqual(root.find("libinput/device[@category='T TrackPoint']/pointerSpeed").text,
                         "1.0")
        self.assertTrue(self.reloads)

    def test_failed_reload_is_reported_not_hidden(self):
        with mock.patch.object(preferences, "_reconfigure",
                               side_effect=preferences.PreferenceError("labwc is not installed")):
            self.pump(lambda: self.button("Apply") is not None)
            self.button("Apply").clicked()
            self.assertTrue(self.pump(lambda: "not applied" in self.window.status.get_text()),
                            self.window.status.get_text())
        self.assertTrue(preferences.load()["input_enabled"], "the choice itself is still saved")

    def test_missing_trackpoint_disables_its_control_honestly(self):
        with mock.patch.object(preferences, "input_devices",
                               return_value={"touchpads": [], "trackpoints": []}):
            self.window.show_page("input")
            self.pump(lambda: False, 5)
            combos = {w.get_accessible().get_name(): w for w in self.widgets()
                      if isinstance(w, self.Gtk.ComboBoxText)}
            self.assertFalse(combos["TrackPoint pointer speed"].get_sensitive())
            self.assertTrue(combos["Touchpad pointer speed"].get_sensitive())

    def test_taskbar_page_applies_now_inside_a_session(self):
        self.window.show_page("taskbar")
        self.pump(lambda: self.button("Apply clock format") is not None)
        self.assertIsNotNone(self.button("Apply clock format"))
        self.assertIsNotNone(self.button("Apply taskbar options"))


class NoSessionPageTests(PagesTests):
    """Outside a session the wording stays truthful: it applies at next login."""

    def setUp(self):
        super().setUp()
        patch = mock.patch.dict(os.environ, {}, clear=False)
        patch.start()
        self.addCleanup(patch.stop)
        os.environ.pop("RICEBOWL_DE_SESSION_CONFIG", None)
        self.window.show_page("input")

    def test_apply_changes_the_running_session_and_says_so(self):
        self.pump(lambda: self.button("Save for next RiceBowl login") is not None)
        self.assertIsNotNone(self.button("Save for next RiceBowl login"))
        self.assertIsNone(self.button("Apply"))
        self.button("Save for next RiceBowl login").clicked()
        self.pump(lambda: False, 50)
        self.assertEqual((self.dir / "rc.xml").read_text(), RC, "no session rc touched")
        self.assertFalse(self.reloads)

    test_failed_reload_is_reported_not_hidden = None
    test_taskbar_page_applies_now_inside_a_session = None


if __name__ == "__main__":
    unittest.main()
