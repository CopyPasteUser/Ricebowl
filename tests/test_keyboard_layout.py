import tempfile
import unittest
from pathlib import Path

from ricebowl.de import keyboard_layout as kl

DE = 'XKBMODEL="pc105"\nXKBLAYOUT="de"\nXKBVARIANT="nodeadkeys"\nXKBOPTIONS="caps:escape"\n'


class KeyboardLayoutTests(unittest.TestCase):
    def file(self, text):
        p = Path(tempfile.mkdtemp()) / "keyboard"
        if text is not None:
            p.write_text(text)
        return p

    def test_reads_system_file(self):
        self.assertEqual(kl.detect(self.file(DE), localectl=lambda: {}), {
            "XKB_DEFAULT_LAYOUT": "de", "XKB_DEFAULT_VARIANT": "nodeadkeys",
            "XKB_DEFAULT_OPTIONS": "caps:escape", "XKB_DEFAULT_MODEL": "pc105"})

    def test_localectl_fallback_and_unsafe_values(self):
        got = kl.detect(self.file(None), localectl=lambda: {"XKBLAYOUT": "de"})
        self.assertEqual(got, {"XKB_DEFAULT_LAYOUT": "de"})
        self.assertEqual(kl.detect(self.file('XKBLAYOUT="de;rm"\n'), localectl=lambda: {}), {})
        self.assertEqual(kl.detect(self.file(None), localectl=lambda: {}), {})

    def test_existing_env_wins(self):
        env = {"XKB_DEFAULT_LAYOUT": "fr"}
        self.assertEqual(kl.apply(env, path=self.file(DE)), {})
        self.assertEqual(env, {"XKB_DEFAULT_LAYOUT": "fr"})
        env = {}
        kl.apply(env, path=self.file(DE))
        self.assertEqual(env["XKB_DEFAULT_LAYOUT"], "de")


class SessionLayoutTests(unittest.TestCase):
    """P1-5: session-only switching through the private labwc environment file."""

    def setUp(self):
        import os
        self.dir = Path(tempfile.mkdtemp())
        os.chmod(self.dir, 0o700)
        (self.dir / ".ricebowl-managed").touch(mode=0o600)
        (self.dir / "rc.xml").write_text("<labwc_config/>")
        self.env = {"RICEBOWL_DE_SESSION_CONFIG": str(self.dir), "LABWC_PID": "1",
                    "XKB_DEFAULT_LAYOUT": "de", "XKB_DEFAULT_VARIANT": "nodeadkeys",
                    "XKB_DEFAULT_OPTIONS": "caps:escape"}
        self.reloads = []

    def reload(self, env):
        self.reloads.append((self.dir / "environment").read_text()
                            if (self.dir / "environment").exists() else None)

    def test_status_outside_a_session_is_honestly_unavailable(self):
        state = kl.status({})
        self.assertFalse(state["available"])
        self.assertIn("session", state["reason"])
        with self.assertRaises(kl.LayoutError):
            kl.switch("us", env={}, reconfigure=self.reload)

    def test_init_state_and_toggle_de_us_de(self):
        kl.init_state(self.dir, self.env)
        self.assertEqual(kl.status(self.env)["layouts"], ["de", "us"])
        self.assertEqual(kl.status(self.env)["active"], "de")
        result = kl.switch("us", env=self.env, reconfigure=self.reload)
        self.assertEqual(result["active"], "us")
        # The variant belongs to the starting layout only; options survive.
        self.assertEqual(self.reloads[-1],
                         "XKB_DEFAULT_LAYOUT=us\nXKB_DEFAULT_VARIANT=,\nXKB_DEFAULT_OPTIONS=caps:escape\n")
        self.assertEqual(kl.cycle(env=self.env, reconfigure=self.reload)["active"], "de")
        self.assertEqual(self.reloads[-1],
                         "XKB_DEFAULT_LAYOUT=de\nXKB_DEFAULT_VARIANT=nodeadkeys\n"
                         "XKB_DEFAULT_OPTIONS=caps:escape\n")

    def test_a_switch_keeps_the_cursor_of_the_live_rice(self):
        kl.init_state(self.dir, self.env)
        (self.dir / "environment").write_text(
            "XKB_DEFAULT_LAYOUT=de\nXCURSOR_THEME=RiceBowl-Win10-Cursors\nXCURSOR_PATH=/p\n")
        kl.switch("us", env=self.env, reconfigure=self.reload)
        self.assertEqual(self.reloads[-1],
                         "XKB_DEFAULT_LAYOUT=us\nXKB_DEFAULT_VARIANT=,\nXKB_DEFAULT_OPTIONS=caps:escape\n"
                         "XCURSOR_THEME=RiceBowl-Win10-Cursors\nXCURSOR_PATH=/p\n")

    def test_nothing_outside_the_private_directory_is_written(self):
        kl.init_state(self.dir, self.env)
        kl.switch("fr", env=self.env, reconfigure=self.reload)
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()),
                         [".ricebowl-managed", "environment", "keyboard-layout.json", "rc.xml"])
        self.assertEqual(kl.status(self.env)["layouts"], ["de", "us", "fr"])

    def test_invalid_codes_and_unoffered_layouts_are_refused(self):
        kl.init_state(self.dir, self.env)
        for bad in ("", "de;rm", "DE", "de_CH", "d", None, 5):
            with self.subTest(bad=bad), self.assertRaises(kl.LayoutError):
                kl.switch(bad, env=self.env, reconfigure=self.reload)
        with self.assertRaises(kl.LayoutError):
            kl.switch("zz", env=self.env, reconfigure=self.reload, available={"de", "us"})
        self.assertEqual(self.reloads, [])

    def test_failed_reload_restores_both_files(self):
        kl.init_state(self.dir, self.env)
        calls = []

        def refuse(env):
            calls.append(1)
            if len(calls) == 1:
                raise ValueError("labwc did not accept the reload")
        with self.assertRaises(kl.LayoutError):
            kl.switch("us", env=self.env, reconfigure=refuse)
        self.assertEqual(kl.status(self.env)["active"], "de")
        self.assertFalse((self.dir / "environment").exists())
        self.assertEqual(len(calls), 2)  # the restore reloads again

    def test_malformed_or_foreign_state_is_ignored(self):
        for text in ("{", "[]", '{"version":1}',
                     '{"version":1,"active":"xx","layouts":["de"],"base":{"layout":"de","variant":""}}',
                     '{"version":1,"active":"de","layouts":["de","de"],"base":{"layout":"de","variant":""}}',
                     '{"version":1,"active":"de","layouts":["de"],"base":{"layout":"de","variant":"a;b"}}'):
            (self.dir / "keyboard-layout.json").write_text(text)
            self.assertFalse(kl.status(self.env)["available"], text)

    def test_session_without_plain_layout_has_no_indicator_state(self):
        self.assertIsNone(kl.init_state(self.dir, {"XKB_DEFAULT_LAYOUT": "de,us"}))
        self.assertIsNone(kl.init_state(self.dir, {}))
        self.assertFalse((self.dir / "keyboard-layout.json").exists())

    def test_ring_is_bounded_and_keeps_base_and_active(self):
        kl.init_state(self.dir, self.env)
        for code in ("fr", "es", "it", "pl", "cz", "se", "no", "dk"):
            kl.switch(code, env=self.env, reconfigure=self.reload)
        ring = kl.status(self.env)["layouts"]
        self.assertLessEqual(len(ring), 8)
        self.assertIn("de", ring)
        self.assertIn("dk", ring)


if __name__ == "__main__":
    unittest.main()

    def test_super_key_is_never_remapped_away(self):
        text = 'XKBLAYOUT="de"\nXKBOPTIONS="caps:escape,altwin:meta_win"\n'
        self.assertEqual(kl.detect(self.file(text), localectl=lambda: {}),
                         {"XKB_DEFAULT_LAYOUT": "de", "XKB_DEFAULT_OPTIONS": "caps:escape"})
        text = 'XKBLAYOUT="de"\nXKBOPTIONS="altwin:meta_win"\n'
        self.assertEqual(kl.detect(self.file(text), localectl=lambda: {}),
                         {"XKB_DEFAULT_LAYOUT": "de"})
        text = 'XKBLAYOUT="de"\nXKBOPTIONS="altwin:swap_lalt_lwin"\n'
        self.assertEqual(kl.detect(self.file(text), localectl=lambda: {})["XKB_DEFAULT_OPTIONS"],
                         "altwin:swap_lalt_lwin")
