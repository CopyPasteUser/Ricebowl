import tempfile
import unittest
from pathlib import Path

from macrice.de import keyboard_layout as kl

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
