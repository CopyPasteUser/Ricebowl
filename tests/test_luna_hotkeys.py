"""Native XP Luna keybindings are private, bounded and reversible."""

import os
from pathlib import Path
import tempfile
import unittest
import unittest.mock
import xml.etree.ElementTree as ET

from ricebowl.de import luna_hotkeys, recipes, session


ROOT = Path(__file__).resolve().parents[1]
LUNA = ROOT / "examples/wayland/xp-luna-columns.json"


class LunaHotkeyTests(unittest.TestCase):
    def test_session_rc_has_one_keyboard_section_and_super_binds(self):
        """The rc labwc actually loads: one <keyboard>, bare Super + W-e/r/l/f once each."""
        with tempfile.TemporaryDirectory() as runtime:
            os.chmod(runtime, 0o700)
            rice = recipes.parse(LUNA.read_bytes())
            config = session._custom_labwc_config(rice, runtime, native_luna_hotkeys=True)
            source = (config / "rc.xml").read_text()
        root = ET.fromstring(source)
        self.assertEqual(len(root.findall("keyboard")), 1)
        keys = [node.get("key") for node in root.find("keyboard").findall("keybind")]
        self.assertEqual(len(keys), len(set(keys)), "duplicate keybinds")
        commands = luna_hotkeys.commands(source)
        for key, name in (("W-e", "explorer"), ("W-r", "run"), ("W-f", "search"),
                            ("Super_L", "start-menu")):
            self.assertEqual(commands[key], f"riceplate-native --desktop-command {name}")
        self.assertEqual(commands["W-l"], "ricebowl de lock")
        self.assertEqual(commands["W-Return"], "ricebowl de terminal")
        actions = luna_hotkeys.actions(source)
        self.assertEqual({k for k in keys if k.startswith("W-") and actions[k] != ["None"]},
                         {"W-d", "W-e", "W-r", "W-f", "W-l", "W-Return", "W-space", "W-period",
                          "W-m", "W-S-m", "W-Pause", "W-Left", "W-Right", "W-Up", "W-Down"})
        bare = root.find("keyboard/keybind[@key='Super_L']")
        self.assertEqual(bare.get("onRelease"), "yes")  # chords/snapping must not open Start

    def test_stray_second_keyboard_section_is_folded_in(self):
        raw = (session.resources() / "labwc/rc.xml").read_text()
        broken = raw.replace("</labwc_config>", '<keyboard><keybind key="W-e"><action '
                             'name="Execute" command="stale" /></keybind></keyboard></labwc_config>')
        for result in (luna_hotkeys.render(broken, True), luna_hotkeys.render(broken, False)):
            root = ET.fromstring(result)
            self.assertEqual(len(root.findall("keyboard")), 1)
        self.assertEqual(luna_hotkeys.commands(luna_hotkeys.render(broken, True))["W-e"],
                         "riceplate-native --desktop-command explorer")

    def test_exact_fixed_commands_and_no_shell_expansion(self):
        raw = (session.resources() / "labwc/rc.xml").read_text()
        result = luna_hotkeys.render(raw, True)
        commands = luna_hotkeys.commands(result)
        self.assertEqual(commands["W-d"], "riceplate-native --desktop-command show-desktop")
        self.assertEqual(commands["W-e"], "riceplate-native --desktop-command explorer")
        self.assertEqual(commands["W-r"], "riceplate-native --desktop-command run")
        self.assertEqual(commands["W-l"], "ricebowl de lock")
        self.assertEqual(commands["Super_L"], "riceplate-native --desktop-command start-menu")
        self.assertEqual(commands["W-Return"], "ricebowl de terminal")
        # P1-9: Fn-row keys reach RicePlate's allowlisted requests (visible OSD).
        for key, request in (("XF86AudioMicMute", "mic-mute"), ("XF86AudioPlay", "media-play-pause"),
                             ("XF86AudioPause", "media-play-pause"), ("XF86AudioNext", "media-next"),
                             ("XF86AudioPrev", "media-previous"), ("XF86AudioStop", "media-stop"),
                             ("XF86Bluetooth", "bluetooth-toggle"),
                             ("XF86WLAN", "wifi-toggle"), ("XF86RFKill", "wifi-toggle")):
            self.assertEqual(commands[key], "riceplate-native --desktop-command " + request)
        self.assertEqual(commands["XF86Tools"], "ricebowl de settings --luna")
        self.assertEqual(commands["XF86Display"], "ricebowl de settings --luna --page displays")
        self.assertEqual(commands["C-A-k"], "ricebowl de keyboard --cycle")  # P1-5
        self.assertEqual(commands["Print"], "ricebowl de screenshot")  # P1-7 replaces the base bind
        self.assertEqual(set(commands) - set(luna_hotkeys.commands(raw)),
                         {"W-d", "W-e", "W-r", "W-f", "W-period", "Super_L", "C-Escape", "W-Pause",
                          "A-Tab", "A-S-Tab", "XF86PowerOff", "A-Print", "XF86AudioMicMute",
                          "XF86AudioPlay", "XF86AudioPause", "XF86AudioNext", "XF86AudioPrev",
                          "XF86AudioStop", "XF86Bluetooth", "XF86WLAN", "XF86RFKill",
                          "XF86Display", "XF86Tools", "C-A-k",
                          "W-Left", "W-Right", "W-Up", "W-Down"}
                         | ({"C-S-Escape"} if luna_hotkeys.task_manager() else set()))
        self.assertEqual(luna_hotkeys.render(result, True), result)
        # XML serialization deliberately discards the original declaration
        # and comments; compare effective bindings rather than whitespace.
        restored = luna_hotkeys.without_shortcuts(result)
        self.assertEqual(luna_hotkeys.commands(restored),
                         luna_hotkeys.commands(raw))
        self.assertEqual(luna_hotkeys.commands(luna_hotkeys.render(result, False)),
                         luna_hotkeys.commands(raw))
        # ET parser is never used to execute a recipe supplied string.
        self.assertNotIn("sh -c", result)
        self.assertNotIn("bash", result)

    def test_only_private_native_luna_session_receives_bindings(self):
        luna = recipes.parse(LUNA.read_bytes())
        with tempfile.TemporaryDirectory() as temp:
            runtime = Path(temp)
            os.chmod(runtime, 0o700)
            classic = session._custom_labwc_config(None, temp, native_luna_hotkeys=True)
            waybar = session._custom_labwc_config(luna, temp, native_luna_hotkeys=False)
            native = session._custom_labwc_config(luna, temp, native_luna_hotkeys=True)
            for directory in (classic, waybar, native):
                self.assertEqual(directory.parent, runtime)
                self.assertTrue((directory / ".ricebowl-managed").is_file())
            for directory in (classic, waybar):
                cmds = luna_hotkeys.commands((directory / "rc.xml").read_text())
                self.assertNotIn("W-d", cmds)
                self.assertNotIn("W-r", cmds)
            rc = native / "rc.xml"
            self.assertEqual(rc.stat().st_mode & 0o777, 0o600)
            self.assertEqual(luna_hotkeys.commands(rc.read_text())["W-r"],
                             "riceplate-native --desktop-command run")
            session._cleanup_labwc_config({
                "RICEBOWL_DE_SESSION_CONFIG": str(native),
                "XDG_RUNTIME_DIR": temp,
            })
            self.assertFalse(native.exists())
            self.assertTrue(classic.exists())
            self.assertTrue(waybar.exists())

    def test_preferences_and_existing_session_bindings_survive_roundtrip(self):
        raw = (session.resources() / "labwc/rc.xml").read_text()
        root = ET.fromstring(raw)
        keyboard = root.find("keyboard")
        ET.SubElement(ET.SubElement(keyboard, "keybind", key="C-Home"),
                      "action", name="Execute", command="true")
        ET.SubElement(keyboard, "repeatRate").text = "37"
        custom = ET.tostring(root, encoding="unicode")
        compiled = luna_hotkeys.render(custom, True)
        restored = luna_hotkeys.without_shortcuts(compiled)
        self.assertEqual(luna_hotkeys.commands(restored)["C-Home"], "true")
        self.assertEqual(ET.fromstring(restored).findtext("keyboard/repeatRate"), "37")
        self.assertNotIn("W-d", luna_hotkeys.commands(restored))

    def test_bounded_and_invalid_session_xml_fails_closed(self):
        for content in ("<other/>", "<labwc_config><keyboard>", "a" * 70_000):
            with self.subTest(data=content[:30]), self.assertRaises(
                    (ValueError, ET.ParseError)):
                luna_hotkeys.render(content, True)


    NO_TOOLS = staticmethod(lambda _name: None)

    def test_lx8_exact_rendered_bindings(self):
        raw = (session.resources() / "labwc/rc.xml").read_text()
        result = luna_hotkeys.render(raw, True, which=self.NO_TOOLS)
        keyboard = ET.fromstring(result).find("keyboard")
        ours = [ET.tostring(node, encoding="unicode") for node in keyboard.findall("keybind")
                if node.get("key") in ("C-Escape", "W-f", "W-m", "W-S-m", "W-Pause",
                                       "A-F3", "C-S-Escape")]
        self.assertEqual(ours, [
            '<keybind key="C-Escape"><action name="Execute" '
            'command="riceplate-native --desktop-command start-menu" /></keybind>',
            '<keybind key="W-f"><action name="Execute" '
            'command="riceplate-native --desktop-command search" /></keybind>',
            '<keybind key="W-m"><action name="ForEach"><then><action name="Iconify" />'
            '</then></action></keybind>',
            '<keybind key="W-S-m"><action name="ForEach"><then><action name="Focus" />'
            '</then></action></keybind>',
            '<keybind key="W-Pause"><action name="Execute" '
            'command="ricebowl de settings --luna" /></keybind>',
            '<keybind key="A-F3"><action name="None" /></keybind>',
        ])

    def test_p03_default_collisions_masked_and_restored(self):
        raw = (session.resources() / "labwc/rc.xml").read_text()
        defaults = lambda name: f"/usr/bin/{name}" if name in ("foot", "fuzzel") else None
        compiled = luna_hotkeys.render(raw, True, which=defaults)
        actions = luna_hotkeys.actions(compiled)
        for key in ("A-Left", "A-Right", "A-Up", "A-Down", "W-a", "A-F3"):
            self.assertEqual(actions[key], ["None"], key)
        self.assertEqual(luna_hotkeys.commands(compiled)["W-Return"], "ricebowl de terminal")
        self.assertEqual(len(ET.fromstring(compiled).find("keyboard").findall("keybind")),
                         len(actions))  # no duplicate keys
        # Disabling restores labwc's built-in defaults (no mask left behind),
        # and a rice that never enabled Luna keeps the untouched baseline.
        for restored in (luna_hotkeys.without_shortcuts(compiled),
                         luna_hotkeys.render(compiled, False)):
            self.assertEqual(luna_hotkeys.actions(restored), luna_hotkeys.actions(raw))
            self.assertNotIn("A-Left", luna_hotkeys.actions(restored))
        self.assertEqual(luna_hotkeys.render(raw, False), raw)
        # Idempotent.
        self.assertEqual(luna_hotkeys.render(compiled, True, which=defaults), compiled)

    def test_keyboard_snapping_asks_the_panel_and_rolls_back(self):
        raw = (session.resources() / "labwc/rc.xml").read_text()
        compiled = luna_hotkeys.render(raw, True, which=self.NO_TOOLS)
        root = ET.fromstring(compiled)
        got = {}
        for node in root.find("keyboard").findall("keybind"):
            for action in node.findall("action"):
                command = action.get("command", "")
                if "--desktop-command tile-" in command:
                    got[node.get("key")] = command.rpartition("tile-")[2]
        self.assertEqual(got, {"W-Left": "left", "W-Right": "right",
                               "W-Up": "up", "W-Down": "down"})
        # No clash: unique keys, none shared with a baseline or other Luna bind.
        keys = [n.get("key") for n in root.find("keyboard").findall("keybind")]
        self.assertEqual(len(keys), len(set(keys)))
        # Ctrl+Alt+arrows are free for programs, and the session writes no
        # <snapping> section (drag snapping stays default).
        self.assertNotIn("C-A-Left", luna_hotkeys.actions(compiled))
        self.assertIsNone(root.find("snapping"))
        # Idempotent, and rollback removes exactly the snap binds.
        self.assertEqual(luna_hotkeys.render(compiled, True, which=self.NO_TOOLS), compiled)
        restored = luna_hotkeys.without_shortcuts(compiled)
        self.assertEqual(luna_hotkeys.actions(restored), luna_hotkeys.actions(raw))
        self.assertNotIn("W-Left", luna_hotkeys.actions(restored))

    def test_keyboard_snapping_listed_in_shortcuts_page_data(self):
        with tempfile.TemporaryDirectory() as td:
            rows = {r["id"]: r for r in luna_hotkeys.snapshot({"XDG_CONFIG_HOME": td})}
        for hid, key in (("snap-left", "W-Left"), ("snap-right", "W-Right"),
                         ("snap-up", "W-Up"), ("snap-down", "W-Down")):
            self.assertEqual(rows[hid]["key"], key)
            self.assertEqual(rows[hid]["default"], key)
            self.assertTrue(rows[hid]["available"])
            self.assertTrue(rows[hid]["label"].startswith("Snap Window"))

    def test_keyboard_snapping_user_override_and_disable(self):
        raw = (session.resources() / "labwc/rc.xml").read_text()
        rc = luna_hotkeys.render(raw, True, which=self.NO_TOOLS,
                                 overrides={"snap-left": "C-A-h", "snap-up": ""})
        actions = luna_hotkeys.actions(rc)
        self.assertEqual(luna_hotkeys.commands(rc)["C-A-h"],
                         "riceplate-native --desktop-command tile-left")
        # A moved or disabled key is masked, or labwc's own default would snap.
        self.assertEqual(actions["W-Left"], ["None"])
        self.assertEqual(actions["W-Up"], ["None"])
        self.assertEqual(actions["W-Right"], ["Execute"])
        restored = luna_hotkeys.without_shortcuts(rc)
        self.assertNotIn("W-Up", luna_hotkeys.actions(restored))
        with tempfile.TemporaryDirectory() as td:
            env = {"XDG_CONFIG_HOME": td}
            with self.assertRaises(ValueError):  # W-Right is Snap Right's key
                luna_hotkeys.save_overrides({"snap-left": "W-Right"}, env=env)
            with self.assertRaises(ValueError):
                luna_hotkeys.save_overrides({"snap-left": "W-Left Right"}, env=env)

    def test_keyboard_snapping_malformed_inputs_fail_closed(self):
        raw = (session.resources() / "labwc/rc.xml").read_text()
        # Hostile hotkeys.json entries are dropped, never turned into binds.
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "ricebowl" / "hotkeys.json"
            path.parent.mkdir()
            for body in ('{"snap-left": 5, "snap-up": "C-A-bad key!", "snap-down": ["x"],'
                         ' "snap-evil": "C-A-z"}', "[1,2]", "{not json", ""):
                path.write_text(body)
                got = luna_hotkeys.load_overrides({"XDG_CONFIG_HOME": td})
                self.assertEqual(got, {}, body)
            path.write_text('{"snap-left": "C-A-h"}')
            self.assertEqual(luna_hotkeys.load_overrides({"XDG_CONFIG_HOME": td}),
                             {"snap-left": "C-A-h"})
        # The direction is never taken from data: only the four fixed values.
        with self.assertRaises(ValueError):
            luna_hotkeys._snap("C-A-x", "../../etc")
        # A malformed or oversized rc.xml is refused outright.
        for broken in ("<labwc_config><keyboard>", "<other/>", "",
                       "<labwc_config>" + " " * 70_000 + "</labwc_config>"):
            with self.assertRaises((ValueError, ET.ParseError), msg=broken[:30]):
                luna_hotkeys.render(broken, True, which=self.NO_TOOLS)
        # A user's own SnapToEdge on another key survives enable and disable.
        root = ET.fromstring(raw)
        user = ET.SubElement(root.find("keyboard"), "keybind", key="C-A-q")
        ET.SubElement(user, "action", name="SnapToEdge", direction="left")
        custom = ET.tostring(root, encoding="unicode")
        self.assertEqual(luna_hotkeys.actions(luna_hotkeys.without_shortcuts(
            luna_hotkeys.render(custom, True, which=self.NO_TOOLS)))["C-A-q"], ["SnapToEdge"])

    def test_task_manager_only_when_installed(self):
        raw = (session.resources() / "labwc/rc.xml").read_text()
        self.assertNotIn("C-S-Escape", luna_hotkeys.actions(
            luna_hotkeys.render(raw, True, which=self.NO_TOOLS)))
        installed = {"xfce4-taskmanager", "lxtask"}
        result = luna_hotkeys.render(
            raw, True, which=lambda name: f"/usr/bin/{name}" if name in installed else None)
        self.assertEqual(luna_hotkeys.commands(result)["C-S-Escape"], "xfce4-taskmanager")
        # Rollback removes it even when evaluated on a host without it.
        restored = luna_hotkeys.without_shortcuts(result)
        self.assertNotIn("C-S-Escape", luna_hotkeys.actions(restored))

    def test_lx8_rollback_restores_every_baseline_binding(self):
        raw = (session.resources() / "labwc/rc.xml").read_text()
        baseline = luna_hotkeys.actions(raw)
        compiled = luna_hotkeys.render(raw, True,
                                       which=lambda name: "/usr/bin/" + name)
        self.assertEqual(luna_hotkeys.actions(compiled)["W-m"], ["ForEach", "Iconify"])
        self.assertEqual(luna_hotkeys.actions(compiled)["A-F3"], ["None"])
        for restored in (luna_hotkeys.without_shortcuts(compiled),
                         luna_hotkeys.render(compiled, False)):
            self.assertEqual(luna_hotkeys.actions(restored), baseline)
        # Pretty-printed (whitespace) copies are still recognised as ours.
        root = ET.fromstring(compiled)
        ET.indent(root)
        self.assertEqual(luna_hotkeys.actions(luna_hotkeys.without_shortcuts(
            ET.tostring(root, encoding="unicode"))), baseline)

    def test_user_binding_on_same_key_is_not_mistaken_for_ours(self):
        raw = (session.resources() / "labwc/rc.xml").read_text()
        root = ET.fromstring(raw)
        keyboard = root.find("keyboard")
        ET.SubElement(ET.SubElement(keyboard, "keybind", key="W-m"),
                      "action", name="Execute", command="true")
        custom = ET.tostring(root, encoding="unicode")
        self.assertEqual(luna_hotkeys.without_shortcuts(custom), custom)


    def test_bare_super_starts_alongside_super_chords(self):
        # Super+letter chords work alongside bare Super (onRelease="yes").
        raw = (session.resources() / "labwc/rc.xml").read_text()
        rc = luna_hotkeys.render(raw, True)
        self.assertEqual(luna_hotkeys.actions(rc)["Super_L"], ["Execute"])
        self.assertEqual(luna_hotkeys.commands(rc)["Super_L"],
                         "riceplate-native --desktop-command start-menu")
        self.assertEqual(luna_hotkeys.commands(rc)["W-l"], "ricebowl de lock")
        self.assertEqual(luna_hotkeys.commands(rc)["W-e"],
                         "riceplate-native --desktop-command explorer")
        self.assertEqual(luna_hotkeys.commands(rc)["W-Return"], "ricebowl de terminal")
        self.assertEqual(luna_hotkeys.commands(luna_hotkeys.without_shortcuts(rc))["W-l"],
                         "ricebowl de lock")
        self.assertNotIn("Super_L", luna_hotkeys.commands(luna_hotkeys.without_shortcuts(rc)))

    def test_custom_hotkey_overrides_persist_and_apply_live(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cfg = root / "session-cfg"
            cfg.mkdir()
            raw = (session.resources() / "labwc/rc.xml").read_text()
            (cfg / "rc.xml").write_text(raw, encoding="utf-8")
            env = {
                "XDG_CONFIG_HOME": str(root / "xdg"),
                "RICEBOWL_DE_SESSION_CONFIG": str(cfg),
            }
            with unittest.mock.patch("ricebowl.de.luna_hotkeys.subprocess.run") as run_mock:
                reconfigured = luna_hotkeys.apply_overrides(
                    {"explorer": "C-A-x", "run": ""},
                    env=env,
                    which=lambda name: f"/usr/bin/{name}" if name == "labwc" else None,
                )
            self.assertTrue(reconfigured)
            run_mock.assert_called_once()
            self.assertEqual(run_mock.call_args[0][0], ["/usr/bin/labwc", "--reconfigure"])
            cmds = luna_hotkeys.commands((cfg / "rc.xml").read_text(encoding="utf-8"))
            self.assertEqual(cmds["C-A-x"], "riceplate-native --desktop-command explorer")
            self.assertNotIn("W-e", cmds)
            self.assertNotIn("W-r", cmds)

    def test_hotkey_validation_and_conflict_rejection(self):
        with tempfile.TemporaryDirectory() as td:
            env = {"XDG_CONFIG_HOME": td}
            with self.assertRaises(ValueError):
                luna_hotkeys.validate_labwc_key("Z-e")
            with self.assertRaises(ValueError):
                luna_hotkeys.validate_labwc_key("C-bad key!")
            with self.assertRaises(ValueError):
                luna_hotkeys.save_overrides({"explorer": "W-r"}, env=env)


if __name__ == "__main__":
    unittest.main()
